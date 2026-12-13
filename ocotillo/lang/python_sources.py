"""Read Python API metadata without importing the modules being inspected."""

from __future__ import annotations

import ast
import builtins
import inspect
import math
import os
import sys
import tokenize
from importlib.machinery import EXTENSION_SUFFIXES
from copy import copy
from dataclasses import dataclass, replace
from pathlib import Path

from ocotillo import package_dir
from ocotillo.lang.source_cache import file_stamp, watch_stamp
from ocotillo.lang.source_info import Binding, Source

# These modules are already used by the interpreter. Never import a project
# module, execute its decorators, or call its dynamic attribute hooks.
_NATIVE = {"builtins": vars(builtins), "math": vars(math)}


def native_binding(name, origin, value):
    kind = "class" if isinstance(value, type) else "procedure" if callable(value) else "variable"
    signature = None
    if kind != "variable":
        try:
            signature = name + str(inspect.signature(value))
        except (ValueError, TypeError):
            pass
    doc = inspect.getdoc(value) if kind != "variable" else None
    return Binding(name, kind, origin, "python", signature=signature, documentation=doc)


# Never introspect an arbitrary runtime instance or workspace class.
_LITERAL_TYPES = (str, int, float, bool, bytes, bytearray)
# A direct Python constructor has a different contract from a Scheme
# literal: in particular Scheme pairs are not Python lists or tuples.
# Only these exact interpreter-owned types expose native method metadata.
BUILTIN_RECEIVER_TYPES = (*_LITERAL_TYPES, list, tuple, dict, set, frozenset,
                          complex, range, memoryview)


def literal_type(value):
    cls = type(value)
    return cls if cls in _LITERAL_TYPES else None


def builtin_method(cls, name):
    if cls not in BUILTIN_RECEIVER_TYPES:
        return None
    method = inspect.getattr_static(cls, name, None)
    if not inspect.ismethoddescriptor(method):
        return None
    qualified = cls.__name__ + "." + name
    result = native_binding(qualified, "builtins", method)
    try:
        signature = inspect.signature(method)
        parameters = tuple(signature.parameters.values())
        if parameters and parameters[0].kind in (
                inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD):
            signature = signature.replace(parameters=parameters[1:])
        result.signature = qualified + str(signature)
    except (ValueError, TypeError):
        result.signature = None
    return result


def literal_method(value, name):
    """Only a literal receiver of a known builtin type can be resolved."""
    return builtin_method(literal_type(value), name)


@dataclass(frozen=True, slots=True)
class LocatedModule:
    path: Path | None
    claimed: bool = False
    partial: bool = False


def partial_stub(directory, watch):
    marker = directory / "py.typed"
    if watch is not None:
        watch(marker)
    try:
        with marker.open("rb") as stream:
            return b"partial" in stream.read(4096).splitlines()
    except OSError:
        return False


def locate_parts(parts, roots, *, stubs=False, watch=None):
    """Resolve one search path, retaining an absent-but-claimed package.

    A regular package prevents a lower-priority package of the same name
    from filling in its missing submodules. Namespace portions may merge.
    Native modules without source are barriers, not sources of metadata.
    """
    def is_file(path):
        if watch is not None:
            watch(path)
        return path.is_file()

    def first_file(directory, stem, suffixes):
        return next((directory / (stem + suffix) for suffix in suffixes
                     if is_file(directory / (stem + suffix))), None)

    suffixes = (".pyi",) if stubs else tuple(dict.fromkeys((".pyi", *EXTENSION_SUFFIXES, ".py")))
    claimed = partial = False
    search = roots
    for i, part in enumerate(parts):
        last = i == len(parts) - 1
        namespaces = []
        for root in search:
            directory = root / part
            # Avoid probing every possible initializer of an absent package.
            # Record its absence (or the actual initializer candidates).
            if directory.is_dir():
                package = first_file(directory, "__init__", suffixes)
                if package is not None:
                    claimed = True
                    if stubs:
                        partial |= partial_stub(directory, watch)
                    if last:
                        path = package.resolve() if package.suffix in (".py", ".pyi") else None
                        return LocatedModule(path, True, partial)
                    search = [directory]
                    break
            elif watch is not None:
                watch(directory)
            # The PEP 561 suffix belongs to a directory, never a module file.
            file = (None if stubs and i == 0 else
                    first_file(root, part, suffixes))
            if file is not None:
                path = (file.resolve() if last and file.suffix in (".py", ".pyi")
                        else None)
                return LocatedModule(path, True, partial)
            if not last and directory.is_dir():
                namespaces.append(directory)
        else:
            if last or not namespaces:
                return LocatedModule(None, claimed, partial)
            search = namespaces
    return LocatedModule(None, claimed, partial)


def module_source(module, roots, *, watch=None):
    """Find written Python metadata, without find_spec or importing parents.

    The entry's directory overrides installed packages. Installed PEP 561
    stub packages precede the corresponding inline packages. Within a
    location, prefer .pyi to an extension or .py. Only partial or namespace
    stub packages fall through to the normal source search on a miss.
    """
    parts = tuple(module.split("."))
    if not all(part.isidentifier() for part in parts):
        return None
    if roots:
        local = locate_parts(parts, roots[:1], watch=watch)
        if local.claimed or local.path is not None:
            return local.path
    stub_parts = (parts[0] + "-stubs", *parts[1:])
    stub = locate_parts(stub_parts, roots, stubs=True, watch=watch)
    if stub.path is not None or (stub.claimed and not stub.partial):
        return stub.path
    return locate_parts(parts, roots, watch=watch).path


def qualified_name(node):
    """A written dotted name, never an evaluated base expression."""
    if isinstance(node, ast.Name):
        return (node.id,)
    if isinstance(node, ast.Attribute):
        parent = qualified_name(node.value)
        return (*parent, node.attr) if parent is not None else None
    return None


def function_signature(node, name, *, drop_receiver=False, returns=True):
    args = node.args
    if drop_receiver and (args.posonlyargs or args.args):
        args = copy(args)
        # Defaults belong to the final N positional parameters.
        if len(args.defaults) == len(args.posonlyargs) + len(args.args):
            args.defaults = args.defaults[1:]
        if args.posonlyargs:
            args.posonlyargs = args.posonlyargs[1:]
        else:
            args.args = args.args[1:]
    signature = name + "(" + ast.unparse(args) + ")"
    if returns and node.returns is not None:
        signature += " -> " + ast.unparse(node.returns)
    return signature


MAX_OVERLOADS = 32


def decorator_names(node, aliases):
    result = set()
    for decorator in node.decorator_list:
        name = qualified_name(decorator)
        if name is not None:
            result.add((*aliases.get(name[0], (name[0],)), *name[1:]))
    return result


def overloaded(decorators):
    return bool(decorators & {("overload",), ("typing", "overload"),
                              ("typing_extensions", "overload")})


def collect_overload(previous, binding, is_overload):
    """Keep declared alternatives, not the last stub or implementation."""
    if is_overload:
        if previous is not None and previous.overloads:
            return replace(
                previous,
                overloads=(*previous.overloads, binding.signature)[:MAX_OVERLOADS],
                instance_overloads=(*previous.instance_overloads,
                                    *((binding.instance_signature,) if binding.instance_signature else ()))[:MAX_OVERLOADS],
                overload_definitions=(*previous.overload_definitions,
                                      binding.definition)[:MAX_OVERLOADS],
                documentation=previous.documentation or binding.documentation,
            )
        return replace(binding, overloads=(binding.signature,),
                       instance_overloads=((binding.instance_signature,)
                                           if binding.instance_signature else ()),
                       overload_definitions=(binding.definition,))
    if previous is not None and previous.overloads and binding.kind == "procedure":
        return replace(binding, signature=previous.signature,
                       instance_signature=previous.instance_signature,
                       overloads=previous.overloads,
                       instance_overloads=previous.instance_overloads,
                       overload_definitions=previous.overload_definitions,
                       documentation=binding.documentation or previous.documentation)
    return binding


def class_binding(node, module, source, prefix="", *, aliases=None):
    """Collect declarations in a class body without running its code."""
    name = prefix + node.name
    aliases = aliases or {}
    members = {}
    constructor = {}
    for child in node.body:
        if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
            decorators = decorator_names(child, aliases)
            # Preserve the property's original getter rather than replacing
            # it with the setter/deleter's signature and documentation.
            if (child.name in members and any(
                    (child.name, accessor) in decorators for accessor in ("setter", "deleter"))):
                continue
            qualified = name + "." + child.name
            property_ = ("property",) in decorators
            signature = None if property_ else function_signature(
                child, qualified, drop_receiver=("classmethod",) in decorators)
            binding = Binding(
                qualified, "variable" if property_ else "procedure",
                module, "python", source.python_location(child, child.name),
                signature, ast.get_docstring(child),
                instance_signature=(None if property_ else function_signature(
                    child, qualified, drop_receiver=("staticmethod",) not in decorators
                    and child.name != "__new__")),
            )
            is_overload = overloaded(decorators) and not property_
            members[child.name] = collect_overload(members.get(child.name), binding, is_overload)
            if child.name in ("__init__", "__new__") and not property_:
                previous = constructor.get(child.name, ())
                if is_overload:
                    constructor[child.name] = (*previous, child)[:MAX_OVERLOADS]
                elif not previous or not overloaded(decorator_names(previous[0], aliases)):
                    constructor[child.name] = (child,)
        elif isinstance(child, ast.ClassDef):
            members[child.name] = class_binding(child, module, source, name + ".", aliases=aliases)
        elif isinstance(child, (ast.Assign, ast.AnnAssign)):
            targets = child.targets if isinstance(child, ast.Assign) else [child.target]
            for target in targets:
                if isinstance(target, ast.Name):
                    members[target.id] = Binding(
                        name + "." + target.id, "variable", module, "python",
                        source.python_location(target),
                    )
                    constructor.pop(target.id, None)
                    if isinstance(child.value, ast.Name):
                        members[target.id].target = members.get(child.value.id)
    initializers = constructor.get("__init__") or constructor.get("__new__") or ()
    signatures = tuple(function_signature(initializer, name, drop_receiver=True, returns=False)
                       for initializer in initializers)
    return Binding(
        name, "class", module, "python", source.python_location(node, node.name),
        signature=signatures[0] if signatures else None,
        documentation=ast.get_docstring(node), members=members,
        bases=tuple(qualified_name(base) for base in node.bases),
        overloads=signatures if len(signatures) > 1 else (),
    )


class PythonSources:
    def __init__(self, entry, *, source_cache=None):
        self.source_cache = source_cache
        self.roots = tuple(dict.fromkeys(
            [Path(entry).resolve().parent, *(Path(path or ".").resolve() for path in sys.path)]
        ))
        self.cache = {}
        self.methods = {}
        self.loading = set()
        self.literal_exports = {}
        self.mros = {}
        self.mro_active = set()
        # Snapshot text, including encoding, for source locations in editors.
        self.sources = {}
        self.stamps = {}
        self.resolutions = {}

    def method(self, value, name):
        return self.receiver_method(literal_type(value), name)

    def constructor_type(self, module, name):
        """A written class used directly as a constructor, or a known builtin."""
        binding = self._unalias(self.attribute(module, name))
        if binding is None or binding.kind != "class":
            return None
        if binding.members is not None:
            return binding
        if binding.origin == "builtins":
            cls = _NATIVE["builtins"].get(binding.name)
            if cls in BUILTIN_RECEIVER_TYPES:
                return cls
        return None

    def receiver_method(self, receiver, name):
        """Bound-method metadata for an explicitly identified receiver type."""
        if receiver is None:
            return None
        key = receiver, name
        if key not in self.methods:
            if receiver in BUILTIN_RECEIVER_TYPES:
                item = builtin_method(receiver, name)
            else:
                record = self._namespace(receiver)
                member = self._unalias(record[0].get(name)) if record is not None else None
                item = (replace(member, signature=member.instance_signature,
                                overloads=member.instance_overloads)
                        if member is not None and member.instance_signature is not None
                        else None)
            self.methods[key] = item
        return self.methods[key]

    def receiver_method_names(self, receiver):
        if receiver is None:
            return ()
        if receiver in BUILTIN_RECEIVER_TYPES:
            # These exact types are interpreter-owned; no user hooks run.
            return tuple(dict.fromkeys(name for cls in receiver.__mro__ for name in vars(cls)))
        record = self._namespace(receiver)
        return tuple(record[0]) if record is not None else ()

    def module(self, module):
        """Return (all written bindings, public attribute names) or None."""
        if module not in self.cache:
            if module in self.loading or len(self.loading) >= 32 or len(self.cache) >= 128:
                return None
            self.loading.add(module)
            try:
                self.cache[module] = self._read_module(module)
            finally:
                self.loading.remove(module)
        return self.cache[module]

    def watch(self, path):
        watch_stamp(self.stamps, path)

    def locate(self, module, *, watch=None):
        # os.path is a standard, platform-dependent module alias.
        # Editable installations can expose Ocotillo via a meta-path finder
        # rather than a directory on sys.path. Its package is already loaded;
        # use the actual installed source tree, not a workspace lookalike.
        roots = ((package_dir().resolve().parent,) if
                 module == "ocotillo" or module.startswith("ocotillo.") else self.roots)
        return module_source(os.path.__name__ if module == "os.path" else module, roots, watch=watch)

    def _read_module(self, module):
        cache = self.source_cache
        if module in _NATIVE:
            key = ("native", module)
            if cache is not None and (record := cache.get(key, "")) is not None:
                return record
            table = {name: native_binding(name, module, value)
                     for name, value in _NATIVE[module].items()}
            record = table, tuple(name for name in table if not name.startswith("_"))
            if cache is not None:
                cache.put(key, "", record)
            return record
        path = self.locate(module, watch=self.watch)
        self.resolutions[module] = path
        if path is None:
            return None
        before = file_stamp(path)
        self.stamps[str(path)] = before
        if before is None or before[-1] > 2_000_000:
            return None
        try:
            with tokenize.open(path) as stream:
                text = stream.read(2_000_001)
            if len(text) > 2_000_000 or file_stamp(path) != before:
                return None
            key = ("python", module, str(path))
            self.stamps[str(path)] = before
            if cache is not None and (record := cache.get(key, text)) is not None:
                source, table, public, stars, hidden = record
                self.sources[str(path)] = source
                return self._exports(module, table, public, stars, hidden, source.path.suffix == ".pyi")
            source = Source(path, text)
            tree = ast.parse(source.text, filename=str(path))
        except (OSError, SyntaxError, UnicodeError):
            return None
        self.sources[str(path)] = source
        table = {}
        public = None
        stars = []
        hidden = set()
        is_stub = path.suffix == ".pyi"
        decorator_aliases = {}
        package = module if path.name.startswith("__init__.") else module.rpartition(".")[0]

        def add(name, kind, node, **metadata):
            table[name] = Binding(name, kind, module, "python",
                                  source.python_location(node), **metadata)

        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                sig = function_signature(node, node.name)
                binding = Binding(
                    node.name, "procedure", module, "python",
                    source.python_location(node, node.name), sig, ast.get_docstring(node),
                )
                table[node.name] = collect_overload(
                    table.get(node.name), binding, overloaded(decorator_names(node, decorator_aliases)))
                hidden.discard(node.name)
            elif isinstance(node, ast.ClassDef):
                table[node.name] = class_binding(node, module, source, aliases=decorator_aliases)
                hidden.discard(node.name)
            elif isinstance(node, (ast.Assign, ast.AnnAssign)):
                targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                for target in targets:
                    if not isinstance(target, ast.Name):
                        continue
                    if target.id == "__all__":
                        value = node.value
                        if (isinstance(value, (ast.List, ast.Tuple))
                                and all(isinstance(item, ast.Constant)
                                        and type(item.value) is str for item in value.elts)):
                            public = tuple(item.value for item in value.elts)
                        else:
                            public = None
                    add(target.id, "variable", target)
                    hidden.discard(target.id)
                    if isinstance(node.value, ast.Name):
                        table[target.id].target = table.get(node.value.id)
            elif isinstance(node, ast.AugAssign):
                if isinstance(node.target, ast.Name) and node.target.id == "__all__":
                    public = None
            elif isinstance(node, ast.ImportFrom):
                parts = package.split(".") if package else []
                if node.level:
                    if node.level > len(parts):
                        continue
                    parts = parts[:len(parts) - node.level + 1]
                    home = ".".join([*parts, *([node.module] if node.module else [])])
                else:
                    home = node.module or ""
                for alias in node.names:
                    if alias.name == "*":
                        stars.append((home, source.python_location(alias)))
                    else:
                        name = alias.asname or alias.name
                        if home in ("typing", "typing_extensions"):
                            decorator_aliases[name] = (home, alias.name)
                        if is_stub and alias.asname != alias.name:
                            hidden.add(name)
                        else:
                            hidden.discard(name)
                        add(name, "alias", alias, python_target=(home, alias.name))
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    name = alias.asname or alias.name.split(".")[0]
                    if alias.name in ("typing", "typing_extensions"):
                        decorator_aliases[name] = (alias.name,)
                    if is_stub and alias.asname != alias.name:
                        hidden.add(name)
                    else:
                        hidden.discard(name)
                    add(name, "module", alias,
                        python_module=alias.name if alias.asname else name)
        if cache is not None:
            # Cache declarations, not resolved re-exports or inheritance:
            # every snapshot must stamp all the sources it actually follows.
            cache.put(key, text, (source, table, public, stars, hidden))
        return self._exports(module, table, public, stars, hidden, is_stub)

    def _exports(self, module, table, public, stars, hidden, is_stub):
        self.literal_exports[module] = public
        if stars:
            table = dict(table)
            hidden = set(hidden)
            for home, span in stars:
                record = self.module(home)
                exports = self.literal_exports.get(home)
                if record is None:
                    continue
                # Stub star imports explicitly reexport public names even
                # without a written __all__. Keep ordinary .py star imports
                # conservative unless the export list is explicit.
                if exports is None:
                    if not is_stub:
                        continue
                    exports = record[1]
                for name in exports:
                    if name not in record[0]:
                        continue
                    existing = table.get(name)
                    if existing is None or existing.definition.start < span.start:
                        table[name] = Binding(name, "alias", module, "python", span,
                                              python_target=(home, name))
                        hidden.discard(name)
        if public is None:
            public = tuple(name for name in table if not name.startswith("_") and name not in hidden)
        return table, public

    def _unalias(self, binding):
        seen = set()
        while binding is not None:
            if binding in seen or len(seen) >= 64:
                return None
            seen.add(binding)
            if binding.target is not None:
                binding = binding.target
            elif binding.python_target is not None:
                module, name = binding.python_target
                record = self.module(module)
                binding = record[0].get(name) if record is not None else None
            else:
                return binding
        return None

    def _mro(self, binding):
        """C3 order when every written base can be resolved from source."""
        if binding in self.mros:
            return self.mros[binding]
        if binding in self.mro_active or len(self.mro_active) >= 32:
            return None
        self.mro_active.add(binding)
        try:
            order = self._compute_mro(binding)
            self.mros[binding] = order
            return order
        finally:
            self.mro_active.remove(binding)

    def _compute_mro(self, binding):
        if binding.members is None:
            return None
        # A nested class can look up bases in the enclosing class body.
        # We don't model that execution scope.
        if binding.bases and "." in binding.name:
            return None
        bases = []
        sequences = []
        for path in binding.bases:
            if path is None:
                return None
            base = self._unalias(self.attribute(binding.origin, ".".join(path)))
            if path == ("object",) and base is None:
                record = self.module(binding.origin)
                if record is not None and "object" not in record[0]:
                    continue  # implicit builtin root, no inferred members
            if base is None or base in bases:
                return None
            order = self._mro(base)
            if order is None:
                return None
            bases.append(base)
            sequences.append(list(order))
        sequences.append(list(bases))
        result = [binding]
        while sequences := [seq for seq in sequences if seq]:
            candidate = next((seq[0] for seq in sequences
                              if not any(seq[0] in other[1:] for other in sequences)), None)
            if candidate is None:
                return None
            result.append(candidate)
            for seq in sequences:
                if seq[0] is candidate:
                    seq.pop(0)
        return tuple(result)

    def _namespace(self, binding):
        binding = self._unalias(binding)
        if binding is None:
            return None
        if binding.python_module is not None:
            return self.module(binding.python_module)
        if binding.members is None:
            return None
        table = {}
        for cls in reversed(self._mro(binding) or (binding,)):
            table.update(cls.members)
        return table, tuple(name for name in table if not name.startswith("_"))

    def namespace(self, module, path=""):
        """Return source-known module or class members, not instance guesses."""
        record = self.module(module)
        if not path:
            return record
        for part in path.split("."):
            if record is None or not part:
                return None
            record = self._namespace(record[0].get(part))
        return record

    def attribute(self, module, name):
        path, _, attribute = name.rpartition(".")
        record = self.namespace(module, path)
        if record is not None:
            return record[0].get(attribute)
        return None

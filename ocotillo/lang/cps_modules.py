"""Selective CPS evaluation using the compiler's normal library bindings.

A registry owns each program's source libraries. They contain live CPS
entries and must never replace a stock Python module or its on-disk cache.
"""

from types import FunctionType, ModuleType

from ocotillo import libraries
from ocotillo.lang import cps, ir, python_cps_dynamic as dynamic
from ocotillo.lang.expand import import_spec, source_text
from ocotillo.lang.module import Compiler, InteractionProcedure, _ECHO
from ocotillo.lang.read import SourceReader
from ocotillo.runtime import control_runtime
from ocotillo.runtime.pairs import Pair


class Registry(libraries.Registry):
    def instantiate(self, library):
        name = library.name
        path = library.path
        if name in self.modules:
            return self.modules[name]
        if path is None:
            return super().instantiate(library)
        module = ModuleType(name)
        module.__file__ = str(path)
        env = vars(module)
        env[libraries.REGISTRY] = self
        self.modules[name] = module
        self.loading.add(name)
        try:
            compiler = Compiler(env, filename=str(path))
            with dynamic.foreign_frame():
                evaluate(compiler, path.read_text(encoding="utf-8"), str(path), library=library)
        except BaseException:
            del self.modules[name]
            raise
        finally:
            self.loading.remove(name)
        return module


def attach(compiler, filename, library_path):
    env = compiler.env
    if libraries.REGISTRY not in env:
        registry = Registry()
        registry.configuration = libraries.source_settings(filename, library_path=library_path)
        env[libraries.REGISTRY] = registry
    elif library_path:
        raise ValueError("set library_path on the first persistent evaluation")


def evaluate(compiler, source, filename, *, library=None):
    compiler.filename = filename
    reader = SourceReader(source, filename)
    return evaluate_forms(compiler, reader, list(reader), filename, library=library)


class _LibraryCompiler(Compiler):
    """Retain ordinary units only when the entire library can be cached."""

    def __init__(self, module, path, source_locations):
        super().__init__(vars(module), filename=str(path), qualname=module.__name__,
                         source_locations=source_locations)
        self.output = []

    def _unit(self, node, filename, line, mode):
        unit, value = super()._unit(node, filename, line, mode)
        if self.output is not None:
            self.output.append(unit.python)
        return unit, value


def compile_source_library(module, library, *, source_locations):
    module.__file__ = str(library.path)
    compiler = _LibraryCompiler(module, library.path, source_locations)
    with dynamic.foreign_frame():
        evaluate(compiler, source_text(library.path), module.__file__, library=library)
    if compiler.output is not None:
        return "\n\n".join(compiler.output) + "\n"
    return None


def evaluate_forms(compiler, reader, forms, filename, *, library=None):
    token = libraries.selective_imports.set(True)
    try:
        return _evaluate_forms(compiler, reader, forms, filename, library)
    finally:
        libraries.selective_imports.reset(token)


def _evaluate_forms(compiler, reader, forms, filename, library):
    compiler.filename = filename
    env = compiler.env
    if library is not None:
        if (len(forms) != 1 or not isinstance(forms[0], Pair)
                or getattr(forms[0].car, "name", None) != "define-library" or not isinstance(forms[0].cdr, Pair)
                or (library.declaration is not None
                    and import_spec(forms[0].cdr.car) != library.declaration)):
            raise ImportError(f"expected define-library for {library.name}")
    from ocotillo.runtime.load_runtime import load

    pending = []
    bundled = library is not None and library.path == libraries.bundled_libraries().get(library.name)
    result = None
    exported = False
    for item in compiler._compile(forms, reader, "persistent"):
        node, path, line, locate = item
        if bundled:
            # Preserve ordinary expansion and execution order for runtime
            # libraries, retaining a callable companion for direct procedures.
            exported |= isinstance(node, ir.Exports)
            direct, _ = compiler._unit(node, path, line, "exec")
            exec(direct.code, env)
            _remember(node, env)
        elif (isinstance(node, (ir.Import, ir.DefineSyntax, ir.DefineAlias, ir.Exports))
                or (isinstance(node, ir.Call) and isinstance(node.function, ir.PyRef)
                    and node.function.module == "ocotillo.lang.expand")):
            # Declarations must be installed before expanding subsequent forms.
            if pending and isinstance(node, ir.DefineSyntax) and node.transformer is None:
                # An inert declaration still consumes the preceding result.
                pending.append((ir.Const(None), path, line, locate))
            elif pending:
                _execute(compiler, pending)
                pending = []
            exported |= isinstance(node, ir.Exports)
            compiler._emitter.locate = locate
            unit, _ = compiler._unit(node, path, line, "eval")
            exec(unit.code, env)
            result = None
        else:
            pending.append(item)
            # Loading code can introduce syntax needed by the very next form.
            if any(isinstance(ref, ir.GlobalRef)
                   and isinstance(proc := env.get(ref.name), InteractionProcedure)
                   and proc.func is load.func for ref in cps.children(node)):
                result = _execute(compiler, pending)
                pending = []
    if library is not None and not exported:
        raise ImportError(f"missing exports for {library.name}")
    if pending:
        result = _execute(compiler, pending)
    return result


def _remember(node, env):
    """Retain procedure bodies for callbacks passed by later compilations."""
    if not isinstance(node, ir.Define):
        return
    value = node.value
    proc = env.get(node.name)
    if isinstance(value, ir.Lambda) and not value.keywords and isinstance(proc, FunctionType):
        proc._scheme_cps_body = value
    elif (isinstance(value, ir.Call)
          and cps.internal_control(value.function) is cps.Control.CASE_LAMBDA):
        for clause, body in zip(proc._scheme_clauses, value.arguments[1:], strict=True):
            clause._scheme_cps_body = body


def _refine_calls(node, earlier, env):
    """Recover the normal expander's tail-call proof after delayed emission."""
    for call in cps.children(node):
        if not isinstance(call, ir.Call) or not call.tail:
            continue
        ref = call.function
        if isinstance(ref, ir.GlobalRef) and ref.module is None and ref.name in earlier:
            fn = env.get(ref.name)
            if callable(fn) and not control_runtime.is_trampoline(fn):
                call.tail = False


def _execute(compiler, pending):
    """Select once, then run initializers in source order, exactly once per visit."""
    from ocotillo.lang.python_cps import _compile, _DONE, _drive, _guard_public, _resolver, _select

    env = compiler.env
    keys = []
    definitions = {}
    for node, *_ in pending:
        key = node.name if isinstance(node, ir.Define) else object()
        value = node.value if isinstance(node, ir.Define) else node
        keys.append(key)
        if key in definitions:
            value = ir.Seq([definitions[key], value])
        definitions[key] = value
    local = set(definitions)
    for node in cps.children(tuple(definitions.values())):
        if isinstance(node, ir.SetGlobal):
            if node.module is not None:
                continue
            definitions.setdefault(node.name, ir.Const(None))
    selected = _select(env, definitions, companions=True)
    # A direct higher-order function can need its IR later when a caller
    # supplies a capturing callback. Plain cached Python loses that body.
    if isinstance(compiler, _LibraryCompiler) and (selected or any(
        isinstance(call, ir.Call) and isinstance(call.function, ir.LocalRef)
        and call.function.variable in proc.parameters
        for proc in definitions.values() if isinstance(proc, ir.Lambda)
        for call in cps.children(proc.body)
    )):
        compiler.output = None
    resolve = _resolver(env, local)
    units = [None] * len(pending)
    earlier = set()

    def advance(index):
        result = None
        while index < len(pending):
            node, path, line, locate = pending[index]
            unit = units[index]
            if keys[index] in selected:
                if unit is None:
                    body = [node, ir.Const(None)] if isinstance(node, ir.Define) else [node]
                    plan = cps.lower_program(body, resolve)
                    unit = units[index] = _compile(plan, env, frozenset(), True)

                # An immutable index keeps this suffix reusable across jumps.
                def resume(value, next_index=index + 1):
                    return advance(next_index)

                k = resume if index + 1 < len(pending) else _DONE
                return unit.start, (0, k)
            if unit is None:
                compiler._emitter.locate = locate
                _refine_calls(node, earlier, env)
                direct, _ = compiler._unit(node, path, line, "eval")
                unit = units[index] = direct.code
            exec(unit, env)
            _remember(node, env)
            if isinstance(node, ir.Define) and isinstance(definitions[node.name], ir.Lambda):
                earlier.add(node.name)
            result = env.pop(_ECHO, None)
            index += 1
        return _DONE, (result,)

    result = _drive(advance(0))
    # Install specializations only after a group of plain definitions
    # has finished binding. No initializer runs to construct a fast path.
    if selected and all(isinstance(n, ir.Define) and isinstance(n.value, (ir.Lambda, ir.Const))
                        for n, *_ in pending):
        _guard_public(compiler, definitions, selected)
    return result

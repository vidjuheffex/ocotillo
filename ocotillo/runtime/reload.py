"""In-place revisions of Scheme source libraries on the owning thread."""

import dis
import re
import sys
import weakref
from contextlib import ExitStack, contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from types import CodeType, FunctionType, SimpleNamespace

from ocotillo import libraries, names
from ocotillo.lang.expand import import_spec
from ocotillo.lang.module import EXPORT_TABLE, IMPORT_SETS, _import_plan, publish
from ocotillo.lang.syntax import (
    ENVIRONMENT, EXPORTED_VARIABLES, IMPORTED_CONSTANTS, IMPORTED_HOMES,
    IMPORTED_VALUES, MACROS, MISSING, ModuleEnv,
)
from ocotillo.runtime import control_runtime, cooperative
from ocotillo.runtime.text import string_text

_active = ContextVar("reload_transaction", default=None)
_PROCEDURES = names.PRIVATE + "prepared_procedures"
_metadata = {
    _PROCEDURES, libraries.SOURCE_RECORD,
    ENVIRONMENT, EXPORTED_VARIABLES, IMPORTED_CONSTANTS, IMPORTED_HOMES,
    IMPORTED_VALUES, MACROS, EXPORT_TABLE, IMPORT_SETS, "__scheme_exports__",
    "__scheme_macros__", "_Z_cooperative",
}


def runtime_bindings(module):
    """Return generated global names to retain across source revisions."""
    return frozenset(key for key in vars(module)
                     if key.startswith(names.PRIVATE) and key not in _metadata
                     and not key.startswith(names.KEYWORD_PREFIX))


def missing_bindings(procedure):
    """List unresolved global reads in a direct or cached resumable procedure.

    This inspects code without invoking it. A read on an untaken branch
    may be harmless, and dynamically selected callees are not inspected.
    """
    if control_runtime.is_trampoline(procedure):
        procedure = procedure._scheme_raw
    if type(procedure) is not FunctionType:
        raise TypeError("expected a compiled procedure")
    code = procedure.__code__
    codes = [code]
    entry = cooperative._entries.get(id(code))
    if entry and entry[0]() is code and entry[2] is None:
        codes.append(entry[1])
    return sorted({
        op.argval for body in codes for op in dis.get_instructions(body)
        if op.opname == "LOAD_GLOBAL" and op.argval not in procedure.__globals__
        and op.argval not in procedure.__builtins__
    })


# Limit collection to emitter-owned globals read directly by Python code.
# Hygienic bindings and library homes can also be reached indirectly.
_collectible = re.compile(
    r"_Z_(?:[0-9]+_|live_[0-9]+_|factory_|guard_|(?:symbol|character|number)x?_)"
)


class _CodeTracker:
    """Track individual code identities, including nested and suspended code."""

    def __init__(self, baseline):
        self.baseline = baseline
        self.readers = {}

    def __call__(self, code):
        # Equal code objects from different revisions can die independently.
        for name in code.co_names:
            if name not in self.baseline and _collectible.match(name):
                self.readers.setdefault(name, {})[id(code)] = weakref.ref(code)
        for child in code.co_consts:
            if type(child) is CodeType:
                self(child)

    def sweep(self, env):
        # A guard can otherwise keep its own recursive target alive. Force
        # the identity check down the ordinary call path after rebinding.
        for name in tuple(env):
            if (name.startswith("_Z_guard_")
                    and env.get(name.removeprefix("_Z_guard_"), MISSING) is not env[name]):
                env[name] = MISSING
        self.prune(env, committed=True)

    def prune(self, env, *, committed):
        """Discard dead readers without reclaiming restored globals on rollback."""
        for name, refs in list(self.readers.items()):
            if not committed and name not in env and not name.startswith("_Z_guard_"):
                del self.readers[name]
                continue
            live = {key: ref for key, ref in refs.items() if ref() is not None}
            if live:
                self.readers[name] = live
            elif committed:
                del self.readers[name]
                env.pop(name, None)
            else:
                self.readers[name] = {}


@dataclass
class _Transaction:
    registry: libraries.Registry | None
    failed: bool = False
    revised: set = field(default_factory=set)
    commit: ExitStack = field(default_factory=ExitStack)
    rollback: ExitStack | None = None


def _register(thunk, commit):
    state = _active.get()
    if state is None:
        raise RuntimeError("reload hook requires an active transaction")
    if not callable(thunk):
        raise TypeError("reload hook expects a thunk")
    if commit:
        state.commit.callback(thunk)
    else:
        if state.rollback is None:
            state.rollback = ExitStack()
        state.rollback.callback(thunk)


def reload_on_commit(thunk):
    """Schedule a synchronous action after successful publication."""
    _register(thunk, True)


def reload_on_rollback(thunk):
    """Schedule cleanup after restoration of the original bindings."""
    _register(thunk, False)


def _snapshot(env):
    saved = env.copy()
    for key in (IMPORTED_VALUES, IMPORTED_HOMES, IMPORTED_CONSTANTS, "__scheme_exports__"):
        if key in saved:
            saved[key] = saved[key].copy()
    if MACROS in saved:
        saved[MACROS] = SimpleNamespace(**vars(saved[MACROS]))
    return saved, env[ENVIRONMENT].origins.copy()


@contextmanager
def transaction(registry=None):
    """Restore module bindings and import records if the body raises."""
    loading = registry.loading if registry else libraries._loading
    if loading or _active.get() or (registry and registry.reloading):
        raise RuntimeError("cannot start a transaction during load or reload")
    maps = [libraries._keys, libraries._located] if registry is None else [
        registry.modules, registry.records, registry.resolved, registry.keys, registry.procedures,
    ]
    previous = [(mapping, mapping.copy()) for mapping in maps]
    snapshots = [(m.globals, _snapshot(m.globals)) for m in list(ModuleEnv.instances)
                 if m.globals.get(libraries.REGISTRY) is registry and m.globals.get(ENVIRONMENT) is m]
    loaded = set(sys.modules) if registry is None else set()
    state = _Transaction(registry)
    token = _active.set(state)
    temporary = []
    committed = False
    try:
        yield
        if state.failed:
            raise RuntimeError("a library reload failed inside the transaction")
    except BaseException:
        # Initializers may register cleanup procedures compiled in the failed
        # revision. Restore Scheme bindings first, keeping their private
        # constants until the cleanup stack has unwound.
        revised = {id(vars(module)): module for module in state.revised}
        for env, (saved, origins) in snapshots:
            tracker = saved.get(libraries.CODE_TRACKER)
            if tracker is not None and id(env) in revised:
                # A rejected candidate may have registered fresh literal names.
                # Keep readers of surviving helpers, including newly resumed code.
                tracker.prune(saved, committed=False)
            if state.rollback is not None and id(env) in revised:
                extra = runtime_bindings(revised[id(env)]) - saved.keys() - {libraries.CODE_TRACKER}
                keys = [key for key in extra if not key.startswith("_Z_guard_")]
                temporary.append((env, saved[ENVIRONMENT], keys))
                saved.update((key, env[key]) for key in keys)
            saved[ENVIRONMENT].origins = origins
            # An old callback may have acquired its first resumable entry
            # during initialization. Its code survives a rollback.
            saved.update((k, v) for k, v in env.items() if k.startswith("_Z_guard_"))
            env.clear()
            env.update(saved)
        if registry is None:
            for name in sys.modules.keys() - loaded:
                if isinstance(getattr(sys.modules.get(name), "__loader__", None), libraries._Loader):
                    sys.modules.pop(name, None)
        for mapping, saved in previous:
            mapping.clear()
            mapping.update(saved)
        raise
    else:
        committed = True
        for module in state.revised:
            env = vars(module)
            env[libraries.CODE_TRACKER].sweep(env)
    finally:
        _active.reset(token)
        hooks = state.commit if committed else state.rollback
        try:
            if hooks is not None:
                hooks.close()
        finally:
            for env, original, keys in temporary:
                if env.get(ENVIRONMENT) is original:
                    for key in keys:
                        env.pop(key, None)


@libraries.LibraryProcedure
def call_with_reload_transaction(thunk, *, registry=None):
    """Run a synchronous thunk with one rollback boundary."""
    with transaction(registry):
        return thunk()


@libraries.LibraryProcedure
def reload_library(name, *, registry=None):
    """Reload a Scheme library name in the caller's registry."""
    return recompile(import_spec(name), registry=registry)


@libraries.LibraryProcedure
def reload_library_from_string(name, source, *, registry=None):
    """Use supplied source with the original filename and include directory."""
    return recompile(import_spec(name), registry=registry,
                     source=string_text(source, "reload-library-from-string!"))


def recompile(spec, *, registry=None, source=None):
    """Recompile a loaded source library given its internal import tuple."""
    if not _active.get():
        with transaction(registry):
            return recompile(spec, registry=registry, source=source)
    loading = registry.loading if registry else libraries._loading
    if _active.get().registry is not registry or loading:
        raise RuntimeError("cannot switch registries or reload during initialization")
    if not isinstance(spec, tuple) or not spec or not all(type(p) in (str, int) for p in spec):
        raise ValueError("expected a library name")
    library = registry.find(spec) if registry else libraries.find(spec)
    module = (registry.modules if registry else sys.modules).get(library.name)
    if (module is None or library.path is None or library.name in libraries.bundled_libraries()
            or EXPORT_TABLE not in vars(module)):
        raise ImportError(f"expected a loaded project source library: {spec}")
    loading.add(library.name)
    try:
        _replace(module, library._replace(declaration=spec), registry, source)
    except BaseException:
        _active.get().failed = True
        raise
    finally:
        loading.remove(library.name)


def _replace(module, library, registry, source):
    env = vars(module)
    if libraries.CODE_TRACKER not in env:
        env[libraries.CODE_TRACKER] = _CodeTracker(runtime_bindings(module))
    _active.get().revised.add(module)
    old = env.copy()
    plans = []
    for importer in list(ModuleEnv.instances):
        target = importer.globals
        if target.get(ENVIRONMENT) is not importer:
            continue
        for spec, instance in target.get(IMPORT_SETS, {}).get(library.name, {}).items():
            if instance is module:
                plans.append((target, spec, _import_plan(spec, module, origins=True)[:2]))

    # Keep the dictionary and its executable helpers alive. Old procedures
    # can read the preceding globals until their replacements are installed.
    for key in _metadata:
        env.pop(key, None)
    current = ModuleEnv.of(env)
    current.serial.value = old[ENVIRONMENT].serial.value
    key = libraries._compile(module, library, old["__file__"], write_cache=False, source=source)
    live = (runtime_bindings(module) | _metadata | current.defined.keys()
            | env.get(IMPORTED_VALUES, {}).keys())
    for name in old.keys() - live:
        if name not in {"__name__", "__package__", "__spec__", "__loader__", "__file__",
                        "__cached__", "__doc__", "__builtins__"}:
            env.pop(name, None)
    for name, binding in env[EXPORT_TABLE].items():
        if binding.value() is MISSING:
            raise NameError(f"cannot export unbound identifier: {names.demunge(name)}")
    (registry.keys if registry else libraries._keys)[library.name] = key

    for target, spec, (values, macros) in plans:
        _refresh_imports(target, module, spec, values, macros)


def _refresh_imports(target, module, spec, values, macros):
    """Update existing imports without clobbering later local definitions."""
    new_values, new_macros, _ = _import_plan(spec, module, origins=True)
    imported = target.get(IMPORTED_VALUES, {})
    origins = target[ENVIRONMENT].origins
    homes = target.get(IMPORTED_HOMES, {})
    constants = target.get(IMPORTED_CONSTANTS, set())
    for name, (_, origin) in values.items():
        if (origins.get(name) != origin or name not in imported
                or target.get(name, MISSING) is not imported[name]):
            continue
        homes.pop(name, None)
        constants.discard(name)
        if name in new_values:
            binding, origins[name] = new_values[name]
            target[name] = imported[name] = binding.value()
            if binding.assigned:
                homes[name] = binding
            if binding.constant:
                constants.add(name)
        else:
            del target[name], imported[name], origins[name]
    syntax = vars(target[MACROS])
    for name, previous in macros.items():
        if syntax.get(name) is previous:
            syntax.pop(name)
            if name in new_macros:
                syntax[name] = new_macros[name]
    publish(target)


@libraries.LibraryProcedure
def prepare_procedures(name, *, registry=None):
    """Verify the loaded files and remember their original declaration boundaries."""
    return _procedures(import_spec(name), registry, prepare=True)


@libraries.LibraryProcedure
def revise_procedures(name, *, registry=None):
    """Install compatible procedure bodies and return their Scheme names."""
    return _procedures(import_spec(name), registry, prepare=False)


def _procedures(spec, registry, prepare):
    state = _active.get()
    if state is None:
        with transaction(registry):
            return _procedures(spec, registry, prepare)
    try:
        if state.registry is not registry or (registry.loading if registry else libraries._loading):
            raise RuntimeError("cannot switch registries or revise during initialization")
        return _apply_procedures(spec, registry, prepare, state)
    except BaseException:
        state.failed = True
        raise


def _apply_procedures(spec, registry, prepare, state):
    """Verify one loaded generation, then publish only its changed lambdas."""
    from copy import copy
    from pathlib import Path

    from ocotillo.lang import cps_modules, revisions
    from ocotillo.lang.module import Compiler
    from ocotillo.lang.python_cps_dynamic import foreign_frame
    from ocotillo.runtime.pairs import py_to_list

    library = registry.find(spec) if registry else libraries.find(spec)
    name = library.name
    module = (registry.modules if registry else sys.modules).get(name)
    path = library.path
    if not module or not path or name in libraries.bundled_libraries():
        revisions.refuse("provenance", path, "expected loaded project source library")
    env = vars(module)
    record = registry.records.get(name) if registry else env.get(libraries.SOURCE_RECORD)
    keys = registry.keys if registry else libraries._keys
    if not record or str(path.absolute()) not in record.sources or EXPORT_TABLE not in env:
        revisions.refuse("provenance", path, "missing loaded source record")
    if any(keys.get(dep) != key for dep, (_, key) in record.imports.items()):
        revisions.refuse("dependency", path, "loaded import changed")
    try:
        sources = {file: Path(file).read_text("utf8") for file in record.sources}
    except (OSError, UnicodeError) as exc:
        revisions.refuse("source", path, exc)
    digests = {file: libraries._text_digest(text) for file, text in sources.items()}
    scope = env[ENVIRONMENT]
    current = revisions.plan(path, sources, scope)
    if prepare:
        if record.sources != digests:
            revisions.refuse("stale", path, "prepare before editing the loaded source")
        eligible = current.bindings(scope)
        env[_PROCEDURES] = current, {key: eligible[key] for key in record.procedures
                                     if key in eligible}
        return py_to_list([])
    if _PROCEDURES not in env:
        revisions.refuse("unprepared", path, "prepare this library before editing")
    previous, originals = env[_PROCEDURES]
    changes = current.changes(previous, originals, scope)
    if not changes:
        return py_to_list([])
    pending = revisions.expand_group(scope, changes)
    if libraries.CODE_TRACKER not in env:
        env[libraries.CODE_TRACKER] = _CodeTracker(runtime_bindings(module))
    state.revised.add(module)
    compiler = Compiler(env, filename=str(path), qualname=name, source_locations=True)
    with foreign_frame(initializer=env):
        cps_modules._execute(compiler, pending, None)
    publish(env)
    updated = copy(record)
    updated.sources = digests
    if registry:
        registry.records[name] = updated
    else:
        env[libraries.SOURCE_RECORD] = updated
    keys[name] = libraries._module_key(repr(sorted(digests.items())), updated)
    bindings = originals.copy()
    for proc in changes:
        key = names.munge(proc.symbol.name)
        bindings[key] = env[key]
    env[_PROCEDURES] = current, bindings
    return py_to_list([proc.symbol for proc in changes])

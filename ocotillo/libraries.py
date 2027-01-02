"""Finding, compiling, and caching Scheme libraries.

A library is compiled the first time something imports it, and the Python it
compiles to is kept in a build directory. A later import, in this process or
another, runs that Python again for as long as compiling the library would
make the same: while the compiler, the source file, every file it includes,
and the libraries it imports are the ones it was compiled with.

`find` says which module and source file an import names. The bundled
libraries come first and can't be replaced. Then come the program's own
directories (`library_path`), whose libraries are modules named for them, as
`(world terrain)` is `world_terrain`, so Python can import them by name.
Last come the directories of installed packages (`package_path`), whose
libraries get private module names, so that no package can take the name of
a Python module.

`discover` works those directories out for a program: from the project
around it, which is the nearest directory above it with a `[tool.ocotillo]`
table in `pyproject.toml`, an `Akku.manifest`, or `.akku`, and from the
environment. A process that never calls it gets the project around its
working directory.

An embedded program has a Registry in its module globals. It uses the same
source discovery, compiler and disk cache, but executes each library in a
private module. Python imports and standalone programs use sys.modules.

This module is imported with the package and loads none of the compiler, so
that `_compiler_as_written` can check the compiler's files before they run.
"""

from __future__ import annotations

import importlib
import importlib.metadata
import importlib.util
import json
import marshal
import os
import sys
import threading
import time
from contextlib import contextmanager, suppress
from contextvars import ContextVar
from functools import lru_cache, partial
from hashlib import sha256
from importlib.machinery import SourceFileLoader, SourcelessFileLoader
from collections import namedtuple
from pathlib import Path

from ocotillo import names, package_dir



class Error(Exception):
    """Settings that can't be used or a build that can't be made.

    The command reports one without a traceback.
    """


# What the module name of a library from an installed package starts with.
SOURCE_LIBRARY_PREFIX = "_ocotillo_library_"

# ---------------------------------------------------------------------------
# Where libraries are looked for and where they're cached
# ---------------------------------------------------------------------------


# `library_path` has the directories of the program's own libraries, in the
# order searched, and `package_path` those of installed packages, searched
# after them. `build_dir` is where compiled libraries are kept, and None is
# the user's cache directory. `prebuilt` is a directory of libraries that
# were compiled ahead and are used without being checked.
# Source execution is opt-in: don't read or write generated library caches.
Settings = namedtuple(
    "Settings", "library_path package_path build_dir prebuilt source_libraries",
    defaults=(False,),
)


_settings: Settings | None = None
_UNCHANGED = object()
# For each variable `configure` has written: what it wrote, and what was there.
_exported: dict[str, tuple] = {}


def settings():
    """The settings in use, which are the working directory's until some are chosen."""
    if _settings is None:
        discover()
    return _settings


def configure(
    *, library_path=None, package_path=None, build_dir=_UNCHANGED, prebuilt=_UNCHANGED,
    source_libraries=_UNCHANGED,
):
    """Change the settings given, and tell this process's children of them.

    A child process, or another interpreter in this one, that doesn't choose
    settings of its own then finds the same libraries in the same cache.
    """
    current = _settings or Settings((), (), None, None)
    return _apply(_normalize(
        current, library_path, package_path, build_dir, prebuilt, source_libraries,
    ))


def _apply(chosen):
    global _settings
    _settings = chosen
    exported = {
        "OCOTILLO_LIBRARY_PATH": os.pathsep.join(map(str, chosen.library_path)),
        "OCOTILLO_BUILD_DIR": chosen.build_dir,
        "OCOTILLO_PREBUILT": chosen.prebuilt,
    }
    for name, value in exported.items():
        value = str(value) if value else None
        _exported[name] = (value, _inherited(name))
        if value:
            os.environ[name] = value
        else:
            os.environ.pop(name, None)
    return chosen


def _normalize(current, library_path, package_path, build_dir, prebuilt, source_libraries):
    def directories(paths, unchanged):
        if paths is None:
            return unchanged
        return tuple(dict.fromkeys(Path(path).resolve() for path in paths))

    def directory(path, unchanged):
        if path is _UNCHANGED:
            return unchanged
        return None if path is None else Path(path).resolve()

    chosen = Settings(
        directories(library_path, current.library_path),
        directories(package_path, current.package_path),
        directory(build_dir, current.build_dir),
        directory(prebuilt, current.prebuilt),
        current.source_libraries if source_libraries is _UNCHANGED else source_libraries,
    )
    if chosen.source_libraries and chosen.prebuilt is not None:
        raise Error("source library execution cannot be combined with OCOTILLO_PREBUILT")
    return chosen


def _inherited(name):
    """An environment variable as this process was given it, before `configure` wrote it."""
    value = os.environ.get(name)
    written = _exported.get(name)
    return written[1] if written is not None and written[0] == value else value


def discover(script=None, *, library_path=(), build_dir=None, prebuilt=None,
             source_libraries=False):
    """Choose the settings for a program, or for the working directory without one.

    Its own libraries are looked for in the directories given, beside the
    program, in the project's `library-path`, and in `OCOTILLO_LIBRARY_PATH`.
    Packages come from Akku, `R7RS_PATH`, and installed Python distributions.
    The cache is the
    directory given, `OCOTILLO_BUILD_DIR`, the project's `.scheme-build`, or
    the user's cache directory.
    """
    return _apply(runtime_settings(
        script, library_path=library_path, build_dir=build_dir, prebuilt=prebuilt,
        source_libraries=source_libraries,
    ))


def runtime_settings(script=None, *, library_path=(), build_dir=None, prebuilt=None,
                     source_libraries=False):
    """Discover runtime libraries without configuring the host or its children."""
    roots, packages, project = _search_paths(script, library_path, load_providers=True)
    if build_dir is None:
        build_dir = _inherited("OCOTILLO_BUILD_DIR") or None
    if build_dir is None and project is not None:
        build_dir = project / ".scheme-build"
    return _normalize(
        Settings((), (), None, None), roots, packages, build_dir,
        prebuilt or _inherited("OCOTILLO_PREBUILT") or None, source_libraries,
    )


def _search_paths(script, library_path, *, load_providers, watch=None):
    start = Path(script).resolve().parent if script is not None else Path.cwd()
    project, table = _project(start, watch=watch)
    roots = [*library_path]
    if script is not None:
        roots.append(start)
    roots += [project / entry for entry in table.get("library-path", ())]
    roots += _paths(_inherited("OCOTILLO_LIBRARY_PATH"))

    packages = []
    if active := os.environ.get("AKKU_ENV"):
        installed = Path(active) / ".akku" / "lib"
        if watch is not None:
            watch(installed)
        packages.append(installed)
    else:
        for directory in (start, *start.parents):
            installed = directory / ".akku" / "lib"
            if watch is not None:
                watch(installed)
            if installed.is_dir():
                packages.append(installed)
                break
    packages += _paths(os.environ.get("R7RS_PATH"))

    # The declarative group is shared by runtime and source analysis, and
    # never loads a Python object. Legacy providers remain runtime-only.
    from ocotillo.package_sources import source_directories

    packages.extend(source_directories(watch=watch))
    providers = (importlib.metadata.entry_points(group="ocotillo.library_paths")
                 if load_providers else ())
    for provider in sorted(providers, key=lambda entry: (entry.name, entry.value)):
        try:
            value = provider.load()
            directory = Path(value() if callable(value) else value)
            if not directory.is_absolute() or not directory.is_dir():
                raise ValueError(f"expected an absolute library directory, got {directory}")
        except Exception as exc:
            raise Error(f"invalid library path from {provider.value}: {exc}") from exc
        packages.append(directory)

    return roots, packages, project


def source_settings(script=None, *, library_path=(), watch=None):
    """Library search paths for an editor, including declarative wheel metadata.

    This does not change process-wide library settings or the environment.
    Legacy providers that require executing Python must be added explicitly
    to library_path for source-only analysis.
    """
    roots, packages, _ = _search_paths(script, library_path, load_providers=False, watch=watch)

    def resolved(paths):
        result = []
        for path in paths:
            original = Path(path).absolute()
            target = original.resolve()
            if watch is not None and original != target:
                watch(original)
            result.append(target)
        return tuple(dict.fromkeys(result))

    return Settings(
        resolved(roots), resolved(packages),
        None, None,
    )


def _paths(value):
    return [path for path in (value or "").split(os.pathsep) if path]


def _project(start, *, watch=None):
    """The nearest project directory at or above `start`, and its settings table."""
    for directory in (start, *start.parents):
        if watch is not None:
            for name in ("pyproject.toml", "Akku.manifest", ".akku"):
                watch(directory / name)
        table = _project_table(directory / "pyproject.toml")
        if (
            table is not None
            or (directory / "Akku.manifest").is_file()
            or (directory / ".akku").is_dir()
        ):
            return directory, table or {}
    return None, {}


def _project_table(file):
    """The `[tool.ocotillo]` table of a `pyproject.toml`, or None without one."""
    try:
        text = file.read_text("utf8")
    except OSError:
        return None
    import tomllib

    try:
        table = tomllib.loads(text).get("tool", {}).get("ocotillo")
    except tomllib.TOMLDecodeError as error:
        # A file that doesn't mention Ocotillo is somebody else's to fix.
        if "ocotillo" not in text:
            return None
        raise Error(f"{file}: {error}") from None
    if table is None:
        return None
    if unknown := sorted(set(table) - {"library-path"}):
        raise Error(f"{file}: unknown [tool.ocotillo] setting: {', '.join(unknown)}")
    path = table.get("library-path", [])
    if not isinstance(path, list) or not all(isinstance(entry, str) for entry in path):
        raise Error(f"{file}: [tool.ocotillo] library-path must be a list of directories")
    return table


def build_dir(configuration=None):
    """The directory that compiled libraries are kept in."""
    chosen = (configuration or settings()).build_dir
    if chosen is not None:
        return chosen
    if sys.platform == "darwin":
        caches = Path.home() / "Library" / "Caches"
    elif os.name == "nt":
        caches = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
    else:
        caches = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
    # Every installation shares the directory, so each has its own part of it.
    return caches / "ocotillo" / compiler_signature()[:16]


# ---------------------------------------------------------------------------
# Finding a library's source
# ---------------------------------------------------------------------------


# A library is the Python module `name`. `path` is its source file, or None
# for a module that Python has to find. `declaration` is the library name the
# source has to declare, for a file that was found by that name.
Library = namedtuple("Library", "name path declaration")


_bundled: dict[str, Path] | None = None
# The libraries that imports have found in the directories, by module name.
_located: dict[str, Library] = {}


def bundled_libraries():
    """The source files of the libraries in the package, by module name."""
    global _bundled
    if _bundled is None:
        _bundled = {path.stem: path for path in sorted(package_dir().glob("*/*.sld"))}
    return _bundled


def module_name(spec):
    """The module name of the library `(part ...)`: `(srfi 1)` is `srfi1`."""
    parts = [
        str(part) if type(part) is int else names.demunge(part).replace("-", "_")
        for part in spec
    ]
    if spec[0] == "srfi" and len(spec) >= 2:
        return "_".join(("srfi" + parts[1], *parts[2:]))
    return "_".join(parts)


_MANIFEST = "ocotillo.json"


def _logical_name(spec):
    return tuple(part if type(part) is int else names.demunge(part) for part in spec)


def _prebuilt_names(directory):
    manifest = directory / _MANIFEST
    try:
        stamp = manifest.stat()
    except FileNotFoundError:
        return {}  # Legacy flat prebuilt directory.
    return _read_manifest(manifest, stamp.st_mtime_ns, stamp.st_size)


@lru_cache(maxsize=16)
def _read_manifest(path, mtime, size):
    try:
        data = json.loads(path.read_bytes())
        if data["version"] != 1:
            raise ValueError("unsupported format")
        result = {}
        for item in data["libraries"]:
            name = tuple(item["name"])
            module = item["module"]
            if not name or not module.isidentifier() or name in result:
                raise ValueError("invalid library mapping")
            result[name] = module
        return result
    except (KeyError, ValueError, TypeError, AttributeError) as error:
        raise Error(f"invalid build manifest {path}: {error}") from error


def find(spec, *, configuration=None, watch=None, portable=False):
    """The module and source file of the library that `spec` names.

    In a directory, `(world template-cache)` is `world/template-cache.sld`.
    Among the program's own libraries it can also be the file named for its
    module, `world_template_cache.sld`.
    """
    flat = module_name(spec)
    if (source := bundled_libraries().get(flat)) is not None:
        if watch is not None:
            watch(source)
        return Library(flat, source, None)
    parts = tuple(str(part) if type(part) is int else names.demunge(part) for part in spec)
    if not any(
        not part or part in (".", "..") or "/" in part or "\\" in part or "\x00" in part
        for part in parts
    ):
        chosen = settings() if configuration is None else configuration
        if chosen.prebuilt is not None:
            module = _prebuilt_names(chosen.prebuilt).get(_logical_name(spec))
            if module is not None:
                if _prebuilt_file(chosen.prebuilt, module) is None:
                    raise Error(f"missing prebuilt library {module} in {chosen.prebuilt}")
                library = Library(module, None, tuple(spec))
                if configuration is None:
                    _located[module] = library
                return library
        for private, directories in ((False, chosen.library_path), (True, chosen.package_path)):
            for directory in directories:
                path = directory.joinpath(*parts[:-1], parts[-1] + ".sld")
                declaration = tuple(spec)
                if watch is not None:
                    watch(path)
                if not path.is_file():
                    if private:
                        continue
                    path = directory / f"{flat}.sld"
                    declaration = None
                    if watch is not None:
                        watch(path)
                    if not path.is_file():
                        continue
                path = path.resolve()
                name = flat
                # A library can be named for one of Python's modules, as
                # `(random)` is, and mustn't be imported in its place.
                if private or not flat.isidentifier() or flat in sys.stdlib_module_names:
                    # Normal caches isolate installations. In a distribution
                    # the manifest pins one provider per logical Scheme name.
                    identity = _logical_name(spec) if portable else (parts, str(path))
                    key = sha256(repr(identity).encode()).hexdigest()
                    name = SOURCE_LIBRARY_PREFIX + key
                library = Library(name, path, declaration)
                if configuration is None:
                    _located[name] = library
                return library
    if configuration is None:
        _located.pop(flat, None)
    return Library(flat, None, None)


# Stored in Scheme module globals so a procedure keeps its imports even after
# its Python caller drops the session or starts another one.
REGISTRY = names.PRIVATE + "library_registry"
# Installed lazily by the desktop profiler for newly emitted procedures.
profile_code = ContextVar("profile_code", default=None)
SOURCE_RECORD = names.PRIVATE + "source_record"
CODE_TRACKER = names.PRIVATE + "reload_code_tracker"


def track_code(env, code):
    """Record code dependencies only in modules using in-place reload."""
    if (track := env.get(CODE_TRACKER)) is not None:
        track(code)


class LibraryProcedure(partial):
    """A Python primitive that needs its importing Scheme library registry."""

    def bind(self, registry):
        if self not in registry.procedures:
            registry.procedures[self] = partial(self.func, registry=registry)
        return registry.procedures[self]


class Registry:
    """One embedded program's library instances, independent of sys.modules."""

    def __init__(self, *, outputs=None):
        self.outputs = outputs
        self.configuration = None
        self.modules = {}
        self.procedures = {}
        self.resolved = {}
        self.keys = {}
        self.records = {}
        self.loading = set()
        self.reloading = False

    def retain(self, names):
        """Keep only the named library instances and their resolution metadata."""
        self.modules = {k: v for k, v in self.modules.items() if k in names}
        self.keys = {k: v for k, v in self.keys.items() if k in names}
        self.records = {k: v for k, v in self.records.items() if k in names}
        self.resolved = {k: v for k, v in self.resolved.items() if v.name in names}

    @contextmanager
    def revision(self, keep):
        """Stage replacement modules while retaining the registry bound to primitives."""
        if self.reloading or self.loading:
            raise RuntimeError("cannot reload during a library load or reload")
        previous = self.configuration, self.modules, self.keys, self.records, self.resolved
        self.reloading = True
        try:
            self.retain(keep)
            self.configuration = None
            yield
        except BaseException:
            self.configuration, self.modules, self.keys, self.records, self.resolved = previous
            raise
        finally:
            self.reloading = False

    def find(self, spec):
        """Keep the first loaded instance when later files add search paths."""
        return self.resolved.get(tuple(spec)) or find(
            spec, configuration=self.configuration, portable=self.outputs is not None,
        )

    def import_python(self, name):
        """Resolve a Python import without consulting process-wide Scheme paths."""
        with _python_import():
            module = importlib.import_module(name)
        if isinstance(getattr(module, "__loader__", None), _Loader):
            raise ModuleNotFoundError(f"No library named {name!r}", name=name)
        return module

    def instantiate(self, library):
        """Execute a source or prebuilt library once in this registry."""
        name = library.name
        if name in self.modules:
            return self.modules[name]
        if library.path is None and not _prebuilt(library, self):
            return self.import_python(name)
        spec = _module_spec(library, self.configuration)
        module = importlib.util.module_from_spec(spec)
        vars(module)[REGISTRY] = self
        self.modules[name] = module
        try:
            spec.loader.exec_module(module)
        except BaseException:
            del self.modules[name]
            raise
        return module


def _prebuilt_file(directory, name):
    """Prefer generated source. Only explicit prebuilt directories allow bare bytecode."""
    if directory is None:
        return None
    source = directory / f"{name}.py"
    if source.is_file():
        return source
    bytecode = directory / f"{name}.pyc"
    return bytecode if bytecode.is_file() else None


def _prebuilt(library, registry):
    return _prebuilt_file(registry.configuration.prebuilt, library.name) is not None


selective_imports = ContextVar("selective_imports", default=True)


@contextmanager
def compilation_mode(persistent):
    """Keep transitive library imports in the calling compiler's mode."""
    token = selective_imports.set(persistent)
    try:
        yield
    finally:
        selective_imports.reset(token)


# When a Scheme name falls back to a Python module, the global Scheme
# finders must not select a different project's library.
_python_only = ContextVar("python_only", default=False)


@contextmanager
def _python_import():
    token = _python_only.set(True)
    try:
        yield
    finally:
        _python_only.reset(token)


def module_globals(env, name):
    """Resolve a generated reference in the importing module's registry."""
    registry = env.get(REGISTRY)
    if registry is None:
        return vars(importlib.import_module(name))
    if name in registry.modules:
        return vars(registry.modules[name])
    return vars(registry.import_python(name))


def available(spec, registry=None):
    """Whether an import of the library that `spec` names would find it."""
    found = _available(spec, registry)
    record = _recording.get()
    if record is not None:
        record.available.append([list(spec), found])
    return found


def python_available(name):
    """Check for Python modules independently of the global Scheme finders."""
    with _python_import():
        spec = importlib.util.find_spec(name)
        return spec is not None and not isinstance(spec.loader, _Loader)


def _available(spec, registry=None):
    library = registry.find(spec) if registry else find(spec)
    if library.path is not None:
        return True
    try:
        if registry is not None:
            if library.name in registry.modules or _prebuilt(library, registry):
                return True
            return python_available(library.name)
        return library.name in sys.modules or importlib.util.find_spec(library.name) is not None
    except (ImportError, ValueError):
        return False


def _instance(spec, library, registry):
    if registry is None:
        return importlib.import_module(library.name)
    module = registry.instantiate(library)
    if not loading(module):
        registry.resolved[tuple(spec)] = library
    return module


def load(spec, registry=None):
    """The module of the library that `spec` names, loaded if it wasn't."""
    library = registry.find(spec) if registry else find(spec)
    module = _instance(spec, library, registry)
    record = _recording.get()
    # A module that Python found is a library too when it was compiled from
    # one, and its macros are as much a part of what imports it.
    if record is not None and (library.path is not None or _is_library(module)):
        record.imports[library.name] = [list(spec), _key(module)]
    return module


def _is_library(module):
    return hasattr(module, "__scheme_exports__")


def located():
    """The libraries that imports have found in the directories, by module name."""
    return dict(_located)


def forget():
    """Unload those libraries, so that the next import of one looks for it again."""
    for name in _located:
        sys.modules.pop(name, None)
        _keys.pop(name, None)
    _located.clear()


def loading(module):
    """Whether `module` is a library that is still being loaded."""
    registry = vars(module).get(REGISTRY)
    return module.__name__ in (registry.loading if registry else _loading)


class _Finder:
    """Finds the bundled libraries and those that imports have found.

    It comes before Python's own finders, so these are loaded from the cache
    and checked, also where a directory of `sys.path` has a module of the name.
    """

    def find_spec(self, fullname, path=None, target=None):
        if _python_only.get():
            return None
        library = _located.get(fullname)
        if library is None:
            source = bundled_libraries().get(fullname)
            if source is None:
                return None
            library = Library(fullname, source, None)
        return _module_spec(library)


class _ProjectFinder:
    """Finds one of the program's own libraries by its module name.

    This is for Python's `import`, which has no library name to look for. It
    comes after Python's own finders, so it's asked only for a module that
    nothing else has.
    """

    def find_spec(self, fullname, path=None, target=None):
        if _python_only.get():
            return None
        if not fullname.isidentifier() or fullname.startswith("_"):
            return None
        chosen = settings()
        for directory in chosen.library_path:
            declaration = _named(directory, fullname, ())
            if declaration is not None:
                library = find(declaration)
                if library.name == fullname and library.path is not None:
                    return _module_spec(library)
            source = directory / f"{fullname}.sld"
            if source.is_file():
                return _module_spec(Library(fullname, source.resolve(), None))
        if _prebuilt_file(chosen.prebuilt, fullname) is not None:
            return _module_spec(Library(fullname, None, None))
        return None


def _named(directory, name, parts):
    """The name of the library under `directory` whose module is `name`, if one is.

    Its file is `world/template-cache.sld` for `world_template_cache`, so
    the name doesn't say where. This looks in each directory whose own name
    the module's name starts with. A file in `directory` itself is left to
    the caller: `world_game.sld` there can as well be `(world game)`.
    """
    try:
        entries = sorted(os.scandir(directory), key=lambda entry: entry.name)
    except OSError:
        return None
    for entry in entries:
        stem, dot, suffix = entry.name.rpartition(".")
        if dot and suffix == "sld":
            spec = (*parts, _part(stem))
            if parts and module_name(spec) == name and entry.is_file():
                return spec
        elif not dot and name.startswith(module_name((*parts, _part(entry.name)))):
            if entry.is_dir() and (spec := _named(entry.path, name, (*parts, _part(entry.name)))):
                return spec
    return None


def _part(text):
    """The part of a library name that a file or directory is named for."""
    return int(text) if text.isdecimal() else names.munge_symbol(text)


class _Loader:
    def __init__(self, library):
        self.library = library
        self.locations = {}

    def create_module(self, spec):
        return None

    def exec_module(self, module):
        _load(module, self.library)


def cached_location(frame):
    """Find the Scheme definition behind a cached library frame, if known."""
    loader = frame.f_globals.get("__loader__")
    if not isinstance(loader, _Loader):
        return None
    outer = frame.f_code.co_qualname.split(".<locals>.", 1)[0]
    return loader.locations.get(outer, (loader.library.path, None))


def _module_spec(library, configuration=None):
    chosen = configuration or settings()
    if chosen.source_libraries:
        if library.path is None:
            raise ImportError(f"no Scheme source for {library.name}", name=library.name)
        return importlib.util.spec_from_file_location(
            library.name, library.path, loader=_Loader(library),
        )
    file = _prebuilt_file(chosen.prebuilt, library.name)
    if file is None:
        file = build_dir(chosen) / f"{library.name}.py"
    return importlib.util.spec_from_file_location(library.name, file, loader=_Loader(library))


def install():
    """Let Python's `import` find Scheme libraries."""
    # Listing them imports modules, which the finder can't be asked for yet.
    bundled_libraries()
    sys.meta_path.insert(0, _Finder())
    sys.meta_path.append(_ProjectFinder())


# ---------------------------------------------------------------------------
# Loading a library: from the cache, or by compiling it
# ---------------------------------------------------------------------------


class _Record:
    """What compiling one module read: its sources' digests and its libraries' keys."""

    __slots__ = ("sources", "imports", "available", "locations", "procedures")

    def __init__(self):
        self.locations = {}
        self.sources = {}
        self.procedures = ()
        self.imports = {}
        # What `cond-expand` was told of each library it asked about.
        self.available = []

    @classmethod
    def from_manifest(cls, entry):
        """Reconstruct the same source and import data as a fresh compilation."""
        record = cls()
        record.locations = entry.get("locations", {})
        record.sources = entry["sources"]
        record.procedures = entry.get("procedures", ())
        record.imports = entry["imports"]
        record.available = entry["available"]
        return record

    def changed(self, registry):
        """Check file contents and library feature tests without running any code."""
        for path, digest in self.sources.items():
            try:
                if _text_digest(Path(path).read_text("utf8")) != digest:
                    return True
            except (OSError, UnicodeError):
                return True
        return any(_available(tuple(spec), registry) != found for spec, found in self.available)


# The record of the module being compiled.
_recording: ContextVar[_Record | None] = ContextVar("recording", default=None)
# The names of the modules being loaded.
_loading: set[str] = set()
# The key of each module loaded: a digest of its Python and of its libraries'
# keys. A library with a macro from one of them compiles as it did for as
# long as the key is the same.
_keys: dict[str, str] = {}


@contextmanager
def recording(record=_UNCHANGED):
    """Note the files read and the libraries imported while a module is compiled."""
    record = _Record() if record is _UNCHANGED else record
    token = _recording.set(record)
    try:
        yield record
    finally:
        _recording.reset(token)


def note_procedures(names):
    """Keep proof of unique, direct procedure definitions across cache hits."""
    record = _recording.get()
    if record is not None:
        record.procedures = sorted(names)


def note_source(path, text):
    """Note that the module being compiled read a source file."""
    record = _recording.get()
    if record is not None:
        record.sources[str(Path(path).absolute())] = _text_digest(text)


def _text_digest(text):
    return sha256(text.encode("utf8")).hexdigest()


def _manifest(file):
    """Where the record of what `file` was compiled from is kept."""
    return file.parent / ".manifest" / f"{file.stem}.json"


def _load(module, library):
    """Run a library in its module: its cached Python, or its source compiled now."""
    name = module.__name__
    file = Path(module.__spec__.origin)
    registry = vars(module).get(REGISTRY)
    chosen = registry.configuration if registry else settings()
    keys = registry.keys if registry else _keys
    loading = registry.loading if registry else _loading
    loading.add(name)
    try:
        if chosen.source_libraries:
            keys[name] = _compile(module, library, file, write_cache=False)
            return
        if file.parent == chosen.prebuilt:
            record = _Record() if registry else None
            _run(module, file, record=record)
            if registry:
                registry.records[name] = record
            return
        if library.path is None:
            raise ImportError(f"{name} is no longer in {file.parent}", name=name)
        cached = _current(library, file, registry)
        if cached is None:
            with _build_lock(file):
                # Another process may have compiled it while this one waited.
                cached = _current(library, file, registry)
                if cached is None:
                    keys[name] = _compile(module, library, file)
                    return
        key, output, record = cached
        # Keep the validated source map with the code even if another process
        # replaces the cache before an exception reaches the CLI.
        module.__spec__.loader.locations = record.locations
        _run(module, file, output if registry else None, locations=record.locations)
        keys[name] = key
        if registry is not None:
            registry.records[name] = record
            if registry.outputs is not None:
                registry.outputs[name] = output
    finally:
        loading.discard(name)


@lru_cache(maxsize=128)
def _embedded_code(filename, output):
    """Share compiled Python without retaining any session's globals."""
    return compile(output, filename, "exec", dont_inherit=True)


def _run(module, file, output=None, *, record=None, locations=None):
    if output is None:
        loader = SourcelessFileLoader if file.suffix == ".pyc" else SourceFileLoader
        code = loader(module.__name__, str(file)).get_code(module.__name__)
    else:
        # Another session with different dependencies may replace this
        # cache file. Execute exactly the bytes that passed validation.
        code = _embedded_code(str(file), output)
    # What the module reads as it runs is none of the business of a module
    # that is being compiled and imports it.
    if (observe := profile_code.get()) is not None:
        observe(code, None, file, None, "cached", locations=locations)
    with recording(record):
        exec(code, vars(module))


def _current(library, file, registry=None):
    """The cache key, validated Python bytes and inputs, or None on a miss."""
    try:
        entry = json.loads(_manifest(file).read_bytes())
        if entry["compiler"] != compiler_signature() or entry["source"] != str(library.path):
            return None
        record = _Record.from_manifest(entry)
        if record.changed(registry):
            return None
        output = file.read_bytes()
        if entry["selective"] != selective_imports.get():
            return None
        if sha256(output).hexdigest() != entry["output"]:
            return None
        dependencies = []
        for name, (spec, key) in record.imports.items():
            dependency = registry.find(spec) if registry else find(tuple(spec))
            if key is None or dependency.name != name:
                return None
            dependencies.append((spec, dependency, key))
        if not isinstance(entry["key"], str):
            return None
    except (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError):
        return None

    # Initializers can have side effects. An exception from one must reach
    # the caller immediately, since a cache miss would execute it again.
    for spec, dependency, key in dependencies:
        if _key(_instance(spec, dependency, registry)) != key:
            return None
    return entry["key"], output, record


def _key(module):
    """The key of a loaded module, or None for one whose Python can't be read.

    A module that this loader didn't compile or check has the key that the
    cache has for its file, where Python loaded it from there itself. One
    that was compiled ahead has a digest of its file for a key.
    """
    registry = vars(module).get(REGISTRY)
    keys = registry.keys if registry else _keys
    if module.__name__ in keys:
        return keys[module.__name__]
    key = None
    with suppress(Exception):
        file = Path(module.__file__)
        key = sha256(file.read_bytes()).hexdigest()
        entry = json.loads(_manifest(file).read_bytes())
        if entry["output"] == key:
            key = entry["key"]
    return key


def _compile(module, library, file, *, write_cache=True, source=None):
    # This comes first: it has to see the compiler's files before they're loaded.
    cache = write_cache and source is None and _compiler_as_written()
    from ocotillo.lang.module import compile_library

    with recording() as record:
        python = compile_library(
            module, library.path, library.declaration, source_locations=not write_cache,
            source=source, locations=record.locations if cache else None,
        )
    if cache:
        # Where the cache can't be written, the library is compiled on each run.
        with suppress(OSError):
            store(file, library.path, python, record, manifest=True,
                  selective=selective_imports.get())
    vars(module)["__file__"] = str(file)
    registry = vars(module).get(REGISTRY)
    if registry is not None:
        registry.records[module.__name__] = record
        if registry.outputs is not None:
            registry.outputs[module.__name__] = python.encode("utf8")
    elif not write_cache:
        # Source-mode hosts have no session registry to verify edits against.
        vars(module)[SOURCE_RECORD] = record
    return _module_key(python, record)


def _module_key(python, record):
    output = sha256(python.encode("utf8")).hexdigest()
    return sha256(json.dumps([output, record.imports, record.available]).encode()).hexdigest()


def store(file, source, python, record, *, manifest, selective=False):
    """Write a module's Python to `file`, and with `manifest` what it was compiled from.

    Returns the module's key.
    """
    data = python.encode("utf8")
    key = _module_key(python, record)
    _replace(file, data)
    if manifest and _compiler_as_written():
        entry = {
            "compiler": compiler_signature(),
            "selective": selective,
            "source": str(source),
            "sources": record.sources,
            "procedures": record.procedures,
            "locations": record.locations,
            "output": sha256(data).hexdigest(),
            "imports": record.imports,
            "available": record.available,
            "key": key,
        }
        _replace(_manifest(file), json.dumps(entry).encode())
    return key


def note_transpiled(name, file, source, python, record):
    """Write the Python of a module that was compiled outside an import."""
    _keys[name] = store(file, source, python, record, manifest=file.parent == build_dir(),
                        selective=True)


def _replace(file, data):
    """Put `data` in `file` all at once, so that nothing reads a part of it."""
    try:
        if file.read_bytes() == data:
            return
        previous = int(file.stat().st_mtime)
    except OSError:
        previous = None
    file.parent.mkdir(parents=True, exist_ok=True)
    staged = file.with_name(f".{file.name}.{os.getpid()}.{threading.get_ident()}")
    try:
        staged.write_bytes(data)
        # Python takes a compiled file for current when its source has the
        # size and the date, in whole seconds, that it was compiled from. Two
        # edits of one size in one second still have to differ.
        if previous is not None and int(staged.stat().st_mtime) <= previous:
            os.utime(staged, (previous + 1, previous + 1))
        staged.replace(file)
    except BaseException:
        staged.unlink(missing_ok=True)
        raise


# How many seconds to wait for another process that is compiling a library.
_LOCK_WAIT = 60


@contextmanager
def _build_lock(file):
    """Wait for another process that is compiling the library of `file`.

    Whoever gets the lock looks again for what the other compiled. The lock
    saves work and isn't needed to be right, since files are replaced whole
    and checked when read. So the wait ends after a while, as it must when
    the other process is itself waiting for this one, and a platform without
    locks does without.
    """
    try:
        _manifest(file).parent.mkdir(parents=True, exist_ok=True)
        lock = _manifest(file).with_suffix(".lock").open("a+b")
    except OSError:
        yield
        return
    with lock:  # Closing the file releases the lock.
        try:
            if os.name == "nt":
                import msvcrt

                def acquire():
                    lock.seek(0)
                    msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                def acquire():
                    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except ImportError:
            acquire = None
        deadline = time.monotonic() + _LOCK_WAIT
        while acquire is not None:
            try:
                acquire()
                break
            except OSError as error:
                busy = isinstance(error, (BlockingIOError, PermissionError))
                if not busy or time.monotonic() > deadline:
                    break
            time.sleep(0.01)
        yield


# ---------------------------------------------------------------------------
# The compiler's identity
# ---------------------------------------------------------------------------

_signature: str | None = None
_as_written: bool | None = None


def _compiler_files():
    for directory, children, files in package_dir().walk():
        children[:] = sorted(
            name for name in children if (directory / name / "__init__.py").is_file()
        )
        for name in sorted(files):
            if name.endswith(".py"):
                yield directory / name


def compiler_signature():
    """A fingerprint of the compiler, the runtime, and the Python they run on."""
    global _signature
    if _signature is None:
        import platform

        config = (sys.version, sys.platform, platform.machine(), sys.flags.optimize)
        digest = sha256(repr(config).encode())
        for path in _compiler_files():
            digest.update(str(path).encode())
            digest.update(sha256(path.read_bytes()).digest())
        _signature = digest.hexdigest()
    return _signature


def _compiler_as_written():
    """Whether this process runs the compiler that its source files hold.

    Python runs a file's compiled copy when the source still has the size
    and the date, to the second, that the copy was made from. After an edit
    that keeps both, the old compiler would run, and what it compiled would
    be cached as the work of the new one. So before the first library is
    cached, each compiled copy that is older than its source is compared with
    the source. A stale one is deleted, and if its module was already
    loaded, this process caches nothing.
    """
    global _as_written
    if _as_written is None:
        _as_written = True
        package = package_dir()
        for path in _compiler_files():
            try:
                copy = Path(importlib.util.cache_from_source(str(path)))
                compiled = copy.read_bytes()
                source = path.stat()
                if max(source.st_mtime_ns, source.st_ctime_ns) < copy.stat().st_mtime_ns:
                    continue
                text = path.read_bytes()
            except (OSError, NotImplementedError):
                continue
            if compiled[:4] != importlib.util.MAGIC_NUMBER:
                continue
            if int.from_bytes(compiled[4:8], "little") & 1:
                same = compiled[8:16] == importlib.util.source_hash(text)
            elif (
                int.from_bytes(compiled[8:12], "little") != int(source.st_mtime) & 0xFFFFFFFF
                or int.from_bytes(compiled[12:16], "little") != source.st_size & 0xFFFFFFFF
            ):
                continue  # Python doesn't take this copy for current either.
            else:
                try:
                    code = marshal.loads(compiled[16:])
                except (EOFError, ValueError, TypeError):
                    code = None
                same = code == compile(text, str(path), "exec", dont_inherit=True)
            with suppress(OSError):
                if same:
                    os.utime(copy)  # It needn't be compared again.
                else:
                    copy.unlink()
            parts = path.relative_to(package.parent).with_suffix("").parts
            if not same and ".".join(parts).removesuffix(".__init__") in sys.modules:
                _as_written = False
    return _as_written


# ---------------------------------------------------------------------------
# Compiling ahead
# ---------------------------------------------------------------------------


def build(entries, output):
    """Compile the transitive Scheme dependencies and the program entries.

    Expansion executes imported libraries and compile-time syntax, never the
    program body. Each build gets its own module instances so earlier source
    imports cannot leak path-specific names into the generated Python.
    """
    with compilation_mode(True):
        return _build(entries, Path(output).resolve())


def _build(entries, output):
    from ocotillo.lang.module import entry_libraries

    # Keep exactly the bytes compiled or validated for this build. Another
    # project sharing the cache can replace a module before we finish.
    registry = Registry(outputs={})
    registry.configuration = settings()._replace(prebuilt=None, source_libraries=False)
    programs = []
    pending = []
    for entry in entries:
        entry = Path(entry).resolve(strict=True)
        program = True
        for spec, declared in entry_libraries(entry):
            if declared:
                program = False
                if registry.find(spec).path != entry:
                    raise Error(
                        f"{entry} isn't where an import of the library it defines would find it"
                    )
            pending.append(spec)
        if program:
            programs.append(entry)

    files = {}
    launchers = []
    for index, entry in enumerate(programs):
        filename = "__main__.py" if index == 0 else f"_ocotillo_entry_{index}.py"
        with recording() as record:
            files[filename] = _program(entry, registry)
        pending.extend(spec for spec, key in record.imports.values())
        launchers.append({"source": entry.name, "file": filename})

    modules = {}
    while pending:
        spec = tuple(pending.pop())
        library = registry.find(spec)
        if library.path is None:
            continue
        name = _logical_name(spec)
        if library.name in modules:
            if modules[library.name] != name:
                raise Error(f"module name collision for {name} and {modules[library.name]}")
            continue
        modules[library.name] = name
        load(spec, registry)
        filename = f"{library.name}.py"
        if filename in files:
            raise Error(f"library conflicts with program launcher {filename}")
        files[filename] = registry.outputs[library.name]
        pending.extend(spec for spec, key in registry.records[library.name].imports.values())

    manifest = {"version": 1, "programs": launchers, "libraries": [
        {"name": name, "module": module} for module, name in sorted(modules.items())
    ]}
    files[_MANIFEST] = (json.dumps(manifest, indent=2) + "\n").encode()
    for filename, data in files.items():
        _replace(output / filename, data)
    return sorted(output / filename for filename in files)


def _program(entry, registry):
    from textwrap import indent

    from ocotillo.lang.cps_modules import emit_forms
    from ocotillo.lang.module import Compiler
    from ocotillo.lang.read import SourceReader

    env = {"__name__": "__main__", "__file__": str(entry), REGISTRY: registry}
    compiler = Compiler(env, filename=str(entry))
    reader = SourceReader(entry.read_text(encoding="utf8"), str(entry))
    sys.path.insert(0, str(entry.parent))
    try:
        body = emit_forms(compiler, reader, list(reader), run=False)
    finally:
        sys.path.pop(0)
    launcher = (
        "if __name__ == '__main__':\n"
        "    from ocotillo.cli import running_prebuilt as _Z_running_prebuilt\n"
        f"    with _Z_running_prebuilt(__file__, {entry.name!r}):\n"
        + indent(body or "pass\n", "        ")
    )
    compile(launcher, entry.name, "exec")
    return launcher.encode()


def bundled_in_dependency_order():
    """The bundled libraries' sources, each after the bundled libraries it imports."""
    from ocotillo.lang.module import entry_libraries

    bundled = bundled_libraries()
    ordered = {}

    def visit(name):
        if name not in ordered and name in bundled:
            ordered[name] = None  # A library that imports itself ends here.
            for spec, declared in entry_libraries(bundled[name]):
                if not declared:
                    visit(module_name(spec))
            del ordered[name]
            ordered[name] = bundled[name]

    for name in bundled:
        visit(name)
    return tuple(ordered.values())

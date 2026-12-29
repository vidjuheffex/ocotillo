"""Run Scheme in a Python host with independent top levels and libraries."""

from contextlib import contextmanager
from copy import copy
from dataclasses import dataclass
from pathlib import Path

from ocotillo import libraries, names
from ocotillo.lang.module import Compiler
from ocotillo.lang.syntax import IMPORTED_VALUES, MACROS, MISSING


@dataclass
class _Program:
    """One successful load. Inline filenames are locations, never files to reread."""

    filename: str | None
    source: str | None
    record: libraries._Record
    bindings: dict


class Session:
    """A persistent Scheme environment with its own library instances.

    Args:
        library_path: Directories to search before sibling and project libraries.
        import_base: Start with the bindings of (scheme base).
        persistent: Allow saved Scheme continuations to resume after return.
    """

    def __init__(self, *, library_path=(), import_base=True, persistent=True):
        self._paths = tuple(Path(path).resolve() for path in library_path)
        self._persistent = persistent
        self._registry = libraries.Registry()
        self._start()
        if import_base:
            self.load(source="(import (scheme base))")

    def _start(self):
        self._programs = []
        # Keep host assignments in order relative to each program load.
        self._bindings = {}
        self._compiler = Compiler({"__name__": "__main__", libraries.REGISTRY: self._registry})

    def __getitem__(self, name):
        """Read a value using its Scheme spelling, following imports and aliases."""
        key = names.munge(name)
        module = self._compiler.module
        if key in module.macros or key in (MACROS, "__builtins__"):
            raise KeyError(name)
        alias = module.binding_aliases.get(key)
        if alias is not None:
            module, key = alias.module, alias.name
        home = module.home(key)
        value = home.value() if home else module.globals.get(key, MISSING)
        if value is MISSING:
            raise KeyError(name)
        return value

    def __setitem__(self, name, value):
        """Bind a Python object locally. Imported names and syntax are read-only."""
        key = names.munge(name)
        module = self._compiler.module
        if (
            key in module.origins or key in module.macros or key in module.binding_aliases
            or key in (MACROS, "__builtins__", "__name__", "__file__")
        ):
            raise KeyError(name)
        module.globals[key] = value
        self._bindings[name] = value

    def load(self, path=None, *, source=None, filename=None):
        """Execute a file or inline program and remember it for reload."""
        if (path is None) == (source is None) or (path is not None and filename is not None):
            raise TypeError("supply either path or source= with an optional filename=")
        if path is not None:
            filename = Path(path).resolve(strict=True)
        if filename is not None:
            filename = str(filename)
        with libraries.recording() as record:
            if path is not None:
                text = Path(filename).read_text(encoding="utf-8")
                libraries.note_source(filename, text)
            else:
                text = source
            self.eval(text, filename=filename)
        self._programs.append(_Program(filename, source, record, self._bindings))
        self._bindings = {}

    def _imports(self):
        """Walk each program's transitive imports once, dependencies first."""
        seen = set()

        def visit(record):
            for name, (spec, _) in record.imports.items():
                if name in seen:
                    continue
                seen.add(name)
                child = self._registry.records.get(name)
                if child is not None:
                    yield from visit(child)
                yield name, tuple(spec), child

        for program in self._programs:
            yield program, tuple(visit(program.record))

    def dependencies(self):
        """Return absolute source paths to watch, including transitive includes."""
        paths = set()
        bundled = libraries.bundled_libraries()
        for program, imports in self._imports():
            paths.update(program.record.sources)
            for name, _, record in imports:
                if record is not None and name not in bundled:
                    paths.update(record.sources)
        return tuple(sorted(map(Path, paths)))

    def _changes(self):
        """Resolve each name at its first import, before pinning any old instances."""
        probe = libraries.Registry()
        changed = set()
        keep = set()
        edited = False
        for program, imports in self._imports():
            if program.filename is not None or probe.configuration is None:
                probe.configuration = libraries.runtime_settings(
                    program.filename, library_path=self._paths,
                )
            for name, spec, record in imports:
                library = probe.find(spec)
                probe.resolved[spec] = library
                if library != self._registry.resolved.get(spec) or (
                    record is not None and (
                        changed.intersection(record.imports) or record.changed(probe)
                    )
                ):
                    changed.add(name)
                else:
                    keep.add(name)
            if program.record.changed(probe):
                edited = True
        return edited or bool(changed), keep

    @contextmanager
    def _revision(self, keep):
        """Restore assignments into reused libraries if the candidate fails."""
        registry = self._registry
        with registry.revision(keep):
            # Keep object identity. Only bindings and publication tables are
            # reversible, not changes inside arbitrary objects or closures.
            saved = []
            for env in [self._compiler.env, *(vars(m) for m in registry.modules.values())]:
                saved.append((env, env.copy()))
                for key in (IMPORTED_VALUES, "__scheme_exports__"):
                    if isinstance(env.get(key), dict):
                        saved.append((env[key], env[key].copy()))
            try:
                yield
            except BaseException:
                for table, original in saved:
                    table.clear()
                    table.update(original)
                raise

    def _replay(self):
        candidate = copy(self)
        candidate._start()
        for program in self._programs:
            for name, value in program.bindings.items():
                candidate[name] = value
            if program.source is None:
                candidate.load(program.filename)
            else:
                candidate.load(source=program.source, filename=program.filename)
        for name, value in self._bindings.items():
            candidate[name] = value
        return candidate

    def reload(self, *, force=False, validate=None):
        """Rebuild loaded programs and replace the top level on success.

        Args:
            force: Reevaluate the programs even when their inputs are unchanged.
            validate: Optional callable receiving the candidate session before
                commit. Raise an exception to reject the new revision.

        Returns:
            True if a new revision was installed. False if nothing changed.

        The caller owns side effects in Python and in reused library state.
        Interactive eval calls are never replayed.
        """
        if self._registry.reloading:
            raise RuntimeError("cannot nest session reloads")
        if not self._programs:
            return False
        edited, keep = self._changes()
        if not (edited or force):
            return False

        with self._revision(keep):
            candidate = self._replay()
            # Drop old branches that the new revision no longer imports.
            used = {name for _, imports in candidate._imports() for name, _, _ in imports}
            self._registry.retain(used)
            if validate is not None:
                validate(candidate)
        self._compiler = candidate._compiler
        self._programs = candidate._programs
        self._bindings = candidate._bindings
        return True

    def eval(self, source, *, filename=None):
        """Evaluate forms in order, returning the last result or None for a declaration."""
        if filename is not None or self._registry.configuration is None:
            self._registry.configuration = libraries.runtime_settings(
                filename, library_path=self._paths,
            )
        if filename is not None:
            self._compiler.env["__file__"] = str(filename)
        return self._compiler.evaluate_source(
            source, str(filename) if filename else "<eval>", persistent=self._persistent,
        )


def load(path=None, *, source=None, filename=None, library_path=(), persistent=True):
    """Load a Scheme program with explicit imports in a fresh session.

    Supply either a path or source text. For inline text, filename identifies
    the source for diagnostics, relative includes and library discovery.
    """
    session = Session(library_path=library_path, import_base=False, persistent=persistent)
    session.load(path, source=source, filename=filename)
    return session


def eval(source, *, filename=None, library_path=(), persistent=True):
    """Evaluate Scheme text in a fresh session with (scheme base) available."""
    return Session(library_path=library_path, persistent=persistent).eval(source, filename=filename)

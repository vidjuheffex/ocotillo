"""Run Scheme in a Python host with independent top levels and libraries."""

from pathlib import Path

from ocotillo import libraries, names
from ocotillo.lang.module import Session as Compiler
from ocotillo.lang.syntax import MACROS, MISSING


class Session:
    """A persistent Scheme environment with its own library instances.

    Args:
        library_path: Directories to search before sibling and project libraries.
        import_base: Start with the bindings of (scheme base).
    """

    def __init__(self, *, library_path=(), import_base=True):
        self._paths = tuple(Path(path).resolve() for path in library_path)
        self._registry = libraries.Registry()
        self._compiler = Compiler({"__name__": "__main__", libraries.REGISTRY: self._registry})
        if import_base:
            self.eval("(import (scheme base))")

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

    def load(self, path):
        """Execute a UTF-8 file in this session, retaining previous bindings."""
        path = Path(path).resolve(strict=True)
        self.eval(path.read_text(encoding="utf-8"), filename=path)

    def eval(self, source, *, filename=None):
        """Evaluate forms in order, returning the last result or None for a declaration."""
        if filename is not None or self._registry.configuration is None:
            self._registry.configuration = libraries.runtime_settings(
                filename, library_path=self._paths,
            )
        if filename is not None:
            self._compiler.env["__file__"] = str(filename)
        return self._compiler.evaluate_source(source, str(filename) if filename else "<eval>")


def load(path=None, *, source=None, filename=None, library_path=()):
    """Load a Scheme program with explicit imports in a fresh session.

    Supply either a path or source text. For inline text, filename identifies
    the source for diagnostics, relative includes and library discovery.
    """
    if (path is None) == (source is None) or (path is not None and filename is not None):
        raise TypeError("supply either path or source= with an optional filename=")
    session = Session(library_path=library_path, import_base=False)
    if path is None:
        session.eval(source, filename=filename)
    else:
        session.load(path)
    return session


def eval(source, *, filename=None, library_path=()):
    """Evaluate Scheme text in a fresh session with (scheme base) available."""
    return Session(library_path=library_path).eval(source, filename=filename)

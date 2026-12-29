"""Compile trusted Scheme source to standalone ECMAScript modules."""

from pathlib import Path


class JavaScriptCompileError(Exception):
    """The JavaScript target could not compile the supplied Scheme source."""


def compile_javascript(source, *, exports=(), libraries=None, library_path=(), filename=None):
    """Return an ES module without evaluating the program's initializers.

    The default export is the final expression (undefined for a definitions-only
    program). Named exports select top-level definitions by their Scheme spelling.
    Exported procedures accept the target's Scheme value representations; no
    automatic JavaScript FFI conversions are performed. Explicit native imports
    are emitted as ES module dependencies.
    """
    from ocotillo.lang.javascript import _program
    from ocotillo.lang.javascript_control import NeedsContinuations
    from ocotillo.libraries import Error as LibraryError

    if isinstance(exports, str):
        raise JavaScriptCompileError("exports must be a sequence of Scheme names, not a string")
    exports = tuple(exports)
    if any(not isinstance(name, str) or not name or name == "default" for name in exports):
        raise JavaScriptCompileError("named exports must be nonempty strings other than 'default'")
    if len(set(exports)) != len(exports):
        raise JavaScriptCompileError("duplicate JavaScript export")
    try:
        try:
            return _program(source, libraries, library_path, filename, False, exports)
        except NeedsContinuations:
            return _program(source, libraries, library_path, filename, True, exports)
    except (NotImplementedError, ImportError, SyntaxError, LibraryError) as error:
        raise JavaScriptCompileError(
            f"{filename or '<javascript>'}: JavaScript target: {error}"
        ) from error


def build_javascript(entry, output, *, exports=(), library_path=()):
    """Compile a program and its imports into a single .mjs or .js file."""
    entry, output = Path(entry).resolve(strict=True), Path(output)
    if output.suffix not in (".mjs", ".js"):
        raise JavaScriptCompileError("JavaScript output must be a .mjs or .js file")
    code = compile_javascript(
        entry.read_text(encoding="utf-8"), exports=exports,
        library_path=library_path, filename=entry,
    )
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(code, encoding="utf-8")
    return output

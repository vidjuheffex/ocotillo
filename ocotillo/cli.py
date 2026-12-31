"""The `ocotillo` command, and the functions it calls.

    ocotillo                          start the REPL
    ocotillo FILE [ARG ...]           run a program
    ocotillo docs -s SRC -o DIR      generate an API reference
    ocotillo build ENTRY ... -o DIR   compile ahead what programs import
    ocotillo lsp                     start the language server
    ocotillo dap                     start the debug adapter (requires debugpy)
"""

from __future__ import annotations

import argparse
import sys
from contextlib import contextmanager, nullcontext
from pathlib import Path

from ocotillo import __version__, libraries


def run(path, argv=None, *, library_path=(), build_dir=None, prebuilt=None,
        source_libraries=False):
    """Run the Scheme program in a file as `__main__`.

    `argv` is the rest of the program's command line, after its own name. Its
    libraries are looked for beside it and in the project around it, after
    the directories of `library_path`. They're compiled into `build_dir`, or
    into the project's `.scheme-build` or the user's cache directory. With
    `prebuilt`, they're loaded from that directory as `ocotillo build` left
    them, without a look at their sources.
    With source_libraries, compile libraries directly from source without reading
    or writing their generated Python caches, retaining Scheme code locations.
    """
    from ocotillo.lang.module import Compiler, main_module
    from ocotillo.runtime.system_interface import running_script

    file = Path(path).resolve(strict=True)
    source = file.read_text("utf8")
    libraries.discover(
        file, library_path=library_path, build_dir=build_dir,
        prebuilt=prebuilt, source_libraries=source_libraries,
    )
    module = main_module()
    module.__file__ = str(file)
    # As for a Python script, modules beside the program can be imported.
    sys.path.insert(0, str(file.parent))
    sys.argv = [str(path), *(argv or ())]
    with running_script(file):
        compiler = Compiler(
            vars(module), filename=str(file), source_locations=source_libraries,
        )
        from ocotillo.lang.cps_modules import evaluate
        evaluate(compiler, source, str(file))


def repl(*, library_path=(), build_dir=None, import_base=True, show_python=False,
         show_ir=False, show_cps=False):
    """Start the interactive REPL, in the project around the working directory."""
    from ocotillo.console import interact

    interact(
        library_path=library_path,
        build_dir=build_dir,
        import_base=import_base,
        show_python=show_python, show_ir=show_ir, show_cps=show_cps,
    )


@contextmanager
def running_prebuilt(launcher, source):
    """Initialize script state relative to the deployed launcher."""
    from ocotillo.runtime.system_interface import running_script

    directory = Path(launcher).resolve().parent
    libraries.configure(library_path=(), package_path=(), prebuilt=directory)
    if sys.getrecursionlimit() < 100_000:
        sys.setrecursionlimit(100_000)
    sys.argv[0] = str(directory / source)
    with running_script(directory / source):
        yield


def build(entries, output, *, library_path=(), build_dir=None, target="python", exports=()):
    """Build a Python deployment directory or a standalone JavaScript module."""
    if target == "javascript":
        from ocotillo.javascript import JavaScriptCompileError, build_javascript

        entries = list(entries)
        if len(entries) != 1:
            raise JavaScriptCompileError("JavaScript builds require exactly one program entry")
        if build_dir is not None:
            raise JavaScriptCompileError("--build-dir is only supported for Python builds")
        return build_javascript(entries[0], output, library_path=library_path, exports=exports)
    if target != "python":
        raise ValueError(f"unknown build target: {target}")
    if exports:
        raise ValueError("--export is only supported for JavaScript builds")
    entries = [Path(entry).resolve(strict=True) for entry in entries]
    # The first entry says which project this is. The libraries beside the
    # others are found as well.
    beside = [entry.parent for entry in entries[1:]]
    libraries.discover(entries[0], library_path=[*library_path, *beside], build_dir=build_dir)
    return libraries.build(entries, output)


def _failure(error, filename=None):
    """Print a single Scheme diagnostic after the command has unwound."""
    from ocotillo.cli_errors import diagnostic

    print(diagnostic(error, filename), file=sys.stderr)
    return 1


def _shared_options(parser):
    parser.add_argument("--traceback", action="store_true",
                        help="show the full Python traceback for uncaught errors")
    parser.add_argument(
        "--library-path", action="append", type=Path, default=[], metavar="DIR",
        help="look for libraries in DIR before the program's own directories (repeatable)",
    )
    parser.add_argument(
        "--build-dir", type=Path, metavar="DIR",
        help="keep compiled libraries in DIR (default: .scheme-build in the project, "
        "or the user's cache directory outside one)",
    )


def main(argv=None):
    """Translate Ctrl+C to the shell exit status after command cleanup."""
    try:
        return _main(argv)
    except KeyboardInterrupt:
        return 130


def _main(argv=None):
    argv = sys.argv[1:] if argv is None else list(argv)
    if argv[:1] == ["docs"]:
        from ocotillo.documentation import main as docs_main

        return docs_main(argv[1:])
    if argv[:1] == ["build"]:
        return _build(argv[1:])
    if argv[:1] == ["lsp"]:
        from ocotillo.lsp.server import main as lsp_main

        return lsp_main(argv[1:])
    if argv[:1] == ["dap"]:
        return _dap(argv[1:])
    parser = argparse.ArgumentParser(
        prog="ocotillo",
        usage="%(prog)s [options] [FILE [ARG ...]]\n       %(prog)s build ENTRY ... -o DIR\n       %(prog)s docs --source SRC --output DIR\n       %(prog)s lsp\n       %(prog)s dap",
        description="Run a Scheme program, or start the REPL without one.",
        epilog="`ocotillo build --help` describes packaging a program.",
    )
    parser.add_argument("--version", action="version", version=f"Ocotillo {__version__}")
    _shared_options(parser)
    parser.add_argument(
        "--no-base", action="store_true", help="start the REPL without importing (scheme base)"
    )
    parser.add_argument(
        "--show-python", action="store_true",
        help="in the REPL, print the Python each form compiles to before running it",
    )
    parser.add_argument("--show-ir", action="store_true",
                        help="in the REPL, print expanded intermediate forms")
    parser.add_argument("--show-cps", action="store_true",
                        help="in the REPL, explain direct and continuation compilation decisions")
    parser.add_argument(
        "--source-libraries", action="store_true",
        help="compile libraries from source without using their caches (for debugging)",
    )
    parser.add_argument("--profile", action="store_true", help="report Scheme and runtime hotspots")
    parser.add_argument("--profile-compile", action="store_true", help="report compiler hotspots")
    parser.add_argument("--profile-memory", action="store_true", help="report traced Python memory")
    parser.add_argument("file", nargs="?", metavar="FILE", help="the program to run")
    parser.add_argument(
        "args", nargs=argparse.REMAINDER, metavar="ARG", help="the program's command line"
    )
    args = parser.parse_args(argv)
    try:
        if args.file is None:
            if args.traceback:
                parser.error("--traceback requires a program")
            if args.profile or args.profile_compile or args.profile_memory:
                parser.error("profiling requires a program")
            if args.source_libraries:
                parser.error("--source-libraries requires a program")
            repl(
                library_path=args.library_path,
                build_dir=args.build_dir,
                import_base=not args.no_base,
                show_python=args.show_python, show_ir=args.show_ir, show_cps=args.show_cps,
            )
        elif args.no_base or args.show_python or args.show_ir or args.show_cps:
            parser.error("--no-base, --show-python, --show-ir and --show-cps are for the REPL")
        elif not Path(args.file).is_file():
            parser.error(f"can't open {args.file}")
        else:
            report = nullcontext()
            if args.profile or args.profile_compile or args.profile_memory:
                from ocotillo.runtime.profile import profile
                report = profile(args.profile, args.profile_compile, args.profile_memory)
            with report:
                run(args.file, args.args, library_path=args.library_path, build_dir=args.build_dir,
                    source_libraries=args.source_libraries)
    except libraries.Error as error:
        parser.error(str(error))
    except Exception as error:
        if args.traceback or args.file is None:
            raise
        return _failure(error, args.file)
    return 0


def _build(argv):
    parser = argparse.ArgumentParser(
        prog="ocotillo build",
        description="Compile Scheme programs and their dependencies, including Akku libraries. "
        "Run Python builds with python DIR, or use --target javascript for an ES module.",
    )
    parser.add_argument(
        "entries", nargs="+", type=Path, metavar="ENTRY",
        help="a program, which isn't run, or a library's source file",
    )
    parser.add_argument(
        "-o", "--output", required=True, type=Path, metavar="PATH",
        help="Python output directory or JavaScript .mjs/.js file",
    )
    parser.add_argument("--target", choices=("python", "javascript"), default="python",
                        help="compilation target (default: python)")
    parser.add_argument("--export", action="append", default=[], metavar="NAME",
                        help="export a program definition from JavaScript (repeatable)")
    _shared_options(parser)
    args = parser.parse_args(argv)
    for entry in args.entries:
        if not entry.is_file():
            parser.error(f"can't open {entry}")
    if args.target != "javascript" and args.export:
        parser.error("--export is only supported for JavaScript builds")
    try:
        build(args.entries, args.output, library_path=args.library_path, build_dir=args.build_dir,
              target=args.target, exports=args.export)
    except libraries.Error as error:
        parser.error(str(error))
    except Exception as error:
        if args.traceback:
            raise
        if args.target == "javascript":
            from ocotillo.javascript import JavaScriptCompileError

            if isinstance(error, (JavaScriptCompileError, OSError)):
                parser.error(str(error))
        return _failure(error)
    return 0


def _dap(argv):
    """Serve DAP over stdio using the optional Python debug adapter."""
    import importlib.util

    parser = argparse.ArgumentParser(
        prog="ocotillo dap",
        description="Start the Scheme debug adapter over standard input and output.",
    )
    parser.parse_args(argv)
    if importlib.util.find_spec("debugpy") is None:
        parser.error("debugpy is required; install it into Ocotillo's Python environment")
    from ocotillo.debugger.adapter import serve

    return serve()

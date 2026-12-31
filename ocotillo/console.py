"""The interactive console that the REPL runs, in a terminal and in the browser."""

from __future__ import annotations

import builtins
import sys
import sysconfig
from code import InteractiveConsole
from contextlib import contextmanager, suppress
from pathlib import Path

from ocotillo import __version__, libraries, names
from ocotillo.lang.module import Compiler, main_module
from ocotillo.lang.read import IncompleteInput, SourceReader
from ocotillo.runtime.printer import write_string


PS1 = "scm> "
PS2 = "... "
DEFAULT_FILENAME = "<scheme-repl>.scm"


def _sys_ps1() -> str:
    return str(getattr(sys, "ps1", PS1))


def _sys_ps2() -> str:
    return str(getattr(sys, "ps2", PS2))


def _echo_python(source):
    """Echo one generated unit using the interactive prompts."""
    if source:
        print(_sys_ps1(), source.replace("\n", f"\n{_sys_ps2()}"), sep="", file=sys.stderr)


class SchemeREPL(InteractiveConsole):
    """Read-evaluate-print loop for Scheme source."""

    def __init__(
        self,
        locals: dict[str, object] | None = None,
        filename: str = DEFAULT_FILENAME,
        *,
        show_python: bool = False, show_ir: bool = False, show_cps: bool = False,
        persistent: bool = True,
    ) -> None:
        env = {} if locals is None else locals
        super().__init__(env, filename)
        self.compiler = Compiler(env, filename=filename)
        self.locals = self.compiler.env
        self.show_python = show_python
        self.show_ir = show_ir
        self.show_cps = show_cps
        self.persistent = persistent

    def runsource(
        self, source: str, filename: str = "<input>", symbol: str = "single"
    ) -> bool:
        try:
            with self.compiled_forms(source, filename, symbol) as forms:
                for code in forms:
                    if code is not None:
                        exec(code, self.locals)
        except IncompleteInput:
            return True
        return False

    @contextmanager
    def compiled_forms(self, source: str, filename: str, symbol: str = "single"):
        """Yield code one form at a time, with REPL output and error reporting.

        A None step already ran. Callers execute code steps before requesting the next. Imports and
        macros can depend on what the previous form did.
        """
        self.locals["__file__"] = filename
        # The whole submission is read before any of it runs. Input that ends
        # inside a datum here is retried with another line. The same error
        # later comes from the program, from `read` or an included file.
        try:
            selective = self.persistent and symbol == "single"
            if selective:
                reader = SourceReader(source, filename)
                forms = list(reader)
            else:
                units = self.compiler.units(source, filename, symbol)
        except IncompleteInput:
            raise
        except SyntaxError:
            self.showsyntaxerror()
            selective = False
            units = ()
        previous_diagnostics = self.compiler.diagnostics
        if self.show_python or self.show_ir or self.show_cps:
            from ocotillo.lang.diagnostics import Diagnostics
            self.compiler.diagnostics = Diagnostics(
                self.show_python, self.show_ir, self.show_cps, _echo_python,
            )
        previous_hook = sys.displayhook
        sys.displayhook = _scheme_displayhook
        try:
            if selective:
                from ocotillo.lang.cps_modules import evaluate_forms

                def submissions():
                    for form in forms:
                        value = evaluate_forms(self.compiler, reader, [form], filename)
                        sys.displayhook(value)
                        yield None  # The browser processes requests after each form.

                yield submissions()
            else:
                with libraries.compilation_mode(False):
                    yield (unit.code for unit in units)
        except SyntaxError:
            self.showsyntaxerror()
        except SystemExit:
            raise
        except BaseException:
            self.showtraceback()
        finally:
            self.compiler.diagnostics = previous_diagnostics
            sys.displayhook = previous_hook

    def showtraceback(self) -> None:
        error = sys.exc_info()[1]
        name = getattr(error, "name", None)
        # Python reports an unbound variable under its munged name.
        if (
            isinstance(error, NameError)
            and isinstance(name, str)
            and error.args == (f"name '{name}' is not defined",)
        ):
            error.args = (f"unbound identifier: {names.demunge(name)}",)
        super().showtraceback()

    def raw_input(self, prompt: str = "") -> str:
        prompt = {sys.ps1: PS1, sys.ps2: PS2}.get(prompt, prompt)
        return super().raw_input(prompt)

    def interact(self, banner: str | None = None, exitmsg: str | None = None) -> None:
        with suppress(ImportError):
            import readline  # noqa: F401

        return super().interact(banner, exitmsg)


def _scheme_displayhook(value: object) -> None:
    """Echo REPL results in Scheme `write` notation."""

    if value is None:
        return
    builtins._ = value
    print(write_string(value))


def create_console(
    locals: dict[str, object] | None = None,
    *,
    import_base: bool = True,
    show_python: bool = False, show_ir: bool = False, show_cps: bool = False,
    persistent: bool = True,
) -> SchemeREPL:
    """Create an interactive console."""
    if locals is None:
        locals = main_module().__dict__

    locals["__file__"] = DEFAULT_FILENAME
    console = SchemeREPL(locals=locals, filename=DEFAULT_FILENAME, show_python=show_python,
                         show_ir=show_ir, show_cps=show_cps, persistent=persistent)
    console.compiler.bootstrap(import_base=import_base)
    return console


def _python_version() -> str:
    """Identify the interpreter build even if the GIL was enabled at runtime."""
    suffix = "t" if sysconfig.get_config_var("Py_GIL_DISABLED") else ""
    return f"Python {sys.version_info.major}.{sys.version_info.minor}{suffix}"


def interact(
    locals: dict[str, object] | None = None,
    *,
    build_dir: Path | str | None = None,
    import_base: bool = True,
    show_python: bool = False, show_ir: bool = False, show_cps: bool = False,
    persistent: bool = True,
    library_path=(),
) -> None:
    """Start the interactive Scheme REPL in the project around the working directory."""

    # The working directory is to the REPL what a program's directory is to it.
    libraries.discover(library_path=[*library_path, Path.cwd()], build_dir=build_dir)
    console = create_console(locals, import_base=import_base, show_python=show_python,
                             show_ir=show_ir, show_cps=show_cps, persistent=persistent)
    base_status = "(scheme base) imported" if import_base else "no libraries imported"
    banner = (
        f"Ocotillo {__version__} REPL on {_python_version()}\n{base_status}; build cache: {libraries.build_dir()}\nCtrl-D exits."
    )
    console.interact(banner=banner)

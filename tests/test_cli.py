"""The `ocotillo` command: running a program, and compiling its libraries ahead."""

import json
import os
import py_compile
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

GREETING = """
(define-library (greeting)
  (export greet)
  (import (scheme base) (words))
  (begin (define (greet name) (string-append hello ", " name))))
"""
WORDS = """
(define-library (words)
  (export hello)
  (import (scheme base))
  (begin (define hello "Hello")))
"""
PROGRAM = """
(import (scheme base) (scheme write) (scheme process-context) (greeting)
        (only beside loud))
(display (loud (greet (cadr (command-line)))))
(newline)
(write (cddr (command-line)))
(exit 3)
"""


class CommandTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.env = {
            name: value
            for name, value in os.environ.items()
            if name not in ("AKKU_ENV", "R7RS_PATH", "XDG_CACHE_HOME")
            and not name.startswith("OCOTILLO_")
        }
        self.env["HOME"] = self.env["LOCALAPPDATA"] = str(self.root / "home")
        self.project = self.root / "project"
        self.write("project/pyproject.toml", '[tool.ocotillo]\nlibrary-path = ["lib"]\n')
        self.write("project/lib/greeting.sld", GREETING)
        self.write("project/lib/words.sld", WORDS)
        self.write("project/app/beside.py", "def loud(text):\n    return text.upper()\n")
        self.program = self.write("project/app/main.scm", PROGRAM)

    def write(self, path, text):
        file = self.root / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(text)
        return file

    def ocotillo(self, *args, cwd=None, input=None, **env):
        return subprocess.run(
            [sys.executable, "-m", "ocotillo", *map(str, args)],
            cwd=cwd or self.root,
            env={**self.env, **env},
            input=input,
            text=True,
            capture_output=True,
        )

    def compiled(self, directory):
        return {
            file.name: file.stat().st_mtime_ns
            for file in directory.rglob("*")
            if file.suffix in (".py", ".json")
        }

    def test_profile_generated_procedures(self):
        program = self.write("project/app/procedures.scm", """(import (scheme base) (scheme write))
(define saved #f)
(define (go-one x) (call/cc (lambda (k) (set! saved k) x)))
(define (go-two x) (call/cc (lambda (k) (set! saved k) x)))
(define (add-two x) (+ x 2))
(write (add-two (+ (go-one 20) (go-two 20))))""")
        result = self.ocotillo("--profile", program)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "42")
        for name, kind, line in (("go-one", "CPS", 3), ("go-two", "CPS", 4),
                                 ("add-two", "direct", 5)):
            self.assertIn(f"{name} [{kind}] {program}:{line}", result.stderr)
        self.assertNotIn("[Compiler]", result.stderr)
        self.assertNotIn("[Memory]", result.stderr)

    def test_profile_cached_library(self):
        self.assertEqual(self.ocotillo(self.program, "world").returncode, 3)
        result = self.ocotillo("--profile", self.program, "world")
        self.assertEqual(result.returncode, 3, result.stderr)
        self.assertIn("greet [cached]", result.stderr)
        self.assertIn("greeting.sld:5", result.stderr)

    def test_profile_nested_library_counts(self):
        self.write("project/lib/outer.sld", """(define-library (outer)
          (export sample other)
          (import (scheme base))
          (include "helpers.scm"))""")
        source = self.write("project/lib/helpers.scm", """(define (sample x)
          (define (read-field i) (vector-ref x i))
          (+ (read-field 0) (read-field 1) (read-field 2)))
        (define (other x)
          (define (read-field i) (vector-ref x i))
          (read-field 0))""")
        program = self.write("project/app/count.scm", """(import (scheme base) (outer))
        (do ((i 0 (+ i 1))) ((= i 10))
          (sample '#(1 2 3)) (other '#(1)))""")
        for kind in ("direct", "cached"):
            result = self.ocotillo("--profile", program)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertRegex(result.stderr, r"10  sample .* -> arithmetic.py:\d+ add")
            for name, calls, line in (("sample", 10, 1), ("sample/read-field", 30, 1),
                                      ("other/read-field", 10, 4)):
                self.assertIn(f" {calls}  {name} [{kind}] {source}:{line}", result.stderr)

    def test_profile_exit_and_arguments(self):
        result = self.ocotillo("--profile-compile", "--profile-memory", self.program,
                               "world", "--profile")
        self.assertEqual(result.returncode, 3, result.stderr)
        self.assertIn('("--profile")', result.stdout)
        self.assertIn("[Compiler]", result.stderr)
        self.assertIn("[Memory]", result.stderr)
        self.assertNotIn("[Scheme]", result.stderr)

    def test_profile_requires_program(self):
        self.assertEqual(self.ocotillo("--profile").returncode, 2)

    def test_srfi193_preserves_relative_command_and_resolves_script(self):
        program = self.write("project/app/info.scm", """
(import (scheme base) (scheme write) (srfi 193))
(write (command-line)) (newline)
(display (command-name)) (newline)
(display (script-file)) (newline)
(display (script-directory))
""")
        result = self.ocotillo("app/info.scm", "--flag", cwd=self.project)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.splitlines(), [
            '("app/info.scm" "--flag")', "info.scm", str(program), str(program.parent) + os.sep,
        ])

    def test_a_program_runs_with_its_command_line(self):
        result = self.ocotillo(self.program, "World", "--no-base", "-x")
        self.assertEqual(result.stdout, 'HELLO, WORLD\n("--no-base" "-x")', result.stderr)
        self.assertEqual(result.returncode, 3)
        cache = self.project / ".scheme-build"
        first = self.compiled(cache)
        self.assertLessEqual({"greeting.py", "words.py", "scheme_base.py"}, set(first))

        # The second run compiles nothing.
        result = self.ocotillo(self.program, "again")
        self.assertEqual(result.stdout, "HELLO, AGAIN\n()", result.stderr)
        self.assertEqual(self.compiled(cache), first)
        self.assertFalse((self.root / "home").exists())

    def test_source_libraries_leave_the_normal_cache_alone(self):
        cache = self.project / ".scheme-build"
        result = self.ocotillo("--source-libraries", self.program, "World")
        self.assertEqual((result.returncode, result.stdout), (3, "HELLO, WORLD\n()"),
                         result.stderr)
        self.assertFalse(cache.exists())

        result = self.ocotillo(self.program, "World")
        self.assertEqual(result.returncode, 3, result.stderr)
        first = self.compiled(cache)
        self.assertIn("greeting.py", first)
        result = self.ocotillo("--source-libraries", self.program, "again", "-x")
        self.assertEqual((result.returncode, result.stdout), (3, 'HELLO, AGAIN\n("-x")'),
                         result.stderr)
        self.assertEqual(self.compiled(cache), first)
        result = self.ocotillo(self.program, "again")
        self.assertEqual(result.returncode, 3, result.stderr)
        self.assertEqual(self.compiled(cache), first)

    def test_source_libraries_require_sources(self):
        result = self.ocotillo("--source-libraries", self.program,
                               OCOTILLO_PREBUILT=str(self.root / "out"))
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("cannot be combined with OCOTILLO_PREBUILT", result.stderr)
        result = self.ocotillo("--source-libraries")
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("requires a program", result.stderr)

    def test_interrupt_during_compilation(self):
        # The compiler imports beside while expanding the import declaration.
        self.write("project/app/beside.py", "import _thread\n_thread.interrupt_main()\n")
        result = self.ocotillo(self.program)
        self.assertEqual(result.returncode, 130, result.stderr)
        self.assertEqual(result.stderr, "")

    def test_interrupt_unwinds_before_cli_exit(self):
        self.write("project/app/interrupt.py", "from _thread import interrupt_main as stop\n")
        program = self.write("project/app/run.scm", """
            (import (scheme base) (scheme write) (only interrupt stop))
            (dynamic-wind
              (lambda () (display "start "))
              (lambda () (stop) (display "unreachable"))
              (lambda () (display "cleanup")))
        """)
        for options in ((), ("--source-libraries",), ("--traceback",)):
            with self.subTest(options=options):
                result = self.ocotillo(*options, program, "--dev")
                self.assertEqual(result.returncode, 130, result.stderr)
                self.assertEqual(result.stdout, "start cleanup")
                self.assertEqual(result.stderr, "")

    def test_scheme_diagnostic_from_included_library(self):
        self.write("project/lib/assets.sld", """(define-library (assets)
          (import (scheme base))
          (export load-texture)
          (include "texture.scm"))""")
        self.write("project/lib/texture.scm", """(define (load-texture path)
          (error "missing texture" path '(size #f)))""")
        program = self.write("project/app/main.scm", """(import (scheme base) (assets))
(define (load-image path) (load-texture path))
(load-image "missing.png")""")
        for options, line in (((), 2), ((), 1), (("--source-libraries",), 2)):
            with self.subTest(options=options, line=line):
                result = self.ocotillo(*options, program)
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertEqual(result.stderr, (
                    'Error: missing texture "missing.png" (size #f)\n\n'
                    f'  at load-texture (project/lib/texture.scm:{line})\n'
                    '  at load-image (project/app/main.scm:2)\n'
                    '  at project/app/main.scm:3\n'
                ).replace("/", os.sep))

    def test_python_interop_diagnostic(self):
        self.write("project/app/beside.py", """
def read(path):
    raise FileNotFoundError(2, "No such file or directory", path)
""")
        program = self.write("project/app/main.scm", """(import (scheme base) (only beside read))
(define (load-image path) (read path))
(load-image "example.png")""")
        result = self.ocotillo(program)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stderr.count("FileNotFoundError"), 1)
        self.assertIn("No such file or directory: 'example.png'", result.stderr)
        self.assertIn("at load-image (", result.stderr)
        self.assertNotIn("beside.py", result.stderr)
        self.assertNotIn("Traceback", result.stderr)

        traced = self.ocotillo("--traceback", program)
        self.assertEqual(traced.returncode, 1)
        self.assertIn("beside.py", traced.stderr)
        self.assertIn("Traceback", traced.stderr)
        self.assertEqual(traced.stderr.count("FileNotFoundError:"), 1)

    def test_read_and_expansion_diagnostics(self):
        for form, message in (("(", "end of file"), ("(if)", "if requires")):
            program = self.write("broken.scm", "(import (scheme base))\n" + form)
            for args in ((program,), ("build", program, "-o", self.root / "dist")):
                with self.subTest(form=form, args=args):
                    result = self.ocotillo(*args)
                    self.assertEqual(result.returncode, 1)
                    self.assertIn("Syntax error:", result.stderr)
                    self.assertIn(message, result.stderr)
                    self.assertIn("at broken.scm:2", result.stderr)
                    self.assertNotIn("Traceback", result.stderr)

    def test_diagnostic_without_location(self):
        from ocotillo.cli_errors import diagnostic
        from ocotillo.runtime.control_runtime import SchemeRaise

        self.assertEqual(diagnostic(SchemeRaise([True, False])), "Uncaught exception: #(#t #f)")

    def test_internal_failure_identifies_diagnostic_option(self):
        from ocotillo.cli_errors import diagnostic

        try:
            exec("raise AssertionError('bad node')", {"__name__": "ocotillo.lang.emit"})
        except AssertionError as error:
            message = diagnostic(error)
        self.assertIn("Internal Ocotillo error: AssertionError: bad node", message)
        self.assertIn("--traceback", message)

    def test_an_error_in_the_program_is_reported(self):
        program = self.write("broken.scm", '(import (scheme base))\n(car "x")\n')
        result = self.ocotillo(program)
        self.assertEqual(result.returncode, 1)
        self.assertIn("car expected a pair", result.stderr)
        self.assertIn("at broken.scm:2", result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        result = self.ocotillo("--traceback", program)
        self.assertEqual(result.returncode, 1)
        self.assertIn("Traceback", result.stderr)
        self.assertIn("pairs.py", result.stderr)
        self.assertIn(f'File "{program}", line 2', result.stderr)

    def test_what_cannot_be_run(self):
        for args, message in [
            (["missing.scm"], "can't open missing.scm"),
            (["--no-base", self.program], "are for the REPL"),
            (["build", self.program], "-o"),
            (["build", "missing.scm", "-o", "out"], "can't open missing.scm"),
            # A library is compiled as the one an import of it finds.
            (["build", self.write("stray/greeting.sld", GREETING), "-o", "out",
              "--library-path", self.project / "lib"], "isn't where an import"),
        ]:
            with self.subTest(args=args):
                result = self.ocotillo(*args)
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertIn(message, result.stderr)
                self.assertNotIn("Traceback", result.stderr)
        self.write("project/pyproject.toml", "[tool.ocotillo]\nlibraries = []\n")
        result = self.ocotillo(self.program)
        self.assertEqual(result.returncode, 2)
        self.assertIn("unknown [tool.ocotillo] setting: libraries", result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    def test_cached_and_prebuilt_multi_shot_callbacks(self):
        worker = self.write("project/lib/worker.sld", """
          (define-library (worker)
            (import (scheme base))
            (export work capture resume visits)
            (begin
              (define visits 0)
              (define saved #f)
              (define (work f) (+ 2 (f)))
              (define (capture)
                (set! visits (+ 1 visits))
                (call/cc (lambda (k) (set! saved k) 0)))
              (define (resume x) (saved x))))""")
        relay = self.write("project/lib/relay.sld", """
          (define-library (relay)
            (import (scheme base) (worker))
            (export forward capture resume visits)
            (begin (define (forward f) (+ 10 (work f)))))""")
        self.program.write_text("""
          (import (scheme base) (scheme write) (relay))
          (let ((n (forward (lambda () (+ 1 (capture))))))
            (cond ((= n 13) (resume 10))
                  ((= n 23) (resume 29))
                  (else (write (list n visits)))))""")

        def check(**environment):
            result = self.ocotillo(self.program, **environment)
            self.assertEqual((result.returncode, result.stdout), (0, "(42 1)"), result.stderr)

        cache = self.project / ".scheme-build"
        check()
        original = self.compiled(cache)
        for name in ("worker", "relay"):
            self.assertIn(f"{name}.py", original)
            self.assertTrue((cache / ".manifest" / f"{name}.json").exists())
        check()
        self.assertEqual(self.compiled(cache), original)
        output = self.root / "prebuilt"
        built = self.ocotillo("build", self.program, "-o", output)
        self.assertEqual(built.returncode, 0, built.stderr)
        worker.unlink()
        relay.unlink()
        for file in cache.rglob("*"):
            if file.is_file():
                file.unlink()
        check(OCOTILLO_PREBUILT=str(output))
        self.assertEqual(self.compiled(cache), {})

        for source in output.glob("*.py"):
            if source.name != "__main__.py":
                py_compile.compile(str(source), cfile=str(source.with_suffix(".pyc")), doraise=True)
                source.unlink()
        check(OCOTILLO_PREBUILT=str(output))
        self.assertEqual(self.compiled(cache), {})
        shutil.rmtree(self.project)
        result = self.launch(output)
        self.assertEqual((result.returncode, result.stdout), (0, "(42 1)"), result.stderr)

    def launch(self, output, *args):
        return subprocess.run(
            [sys.executable, str(output), *args], cwd=self.root, env=self.env,
            text=True, capture_output=True, timeout=30,
        )

    def test_flat_prebuilt_bytecode_and_source_precedence(self):
        output = self.root / "flat"
        output.mkdir()
        source = output / "example_prebuilt.py"
        bytecode = source.with_suffix(".pyc")
        source.write_text("answer = 42")
        py_compile.compile(str(source), cfile=str(bytecode), doraise=True)
        source.write_text("answer = 99")

        def load():
            return subprocess.run(
                [sys.executable, "-c", "import ocotillo, example_prebuilt as m; print(m.answer)"],
                cwd=self.root, env={**self.env, "OCOTILLO_PREBUILT": str(output)},
                text=True, capture_output=True, timeout=30,
            )

        self.assertEqual(load().stdout.strip(), "99")
        source.unlink()
        self.assertEqual(load().stdout.strip(), "42")
        bytecode.write_bytes(b"bad!" + bytecode.read_bytes()[4:])
        result = load()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("bad magic number", result.stderr)

    def test_libraries_compiled_ahead_are_loaded_as_they_are(self):
        output = self.root / "out"
        extra = self.write(
            "project/lib/extra.sld",
            "(define-library (extra) (export more) (import (scheme base) (srfi 1))"
            " (begin (define more (iota 3))))",
        )
        result = self.ocotillo("build", self.program, extra, "-o", output)
        self.assertEqual((result.returncode, result.stdout), (0, ""), result.stderr)
        self.assertEqual(
            sorted(file.name for file in output.iterdir()),
            # With `(scheme cxr)`, which `(srfi 1)` imports.
            ["__main__.py", "extra.py", "greeting.py", "ocotillo.json", "scheme_base.py", "scheme_cxr.py",
             "scheme_process_context.py", "scheme_write.py", "srfi1.py", "words.py"],
        )

        # Neither the sources nor a cache is needed to run from them, and a
        # source that is there isn't read.
        (self.project / "lib/greeting.sld").unlink()
        (self.project / "lib/words.sld").write_text("(")
        cache = self.project / ".scheme-build"
        for file in cache.rglob("*"):
            if file.is_file():
                file.unlink()
        result = self.ocotillo(self.program, "World", OCOTILLO_PREBUILT=str(output))
        self.assertEqual(result.stdout, "HELLO, WORLD\n()", result.stderr)
        self.assertEqual(self.compiled(cache), {})
        self.assertFalse((self.root / "home").exists())

        # Python finds them there by name as well.
        result = subprocess.run(
            [sys.executable, "-c", "import ocotillo, extra; print(extra.more, extra.__file__)"],
            cwd=self.root,
            env={**self.env, "OCOTILLO_PREBUILT": str(output)},
            text=True,
            capture_output=True,
        )
        self.assertEqual(result.stdout, f"(0 1 2) {output / 'extra.py'}\n", result.stderr)

    def test_relocated_program_includes_transitive_akku_imports(self):
        self.write(
            "packed/vendor/random.sld",
            "(define-library (random) (export answer) (import (scheme base))"
            ' (include "value.scm"))',
        )
        self.write("packed/vendor/value.scm", "(define answer 42)")
        self.write(
            "packed/.akku/lib/packed/thing.sld",
            "(define-library (packed thing) (export thing) (import (scheme base) (random))"
            " (begin (define-syntax thing (syntax-rules () ((_) answer)))))",
        )
        (self.root / "packed/.akku/lib/random.sld").symlink_to("../../vendor/random.sld")
        program = self.write(
            "packed/main.scm",
            "(import (scheme base) (scheme write) (scheme process-context) (packed thing))"
            "(write (cons (thing) (cdr (command-line)))) (exit 7)",
        )
        output = self.root / "out"
        result = self.ocotillo("build", program, "-o", output)
        self.assertEqual((result.returncode, result.stdout), (0, ""), result.stderr)
        manifest = json.loads((output / "ocotillo.json").read_text())
        modules = {tuple(row["name"]): row["module"] for row in manifest["libraries"]}
        for name in [("random",), ("packed", "thing")]:
            self.assertTrue(modules[name].startswith("_ocotillo_library_"))
            self.assertTrue((output / (modules[name] + ".py")).is_file())
        self.assertFalse((output / "random.py").exists())
        for file in output.iterdir():
            self.assertNotIn(str(self.root), file.read_text(), file.name)

        # Warm cache and a fresh build at a different source location must
        # both map imports to the same private modules.
        other = self.root / "second"
        for source in (program, self.root / "copy/main.scm"):
            if source != program:
                shutil.copytree(
                    program.parent, source.parent, symlinks=True,
                    ignore=shutil.ignore_patterns(".scheme-build"),
                )
            rebuilt = self.ocotillo("build", source, "-o", other)
            self.assertEqual(rebuilt.returncode, 0, rebuilt.stderr)
            self.assertEqual(json.loads((other / "ocotillo.json").read_text()), manifest)
            shutil.rmtree(other)
        shutil.rmtree(self.root / "copy")
        shutil.rmtree(self.root / "packed")
        shutil.rmtree(self.root / "home", ignore_errors=True)
        deployed = output.rename(self.root / "deployed")
        result = self.launch(deployed, "argument")
        self.assertEqual((result.returncode, result.stdout), (7, '(42 "argument")'), result.stderr)
        self.assertFalse((self.root / "home").exists())

    def test_the_repl_finds_libraries_in_the_working_directory(self):
        self.write("here/place.sld", WORDS.replace("(words)", "(place)"))
        result = self.ocotillo(cwd=self.root / "here", input="(import (place))\nhello\n")
        self.assertIn('scm> "Hello"\n', result.stdout, result.stderr)

    def test_the_functions_behind_the_command(self):
        code = (
            "import sys, ocotillo\n"
            "assert callable(ocotillo.repl)\n"
            "try:\n"
            "    ocotillo.run(sys.argv[1], ['Python'])\n"
            "except SystemExit as stop:\n"
            "    print('; exit', stop.code, sys.argv, sys.modules['__main__'].__file__)\n"
        )
        result = subprocess.run(
            [sys.executable, "-c", code, str(self.program)],
            cwd=self.root, env=self.env, text=True, capture_output=True,
        )
        self.assertEqual(
            result.stdout,
            f"HELLO, PYTHON\n(); exit 3 {[str(self.program), 'Python']} {self.program}\n",
            result.stderr,
        )

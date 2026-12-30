"""Public JavaScript build API and ES module execution in Node."""

import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from ocotillo import JavaScriptCompileError, Session, build_javascript, compile_javascript, libraries, names
from ocotillo.lang.javascript_runtime import PROCEDURES, prelude

FIXTURES = Path(__file__).parent / "javascript"


class JavaScriptBuildTests(unittest.TestCase):
    def setUp(self):
        root = TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.root = Path(root.name)

    def node(self, script):
        result = subprocess.run(
            ["node", "--input-type=module", "-e", script],
            cwd=self.root, capture_output=True, text=True, timeout=15,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout.strip()

    def cli(self, *args):
        return subprocess.run(
            [sys.executable, "-m", "ocotillo", "build", *map(str, args)],
            cwd=self.root, capture_output=True, text=True, timeout=15,
        )

    def test_identifier_syntax_expands_without_runtime_code(self):
        program = compile_javascript("""
            (import (scheme base) (srfi 211 identifier-syntax))
            (define slot (vector 1))
            (define-syntax count
              (identifier-syntax (_ (vector-ref slot 0))
                                 ((set! _ v) (vector-set! slot 0 v))))
            (set! count (+ count 1))
            count""")
        expanded = compile_javascript("""
            (import (scheme base))
            (define slot (vector 1))
            (vector-set! slot 0 (+ (vector-ref slot 0) 1))
            (vector-ref slot 0)""")
        self.assertEqual(program, expanded)
        with self.assertRaisesRegex(JavaScriptCompileError, "syntax keyword"):
            compile_javascript("""
                (import (scheme base) (srfi 211 identifier-syntax))
                (define-syntax answer (identifier-syntax 42))
                (set! answer 0)""")

    def test_imported_variables_are_read_only(self):
        for source in ("(import (scheme base) (state)) (set! total 1)",
                       "(import (scheme base) (prefix (state) s:)) (set! s:total 1)"):
            with self.assertRaisesRegex(JavaScriptCompileError, "assignment outside"):
                compile_javascript(source, library_path=[FIXTURES])

    @unittest.skipUnless(shutil.which("node"), "requires Node.js")
    def test_live_library_bindings(self):
        source = (FIXTURES / "stateful.scm").read_text()
        self.assertEqual(Session(library_path=[FIXTURES]).eval(source), 42)
        for suffix in ("", "(call/cc (lambda (k) (k (+ total 1))))"):
            module = compile_javascript(source + suffix, library_path=[FIXTURES])
            (self.root / "state.mjs").write_text(module)
            self.assertEqual(self.node("""
                import result from './state.mjs';
                console.log(String(result));
            """), "42")

    @unittest.skipUnless(shutil.which("node"), "requires Node.js")
    def test_reexport_shares_state_within_each_module_instance(self):
        facade = """(define-library (facade)
                      (export (rename total current))
                      (import (state)))"""
        module = compile_javascript("""
            (import (scheme base) (state) (facade))
            (define (next) (advance!) current)
            0""", libraries={("facade",): facade}, library_path=[FIXTURES], exports=["next"])
        (self.root / "next.mjs").write_text(module)
        self.assertEqual(self.node("""
            import {next} from './next.mjs?a';
            import {next as other} from './next.mjs?b';
            console.log(String(next()), String(next()), String(other()));
        """), "1 3 1")

    @unittest.skipUnless(shutil.which("node"), "requires Node.js")
    def test_identifier_syntax_on_both_targets(self):
        source = FIXTURES / "identifier-syntax.scm"
        self.assertEqual(Session().eval(source.read_text()), 42)
        build_javascript(source, self.root / "place.mjs")
        self.assertEqual(self.node("""
            import result from './place.mjs';
            console.log(String(result));
        """), "42")

    @unittest.skipUnless(shutil.which("node"), "requires Node.js")
    def test_exported_identifier_syntax_keeps_private_binding(self):
        library = """
            (define-library (places)
              (export count)
              (import (scheme base) (srfi 211 identifier-syntax))
              (begin
                (define cell 0)
                (define-syntax count
                  (identifier-syntax
                    (_ cell)
                    ((set! _ value) (set! cell value))))))"""
        module = compile_javascript("""
            (import (scheme base) (prefix (places) p:))
            (define cell (vector 99))
            (set! p:count 42)
            (and (= (vector-ref cell 0) 99) p:count)""", libraries={("places",): library})
        (self.root / "places.mjs").write_text(module)
        self.assertEqual(self.node("""
            import result from './places.mjs';
            console.log(String(result));
        """), "42")

    @unittest.skipUnless(shutil.which("node"), "requires Node.js")
    def test_direct_exports_and_library_discovery(self):
        output = self.root / "module.mjs"
        build_javascript(FIXTURES / "arith.scm", output, exports=["count-down", "constant"])
        source = output.read_text()
        for unused in ("$control", "$pair", "$numbers", "$text"):
            self.assertNotIn(unused, source)
        self.assertEqual(self.node("""
            import result, { "count-down" as count, constant } from './module.mjs';
            console.log(String(result), String(count(150000n)), String(constant));
        """), "42 42 42")

    @unittest.skipUnless(shutil.which("node"), "requires Node.js")
    def test_numeric_library_on_both_targets(self):
        source = FIXTURES / "conversions.scm"
        expected = "Count: 9007199254740993"
        session = Session(library_path=[FIXTURES])
        self.assertEqual(str(session.eval(source.read_text())), expected)
        build_javascript(source, self.root / "conversion.mjs")
        self.assertEqual(self.node("""
            import result from './conversion.mjs';
            console.log(String(result));
        """), expected)

    @unittest.skipUnless(shutil.which("node"), "requires Node.js")
    def test_memory_ports_on_both_targets(self):
        source = FIXTURES / "ports.scm"
        expected = "🌵 Ocotillo"
        self.assertEqual(str(Session().eval(source.read_text())), expected)
        build_javascript(source, self.root / "ports.mjs")
        self.assertEqual(self.node("""
            import result from './ports.mjs';
            console.log(String(result));
        """), expected)

    @unittest.skipUnless(shutil.which("node"), "requires Node.js")
    def test_module_local_current_ports(self):
        module = compile_javascript("""
            (import (scheme base))
            (write-string "answer")
            (write-string "!" (current-error-port))
            (and (eof-object? (read-char))
                 (string=? (get-output-string (current-error-port)) "!")
                 (get-output-string (current-output-port)))""")
        (self.root / "defaults.mjs").write_text(module)
        self.assertEqual(self.node("""
            import a from './defaults.mjs?a';
            import b from './defaults.mjs?b';
            console.log(String(a), String(b));
        """), "answer answer")

    @unittest.skipUnless(shutil.which("node"), "requires Node.js")
    def test_all_base_procedures_link_as_first_class_values(self):
        base = libraries.load(("scheme", "base"))
        exports = sorted(map(names.demunge, base.__scheme_exports__))
        self.assertEqual(len(exports), 200)
        source = f"(import (scheme base)) (vector {' '.join(exports)})"
        (self.root / "base.mjs").write_text(compile_javascript(source))
        self.assertEqual(self.node("""
            import procs from './base.mjs';
            console.log(procs.length, procs.every(p => typeof p === 'function'));
        """), "200 true")

    @unittest.skipUnless(shutil.which("node"), "requires Node.js")
    def test_rationalize_and_conditions_on_both_targets(self):
        source = FIXTURES / "rationalize.scm"
        self.assertEqual(str(Session().eval(source.read_text())), "1/3 domain")
        build_javascript(source, self.root / "rationalize.mjs")
        self.assertEqual(self.node("""
            import result from './rationalize.mjs';
            console.log(String(result));
        """), "1/3 domain")

    @unittest.skipUnless(shutil.which("node"), "requires Node.js")
    def test_private_io_conditions(self):
        # The standalone target has no file opener or datum reader yet.
        # Exercise the actual runtime types and delivery through guard directly.
        runtime = prelude({"isread": PROCEDURES["read-error?"],
                           "isfile": PROCEDURES["file-error?"]})
        self.assertEqual(self.node("\n".join(runtime) + """
            const classify = obj => $control.invoke($control.GUARD,
                (k,e) => new $bounce(k, [[$isread(e),$isfile(e)]]),
                k => new $bounce($control.RAISE, [k,obj]));
            const objects = [new $readerror("x"), new $fileerror("x"),
                new $control.SchemeError("x"), new SyntaxError("x"),
                {name:"FileError",code:"ENOENT"}];
            console.log(JSON.stringify(objects.map(classify)));
        """), "[[true,false],[false,true],[false,false],[false,false],[false,false]]")

    def test_selective_numeric_and_condition_helpers(self):
        for source in ("(+ 1 2)", "(error-object? 1)", '(string->number "1/3")'):
            module = compile_javascript(source)
            for unused in ("$rationalize", "$readerror", "$fileerror"):
                self.assertNotIn(unused, module)
        direct = compile_javascript("(rationalize 3/10 1/10)")
        self.assertIn("$rationalize", direct)
        for unused in ("$control", "$readerror", "$fileerror", "$parsenumber", "$formatnumber"):
            self.assertNotIn(unused, direct)
        self.assertNotIn("$fileerror", compile_javascript("(read-error? 0)"))
        self.assertNotIn("$readerror", compile_javascript("(file-error? 0)"))

    def test_selective_port_helpers(self):
        for source in ("(+ 21 21)", "(call/cc (lambda (k) (k 42)))"):
            module = compile_javascript(source)
            for unused in ("$port", "$eof", "$readblock", "$writeblock", "$defaultoutput"):
                self.assertNotIn(unused, module)
        module = compile_javascript('(call-with-port (open-input-string "hi") read-line)')
        for unused in ("$control", "$portparameter", "$readblock", "$writeblock", "$requirebytes"):
            self.assertNotIn(unused, module)
        self.assertIn("$readline", module)
        self.assertNotIn("$text", compile_javascript("(read-u8 (open-input-bytevector #u8(42)))"))

    def test_no_unused_base_helpers(self):
        source = compile_javascript("(import (scheme base)) (define (twice x) (+ x x)) (twice 21)")
        for helper in ("$formatnumber", "$parsenumber", "$radix", "TextEncoder", "TextDecoder",
                       "$copyinto", "$textorder", "$numbers", "$lookup", "$appendbytes"):
            self.assertNotIn(helper, source)
        self.assertNotIn("$numbers", compile_javascript('(string->utf8 "hello")'))
        self.assertNotIn("$numbers", compile_javascript("(memq 'x '(x y))"))
        self.assertNotIn("$formatnumber", compile_javascript('(string->number "42")'))

    @unittest.skipUnless(shutil.which("node"), "requires Node.js")
    def test_cps_exports_and_boundary(self):
        output = self.root / "module.mjs"
        result = self.cli("--target", "javascript", FIXTURES / "control.scm",
                          "-o", output, "--export", "loop", "--export", "save",
                          "--export", "resume", "--export", "catch")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.node("""
            import value, { loop, save, resume, catch as recover } from './module.mjs';
            console.log(String(value), String(loop(150000n)), String(save()));
            try { resume(); } catch(e) { console.log(e.message); }
            console.log(String(recover()), String(loop(1n)));
        """), "42 42 0\ncontinuation crossed JavaScript invocation\n42 42")

    @unittest.skipUnless(shutil.which("node"), "requires Node.js")
    def test_definition_only_and_snapshot(self):
        output = self.root / "module.mjs"
        output.write_text(compile_javascript("""
            (define n 0)
            (define (increment!) (set! n (+ n 1)) n)
        """, exports=["n", "increment!"]))
        self.assertEqual(self.node("""
            import value, { n, "increment!" as increment } from './module.mjs';
            console.log(value, String(n), String(increment()), String(increment()), String(n));
        """), "undefined 0 1 2 0")

    @unittest.skipUnless(shutil.which("node"), "requires Node.js")
    def test_default_procedure(self):
        (self.root / "module.mjs").write_text(compile_javascript(
            "(lambda (x) (call/cc (lambda (k) (k (+ x 1)))))"
        ))
        self.assertEqual(self.node("""
            import increment from './module.mjs';
            console.log(String(increment(41n)));
        """), "42")

    @unittest.skipUnless(shutil.which("node"), "requires Node.js")
    def test_exported_procedure_result_and_identity(self):
        (self.root / "module.mjs").write_text(compile_javascript("""
            (define (make-adder x)
              (lambda (y) (call/cc (lambda (k) (k (+ x y))))))
            (define alias make-adder)
            make-adder
        """, exports=["make-adder", "alias"]))
        self.assertEqual(self.node("""
            import make, { "make-adder" as named, alias } from './module.mjs';
            console.log(make === named, alias === named, String(make(40n)(2n)));
        """), "true true 42")

    def test_diagnostics_and_no_output_on_error(self):
        entry = self.root / "bad.scm"
        entry.write_text("(import (scheme file)) 1")
        output = self.root / "module.mjs"
        result = self.cli("--target", "javascript", entry, "-o", output)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("JavaScript target", result.stderr)
        self.assertIn("file", result.stderr)
        self.assertIn("bad.scm", result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        self.assertFalse(output.exists())
        for exports in (["missing"], ["default"], ["x", "x"], "x"):
            with self.subTest(exports=exports), self.assertRaises(JavaScriptCompileError):
                compile_javascript("(define x 42)", exports=exports)
        with self.assertRaisesRegex(JavaScriptCompileError, "unsupported-binding"):
            compile_javascript("(unsupported-binding 1)")

    def test_invalid_cli_options(self):
        entry = FIXTURES / "arith.scm"
        output = self.root / "module.mjs"
        for args in ((entry, entry), (entry, "--build-dir", self.root)):
            result = self.cli("--target", "javascript", *args, "-o", output)
            self.assertNotEqual(result.returncode, 0)
            self.assertNotIn("Traceback", result.stderr)
            self.assertFalse(output.exists())

    def test_build_does_not_execute_initializers(self):
        source = compile_javascript("(define (loop) (loop)) (loop)")
        self.assertIn("export", source)


if __name__ == "__main__":
    unittest.main()

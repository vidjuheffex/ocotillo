"""Report-based tests independent of Ocotillo's implementation tables."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from ocotillo import libraries, names
from ocotillo.lang.module import Compiler

FIXTURES = Path(__file__).with_name("r7rs")


class ReportTests(unittest.TestCase):
    def test_appendix_a(self):
        inventory = {}
        for line in (FIXTURES / "appendix-a.txt").read_text().splitlines():
            if line.startswith("["):
                library = line.strip("[]")
                inventory[library] = set()
            else:
                inventory[library].update(line.split())
        self.assertEqual(len(inventory), 16)
        self.assertEqual(sum(map(len, inventory.values())), 557)
        for library, expected in inventory.items():
            with self.subTest(library=library):
                m = libraries.load(("scheme", names.munge(library)))
                actual = set(m.__scheme_exports__) | set(m.__scheme_macros__)
                extra = {"read-line"} if library == "read" else set()
                self.assertEqual(expected | extra, actual)

    def test_portable_programs(self):
        for file in ("control.scm", "data.scm", "indirect.scm"):
            with self.subTest(file=file):
                path = FIXTURES / file
                source = path.read_text(encoding="utf-8")
                self.assertIs(Compiler().evaluate_source(source, str(path)), True)
                exec(Compiler().run(source, str(path)), {"__name__": "program"})


def instances(source):
    compiler = Compiler()
    compiler.evaluate_source(source, "<interactive>")
    yield "interactive", compiler.env
    compiler = Compiler()
    code = compiler.run(source, "<compiled>")
    yield "compiled", compiler.env
    env = {"__name__": "program"}
    exec(code, env)
    yield "generated", env


class ControlTests(unittest.TestCase):
    def test_indirect_calls_restore_the_outer_addition(self):
        for container, invoke in (
            ("(list grab)", "((car fs))"),
            ("(vector grab)", "((vector-ref fs 0))"),
            ("(delay grab)", "((force fs))"),
            ("(list grab)", "(car (map (lambda (f) (f)) fs))"),
            ("(vector (list grab))", "(let ((f (car (vector-ref fs 0)))) (f))"),
            ("(cons grab '())", "(begin (set-cdr! fs fs) ((car fs)))"),
            ("(box grab)", "((unbox fs))"),
        ):
            source = f"""
              (import (scheme base) (scheme lazy))
              (define-record-type cell (box value) cell? (value unbox))
              (define saved #f)
              (define (grab) (call/cc (lambda (k) (set! saved k) 0)))
              (define (through fs) (+ 10 {invoke}))
              (define answer (+ 100 (through {container})))"""
            with self.subTest(container=container, invoke=invoke):
                for mode, env in instances(source):
                    with self.subTest(mode=mode):
                        self.assertEqual(env["answer"], 110)
                        for n in (32, 1):
                            env["saved"](n)
                            self.assertEqual(env["answer"], 110 + n)

    def test_hash_table_callback_reenters_read_scope(self):
        source = """
          (import (scheme base) (srfi 125) (srfi 128))
          (define table (make-hash-table (make-eqv-comparator)))
          (hash-table-set! table 1 2)
          (define saved #f)
          (define result 0)
          (hash-table-for-each
            (lambda (k v)
              (let ((n (call/cc (lambda (resume) (set! saved resume) v))))
                (set! result (guard (e (else n)) (hash-table-set! table k 0) -1))))
            table)
          (hash-table-set! table 1 42)"""
        for mode, env in instances(source):
            with self.subTest(mode=mode):
                self.assertEqual(env["result"], 2)
                for value in (12, 7):
                    env["saved"](value)
                    self.assertEqual(env["result"], value)

    def test_eval_returns_through_original_caller(self):
        source = """
          (import (scheme base) (rename (scheme eval) (eval evaluate)) (scheme repl))
          (define saved #f)
          (define visits 0)
          (define result
            (+ 100 (apply evaluate
                     (list '(+ 10 (call/cc (lambda (k) (set! saved k) 2)))
                           (interaction-environment)))))
          (set! visits (+ visits 1))"""
        for mode, env in instances(source):
            with self.subTest(mode=mode):
                self.assertEqual(env["result"], 112)
                for i, n in enumerate((7, 9), 2):
                    env["saved"](n)
                    self.assertEqual((env["result"], env["visits"]), (110 + n, i))

    def test_load_replays_both_suffixes_without_rereading(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "forms.scm"
            source = f"""
              (import (scheme base) (rename (scheme load) (load include-file)))
              (define saved #f) (define visits 0) (define before 0)
              (define inside 0)
              (include-file "{path.as_posix()}")
              (set! visits (+ visits 1))"""
            forms = """
              (set! before (+ before 1))
              (call/cc (lambda (k) (set! saved k) 2))
              (set! inside (+ inside 1))"""
            path.write_text(forms)
            for mode, env in instances(source):
                with self.subTest(mode=mode):
                    path.unlink()
                    for i in (2, 3):
                        env["saved"](i)
                        self.assertEqual((env["before"], env["inside"], env["visits"]), (1, i, i))
                    path.write_text(forms)

    def test_continuable_handler_returns_into_loaded_and_evaluated_code(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "raising.scm"
            path.write_text("""
                (set! first (+ 2 (raise-continuable 39)))
                (set! second (+ 2 (ask 39)))""")
            source = f"""
              (import (scheme base) (scheme load) (scheme eval) (scheme repl))
              (define first 0) (define second 0)
              (define (ask n) (raise-continuable n))
              (define third
                (with-exception-handler (lambda (x) (+ x 1))
                  (lambda ()
                    (load "{path.as_posix()}")
                    (eval '(+ 1 (ask 40)) (interaction-environment)))))"""
            for mode, env in instances(source):
                with self.subTest(mode=mode):
                    self.assertEqual((env["first"], env["second"], env["third"]), (42, 42, 42))

    def test_reenter_port_after_escape_and_close_on_return(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "text"
            path.write_text("ok")
            source = f"""
              (import (scheme base) (scheme file))
              (define saved #f) (define input #f)
              (define result
                (call/cc
                  (lambda (out)
                    (with-input-from-file "{path.as_posix()}"
                      (lambda ()
                        (set! input (current-input-port))
                        (call/cc (lambda (k) (set! saved k) (out 0)))
                        (if (eq? input (current-input-port)) 42 1))))))"""
            for mode, env in instances(source):
                with self.subTest(mode=mode):
                    self.assertEqual(env["result"], 0)
                    self.assertFalse(env["input"].closed)
                    env["saved"](7)
                    self.assertEqual(env["result"], 42)
                    self.assertTrue(env["input"].closed)

    def test_long_body_and_deferred_callback(self):
        for deferred in (False, True):
            body = "(f n) " * 512
            capture = "(call/cc (lambda (k) (set! saved k) n))"
            source = f"""
              (import (scheme base))
              (define saved #f)
              (define (id x) x)
              (define (run f n)
                {body}
                (+ n {('(f n)' if deferred else capture)}))
              (define got (run {('(lambda (n) ' + capture + ')' if deferred else 'id')} 2))"""
            for mode, env in instances(source):
                with self.subTest(mode=mode, deferred=deferred):
                    if deferred and mode == "generated":
                        self.assertTrue(hasattr(env["run"], "_scheme_cps_factory"))
                    self.assertEqual(env["got"], 4)
                    env["saved"](40)
                    self.assertEqual(env["got"], 42)
                    env["saved"](21)
                    self.assertEqual(env["got"], 23)

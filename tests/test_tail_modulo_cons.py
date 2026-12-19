"""Compiler coverage for tail recursion modulo cons."""

import ast
import sys
import unittest
from pathlib import Path

from ocotillo.lang.module import Compiler
from ocotillo.runtime.control_runtime import TailCall
from ocotillo.runtime.pairs import Pair, scheme_length


WORKLOADS = Path(__file__).resolve().parents[1] / "benchmarks" / "workloads"


class TailModuloConsTests(unittest.TestCase):
    def compile(self, source, *, debug=False):
        compiler = Compiler(source_locations=debug)
        python = compiler.run("(import (scheme base))\n" + source)
        return compiler.env, python

    def test_list_workload_and_cached_python(self):
        env, python = self.compile((WORKLOADS / "lists.scm").read_text("utf-8"))
        procedures = {node.name: node for node in ast.parse(python).body
                      if isinstance(node, ast.FunctionDef)}
        for name, expected in (("range__list", True), ("sum__list", False)):
            loops = any(isinstance(node, ast.While) for node in ast.walk(procedures[name]))
            self.assertEqual(loops, expected, name)
        replay = {"__name__": "replayed_lists"}
        exec(python, replay)
        for namespace in (env, replay):
            limit = sys.getrecursionlimit()
            try:
                sys.setrecursionlimit(200)
                result = namespace["range__list"](0, 20000)
            finally:
                sys.setrecursionlimit(limit)
            for i in range(20000):
                self.assertEqual(result.car, i)
                result = result.cdr
            self.assertEqual(result, ())
            # Left association would give 1.0.
            numbers = Pair(1e16, Pair(-1e16, Pair(1.0, ())))
            self.assertEqual(namespace["sum__list"](numbers), 0.0)

    def test_local_builders(self):
        env, python = self.compile("""
            (define (internal n)
              (define (go i)
                (if (= i 0) '() (cons i (go (- i 1)))))
              (go n))
            (define (named n)
              (let go ((i n))
                (if (= i 0) '() (cons i (go (- i 1))))))
        """)
        self.assertEqual(python.count("while True:"), 2)
        for name in ("internal", "named"):
            self.assertEqual(scheme_length(env[name](20000)), 20000)

    def test_plain_builder_preserves_arbitrary_python_tail(self):
        env, _ = self.compile("""
            (define (build n end)
              (if (= n 0) end (cons n (build (- n 1) end))))
        """)
        end = TailCall(lambda: 42)
        self.assertIs(env["build"](1, end).cdr, end)

    def test_rebound_tail_call_after_a_cons_step(self):
        env, _ = self.compile("""
            (define (build n f)
              (cond ((= n 0) '())
                    ((odd? n) (begin (f) (build (- n 1) f)))
                    (else (cons n (build (- n 1) f)))))
        """)

        def change():
            env["build"] = lambda n, f: n

        self.assertEqual(env["build"](4, change), Pair(4, 2))

    def test_constructor_saved_before_head(self):
        env, _ = self.compile("""
            (define (build n f)
              (if (= n 0) '() (cons (f n) (build (f (- n)) f))))
        """)
        seen = []

        def change(n):
            seen.append(n)
            if n == 2:
                env["cons"] = lambda a, b: (a, b)
            return n if n > 0 else -n - 1

        self.assertEqual(env["build"](n=3, f=change), Pair(3, Pair(2, (1, ()))))
        self.assertEqual(seen, [3, -3, 2, -2, 1, -1])

    def test_self_saved_before_arguments(self):
        env, _ = self.compile("""
            (define (build n next)
              (if (= n 0) '() (cons n (build (next n) next))))
        """)
        seen = []

        def change(n):
            seen.append(n)
            env["build"] = lambda i, f: i
            return n - 1

        self.assertEqual(env["build"](4, change), Pair(4, Pair(3, 2)))
        self.assertEqual(seen, [4, 3])

    def test_ineligible_calls(self):
        _, python = self.compile("""
            (define (left n) (cons (left (- n 1)) n))
            (define (shadow n cons) (cons n (shadow (- n 1) cons)))
            (define (wrong n) (cons n (wrong)))
            (define (rest n . xs) (cons n (rest (- n 1))))
            (define (capture n) (cons (lambda () n) (capture (- n 1))))
            (define (nested n) (cdr (cons n (nested (- n 1)))))
        """)
        self.assertNotIn("while True:", python)
        _, python = self.compile("(define (build n) (cons n (build (- n 1))))", debug=True)
        self.assertNotIn("while True:", python)

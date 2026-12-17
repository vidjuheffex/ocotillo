"""Public SRFI 288 bindings and native exception interoperability."""

import unittest

from ocotillo import Session, libraries


LIBRARIES = {
    "base": """
        condition? condition make-warning warning?
        make-message-condition message-condition? condition-message
        make-irritants-condition irritants-condition? condition-irritants
        make-serious-condition serious-condition? make-external-error external-error?
        make-assertion-violation assertion-violation? make-who-condition
        who-condition? condition-who assertion-violation external-error
    """,
    "make-condition-type": "make-condition-type",
    "simple-conditions": "simple-conditions",
    "r7rs": "error-object? read-error? file-error? error-object-message error-object-irritants",
}


class CompoundConditionTests(unittest.TestCase):
    def test_shared_exports(self):
        full = libraries.load(("srfi", 288))
        base = libraries.load(("scheme", "base")).__scheme_exports__
        self.assertEqual(set(full.__scheme_exports__), set(" ".join(LIBRARIES.values()).split()))
        self.assertEqual(set(full.__scheme_macros__), {"define-condition-type"})
        for name, exports in LIBRARIES.items():
            with self.subTest(name=name):
                module = libraries.load(("srfi", 288, name))
                self.assertEqual(set(module.__scheme_exports__), set(exports.split()))
                for key, binding in module.__scheme_exports__.items():
                    self.assertIs(binding, full.__scheme_exports__[key])
                    if name == "r7rs":
                        self.assertIs(binding, base[key])
                if name == "base":
                    self.assertEqual(module.__scheme_macros__, full.__scheme_macros__)
                    self.assertIs(module._macro_.define__condition__type,
                                  full._macro_.define__condition__type)
                else:
                    self.assertFalse(module.__scheme_macros__)

    def test_python_exception_survives_either_import_order(self):
        original = ValueError("wrong value", 42)

        def fail():
            raise original

        for imports in ("(scheme base) (srfi 288)", "(srfi 288) (scheme base)"):
            with self.subTest(imports=imports):
                env = {"__name__": "__main__", "fail": fail}
                Session(env).run(f"""
                    (import {imports})
                    (define wrapped
                      (guard (e (else (condition (make-who-condition 'parse) e))) (fail)))
                    (define saved (cadr (simple-conditions wrapped)))
                    (define valid (and (error-object? wrapped)
                                       (serious-condition? wrapped)
                                       (eq? 'parse (condition-who wrapped))
                                       (equal? (error-object-message wrapped)
                                               (condition-message wrapped))
                                       (equal? '(42) (error-object-irritants wrapped))))
                    """)
                self.assertIs(env["saved"], original)
                self.assertIs(env["valid"], True)

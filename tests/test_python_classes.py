"""Calls into Scheme through the Python data model."""

import unittest

from ocotillo.lang.module import Compiler


class PythonClassTests(unittest.TestCase):
    def test_virtual_call_during_initialization(self):
        events = []

        class Host:
            def __init__(self, value):
                events.append(("python", self.transform_value(value)))

            def transform_value(self, value):
                return value + 1

        env = {"__name__": __name__, "Host": Host, "record": events.append}
        Compiler(env).run("""
          (import (scheme base) (ocotillo classes))
          (define-class (parent x) (Host (+ x 1))
            (ivars (bias 5))
            (init (record "parent"))
            (methods (transform-value (v) (+ bias (super v)))))
          (define-class (child x n) (parent x)
            (ivars (factor n))
            (init (record "child"))
            (methods (transform-value (v) (* factor (super v)))))
          (define instance (make-child 3 2))
        """)
        instance = env["instance"]
        self.assertIsInstance(instance, Host)
        self.assertEqual(events, [("python", 20), "parent", "child"])
        self.assertEqual(instance.transform_value(1), 14)
        self.assertEqual(super(type(instance), instance).transform_value(1), 7)

    def test_native_protocol_and_scheme_only_methods(self):
        env = {"__name__": __name__}
        Compiler(env).run("""
          (import (scheme base) (ocotillo classes) (only builtins object))
          (define-class (sized n) (object)
            (ivars (size n))
            (methods (__len__ () size)))
          (define-class (plain) (<root>) (methods (secret () 1)))
          (define native (make-sized 9))
          (define local (make-plain))
        """)
        self.assertEqual(len(env["native"]), 9)
        self.assertFalse(hasattr(env["local"], "secret"))

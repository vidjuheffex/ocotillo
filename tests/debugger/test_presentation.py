"""Test presentation independently of the transport or a running debugger."""

import io
import unittest

from ocotillo.debugger.adapter import read_message, write_message
from ocotillo.debugger.launch import configure_launch
from ocotillo import package_dir
from ocotillo.debugger.presentation import Presentation, display_name, display_value
from ocotillo import names


class PresentationTests(unittest.TestCase):
    def test_exact_identifier_spelling(self):
        for name in ("next-value", "next__value", "set-car!", "null?", "if", "a.b",
                     "a b", "é", "_Z_debug_binding_1_78"):
            self.assertEqual(display_name(names.munge(name)), name)
        self.assertEqual(display_name("_Z_debug_binding_12_782d79"), "x-y [binding 12]")
        self.assertEqual(display_name("_Z_debug_binding_12_ff"), "_Z_debug_binding_12_ff")
        self.assertEqual(display_name("_Z_symbol_foo"), "_Z_symbol_foo")

    def test_values(self):
        for raw, kind, expected in (
            ("True", "bool", "#t"), ("False", "bool", "#f"),
            ("'abc'", "str", '"abc"'), ("[1, False, ['x']]", "list", '#(1 #f #("x"))'),
            ("(a #t)", "Pair", "(a #t)"), ("hello-world", "Symbol", "hello-world"),
            ("[<foreign>]", "list", "[<foreign>]"), ("True", "Foreign", "True"),
        ):
            self.assertEqual(display_value(raw, kind), expected)

    def test_scope_reference_lifetime_and_edits(self):
        state = Presentation()

        def exchange(seq, command, args, body):
            req = dict(type="request", seq=seq, command=command, arguments=args)
            state.request(req)
            res = dict(type="response", request_seq=seq, success=True,
                       command=command, body=body)
            state.response(res)
            return req, res

        _, response = exchange(1, "stackTrace", {}, {"stackFrames": [
            {"id": 10, "name": "hello__world", "source": {"path": "/x/main.scm"}},
            {"id": 11, "name": "hello__world", "source": {"path": "/x/main.py"}},
        ]})
        self.assertEqual([f["name"] for f in response["body"]["stackFrames"]],
                         ["hello-world", "hello__world"])
        for seq, frame, ref in ((2, 10, 20), (3, 11, 21)):
            exchange(seq, "scopes", {"frameId": frame}, {
                "scopes": [{"name": "Locals", "variablesReference": ref}],
            })
        for seq, ref, name in ((4, 20, "next-value"), (5, 21, "next__value")):
            _, response = exchange(seq, "variables", {"variablesReference": ref}, {
                "variables": [{"name": "next__value", "value": "True", "type": "bool",
                               "evaluateName": "next__value", "variablesReference": 30}],
            })
            value = response["body"]["variables"][0]
            self.assertEqual(value["name"], name)
            self.assertEqual(value["evaluateName"], "next__value")
            self.assertEqual(value["variablesReference"], 30)
        req, _ = exchange(6, "setVariable", {
            "variablesReference": 20, "name": "next-value", "value": "False",
        }, {"value": "False", "type": "bool"})
        self.assertEqual(req["arguments"]["name"], "next__value")

        state.response({"type": "event", "event": "continued"})
        _, response = exchange(7, "variables", {"variablesReference": 20}, {
            "variables": [{"name": "next__value", "value": "True", "type": "bool"}],
        })
        self.assertEqual(response["body"]["variables"][0]["name"], "next__value")

    def test_scheme_launch_filters_only_the_installed_python_implementation(self):
        path = str(package_dir().resolve() / "**" / "*.py")
        rule = {"path": path, "include": False}
        custom = {"module": "example.helper", "include": False}
        args = {"module": "ocotillo", "args": ["--source-libraries", "main.scm"],
                "rules": [custom]}
        message = {"type": "request", "command": "launch", "arguments": args}
        configure_launch(message)
        configure_launch(message)
        self.assertEqual(args["rules"], [custom, rule])

        for module, program_args, show_runtime in (
            ("ocotillo", ["--source-libraries", "main.scm"], True),
            ("ocotillo", ["main.scm"], False),
            ("other", ["--source-libraries", "main.scm"], False),
        ):
            args = {"module": module, "args": program_args, "rules": [custom]}
            if show_runtime:
                args["showRuntimeFrames"] = True
            configure_launch({"type": "request", "command": "launch", "arguments": args})
            self.assertEqual(args["rules"], [custom])
            self.assertNotIn("showRuntimeFrames", args)

    def test_scheme_program_launch_uses_the_normal_command(self):
        args = {"program": "src/my program.scm", "args": ["--flag", "two words"],
                "cwd": "/project", "console": "internalConsole"}
        configure_launch({"type": "request", "command": "launch", "arguments": args})
        self.assertNotIn("program", args)
        self.assertEqual(args["module"], "ocotillo")
        self.assertEqual(args["args"],
                         ["--source-libraries", "--", "src/my program.scm",
                          "--flag", "two words"])
        self.assertEqual(args["cwd"], "/project")
        self.assertEqual(args["console"], "internalConsole")
        self.assertTrue(args["rules"])

        for args in (
            {"program": "main.py", "args": ["--flag"]},
            {"program": "main.scm", "module": "other", "args": []},
            {"program": "main.scm", "args": "shell argument"},
            {"program": "main.scm", "args": [], "argsCanBeInterpretedByShell": True},
        ):
            original = dict(args)
            configure_launch({"type": "request", "command": "launch", "arguments": args})
            self.assertEqual(args, original)

        args = {"program": "main.scm", "showRuntimeFrames": True}
        configure_launch({"type": "request", "command": "launch", "arguments": args})
        self.assertEqual(args, {"module": "ocotillo",
                                "args": ["--source-libraries", "--", "main.scm"]})

    def test_transport_unicode_and_multiple_messages(self):
        stream = io.BytesIO()
        messages = [{"type": "event", "body": {"name": "λ"}},
                    {"type": "request", "seq": 2, "command": "threads"}]
        for message in messages:
            write_message(stream, message)
        stream.seek(0)
        self.assertEqual([read_message(stream), read_message(stream)], messages)
        self.assertIsNone(read_message(stream))


if __name__ == "__main__":
    unittest.main()

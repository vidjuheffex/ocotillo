"""Present Scheme frames and variables without changing debugpy's references.

Only direct locals and globals of Scheme source frames are renamed. Python
frames, child object members, expressions and upstream references keep their
Python meaning. No debuggee evaluation is needed for presentation.
"""

import ast
import re
from collections import Counter
from pathlib import PurePath

from ocotillo import names
from ocotillo.runtime.printer import write_string

_BINDING = re.compile(re.escape(names.DEBUG_BINDING_PREFIX) + r"(\d+)_([0-9a-f]*)\Z")


def scheme_frame(frame):
    path = frame.get("source", {}).get("path", "")
    return PurePath(path).suffix.lower() in (".scm", ".sld")


def display_name(name):
    match = _BINDING.fullmatch(name)
    if match:
        try:
            spelling = bytes.fromhex(match[2]).decode("utf8")
        except (ValueError, UnicodeError):
            return name
        # A Python frame can retain more than one binding of the same
        # Scheme spelling. Never imply that an arbitrary one is in scope.
        return f"{spelling} [binding {match[1]}]"
    if name.startswith(names.PRIVATE) and not name.startswith(names.KEYWORD_PREFIX):
        return name
    if name.isidentifier():
        spelling = names.demunge(name)
        if names.munge(spelling) == name:
            return spelling
    return name


def _literal_value(value):
    # Python containers may hold foreign objects with arbitrary reprs.
    # Only translate bounded, complete literal data of known types.
    kind = type(value)
    if kind in (bool, int, float, complex, str, bytes, type(None)):
        return kind not in (bytes, type(None))
    if kind is tuple:
        return not value
    if kind is list:
        return all(_literal_value(item) for item in value)
    return False


def display_value(value, type_name):
    if type_name == "bool":
        return {"True": "#t", "False": "#f"}.get(value, value)
    if type_name not in ("str", "MutableString", "list") or len(value) > 4096:
        # Pair and Symbol already supply their Scheme repr in the runtime.
        return value
    try:
        datum = ast.literal_eval(value)
        if type(datum) not in (str, list) or not _literal_value(datum):
            return value
        return write_string(datum)
    except (ValueError, SyntaxError, TypeError, RecursionError, OverflowError):
        return value


class Presentation:
    """Correlate requests, frame IDs and root scope references for one session."""

    def __init__(self):
        self.pending = {}
        self.frames = set()
        self.scopes = set()
        self.labels = {}
        self.generation = 0

    def reset(self):
        self.frames.clear()
        self.scopes.clear()
        self.labels.clear()
        self.generation += 1

    def request(self, message):
        if message.get("type") != "request":
            return
        command = message.get("command")
        args = message.get("arguments", {})
        if command in ("stackTrace", "scopes", "variables", "setVariable"):
            self.pending[message["seq"]] = (self.generation, command, dict(args))
        if command == "setVariable":
            ref = args.get("variablesReference")
            name = args.get("name")
            if ref in self.scopes:
                args["name"] = self.labels.get(ref, {}).get(name, name)

    def response(self, message):
        if message.get("type") == "event":
            if message.get("event") in ("continued", "stopped", "terminated", "exited"):
                self.reset()
            return
        if message.get("type") != "response":
            return
        pending = self.pending.pop(message.get("request_seq"), None)
        if not pending or not message.get("success"):
            return
        generation, command, args = pending
        if generation != self.generation:
            return
        body = message.get("body", {})
        if command == "stackTrace":
            for frame in body.get("stackFrames", ()):
                if scheme_frame(frame):
                    self.frames.add(frame["id"])
                    frame["name"] = display_name(frame["name"])
        elif command == "scopes" and args.get("frameId") in self.frames:
            for scope in body.get("scopes", ()):
                if scope.get("presentationHint") in ("locals", "globals") or (
                    scope.get("name", "").lower() in ("locals", "globals")
                ):
                    ref = scope.get("variablesReference", 0)
                    if ref:
                        self.scopes.add(ref)
        elif command == "variables" and args.get("variablesReference") in self.scopes:
            self.variables(args["variablesReference"], body.get("variables", ()))
        elif command == "setVariable" and args.get("variablesReference") in self.scopes:
            if "value" in body:
                body["value"] = display_value(body["value"], body.get("type"))

    def variables(self, ref, variables):
        labels = self.labels.setdefault(ref, {})
        proposed = [display_name(variable["name"]) for variable in variables]
        counts = Counter(proposed)
        raw_names = {variable["name"] for variable in variables}
        for variable, label in zip(variables, proposed):
            raw = variable["name"]
            # Avoid ambiguous display labels, including when the client
            # requests one page of a large scope at a time.
            if (counts[label] > 1 or (label in raw_names and label != raw)
                    or labels.get(label, raw) != raw):
                label = raw
            labels[label] = raw
            variable["name"] = label
            if "value" in variable:
                variable["value"] = display_value(variable["value"], variable.get("type"))

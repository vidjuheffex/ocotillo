"""Read-only reporting for interactive compilation."""

import sys

from ocotillo import names
from ocotillo.lang import ir
from ocotillo.runtime.printer import write_string


def _group(opening, fields, closing, depth):
    """Keep short subexpressions together and indent longer children."""
    text = opening + ", ".join(fields) + closing
    if len(text) + 2 * depth <= 90 and "\n" not in text:
        return text
    indent = "  " * depth
    separator = "\n" + indent + "  "
    # Keep the binding name next to its definition or assignment.
    first = "" if fields and fields[0].startswith("name=") else separator
    return opening + first + ("," + separator).join(fields) + "\n" + indent + closing


def _format(value, depth=0):
    """Render expanded nodes without following lexical environments or loop back edges."""
    if depth >= 32:
        return "…"
    if isinstance(value, ir.Variable):
        return value.name.name
    if isinstance(value, ir.Const):
        return f"Const({write_string(value.value)})"
    if isinstance(value, ir.Node):
        fields = []
        for field in value.__slots__:
            if field in ("env", "continues", "binding", "rules"):
                continue
            item = getattr(value, field, None)
            if item is None or item is False:
                continue
            if field == "name" and type(item) is str:
                item = names.demunge(item)
            fields.append(f"{field}={_format(item, depth + 1)}")
        return _group(type(value).__name__ + "(", fields, ")", depth)
    if type(value) in (list, tuple):
        return _group("[", [_format(item, depth + 1) for item in value], "]", depth)
    if type(value) in (str, bool, int, float):
        return str(value)
    return f"<{type(value).__name__}>"


class Diagnostics:
    """Report the compiler's existing decisions and emitted units to stderr."""

    def __init__(self, show_python, show_ir, show_cps, echo):
        self.python = echo if show_python else None
        self.show_ir = show_ir
        self.show_cps = show_cps

    def expanded(self, node, mode):
        """Observe the expansion before emission annotates its variables."""
        if self.show_ir:
            try:
                text = _format(node)
            except (RecursionError, ValueError):
                text = f"{type(node).__name__} (too large to render)"
            print("[IR]", text, file=sys.stderr)
        if self.show_cps and mode != "persistent":
            self.selection(node, False, "direct compilation requested")

    def selection(self, node, selected, reason):
        """Describe the decision for one top-level definition or expression."""
        name = names.demunge(node.name) if isinstance(node, ir.Define) else type(node).__name__
        path = "CPS" if selected else "direct"
        print(f"[{path}] {name} — {reason or 'no resumable dependency'}", file=sys.stderr)

    def direct(self, unit):
        """Unparse direct code only when the user requested Python."""
        if self.python:
            try:
                text = unit.python
            except (RecursionError, ValueError):
                text = "# Python unit too large to render"
            self.python(text)

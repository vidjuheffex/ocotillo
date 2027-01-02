"""Plan body-only edits without evaluating a candidate library."""

import re
from dataclasses import dataclass
from pathlib import Path
from types import FunctionType

from ocotillo import names
from ocotillo.lang import cps_selection, expand, ir
from ocotillo.lang.read import LocatedSourceReader, SourceReader
from ocotillo.runtime.control_runtime import SchemeError, tail_entry
from ocotillo.runtime.pairs import py_to_list
from ocotillo.runtime.symbols import Symbol, string_to_symbol


def refuse(reason, path, detail, binding=False, line=False):
    """Expose a stable reason and location through error-object-irritants."""
    raise SchemeError(str(detail), py_to_list([string_to_symbol(reason), str(path), binding, line]))


@dataclass(frozen=True)
class Procedure:
    symbol: Symbol
    path: str
    line: int
    text: str


@dataclass(frozen=True)
class Plan:
    fragments: dict[str, list[str]]
    procedures: dict[str, Procedure]

    def bindings(self, module):
        """Pin only locally defined functions, including direct tail-call wrappers."""
        result = {}
        for key in self.procedures:
            value = module.globals.get(key)
            if type(value) is FunctionType:
                raw = tail_entry(value)
                if raw.__globals__ is module.globals and raw.__name__ == key:
                    result[key] = value
        return result

    def changes(self, previous, originals, module):
        """Require identical source outside corresponding procedure bodies."""
        if self.procedures.keys() != previous.procedures.keys():
            refuse("structure", next(iter(self.fragments)), "procedure set changed")
        for path, parts in self.fragments.items():
            if parts != previous.fragments.get(path):
                refuse("structure", path, "source outside procedure bodies changed")
        changes = []
        for key, proc in self.procedures.items():
            if proc.text == previous.procedures[key].text:
                continue
            if (key not in originals or module.globals.get(key) is not originals[key]
                    or key in module.assigned or key in module.origins or key in module.macros):
                refuse("binding", proc.path, "procedure is not stable", proc.symbol, proc.line)
            changes.append(proc)
        return changes


def plan(root, sources, module):
    """Index direct definitions in library begin clauses and plain includes."""
    fragments = {}
    procedures = {}
    variables = set()

    def visit(path, library):
        if path in fragments or path not in sources:
            refuse("provenance", path, "repeated or unrecorded include")
        text = sources[path]
        # Reader directives and shared datums can cross a procedure boundary.
        if re.search(r"#!|#\d+[=#]", text):
            refuse("reader", path, "reader directives and datum labels are unsupported")
        fragments[path] = parts = []
        cursor = 0
        reader = LocatedSourceReader(text, path)
        try:
            forms = list(reader)
        except SyntaxError as exc:
            refuse("parse", path, exc, line=exc.lineno or False)
        if library:
            if len(forms) != 1 or not forms[0].items or forms[0].items[0].symbol != "define-library":
                refuse("structure", path, "expected one library declaration")
            forms = forms[0].items[2:]

        def scan(form, clause):
            nonlocal cursor
            items = form.items
            if not items:
                return
            head = items[0].symbol
            if not clause and head in ("begin", "include"):
                expected = expand.BEGIN if head == "begin" else expand.INCLUDE
                if module.get(items[0].datum) is not expected:
                    refuse("structure", path, "shadowed declaration syntax")
            if head == "begin":
                for child in items[1:]:
                    scan(child, False)
            elif head == "include":
                for item in items[1:]:
                    if type(item.datum) is not str:
                        refuse("structure", path, "expected literal include path")
                    visit(str(Path(root).resolve().parent / item.datum), False)
            elif not clause and head == "define" and len(items) >= 3:
                if items[1].symbol:
                    variables.add(names.munge(items[1].symbol))
                    return
                if not items[1].items:
                    return
                name = items[1].items[0]
                if not name.symbol or form.tail is not None:
                    refuse("structure", path, "unsupported procedure definition")
                key = names.munge(name.symbol)
                if key in procedures:
                    refuse("ambiguous", path, "duplicate procedure", name.datum)
                # Freeze everything through the argument list and resume at
                # the closing parenthesis. Only the intervening text can vary.
                parts.append(text[cursor:items[1].end])
                cursor = form.end - 1
                line = reader.position(form.start)[0]
                procedures[key] = Procedure(name.datum, path, line, text[form.start:form.end])

        for form in forms:
            scan(form, library)
        parts.append(text[cursor:])

    visit(str(Path(root).absolute()), True)
    if variables.intersection(procedures):
        refuse("ambiguous", root, "procedure has multiple definitions")
    if fragments.keys() != sources.keys():
        refuse("provenance", root, "unsupported source dependency")
    return Plan(fragments, procedures)


class BodyExpander(expand.Expander):
    """Use the ordinary lambda expander with compile-time effects disabled."""

    def __init__(self, module, reader):
        super().__init__(module, filename=reader.filename, positions=reader.positions,
                         observer=self.check_write)
        self.remaining = 100_000

    def check_write(self, identifier, binding, role, env):
        """Reject foreign writes before set! marks the other module's metadata."""
        if (role == "write" and type(binding) is expand.Global
                and binding.module is not self.module):
            raise SyntaxError(f"assignment outside the library: {expand.source(identifier)}")

    def step(self):
        self.remaining -= 1
        if self.remaining < 0:
            raise SyntaxError("macro expansion limit exceeded")

    def invoke_macro(self, binding, form, env, *, assignment=False):
        # Check the resolved transformer on every step, including syntax
        # introduced by a template. Never trust the keyword's spelling.
        if type(binding) not in (expand.IdentifierSyntax, expand.SyntaxRules):
            keyword = (form.cdr.car if assignment else
                       form.car if type(form) is expand.Pair else form)
            raise SyntaxError(f"unsupported macro in edited body: {expand.source(keyword)}")
        self.step()
        return super().invoke_macro(binding, form, env, assignment=assignment)

    def access(self, identifier):
        if super().access(identifier) is not None:
            raise SyntaxError("Python interop in edited body")
        return None

    def python_value(self, module, attributes):
        raise SyntaxError("compile-time Python lookup in edited body")

    def read_include(self, path, fold_case, keep_case):
        raise SyntaxError("include inside edited body")

    def head_expand(self, form, env):
        form, binding = super().head_expand(form, env)
        if type(binding) is expand.Special and binding.name not in (
                "if", "begin", "lambda", "let", "let*", "letrec", "letrec*",
                "quote", "and", "or", "set!", "cond"):
            raise SyntaxError(f"unsupported syntax in edited body: {binding.name}")
        return form, binding


def expand_group(module, changes):
    """Validate every lambda before handing the group to normal CPS selection."""
    pending = []
    for proc in changes:
        key = names.munge(proc.symbol.name)
        reader = SourceReader("\n" * (proc.line - 1) + proc.text, proc.path)
        form = next(reader)
        expander = BodyExpander(module, reader)
        work = expand.macro_work.set(expander.step)
        assigned = module.assigned
        module.assigned = assigned.copy()
        try:
            if expander.head_binding(form, module) is not expand.DEFINE:
                raise SyntaxError("shadowed define")
            _, build = expander._parse_define(form)
            value = build(module, key)
            if not isinstance(value, ir.Lambda) or module.assigned != assigned:
                raise SyntaxError("new assignment or non-lambda definition")
            for node in cps_selection.children(value):
                if isinstance(node, ir.GlobalRef) and node.module is None:
                    if node.name not in module.globals:
                        raise SyntaxError(f"unbound variable {names.demunge(node.name)}")
                if isinstance(node, (ir.PyRef, ir.SetAttribute)):
                    raise SyntaxError("unsupported Python interop")
                if isinstance(node, ir.SetGlobal) and node.module is not None:
                    raise SyntaxError("assignment outside the library")
        except (SyntaxError, ValueError, TypeError, RecursionError) as exc:
            line = reader.position(expander.offset)[0] if expander.offset is not None else proc.line
            refuse("body", proc.path, f"{proc.path}:{line}: {exc}", proc.symbol, line)
        finally:
            expand.macro_work.reset(work)
            module.assigned = assigned
        pending.append((ir.Define(key, value), proc.path, proc.line, reader.position))
    return pending

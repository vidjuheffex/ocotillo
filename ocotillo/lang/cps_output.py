"""Write Python factories for persistent entries, without serializing live state."""

import ast
from functools import partial
from textwrap import indent

from ocotillo.lang import cps, ir
from ocotillo.lang.emit import Emitter
from ocotillo.runtime import control_runtime


_RUNTIME = "__import__('ocotillo.lang.python_cps', fromlist=['bind_entry'])"
_GLOBALS = "__import__('builtins').globals()"


class Output:
    def __init__(self, compiler, *, run=True):
        self.run = run
        self.compiler = compiler
        self.emitter = None
        self.parts = []
        self.steps = []

    def factory(self, lines, result, namespace, *, deferred=False):
        # Constants use the direct emitter's literal constructors. In particular,
        # symbols must be interned by the process importing the generated file.
        # The surrounding factory adds a level to Python's 99 indents.
        # Never write a cache file that cannot be parsed on its next load.
        if any(line.startswith(" " * (99 * 4)) for line in lines):
            raise NotImplementedError("CPS entry exceeds Python nesting limit")
        values = []
        for value in namespace["pool"]:
            if value is None or type(value) in (bool, str):
                values.append(repr(value))
            elif callable(value):
                values.append(f"__import__('builtins').{value.__name__}")
            else:
                if self.emitter is None:
                    self.emitter = Emitter(self.compiler.module)
                statements, expression = self.emitter.expression(ir.Const(value))
                self.parts.extend(ast.unparse(ast.fix_missing_locations(s)) for s in statements)
                values.append(ast.unparse(expression))
        name = f"_Z_cps_factory_{len(self.parts)}"
        args = ", ".join(namespace)
        body = indent("\n".join(lines), "    ")
        self.parts.append(f"def {name}({args}, **unused):\n{body}\n    return {result}")
        if deferred:
            # The factory carries the importing module's globals. Bind the
            # entry only if a later call actually supplies a CPS callback.
            return f"({name}, [{', '.join(values)}])"
        return f"{_RUNTIME}.bind_entry({name}, {_GLOBALS}, [{', '.join(values)}])"

    def selected(self, node, lines, result, namespace):
        entry = self.factory(lines, result, namespace)
        if not self.steps and isinstance(node, ir.Define) and isinstance(node.value, ir.Lambda):
            self.parts.append(f"{entry}()")
        else:
            # A capture in an initializer can revisit every remaining unit.
            self.steps.append(entry)

    def direct(self, node, source, resolve, references):
        from ocotillo.lang.python_cps import _compile

        pieces = [source]
        if isinstance(node, ir.Define):
            for name, body in _procedures(node):
                if body.keywords or not _callback(body, references, self.compiler.env):
                    continue
                try:
                    plan = cps.lower(body, resolve)
                    entry = _compile(plan, self.compiler.env, frozenset(), True,
                                     factory=partial(self.factory, deferred=True))
                except (NotImplementedError, RecursionError):
                    # An optional companion may exceed the host compiler's
                    # nesting limit or use an unsupported host expression.
                    # Only the direct procedure is available in that case.
                    continue
                pieces.append(f"{name}._scheme_cps_factory = {entry}")
        if self.steps:
            # Compile the suffix with the module itself. A later invocation
            # must update the same global locations, including emitter helpers.
            from symtable import symtable
            body = "\n".join(pieces)
            symbols = symtable(body, "<initializer>", "exec").get_symbols()
            writes = [s.get_name() for s in symbols if s.is_assigned() or s.is_imported()]
            if writes:
                body = "global " + ", ".join(writes) + "\n" + body
            name = f"_Z_cps_direct_{len(self.parts)}"
            self.parts.append(f"def {name}():\n" + indent(body or "pass", "    "))
            self.steps.append(name)
        else:
            self.parts.extend(pieces)

    def flush(self):
        if self.steps:
            self.parts.append(f"{_RUNTIME}.run_entries({_GLOBALS}, [{', '.join(self.steps)}])")
            self.steps.clear()

    def python(self):
        return "\n\n".join(self.parts) + "\n" if self.parts else ""


def _procedures(node):
    if isinstance(node.value, ir.Lambda):
        yield node.name, node.value
    elif (isinstance(node.value, ir.Call)
          and cps.internal_control(node.value.function) is cps.Control.CASE_LAMBDA):
        for i, body in enumerate(node.value.arguments[1:]):
            yield f"{node.name}._scheme_clauses[{i}]", body


def _callback(proc, references, env):
    # A zero-argument wrapper can observe the handler installed by its caller.
    if not proc.parameters:
        return any(isinstance(ref, ir.GlobalRef)
                   and env.get(ref.name) is control_runtime.current_exception_handler
                   for ref in references)

    # A procedure can call its parameter or forward it to another procedure
    # whose callback would have to return through this one.
    return any(isinstance(ref, ir.LocalRef) and ref.variable in proc.parameters
               for call in references if isinstance(call, ir.Call)
               for ref in (call.function, *call.arguments))

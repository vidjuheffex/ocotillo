"""Write Python factories for persistent entries, without serializing live state."""

import ast
import base64
import zlib
from functools import partial
from textwrap import indent

from ocotillo.lang import cps, ir
from ocotillo.lang.emit import Emitter
from ocotillo.runtime import arithmetic, control_runtime, pairs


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
                literal = value if isinstance(value, ir.SyntaxTemplate) else ir.Const(value)
                statements, expression = self.emitter.expression(literal)
                self.parts.extend(ast.unparse(ast.fix_missing_locations(s)) for s in statements)
                values.append(ast.unparse(expression))
        if deferred:
            # Keep lowered Python in the artifact. Ordinary imports only
            # load a bytes constant, even for a large continuation graph.
            payload = base64.b64encode(zlib.compress("\n".join(lines).encode(), 6))
            return f"({payload!r}, {result!r}, {_GLOBALS}, [{', '.join(values)}])"
        name = f"_Z_cps_factory_{len(self.parts)}"
        args = ", ".join(namespace)
        body = indent("\n".join(lines), "    ")
        self.parts.append(f"def {name}({args}, **unused):\n{body}\n    return {result}")
        return f"{_RUNTIME}.bind_entry({name}, {_GLOBALS}, [{', '.join(values)}])"

    def selected(self, node, lines, result, namespace):
        entry = self.factory(lines, result, namespace)
        if not self.steps and isinstance(node, ir.Define) and isinstance(node.value, ir.Lambda):
            self.parts.append(f"{entry}()")
        else:
            # A capture in an initializer can revisit every remaining unit.
            self.steps.append(entry)

    def direct(self, node, source, resolve, references, passive=()):
        from ocotillo.lang.python_cps import _compile

        pieces = [source]
        if isinstance(node, ir.Define):
            for name, body in _procedures(node):
                if body.keywords or name in passive:
                    continue
                if not _callback(body, references, passive, self.compiler.env):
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
        self.flush()
        return "\n\n".join(self.parts) + "\n" if self.parts else ""


def _procedures(node):
    if isinstance(node.value, ir.Lambda):
        yield node.name, node.value
    elif (isinstance(node.value, ir.Call)
          and cps.internal_control(node.value.function) is cps.Control.CASE_LAMBDA):
        for i, body in enumerate(node.value.arguments[1:]):
            yield f"{node.name}._scheme_clauses[{i}]", body


_DATA_OPERATIONS = (
    arithmetic.add, arithmetic.sub, arithmetic.mul, arithmetic.div,
    arithmetic.num_eq, arithmetic.num_lt, arithmetic.num_gt, arithmetic.num_le,
    arithmetic.num_ge, pairs.cons, pairs.car, pairs.cdr, pairs.scheme_list,
    pairs.null_q, pairs.pair_q, pairs.reverse, pairs.scheme_length, pairs.list_ref,
    pairs.vector_q, pairs.vector_length, pairs.vector_ref, pairs.vector_set_bang,
    pairs.make_vector, pairs.scheme_vector, pairs.vector_to_list, pairs.list_to_vector,
)


# Keep the functions alive above. The identity lookup must not call a
# foreign value's equality or hashing methods during compilation.
_DATA_IDS = frozenset(map(id, _DATA_OPERATIONS))


def passive_targets(env, definitions, references):
    """Exclude procedures which only pass arguments to non-callback operations."""
    mutated = {ref.name for refs in references.values() for ref in refs
               if isinstance(ref, ir.SetGlobal) and ref.module is None}
    targets = {ref.name for refs in references.values() for ref in refs
               if isinstance(ref, ir.GlobalRef) and ref.module is None}
    passive = {name for name in targets.difference(definitions, mutated)
               if id(env.get(name)) in _DATA_IDS}
    # Start optimistic for mutually recursive forwarders. Remove any
    # path to an indirect call, an unknown callee or a mutable binding.
    candidates = {name for name, proc in definitions.items()
                  if isinstance(proc, ir.Lambda) and proc.parameters
                  and not proc.keywords and name not in mutated}
    while candidates:
        known = passive | candidates
        unsafe = {name for name in candidates
                  if _callback(definitions[name], references[name], known, env)}
        if not unsafe:
            break
        candidates -= unsafe
    return passive | candidates


def _sources(value):
    """Lexical variables and module bindings that may supply a result."""
    if isinstance(value, ir.LocalRef):
        yield value.variable
    elif isinstance(value, ir.GlobalRef) and value.module is None:
        yield value.name
    elif isinstance(value, ir.Call):
        # The result of a projection can be the callback. Include nested
        # accessors, e.g. ((car (vector-ref fs 0))), and user-defined ones.
        for operand in value.arguments:
            yield from _sources(operand)
    elif isinstance(value, ir.If):
        yield from _sources(value.consequent)
        yield from _sources(value.alternate)
    elif isinstance(value, ir.Seq) and value.items:
        yield from _sources(value.items[-1])
    elif isinstance(value, ir.Let):
        yield from _sources(value.body)


def callback_body(body, env):
    """Analyze a direct procedure once, after its module has initialized."""
    refs = tuple(cps.children(body))
    return _callback(body, refs, passive_targets(env, {}, {None: refs}), env)


def _callback(proc, references, passive, env):
    # A procedure can need a companion even without a callback argument.
    # Returning from an outer handler must resume its suspended computation.
    if any(isinstance(ref, ir.GlobalRef) and
           (env.get(ref.name) is control_runtime.raise_continuable or
            env.get(ref.name) is control_runtime.current_exception_handler)
           for ref in references):
        return True
    if not proc.parameters and proc.rest is None:
        return False

    sources = (*proc.parameters, proc.rest) if proc.rest is not None else proc.parameters
    return uses_callback(references, passive, sources)


def uses_callback(references, passive, sources):
    # Trace possible callees back through lexical aliases. Assignments can
    # run out of source order and form cycles, so visit each variable once.
    aliases = {}
    pending = []
    for ref in references:
        if isinstance(ref, ir.Let):
            for var, value in zip(ref.variables, ref.values):
                aliases.setdefault(var, []).extend(_sources(value))
        elif isinstance(ref, ir.SetLocal):
            aliases.setdefault(ref.variable, []).extend(_sources(ref.value))
        elif isinstance(ref, ir.Call):
            target = ref.function
            if isinstance(target, ir.GlobalRef) and target.module is None and target.name in passive:
                continue
            pending.extend(_sources(target))
            for arg in ref.arguments:
                pending.extend(_sources(arg))
    seen = set()
    while pending:
        var = pending.pop()
        if var in sources:
            return True
        if var not in seen:
            seen.add(var)
            pending.extend(aliases.get(var, ()))
    return False

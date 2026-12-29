"""Conservative proofs over expanded loops and list callbacks.

The resolved IR, not source spellings, determines whether an induction
variable remains an exact nonnegative integer. The emitter can use the
facts for guarded vector access without assuming anything about the
receiver or the caller's actual run-time bound.
"""

from copy import copy
from dataclasses import dataclass

from ocotillo.lang import ir


def list_callback(procedure, parameters):
    """Copy a small callback expression into a loop with fresh parameters.

    Keep references to the enclosing bindings, including assignment targets.
    The original lambda is still needed if the iterator has been replaced.
    Exclude nested bindings and closures so no per-call location can escape.
    """
    if (procedure.rest is not None or procedure.keywords is not None
            or len(parameters) != len(procedure.parameters)
            or any(p.assigned or p.captured for p in procedure.parameters)):
        return None
    replacements = dict(zip(procedure.parameters, parameters))

    def inline(node, *, inside_call=False):
        kind = type(node)
        if kind is ir.LocalRef:
            if node.variable in replacements:
                return ir.LocalRef(replacements[node.variable])
            return node
        if kind is ir.Const and node.literal_builder is not None:
            return None
        if kind in (ir.Const, ir.GlobalRef, ir.PyRef):
            return node
        if kind is ir.SetLocal:
            value = inline(node.value, inside_call=inside_call)
            if value is None:
                return None
            result = copy(node)
            result.value = value
            return result
        if kind is ir.Call:
            # Duplicating nested procedure calls in the fallback and the
            # loop adds compilation cost for little saving in dispatch.
            if (inside_call or node.keywords is not None
                    or type(node.function) not in (ir.GlobalRef, ir.LocalRef, ir.PyRef)):
                return None
            inside_call = True
        elif kind is not ir.Primitive:
            return None
        arguments = [inline(arg, inside_call=inside_call) for arg in node.arguments]
        if any(arg is None for arg in arguments):
            return None
        result = copy(node)
        result.arguments = arguments
        if kind is ir.Call:
            result.function = inline(node.function)
            result.tail = False
        return result

    return inline(procedure.body)


def _integer(node):
    return (type(node) is ir.Const and node.literal_builder is None
            and type(node.value) is int)


def _reference(node, variable):
    return type(node) is ir.LocalRef and node.variable is variable


def _increment(node, variable):
    """Return a nonnegative literal increment, or None for an unknown step."""
    if _reference(node, variable):
        return 0
    if type(node) is ir.Primitive and node.operator == "+" and len(node.arguments) == 2:
        left, right = node.arguments
        if _reference(left, variable) and _integer(right) and right.value >= 0:
            return right.value
        if _reference(right, variable) and _integer(left) and left.value >= 0:
            return left.value
    return None


def nonnegative_inductions(loop):
    """Prove the initial value and every back edge for unassigned counters."""
    if not loop.simple or not loop.tag.self_calls:
        return frozenset()
    return frozenset(
        variable
        for index, (variable, initial) in enumerate(zip(loop.parameters, loop.values))
        if not variable.assigned and not variable.captured
        and _integer(initial) and initial.value >= 0
        and all(_increment(call.arguments[index], variable) is not None
                for call in loop.tag.self_calls)
    )


@dataclass(frozen=True, slots=True)
class ScalarFacts:
    """Exact Python scalar type and optional inclusive integer bounds."""
    kind: type
    lower: int | None = None
    upper: int | None = None

    def fits(self, lower, upper=None):
        """Prove an integer lies in the half-open interval [lower, upper)."""
        return (self.kind is int and self.lower is not None and self.lower >= lower
                and (upper is None or self.upper is not None and self.upper < upper))


# All supported packed integer ranges fit within these limits. Widen larger
# bounds rather than evaluating arbitrarily large integer expressions at
# compile time: this is a proof, not constant folding.
_LIMIT = 1 << 64


def _integer_facts(lower, upper):
    lower = None if lower is None or lower < -_LIMIT else min(lower, _LIMIT)
    upper = None if upper is None or upper > _LIMIT else max(upper, -_LIMIT)
    return ScalarFacts(int, lower, upper)


def _combine_integer(operator, left, right):
    a, b, c, d = left.lower, left.upper, right.lower, right.upper
    if operator == "+":
        return _integer_facts(a + c if a is not None and c is not None else None,
                              b + d if b is not None and d is not None else None)
    if operator == "-":
        return _integer_facts(a - d if a is not None and d is not None else None,
                              b - c if b is not None and c is not None else None)
    if None not in (a, b, c, d):
        products = (a * c, a * d, b * c, b * d)
        return _integer_facts(min(products), max(products))
    if left.fits(0) and right.fits(0):
        return _integer_facts(a * c, b * d if b is not None and d is not None else None)
    return ScalarFacts(int)


def scalar_facts(node, inductions):
    """Prove scalar facts only for literal data, counters and native arithmetic.

    The actual operands still execute at run time (including exceptions).
    Unknown calls, rebound arithmetic, arbitrary locals and foreign Python
    numbers cannot establish a proof. No vector representation or global
    procedure binding is assumed invariant across calls or iterations.
    """
    if type(node) is ir.Const and node.literal_builder is None:
        if type(node.value) is int:
            return _integer_facts(node.value, node.value)
        if type(node.value) is float:
            return ScalarFacts(float)
    if type(node) is ir.LocalRef and node.variable in inductions:
        return ScalarFacts(int, lower=0)
    if type(node) is not ir.Primitive or node.operator not in ("+", "-", "*"):
        return None
    arguments = [scalar_facts(argument, inductions) for argument in node.arguments]
    if not arguments or any(argument is None for argument in arguments):
        return None
    if any(argument.kind is float for argument in arguments):
        return ScalarFacts(float)
    if len(arguments) == 1:
        # The emitter's unary primitive is negation.
        argument = arguments[0]
        return _integer_facts(-argument.upper if argument.upper is not None else None,
                              -argument.lower if argument.lower is not None else None)
    result = arguments[0]
    for argument in arguments[1:]:
        result = _combine_integer(node.operator, result, argument)
    return result


def _terminal(node):
    """Final expression of a straight-line body, possibly with local bindings."""
    while True:
        if type(node) is ir.Seq:
            node = node.items[-1]
        elif type(node) is ir.Let:
            node = node.body
        elif type(node) is ir.Scope and node.items[-1][0] is None:
            node = node.items[-1][1]
        else:
            return node


def _has_vector_access(node):
    """Look for a vector access in the loop itself, not a nested procedure."""
    kind = type(node)
    if kind is ir.Call:
        return node.vector_access is not None or any(
            _has_vector_access(arg) for arg in node.arguments
        )
    if kind is ir.Primitive:
        return any(_has_vector_access(arg) for arg in node.arguments)
    if kind is ir.Seq:
        return any(map(_has_vector_access, node.items))
    if kind is ir.Let:
        return any(map(_has_vector_access, node.values)) or _has_vector_access(node.body)
    if kind is ir.Scope:
        return any(_has_vector_access(value) for _, value in node.items)
    if kind is ir.If:
        return any(map(_has_vector_access, (node.test, node.consequent, node.alternate)))
    return False


@dataclass(frozen=True, slots=True)
class CountedLoop:
    counter: ir.Variable
    bound: ir.Node
    work: ir.Node
    result: ir.Node
    # True if the original test is the condition for another iteration.
    test_continues: bool


def counted_vector_loop(loop, inductions):
    """Recognize a single unit-step back edge and invariant termination test.

    Handle (= i n), (>= i n) and (< i n) with the corresponding exit/work
    branches. The bound must be an exact integer literal or a stable lexical
    reference outside this loop. A run-time guard checks the latter's actual
    type and order; other values retain the original comparison semantics.
    """
    body = loop.body
    if not inductions or type(body) is not ir.If:
        return None
    test = body.test
    if (type(test) is not ir.Primitive or test.operator not in ("==", ">=", "<")
            or len(test.arguments) != 2):
        return None
    index, bound = test.arguments
    if type(index) is not ir.LocalRef or index.variable not in inductions:
        return None
    counter = index.variable
    if not (_integer(bound) or (
        type(bound) is ir.LocalRef and bound.variable not in loop.parameters
        and not bound.variable.assigned and not bound.variable.boxed
    )):
        return None
    test_continues = test.operator == "<"
    work, result = ((body.consequent, body.alternate) if test_continues
                    else (body.alternate, body.consequent))
    step = _terminal(work)
    if (type(step) is not ir.Call or step.continues is not loop.tag
            or loop.tag.self_calls != [step]
            or _increment(step.arguments[loop.parameters.index(counter)], counter) != 1
            or not _has_vector_access(work)):
        return None
    return CountedLoop(counter, bound, work, result, test_continues)


def native_arithmetic(node, known):
    """A result represented by a built-in int or float, without untrusted calls."""
    if type(node) is ir.Const:
        return node.literal_builder is None and type(node.value) in (int, float)
    if type(node) is ir.LocalRef:
        return node.variable in known
    return (type(node) is ir.Primitive and node.operator in ("+", "-", "*")
            and all(native_arithmetic(arg, known) for arg in node.arguments))


def numeric_inductions(loop, known):
    """Keep a candidate only if every simultaneous back edge preserves its type."""
    if not loop.simple or not loop.tag.self_calls:
        return known
    candidates = {
        v: index for index, (v, initial) in enumerate(zip(loop.parameters, loop.values))
        if not v.assigned and not v.captured and native_arithmetic(initial, known)
    }
    while candidates:
        facts = known.union(candidates)
        rejected = [v for v, index in candidates.items()
                    if any(not native_arithmetic(call.arguments[index], facts)
                           for call in loop.tag.self_calls)]
        if not rejected:
            return facts
        for v in rejected:
            del candidates[v]
    return known


def integer_recursion(procedure, name):
    """Recognize closed, pure integer recursion under an entry guard.

    All inputs, intermediate values and exits must stay integer. In
    particular comparisons only feed tests, never arithmetic. No stores,
    callbacks, global operands, or other effects may invalidate the proof.
    Keep tail loops and non-tail recursion separate.
    """
    if (type(name) is not str or type(procedure) is not ir.Lambda
            or not 1 <= len(procedure.parameters) <= 4 or type(procedure.body) is not ir.If):
        return None
    parameters = procedure.parameters
    calls = set()

    pending = [procedure.body]
    while pending:
        node = pending.pop()
        if _integer(node) or (type(node) is ir.LocalRef and node.variable in parameters):
            continue
        if type(node) is ir.Primitive and node.operator in ("+", "-", "*"):
            pending.extend(node.arguments)
        elif type(node) is ir.If:
            test = node.test
            if type(test) is not ir.Primitive or test.operator not in ir.Primitive.COMPARISONS:
                return None
            pending.extend(test.arguments)
            pending.extend((node.consequent, node.alternate))
        elif (type(node) is ir.Call and type(node.function) is ir.GlobalRef
              and node.function.module is None and node.function.name == name
              and node.keywords is None and len(node.arguments) == len(parameters)):
            calls.add("tail" if node.tail else "recursive")
            pending.extend(node.arguments)
        else:
            return None
    return calls.pop() if len(calls) == 1 else None


@dataclass(frozen=True, slots=True)
class BufferedCallback:
    item: ir.Variable
    body: ir.Node
    integers: bool


def _integer_expression(node, inputs):
    if type(node) is ir.LocalRef:
        return node.variable in inputs
    if type(node) is ir.Primitive and node.operator in ("+", "-", "*"):
        return all(_integer_expression(arg, inputs) for arg in node.arguments)
    return _integer(node)


def _integer_pipeline(node, x, mapper, y, visitor):
    # Only a private, integer-initialized accumulator may be trusted over
    # the whole traversal. No other calls or aliases can change its value.
    if (type(visitor) is not ir.SetLocal or visitor.variable not in node.variables[:-1]
            or len(node.body.items) != 2 or not _reference(node.body.items[1], visitor.variable)):
        return False
    state = visitor.variable
    return (_integer(node.values[node.variables.index(state)])
            and _integer_expression(mapper, (x,))
            and _integer_expression(visitor.value, (y, state)))


def private_map(node):
    """A map result whose only use is the next for-each's input.

    Keep the two traversals separate. In particular the mapper may fail or
    change the for-each binding before any consumer callback should run.
    """
    if type(node.body) is not ir.Seq or len(node.body.items) < 2 or not node.values:
        return None
    producer = node.values[-1]
    consumer = node.body.items[0]
    binding = node.variables[-1]
    if (type(producer) is ir.Call and producer.list_op and producer.list_op[1] == "map_"
            and type(consumer) is ir.Call and consumer.list_op and consumer.list_op[1] == "for_each"
            and not consumer.tail and not binding.assigned and not binding.captured
            and binding.references == 1
            and _reference(consumer.arguments[1], binding)):
        x, y = ir.Variable("_Z_item"), ir.Variable("_Z_item")
        mapper = list_callback(producer.arguments[0], [x])
        visitor = list_callback(consumer.arguments[0], [y])
        if mapper is not None and visitor is not None:
            integers = _integer_pipeline(node, x, mapper, y, visitor)
            return BufferedCallback(x, mapper, integers), BufferedCallback(y, visitor, integers)
    return None


@dataclass(frozen=True, slots=True)
class Accumulator:
    """A closed factory for a single numeric cell and its update operation."""

    initial: int
    operator: str
    state_first: bool


def accumulator_factory(procedure):
    """Recognize a numeric update that returns the new state on each call."""
    outer = procedure.body
    if (type(outer) is not ir.Let or len(outer.values) != 1 or not _integer(outer.values[0])
            or len(procedure.parameters) != 1 or procedure.rest is not None or procedure.keywords is not None):
        return None
    closure = outer.body
    if (type(closure) is not ir.Lambda or closure.parameters or closure.rest is not None
            or closure.keywords is not None
            or type(closure.body) is not ir.Seq or len(closure.body.items) != 2):
        return None
    state = outer.variables[0]
    step = procedure.parameters[0]
    update, result = closure.body.items
    if (type(update) is not ir.SetLocal or update.variable is not state
            or not _reference(result, state) or type(update.value) is not ir.Primitive
            or update.value.operator not in ("+", "-", "*") or len(update.value.arguments) != 2):
        return None
    left, right = update.value.arguments
    first = _reference(left, state) and _reference(right, step)
    if first or (_reference(left, step) and _reference(right, state)):
        return Accumulator(outer.values[0].value, update.value.operator, first)
    return None


def _replace_calls(node, binding, update):
    """Only copy straight-line code where the procedure cannot escape."""
    kind = type(node)
    if kind is ir.LocalRef:
        return None if node.variable is binding else node
    if kind is ir.Const:
        return node if node.literal_builder is None else None
    if (kind is ir.Call and not node.arguments and node.keywords is None
            and _reference(node.function, binding)):
        return update
    if kind is ir.Seq:
        children = node.items
    elif kind is ir.Primitive and node.operator in ir.Primitive.COMPARISONS and len(node.arguments) > 2:
        return None
    elif kind is ir.Primitive or (kind is ir.Call and node.continues is not None):
        children = node.arguments
    else:
        return None
    values = []
    for child in children:
        value = _replace_calls(child, binding, update)
        if value is None:
            return None
        values.append(value)
    result = copy(node)
    if kind is ir.Seq:
        result.items = values
    else:
        result.arguments = values
    return result


def inline_accumulator(node, factories, known):
    """Replace a nonescaping closure with a fresh local, subject to identity."""
    if len(node.values) != 1:
        return None
    call = node.values[0]
    binding = node.variables[0]
    if (type(call) is not ir.Call or type(call.function) is not ir.GlobalRef
            or call.function.module is not None or call.keywords is not None or len(call.arguments) != 1
            or binding.assigned or binding.captured or not 1 <= binding.references <= 8):
        return None
    entry = factories.get(call.function.name)
    step = call.arguments[0]
    if entry is None or not (_integer(step) or (type(step) is ir.LocalRef and step.variable in known)):
        return None
    alias, factory = entry
    if type(factory) is not Accumulator:
        return None
    state = ir.Variable("_Z_state")
    args = [ir.LocalRef(state), step]
    if not factory.state_first:
        args.reverse()
    update = ir.SetLocal(state, ir.Primitive(factory.operator, args))
    body = _replace_calls(node.body, binding, update)
    if body is not None:
        return alias, state, factory.initial, body
    return None


@dataclass(frozen=True, slots=True)
class Composition:
    parameter: object
    doc: str | None
    order: tuple[int, ...]


def composition_factory(procedure):
    """Identify a factory returning a closed chain of unary parameter calls."""
    inner = procedure.body
    params = procedure.parameters
    if (type(inner) is not ir.Lambda or not 2 <= len(params) <= 4
            or procedure.rest is not None or procedure.keywords is not None
            or len(inner.parameters) != 1 or inner.rest is not None or inner.keywords is not None):
        return None
    argument = inner.parameters[0]
    node = inner.body
    order = []
    while (type(node) is ir.Call and node.keywords is None and len(node.arguments) == 1
           and type(node.function) is ir.LocalRef and node.function.variable in params):
        order.append(params.index(node.function.variable))
        node = node.arguments[0]
    if _reference(node, argument) and sorted(order) == list(range(len(params))):
        return Composition(argument.name, inner.doc, tuple(reversed(order)))
    return None


def integer_composition(call, factories):
    """Only inline closed arithmetic lambdas with integer-preserving results."""
    if (type(call.function) is not ir.GlobalRef or call.function.module is not None
            or call.keywords is not None or call.tail):
        return None
    entry = factories.get(call.function.name)
    if entry is None:
        return None
    alias, factory = entry
    if type(factory) is not Composition or len(call.arguments) != len(factory.order):
        return None
    value = ir.Variable(factory.parameter)
    stages = []
    for index in factory.order:
        fn = call.arguments[index]
        if (type(fn) is not ir.Lambda or len(fn.parameters) != 1
                or not _integer_expression(fn.body, fn.parameters)):
            return None
        stage = list_callback(fn, [value])
        if stage is None:
            return None
        stages.append(stage)
    if not any(type(stage) is ir.Primitive for stage in stages):
        return None
    return alias, value, factory.doc, stages

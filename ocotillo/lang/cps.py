"""Experimental control selection and CPS lowering for Scheme programs.

Backends supply resolved primitive names. The output has explicit continuation
parameters, tail transfers and lexical cells, with no target language syntax.
"""

from dataclasses import dataclass

from ocotillo.lang import ir
from ocotillo.lang.cps_selection import (
    Control, children, internal_control as internal_control, select as select,
)


@dataclass(frozen=True, slots=True)
class Function:
    parameters: tuple
    body: object
    tag: object = None
    rest: object = None


@dataclass(frozen=True, slots=True)
class KeywordFunction:
    """Positional body with normalized trailing arguments for optional keywords."""
    function: Function
    names: tuple


@dataclass(frozen=True, slots=True)
class KeywordTransfer:
    operator: object
    continuation: object
    operands: tuple
    keywords: tuple
    spellings: tuple


@dataclass(frozen=True, slots=True)
class Capture:
    """Give receiver a reusable copy of this return point and dynamic path."""
    receiver: object
    continuation: object


@dataclass(frozen=True, slots=True)
class Receive:
    """Pass the producer's entire result packet to consumer in tail position."""
    consumer: object
    continuation: object


@dataclass(frozen=True, slots=True)
class Transfer:
    """Invoke operator with an explicit return continuation and atomic operands."""
    operator: object
    continuation: object
    operands: tuple


@dataclass(frozen=True, slots=True)
class Resume:
    continuation: object
    value: object


@dataclass(frozen=True, slots=True)
class Branch:
    test: object
    yes: object
    no: object


@dataclass(frozen=True, slots=True)
class Store:
    location: object
    value: object
    continuation: object


@dataclass(frozen=True, slots=True)
class Primitive:
    operator: str
    operands: tuple


@dataclass(frozen=True, eq=False, slots=True)
class Temp:
    """Identity is lexical. Separate procedures can reuse the same index."""
    index: int


@dataclass(frozen=True, slots=True)
class Join:
    parameter: Temp
    body: object


@dataclass(frozen=True, eq=False, slots=True)
class Extent:
    """One dynamic invocation. Identity distinguishes equal-looking siblings."""
    parent: "Extent | None"
    frame: object
    depth: int

    @classmethod
    def extend(cls, parent, frame):
        return cls(parent, frame, parent.depth + 1 if parent else 1)


def transition(active, target):
    """Find the shared ancestor and pending entries, innermost first.

    Exit up to (excluding) the ancestor, then enter in reverse sequence.
    A hook can capture the pending work, so the sequence must be reusable.
    """
    entering = []
    while active is not target:
        if active is None or (target is not None and active.depth < target.depth):
            entering.append(target)
            target = target.parent
        else:
            active = active.parent
    return active, tuple(entering)


def lower_program(nodes, resolve):
    """Give initializers and the final expression one shared return path."""
    if not nodes or isinstance(nodes[-1], ir.Define):
        raise SyntaxError("expected a final expression")
    body = [ir.SetGlobal(node.name, None, node.value) if isinstance(node, ir.Define)
            else node for node in nodes]
    return lower(ir.Lambda([], None, ir.Seq(body)), resolve)


def lower(procedure, resolve, *, loop_targets=None):
    """Lower expanded Scheme. A tail call receives its caller's continuation."""
    from itertools import count
    ids = count()

    def fresh():
        return Temp(next(ids))

    def bind(items, finish):
        values = tuple(fresh() for _ in items)
        body = finish(values)
        for item, arg in reversed(list(zip(items, values, strict=True))):
            body = visit(item, Join(arg, body))
        return body

    def function(params, body, tag=None, rest=None):
        k = fresh()
        return Function((k, *params), visit(body, k), tag, rest)

    def visit(node, k):
        match node:
            case ir.Const() | ir.LocalRef() | ir.CaseTest() | ir.SyntaxTemplate() | ir.Python():
                return Resume(k, node)
            case ir.GlobalRef() | ir.PyRef():
                control = resolve(node)
                if control is None and isinstance(node, ir.PyRef):
                    raise NotImplementedError(f"host reference in shared CPS: {node.module}{node.attributes}")
                return Resume(k, control if control is not None else node)
            case ir.Attribute(value=obj, attributes=attrs):
                return bind([obj], lambda vs: Resume(k, ir.Attribute(vs[0], attrs)))
            case ir.MethodCall(value=obj, method=method, arguments=args):
                # A bound method is an ordinary foreign call. Its receiver and
                # operands are evaluated before the opaque activation starts.
                return bind([ir.Attribute(obj, (method,)), *args],
                            lambda vs: Transfer(vs[0], k, vs[1:]))
            case ir.Lambda(keywords=None):
                return Resume(k, function(node.parameters, node.body, rest=node.rest))
            case ir.Call(function=ir.PyRef(module="ocotillo.runtime.keywords",
                                           attributes=("scheme_keyword_procedure",), constant=True),
                         arguments=[ir.Lambda() as proc]):
                keys = proc.keywords or ()
                body = function((*proc.parameters, *keys), proc.body)
                return Resume(k, KeywordFunction(body, tuple(v.fixed for v in keys)))
            case ir.Call(function=fn, arguments=args, keywords=keys) if keys:
                # The expander wraps operators with a spelling adapter for
                # Python calls. Preserve the original operator through capture.
                spellings = ()
                if (isinstance(fn, ir.Call) and isinstance(fn.function, ir.PyRef)
                        and fn.function.constant and fn.function.module == "ocotillo.runtime.keywords"
                        and fn.function.attributes == ("keyword_target",)):
                    fn, descriptor = fn.arguments
                    spellings = descriptor.value

                def transfer(vs):
                    end = 1 + len(args)
                    named = tuple((key, value) for (key, _), value in zip(keys, vs[end:], strict=True))
                    return KeywordTransfer(vs[0], k, vs[1:end], named, spellings)

                return bind([fn, *args, *(item for _, item in keys)], transfer)
            case ir.Call(function=fn, arguments=args) if not node.keywords:
                # Only resolved, immutable bindings can skip operator evaluation.
                if (isinstance(fn, (ir.GlobalRef, ir.PyRef))
                        and (op := resolve(fn)) is not None and op is not fn):
                    if op is Control.CASE_LAMBDA and isinstance(args[0], ir.Python):
                        # Clause descriptors are compiler literals, never executable host code.
                        args = [ir.Const([list(pair) for pair in args[0].value]), *args[1:]]
                    if op is Control.CALL_CC and len(args) == 1:
                        return bind(args, lambda vs: Capture(vs[0], k))
                    if op is Control.CALL_WITH_VALUES and len(args) == 2:
                        return bind(args, lambda vs: Transfer(vs[0], Receive(vs[1], k), ()))
                    return bind(args, lambda vs: Transfer(op, k, vs))
                return bind([fn, *args], lambda vs: Transfer(vs[0], k, vs[1:]))
            case ir.Primitive():
                return bind(node.arguments, lambda vs: Resume(k, Primitive(node.operator, vs)))
            case ir.Seq(items=items) if items:
                result = visit(items[-1], k)
                for item in reversed(items[:-1]):
                    result = visit(item, Join(fresh(), result))
                return result
            case ir.If():
                test, target = fresh(), fresh()
                branch = Branch(test, visit(node.consequent, target), visit(node.alternate, target))
                return Resume(Join(target, visit(node.test, Join(test, branch))), k)
            case ir.Scope():
                # Allocate every location before evaluating the first RHS.
                # Each re-entry observes the same lexical cells.
                for variable in node.variables:
                    variable.assigned = True
                body = ir.Seq([ir.SetLocal(v, rhs) if v is not None else rhs
                               for v, rhs in node.items])
                fn = function(node.variables, body)
                return Transfer(fn, k, tuple(ir.Const(None) for _ in node.variables))
            case ir.Let():
                fn = function(node.variables, node.body)
                return bind(node.values, lambda vs: Transfer(fn, k, vs))
            case ir.NamedLet() if not node.tag.assigned:
                fn = function(node.parameters, node.body, node.tag)
                if node.loop and loop_targets is not None:
                    fn = _tail_loop(fn, loop_targets)
                return bind(node.values, lambda vs: Transfer(fn, k, vs))
            case ir.SetLocal(variable=v) | ir.SetGlobal(name=v, module=None):
                return bind([node.value], lambda vs: Store(v, vs[0], k))
        raise NotImplementedError(f"CPS lowering: {type(node).__name__}")

    if not isinstance(procedure, ir.Lambda) or procedure.keywords:
        raise NotImplementedError("CPS requires a positional procedure")
    return function(procedure.parameters, procedure.body, rest=procedure.rest)


@dataclass(frozen=True, slots=True)
class TailLoop:
    """A named loop with local back edges and optional immediate returns."""
    body: object
    calls: int


@dataclass(frozen=True, slots=True)
class Repeat:
    parameters: tuple
    operands: tuple


@dataclass(frozen=True, slots=True)
class LoopCall:
    """Keep the original return point for any transfer out of this iteration."""
    index: int
    call: Transfer
    immediate: object


def _tail_loop(fn, fixed):
    """Replace only paths that can reuse the iteration's local bindings.

    A closure, capture or indirect call ends the optimized path. A fixed
    call can continue locally if it returns straight to its join. Otherwise
    the original join runs with this iteration's locals and a fresh loop
    activation handles the next iteration.
    """
    parent, *params = fn.parameters
    if any(v.assigned for v in params):
        return fn
    returns = {parent}
    self_refs = set()
    callees = set()
    repeats = calls = 0

    def visit(node, in_join=False):
        nonlocal repeats, calls
        match node:
            case Resume(Join(v, body), x) if isinstance(
                x, (ir.Const, ir.LocalRef, ir.GlobalRef, Temp, Primitive, Control)
            ):
                if isinstance(x, Temp) and x in returns:
                    returns.add(v)
                if isinstance(x, ir.LocalRef) and x.variable is fn.tag:
                    self_refs.add(v)
                if isinstance(x, ir.GlobalRef) and x.module is None and x.name in fixed:
                    callees.add(v)
                return Resume(Join(v, visit(body, in_join)), x)
            case Store(loc, value, Join(v, body)):
                return Store(loc, value, Join(v, visit(body, in_join)))
            case Branch(test, yes, no) if not in_join:
                return Branch(test, visit(yes), visit(no))
            case Transfer(Temp() as op, Temp() as k, args) if (
                op in self_refs and k in returns and len(args) == len(params)
            ):
                repeats += 1
                return Repeat(tuple(params), args)
            case Transfer(Temp() as op, Join(_, body), _) if not in_join and op in callees:
                # Only duplicate a straight-line suffix ending in a back edge.
                before = repeats
                immediate = visit(body, True)
                if repeats != before:
                    calls += 1
                    return LoopCall(calls - 1, node, immediate)
        return node

    body = visit(fn.body)
    if not repeats:
        return fn
    return Function(fn.parameters, TailLoop(body, calls), fn.tag)


@dataclass(frozen=True, slots=True)
class FoldLoop:
    """One traversal pushes operands, then unwinds them in reverse order."""
    operator: str
    parts: tuple


@dataclass(frozen=True, slots=True)
class Push:
    left: Temp
    parameters: tuple
    operands: tuple


@dataclass(frozen=True, slots=True)
class Finish:
    value: object


@dataclass(frozen=True, slots=True)
class Spill:
    body: object


def binary_return(join):
    """Recognize an evaluated left operand awaiting a call's result."""
    match join:
        case Join(parameter=v, body=Resume(
            continuation=Temp() as k,
            value=Primitive(operator=op, operands=(Temp() as left, right)),
        )) if right is v and left is not v and k is not v:
            return op, left, k
    return None


@dataclass(frozen=True, slots=True)
class _FoldLink:
    target: str
    operator: str
    part: Function


def _fold_link(fn, plans, fixed):
    # Never reuse a mutable parameter cell or run past closure creation.
    if fn.rest or any(v.assigned for v in fn.parameters[1:]):
        return None
    returns = {fn.parameters[0]}
    targets = {}
    edges = []

    def visit(node):
        match node:
            case Resume(continuation=Join(parameter=v, body=body), value=x) if isinstance(
                x, (ir.Const, ir.LocalRef, ir.GlobalRef, Control, Temp, Primitive)
            ):
                if isinstance(x, Temp) and x in returns:
                    returns.add(v)
                if isinstance(x, ir.GlobalRef) and x.module is None and x.name in fixed:
                    targets[v] = x.name
                return Resume(Join(v, visit(body)), x)
            case Store(location=loc, value=x, continuation=Join(parameter=v, body=body)):
                return Store(loc, x, Join(v, visit(body)))
            case Branch(test, yes, no):
                return Branch(test, visit(yes), visit(no))
            case Transfer(Temp() as callee, k, args) if callee in targets:
                result = binary_return(k)
                target = targets[callee]
                params = plans[target].parameters[1:]
                if result is not None and len(args) == len(params):
                    op, left, parent = result
                    if parent in returns:
                        edges.append((target, op))
                        return Push(left, params, args)
            case Resume(Temp() as k, value) if k in returns:
                return Finish(value)
        # A capture, unknown call or more complex join leaves this loop.
        # The ordinary CPS graph already describes everything left to do.
        return Spill(node)

    body = visit(fn.body)
    if len(edges) != 1:
        return None
    target, op = edges[0]
    return _FoldLink(target, op, Function(fn.parameters, body))


def fold_loops(plans, fixed):
    """Fuse self recursion and two-member cycles with one uniform return op.

    Each part has exactly one edge that falls through to the next part.
    Other paths end the loop. Limit duplication to one sibling per entry.
    """
    links = {name: _fold_link(plans[name], plans, fixed) for name in fixed}
    result = plans.copy()
    for name, link in links.items():
        if link is None:
            continue
        sibling = links[link.target]
        if link.target == name:
            parts = (link.part,)
        elif sibling and sibling.target == name and sibling.operator == link.operator:
            parts = (link.part, sibling.part)
        else:
            continue
        result[name] = Function(link.part.parameters, FoldLoop(link.operator, parts))
    return result


class _Unproven(Exception):
    pass


def _check_region(procedure, candidates):
    """Check a pure region under nonnegative exact-integer entry arguments.

    A bound is an inclusive integer lower bound. None means unconstrained.
    Never infer a bound for the result of a recursive call. At a named loop
    header discard all loop-carried bounds, including the initial values.
    """
    if procedure.rest or procedure.keywords:
        raise _Unproven

    def check(node, bounds, loops):
        def visit(expr):
            return check(expr, bounds, loops)

        match node:
            case ir.Const(value=x) if type(x) is int:
                return x
            case ir.LocalRef(variable=v) if v in bounds and not v.assigned:
                return bounds[v]
            case ir.Primitive(operator=op, arguments=[a, b]) if op in (
                "+", "-", "*", "==", "<", "<=", ">", ">="
            ):
                left, right = visit(a), visit(b)
                if left is not None and right is not None:
                    if op == "+":
                        return left + right
                    if op == "-" and isinstance(b, ir.Const):
                        return left - right
                return None
            case ir.If(test=test, consequent=yes, alternate=no):
                visit(test)
                then, otherwise = bounds.copy(), bounds.copy()
                match test:
                    case ir.Primitive(operator=op, arguments=[ir.LocalRef(variable=v), ir.Const(value=n)]):
                        low = bounds[v]
                        if low is not None:
                            if (op in ("<", "==") and low > n) or (op == "<" and low == n):
                                return visit(no)
                            if op == "<":
                                otherwise[v] = n
                            elif op == "==":
                                then[v] = n
                                if low == n:
                                    otherwise[v] = n + 1
                a = check(yes, then, loops)
                b = check(no, otherwise, loops)
                return min(a, b) if a is not None and b is not None else None
            case ir.Call(function=ir.GlobalRef(module=None, name=name)) if not node.keywords:
                if name not in candidates or len(node.arguments) != candidates[name]:
                    raise _Unproven
                for arg in node.arguments:
                    low = visit(arg)
                    if low is None or low < 0:
                        raise _Unproven
                return None
            case ir.Call(function=ir.LocalRef(variable=v)) if v in loops and not node.keywords:
                for arg in node.arguments:
                    visit(arg)
                return None
            case ir.NamedLet() if not node.tag.assigned:
                for arg in node.values:
                    visit(arg)
                return check(node.body, bounds | dict.fromkeys(node.parameters), loops | {node.tag})
            case ir.Let():
                values = [visit(x) for x in node.values]
                return check(node.body, bounds | dict(zip(node.variables, values, strict=True)), loops)
            case _:
                raise _Unproven

    check(procedure.body, dict.fromkeys(procedure.parameters, 0), set())


def direct_regions(definitions, selected):
    """Greatest closed subset safe for guarded stock calls, including cycles."""
    if not selected:
        return frozenset()
    changed = {n.name for value in definitions.values() for n in children(value)
               if isinstance(n, ir.SetGlobal)}
    candidates = {name: len(definitions[name].parameters) for name in selected - changed
                  if isinstance(definitions[name], ir.Lambda)}
    while True:
        previous = len(candidates)
        for name in tuple(candidates):
            try:
                _check_region(definitions[name], candidates)
            except _Unproven:
                del candidates[name]
        if len(candidates) == previous:
            return frozenset(candidates)

"""Experimental control selection and CPS lowering for closed Scheme modules.

Backends supply resolved primitive names. The output has explicit continuation
parameters, tail transfers and lexical cells, with no target language syntax.
"""

from dataclasses import dataclass

from ocotillo.lang import ir


def children(value):
    if isinstance(value, ir.Node):
        yield value
        for slot in value.__slots__:
            yield from children(getattr(value, slot))
    elif isinstance(value, (tuple, list)):
        for item in value:
            yield from children(item)


def _escape_only(call, iterators):
    """Prove the receiver only invokes its continuation within this extent."""
    if len(call.arguments) != 1 or not isinstance(call.arguments[0], ir.Lambda):
        return False
    receiver = call.arguments[0]
    if len(receiver.parameters) != 1 or receiver.rest or receiver.keywords:
        return False
    target, = receiver.parameters
    if target.assigned:
        return False

    def safe(node, operator=False):
        if isinstance(node, ir.LocalRef):
            return node.variable is not target or operator
        if isinstance(node, ir.Lambda):
            return not any(isinstance(x, ir.LocalRef) and x.variable is target
                           for x in children(node))
        if isinstance(node, ir.Call):
            if not safe(node.function, True) or node.keywords:
                return False
            immediate = isinstance(node.function, ir.GlobalRef) and node.function.name in iterators
            for i, arg in enumerate(node.arguments):
                if immediate and i == 0 and isinstance(arg, ir.Lambda):
                    arg = arg.body
                if not safe(arg):
                    return False
            return True
        if isinstance(node, ir.Node):
            return all(safe(getattr(node, slot)) for slot in node.__slots__)
        if isinstance(node, (tuple, list)):
            return all(map(safe, node))
        return True

    return safe(receiver.body)


def select(definitions, captures, iterators):
    """Propagate capture through references, including recursive components.

    Group definitions connected by calls or shared globals. Any member could
    pass a capturing callback to another. Never join unrelated groups merely
    because both mention the same runtime primitive.
    """
    dependencies = {}
    selected = set()
    assigned = set()
    for name, value in definitions.items():
        refs = set()
        escaped = set()
        for node in children(value):
            if isinstance(node, ir.Call):
                fn = node.function
                if isinstance(fn, ir.GlobalRef) and fn.name in captures and _escape_only(node, iterators):
                    escaped.add(fn)
            elif isinstance(node, ir.GlobalRef):
                if node.name in captures and node not in escaped:
                    selected.add(name)
                if node.name in definitions:
                    refs.add(node.name)
            elif isinstance(node, ir.SetGlobal):
                refs.add(node.name)
                assigned.add(node.name)
        dependencies[name] = refs
    if assigned & (captures | iterators):
        raise NotImplementedError("rebinding a control primitive")
    # Globals used for saving a continuation connect its producer and users.
    adjacent = {key: set() for key in definitions}
    for name, refs in dependencies.items():
        for ref in refs:
            if ref not in adjacent:
                raise NotImplementedError("assignment outside closed module")
            adjacent[name].add(ref)
            adjacent[ref].add(name)
    pending = list(selected)
    while pending:
        for other in adjacent[pending.pop()] - selected:
            selected.add(other)
            pending.append(other)
    return frozenset(name for name in selected if not isinstance(definitions[name], ir.Const))


@dataclass(frozen=True, slots=True)
class Function:
    parameters: tuple
    body: object
    tag: object = None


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


@dataclass(frozen=True, slots=True)
class Temp:
    index: int


@dataclass(frozen=True, slots=True)
class Join:
    parameter: Temp
    body: object


def lower(procedure):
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

    def function(params, body, tag=None):
        k = fresh()
        return Function((k, *params), visit(body, k), tag)

    def visit(node, k):
        match node:
            case ir.Const() | ir.LocalRef() | ir.GlobalRef():
                return Resume(k, node)
            case ir.Lambda(rest=None, keywords=None):
                return Resume(k, function(node.parameters, node.body))
            case ir.Call() if not node.keywords:
                return bind([node.function, *node.arguments], lambda vs: Transfer(vs[0], k, vs[1:]))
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
            case ir.Let():
                fn = function(node.variables, node.body)
                return bind(node.values, lambda vs: Transfer(fn, k, vs))
            case ir.NamedLet():
                fn = function(node.parameters, node.body, node.tag)
                return bind(node.values, lambda vs: Transfer(fn, k, vs))
            case ir.SetLocal(variable=v) | ir.SetGlobal(name=v, module=None):
                return bind([node.value], lambda vs: Store(v, vs[0], k))
        raise NotImplementedError(f"CPS lowering: {type(node).__name__}")

    if not isinstance(procedure, ir.Lambda) or procedure.rest or procedure.keywords:
        raise NotImplementedError("CPS requires a fixed-arity procedure")
    return function(procedure.parameters, procedure.body)

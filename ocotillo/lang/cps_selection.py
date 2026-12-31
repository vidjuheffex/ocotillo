"""Shared control selection, independent of lowering and execution."""

from enum import Enum, auto

from ocotillo import names
from ocotillo.lang import ir


_ATOMS = (ir.Const, ir.Python, ir.GlobalRef, ir.LocalRef, ir.PyRef, ir.CaseTest)


def children(value):
    """Preorder, with the call before its operator for escape selection.

    Walk executable fields directly on common nodes. Formal parameters,
    loop metadata and case labels cannot contain control operations.
    """
    pending = [value]
    while pending:
        node = pending.pop()
        kind = type(node)
        if kind is tuple or kind is list:
            pending.extend(reversed(node))
            continue
        if not isinstance(node, ir.Node):
            continue
        yield node
        if kind in _ATOMS:
            continue
        if kind is ir.Call:
            if node.keywords:
                for _, argument in reversed(node.keywords):
                    pending.append(argument)
            pending.extend(reversed(node.arguments))
            pending.append(node.function)
        elif kind is ir.Lambda:
            pending.append(node.body)
        elif kind is ir.Primitive:
            pending.extend(reversed(node.arguments))
        elif kind is ir.If:
            pending.extend((node.alternate, node.consequent, node.test))
        elif kind is ir.Let or kind is ir.NamedLet:
            pending.append(node.body)
            pending.extend(reversed(node.values))
        elif kind is ir.Seq:
            pending.extend(reversed(node.items))
        else:
            for slot in reversed(node.__slots__):
                pending.append(getattr(node, slot))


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
        if isinstance(node, (ir.Const, ir.Python, ir.GlobalRef, ir.PyRef, ir.CaseTest)):
            return True
        if isinstance(node, ir.LocalRef):
            return node.variable is not target or operator
        if isinstance(node, ir.Lambda) or (isinstance(node, ir.NamedLet) and not node.loop):
            # An escaping named-let tag carries its body just like a lambda.
            # Its initializers still run in the enclosing environment.
            if isinstance(node, ir.NamedLet) and not safe(node.values):
                return False
            return not any(isinstance(x, ir.LocalRef) and x.variable is target
                           for x in children(node.body))
        if isinstance(node, ir.Call):
            if not safe(node.function, True) or node.keywords:
                return False
            immediate = (isinstance(node.function, ir.GlobalRef)
                         and node.function.module is None and node.function.name in iterators)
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


def select(definitions, captures, iterators, persistent=(), *, qualified=None,
           companions=False, index=None, aggregates=(), reasons=None):
    """Propagate capture through references, including recursive components.

    Group definitions connected by calls or shared globals. Any member could
    pass a capturing callback to another. Never join unrelated groups merely
    because both mention the same runtime primitive.
    """
    dependencies = {}
    stores = set()
    selected = set(persistent).intersection(definitions)
    if reasons is not None:
        for key in selected:
            reasons[key] = "resumable callback or handler"
    assigned = set()
    for name, value in definitions.items():
        refs = set()
        escaped = set()
        for node in index[name] if index is not None else children(value):
            if isinstance(node, ir.Call):
                fn = node.function
                if (isinstance(fn, ir.GlobalRef)
                        and (fn.name in captures if fn.module is None
                             else qualified and qualified(fn, capture=True))
                        and _escape_only(node, iterators)):
                    escaped.add(fn)
                    if reasons is not None:
                        reasons.setdefault(name, "continuation used only within call/cc")
            elif isinstance(node, ir.GlobalRef):
                if node.module is not None:
                    # An imported macro can refer to a private procedure in its
                    # defining library, even when no local alias was imported.
                    if node not in escaped and (qualified is None or qualified(node)):
                        selected.add(name)
                        if reasons is not None:
                            reasons[name] = f"resumable reference to {node.module}.{names.demunge(node.name)}"
                    continue
                if node.name in persistent or (node.name in captures and node not in escaped):
                    selected.add(name)
                    if reasons is not None:
                        reasons[name] = ("call/cc may escape" if node.name in captures
                                         else f"resumable reference to {names.demunge(node.name)}")
                if node.name in definitions or node.name in aggregates:
                    refs.add(node.name)
            elif isinstance(node, ir.SetGlobal):
                if node.module is not None:
                    continue
                refs.add(node.name)
                assigned.add(node.name)
                stores.add((name, node.name))
        dependencies[name] = refs
    if assigned & (captures | iterators):
        raise NotImplementedError("rebinding a control primitive")
    # No seed means there is nothing to propagate. Retain the full walk
    # for stores, which also validates their targets in closed modules.
    if not selected and not assigned:
        return frozenset()
    # Globals used for saving a continuation connect its producer and users.
    adjacent = {key: set() for key in definitions}
    # Earlier submissions supply the values but no definitions in this
    # batch. Let them connect stores of callbacks to subsequent consumers.
    adjacent.update((key, set()) for key in aggregates)
    for name, refs in dependencies.items():
        for ref in refs:
            if ref not in adjacent:
                raise NotImplementedError("assignment outside closed module")
            # A direct callee with a CPS companion can accept capturing
            # callbacks without marking every unrelated caller as persistent.
            # A constructed value can acquire a continuation after creation
            # (set-car!, vector-set!, a record mutator or an indirect store).
            if (not companions or (name, ref) in stores
                    or ref in aggregates or isinstance(definitions[ref], ir.Call)
                    or (isinstance(definitions[name], ir.Lambda)
                        and isinstance(definitions[ref], ir.Lambda))):
                adjacent[name].add(ref)
            adjacent[ref].add(name)
    pending = list(selected)
    while pending:
        source = pending.pop()
        for other in adjacent[source] - selected:
            if reasons is not None:
                origin = names.demunge(source) if isinstance(source, str) else "a resumable expression"
                reasons[other] = f"connected to {origin}"
            selected.add(other)
            pending.append(other)
    return frozenset(name for name in selected
                     if name in definitions and not isinstance(definitions[name], ir.Const))


class Control(Enum):
    """Resolved operations. Front ends supply binding identity, never spelling."""
    CALL_CC = auto()
    CALL_WITH_VALUES = auto()
    VALUES = auto()
    DYNAMIC_WIND = auto()
    WITH_HANDLER = auto()
    RAISE = auto()
    RAISE_CONTINUABLE = auto()
    GUARD = auto()
    GUARD_NO_MATCH = auto()
    BINDING = auto()
    PARAMETERIZE = auto()
    MAKE_PARAMETER = auto()
    ERROR = auto()
    CASE_LAMBDA = auto()
    VALUES_LIST = auto()
    GETITEM = auto()
    SLICE = auto()
    TO_LIST = auto()
    CONS = auto()
    APPEND = auto()
    LIST_TO_VECTOR = auto()
    PROMISE = auto()
    FORCE = auto()
    MAKE_PROMISE = auto()
    PROMISE_Q = auto()
    MAKE_RECORD_TYPE = auto()
    RECORD_CONSTRUCTOR = auto()
    RECORD_PREDICATE = auto()
    RECORD_ACCESSOR = auto()
    RECORD_MODIFIER = auto()


_INTERNAL = {
    ("ocotillo.runtime.control_runtime", "guard_"): Control.GUARD,
    ("ocotillo.runtime.control_runtime", "GUARD_NO_MATCH"): Control.GUARD_NO_MATCH,
    ("ocotillo.runtime.control_runtime", "binding"): Control.BINDING,
    ("ocotillo.runtime.control_runtime", "parameterize_"): Control.PARAMETERIZE,
    ("ocotillo.runtime.control_runtime", "call_with_values"): Control.CALL_WITH_VALUES,
    ("ocotillo.runtime.control_runtime", "case_lambda"): Control.CASE_LAMBDA,
    ("ocotillo.runtime.control_runtime", "values_list"): Control.VALUES_LIST,
    ("operator", "getitem"): Control.GETITEM,
    ("builtins", "slice"): Control.SLICE,
    ("ocotillo.runtime.pairs", "cons"): Control.CONS,
    ("ocotillo.runtime.pairs", "scheme_append"): Control.APPEND,
    ("ocotillo.runtime.pairs", "list_to_vector"): Control.LIST_TO_VECTOR,
    ("ocotillo.runtime.pairs", "py_to_list"): Control.TO_LIST,
    ("ocotillo.runtime.records", "make_record_type"): Control.MAKE_RECORD_TYPE,
    ("ocotillo.runtime.records", "record_constructor"): Control.RECORD_CONSTRUCTOR,
    ("ocotillo.runtime.records", "record_predicate"): Control.RECORD_PREDICATE,
    ("ocotillo.runtime.records", "record_accessor"): Control.RECORD_ACCESSOR,
    ("ocotillo.runtime.records", "record_modifier"): Control.RECORD_MODIFIER,
}


def internal_control(ref):
    """Recognize hygienic runtime references introduced by core syntax."""
    if isinstance(ref, ir.PyRef) and len(ref.attributes) == 1:
        key = ref.module, ref.attributes[0]
        if key == ("ocotillo.runtime.promises", "Promise"):
            return Control.PROMISE
        if ref.constant:
            return _INTERNAL.get(key)
    return None

"""Render the shared CPS graph as trampoline steps and lexical JS closures."""

from ocotillo.lang import cps, ir
from ocotillo.lang.javascript_runtime import formals

PUBLIC = {
    "call/cc": cps.Control.CALL_CC,
    "call-with-current-continuation": cps.Control.CALL_CC,
    "values": cps.Control.VALUES,
    "call-with-values": cps.Control.CALL_WITH_VALUES,
    "dynamic-wind": cps.Control.DYNAMIC_WIND,
    "with-exception-handler": cps.Control.WITH_HANDLER,
    "raise": cps.Control.RAISE,
    "raise-continuable": cps.Control.RAISE_CONTINUABLE,
    "make-parameter": cps.Control.MAKE_PARAMETER,
    "error": cps.Control.ERROR,
    "force": cps.Control.FORCE,
    "make-promise": cps.Control.MAKE_PROMISE,
    "promise?": cps.Control.PROMISE_Q,
}


class NeedsAsync(Exception):
    """Restart with the suspensible driver for the linked program."""


class NeedsContinuations(Exception):
    """Restart emission with a uniform continuation argument across libraries."""


def render(plan, atom, name, operation, helper, result, *, completion=None):
    def step(function, *args):
        return f"new {helper('bounce')}({function}, [{', '.join(args)}])"

    def emit(node):
        match node:
            case ir.Const() | ir.GlobalRef() | ir.LocalRef():
                return atom(node)
            case cps.Control():
                if node in (cps.Control.FORCE, cps.Control.PROMISE, cps.Control.MAKE_PROMISE,
                            cps.Control.PROMISE_Q):
                    return f"{helper('lazy')}.{node.name}"
                if node.name.startswith(("RECORD_", "MAKE_RECORD_")):
                    return f"{helper('records')}.{node.name}"
                return f"{helper('control')}.{node.name}"
            case cps.Temp():
                return name(node)
            case cps.Join(parameter=arg, body=body):
                return f"({name(arg)}=>{emit(body)})"
            case cps.Function(parameters=params, body=body, tag=tag, rest=rest):
                label = name(tag) if tag is not None else ""
                args = ", ".join(map(name, params))
                helper("arity")
                init = formals(len(params)-1, rest, cps=True)
                if rest is not None:
                    args += ", ...rest"
                    init += f"let {name(rest)}={helper('list')}(rest); "
                return f"(function {label}({args}) {{ {init}return {emit(body)}; }})"
            case cps.Resume(continuation=k, value=value):
                return step(emit(k), emit(value))
            case cps.Transfer(operator=op, continuation=k, operands=items):
                return step(emit(op), emit(k), *map(emit, items))
            case cps.Capture(receiver=receiver, continuation=k):
                return step(emit(cps.Control.CALL_CC), emit(k), emit(receiver))
            case cps.Receive(consumer=consumer, continuation=k):
                return f"{helper('control')}.receive({emit(consumer)}, {emit(k)})"
            case cps.Primitive(operator=op, operands=items):
                args = list(map(emit, items))
                if len(args) == 1 and op == "-":
                    return operation("-", "0n", args[0])
                if op in ("+", "-", "*"):
                    value = args[0]
                    for arg in args[1:]:
                        value = operation(op, value, arg)
                    return value
                return "(" + " && ".join(operation(op, a, b)
                                         for a, b in zip(args, args[1:])) + ")"
            case cps.Branch(test=test, yes=yes, no=no):
                return f"({emit(test)} !== false ? {emit(yes)} : {emit(no)})"
            case cps.Store(location=location, value=value, continuation=k):
                return step(emit(k), f"({name(location)}={emit(value)}, void 0)")
        raise NotImplementedError(f"JavaScript CPS: {type(node).__name__}")

    done = completion or ("x=>x" if result is None else f"()=>{result}")
    boundary = ', "module initialization"' if completion is not None else ""
    return f"{helper('control')}.run({emit(plan)}, {done}{boundary})"

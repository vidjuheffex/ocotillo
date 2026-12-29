"""Optional continuation-passing lowering for programs that capture control."""

from itertools import count

from ocotillo.lang import ir


class NeedsContinuations(Exception):
    """Restart emission with a uniform continuation argument across libraries."""


def lower(nodes, atom, name, operation, helper, result, mutable):
    """Return a trampoline entry expression. Captured frames are reusable closures."""
    ids = count()

    def fresh():
        return f"t{next(ids)}"

    def step(f, *args):
        return f"new {helper('bounce')}({f}, [{', '.join(args)}])"

    def bind(items, finish):
        values = [fresh() for _ in items]
        code = finish(values)
        for item, value in reversed(list(zip(items, values))):
            code = visit(item, f"({value} => {code})")
        return code

    def function(node, tag=""):
        args = ", ".join(["k", *map(name, node.variables if isinstance(node, ir.Let) else node.parameters)])
        return f"(function {tag}({args}) {{return {visit(node.body, 'k')};}})"

    def visit(node, k):
        match node:
            case ir.Lambda(rest=None, keywords=None):
                return step(k, function(node))
            case ir.Call() if not node.keywords:
                return bind([node.function, *node.arguments],
                            lambda vs: step(vs[0], k, *vs[1:]))
            case ir.Primitive(operator=op, arguments=[a, b]):
                return bind([a, b], lambda vs: step(k, operation(op, *vs)))
            case ir.Let():
                return bind(node.values, lambda vs: step(function(node), k, *vs))
            case ir.NamedLet():
                return bind(node.values, lambda vs: step(function(node, name(node.tag)), k, *vs))
            case ir.Seq(items=items) if items:
                code = visit(items[-1], k)
                for item in reversed(items[:-1]):
                    code = visit(item, f"(()=>{code})")
                return code
            case ir.If(test=test, consequent=yes, alternate=no):
                # Bind k once so nested branches do not duplicate the remaining program.
                target = fresh()
                branch = f"(x=>x!==false ? {visit(yes, target)} : {visit(no, target)})"
                return f"(({target})=>{visit(test, branch)})({k})"
            case ir.SetGlobal(name=v, module=None, value=x) if v in mutable:
                return bind([x], lambda vs: step(k, f"({name(v)}={vs[0]},void 0)"))
            case ir.SetLocal(variable=v, value=x) | ir.Define(name=v, value=x):
                return bind([x], lambda vs: step(k, f"({name(v)}={vs[0]},void 0)"))
            case ir.Const() | ir.LocalRef() | ir.GlobalRef():
                return step(k, atom(node))
        raise NotImplementedError(f"JavaScript CPS: {type(node).__name__}")

    code = visit(nodes[-1], "x=>x") if result is None else result
    for item in reversed(nodes[:-1]):
        code = visit(item, f"(()=>{code})")
    return f"{helper('call')}(()=>{code})"

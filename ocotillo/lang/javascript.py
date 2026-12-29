"""Experimental JS expression emitter for trusted Scheme snippets.

Implicit (scheme base), fixed arity, exact integers and booleans. The final
expression supplies the result. Calls use the JS stack. No module loader,
proper tail calls, general numeric tower or runtime argument checks yet.
"""

from ocotillo.lang import ir
from ocotillo.lang.expand import Expander
from ocotillo.lang.module import Compiler
from ocotillo.lang.read import SourceReader


def compile_expression(source):
    """Expand definitions and expressions without running their initializers."""
    compiler = Compiler()
    compiler.bootstrap()
    expand = Expander(compiler.module, filename="<javascript>")
    nodes = [node for form in SourceReader(source, "<javascript>")
             for node in expand.toplevel(form)]
    if not nodes or isinstance(nodes[-1], ir.Define):
        raise SyntaxError("expected a final expression")
    names = {}

    def name(key):
        return names.setdefault(key, f"v{len(names)}")

    def arguments(items):
        return ", ".join(map(emit, items))

    def parameters(items):
        return ", ".join(map(name, items))

    def emit(node):
        match node:
            case ir.Const(value=bool() as value):
                return "true" if value else "false"
            case ir.Const(value=int() as value):
                return f"({value}n)"
            case ir.LocalRef(variable=v):
                return name(v)
            case ir.GlobalRef(module=None, name=v) if v in globals_:
                return name(v)
            case ir.SetLocal(variable=v, value=value):
                return f"({name(v)} = {emit(value)}, void 0)"
            case ir.Seq(items=items) if items:
                return f"({arguments(items)})"
            case ir.If(test=test, consequent=yes, alternate=no):
                return f"({emit(test)} !== false ? {emit(yes)} : {emit(no)})"
            case ir.Primitive(operator=op, arguments=[a, b]) if op in (
                "+", "-", "*", "==", "<", ">", "<=", ">="
            ):
                operator = "===" if op == "==" else op
                return f"({emit(a)} {operator} {emit(b)})"
            case ir.Lambda(rest=None, keywords=None):
                return f"(({parameters(node.parameters)}) => {emit(node.body)})"
            case ir.Call() if not node.keywords:
                return f"{emit(node.function)}({arguments(node.arguments)})"
            case ir.Let():
                return (f"(({parameters(node.variables)}) => {emit(node.body)})"
                        f"({arguments(node.values)})")
            case ir.NamedLet():
                return (f"(function {name(node.tag)}({parameters(node.parameters)})"
                        f"{{ return {emit(node.body)}; }})({arguments(node.values)})")
        raise NotImplementedError(f"JavaScript: unsupported {type(node).__name__}")

    globals_ = {n.name for n in nodes if isinstance(n, ir.Define)}
    statements = []
    defined = set()
    for node in nodes[:-1]:
        if isinstance(node, ir.Define):
            if node.name in defined:
                raise SyntaxError("duplicate JavaScript definition")
            defined.add(node.name)
            statements.append(f"const {name(node.name)} = {emit(node.value)};")
        else:
            statements.append(f"{emit(node)};")
    statements.append(f"return {emit(nodes[-1])};")
    return "(() => {\n" + "\n".join(statements) + "\n})()"

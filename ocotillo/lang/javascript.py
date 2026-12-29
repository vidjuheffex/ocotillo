"""Experimental JS expression emitter for trusted Scheme snippets.

The final expression supplies the result. Assumes well-typed fixed-arity
calls. Imports select supported operations from scheme base and scheme char.
"""

import json

from ocotillo import names as identifiers
from ocotillo.lang import ir
from ocotillo.lang.expand import Expander, import_spec
from ocotillo.lang.javascript_runtime import HELPERS, PROCEDURES, prelude
from ocotillo.lang.module import Compiler, _import_plan, install_import
from ocotillo.lang.read import SourceReader
from ocotillo.runtime.pairs import Pair
from ocotillo.runtime.symbols import Symbol
from ocotillo.runtime.text import Character


def compile_expression(source, *, libraries=None):
    """Expand definitions and expressions without running their initializers."""
    sources = {
        tuple(identifiers.munge(part) if isinstance(part, str) else part for part in key): text
        for key, text in (libraries or {}).items()
    }
    used = {}
    modules = {}
    pending = set()
    declarations = []

    def link(root):
        if root not in sources:
            raise NotImplementedError(f"JavaScript library: {root!r}")
        if root in pending:
            raise ImportError(f"cyclic JavaScript import: {root!r}")
        if root not in modules:
            pending.add(root)
            code, exports = _compile(sources[root], used, link, root)
            pending.remove(root)
            label = f"lib{len(modules)}"
            declarations.append(f"const {label} = {code};")
            modules[root] = {key: f"{label}[{i}]" for i, key in enumerate(exports)}
        return modules[root]

    program, _ = _compile(source, used, link)
    lines = prelude(used) + declarations + [f"return {program};"]
    return "(() => {\n" + "\n".join(lines) + "\n})()"


def _compile(source, used, link, library=None):
    compiler = Compiler()
    external = {}
    expand = Expander(compiler.module, filename="<javascript>")
    bindings = {}
    nodes = []
    imported = False

    def install(spec):
        root = spec
        while isinstance(root, tuple) and root and root[0] in ("only", "except", "rename", "prefix"):
            if len(root) < 2:
                raise SyntaxError("missing import set")
            root = root[1]
        if root not in (("scheme", "base"), ("scheme", "char")):
            local, _, _ = _import_plan(spec, properties=link(root))
            external.update(local)
            return
        exports, macros, _ = _import_plan(root)
        original = {key: identifiers.demunge(key) for key in exports | macros}
        local, _, _ = _import_plan(spec, properties=original)
        install_import(compiler.env, spec)
        bindings.update(local)

    forms = list(SourceReader(source, "<javascript>"))
    if library is not None:
        if (len(forms) != 1 or not isinstance(forms[0], Pair)
                or forms[0].car.name != "define-library"
                or not isinstance(forms[0].cdr, Pair)
                or import_spec(forms[0].cdr.car) != library):
            raise ImportError(f"expected define-library for {library!r}")
        imported = True
    for form in forms:
        if not imported and not nodes and not (isinstance(form, Pair) and str(form.car) == "import"):
            install(("scheme", "base"))
            imported = True
        for node in expand.toplevel(form):
            if isinstance(node, ir.Import):
                if nodes:
                    raise SyntaxError("imports must precede expressions")
                for spec in node.specs:
                    install(spec)
                imported = True
            else:
                nodes.append(node)
    if not nodes or isinstance(nodes[-1], ir.Define):
        raise SyntaxError("expected a final expression")
    names = {}

    def name(key):
        return names.setdefault(key, f"v{len(names)}")

    def arguments(items):
        return ", ".join(map(emit, items))

    def parameters(items):
        return ", ".join(map(name, items))

    def helper(key):
        used[key] = HELPERS[key]
        return "$" + key

    def literal(value):
        if isinstance(value, Character):
            return json.dumps(value.value)
        if isinstance(value, Symbol):
            return f"Symbol.for({json.dumps(str(value))})"
        if isinstance(value, str):
            return f"new {helper('text')}([...{json.dumps(value)}])"
        if isinstance(value, Pair):
            return f"new {helper('pair')}({literal(value.car)}, {literal(value.cdr)})"
        if isinstance(value, list):
            return "[" + ", ".join(map(literal, value)) + "]"
        if value == ():
            return "null"
        if type(value) is bool:
            return "true" if value else "false"
        if type(value) is int:
            return f"({value}n)"
        raise NotImplementedError(f"JavaScript literal: {type(value).__name__}")

    # Only non-tail sites drive the trampoline. Each tail site hands the
    # callee and evaluated arguments back to the nearest driver.
    def invoke(function, values, tail):
        args = arguments(values)
        if tail:
            return f"new {helper('bounce')}({function}, [{args}])"
        return f"{helper('call')}({function}{', ' if args else ''}{args})"

    def emit(node):
        match node:
            case ir.Const(value=value):
                return literal(value)
            case ir.GlobalRef(module=None, name=v) if v not in globals_ and v in external:
                return external[v]
            case ir.GlobalRef(module=None, name=v) if v not in globals_ and bindings.get(v) in PROCEDURES:
                proc = bindings[v]
                key = f"proc{list(PROCEDURES).index(proc)}"
                used[key] = PROCEDURES[proc]
                return "$" + key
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
                return invoke(emit(node.function), node.arguments, node.tail)
            case ir.Let():
                return (f"(({parameters(node.variables)}) => {emit(node.body)})"
                        f"({arguments(node.values)})")
            case ir.NamedLet():
                function = (f"(function {name(node.tag)}({parameters(node.parameters)})"
                            f"{{ return {emit(node.body)}; }})")
                return invoke(function, node.values, node.tail)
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
    exports = []
    if library is None:
        result = emit(nodes[-1])
    else:
        if not isinstance(nodes[-1], ir.Exports):
            raise ImportError(f"missing library exports for {library!r}")
        values = []
        for spec in nodes[-1].specs:
            internal, public = (spec, spec) if isinstance(spec, str) else spec[1:]
            if internal not in defined:
                raise NotImplementedError(f"expected local definition for {public}")
            exports.append(public)
            values.append(name(internal))
        result = "[" + ", ".join(values) + "]"
    statements.append(f"return {result};")
    return "(() => {\n" + "\n".join(statements) + "\n})()", exports

"""Experimental JS expression emitter for trusted Scheme snippets.

The final expression supplies the result. Assumes well-typed, valid-arity
calls. See docs/javascript-experiment.md for supported imports and limitations.
"""

import json
from fractions import Fraction
from types import SimpleNamespace

from ocotillo import libraries as resolver
from ocotillo import names as identifiers
from ocotillo.lang import cps as shared, ir, javascript_base, javascript_json, javascript_math, javascript_ports
from ocotillo.lang.expand import DOT_SYNTAX, Expander, define_syntax, import_spec
from ocotillo.lang.javascript_control import PUBLIC, NeedsAsync, NeedsContinuations, render
from ocotillo.lang.javascript_dynamic import ASYNC_CONTROL
from ocotillo.lang.javascript_fetch import (
    FETCH_OPERATIONS, FETCH_PARAMETERS, SUSPENDING,
)
from ocotillo.lang.javascript_features import (
    BUILTIN_LIBRARIES, FEATURES, FETCH_LIBRARIES, FFI_LIBRARY, FUTURE_LIBRARIES,
    JSON_LIBRARY, STANDARD_LIBRARIES,
)
from ocotillo.lang.javascript_ffi import FFI_PROCEDURES, ffi_fragment as _ffi_fragment
from ocotillo.lang.javascript_futures import FUTURE_OPERATIONS, FUTURE_PROCEDURES, PROMISE_BRIDGES
from ocotillo.lang.javascript_numbers import NUMBERS, NUMERIC, binary
from ocotillo.lang.javascript_runtime import CALLBACKS, HELPERS, PROCEDURES, callback, checked, formals, prelude
from ocotillo.lang.module import Compiler, _import_plan, install_import
from ocotillo.lang.read import SourceReader
from ocotillo.lang.syntax import MISSING
from ocotillo.runtime.exact_complex import ExactComplex
from ocotillo.runtime.pairs import Pair
from ocotillo.runtime.symbols import Symbol
from ocotillo.runtime.text import Character


class JavaScriptExpander(Expander):
    def python_value(self, module, attributes):
        # Dotted native references must never resolve Python modules during expansion.
        return MISSING


def _lower_dot(nodes, native):
    """Use the shared dot IR, lowering only for this target before direct/CPS emission."""
    def call(proc, *args, tail=False):
        return ir.Call(ir.GlobalRef(proc, "$javascript-ffi"), list(args), tail=tail)

    def property_name(attr):
        return ir.Const(identifiers.demunge_symbol(attr))

    def path(base, attributes):
        for attr in attributes:
            base = call("attribute-ref", base, property_name(attr))
        return base

    def method_call(base, attr, args, *, tail=False):
        # Resolve the property before evaluating the arguments, as in native
        # method syntax. A getter or an argument may modify the receiver.
        return ir.Call(call("method-ref", base, property_name(attr)),
                       list(map(visit, args)), tail=tail)

    def visit(node):
        match node:
            case ir.Call(function=ir.Attribute(value=base, attributes=attrs), keywords=None):
                return method_call(path(visit(base), attrs[:-1]), attrs[-1], node.arguments,
                              tail=node.tail)
            case ir.Call(function=ir.PyRef(constant=False, module=module, attributes=attrs) as ref,
                         keywords=None) if shared.internal_control(ref) is None:
                return method_call(path(native(module), attrs[:-1]), attrs[-1], node.arguments,
                                   tail=node.tail)
            case ir.PyRef(constant=False, module=module, attributes=attrs) if shared.internal_control(node) is None:
                return path(native(module), attrs)
            case ir.Attribute(value=base, attributes=attrs):
                return path(visit(base), attrs)
            case ir.SetAttribute(target=base, attribute=attr, value=value):
                return call("attribute-set!", visit(base), property_name(attr), visit(value))
            case ir.MethodCall(value=base, method=method, arguments=args):
                return method_call(visit(base), method, args)
            case ir.Const() | ir.Python() | ir.GlobalRef() | ir.LocalRef() | ir.PyRef():
                return node
            case ir.Node():
                for slot in node.__slots__:
                    item = getattr(node, slot)
                    if isinstance(item, (ir.Node, list, tuple)):
                        setattr(node, slot, visit(item))
            case list():
                return [visit(item) for item in node]
            case tuple():
                return tuple(visit(item) for item in node)
        return node

    return visit(nodes)


TARGET_PROCEDURES = set(FETCH_OPERATIONS) | set(FETCH_PARAMETERS) | set(javascript_json.BINDINGS)


OPERATORS = ("+", "-", "*", "==", "<", ">", "<=", ">=")


def compile_expression(source, *, libraries=None, library_path=(), filename=None):
    """Expand definitions and expressions without running their initializers."""
    return compile_target(source, libraries, library_path, filename)


def compile_target(source, libraries, library_path, filename, module_exports=None):
    """Select direct, synchronous CPS or suspensible CPS for the linked program."""
    try:
        try:
            return _program(source, libraries, library_path, filename, False, module_exports)
        except NeedsContinuations:
            return _program(source, libraries, library_path, filename, True, module_exports)
    except NeedsAsync:
        return _program(source, libraries, library_path, filename, True, module_exports,
                        asynchronous=True)


def _program(source, libraries, library_path, filename, cps, module_exports=None, *,
             asynchronous=False):
    sources = {
        tuple(identifiers.munge(part) if isinstance(part, str) else part for part in key): text
        for key, text in (libraries or {}).items()
    }
    configuration = resolver.source_settings(filename, library_path=library_path)
    homes = {}
    used = {}
    modules = {}
    pending = set()
    declarations = []
    # An exported macro can introduce a write after its library has linked.
    # Choose const/let only once all consumers have been expanded.
    assigned = set()
    imports = []
    future_properties = None

    def source_path(root):
        # Exactly the same source resolver is used for linking and availability
        # probes. Do not load Python modules or claim unimplemented bundled
        # Scheme libraries merely because their .sld files exist.
        if not isinstance(root, tuple) or not root or not all(
                isinstance(part, str) or (type(part) is int and part >= 0) for part in root):
            return None
        found = resolver.find(root, configuration=configuration)
        if found.path is not None and found.path not in resolver.bundled_libraries().values():
            return found.path
        return None

    def library_available(root):
        if not isinstance(root, tuple) or not root:
            return False
        if root[:2] == FFI_LIBRARY and len(root) == 3:
            # A native ES specifier is resolved by the eventual host, not
            # the compiler. Do not claim its presence on an unknown host.
            return False
        return root in BUILTIN_LIBRARIES or root in sources or source_path(root) is not None

    target = SimpleNamespace(feature_available=FEATURES.__contains__,
                             library_available=library_available)

    def futures():
        # Virtual host implementation of the existing SRFI interface. The
        # hygienic transformer is independent of the caller's import spelling.
        nonlocal future_properties
        if future_properties is None:
            compiler = Compiler(qualname="$javascript-futures")
            compiler.module.conditional_target = target
            install_import(compiler.env, ("scheme", "base"))
            expander = Expander(compiler.module)
            source = "(define-syntax async (syntax-rules () ((_ first rest ...) (make-eager-future (lambda () first rest ...)))))"
            for form in SourceReader(source, "<javascript-futures>"):
                for node in expander.toplevel(form):
                    define_syntax(compiler.env, node.name, node.rules,
                                  node.identifier, node.parameter, node.env)
            future_properties = {identifiers.munge(name): proc
                                 for name, proc in FUTURE_PROCEDURES.items()}
            homes[compiler.module.name] = SimpleNamespace(
                references={}, bindings=dict(future_properties), owned={}
            )
            future_properties[identifiers.munge("async")] = compiler.module.macros[identifiers.munge("async")]
        return future_properties

    def link(root):
        # A target-specific library exposing a native ES module namespace.
        if isinstance(root, tuple) and root[:2] == FFI_LIBRARY and len(root) == 3:
            if module_exports is None:
                raise NotImplementedError("JavaScript module imports require compile_javascript")
            if not isinstance(root[2], str):
                raise SyntaxError("JavaScript module specifier must be an identifier")
            if root not in modules:
                specifier = identifiers.demunge(root[2])
                if not specifier:
                    raise SyntaxError("empty JavaScript module specifier")
                index = len(imports)
                imports.append(f"import * as host{index} from {json.dumps(specifier)};")
                used["ffi"] = _ffi_fragment(cps, asynchronous)
                declarations.append(f"const namespace{index} = $ffi.wrap(host{index});")
                modules[root] = {"namespace": f"namespace{index}"}
            return modules[root]
        if root in pending:
            raise ImportError(f"cyclic JavaScript import: {root!r}")
        if root not in modules:
            pending.add(root)
            path = None
            if root not in sources:
                path = source_path(root)
                if path is None:
                    raise NotImplementedError(f"JavaScript library: {root!r}")
                sources[root] = path.read_text(encoding="utf-8")
            try:
                code, exports, slots, bindings, external = _compile(
                    sources[root], used, link, homes, assigned, cps, path, root,
                    asynchronous=asynchronous, futures=futures, target=target
                )
            except (NotImplementedError, ImportError, SyntaxError) as error:
                if module_exports is None:
                    raise
                raise type(error)(f"{path or root}: {error}") from error
            pending.remove(root)
            declarations.extend(code)
            homes[repr(root)] = SimpleNamespace(references=external | slots, bindings=bindings, owned=slots)
            modules[root] = exports
        return modules[root]

    program, *_ = _compile(source, used, link, homes, assigned, cps, filename,
                           module_exports=module_exports, asynchronous=asynchronous, futures=futures, target=target)
    # Resolve arithmetic once across the linked program. Integer-only snippets
    # need neither fractions nor complex arithmetic.
    for key, fragment in used.items():
        if callable(fragment):
            used[key] = fragment("numbers" in used)
    if "ffi" in used and "numbers" in used:
        used["numbers"] = NUMBERS + "($ffi.assertOperands)"
    lines = prelude(used)
    for declaration in declarations:
        if isinstance(declaration, tuple):
            slot, expression = declaration
            keyword = "let" if slot in assigned else "const"
            declaration = f"{keyword} {slot} = {expression};"
        lines.append(declaration)
    lines.append(f"return {program};")
    expression = ("(async () => {\n" if asynchronous else "(() => {\n") + "\n".join(lines) + "\n})()"
    if module_exports is None:
        return expression
    names = [f"export{i}" for i in range(len(module_exports) + 1)]
    exports = [f"{names[0]} as default"]
    exports.extend(f"{name} as {json.dumps(public)}"
                   for name, public in zip(names[1:], module_exports, strict=True))
    prefix = "".join(line + "\n" for line in imports)
    return prefix + f"const [{', '.join(names)}] = {'await ' if asynchronous else ''}{expression};\nexport {{ {', '.join(exports)} }};\n"


def _compile(source, used, link, homes, assigned, cps, filename, library=None, *, module_exports=None,
             asynchronous=False, futures=None, target=None):
    filename = str(filename or "<javascript>")
    compiler = Compiler(qualname=repr(library) if library else None)
    compiler.module.conditional_target = target
    external = {}
    expand = JavaScriptExpander(compiler.module, filename=filename)
    bindings = {}
    nodes = []
    imported = False

    def install(spec):
        root = spec
        while isinstance(root, tuple) and root and root[0] in ("only", "except", "rename", "prefix"):
            if len(root) < 2:
                raise SyntaxError("missing import set")
            root = root[1]
        if root == FFI_LIBRARY or root in FUTURE_LIBRARIES:
            if root == FFI_LIBRARY:
                properties = {identifiers.munge(proc): proc for proc in (*FFI_PROCEDURES, *PROMISE_BRIDGES)}
                properties[identifiers.munge("dot-syntax")] = DOT_SYNTAX
            else:
                properties = futures()
            local, _, _ = _import_plan(spec, properties=properties)
            for key, item in local.items():
                if isinstance(item, str):
                    bindings[key] = item
                else:
                    compiler.module.macros[key] = item
            return
        if root in FETCH_LIBRARIES or root == JSON_LIBRARY:
            names = (javascript_json.BINDINGS
                     if root == JSON_LIBRARY else (*FETCH_OPERATIONS, *FETCH_PARAMETERS))
            properties = {identifiers.munge(proc): proc for proc in names}
            local, _, _ = _import_plan(spec, properties=properties)
            bindings.update(local)
            return
        if root not in STANDARD_LIBRARIES:
            local, _, _ = _import_plan(spec, properties=link(root))
            for key, item in local.items():
                if isinstance(item, str):
                    external[key] = item
                else:
                    compiler.module.macros[key] = item
            return
        exports, macros, _ = _import_plan(root)
        original = {key: identifiers.demunge(key) for key in exports | macros}
        local, _, _ = _import_plan(spec, properties=original)
        install_import(compiler.env, spec)
        bindings.update(local)

    forms = list(SourceReader(source, filename))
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
            elif isinstance(node, ir.DefineSyntax):
                if node.transformer is not None:
                    raise NotImplementedError("JavaScript procedural macro")
                define_syntax(compiler.env, node.name, node.rules,
                              node.identifier, node.parameter, node.env)
            else:
                nodes.append(node)
    if not nodes or isinstance(nodes[-1], ir.Define):
        if module_exports is None:
            raise SyntaxError("expected a final expression")
        nodes.append(ir.Const(None))
    # A module reference in the shared dot syntax is a static ES module import,
    # not a Python import. Lower synthetic calls before the common CPS graph.
    native_refs = {}
    def native(specifier):
        specifier = identifiers.demunge_symbol(specifier)
        if specifier not in native_refs:
            root = ("ocotillo", "javascript", identifiers.munge(specifier))
            native_refs[specifier] = link(root)["namespace"]
        return ir.GlobalRef(specifier, "$javascript-native")

    if any(isinstance(node, (ir.Attribute, ir.SetAttribute, ir.MethodCall))
           or (isinstance(node, ir.PyRef) and not node.constant
               and shared.internal_control(node) is None)
           for node in shared.children(nodes)):
        nodes = _lower_dot(nodes, native)
    names = {}

    def name(key):
        return names.setdefault(key, f"v{len(names)}")

    def arguments(items):
        return ", ".join(map(emit, items))

    def parameters(items):
        return ", ".join(map(name, items))

    def helper(key):
        if key == "ffi":
            used[key] = _ffi_fragment(cps, asynchronous)
        elif key == "control" and asynchronous:
            used[key] = ASYNC_CONTROL
        else:
            used[key] = HELPERS[key]
        return "$" + key

    def literal(value):
        if value is None:
            return "void 0"
        if isinstance(value, Character):
            return json.dumps(value.value)
        if isinstance(value, Symbol):
            return f"Symbol.for({json.dumps(value.name)})"
        if isinstance(value, str):
            return f"new {helper('text')}([...{json.dumps(value)}])"
        if isinstance(value, Pair):
            return f"new {helper('pair')}({literal(value.car)}, {literal(value.cdr)})"
        if isinstance(value, bytearray):
            return "new Uint8Array([" + ",".join(map(str, value)) + "])"
        if isinstance(value, list):
            return "[" + ", ".join(map(literal, value)) + "]"
        if value == ():
            return "null"
        if type(value) is bool:
            return "true" if value else "false"
        if isinstance(value, Fraction):
            return f"{helper('numbers')}.ratio({value.numerator}n,{value.denominator}n)"
        if type(value) is float:
            return json.dumps(value)
        if isinstance(value, (ExactComplex, complex)):
            return f"{helper('numbers')}.complex({literal(value.real)},{literal(value.imag)})"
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

    def procedure(proc):
        if proc in javascript_json.PARAMETERS:
            if not cps:
                raise NeedsContinuations
            helper("control")
            return f"{helper('jsonlimits')}.{javascript_json.PARAMETERS[proc]}"
        if proc in javascript_json.OPERATIONS:
            if not cps:
                raise NeedsContinuations
            helper("control")
            operation, minimum, maximum = javascript_json.OPERATIONS[proc]
            key = operation + "proc"
            used[key] = f"$checked(${operation},{minimum},{maximum},1)"
            return "$" + key
        if proc in FETCH_OPERATIONS or proc in FETCH_PARAMETERS:
            if not asynchronous:
                raise NeedsAsync
            helper("control")
            helper("numbers")
            target = helper("fetch")
            if proc in FETCH_PARAMETERS:
                return f"{target}.{FETCH_PARAMETERS[proc]}"
            key = f"http{list(FETCH_OPERATIONS).index(proc)}"
            operation, minimum, maximum = FETCH_OPERATIONS[proc]
            fn = f"{target}.{operation}"
            expression = fn if operation in SUSPENDING else f"(k,...args)=>new $bounce(k,[{fn}(...args)])"
            used[key] = f"$checked(({expression}),{minimum},{maximum},1)"
            return "$" + key
        if proc in FUTURE_OPERATIONS:
            if not asynchronous:
                raise NeedsAsync
            key = f"future{list(FUTURE_OPERATIONS).index(proc)}"
            operation, minimum, maximum = FUTURE_OPERATIONS[proc]
            helper("control")
            helper("futures")
            helper("numbers")
            if proc in PROMISE_BRIDGES:
                helper("ffi")
                target = helper("promises")
            else:
                target = "$futures"
            limit = "Infinity" if maximum is None else maximum
            used[key] = f"$checked({target}.{operation},{minimum},{limit},1)"
            return "$" + key
        if proc in FFI_PROCEDURES:
            key = f"foreign{list(FFI_PROCEDURES).index(proc)}"
            operation, minimum, maximum = FFI_PROCEDURES[proc]
            helper("ffi")
            # Host Numbers may enter Scheme through any foreign operation.
            helper("numbers")
            fn = f"$ffi.{operation}"
            expression = f"(k,...args)=>new $bounce(k,[{fn}(...args)])" if cps else fn
            limit = "Infinity" if maximum is None else maximum
            used[key] = f"$checked(({expression}),{minimum},{limit},{int(cps)})"
            return "$" + key
        if proc in javascript_ports.CURRENT:
            if not cps:
                raise NeedsContinuations
            kind = javascript_ports.CURRENT[proc]
            helper("control")
            direction = "true" if kind == "input" else "false"
            used[f"current{kind}"] = f"$portparameter({direction})"
            if kind != "error":
                used[f"default{kind}"] = f"()=>$call($current{kind},x=>x)"
            return PROCEDURES[proc]
        key = f"proc{list(PROCEDURES).index(proc)}"
        if ((proc in NUMERIC and proc != "eq?") or proc in javascript_base.WIDE
                or proc in javascript_math.PROCEDURES):
            helper("numbers")

        def body():
            expression = PROCEDURES[proc]
            if not cps:
                return expression
            if proc == "call-with-port":
                return javascript_ports.CALL_WITH_PORT_CPS
            if proc == "apply":
                return "(k,f,...xs)=>new $bounce(f,[k,...xs.slice(0,-1),...$array(xs.at(-1))])"
            if proc in CALLBACKS:
                return callback(proc, True)
            return f"(k,...xs)=>new $bounce(k,[({expression})(...xs)])"

        used[key] = checked(proc, body(), cps)
        return "$" + key

    def operation(op, *args):
        if op not in OPERATORS:
            raise NotImplementedError(f"JavaScript primitive: {op}")
        if len(args) != 2:
            helper("numbers")
            expression = NUMERIC["=" if op == "==" else op]
            return f"({expression})({', '.join(args)})"
        key = f"binary{OPERATORS.index(op)}"
        used[key] = lambda wide: binary(op, wide)
        return f"${key}({args[0]},{args[1]})"

    def emit(node):
        match node:
            case ir.CaseTest(variable=v, data=labels):
                # Expansion binds the key once, including for => recipients.
                # Object.is distinguishes booleans, BigInts and signed zero.
                def matches(label):
                    value = literal(label)
                    if isinstance(label, (Fraction, ExactComplex, complex)):
                        return f"{helper('numbers')}.eqv({name(v)}, {value})"
                    return f"Object.is({name(v)}, {value})"

                return "(" + " || ".join(map(matches, labels)) + ")"
            case ir.Const(value=value):
                return literal(value)
            case ir.GlobalRef(module="$javascript-ffi", name=v):
                return procedure(v)
            case ir.GlobalRef(module="$javascript-native", name=v):
                return native_refs[v]
            case ir.GlobalRef(module=None, name=v) if v not in globals_ and v in external:
                return external[v]
            case ir.GlobalRef(module=m, name=v) if m in homes:
                slots, original = homes[m].references, homes[m].bindings
                if v in slots:
                    return slots[v]
                if (original.get(v) not in PROCEDURES and original.get(v) not in FFI_PROCEDURES
                        and original.get(v) not in FUTURE_OPERATIONS
                        and original.get(v) not in TARGET_PROCEDURES):
                    raise NotImplementedError(f"JavaScript macro reference: {v}")
                return procedure(original[v])
            case ir.GlobalRef(module=None, name=v) if v not in globals_ and (
                    bindings.get(v) in PROCEDURES or bindings.get(v) in FFI_PROCEDURES
                    or bindings.get(v) in FUTURE_OPERATIONS or bindings.get(v) in TARGET_PROCEDURES):
                return procedure(bindings[v])
            case ir.LocalRef(variable=v):
                return name(v)
            case ir.GlobalRef(module=None, name=v) if v in globals_:
                return name(v)
            case ir.SetGlobal(module=None, name=v, value=value):
                return f"({name(v)} = {emit(value)}, void 0)"
            case ir.SetLocal(variable=v, value=value):
                return f"({name(v)} = {emit(value)}, void 0)"
            case ir.Seq(items=items) if items:
                return f"({arguments(items)})"
            case ir.If(test=test, consequent=yes, alternate=no):
                return f"({emit(test)} !== false ? {emit(yes)} : {emit(no)})"
            case ir.Primitive(operator=op, arguments=args):
                return operation(op, *map(emit, args))
            case ir.Lambda(keywords=None):
                helper("arity")
                args = list(map(name, node.parameters))
                init = formals(len(args), node.rest)
                if node.rest is not None:
                    args.append("...rest")
                    init += f"let {name(node.rest)}={helper('list')}(rest);"
                return f"(function({', '.join(args)}) {{ {init} return {emit(node.body)}; }})"
            case ir.Call() if not node.keywords:
                return invoke(emit(node.function), node.arguments, node.tail)
            case ir.Let():
                return (f"(({parameters(node.variables)}) => {emit(node.body)})"
                        f"({arguments(node.values)})")
            case ir.NamedLet():
                helper("arity")
                init = formals(len(node.parameters), None)
                function = (f"(function {name(node.tag)}({parameters(node.parameters)})"
                            f"{{ {init} return {emit(node.body)}; }})")
                return invoke(function, node.values, node.tail)
        if isinstance(node, ir.GlobalRef):
            raise NotImplementedError(
                f"JavaScript binding not supported: {identifiers.demunge(node.name)}"
            )
        raise NotImplementedError(f"JavaScript: unsupported {type(node).__name__}")

    # Library definitions live in the enclosing program closure. Imports,
    # re-exports and hygienic references share one lexical location.
    slots = {}
    if library is not None:
        for node in nodes:
            if isinstance(node, ir.Define):
                slots[node.name] = f"lib{len(homes)}_{len(slots)}"
        names.update(slots)
    globals_ = {n.name for n in nodes if isinstance(n, ir.Define)}

    def resolve(ref):
        match ref:
            case ir.GlobalRef(module=None, name=v) if v not in globals_ and v not in external:
                return PUBLIC.get(bindings.get(v))
            case ir.GlobalRef(module=m, name=v) if m in homes:
                slots, original = homes[m].references, homes[m].bindings
                if v not in slots:
                    return PUBLIC.get(original.get(v))
            case ir.PyRef():
                return shared.internal_control(ref)
        return None

    for node in shared.children(nodes):
        if module_exports is not None:
            if isinstance(node, (ir.Call, ir.Lambda)) and node.keywords:
                raise NotImplementedError("JavaScript keyword arguments and procedures")
            if isinstance(node, ir.Exports):
                raise NotImplementedError("JavaScript build entry must be a program, not define-library")
        if not cps and (isinstance(node, ir.Scope) or resolve(node) is not None):
            raise NeedsContinuations
        if isinstance(node, ir.SetGlobal):
            if node.module is not None:
                # A macro may write a private variable in its defining library.
                # Give CPS stores a distinct key even if the caller shadows it.
                home = homes.get(node.module)
                if home is None or node.name not in home.owned:
                    raise NotImplementedError("JavaScript assignment outside defining library")
                slot = home.owned[node.name]
                node.name, node.module = (node.module, node.name), None
                names[node.name] = slot
                assigned.add(slot)
            elif node.name not in globals_:
                raise NotImplementedError("JavaScript assignment outside program definitions")
            elif library is not None:
                assigned.add(slots[node.name])
    statements = []
    defined = set()
    for node in nodes[:-1]:
        if isinstance(node, ir.Define):
            if node.name in defined:
                raise SyntaxError("duplicate JavaScript definition")
            defined.add(node.name)
            if cps:
                statements.append(f"let {name(node.name)};")
            elif library is not None:
                statements.append((name(node.name), emit(node.value)))
            else:
                statements.append(f"let {name(node.name)} = {emit(node.value)};")
        elif not cps:
            statements.append(f"{emit(node)};")
    exports = {}
    if library is None:
        result = None if cps else emit(nodes[-1])
    else:
        if not isinstance(nodes[-1], ir.Exports):
            raise ImportError(f"missing library exports for {library!r}")
        for spec in nodes[-1].specs:
            internal, public = (spec, spec) if isinstance(spec, str) else spec[1:]
            if internal in defined:
                exports[public] = slots[internal]
            elif internal in compiler.module.macros:
                exports[public] = compiler.module.macros[internal]
            elif internal in external:
                exports[public] = external[internal]
            elif (bindings.get(internal) in FFI_PROCEDURES or bindings.get(internal) in FUTURE_OPERATIONS
                  or bindings.get(internal) in TARGET_PROCEDURES):
                exports[public] = procedure(bindings[internal])
            else:
                raise NotImplementedError(f"unsupported library export: {public}")
        result = None
    completion = None
    if module_exports is not None:
        keys = [identifiers.munge(public) for public in module_exports]
        for key, public in zip(keys, module_exports, strict=True):
            if key not in globals_:
                raise SyntaxError(f"JavaScript export is not a program definition: {public}")
        # Export procedures through the same driver as internal calls. Values
        # are snapshots of bindings, not live aliases into the Scheme program.
        if cps:
            invoke_export = f"{helper('control')}.invoke"
        else:
            invoke_export = helper("call")
        statements.append(
            "const exportWrappers = new WeakMap();\n"
            "const wrapExport = value => {\n"
            "    if (typeof value !== 'function') return value;\n"
            "    if (!exportWrappers.has(value)) exportWrappers.set(value, " +
            (f"(...args) => {{ const result = {invoke_export}(value, ...args); "
             "return result instanceof Promise ? result.then(wrapExport) : wrapExport(result); });\n"
             if asynchronous else
             f"(...args) => wrapExport({invoke_export}(value, ...args)));\n") +
            "    return exportWrappers.get(value);\n"
            "};"
        )
        items = ", ".join(f"wrapExport({name(key)})" for key in keys)
        completion = "value => [wrapExport(value)" + (", " + items if items else "") + "]"
        if not cps:
            result = f"({completion})({result})"
    if cps:
        if library is not None:
            nodes[-1] = ir.Const(None)
        plan = shared.lower_program(nodes, resolve)
        result = render(plan, emit, name, operation, helper, result, completion=completion)
    if library is not None:
        if cps:
            statements.append(f"{'await ' if asynchronous else ''}{result};")
        return statements, exports, slots, bindings, external
    statements.append(f"return {result};")
    prefix = "(async () => {\n" if asynchronous else "(() => {\n"
    return prefix + "\n".join(statements) + "\n})()", exports, slots, bindings, external

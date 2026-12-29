"""Private experiment for trusted, closed modules of procedure definitions.

A Python entry delimits capture. Do not mutate the returned module from
outside or pass arbitrary Python callbacks into the selected call graph.
"""

import ast
import operator
from dataclasses import dataclass

from ocotillo.lang import cps, python_cps_dynamic as dynamic, ir
from ocotillo.lang.emit import Emitter
from ocotillo.lang.expand import Expander
from ocotillo.lang.module import Compiler, install_import
from ocotillo.lang.read import SourceReader
from ocotillo.runtime import arithmetic, base_runtime, control_runtime, pairs

_SEGMENT_DEPTH = 24


_DONE = object()


_BINARY = {"+": operator.add, "-": operator.sub, "*": operator.mul,
           "<": operator.lt, "<=": operator.le, ">": operator.gt,
           ">=": operator.ge, "==": operator.eq}


_CAPTURE = object()


def _drive(step):
    machine = None
    while True:
        fn, args = step
        if fn is _DONE:
            return args[0]
        if fn is dynamic.FAIL:
            raise args[0]
        try:
            if type(fn) is tuple:
                value, = args
                while type(fn) is tuple:
                    op, left, fn = fn
                    value = left + value if op is operator.add else op(left, value)
                if fn is _DONE:
                    return value
                step = (fn, (value,)) if type(fn) is dynamic.Leave else fn(value)
            elif fn is _CAPTURE:
                receiver, k = args
                step = _invoke, (receiver, k, _Saved(k, machine.path if machine else None))
            elif fn is dynamic.EFFECT:
                if machine is None:
                    machine = dynamic.Machine(_invoke)
                step = args[0](machine, *args[1:])
            elif type(fn) is dynamic.Leave:
                step = machine.leave(fn.target, args)
            else:
                step = fn(*args)
        except BaseException as exc:
            if not machine or not machine.path:
                raise
            if isinstance(exc, Exception) and not getattr(exc, control_runtime._DELIVERED, False):
                step = dynamic.signal(control_runtime._payload(exc))
            else:
                step = dynamic.jump(None, (dynamic.FAIL, (exc,)))


@dataclass(slots=True)
class Entry:
    start: object
    direct: object = None

    def __call__(self, *args):
        if self.direct is not None and all(type(x) is int and x >= 0 for x in args):
            try:
                return self.direct(*args)
            except RecursionError:
                # The proof excludes effects, mutable reads and callbacks.
                # Restart only this pure region under the stackless driver.
                pass
        return _drive(self.start(0, _DONE, *args))


@dataclass(frozen=True, slots=True)
class _Saved:
    target: object
    path: cps.Extent | None

    def __call__(self, *values):
        value = values[0] if len(values) == 1 else control_runtime.values(*values)
        step = self.target, (value,)
        return _drive(dynamic.jump(self.path, step) if self.path else step)


@dataclass(frozen=True, slots=True)
class _Pending:
    operator: object
    operands: tuple
    parent: object

    def __call__(self, value):
        if self.operator is operator.add:
            for left in reversed(self.operands):
                value = left + value
        else:
            for left in reversed(self.operands):
                value = self.operator(left, value)
        return self.parent, (value,)


def _receive(consumer, k):
    def receive(result):
        items = result.items if isinstance(result, control_runtime.Values) else (result,)
        return _invoke, (consumer, k, *items)
    return receive


def _iterate(k, collect, procedure, *lists):
    inputs = tuple(zip(*(pairs.list_to_py(xs)[0] for xs in lists), strict=False))

    def visit(index, prefix):
        if index == len(inputs):
            return k, (pairs.reverse(prefix) if collect else None,)

        def resume(value):
            return visit(index + 1, pairs.cons(value, prefix) if collect else prefix)
        return _invoke, (procedure, resume, *inputs[index])
    return visit(0, ())


def _convert(fn, k, value):
    # Initializers in compile_module can install direct converters before
    # selection. Converters created in the graph must stay on this driver.
    if isinstance(fn, (Entry, _Saved, control_runtime.Parameter)) or id(fn) in _BY_ID:
        return _invoke, (fn, k, value)
    return k, (fn(value),)


def _invoke(fn, k, *args):
    if fn is control_runtime.call_cc:
        receiver, = args
        return _CAPTURE, (receiver, k)
    if isinstance(fn, _Saved):
        return dynamic.jump(fn.path, (fn.target, (control_runtime.values(*args),)))
    if isinstance(fn, Entry):
        return fn.start, (0, k, *args)
    if isinstance(fn, control_runtime.Parameter):
        if args and fn.converter is not None:
            value, = args
            return _convert(fn.converter, lambda x: dynamic.assign(fn, x, k), value)
        return k, (fn(*args),)
    if fn is control_runtime.make_parameter:
        return dynamic.make_parameter(_invoke, k, *args)
    if fn is control_runtime.values:
        return k, (control_runtime.values(*args),)
    if fn is control_runtime.call_with_values:
        producer, consumer = args
        return _invoke, (producer, _receive(consumer, k))
    if fn is control_runtime.dynamic_wind:
        before, thunk, after = args
        return dynamic.scope(dynamic.Wind(before, after), thunk, k)
    if fn is control_runtime.parameterize_:
        return dynamic.parameterize(_convert, args[0], args[1:], k)
    if fn is control_runtime.with_exception_handler:
        handler, thunk = args
        return dynamic.scope(dynamic.Handler(handler), thunk, k)
    if fn is control_runtime.guard_:
        handler, thunk = args
        return dynamic.scope(dynamic.Guard(handler, None, k), thunk, k)
    if fn is control_runtime.raise_continuable or fn is control_runtime.raise_:
        obj, = args
        return dynamic.signal(obj, k if fn is control_runtime.raise_continuable else None)
    if fn is control_runtime.error:
        message, *irritants = args
        return dynamic.signal(control_runtime.SchemeError(message, pairs.py_to_list(irritants)))
    if fn is control_runtime.apply:
        return _invoke, (args[0], k, *args[1:-1], *pairs.list_to_py(args[-1])[0])
    if fn is base_runtime.map_ or fn is base_runtime.for_each:
        return _iterate(k, fn is base_runtime.map_, *args)
    if any(fn is item for item in _LEAVES):
        return k, (fn(*args),)
    raise NotImplementedError("opaque call across a persistent continuation")


_LEAVES = (control_runtime.binding, control_runtime.error_object_q,
           control_runtime.error_object_message, control_runtime.error_object_irritants,
           pairs.cons, pairs.reverse, pairs.pair_q, pairs.null_q,
           arithmetic.add, pairs.scheme_list, pairs.car, pairs.cdr)
_CONTROL = {
    cps.Control.CALL_CC: control_runtime.call_cc,
    cps.Control.CALL_WITH_VALUES: control_runtime.call_with_values,
    cps.Control.VALUES: control_runtime.values,
    cps.Control.DYNAMIC_WIND: control_runtime.dynamic_wind,
    cps.Control.WITH_HANDLER: control_runtime.with_exception_handler,
    cps.Control.RAISE: control_runtime.raise_,
    cps.Control.RAISE_CONTINUABLE: control_runtime.raise_continuable,
    cps.Control.GUARD: control_runtime.guard_,
    cps.Control.GUARD_NO_MATCH: control_runtime.GUARD_NO_MATCH,
    cps.Control.BINDING: control_runtime.binding,
    cps.Control.PARAMETERIZE: control_runtime.parameterize_,
    cps.Control.MAKE_PARAMETER: control_runtime.make_parameter,
    cps.Control.ERROR: control_runtime.error,
}
_BY_ID = {id(value): op for op, value in _CONTROL.items()}


def _compile(plan, globals_, fixed, compact):
    """Emit Python blocks. Inline administrative joins, retaining real return
    points as immutable frames or reusable Python closures. Only mutable locations need boxes.
    All generated identifiers are internal. Nontrivial constants stay in the pool.
    """
    names = {}
    aliases = {}
    known = set()
    tags = set()
    pool = []
    lines = []
    namespace = {"pool": pool, "module": globals_, "entry": Entry, "invoke": _invoke}

    namespace.update(to_list=pairs.py_to_list, capture=_CAPTURE, receive=_receive)

    def name(v):
        return names.setdefault(v, f"v{len(names)}")

    def location(v):
        if isinstance(v, str):
            return f"module[{v!r}]"
        return name(v) + ("[0]" if v.assigned else "")

    def atom(node, indent):
        match node:
            case cps.Temp():
                return aliases.get(node, name(node))
            case ir.Const(value=int() as value) if type(value) is int and value.bit_length() <= 63:
                return str(value)
            case ir.Const(value=value):
                pool.append(value)
                return f"pool[{len(pool)-1}]"
            case ir.LocalRef(variable=v):
                return location(v)
            case ir.GlobalRef(module=None, name=v):
                return location(v)
            case cps.Control():
                namespace[node.name] = _CONTROL[node]
                return node.name
            case cps.Receive(consumer=consumer, continuation=k):
                return f"receive({atom(consumer, indent)}, {atom(k, indent)})"
            case cps.Function(parameters=(k, *params), body=body, tag=tag, rest=rest):
                if tag is not None and not tag.assigned:
                    tags.add(tag)
                fn = name(tag) if tag is not None else f"f{len(lines)}"
                args = ", ".join(map(name, (k, *params)))
                lines.append(f"{indent}@entry")
                if rest is not None:
                    args += f", *{name(rest)}"
                lines.append(f"{indent}def {fn}(depth, {args}):")
                if rest is not None:
                    lines.append(f"{indent}    {name(rest)} = to_list({name(rest)})")
                    params.append(rest)
                for param in params:
                    if param.assigned:
                        lines.append(f"{indent}    {name(param)} = [{name(param)}]")
                block(body, indent + "    ")
                return fn
            case cps.Join() if compact and (binary := cps.binary_return(node)):
                op, left, k = binary
                # The left operand has already been evaluated. Save its value,
                # not its location, exactly as the general join would do.
                operation = "op_" + _BINARY[op].__name__
                namespace[operation] = _BINARY[op]
                return f"({operation}, {atom(left, indent)}, {atom(k, indent)})"
            case cps.Join(parameter=v, body=body):
                fn = f"join{len(lines)}"
                lines.append(f"{indent}def {fn}({name(v)}):")
                if compact:
                    lines.append(f"{indent}    depth = 0")
                block(body, indent + "    ")
                return fn
            case cps.Primitive(operator=op, operands=(a, b)) if op in _BINARY:
                return f"({atom(a, indent)} {op} {atom(b, indent)})"
        raise NotImplementedError(type(node).__name__)

    def block(node, indent):
        def get(item):
            return atom(item, indent)

        match node:
            case cps.TailLoop(body, calls):
                for i in range(calls):
                    lines.append(f"{indent}back{i} = None")
                lines.append(f"{indent}while True:")
                block(body, indent + "    ")
            case cps.Repeat(parameters, operands):
                if parameters:
                    params = ", ".join(map(name, parameters))
                    values = ", ".join(map(get, operands))
                    lines.append(f"{indent}{params} = {values}")
                lines.append(f"{indent}continue")
            case cps.LoopCall(index, call, immediate):
                target = get(call.operator)
                args = ", ".join(map(get, call.operands))
                k = call.continuation
                # A join can observe this iteration only after we leave
                # the loop. No driver runs before the identity check.
                back = f"back{index}"
                lines.append(f"{indent}if {back} is None:")
                join = atom(k, indent + "    ")
                lines.append(f"{indent}    {back} = {join}")
                lines.append(f"{indent}if depth >= {_SEGMENT_DEPTH}:")
                lines.append(f"{indent}    return {target}.start, (0, {back}, {args})")
                lines.append(f"{indent}step = {target}.start(depth + 1, {back}, {args})")
                lines.append(f"{indent}if step[0] is not {back}:")
                lines.append(f"{indent}    return step")
                lines.append(f"{indent}{name(k.parameter)}, = step[1]")
                block(immediate, indent)
            case cps.FoldLoop(operator=op, parts=parts):
                namespace.update(packed=_Pending, operation=_BINARY[op])
                lines.append(f"{indent}pending = []")
                lines.append(f"{indent}while True:")
                for part in parts:
                    aliases[part.parameters[0]] = name(plan.parameters[0])
                    block(part.body, indent + "    ")
            case cps.Push(left, parameters, args):
                lines.append(f"{indent}pending.append({get(left)})")
                if parameters:
                    params = ", ".join(map(name, parameters))
                    values = ", ".join(map(get, args))
                    lines.append(f"{indent}{params} = {values}")
            case cps.Finish(value):
                lines.append(f"{indent}result = {get(value)}")
                lines.append(f"{indent}for left in reversed(pending):")
                lines.append(f"{indent}    result = left {plan.body.operator} result")
                lines.append(f"{indent}return {name(plan.parameters[0])}, (result,)")
            case cps.Spill(body):
                k = name(plan.parameters[0])
                lines.append(f"{indent}if pending:")
                lines.append(f"{indent}    {k} = packed(operation, tuple(pending), {k})")
                block(body, indent)
            case cps.Resume(continuation=cps.Join(parameter=v, body=body), value=value):
                # Do not defer a mutable read across a later operand or a capture.
                if isinstance(value, ir.GlobalRef) and value.name in fixed:
                    known.add(v)
                    aliases[v] = get(value)
                elif isinstance(value, (cps.Temp, ir.Const)) or (
                    isinstance(value, ir.LocalRef) and not value.variable.assigned
                ):
                    aliases[v] = get(value)
                else:
                    lines.append(f"{indent}{name(v)} = {get(value)}")
                if compact and isinstance(value, ir.LocalRef) and value.variable in tags:
                    known.add(v)
                block(body, indent)
            case cps.Resume(continuation=k, value=value):
                lines.append(f"{indent}return {get(k)}, ({get(value)},)")
            case cps.Branch(test=test, yes=yes, no=no):
                lines.append(f"{indent}if {get(test)} is not False:")
                block(yes, indent + "    ")
                if isinstance(plan.body, cps.FoldLoop):
                    # A push falls through to the next part of the loop.
                    lines.append(f"{indent}else:")
                    indent += "    "
                block(no, indent)
            case cps.Store(location=v, value=value, continuation=k):
                lines.append(f"{indent}{location(v)} = {get(value)}")
                block(cps.Resume(k, ir.Const(None)), indent)
            case cps.Capture(receiver=receiver, continuation=k):
                lines.append(f"{indent}return capture, ({get(receiver)}, {get(k)})")
            case cps.Transfer(operator=op, continuation=k, operands=operands):
                if isinstance(op, cps.Function) or (isinstance(op, cps.Temp) and op in known):
                    target = get(op)
                    args = ", ".join(map(get, (k, *operands)))
                    # Each call already has a reifiable continuation. Bypass
                    # dispatch for bounded runs, leaving tail calls stackless.
                    if compact and isinstance(k, cps.Join):
                        lines.append(f"{indent}if depth < {_SEGMENT_DEPTH}:")
                        lines.append(f"{indent}    return {target}.start(depth + 1, {args})")
                    lines.append(f"{indent}return {target}.start, (0, {args},)")
                else:
                    args = ", ".join(map(get, (op, k, *operands)))
                    lines.append(f"{indent}return invoke({args})")
            case _:
                raise NotImplementedError(type(node).__name__)

    result = atom(plan, "")
    exec(compile("\n".join(lines), "<python-cps>", "exec"), namespace)
    return namespace[result]


class _RecordingEmitter(Emitter):
    """Retain expanded definitions while using the normal compilation pipeline."""

    def __init__(self, module):
        super().__init__(module)
        self.definitions = {}
        self.plain_functions = {}

    def statements(self, node):
        if not isinstance(node, ir.Define):
            raise NotImplementedError("expected definitions only")
        if node.name in self.definitions:
            raise SyntaxError("duplicate definition")
        self.definitions[node.name] = node.value
        statements = super().statements(node)
        # Only retain single function declarations whose creation cannot
        # re-evaluate defaults, decorators or other module initialization.
        if len(statements) == 1 and isinstance(statements[0], ast.FunctionDef):
            fn = statements[0]
            if (fn.name == node.name and not fn.decorator_list and not fn.args.defaults
                    and not fn.args.kwonlyargs):
                self.plain_functions[node.name] = fn
        return statements


def _resolver(env, definitions):
    def resolve(ref):
        match ref:
            case ir.GlobalRef(module=None, name=key) if key not in definitions:
                return _BY_ID.get(id(env.get(key)))
            case ir.PyRef():
                return cps.internal_control(ref)
        return None

    return resolve


def evaluate_program(source):
    """Private whole-program entry for cross-backend conformance tests.

    Expand before running any initializer, so even a top-level capture can
    retain later definitions. Only scheme base is supported at this entry.
    """
    compiler = Compiler()
    filename = "<shared-cps>"
    expand = Expander(compiler.module, filename=filename)
    nodes = []
    imported = False
    for form in SourceReader(source, filename):
        if not imported and not (isinstance(form, pairs.Pair) and str(form.car) == "import"):
            install_import(compiler.env, ("scheme", "base"))
            imported = True
        for node in expand.toplevel(form):
            if isinstance(node, ir.Import):
                if nodes:
                    raise SyntaxError("imports must precede expressions")
                for spec in node.specs:
                    root = spec
                    while root[0] in ("only", "except", "rename", "prefix"):
                        root = root[1]
                    if root != ("scheme", "base"):
                        raise NotImplementedError("expected a scheme base import")
                    install_import(compiler.env, spec)
                imported = True
            else:
                nodes.append(node)
    definitions = {n.name for n in nodes if isinstance(n, ir.Define)}
    for n in cps.children(nodes):
        if isinstance(n, ir.SetGlobal) and n.name not in definitions:
            raise NotImplementedError("assignment outside closed program")
    plan = cps.lower_program(nodes, _resolver(compiler.env, definitions))
    return _compile(plan, compiler.env, frozenset(), True)()


def compile_module(source, *, regions=True, compact=True, loops=True, outer=True):
    """Closed definitions with direct-only initializers. Select after linking."""
    compiler = Compiler()
    compiler.bootstrap()
    env = compiler.env

    def aliases(fn):
        return {key for key, value in env.items() if value is fn}

    captures = aliases(control_runtime.call_cc)
    iterators = aliases(base_runtime.for_each)
    emitter = _RecordingEmitter(compiler.module)
    compiler._emitter = emitter
    compiler.run(source)
    definitions = emitter.definitions
    selected = cps.select(definitions, captures - definitions.keys(), iterators - definitions.keys())
    selected = frozenset(key for key in selected
                         if not isinstance(env[key], control_runtime.Parameter))
    safe = cps.direct_regions(definitions, selected) if regions else frozenset()
    # Never overwrite a public CPS binding with the private direct version.
    # Recursive calls inside the proof use only the original stock functions.
    direct = {}
    if safe and safe <= emitter.plain_functions.keys():
        # Normal def creation preserves CPython's direct-call specialization.
        private = env.copy()
        functions = [fn for key, fn in emitter.plain_functions.items() if key in safe]
        exec(compile(ast.Module(functions, []), "<direct-region>", "exec"), private)
        direct = {key: private[key] for key in safe}
    fixed = selected
    if selected:
        fixed = selected - {n.name for value in definitions.values()
                            for n in cps.children(value) if isinstance(n, ir.SetGlobal)}

    resolve = _resolver(env, definitions)
    loop_targets = fixed if compact and loops and outer else None
    plans = {name: cps.lower(definitions[name], resolve, loop_targets=loop_targets)
             for name in selected}
    if compact and loops:
        plans = cps.fold_loops(plans, fixed)
    for name, plan in plans.items():
        env[name] = _compile(plan, env, fixed, compact)
        env[name].direct = direct.get(name)
    return env, selected

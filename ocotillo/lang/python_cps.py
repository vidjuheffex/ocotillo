"""Private experiment for trusted, closed modules of procedure definitions.

A Python entry delimits capture. Do not mutate the returned module from
outside or pass arbitrary Python callbacks into the selected call graph.
"""

import ast
import operator
from dataclasses import dataclass

from ocotillo.lang import cps, ir
from ocotillo.lang.emit import Emitter
from ocotillo.lang.module import Compiler
from ocotillo.runtime import base_runtime, control_runtime

_SEGMENT_DEPTH = 24


_DONE = object()


_BINARY = {"+": operator.add, "-": operator.sub, "*": operator.mul,
           "<": operator.lt, "<=": operator.le, ">": operator.gt,
           ">=": operator.ge, "==": operator.eq}


def _drive(step):
    while True:
        fn, args = step
        if fn is _DONE:
            return args[0]
        if type(fn) is tuple:
            # A captured chain is persistent. Only advance the local cursor.
            value, = args
            while type(fn) is tuple:
                op, left, fn = fn
                value = op(left, value)
            if fn is _DONE:
                return value
            step = fn(value)
        else:
            step = fn(*args)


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
        return _drive(self.start(_DONE, *args))


@dataclass(frozen=True, slots=True)
class _Saved:
    target: object

    def __call__(self, value):
        return _drive((self.target, (value,)))


def _invoke(fn, k, *args):
    if fn is control_runtime.call_cc:
        receiver, = args
        return _invoke, (receiver, k, _Saved(k))
    if isinstance(fn, _Saved):
        value, = args
        return fn.target, (value,)
    if isinstance(fn, Entry):
        return fn.start, (k, *args)
    raise NotImplementedError("opaque call across a persistent continuation")


def _compile(plan, globals_, fixed, compact):
    """Emit Python blocks. Inline administrative joins, retaining real return
    points as immutable frames or reusable Python closures. Only mutable locations need boxes.
    All generated identifiers are internal. Constants stay in the pool.
    """
    names = {}
    aliases = {}
    known = set()
    tags = set()
    pool = []
    lines = []
    namespace = {"pool": pool, "module": globals_, "entry": Entry, "invoke": _invoke}

    namespace["binary"] = _BINARY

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
            case ir.Const(value=value):
                pool.append(value)
                return f"pool[{len(pool)-1}]"
            case ir.LocalRef(variable=v):
                return location(v)
            case ir.GlobalRef(module=None, name=v):
                return location(v)
            case cps.Function(parameters=(k, *params), body=body, tag=tag):
                if tag is not None and not tag.assigned:
                    tags.add(tag)
                fn = name(tag) if tag is not None else f"f{len(lines)}"
                args = ", ".join(map(name, (k, *params)))
                lines.append(f"{indent}@entry")
                extra = ", *, depth=0" if compact else ""
                lines.append(f"{indent}def {fn}({args}{extra}):")
                for param in params:
                    if param.assigned:
                        lines.append(f"{indent}    {name(param)} = [{name(param)}]")
                block(body, indent + "    ")
                return fn
            case cps.Join(parameter=v, body=cps.Resume(
                continuation=cps.Temp() as k,
                value=cps.Primitive(operator=op, operands=(left, right)),
            )) if (compact and op in _BINARY and right == v and left != v
                   and isinstance(left, cps.Temp) and k != v):
                # The left operand has already been evaluated. Save its value,
                # not its location, exactly as the general join would do.
                return f"(binary[{op!r}], {atom(left, indent)}, {atom(k, indent)})"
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
            case cps.Resume(continuation=cps.Join(parameter=v, body=body), value=value):
                # Do not defer a mutable read across a later operand or a capture.
                if isinstance(value, (cps.Temp, ir.Const)) or (
                    isinstance(value, ir.LocalRef) and not value.variable.assigned
                ):
                    aliases[v] = get(value)
                else:
                    lines.append(f"{indent}{name(v)} = {get(value)}")
                if isinstance(value, ir.GlobalRef) and value.name in fixed:
                    known.add(v)
                if compact and isinstance(value, ir.LocalRef) and value.variable in tags:
                    known.add(v)
                block(body, indent)
            case cps.Resume(continuation=k, value=value):
                lines.append(f"{indent}return {get(k)}, ({get(value)},)")
            case cps.Branch(test=test, yes=yes, no=no):
                lines.append(f"{indent}if {get(test)} is not False:")
                block(yes, indent + "    ")
                block(no, indent)
            case cps.Store(location=v, value=value, continuation=k):
                lines.append(f"{indent}{location(v)} = {get(value)}")
                block(cps.Resume(k, ir.Const(None)), indent)
            case cps.Transfer(operator=op, continuation=k, operands=operands):
                if isinstance(op, cps.Function) or (isinstance(op, cps.Temp) and op in known):
                    target = get(op)
                    args = ", ".join(map(get, (k, *operands)))
                    # Each call already has a reifiable continuation. Bypass
                    # dispatch for bounded runs, leaving tail calls stackless.
                    if compact and isinstance(k, cps.Join):
                        lines.append(f"{indent}if depth < {_SEGMENT_DEPTH}:")
                        lines.append(f"{indent}    return {target}.start({args}, depth=depth+1)")
                    lines.append(f"{indent}return {target}.start, ({args},)")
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


def compile_module(source, *, regions=True, compact=True):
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
    for name in selected:
        env[name] = _compile(cps.lower(definitions[name]), env, fixed, compact)
        env[name].direct = direct.get(name)
    return env, selected

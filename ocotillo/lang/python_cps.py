"""Private experiment for trusted, closed modules of procedure definitions.

A Python entry delimits capture. Do not mutate the returned module from
outside or pass arbitrary Python callbacks into the selected call graph.
"""

from dataclasses import dataclass

from ocotillo.lang import cps, ir
from ocotillo.lang.emit import Emitter
from ocotillo.lang.module import Compiler
from ocotillo.runtime import base_runtime, control_runtime

_OPS = frozenset(("+", "-", "*", "==", "<", ">", "<=", ">="))


def _done(value):
    return None, value


def _drive(step):
    while step[0] is not None:
        fn, args = step
        step = fn(*args)
    return step[1]


@dataclass(slots=True)
class Entry:
    start: object

    def __call__(self, *args):
        return _drive(self.start(_done, *args))


def _invoke(fn, k, *args):
    if fn is control_runtime.call_cc:
        receiver, = args
        saved = Entry(lambda ignored, value: (k, (value,)))
        return _invoke, (receiver, k, saved)
    if isinstance(fn, Entry):
        return fn.start, (k, *args)
    raise NotImplementedError("opaque call across a persistent continuation")


def _compile(plan, globals_):
    """Emit Python blocks. Inline administrative joins, retaining real return
    points as reusable Python closures. Only mutable locations need boxes.
    All generated identifiers are internal. Constants stay in the pool.
    """
    names = {}
    pool = []
    lines = []
    namespace = {"pool": pool, "module": globals_, "entry": Entry, "invoke": _invoke}

    def name(v):
        return names.setdefault(v, f"v{len(names)}")

    def location(v):
        if isinstance(v, str):
            return f"module[{v!r}]"
        return name(v) + ("[0]" if v.assigned else "")

    def atom(node, indent):
        match node:
            case cps.Temp():
                return name(node)
            case ir.Const(value=value):
                pool.append(value)
                return f"pool[{len(pool)-1}]"
            case ir.LocalRef(variable=v):
                return location(v)
            case ir.GlobalRef(module=None, name=v):
                return location(v)
            case cps.Function(parameters=(k, *params), body=body, tag=tag):
                fn = name(tag) if tag is not None else f"f{len(lines)}"
                args = ", ".join(map(name, (k, *params)))
                lines.append(f"{indent}@entry")
                lines.append(f"{indent}def {fn}({args}):")
                for param in params:
                    if param.assigned:
                        lines.append(f"{indent}    {name(param)} = [{name(param)}]")
                block(body, indent + "    ")
                return fn
            case cps.Join(parameter=v, body=body):
                fn = f"join{len(lines)}"
                lines.append(f"{indent}def {fn}({name(v)}):")
                block(body, indent + "    ")
                return fn
            case cps.Primitive(operator=op, operands=(a, b)) if op in _OPS:
                return f"({atom(a, indent)} {op} {atom(b, indent)})"
        raise NotImplementedError(type(node).__name__)

    def block(node, indent):
        def get(item):
            return atom(item, indent)

        match node:
            case cps.Resume(continuation=cps.Join(parameter=v, body=body), value=value):
                lines.append(f"{indent}{name(v)} = {get(value)}")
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

    def statements(self, node):
        if not isinstance(node, ir.Define):
            raise NotImplementedError("expected definitions only")
        if node.name in self.definitions:
            raise SyntaxError("duplicate definition")
        self.definitions[node.name] = node.value
        return super().statements(node)


def compile_module(source):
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
    for name in selected:
        env[name] = _compile(cps.lower(definitions[name]), env)
    return env, selected

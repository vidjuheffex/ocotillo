"""Private persistent-frame experiment over Ocotillo's expanded Scheme IR.

Live returns are transient. Captured frames are immutable and share lexical locations.
Only selected definitions use this small VM. Unsupported forms are rejected.
"""

from __future__ import annotations

import ast
import asyncio
import importlib
import operator
from contextvars import ContextVar
from dataclasses import dataclass

from ocotillo import libraries, names
from ocotillo.lang import ir
from ocotillo.lang.emit import Emitter
from ocotillo.runtime import base_runtime, control_runtime as control
from ocotillo.runtime.pairs import Pair, list_to_py, py_to_list

_ACTIVE = ContextVar("persistent_machine", default=None)
_UNSET = object()
_PENDING = object()
NATIVE_DEPTH = 16

OPS = {"+": operator.add, "-": operator.sub, "*": operator.mul,
       "==": operator.eq, "<": operator.lt, ">": operator.gt,
       "<=": operator.le, ">=": operator.ge}


class Unsupported(RuntimeError):
    pass


@dataclass(slots=True)
class Cell:
    value: object = _UNSET


@dataclass(frozen=True, slots=True, eq=False)
class Code:
    parameters: tuple
    rest: object
    instructions: tuple
    name: object = None
    # Optional private compiled-block table; synthetic control code stays interpreted.
    blocks: tuple | None = None
    leaf: bool = False
    global_calls: tuple = ()


@dataclass(frozen=True, slots=True, eq=False)
class Frame:
    code: Code
    pc: int
    operands: tuple
    env: dict
    parent: Frame | None
    depth: int


@dataclass(slots=True)
class NestedExit:
    """A native inner loop transferred control before returning its value."""

    resume_pc: int
    outer_env: dict
    code: Code
    pc: int | None
    stack: list
    env: dict | NestedExit


@dataclass(frozen=True, slots=True, eq=False)
class Closure:
    code: Code
    env: dict
    runtime: Runtime

    def __call__(self, *args):
        active = _ACTIVE.get()
        if self.code.leaf and (active is None or active is self.runtime):
            if active is self.runtime:
                return self.runtime.run_leaf(self, *args)
            token = _ACTIVE.set(self.runtime)
            try:
                return self.runtime.run_leaf(self, *args)
            finally:
                _ACTIVE.reset(token)
        if active is not None:
            raise Unsupported("cannot reenter selected Scheme through an opaque Python callback")
        return self.runtime.start(self, *args)

    def bind(self, args):
        n = len(self.code.parameters)
        if len(args) < n or (self.code.rest is None and len(args) != n):
            raise TypeError("wrong number of arguments")
        env = self.env | {var: Cell(value) for var, value in zip(self.code.parameters, args)}
        if self.code.rest is not None:
            env[self.code.rest] = Cell(py_to_list(args[n:]))
        return env


@dataclass(frozen=True, slots=True, eq=False)
class Wind:
    before: object
    after: object
    parent: Wind | None
    guard: tuple | None = None


@dataclass(frozen=True, slots=True, eq=False)
class Continuation:
    """Reusable control state delimited by a selected machine entry."""

    runtime: Runtime
    frame: Frame | None
    wind: Wind | None

    def __call__(self, *values):
        if _ACTIVE.get() is not None:
            raise Unsupported("continuation crossed an opaque Python callback")
        return self.runtime.start(self, *values)


@dataclass(frozen=True, slots=True, eq=False)
class Complete:
    value: object


@dataclass(slots=True)
class Suspended:
    runtime: Runtime
    frame: Frame | None
    future: object
    wind: Wind | None
    resumed: bool = False

    def abort(self, error):
        if self.resumed:
            raise RuntimeError("wait already resumed")
        self.resumed = True
        return self.runtime.unwind(self.wind, error)

    def resume(self):
        if self.resumed:
            raise RuntimeError("wait already resumed")
        self.resumed = True
        try:
            value = self.runtime.touch(self.future)
        except BaseException as error:
            return self.runtime.unwind(self.wind, error)
        return self.runtime.resume(self.frame, value, self.wind)


class Builder:
    def __init__(self):
        self.instructions = []
        self.global_calls = []

    def emit(self, op, arg=None):
        self.instructions.append((op, arg))
        return len(self.instructions) - 1

    def patch(self, at):
        op, _ = self.instructions[at]
        self.instructions[at] = (op, len(self.instructions))

    @classmethod
    def procedure(cls, node):
        if node.keywords:
            raise Unsupported("keyword parameters")
        b = cls()
        b.expr(node.body, tail=True)
        b.emit("return")
        return Code(tuple(node.parameters), node.rest, tuple(b.instructions), node.name,
                    global_calls=tuple(b.global_calls))

    def expr(self, node, tail=False):
        k = type(node)
        if k is ir.Const:
            if node.literal_builder:
                raise Unsupported("literal builder")
            self.emit("const", node.value)
        elif k is ir.Python:
            self.emit("const", node.value)
        elif k is ir.LocalRef:
            self.emit("local", node.variable)
        elif k is ir.GlobalRef:
            self.emit("global", (node.module, node.name))
        elif k is ir.PyRef:
            self.emit("py", (node.module, node.attributes))
        elif k is ir.Lambda:
            self.emit("closure", self.procedure(node))
        elif k is ir.If:
            self.expr(node.test)
            no = self.emit("false")
            self.expr(node.consequent, tail)
            end = self.emit("jump")
            self.patch(no)
            self.expr(node.alternate, tail)
            self.patch(end)
        elif k is ir.Seq:
            for item in node.items[:-1]:
                self.expr(item)
                self.emit("pop")
            self.expr(node.items[-1], tail)
        elif k is ir.Let:
            for value in node.values:
                self.expr(value)
            self.emit("bind", tuple(node.variables))
            self.expr(node.body, tail)
        elif k is ir.Scope:
            self.emit("allocate", tuple(node.variables))
            if not node.items:
                self.emit("const", None)
            for i, (var, item) in enumerate(node.items):
                last = i == len(node.items) - 1
                self.expr(item, tail and last and var is None)
                if var is not None:
                    self.emit("set", var)
                if not last:
                    self.emit("pop")
        elif k is ir.SetLocal:
            self.expr(node.value)
            self.emit("set", node.variable)
        elif k is ir.SetGlobal:
            if node.module is not None or node.publish:
                raise Unsupported("published or imported global assignment")
            self.expr(node.value)
            self.emit("set_global", node.name)
        elif k is ir.NamedLet:
            # Fresh lexical location for the recursive binding and a new
            # activation for every iteration, including captured variables.
            for value in node.values:
                self.expr(value)
            self.emit("named", (node.tag, self.procedure(
                ir.Lambda(node.parameters, None, node.body, name=node.name)
            ), len(node.values), tail))
        elif k is ir.Call:
            if node.keywords:
                raise Unsupported("keyword calls")
            self.expr(node.function)
            for arg in node.arguments:
                self.expr(arg)
            site = self.emit("tail" if tail else "call", len(node.arguments))
            if not tail and type(node.function) is ir.GlobalRef and node.function.module is None:
                self.global_calls.append((site, node.function.name))
        elif k is ir.Primitive:
            for arg in node.arguments:
                self.expr(arg)
            self.emit("primitive", (node.operator, len(node.arguments)))
        else:
            raise Unsupported(k.__name__)


def primitive(op, args):
    if op in ir.Primitive.COMPARISONS:
        return all(OPS[op](a, b) for a, b in zip(args, args[1:]))
    if len(args) == 1:
        return -args[0]
    value = args[0]
    for arg in args[1:]:
        value = OPS[op](value, arg)
    return value


class Runtime:
    def __init__(self, compiler):
        self.globals = compiler.env
        self.touch = self.globals.get(names.munge("touch"))
        self.register = self.globals.get(names.munge("future-on-ready!"))
        self.max_depth = 0

    def adapt_parameters(self, args):
        raise Unsupported("parameterize requires a task-local binding adapter")

    def is_wait(self, proc, args):
        return proc is self.touch and proc is not None

    def poll(self, args, target, wind):
        if len(args) != 1:
            raise Unsupported("timed touch")
        future, = args
        result = self.touch(future, 0, lambda: _PENDING)
        if result is _PENDING:
            return Suspended(self, target, future, wind)
        return Complete(result)

    def specialize(self, proc, args):
        return proc

    def foreign_call(self, proc, args):
        return proc(*args)

    def direct_iterate(self, fn):
        return False

    def start(self, proc, *args):
        state = self.enter(proc, *args)
        if isinstance(state, Suspended):
            raise Unsupported("pending future requires asynchronous entry")
        return state.value

    def enter(self, proc, *args):
        code = Code((), None, tuple([("const", proc), *[("const", a) for a in args],
                                     ("tail", len(args)), ("return", None)]))
        return self._drive(code, 0, [], {}, None, None)

    def resume(self, frame, value, wind=None):
        if frame is None:
            return Complete(value)
        return self._drive(frame.code, frame.pc, [*frame.operands, value], frame.env, frame.parent, wind)

    def unwind(self, wind, error):
        if wind is None:
            raise error
        # Leave each extent before invoking its after thunk. A transfer out
        # of the thunk supersedes the pending exception.
        def propagate():
            raise error

        steps = []
        current = wind
        while current is not None:
            if (current.guard is not None and isinstance(error, Exception)
                    and not isinstance(error, Unsupported)):
                handler, target = current.guard
                reason = error.payload if isinstance(error, control.SchemeRaise) else error
                steps.extend((("wind_leave", current), ("const", handler), ("const", reason),
                              ("call", 1), ("guard_result", error), ("return", None)))
                return self._drive(Code((), None, tuple(steps)), 0, [], {}, target, wind)
            steps.extend((("wind_leave", current), ("const", current.after),
                          ("call", 0), ("pop", None)))
            current = current.parent
        steps.extend((("const", propagate), ("tail", 0)))
        return self._drive(Code((), None, tuple(steps)), 0, [], {}, None, wind)

    def _drive(self, code, pc, stack, env, parent, wind):
        token = _ACTIVE.set(self)
        try:
            extent = [wind]
            try:
                return self._loop(code, pc, stack, env, parent, wind, extent)
            except BaseException as error:
                if extent[0] is None:
                    raise
                return self.unwind(extent[0], error)
        finally:
            _ACTIVE.reset(token)

    @staticmethod
    def _freeze(pending, parent):
        """Promote only the active suffix, retaining an already captured prefix."""
        depth = parent.depth if parent else 0
        for code, pc, stack, env in pending:
            depth += 1
            parent = Frame(code, pc, tuple(stack), env, parent, depth)
        pending.clear()
        return parent

    def _loop(self, code, pc, stack, env, parent, wind, extent):
        # One transient return stack per invocation of the driver, never
        # shared with another task or continuation. A caller lends its
        # operand list to this stack until normal return or promotion.
        pending = []
        while True:
            if code.blocks is not None:
                # The compiled backend performs all straight-line work in
                # generated Python. Only control transfers enter this dispatcher.
                if pc == 0 and getattr(code.blocks[0], "native_loop", False):
                    level = (parent.depth if parent else 0) + len(pending)
                    pc, env = code.blocks[0](self, stack, env, level)
                while pc is not None and pc >= 0:
                    pc, env = code.blocks[pc](self, stack, env)
                # Nested exits follow the same transient return convention.
                while pc is None:
                    nested = env
                    pending.append((code, nested.resume_pc, stack, nested.outer_env))
                    depth = (parent.depth if parent else 0) + len(pending)
                    self.max_depth = max(self.max_depth, depth)
                    code, pc, stack, env = nested.code, nested.pc, nested.stack, nested.env
                pc = ~pc
            op, arg = code.instructions[pc]
            pc += 1
            if op == "const":
                stack.append(arg)
            elif op == "local":
                value = env[arg].value
                if value is _UNSET:
                    raise RuntimeError("uninitialized lexical location")
                stack.append(value)
            elif op == "global":
                module, name = arg
                scope = self.globals if module is None else libraries.module_globals(self.globals, module)
                stack.append(scope[name])
            elif op == "py":
                module, attrs = arg
                value = importlib.import_module(module)
                for attr in attrs:
                    value = getattr(value, attr)
                stack.append(value)
            elif op == "closure":
                stack.append(Closure(arg, env, self))
            elif op == "false":
                if stack.pop() is False:
                    pc = arg
            elif op == "jump":
                pc = arg
            elif op == "pop":
                stack.pop()
            elif op == "bind":
                values = stack[-len(arg):] if arg else []
                if arg:
                    del stack[-len(arg):]
                env = env | {var: Cell(value) for var, value in zip(arg, values)}
            elif op == "allocate":
                env = env | {var: Cell() for var in arg}
            elif op == "set":
                env[arg].value = stack.pop()
                stack.append(None)
            elif op == "set_global":
                self.globals[arg] = stack.pop()
                stack.append(None)
            elif op == "primitive":
                operator_, n = arg
                values = stack[-n:]
                del stack[-n:]
                stack.append(primitive(operator_, values))
            elif op == "guard_result":
                if stack[-1] is control.GUARD_NO_MATCH:
                    raise arg
            elif op == "wind_push":
                extent[0] = wind = Wind(*arg, wind)
            elif op == "wind_leave":
                if arg is not None and wind is not arg:
                    raise AssertionError("wind transition mismatch")
                extent[0] = wind = wind.parent
            elif op == "wind_enter":
                if wind is not arg.parent:
                    raise AssertionError("wind transition mismatch")
                extent[0] = wind = arg
            elif op == "map_next":
                fn, lists, rev, collect = arg
                value = stack.pop()
                code, pc, stack = map_code(fn, lists, Pair(value, rev) if collect else rev, collect), 0, []
            elif op == "restore":
                pending.clear()
                target, result = arg
                if target is None:
                    return Complete(result)
                code, pc, stack, env, parent = (target.code, target.pc,
                    [*target.operands, result], target.env, target.parent)
            elif op in ("call", "tail", "named", "return", "values_tail"):
                if op == "return":
                    result = stack.pop()
                else:
                    if op == "values_tail":
                        proc = arg
                        value = stack.pop()
                        args = value.items if type(value) is control.Values else (value,)
                        tail = True
                    elif op == "named":
                        var, nested, n, tail = arg
                        args = tuple(stack[-n:]) if n else ()
                        if n:
                            del stack[-n:]
                        cell = Cell()
                        proc = cell.value = Closure(nested, env | {var: cell}, self)
                    else:
                        n, tail = arg, op == "tail"
                        args = tuple(stack[-n:]) if n else ()
                        if n:
                            del stack[-n:]
                        proc = stack.pop()
                    if (not tail and isinstance(proc, Closure) and proc.code.leaf
                            and proc.runtime is self):
                        stack.append(proc(*args))
                        continue
                    if not tail:
                        pending.append((code, pc, stack, env))
                        depth = (parent.depth if parent else 0) + len(pending)
                        if depth > self.max_depth:
                            self.max_depth = depth

                    while True:
                        if isinstance(proc, Closure):
                            if proc.runtime is not self:
                                raise Unsupported("cross-runtime closure")
                            fast = self.specialize(proc, args)
                            if fast is not proc:
                                result = fast(*args)
                                proc = None
                                break
                            if proc.code.leaf:
                                result = proc(*args)
                                proc = None
                                break
                            code = proc.code
                            entry = getattr(code.blocks[0], "native_call", None) if code.blocks else None
                            if entry is not None and len(args) == len(code.parameters):
                                level = (parent.depth if parent else 0) + len(pending)
                                result, transfer = entry(self, proc.env, NATIVE_DEPTH, level, *args)
                                if transfer is None:
                                    proc = None
                                else:
                                    pc, stack, env = transfer
                            else:
                                pc, stack, env = 0, [], proc.bind(args)
                            break
                        if isinstance(proc, Continuation):
                            if proc.runtime is not self:
                                raise Unsupported("cross-runtime continuation")
                            # A jump abandons both kinds of current callers.
                            pending.clear()
                            parent = None
                            destination = proc
                            result = control.values(*args)
                            if wind is not destination.wind:
                                code = transition(wind, destination, result)
                                pc, stack, env, parent = 0, [], {}, None
                                proc = Closure(code, {}, self)
                                break
                            parent = proc.frame
                            break
                        if proc is control.call_cc:
                            proc, = args
                            parent = self._freeze(pending, parent)
                            args = (Continuation(self, parent, wind),)
                            continue
                        if proc is control.apply:
                            proc, *items, rest = args
                            suffix, _ = list_to_py(rest)
                            args = (*items, *suffix)
                            continue
                        if proc is base_runtime.map_ or proc is base_runtime.for_each:
                            fn, *lists = args
                            if not lists:
                                raise TypeError("expected at least one list")
                            if self.direct_iterate(fn):
                                result = proc(fn, *lists)
                                break
                            code = map_code(fn, tuple(lists), (), proc is base_runtime.map_)
                            proc, args = Closure(code, {}, self), ()
                            continue
                        if proc is control.guard_:
                            handler, body = args
                            # The guard target must survive an unwound driver.
                            parent = self._freeze(pending, parent)
                            extent[0] = wind = Wind(_noop, _noop, wind, (handler, parent))
                            code = Code((), None, (
                                ("const", body), ("call", 0), ("wind_leave", wind),
                                ("return", None),
                            ))
                            proc, args = Closure(code, {}, self), ()
                            continue
                        if proc is control.with_exception_handler:
                            raise Unsupported("resumable with-exception-handler")
                        if proc is control.parameterize_:
                            args = self.adapt_parameters(args)
                            proc = control.dynamic_wind
                        if proc is control.dynamic_wind:
                            before, body, after = args
                            code = Code((), None, (
                                ("const", before), ("call", 0), ("pop", None),
                                ("wind_push", (before, after)),
                                ("const", body), ("call", 0), ("wind_leave", None),
                                ("const", after), ("call", 0), ("pop", None),
                                ("return", None),
                            ))
                            proc, args = Closure(code, {}, self), ()
                            continue
                        if proc is control.call_with_values:
                            producer, consumer = args
                            code = Code((), None, (
                                ("const", producer), ("call", 0), ("values_tail", consumer),
                            ))
                            proc, args = Closure(code, {}, self), ()
                            continue
                        if self.is_wait(proc, args):
                            # Poll synchronously before publishing any saved
                            # state. Ready futures take the ordinary return.
                            outcome = self.poll(args, None, wind)
                            if isinstance(outcome, Suspended):
                                outcome.frame = self._freeze(pending, parent)
                                return outcome
                            result = outcome.value
                            break
                        result = self.foreign_call(proc, args)
                        break
                    if isinstance(proc, Closure):
                        continue
                if pending:
                    code, pc, stack, env = pending.pop()
                    stack.append(result)
                elif parent is not None:
                    # Frozen operands may be used again by a multi-shot jump.
                    code, pc, stack, env, parent = (parent.code, parent.pc,
                        [*parent.operands, result], parent.env, parent.parent)
                else:
                    return Complete(result)
            else:
                raise AssertionError(op)


def _noop():
    return None


def map_code(fn, lists, rev, collect):
    if not all(type(item) is Pair for item in lists):
        value = py_to_list(reversed(list_to_py(rev)[0])) if collect else None
        return Code((), None, (("const", value), ("return", None)))
    # Snapshot the unconsumed tails and privately accumulated prefix in each
    # continuation. Never mutate a prefix captured by a callback's call/cc.
    args = tuple(item.car for item in lists)
    tails = tuple(item.cdr for item in lists)
    steps = (("const", fn), *(("const", arg) for arg in args),
             ("call", len(args)), ("map_next", (fn, tails, rev, collect)))
    return Code((), None, steps)


def transition(current, destination, value):
    """Emit a persistent wind transition, exiting inner then entering outer."""
    old = set()
    w = current
    while w is not None:
        old.add(w)
        w = w.parent
    entering = []
    common = destination.wind
    while common is not None and common not in old:
        entering.append(common)
        common = common.parent
    steps = []
    while current is not common:
        steps.extend((("wind_leave", current), ("const", current.after),
                      ("call", 0), ("pop", None)))
        current = current.parent
    for w in reversed(entering):
        steps.extend((("const", w.before), ("call", 0), ("pop", None), ("wind_enter", w)))
    steps.append(("restore", (destination.frame, value)))
    return Code((), None, tuple(steps))


async def wait_ready(register, future):
    loop = asyncio.get_running_loop()
    signal = loop.create_future()

    def complete():
        if not signal.done():
            signal.set_result(None)

    withdraw = register(future, lambda _: loop.call_soon_threadsafe(complete))
    try:
        await signal
    finally:
        withdraw()


async def run(runtime, proc, *args):
    state = runtime.enter(proc, *args)
    while isinstance(state, Suspended):
        try:
            await wait_ready(runtime.register, state.future)
        except BaseException as error:
            state = state.abort(error)
        else:
            state = state.resume()
    return state.value


class PersistentEmitter(Emitter):
    builder = Builder

    def retain(self, node, statement, closure):
        pass

    def __init__(self, runtime, module):
        super().__init__(module)
        self.runtime = runtime
        self.index = 0

    def statements(self, node):
        if type(node) is not ir.Define or type(node.value) is not ir.Lambda:
            return super().statements(node)
        code = self.builder.procedure(node.value)
        statements = super().statements(node)
        # Preserve stock declaration/publication order; replace only the
        # generated definition. The private constant is not serializable.
        key = f"_Z_persistent_constant_{id(self)}_{self.index}"
        self.index += 1
        self.runtime.globals[key] = Closure(code, {}, self.runtime)
        for i, statement in enumerate(statements):
            if isinstance(statement, ast.FunctionDef) and statement.name == node.name:
                self.retain(node, statement, self.runtime.globals[key])
                statements[i] = ast.copy_location(ast.Assign(
                    [ast.Name(node.name, ast.Store())], ast.Name(key, ast.Load())
                ), statement)
                return statements
        raise Unsupported("unexpected emitted lambda definition")


def compile_persistent(compiler, source, runtime=None):
    runtime = Runtime(compiler) if runtime is None else runtime
    original = compiler._emitter
    compiler._emitter = PersistentEmitter(runtime, compiler.module)
    try:
        compiler.run(source, "<persistent-frames>")
    finally:
        compiler._emitter = original
    return runtime

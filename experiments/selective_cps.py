"""Private experiment: selective, one-shot suspension of compiled Scheme.

Only explicitly selected compilation units are transformed. This is not a
public library, a replacement for SRFI 290, or a general continuation system.
"""

from __future__ import annotations

import ast
import asyncio
from contextvars import ContextVar
from dataclasses import dataclass
from functools import wraps
from threading import Lock

from ocotillo import names
from ocotillo.lang.emit import Emitter, TAIL_CALL
from ocotillo.lang.module import Compiler
from ocotillo.runtime import base_runtime, control_runtime as control
from ocotillo.runtime.notifications import ReadyCallbacks
from ocotillo.runtime.pairs import Pair, list_to_py, py_to_list
from ocotillo.runtime.srfi18_runtime import make_mutex

_CALL = "_Z_experiment_call"
_WRAP = "_Z_experiment_wrap"
_TAIL = "_Z_experiment_tail"
_PENDING = object()
_ACTIVE = ContextVar("cooperative_adapters", default=())


@dataclass(frozen=True, slots=True)
class Call:
    procedure: object
    args: tuple
    kwargs: dict


@dataclass(frozen=True, slots=True)
class TailRequest(Call):
    pass


def tail_request(procedure, /, *args, **kwargs):
    return TailRequest(procedure, args, kwargs)


def request(procedure, /, *args, **kwargs):
    return Call(procedure, args, kwargs)


@dataclass(frozen=True, slots=True)
class Wait:
    future: object
    register: object


@dataclass(frozen=True, slots=True)
class Done:
    value: object


class ForeignBoundaryError(RuntimeError):
    """A normal Python caller cannot be parked by the experiment."""


class Parked:
    """One-shot continuation delimited by the machine's entry point."""

    def __init__(self, machine, wait):
        self._machine = machine
        self.wait = wait

    def resume(self, *, error=None):
        machine, self._machine = self._machine, None
        if machine is None:
            raise RuntimeError("continuation already resumed")
        return machine._advance(error=error)


def wrap(raw):
    @wraps(raw)
    def procedure(*args, **kwargs):
        # Preserve the usual callable contract for synchronous Python callers.
        # A genuinely pending wait must go through an asynchronous entry.
        machine = Machine(procedure, *args, adapters=_ACTIVE.get(), **kwargs)
        state = machine.advance()
        while isinstance(state, Parked):
            state = state.resume(error=ForeignBoundaryError(
                "pending await crossed a synchronous Python boundary"
            ))
        return state.value

    procedure._experiment_raw = raw
    return procedure


class Lower(ast.NodeTransformer):
    """Turn unknown calls in selected functions into explicit call requests.

    Python expressions, locals and branches remain ordinary Python AST.
    Pure functions requiring no calls stay ordinary functions. TailCall
    constructors remain returns and are handled by the machine.
    """

    def __init__(self):
        self.active = False
        self.suspends = False

    def visit_FunctionDef(self, node):
        active, suspends = self.active, self.suspends
        self.active, self.suspends = True, False
        # Defaults/decorators execute in the enclosing scope, not this frame.
        node.body = [self.visit(statement) for statement in node.body]
        if self.suspends:
            # A tail-only function may otherwise have no syntactic yield.
            dead_yield = ast.If(ast.Constant(False), [ast.Expr(ast.Yield())], [])
            node.body.append(ast.copy_location(dead_yield, node))
            node.decorator_list = [ast.Name(_WRAP, ast.Load())]
        self.active, self.suspends = active, suspends
        return node

    def visit_Return(self, node):
        # The stock emitter sometimes emits a direct call in tail position
        # (when it knows the target's calling convention). The experiment's
        # convention differs: all such calls must replace their caller.
        value = node.value
        if (self.active and isinstance(value, ast.Call)
                and not (isinstance(value.func, ast.Name) and value.func.id == TAIL_CALL)):
            self.suspends = True
            value = self.generic_visit(value)
            node.value = ast.copy_location(ast.Call(
                ast.Name(_TAIL, ast.Load()), [value.func, *value.args], value.keywords
            ), value)
            return node
        return self.generic_visit(node)

    def visit_Call(self, node):
        node = self.generic_visit(node)
        if not self.active:
            return node
        if isinstance(node.func, ast.Name) and node.func.id == TAIL_CALL:
            self.suspends = True
            return node
        self.suspends = True
        call = ast.Call(ast.Name(_CALL, ast.Load()), [node.func, *node.args], node.keywords)
        return ast.copy_location(ast.Yield(call), node)


class CooperativeEmitter(Emitter):
    def statements(self, node):
        statements = super().statements(node)
        return [Lower().visit(statement) for statement in statements]


def compile_selected(compiler, source, filename="<cooperative>"):
    """Compile selected definitions; keep the same globals and normal imports.

    Use debug_names to disable direct callback and self-tail optimizations in
    this experimental path. The original compiler stays installed afterwards.
    """
    compiler.env.update({_CALL: request, _WRAP: wrap, _TAIL: tail_request})
    original = compiler._emitter
    compiler._emitter = CooperativeEmitter(compiler.module, debug_names=True)
    try:
        return compiler.run(source, filename)
    finally:
        compiler._emitter = original


def new_compiler():
    compiler = Compiler()
    compiler.bootstrap()
    compiler.run("(import (srfi 290))")
    return compiler


def _map(procedure, first, *more, collect=True):
    lists = [first, *more]
    results = []
    while all(type(item) is Pair for item in lists):
        value = yield request(procedure, *(item.car for item in lists))
        if collect:
            results.append(value)
        lists = [item.cdr for item in lists]
    return py_to_list(results) if collect else None


def _apply(procedure, *args):
    if not args:
        raise TypeError("apply requires a final argument list")
    rest, _ = list_to_py(args[-1])
    if False:
        yield
    return control.TailCall(procedure, *args[:-1], *rest)


def _call_with_values(producer, consumer):
    result = yield request(producer)
    args = result.items if type(result) is control.Values else (result,)
    return control.TailCall(consumer, *args)


def _touch(touch, register, future, *options):
    if options:
        raise NotImplementedError("timed cooperative touch is outside this prototype")
    # Zero-time touch demands a lazy future; unlike future-ready? it starts it.
    # The sentinel cannot be confused with an ordinary Scheme result.
    result = touch(future, 0, lambda: _PENDING)
    if result is not _PENDING:
        return result
    yield Wait(future, register)
    return touch(future)


class Machine:
    """An explicit stack of generator frames, not Python stack switching."""

    def __init__(self, procedure, *args, adapters=(), parameter_bindings=None, **kwargs):
        self.adapters = adapters
        self.parameter_bindings = parameter_bindings
        self.frames = [self._entry(request(procedure, *args, **kwargs))]
        self.max_depth = 1
        self.started = False

    @staticmethod
    def _entry(call):
        return (yield call)

    def _dispatch(self, call):
        p = call.procedure
        for target, adapter in self.adapters:
            if p is target:
                return True, adapter(*call.args, **call.kwargs)
        raw = getattr(p, "_experiment_raw", None)
        if raw is not None:
            return True, raw(*call.args, **call.kwargs)
        if control.is_trampoline(p):
            p = p._scheme_raw
        return False, p(*call.args, **call.kwargs)

    def advance(self):
        if self.started:
            raise RuntimeError("machine already started; resume its continuation")
        self.started = True
        return self._advance()

    def _advance(self, *, error=None):
        token = _ACTIVE.set(self.adapters)
        try:
            if self.parameter_bindings is None:
                return self._drive(error)

            def bound_step():
                try:
                    return self._drive(error)
                finally:
                    # Snapshot the task's current cells before removing them
                    # from native thread-local state at the scheduler boundary.
                    self.parameter_bindings = control.capture_parameter_bindings()

            return control.run_with_parameter_bindings(bound_step, self.parameter_bindings)
        finally:
            _ACTIVE.reset(token)

    def _drive(self, error):
        value = None
        while self.frames:
            frame = self.frames[-1]
            try:
                if error is None:
                    event = frame.send(value)
                else:
                    failure, error = error, None
                    event = frame.throw(failure)
            except StopIteration as stopped:
                self.frames.pop()
                value = stopped.value
                if type(value) is control.TailCall:
                    event = request(value.procedure, *value.args)
                elif isinstance(value, TailRequest):
                    event = value
                else:
                    continue
            except BaseException as failure:
                self.frames.pop()
                error = failure
                value = None
                continue

            if isinstance(event, Wait):
                return Parked(self, event)
            if not isinstance(event, Call):
                raise RuntimeError(f"unexpected cooperative event: {event!r}")
            # Resolve tail calls without creating a new parent activation.
            while True:
                try:
                    suspends, result = self._dispatch(event)
                except BaseException as failure:
                    error, value = failure, None
                    break
                if suspends:
                    self.frames.append(result)
                    self.max_depth = max(self.max_depth, len(self.frames))
                    value = None
                    break
                if type(result) is control.TailCall:
                    event = request(result.procedure, *result.args)
                    continue
                if isinstance(result, TailRequest):
                    event = result
                    continue
                value = result
                break
        if error is not None:
            raise error
        return Done(value)


class TaskOutcome:
    """Experimental SRFI future backed by a task on the current event loop."""

    def __init__(self):
        self.lock = Lock()
        self.callbacks = ReadyCallbacks(self.lock)
        self.outcome = None

    def wait(self, timeout):
        with self.lock:
            if self.outcome is not None:
                return self.outcome
            if timeout == 0 and timeout is not False:
                return False
        raise ForeignBoundaryError("cooperative task cannot block its event loop")

    def publish(self, outcome):
        with self.lock:
            self.outcome = outcome
            callbacks = self.callbacks.claim()
        for notify in callbacks:
            notify()


def future_adapters(compiler, *, cooperative_spawn=False):
    touch = compiler.env[names.munge("touch")]
    register = compiler.env[names.munge("future-on-ready!")]
    adapters = (
        (touch, lambda *args: _touch(touch, register, *args)),
        (base_runtime.map_, _map),
        (base_runtime.for_each, lambda *args: _map(*args, collect=False)),
        (control.apply, _apply),
        (control.call_with_values, _call_with_values),
    )
    if not cooperative_spawn:
        return adapters

    # The internal future record already abstracts waiting and notifications.
    # Reuse it with a started task rather than change any public binding.
    compiler.run("(import (prefix (only (ocotillo future core) make-pending-future) cps:))")
    make_pending = compiler.env[names.munge("cps:make-pending-future")]
    eager = compiler.env[names.munge("make-eager-future")]
    running = set()

    def spawn(thunk):
        if not callable(thunk):
            raise TypeError("expected a future thunk")
        state = TaskOutcome()
        future = make_pending(False, make_mutex(), True, state.wait, state.callbacks.register)

        bindings = control.capture_parameter_bindings()

        async def execute():
            try:
                result = await run(Machine(thunk, adapters=adapters, parameter_bindings=bindings))
            except BaseException as failure:
                reason = failure.payload if isinstance(failure, control.SchemeRaise) else failure
                state.publish(lambda: control.raise_(reason))
            else:
                state.publish(lambda: result)

        task = asyncio.get_running_loop().create_task(execute())
        running.add(task)
        task.add_done_callback(running.discard)
        # The dispatcher handles adapter bodies as generator frames.
        if False:
            yield
        return future

    adapters += ((eager, spawn),)
    return adapters


async def run(machine):
    """Drive one-shot continuations from the currently running asyncio loop."""
    loop = asyncio.get_running_loop()
    state = machine.advance()
    while isinstance(state, Parked):
        signal = loop.create_future()

        def complete(signal=signal):
            if not signal.done():
                signal.set_result(None)

        def notify(_future, complete=complete):
            loop.call_soon_threadsafe(complete)

        withdraw = None
        try:
            withdraw = state.wait.register(state.wait.future, notify)
            await signal
        except BaseException as error:
            if withdraw is not None:
                withdraw()
            state = state.resume(error=error)
        else:
            withdraw()
            state = state.resume()
    return state.value

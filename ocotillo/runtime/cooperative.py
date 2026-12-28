"""Delimit a one-shot Scheme computation at a desktop event-loop callback."""

import sys
import threading
from contextvars import copy_context
from dataclasses import dataclass
from types import BuiltinFunctionType, CellType, CodeType, FunctionType
from weakref import ref

from ocotillo.runtime import base_runtime, booleans, pairs
from ocotillo.runtime import control_runtime as control
from ocotillo.runtime.notifications import ReadyCallbacks
from ocotillo.runtime.pairs import Pair, py_to_list
from ocotillo.runtime.srfi18_runtime import _seconds_until, make_mutex

# Propagated by Scheme imports, including prefixed and re-exported macros.
_Z_cooperative = True
_entries = {}
_PENDING = object()


def _children(code):
    return (child for child in code.co_consts if type(child) is CodeType)


def _link(direct, group, path):
    key = id(direct)

    def remove(reference):
        if _entries.get(key, (None,))[0] is reference:
            del _entries[key]

    _entries[key] = ref(direct, remove), group, path
    for i, child in enumerate(_children(direct)):
        _link(child, group, (*path, i))


def link(procedure, source):
    """Record immutable emitted source once per definition, never per call."""
    if sys.platform == "emscripten":
        return
    if control.is_trampoline(procedure):
        procedure = procedure._scheme_raw
    procedure.__globals__["_Z_request"] = request
    _link(procedure.__code__, [source], ())


def _specialize(env, name):
    target = env.get(name)
    if type(target) is BuiltinFunctionType:
        strategy = "primitive"
    elif type(target) is FunctionType:
        if target in _adapters or "_scheme_wait" in target.__dict__:
            return None
        raw = target._scheme_raw if control.is_trampoline(target) else target
        if type(raw) is not FunctionType:
            return None
        if id(raw.__code__) in _entries and raw.__globals__ is env and not raw.__closure__:
            strategy = "scheme"
            target.__dict__.setdefault("_scheme_resume", None)
        elif raw is target and any(raw.__globals__ is vars(m) for m in (base_runtime, booleans, pairs)):
            strategy = "primitive"
        else:
            return None
    else:
        return None
    if env.setdefault("_Z_guard_" + name, target) is target:
        return strategy
    return None


def _entry_code(direct, group, path, env):
    if isinstance(group[0], str):
        from ocotillo.lang.cooperative import lower

        group[0] = lower(group[0], direct.co_filename, lambda name: _specialize(env, name))
    alternate = group[0]
    for index in path:
        alternate = tuple(_children(alternate))[index]
    if direct.co_name != alternate.co_name or direct.co_freevars != alternate.co_freevars:
        raise RuntimeError("inconsistent closure layout")
    # Construct ordinary Python-callable children from either entry, sharing
    # the same captured cells. The generated generator never leaks to Python.
    children = iter(_children(direct))
    constants = list(alternate.co_consts)
    for i, child in enumerate(constants):
        if type(child) is CodeType:
            original = next(children)
            if original.co_name != child.co_name:
                raise RuntimeError("inconsistent nested procedure names")
            constants[i] = original
    if next(children, None) is not None:
        raise RuntimeError("inconsistent nested procedures")
    code = alternate.replace(co_consts=tuple(constants))
    _entries[id(direct)] = _entries[id(direct)][0], code, None
    return code


def register_wait(touch, register, validate):
    if sys.platform != "emscripten":
        touch._scheme_wait = (register, validate)


def wait(retrieve, timeout):
    """A synchronous Python callback has no frame we can suspend."""
    if getattr(control._state, "cooperative", False) and _seconds_until(timeout) != 0:
        outcome = retrieve(0)
        if outcome is False:
            raise RuntimeError("pending await across a synchronous Python callback")
        return outcome
    return retrieve(timeout)


@dataclass(frozen=True, slots=True)
class Call:
    procedure: object
    args: tuple
    kwargs: dict


def request(procedure, /, *args, **kwargs):
    return Call(procedure, args, kwargs)


@dataclass(frozen=True, slots=True)
class Wait:
    future: object
    register: object
    delay: float | None


@dataclass(frozen=True, slots=True)
class Done:
    value: object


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


def _map(procedure, first, *more, collect=True):
    lists = [first, *more]
    results = []
    while all(type(item) is Pair for item in lists):
        value = yield request(procedure, *(item.car for item in lists))
        if collect:
            results.append(value)
        lists = [item.cdr for item in lists]
    return py_to_list(results) if collect else None


def _run_do(step, *args):
    result = yield request(step, *args)
    while type(result) is tuple:
        result = yield request(step, *result)
    return result[0]


def _finish_cons_tail(prefix, last, result):
    if prefix is last:
        return result
    if type(result) is control.TailCall:
        result = yield request(result.procedure, *result.args)
    return control.finish_cons(prefix, last, result)


def _values_list(producer, required, has_rest):
    result = yield request(producer)
    return control.values_list(lambda: result, required, has_rest)


def _call_with_values(producer, consumer):
    result = yield request(producer)
    args = result.items if type(result) is control.Values else (result,)
    return control.TailCall(consumer, *args)


def _touch(touch, register, validate, future, *options):
    if len(options) > 2 or (len(options) == 2 and not callable(options[1])):
        return touch(future, *options)
    delay = _seconds_until(validate(options[0])) if options else None
    result = touch(future, 0, lambda: _PENDING)
    if result is not _PENDING:
        return result
    if delay != 0:
        yield Wait(future, register, delay)
        result = touch(future, 0, lambda: _PENDING)
        if result is not _PENDING:
            return result
    if len(options) == 2:
        return request(options[1])
    return touch(future, 0)


def _parameterize(thunk, *bindings):
    cells = []
    for parameter, value in bindings:
        if not isinstance(parameter, control.Parameter):
            raise TypeError(f"parameterize expected a parameter object, got {parameter!r}")
        if parameter.converter is not None:
            value = yield request(parameter.converter, value)
        cells.append((parameter, CellType(value)))
    outer = getattr(control._state, "bindings", None)
    control._state.bindings = (outer, cells)
    for parameter, cell in cells:
        parameter._stack().append(cell)
    try:
        return (yield request(thunk))
    finally:
        for parameter, _ in reversed(cells):
            parameter._stack().pop()
        control._state.bindings = outer


def _guard(handler, thunk):
    token = object()

    def escape(obj):
        raise control._GuardSignal(token, obj)

    handlers = control.current_handlers()
    control.install_handlers((*handlers, escape))
    try:
        return (yield request(thunk))
    except control._GuardSignal as signal:
        if signal.token is not token:
            raise
        payload = signal.payload
    except Exception as error:
        if getattr(error, control._DELIVERED, False):
            raise
        payload = control._payload(error)
    finally:
        control.install_handlers(handlers)
    result = yield request(handler, payload)
    if result is control.GUARD_NO_MATCH:
        return control.raise_continuable(payload)
    return result


def _with_handler(handler, thunk):
    handlers = control.current_handlers()
    control.install_handlers((*handlers, handler))
    try:
        return (yield request(thunk))
    except Exception as error:
        if getattr(error, control._DELIVERED, False):
            raise
        control.install_handlers(handlers)
        yield request(handler, error)
        control.install_handlers((*handlers, handler))
        control._raise_secondary(error)
    finally:
        control.install_handlers(handlers)


def _wind(before, thunk, after):
    yield request(before)
    try:
        return (yield request(thunk))
    finally:
        yield request(after)


def _escape(procedure):
    target = control.Continuation()
    try:
        return (yield request(procedure, target))
    except control.ContinuationInvoked as signal:
        if signal.continuation is target:
            return signal.value
        raise
    finally:
        target.active = False


_adapters = {
    base_runtime.map_: _map,
    base_runtime.for_each: lambda *args: _map(*args, collect=False),
    control.call_with_values: _call_with_values,
    control.values_list: _values_list,
    control.run_do: _run_do,
    control.finish_cons_tail: _finish_cons_tail,
    control.parameterize_: _parameterize,
    control.guard_: _guard,
    control.with_exception_handler: _with_handler,
    control.dynamic_wind: _wind,
    control.call_cc: _escape,
}


def _dispatch(call):
    p, args, kwargs = call.procedure, call.args, call.kwargs
    if type(p) is FunctionType:
        adapter = _adapters.get(p)
        if adapter is not None:
            return True, adapter(*args, **kwargs)
        wait = p.__dict__.get("_scheme_wait")
        if wait is not None:
            return True, _touch(p, *wait, *args, **kwargs)
        original = p
        if control.is_trampoline(p):
            tag = p.__dict__.get("_scheme_named_let")
            if tag is not None:
                raw, assigned = tag
                args = (control._NamedLetBinding(p, assigned), *args)
                p = raw
            else:
                p = p._scheme_raw
            if type(p) is not FunctionType:
                return False, p(*args, **kwargs)
        entry = _entries.get(id(p.__code__))
        if entry is not None and entry[0]() is p.__code__:
            code = entry[1] if entry[2] is None else _entry_code(
                p.__code__, entry[1], entry[2], p.__globals__
            )
            resume = FunctionType(code, p.__globals__, p.__name__, p.__defaults__, p.__closure__)
            resume.__kwdefaults__ = p.__kwdefaults__
            if "_scheme_resume" in original.__dict__:
                original._scheme_resume = resume
            return True, resume(0, *args, **kwargs)
    return False, p(*args, **kwargs)


class _Environment:
    """Switch parameter cells, guards and stack identity at each host boundary."""

    def __init__(self, *, snapshot=False):
        if snapshot:
            self.cells = tuple((p, CellType(v)) for p, v in control.capture_parameter_bindings())
            self.state = dict(adopted=self.cells, stack=object(), cooperative=True)
        else:
            self.cells = control._environment_parameter_cells(control.dynamic_environment())
            self.state = vars(control._state).copy()

    def switch_to(self, other):
        for p, _ in reversed(self.cells):
            p._stack().pop()
        vars(control._state).clear()
        vars(control._state).update(other.state)
        for p, cell in other.cells:
            p._stack().append(cell)


class Machine:
    """Only the event-loop owner may advance a computation."""

    def __init__(self, procedure, *args):
        self.environment = _Environment(snapshot=True)
        self.frames = [self._entry(request(procedure, *args))]
        self.max_depth = 1
        self.started = False

    @staticmethod
    def _entry(call):
        return (yield call)

    def advance(self):
        if self.started:
            raise RuntimeError("machine already started")
        self.started = True
        return self._advance()

    def _advance(self, *, error=None):
        caller = _Environment()
        caller.switch_to(self.environment)
        control.mark_stack(self.environment.state["stack"])
        try:
            return self._drive(error)
        finally:
            self.environment = _Environment()
            self.environment.switch_to(caller)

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
                elif isinstance(value, Call):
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
                    suspends, result = _dispatch(event)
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
                if isinstance(result, Call):
                    event = result
                    continue
                value = result
                break
        if error is not None:
            raise error
        return Done(value)


class _Outcome:
    """The existing SRFI future protocol, with an asyncio producer."""

    def __init__(self):
        self.owner = threading.get_ident()
        self.lock = threading.Condition()
        self.callbacks = ReadyCallbacks(self.lock)
        self.result = self.start = None

    def wait(self, timeout):
        delay = _seconds_until(timeout)
        if delay != 0 and self.owner == threading.get_ident() and self.start is not None:
            # A synchronous caller can demand an immediate computation before
            # its first loop turn. Run that turn once, without nesting a loop.
            self.start()
        with self.lock:
            if self.result is None and delay != 0:
                if self.owner == threading.get_ident():
                    raise RuntimeError("pending future requires await inside an async body")
                self.lock.wait_for(lambda: self.result is not None, delay)
            return self.result or False

    def publish(self, outcome):
        with self.lock:
            self.result = outcome
            callbacks = self.callbacks.claim()
            self.lock.notify_all()
        for notify in callbacks:
            notify()


async def _run(loop, state):
    while isinstance(state, Parked):
        signal = loop.create_future()

        def complete(signal=signal):
            if not signal.done():
                signal.set_result(None)

        def notify(_future, complete=complete):
            loop.call_soon_threadsafe(complete)

        timer = withdraw = None
        failure = None
        try:
            withdraw = state.wait.register(state.wait.future, notify)
            if state.wait.delay is not None:
                timer = loop.call_later(state.wait.delay, complete)
            await signal
        except BaseException as error:
            failure = error
        finally:
            if timer is not None:
                timer.cancel()
            if withdraw is not None:
                withdraw()
        state = state.resume(error=failure)
    return state.value


_running = set()


def eager(start_worker, make_pending):
    """Keep native workers and browser JSPI unless a desktop loop owns the task."""
    if sys.platform == "emscripten":
        return start_worker

    def start(thunk):
        import asyncio

        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            loop = None
        if loop is None:
            return start_worker(thunk)

        outcome = _Outcome()
        future = make_pending(False, make_mutex(), True, outcome.wait, outcome.callbacks.register)
        machine = Machine(thunk)

        state = None

        def begin():
            nonlocal state
            outcome.start = None
            try:
                state = machine.advance()
            except BaseException as error:
                reason = control._payload(error)
                outcome.publish(lambda: control.raise_(reason))
                return
            if isinstance(state, Done):
                outcome.publish(lambda: state.value)

        async def execute():
            if outcome.start is not None:
                begin()
            if isinstance(state, Parked):
                return await _run(loop, state)

        def finished(task):
            _running.discard(task)
            outcome.start = None
            if outcome.result is not None:
                return
            try:
                result = task.result()
            except BaseException as error:
                reason = control._payload(error)
                outcome.publish(lambda: control.raise_(reason))
            else:
                outcome.publish(lambda: result)

        context = copy_context()
        outcome.start = lambda: context.run(begin)
        task = loop.create_task(execute(), context=context)
        _running.add(task)
        task.add_done_callback(finished)
        return future

    return start

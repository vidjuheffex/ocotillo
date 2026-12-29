"""Control-flow runtime for `(scheme base)`.

Scheme procedures compile to ordinary Python functions, so this module supplies
the pieces Python lacks:

- Proper tail calls. A call in tail position compiles to a `TailCall` value.
  Procedures that can return one run a trampoline until a real value comes
  back, so tail calls never grow the Python stack. The compiler knows which
  procedures those are (see `ocotillo.lang.emit`).
- Escape-only continuations. `call_cc` catches a private exception raised when
  its continuation is invoked. Once `call_cc` returns, the continuation is
  dead and invoking it raises `ContinuationError`.
- R7RS dynamic state: `dynamic-wind`, the exception-handler stack, `guard`,
  error objects, multiple values, and parameter objects. The handlers and
  parameter bindings are each thread's own. A thread that runs on behalf of
  another, as a coroutine's does, puts that one's outside its own with
  `adopt_dynamic_environment`. So does a stack that Pyodide switches to on
  the one thread a browser has. Each stack has its own dynamic state
  and `mark_stack` tells one from another.

Wrappers are closures, not instances of a class with `__call__`: CPython calls
Python functions without consuming C stack, but every `__call__` dispatch does,
which would cap non-tail recursion depth near the C recursion limit.
"""

from __future__ import annotations

import inspect
import sys
import threading
from functools import lru_cache, partial
from types import CellType, FunctionType
from weakref import ref

from ocotillo.runtime.text import string_q

# ---------------------------------------------------------------------------
# Procedures and tail calls
# ---------------------------------------------------------------------------


class TailCall:
    """A pending call returned from tail position of a Scheme procedure."""

    __slots__ = ("procedure", "args")

    def __init__(self, procedure, *args):
        self.procedure = procedure
        self.args = args

    def __repr__(self):
        return f"TailCall({self.procedure!r}, *{self.args!r})"


_DOCSTRING_FLAG = getattr(inspect, "CO_HAS_DOCSTRING", 0)


def _trampoline(raw):
    def scheme_procedure(*args):
        """The procedure's docstring goes here."""
        result = raw(*args)
        while result.__class__ is TailCall:
            target = result.procedure
            if has_tail_entry(target):
                target = target._scheme_raw
            result = target(*result.args)
        return result

    return scheme_procedure


_TRAMPOLINE_CODE = _trampoline(None).__code__


@lru_cache(maxsize=512)
def _trampoline_code(name, qualname, doc):
    """The trampoline's code under a procedure's name and docstring."""
    code = _TRAMPOLINE_CODE
    # A function's docstring is the first constant of its code, which the
    # trampoline's own docstring reserves.
    flags = code.co_flags
    if doc is None:
        flags &= ~_DOCSTRING_FLAG
    return code.replace(
        co_name=name,
        co_qualname=qualname,
        co_consts=(doc, *code.co_consts[1:]),
        co_flags=flags,
    )


def has_tail_entry(target):
    # functools.wraps can copy the wrapper's attributes onto a decorator.
    return type(target) is FunctionType and (
        getattr(target, "_scheme_trampoline_code", None) is target.__code__
    )


def is_trampoline(target):
    """Guarded direct functions also provide a tail entry, without a wrapper."""
    return has_tail_entry(target) and not getattr(target, "_scheme_guarded", False)


def tail_entry(target):
    return target._scheme_raw if has_tail_entry(target) else target


_GLOBALS = globals()


def callback_target(procedure):
    """Select direct invocation or a pending call for a fixed callback."""
    if has_tail_entry(procedure):
        return partial(TailCall, procedure)
    return procedure


def make_procedure(raw, name=None, *, qualname=None, doc=None):
    """Wrap a Scheme body in a trampoline that drives tail calls to completion."""
    name = name or getattr(raw, "__name__", "lambda")
    code = _trampoline_code(
        name,
        qualname or getattr(raw, "__qualname__", name),
        getattr(raw, "__doc__", None) if doc is None else doc,
    )
    wrapper = FunctionType(code, _GLOBALS, name, closure=(CellType(raw),))
    wrapper._scheme_trampoline_code = code
    wrapper._scheme_raw = raw
    return wrapper


# The trampoline's code for each compiled procedure, by the identity of the
# procedure's own code: the closures made at one place in the source share it.
_sites = {}
_SITES_LIMIT = 1 << 14


def trampolined(raw):
    """The procedure for a compiled body that can return a pending tail call.

    The compiler decorates such a `def` with this. A body that makes no tail
    call is used as it is.
    """
    source = raw.__code__
    site = _sites.get(id(source))
    if site is None or site[0] is not source:
        if len(_sites) >= _SITES_LIMIT:
            _sites.clear()
        # The entry keeps `source` alive, so its identity stays its own.
        site = _sites[id(source)] = (
            source,
            _trampoline_code(source.co_name, source.co_qualname, raw.__doc__),
        )
    code = site[1]
    wrapper = FunctionType(code, _GLOBALS, source.co_name, None, (CellType(raw),))
    wrapper._scheme_trampoline_code = code
    wrapper._scheme_raw = raw
    return wrapper


@trampolined
def call_replacement(target, *args):
    return TailCall(target, *args)


def leaf_target(env, name):
    # A replay may see an unbound name or a different calling convention.
    target = env.get(name)
    return target if type(target) is FunctionType and not has_tail_entry(target) else None


def guarded_leaf(procedure):
    """Give a bare forwarder a second entry for calls from a tail driver.

    Both use the same code and fast branch. Only an external caller needs
    to start a driver on a guard miss. A tail caller already has one.
    """
    raw = FunctionType(procedure.__code__, procedure.__globals__, closure=procedure.__closure__)
    raw.__kwdefaults__ = dict(procedure.__kwdefaults__, _Z_miss=TailCall)
    procedure._scheme_raw = raw
    procedure._scheme_trampoline_code = procedure.__code__
    procedure._scheme_guarded = True
    return procedure


def keyword_tail(procedure, /, *args, **keywords):
    """Keep keyword storage off the hot positional TailCall path."""
    if not keywords:
        return TailCall(procedure, *args)
    if has_tail_entry(procedure):
        procedure = procedure._scheme_raw
    return TailCall(partial(procedure, **keywords), *args)


def keyword_trampolined(raw):
    """Accept native keyword calls and hand pending results to the same driver."""
    def procedure(*args, **keywords):
        result = raw(*args, **keywords)
        while result.__class__ is TailCall:
            target = result.procedure
            if has_tail_entry(target):
                target = target._scheme_raw
            result = target(*result.args)
        return result

    procedure.__name__ = raw.__name__
    procedure.__qualname__ = raw.__qualname__
    procedure.__doc__ = raw.__doc__
    procedure._scheme_trampoline_code = procedure.__code__
    procedure._scheme_raw = raw
    return procedure


def _bind_self(raw, procedure):
    # Only the compiler's private identity parameter is keyword-only. The
    # active call or pending TailCall keeps the procedure alive during the loop.
    identity, = raw.__kwdefaults__
    raw.__kwdefaults__[identity] = ref(procedure)
    return procedure


def self_trampolined(raw):
    """Give a self-tail loop its own procedure identity without a reference cycle."""
    return _bind_self(raw, trampolined(raw))


def self_bound(raw):
    """Bind a loop that needs its identity but never returns pending calls."""
    return _bind_self(raw, raw)


def finish_cons(prefix, last, result):
    """Attach a possibly dotted final result to fresh pairs built in order."""
    last.cdr = result
    return prefix.cdr


def finish_cons_tail(prefix, last, result):
    """Leave a tail call to the trampoline when there is no prefix to attach."""
    if prefix is last:
        return result
    # A tail call in a base case supplies the final cdr. A pending call
    # cannot be stored as data or handed back without its prefix.
    while type(result) is TailCall:
        result = result.procedure(*result.args)
    return finish_cons(prefix, last, result)


_INITIAL_TAG = object()


class _NamedLetBinding:
    """An invocation's strong reference to the tag and its shared assignment slot."""

    __slots__ = ("procedure", "assigned")

    def __init__(self, procedure, assigned):
        self.procedure = procedure
        self.assigned = assigned

    def __getitem__(self, index):
        value = self.assigned[index]
        return self.procedure if value is _INITIAL_TAG else value

    def __setitem__(self, index, value):
        self.assigned[index] = value


def named_let_procedure(raw, qualname, doc):
    """Bind the named-let tag on entry, keeping the procedure itself acyclic."""
    assigned = [_INITIAL_TAG]

    def invoke(*args):
        # The active call or pending TailCall owns the procedure at entry.
        # An escaping Scheme closure keeps the binding (and procedure) alive.
        return raw(_NamedLetBinding(procedure_ref(), assigned), *args)

    procedure = make_procedure(invoke, qualname, doc=doc, qualname=qualname)
    procedure_ref = ref(procedure)
    if raw.__globals__.get("_Z_cooperative"):
        # A resumed call must bind the very same tag and assignment slot.
        procedure._scheme_named_let = (raw, assigned)
    return procedure


def run_do(step, *args):
    """Drive a loop whose iterations each need variables of their own.

    The step returns a tuple of the next iteration's arguments, or a one-item
    list containing the exit value (which can itself be a pending tail call).
    """
    result = step(*args)
    while type(result) is tuple:
        result = step(*result)
    return result[0]


def procedure_q(obj):
    return callable(obj)


def _apply_raw(procedure, *args):
    if not args:
        raise TypeError("apply requires a final argument list")
    from ocotillo.runtime.pairs import list_to_py

    *leading, rest = args
    trailing, _ = list_to_py(rest)
    return TailCall(procedure, *leading, *trailing)


apply = make_procedure(_apply_raw, "apply")


# ---------------------------------------------------------------------------
# Multiple values
# ---------------------------------------------------------------------------


class Values:
    """Zero or several values in flight to a `call-with-values` consumer."""

    __slots__ = ("items",)

    def __init__(self, items):
        self.items = tuple(items)

    def __eq__(self, other):
        return isinstance(other, Values) and self.items == other.items

    def __repr__(self):
        return f"Values{self.items!r}"


def values(*items):
    if len(items) == 1:
        return items[0]
    return Values(items)


def _call_with_values_raw(producer, consumer):
    result = producer()
    if result.__class__ is Values:
        return TailCall(consumer, *result.items)
    return TailCall(consumer, result)


call_with_values = make_procedure(_call_with_values_raw, "call-with-values")


def values_list(producer, required, has_rest):
    """The values `producer` returns, checked against `define-values` formals."""

    return values_items(producer(), required, has_rest)


def values_items(result, required, has_rest):
    items = result.items if result.__class__ is Values else (result,)
    if len(items) < required or (not has_rest and len(items) > required):
        expected = f"at least {required}" if has_rest else str(required)
        raise TypeError(f"define-values expected {expected} values, got {len(items)}")
    return items


# ---------------------------------------------------------------------------
# Escape continuations
# ---------------------------------------------------------------------------


class ContinuationError(RuntimeError):
    """Raised when a continuation can't be resumed under escape-only semantics."""


# What tells the stack that is running from the others: its thread, until
# `mark_stack` has been called.
_stack_identity = threading.get_ident


class ContinuationInvoked(BaseException):
    """Unwinds the Python stack to the `call_cc` that owns `continuation`.

    This derives from `BaseException` so ordinary `except Exception` handlers in
    Python libraries don't swallow a Scheme escape.
    """

    def __init__(self, continuation, value):
        super().__init__()
        self.continuation = continuation
        self.value = value


class Continuation:
    """Escape-only continuation captured by `call/cc`."""

    __slots__ = ("active", "thread")

    __name__ = "continuation"

    def __init__(self):
        self.active = True
        # The stack its `call/cc` is on: an escape must unwind to there.
        self.thread = _stack_identity()

    def __call__(self, *items):
        if not self.active:
            raise ContinuationError(
                "re-entrant continuations are not supported: "
                "this continuation's call/cc has already returned"
            )
        if self.thread != _stack_identity() and self.thread not in getattr(
            _state, "callers", ()
        ):
            # A thread running for the one that captured the continuation
            # (see `adopt_dynamic_environment`) can invoke it too.
            raise ContinuationError(
                "a continuation can only be invoked on the thread that captured it"
                if self.thread.__class__ is int
                else "a continuation can only be invoked on the stack that captured it"
            )
        raise ContinuationInvoked(self, values(*items))

    def __repr__(self):
        state = "active" if self.active else "expired"
        return f"<continuation {state}>"


def _call_cc_raw(procedure):
    # A chain of tail receivers has a single logical return point. Keep
    # its escape live through every transfer, including apply and eval.
    # Non-tail calls still get independent escape scopes.
    continuation = Continuation()
    try:
        if has_tail_entry(procedure):
            procedure = procedure._scheme_raw
        result = procedure(continuation)
        while result.__class__ is TailCall:
            target, args = result.procedure, result.args
            if target is call_cc and len(args) == 1:
                target, = args
                args = (continuation,)
            if has_tail_entry(target):
                target = target._scheme_raw
            result = target(*args)
        return result
    except ContinuationInvoked as signal:
        if signal.continuation is continuation:
            return signal.value
        raise
    finally:
        continuation.active = False


call_cc = make_procedure(_call_cc_raw, "call_cc")


def dynamic_wind(before, thunk, after):
    before()
    try:
        return thunk()
    finally:
        after()


# ---------------------------------------------------------------------------
# Exceptions
# ---------------------------------------------------------------------------

if sys.platform == "emscripten":
    from contextvars import ContextVar
    from weakref import WeakKeyDictionary

    # Pyodide 3.14 shares threading.local across suspended Wasm stacks.
    # Each Scheme stack gets a fresh namespace. Weak keys let short-lived
    # parameters disappear while the stack is still running.
    _locals = ContextVar("ocotillo_stack_locals", default=None)

    class StackLocal:
        def __getattr__(self, name):
            local = _locals.get()
            if local is None:
                raise AttributeError(name)
            try:
                return local[self][name]
            except KeyError:
                raise AttributeError(name) from None

        def __setattr__(self, name, value):
            local = _locals.get()
            if local is None:
                local = WeakKeyDictionary()
                _locals.set(local)
            local.setdefault(self, {})[name] = value
else:
    StackLocal = threading.local


_state = StackLocal()

# Set on exceptions that already went through the handler stack, so enclosing
# `with-exception-handler` and `guard` frames don't deliver them a second time.
_DELIVERED = "_scheme_delivered"


class SchemeRaise(Exception):
    """Python carrier for a raised Scheme object that isn't an exception."""

    def __init__(self, payload):
        super().__init__(payload)
        self.payload = payload

    @property
    def reason(self):
        return self.payload


class SchemeError(Exception):
    """Error object created by Scheme `error`."""

    def __init__(self, message, irritants=()):
        super().__init__(message, irritants)
        self.message = message
        self.irritants = irritants

    def __str__(self):
        parts = [str(self.message), *(repr(item) for item in self.irritants)]
        return " ".join(parts)


def _scheme_list(items):
    from ocotillo.runtime.pairs import py_to_list

    return py_to_list(tuple(items))


def current_handlers():
    """Return the current thread's handler stack, innermost last."""

    return getattr(_state, "handlers", ())


def install_handlers(handlers):
    """Replace the current thread's handler stack (used when starting threads)."""

    _state.handlers = tuple(handlers)


def _payload(error):
    return error.payload if isinstance(error, SchemeRaise) else error


def _uncaught(obj):
    error = obj if isinstance(obj, BaseException) else SchemeRaise(obj)
    try:
        setattr(error, _DELIVERED, True)
    except (AttributeError, TypeError):
        pass
    return error


def _call_innermost_handler(obj):
    handlers = current_handlers()
    _state.handlers = handlers[:-1]
    try:
        return handlers[-1](obj)
    finally:
        _state.handlers = handlers


def _raise_secondary(obj):
    # A handler returned from a non-continuable raise. R7RS raises a secondary
    # exception in the handler's dynamic environment, i.e. with the outer
    # handlers installed.
    handlers = current_handlers()
    _state.handlers = handlers[:-1]
    try:
        raise_(
            SchemeError(
                "exception handler returned from non-continuable raise",
                _scheme_list((obj,)),
            )
        )
    finally:
        _state.handlers = handlers


def _raise_outside(obj, continuable):
    """Raise `obj` where the thread's own handler stack has run out."""
    outer = getattr(_state, "outer", None)
    if outer is None:
        raise _uncaught(obj)
    # The thread runs for a caller that waits for it (see
    # `adopt_dynamic_environment`), so the caller's handlers come next.
    _state.handlers, _state.outer = outer
    try:
        return raise_continuable(obj) if continuable else raise_(obj)
    finally:
        _state.handlers, _state.outer = (), outer


def raise_(obj):
    if not current_handlers():
        return _raise_outside(obj, False)
    _call_innermost_handler(obj)
    _raise_secondary(obj)


def raise_continuable(obj):
    if not current_handlers():
        return _raise_outside(obj, True)
    return _call_innermost_handler(obj)


def _default_exception_handler(obj):
    raise _uncaught(obj)


def current_exception_handler():
    handlers, outer = current_handlers(), getattr(_state, "outer", None)
    while not handlers and outer is not None:
        handlers, outer = outer
    return handlers[-1] if handlers else _default_exception_handler


def with_exception_handler(handler, thunk):
    handlers = current_handlers()
    _state.handlers = (*handlers, handler)
    try:
        return thunk()
    except Exception as error:
        if getattr(error, _DELIVERED, False):
            raise
        # A Python-level error (for example a TypeError from a primitive) that
        # never went through `raise`. The stack has already unwound to here, so
        # deliver it as a non-continuable raise.
        _state.handlers = (*handlers, handler)
        _call_innermost_handler(error)
        _raise_secondary(error)
    finally:
        _state.handlers = handlers


class _GuardSignal(BaseException):
    def __init__(self, token, payload):
        super().__init__()
        self.token = token
        self.payload = payload


GUARD_NO_MATCH = object()


def guard_(handler, thunk):
    """Run `thunk`; on a raise, unwind here and call `handler` with the object.

    `handler` returns `GUARD_NO_MATCH` when none of the guard clauses applied, in
    which case the object is re-raised to the outer handlers.
    """

    token = object()

    def guard_handler(obj):
        raise _GuardSignal(token, obj)

    handlers = current_handlers()
    _state.handlers = (*handlers, guard_handler)
    try:
        return thunk()
    except _GuardSignal as signal:
        if signal.token is not token:
            raise
        payload = signal.payload
    except Exception as error:
        if getattr(error, _DELIVERED, False):
            raise
        payload = _payload(error)
    finally:
        _state.handlers = handlers

    result = handler(payload)
    if result is GUARD_NO_MATCH:
        return raise_continuable(payload)
    return result


def error(message, *irritants):
    raise_(SchemeError(message, _scheme_list(irritants)))


def error_object_q(obj):
    return isinstance(obj, Exception)


def error_object_message(obj):
    if isinstance(obj, SchemeError):
        return obj.message
    return str(obj)


def error_object_irritants(obj):
    if isinstance(obj, SchemeError):
        return obj.irritants
    args = getattr(obj, "args", ())
    if args and string_q(args[0]):
        args = args[1:]
    return _scheme_list(args)


def file_error_q(obj):
    return isinstance(obj, OSError)


def read_error_q(obj):
    return isinstance(obj, SyntaxError)


# ---------------------------------------------------------------------------
# Parameters
# ---------------------------------------------------------------------------


_READ_PARAMETER = object()


class Parameter:
    """R7RS and SRFI 39 parameter with a cell per dynamic binding."""

    __name__ = "parameter"

    def __init__(self, value, converter=None):
        self.converter = converter
        self.value = converter(value) if converter is not None else value
        self._local = StackLocal()

    def _stack(self):
        stack = getattr(self._local, "stack", None)
        if stack is None:
            stack = self._local.stack = []
        return stack

    def __call__(self, value=_READ_PARAMETER):
        stack = getattr(self._local, "stack", None)
        if value is _READ_PARAMETER:
            return stack[-1].cell_contents if stack else self.value
        if self.converter is not None:
            value = self.converter(value)
        if stack:
            stack[-1].cell_contents = value
        else:
            self.value = value

    def __repr__(self):
        return f"<parameter {self()!r}>"


def make_parameter(value, converter=None):
    return Parameter(value, converter)


def parameterize_(thunk, *bindings):
    """Run `thunk` with each `(parameter, value)` pair in `bindings` bound."""

    converted = []
    for parameter, value in bindings:
        if not isinstance(parameter, Parameter):
            raise TypeError(
                f"parameterize expected a parameter object, got {parameter!r}"
            )
        if parameter.converter is not None:
            value = parameter.converter(value)
        converted.append((parameter, value))
    return run_with_parameter_bindings(thunk, converted)


def run_with_parameter_bindings(thunk, bindings):
    """Install already-converted bindings for the dynamic extent of thunk."""
    pushed = []
    outer = getattr(_state, "bindings", None)
    # Coroutine stacks borrow the caller's cells. Independent threads
    # install fresh cells from a snapshot of the current values.
    cells = tuple((parameter, CellType(value)) for parameter, value in bindings)
    _state.bindings = (outer, cells)
    try:
        for parameter, cell in cells:
            parameter._stack().append(cell)
            pushed.append(parameter)
        return thunk()
    finally:
        for parameter in reversed(pushed):
            parameter._stack().pop()
        _state.bindings = outer


def binding(parameter, value):
    return (parameter, value)


# ---------------------------------------------------------------------------
# Running for another thread
# ---------------------------------------------------------------------------


if sys.platform == "emscripten":
    def _marked_stack_identity():
        return getattr(_state, "stack", None) or threading.get_ident()
else:
    def _marked_stack_identity():
        # Most desktop calls run outside a marked task. A failed attribute
        # lookup on threading.local is expensive on every capture and escape.
        return _state.__dict__.get("stack") or threading.get_ident()


def running_stack():
    """What stands for the stack that is running: its thread, or its mark."""
    return _stack_identity()


def mark_stack(identity):
    """Tell the stack that is running from the others on its thread.

    This is for a Python that switches between stacks on one thread, as
    Pyodide does, where a thread's identifier doesn't say which of them is
    running. `identity` stands for the stack from here on, in what
    `dynamic_environment` says of it and for a continuation captured on it.
    With None the stack is the thread's own again.

    A new asyncio task inherits its creator's context, so detach before
    installing any of the new stack's own bindings.
    """
    global _stack_identity
    if sys.platform == "emscripten" and identity is not None:
        _locals.set(WeakKeyDictionary())
    _stack_identity = _marked_stack_identity
    _state.stack = identity


class DynamicEnvironment:
    """What `dynamic_environment` saw of a thread, for another to adopt."""

    __slots__ = ("threads", "handlers", "adopted", "bindings")

    def __init__(self, threads=(), handlers=None, adopted=(), bindings=None):
        # The thread, then the threads that wait for it, nearest first.
        self.threads = threads
        # `(handler stack, the same of the thread it runs for)`, or None.
        self.handlers = handlers
        # The `(parameter, cell)` bindings it adopted itself, outermost first.
        self.adopted = adopted
        # Its own bindings, as `parameterize_` keeps them.
        self.bindings = bindings


_NO_ENVIRONMENT = DynamicEnvironment()


def dynamic_environment():
    """The calling thread's handlers, parameter bindings and identity."""
    handlers = current_handlers()
    outer = getattr(_state, "outer", None)
    return DynamicEnvironment(
        (_stack_identity(), *getattr(_state, "callers", ())),
        (handlers, outer) if handlers or outer is not None else None,
        getattr(_state, "adopted", ()),
        getattr(_state, "bindings", None),
    )


def _environment_parameter_cells(environment):
    """Flatten inherited and local binding frames, outermost first."""
    frames = []
    frame = environment.bindings
    while frame is not None:
        frame, bindings = frame
        frames.append(bindings)
    return (
        *environment.adopted,
        *(binding for bindings in reversed(frames) for binding in bindings),
    )


def capture_parameter_bindings():
    """Snapshot the active parameter bindings, without invoking converters.

    Only bindings are inherited by independent workers, not continuation
    identities or the delegation of control used by coroutine generators.
    Values themselves remain ordinary shared Scheme objects.
    """
    return tuple(
        (parameter, cell.cell_contents)
        for parameter, cell in _environment_parameter_cells(dynamic_environment())
    )


def adopt_dynamic_environment(environment=_NO_ENVIRONMENT):
    """Run the calling thread within `environment` from here on.

    This is for a thread that runs on behalf of another which waits for it,
    as the body of a coroutine does for its caller. The handlers and bindings
    the thread installs itself stay innermost. Outside them come those of
    `environment`, in place of any adopted before: an object nothing in the
    thread handles is raised to the environment's handlers, a parameter
    nothing in the thread binds has the environment's value, and a
    continuation captured in the environment's thread can be invoked.

    The environment's thread must not run until the calling thread has handed
    control back to it or adopted another environment.
    """
    _state.callers = environment.threads
    _state.outer = environment.handlers
    source = (environment.adopted, environment.bindings)
    previous = getattr(_state, "adopted_from", None)
    if previous is not None and previous[0] is source[0] and previous[1] is source[1]:
        return
    adopted = _environment_parameter_cells(environment)
    # Each parameter's stack holds the adopted cells beneath the thread's own.
    for parameter, _ in getattr(_state, "adopted", ()):
        del parameter._stack()[0]
    for parameter, cell in reversed(adopted):
        parameter._stack().insert(0, cell)
    _state.adopted = adopted
    _state.adopted_from = source


def case_lambda(arities, *procedures):
    """Dispatch to the first matching clause through the tail-call trampoline."""
    clauses = tuple(zip(arities, procedures, strict=True))

    def dispatch(*args):
        count = len(args)
        for (required, variadic), procedure in clauses:
            if count == required or (variadic and count > required):
                return TailCall(procedure, *args)
        raise TypeError(f"case-lambda: no clause accepts {count} arguments")

    proc = make_procedure(dispatch, "case-lambda")
    proc._scheme_clauses = procedures
    return proc

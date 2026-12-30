"""Dynamic state for one delimited Python CPS entry.

Only the driver owns the active path and host restoration tokens. Saved
continuations retain immutable paths and shared Scheme binding cells.
"""

import sys
from contextlib import contextmanager
from dataclasses import dataclass
from types import CellType

from ocotillo.lang import cps
from ocotillo.runtime import control_runtime as control

EFFECT = object()
FAIL = object()


@dataclass(frozen=True, eq=False, slots=True)
class Wind:
    before: object
    after: object


@dataclass(frozen=True, eq=False, slots=True)
class Bindings:
    cells: tuple


@dataclass(frozen=True, eq=False, slots=True)
class Handler:
    procedure: object


@dataclass(frozen=True, eq=False, slots=True)
class Guard:
    procedure: object
    parent: cps.Extent | None
    target: object


@dataclass(frozen=True, slots=True)
class Leave:
    """Normal completion of a thunk pops exactly its own extent."""
    target: object


_MASK = Handler(object())


if sys.platform == "emscripten":
    def boundary():
        return getattr(control._state, "cps_boundary", None)
else:
    def boundary():
        # Avoid an AttributeError on every jump outside a foreign call.
        return control._state.__dict__.get("cps_boundary")


@dataclass(frozen=True, slots=True)
class Native:
    """A runtime callback can unwind through its owner but cannot restore it."""
    parent: object


def can_unwind(target):
    frame = boundary()
    while isinstance(frame, Native):
        frame = frame.parent
        if frame is target:
            return True
    return False


@dataclass(eq=False, slots=True)
class Initializer:
    """An import may release its Scheme suffix only after publication."""
    module: dict
    parent: object

    def published(self):
        from ocotillo import libraries
        from ocotillo.lang.module import EXPORT_TABLE

        registry = self.module.get(libraries.REGISTRY)
        name = self.module["__name__"]
        instance = (registry.modules if registry else sys.modules).get(name)
        return (instance is not None and vars(instance) is self.module
                and name not in (registry.loading if registry else libraries._loading)
                and EXPORT_TABLE in self.module)


def owner(frame):
    # A continuation owns Scheme return points only. No registry mutation,
    # import lock, macro expansion or Python import frame is ever replayed.
    while isinstance(frame, Initializer) and frame.published():
        frame = frame.parent
    return frame


@contextmanager
def foreign_frame(*, native=False, initializer=None):
    """An opaque host activation cannot be reconstructed by a Scheme jump."""
    outer = boundary()
    handlers = control.current_handlers()
    if initializer is not None:
        control._state.cps_boundary = Initializer(initializer, outer)
    else:
        control._state.cps_boundary = Native(outer) if native else object()
    # Let host errors reach the driver before invoking CPS handlers. A guard
    # here is a control frame, not an ordinary Python exception callback.
    control.install_handlers(())
    try:
        yield
    finally:
        control.install_handlers(handlers)
        control._state.cps_boundary = outer


def jump(path, step):
    return EFFECT, (Machine.transfer, path, step)


def scope(frame, thunk, k):
    return EFFECT, (Machine.enter, frame, thunk, k)


def signal(obj, k=None):
    return EFFECT, (Machine.deliver, obj, k)


def make_parameter(invoke, k, value, converter=None):
    if converter is None:
        return k, (control.Parameter(value),)

    def converted(result):
        parameter = control.Parameter(result)
        parameter.converter = converter
        return k, (parameter,)
    return invoke, (converter, converted, value)


def assign(parameter, value, k):
    stack = parameter._stack()
    if stack:
        stack[-1].cell_contents = value
    else:
        parameter.value = value
    return k, (None,)


def parameterize(invoke, thunk, bindings, k):
    # A converter can capture its return point. Retain only converted values
    # until entry, then allocate fresh cells for this invocation.
    def convert(index, done):
        while index < len(bindings):
            parameter, value = bindings[index]
            if not isinstance(parameter, control.Parameter):
                raise TypeError("parameterize expected a parameter")
            if parameter.converter is not None:
                def converted(result):
                    return convert(index + 1, (*done, (parameter, result)))
                return invoke, (parameter.converter, converted, value)
            done = (*done, (parameter, value))
            index += 1
        cells = tuple((p, CellType(x)) for p, x in done)
        return scope(Bindings(cells), thunk, k)

    return convert(0, ())


class Machine:
    def __init__(self, invoke):
        self.invoke = invoke
        self.path = None
        self.undo = []
        self.outer = control.current_handlers()

    def push(self, extent):
        frame = extent.frame
        previous = None
        if isinstance(frame, Bindings):
            previous = getattr(control._state, "bindings", None)
            control._state.bindings = previous, frame.cells
            for parameter, cell in frame.cells:
                parameter._stack().append(cell)
        elif isinstance(frame, Handler):
            previous = control.current_handlers()
            if frame is _MASK:
                control.install_handlers(previous[:-1])
            else:
                control.install_handlers((*previous, frame.procedure))
        self.path = extent
        self.undo.append(previous)

    def pop(self):
        frame = self.path.frame
        self.path = self.path.parent
        previous = self.undo.pop()
        if isinstance(frame, Bindings):
            for parameter, _ in reversed(frame.cells):
                parameter._stack().pop()
            control._state.bindings = previous
        elif isinstance(frame, Handler):
            control.install_handlers(previous)
        return frame

    def leave(self, target, args):
        frame = self.pop()
        if isinstance(frame, Wind):
            return self.invoke(frame.after, lambda _: (target, args))
        return target, args

    def transfer(self, destination, step):
        if self.path is destination:
            return step
        ancestor, entries = cps.transition(self.path, destination)
        return self.advance(ancestor, entries, len(entries), step)

    def advance(self, ancestor, entries, count, step):
        # Never close over this machine. A hook can save its return point
        # and finish the transfer in a different driver, multiple times.
        while self.path is not ancestor:
            frame = self.pop()
            if isinstance(frame, Wind):
                def exited(_):
                    return EFFECT, (Machine.advance, ancestor, entries, count, step)
                return self.invoke(frame.after, exited)
        while count:
            count -= 1
            extent = entries[count]
            if isinstance(extent.frame, Wind):
                def entered(_):
                    return EFFECT, (Machine.finish_entry, entries, count, step)
                return self.invoke(extent.frame.before, entered)
            self.push(extent)
        return step

    def finish_entry(self, entries, count, step):
        self.push(entries[count])
        if not count:
            return step
        return self.advance(self.path, entries, count, step)

    def enter(self, frame, thunk, k):
        if isinstance(frame, Guard):
            frame = Handler(Guard(frame.procedure, self.path, k))
        extent = cps.Extent.extend(self.path, frame)
        leave = Leave(k)
        if isinstance(frame, Wind):
            step = self.invoke, (thunk, leave)

            def entered(_):
                return EFFECT, (Machine.finish_entry, (extent,), 0, step)
            return self.invoke(frame.before, entered)
        self.push(extent)
        return self.invoke(thunk, leave)

    def deliver(self, obj, k=None):
        handlers = control.current_handlers()
        if len(handlers) <= len(self.outer):
            if handlers:
                result = control.raise_continuable(obj) if k is not None else control.raise_(obj)
                return k, (result,)
            # An SRFI 158 generator borrows its current resumer's handlers.
            # Answer on the suspended stack before it unwinds. A CPS guard
            # must instead transfer control on its owner's driver.
            if k is not None and getattr(control._state, "outer", None) is not None:
                if not isinstance(control.current_exception_handler(), Guard):
                    return k, (control.raise_continuable(obj),)
            return self.transfer(None, (FAIL, (control._uncaught(obj),)))
        handler = handlers[-1]
        original = self.path

        def returned(value):
            if k is None:
                return signal(control.SchemeError(
                    "exception handler returned from non-continuable raise",
                    control._scheme_list((obj,))))
            return Leave(k), (value,)

        if isinstance(handler, Guard):
            def checked(value):
                if value is control.GUARD_NO_MATCH:
                    # R7RS 4.2.7 re-raises *continuably* at the original
                    # site. Only then can the original raise reject a return.
                    return jump(cps.Extent.extend(original, _MASK), signal(obj, returned))
                return handler.target, (value,)
            return self.transfer(handler.parent, (self.invoke, (handler.procedure, checked, obj)))

        self.push(cps.Extent.extend(original, _MASK))
        return self.invoke, (handler, returned, obj)

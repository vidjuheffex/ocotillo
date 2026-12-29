"""Dynamic state for one delimited Python CPS entry.

Only the driver owns the active path and host restoration tokens. Saved
continuations retain immutable paths and shared Scheme binding cells.
"""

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
    parent: tuple
    target: object


_MASK = object()


def jump(path, step):
    return EFFECT, (Machine.transfer, path, step)


def scope(frame, thunk, k):
    return EFFECT, (Machine.enter, frame, thunk, k)


def signal(obj, k=None):
    return EFFECT, (Machine.deliver, obj, k)


def parameterize(thunk, bindings, k):
    cells = []
    for parameter, value in bindings:
        if not isinstance(parameter, control.Parameter):
            raise TypeError("parameterize expected a parameter")
        if parameter.converter is not None:
            value = parameter.converter(value)
        cells.append((parameter, CellType(value)))
    return scope(Bindings(tuple(cells)), thunk, k)


class Machine:
    def __init__(self, invoke):
        self.invoke = invoke
        self.path = ()
        self.undo = []
        self.outer = control.current_handlers()

    def push(self, frame):
        previous = None
        if isinstance(frame, Bindings):
            previous = getattr(control._state, "bindings", None)
            control._state.bindings = previous, frame.cells
            for parameter, cell in frame.cells:
                parameter._stack().append(cell)
        elif isinstance(frame, Handler):
            previous = control.current_handlers()
            if frame.procedure is _MASK:
                control.install_handlers(previous[:-1])
            else:
                control.install_handlers((*previous, frame.procedure))
        self.path += (frame,)
        self.undo.append(previous)

    def pop(self):
        frame = self.path[-1]
        self.path = self.path[:-1]
        previous = self.undo.pop()
        if isinstance(frame, Bindings):
            for parameter, _ in reversed(frame.cells):
                parameter._stack().pop()
            control._state.bindings = previous
        elif isinstance(frame, Handler):
            control.install_handlers(previous)
        return frame

    def transfer(self, destination, step):
        # Hooks execute outside their own extent. Each completion asks the
        # current driver to continue, even when the hook was itself captured.
        common = cps.shared_prefix(self.path, destination)
        while len(self.path) > common:
            frame = self.pop()
            if isinstance(frame, Wind):
                return self.invoke, (frame.after, lambda _: jump(destination, step))
        for frame in destination[common:]:
            if isinstance(frame, Wind):
                def entered(_, frame=frame):
                    return EFFECT, (Machine.finish_entry, frame, destination, step)
                return self.invoke, (frame.before, entered)
            self.push(frame)
        return step

    def finish_entry(self, frame, destination, step):
        self.push(frame)
        return self.transfer(destination, step)

    def enter(self, frame, thunk, k):
        parent = self.path
        if isinstance(frame, Guard):
            frame = Handler(Guard(frame.procedure, parent, k))
        def leave(value):
            return jump(parent, (k, (value,)))
        return self.transfer((*parent, frame), (self.invoke, (thunk, leave)))

    def deliver(self, obj, k=None):
        handlers = control.current_handlers()
        if len(handlers) <= len(self.outer):
            if handlers:
                result = control.raise_continuable(obj) if k is not None else control.raise_(obj)
                return k, (result,)
            return self.transfer((), (FAIL, (control._uncaught(obj),)))
        handler = handlers[-1]
        original = self.path
        if isinstance(handler, Guard):
            def checked(value):
                if value is control.GUARD_NO_MATCH:
                    def restore(result):
                        return jump(original, (k, (result,)))
                    return jump((*original, Handler(_MASK)),
                                signal(obj, restore if k is not None else None))
                return handler.target, (value,)
            return self.transfer(handler.parent, (self.invoke, (handler.procedure, checked, obj)))

        self.push(Handler(_MASK))
        def returned(value):
            if k is None:
                return signal(control.SchemeError(
                    "exception handler returned from non-continuable raise",
                    control._scheme_list((obj,))))
            return jump(original, (k, (value,)))
        return self.invoke, (handler, returned, obj)

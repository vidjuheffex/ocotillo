"""Private comparison of task-local parameter values with per-turn snapshots."""

from contextvars import ContextVar

from ocotillo.runtime import control_runtime as control


class ContextParameter(control.Parameter):
    """One binding per context, with ordinary shared Scheme values."""

    def __init__(self, value, converter=None):
        super().__init__(value, converter)
        self.binding = ContextVar("experimental Scheme parameter", default=self.value)

    def __call__(self, *args):
        if not args:
            return self.binding.get()
        value, = args
        self.binding.set(value if self.converter is None else self.converter(value))


def with_bindings(thunk, bindings):
    tokens = []
    try:
        for parameter, value in bindings:
            tokens.append((parameter.binding, parameter.binding.set(value)))
        return thunk()
    finally:
        for var, token in reversed(tokens):
            var.reset(token)


def parameter_wind(thunk, *bindings):
    """Represent a private parameterize extent as reusable wind callbacks."""
    values = []
    for parameter, value in bindings:
        if not isinstance(parameter, ContextParameter):
            raise TypeError("experimental parameterize requires ContextParameter bindings")
        convert = parameter.converter
        values.append((parameter.binding, value if convert is None else convert(value)))

    # Re-entry reinstalls values saved when exiting this extent. Tokens
    # belong to the context in which the before thunk actually executed.
    active = ContextVar("experimental parameter extent", default=())

    def enter():
        active.set(tuple((var, var.set(value)) for var, value in values))

    def leave():
        tokens = active.get()
        for i in reversed(range(len(tokens))):
            var, token = tokens[i]
            values[i] = var, var.get()
            var.reset(token)
        active.set(())

    return enter, thunk, leave

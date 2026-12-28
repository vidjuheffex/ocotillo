"""Writable pretty printer parameters for SRFI 272."""

from ocotillo.runtime.control_runtime import Parameter


class _StyleParameter(Parameter):
    """Allow SRFI 39 assignment while retaining native parameterize bindings."""

    def __call__(self, *args):
        if not args:
            return super().__call__()
        (value,) = args
        if self.converter is not None:
            value = self.converter(value)
        stack = self._stack()
        if stack:
            stack[-1] = value
        else:
            self.value = value


def style_parameter(value, converter=None):
    """Make a writable parameter without changing R7RS parameter arity."""
    return _StyleParameter(value, converter)

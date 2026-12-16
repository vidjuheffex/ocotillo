"""One-shot notifications sharing the producer's publication lock."""


class ReadyCallbacks:
    """Collect independent registrations until an outcome becomes available."""

    def __init__(self, condition):
        self._condition = condition
        self._pending = {}

    def register(self, notify):
        """Return a withdrawal procedure. Late registration delivers inline."""
        key = object()
        with self._condition:
            if self._pending is not None:
                self._pending[key] = notify
                return lambda: self._withdraw(key)
        notify()
        return lambda: None

    def _withdraw(self, key):
        with self._condition:
            if self._pending is not None:
                self._pending.pop(key, None)

    def claim(self):
        """Detach under the publication lock for delivery after all locks exit."""
        pending, self._pending = self._pending, None
        return pending.values()

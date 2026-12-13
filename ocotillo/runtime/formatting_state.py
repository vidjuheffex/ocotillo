"""Shared state and streaming computations for SRFI 159 and SRFI 166.

A scope shares the existing mutable cells but installs fresh cells for
its bound variables. A fork copies all cells. State variables have
identity, not names, and the legacy adapter resolves symbols to the
canonical built-in variables. No general continuation reentry is
required: lazy truncation uses a dynamically scoped escape, and column
output uses Ocotillo's SRFI 158 coroutine backend.
"""
from dataclasses import dataclass
from pathlib import Path
from threading import RLock

from ocotillo.runtime.control_runtime import TailCall, trampolined
from ocotillo.runtime.pairs import list_to_py
from ocotillo.runtime.ports import (
    EOF, close_output_port, current_output_port, get_output_string,
    open_output_string, output_port_q, read_line, textual_port_q, write_string,
)
from ocotillo.runtime.srfi158_runtime import make_coroutine_generator
from ocotillo.runtime.formatting_text import _tokens
from ocotillo.runtime.symbols import Symbol
from ocotillo.runtime.text import string_q, string_text


@dataclass(frozen=True, slots=True, eq=False)
class StateVariable:
    name: object
    default: object
    immutable: bool = False


def make_state_variable(name, default, immutable=False):
    if not string_q(name) and not isinstance(name, Symbol):
        raise TypeError("state-variable name must be a string or symbol")
    return StateVariable(name, default, immutable is not False)


def _var(key):
    if not isinstance(key, StateVariable):
        raise TypeError("expected a formatting state variable")
    return key


@dataclass(slots=True)
class Cell:
    value: object


class Environment:
    __slots__ = ("coerce", "global_cells", "local_cells")

    def __init__(self, coerce, global_cells=None, local_cells=None):
        self.coerce = coerce
        self.global_cells = {} if global_cells is None else global_cells
        self.local_cells = {} if local_cells is None else local_cells

    def ref(self, var):
        cell = self.local_cells.get(var)
        if cell is None:
            cell = self.global_cells.get(var)
        return _var(var).default if cell is None else cell.value

    def set(self, var, value):
        _var(var)
        if var.immutable:
            raise ValueError("cannot assign an immutable formatting state variable")
        cell = self.local_cells.get(var)
        if cell is None:
            cell = self.global_cells.setdefault(var, Cell(var.default))
        cell.value = value

    def scope(self, bindings):
        locals_ = self.local_cells.copy()
        for key, value in bindings:
            locals_[_var(key)] = Cell(value)
        return Environment(self.coerce, self.global_cells, locals_)

    def fork(self):
        return Environment(self.coerce, {
            k: Cell(v.value) for k, v in
            (self.global_cells | self.local_cells).items()
        })


def _bindings(keys, vals):
    keys, vals = list_to_py(keys)[0], list_to_py(vals)[0]
    if len(keys) != len(vals):
        raise ValueError("mismatched formatting bindings")
    return tuple(zip(map(_var, keys), vals))


@trampolined
def run(fmt, env):
    return TailCall(fmt, env) if callable(fmt) else TailCall(run, env.coerce(fmt), env)


def deferred(keys, body):
    keys = tuple(map(_var, list_to_py(keys)[0]))

    def fmt(env):
        return TailCall(run, body(*(env.ref(key) for key in keys)), env)

    return fmt


def sequence(items):
    items = tuple(list_to_py(items)[0])

    def fmt(env):
        for item in items[:-1]:
            run(item, env)
        if items:
            return TailCall(run, items[-1], env)
        return None

    return fmt


def scoped(keys, vals, producer):
    bindings = _bindings(keys, vals)

    def fmt(env):
        return TailCall(run, producer, env.scope(bindings))

    return fmt


def assigned(keys, vals):
    bindings = _bindings(keys, vals)
    if any(key.immutable for key, _ in bindings):
        raise ValueError("cannot assign an immutable formatting state variable")

    def fmt(env):
        for key, value in bindings:
            env.set(key, value)

    return fmt


def forked(first, second, *more):
    items = first, second, *more

    def fmt(env):
        for item in items[:-1]:
            run(item, env.fork())
        return TailCall(run, items[-1], env)

    return fmt


def show_run(destination, producer, coerce, port_var, output_var, default_output):
    collect = destination is False
    port = (open_output_string() if collect else
            current_output_port() if destination is True else destination)
    if not output_port_q(port) or not textual_port_q(port):
        raise TypeError("show requires a textual output port, #t or #f")
    env = Environment(coerce).scope(((port_var, port), (output_var, default_output)))
    try:
        run(producer, env)
        return get_output_string(port) if collect else None
    finally:
        if collect:
            close_output_port(port)


def capture(producer, consumer, port_var, output_var, default_output):
    def fmt(env):
        port = open_output_string()
        try:
            run(producer, env.fork().scope(((port_var, port), (output_var, default_output))))
            text = get_output_string(port)
        finally:
            close_output_port(port)
        return TailCall(run, consumer(text), env)

    return fmt


class _Escape(BaseException):
    def __init__(self, token, fallback):
        self.token, self.fallback = token, fallback


def abortable(make_producer):
    """Run the escape inside its active dynamic extent, not its builder."""
    def fmt(env):
        token = object()
        active = True

        def abort(fallback):
            if not active:
                raise RuntimeError("expired formatting escape")
            raise _Escape(token, fallback)

        try:
            run(make_producer(abort), env)
        except _Escape as exc:
            if exc.token is not token:
                raise
            return TailCall(run, exc.fallback, env)
        finally:
            active = False

    return fmt


def track_output(env, text, row_var, col_var, width_var):
    text = string_text(text, "formatter output")
    width = env.ref(width_var)
    lines = text.count("\n")
    if lines:
        env.set(row_var, env.ref(row_var) + lines)
        env.set(col_var, width(text.rsplit("\n", 1)[1]))
    else:
        env.set(col_var, env.ref(col_var) + width(text))


def default_output(text, port_var, row_var, col_var, width_var):
    def fmt(env):
        write_string(text, env.ref(port_var))
        track_output(env, text, row_var, col_var, width_var)
    return fmt


def output_generator(producer, consumer, port_var, output_var, row_var, col_var, width_var):
    def fmt(env):
        # Independent state for each lazily evaluated column.
        initial = env.fork()

        def generate(yield_chunk):
            port = open_output_string()

            def output(text):
                def emit(state):
                    track_output(state, text, row_var, col_var, width_var)
                    yield_chunk(text)
                return emit

            try:
                run(producer, initial.scope(((port_var, port), (output_var, output),
                                             (row_var, 0), (col_var, 0))))
            finally:
                close_output_port(port)

        generator = make_coroutine_generator(generate)
        # Keep the generator alive while applying the consumer; when
        # dropped, SRFI 158 unwinds any suspended producer.
        run(consumer(generator), env)

    return fmt


def legacy_resolver(names, variables):
    names = list_to_py(names)[0]
    variables = list_to_py(variables)[0]
    table = dict(zip(names, variables))
    lock = RLock()

    def resolve(symbol):
        if not isinstance(symbol, Symbol):
            raise TypeError("legacy state name must be a symbol")
        with lock:
            if symbol not in table:
                table[symbol] = StateVariable(symbol, False)
            return table[symbol]

    return resolve

def wrapped_output(text, emit, limit, col_var, width_var):
    """Wrap a chunk against live column state, not its chunk boundaries."""
    if type(limit) is not int or limit <= 0:
        raise ValueError("wrapped/char width must be a positive exact integer")

    def fmt(env):
        measure = env.ref(width_var)
        for token, escape in _tokens(string_text(text, "wrapped/char")):
            # With terminal-aware width, an entire SGR sequence is a
            # zero-width token. In plain text mode it has ordinary width.
            pieces = token if escape and measure(token) != 0 else (token,)
            for part in pieces:
                if part == "\n":
                    run(emit(part), env)
                    continue
                columns = measure(part)
                column = env.ref(col_var)
                if columns > 0 and column > 0 and column + columns > limit:
                    run(emit("\n"), env)
                # A single glyph wider than the line is emitted intact,
                # rather than dropping it or looping without progress.
                run(emit(part), env)
    return fmt


def from_file(path, separator):
    filename = Path(string_text(path, "from-file"))

    def fmt(env):
        # The formatter, not its construction, owns the open port.
        # An escape from trimmed/lazy, an exception, or cancellation of
        # a suspended column all unwind this context manager.
        with filename.open("r", encoding="utf-8") as source:
            while True:
                line = read_line(source)
                if line is EOF:
                    break
                run(line, env)
                run(separator, env)
    return fmt

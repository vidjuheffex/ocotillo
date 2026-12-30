"""Incremental Scheme evaluation on the current continuation driver."""

from ocotillo.lang import python_cps_dynamic as dynamic
from ocotillo.lang.cps_modules import _execute
from ocotillo.lang.expand import Expander, source_text
from ocotillo.lang.module import Compiler, InteractionEnvironment, _DECLARATIONS
from ocotillo.lang.read import SourceReader
from ocotillo.runtime import control_runtime
from ocotillo.runtime.load_runtime import load_target


def evaluate(k, datum, environment):
    if not isinstance(environment, InteractionEnvironment):
        raise TypeError("eval expected an environment specifier")
    env = environment.bindings
    compiler = Compiler(env, filename=env.get("__file__"))
    path = compiler.filename or "<eval>"
    expander = Expander(compiler.module, filename=compiler.filename,
                        evaluate=lambda node: compiler._value(node, path))
    items = ((node, path, 1, None) for node in expander.toplevel(datum, tail=True))
    return suffix(compiler, items, k, expander), (None,)


def load_file(k, *args):
    path, env = load_target(*args)
    path = path.resolve(strict=True)
    compiler = Compiler(env, filename=str(path))
    reader = SourceReader(source_text(path), str(path))
    items = compiler._compile(reader, reader, "persistent")
    return suffix(compiler, items, k, discard=True), (None,)


def suffix(compiler, items, k, expander=None, *, discard=False, output=None):
    """One memoized link per reached form. Revisit code, never the reader.

    All continuations reaching this point share the same *next* compiled step.
    The iterator is consulted only on first entry, after prior effects and
    syntax definitions. Earlier links are not retained by their successors.
    """
    step = None

    def advance(value):
        nonlocal step
        if step is None:
            try:
                with dynamic.foreign_frame():
                    item = next(items, None)
                if item is None:
                    step = lambda x: (k, (None if discard else x,))
                else:
                    node = item[0]
                    final = (expander is not None and type(node) not in _DECLARATIONS
                             and getattr(expander, "final_expression", None) is node)
                    target = k if final else suffix(
                        compiler, items, k, expander, discard=discard, output=output)
                    step = _execute(compiler, [item], output, suffix=target,
                                    defer=True, tail=final)
            except Exception as exc:
                # A reader or expansion failure is also part of the suffix.
                def fail(_, error=exc):
                    return dynamic.signal(control_runtime._payload(error))
                step = fail
        return step(value)

    return advance

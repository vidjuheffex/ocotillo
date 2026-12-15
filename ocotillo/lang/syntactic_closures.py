"""SRFI 211 syntactic closures, following MIT/GNU Scheme's SC and RSC conventions."""

from __future__ import annotations

from dataclasses import dataclass

from ocotillo.lang.syntax import (
    Alias, Mark, copy_graph, identifier_q, list_items, plain_identifier_q, root, same_binding,
)
from ocotillo.runtime.pairs import Pair


@dataclass(frozen=True, slots=True, eq=False)
class _Environment:
    # A generated binder already bears the output mark. Resolve a symbol to
    # that name *before* looking in the frame surrounding a deferred capture.
    scope: object
    introduction: Mark | None = None

    def resolve(self, name):
        if not identifier_q(name):
            raise TypeError("expected an identifier")
        if self.introduction is not None and plain_identifier_q(name):
            return Alias(name, self.introduction)
        return name


def _environment(value):
    if not isinstance(value, _Environment):
        raise TypeError("expected a syntactic environment")
    return value


def sc_identifier_eq(left, first, right, second):
    a, b = _environment(left), _environment(right)
    return same_binding(a.resolve(first), a.scope, b.resolve(second), b.scope)


def _lookup(target_env, target, key_env, key):
    from ocotillo.lang.expand import _property_lookup

    a, b = _environment(target_env), _environment(key_env)
    # The property walk starts in the target's scope. Close the key in its
    # own environment so a local binding at the target cannot shadow it.
    return _property_lookup(a.resolve(target), Alias(b.resolve(key), Mark(b.scope)), a.scope)


@dataclass(frozen=True, slots=True, eq=False)
class _Capture:
    procedure: object


def capture_syntactic_environment(procedure):
    if not callable(procedure):
        raise TypeError("capture-syntactic-environment expects a procedure")
    return _Capture(procedure)


def _close(form, context, free=(), *, explicit=False):
    from ocotillo.lang.expand import Transformer

    mark = Mark(context.scope) if explicit else None

    def close(item):
        if isinstance(item, _Capture):
            # Delay the callback until ordinary head expansion reaches this
            # exact position, after any enclosing bindings have been installed.
            callback = SyntacticTransformer(item.procedure, capture=context)
            return Pair(Transformer("capture-syntactic-environment", context.scope, callback), ())
        if plain_identifier_q(item) and item not in free:
            name = context.resolve(item)
            return Alias(name, mark) if explicit else name
        return item

    return copy_graph(form, close)


def make_syntactic_closure(environment, free_names, form):
    context = _environment(environment)
    free = list_items(free_names, "make-syntactic-closure")
    if not all(identifier_q(name) for name in free):
        raise TypeError("free names must be identifiers")
    return _close(form, context, frozenset(free), explicit=True)


@dataclass(frozen=True, slots=True, eq=False)
class SyntacticTransformer:
    procedure: object
    reverse: bool = False
    capture: _Environment | None = None

    def transcribe(self, form, definition, use):
        from ocotillo.lang.expand import _unary_transformer

        if self.capture is not None:
            output = _Environment(use, self.capture.introduction)
            result = self.procedure(output)
        else:
            usage = _Environment(use)
            origin = _Environment(definition, Mark(definition))
            argument, output = (origin, usage) if self.reverse else (usage, origin)
            # Expose written symbols without stripping hygienic aliases that
            # another transformer introduced into the input.
            datum = copy_graph(form, lambda x: root(x) if plain_identifier_q(x) else x)
            result = self.procedure(datum, argument)
        if _unary_transformer(result):
            result = result(_lookup)
        return _close(result, output)


def sc_macro_transformer(procedure):
    from ocotillo.lang.expand import ProceduralTransformer

    if not callable(procedure):
        raise TypeError("sc-macro-transformer expects a procedure")
    return ProceduralTransformer(SyntacticTransformer(procedure))


def rsc_macro_transformer(procedure):
    from ocotillo.lang.expand import ProceduralTransformer

    if not callable(procedure):
        raise TypeError("rsc-macro-transformer expects a procedure")
    return ProceduralTransformer(SyntacticTransformer(procedure, reverse=True))

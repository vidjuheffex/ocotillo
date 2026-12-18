"""Bounded, source-only interpretation of procedural macro IR.

Only compiler syntax machinery and the operations below are available. A
procedure in this interpreter is data, never a callable supplied by a program.
Stop at the first unknown operation, including any write or dynamic access.
"""

from __future__ import annotations

import operator
from dataclasses import dataclass
from fractions import Fraction

from ocotillo import names
from ocotillo.lang import expand, ir
from ocotillo.lang.syntax import (
    MISSING, Alias, ModuleEnv, WrittenIdentifier, identifier_q, identifier_span,
    list_items, module_of, null_q, root, scheme_list,
)
from ocotillo.runtime.pairs import Pair
from ocotillo.runtime.symbols import Symbol
from ocotillo.runtime.text import Character


class Unknown(Exception):
    """No safe, precise result for this use."""


class UnboundProperty(Exception):
    """A known unbound identifier in an SRFI 213 lookup, catchable by guard."""


@dataclass(slots=True, eq=False)
class Closure:
    node: ir.Lambda | ir.NamedLet
    home: ModuleEnv
    scope: dict


@dataclass(frozen=True, slots=True)
class Operation:
    name: str


@dataclass(frozen=True, slots=True)
class Values:
    items: tuple


# Match resolved implementation identities, never the name at the call site.
_OPERATIONS = {
    ("python", module, name): Operation(name)
    for module, operations in {
        "ocotillo.lang.expand": (
            "syntax_to_datum datum_to_syntax syntax_identifier_q generate_temporaries "
            "free_identifier_eq bound_identifier_eq capture_lookup"
        ),
        "ocotillo.runtime.pairs": (
            "car cdr caar cadr cdar cddr caaar caadr cadar caddr cdaar cdadr cddar cdddr "
            "cons scheme_list scheme_length scheme_append reverse list_ref pair_q null_q"
        ),
        "ocotillo.runtime.base_runtime": "assq memq map_ for_each list_q eq_q number_q",
        "ocotillo.runtime.srfi1_runtime": "any_of span filter_list partition",
        "ocotillo.runtime.control_runtime": "apply values call_with_values",
        "ocotillo.runtime.symbols": "symbol_to_string string_to_symbol symbol_q",
        "ocotillo.runtime.string_runtime": "string_append string_q char_q string_eq_q",
        "ocotillo.runtime.booleans": "not_ boolean_q",
        "ocotillo.runtime.arithmetic": "add sub num_eq num_lt num_gt num_ge num_le",
    }.items()
    for name in operations.split()
}
_COMPARISONS = {"num_eq": operator.eq, "num_lt": operator.lt, "num_gt": operator.gt,
                "num_ge": operator.ge, "num_le": operator.le}
_PREDICATES = {"symbol_q": (Symbol,), "string_q": (str,), "char_q": (Character,),
               "number_q": (int, float, complex, Fraction), "boolean_q": (bool,),
               "pair_q": (Pair,), "syntax_identifier_q": (Alias,)}
# PyRefs introduced by the compiler, never looked up in a Python module.
_INTERNAL = {
    ("ocotillo.lang.expand", name) for name in
    ("syntax_match", "syntax_substitute", "syntax_splice")
} | {("operator", "getitem"), ("ocotillo.runtime.control_runtime", "guard_"),
     ("ocotillo.runtime.control_runtime", "call_with_values")}


def require(condition):
    if not condition:
        raise Unknown


def same(first, second):
    """Identity for syntax objects and pairs, value for interned names and integers."""
    if type(first) is type(second) and type(first) in (Symbol, int, str, Character):
        return first == second
    return first is second


def respell(identifier, symbol, span):
    """Preserve the lexical context of datum->syntax and a separate source hint."""
    if type(identifier) is Alias:
        return Alias(respell(identifier.symbol, symbol, span), identifier.mark)
    return WrittenIdentifier(symbol, span)


class Interpreter:
    """Interpret one expansion with a local limit inside the project work budget."""

    def __init__(self, project, env):
        self.project = project
        self.env = env
        self.remaining = 40_000
        self.origins = {}

    def step(self, count=1):
        self.remaining -= count
        if self.remaining < 0:
            raise Unknown
        self.project.step(count)

    def items(self, value):
        items = list_items(value)
        self.step(len(items))
        return items

    def check_datum(self, datum):
        """Keep interpreter internals out of syntax, including under quotation."""
        pending = [datum]
        seen = set()
        while pending:
            self.step()
            item = pending.pop()
            kind = type(item)
            if kind in (Pair, list):
                if id(item) in seen:
                    continue
                seen.add(id(item))
                if kind is Pair:
                    pending.extend((item.car, item.cdr))
                else:
                    self.step(len(item))
                    pending.extend(item)
            elif not (identifier_q(item) or null_q(item) or kind in (
                    str, bool, int, float, complex, Fraction, Character, bytes, bytearray)):
                raise Unknown

    def transcribe(self, macro, form):
        """Reuse the low-level transformer's sealing and hygiene without calling it."""
        node = self.project.static_macros[macro]
        keyword = form.car if type(form) is Pair else form
        work = expand.macro_work.set(self.step)
        use = expand._transformer_use_env.set(self.env)
        color = expand._expansion_color.set(None)
        try:
            proc = self.evaluate(node, module_of(macro.env), {})
            require(type(proc) is Closure)
            self.check_datum(form)
            seal = expand._Seal(keyword, self.env, low_level=True)
            sealed = seal.seal(form)
            result = self.call(proc, [sealed])
            if type(result) is Closure:
                result = self.call(result, [Operation("lookup")])
            require(result is not sealed)
            self.check_datum(result)
            return seal.open(result)
        finally:
            expand._expansion_color.reset(color)
            expand._transformer_use_env.reset(use)
            expand.macro_work.reset(work)

    def global_value(self, node, home):
        key = self.project.global_reference(node, home)
        seen = set()
        while isinstance(key[0], ModuleEnv):
            self.step()
            owner, name = key
            require(key not in seen and name not in owner.assigned
                    and key not in self.project.receiver_types.invalid)
            seen.add(key)
            if key in self.project.aliases:
                key = self.project.aliases[key]
                continue
            value = self.project.static_definitions[key]
            return self.evaluate(value, owner, {})
        return _OPERATIONS[key]

    def evaluate(self, node, home, scope):
        """Evaluate a closed subset of IR. Unrecognized nodes have no fallback."""
        self.step()
        kind = type(node)

        def read(child):
            return self.evaluate(child, home, scope)

        if kind is ir.Const:
            require(node.literal_builder is None and node.value is not MISSING)
            return node.value
        if kind is ir.LocalRef:
            require(not node.variable.assigned)
            value = scope[node.variable]
            require(value is not MISSING)
            return value
        if kind is ir.GlobalRef:
            return self.global_value(node, home)
        if kind is ir.SyntaxTemplate:
            if node.raw:
                return node
            self.check_datum(node.datum)
            return expand.syntax_template(node.datum, node.env)
        if kind is ir.Lambda:
            require(not node.keywords)
            return Closure(node, home, scope)
        if kind is ir.If:
            test = read(node.test)
            require(test is not MISSING and type(test) is not Values)
            return read(node.consequent if test is not False else node.alternate)
        if kind is ir.CaseTest:
            require(scope[node.variable] is not MISSING)
            return any(same(scope[node.variable], item) for item in node.data)
        if kind is ir.Let:
            local = scope.copy()
            local.update((var, read(value)) for var, value in zip(node.variables, node.values))
            return self.evaluate(node.body, home, local)
        if kind is ir.NamedLet:
            local = scope.copy()
            proc = local[node.tag] = Closure(node, home, local)
            return self.call(proc, [read(value) for value in node.values])
        if kind is ir.Scope:
            local = scope.copy()
            for variable, child in node.items:
                result = self.evaluate(child, home, local)
                if variable is not None:
                    local[variable] = result
            return result
        if kind is ir.Seq:
            for child in node.items:
                result = read(child)
            return result
        if kind is ir.Call and not node.keywords:
            fn = node.function
            if type(fn) is ir.PyRef and fn.constant:
                require((fn.module, *fn.attributes) in _INTERNAL)
                proc = Operation(fn.attributes[0])
            else:
                proc = read(fn)
            return self.call(proc, [read(value) for value in node.arguments])
        raise Unknown

    def call(self, proc, args):
        self.step()
        if type(proc) is Closure:
            node = proc.node
            rest = node.rest if type(node) is ir.Lambda else None
            count = len(node.parameters)
            require(len(args) == count or (rest is not None and len(args) >= count))
            local = proc.scope.copy()
            local.update(zip(node.parameters, args))
            if rest is not None:
                local[rest] = scheme_list(args[count:])
            return self.evaluate(node.body, proc.home, local)
        require(type(proc) is Operation)
        require(all(item is not MISSING and type(item) is not Values for item in args))
        return self.operation(proc.name, args)

    def track(self, value, span):
        # Keep the value alive: two occurrences of the same interned symbol
        # must be able to contribute different source locations.
        if span is not None:
            self.origins[id(value)] = (value, span)
        return value

    def span(self, value):
        origin = self.origins.get(id(value))
        return origin[1] if origin else identifier_span(value)

    def syntax_operation(self, name, args):
        first = args[0]
        if name in ("syntax_to_datum", "generate_temporaries", "capture_lookup", "syntax_splice"):
            require(len(args) == 1)
        if name in ("syntax_match", "syntax_substitute"):
            require(type(first) is ir.SyntaxTemplate and first.raw)
            descriptor = first.datum, first.env
            if name == "syntax_match":
                return expand.syntax_match(descriptor, args[1])
            return expand.syntax_substitute(descriptor, *args[1:])
        if name == "getitem":
            require(type(first) is tuple and type(args[1]) is int)
            return first[args[1]]
        if name == "syntax_splice":
            return expand.syntax_splice(first)
        if name == "syntax_to_datum":
            if identifier_q(first):
                return self.track(Symbol(str(root(first))), self.span(first))
            self.check_datum(first)
            return expand.syntax_to_datum(first)
        if name == "datum_to_syntax":
            context, datum = args
            self.check_datum(datum)
            result = expand.datum_to_syntax(context, datum)
            span = self.span(datum) or identifier_span(context)
            if type(datum) is Symbol and span is not None:
                result = respell(context, datum, span)
                self.project.mark_generated(result)
            return result
        if name == "generate_temporaries":
            inputs = self.items(first)
            result = expand.generate_temporaries(first)
            for item, temp in zip(inputs, self.items(result)):
                if identifier_q(item):
                    self.project.temporary_names[temp] = root(item).name
            return result
        if name == "free_identifier_eq":
            return expand.free_identifier_eq(*args)
        if name == "bound_identifier_eq":
            return expand.bound_identifier_eq(*args)
        if name == "capture_lookup":
            require(type(first) is Closure)
            return first
        if name == "lookup":
            identifier, key = args
            require(type(identifier) is Alias and type(key) is Alias)
            try:
                value = expand._property_lookup(identifier, key, self.env)
            except SyntaxError as error:
                raise UnboundProperty from error
            require(value is not MISSING)
            return value
        if name == "guard_":
            try:
                return self.call(args[1], [])
            except UnboundProperty:
                return self.call(first, [MISSING])
        raise Unknown

    def operation(self, name, args):
        if name == "scheme_list":
            return scheme_list(args)
        if name == "values":
            return args[0] if len(args) == 1 else Values(tuple(args))
        if name == "scheme_append":
            if not args:
                return ()
            result = args[-1]
            for arg in reversed(args[:-1]):
                result = scheme_list(self.items(arg), result)
            return result
        if name == "string_append":
            require(all(type(arg) is str for arg in args))
            self.step(sum(map(len, args)))
            # The last source-derived component is usually the field name.
            span = next((self.span(arg) for arg in reversed(args) if self.span(arg)), None)
            return self.track("".join(args), span)
        if name in _COMPARISONS or name in ("add", "sub"):
            require(all(type(arg) is int and arg.bit_length() <= 64 for arg in args))
            if name in _COMPARISONS:
                require(len(args) >= 2)
                return all(_COMPARISONS[name](a, b) for a, b in zip(args, args[1:]))
            if name == "add":
                return sum(args)
            return -args[0] if len(args) == 1 else args[0] - sum(args[1:])
        first = args[0]
        if name in _PREDICATES or name in (
                "symbol_to_string", "string_to_symbol", "not_", "null_q", "list_q",
                "scheme_length", "reverse"):
            require(len(args) == 1)
        if name in _PREDICATES:
            return type(first) in _PREDICATES[name]
        if name == "symbol_to_string":
            require(type(first) is Symbol)
            return self.track(first.name, self.span(first))
        if name == "string_to_symbol":
            require(type(first) is str)
            self.step(len(first))
            return self.track(Symbol(names.munge_symbol(first)), self.span(first))
        if name == "string_eq_q":
            require(len(args) >= 2 and all(type(arg) is str for arg in args))
            return all(arg == first for arg in args[1:])
        if name == "eq_q":
            return same(*args)
        if name == "not_":
            return first is False
        if name == "null_q":
            return null_q(first)
        if name == "list_q":
            items, tail = expand.list_parts(first)
            self.step(len(items))
            return null_q(tail)
        if name.startswith("c") and name.endswith("r") and set(name[1:-1]) <= {"a", "d"}:
            require(len(args) == 1)
            for part in reversed(name[1:-1]):
                require(type(first) is Pair)
                first = first.car if part == "a" else first.cdr
            return first
        if name == "cons":
            return Pair(*args)
        if name == "scheme_length":
            return len(self.items(first))
        if name == "list_ref":
            require(len(args) == 2 and type(args[1]) is int and args[1] >= 0)
            return self.items(first)[args[1]]
        if name == "reverse":
            return scheme_list(self.items(first)[::-1])
        if name in ("memq", "assq"):
            require(len(args) == 2)
            tail = args[1]
            while type(tail) is Pair:
                self.step()
                if name == "memq":
                    if same(first, tail.car):
                        return tail
                else:
                    require(type(tail.car) is Pair)
                    if same(first, tail.car.car):
                        return tail.car
                tail = tail.cdr
            require(null_q(tail))
            return False
        if name == "apply":
            require(len(args) >= 2)
            return self.call(first, args[1:-1] + self.items(args[-1]))
        if name == "call_with_values":
            require(len(args) == 2)
            result = self.call(first, [])
            return self.call(args[1], list(result.items) if type(result) is Values else [result])
        if name in ("map_", "for_each", "any_of"):
            require(len(args) >= 2)
            results = []
            for row in zip(*(self.items(arg) for arg in args[1:])):
                value = self.call(first, list(row))
                if name == "any_of" and value is not False:
                    return value
                results.append(value)
            if name == "map_":
                return scheme_list(results)
            return False if name == "any_of" else MISSING
        if name in ("filter_list", "span", "partition"):
            proc, values = args
            yes, no = [], []
            while type(values) is Pair:
                if self.call(proc, [values.car]) is not False:
                    yes.append(values.car)
                elif name == "span":
                    return Values((scheme_list(yes), values))
                else:
                    no.append(values.car)
                values = values.cdr
            require(null_q(values))
            if name == "filter_list":
                return scheme_list(yes)
            return Values((scheme_list(yes), scheme_list(no)))
        return self.syntax_operation(name, args)


# Invalid input, unsupported operations and local budget exhaustion all leave
# the use opaque. Project-wide analysis limits must propagate to the worker.
FAILURES = (Unknown, UnboundProperty, KeyError, IndexError, TypeError, ValueError,
            SyntaxError, RecursionError)


def property_value(project, node, env):
    """Keep only statically known property data. Unknown is distinct from #f."""
    interpreter = Interpreter(project, env)
    try:
        value = interpreter.evaluate(node, module_of(env), {})
        interpreter.check_datum(value)
        return value
    except FAILURES:
        return MISSING

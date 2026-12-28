"""Guarded higher-order call graphs over expanded Scheme IR, for the CPS experiment."""

import ast
from dataclasses import dataclass, field
from enum import IntFlag
from types import FunctionType

from experiments.compiled_cps import CompiledEmitter, CompiledRuntime
from experiments.context_parameters import parameter_wind
from experiments.loop_regions import KeepBlocks, LoopBuilder, Region, link_calls
from ocotillo.lang import ir
from ocotillo.runtime import arithmetic, base_runtime, booleans, pairs
from ocotillo.runtime import control_runtime as control
from ocotillo.runtime.symbols import Symbol


class Effect(IntFlag):
    DIRECT = 0
    WAIT = 1
    CAPTURE = 2
    UNKNOWN = WAIT | CAPTURE


@dataclass
class Summary:
    effects: Effect = Effect.DIRECT
    calls: set = field(default_factory=set)
    callbacks: set = field(default_factory=set)
    eligible: bool = True
    data_slots: set = field(default_factory=set)
    data: set = field(default_factory=set)
    sites: list = field(default_factory=list)
    factory: bool = False


# Resolved runtime identities, including aliases. An identically named Scheme
# procedure can have arbitrary effects.
_OPERATORS = (arithmetic.add, arithmetic.sub, arithmetic.mul)
_PURE = (
    *_OPERATORS, booleans.not_, pairs.cons, pairs.car, pairs.cdr, pairs.null_q, pairs.pair_q,
    pairs.scheme_list, pairs.scheme_append, pairs.reverse, pairs.scheme_length, pairs.cadr,
    pairs.cddr, base_runtime.eq_q,
)
_ITERATORS = (base_runtime.map_, base_runtime.for_each)
_CALLBACK = object()
_DATA = object()
_LOOP = object()


def scalar(value):
    kind = type(value)
    return kind is int or kind is float or kind is bool


def returns_lambda(node):
    body = node.body
    while type(body) in (ir.Let, ir.Seq):
        body = body.body if type(body) is ir.Let else body.items[-1]
    return type(body) is ir.Lambda


def numeric_data(value):
    """Reject Python operator overloads, improper lists and cycles before entry."""
    if scalar(value):
        return True
    # Brent's cycle check has constant space. Don't dispatch Scheme equality
    # or iterate a user-provided Python sequence during a guard.
    checkpoint = value
    interval, remaining = 1, 1
    while type(value) is pairs.Pair:
        kind = type(value.car)
        if kind is not int and kind is not float and kind is not bool:
            return False
        value = value.cdr
        if value is checkpoint:
            return False
        remaining -= 1
        if not remaining:
            interval *= 2
            remaining = interval
            checkpoint = value
    return type(value) is tuple and not value


def plain_data(value):
    """Validate a whole tree once before entering a private recursive graph.

    Preserve the flat numeric list fast path. Reject sharing, cycles, Python
    subclasses and dotted tails conservatively, without invoking user code.
    """
    if numeric_data(value) or type(value) is Symbol:
        return True
    if type(value) is not pairs.Pair:
        return False
    work = [value]
    seen = set()
    while work:
        item = work.pop()
        while type(item) is pairs.Pair:
            key = id(item)
            if key in seen:
                return False
            seen.add(key)
            head = item.car
            if type(head) is pairs.Pair:
                work.append(head)
            elif not (scalar(head) or type(head) is Symbol or type(head) is tuple and not head):
                return False
            item = item.cdr
        if type(item) is not tuple or item:
            return False
    return True


def analyze(node, runtime, nodes):
    """Collect call-site arguments in terms of this definition's formals.

    A fact is a formal index, a verified callback, a loop tag or ordinary
    data. Verify latent lambda effects eagerly, even if unused. Mutable
    locations never provide proof of the procedure currently stored there.
    """
    s = Summary()
    if node.keywords or node.rest is not None:
        s.eligible = False
    s.factory = returns_lambda(node)

    def reject(effect=Effect.UNKNOWN):
        s.effects |= effect
        s.eligible = False
        return _DATA

    def require(value):
        if type(value) is int:
            s.callbacks.add(value)
        elif value is not _CALLBACK:
            reject()

    def consume(value):
        # A formal used as data could escape, e.g. through cons or a return.
        # A private clone may only flow to verified callback positions.
        if type(value) is int:
            s.data_slots.add(value)
        elif value is _CALLBACK or value is _LOOP:
            reject()

    def visit(expr, env):
        kind = type(expr)
        if kind in (ir.Const, ir.Python):
            # The stock emitter rebuilds quoted Scheme pairs per evaluation.
            # A raw Python pair can still be mutated outside the graph.
            if (kind is ir.Python and type(expr.value) is pairs.Pair) or not plain_data(expr.value):
                s.eligible = False
        elif kind is ir.LocalRef:
            fact = env.get(expr.variable, _DATA)
            if not expr.variable.assigned:
                return fact
            consume(fact)
        elif kind is ir.GlobalRef:
            if expr.module is not None:
                return reject()
            s.calls.add(expr.name)
            if expr.name in nodes:
                # A named procedure passed as a value must itself be safe
                # with ordinary data arguments. Empty facts discharge no
                # requirements for callbacks the procedure may need.
                if returns_lambda(nodes[expr.name]):
                    return reject()
                s.sites.append((expr.name, ()))
                return _CALLBACK
            value = runtime.globals.get(expr.name)
            if any(value is op for op in _OPERATORS):
                return _CALLBACK
            if scalar(value) or type(value) is Symbol or type(value) is pairs.Pair or type(value) is tuple:
                s.data.add(expr.name)
            else:
                return reject()
        elif kind is ir.Primitive:
            for arg in expr.arguments:
                consume(visit(arg, env))
        elif kind is ir.If:
            consume(visit(expr.test, env))
            left = visit(expr.consequent, env)
            right = visit(expr.alternate, env)
            if left is right:
                return left
            consume(left)
            consume(right)
        elif kind is ir.Seq:
            for item in expr.items:
                value = visit(item, env)
            return value
        elif kind is ir.SetLocal:
            consume(visit(expr.value, env))
        elif kind in (ir.NamedLet, ir.Let):
            facts = [visit(arg, env) for arg in expr.values]
            if kind is ir.NamedLet:
                if not expr.loop or expr.tag.assigned:
                    return reject()
                for fact in facts:
                    consume(fact)
                return visit(expr.body, env | {expr.tag: _LOOP})
            for var, fact in zip(expr.variables, facts):
                if var.assigned:
                    consume(fact)
            return visit(expr.body, env | dict(zip(expr.variables, facts)))
        elif kind is ir.Lambda:
            if expr.keywords or expr.rest is not None:
                return reject()
            # Only the outer formals can impose conditions on this entry.
            # Invoking an unknown callback supplied to this lambda is unsafe.
            consume(visit(expr.body, env))
            return _CALLBACK
        elif kind is ir.Call:
            if expr.keywords:
                return reject()
            fn = expr.function
            args = tuple(visit(arg, env) for arg in expr.arguments)
            if type(fn) is ir.GlobalRef and fn.module is None:
                name = fn.name
                s.calls.add(name)
                if name in nodes:
                    s.sites.append((name, args))
                    if returns_lambda(nodes[name]):
                        return _CALLBACK
                else:
                    target = runtime.globals.get(name)
                    if any(target is op for op in _ITERATORS):
                        if len(args) < 2:
                            return reject()
                        require(args[0])
                        for arg in args[1:]:
                            consume(arg)
                    elif target is runtime.touch and target is not None:
                        return reject(Effect.WAIT)
                    elif target is control.call_cc:
                        return reject(Effect.CAPTURE)
                    elif not any(target is op for op in _PURE):
                        return reject()
                    else:
                        for arg in args:
                            consume(arg)
            else:
                target = visit(fn, env)
                if target is not _LOOP:
                    require(target)
                for arg in args:
                    consume(arg)
        else:
            return reject()
        return _DATA

    result = visit(node.body, {var: i for i, var in enumerate(node.parameters)})
    if not s.factory:
        consume(result)
    return s


def solve(nodes, runtime):
    summaries = {key: analyze(node, runtime, nodes) for key, node in nodes.items()}
    # A recursive edge forwarding its callback to itself preserves the
    # requirement. A wrapper can discharge it with a verified lambda, or
    # map it to a different argument slot. Revisit callers until stable.
    def state(s):
        return (s.effects, len(s.calls), len(s.data), len(s.callbacks),
                len(s.data_slots), s.eligible)

    changed = True
    while changed:
        changed = False
        for s in summaries.values():
            old = state(s)
            for name, args in s.sites:
                callee = summaries[name]
                s.effects |= callee.effects
                s.calls.update(callee.calls)
                s.data.update(callee.data)
                if not callee.eligible:
                    s.eligible = False
                for index in tuple(callee.callbacks):
                    arg = args[index] if index < len(args) else _DATA
                    if type(arg) is int:
                        s.callbacks.add(arg)
                    elif arg is not _CALLBACK:
                        s.eligible = False
                for index in tuple(callee.data_slots):
                    arg = args[index] if index < len(args) else _DATA
                    if type(arg) is int:
                        s.data_slots.add(arg)
                    elif arg is not _DATA:
                        s.eligible = False
            if s.data_slots & s.callbacks:
                s.eligible = False
            changed |= old != state(s)
    return summaries


class GraphRuntime(CompiledRuntime):
    def __init__(self, compiler, **options):
        super().__init__(compiler, selective=True, **options)
        self.fast = {}
        self.hits = 0
        self.misses = 0
        self.loop_entries = self.loop_exits = 0
        self.effects = {}

    def adapt_parameters(self, args):
        return parameter_wind(*args)

    def specialize(self, proc, args):
        entry = self.fast.get(proc)
        if entry is None:
            return proc
        direct, guards, callback_slots, data = entry
        if (all(self.globals.get(name) is expected for name, expected in guards)
                and all(plain_data(value) for value in data)
                and all((type(value) is FunctionType and value in self.numeric_leaves
                         if i in callback_slots else plain_data(value))
                        for i, value in enumerate(args))):
            self.hits += 1
            return direct
        self.misses += 1
        return proc

    def link(self, emitter):
        # Only link definitions that still refer to the objects we emitted.
        nodes = {name: node for name, node in emitter.nodes.items()
                 if self.globals.get(name) is emitter.objects.get(name)}
        self.effects = solve(nodes, self)
        namespace = self.globals.copy()
        self.numeric_leaves = set(_OPERATORS)
        for name, s in self.effects.items():
            if s.effects or not s.eligible:
                continue
            proc = self.globals[name]
            if self.routes[name] == "direct":
                if not s.calls and not s.factory:
                    self.numeric_leaves.add(proc)
                continue
            tree = ast.fix_missing_locations(ast.Module([emitter.originals[name]], []))
            exec(compile(tree, "<guarded direct graph>", "exec"), namespace)
            # Factories can only be inlined into verified callers. Escaping
            # closures must retain live bindings and resumable behavior.
            if s.factory:
                continue
            guards = tuple((dep, self.globals[dep]) for dep in sorted(s.calls))
            self.fast[proc] = namespace[name], guards, s.callbacks, tuple(
                self.globals[dep] for dep in s.data
            )
            self.routes[name] = "guarded"

        # Generate local-return entries only for selected procedures. Keep
        # the block table intact for resumption, tail calls and deep recursion.
        helpers = []
        for name in nodes:
            if self.routes[name] == "compiled":
                code = self.globals[name].code
                try:
                    code.blocks[0].native_call = Region(code, None).compile()
                except KeepBlocks:
                    continue
                helpers.append(code)
        # Resolve peers only after both directions of a cycle exist.
        for code in helpers:
            link_calls(self, code)


def restore_tails(expr, nodes):
    # Expansion suppresses the trampoline for a global already bound to a
    # non-trampoline (including a VM Closure). Its cloned peer can recurse.
    if type(expr) is ir.Call and type(expr.function) is ir.GlobalRef:
        # Keep the expander's decisions for runtime primitives. Forcing
        # cons through a trampoline disables tail recursion modulo cons.
        if expr.function.module is None and expr.function.name in nodes:
            expr.tail = True
    elif type(expr) is ir.If:
        restore_tails(expr.consequent, nodes)
        restore_tails(expr.alternate, nodes)
    elif type(expr) in (ir.Let, ir.NamedLet):
        restore_tails(expr.body, nodes)
    elif type(expr) is ir.Seq:
        restore_tails(expr.items[-1], nodes)


class GraphEmitter(CompiledEmitter):
    builder = LoopBuilder

    def __init__(self, runtime, module):
        super().__init__(runtime, module)
        self.nodes, self.originals, self.objects = {}, {}, {}

    def retain(self, node, statement, closure):
        self.originals[node.name] = statement
        self.objects[node.name] = closure

    def statements(self, node):
        if type(node) is ir.Define:
            self.nodes.pop(node.name, None)
            self.objects.pop(node.name, None)
            if type(node.value) is ir.Lambda:
                self.nodes[node.name] = node.value
                restore_tails(node.value.body, self.nodes)
        return super().statements(node)


def compile_graph(compiler, source, *, runtime=None, **options):
    if runtime is None:
        runtime = GraphRuntime(compiler, **options)
    original = compiler._emitter
    emitter = GraphEmitter(runtime, compiler.module)
    compiler._emitter = emitter
    try:
        for unit in compiler.units(source, "<guarded graph>"):
            exec(unit.code, compiler.env)
            for name in emitter.nodes.keys() - emitter.objects.keys():
                emitter.objects[name] = compiler.env.get(name)
        runtime.link(emitter)
    finally:
        compiler._emitter = original
    return runtime

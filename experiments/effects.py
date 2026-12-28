"""Guarded arithmetic call graphs over expanded Scheme IR, for the CPS experiment."""

import ast
from dataclasses import dataclass, field
from enum import IntFlag
from types import FunctionType

from experiments.compiled_cps import CompiledEmitter, CompiledRuntime
from experiments.context_parameters import parameter_wind
from ocotillo.lang import ir
from ocotillo.runtime import control_runtime as control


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


def analyze(node, runtime):
    """Track resolved callees. Only first-order numeric expressions qualify for cloning."""
    summary = Summary()
    params = node.parameters
    if node.keywords or node.rest is not None:
        summary.eligible = False

    def visit(expr, loops=frozenset()):
        kind = type(expr)
        if kind in (ir.Const, ir.Python):
            if type(expr.value) not in (int, float, bool):
                summary.eligible = False
        elif kind is ir.LocalRef:
            pass
        elif kind is ir.Primitive:
            for arg in expr.arguments:
                visit(arg, loops)
        elif kind is ir.If:
            for part in (expr.test, expr.consequent, expr.alternate):
                visit(part, loops)
        elif kind is ir.Seq:
            for part in expr.items:
                visit(part, loops)
        elif kind in (ir.NamedLet, ir.Let):
            for arg in expr.values:
                visit(arg, loops)
            if kind is ir.NamedLet and not expr.tag.assigned and expr.loop:
                loops = loops | {expr.tag}
            visit(expr.body, loops)
        elif kind is ir.Call:
            for arg in expr.arguments:
                visit(arg, loops)
            fn = expr.function
            if expr.keywords:
                summary.eligible = False
            if type(fn) is ir.GlobalRef and fn.module is None:
                summary.calls.add(fn.name)
            elif type(fn) is ir.LocalRef and fn.variable in loops:
                pass
            elif (type(fn) is ir.LocalRef and fn.variable in params
                  and not fn.variable.assigned):
                summary.callbacks.add(params.index(fn.variable))
            else:
                summary.effects |= Effect.UNKNOWN
        else:
            # Nested closures, writes, imported references and general Python
            # operations require a more precise escape/effect analysis.
            summary.eligible = False
            summary.effects |= Effect.UNKNOWN

    visit(node.body)
    return summary


def solve(nodes, runtime):
    summaries = {key: analyze(node, runtime) for key, node in nodes.items()}
    for s in summaries.values():
        for name in s.calls - summaries.keys():
            proc = runtime.globals.get(name)
            if proc is runtime.touch and proc is not None:
                s.effects |= Effect.WAIT
            elif proc is control.call_cc:
                s.effects |= Effect.CAPTURE
            else:
                s.effects |= Effect.UNKNOWN
    # Monotone fixed point includes recursive cycles, forward definitions and
    # transitive guard dependencies. Callback conditions are local to an entry.
    changed = True
    while changed:
        changed = False
        for s in summaries.values():
            old = s.effects, len(s.calls), s.eligible
            for name in s.calls & summaries.keys():
                callee = summaries[name]
                s.effects |= callee.effects
                s.calls.update(callee.calls)
                if callee.callbacks or not callee.eligible:
                    s.eligible = False
            changed |= old != (s.effects, len(s.calls), s.eligible)
    return summaries


class GraphRuntime(CompiledRuntime):
    def __init__(self, compiler, **options):
        super().__init__(compiler, selective=True, **options)
        self.fast = {}
        self.hits = 0
        self.misses = 0
        self.effects = {}

    def adapt_parameters(self, args):
        return parameter_wind(*args)

    def specialize(self, proc, args):
        entry = self.fast.get(proc)
        if entry is None:
            return proc
        direct, guards, callback_slots = entry
        if (all(self.globals.get(name) is expected for name, expected in guards)
                and all((value in self.numeric_leaves if i in callback_slots
                         and type(value) is FunctionType else
                         i not in callback_slots and type(value) in (int, float, bool))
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
        self.numeric_leaves = set()
        for name, s in self.effects.items():
            if s.effects or not s.eligible:
                continue
            proc = self.globals[name]
            if self.routes[name] == "direct":
                self.numeric_leaves.add(proc)
                continue
            tree = ast.fix_missing_locations(ast.Module([emitter.originals[name]], []))
            exec(compile(tree, "<guarded direct graph>", "exec"), namespace)
            guards = tuple((dep, self.globals[dep]) for dep in sorted(s.calls))
            self.fast[proc] = namespace[name], guards, s.callbacks
            self.routes[name] = "guarded"


def restore_tails(expr):
    # Expansion suppresses the trampoline for a global already bound to a
    # non-trampoline (including a VM Closure). Its cloned peer can recurse.
    if type(expr) is ir.Call and type(expr.function) is ir.GlobalRef:
        expr.tail = True
    elif type(expr) is ir.If:
        restore_tails(expr.consequent)
        restore_tails(expr.alternate)
    elif type(expr) in (ir.Let, ir.NamedLet):
        restore_tails(expr.body)
    elif type(expr) is ir.Seq:
        restore_tails(expr.items[-1])


class GraphEmitter(CompiledEmitter):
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
                restore_tails(node.value.body)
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

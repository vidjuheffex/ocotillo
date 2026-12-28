"""Compile persistent continuation blocks to Python, without a per-op VM.

This is an opt-in experiment: only calls that could cross a control boundary
materialize Scheme frames. Normal code still uses the installed emitter.
"""

from __future__ import annotations

import asyncio
import importlib
from contextvars import copy_context
from dataclasses import replace

from experiments import persistent_cps as vm
from experiments.selective_cps import TaskOutcome, make_mutex
from ocotillo import libraries, names
from ocotillo.lang import ir
from ocotillo.lang.emit import Emitter
from ocotillo.runtime import base_runtime, control_runtime as control


class Block:
    """A straight-line region; operands are Python locals until its exit."""

    def __init__(self, instructions, constants, start):
        self.instructions = instructions
        self.constants = constants
        self.start = start
        self.lines = [f"def block_{start}(runtime, stack, env):"]
        self.operands = []
        self.counter = 0

    def emit(self, line, indent=1):
        self.lines.append("    " * indent + line)

    def constant(self, value):
        i = len(self.constants)
        self.constants.append(value)
        return f"C[{i}]"

    def temp(self, expr):
        name = f"v{self.counter}"
        self.counter += 1
        self.emit(f"{name} = {expr}")
        return name

    def push(self, expr):
        self.operands.append(self.temp(expr))

    def pop(self):
        return self.operands.pop() if self.operands else self.temp("stack.pop()")

    def take(self, n):
        return [self.pop() for _ in range(n)][::-1]

    def flush(self, extra=(), indent=1):
        values = [*self.operands, *extra]
        if values:
            self.emit(f"stack.extend(({', '.join(values)},))", indent)

    def end(self, pc):
        self.flush()
        self.emit(f"return {pc}, env")

    def build(self, end):
        for pc in range(self.start, end):
            op, arg = self.instructions[pc]
            if op == "const":
                self.push(self.constant(arg))
            elif op == "local":
                self.push(f"env[{self.constant(arg)}].value")
                self.emit(f"if {self.operands[-1]} is UNSET:")
                self.emit("raise RuntimeError('uninitialized lexical location')", 2)
            elif op == "global":
                module, name = arg
                scope = "runtime.globals" if module is None else (
                    f"module_globals(runtime.globals, {self.constant(module)})"
                )
                self.push(f"{scope}[{self.constant(name)}]")
            elif op == "py":
                self.push(f"python_ref({self.constant(arg)})")
            elif op == "closure":
                self.push(f"Closure({self.constant(arg)}, env, runtime)")
            elif op == "pop":
                self.pop()
            elif op == "bind":
                values = self.take(len(arg))
                bindings = ", ".join(f"{self.constant(var)}: Cell({value})"
                                     for var, value in zip(arg, values))
                self.emit(f"env = env | {{{bindings}}}")
            elif op == "allocate":
                bindings = ", ".join(f"{self.constant(var)}: Cell()" for var in arg)
                self.emit(f"env = env | {{{bindings}}}")
            elif op == "set":
                value = self.pop()
                self.emit(f"env[{self.constant(arg)}].value = {value}")
                self.push("None")
            elif op == "set_global":
                value = self.pop()
                self.emit(f"runtime.globals[{self.constant(arg)}] = {value}")
                self.push("None")
            elif op == "primitive":
                operator, n = arg
                args = self.take(n)
                if n == 2 and operator in vm.OPS:
                    expr = f"{args[0]} {operator} {args[1]}"
                    if operator in ir.Primitive.COMPARISONS:
                        expr = f"bool({expr})"
                    self.push(expr)
                else:
                    self.push(f"primitive({self.constant(operator)}, [{', '.join(args)}])")
            elif op == "false":
                value = self.pop()
                self.end(f"{arg} if {value} is False else {pc + 1}")
                return
            elif op == "jump":
                self.end(arg)
                return
            elif op == "call":
                args = self.take(arg)
                proc = self.pop()
                # An opaque ordinary Python call cannot capture selected Scheme
                # frames (reentry is rejected). It needs no saved continuation.
                self.emit(f"if runtime.direct_callable({proc}):")
                value = f"v{self.counter}"
                self.emit(f"{value} = {proc}({', '.join(args)})", 2)
                self.flush([value], indent=2)
                self.emit(f"return {pc + 1}, env", 2)
                self.flush([proc, *args])
                self.emit(f"return {~pc}, env")
                return
            else:
                # A tail transfer, return, named let or future control opcode
                # is dispatched by the shared continuation engine.
                self.end(~pc)
                return
        self.end(end)


def python_ref(arg):
    module, attributes = arg
    value = importlib.import_module(module)
    for attr in attributes:
        value = getattr(value, attr)
    return value


_BLOCK_OPS = frozenset({"const", "local", "global", "py", "closure", "pop", "bind",
                        "allocate", "set", "set_global", "primitive"})


def compile_blocks(code):
    """Translate verified builder opcodes to native Python regions once."""
    instructions = code.instructions
    leaders = {0}
    for i, (op, arg) in enumerate(instructions):
        if op in ("false", "jump"):
            leaders.add(arg)
        if op not in _BLOCK_OPS and i + 1 < len(instructions):
            leaders.add(i + 1)
    leaders = sorted(leaders)
    constants = []
    blocks = [None] * len(instructions)
    sources = []
    for start, end in zip(leaders, [*leaders[1:], len(instructions)]):
        block = Block(instructions, constants, start)
        block.build(end)
        sources.append("\n".join(block.lines))
    namespace = {"C": tuple(constants), "UNSET": vm._UNSET, "Cell": vm.Cell,
                 "Closure": vm.Closure, "primitive": vm.primitive,
                 "module_globals": libraries.module_globals, "python_ref": python_ref}
    # Only compiler-owned tokens are interpolated into the generated source;
    # Scheme data and identifiers are passed separately as constant objects.
    exec(compile("\n\n".join(sources), "<compiled Scheme blocks>", "exec"), namespace)
    for start in leaders:
        blocks[start] = namespace[f"block_{start}"]
    leaf = all(op in _BLOCK_OPS or op in ("false", "jump", "return")
               for op, _ in instructions)
    return replace(code, blocks=tuple(blocks), leaf=leaf)


class CompiledBuilder(vm.Builder):
    @classmethod
    def procedure(cls, node):
        return compile_blocks(super().procedure(node))


class CompiledRuntime(vm.Runtime):
    def __init__(self, compiler, *, selective, cooperative_spawn=False):
        super().__init__(compiler)
        self.selective = selective
        self.routes = {}
        self.eager = None
        self.running = set()
        if cooperative_spawn:
            compiler.run("(import (prefix (only (ocotillo future core) make-pending-future) cps:))")
            self.make_pending = compiler.env[names.munge("cps:make-pending-future")]
            self.eager = compiler.env[names.munge("make-eager-future")]

    def run_leaf(self, proc, *args):
        code, env = proc.code, proc.bind(args)
        stack, pc = [], 0
        while pc >= 0:
            pc, env = code.blocks[pc](self, stack, env)
        if code.instructions[~pc][0] != "return":
            raise AssertionError("leaf tried to transfer control")
        return stack.pop()

    def direct_iterate(self, fn):
        return self.direct_callable(fn)

    def direct_callable(self, proc):
        if isinstance(proc, vm.Closure):
            return proc.runtime is self and proc.code.leaf
        return (not isinstance(proc, vm.Continuation)
                and proc is not self.touch
                and proc is not self.eager
                and proc is not control.call_cc
                and proc is not control.apply
                and proc is not control.call_with_values
                and proc is not control.guard_
                and proc is not control.with_exception_handler
                and proc is not control.parameterize_
                and proc is not control.dynamic_wind
                and proc is not base_runtime.map_
                and proc is not base_runtime.for_each)


    def foreign_call(self, proc, args):
        if self.eager is None or proc is not self.eager:
            return super().foreign_call(proc, args)
        thunk, = args
        if not callable(thunk):
            raise TypeError("expected a future thunk")
        loop = asyncio.get_running_loop()
        outcome = TaskOutcome()
        future = self.make_pending(False, make_mutex(), True, outcome.wait,
                                   outcome.callbacks.register)
        bindings = control.capture_parameter_bindings()

        async def execute():
            try:
                result = await run_task(self, thunk, bindings=bindings)
            except BaseException as failure:
                reason = failure.payload if isinstance(failure, control.SchemeRaise) else failure
                outcome.publish(lambda: control.raise_(reason))
            else:
                outcome.publish(lambda: result)

        # A child task must not inherit the parent's active-machine marker.
        context = copy_context()
        context.run(vm._ACTIVE.set, None)
        task = loop.create_task(execute(), context=context)
        self.running.add(task)

        def finished(task):
            self.running.discard(task)
            if task.cancelled() and outcome.outcome is None:
                outcome.publish(lambda: control.raise_(asyncio.CancelledError()))

        task.add_done_callback(finished)
        return future


async def run_task(runtime, proc, *args, bindings=None):
    """Run on the owner event loop; install task parameter bindings per turn."""
    if bindings is None:
        bindings = control.capture_parameter_bindings()

    def step(thunk):
        nonlocal bindings

        def bound():
            nonlocal bindings
            try:
                return thunk()
            finally:
                bindings = control.capture_parameter_bindings()

        return control.run_with_parameter_bindings(bound, bindings)

    state = step(lambda: runtime.enter(proc, *args))
    while isinstance(state, vm.Suspended):
        try:
            await vm.wait_ready(runtime.register, state.future)
        except BaseException as error:
            state = step(lambda state=state, error=error: state.abort(error))
        else:
            state = step(state.resume)
    return state.value


def direct_safe(node, known=frozenset()):
    """Conservative, lexical-only effect proof over expanded binding identities.

    Never assume a global procedure is stable: even an imported primitive can
    be replaced. Unknown higher-order calls and all foreign calls stay selected.
    """
    kind = type(node)
    if kind in (ir.Const, ir.Python, ir.LocalRef, ir.GlobalRef):
        return True
    if kind is ir.Primitive:
        return all(direct_safe(arg, known) for arg in node.arguments)
    if kind is ir.Lambda:
        return direct_safe(node.body, known)
    if kind is ir.If:
        return all(direct_safe(part, known) for part in
                   (node.test, node.consequent, node.alternate))
    if kind is ir.Seq:
        return all(direct_safe(part, known) for part in node.items)
    if kind is ir.SetLocal:
        return direct_safe(node.value, known)
    if kind is ir.Let:
        if not all(direct_safe(value, known) for value in node.values):
            return False
        local = {var for var, val in zip(node.variables, node.values)
                 if type(val) is ir.Lambda and not var.assigned}
        return direct_safe(node.body, known | local)
    if kind is ir.NamedLet:
        if node.tag.assigned or not all(direct_safe(v, known) for v in node.values):
            return False
        return direct_safe(node.body, known | {node.tag})
    if kind is ir.Scope:
        return all(direct_safe(item, known) for _, item in node.items)
    if kind is ir.Call:
        fn = node.function
        target_safe = ((type(fn) is ir.LocalRef and fn.variable in known)
                       or (type(fn) is ir.Lambda and direct_safe(fn, known)))
        return (target_safe and not node.keywords
                and all(direct_safe(arg, known) for arg in node.arguments))
    return False


class CompiledEmitter(vm.PersistentEmitter):
    builder = CompiledBuilder

    def statements(self, node):
        if type(node) is ir.Define and type(node.value) is ir.Lambda:
            if self.runtime.selective and direct_safe(node.value):
                self.runtime.routes[node.name] = "direct"
                return Emitter.statements(self, node)
            self.runtime.routes[node.name] = "compiled"
        return super().statements(node)


def compile_compiled(compiler, source, *, selective=True, cooperative_spawn=False, runtime=None):
    if runtime is None:
        runtime = CompiledRuntime(compiler, selective=selective, cooperative_spawn=cooperative_spawn)
    original = compiler._emitter
    compiler._emitter = CompiledEmitter(runtime, compiler.module)
    try:
        compiler.run(source, "<compiled persistent frames>")
    finally:
        compiler._emitter = original
    return runtime

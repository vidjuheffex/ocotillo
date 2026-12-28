"""Generate a native loop with exits to the existing persistent call sites."""

from dataclasses import replace

from experiments import persistent_cps as vm
from experiments.compiled_cps import CompiledBuilder
from ocotillo.lang import ir


class KeepBlocks(Exception):
    """The existing block compiler handles this case."""


def run_inner(runtime, spec, env, args, level):
    tag, code, _, _ = spec
    cell = vm.Cell()
    proc = cell.value = vm.Closure(code, env | {tag: cell}, runtime)
    stack = []
    pc, inner = code.blocks[0](runtime, stack, proc.bind(args), level)
    if pc is not None and code.instructions[~pc][0] == "return":
        return stack[0], None
    return None, (code, pc, stack, inner)


def helper_target(runtime, procedure, arity):
    if (type(procedure) is vm.Closure and procedure.runtime is runtime
            and procedure.code.blocks and len(procedure.code.parameters) == arity):
        return getattr(procedure.code.blocks[0], "native_call", None)
    return None


def link_calls(runtime, code):
    """Patch compiler-owned globals after linking, including self and mutual edges."""
    scope = code.blocks[0].native_call.__globals__
    for pc, name in code.global_calls:
        proc = runtime.globals.get(name)
        entry = helper_target(runtime, proc, code.instructions[pc][1])
        if entry is not None:
            scope[f"expected{pc}"] = proc
            scope[f"target{pc}"] = entry
        elif runtime.direct_callable(proc):
            scope[f"expected{pc}"] = proc
            scope[f"target{pc}"] = None


class Region:
    """Lower structured forward branches and the named let's tail back edge.

    Stack positions become Python locals. Each exit knows the original opcode,
    operand depth and currently live lexical locations. No prefix is retried.
    """

    def __init__(self, code, tag):
        self.code = code
        self.tag = tag
        self.sites = dict(code.global_calls) if tag is None else {}
        self.constants = []
        self.header = ["def region(runtime, stack, env, level):", "    g = runtime.globals"]
        self.lines = []
        self.indent = 2
        self.serial = 0

    def const(self, obj):
        self.constants.append(obj)
        return f"C[{len(self.constants)-1}]"

    def emit(self, text):
        self.lines.append("    " * self.indent + text)

    def bind(self, var, locals_):
        if var.assigned:
            raise KeepBlocks
        self.serial += 1
        name = f"x{self.serial}"
        locals_[var] = name
        return name

    def snapshot(self, locals_):
        # Only immutable locals are promoted. Outer lexical cells stay shared.
        cells = ", ".join(f"{self.const(k)}: Cell({v})" for k, v in locals_.items())
        return f"env | {{{cells}}}"

    def transfer(self, pc, depth, env):
        values = ", ".join(f"s{i}" for i in range(depth))
        if self.tag is None:
            self.emit(f"return None, ({pc}, [{values}], {env})")
        else:
            self.emit("runtime.loop_exits += 1")
            self.emit(f"stack.extend([{values}])")
            self.emit(f"return {pc}, {env}")

    def exit(self, pc, depth, locals_):
        self.transfer(~pc, depth, self.snapshot(locals_))

    def compile(self):
        locals_ = {}
        if self.tag is None:
            # A fixed-arity helper can use its Python arguments until a
            # control transfer needs actual Scheme cells and operand lists.
            if self.code.rest is not None or any(op == "named" for op, _ in self.code.instructions):
                raise KeepBlocks
            params = ["runtime", "env", "budget", "level"]
            params.extend(self.bind(var, locals_) for var in self.code.parameters)
            self.header[0] = f"def region({', '.join(params)}):"
            self.header.append("    if level > runtime.max_depth: runtime.max_depth = level")
            self.indent = 1
        else:
            if self.tag.assigned:
                raise KeepBlocks
            self.header.append(f"    recur = env[{self.const(self.tag)}].value")
            for var in self.code.parameters:
                name = self.bind(var, locals_)
                self.header.append(f"    {name} = env[{self.const(var)}].value")
            # Force deep non-tail chains back through the iterative dispatcher.
            self.header.append(f"    budget = {vm.NATIVE_DEPTH}")
            self.header.append("    runtime.loop_entries += 1")
        if self.lower(0, len(self.code.instructions), 0, locals_) is not None:
            raise KeepBlocks
        if self.tag is not None:
            self.header.append("    while True:")
        # Scheme identifiers and values are never interpolated into source.
        source = "\n".join([*self.header, *self.lines])
        scope = dict(C=tuple(self.constants), Cell=vm.Cell, Closure=vm.Closure,
                     UNSET=vm._UNSET, primitive=vm.primitive, run_inner=run_inner,
                     NestedExit=vm.NestedExit, helper_target=helper_target)
        for pc in self.sites:
            scope[f"expected{pc}"] = object()
        exec(compile(source, "<Scheme region>", "exec"), scope)
        if self.tag is None:
            return scope["region"]
        scope["region"].native_loop = True
        return replace(self.code, blocks=(scope["region"], *self.code.blocks[1:]))

    def call(self, pc, depth, arity, locals_):
        base = depth - arity - 1
        proc = f"s{base}"
        args = ", ".join(f"s{i}" for i in range(base + 1, depth))
        # In a loop, reclassify the evaluated operator only on rebinding.
        # Helpers use the prelinked global target when its identity still matches.
        if self.tag is not None:
            self.header.append(f"    cached{pc} = UNSET")
            self.emit(f"if {proc} is not cached{pc}:")
            self.indent += 1
            self.emit(f"cached{pc} = {proc}")
        elif pc in self.sites:
            # The operator was read before the arguments. Never reload it
            # after argument effects, or retry the prefix on a guard miss.
            self.emit(f"if budget and {proc} is expected{pc}:")
            self.emit(f"    invoke{pc} = target{pc}")
            self.emit("else:")
            self.indent += 1
        self.emit(f"invoke{pc} = helper_target(runtime, {proc}, {arity}) if budget else None")
        self.emit(f"if invoke{pc} is None and not runtime.direct_callable({proc}):")
        self.indent += 1
        self.exit(pc, depth, locals_)
        self.indent -= 1
        if self.tag is not None or pc in self.sites:
            self.indent -= 1
        self.emit(f"if invoke{pc} is None:")
        self.emit(f"    {proc} = {proc}({args})")
        self.emit("else:")
        self.emit(f"    value, pending = invoke{pc}(runtime, {proc}.env, budget - 1, level + 1, {args})")
        self.emit("    if pending is not None:")
        self.indent += 2
        outer = self.snapshot(locals_)
        self.transfer("None", base, f"NestedExit({pc+1}, {outer}, {proc}.code, *pending)")
        self.indent -= 2
        self.emit(f"    {proc} = value")
        return base + 1

    def lower(self, start, end, depth, locals_):
        instructions = self.code.instructions
        pc = start
        while pc < end:
            op, arg = instructions[pc]
            if op == "false":
                # Builder emits test, false, then, jump, else. Both arms
                # write the same stack slot when control rejoins.
                jump, join = instructions[arg - 1]
                if jump != "jump" or not pc < arg <= join <= end:
                    raise KeepBlocks
                self.emit(f"if s{depth-1} is not False:")
                self.indent += 1
                yes = self.lower(pc + 1, arg - 1, depth - 1, locals_.copy())
                self.indent -= 1
                self.emit("else:")
                self.indent += 1
                no = self.lower(arg, join, depth - 1, locals_.copy())
                self.indent -= 1
                if yes is None and no is None:
                    return None
                if yes is not None and no is not None and yes != no:
                    raise KeepBlocks
                depth = yes if yes is not None else no
                pc = join
                continue
            if op == "const":
                self.emit(f"s{depth} = {self.const(arg)}")
                depth += 1
            elif op == "global" and arg[0] is None:
                self.emit(f"s{depth} = g[{self.const(arg[1])}]")
                depth += 1
            elif op == "local":
                if arg is self.tag:
                    self.emit(f"s{depth} = recur")
                elif arg in locals_:
                    self.emit(f"s{depth} = {locals_[arg]}")
                else:
                    self.emit(f"s{depth} = env[{self.const(arg)}].value")
                    self.emit(f"if s{depth} is UNSET:")
                    self.emit("    raise RuntimeError('uninitialized lexical location')")
                depth += 1
            elif op == "closure":
                self.emit(f"s{depth} = Closure({self.const(arg)}, {self.snapshot(locals_)}, runtime)")
                depth += 1
            elif op == "bind":
                depth -= len(arg)
                for i, var in enumerate(arg):
                    self.emit(f"{self.bind(var, locals_)} = s{depth+i}")
            elif op == "pop":
                depth -= 1
            elif op == "primitive":
                operator, n = arg
                depth -= n
                if n == 2 and operator in vm.OPS:
                    expr = f"s{depth} {operator} s{depth+1}"
                    if operator in ir.Primitive.COMPARISONS:
                        expr = f"bool({expr})"
                else:
                    args = ", ".join(f"s{i}" for i in range(depth, depth+n))
                    expr = f"primitive({self.const(operator)}, [{args}])"
                self.emit(f"s{depth} = {expr}")
                depth += 1
            elif op == "call":
                depth = self.call(pc, depth, arg, locals_)
            elif op == "tail":
                if self.tag is not None and depth == arg + 1 and arg == len(self.code.parameters):
                    self.emit("if s0 is recur:")
                    for i, var in enumerate(self.code.parameters):
                        self.emit(f"    {locals_[var]} = s{i+1}")
                    self.emit("    continue")
                self.exit(pc, depth, locals_)
                return None
            elif op == "named":
                _, nested, n, tail = arg
                if tail or not getattr(nested.blocks[0], "native_loop", False):
                    self.exit(pc, depth, locals_)
                    return None
                depth -= n
                args = ", ".join(f"s{i}" for i in range(depth, depth+n))
                self.emit(f"outer = {self.snapshot(locals_)}")
                self.emit(f"s{depth}, pending = run_inner(runtime, {self.const(arg)}, outer, [{args}], level + 1)")
                self.emit("if pending is not None:")
                live = ", ".join(f"s{i}" for i in range(depth))
                self.emit(f"    stack.extend([{live}])")
                self.emit(f"    return None, NestedExit({pc+1}, outer, *pending)")
                depth += 1
            elif op == "return" and depth == 1:
                if self.tag is None:
                    self.emit("return s0, None")
                    return None
                self.emit("stack.append(s0)")
                self.emit(f"return {~pc}, env")
                return None
            else:
                raise KeepBlocks
            pc += 1
        return depth


class LoopBuilder(CompiledBuilder):
    def expr(self, node, tail=False):
        super().expr(node, tail)
        if type(node) is ir.NamedLet and node.loop:
            op, (tag, code, n, tail) = self.instructions[-1]
            # A named let with no transfers can be a leaf. It uses the
            # ordinary three-argument block convention in run_leaf.
            if code.leaf:
                return
            try:
                nested = Region(code, tag).compile()
            except KeepBlocks:
                return
            self.instructions[-1] = op, (tag, nested, n, tail)

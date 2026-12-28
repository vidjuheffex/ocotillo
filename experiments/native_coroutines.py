"""Comparison backend: selected Scheme procedures become native coroutines."""

from __future__ import annotations

import ast
import asyncio
from functools import wraps

from experiments.persistent_cps import Unsupported, wait_ready, _PENDING
from experiments.selective_cps import Lower, TailRequest, _TAIL, tail_request
from ocotillo import names
from ocotillo.lang.emit import Emitter, TAIL_CALL
from ocotillo.runtime import base_runtime, control_runtime as control
from ocotillo.runtime.pairs import Pair, list_to_py, py_to_list

_INVOKE = "_Z_native_invoke"
_WRAP = "_Z_native_wrap"


class NativeLower(Lower):
    def visit_FunctionDef(self, node):
        active, suspends = self.active, self.suspends
        self.active, self.suspends = True, False
        node.body = [self.visit(statement) for statement in node.body]
        if self.suspends:
            replacement = ast.AsyncFunctionDef(**{
                field: getattr(node, field) for field in node._fields
            })
            replacement.decorator_list = [ast.Name(_WRAP, ast.Load())]
            node = ast.copy_location(replacement, node)
        self.active, self.suspends = active, suspends
        return node

    def visit_Call(self, node):
        node = self.generic_visit(node)
        if not self.active:
            return node
        self.suspends = True
        if isinstance(node.func, ast.Name) and node.func.id == TAIL_CALL:
            return node
        call = ast.Call(ast.Name(_INVOKE, ast.Load()), [node.func, *node.args], node.keywords)
        return ast.copy_location(ast.Await(call), node)


class NativeEmitter(Emitter):
    def statements(self, node):
        return [NativeLower().visit(statement) for statement in super().statements(node)]


class NativeRuntime:
    def __init__(self, compiler):
        self.touch = compiler.env.get(names.munge("touch"))
        self.register = compiler.env.get(names.munge("future-on-ready!"))

    def wrap(self, raw):
        @wraps(raw)
        def proc(*args, **kwargs):
            try:
                asyncio.get_running_loop()
            except RuntimeError:
                return asyncio.run(self.invoke(proc, *args, **kwargs))
            raise Unsupported("native coroutine crossed a synchronous Python callback")

        proc._native_raw = raw
        return proc

    async def invoke(self, proc, /, *args, **kwargs):
        while True:
            raw = getattr(proc, "_native_raw", None)
            if raw is not None:
                result = await raw(*args, **kwargs)
            elif proc is self.touch and proc is not None:
                if len(args) != 1 or kwargs:
                    raise Unsupported("timed touch")
                future, = args
                result = self.touch(future, 0, lambda: _PENDING)
                if result is _PENDING:
                    await wait_ready(self.register, future)
                    result = self.touch(future)
            elif proc is base_runtime.map_ or proc is base_runtime.for_each:
                fn, *lists = args
                if not lists:
                    raise TypeError("expected at least one list")
                collect = proc is base_runtime.map_
                values = []
                while all(type(item) is Pair for item in lists):
                    result = await self.invoke(fn, *(item.car for item in lists))
                    if collect:
                        values.append(result)
                    lists = [item.cdr for item in lists]
                return py_to_list(values) if collect else None
            elif proc is control.call_with_values:
                producer, consumer = args
                value = await self.invoke(producer)
                proc = consumer
                args = value.items if type(value) is control.Values else (value,)
                continue
            elif proc is control.apply:
                proc, *items, rest = args
                suffix, _ = list_to_py(rest)
                args = (*items, *suffix)
                continue
            elif proc is control.call_cc or proc is control.dynamic_wind:
                raise Unsupported("native coroutine cannot capture persistent Scheme frames")
            else:
                result = proc(*args, **kwargs)
            if isinstance(result, TailRequest):
                proc, args, kwargs = result.procedure, result.args, result.kwargs
            elif type(result) is control.TailCall:
                proc, args, kwargs = result.procedure, result.args, {}
            else:
                return result


def compile_native(compiler, source):
    runtime = NativeRuntime(compiler)
    compiler.env.update({_INVOKE: runtime.invoke, _WRAP: runtime.wrap, _TAIL: tail_request})
    original = compiler._emitter
    compiler._emitter = NativeEmitter(compiler.module, debug_names=True)
    try:
        compiler.run(source, "<native-coroutines>")
    finally:
        compiler._emitter = original
    return runtime

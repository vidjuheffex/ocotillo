"""Emit private resumable entries without wrapping direct Scheme calls."""

import ast
from types import CodeType

from ocotillo.lang.emit import TAIL_CALL

_RUNTIME = "ocotillo.runtime.cooperative"


class _Lower(ast.NodeTransformer):
    def visit_FunctionDef(self, node):
        # Defaults and decorators run in the defining scope. Nested functions
        # still use their direct code when constructed by a suspended caller.
        node.body = [self.visit(s) for s in node.body]
        # A tail-only entry must also be a generator.
        node.body.append(ast.If(ast.Constant(False), [ast.Expr(ast.Yield())], []))
        return node

    @staticmethod
    def _tail(call):
        return isinstance(call.func, ast.Name) and call.func.id == TAIL_CALL

    def visit_Return(self, node):
        call = node.value
        if isinstance(call, ast.Call) and not self._tail(call):
            # Direct returns can be tail calls too, including forwarded callbacks.
            call = self.generic_visit(call)
            node.value = ast.copy_location(ast.Call(
                ast.Name("_Z_request", ast.Load()), [call.func, *call.args], call.keywords
            ), call)
            return node
        return self.generic_visit(node)

    def visit_Call(self, node):
        node = self.generic_visit(node)
        if self._tail(node):
            return node
        call = ast.Call(ast.Name("_Z_request", ast.Load()), [node.func, *node.args], node.keywords)
        return ast.copy_location(ast.Yield(call), node)


class Companions(ast.NodeTransformer):
    """Pair each outer definition once, including its nested code objects."""

    def __init__(self, runtime):
        self.runtime = runtime

    def visit_FunctionDef(self, node):
        link = ast.Expr(ast.Call(self.runtime(_RUNTIME, "link"), [
            ast.Name(node.name, ast.Load()), ast.Constant(ast.unparse(ast.fix_missing_locations(node)))
        ], []))
        return [node, ast.copy_location(link, node)]


def lower(source, filename):
    """Compile just the resumable code. No decorators or defaults run here."""
    tree = ast.parse(source)
    node = tree.body[0]
    node.decorator_list = []
    node.args.defaults = []
    node.args.kw_defaults = [None for _ in node.args.kw_defaults]
    _Lower().visit(node)
    code = compile(ast.fix_missing_locations(tree), filename, "exec")
    return next(c for c in code.co_consts if type(c) is CodeType)

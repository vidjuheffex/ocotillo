"""Emit private resumable entries without wrapping direct Scheme calls."""

import ast
from itertools import islice
from types import CodeType

from ocotillo.lang.emit import KEYWORD_TAIL, NUMERIC_GLOBALS, TAIL_CALL

_RUNTIME = "ocotillo.runtime.cooperative"


def _name(name):
    return ast.Name(name, ast.Load())


class _Lower(ast.NodeTransformer):
    def __init__(self, specialize):
        self.specialize = specialize
        self.expansions = 0

    def visit_FunctionDef(self, node):
        # Defaults and decorators run in the defining scope. Nested functions
        # still use their direct code when constructed by a suspended caller.
        node.args.posonlyargs.insert(0, ast.arg("_Z_depth"))
        node.body = [self.visit(s) for s in node.body]
        # A tail-only entry must also be a generator.
        node.body.append(ast.If(ast.Constant(False), [ast.Expr(ast.Yield())], []))
        return node

    @staticmethod
    def _tail(call):
        return isinstance(call.func, ast.Name) and call.func.id in (TAIL_CALL, KEYWORD_TAIL)

    def visit_Return(self, node):
        call = node.value
        if not isinstance(call, ast.Call):
            return self.generic_visit(node)
        call = self.generic_visit(call)
        args = call.args if self._tail(call) else [call.func, *call.args]
        event = ast.Call(_name("_Z_request"), args, call.keywords)
        # A delegated generator expects a value back. A machine-owned frame
        # returns the request so the trampoline replaces that frame instead.
        node.value = ast.IfExp(_name("_Z_depth"), ast.Yield(event), event)
        return node

    def visit_Call(self, node):
        before = self.expansions
        node = self.generic_visit(node)
        if self._tail(node):
            return node
        call = ast.Call(_name("_Z_request"), [node.func, *node.args], node.keywords)
        slow = ast.copy_location(ast.Yield(call), node)
        # Each guard duplicates a subtree in the emitted code, though only
        # one arm runs. Cap expansion for deeply nested expressions.
        if before != self.expansions and next(islice(ast.walk(node), 256, None), None):
            return slow
        if isinstance(node.func, ast.IfExp) and isinstance(node.func.body, ast.Name):
            # The direct compiler already guarded the cons binding. Keep its
            # Pair constructor native and let the machine handle a replacement.
            op = node.func
            if op.body.id == "_Z_pairs_Pair":
                self.expansions += 1
                fast = ast.Call(op.body, node.args, node.keywords)
                call.args[0] = op.orelse
                return ast.IfExp(op.test, fast, slow)
        if not isinstance(node.func, ast.Name):
            return slow
        name = node.func.id
        if name in ("_Z_pairs_Pair", "_Z_builtins_globals", "_Z_self_ref"):
            return node
        if _numeric_helper(node):
            return node
        strategy = self.specialize(name)
        if strategy is None:
            return slow
        self.expansions += 1
        guard = ast.Compare(node.func, [ast.Is()], [_name("_Z_guard_" + name)])
        if strategy == "primitive":
            return ast.IfExp(guard, node, slow)
        # Limit delegation depth. The explicit machine owns longer chains,
        # proper tail calls and dynamically rebound operators.
        entry = ast.Attribute(node.func, "_scheme_resume", ast.Load())
        guard = ast.BoolOp(ast.And(), [
            guard, ast.Compare(_name("_Z_depth"), [ast.Lt()], [ast.Constant(32)]),
            ast.Compare(entry, [ast.IsNot()], [ast.Constant(None)])
        ])
        depth = ast.BinOp(_name("_Z_depth"), ast.Add(), ast.Constant(1))
        fast = ast.YieldFrom(ast.Call(entry, [depth, *node.args], node.keywords))
        return ast.IfExp(guard, fast, slow)


def _numeric_helper(node):
    # Only the compiler's private runtime imports are known to be synchronous.
    return isinstance(node.func, ast.Name) and node.func.id in NUMERIC_GLOBALS


def _direct_names(root):
    """Prove synchronous bodies before lowering introduces machine calls."""
    direct, uncertain = set(), set()
    for node in ast.walk(root):
        if isinstance(node, ast.FunctionDef):
            # Count nested calls conservatively. Duplicate names in different
            # lexical scopes must agree before we can key by co_name.
            if any(isinstance(child, ast.Call) and not _numeric_helper(child)
                   for child in ast.walk(node)):
                uncertain.add(node.name)
            else:
                direct.add(node.name)
    return tuple(sorted(direct - uncertain))


class Companions(ast.NodeTransformer):
    """Pair each outer definition once, including its nested code objects."""

    def __init__(self, runtime):
        self.runtime = runtime

    def visit_FunctionDef(self, node):
        link = ast.Expr(ast.Call(self.runtime(_RUNTIME, "link"), [
            ast.Name(node.name, ast.Load()), ast.Constant(ast.unparse(ast.fix_missing_locations(node))),
            ast.Constant(_direct_names(node))
        ], []))
        return [node, ast.copy_location(link, node)]


def lower(source, filename, specialize):
    """Compile just the resumable code. No decorators or defaults run here."""
    tree = ast.parse(source)
    node = tree.body[0]
    node.decorator_list = []
    node.args.defaults = []
    node.args.kw_defaults = [None for _ in node.args.kw_defaults]
    _Lower(specialize).visit(node)
    code = compile(ast.fix_missing_locations(tree), filename, "exec")
    return next(c for c in code.co_consts if type(c) is CodeType)

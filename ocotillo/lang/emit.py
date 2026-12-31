"""The emitter: core forms to a Python syntax tree.

A Scheme procedure is a Python `def`, and the forms of its body are Python
statements wherever Python has one for them:

    (define (forward f n)               def forward(f, n):
      (if (= n 0)                           if n == 0:
          'done                                 return _Z_symbol_done
          (f (- n 1))))                     return _Z_scheme_tail_call(f, n - 1)

    (let ((x 1)) body)                  x = 1, then the body's statements
    (set! x 2)                          x = 2, with `nonlocal x` in a closure
    (let loop ((i 0)) ... (loop (+ i 1)) ... result)
                                        i = 0
                                        while True:
                                            ...
                                            i = i + 1

A form that's an argument or an operand is an expression, as Python needs:
`if` is a conditional expression there and `let` binds with `:=`. A `lambda`
there is a `def` written before the statement that uses it, and a loop is a
function with the `while` in it.

A procedure that makes a tail call returns a pending one, so its `def` is
decorated with the trampoline that runs them
(`ocotillo.runtime.control_runtime`). One that makes none is the plain
function.

Python's closures share a variable, and Scheme's loops make a new one on each
iteration. So a loop is a `while` only where no closure captures a variable
bound inside it. Otherwise each iteration is a call of a step function.

The module's variables are Python's globals. A constant that the code needs,
a quoted symbol or a procedure of the runtime, is a module variable too,
under a name that says what it is, assigned before the first form that uses
it.

A Scheme variable's Python name is chosen per function: the name as written
where nothing else in reach has it, else a numbered one.
"""

from __future__ import annotations

import ast
import keyword
import math
import re

from ocotillo import names
from ocotillo.lang import ir, loop_analysis
from ocotillo.lang.syntax import Alias, FreshEnv, ModuleEnv, plain_identifier_q, shared_parts
from ocotillo.runtime import control_runtime
from ocotillo.runtime.arithmetic import PRIMITIVES, check_number, check_real
from ocotillo.runtime.pairs import Pair
from ocotillo.runtime.symbols import Symbol
from ocotillo.runtime.text import Character, MutableString

CONSTANT_PREFIX = names.PRIVATE
TAIL_CALL = names.PRIVATE + "scheme_tail_call"
KEYWORD_TAIL = names.PRIVATE + "scheme_keyword_tail"
TRAMPOLINE = names.PRIVATE + "scheme_procedure"

# A traceback shows the source line of a form. Where the form ends isn't
# recorded, so the code has no columns for Python to underline.
NO_COLUMN = -1

_CONTROL = "ocotillo.runtime.control_runtime"
_PAIRS = "ocotillo.runtime.pairs"
_NUMERIC_VECTORS = "ocotillo.runtime.srfi160_runtime"
_EXPAND = "ocotillo.lang.expand"
_READ = "ocotillo.lang.read"
_MODULE = "ocotillo.lang.module"
_PACKAGES = ("ocotillo.runtime.", "ocotillo.lang.", "ocotillo.")

# Names the generated code uses bare, which no local may take.
_RESERVED = frozenset({"__import__", "globals", "int", "float", "_Z_leaf", "_Z_miss", "_Z_fn"})

# Python compiles at most 20 blocks inside one another, so a `while` this
# deep in others gets a function of its own.
_MAX_LOOP_DEPTH = 12

# These immutable compiler imports can also run in private direct CPS
# regions and in cooperative leaves without introducing suspension points.
NUMERIC_GLOBALS = {
    "_Z_builtins_type": type, "_Z_builtins_int": int, "_Z_builtins_float": float,
    **{"_Z_arithmetic_" + fn.__name__: fn
       for fn in (*PRIMITIVES.values(), check_number, check_real)},
}

_OPERATORS = {"+": ast.Add, "-": ast.Sub, "*": ast.Mult}
_COMPARISONS = {"==": ast.Eq, "<": ast.Lt, ">": ast.Gt, "<=": ast.LtE, ">=": ast.GtE}
_PLAIN = re.compile(r"[A-Za-z0-9_]*\Z")


def _load(name):
    return ast.Name(name, ast.Load())


def _store(name):
    return ast.Name(name, ast.Store())


def _call(function, *arguments):
    return ast.Call(function, list(arguments), [])


def _python(module, attributes=()):
    """`__import__('module', fromlist='*').attribute.path`"""
    node = ast.Call(
        _load("__import__"),
        [ast.Constant(module)],
        [ast.keyword("fromlist", ast.Constant("*"))],
    )
    for attribute in attributes:
        node = ast.Attribute(node, attribute, ast.Load())
    return node


def _last(items):
    """An expression that evaluates `items` in order, for the value of the last."""
    if len(items) == 1:
        return items[0]
    return ast.Subscript(ast.Tuple(items, ast.Load()), ast.Constant(-1), ast.Load())


def _data(value, identifier=None):
    """The syntax tree of a Python literal made of tuples, lists, and constants."""
    kind = value.__class__
    if kind is tuple:
        return ast.Tuple([_data(item, identifier) for item in value], ast.Load())
    if kind is list:
        return ast.List([_data(item, identifier) for item in value], ast.Load())
    if kind is Alias:
        return identifier(value)
    return ast.Constant(value)


def _like(statement, expression):
    """Give a statement the source line of the expression it's made of."""
    line = getattr(expression, "lineno", None)
    if line is not None:
        statement.lineno = statement.end_lineno = line
        statement.col_offset = statement.end_col_offset = NO_COLUMN
    return statement


def _constant_name(kind, text):
    """A module variable's name for a constant: a different one for every text."""
    if _PLAIN.match(text):
        return f"{CONSTANT_PREFIX}{kind}_{text}"
    # Python reads two spellings of some identifiers as one name.
    return f"{CONSTANT_PREFIX}{kind}x_{text.encode().hex()}"


def _runtime_name(module, attributes):
    # These are the runtime's own names, so the short form of each is its own.
    for package in _PACKAGES:
        if module.startswith(package):
            module = module[len(package):]
            break
    text = "_".join([module.replace(".", "_"), *attributes])
    return f"{CONSTANT_PREFIX}{text}" if _PLAIN.match(text) else _constant_name("python", text)


_RUNTIME_NAMES = {
    (_CONTROL, ("TailCall",)): TAIL_CALL,
    (_CONTROL, ("keyword_tail",)): KEYWORD_TAIL,
    (_CONTROL, ("trampolined",)): TRAMPOLINE,
}


# ---------------------------------------------------------------------------
# Where a statement's value goes
# ---------------------------------------------------------------------------


class _Return:
    """The value of a procedure's tail position."""

    falls = False  # Whether the next statement runs after the value is delivered.
    breaks = False  # Whether delivering it inside a loop leaves by `break`.

    def value(self, expression, out):
        out.append(_like(ast.Return(expression), expression))

    def after(self, out):
        pass


class _SelfTail(_Return):
    """A procedure return that can restart the current activation."""

    def __init__(self, procedure, target):
        self.procedure = procedure
        self.target = target
        self.identity = None
        self.self_ref = None
        self.prefix = None
        self.last = None
        self.exits = []

    def matches(self, call):
        if call.keywords is not None or len(call.arguments) != len(self.procedure.parameters):
            return False
        function = call.function
        if type(function) is ir.LocalRef:
            return function.variable is self.target
        return (type(function) is ir.GlobalRef and function.module is None
                and function.name == self.target)

    def value(self, expression, out):
        # An exit can precede the first cons branch in source order.
        super().value(expression, out)
        self.exits.append(out[-1])

    def body(self, emitter, out):
        """Wrap the body in a loop only when it has a matching recursive call."""
        work = []
        emitter._statement(self.procedure.body, work, self)
        if (not getattr(emitter.module, "cooperative", False)
                and (region := loop_analysis.integer_recursion(self.procedure, self.target))):
            self._integer_entry(emitter, out, region)
        if self.identity is None:
            out.extend(work)
            return
        if type(self.procedure) is ir.NamedLet:
            # A named let already receives its procedure in the tag's cell.
            identity = emitter._local(self.target)
        else:
            if self.self_ref is None:
                self.self_ref = emitter._temporary("_Z_self_ref")
            identity = _call(emitter._reference(self.self_ref))
        out.append(ast.Assign([emitter.target(self.identity)], identity))
        if self.prefix is not None:
            self._start_prefix(emitter, out)
        out.append(emitter._while(self.procedure, work))

    def _integer_entry(self, emitter, out, region):
        """Check once, then use native arithmetic throughout a closed region."""
        parameters = self.procedure.parameters
        args = [emitter._reference(p) for p in parameters]
        guard = emitter._numeric_guard(args)
        self.self_ref = emitter._temporary("_Z_self_ref")
        fast = []
        emitter.integer_region = region
        try:
            emitter._statement(self.procedure.body, fast, self)
        finally:
            emitter.integer_region = None
        if region == "tail":
            # Keep the normal per-iteration rebinding check. The original
            # body handles other numeric representations and domain errors.
            identity = _call(emitter._reference(self.self_ref))
            fast = [ast.Assign([emitter.target(self.identity)], identity),
                    emitter._while(self.procedure, fast)]
        else:
            # Pass the private entry explicitly to avoid a closure cycle.
            same = ast.Compare(_load(self.target), [ast.Is()],
                               [_call(emitter._reference(self.self_ref))])
            guard = ast.BoolOp(ast.And(), [guard, same])
            private = ast.FunctionDef(
                name="_Z_numeric", args=ast.arguments(
                    posonlyargs=[], args=[ast.arg("_Z_recur"), *map(emitter._argument, parameters)],
                    kwonlyargs=[], kw_defaults=[], defaults=[]),
                body=fast, decorator_list=[], type_params=[],
            )
            fast = [private, ast.Return(_call(_load("_Z_numeric"), _load("_Z_numeric"), *args))]
        out.append(emitter._at(ast.If(guard, fast, []), self.procedure))

    def _start_prefix(self, emitter, out):
        """Start a private chain and attach the final value at every exit."""
        dummy = _call(emitter._runtime(_PAIRS, "Pair"), ast.Constant(None), ast.Constant(None))
        out.append(ast.Assign([emitter.target(self.prefix), emitter.target(self.last)], dummy))
        finish = emitter._runtime(
            _CONTROL, "finish_cons_tail" if emitter.uses_tail else "finish_cons"
        )
        for statement in self.exits:
            statement.value = _call(
                finish, emitter._reference(self.prefix), emitter._reference(self.last), statement.value
            )

    def _step(self, emitter, call, out):
        """Save the operator, update the arguments, and prepare the identity check."""
        if self.identity is None:
            self.identity = emitter._temporary("_Z_self")
        arguments = [emitter._reference(p) for p in self.procedure.parameters]
        if type(self.procedure) is ir.NamedLet:
            # _named_let only enables this loop for an unassigned lexical tag.
            # Its entry identity is also the callee if cons has been rebound.
            emitter._loop_updates(self.procedure, call, out)
            return emitter._reference(self.identity), arguments, None
        # The operator is evaluated first. An argument may rebind it, and a
        # saved alias may already refer to an older definition of this name.
        callee = emitter._temporary("_Z_callee")
        function = emitter._expression(call.function, out)
        out.append(emitter._at(ast.Assign([emitter.target(callee)], function), call))
        emitter._loop_updates(self.procedure, call, out)
        changed = ast.Compare(
            emitter._reference(callee), [ast.IsNot()], [emitter._reference(self.identity)]
        )
        return emitter._reference(callee), arguments, changed

    def _guard(self, emitter, node, changed, fallback, out):
        otherwise = []
        self.value(emitter._at(fallback, node), otherwise)
        out.append(emitter._at(ast.If(changed, otherwise, []), node))

    def again(self, emitter, call, out):
        callee, arguments, changed = self._step(emitter, call, out)
        if changed is not None:
            self._guard(emitter, call, changed, emitter._tail_call(callee, arguments), out)
        out.append(ast.Continue())

    def cons_step(self, emitter, node, out):
        """Append one cell for (cons head (self ...)) and restart the loop."""
        if self.prefix is None:
            self.prefix = emitter._temporary("_Z_prefix")
            self.last = emitter._temporary("_Z_last")
        # The head can change both bindings. Save the constructor before
        # evaluating the head and read the recursive procedure afterwards.
        constructor = emitter._temporary("_Z_cons")
        head = emitter._temporary("_Z_head")
        emitter._bind(constructor, node.function, out)
        emitter._bind(head, node.arguments[0], out)
        callee, arguments, changed = self._step(emitter, node.arguments[1], out)
        rebound = ast.Compare(
            emitter._reference(constructor), [ast.IsNot()], [emitter._runtime(_PAIRS, "cons")]
        )
        fallback = _call(emitter._reference(constructor), emitter._reference(head),
                         _call(callee, *arguments))
        if changed is not None:
            rebound = ast.BoolOp(ast.Or(), [changed, rebound])
        self._guard(emitter, node, rebound, fallback, out)
        link = emitter._link_pair(self.last, emitter._reference(head), ast.Constant(None))
        out.append(emitter._at(link, node))
        out.append(ast.Continue())


class _Effect:
    """A value nobody uses."""

    falls = True
    breaks = False

    def value(self, expression, out):
        if expression.__class__ is not ast.Constant:
            out.append(_like(ast.Expr(expression), expression))

    def after(self, out):
        pass


class _Step:
    """The tail of a loop's step function: the next arguments, or `[result]`."""

    falls = False
    breaks = False

    def __init__(self, loop):
        self.loop = loop

    def value(self, expression, out):
        out.append(_like(ast.Return(ast.List([expression], ast.Load())), expression))

    def after(self, out):
        pass

    def again(self, emitter, call, out):
        arguments = [emitter.emit(argument) for argument in call.arguments]
        emitter.flush(out)
        out.append(ast.Return(ast.Tuple(arguments, ast.Load())))


class _LoopTail:
    """The tail of a `while` loop's body. `then` is where the loop's value goes."""

    falls = False

    def __init__(self, loop, then):
        self.loop = loop
        self.then = then
        self.breaks = then.falls or then.breaks

    def value(self, expression, out):
        then = self.then
        then.value(expression, out)
        if then.falls:
            out.append(ast.Break())

    def after(self, out):
        # A loop written in this one's tail left by `break`, and so does this.
        if self.breaks:
            out.append(ast.Break())

    def again(self, emitter, call, out):
        emitter._loop_updates(self.loop, call, out)
        out.append(ast.Continue())


class _CountedStep:
    """The work of a counted iteration, excluding the unit counter increment."""

    falls = True
    breaks = False

    def __init__(self, loop, counter):
        self.loop = loop
        self.counter = counter

    def again(self, emitter, call, out):
        emitter._loop_updates(self.loop, call, out, skip=self.counter)

    def value(self, expression, out):
        raise AssertionError("a counted loop must end in its single back edge")


_RETURN = _Return()
_EFFECT = _Effect()


# ---------------------------------------------------------------------------
# Scopes
# ---------------------------------------------------------------------------


class _Region:
    """The variables bound in a loop's body, outside any closure written there."""

    __slots__ = ("variables", "blocked")

    def __init__(self):
        self.variables = []
        # A loop inside needs a new variable on each iteration.
        self.blocked = False

    def simple(self):
        return not self.blocked and not any(v.captured for v in self.variables)


class _Scope:
    """A Python function in the generated code, or the module's top level."""

    __slots__ = (
        "parent", "function", "documented", "variables", "free", "names",
        "nonlocals", "global_variables", "global_names", "pair_checks",
    )

    def __init__(self, parent):
        self.parent = parent
        self.function = None
        self.documented = False
        # The Scheme variables that are this function's locals.
        self.variables = []
        # Outer functions' variables used here or in a function nested here.
        self.free = set()
        # Module variables and builtins named here or in a function nested here.
        self.names = set()
        # What this function assigns that isn't its own.
        self.nonlocals = set()
        self.global_variables = set()
        self.global_names = set()
        # Exact-type tests on a local in a surrounding pair branch.
        self.pair_checks = {}

    def own(self, variable):
        variable.owner = self
        variable.python = None
        self.variables.append(variable)

    def use(self, variable, assign=False):
        owner = variable.owner
        scope = self
        if assign and scope is not owner:
            if owner.parent is None:
                scope.global_variables.add(variable)
            else:
                scope.nonlocals.add(variable)
        while scope is not owner and scope is not None:
            scope.free.add(variable)
            scope = scope.parent

    def name(self, name, assign=False):
        if assign and self.parent is not None:
            self.global_names.add(name)
        scope = self
        while scope is not None:
            scope.names.add(name)
            scope = scope.parent


class Emitter:
    """Compiles the nodes of one module's top-level forms."""

    def __init__(self, module, *, immediate=False, debug_names=False):
        self.module = module
        self.immediate = immediate
        self.debug_names = debug_names
        self.factories = {}
        self.syntax_constants = {}
        # The (line, column) of an offset in the source being compiled.
        self.locate = None
        # The constants this emitter has given the module, and the ones of
        # the form being compiled.
        self.defined = set()
        self.new = {}
        self.syntax_frames = []
        self.scopes = []
        self.scope = None
        # Definitions to write before the statement being compiled.
        self.pending = []
        # (node, attribute, variable): where a variable's Python name goes
        # once it's chosen.
        self.fixups = []
        # Whether a call in tail position here can leave through the
        # trampoline of the procedure it's in.
        self.tail_ok = False
        # Whether the procedure being compiled makes such a call.
        self.uses_tail = False
        # How many `while` loops of the function being compiled are open.
        self.depth = 0
        self.nonnegative_indices = frozenset()
        self.native_numbers = frozenset()
        self.integer_region = None
        self.validated_test = None
        self.versioning_loop = False

    # -- Entry points -------------------------------------------------------

    def statements(self, node):
        """The Python statements for a top-level node."""
        self._begin(node)
        out = []
        if node.__class__ is ir.Define:
            self.scope.name(node.name)
            if node.value.__class__ is ir.Lambda:
                out.append(self._procedure(node.value, node.name))
                if (not self.debug_names and not getattr(self.module, "cooperative", False)
                        and (factory := loop_analysis.accumulator_factory(node.value)
                             or loop_analysis.composition_factory(node.value))):
                    # Keep the original binding across set!, redefinition and
                    # source replay. Each definition gets a distinct identity.
                    alias = self._fresh("_Z_factory_", node.name)
                    out.append(ast.Assign([_store(alias)], _load(node.name)))
                    self.factories[node.name] = alias, factory
            else:
                value = self._expression(node.value, out)
                out.append(self._at(ast.Assign([_store(node.name)], value), node))
            if node.forget:
                out.append(ast.Expr(self._forget(node.name)))
            if node.publish:
                out.append(ast.Expr(self._publish(None)))
        else:
            value = self._expression(node, out)
            out.append(_like(ast.Expr(value), value))
        return self._finish(out)

    def expression(self, node, *, tail=False):
        """The statements to run before, and the expression for, a node's value."""
        self._begin(node)
        self.tail_ok = tail
        out = []
        value = self._expression(node, out)
        return self._finish(out), value

    def discard(self):
        """Forget the constants of the last node compiled, which never ran."""
        self.defined.difference_update(self.new)

    def _begin(self, node):
        self._capture(node, None, None)
        self.new = {}
        self.syntax_frames = []
        self.scopes = []
        self.scope = self._scope(None)
        self.pending = []
        self.fixups = []
        self.tail_ok = False
        self.uses_tail = False
        self.depth = 0
        self.nonnegative_indices = frozenset()
        self.native_numbers = frozenset()
        self.integer_region = None
        self.validated_test = None
        self.versioning_loop = False

    def _finish(self, statements):
        for scope in self.scopes:
            self._name(scope)
        for node, attribute, variable in self.fixups:
            setattr(node, attribute, variable.python)
        for scope in self.scopes:
            declarations = []
            globals_ = scope.global_names | {v.python for v in scope.global_variables}
            if globals_:
                declarations.append(ast.Global(sorted(globals_)))
            if scope.nonlocals:
                declarations.append(ast.Nonlocal(sorted(v.python for v in scope.nonlocals)))
            if declarations:
                start = 1 if scope.documented else 0
                scope.function.body[start:start] = declarations
        if getattr(self.module, "cooperative", False):
            from ocotillo.lang.cooperative import Companions

            tree = Companions(self._runtime).visit(ast.Module(statements, []))
            statements = tree.body
        # Allocate all lexical frames and marks before filling their bindings.
        # A local macro can introduce a binding marked with its own frame.
        frames = [ast.Expr(self._syntax_frame(env)) for env in self.syntax_frames]
        constants = [ast.Assign([_store(name)], value) for name, value in self.new.items()]
        self.defined.update(self.new)
        self.fixups = []
        self.scopes = []
        return constants + frames + statements

    # -- Which variables closures capture -----------------------------------

    def _capture(self, node, closure, region):
        """Mark the variables a closure captures and the loops that can be `while` loops.

        `closure` is the procedure being walked and `region` the innermost
        loop of it that the walk is inside.
        """
        kind = node.__class__
        if kind is ir.LocalRef or kind is ir.CaseTest:
            if node.variable.home is not closure:
                node.variable.captured = True
        elif kind is ir.Call:
            if node.continues is None:
                self._capture(node.function, closure, region)
            for argument in node.arguments:
                self._capture(argument, closure, region)
            for _, value in node.keywords or ():
                self._capture(value, closure, region)
        elif kind is ir.If:
            self._capture(node.test, closure, region)
            self._capture(node.consequent, closure, region)
            self._capture(node.alternate, closure, region)
        elif kind is ir.Primitive or kind is ir.MethodCall:
            if kind is ir.MethodCall:
                self._capture(node.value, closure, region)
            for argument in node.arguments:
                self._capture(argument, closure, region)
        elif kind is ir.Seq:
            for item in node.items:
                self._capture(item, closure, region)
        elif kind is ir.Let:
            for value in node.values:
                self._capture(value, closure, region)
            for variable in node.variables:
                self._home(variable, closure, region)
            self._capture(node.body, closure, region)
        elif kind is ir.Scope:
            for variable in node.variables:
                self._home(variable, closure, region)
            for _, item in node.items:
                self._capture(item, closure, region)
        elif kind is ir.Lambda:
            inner = _Region()
            for variable in node.parameters:
                self._home(variable, node, inner)
            if node.rest is not None:
                self._home(node.rest, node, None)
            for variable in node.keywords or ():
                self._home(variable, node, None)
            self._capture(node.body, node, inner)
            node.simple = inner.simple()
        elif kind is ir.NamedLet:
            for value in node.values:
                self._capture(value, closure, region)
            if node.loop:
                inner = _Region()
                for variable in node.parameters:
                    self._home(variable, closure, inner)
                self._capture(node.body, closure, inner)
                node.simple = inner.simple()
                if region is not None:
                    # The loop's variables are the outer loop's too.
                    if node.simple:
                        region.variables.extend(inner.variables)
                    else:
                        region.blocked = True
            else:
                inner = _Region()
                self._home(node.tag, node, inner)
                for variable in node.parameters:
                    self._home(variable, node, inner)
                self._capture(node.body, node, inner)
                node.simple = inner.simple()
        elif kind is ir.SetLocal:
            if node.variable.home is not closure:
                node.variable.captured = True
            self._capture(node.value, closure, region)
        elif kind is ir.SetGlobal or kind is ir.Define:
            self._capture(node.value, closure, region)
        elif kind is ir.SetAttribute:
            self._capture(node.target, closure, region)
            self._capture(node.value, closure, region)
        elif kind is ir.Attribute:
            self._capture(node.value, closure, region)
        elif kind is ir.DefineSyntax:
            if node.transformer is not None:
                self._capture(node.transformer, closure, region)

    def _home(self, variable, closure, region):
        variable.home = closure
        variable.captured = False
        variable.boxed = False
        variable.cell = None
        if region is not None:
            region.variables.append(variable)

    # -- Scopes and names ---------------------------------------------------

    def _scope(self, parent):
        scope = _Scope(parent)
        self.scopes.append(scope)
        return scope

    def _fresh(self, prefix, stem):
        stem = re.sub(r"\W", "_", stem)
        module = self.module
        while True:
            name = f"{prefix}{next(module.serial)}_{stem}"
            if name not in module.globals:
                return name

    def _name(self, scope):
        """Choose the Python names of a function's locals."""
        taken = set(_RESERVED)
        taken.update(scope.names)
        for variable in scope.free:
            taken.add(variable.python)
        for variable in scope.variables:
            if variable.fixed is not None:
                taken.add(variable.fixed)
        top = scope.parent is None
        for variable in scope.variables:
            stem = names.rename_keyword(str(variable.name))
            if variable.fixed is not None:
                name = variable.fixed
            elif self.debug_names and type(variable.name) is str:
                # Emitter-created temporaries are not written Scheme bindings.
                name = self._fresh(names.DEBUG_TEMP_PREFIX, stem)
            elif top or stem in taken or not stem.isidentifier():
                # A module-level local is a module variable in Python, so it
                # always gets a name of its own.
                if self.debug_names and type(variable.name) is Symbol:
                    # Preserve the exact written spelling, not the sanitized
                    # stem of an ordinary generated Python identifier.
                    name = self._fresh(names.DEBUG_BINDING_PREFIX,
                                       variable.name.name.encode("utf8").hex())
                else:
                    name = self._fresh(names.LET_PREFIX, stem)
            else:
                name = stem
            taken.add(name)
            variable.python = name

    def _temporary(self, stem):
        """A variable of the function being compiled, for a definition it needs."""
        variable = ir.Variable(stem)
        self.scope.own(variable)
        return variable

    def _reference(self, variable):
        self.scope.use(variable)
        node = ast.Name(None, ast.Load())
        self.fixups.append((node, "id", variable))
        return node

    def target(self, variable):
        """The name of a variable where it's assigned."""
        self.scope.use(variable, assign=True)
        node = ast.Name(None, ast.Store())
        self.fixups.append((node, "id", variable))
        return node

    def _argument(self, variable):
        node = ast.arg(None)
        self.fixups.append((node, "arg", variable))
        return node

    def _at(self, tree, node):
        """Give a syntax tree the source line of the form it came from."""
        position = node.pos
        if position is not None and self.locate is not None:
            where = self.locate(position)
            if where is not None:
                tree.lineno = tree.end_lineno = where[0]
                tree.col_offset = tree.end_col_offset = NO_COLUMN
        return tree

    # -- Constants ----------------------------------------------------------

    def _constant(self, name, build):
        """A module variable for a value that's the same on every evaluation."""
        if name not in self.defined and name not in self.new:
            self.new[name] = build()
        return _load(name)

    def _runtime(self, module, *attributes):
        name = _RUNTIME_NAMES.get((module, attributes))
        if name is None:
            name = _runtime_name(module, attributes)
        return self._constant(name, lambda: _python(module, attributes))

    def _tail_call(self, function, arguments):
        self.uses_tail = True
        return _call(self._runtime(_CONTROL, "TailCall"), function, *arguments)

    def _literal(self, value):
        kind = value.__class__
        # Generated Python must parse even at CPython's minimum decimal
        # digit limit (640). Hexadecimal conversion has no such limit.
        if kind is int and value.bit_length() > 2100:
            return _call(_load("int"), ast.Constant(hex(value)), ast.Constant(16))
        if value is None or kind is bool or kind is int or kind is str:
            return ast.Constant(value)
        if kind is float and math.isfinite(value):
            return ast.Constant(value)
        if kind is Alias:
            introduced = self.module.aliases.get(value)
            if introduced is not None:
                return _call(self._runtime("ocotillo.lang.syntax", "_introduced"),
                             ast.Constant(introduced), self._syntax_env(self.module))
            return _call(self._runtime("ocotillo.lang.syntax", "Alias"),
                         self._literal(value.symbol), self._syntax_mark(value.mark))
        if plain_identifier_q(value):
            spelling = str(value)
            return self._constant(
                _constant_name("symbol", spelling),
                lambda: _call(
                    _python("ocotillo.runtime.symbols", ("intern",)),
                    ast.Constant(spelling),
                ),
            )
        if kind is tuple and not value:
            return ast.Tuple([], ast.Load())
        if kind is Pair or kind is list:
            # Compound data is built again on each evaluation.
            shared = shared_parts(value)
            if not shared:
                return self._compound(value, shared)
            # The literal has a datum label in it. Each part with a label is
            # built with references where the labelled parts go, and
            # `linked` puts the parts there.
            parts = [None] * len(shared)
            for index, part in shared.values():
                parts[index] = self._compound(part, shared)
            return _call(self._runtime(_READ, "linked"), self._part(value, shared), *parts)
        if kind is bytearray:
            return _call(self._runtime("builtins", "bytearray"), ast.Constant(bytes(value)))
        if kind is MutableString:
            return _call(
                self._runtime("ocotillo.runtime.text", "MutableString"),
                ast.Constant(str(value)),
            )
        if kind is Character:
            text = str(value.value)
            return self._constant(
                _constant_name("character", text),
                lambda: _call(
                    _python("ocotillo.runtime.text", ("Character",)), ast.Constant(text)
                ),
            )
        from ocotillo.runtime.base_runtime import number_q
        from ocotillo.runtime.srfi160_runtime import NumericVector

        if isinstance(value, NumericVector):
            return _call(
                self._runtime("ocotillo.runtime.srfi160_runtime", "from_elements"),
                ast.Constant(value.kind.tag),
                ast.Tuple([self._literal(item) for item in value], ast.Load()),
            )
        if number_q(value):
            from ocotillo.runtime.printer import write_string

            text = write_string(value)
            return self._constant(
                _constant_name("number", text),
                lambda: _call(
                    _python("ocotillo.runtime.numeric_syntax", ("string_to_number",)),
                    ast.Constant(text),
                ),
            )
        raise SyntaxError(f"cannot compile the literal {value!r}")

    def _compound(self, value, shared):
        """The expression that builds a pair or a vector of a literal.

        `shared` has the pairs and vectors that the literal has more than
        once (see `shared_parts`). `value` is built up to those.
        """
        if value.__class__ is list:
            return ast.List([self._part(item, shared) for item in value], ast.Load())
        items = [self._part(value.car, shared)]
        value = value.cdr
        while value.__class__ is Pair and id(value) not in shared:
            items.append(self._part(value.car, shared))
            value = value.cdr
        if value.__class__ is tuple and not value:
            return _call(self._runtime(_PAIRS, "scheme_list"), *items)
        return _call(self._runtime(_PAIRS, "list_star"), *items, self._part(value, shared))

    def _part(self, value, shared):
        kind = value.__class__
        if kind is Pair or kind is list:
            found = shared.get(id(value))
            if found is not None:
                return _call(self._runtime(_READ, "reference"), ast.Constant(found[0]))
            return self._compound(value, shared)
        return self._literal(value)

    # -- Expressions --------------------------------------------------------

    def emit(self, node):
        """The Python expression for a node. Definitions it needs go to `pending`."""
        return self._at(_EMIT[node.__class__](self, node), node)

    def flush(self, out):
        """Write the definitions that the expressions just compiled need."""
        if self.pending:
            out.extend(self.pending)
            self.pending.clear()

    def _expression(self, node, out):
        value = self.emit(node)
        self.flush(out)
        return value

    def _syntax_constant(self, value, stem, build):
        """Keep the live lexical object now and emit its initializer for cache loads."""
        name = self.syntax_constants.get(value)
        if name is None:
            prefix = CONSTANT_PREFIX + "live_" if self.immediate else CONSTANT_PREFIX
            name = self.syntax_constants[value] = self._fresh(prefix, stem)
        if self.immediate:
            self.module.globals[name] = value
            return _load(name)

        def initializer():
            # Consume the compiler's value once. Re-executing the generated
            # module later must recreate its scopes from its own definitions.
            live = ast.Constant(name + "_live")
            self.module.globals[live.value] = value
            pop = ast.Attribute(self._globals(), "pop", ast.Load())
            return ast.IfExp(ast.Compare(live, [ast.In()], [self._globals()]),
                             _call(pop, live), build())

        return self._constant(name, initializer)

    def _syntax_mark(self, mark):
        color = ast.Constant(None)
        if mark.color is not None:
            color = self._syntax_constant(
                mark.color, "color", lambda: _call(_python("builtins", ("object",)))
            )
        return self._syntax_constant(
            mark, "mark", lambda: _call(
                self._runtime("ocotillo.lang.syntax", "Mark"), self._syntax_env(mark.env), color
            )
        )

    def _syntax_env(self, env):
        """Emit the lexical context needed by a syntax literal in cached Python."""
        if env is None:
            return ast.Constant(None)
        if env is self.module:
            return _call(self._runtime("ocotillo.lang.syntax", "ModuleEnv", "of"), self._globals())
        if isinstance(env, FreshEnv):
            return self._syntax_constant(
                env, "fresh", lambda: _call(self._runtime("ocotillo.lang.syntax", "FreshEnv"))
            )
        if isinstance(env, ModuleEnv):
            return _call(self._runtime("ocotillo.lang.syntax", "module_env"),
                         ast.Constant(env.name), self._globals())
        # An immediately evaluated transformer can see bindings added later
        # to an empty frame by letrec-syntax or an internal definition.
        if not self.immediate and not env.bindings and not env.properties and env.ellipsis is None:
            return self._syntax_env(env.parent)
        name = self.syntax_constants.get(env)
        initialize = not self.immediate and name not in self.defined and name not in self.new
        # A with-ellipsis frame has no bindings, but compiled patterns and
        # templates must still agree on its marker when a library is reloaded.
        options = () if env.ellipsis is None else (ast.Constant(False), self._literal(env.ellipsis))
        scope = self._syntax_constant(
            env, "syntax_scope", lambda: _call(
                self._runtime("ocotillo.lang.syntax", "Env"), self._syntax_env(env.parent), *options
            )
        )
        if initialize:
            self.syntax_frames.append(env)
        return scope

    def _syntax_frame(self, env):
        # During expansion the live frame contains the compiler's actual local
        # variables. On cache load, rebuild the lexical names and local macros.
        scope = _load(self.syntax_constants[env])
        from ocotillo.lang.expand import PatternVariable

        aliases = {key for key, _, recursive, _ in env.definitions or () if recursive is None}
        # Match values are captured by the generated code. The restored
        # syntax scope only needs their identities for alias lookup.
        variables = [self._literal(key) for key, value in env.bindings.items()
                     if isinstance(value, (ir.Variable, PatternVariable)) and key not in aliases]
        definitions = []
        from ocotillo.lang.expand import SyntaxParameter

        for key, spec, recursive, context in env.definitions or ():
            definitions.append(ast.Tuple([
                self._literal(key), self._literal(spec), ast.Constant(recursive),
                ast.Constant(isinstance(env.get(key), SyntaxParameter)),
                self._syntax_env(context),
            ], ast.Load()))
        return _call(self._runtime(_EXPAND, "restore_syntax_frame"), scope,
                     ast.Tuple(variables, ast.Load()), ast.Tuple(definitions, ast.Load()))

    def _syntax_template(self, node):
        if node.raw:
            return ast.Tuple([self._literal(node.datum), self._syntax_env(node.env)], ast.Load())
        return _call(self._runtime(_EXPAND, "syntax_template"), self._literal(node.datum),
                     self._syntax_env(node.env))

    def _const(self, node):
        if node.literal_builder is not None:
            module, attribute = node.literal_builder
            # Unlike ordinary quoted compound data, these constants must
            # be initialized once per compiled literal site. The initializer
            # is also written to generated/cached Python, not held globally
            # in a table shared by unrelated programs.
            name = self._fresh(CONSTANT_PREFIX, "literal")
            return self._constant(name, lambda: _call(
                self._runtime(module, attribute), self._literal(node.value)))
        return self._literal(node.value)

    def _python_literal(self, node):
        return _data(node.value)

    def _local(self, variable):
        if variable.boxed:
            return ast.Subscript(self._reference(variable.cell), ast.Constant(0), ast.Load())
        return self._reference(variable)

    def _local_ref(self, node):
        return self._local(node.variable)

    def _globals(self):
        return _call(_load("globals"))

    def _module_dict(self, module):
        return self._constant(
            _constant_name("module", module),
            lambda: _call(_python("ocotillo.libraries", ("module_globals",)),
                          self._globals(), ast.Constant(module)),
        )

    def _global_ref(self, node):
        name = node.name
        if node.module is not None:
            return ast.Subscript(
                self._module_dict(node.module), ast.Constant(name), ast.Load()
            )
        self.scope.name(name)
        if node.checked:
            # A Scheme name that is also a Python builtin: without a Scheme
            # binding by the time this runs, it's unbound.
            return ast.IfExp(
                ast.Compare(ast.Constant(name), [ast.In()], [self._globals()]),
                _load(name),
                _call(self._runtime(_EXPAND, "unbound_identifier"), ast.Constant(name)),
            )
        return _load(name)

    def _py_ref(self, node):
        if node.constant:
            return self._runtime(node.module, *node.attributes)
        return _python(node.module, node.attributes)

    def _attribute(self, node):
        value = self.emit(node.value)
        for attribute in node.attributes:
            value = ast.Attribute(value, attribute, ast.Load())
        return value

    def _set_local(self, node):
        variable = node.variable
        value = self.emit(node.value)
        if variable.boxed:
            return _call(
                ast.Attribute(self._reference(variable.cell), "__setitem__", ast.Load()),
                ast.Constant(0),
                value,
            )
        return ast.NamedExpr(self.target(variable), value)

    def _global_target(self, name):
        self.scope.name(name, assign=True)
        return _store(name)

    def _set_global(self, node):
        value = self.emit(node.value)
        if node.module is None:
            assignment = ast.NamedExpr(self._global_target(node.name), value)
        else:
            assignment = _call(
                ast.Attribute(self._module_dict(node.module), "__setitem__", ast.Load()),
                ast.Constant(node.name),
                value,
            )
        if node.publish:
            return _last([assignment, self._publish(node.module)])
        return assignment

    def _publish(self, module):
        """The call that gives a module's new values to the modules with copies of them."""
        variables = self._globals() if module is None else self._module_dict(module)
        return _call(_python(_MODULE, ("publish",)), variables)

    def _set_attribute(self, node):
        return _call(
            self._runtime("builtins", "setattr"),
            self.emit(node.target),
            ast.Constant(node.attribute),
            self.emit(node.value),
        )

    def _test(self, node):
        test = self.emit(node)
        if node.boolean:
            return test
        if type(node) is ir.Call and node.pair_op == "pair_q" and type(test) is ast.IfExp:
            # The fast path is isinstance, already a bool. Only the replacement
            # procedure needs Scheme's truth test.
            test.orelse = ast.Compare(test.orelse, [ast.IsNot()], [ast.Constant(False)])
            return test
        # Only #f is false.
        return ast.Compare(test, [ast.IsNot()], [ast.Constant(False)])

    def _if(self, node):
        test = node.test
        if test.__class__ is ir.Const:
            # Python warns about `is not` with a literal.
            return self.emit(node.alternate if test.value is False else node.consequent)
        return ast.IfExp(
            self._test(node.test), self.emit(node.consequent), self.emit(node.alternate)
        )

    def _call_node(self, node, *, effect=False, buffer=None):
        if self.integer_region == "recursive":
            return _call(_load("_Z_recur"), _load("_Z_recur"), *map(self.emit, node.arguments))
        function = self.emit(node.function)
        if function.__class__ is ast.Constant:
            # Python warns when a literal is called, even though Scheme needs
            # to evaluate the call and report its ordinary runtime error.
            function = ast.IfExp(ast.Constant(True), function, function)
        arguments = [self.emit(argument) for argument in node.arguments]
        if node.keywords is not None:
            keywords = []
            other = []
            for name, value in node.keywords or ():
                if name.isidentifier() and not keyword.iskeyword(name):
                    keywords.append(ast.keyword(name, self.emit(value)))
                else:
                    other.append((name, self.emit(value)))
            if other:
                keywords.append(
                    ast.keyword(
                        None,
                        ast.Dict(
                            [ast.Constant(name) for name, _ in other],
                            [value for _, value in other],
                        ),
                    )
                )
            if node.tail and self.tail_ok:
                self.uses_tail = True
                return ast.Call(self._runtime(_CONTROL, "keyword_tail"),
                                [function, *arguments], keywords)
            return ast.Call(function, arguments, keywords)
        if isinstance(function, ast.Name) and function.id == "globals" and not arguments:
            # Python inspects the caller's frame. Keep the builtin here across
            # both trampolines, preserving ordinary calls for shadowed names.
            builtin = self._runtime("builtins", "globals")
            fallback = (self._tail_call(function, arguments)
                        if node.tail and self.tail_ok else _call(function))
            return ast.IfExp(ast.Compare(function, [ast.Is()], [builtin]), _call(builtin), fallback)
        if node.tail and self.tail_ok:
            return self._tail_call(function, arguments)
        call = ast.Call(function, arguments, [])
        if node.list_op is not None and not self.debug_names:
            return self._list_call(node, call, buffer)
        if node.pair_op is not None and self.scope.parent is not None and not self.debug_names:
            return self._pair_call(node, call)
        if node.vector_access is not None:
            return self._vector_access(node, arguments, call, effect=effect)
        return call

    def _method_call(self, node):
        return ast.Call(
            ast.Attribute(self.emit(node.value), node.method, ast.Load()),
            [self.emit(argument) for argument in node.arguments],
            [],
        )

    def _numeric_guard(self, values, *, allow_float=False):
        kind = self._runtime("builtins", "type")
        integer = self._runtime("builtins", "int")
        # A loop can amortize emitting the extra type test. Keep exact type
        # identity checks so bool and Python numeric subclasses never qualify.
        floating = self._runtime("builtins", "float") if allow_float else None
        tests = []
        for value in values:
            test = ast.Compare(_call(kind, value), [ast.Is()], [integer])
            if allow_float:
                test = ast.BoolOp(ast.Or(), [
                    test, ast.Compare(_call(kind, value), [ast.Is()], [floating]),
                ])
            tests.append(test)
        return tests[0] if len(tests) == 1 else ast.BoolOp(ast.And(), tests)

    def _primitive(self, node):
        if self.integer_region or node is self.validated_test:
            return self._operator(node.operator, list(map(self.emit, node.arguments)))

        # Version only a pure tree of locals and literals. No user code can
        # run between the guards and reads. Emit a single fallback for the
        # tree so nested expressions never multiply the generated code.
        unknown = {}

        fast = self._native_tree(node, unknown)
        if fast is None:
            return self._checked(node, self.emit)
        if not unknown:
            return fast
        # Only pure arithmetic trees can widen their guard. Specialized
        # recursion, vector indexes and accumulator paths still need integers.
        guard = self._numeric_guard(unknown.values(), allow_float=self.depth > 0)
        return ast.IfExp(guard, fast, self._checked_tree(node))

    def _native_tree(self, node, unknown):
        # Keep the traversal on the emitter. Recursive closures here would
        # retain the compiler and its module until cyclic garbage collection.
        args = []
        for arg in node.arguments:
            kind = type(arg)
            if kind is ir.LocalRef and not arg.variable.boxed:
                value = self._local(arg.variable)
                if arg.variable not in self.native_numbers:
                    unknown[arg.variable] = value
                    if len(unknown) > 3:
                        return None
            elif kind is ir.Const and arg.literal_builder is None and type(arg.value) in (int, float):
                value = self.emit(arg)
            elif kind is ir.SetLocal and arg.variable in self.native_numbers:
                # A scalarized cell update returns its new value. It must
                # stay inside the selected arm, never inside the guard.
                value = self.emit(arg)
            elif kind is ir.Primitive and arg.operator in _OPERATORS:
                value = self._native_tree(arg, unknown)
                if value is None:
                    return None
            else:
                return None
            args.append(value)
        return self._operator(node.operator, args)

    def _checked_tree(self, node):
        if type(node) is ir.Primitive:
            return self._checked(node, self._checked_tree)
        return self.emit(node)

    def _checked(self, node, emit):
        fn = self._runtime("ocotillo.runtime.arithmetic", PRIMITIVES[node.operator].__name__)
        return _call(fn, *map(emit, node.arguments))

    @staticmethod
    def _operator(operator, arguments):
        if operator in _OPERATORS:
            if len(arguments) == 1:
                return ast.UnaryOp(ast.USub(), arguments[0])
            result = arguments[0]
            for argument in arguments[1:]:
                result = ast.BinOp(result, _OPERATORS[operator](), argument)
            return result
        if operator in _COMPARISONS:
            return ast.Compare(
                arguments[0],
                [_COMPARISONS[operator]() for _ in arguments[1:]],
                arguments[1:],
            )
        raise AssertionError(f"unknown primitive: {operator}")

    def _link_pair(self, last, value, tail):
        """Link a private result cell and advance the cursor, left to right."""
        cell = _call(self._runtime(_PAIRS, "Pair"), value, tail)
        link = ast.Attribute(self._reference(last), "cdr", ast.Store())
        return ast.Assign([link, self.target(last)], cell)

    def _buffered_map(self, plan, out, work):
        """Retain map order in a private flat buffer, with an integer proof."""
        results = self._temporary("_Z_results")
        out.append(ast.Assign([self.target(results)], ast.List([], ast.Load())))
        append = ast.Attribute(self._reference(results), "append", ast.Load())
        if not plan.integers:
            value = self._expression(plan.body, work)
            work.append(ast.Expr(_call(append, value)))
            return ast.Tuple([ast.Constant(False), self._reference(results)], ast.Load())

        # Use the ordinary mapper's guard to establish the proof. Even
        # identity mappers need to check the element before trusting it.
        valid = self._temporary("_Z_integers")
        out.append(ast.Assign([self.target(valid)], ast.Constant(True)))
        saved = self.native_numbers
        self.native_numbers = saved | {plan.item}
        try:
            fast = self.emit(plan.body)
        finally:
            self.native_numbers = saved
        checked = self._checked_tree(plan.body)
        test = self._numeric_guard([self._reference(plan.item)])
        work.append(ast.If(test, [ast.Expr(_call(append, fast))], [
            ast.Assign([self.target(valid)], ast.Constant(False)),
            ast.Expr(_call(append, checked)),
        ]))
        return ast.Tuple([self._reference(valid), self._reference(results)], ast.Load())

    def _buffered_visit(self, out, plan, proc, step, items, ordinary, changed):
        # None means the mapper was replaced. Otherwise the tag tells
        # whether every mapped value is known to be an exact integer.
        tag = self._temporary("_Z_integers")
        targets = ast.Tuple([self.target(tag), self.target(items)], ast.Store())
        out.append(ast.Assign([targets], self._reference(items)))
        replaced = ast.Compare(self._reference(tag), [ast.Is()], [ast.Constant(None)])
        out.append(ast.If(replaced, [ast.Return(ordinary)], []))
        pairs = _call(self._runtime(_PAIRS, "py_to_list"), self._reference(items))
        invoke = _call(self._reference(proc), self._reference(step), pairs)
        out.append(ast.If(changed, [ast.Return(invoke)], []))

        def traversal():
            work = []
            self._statement(plan.body, work, _EFFECT)
            return ast.For(self.target(plan.item), self._reference(items), work or [ast.Pass()], [])

        checked = traversal()
        if not plan.integers:
            out.append(checked)
            return
        saved = self.native_numbers
        self.native_numbers = saved | {plan.item, plan.body.variable}
        try:
            fast = traversal()
        finally:
            self.native_numbers = saved
        out.append(ast.If(self._reference(tag), [fast], [checked]))

    def _list_call(self, node, fallback, buffer):
        """Inline a literal callback into a single-list traversal."""
        module, operation = node.list_op
        seed = ir.Variable("_Z_seed")
        folding = operation == "fold"
        if buffer is None:
            item = ir.Variable("_Z_item")
            callback = loop_analysis.list_callback(
                node.arguments[0], [item, seed] if folding else [item]
            )
            if callback is None:
                return fallback
        else:
            item, callback = buffer.item, buffer.body

        # A local function keeps the traversal in expression position. Passing
        # all operands preserves their order even when one replaces the iterator.
        proc = ir.Variable("_Z_proc")
        step = ir.Variable("_Z_step")
        items = ir.Variable("_Z_items")
        parameters = [proc, step, seed, items] if folding else [proc, step, items]

        def body(out):
            changed = ast.Compare(self._reference(proc), [ast.IsNot()],
                                  [self._runtime(module, operation)])
            ordinary = _call(self._reference(proc), *map(self._reference, parameters[1:]))
            self.scope.own(item)
            if buffer is not None:
                if operation == "for_each":
                    self._buffered_visit(out, buffer, proc, step, items, ordinary, changed)
                    return
                ordinary = ast.Tuple([ast.Constant(None), ordinary], ast.Load())
            out.append(ast.If(changed, [ast.Return(ordinary)], []))

            def field(name):
                return ast.Attribute(self._reference(items), name, ast.Load())

            work = [ast.Assign([self.target(item)], field("car"))]
            if operation == "for_each":
                self._statement(callback, work, _EFFECT)
                result = ast.Constant(None)
            elif buffer is not None:
                result = self._buffered_map(buffer, out, work)
            elif folding:
                self._bind(seed, callback, work)
                result = self._reference(seed)
            else:
                results = self._temporary("_Z_results")
                last = self._temporary("_Z_last")
                dummy = _call(self._runtime(_PAIRS, "Pair"), ast.Constant(None), self._literal(()))
                out.append(ast.Assign([self.target(results), self.target(last)], dummy))
                value = self._expression(callback, work)
                work.append(self._link_pair(last, value, self._literal(())))
                result = ast.Attribute(self._reference(results), "cdr", ast.Load())
            work.append(ast.Assign([self.target(items)], field("cdr")))
            test = ast.Compare(field("__class__"), [ast.Is()], [self._runtime(_PAIRS, "Pair")])
            out.append(ast.While(test, work, []))
            out.append(ast.Return(result))

        loop = self._temporary("_Z_" + operation)
        function = self._function(parameters, None, None, None, body)
        self.pending.append(self._at(self._named(function, loop), node))
        return _call(self._reference(loop), fallback.func, *fallback.args)

    def _pair_check(self, argument, checks, value, pair, *, negate=False):
        """Record where an exact receiver check can be shared in this branch."""
        if self.scope.pair_checks and type(argument) is ir.LocalRef:
            uses = self.scope.pair_checks.get(argument.variable)
            if uses is not None:
                uses.append((checks, len(checks), negate))
        kind = _call(self._runtime("builtins", "type"), value)
        checks.append(ast.Compare(kind, [ast.IsNot() if negate else ast.Is()], [pair]))

    def _pair_call(self, node, fallback):
        """Specialize a recognized pair procedure while guarding its live binding."""
        op = node.pair_op
        pair = self._runtime(_PAIRS, "Pair")
        proc = self._temporary("pair_proc")
        bound = ast.NamedExpr(self.target(proc), fallback.func)
        fallback.func = self._reference(proc)
        expected = self._runtime(_PAIRS, op)
        if op == "cons":
            # Select the constructor before either operand can change the binding.
            test = ast.Compare(bound, [ast.Is()], [expected])
            return ast.Call(ast.IfExp(test, pair, fallback.func), fallback.args, [])

        value = fallback.args[0]
        argument = node.arguments[0]
        checks = []
        if (type(argument) is not ir.LocalRef
                or argument.variable.boxed or argument.variable.assigned):
            # Evaluate the operator and operand exactly once, in that order,
            # even if the operator has changed or the receiver is invalid.
            receiver = self._temporary("pair_value")
            capture = ast.NamedExpr(self.target(receiver), value)
            checks.append(ast.Tuple([bound, capture], ast.Load()))
            value = fallback.args[0] = self._reference(receiver)
            bound = fallback.func
        checks.append(ast.Compare(bound, [ast.Is()], [expected]))
        if op == "pair_q":
            result = _call(self._runtime("builtins", "isinstance"), value, pair)
        elif op == "null_q":
            # Mirror null_q, including equality with () for host objects.
            terms = []
            self._pair_check(argument, terms, value, pair, negate=True)
            terms.append(ast.Compare(value, [ast.Eq()], [ast.Tuple([], ast.Load())]))
            result = ast.BoolOp(ast.And(), terms)
        else:
            # Selectors compose from right to left. Check each receiver before
            # reading its slot. Subclasses and bad inputs use the checked call.
            result = value
            for index, step in enumerate(reversed(op[1:-1])):
                receiver = result
                if index:
                    inner = self._temporary("pair_inner")
                    receiver = ast.NamedExpr(self.target(inner), result)
                    result = self._reference(inner)
                self._pair_check(None if index else argument, checks, receiver, pair)
                result = ast.Attribute(result, "car" if step == "a" else "cdr", ast.Load())
        test = checks[0] if len(checks) == 1 else ast.BoolOp(ast.And(), checks)
        return ast.IfExp(test, result, fallback)

    def _vector_access(self, node, arguments, fallback, *, effect):
        """Guard native access, retaining the checked call for every other case.

        Keep the cheap path for repeatable operands. For computed operands,
        capture the procedure and all arguments in call evaluation order,
        before checking any of them. Both branches use those same values.
        """
        tag, operation = node.vector_access
        # In a value position, keep the procedure's unspecified result and
        # any tail-call behavior, rather than synthesizing a setter expression.
        if operation == "set" and not effect:
            return fallback
        repeatable = all(
            (type(arg) is ir.LocalRef and not arg.variable.assigned
             and not arg.variable.boxed)
            or (type(arg) is ir.Const and arg.literal_builder is None
                and type(arg.value) in (int, float, bool))
            for arg in node.arguments
        ) and type(node.arguments[0]) is ir.LocalRef
        # Do not keep new operand temporaries in module globals (where a
        # reentrant evaluation could overwrite them), or change source-level
        # debugging's handling of computed expressions.
        if not repeatable and (self.scope.parent is None or self.debug_names):
            return fallback
        # Complex storage interleaves two scalar components; use the checked
        # runtime for reads and writes until there is a dedicated fast path.
        if tag.startswith("c") and operation != "length":
            return fallback

        if operation != "length":
            index_node = node.arguments[1]
            literal_index = type(index_node) is ir.Const and index_node.literal_builder is None
            if literal_index and (
                type(index_node.value) is not int or index_node.value < 0
            ):
                return fallback

        proc = self._temporary("vector_proc")
        bound = ast.NamedExpr(self.target(proc), fallback.func)
        fallback.func = self._reference(proc)
        captures = []
        if not repeatable:
            captures.append(bound)
            captured = []
            for stem, argument in zip(("vector_receiver", "vector_index", "vector_value"), arguments):
                temporary = self._temporary(stem)
                captures.append(ast.NamedExpr(self.target(temporary), argument))
                captured.append(self._reference(temporary))
            arguments = fallback.args = captured
            bound = self._reference(proc)

        vector = arguments[0]
        type_fn = self._runtime("builtins", "type")
        len_fn = self._runtime("builtins", "len")

        def exact(value, cls):
            return ast.Compare(_call(type_fn, value), [ast.Is()], [cls])

        if tag in ("vector", "u8"):
            cls = self._runtime("builtins", "list" if tag == "vector" else "bytearray")
            checks = [exact(vector, cls)]
            data = vector
        else:
            cls = self._runtime(_NUMERIC_VECTORS, "NumericVector")
            descriptor = self._constant(
                _constant_name("vector_kind", tag),
                lambda: ast.Subscript(_python(_NUMERIC_VECTORS, ("_TYPES",)),
                                      ast.Constant(tag), ast.Load()),
            )
            checks = [
                exact(vector, cls),
                ast.Compare(ast.Attribute(vector, "kind", ast.Load()), [ast.Is()], [descriptor]),
            ]
            data = ast.Attribute(vector, "_data", ast.Load())

        if operation == "length":
            result = _call(len_fn, data)
            if tag.startswith("c"):
                result = ast.BinOp(result, ast.FloorDiv(), ast.Constant(2))
        else:
            index = arguments[1]
            facts = loop_analysis.scalar_facts(index_node, self.nonnegative_indices)
            if facts is None or facts.kind is not int:
                checks.append(exact(index, self._runtime("builtins", "int")))
            if facts is None or not facts.fits(0):
                checks.append(ast.Compare(index, [ast.GtE()], [ast.Constant(0)]))
            if tag == "vector":
                # Preserve the checked procedure's range error (including
                # subclasses with their own length/index behavior via fallback).
                checks.append(ast.Compare(index, [ast.Lt()], [_call(len_fn, data)]))
            if operation == "ref":
                result = ast.Subscript(data, index, ast.Load())
            else:
                value = arguments[2]
                facts = loop_analysis.scalar_facts(node.arguments[2], self.nonnegative_indices)
                if tag.startswith("f"):
                    if facts is None or facts.kind is not float:
                        checks.append(exact(value, self._runtime("builtins", "float")))
                elif tag != "vector":
                    from ocotillo.runtime.srfi160_runtime import _INTEGER_RANGES

                    low, high = _INTEGER_RANGES[tag]
                    if facts is None or facts.kind is not int:
                        checks.append(exact(value, self._runtime("builtins", "int")))
                    if facts is None or not facts.fits(low, high):
                        checks.append(ast.Compare(ast.Constant(low), [ast.LtE(), ast.Lt()],
                                                  [value, ast.Constant(high)]))
                result = ast.Assign([ast.Subscript(data, index, ast.Store())], value)

        if tag == "vector":
            procedure = self._runtime(_PAIRS, {
                "ref": "vector_ref", "set": "vector_set_bang", "length": "vector_length",
            }[operation])
        else:
            key = {"ref": "@vector-ref", "set": "@vector-set!", "length": "@vector-length"}[operation]
            procedure = self._constant(
                _constant_name("vector_procedure", f"{tag}_{operation}"),
                lambda: ast.Subscript(
                    ast.Subscript(_python(_NUMERIC_VECTORS, ("_SCALAR_OPERATIONS",)),
                                  ast.Constant(tag), ast.Load()),
                    ast.Constant(key), ast.Load()),
            )
        # Read the actual procedure first, just as an ordinary call would.
        # Rebinding it in Scheme or loading a different library must stay
        # visible even after this function was compiled.
        checks.insert(0, ast.Compare(bound, [ast.Is()], [procedure]))
        if captures and operation != "set":
            # A nonempty tuple is true regardless of the captured values.
            # It evaluates every operand before any short-circuiting guard
            # and keeps the captures inside the original expression context.
            checks.insert(0, ast.Tuple(captures, ast.Load()))
        test = ast.BoolOp(ast.And(), checks)
        if operation == "set":
            write = ast.If(test, [result], [ast.Expr(fallback)])
            if captures:
                # Effect-position writes can capture into local statements
                # without constructing a tuple in their guard expression.
                return [ast.Assign([capture.target], capture.value) for capture in captures] + [write]
            return write
        return ast.IfExp(test, result, fallback)

    def _case_test(self, node):
        """Whether the key is `eqv?` to one of the labels.

        A symbol or boolean is `eqv?` only to itself. An `int` key equals an
        exact integer label when `==` says so, and likewise a `float` key and
        an inexact label. `bool` is a class of its own, so `#t` never passes
        for 1. Every other pairing asks `eqv?`.
        """
        tests = []
        for label in node.data:
            key = self._local(node.variable)
            kind = label.__class__
            if kind is Symbol or kind is bool:
                tests.append(ast.Compare(key, [ast.Is()], [self._literal(label)]))
                continue
            eqv = _call(
                self._runtime("ocotillo.runtime.base_runtime", "eqv_q"),
                key,
                self._literal(label),
            )
            if kind is int or (kind is float and label != 0 and math.isfinite(label)):
                tests.append(
                    ast.IfExp(
                        ast.Compare(
                            ast.Attribute(self._local(node.variable), "__class__", ast.Load()),
                            [ast.Is()],
                            [_load(kind.__name__)],
                        ),
                        ast.Compare(
                            self._local(node.variable), [ast.Eq()], [self._literal(label)]
                        ),
                        eqv,
                    )
                )
            else:
                tests.append(eqv)
        if len(tests) == 1:
            return tests[0]
        return ast.BoolOp(ast.Or(), tests)

    # -- Sequences and bindings in an expression ----------------------------

    def _bind_item(self, variable, value, items):
        if value.__class__ is ir.Lambda:
            # A definition has no effect until it's used, so it can go before
            # the statement this expression is part of.
            self.pending.append(self._procedure(value, variable))
        else:
            value = self.emit(value)
            items.append(ast.NamedExpr(self.target(variable), value))

    def _items(self, node, items):
        """Add the expressions of `node` to `items`, the last one for its value.

        The bindings and sequences in a sequence's last position join it, so
        nested `let` and `begin` forms make one flat tuple.
        """
        kind = node.__class__
        if kind is ir.Seq:
            for item in node.items[:-1]:
                self._items(item, items)
            self._items(node.items[-1], items)
        elif kind is ir.Let:
            for variable, value in zip(node.variables, node.values):
                self.scope.own(variable)
                self._bind_item(variable, value, items)
            self._items(node.body, items)
        elif kind is ir.Scope:
            for variable in node.variables:
                self.scope.own(variable)
            for variable, item in node.items[:-1]:
                if variable is None:
                    self._items(item, items)
                else:
                    self._bind_item(variable, item, items)
            variable, item = node.items[-1]
            if variable is None:
                self._items(item, items)
            else:
                self._bind_item(variable, item, items)
                items.append(ast.Constant(None))
        else:
            items.append(self.emit(node))

    def _sequence(self, node):
        items = []
        self._items(node, items)
        return _last(items)

    def _define(self, node):
        value = self.emit(node.value)
        items = [ast.NamedExpr(self._global_target(node.name), value)]
        if node.forget:
            items.append(self._forget(node.name))
        if node.publish:
            items.append(self._publish(None))
        return _last(items)

    def _forget(self, name):
        return _call(
            _python(_EXPAND, ("forget_macro",)), self._globals(), ast.Constant(name)
        )

    def _define_syntax(self, node):
        if node.transformer is not None:
            call = _call(
                _python(_EXPAND, ("define_transformer",)),
                self._globals(),
                ast.Constant(node.name),
                self.emit(node.transformer),
            )
        else:
            call = _call(
                _python(_EXPAND, ("define_syntax",)),
                self._globals(),
                ast.Constant(node.name),
                _data(node.rules, self._literal),
            )
        # What kind of macro it is, where it isn't the plain kind.
        call.keywords = [
            ast.keyword(option, ast.Constant(True))
            for option in ("identifier", "parameter")
            if getattr(node, option)
        ]
        if node.env is not None and node.env is not self.module:
            call.keywords.append(ast.keyword("env", self._syntax_env(node.env)))
        return call

    def _define_alias(self, node):
        return _call(
            _python(_EXPAND, ("install_alias",)),
            self._globals(), ast.Constant(node.name), self._literal(node.target),
            self._syntax_env(node.env),
        )

    def _import(self, node):
        return _call(
            _python(_MODULE, ("install_import",)),
            self._globals(),
            *(_data(spec) for spec in node.specs),
        )

    def _exports(self, node):
        call = _call(
            _python(_MODULE, ("install_library_exports",)),
            self._globals(),
            _data(node.specs),
        )
        if node.assigned:
            call.args.append(_data(node.assigned))
        return call

    # -- Statements ---------------------------------------------------------

    def _statement(self, node, out, tail):
        """Add the statements of `node` to `out`. `tail` says where its value goes."""
        kind = node.__class__
        if kind is ir.Seq:
            for item in node.items[:-1]:
                self._statement(item, out, _EFFECT)
            self._statement(node.items[-1], out, tail)
        elif kind is ir.Let:
            self._let_statement(node, out, tail)
        elif kind is ir.Scope:
            for variable in node.variables:
                self.scope.own(variable)
            for variable, item in node.items[:-1]:
                if variable is None:
                    self._statement(item, out, _EFFECT)
                else:
                    self._bind(variable, item, out)
            variable, item = node.items[-1]
            if variable is None:
                self._statement(item, out, tail)
            else:
                self._bind(variable, item, out)
                tail.value(ast.Constant(None), out)
        elif kind is ir.If:
            self._if_statement(node, out, tail)
        elif kind is ir.NamedLet and node.loop:
            self._loop(node, out, tail)
        elif kind is ir.Call and node.continues is not None:
            tail.again(self, node, out)
        elif kind is ir.Call and type(tail) is _SelfTail and node.tail and tail.matches(node):
            tail.again(self, node, out)
        elif (kind is ir.Call and type(tail) is _SelfTail and node.pair_op == "cons"
              and not node.tail and type(node.arguments[1]) is ir.Call
              and tail.matches(node.arguments[1])):
            tail.cons_step(self, node, out)
        elif (tail is _EFFECT and kind is ir.Call and node.vector_access is not None
                and node.vector_access[1] == "set"):
            expression = self._call_node(node, effect=True)
            self.flush(out)
            if type(expression) is list:
                out.extend(self._at(statement, node) for statement in expression)
            elif type(expression) is ast.If:
                out.append(self._at(expression, node))
            else:
                tail.value(self._at(expression, node), out)
        elif tail is _EFFECT and kind is ir.SetLocal and not node.variable.boxed:
            value = self._expression(node.value, out)
            out.append(self._at(ast.Assign([self.target(node.variable)], value), node))
        elif (
            tail is _EFFECT
            and kind is ir.SetGlobal
            and node.module is None
            and not node.publish
        ):
            value = self._expression(node.value, out)
            out.append(self._at(ast.Assign([self._global_target(node.name)], value), node))
        else:
            tail.value(self._expression(node, out), out)

    def _let_statement(self, node, out, tail):
        if self.factories and self.scope.parent is not None:
            plan = loop_analysis.inline_accumulator(node, self.factories, self.native_numbers)
            if plan is not None:
                alias, state, initial, body = plan
                self.scope.own(state)
                self.scope.name(alias)
                guard = ast.Compare(self.emit(node.values[0].function), [ast.Is()], [_load(alias)])
                fast = [ast.Assign([self.target(state)], self._literal(initial))]
                saved = self.native_numbers
                self.native_numbers = saved | {state}
                try:
                    self._statement(body, fast, tail)
                finally:
                    self.native_numbers = saved
                slow = []
                out.append(ast.If(guard, fast, slow))
                out = slow

        private = None
        if (not self.debug_names and self.scope.parent is not None
                and not getattr(self.module, "cooperative", False)):
            private = loop_analysis.private_map(node)
        for variable, value in zip(node.variables, node.values):
            self.scope.own(variable)
            if private and variable is node.variables[-1]:
                producer, consumer = value, node.body.items[0]
                mapper, visitor = private
                mapped = self._call_node(producer, buffer=mapper)
                self.flush(out)
                out.append(self._at(ast.Assign([self.target(variable)], mapped), producer))
                visit = self._call_node(consumer, buffer=visitor)
                self.flush(out)
                out.append(self._at(ast.Expr(visit), consumer))
                self._statement(ir.Seq(node.body.items[1:]), out, tail)
                return
            self._bind(variable, value, out)
        self._statement(node.body, out, tail)

    def _compose(self, variable, call, plan, out):
        """Guard the factory once and the numeric domain once per invocation."""
        alias, value, doc, stages = plan
        self.scope.name(alias)
        factory = self._temporary("_Z_compose")
        load = ast.NamedExpr(self.target(factory), self.emit(call.function))
        same = ast.Compare(load, [ast.Is()], [_load(alias)])

        def body(work):
            # Store each intermediate once, even if the next stage uses
            # its argument repeatedly or ignores it altogether.
            fast, checked = [], []
            saved = self.native_numbers
            self.native_numbers = saved | {value}
            try:
                for i, stage in enumerate(stages):
                    for branch, emit in ((fast, self.emit), (checked, self._checked_tree)):
                        result = emit(stage)
                        if i == len(stages) - 1:
                            branch.append(ast.Return(result))
                        else:
                            branch.append(ast.Assign([self.target(value)], result))
            finally:
                self.native_numbers = saved
            work.append(ast.If(self._numeric_guard([self._reference(value)]), fast, checked))

        fused = self._function([value], None, None, doc, body)
        # Match the original trampoline's positional-only call contract.
        fused.args.posonlyargs, fused.args.args = fused.args.args, []
        fallback = _call(self._reference(factory), *map(self.emit, call.arguments))
        slow = []
        self.flush(slow)
        slow.append(ast.Assign([self.target(variable)], fallback))
        out.append(self._at(ast.If(same, [self._named(fused, variable)], slow), call))

    def _bind(self, variable, value, out):
        if value.__class__ is ir.Lambda:
            out.append(self._procedure(value, variable))
        elif (self.factories and self.scope.parent is not None and type(value) is ir.Call
              and (plan := loop_analysis.integer_composition(value, self.factories))):
            self._compose(variable, value, plan, out)
        else:
            value = self._expression(value, out)
            out.append(_like(ast.Assign([self.target(variable)], value), value))

    def _if_statement(self, node, out, tail):
        test = node.test
        if test.__class__ is ir.Const:
            self._statement(node.alternate if test.value is False else node.consequent, out, tail)
            return
        variable = self._pair_local(test)
        if variable is not None:
            self.scope.pair_checks[variable] = []
        condition = self._test(test)
        self.flush(out)
        body = []
        self._statement(node.consequent, body, tail)
        if variable is not None and test.pair_op == "pair_q":
            # Leave non-pair leaves alone during a tree walk.
            self._share_pair_checks(variable, body, 0)
        orelse = []
        self._statement(node.alternate, orelse, tail)
        if variable is not None and test.pair_op == "null_q":
            # null? already checks the exact type. Save it before the test
            # so the flag is initialized even if null? has been rebound.
            self._share_pair_checks(variable, out, len(out))
        if not tail.falls:
            # Every path of the consequent leaves, so the alternate needs no `else`.
            out.append(self._at(ast.If(condition, body, []), node))
            out.extend(orelse)
        elif body:
            out.append(self._at(ast.If(condition, body, orelse), node))
        elif orelse:
            if condition.__class__ is ast.Compare and condition.ops[0].__class__ is ast.IsNot:
                condition.ops[0] = ast.Is()
            else:
                condition = ast.UnaryOp(ast.Not(), condition)
            out.append(self._at(ast.If(condition, orelse, []), node))
        else:
            if not test.boolean and type(condition) is ast.Compare:
                condition = condition.left
            _EFFECT.value(condition, out)

    def _pair_local(self, test):
        """Find a stable receiver of a pair predicate in this function."""
        if (type(test) is not ir.Call or test.pair_op not in ("pair_q", "null_q")
                or type(test.arguments[0]) is not ir.LocalRef
                or self.scope.parent is None or self.debug_names):
            return None
        variable = test.arguments[0].variable
        if (variable.references < 3 or variable.owner is not self.scope
                or variable.assigned or variable.boxed
                or variable in self.scope.pair_checks):
            return None
        return variable

    def _share_pair_checks(self, variable, out, position):
        """Replace repeated exact-type checks when at least two selectors use them."""
        uses = self.scope.pair_checks.pop(variable)
        if sum(not negate for _, _, negate in uses) < 2:
            return
        # A true pair? includes subclasses, and a false null? includes atoms.
        # Share only the exact type check, never the predicate result or fields.
        flag = self._temporary("is_pair")
        kind = _call(self._runtime("builtins", "type"), self._local(variable))
        exact = ast.Compare(kind, [ast.Is()], [self._runtime(_PAIRS, "Pair")])
        out.insert(position, ast.Assign([self.target(flag)], exact))
        for checks, index, negate in uses:
            value = self._reference(flag)
            checks[index] = ast.UnaryOp(ast.Not(), value) if negate else value

    # -- Procedures and loops -----------------------------------------------

    def _function(self, parameters, rest, keywords, doc, body, first=None):
        """A `def` with a scope of its own. `body(out)` adds its statements."""
        scope = self._scope(self.scope)
        saved = self.scope, self.pending, self.depth
        self.scope, self.pending, self.depth = scope, [], 0
        try:
            statements = []
            if doc is not None:
                statements.append(ast.Expr(ast.Constant(doc)))
                scope.documented = True
            positional = []
            if first is not None:
                scope.own(first)
                positional.append(self._argument(first))
            for variable in parameters:
                scope.own(variable)
                positional.append(self._argument(variable))
            vararg = None
            if rest is not None:
                # Python collects the extra arguments in a tuple. Scheme's
                # rest parameter is a list.
                scope.own(rest)
                vararg = self._argument(rest)
                statements.append(
                    ast.Assign(
                        [self.target(rest)],
                        _call(self._runtime(_PAIRS, "py_to_list"), self._reference(rest)),
                    )
                )
            keyword_only = []
            for variable in keywords or ():
                scope.own(variable)
                keyword_only.append(self._argument(variable))
            body(statements)
        finally:
            self.scope, self.pending, self.depth = saved
        function = ast.FunctionDef(
            name=None,
            args=ast.arguments(
                posonlyargs=[],
                args=positional,
                vararg=vararg,
                kwonlyargs=keyword_only,
                kw_defaults=[ast.Constant(False) for _ in keyword_only],
                kwarg=None,
                defaults=[],
            ),
            body=statements,
            decorator_list=[],
            returns=None,
            type_comment=None,
            type_params=[],
        )
        scope.function = function
        return function

    def _named(self, function, target):
        if target.__class__ is str:
            function.name = target
        else:
            self.fixups.append((function, "name", target))
        return function

    def _procedure(self, node, target):
        """The `def` of a procedure, as the variable or the module variable `target`."""
        tail = None
        if node.simple and node.rest is None and node.keywords is None and not self.debug_names:
            tail = _SelfTail(node, target)

        # A closure that forwards its result to an immutable parameter of
        # an enclosing procedure can select the calling convention once.
        callback = None
        call = node.body
        if (tail is not None and type(call) is ir.Call and call.tail
                and call.keywords is None and type(call.function) is ir.LocalRef):
            variable = call.function.variable
            if (not variable.assigned and variable.home is not node
                    and type(variable.home) is ir.Lambda and variable in variable.home.parameters):
                callback = ir.Variable("_Z_callback")

        # A common record wrapper simply forwards its arguments to an
        # earlier leaf. Keep the bare Python call while the binding matches.
        # Never depend on a build-time object surviving source replay.
        forward = (tail is not None and isinstance(target, str) and type(call) is ir.Call
                   and call.tail and call.keywords is None and type(call.function) is ir.GlobalRef
                   and call.function.module is None and call.function.name != target
                   and not getattr(self.module, "cooperative", False)
                   and call.function.name in self.module.defined
                   and callable(self.module.globals.get(call.function.name))
                   and not control_runtime.has_tail_entry(self.module.globals[call.function.name])
                   and all(type(arg) in (ir.LocalRef, ir.Const) for arg in call.arguments))

        def body(out):
            if forward:
                operator = self.emit(call.function)
                args = [self.emit(arg) for arg in call.arguments]
                out.append(ast.Assign([_store("_Z_fn")], operator))
                same = ast.Compare(_load("_Z_fn"), [ast.Is()], [_load("_Z_leaf")])
                out.append(ast.Return(ast.IfExp(same, _call(_load("_Z_fn"), *args),
                                               _call(_load("_Z_miss"), _load("_Z_fn"), *args))))
            elif callback is not None:
                self.scope.own(callback)
                direct = ir.Call(ir.LocalRef(callback), call.arguments)
                direct.pos = call.pos
                self._statement(direct, out, _RETURN)
                # The selected callback can itself construct a pending call.
                self.uses_tail = True
            elif tail is None:
                self._statement(node.body, out, _RETURN)
            else:
                tail.body(self, out)

        saved = self.tail_ok, self.uses_tail
        self.tail_ok, self.uses_tail = True, False
        try:
            function = self._function(
                node.parameters, node.rest, node.keywords, node.doc, body,
            )
            uses_tail = self.uses_tail
        finally:
            self.tail_ok, self.uses_tail = saved
        if forward:
            function.args.kwonlyargs.extend([ast.arg("_Z_leaf"), ast.arg("_Z_miss")])
            function.args.kw_defaults.extend([
                _call(self._runtime(_CONTROL, "leaf_target"), self._globals(),
                      ast.Constant(call.function.name)),
                self._runtime(_CONTROL, "call_replacement"),
            ])
            function.decorator_list.append(self._runtime(_CONTROL, "guarded_leaf"))
        if callback is not None:
            select = self._runtime(_CONTROL, "callback_target")
            function.args.kwonlyargs.append(self._argument(callback))
            function.args.kw_defaults.append(_call(select, self.emit(call.function)))
        if tail is not None and tail.self_ref is not None:
            # The decorator fills this private default with a weak reference
            # to the procedure, including its trampoline when it has one.
            function.args.kwonlyargs.append(self._argument(tail.self_ref))
            function.args.kw_defaults.append(ast.Constant(None))
            decorator = "self_trampolined" if uses_tail else "self_bound"
            function.decorator_list.append(self._runtime(_CONTROL, decorator))
        elif uses_tail:
            # The body can return a pending tail call.
            decorator = "keyword_trampolined" if node.keywords else "trampolined"
            function.decorator_list.append(self._runtime(_CONTROL, decorator))
        return self._at(self._named(function, target), node)

    def _lambda(self, node):
        variable = self._temporary(node.name or "lambda_")
        self.pending.append(self._procedure(node, variable))
        return self._reference(variable)

    def _while(self, node, statements):
        if statements and statements[-1].__class__ is ast.Continue:
            del statements[-1]
        return self._at(ast.While(ast.Constant(True), statements or [ast.Pass()], []), node)

    def _loop_updates(self, loop, call, out, *, skip=None):
        """Evaluate the next iteration's arguments before changing any locals."""
        targets = []
        values = []
        for parameter, argument in zip(loop.parameters, call.arguments):
            if parameter is skip:
                continue
            if (argument.__class__ is ir.LocalRef and argument.variable is parameter
                    and not parameter.assigned):
                continue
            targets.append(self.target(parameter))
            values.append(self.emit(argument))
        self.flush(out)
        if len(targets) == 1:
            out.append(_like(ast.Assign(targets, values[0]), values[0]))
        elif targets:
            # The new values are computed before any variable changes.
            out.append(
                _like(
                    ast.Assign(
                        [ast.Tuple(targets, ast.Store())], ast.Tuple(values, ast.Load())
                    ),
                    values[0],
                )
            )

    def _counted_loop(self, node, plan, out, tail):
        """Version a unit-step loop, sharing the emitted work between paths.

        No vector or procedure binding is inspected/hoisted at loop entry;
        their checks are still made at each access. Only the exact-integer
        bound and the proven counter permit a native Python range.
        """
        counter = plan.counter
        bound = self.emit(plan.bound)
        type_fn = self._runtime("builtins", "type")
        guard = ast.BoolOp(ast.And(), [
            ast.Compare(_call(type_fn, bound), [ast.Is()], [self._runtime("builtins", "int")]),
            ast.Compare(bound, [ast.GtE()], [self._local(counter)]),
        ])
        # Both paths execute the same effects and simultaneous non-counter
        # updates. Reuse the AST nodes so lexical bindings and fixups are
        # emitted only once (including those in nested scopes).
        work = []
        # Do not version another loop in this duplicated work. Otherwise
        # nested versions could multiply the generated bytecode exponentially.
        saved = self.versioning_loop
        self.versioning_loop = True
        try:
            self._statement(plan.work, work, _CountedStep(node, counter))
        finally:
            self.versioning_loop = saved
        native = self._at(ast.For(
            self.target(counter),
            _call(self._runtime("builtins", "range"), self._local(counter), bound),
            work or [ast.Pass()], [],
        ), node)
        # A named let's final counter is the bound, including an empty range.
        finish = self._at(ast.Assign([self.target(counter)], bound), node)
        # Preserve the original comparison and its numeric domain on a miss.
        condition = self._test(node.body.test)
        self.flush(out)
        if not plan.test_continues:
            condition = ast.UnaryOp(ast.Not(), condition)
        advance = self._at(ast.Assign(
            [self.target(counter)],
            ast.BinOp(self._local(counter), ast.Add(), ast.Constant(1)),
        ), node)
        fallback = self._at(ast.While(condition, [*work, advance], []), node)
        out.append(self._at(ast.If(guard, [native, finish], [fallback]), node))
        self._statement(plan.result, out, tail)

    def _validate_loop_test(self, loop, out):
        # The first comparison always runs, even for an empty range. Hoist
        # just its stable local bound. This gives no new facts about uses
        # elsewhere (equality can accept complex values, for example).
        if type(loop.body) is not ir.If or self.debug_names:
            return None
        test = loop.body.test
        if (type(test) is not ir.Primitive or test.operator not in _COMPARISONS
                or len(test.arguments) != 2 or not all(type(a) is ir.LocalRef for a in test.arguments)):
            return None
        first, second = (a.variable for a in test.arguments)
        bound = second if first in self.native_numbers else first
        if (bound.assigned or bound.boxed or bound in loop.parameters
                or bound in self.native_numbers
                or (first not in self.native_numbers and second not in self.native_numbers)):
            return None
        check = "check_number" if test.operator == "==" else "check_real"
        fn = self._runtime("ocotillo.runtime.arithmetic", check)
        who = "=" if test.operator == "==" else test.operator
        out.append(self._at(ast.Expr(_call(fn, self._local(bound), ast.Constant(who))), test))
        return test

    def _loop_body(self, node, out, tail):
        """Emit a simple loop after its initial values have been bound."""
        saved = self.nonnegative_indices
        # A source-level debugging session can modify locals via the Python
        # debugger. Keep its ordinary loop and per-access index checks.
        inductions = (frozenset() if self.debug_names else
                      loop_analysis.nonnegative_inductions(node))
        self.nonnegative_indices = saved | inductions
        previous = self.native_numbers
        saved_test = self.validated_test
        if not self.debug_names:
            self.native_numbers = loop_analysis.numeric_inductions(node, previous)
        self.depth += 1
        try:
            plan = (None if self.versioning_loop else
                    loop_analysis.counted_vector_loop(node, inductions))
            if plan is not None:
                self._counted_loop(node, plan, out, tail)
            else:
                self.validated_test = self._validate_loop_test(node, out)
                work = []
                self._statement(node.body, work, _LoopTail(node, tail))
                out.append(self._while(node, work))
                tail.after(out)
        finally:
            self.nonnegative_indices = saved
            self.native_numbers = previous
            self.validated_test = saved_test
            self.depth -= 1

    def _loop(self, node, out, tail):
        """A loop whose value goes to `tail`: a `while` here where that works."""
        tail_ok = self.tail_ok and node.tail
        if not node.simple or self.depth >= _MAX_LOOP_DEPTH:
            values = [self.emit(value) for value in node.values]
            make = self._loop_function if node.simple else self._step_function
            value = self._at(make(node, values, tail_ok), node)
            self.flush(out)
            tail.value(value, out)
            return
        for variable, value in zip(node.parameters, node.values):
            self.scope.own(variable)
            self._bind(variable, value, out)
        saved = self.tail_ok
        self.tail_ok = tail_ok
        try:
            self._loop_body(node, out, tail)
        finally:
            self.tail_ok = saved

    def _loop_function(self, node, values, tail_ok=False):
        """A call of a function that has the loop's `while` in it."""
        saved = self.tail_ok
        self.tail_ok = tail_ok
        try:
            function = self._function(
                node.parameters, None, None, None,
                lambda out: self._loop_body(node, out, _RETURN),
            )
        finally:
            self.tail_ok = saved
        variable = self._temporary(node.name)
        self.pending.append(self._at(self._named(function, variable), node))
        return _call(self._reference(variable), *values)

    def _step_function(self, node, values, tail_ok=False):
        """A loop whose iterations are calls, so that each has its own variables."""
        saved = self.tail_ok
        self.tail_ok = tail_ok
        try:
            function = self._function(
                node.parameters, None, None, None,
                lambda out: self._statement(node.body, out, _Step(node)),
            )
        finally:
            self.tail_ok = saved
        variable = self._temporary(node.name)
        self.pending.append(self._at(self._named(function, variable), node))
        return _call(self._runtime(_CONTROL, "run_do"), self._reference(variable), *values)

    def _named_let(self, node):
        values = [self.emit(value) for value in node.values]
        if node.loop:
            make = self._loop_function if node.simple else self._step_function
            return make(node, values)
        # The tag is the procedure, in a cell that the procedure gets as its
        # first argument (see `named_let_procedure`).
        tag = node.tag
        tag.boxed = True
        tag.cell = ir.Variable(tag.name)

        def body(out):
            if node.simple and not tag.assigned and not self.debug_names:
                _SelfTail(node, tag).body(self, out)
            else:
                self._statement(node.body, out, _RETURN)

        saved = self.tail_ok, self.uses_tail
        self.tail_ok, self.uses_tail = True, False
        try:
            function = self._function(
                node.parameters, None, None, None, body, first=tag.cell,
            )
        finally:
            self.tail_ok, self.uses_tail = saved
        variable = self._temporary(node.name)
        self.pending.append(self._at(self._named(function, variable), node))
        procedure = _call(
            self._runtime(_CONTROL, "named_let_procedure"),
            self._reference(variable),
            ast.Constant(node.name),
            ast.Constant(None),
        )
        if node.tail and self.tail_ok:
            return self._tail_call(procedure, values)
        return _call(procedure, *values)


_EMIT = {
    ir.Const: Emitter._const,
    ir.SyntaxTemplate: Emitter._syntax_template,
    ir.Python: Emitter._python_literal,
    ir.LocalRef: Emitter._local_ref,
    ir.GlobalRef: Emitter._global_ref,
    ir.PyRef: Emitter._py_ref,
    ir.Attribute: Emitter._attribute,
    ir.SetLocal: Emitter._set_local,
    ir.SetGlobal: Emitter._set_global,
    ir.SetAttribute: Emitter._set_attribute,
    ir.If: Emitter._if,
    ir.Lambda: Emitter._lambda,
    ir.Call: Emitter._call_node,
    ir.MethodCall: Emitter._method_call,
    ir.Primitive: Emitter._primitive,
    ir.CaseTest: Emitter._case_test,
    ir.Seq: Emitter._sequence,
    ir.Let: Emitter._sequence,
    ir.Scope: Emitter._sequence,
    ir.NamedLet: Emitter._named_let,
    ir.Define: Emitter._define,
    ir.DefineSyntax: Emitter._define_syntax,
    ir.DefineAlias: Emitter._define_alias,
    ir.Import: Emitter._import,
    ir.Exports: Emitter._exports,
}

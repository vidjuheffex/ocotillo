"""Private persistent entries for trusted Scheme code.

Each Python invocation delimits capture. Opaque host frames cannot be resumed.
"""

import ast
import builtins
import operator
import sys
from dataclasses import dataclass
from types import FunctionType

from ocotillo import libraries
from ocotillo.lang import cps, python_cps_dynamic as dynamic, ir
from ocotillo.lang.cps_modules import CALLBACK_CONTAINERS, _select, scheme_eval, load, InteractionProcedure
from ocotillo.lang.emit import Emitter, NUMERIC_GLOBALS
from ocotillo.lang.expand import syntax_template
from ocotillo.lang.module import EXPORT_TABLE, Compiler, publish
from ocotillo.lang.read import SourceReader
from ocotillo.lang.syntax import ModuleEnv
from ocotillo.runtime import (
    arithmetic, base_runtime, control_runtime, cooperative, keywords, pairs, promises, records,
    ports, string_runtime, srfi1_runtime, srfi69_runtime as tables, srfi125_runtime as hash_tables,
)

_SEGMENT_DEPTH = 24


_DONE = object()


_BINARY = arithmetic.PRIMITIVES


_CAPTURE = object()


@dataclass(frozen=True, slots=True)
class _Wait:
    request: cooperative.Call
    target: object
    machine: object


def _raise(error):
    raise error


def _cooperate(step):
    """Park only the driver. The reusable Scheme continuation owns no generator."""
    machine = None
    while True:
        result = _drive(step, machine, allow_wait=True)
        if type(result) is not _Wait:
            return result
        machine = result.machine
        try:
            with dynamic.foreign_frame():
                value = yield result.request
        except Exception as exc:
            step = dynamic.signal(control_runtime._payload(exc))
        except BaseException as exc:
            step = _raise, (exc,)
        else:
            step = result.target, (value,)


_WAIT = object()


def _drive(step, machine=None, *, allow_wait=False):
    while True:
        fn, args = step
        if fn is _DONE:
            return args[0]
        if fn is dynamic.FAIL:
            raise args[0]
        try:
            if type(fn) is tuple:
                value, = args
                while type(fn) is tuple:
                    op, left, fn = fn
                    value = op(left, value)
                if fn is _DONE:
                    return value
                step = (fn, (value,)) if type(fn) is dynamic.Leave else fn(value)
            elif fn is _CAPTURE:
                receiver, k = args
                path = machine.path if machine else None
                # Tail calls share a return point. A suspended SRFI 158
                # caller lends its stack only while the receiver is active.
                if not isinstance(k, _Return):
                    k = _Return(k)
                saved = _Saved(k, path, control_runtime.running_stack(), dynamic.boundary())
                step = _invoke, (receiver, k, saved)
            elif fn is dynamic.EFFECT:
                if args[0] is _WAIT:
                    _, proc, target, operands = args
                    if allow_wait:
                        return _Wait(cooperative.request(proc, *operands), target, machine)
                    step = _foreign(proc, target, operands)
                    continue
                if machine is None:
                    machine = dynamic.Machine(_invoke)
                step = args[0](machine, *args[1:])
            elif type(fn) is dynamic.Leave:
                step = machine.leave(fn.target, args)
            else:
                step = fn(*args)
        except BaseException as exc:
            if not machine or not machine.path:
                raise
            if isinstance(exc, Exception) and not getattr(exc, control_runtime._DELIVERED, False):
                step = dynamic.signal(control_runtime._payload(exc))
            else:
                step = dynamic.jump(None, (dynamic.FAIL, (exc,)))


@dataclass(slots=True)
class Entry(cooperative.Resumable):
    start: object
    direct: object = None
    valid: object = None

    def resume_scheme(self, *args):
        return _cooperate((self.start, (0, _DONE, *args)))

    def __call__(self, *args):
        if (self.direct is not None and all(type(x) is int and x >= 0 for x in args)
                and (self.valid is None or self.valid())):
            try:
                return self.direct(*args)
            except RecursionError:
                # The proof excludes effects, mutable reads and callbacks.
                # Restart only this pure region under the stackless driver.
                pass
        return _drive(self.start(0, _DONE, *args))


class _KeywordEntry(Entry):
    """Normalize keywords only at the edge of a keyword procedure."""

    __slots__ = ("body", "names", "arity")
    __scheme_keyword_procedure__ = True

    def __init__(self, body, names, arity):
        self.body, self.names, self.arity = body, names, arity

        def positional(depth, k, *args):
            if len(args) != arity:
                raise TypeError(f"lambda/kw expected {arity} positional arguments")
            return body.start(depth, k, *args, *(False for _ in names))

        super().__init__(positional)

    def transfer(self, k, args, options):
        if len(args) != self.arity:
            raise TypeError(f"lambda/kw expected {self.arity} positional arguments")
        for key in options:
            if key not in self.names:
                raise TypeError(f"lambda/kw received unknown keyword {key!r}")
        return self.body.start, (0, k, *args, *(options.get(key, False) for key in self.names))

    def __call__(self, *args, **options):
        return _drive(self.transfer(_DONE, args, options))

    def resume_scheme(self, *args, **options):
        return _cooperate(self.transfer(_DONE, args, options))


def _invoke_keywords(fn, k, args, options, spellings=()):
    if isinstance(fn, _KeywordEntry):
        return fn.transfer(k, args, options)
    if spellings:
        fn = keywords.keyword_target(fn, spellings)
    call = control_runtime.keyword_tail(fn, *args, **options)
    return _invoke, (call.procedure, k, *call.args)


@dataclass(slots=True)
class _Return:
    target: object
    active: bool = True

    def __call__(self, value):
        self.active = False
        return self.target, (value,)


@dataclass(frozen=True, slots=True)
class _Saved(cooperative.Resumable):
    target: object
    path: cps.Extent | None
    stack: object
    boundary: object

    def check(self):
        if self.stack != control_runtime.running_stack():
            raise control_runtime.ContinuationError("continuation crossed a thread or task boundary")
        if dynamic.owner(self.boundary) is not dynamic.boundary():
            raise control_runtime.ContinuationError("continuation crossed a foreign boundary")

    def __call__(self, *values):
        if (self.target.active and self.stack == control_runtime.running_stack()
                and dynamic.can_unwind(self.boundary)):
            raise control_runtime.ContinuationInvoked(self, control_runtime.values(*values))
        if dynamic.owner(self.boundary) is not None:
            raise control_runtime.ContinuationError("continuation crossed a foreign boundary")
        self.check()
        value = values[0] if len(values) == 1 else control_runtime.values(*values)
        step = self.target, (value,)
        return _drive(dynamic.jump(self.path, step) if self.path else step)

    def resume_scheme(self, *values):
        self.check()
        step = self.target, (control_runtime.values(*values),)
        return _cooperate(dynamic.jump(self.path, step) if self.path else step)


@dataclass(frozen=True, slots=True)
class _Pending:
    operator: object
    operands: tuple
    parent: object

    def __call__(self, value):
        for left in reversed(self.operands):
            value = self.operator(left, value)
        return self.parent, (value,)


def _receive(consumer, k):
    def receive(result):
        items = result.items if isinstance(result, control_runtime.Values) else (result,)
        return _invoke, (consumer, k, *items)
    return receive


def _iterate(k, fn, procedure, first, *more):
    """Save immutable positions, never a consumed zip or a mutable result."""
    sources = (first, *more)
    lists = fn is base_runtime.map_ or fn is base_runtime.for_each
    strings = fn is string_runtime.string_map or fn is string_runtime.string_for_each
    collect = fn is base_runtime.map_ or fn is base_runtime.vector_map or fn is string_runtime.string_map
    if not lists:
        if strings:
            for source in sources:
                if not string_runtime.string_q(source):
                    raise TypeError("expected a string")
        else:
            for source in sources:
                pairs._require_vector(source, "vector-map" if collect else "vector-for-each")
        count = min(map(len, sources))

    def finish(prefix):
        if not collect:
            return k, (None,)
        if lists:
            return k, (pairs.reverse(prefix),)
        values = pairs.list_to_py(prefix)[0]
        values.reverse()
        if strings:
            values = string_runtime.MutableString("".join(values))
        return k, (values,)

    def visit(position, prefix):
        if lists:
            if any(type(tail) is tuple and not tail for tail in position):
                return finish(prefix)
            args = tuple(pairs.car(tail) for tail in position)
            following = tuple(tail.cdr for tail in position)
        else:
            if position == count:
                return finish(prefix)
            args = tuple(string_runtime.string_ref(x, position) if strings else x[position]
                         for x in sources)
            following = position + 1

        def resume(value):
            if strings and collect:
                value = string_runtime.char_text(value, "string-map")
            return visit(following, pairs.cons(value, prefix) if collect else prefix)

        return _invoke, (procedure, resume, *args)

    return visit(sources if lists else 0, ())


def _search(k, assoc, key, tail, same):
    if type(tail) is not pairs.Pair:
        return k, (False,)
    result = tail.car if assoc else tail

    def checked(match):
        if match is not False:
            return k, (result,)
        return _search, (k, assoc, key, tail.cdr, same)

    return _invoke, (same, checked, key, pairs.car(result))


def _with_port(k, port, proc):
    ports._require_port(port, "call-with-port")

    def returned(values):
        # Only a normal return closes the port. A jump may re-enter the body.
        port.close()
        return k, (values,)

    return _invoke, (proc, returned, port)


def _convert(fn, k, value):
    # Initializers in compile_module can install direct converters before
    # selection. Converters created in the graph must stay on this driver.
    if isinstance(fn, (Entry, _Saved, control_runtime.Parameter)) or id(fn) in _BY_ID:
        return _invoke, (fn, k, value)
    return _foreign(fn, k, (value,))


def _foreign(fn, k, args):
    # Runtime collection primitives may unwind a live escape. Arbitrary
    # Python frames remain opaque in both directions.
    raw = control_runtime.tail_entry(fn)
    native = (fn is hash_tables.hash_table_map_bang or fn is srfi1_runtime.fold
              or (isinstance(raw, FunctionType) and EXPORT_TABLE in raw.__globals__)
              or isinstance(fn, FunctionType) and getattr(fn, "_scheme_native_callback", False))
    try:
        with dynamic.foreign_frame(native=native):
            result = raw(*args)
    except control_runtime.ContinuationInvoked as signal:
        saved = signal.continuation
        if not isinstance(saved, _Saved) or saved.boundary is not dynamic.boundary():
            raise
        return dynamic.jump(saved.path, (saved.target, (signal.value,)))
    except Exception as exc:
        return dynamic.signal(control_runtime._payload(exc))
    if isinstance(result, control_runtime.TailCall):
        return _invoke, (result.procedure, k, *result.args)
    return k, (result,)


def _entries(k, entries, proc, seed=None, *, walk=False):
    # Retain the remaining traversal, never an already-consumed iterator.
    items = tuple(entries)

    def visit(index, acc):
        if index == len(items):
            return k, (None if walk else acc,)
        args = items[index] if walk else (*items[index], acc)
        return _invoke, (proc, lambda x: visit(index + 1, x), *args)

    return visit(0, seed)


def _table_traversal(k, proc, seed, table, *, walk=False):
    if not walk and hash_tables.hash_table_q(proc):
        proc, seed, table = seed, table, proc
    table = hash_tables._table(table)
    readers = []

    def before():
        reader = table.reading()
        reader.__enter__()
        readers.append(reader)

    def after():
        readers.pop().__exit__(None, None, None)

    def start(depth, target):
        return _entries(target, table.associations(), proc, seed, walk=walk)

    return dynamic.scope(dynamic.Wind(before, after), Entry(start), k)


def _force(node, k):
    node = node.root()
    if node.ready:
        return k, (node.payload,)

    def resume(result):
        return _force, (node.resolve(result), k)

    return _invoke, (node.payload, resume)


def _indirect_callback(fn, args):
    # Only the active driver needs this guard. Never traverse user data,
    # force a promise, or run a record accessor to decide how to call.
    if not any(isinstance(x, CALLBACK_CONTAINERS) for x in args):
        return False
    if hasattr(fn, "_scheme_cps_factory") or hasattr(fn, "_scheme_cps_entry"):
        return True
    if not hasattr(fn, "_scheme_cps_indirect"):
        from ocotillo.lang.cps_output import callback_body

        env = getattr(fn, "_scheme_raw", fn).__globals__
        fn._scheme_cps_indirect = callback_body(fn._scheme_cps_body, env)
    return fn._scheme_cps_indirect


def _invoke(fn, k, *args):
    if isinstance(fn, FunctionType) and getattr(fn, "_scheme_coroutine", False):
        try:
            return k, (fn(*args),)
        except control_runtime.ContinuationInvoked as signal:
            saved = signal.continuation
            if not isinstance(saved, _Saved) or saved.stack != control_runtime.running_stack():
                raise
            saved.check()
            return dynamic.jump(saved.path, (saved.target, (signal.value,)))
        except Exception as exc:
            return dynamic.signal(control_runtime._payload(exc))
    if fn is control_runtime.call_cc:
        receiver, = args
        return _CAPTURE, (receiver, k)
    if isinstance(fn, _Saved):
        if (fn.target.active and fn.stack == control_runtime.running_stack()
                and dynamic.can_unwind(fn.boundary)):
            raise control_runtime.ContinuationInvoked(fn, control_runtime.values(*args))
        if (fn.target.active and fn.stack != control_runtime.running_stack()
                and fn.stack in getattr(control_runtime._state, "callers", ())
                and dynamic.boundary() is None):
            # The body must unwind on its own stack. Only the waiting
            # generator call on the owner stack can perform the transfer.
            raise control_runtime.ContinuationInvoked(fn, control_runtime.values(*args))
        fn.check()
        return dynamic.jump(fn.path, (fn.target, (control_runtime.values(*args),)))
    if isinstance(fn, Entry):
        return fn.start, (0, k, *args)
    if isinstance(fn, control_runtime.Parameter):
        if args and fn.converter is not None:
            value, = args
            return _convert(fn.converter, lambda x: dynamic.assign(fn, x, k), value)
        return k, (fn(*args),)
    if isinstance(fn, FunctionType) and hasattr(fn, "_scheme_clauses"):
        call = fn._scheme_raw(*args)
        return _invoke, (call.procedure, k, *call.args)
    if fn is control_runtime.case_lambda:
        dispatch = control_runtime.case_lambda(*args)._scheme_raw

        def start(depth, target, *values):
            call = dispatch(*values)
            return _invoke, (call.procedure, target, *call.args)

        return k, (Entry(start),)
    if fn is control_runtime.values_list:
        producer, required, rest = args

        def unpack(result):
            return k, (control_runtime.values_items(result, required, rest),)

        return _invoke, (producer, unpack)
    if fn is promises.force:
        value, = args
        return (_force, (value, k)) if promises.promise_q(value) else (k, (value,))
    if fn is control_runtime.make_parameter:
        return dynamic.make_parameter(_invoke, k, *args)
    if fn is control_runtime.values:
        return k, (control_runtime.values(*args),)
    if fn is control_runtime.call_with_values:
        producer, consumer = args
        return _invoke, (producer, _receive(consumer, k))
    if fn is control_runtime.dynamic_wind:
        before, thunk, after = args
        return dynamic.scope(dynamic.Wind(before, after), thunk, k)
    if fn is control_runtime.parameterize_:
        return dynamic.parameterize(_convert, args[0], args[1:], k)
    if fn is control_runtime.with_exception_handler:
        handler, thunk = args
        return dynamic.scope(dynamic.Handler(handler), thunk, k)
    if fn is control_runtime.guard_:
        handler, thunk = args
        return dynamic.scope(dynamic.Guard(handler, None, k), thunk, k)
    if fn is control_runtime.raise_continuable or fn is control_runtime.raise_:
        obj, = args
        return dynamic.signal(obj, k if fn is control_runtime.raise_continuable else None)
    if fn is control_runtime.error:
        message, *irritants = args
        return dynamic.signal(control_runtime.SchemeError(message, pairs.py_to_list(irritants)))
    if fn is keywords.apply_kw:
        target, *rest = args
        positional, options = keywords.keyword_arguments(target, *rest)
        return _invoke_keywords(target, k, positional, options)
    if fn is control_runtime.apply:
        if len(args) < 2:
            raise TypeError("apply requires a procedure and a list")
        return _invoke, (args[0], k, *args[1:-1], *pairs.list_to_py(args[-1])[0])
    if (fn is base_runtime.map_ or fn is base_runtime.for_each
            or fn is base_runtime.vector_map or fn is base_runtime.vector_for_each
            or fn is string_runtime.string_map or fn is string_runtime.string_for_each):
        return _iterate(k, fn, *args)
    if (fn is base_runtime.assoc or fn is base_runtime.member) and len(args) == 3:
        return _search(k, fn is base_runtime.assoc, *args)
    if fn is scheme_eval:
        from ocotillo.lang.cps_evaluation import evaluate
        return evaluate(k, *args)
    if isinstance(fn, InteractionProcedure) and fn.func is load.func:
        from ocotillo.lang.cps_evaluation import load_file
        return load_file(k, *fn.args, *args)
    if fn is ports.call_with_port:
        return _with_port(k, *args)
    if fn is tables.hash_table_walk:
        table, proc = args
        table = tables._require_hash_table(table, "hash-table-walk")
        return _entries(k, table.associations(), proc, walk=True)
    if fn is tables.hash_table_fold:
        table, proc, seed = args
        table = tables._require_hash_table(table, "hash-table-fold")
        return _entries(k, table.associations(), proc, seed)
    if fn is hash_tables.hash_table_fold:
        return _table_traversal(k, *args)
    if fn is hash_tables.hash_table_for_each or fn is hash_tables.hash_table_walk:
        proc, table = args if fn is hash_tables.hash_table_for_each else args[::-1]
        return _table_traversal(k, proc, None, table, walk=True)
    if isinstance(fn, FunctionType) and hasattr(fn, "_scheme_fold_entries"):
        proc, seed, mapping = args
        return _entries(k, fn._scheme_fold_entries(mapping), proc, seed)
    if any(fn is item for item in _LEAVES):
        return k, (fn(*args),)
    if getattr(fn, "_scheme_wait", None) is not None:
        return dynamic.EFFECT, (_WAIT, fn, k, args)
    if (isinstance(fn, FunctionType)
            and (hasattr(fn, "_scheme_cps_body") or hasattr(fn, "_scheme_cps_entry")
                 or hasattr(fn, "_scheme_cps_factory"))
            and (any(isinstance(arg, (Entry, _Saved)) for arg in args)
                 or control_runtime.current_handlers() or _indirect_callback(fn, args))):
        # A direct Scheme library can receive a capturing callback long
        # after it was compiled. Lower just the called procedure, in place.
        if hasattr(fn, "_scheme_cps_factory") and not hasattr(fn, "_scheme_cps_entry"):
            fn._scheme_cps_entry = _materialize(*fn._scheme_cps_factory)
        elif not hasattr(fn, "_scheme_cps_entry"):
            env = getattr(fn, "_scheme_raw", fn).__globals__
            plan = cps.lower(fn._scheme_cps_body, _resolver(env, ()))
            fn._scheme_cps_entry = _compile(plan, env, frozenset(), True)
        return fn._scheme_cps_entry.start, (0, k, *args)
    if not callable(fn):
        raise TypeError("expected a procedure")
    return _foreign(fn, k, args)


_LEAVES = (control_runtime.binding, control_runtime.current_exception_handler, control_runtime.error_object_q,
           control_runtime.error_object_message, control_runtime.error_object_irritants,
           pairs.cons, pairs.reverse, pairs.pair_q, pairs.null_q,
           arithmetic.add, pairs.scheme_list, pairs.car, pairs.cdr)
_CONTROL = {
    cps.Control.CALL_CC: control_runtime.call_cc,
    cps.Control.CALL_WITH_VALUES: control_runtime.call_with_values,
    cps.Control.VALUES: control_runtime.values,
    cps.Control.DYNAMIC_WIND: control_runtime.dynamic_wind,
    cps.Control.WITH_HANDLER: control_runtime.with_exception_handler,
    cps.Control.RAISE: control_runtime.raise_,
    cps.Control.RAISE_CONTINUABLE: control_runtime.raise_continuable,
    cps.Control.GUARD: control_runtime.guard_,
    cps.Control.GUARD_NO_MATCH: control_runtime.GUARD_NO_MATCH,
    cps.Control.BINDING: control_runtime.binding,
    cps.Control.PARAMETERIZE: control_runtime.parameterize_,
    cps.Control.MAKE_PARAMETER: control_runtime.make_parameter,
    cps.Control.ERROR: control_runtime.error,
    cps.Control.CASE_LAMBDA: control_runtime.case_lambda,
    cps.Control.VALUES_LIST: control_runtime.values_list,
    cps.Control.GETITEM: operator.getitem,
    cps.Control.SLICE: slice,
    cps.Control.TO_LIST: pairs.py_to_list,
    cps.Control.CONS: pairs.cons,
    cps.Control.APPEND: pairs.scheme_append,
    cps.Control.LIST_TO_VECTOR: pairs.list_to_vector,
    cps.Control.PROMISE: promises.Promise,
    cps.Control.FORCE: promises.force,
    cps.Control.MAKE_PROMISE: promises.make_promise,
    cps.Control.PROMISE_Q: promises.promise_q,
    cps.Control.MAKE_RECORD_TYPE: records.make_record_type,
    cps.Control.RECORD_CONSTRUCTOR: records.record_constructor,
    cps.Control.RECORD_PREDICATE: records.record_predicate,
    cps.Control.RECORD_ACCESSOR: records.record_accessor,
    cps.Control.RECORD_MODIFIER: records.record_modifier,
}
_BY_ID = {id(value): op for op, value in _CONTROL.items()}


def _namespace(module, pool):
    registry = module.get(libraries.REGISTRY)
    return dict(pool=pool, module=module, entry=Entry, invoke=_invoke,
                homes=registry.modules if registry else sys.modules, publish=publish,
                scheme_globals=lambda: module, to_list=pairs.py_to_list,
                capture=_CAPTURE, receive=_receive)


_ENTRY_OPERATIONS = {op.name: fn for op, fn in _CONTROL.items()}
_ENTRY_OPERATIONS.update(syntax_template=syntax_template, eqv=base_runtime.eqv_q, keyword_entry=_KeywordEntry,
                         invoke_keywords=_invoke_keywords)
_ENTRY_OPERATIONS.update({"op_" + fn.__name__: fn for fn in _BINARY.values()})


def _materialize(payload, result, module=None, pool=None):
    if module is None:  # Older artifacts stored a factory and its constant pool.
        return bind_entry(payload, payload.__globals__, result)
    import base64
    import zlib

    namespace = _namespace(module, pool)
    namespace.update(_ENTRY_OPERATIONS)
    source = zlib.decompress(base64.b64decode(payload)).decode()
    exec(compile(source, "<python-cps>", "exec"), namespace)
    return namespace[result]


def bind_entry(factory, module, pool):
    """Bind generated code to the importing module and its own library instances."""
    return factory(**_namespace(module, pool), **_ENTRY_OPERATIONS)


def run_entries(module, steps):
    """Run a prebuilt initialization suffix with reusable return points."""
    def advance(index):
        while index < len(steps):
            unit = steps[index]
            index += 1
            if isinstance(unit, Entry):
                def resume(value, next_index=index):
                    return advance(next_index)
                return unit.start, (0, resume if index < len(steps) else _DONE)
            unit()
        return _DONE, (None,)

    registry = module.get(libraries.REGISTRY)
    if module.get("__name__") in (registry.loading if registry else libraries._loading):
        with dynamic.foreign_frame(initializer=module):
            return _drive(advance(0))
    return _drive(advance(0))


def _compile(plan, globals_, fixed, compact, *, factory=None, record=None, trace=None, report=None):
    """Emit Python blocks. Inline administrative joins, retaining real return
    points as immutable frames or reusable Python closures. Only mutable locations need boxes.
    All generated identifiers are internal. Nontrivial constants stay in the pool.
    """
    names = {}
    aliases = {}
    known = set()
    tags = set()
    pool = []
    lines = []
    outlines = []
    namespace = _namespace(globals_, pool)
    registry = globals_.get(libraries.REGISTRY)
    library = globals_.get("__name__") in (registry.loading if registry else libraries._loading)

    def name(v):
        return names.setdefault(v, f"v{len(names)}")

    def location(v):
        if isinstance(v, str):
            return f"module[{v!r}]"
        return name(v) + ("[0]" if v.assigned else "")

    def atom(node, indent):
        match node:
            case cps.Temp():
                return aliases.get(node, name(node))
            case ir.Const(value=int() as value) if type(value) is int and value.bit_length() <= 63:
                return str(value)
            case ir.Const(value=value):
                pool.append(value)
                return f"pool[{len(pool)-1}]"
            case ir.Python(value=value):
                return repr(value)
            case ir.PyRef(module=m, attributes=attrs):
                expr = f"__import__({m!r}, fromlist='*')"
                for attr in attrs:
                    expr = f"getattr({expr}, {attr!r})"
                return expr
            case ir.Attribute(value=obj, attributes=attrs):
                expr = atom(obj, indent)
                for attr in attrs:
                    expr = f"getattr({expr}, {attr!r})"
                return expr
            case ir.SyntaxTemplate():
                # Fresh marks are created at use time. A prebuilt module must
                # rebuild the descriptor against its own syntax environment.
                if factory or record:
                    pool.append(ir.SyntaxTemplate(node.datum, node.env, raw=True))
                else:
                    pool.append((node.datum, node.env))
                ref = f"pool[{len(pool)-1}]"
                if node.raw:
                    return ref
                namespace["syntax_template"] = syntax_template
                return f"syntax_template(*{ref})"
            case ir.CaseTest(variable=v, data=labels):
                namespace["eqv"] = base_runtime.eqv_q
                key = location(v)
                tests = (f"eqv({key}, {atom(ir.Const(label), indent)})" for label in labels)
                return "(" + " or ".join(tests) + ")"
            case ir.LocalRef(variable=v):
                return location(v)
            case ir.GlobalRef(module=None, name=v):
                if not node.checked and v in vars(builtins) and v not in globals_:
                    # globals() must see the calling Scheme module, even after
                    # a suspension. Never expose the emitter's private globals.
                    if v == "globals":
                        return "module.get('globals', scheme_globals)"
                    pool.append(vars(builtins)[v])
                    return f"module.get({v!r}, pool[{len(pool)-1}])"
                return location(v)
            case ir.GlobalRef(module=m, name=v):
                return f"vars(homes[{m!r}])[{v!r}]"
            case cps.Control():
                namespace[node.name] = _CONTROL[node]
                return node.name
            case cps.Receive(consumer=consumer, continuation=k):
                return f"receive({atom(consumer, indent)}, {atom(k, indent)})"
            case cps.KeywordFunction(function=fn, names=keys):
                namespace["keyword_entry"] = _KeywordEntry
                arity = len(fn.parameters) - 1 - len(keys)
                return f"keyword_entry({atom(fn, indent)}, {keys!r}, {arity})"
            case cps.Function(parameters=(k, *params), body=body, tag=tag, rest=rest):
                if tag is not None and not tag.assigned:
                    tags.add(tag)
                fn = name(tag) if tag is not None else f"f{len(lines)}"
                args = ", ".join(map(name, (k, *params)))
                lines.append(f"{indent}@entry")
                if rest is not None:
                    args += f", *{name(rest)}"
                lines.append(f"{indent}def {fn}(depth, {args}):")
                if rest is not None:
                    lines.append(f"{indent}    {name(rest)} = to_list({name(rest)})")
                    params.append(rest)
                for param in params:
                    if param.assigned:
                        lines.append(f"{indent}    {name(param)} = [{name(param)}]")
                block(body, indent + "    ")
                return fn
            case cps.Join() if compact and (binary := cps.binary_return(node)):
                op, left, k = binary
                # The left operand has already been evaluated. Save its value,
                # not its location, exactly as the general join would do.
                operation = "op_" + _BINARY[op].__name__
                namespace[operation] = _BINARY[op]
                return f"({operation}, {atom(left, indent)}, {atom(k, indent)})"
            case cps.Join(parameter=v, body=body):
                fn = f"join{len(lines)}"
                lines.append(f"{indent}def {fn}({name(v)}):")
                if compact:
                    lines.append(f"{indent}    depth = 0")
                block(body, indent + "    ")
                return fn
            case cps.Primitive(operator=op, operands=items) if op in _BINARY:
                args = [atom(x, indent) for x in items]
                operation = "op_" + _BINARY[op].__name__
                namespace[operation] = _BINARY[op]
                return f"{operation}({', '.join(args)})"
        raise NotImplementedError(type(node).__name__)

    def block(node, indent):
        # Leave room for the enclosing generated factory and the compiler's
        # own helper statements. Keep ordinary procedures on the inline path.
        if len(indent) >= 64 * 4 and not isinstance(plan.body, (cps.FoldLoop, cps.TailLoop)):
            outlines.append((len(lines), node, indent))
            lines.append("")
            return

        def get(item):
            return atom(item, indent)

        match node:
            case cps.TailLoop(body, calls):
                for i in range(calls):
                    lines.append(f"{indent}back{i} = None")
                lines.append(f"{indent}while True:")
                block(body, indent + "    ")
            case cps.Repeat(parameters, operands):
                if parameters:
                    params = ", ".join(map(name, parameters))
                    values = ", ".join(map(get, operands))
                    lines.append(f"{indent}{params} = {values}")
                lines.append(f"{indent}continue")
            case cps.LoopCall(index, call, immediate):
                target = get(call.operator)
                args = ", ".join(map(get, call.operands))
                k = call.continuation
                # A join can observe this iteration only after we leave
                # the loop. No driver runs before the identity check.
                back = f"back{index}"
                lines.append(f"{indent}if {back} is None:")
                join = atom(k, indent + "    ")
                lines.append(f"{indent}    {back} = {join}")
                lines.append(f"{indent}if depth >= {_SEGMENT_DEPTH}:")
                lines.append(f"{indent}    return {target}.start, (0, {back}, {args})")
                lines.append(f"{indent}step = {target}.start(depth + 1, {back}, {args})")
                lines.append(f"{indent}if step[0] is not {back}:")
                lines.append(f"{indent}    return step")
                lines.append(f"{indent}{name(k.parameter)}, = step[1]")
                block(immediate, indent)
            case cps.FoldLoop(operator=op, parts=parts):
                namespace.update(packed=_Pending, operation=_BINARY[op])
                lines.append(f"{indent}pending = []")
                lines.append(f"{indent}while True:")
                for part in parts:
                    aliases[part.parameters[0]] = name(plan.parameters[0])
                    block(part.body, indent + "    ")
            case cps.Push(left, parameters, args):
                lines.append(f"{indent}pending.append({get(left)})")
                if parameters:
                    params = ", ".join(map(name, parameters))
                    values = ", ".join(map(get, args))
                    lines.append(f"{indent}{params} = {values}")
            case cps.Finish(value):
                lines.append(f"{indent}result = {get(value)}")
                lines.append(f"{indent}for left in reversed(pending):")
                lines.append(f"{indent}    result = left {plan.body.operator} result")
                lines.append(f"{indent}return {name(plan.parameters[0])}, (result,)")
            case cps.Spill(body):
                k = name(plan.parameters[0])
                lines.append(f"{indent}if pending:")
                lines.append(f"{indent}    {k} = packed(operation, tuple(pending), {k})")
                block(body, indent)
            case cps.Resume(continuation=cps.Join(parameter=v, body=body), value=value):
                # Do not defer a mutable read across a later operand or a capture.
                if isinstance(value, ir.GlobalRef) and value.module is None and value.name in fixed:
                    known.add(v)
                    aliases[v] = get(value)
                elif isinstance(value, (cps.Temp, ir.Const)) or (
                    isinstance(value, ir.LocalRef) and not value.variable.assigned
                ):
                    aliases[v] = get(value)
                else:
                    lines.append(f"{indent}{name(v)} = {get(value)}")
                if compact and isinstance(value, ir.LocalRef) and value.variable in tags:
                    known.add(v)
                block(body, indent)
            case cps.Resume(continuation=k, value=value):
                lines.append(f"{indent}return {get(k)}, ({get(value)},)")
            case cps.Branch(test=test, yes=yes, no=no):
                lines.append(f"{indent}if {get(test)} is not False:")
                block(yes, indent + "    ")
                if isinstance(plan.body, cps.FoldLoop):
                    # A push falls through to the next part of the loop.
                    lines.append(f"{indent}else:")
                    indent += "    "
                block(no, indent)
            case cps.Store(location=v, value=value, continuation=k):
                lines.append(f"{indent}{location(v)} = {get(value)}")
                if isinstance(v, str) and (library or factory is not None or record is not None):
                    lines.append(f"{indent}publish(module)")
                block(cps.Resume(k, ir.Const(None)), indent)
            case cps.Capture(receiver=receiver, continuation=k):
                lines.append(f"{indent}return capture, ({get(receiver)}, {get(k)})")
            case cps.KeywordTransfer(op, k, operands, options, spellings):
                namespace["invoke_keywords"] = _invoke_keywords
                args = ", ".join(map(get, operands))
                named = ", ".join(f"{key!r}: {get(x)}" for key, x in options)
                lines.append(f"{indent}return invoke_keywords({get(op)}, {get(k)}, "
                             f"[{args}], {{{named}}}, {spellings!r})")
            case cps.Transfer(operator=op, continuation=k, operands=operands):
                if isinstance(op, cps.Function) or (isinstance(op, cps.Temp) and op in known):
                    target = get(op)
                    args = ", ".join(map(get, (k, *operands)))
                    # Each call already has a reifiable continuation. Bypass
                    # dispatch for bounded runs, leaving tail calls stackless.
                    if compact and isinstance(k, cps.Join):
                        lines.append(f"{indent}if depth < {_SEGMENT_DEPTH}:")
                        lines.append(f"{indent}    return {target}.start(depth + 1, {args})")
                    lines.append(f"{indent}return {target}.start, (0, {args},)")
                else:
                    args = ", ".join(map(get, (op, k, *operands)))
                    lines.append(f"{indent}return invoke({args})")
            case _:
                raise NotImplementedError(type(node).__name__)

    result = atom(plan, "")
    if outlines:
        _outline(lines, outlines, block)
    if factory is not None:
        return factory(lines, result, namespace)
    if record is not None:
        record(lines, result, namespace)
        for i, value in enumerate(pool):
            if isinstance(value, ir.SyntaxTemplate):
                pool[i] = (value.datum, value.env)
    source = "\n".join(lines)
    code = compile(source, "<python-cps>", "exec")
    if report is not None:
        report(code)
    if trace is not None:
        trace(source)
    exec(code, namespace)
    return namespace[result]


def _outline(lines, outlines, emit):
    """Flatten very deep entries into driver steps with explicit operands.

    Emit breadth-first to bound the emitter's own stack. Resolve captures
    bottom-up so each parent also passes the cells needed by its children.
    Only compiler-generated lexical names become arguments. Module globals,
    primitives and constant pools stay in the original factory.
    """
    from symtable import symtable

    chunks = []
    for site, node, indent in outlines:
        label = f"segment{len(chunks)}"
        start = len(lines)
        lines.append(f"def {label}():")
        emit(node, "    ")
        chunks.append((site, indent, label, start, len(lines)))

    def operands(table):
        for symbol in table.get_symbols():
            key = symbol.get_name()
            if symbol.is_global() and (key == "depth" or (key.startswith("v") and key[1:].isdigit())):
                yield key
        for child in table.get_children():
            yield from operands(child)

    for site, indent, label, start, end in reversed(chunks):
        table = symtable("\n".join(lines[start:end]), "<scheme-segment>", "exec")
        args = ", ".join(sorted(set(operands(table))))
        lines[start] = f"def {label}({args}):"
        values = f"({args},)" if args else "()"
        lines[site] = f"{indent}return {label}, {values}"


class _RecordingEmitter(Emitter):
    """Retain expanded definitions while using the normal compilation pipeline."""

    def __init__(self, module):
        super().__init__(module)
        self.definitions = {}
        self.plain_functions = {}

    def statements(self, node):
        if isinstance(node, (ir.Import, ir.DefineSyntax)):
            return super().statements(node)
        if not isinstance(node, ir.Define):
            raise NotImplementedError("expected definitions only")
        if node.name in self.definitions:
            raise SyntaxError("duplicate definition")
        self.definitions[node.name] = node.value
        statements = super().statements(node)
        # Only retain single function declarations whose creation cannot
        # re-evaluate defaults, decorators or other module initialization.
        if (len(statements) == len(self.new) + 1 and self.new.keys() <= NUMERIC_GLOBALS.keys()
                and isinstance(statements[-1], ast.FunctionDef)):
            fn = statements[-1]
            if (fn.name == node.name and not fn.decorator_list and not fn.args.defaults
                    and not fn.args.kwonlyargs):
                self.plain_functions[node.name] = fn
        return statements


def _private_functions(emitter, env, safe):
    # Never overwrite a public CPS binding with the private direct version.
    # Recursive calls inside the proof use only the original stock functions.
    direct = {}
    if safe and safe <= emitter.plain_functions.keys():
        # Normal def creation preserves CPython's direct-call specialization.
        # Install guard helpers without replaying top-level assignments.
        private = env.copy()
        private.update(NUMERIC_GLOBALS)
        functions = [fn for key, fn in emitter.plain_functions.items() if key in safe]
        tree = ast.fix_missing_locations(ast.Module(functions, []))
        exec(compile(tree, "<direct-region>", "exec"), private)
        direct = {key: private[key] for key in safe}
    return direct


def _guard_public(compiler, definitions, selected):
    """Share the direct-region proof without assuming a permanent namespace."""
    safe = cps.direct_regions(definitions, selected)
    if not safe:
        return
    env = compiler.env
    bindings = {name: env[name] for name in safe}
    if not all(isinstance(value, Entry) for value in bindings.values()):
        return
    emitter = _RecordingEmitter(compiler.module)
    for name in safe:
        emitter.statements(ir.Define(name, definitions[name]))
    direct = _private_functions(emitter, env, safe)

    def valid():
        # An embedding may redefine a procedure in a later evaluation.
        return all(env.get(key) is fn for key, fn in bindings.items())

    for name, fn in direct.items():
        bindings[name].direct = fn
        bindings[name].valid = valid


def _resolver(env, definitions):
    # The identity of a value at expansion time does not freeze its cell.
    # Mutable aliases flow through _invoke, even in a later submission.
    module = ModuleEnv.of(env)

    def resolve(ref):
        match ref:
            case ir.GlobalRef(module=None, name=key) if key not in definitions and module.stable_import(key):
                return _BY_ID.get(id(env.get(key)))
            case ir.PyRef():
                # A host lookup is evaluated at the original operator position.
                return cps.internal_control(ref) or ref
        return None

    return resolve


def _implicit_base(source):
    first = next(iter(SourceReader(source, "<shared-cps>")), None)
    return not (isinstance(first, pairs.Pair) and str(first.car) == "import")


def evaluate_program(source, *, filename="<shared-cps>", library_path=()):
    """Run one trusted Scheme source, including initializers, under CPS."""
    compiler = Compiler()
    if _implicit_base(source):
        compiler.bootstrap()
    return compiler.evaluate_source(source, filename, persistent=True, library_path=library_path)


def compile_module(source, *, regions=True, compact=True, loops=True, outer=True,
                   filename=None, library_path=()):
    """Select procedure groups after imports and direct-only initialization."""
    compiler = Compiler(filename=filename)
    if _implicit_base(source):
        compiler.bootstrap()
    else:
        from ocotillo.lang.cps_modules import attach
        attach(compiler, filename, library_path)
    env = compiler.env

    emitter = _RecordingEmitter(compiler.module)
    compiler._emitter = emitter
    # Only the harness's own definitions use the recording emitter.
    # Its dependencies follow the same import path as the public compiler.
    for unit in compiler.units(source):
        exec(unit.code, env)
    definitions = emitter.definitions
    selected = _select(env, definitions)
    # A direct initializer may already have resolved an alias to a linked
    # CPS entry. Recompiling the alias would lose its original environment.
    selected = frozenset(key for key in selected
                         if not isinstance(env[key], (control_runtime.Parameter, Entry, _Saved)))
    safe = cps.direct_regions(definitions, selected) if regions else frozenset()
    direct = _private_functions(emitter, env, safe)
    fixed = selected
    if selected:
        fixed = selected - {n.name for value in definitions.values()
                            for n in cps.children(value) if isinstance(n, ir.SetGlobal)}

    resolve = _resolver(env, definitions)
    loop_targets = fixed if compact and loops and outer else None
    plans = {name: cps.lower(definitions[name], resolve, loop_targets=loop_targets)
             for name in selected}
    if compact and loops:
        plans = cps.fold_loops(plans, fixed)
    for name, plan in plans.items():
        env[name] = _compile(plan, env, fixed, compact)
        env[name].direct = direct.get(name)
    return env, selected

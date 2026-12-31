"""Selective CPS evaluation using the compiler's normal library bindings.

Generated modules rebuild entries against their own globals on each import.
"""

import sys
from functools import partial
from types import FunctionType

from ocotillo import libraries
from ocotillo.lang import cps_selection as cps, ir
from ocotillo.lang.module import InteractionProcedure, _ECHO
from ocotillo.lang.read import SourceReader
from ocotillo.runtime import base_runtime, control_runtime, cooperative, pairs, promises, records
from ocotillo.runtime.eval_runtime import eval as scheme_eval
from ocotillo.runtime.load_runtime import load


class Registry(libraries.Registry):
    def find(self, spec):
        if self.configuration is None:
            self.configuration = libraries.source_settings(self.filename, library_path=self.paths)
        return super().find(spec)


def attach(compiler, filename, library_path):
    env = compiler.env
    if libraries.REGISTRY not in env:
        registry = Registry()
        registry.filename = filename
        registry.paths = tuple(library_path)
        env[libraries.REGISTRY] = registry
    elif library_path:
        raise ValueError("set library_path on the first persistent evaluation")


def evaluate(compiler, source, filename):
    reader = SourceReader(source, filename)
    return evaluate_forms(compiler, reader, list(reader), filename)


def emit_source(compiler, source):
    reader = SourceReader(source, compiler.filename)
    return emit_forms(compiler, reader, list(reader))


def emit_forms(compiler, reader, forms, *, bundled=False, run=True):
    from ocotillo.lang.cps_output import Output

    output = Output(compiler, run=run)
    evaluate_forms(compiler, reader, forms, compiler.filename, bundled=bundled, output=output)
    return output.python()


def evaluate_forms(compiler, reader, forms, filename, *, bundled=False, output=None):
    previous = compiler.module.pending
    compiler.module.pending = set()
    try:
        with libraries.compilation_mode(True):
            return _evaluate_forms(compiler, reader, forms, filename, bundled, output)
    finally:
        compiler.module.pending = previous


def _evaluate_forms(compiler, reader, forms, filename, bundled, output):
    compiler.filename = filename
    env = compiler.env

    def load_names():
        return {name for name, proc in env.items()
                if isinstance(proc, InteractionProcedure) and proc.func is load.func}

    loaders = load_names()
    pending = []
    result = None
    items = compiler._compile(forms, reader, "persistent")
    for item in items:
        node, path, line, locate = item
        if bundled:
            from ocotillo.lang.python_cps import _resolver
            # Preserve ordinary expansion and execution order for runtime
            # libraries, retaining a callable companion for direct procedures.
            direct, _ = compiler._unit(node, path, line, "exec")
            exec(direct.code, env)
            _remember(node, env)
            if output is not None:
                references = tuple(cps.children(node)) if isinstance(node, ir.Define) else ()
                output.direct(node, direct.python, _resolver(env, ()), references)
        elif (isinstance(node, (ir.Import, ir.DefineSyntax, ir.DefineAlias, ir.Exports))
                or (isinstance(node, ir.Call) and isinstance(node.function, ir.PyRef)
                    and node.function.module == "ocotillo.lang.expand")):
            # Declarations must be installed before expanding subsequent forms.
            if pending and isinstance(node, ir.DefineSyntax) and node.transformer is None:
                # An inert declaration still consumes the preceding result.
                pending.append((ir.Const(None), path, line, locate))
            elif pending:
                _execute(compiler, pending, output)
                pending = []
            compiler._emitter.locate = locate
            if compiler.diagnostics and compiler.diagnostics.show_cps:
                compiler.diagnostics.selection(node, False, "compile-time declaration")
            unit, _ = compiler._unit(node, path, line, "eval")
            exec(unit.code, env)
            if isinstance(node, ir.Import):
                loaders = load_names()
            if output is not None:
                output.parts.append(unit.python)
            result = None
        else:
            pending.append(item)
            if isinstance(node, ir.Define):
                compiler.module.pending.add(node.name)
            # Loading code can introduce syntax needed by the very next form.
            if loaders and any(isinstance(ref, ir.GlobalRef) and ref.name in loaders
                               for ref in cps.children(node)):
                if output is None or output.run:
                    from ocotillo.lang.cps_evaluation import suffix
                    from ocotillo.lang.python_cps import _DONE
                    after = suffix(compiler, items, _DONE, output=output)
                    return _execute(compiler, pending, output, suffix=after)
                # An offline build cannot execute load. Keep its remaining
                # runtime steps in the same generated initialization chain.
                result = _execute(compiler, pending, output, flush=False)
                pending = []
    if pending:
        result = _execute(compiler, pending, output)
    return result


def _remember(node, env):
    """Retain procedure bodies for callbacks passed by later compilations."""
    if not isinstance(node, ir.Define):
        return
    value = node.value
    proc = env.get(node.name)
    if isinstance(value, ir.Lambda) and not value.keywords and isinstance(proc, FunctionType):
        proc._scheme_cps_body = value
    elif (isinstance(value, ir.Call)
          and cps.internal_control(value.function) is cps.Control.CASE_LAMBDA):
        for clause, body in zip(proc._scheme_clauses, value.arguments[1:], strict=True):
            clause._scheme_cps_body = body


# Values which can carry a procedure without themselves being callable.
CALLBACK_CONTAINERS = (pairs.Pair, list, promises.Promise, records.Record)
_CAPTURE_SOURCES = (*CALLBACK_CONTAINERS, cooperative.Resumable)


def _may_hold_callback(value):
    """Rule out plain data in a previous submission or an imported constant.

    Inspect only concrete Scheme pairs and vectors at selection time. Stop at
    opaque containers and large graphs, and never force a promise or call
    user code. The active driver still uses a constant-time type guard.
    """
    remaining = 8192
    pending = [value]
    seen = set()
    while pending:
        item = pending.pop()
        kind = type(item)
        if kind is pairs.Pair or kind is list:
            if id(item) in seen:
                continue
            seen.add(id(item))
            remaining -= 2 if kind is pairs.Pair else len(item)
            if remaining < 0:
                return True
            if kind is pairs.Pair:
                pending.extend((item.car, item.cdr))
            else:
                pending.extend(item)
        # A direct procedure in a data table is no more a source of
        # capture than the same procedure in a module binding.
        elif (item is control_runtime.call_cc or item is scheme_eval
              or issubclass(kind, _CAPTURE_SOURCES)
              or (kind is InteractionProcedure and item.func is load.func)):
            return True
    return False


def _container_calls(env, definitions, index, containers):
    from ocotillo.lang.cps_output import passive_targets, uses_callback

    containers = {name for name in containers if _may_hold_callback(env[name])}
    if not containers:
        return
    passive = passive_targets(env, {}, index) - definitions.keys()
    for key, refs in index.items():
        if any(isinstance(ref, ir.GlobalRef) and ref.name in containers for ref in refs):
            # The interactive reference index omits lexical aliases.
            if uses_callback(cps.children(definitions[key]), passive, containers):
                yield key


def _select(env, definitions, *, companions=False, index=None, reasons=None):
    # Only names actually referenced by this batch can seed selection.
    if index is not None:
        names = {ref.name for nodes in index.values() for ref in nodes
                 if isinstance(ref, (ir.GlobalRef, ir.SetGlobal)) and ref.module is None}
        bindings = {name: env.get(name) for name in names}
    else:
        bindings = env

    def aliases(fn):
        return {key for key, value in bindings.items() if value is fn} - definitions.keys()

    def persistent(value):
        return (value is scheme_eval or
                (isinstance(value, InteractionProcedure) and value.func is load.func) or
                isinstance(value, cooperative.Resumable)) or (
            isinstance(value, promises.Promise) and isinstance(value.root().payload, cooperative.Resumable))

    def qualified(ref, *, capture=False):
        registry = env.get(libraries.REGISTRY)
        home = (registry.modules if registry else sys.modules).get(ref.module)
        value = getattr(home, ref.name, None)
        return value is control_runtime.call_cc or (not capture and persistent(value))

    imported = {key for key, value in bindings.items() if persistent(value)}
    # A previous submission or a library can supply an aggregate containing
    # a saved continuation. Seed only forms passing it to a possible callback.
    containers = ()
    if index is not None:
        containers = {key for key, value in bindings.items()
                      if key not in definitions and isinstance(value, CALLBACK_CONTAINERS)}
        if containers:
            imported.update(_container_calls(env, definitions, index, containers))
    # No unqualified or hygienic source of capture, and no stores needing
    # validation. The reference index already visited every nested form.
    captures = aliases(control_runtime.call_cc)
    if (index is not None and not imported and not captures
            and not any(type(ref) is ir.SetGlobal or (type(ref) is ir.GlobalRef and ref.module is not None)
                        for refs in index.values() for ref in refs)
            and not aliases(control_runtime.raise_continuable)):
        return frozenset()
    # An unmatched guard must resume with the dynamic state at the raise.
    reraises = aliases(control_runtime.raise_continuable)
    if reraises:
        for key, body in definitions.items():
            for call in index[key] if index is not None else cps.children(body):
                if (isinstance(call, ir.Call) and cps.internal_control(call.function) is cps.Control.GUARD
                        and any(isinstance(n, ir.GlobalRef) and n.name in reraises
                                for n in cps.children(call.arguments[-1]))):
                    imported.add(key)
                    break
    return cps.select(definitions, captures,
                      aliases(base_runtime.for_each), imported, qualified=qualified,
                      companions=companions, index=index, aggregates=containers, reasons=reasons)


def _execute(compiler, pending, output, *, suffix=None, defer=False, tail=False, flush=True):
    """Select once, then run initializers in source order, exactly once per visit."""

    # A program build installs imports and transformers, but never evaluates
    # its ordinary forms. No definition is known to have run in a later batch.
    run = output is None or output.run
    if run:
        compiler.module.pending.clear()
    env = compiler.env
    keys = []
    definitions = {}
    for node, *_ in pending:
        key = node.name if isinstance(node, ir.Define) else object()
        value = node.value if isinstance(node, ir.Define) else node
        keys.append(key)
        if key in definitions:
            value = ir.Seq([definitions[key], value])
        definitions[key] = value
    local = set(definitions)
    # Index the expanded forms once for selection and callback emission.
    indexed = (ir.Call, ir.GlobalRef, ir.SetGlobal)
    if output is not None:
        indexed += (ir.Let, ir.SetLocal)
    references = {key: tuple(n for n in cps.children(value) if isinstance(n, indexed))
                  for key, value in definitions.items()}
    for key in local:
        for ref in references[key]:
            if isinstance(ref, ir.SetGlobal) and ref.module is None and ref.name not in definitions:
                definitions[ref.name] = ir.Const(None)
                references[ref.name] = ()
    # Even an otherwise direct final eval expression must transfer to its
    # caller without nesting a second driver (R7RS 3.5).
    # Loaded expressions also need a return point when an outer Scheme
    # handler may resume them. Declarations still install through the emitter.
    diagnostics = compiler.diagnostics
    reasons = {} if diagnostics and diagnostics.show_cps else None
    if defer and isinstance(pending[0][0], (ir.Import, ir.DefineSyntax, ir.DefineAlias, ir.Exports)):
        selected = frozenset()
    elif tail or (defer and control_runtime.current_handlers()):
        selected = local
        if reasons is not None:
            reasons.update(dict.fromkeys(local, "tail transfer or active handler"))
    else:
        selected = _select(env, definitions, companions=True, index=references, reasons=reasons)
    if reasons is not None:
        for key, (node, *_) in zip(keys, pending):
            diagnostics.selection(node, key in selected, reasons.get(key))
    if output is not None:
        from ocotillo.lang.cps_output import passive_targets
        passive = passive_targets(env, definitions, references)
    # Direct-only sessions with warm libraries need neither the lowering
    # graph nor the continuation driver. Emission still prepares companions.
    if selected or output is not None:
        from ocotillo.lang.python_cps import _resolver
        resolve = _resolver(env, local)
    if selected:
        from ocotillo.lang.cps import lower_program
        from ocotillo.lang.python_cps import _compile, _DONE, _drive, _guard_public
    units = [None] * len(pending)

    def advance(index):
        result = None
        while index < len(pending):
            node, path, line, locate = pending[index]
            unit = units[index]
            if keys[index] in selected:
                if unit is None:
                    body = [node, ir.Const(None)] if isinstance(node, ir.Define) else [node]
                    plan = lower_program(body, resolve)
                    if not run:
                        _compile(plan, env, frozenset(), True, factory=partial(output.selected, node))
                        index += 1
                        continue
                    observe = libraries.profile_code.get()
                    report = (partial(observe, node=node, path=path, line=line, kind="CPS")
                              if observe else None)
                    if output is None:
                        unit = _compile(plan, env, frozenset(), True,
                                        trace=diagnostics.python if diagnostics else None, report=report)
                    else:
                        unit = _compile(plan, env, frozenset(), True, report=report,
                                        record=partial(output.selected, node))
                    units[index] = unit

                # An immutable index keeps this suffix reusable across jumps.
                def resume(value, next_index=index + 1):
                    return advance(next_index)

                k = resume if index + 1 < len(pending) else suffix or _DONE
                return unit.start, (0, k)
            if unit is None:
                compiler._emitter.locate = locate
                direct, _ = compiler._unit(node, path, line, "eval")
                unit = units[index] = direct.code
                if output is not None:
                    output.direct(node, direct.python, resolve, references[keys[index]], passive)
            if not run:
                index += 1
                continue
            exec(unit, env)
            _remember(node, env)
            result = env.pop(_ECHO, None)
            index += 1
        return (suffix or _DONE, (result,)) if selected else result

    if defer:
        # Dynamic load expands each successor just once. The saved target
        # revisits its compiled code with the current global locations.
        if selected:
            return lambda _: advance(0)
        from ocotillo.lang import python_cps_dynamic as dynamic

        def direct(_):
            try:
                with dynamic.foreign_frame():
                    value = advance(0)
            except Exception as exc:
                return dynamic.signal(control_runtime._payload(exc))
            return suffix, (value,)
        return direct
    if selected:
        result = _drive(advance(0))
    else:
        # No continuation can own this suffix. Break the recursive reference
        # so a direct batch releases its IR, references and units immediately.
        result = advance(0)
        advance = None
        if suffix is not None:
            from ocotillo.lang.python_cps import _drive
            result = _drive((suffix, (result,)))
    if output is not None and flush:
        output.flush()
    # Install specializations only after a group of plain definitions
    # has finished binding. No initializer runs to construct a fast path.
    if run and selected and all(isinstance(n, ir.Define) and isinstance(n.value, (ir.Lambda, ir.Const))
                        for n, *_ in pending):
        _guard_public(compiler, definitions, selected)
    return result

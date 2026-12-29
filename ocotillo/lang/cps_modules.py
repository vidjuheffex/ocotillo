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
from ocotillo.runtime import base_runtime, control_runtime, cooperative, promises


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
    from ocotillo.runtime.load_runtime import load

    def load_names():
        return {name for name, proc in env.items()
                if isinstance(proc, InteractionProcedure) and proc.func is load.func}

    loaders = load_names()
    pending = []
    result = None
    for item in compiler._compile(forms, reader, "persistent"):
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
                result = _execute(compiler, pending, output)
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


def _refine_calls(nodes, earlier, env):
    """Recover the normal expander's tail-call proof after delayed emission."""
    for call in nodes:
        if not isinstance(call, ir.Call) or not call.tail:
            continue
        ref = call.function
        if isinstance(ref, ir.GlobalRef) and ref.module is None and ref.name in earlier:
            fn = env.get(ref.name)
            if callable(fn) and not control_runtime.is_trampoline(fn):
                call.tail = False


def _select(env, definitions, *, companions=False, index=None):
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
        return isinstance(value, cooperative.Resumable) or (
            isinstance(value, promises.Promise) and isinstance(value.root().payload, cooperative.Resumable))

    def qualified(ref, *, capture=False):
        registry = env.get(libraries.REGISTRY)
        home = (registry.modules if registry else sys.modules).get(ref.module)
        value = getattr(home, ref.name, None)
        return value is control_runtime.call_cc or (not capture and persistent(value))

    imported = {key for key, value in bindings.items() if persistent(value)}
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
    return cps.select(definitions, aliases(control_runtime.call_cc),
                      aliases(base_runtime.for_each), imported, qualified=qualified,
                      companions=companions, index=index)


def _execute(compiler, pending, output):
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
    # Index once. Selection, direct tail-call refinement and callback
    # emission all inspect the same expanded forms.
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
    selected = _select(env, definitions, companions=True, index=references)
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
    earlier = set()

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
                    if output is None:
                        unit = _compile(plan, env, frozenset(), True)
                    else:
                        unit = _compile(plan, env, frozenset(), True, record=partial(output.selected, node))
                    units[index] = unit

                # An immutable index keeps this suffix reusable across jumps.
                def resume(value, next_index=index + 1):
                    return advance(next_index)

                k = resume if index + 1 < len(pending) else _DONE
                return unit.start, (0, k)
            if unit is None:
                compiler._emitter.locate = locate
                if earlier:
                    _refine_calls(references[keys[index]], earlier, env)
                direct, _ = compiler._unit(node, path, line, "eval")
                unit = units[index] = direct.code
                if output is not None:
                    output.direct(node, direct.python, resolve, references[keys[index]], passive)
            if not run:
                index += 1
                continue
            exec(unit, env)
            _remember(node, env)
            # Match ordinary expansion for already bound procedures, including
            # record constructors, accessors and mutators produced by calls.
            if (isinstance(node, ir.Define) and definitions[node.name] is node.value
                    and callable(env.get(node.name))):
                earlier.add(node.name)
            result = env.pop(_ECHO, None)
            index += 1
        return (_DONE, (result,)) if selected else result

    result = _drive(advance(0)) if selected else advance(0)
    if output is not None:
        output.flush()
    # Install specializations only after a group of plain definitions
    # has finished binding. No initializer runs to construct a fast path.
    if run and selected and all(isinstance(n, ir.Define) and isinstance(n.value, (ir.Lambda, ir.Const))
                        for n, *_ in pending):
        _guard_public(compiler, definitions, selected)
    return result

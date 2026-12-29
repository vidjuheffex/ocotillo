"""Opt-in CPS evaluation using the compiler's normal library bindings.

A registry owns each program's source libraries. They contain live CPS
entries and must never replace a stock Python module or its on-disk cache.
"""

from types import ModuleType

from ocotillo import libraries
from ocotillo.lang import cps, ir, python_cps_dynamic as dynamic
from ocotillo.lang.expand import Expander, import_spec, written_definitions
from ocotillo.lang.module import Compiler, install_import, install_library_exports
from ocotillo.lang.read import SourceReader
from ocotillo.runtime.pairs import Pair


class Registry(libraries.Registry):
    def instantiate(self, library):
        name = library.name
        path = library.path
        if name in self.modules:
            return self.modules[name]
        if path is None or path == libraries.bundled_libraries().get(name):
            return super().instantiate(library)
        module = ModuleType(name)
        module.__file__ = str(path)
        env = vars(module)
        env[libraries.REGISTRY] = self
        self.modules[name] = module
        self.loading.add(name)
        try:
            compiler = Compiler(env, filename=str(path))
            with dynamic.foreign_frame():
                evaluate(compiler, path.read_text(encoding="utf-8"), str(path), library=library)
        except BaseException:
            del self.modules[name]
            raise
        finally:
            self.loading.remove(name)
        return module


def attach(compiler, filename, library_path):
    env = compiler.env
    if libraries.REGISTRY not in env:
        registry = Registry()
        registry.configuration = libraries.source_settings(filename, library_path=library_path)
        env[libraries.REGISTRY] = registry
    elif library_path:
        raise ValueError("set library_path on the first persistent evaluation")


def evaluate(compiler, source, filename, *, library=None):
    from ocotillo.lang.python_cps import _compile, _resolver

    compiler.filename = filename
    module = compiler.module
    env = compiler.env
    reader = SourceReader(source, filename)
    forms = list(reader)
    if library is not None:
        if (len(forms) != 1 or not isinstance(forms[0], Pair)
                or getattr(forms[0].car, "name", None) != "define-library" or not isinstance(forms[0].cdr, Pair)
                or (library.declaration is not None
                    and import_spec(forms[0].cdr.car) != library.declaration)):
            raise ImportError(f"expected define-library for {library.name}")
    expand = Expander(module, filename=filename, positions=reader.positions,
                      evaluate=compiler._value)
    nodes = []
    exports = None
    outer = module.upcoming
    module.upcoming = written_definitions(forms, dict(outer))
    try:
        for form in forms:
            for node in expand.toplevel(form):
                if isinstance(node, ir.Import):
                    if nodes:
                        raise SyntaxError("imports must precede expressions")
                    install_import(env, *node.specs)
                elif isinstance(node, ir.DefineSyntax):
                    if node.transformer is not None:
                        raise NotImplementedError("procedural macro in CPS source")
                    emitter = compiler._emitter
                    compiler._run(emitter.statements(node), filename, emitter)
                elif isinstance(node, ir.Exports):
                    exports = node
                else:
                    nodes.append(node)
    finally:
        module.upcoming = outer

    if library is not None and exports is None:
        raise ImportError(f"missing exports for {library.name}")
    definitions = {n.name for n in nodes if isinstance(n, ir.Define)}
    for n in cps.children(nodes):
        if isinstance(n, ir.SetGlobal) and (
                n.module is not None or (n.name not in definitions and n.name not in module.defined)):
            raise NotImplementedError("assignment outside program definitions")
    if not nodes or isinstance(nodes[-1], ir.Define):
        nodes.append(ir.Const(None))
    plan = cps.lower_program(nodes, _resolver(env, definitions))
    result = _compile(plan, env, frozenset(), True)()
    if exports is not None:
        install_library_exports(env, exports.specs, exports.assigned)
    return result

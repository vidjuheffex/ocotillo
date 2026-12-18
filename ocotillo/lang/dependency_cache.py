"""Private, bounded dependency templates for source-only editor analysis.

The first import group is a useful boundary: its providers are completely
expanded before their bindings are installed into the entry module. Save a
detached graph at that point, and reconstruct it on a subsequent request.
No live lexical environment, generated name, or mutable macro is shared
between expansions. Reader graphs and Python declaration metadata have
the same read-only contract as SourceCache.

This intentionally caches one complete group, not arbitrary fragments of a
live project. Exact-text overlays may participate; changed or closed
overlays invalidate the template. Nothing is persisted or executed.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, replace
from fractions import Fraction
from pathlib import Path
from types import ModuleType, SimpleNamespace

from ocotillo import libraries
from ocotillo.lang import expand, ir, syntax
from ocotillo.lang.analysis import ImportSite, Occurrence
from ocotillo.lang.python_sources import BUILTIN_RECEIVER_TYPES
from ocotillo.lang.source_cache import file_stamp
from ocotillo.lang.source_info import Binding, Source, Span
from ocotillo.runtime.pairs import Pair
from ocotillo.runtime.symbols import Symbol
from ocotillo.runtime.text import Character


_CONDITIONAL = object()
_MAX_OBJECTS = 300_000
_MAX_CHARS = 4_000_000

# These identities belong to the compiler, not to a workspace or snapshot.
_CORE = {id(value): value for value in (*expand.CORE.values(), expand.DOT_SYNTAX,
                                       syntax.MISSING)}
_ATOMIC = (str, int, float, complex, bool, bytes, type(None), Symbol,
           Fraction, Character, syntax.WrittenIdentifier, syntax.SourceSpan,
           Span, Source)
_PROJECT_FIELDS = ("providers", "envs", "labels", "python_modules", "imported",
                   "info", "aliases", "definitions", "occurrences",
                   "implicit_references", "declared_python", "static_macros", "static_definitions",
                   "generated_bindings")
_PYTHON_FIELDS = ("cache", "literal_exports", "methods", "mros")


class UnsupportedGraph(Exception):
    """Use ordinary expansion rather than approximating an unfamiliar graph."""


class GraphCopy:
    """Copy only compiler-owned graph types, with fresh hash-bearing identities.

    Deferred filling allows module/lexical environments and transformers to
    refer to one another. Alias hashes must be reconstructed, not copied:
    their binding key contains the identity of the introducing mark.
    """

    def __init__(self, conditional, replacement, trusted, ranges, providers):
        self.memo = dict(_CORE)
        self.memo.update((id(value), value) for value in trusted)
        self.memo[id(conditional)] = replacement
        # Parsed reader graphs are read-only in the source-only driver.
        self.memo.update((key, record[0]) for key, record in ranges.items())
        self.pending = []
        self.objects = 0
        # Module globals can be reached through a Binding before its provider.
        # Allocate all module dictionaries before following any graph edges.
        for provider in providers.values():
            target = ModuleType(provider.__name__)
            self.memo[id(provider)] = target
            self.memo[id(vars(provider))] = vars(target)
            self.pending.append((vars(provider), vars(target)))

    def clone(self, value):
        kind = type(value)
        if (kind in _ATOMIC or kind is ImportSite or kind is expand.Special
                or (kind is type and value in BUILTIN_RECEIVER_TYPES)):
            return value
        key = id(value)
        if key in self.memo:
            return self.memo[key]
        self.objects += 1
        if self.objects > _MAX_OBJECTS:
            raise UnsupportedGraph("dependency graph exceeds cache limit")
        pending = self.pending
        if kind is tuple:
            return tuple(self.clone(item) for item in value)
        if kind is frozenset:
            return frozenset(self.clone(item) for item in value)
        if kind is Occurrence:
            return replace(value, key=self.clone(value.key))
        if kind is syntax.Alias:
            result = syntax.Alias(self.clone(value.symbol), self.clone(value.mark))
        elif kind is syntax.Mark:
            result = syntax.Mark(None, self.clone(value.color))
            pending.append((value, result))
        elif kind is dict:
            result = {}
            pending.append((value, result))
        elif kind is defaultdict:
            if value.default_factory is not set:
                raise UnsupportedGraph("unknown default factory")
            result = defaultdict(set)
            pending.append((value, result))
        elif kind is list:
            result = []
            pending.append((value, result))
        elif kind is set:
            result = set()
            pending.append((value, result))
        elif kind is object:
            result = object()
        elif kind is bytearray:
            result = bytearray(value)
        elif kind in (syntax.ModuleEnv, syntax.FreshEnv, SimpleNamespace):
            result = kind.__new__(kind)
            if isinstance(result, syntax.ModuleEnv):
                syntax.ModuleEnv.instances.add(result)
            self.memo[id(vars(value))] = vars(result)
            pending.append((vars(value), vars(result)))
        elif (kind in (syntax.Env, syntax.Global, syntax.Binding, syntax.Serial, Pair, Binding,
                      ir.Variable, expand.PatternVariable)
              or kind in expand._MACROS or isinstance(value, ir.Node)):
            result = kind.__new__(kind)
            pending.append((value, result))
        elif isinstance(value, Path):
            return value
        else:
            raise UnsupportedGraph(f"unknown dependency graph type: {kind.__name__}")
        self.memo[key] = result
        return result

    def finish(self, fields):
        result = self.clone(fields)
        while self.pending:
            old, new = self.pending.pop()
            kind = type(old)
            if kind in (dict, defaultdict):
                new.update((self.clone(key), self.clone(value)) for key, value in old.items())
            elif kind is list:
                new.extend(self.clone(item) for item in old)
            elif kind is set:
                new.update(self.clone(item) for item in old)
            elif kind is syntax.Mark:
                new.env = self.clone(old.env)
            elif kind is Pair:
                # Copy the Scheme datum, not the runtime ephemeron storage
                # or the read-only weak-reference slot inherited by Pair.
                # Conditional associations belong to the original location.
                new.car = self.clone(old.car)
                new.cdr = self.clone(old.cdr)
            else:
                for cls in kind.__mro__:
                    for name in getattr(cls, "__slots__", ()):
                        if name == "_variables" and isinstance(old, expand.SyntaxRules):
                            # The keys are ids of rule datums, which may have
                            # been reconstructed. Meanings, in contrast, must
                            # retain the original resolution of every literal.
                            setattr(new, name, {})
                        elif hasattr(old, name):
                            setattr(new, name, self.clone(getattr(old, name)))
        return result


@dataclass(slots=True)
class Template:
    key: tuple
    fields: dict
    sources: dict
    documents: dict
    ranges: dict
    stamps: dict
    scheme_resolutions: dict
    include_resolutions: dict
    python_resolutions: dict
    python_sources: dict
    python_stamps: dict
    overlay_paths: frozenset


class DependencyCache:
    def __init__(self):
        self.template = None
        self.hits = 0
        self.misses = 0
        self.last_event = "not-eligible"

    @staticmethod
    def key(project, specs):
        return (project.path, project.configuration, project.python.roots, specs)

    @staticmethod
    def eligible(project):
        # No previously installed imports, local definitions, or other entry
        # state may leak into the template. An included fragment with an
        # inferred owner has a different context and uses the normal path.
        return (project.context_owner is None
                and len(project.envs) == 1 and len(project.providers) == 2
                and set(project.sources) == {str(project.path)}
                and not project.definitions and not project.imported
                and not project.aliases and not project.implicit_references
                and not project.receiver_types.invalid and not project.python.cache
                and not project.library_resolutions and not project.include_resolutions)

    @staticmethod
    def copy_graph(project, fields, ranges, conditional, replacement):
        copier = GraphCopy(conditional, replacement, project.trusted, ranges,
                           fields["project"]["providers"])
        return copier.finish(fields), copier.objects

    def save(self, project, specs):
        entry = str(project.path)
        sources = {path: source for path, source in project.sources.items() if path != entry}
        # No entry text, including a completion probe, may be part of a
        # dependency. A complete overlay is safe to retain with its exact
        # text; closing it must invalidate this graph rather than assume that
        # the saved file has the same contents.
        if (not sources or entry in {str(path) for path in project.library_resolutions.values()}
                or entry in {str(path) for path in project.include_resolutions.values()}
                or sum(len(source.text) for source in sources.values()) +
                   sum(len(source.text) for source in project.python.sources.values()) > _MAX_CHARS):
            self.last_event = "not-stored: source limit or entry dependency"
            return
        ranges = {key: record for key, record in project.ranges.items()
                  if record[1].file != entry}
        fields = {name: getattr(project, name) for name in _PROJECT_FIELDS}
        fields["envs"] = {name: env for name, env in project.envs.items()
                          if env is not project.receiver_types.entry}
        fields["labels"] = {env: label for env, label in project.labels.items()
                            if env is not project.receiver_types.entry}
        fields["occurrences"] = {event for event in project.occurrences if event.span.file != entry}
        fields = {"project": fields, "invalid": project.receiver_types.invalid,
                  "python": {name: getattr(project.python, name) for name in _PYTHON_FIELDS}}
        try:
            graph, _ = self.copy_graph(project, fields, ranges, project.conditional, _CONDITIONAL)
        except (UnsupportedGraph, RecursionError) as error:
            self.last_event = f"not-stored: {error}"
            return
        self.template = Template(
            self.key(project, specs), graph, sources,
            {key: record for key, record in project.documents.items() if key[0] != entry},
            ranges, {path: stamp for path, stamp in project.stamps.items() if path != entry},
            dict(project.library_resolutions), dict(project.include_resolutions),
            dict(project.python.resolutions), dict(project.python.sources),
            dict(project.python.stamps),
            frozenset(sources.keys() & project.overlays.keys()),
        )
        self.last_event = "stored"

    def miss(self, reason):
        self.misses += 1
        self.last_event = f"miss: {reason}"
        return False

    def restore(self, project, specs):
        cached = self.template
        if cached is None:
            return self.miss("no template")
        if cached.key != self.key(project, specs):
            return self.miss("entry context or imports changed")
        # Eligibility guarantees the entry is the only recorded source and
        # the template excludes it. Charge each restored dependency once.
        source_chars = sum(len(source.text) for source in cached.sources.values())
        if source_chars > project.remaining_source_chars:
            return self.miss("source character budget")
        # All open buffers are sent as overlays, not just modified buffers.
        # A newly opened file with identical text may reuse a disk template.
        # A template built from an overlay cannot stand in for disk content
        # after that overlay has been closed.
        if (cached.overlay_paths - project.overlays.keys()
                or any(project.overlays[path] != cached.sources[path].text
                       for path in cached.sources.keys() & project.overlays.keys())):
            return self.miss("dependency overlay changed")
        if any(file_stamp(Path(path)) != stamp
               for path, stamp in (cached.stamps | cached.python_stamps).items()):
            return self.miss("source stamps changed")
        if (any(libraries.find(spec, configuration=project.configuration).path != path
                for spec, path in cached.scheme_resolutions.items())
                or any(Path(path).resolve() != resolved
                       for path, resolved in cached.include_resolutions.items())
                or any(project.python.locate(name) != path
                       for name, path in cached.python_resolutions.items())):
            return self.miss("source resolution changed")
        try:
            graph, cost = self.copy_graph(project, cached.fields, cached.ranges,
                                          _CONDITIONAL, project.conditional)
        except (UnsupportedGraph, RecursionError) as error:
            self.template = None
            return self.miss(f"cannot reconstruct: {error}")
        if cost > project.remaining:
            return self.miss("work budget")
        # Charge reconstruction, rather than expansion that did not occur.
        project.step(cost)
        for name, value in graph["project"].items():
            if name == "python_modules":
                project.python_modules = value
            else:
                getattr(project, name).update(value)
        project.core = project.providers["ocotillo.lang.core"]
        project.receiver_types.invalid.update(graph["invalid"])
        for name, value in graph["python"].items():
            getattr(project.python, name).update(value)
        project.remaining_source_chars -= source_chars
        project.sources.update(cached.sources)
        project.documents.update(cached.documents)
        project.ranges.update(cached.ranges)
        project.stamps.update(cached.stamps)
        project.library_resolutions.update(cached.scheme_resolutions)
        project.include_resolutions.update(cached.include_resolutions)
        project.python.resolutions.update(cached.python_resolutions)
        project.python.sources.update(cached.python_sources)
        project.python.stamps.update(cached.python_stamps)
        self.hits += 1
        self.last_event = "hit"
        return True

"""Bounded, on-demand workspace binding queries and verified rename.

Ordinary editor analysis remains document-local. A refactoring request builds
a separate index of actual compiler identities, keyed across independent
expansions by written declaration provenance, never identifier spelling alone.
Rename is intentionally conservative: source edits are returned only after a
second expansion proves that all indexed occurrences preserve their bindings.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from collections import defaultdict
from pathlib import Path
from time import monotonic

from ocotillo import names
from ocotillo.lang import expand, ir, module
from ocotillo.lang.analysis import AnalysisExpander, Occurrence, ProjectAnalysis
from ocotillo.lang.completion import lsp_position, offset_at
from ocotillo.lang.read import LocatedSourceReader
from ocotillo.lang.source_cache import SourceCache, file_stamp
from ocotillo.lang.source_info import Source
from ocotillo.lang.syntax import Alias, ModuleEnv, identifier_span, root

MAX_FILES = 512
MAX_ENTRIES = 32768
MAX_TEXT = 8_000_000
MAX_EVENTS = 250_000
MAX_CONTEXT_EVENTS = 500_000
MAX_STAMPS = 32_768
# Leave time for the current expansion and response before clients' usual
# ten-second synchronous RPC timeout. Checked between compiler contexts.
REFERENCE_SECONDS = 5.0
SUFFIXES = {".scm", ".sld"}
SKIP = {"build", "dist", "venv", "node_modules", "__pycache__"}
IDENTIFIER = re.compile(r"[A-Za-z_][A-Za-z0-9_?!-]*\Z")


class WorkspaceError(ValueError):
    """An incomplete or unsafe workspace operation."""


def git_source_files(root):
    """Use Git's tracked and nonignored source inventory, when available.

    No shell, hooks, filesystem-monitor command or workspace Python is run.
    The source list is checked again when certifying a cached index, including
    after ignore changes, installations and untracked file creation.
    """
    if not any((directory / ".git").exists() for directory in (root, *root.parents)):
        return None
    executable = shutil.which("git")
    if executable is None:
        return None
    try:
        result = subprocess.run(
            [executable, "--no-optional-locks", "-c", "core.fsmonitor=false",
             "-c", "core.untrackedCache=false", "-C", str(root),
             "ls-files", "-z", "--cached", "--others", "--exclude-standard",
             "--", "*.scm", "*.sld"],
            capture_output=True, check=True, timeout=3,
        )
    except (OSError, subprocess.SubprocessError) as error:
        raise WorkspaceError(f"cannot enumerate Git source files under {root}: {error}") from error
    paths = set()
    for raw in result.stdout.split(b"\0"):
        if not raw:
            continue
        relative = Path(os.fsdecode(raw))
        if (relative.is_absolute() or ".." in relative.parts
                or relative.suffix not in SUFFIXES
                or any(part.startswith(".") or part in SKIP for part in relative.parts)):
            continue
        paths.add(root / relative)
        if len(paths) > MAX_FILES:
            raise WorkspaceError(f"workspace exceeds its {MAX_FILES}-file limit")
    return tuple(sorted(paths))


class WorkspaceExpander(AnalysisExpander):
    def __init__(self, *args):
        super().__init__(*args)
        self.written_imports = {}
        self.written_exports = []

    def import_node(self, specs):
        node = super().import_node(specs)
        self.written_imports[node] = tuple(specs)
        return node

    def export_spec(self, datum):
        spec = super().export_spec(datum)
        self.written_exports.append(datum)
        return spec


class WorkspaceAnalysis(ProjectAnalysis):
    expander_class = WorkspaceExpander

    def __init__(self, *args, **kwargs):
        self.transformed = set()
        self.generated = set()
        super().__init__(*args, **kwargs)

    def observe(self, identifier, binding, role, env):
        # A written argument can acquire a neutral mark from a macro; a
        # colored mark introduces syntax whose edit may affect multiple uses.
        marked = identifier
        while type(marked) is Alias:
            if marked.mark.color is not None:
                self.generated.add(self.key_for(binding))
                break
            marked = marked.symbol
        if identifier_span(identifier) is None:
            self.generated.add(self.key_for(binding))
        super().observe(identifier, binding, role, env)

    def record(self, identifier, key, role):
        span = identifier_span(identifier)
        if span is None or key is None:
            return
        self.occurrences.add(Occurrence(root(identifier).name, span, role, key))

    def import_key(self, plan, identifier):
        values, macros, _ = plan
        name = names.munge(root(identifier).name)
        if name in macros:
            return macros[name]
        if name in values:
            return self.origin_key(*values[name][1])
        return None

    def record_import(self, datum):
        spec = expand.import_spec(datum)
        if not isinstance(spec, tuple) or len(spec) < 2:
            return
        operator = names.restore_keyword(spec[0]) if isinstance(spec[0], str) else None
        if operator not in module.IMPORT_SET_OPERATORS:
            return
        parts = expand.list_items(datum)
        inner = parts[1]
        # A native Python only-import can declare unknown attributes. The
        # existing analyzer handles those; rename never edits Python names.
        if not isinstance(spec[1], str):
            self.record_import(inner)
        if operator == "prefix":
            values, macros, _ = module._import_plan(
                spec, origins=True, provider=self.provider)
            self.transformed.update(self.origin_key(*origin) for _, origin in values.values())
            self.transformed.update(macros.values())
            return
        if isinstance(spec[1], str):
            return
        plan = module._import_plan(spec[1], origins=True, provider=self.provider)
        if operator in ("only", "except"):
            for identifier in parts[2:]:
                self.record(identifier, self.import_key(plan, identifier), "import")
        elif operator == "rename":
            for clause in parts[2:]:
                old, new = expand.list_items(clause)
                key = self.import_key(plan, old)
                self.record(old, key, "import")
                self.record(new, key, "import-alias")
                self.transformed.add(key)

    def stage_import(self, expander, node):
        super().stage_import(expander, node)
        for datum in expander.written_imports.get(node, ()):
            try:
                self.record_import(datum)
            except (SyntaxError, ImportError, NameError, OSError, ValueError, TypeError) as error:
                # If a transformed declaration cannot be inspected, do not
                # certify a workspace rename using incomplete information.
                self.diagnose(expander.filename, str(error), self.span_of(datum),
                              code="workspace-import", severity=3)

    def stage(self, expander, node):
        super().stage(expander, node)
        if type(node) is ir.Exports:
            env = expander.module
            for datum in expander.written_exports:
                if expand.identifier_q(datum):
                    internal = external = datum
                else:
                    _, internal, external = expand.list_items(datum)
                name = names.munge(root(internal).name)
                key = env.macros.get(name)
                if key is None:
                    key = self.global_key(env, name)
                self.record(internal, key, "export")
                if internal is not external:
                    self.record(external, key, "export-alias")
                    self.transformed.add(key)
            expander.written_exports.clear()


def span_key(span):
    return (span.file, span.start, span.end)


def binding_identity(project, key, spelling):
    item = project.info.get(key)
    definitions = tuple(sorted(span_key(span) for span in project.definitions.get(key, ())))
    if item is not None and item.language == "scheme" and definitions:
        return ("scheme", item.origin, item.scope, definitions)
    if (isinstance(key, tuple) and key and key[0] in ("python", "python-method")
            and all(isinstance(part, str) for part in key)):
        return ("external", *key)
    if item is not None and item.status == "resolved":
        return ("external", item.language, item.origin, item.name)
    return ("unknown", spelling)


def written_tokens(source):
    """Collect actual written identifiers, not comment or string substrings."""
    identifiers = {}
    aliases = set()
    includes = set()
    explicit = False
    reader = LocatedSourceReader(source.text, str(source.path))
    for form in reader:
        declarations = [form]
        while declarations:
            declaration = declarations.pop()
            items = declaration.items
            if items and items[0].symbol in ("import", "define-library"):
                explicit = True
            elif items and items[0].symbol == "begin":
                declarations.extend(items[1:])
        pending = [form]
        while pending:
            node = pending.pop()
            if node.symbol is not None:
                identifiers[(str(source.path), node.start, node.end)] = node.symbol
            items = node.items
            if items and items[0].symbol == "rename":
                # Only a scheduling hint: actual reference identity is
                # established by the compiler, never these spellings.
                if len(items) == 3 and items[1].symbol and items[2].symbol:
                    aliases.add((items[1].symbol, items[2].symbol))
                for clause in items[2:]:
                    pair = clause.items
                    if len(pair) == 2 and pair[0].symbol and pair[1].symbol:
                        aliases.add((pair[0].symbol, pair[1].symbol))
            elif items and items[0].symbol in ("include", "include-ci", "include-library-declarations"):
                for item in items[1:]:
                    if isinstance(item.datum, str):
                        try:
                            includes.add(str((source.path.parent / item.datum).resolve()))
                        except (OSError, ValueError, RuntimeError):
                            pass
            pending.extend(node.children)
        reader.forget()
    return explicit, identifiers, aliases, includes


class WorkspaceIndex:
    def __init__(self, roots, entry, overlays, library_path, reads, *,
                 references_only=False, context_only=False):
        self.roots = tuple(Path(root).resolve() for root in roots)
        self.references_only = references_only
        self.context_only = context_only
        self.git_inventories = {}
        self.overlays = overlays
        self.library_path = library_path
        self.stamps = {}
        self.sources = {}
        self.events = defaultdict(set)
        self.contexts = {}
        self.context_events = 0
        self.unsafe = set()
        self.ambiguous = set()
        self.namespaces = []
        self.namespace_events = 0
        self.tokens = {}
        self.alias_spellings = set()
        self.includes = {}
        self.entries = []
        self.inventory_complete = False
        self.done = set()
        self.entry_complete = {}
        self.private_bindings = {}
        self.private_library_bindings = {}
        self.direct_contexts = set()
        self.explicit_sources = set()
        self.scheme_covered = set()
        self.reference_partial = None
        self.complete = True
        self.incomplete = None
        self.analyzed = set()
        self.reads = reads
        if references_only or context_only:
            # An ordinary local/private operation can use the enclosing
            # compiler context without enumerating unrelated project files.
            path = Path(entry)
            if path.suffix not in SUFFIXES or not self.contains(path):
                raise WorkspaceError("document is outside the indexed Scheme workspace")
            self.read(path)
            if context_only:
                self.analyze(path)
                for source in self.sources.values():
                    self.scan_tokens(source)
                if not self.fresh():
                    raise WorkspaceError("source changed during context analysis")
            return
        self.inventory(entry)
        for path in self.entries:
            self.analyze(path)
        # A selected included fragment is normally already indexed through
        # its owner(s). Fall back to the compiler's include-context discovery
        # only when none of those entries provided its context.
        if entry not in self.analyzed:
            self.analyze(Path(entry))
        if not self.fresh():
            raise WorkspaceError("workspace changed during indexing; retry the request")

    def inventory(self, entry):
        if self.inventory_complete:
            return
        paths = self.discover(entry)
        for path in paths:
            source = self.read(path)
            explicit = self.scan_tokens(source)
            if (explicit or path.suffix == ".sld") and path not in self.entries:
                self.entries.append(path)
        self.inventory_complete = True
        if not self.fresh():
            raise WorkspaceError("workspace changed during indexing; retry the request")

    def scan_tokens(self, source):
        path = source.path
        try:
            explicit, tokens, aliases, includes = written_tokens(source)
            self.tokens.update(tokens)
            self.alias_spellings.update(aliases)
            self.includes[str(path)] = includes
            if explicit:
                self.explicit_sources.add(str(path))
            return explicit
        except (SyntaxError, ValueError, RecursionError, UnicodeError):
            self.complete = False
            self.incomplete = self.incomplete or f"unreadable syntax in {path.name}"
            return False

    def contains(self, path):
        return any(path.is_relative_to(root) for root in self.roots)

    def stamp(self, path, stamp):
        self.stamps.setdefault(str(path), stamp)
        if len(self.stamps) > MAX_STAMPS:
            raise WorkspaceError("workspace resolution exceeds its stamp limit")

    def discover(self, entry):
        paths = set()
        pending = []
        for root in self.roots:
            files = git_source_files(root)
            if files is None:
                pending.append(root)
                continue
            self.git_inventories[root] = files
            self.stamp(root, file_stamp(root))
            for original in files:
                self.stamp(original, file_stamp(original))
                if original.is_file():
                    path = original.resolve()
                    if self.contains(path):
                        paths.add(path)
        visited = set()
        count = 0
        while pending:
            directory = pending.pop()
            if directory in visited:
                continue
            visited.add(directory)
            self.stamp(directory, file_stamp(directory))
            try:
                with os.scandir(directory) as listing:
                    for item in listing:
                        count += 1
                        if count > MAX_ENTRIES:
                            raise WorkspaceError("workspace exceeds its directory-entry limit")
                        if item.name.startswith(".") or item.name in SKIP:
                            continue
                        path = Path(item.path)
                        if item.is_dir(follow_symlinks=False):
                            pending.append(path)
                        elif path.suffix in SUFFIXES and item.is_file():
                            path = path.resolve()
                            if self.contains(path):
                                paths.add(path)
            except OSError as error:
                raise WorkspaceError(f"cannot enumerate workspace directory: {directory}") from error
        for name in (*self.overlays, *self.sources, entry):
            path = Path(name)
            if path.suffix in SUFFIXES and self.contains(path):
                paths.add(path)
        if Path(entry) not in paths:
            raise WorkspaceError("document is outside the indexed Scheme workspace")
        if len(paths) > MAX_FILES:
            raise WorkspaceError(f"workspace exceeds its {MAX_FILES}-file limit")
        return sorted(paths)

    def read(self, path):
        if str(path) in self.sources:
            return self.sources[str(path)]
        before = file_stamp(path)
        self.stamp(path, before)
        text = self.overlays.get(str(path))
        if text is None:
            try:
                with path.open(encoding="utf-8") as stream:
                    text = stream.read(MAX_TEXT + 1)
            except (OSError, UnicodeError) as error:
                raise WorkspaceError(f"cannot read workspace source: {path}") from error
        if len(text) > 2_000_000 or sum(len(s.text) for s in self.sources.values()) + len(text) > MAX_TEXT:
            raise WorkspaceError("workspace exceeds its source-size limit")
        source = Source(path, text)
        self.sources[str(path)] = source
        return source

    def analyze(self, path):
        if str(path) in self.done:
            return
        project = WorkspaceAnalysis(
            path, text=self.sources[str(path)].text, overlays=self.overlays,
            library_path=self.library_path, source_cache=self.reads,
        )
        if (self.references_only or self.context_only) and not self.inventory_complete:
            # A complete compiler context includes its actual dependencies
            # and literal includes. Add their source texts directly, without
            # reading or expanding the rest of the project.
            for name, source in project.sources.items():
                if name not in self.sources and self.contains(source.path) and source.path.suffix in SUFFIXES:
                    if sum(len(item.text) for item in self.sources.values()) + len(source.text) > MAX_TEXT:
                        raise WorkspaceError("context exceeds its source-size limit")
                    self.sources[name] = source
        self.complete &= project.complete and not project.context_unavailable
        if not project.complete or project.context_unavailable:
            diagnostic = next((d["message"] for d in project.diagnostics), "unknown include context")
            self.incomplete = self.incomplete or f"{path.name}: {diagnostic}"
        self.analyzed.update(project.sources)
        self.done.add(str(path))
        self.entry_complete[str(path)] = project.complete and not project.context_unavailable
        context = (None if self.references_only else
                   self.contexts.setdefault(str(path), defaultdict(set)))
        for file, stamp in (project.stamps | project.python.stamps).items():
            self.stamp(file, stamp)
        identities = {}
        seen = {}
        for event in project.occurrences:
            if self.references_only and event.span.file not in self.sources:
                continue
            identity = identities.get(event.key)
            if identity is None:
                identity = binding_identity(project, event.key, event.name)
                identities[event.key] = identity
                previous = seen.setdefault(identity, event.key)
                if previous != event.key:
                    self.unsafe.add(identity)
                    self.ambiguous.add(identity)
                if event.key in project.generated or event.key in project.transformed:
                    self.unsafe.add(identity)
            if event.span.file not in self.sources:
                # A workspace definition used from a source dependency outside
                # the indexed roots cannot be completely rewritten by us.
                if identity[0] == "scheme" and any(
                        span[0] in self.sources for span in identity[3]):
                    self.unsafe.add(identity)
                continue
            span = span_key(event.span)
            pair = identity, event.role
            self.events[span].add(pair)
            if context is not None and pair not in context[span]:
                context[span].add(pair)
                self.context_events += 1
            if len(self.events) > MAX_EVENTS or self.context_events > MAX_CONTEXT_EVENTS:
                raise WorkspaceError("workspace exceeds its occurrence limit")
        if self.entry_complete[str(path)]:
            # A non-exported module variable cannot be imported as a Scheme
            # binding. Exported syntax can expose a private helper hygienically.
            entry_env = ModuleEnv.of(vars(project.entry))
            if project.context_owner is None:
                self.direct_contexts.add(str(path))
            if not entry_env.globals.get("__scheme_macros__"):
                exports = {project.global_key(ModuleEnv.of(binding.globals), binding.name)
                           for binding in entry_env.globals.get(module.EXPORT_TABLE, {}).values()}
                private = self.private_bindings[str(path)] = {
                    identity for key, identity in identities.items()
                    if isinstance(key, tuple) and len(key) == 2 and key[0] is entry_env
                    and identity[0] == "scheme" and identity[2] == "module"
                    and key not in exports and key not in project.generated
                    and key not in project.transformed
                }
                if module.EXPORT_TABLE in entry_env.globals:
                    self.private_library_bindings[str(path)] = private
            if self.references_only:
                # Reuse equivalent directory-context coverage for Scheme
                # references, not for validating a prospective rename.
                for spec, library in project.library_resolutions.items():
                    if (spec in project.providers and library is not None
                            and library.parent == path.parent
                            and str(library) in self.sources):
                        self.scheme_covered.add(str(library))
        if self.references_only:
            return
        # Imports and definitions that have no written references can still
        # collide with a new name. Record compiler-provided module namespaces
        # (including earlier imports), not a second lexical scope engine.
        namespaces = defaultdict(lambda: defaultdict(set))

        def note(env, name, key):
            identity = identities.get(key)
            if identity is None:
                identity = binding_identity(project, key, names.demunge(name))
            namespaces[env][name].add(identity)

        for env in project.envs.values():
            for name in env.defined.keys() | env.origins.keys() | env.macros.keys():
                key = env.macros.get(name)
                note(env, name, key if key is not None else project.global_key(env, name))
        for env, name, key in project.imported:
            note(env, name, key)
        for namespace in namespaces.values():
            members = set().union(*namespace.values()) if namespace else set()
            if not any(identity[0] == "scheme" and any(
                    span[0] in self.sources for span in identity[3]) for identity in members):
                continue
            self.namespace_events += sum(map(len, namespace.values()))
            if self.namespace_events > MAX_CONTEXT_EVENTS:
                raise WorkspaceError("workspace exceeds its namespace limit")
            self.namespaces.append((members, dict(namespace)))

        # A prefixed/renamed binding may be imported but not used. Record the
        # constraint even when it had no written occurrence at the importer.
        for key in project.generated | project.transformed:
            if key in project.definitions:
                self.unsafe.add(binding_identity(project, key, ""))

    def fresh(self):
        if not all(file_stamp(Path(path)) == stamp for path, stamp in self.stamps.items()):
            return False
        try:
            return all(git_source_files(root) == paths
                       for root, paths in self.git_inventories.items())
        except WorkspaceError:
            return False

    def selected(self, path, position):
        offset = offset_at(self.sources[path], position)
        locations = [span for span in self.events
                     if span[0] == path and span[1] <= offset < span[2]]
        if len(locations) != 1:
            return None, set()
        span = locations[0]
        return span, {identity for identity, _ in self.events[span]}

    def location(self, span):
        path, start, end = span
        source = self.sources.get(path)
        if source is None:
            # External declaration locations are read only when requested;
            # their source stamps were captured by the original analysis.
            try:
                text = self.overlays.get(path)
                if text is None:
                    with Path(path).open(encoding="utf-8") as stream:
                        text = stream.read(2_000_001)
                if len(text) > 2_000_000:
                    return None
                source = Source(Path(path), text)
            except (OSError, UnicodeError):
                return None
        return {"uri": Path(path).as_uri(), "range": {
            "start": lsp_position(source, start), "end": lsp_position(source, end)}}

    def reference_priority(self, names_):
        """Prioritize possible written spellings and owners, never exclude a file.

        A prefix can change the beginning of a spelling. Follow literal rename
        clauses to find likely aliases too. This is solely a work-order hint;
        all remaining entry contexts are still eligible.
        """
        spellings = set(names_)
        while len(spellings) < 512:
            extra = {new for old, new in self.alias_spellings
                     if any(old.endswith(name) for name in spellings)}
            if extra <= spellings:
                break
            spellings.update(extra)
        likely = {path for path, source in self.sources.items()
                  if any(name in source.text for name in spellings)}
        while True:
            # Include owners may contain no occurrences of a name themselves.
            owners = {owner for owner, included in self.includes.items() if included & likely}
            if owners <= likely:
                break
            likely.update(owners)
        return sorted(self.entries, key=lambda p: (str(p) not in likely, str(p)))

    def collect_references(self, path, position, deadline):
        self.reference_partial = None
        # Establish the selected binding before spending time on other files.
        # For included fragments the ordinary analyzer resolves their owner,
        # and the remaining workspace contexts can still contribute.
        if path not in self.done:
            self.analyze(Path(path))
        selected, identities = self.selected(path, position)
        private = self.private_bindings.get(path, ())
        if (identities and self.entry_complete.get(path)
                and all(key[0] == "scheme" and (key[2] == "local" or key in private)
                        and key not in self.unsafe and key not in self.ambiguous
                        for key in identities)):
            # Ordinary lexical variables and private module variables with no
            # exported macro cannot escape this compiler context through an
            # import. The enclosing expansion includes their written uses,
            # even those in included sources.
            return

        spellings = set()
        if selected is not None:
            spellings.add(self.tokens.get(selected, self.sources[path].text[selected[1]:selected[2]]))
        # When all possible meanings are unknown, document-local lookup is
        # more honest than equating unrelated unresolved names.
        if identities and all(key[0] == "unknown" for key in identities):
            return
        try:
            self.inventory(path)
        except WorkspaceError as error:
            self.reference_partial = f"Workspace references are partial: {error}"
            return
        for key in identities:
            if key[0] == "scheme":
                for definition in key[3]:
                    if (name := self.tokens.get(definition)):
                        spellings.add(name)
        scheme_only = bool(identities) and all(key[0] == "scheme" for key in identities)
        for candidate in self.reference_priority(spellings):
            if (str(candidate) in self.done
                    or (scheme_only and str(candidate) in self.scheme_covered)):
                continue
            if monotonic() >= deadline:
                self.reference_partial = (
                    "Workspace references are partial: the search reached its time budget. "
                    "Repeat Find References to continue indexing unchanged files."
                )
                break
            try:
                self.analyze(candidate)
            except WorkspaceError as error:
                self.reference_partial = f"Workspace references are partial: {error}"
                break
        if self.reference_partial is None and not self.complete:
            self.reference_partial = (
                "Workspace references may be incomplete: " + (self.incomplete or "incomplete source analysis")
            )

    def references(self, path, position, include_declaration, *, deadline=None):
        if self.references_only:
            self.collect_references(path, position, deadline if deadline is not None
                                    else monotonic() + REFERENCE_SECONDS)
        _, identities = self.selected(path, position)
        identities = {key for key in identities
                      if key[0] != "unknown" and key not in self.ambiguous}
        spans = {span for span, events in self.events.items()
                 if any(key in identities and (include_declaration or role != "definition")
                        for key, role in events)}
        if include_declaration:
            for key in identities:
                if key[0] == "scheme":
                    spans.update(key[3])
        return [location for span in sorted(spans)
                if (location := self.location(span)) is not None]

    def local_rename_eligible(self, path, position):
        """Prove that the target is confined to its directly analyzed source.

        Included/shared declarations and exported bindings need the complete
        workspace graph. Dynamic access from Python/eval is outside the
        source-only refactoring contract in either mode.
        """
        if path not in self.direct_contexts or path not in self.explicit_sources:
            return False
        _, keys = self.selected(path, position)
        if len(keys) != 1:
            return False
        key, = keys
        if (key[0] != "scheme" or len(key[3]) != 1
                or key[3][0][0] != path
                or (key[2] != "local" and key not in self.private_library_bindings.get(path, ()))):
            return False
        return all(span[0] == path for span, events in self.events.items()
                   if any(identity == key for identity, _ in events))

    def rename_target(self, path, position):
        selected, keys = self.selected(path, position)
        if len(keys) != 1:
            raise WorkspaceError("rename requires one unambiguous written binding")
        key, = keys
        if key[0] != "scheme" or len(key[3]) != 1:
            raise WorkspaceError("rename requires a uniquely declared Scheme binding")
        if self.context_only and not self.local_rename_eligible(path, position):
            raise WorkspaceError("rename requires a complete workspace context")
        if key in self.unsafe:
            raise WorkspaceError("rename of generated or transformed import/export bindings is not supported")
        if not self.complete:
            raise WorkspaceError("cannot verify rename in an incomplete workspace: " + (self.incomplete or ""))
        declaration, = key[3]
        if declaration[0] not in self.sources:
            raise WorkspaceError("cannot rename a declaration outside the workspace")
        spans = sorted(span for span, events in self.events.items()
                       if any(identity == key for identity, _ in events))
        name = self.sources[declaration[0]].text[declaration[1]:declaration[2]]
        if not IDENTIFIER.fullmatch(name):
            raise WorkspaceError("rename supports plain written identifiers only")
        for span in spans:
            file, start, end = span
            if (self.sources[file].text[start:end] != name
                    or {identity for identity, _ in self.events[span]} != {key}
                    or self.tokens.get(span) != name):
                raise WorkspaceError("rename involves ambiguous or nonliteral written occurrences")
        # Inactive branches, unused macro templates, datum syntax and other
        # unobserved occurrences cannot be certified by expansion alone.
        if any(spelling == name and span not in self.events
               for span, spelling in self.tokens.items()):
            raise WorkspaceError("unindexed occurrences prevent a safe rename")
        return selected, key, name, spans

    def prepare(self, path, position):
        selected, _, name, _ = self.rename_target(path, position)
        return {"range": self.location(selected)["range"], "placeholder": name}

    def rename(self, path, position, new_name):
        selected, key, old_name, spans = self.rename_target(path, position)
        if not isinstance(new_name, str) or not IDENTIFIER.fullmatch(new_name):
            raise WorkspaceError("new name must be a plain Scheme identifier")
        if old_name == new_name:
            return []
        munged = names.munge(new_name)
        if any(key in members and namespace.get(munged, set()) - {key}
               for members, namespace in self.namespaces):
            raise WorkspaceError("new name collides with a module binding or import")
        if any(spelling == new_name and span not in self.events
               for span, spelling in self.tokens.items()):
            raise WorkspaceError("new name occurs in unindexed source")
        edits = defaultdict(list)
        for file, start, end in spans:
            edits[file].append((start, end))
        overlays = dict(self.overlays)
        for file, ranges in edits.items():
            text = self.sources[file].text
            for start, end in reversed(ranges):
                text = text[:start] + new_name + text[end:]
            overlays[file] = text
        proposed = WorkspaceIndex(self.roots, path, overlays, self.library_path, self.reads,
                                  context_only=self.context_only)
        if not proposed.complete:
            raise WorkspaceError("rename would make workspace analysis incomplete: " + (proposed.incomplete or ""))

        def move(span):
            file, start, end = span
            def shift(offset):
                return offset + sum(len(new_name) - (b - a)
                                    for a, b in edits.get(file, ()) if b <= offset)
            return file, shift(start), shift(end)

        def identity_after(identity):
            if identity[0] != "scheme":
                return identity
            return (*identity[:3], tuple(move(span) for span in identity[3]))

        # Compare each entry's graph, not just their union: two consumers of
        # an included fragment must not mask a context-specific binding change.
        expected = {
            entry: {move(span): {(identity_after(identity), role) for identity, role in events}
                    for span, events in context.items()}
            for entry, context in self.contexts.items()
        }
        if expected != proposed.contexts or identity_after(key) in proposed.unsafe:
            raise WorkspaceError("rename would change binding resolution or capture another identifier")
        if (self.context_only and key[2] != "local"
                and identity_after(key) not in proposed.private_library_bindings.get(path, ())):
            raise WorkspaceError("rename would change the binding's private scope")
        if not self.fresh() or not proposed.fresh():
            raise WorkspaceError("workspace changed during rename validation")
        return [{**self.location(span), "newText": new_name} for span in spans]


class WorkspaceCache:
    def __init__(self):
        self.index = None
        self.reads = SourceCache()

    def query(self, request):
        deadline = monotonic() + REFERENCE_SECONDS
        options = request["workspace"]
        path = request["path"]
        roots = tuple(options["roots"])
        overlays = dict(request.get("overlays") or {})
        if request.get("text") is not None:
            overlays[path] = request["text"]
        library_path = tuple(request.get("library_path", ()))
        index = self.index
        try:
            method, position = options["method"], options["position"]
            references_only = method == "references"
            if (index is None or index.roots != tuple(Path(root).resolve() for root in roots)
                    or index.overlays != overlays or index.library_path != library_path
                    or index.references_only != references_only
                    or path not in index.sources or not index.fresh()):
                index = WorkspaceIndex(roots, path, overlays, library_path, self.reads,
                                       references_only=references_only,
                                       context_only=not references_only)
                self.index = index
            if (not references_only and index.context_only
                    and not index.local_rename_eligible(path, position)):
                # In a directly written module, a missing dependency cannot
                # be repaired by scanning unrelated files. Report the actual
                # incomplete context rather than a secondary inventory limit.
                if path in index.explicit_sources and not index.complete:
                    raise WorkspaceError("cannot verify rename in an incomplete context: " +
                                         (index.incomplete or "incomplete source analysis"))
                # Shared and included bindings still require full validation;
                # never use the partial reference index to authorize edits.
                index = WorkspaceIndex(roots, path, overlays, library_path, self.reads)
                self.index = index
            if method == "references":
                result = index.references(path, position, options.get("includeDeclaration", False),
                                          deadline=deadline)
            elif method == "prepareRename":
                result = index.prepare(path, position)
            elif method == "rename":
                result = index.rename(path, position, options.get("newName"))
            else:
                raise WorkspaceError("unsupported workspace query")
            if not index.fresh():
                raise WorkspaceError("workspace changed during query")
            result = {"workspace": result, "stamps": index.stamps}
            if references_only:
                _, keys = index.selected(path, position)
                result["local_fallback"] = (not keys or any(
                    key[0] != "scheme" or key in index.ambiguous for key in keys))
            if references_only and index.reference_partial is not None:
                result["partial"] = index.reference_partial
            return result
        except WorkspaceError as error:
            return {"workspace_error": str(error)}

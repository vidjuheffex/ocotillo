"""Ocotillo's language server (LSP over stdio)."""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from queue import Empty, Queue
from threading import Event, Lock, Thread
from time import monotonic
from collections import OrderedDict, defaultdict
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import url2pathname

from ocotillo import __version__
from ocotillo.lang.source_cache import file_stamp
from ocotillo.lsp.protocol import ProtocolError, read_message, write_message
from ocotillo.lsp.worker_client import WorkerClient

MAX_DOCUMENT = 2_000_000
MAX_OPEN_TEXT = 6_000_000
MAX_DOCUMENTS = 128
MAX_SNAPSHOTS = 4
MAX_PENDING_MESSAGES = 8
DIAGNOSTIC_DELAY = 0.4


def path_from_uri(uri):
    parsed = urlsplit(uri)
    if parsed.scheme != "file" or parsed.netloc not in ("", "localhost"):
        raise ValueError("only local file URIs are supported")
    return str(Path(url2pathname(parsed.path)).resolve())


def point(position):
    line, character = position["line"], position["character"]
    if type(line) is not int or type(character) is not int or line < 0 or character < 0:
        raise ValueError("invalid position")
    return line, character


def edit_offset(text, position):
    """Convert a UTF-16 edit position into a character offset."""
    line, character = point(position)
    start = 0
    for _ in range(line):
        newline = text.find("\n", start)
        if newline < 0:
            raise ValueError("edit line is outside the document")
        start = newline + 1
    end = text.find("\n", start)
    if end < 0:
        end = len(text)
    elif end > start and text[end - 1] == "\r":
        end -= 1
    if text.isascii():
        return min(start + character, end)
    units = 0
    for index in range(start, end):
        if units == character:
            return index
        units += 2 if ord(text[index]) > 0xffff else 1
        if units > character:
            raise ValueError("edit position splits a UTF-16 surrogate pair")
    # LSP positions past the end of a line refer to its end.
    return end


def apply_changes(text, changes):
    """LSP incremental ranges refer to the result of preceding changes."""
    if not isinstance(changes, list) or not changes:
        raise ValueError("missing document changes")
    for change in changes:
        replacement = change["text"]
        if not isinstance(replacement, str):
            raise ValueError("document change must contain text")
        if "range" not in change:
            # Retain compatibility with clients sending full text.
            text = replacement
        else:
            start = edit_offset(text, change["range"]["start"])
            end = edit_offset(text, change["range"]["end"])
            if start > end:
                raise ValueError("edit range is reversed")
            text = text[:start] + replacement + text[end:]
        if len(text) > MAX_DOCUMENT:
            raise ValueError("document exceeds size limit")
    return text


def contains(range_, position):
    return point(range_["start"]) <= point(position) < point(range_["end"])


def unique(items):
    seen = set()
    result = []
    for item in items:
        key = json.dumps(item, sort_keys=True)
        if key not in seen:
            seen.add(key)
            result.append(item)
    return result


def prose(value):
    """Escape workspace-authored Markdown/HTML, including command links."""
    value = value.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    return re.sub(r"([\\`*_\[\]()#!|~])", r"\\\1", value)


def binding_locations(binding):
    return binding["definitions"] or (
        [binding["definition"]] if binding["definition"] is not None else []
    )


class Snapshot:
    def __init__(self, data):
        self.data = data
        self.signature_sites = {start: (end, head_end, kind, index)
                                for start, end, head_end, kind, index
                                in data.get("call_sites", ())}
        self.signature_source = None
        self.signatures = OrderedDict()
        self.lines = defaultdict(list)
        self.references = defaultdict(list)
        for event in data["occurrences"]:
            range_ = event["range"]
            for line in range(range_["start"]["line"], range_["end"]["line"] + 1):
                self.lines[line].append(event)
            self.references[event["binding"]].append(event)

    def fresh(self):
        for path, stamp in self.data["stamps"].items():
            if stamp != file_stamp(Path(path)):
                return False
        return True

    def signature_help(self, path, text, position):
        from ocotillo.lang.editor_queries import signature_at
        from ocotillo.lang.source_info import Source

        key = point(position)
        if key in self.signatures:
            self.signatures.move_to_end(key)
            return self.signatures[key]
        if self.signature_source is None:
            self.signature_source = Source(Path(path), text)
        result = signature_at(self.signature_source, position, self.signature_sites,
                              self.data["bindings"].__getitem__)
        self.signatures[key] = result
        while len(self.signatures) > 32:
            self.signatures.popitem(last=False)
        return result

    def selected(self, position):
        return [event for event in self.lines[point(position)[0]]
                if contains(event["range"], position)]

    def query(self, method, uri, position, params):
        selected = self.selected(position)
        indices = list(dict.fromkeys(event["binding"] for event in selected))
        if method == "hover":
            if not selected:
                return None
            sections = []
            for index in indices:
                binding = self.data["bindings"][index]
                events = [event for event in selected if event["binding"] == index]
                signature = ("\n".join(binding["overloads"]) if binding.get("overloads")
                             else binding["signature"] or binding["name"])
                language = binding["language"]
                # Escape any fence characters written by the workspace.
                fence = "~~~"
                while fence in signature:
                    fence += "~"
                section = f"{fence}{language}\n{signature}\n{fence}\n\n"
                section += prose(f"{binding['kind']} · {binding['origin']}")
                sites = list(dict.fromkeys(event["import"]["library"] for event in events
                                           if event["import"] is not None))
                if sites:
                    section += "\n\nImported from " + prose(", ".join(sites))
                if binding["status"] != "resolved":
                    section += f"\n\nSource analysis: {binding['status']}."
                if binding["documentation"]:
                    # Workspace-controlled strings are plain documentation,
                    # not raw HTML or executable editor commands.
                    text = prose(binding["documentation"])
                    section += "\n\n" + text
                if "implementation" in binding:
                    target = binding["implementation"]
                    section += "\n\nImplementation: " + prose(f"{target['origin']} · {target['name']}")
                sections.append(section)
            if not self.data["complete"]:
                sections.append("Partial analysis; some bindings may be unavailable.")
            return {"contents": {"kind": "markdown", "value": "\n\n---\n\n".join(sections)},
                    "range": selected[0]["range"]}
        if method in ("definition", "implementation"):
            locations = []
            for index in indices:
                binding = self.data["bindings"][index]
                if method == "implementation":
                    binding = binding.get("implementation")
                    while binding is not None:
                        locations.extend(binding_locations(binding))
                        binding = binding.get("implementation")
                else:
                    locations.extend(binding_locations(binding))
            return unique(locations)
        if method == "references":
            include = params.get("context", {}).get("includeDeclaration", False)
            locations = []
            for index in indices:
                locations.extend(
                    {"uri": uri, "range": event["range"]}
                    for event in self.references[index]
                    if event["role"] != "definition" or include
                )
                if include:
                    locations.extend(binding_locations(self.data["bindings"][index]))
            return unique(locations)
        if method == "documentHighlight":
            # Keep genuine references separate from the import's larger span.
            # The latter is an intentional visual cue, not a declaration or
            # reference location returned by textDocument/references.
            highlights = []
            for index in indices:
                for event in self.references[index]:
                    kind = 3 if event["role"] in ("definition", "write") else 2
                    highlights.append({"range": event["range"], "kind": kind})
            for event in selected:
                site = event["import"]
                if site and site["range"] and path_from_uri(site["range"]["uri"]) == path_from_uri(uri):
                    highlights.append({"range": site["range"]["range"], "kind": 1})
            # If the same range is both read and write (macro duplication),
            # retain the strongest kind rather than duplicate highlights.
            by_range = {}
            for item in highlights:
                key = json.dumps(item["range"], sort_keys=True)
                if key not in by_range or by_range[key]["kind"] < item["kind"]:
                    by_range[key] = item
            return list(by_range.values())
        raise KeyError(method)


def completion_context(request, position):
    """A conservative key for ordinary, growing identifier completions.

    The compiler-backed probe replaces the whole token with an identifier.
    When just that token changes, the synthetic source is otherwise identical.
    Do not reuse import discovery, Python member queries, or partial results.
    """
    from ocotillo.lang.completion import lsp_position, offset_at, token_range
    from ocotillo.lang.source_info import Source

    text = request["text"]
    if text is None:
        return None
    source = Source(Path(request["path"]), text)
    offset = offset_at(source, position)
    start, end = token_range(text, offset)
    prefix = text[start:offset]
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_?!-]*", prefix):
        return None
    # No hash collision, no approximation of overlays or source context.
    key = (request["path"], start, text[:start], text[end:],
           tuple(request["library_path"]), request["overlays"])
    range_ = {"start": lsp_position(source, start), "end": lsp_position(source, end)}
    return key, prefix, range_


@dataclass
class PrefixCompletion:
    key: tuple
    prefix: str
    result: dict

    def reuse(self, context):
        key, prefix, range_ = context
        if (key != self.key or not prefix.startswith(self.prefix)
                or any(stamp != file_stamp(Path(path))
                       for path, stamp in self.result["stamps"].items())):
            return None
        items = [{**item, "textEdit": {**item["textEdit"], "range": range_}}
                 for item in self.result["completion"]["items"]
                 if item["label"].startswith(prefix)]
        return {"completion": {"isIncomplete": False, "items": items},
                "stamps": self.result["stamps"], "complete": bool(items)}


@dataclass
class Document:
    uri: str
    text: str
    version: int | None


class Server:
    def __init__(self, *, library_path=(), timeout=5.0):
        self.library_path = [str(Path(path).resolve()) for path in library_path]
        self.timeout = timeout
        self.documents = {}
        self.snapshots = OrderedDict()
        self.completions = OrderedDict()
        self.prefix_completion = None
        self.worker = WorkerClient(timeout)
        # Explicit project-wide queries never evict ordinary editor caches.
        self.workspace_worker = WorkerClient(max(timeout, 30.0))
        self.workspace_roots = ()
        self.versioned_edits = False
        self.initialized = False
        self.shutdown_requested = False
        self.publish_diagnostics = False
        self.diagnostic_versions = False
        self.outgoing = None
        self.published = {}
        self.pending_diagnostics = {}

    def invalidate(self, path=None):
        if path is None:
            self.prefix_completion = None
            self.completions.clear()
            self.snapshots.clear()
        else:
            # Only complete, positive editor queries have an established
            # dependency set. Incomplete probes/import discovery may depend
            # on sources we could not resolve; keep their invalidation broad.
            for key, result in tuple(self.completions.items()):
                if (key[1] == path or not result.get("complete", False)
                        or path in result["stamps"]):
                    del self.completions[key]
            # Incomplete snapshots might have an unresolved dependency, so
            # do not assume their known file set is exhaustive.
            for key, snapshot in tuple(self.snapshots.items()):
                if key == path or not snapshot.data["complete"] or path in snapshot.data["stamps"]:
                    del self.snapshots[key]

    def close(self):
        self.worker.close()
        self.workspace_worker.close()
        self.invalidate()
        self.published.clear()
        self.pending_diagnostics.clear()

    def publish(self, uri, diagnostics, version=None):
        if not self.publish_diagnostics or self.outgoing is None:
            return
        params = {"uri": uri, "diagnostics": diagnostics}
        if self.diagnostic_versions and version is not None:
            params["version"] = version
        if self.published.get(uri) == params:
            return
        write_message(self.outgoing, {"jsonrpc": "2.0",
                      "method": "textDocument/publishDiagnostics", "params": params})
        self.published[uri] = params

    def refresh_diagnostics(self, path, snapshot=None):
        self.pending_diagnostics.pop(path, None)
        if not self.publish_diagnostics or self.outgoing is None:
            return
        doc = self.documents.get(path)
        if doc is None:
            return
        try:
            if snapshot is None:
                snapshot = self.snapshot(path)
        except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired) as error:
            # An unavailable analyzer is not a compiler error. Clear stale
            # diagnostics, log the actual failure, and retain the server.
            print(f"Ocotillo diagnostics: {error}", file=sys.stderr)
            self.publish(doc.uri, [], doc.version)
            return
        items = []
        for diagnostic in snapshot.data["diagnostics"]:
            location = diagnostic["location"]
            if location is None or path_from_uri(location["uri"]) != path:
                continue
            items.append({
                "range": location["range"],
                "message": diagnostic["message"],
                "code": diagnostic["code"],
                "severity": diagnostic["severity"],
                "source": "ocotillo",
            })
        self.publish(doc.uri, unique(items), doc.version)

    def refresh_affected_diagnostics(self, path, *, immediate=False):
        # Invalidate dependent diagnostics now, but do not expand every
        # intermediate version of the edited buffer. Queries can reuse a
        # current snapshot and satisfy the pending diagnostic publication.
        if not self.publish_diagnostics:
            return
        for name, doc in self.documents.items():
            if name != path and name not in self.snapshots:
                self.publish(doc.uri, [], doc.version)
        if immediate:
            self.refresh_diagnostics(path)
        elif path in self.documents:
            self.pending_diagnostics[path] = monotonic() + DIAGNOSTIC_DELAY

    def diagnostic_timeout(self):
        if not self.pending_diagnostics:
            return None
        return max(0, min(self.pending_diagnostics.values()) - monotonic())

    def flush_diagnostics(self):
        # Run one due analysis, then service queued input before doing more.
        if not self.pending_diagnostics:
            return
        path = min(self.pending_diagnostics, key=self.pending_diagnostics.get)
        if self.pending_diagnostics[path] <= monotonic():
            self.refresh_diagnostics(path)

    def put(self, path, uri, text, version):
        if not isinstance(text, str) or len(text) > MAX_DOCUMENT:
            raise ValueError("document exceeds size limit")
        if path not in self.documents and len(self.documents) >= MAX_DOCUMENTS:
            raise ValueError("too many open documents")
        total = sum(len(doc.text) for key, doc in self.documents.items() if key != path)
        if total + len(text) > MAX_OPEN_TEXT:
            raise ValueError("open document text exceeds size limit")
        previous = self.documents.get(path)
        self.documents[path] = Document(uri, text, version)
        if previous is None:
            self.invalidate()
        elif previous.text != text:
            self.invalidate(path)

    def analysis_request(self, path):
        doc = self.documents.get(path)
        return {
            "path": path, "text": doc.text if doc is not None else None,
            "overlays": {name: value.text for name, value in self.documents.items() if name != path},
            "library_path": self.library_path,
        }

    def snapshot(self, path):
        cached = self.snapshots.get(path)
        if cached is not None and cached.fresh():
            self.snapshots.move_to_end(path)
            return cached
        self.snapshots.pop(path, None)
        request = self.analysis_request(path)
        encoded = json.dumps(request, ensure_ascii=False).encode("utf-8")
        if len(encoded) > 8 * 1024 * 1024:
            raise ValueError("analysis request exceeds size limit")
        snapshot = Snapshot(self.worker.analyze(request))
        if not snapshot.fresh():
            raise RuntimeError("a source file changed during analysis; retry the request")
        self.snapshots[path] = snapshot
        while len(self.snapshots) > MAX_SNAPSHOTS:
            self.snapshots.popitem(last=False)
        return snapshot

    def completion(self, path, position):
        return self.editor_query(path, position, "completion")

    def editor_query(self, path, position, kind):
        if kind == "signatureHelp":
            snapshot = self.snapshot(path)
            if self.publish_diagnostics:
                self.refresh_diagnostics(path, snapshot)
            if not snapshot.signature_sites:
                return None
            doc = self.documents.get(path)
            if doc is not None:
                text = doc.text
            elif snapshot.signature_source is not None:
                text = snapshot.signature_source.text
            else:
                with Path(path).open(encoding="utf-8") as stream:
                    text = stream.read(MAX_DOCUMENT + 1)
                if len(text) > MAX_DOCUMENT or not snapshot.fresh():
                    raise RuntimeError("a source file changed during editor query; retry the request")
            return snapshot.signature_help(path, text, position)
        key = kind, path, point(position)
        cached = self.completions.get(key)
        if cached is not None and all(
                stamp == file_stamp(Path(file))
                for file, stamp in cached["stamps"].items()):
            self.completions.move_to_end(key)
            return cached[kind]
        request = self.analysis_request(path)
        request[kind] = position
        context = completion_context(request, position) if kind == "completion" else None
        result = (self.prefix_completion.reuse(context)
                  if context is not None and self.prefix_completion is not None else None)
        if result is None:
            encoded = json.dumps(request, ensure_ascii=False).encode("utf-8")
            if len(encoded) > 8 * 1024 * 1024:
                raise ValueError("analysis request exceeds size limit")
            result = self.worker.analyze(request)
            if context is not None and result.get("complete"):
                self.prefix_completion = PrefixCompletion(context[0], context[1], result)
        if any(stamp != file_stamp(Path(file))
               for file, stamp in result["stamps"].items()):
            raise RuntimeError("a source file changed during editor query; retry the request")
        self.completions[key] = result
        self.completions.move_to_end(key)
        while len(self.completions) > MAX_SNAPSHOTS:
            self.completions.popitem(last=False)
        return result[kind]

    def workspace_query(self, path, method, params):
        roots = self.workspace_roots or (str(Path(path).parent),)
        if not any(Path(path).is_relative_to(Path(root)) for root in roots):
            raise RPCError(-32803, "document is outside the workspace")
        request = self.analysis_request(path)
        request["workspace"] = {
            "method": method, "roots": roots, "position": params["position"],
            "includeDeclaration": params.get("context", {}).get("includeDeclaration", False),
            "newName": params.get("newName"),
        }
        if len(json.dumps(request, ensure_ascii=False).encode("utf-8")) > 8 * 1024 * 1024:
            raise ValueError("workspace request exceeds size limit")
        result = self.workspace_worker.analyze(request)
        if "workspace_error" in result:
            raise RPCError(-32803, result["workspace_error"])
        if any(stamp != file_stamp(Path(file)) for file, stamp in result["stamps"].items()):
            raise RPCError(-32801, "workspace changed during query; retry the request")
        value = result["workspace"]
        if method == "references":
            if result.get("partial") and self.outgoing is not None:
                write_message(self.outgoing, {
                    "jsonrpc": "2.0", "method": "window/showMessage",
                    "params": {"type": 2, "message": result["partial"]},
                })
            # Preserve document-local references/declarations for bindings
            # without a cross-file Scheme declaration identity, e.g. Python
            # declarations or incomplete/unresolved source.
            if not value or params.get("context", {}).get("includeDeclaration", False):
                snapshot = self.snapshot(path)
                local = snapshot.query("references", Path(path).as_uri(),
                                       params["position"], params)
                value = unique(value + local)
            return value
        if method != "rename":
            return value
        changes = defaultdict(list)
        for edit in value:
            changes[edit["uri"]].append({"range": edit["range"], "newText": edit["newText"]})
        if self.versioned_edits:
            documents = []
            for uri, edits in changes.items():
                doc = self.documents.get(path_from_uri(uri))
                documents.append({"textDocument": {"uri": uri, "version": doc.version if doc else None},
                                  "edits": edits})
            return {"documentChanges": documents}
        return {"changes": dict(changes)}

    def initialize(self, params=None):
        if self.initialized:
            raise ValueError("server already initialized")
        self.initialized = True
        params = params or {}
        capabilities = params.get("capabilities", {})
        folders = params.get("workspaceFolders")
        uris = ([folder["uri"] for folder in folders] if folders is not None else
                [params["rootUri"]] if params.get("rootUri") else [])
        roots = []
        for uri in uris:
            try:
                roots.append(path_from_uri(uri))
            except ValueError:
                continue
        self.workspace_roots = tuple(dict.fromkeys(roots))
        self.versioned_edits = bool(capabilities.get("workspace", {}).get(
            "workspaceEdit", {}).get("documentChanges"))
        diagnostics = capabilities.get("textDocument", {}).get("publishDiagnostics")
        self.publish_diagnostics = isinstance(diagnostics, dict)
        self.diagnostic_versions = (self.publish_diagnostics
                                    and diagnostics.get("versionSupport", False))
        return {
            "serverInfo": {"name": "Ocotillo", "version": __version__},
            "capabilities": {
                "positionEncoding": "utf-16",
                "textDocumentSync": {"openClose": True, "change": 2, "save": {"includeText": False}},
                "hoverProvider": True,
                "completionProvider": {"resolveProvider": False, "triggerCharacters": ["."]},
                "signatureHelpProvider": {"triggerCharacters": [" ", "("],
                                          "retriggerCharacters": [" "]},
                "definitionProvider": True,
                "implementationProvider": True,
                "referencesProvider": True,
                "renameProvider": {"prepareProvider": True},
                "workspace": {"workspaceFolders": {"supported": True, "changeNotifications": True}},
                "documentHighlightProvider": True,
            },
        }

    def notification(self, method, params):
        if method == "initialized":
            return
        if method == "textDocument/didOpen":
            doc = params["textDocument"]
            path = path_from_uri(doc["uri"])
            self.put(path, doc["uri"], doc["text"], doc.get("version"))
            self.refresh_affected_diagnostics(path)
        elif method == "textDocument/didChange":
            doc = params["textDocument"]
            path = path_from_uri(doc["uri"])
            changes = params["contentChanges"]
            current = self.documents.get(path)
            version = doc.get("version")
            if current and version is not None and current.version is not None and version <= current.version:
                return
            if current is None and (not changes or "range" in changes[0]):
                raise ValueError("incremental change requires an open document")
            self.put(path, doc["uri"], apply_changes(current.text if current else "", changes), version)
            self.refresh_affected_diagnostics(path)
        elif method == "textDocument/didClose":
            uri = params["textDocument"]["uri"]
            path = path_from_uri(uri)
            self.documents.pop(path, None)
            self.pending_diagnostics.pop(path, None)
            self.publish(uri, [])
            self.published.pop(uri, None)
            self.invalidate()
            for doc in self.documents.values():
                self.publish(doc.uri, [], doc.version)
        elif method == "textDocument/didSave":
            self.invalidate()
            self.refresh_affected_diagnostics(path_from_uri(params["textDocument"]["uri"]), immediate=True)
        elif method == "workspace/didChangeWorkspaceFolders":
            event = params.get("event", {})
            removed = {path_from_uri(folder["uri"]) for folder in event.get("removed", ())}
            added = [path_from_uri(folder["uri"]) for folder in event.get("added", ())]
            self.workspace_roots = tuple(dict.fromkeys(
                [root for root in self.workspace_roots if root not in removed] + added))
            self.workspace_worker.close()
            self.invalidate()
        elif method in ("workspace/didChangeWatchedFiles",
                        "workspace/didChangeConfiguration"):
            self.workspace_worker.close()
            self.invalidate()
            for doc in self.documents.values():
                self.publish(doc.uri, [], doc.version)
        # Ignore notifications for unimplemented features and cancellation.
        # The event loop debounces diagnostics; analysis stays sequential.

    def request(self, method, params):
        if method == "initialize":
            return self.initialize(params)
        if not self.initialized:
            raise RPCError(-32002, "server not initialized")
        if method == "shutdown":
            self.shutdown_requested = True
            self.close()
            return None
        if self.shutdown_requested:
            raise RPCError(-32600, "server has shut down")
        if method in ("textDocument/prepareRename", "textDocument/rename") or (
                method == "textDocument/references" and self.workspace_roots):
            uri = params["textDocument"]["uri"]
            path = path_from_uri(uri)
            point(params["position"])
            try:
                return self.workspace_query(path, method.split("/")[-1], params)
            except subprocess.TimeoutExpired:
                raise RPCError(-32803, "workspace analysis timed out; narrow the workspace") from None
        if method in ("textDocument/hover", "textDocument/definition",
                      "textDocument/implementation", "textDocument/references",
                      "textDocument/documentHighlight", "textDocument/completion",
                      "textDocument/signatureHelp"):
            uri = params["textDocument"]["uri"]
            path = path_from_uri(uri)
            position = params["position"]
            point(position)
            if method == "textDocument/completion":
                return self.completion(path, position)
            if method == "textDocument/signatureHelp":
                return self.editor_query(path, position, "signatureHelp")
            snapshot = self.snapshot(path)
            if self.publish_diagnostics:
                self.refresh_diagnostics(path, snapshot)
            return snapshot.query(method.split("/")[-1], uri, position, params)
        raise RPCError(-32601, f"method not supported: {method}")

    def serve(self, incoming, outgoing):
        self.outgoing = outgoing
        try:
            return self._serve(incoming, outgoing)
        finally:
            self.close()
            self.outgoing = None

    def _serve(self, incoming, outgoing):
        # Drain the pipe even while the main thread is waiting for a worker
        # or serializing a snapshot. Bound queued frames; only this reader
        # touches input, and only the event loop touches semantic state.
        messages = Queue(maxsize=MAX_PENDING_MESSAGES)
        trace = os.environ.get("OCOTILLO_LSP_TRACE") == "1"
        # The reader can see cancellation even while the event loop is busy.
        # Track only requests that are actually pending; never accumulate
        # arbitrary cancellation IDs from clients.
        pending = {}
        pending_lock = Lock()

        def read():
            try:
                while True:
                    message = read_message(incoming)
                    cancelled = None
                    if isinstance(message, dict):
                        if message.get("method") == "$/cancelRequest" and "id" not in message:
                            params = message.get("params")
                            identifier = params.get("id") if isinstance(params, dict) else None
                            if type(identifier) in (str, int):
                                with pending_lock:
                                    event = pending.get(identifier)
                                    if event is not None:
                                        event.set()
                            continue
                        if "id" in message and type(message["id"]) in (str, int):
                            cancelled = Event()
                            with pending_lock:
                                pending[message["id"]] = cancelled
                    messages.put((monotonic(), message, cancelled))
                    if message is None or (isinstance(message, dict)
                            and message.get("method") == "exit" and "id" not in message):
                        return
            except (ProtocolError, OSError, ValueError) as error:
                messages.put((monotonic(), error, None))

        Thread(target=read, name="ocotillo-lsp-input", daemon=True).start()
        while True:
            try:
                received, message, cancelled = messages.get(timeout=self.diagnostic_timeout())
            except Empty:
                self.flush_diagnostics()
                continue
            if isinstance(message, Exception):
                print(f"Ocotillo LSP protocol error: {message}", file=sys.stderr)
                return 1
            if message is None:
                return 0 if self.shutdown_requested else 1
            if not isinstance(message, dict):
                write_message(outgoing, {"jsonrpc": "2.0", "id": None,
                                        "error": {"code": -32600, "message": "invalid request"}})
                continue
            method = message.get("method")
            params = message.get("params") or {}
            if method == "exit" and "id" not in message:
                return 0 if self.shutdown_requested else 1
            if "id" not in message:
                try:
                    if self.initialized and not self.shutdown_requested:
                        self.notification(method, params)
                except (KeyError, TypeError, ValueError, OSError) as error:
                    print(f"Ocotillo LSP notification: {error}", file=sys.stderr)
                continue
            reply = {"jsonrpc": "2.0", "id": message["id"]}
            started = monotonic()
            try:
                if message.get("jsonrpc") != "2.0" or not isinstance(method, str):
                    raise RPCError(-32600, "invalid request")
                if cancelled is not None and cancelled.is_set():
                    raise RPCError(-32800, "request cancelled")
                reply["result"] = self.request(method, params)
            except RPCError as error:
                reply["error"] = {"code": error.code, "message": str(error)}
            except (KeyError, TypeError, ValueError) as error:
                reply["error"] = {"code": -32602, "message": str(error)}
            except subprocess.TimeoutExpired:
                reply["error"] = {"code": -32803, "message": "source analysis timed out"}
            except Exception as error:
                print(f"Ocotillo LSP request: {error}", file=sys.stderr)
                reply["error"] = {"code": -32603, "message": "source analysis failed"}
            if cancelled is not None:
                with pending_lock:
                    if pending.get(message["id"]) is cancelled:
                        del pending[message["id"]]
                    if cancelled.is_set():
                        reply.pop("result", None)
                        reply["error"] = {"code": -32800, "message": "request cancelled"}
            if trace:
                print("LSP request " + json.dumps({
                    "method": method, "queued_ms": round((started - received) * 1000),
                    "ms": round((monotonic() - started) * 1000),
                    "error": reply.get("error", {}).get("code"),
                }), file=sys.stderr, flush=True)
            write_message(outgoing, reply)


class RPCError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def main(argv=None):
    parser = argparse.ArgumentParser(prog="ocotillo lsp", description=__doc__)
    parser.add_argument("--library-path", action="append", default=[], type=Path)
    parser.add_argument("--analysis-timeout", type=float, default=5.0, metavar="SECONDS")
    args = parser.parse_args(argv)
    if not 0 < args.analysis_timeout <= 60:
        parser.error("--analysis-timeout must be between 0 and 60 seconds")
    return Server(library_path=args.library_path, timeout=args.analysis_timeout).serve(
        sys.stdin.buffer, sys.stdout.buffer
    )


if __name__ == "__main__":
    raise SystemExit(main())

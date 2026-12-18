# Language server

Ocotillo includes a Language Server Protocol (LSP) server for local editors.
It uses the same reader, macro expander and binding rules as the compiler,
with source-only metadata in place of executable application values.

## Start the server

Install Ocotillo into the Python environment that contains the Python packages
your project uses. From that environment, the command is:

```sh
ocotillo lsp
```

The server communicates over standard input and output using LSP JSON-RPC.
It is a desktop tool, not part of the browser REPL. The command waits for
messages from an editor; it does not start an interactive Scheme session.

Choose the project's virtual environment rather than a global executable if
you need metadata from its Python dependencies. The server does not activate
a different Python environment when an editor changes projects.

## Emacs and Eglot

Eglot is included in Emacs 29 and later. Add the server to your configuration:

```elisp
(require 'eglot)
(add-to-list 'eglot-server-programs
             '(scheme-mode . ("ocotillo" "lsp")))
```

Open a Scheme source or library file and run M-x eglot. If the executable is
not on Emacs's PATH, replace "ocotillo" with its absolute path inside your
project's virtual environment. For an editable checkout, that is typically
/path/to/ocotillo/.venv/bin/ocotillo on Unix-like systems.

| Feature | Emacs command |
| --- | --- |
| Hover and signature information | Eldoc (usually automatic); M-x eldoc-doc-buffer |
| Go to definition | M-. |
| Go to implementation | M-x eglot-find-implementation |
| Project references | M-? |
| Rename a binding | M-x eglot-rename |
| Complete at point | C-M-i |
| Diagnostics | M-x flymake-show-buffer-diagnostics |
| Inspect protocol traffic | M-x eglot-events-buffer |
| Restart after updating Ocotillo | M-x eglot-reconnect |

Other LSP clients can use the same stdio command for .scm and .sld files.
The server supports UTF-16 LSP positions and incremental document synchronization.
Full-text change notifications are also accepted.
The exact editor UI and key bindings vary by client.

For breakpoints, stepping and variables in Emacs, see the [debugger guide](debugger.md).
The debugger and Eglot can be used together; they have separate responsibilities.

## What the server knows

```scheme
(import (scheme base) (ocotillo python))

(define (greet name)
  (string-append "Hello, " name))

(greet "world")

(define path (pathlib..Path "README.md"))
(.exists path)
(.read_text path)
```

Try hover, definition navigation and completion on greet or the Python method
names. Signature help describes known positional and keyword parameters;
Python keyword arguments use the existing call/kw syntax. Completion can
also suggest source-visible libraries and their exported identifiers in import
sets, including only, except and rename.

The server knows Scheme lexical scopes, hygienic declarative macros, import
transformations and source locations. Python metadata comes from source
declarations and selected interpreter-owned builtins. Unshadowed bare Python
builtins (for example, str and len) resolve to Python metadata, including
ordinary expression completion for public names. Scheme-reserved names,
lexical bindings, explicit imports, later definitions and writes take
precedence. Direct calls of known Python builtin constructors (including
str, int, bytes, bytearray, dict, set and tuple) provide conservative
receiver-method metadata. Python list, map, filter and other Scheme-reserved
names require explicit Python access or a suitable import alias. Receiver
hints follow some single initializers and aliases, and are invalidated by
rebinding or writes. They are editor metadata, not a static type system or
proof of runtime dispatch.

A .scm fragment included by a single source library or program is analyzed
in that owner's compiler environment, preserving the fragment's own source
positions. Discovery follows direct, literal top-level include and include-ci
forms (including those in a top-level begin) in bounded project/source
search directories. It uses unsaved Scheme buffers when available. If more
than one context is found, or the search cannot establish one safely, the
server reports incomplete context instead of guessing imports. Dynamically
generated, conditional, and indirect include ownership is not inferred.

Highlights are local to the analyzed document; definitions may live in another
file. References can search the initialized workspace. Diagnostics cover recognized syntax and unresolved
Scheme names where analysis is sufficiently complete. They are not a
substitute for compiling and running the program.

### Procedural macros and incomplete imports

The server can follow some procedural macros directly from their Scheme
source. For example, given the following declaration, completion includes
`make-point`, `point?` and `point-x`. Go to definition on `point-x` takes
you to the `x` field.

```scheme
(import (scheme base) (ocotillo classes))
(define-class (point initial) (<root>)
  (ivars (public immutable x initial)))
(point-x (make-point 4))
```

The analyzer interprets a bounded subset of the compiler's intermediate
representation. It understands one-argument transformers, syntax-case
patterns and templates, closures, selected list and string operations, and
statically known SRFI 213 properties. Macro authors need no annotations.
Generated names can share a source location. Rename remains disabled for
those names.

If a transformer depends on mutation, arbitrary Python calls, unavailable
values or more work than the budget allows, the server reports an
`analysis-gap` at the keyword. Its operands may have no editor information.
An unresolved export does not prevent importing other known bindings.
`import-incomplete` indicates that the server found library source but
could not resolve all selected names. A missing library still produces
`import-unavailable`.

## Workspace references and safe rename

Explicit references and rename requests use a separate on-demand source index
of .scm and .sld files in the editor's workspace folders (or root URI).
References without a workspace root remain document-local. The index uses
compiler declaration provenance, includes, import/export declarations and
open document overlays. In Git repositories, if Git is on PATH, inventory
uses tracked and nonignored Scheme files (including untracked source files),
honoring .gitignore and standard Git excludes. Explicitly open buffers and
the actual dependencies of a local analysis remain visible. Otherwise a
bounded directory walk is used. Hidden directories, common generated/build
folders and directory symlinks are not traversed. The index is bounded to 512
documents, 8 million characters, 32,768 directory entries, and 250,000
written occurrence positions (and 500,000 contextual occurrences for rename).
Configure the same library paths needed to analyze standalone libraries in
the workspace. References index the selected context first and can resolve
ordinary lexical variables and unexported module variables (in modules
without exported syntax) without enumerating or expanding unrelated files. Imported
libraries already expanded in an equivalent directory context can satisfy
Scheme reference queries without a second standalone expansion. For shared
bindings, likely source spellings and literal include/rename declarations
only prioritize the search order; binding identity determines every match.
Reference searches omit the expensive rename-validation graph and have a
5-second incremental indexing budget (checked between compiler contexts). If the workspace cannot be fully
covered in one request, the editor receives a partial-results warning;
repeating the unchanged query continues the search. Rename always requires
complete analysis, not a partial references index. Workspace queries have a
separate worker with a minimum 30-second wall-clock limit. Ordinary hover
and completion do not build the workspace index.

Rename supports uniquely declared, plainly spelled Scheme bindings and
untransformed imports/reexports, including explicit only/except import
identifiers. Lexical bindings and unexported library variables can be
renamed without a full workspace inventory when their declaration and uses
are confined to the directly analyzed file, the context is complete, and
no exported syntax can expose the private variable. The same context is
reanalyzed to verify the proposed edits. Shared bindings and declarations
in included files still require a complete workspace index.
It proposes UTF-16 edits for the client to apply; no files
are written by the server. Clients advertising documentChanges receive
versioned edits for open buffers. Before returning edits the server
reanalyzes the prospective workspace and checks the entire indexed binding
graph against the original, translating declaration and occurrence offsets.

The conservative first implementation refuses external declarations,
ambiguous/generated occurrences, transformed imports and renamed exports,
unindexed occurrences of the old/new spelling, incomplete workspaces,
collisions with existing module bindings (even unused imports), and changes
that capture or redirect bindings. References can still locate
known prefixed/renamed uses and may be partial in incomplete sources.
Unused macro templates, inactive conditional branches and quoted occurrences
can prevent a rename; dynamic code, procedural macros and sources outside
the workspace cannot be fully indexed. A workspace is not a guarantee that
there are no downstream consumers outside it. Rename public APIs with care.

## Project libraries and limits

The server uses the same source-search conventions as the runtime for bundled
libraries, source files beside the program, [tool.ocotillo] library-path,
OCOTILLO_LIBRARY_PATH, Akku and R7RS_PATH. It accepts repeated explicit
library directories:

```sh
ocotillo lsp --library-path /path/to/libraries
```

The server also discovers installed Scheme source directories declared in
the wheel's `ocotillo.library_sources` entry-point group. See
[distributing Scheme libraries](packaging.md#how-installed-library-discovery-works)
for the packaging convention. This reads installed metadata and never
imports the provider. Legacy `ocotillo.library_paths` providers remain
runtime-only; add their source directories explicitly if the package has
not adopted the declarative group. Save newly created libraries before
importing them. Source-search candidates, project configuration, installed
metadata and previously absent files are tracked for cache invalidation.
Restart after changing the Python environment itself or command-line paths.

Analysis runs in a separate, reusable process with a default five-second
wall-clock timeout, a one-million-unit expansion/analysis work budget per
snapshot (including its transitive imports), source size and count limits,
bounded caches, and an additional address-space limit on Linux. The work
budget applies to hover/definition indexing, completion, and signature help.

The server accepts edits while analysis is in progress and debounces push
diagnostics for 400 milliseconds. An editor query can refresh diagnostics
immediately using its current snapshot. Saving also refreshes diagnostics.
Signature help reuses the current semantic snapshot, and explicitly cancelled
queued requests do not invoke analysis. An already running worker request
may finish before its cancelled reply is sent. Complete ordinary identifier
completion results can be narrowed as the same token grows without another
probe when the rest of the source and its dependencies are unchanged.

Repeated edits reuse complete dependency analysis for the first import group
of an entry with an explicit context. The worker reconstructs fresh macro
and binding environments from a bounded, in-memory template; it does not
run workspace code. Changes to source files, includes, resolution or Python
metadata invalidate the template. Open dependency buffers can reuse a template
when their text is unchanged. A changed or closed overlay invalidates a
template built from it. Inferred include contexts and graphs that cannot
be safely reconstructed use ordinary analysis instead. Completion and signature results also survive unrelated
edits to already-open buffers when their dependency set is complete.
Use --analysis-timeout SECONDS to change the wall-clock timeout (greater
than zero, at most 60 seconds); it does not change the work budget.

The analyzer does not intentionally execute workspace programs, import their
Python modules, or run arbitrary procedural macro transformers. Some trusted
compiler-owned transformers are supported. This is not a security sandbox:
use it with trusted workspaces and Python environments.

### Python stubs and native extensions

The analyzer reads written Python interfaces from the same Python environment
as the language server, including adjacent .pyi files and installed PEP 561
`package-stubs` directories. It does not import the extension or evaluate
annotations, defaults or decorators.

A regular workspace module or package beside the entry takes precedence over
installed packages. Installed stub packages take precedence over their inline
counterparts; within a location, .pyi takes precedence over a native extension
or .py. Namespace stub portions may merge, and partial stub packages marked
by `py.typed` with a `partial` line can fall back to normal source lookup for
missing modules. A native-only module without written metadata does not expose
an inferred API. New or changed stub files and resolution candidates invalidate
cached metadata.

The server describes declarations, literal export lists, stub reexports,
classes, constructor and method signatures, and written overload alternatives.
Signature help chooses an alternative with an argument slot for the cursor,
not a runtime type match. Direct constructor calls can provide the same
conservative receiver hints as .py source. For example, installing
`types-panda3d` in the game's Python environment provides written interfaces
for Panda3D's native API.

This is not a full Python type checker: there is no automatic stub installation
or bundled typeshed, general annotation/return-type inference, overload type
dispatch, conditional stub interpretation, or dynamic attribute discovery.

Unsupported or incomplete expressions may have partial results. Opaque
procedural macros, dynamic Python attributes, native/compiled-only libraries
without stubs, arbitrary Python return types and custom runtime mutation may not resolve.
Semantic tokens, incremental compilation and a general Python type checker
are outside the current scope.
New library overlays, unsaved Python buffers, and automatic diagnostics for
all dependent files are also not supported. Report reproducible issues with
the source, editor, Python version, and Ocotillo version.

For latency troubleshooting, set the environment variable
`OCOTILLO_LSP_TRACE=1` before starting the server. The server and worker
report request and queue timings, dependency-cache outcomes, result counts,
and snapshot sizes on stderr, without printing document contents. In Eglot,
use M-x eglot-stderr-buffer to inspect the log.

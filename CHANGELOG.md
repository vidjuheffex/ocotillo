# Changelog

Changes to Ocotillo that a user would notice, newest first. The layout follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the numbers follow
[Semantic Versioning](https://semver.org/spec/v2.0.0.html).

While the version is 0.x, a change that breaks existing programs raises the
minor number and anything else raises the patch number.

## [Unreleased]

## [0.17.5] - 2027-01-01

### Fixed

- Selective procedure revisions now expand existing `syntax-rules` control
  forms such as `when`, `unless` and `and`. A refusal names the unsupported
  macro and its source location without invoking procedural transformers.

## [0.17.4] - 2027-01-01

### Added

- Development hosts can use `prepare-procedures!` and `revise-procedures!`
  from `(ocotillo reload)` to replace compatible procedure bodies without
  rerunning other library definitions or initializers.

## [0.17.3] - 2026-12-31

### Changed

- Show uncaught command-line errors with Scheme source locations and irritants.
  Use `--traceback` to see the underlying Python traceback.

## [0.17.2] - 2026-12-31

### Fixed

- Exit quietly with status 130 when Ctrl+C interrupts compilation or execution
  at the command line.

## [0.17.1] - 2026-12-31

### Changed

- Speed up guarded float arithmetic, numeric extrema, integer coordinate
  hashes, hash table reads and repeated Python attribute access.
- Show direct Scheme callers of runtime operations and identify worker profiles.

### Fixed

- Count nested direct procedures separately from their parents and preserve
  Scheme definition locations across library cache hits.

## [0.17.0] - 2026-12-31

### Changed

- Reduce compilation overhead when assigning Scheme source lines to generated Python.
- Speed up symbol-keyed `assq`, record reads and cooperative calls to record
  procedures. Rebinding a record operation still allows it to suspend.

### Removed

- **Breaking change.** Remove `--escape-only` and the Python `persistent`
  keyword. All public entry points use selective continuation compilation.
  See the [migration guide](docs/compatibility.md#migrating-from-escape-only-execution).

## [0.16.9] - 2026-12-31

### Added

- Profile desktop Scheme programs with `--profile`, `--profile-compile` and
  `--profile-memory`. Use `with-profile` from `(ocotillo profile)` to time
  one synchronous operation. Reports go to standard error.

## [0.16.8] - 2026-12-31

### Changed

- Speed up arithmetic and comparisons on built-in floats in compiled Python
  loops. Other numeric types continue to use Scheme arithmetic checks.

### Added

- Inspect expanded REPL forms with `--show-ir` and see why the compiler
  chooses direct Python or continuation-passing style with `--show-cps`.

### Fixed

- `--show-python` now follows the normal REPL compiler and displays generated
  continuation code. Use `--escape-only` to request the previous restriction.

## [0.16.7] - 2026-12-30

### Added

- Recompile loaded libraries from files or strings with `(ocotillo reload)`.
  Retained callbacks keep their lexical state and cooperative execution
  support. Group dependent edits in a transaction with commit and rollback
  hooks. Later reloads reclaim unused generated helpers.

## [0.16.6] - 2026-12-29

### Added

- Support `(srfi 211 identifier-syntax)` on the standalone JavaScript target.
  Identifier references and assignments expand at compile time.
- Allow JavaScript builds to update private and exported Scheme library
  variables. Scheme imports and re-exports observe subsequent changes.

## [0.16.5] - 2026-12-29

### Added

- Support `(scheme cxr)` and `(scheme time)` on the standalone JavaScript
  target and complete the procedure inventories of `(scheme char)`,
  `(scheme complex)` and `(scheme inexact)`.
- Add SRFI 180 JSON reading, writing, generators, folds, accumulators,
  JSON Lines and JSON text sequences to JavaScript. They work with
  in-memory ports and Scheme callbacks independently of Fetch.

## [0.16.4] - 2026-12-29

### Added

- Add `rationalize`, `read-error?` and `file-error?` to standalone JavaScript.
  All 200 `(scheme base)` procedures now resolve. The datum reader and file
  libraries remain unavailable on this target.

### Fixed

- Avoid Python recursion limits and premature floating-point overflow in
  `rationalize` for very large exact operands and narrow intervals.

## [0.16.3] - 2026-12-29

### Added

- Add all 38 `(scheme base)` port and EOF procedures to the JavaScript target
  for in-memory string and bytevector I/O, including dynamic current ports
  and continuation-aware `call-with-port`.
- Support 34 more JavaScript target procedures from `(scheme base)`, including
  `number->string`, `string->number`, UTF-8 conversion, symbol and boolean
  operations, character and string comparisons, pair accessors, association
  lookups and sequence copies and fills. See the [inventory](docs/javascript-base.md).

### Fixed

- Preserve Scheme spelling in JavaScript symbol literals, including hyphens.
- Keep ordinary tables of data and direct procedures out of continuation
  lowering. Preserve the caller when a callback is stored in a pair or
  vector before use, including across REPL submissions.
- Preserve a negative zero imaginary component with a rational real part.

## [0.16.2] - 2026-12-29

### Fixed

- Preserve reusable continuations in collection callbacks, port procedures,
  Scheme `eval` and `load`, and the Scheme suffix of published library
  initializers. Split long generated continuation bodies into smaller steps.
- Resume indirect Scheme calls through lists, vectors, records and promises
  across interactive submissions and precompiled library calls.
- Recognize Unicode Alphabetic and White_Space consistently with SRFI 14.
  Handle signed zero in logarithms, real inverse trigonometric branch cuts
  and infinite real arguments to sine, cosine and tangent.
- Read CR, LF and CRLF line endings with Scheme lookahead. Retrieve accumulated
  text and bytes after closing output string and bytevector ports.
- Support polar numeric syntax in the reader and `string->number`. Reject
  repeated radix prefixes and return `#f` for invalid exact infinities and NaNs.

### Added

- Restore Chibi's dynamic-wind re-entry example and add portable R7RS tests
  and a [specification coverage matrix](docs/r7rs-conformance.md).

## [0.16.1] - 2026-12-29

### Fixed

- Check indices before reading or mutating Scheme lists. The experimental
  JavaScript target now supports circular `list-ref`, `list-tail` and `list-set!`.
- Resolve `cond-expand` feature and library requirements for the JavaScript
  execution target, including shared `features` identifiers, virtual
  libraries, and user source paths without leaking Python host capabilities.

### Added

- Implement native Fetch behind SRFI 291 and `(ocotillo fetch)` on the
  JavaScript target, including transparent asynchronous suspension, buffered
  body consumers, request/response cloning, abort signals and explicit
  native transport boundaries. Apply callable JavaScript values directly as
  Scheme procedures, removing the redundant `js-call` operation.
- Implement cooperative SRFI 290 futures on the standalone JavaScript target,
  including native Promise adapters, lazy/eager scheduling, timed waits,
  readiness notification, and restoration of Scheme dynamic state across
  event-loop suspension. Keep the synchronous runtime for non-async code.

- Add the JavaScript-target-only `(ocotillo javascript)` FFI for static
  ES module imports, native globals, property access, method calls,
  construction, automatic scalar conversions and Scheme callbacks. Share
  object operation names and dot syntax with the Python FFI; preserve
  explicit conversions for ambiguous values and opaque native objects.

- Expose the experimental JavaScript target through `compile_javascript`,
  `build_javascript`, and `ocotillo build --target javascript`. Generate
  standalone ES modules with explicit named exports and a default result,
  including stack-safe exported Scheme procedure calls.

## [0.16.0] - 2026-12-29

### Changed

- Scheme arithmetic and numeric comparisons now reject booleans, strings
  and foreign operands, including Python numeric subclasses. Use
  `string-append` for strings and explicit Python operators for host values.
  Opaque Python objects compare by identity under `equal?`.
- Speed up local numeric closures, composed arithmetic callbacks and
  single-use `map` results consumed by `for-each` in compiled Python.

### Fixed

- Check integer division before conversion, reject exact zero divisors
  even with inexact dividends, propagate NaN in `min` and `max`, and preserve
  negative zero in unary `+`.
- Align mixed-number arithmetic and comparisons in the JavaScript experiment
  with Python, including first-class calls, exact rationals, integer division
  and cycle-safe `equal?`.

- Read mutable control aliases at the point of use, including after a later
  REPL assignment or continuation resumption.
- Compile `case` and `case =>` through shared CPS and in JavaScript. Keep
  signed zeros distinct in `eqv?`, `equal?`, case labels and equivalence tables.
- Keep tail calls stack-bounded through `call/cc` receivers, Scheme `eval`,
  changed procedure bindings and keyword application. Support captures
  in selected Python keyword procedures.

- Preserve multi-shot callback returns through local aliases and assignments
  in generated libraries, including nested dynamic bindings and handlers.
- Reduce generated Python size for persistent libraries. Optional callback
  helpers compile on their first resumable call and are reused thereafter.

- Preserve the resumer's handler for continuable exceptions in SRFI 158
  generators compiled with persistent continuations.
- Avoid extra tail calls through record accessors and delay loading the
  continuation compiler and binding callback helpers on warm imports.

### Added

- Load standalone Python bytecode from prebuilt library directories when
  the corresponding generated Python source is absent.
- Compile programs and their transitive Scheme imports, including Akku
  libraries, with `ocotillo build main.scm -o dist`. Run `python dist` with
  Ocotillo installed, even after moving the directory away from the sources.
  The `ocotillo.json` manifest records the launchers and library names.

- Enable multi-shot Scheme continuations by default in Python scripts, the
  REPL and embedded source evaluation. A saved continuation can resume
  repeatedly in the same task, including across supported cooperative waits.
  Direct procedures keep their ordinary Python code. Use `--escape-only`
  or `persistent=False` for the previous behavior. Opaque Python frames
  still limit capture.
- Preserve multi-shot continuations in generated Python, cached libraries
  and `ocotillo build` output. Each import creates fresh runtime state.
  Library discovery is deferred until a compiler actually needs an import.

## [0.15.14] - 2026-12-28

### Fixed

- Cooperative calls to Python’s `(globals)` now return the calling Scheme
  module’s namespace, matching direct execution.

## [0.15.13] - 2026-12-28

- Added `make-worker-local` to `(ocotillo executors)`. Its callable getter
  lazily creates one resource per worker. Executor termination now waits
  for job workers to finish cleanup.

## [0.15.12] - 2026-12-28

- `(ocotillo executors)` now exports `current-executor`. Parameterize it
  to schedule `async`, `spawn` and `make-eager-future` on a bounded pool.
  An untimed wait for queued work from the same single-slot worker signals
  an error instead of hanging.

## [0.15.11] - 2026-12-28

- Desktop `(ocotillo executors)` now reuses native threads across jobs.
  Each job retains a fresh Scheme thread identity and the submitter’s
  parameter bindings.
- Desktop `spawn`, `make-eager-future` and worker-backed `async` reuse idle
  threads. Busy workers do not limit the number of active futures. Browser
  tasks and event-loop selection are unchanged.

## [0.15.10] - 2026-12-28

- Hosts can use `scheduler-required?` from `(ocotillo scheduler)` to skip
  scheduler setup for callbacks the compiler proves contain no calls.

## [0.15.9] - 2026-12-28

### Added

- Add `(ocotillo scheduler)` for desktop Scheme hosts. Use `make-scheduler`
  to supply queue and timer procedures, `current-scheduler` to inspect the
  active loop, and `with-scheduler` to select a host for new async tasks.
- Add `run-asyncio` to `(ocotillo python)`. A standalone desktop Scheme
  program can start an asyncio loop and await SRFI 290 futures in its
  entry procedure.
- Add `ocotillo.scheduler` for Python hosts to bind their event loop to a
  Scheme handler. The binding takes precedence over ambient asyncio and
  survives suspension without changing other handlers.
- Schedule SRFI 290 `async` bodies on an active desktop asyncio loop. Scheme
  helpers can suspend at `await` and resume once on the owner thread.
  `spawn` and lazy futures retain desktop worker behavior. The browser uses JSPI.

## [0.15.8] - 2026-12-28

### Added

- Add SRFI 39. Parameters from `(scheme base)` and the current ports now accept
  one argument to update the active binding.

- Add time and date, option processing, environment inquiry, ASCII, command lines, random generators, INI, graph sorting and pretty printing (SRFIs 19, 37, 112, 175, 193, 194, 233, 234 and 272).

- Add transducers, Maybe and Either, ranges, flexvectors, integer sets and mappings, dictionaries and insertion-ordered hash tables.

- Add SRFIs 5, 145, 156, 197, 227, 232, 235 and 239 for bindings, pipelines and combinators.

- The terminal REPL shows the Ocotillo and Python versions at startup, with a `t` suffix
  for free-threaded builds such as Python 3.14t.

- Import the draft Fetch-style HTTP client as `(srfi 291)`. Existing
  `(ocotillo fetch)` imports re-export the same bindings.

## [0.15.7] - 2026-12-26

### Changed

- SRFI 214 flexvectors grow and shrink using the backing list. Setting the
  element at the current length appends, and range removal accepts an omitted end.
- SRFI 250 rebuilds the compact index in one pass when reclaiming deleted
  entries. Copies default to immutable and reject writes through cursors.

- `ocotillo docs` follows active `cond-expand` branches and documents
  bindings generated by `syntax-rules`, `define-record-type` and
  `define-values`. The language server also shows record procedure
  signatures and individual `case-lambda` clauses.

## [0.15.6] - 2026-12-26

### Added

- Generate API references offline with `ocotillo docs`. The installed
  `(chibi scribble)` parser and `(ocotillo scribble)` library turn annotated
  Scheme libraries into SXML, Markdown, HTML or XML.

## [0.15.5] - 2026-12-26

### Added

- Add [XML and HTML processing](docs/libraries.md#process-xml-and-html)
  with SSAX, HTMLPrag and SXML Tools. The libraries support ID indexes,
  XPath and SXPath queries, in-memory XLink traversal, distinct document
  order, lazy queries, structural guides, document edits, STX templates
  and XML or HTML output. [`(ocotillo xml)`](docs/libraries.md#load-linked-documents-and-dtds)
  enables opt-in file and HTTP(S) loading for XLink and external DTD ID
  declarations.

## [0.15.4] - 2026-12-23

### Added

- `(srfi 2)` provides `and-let*` for sequential conditional bindings and
  short-circuit evaluation.
- Add the SRFI 13 string library, sharing string algorithms with SRFI 152.

### Fixed

- Use Unicode 17.0.0 simple case mappings for `char-upcase`,
  `char-downcase`, `char-foldcase`, and case-insensitive character comparisons.
  String case conversion continues to use full Unicode mappings.

## [0.15.3] - 2026-12-21

### Fixed

- Retranspiling an imported library now rebuilds its identifier properties.
  Class methods work in a fresh process using the cache, and reloading a
  consumer after its provider no longer reports a spurious import conflict.

## [0.15.2] - 2026-12-19

### Changed

- Mutable strings keep their Python text until a partial edit needs a
  character buffer. Repeated conversions to Python text reuse the latest
  snapshot, and two-argument `string-append` joins its inputs directly.
- Python's `copy.copy` now makes an independent copy of a mutable Scheme
  string, including after edits.
- `reverse` and `append` build their results directly with constant auxiliary
  space. `null?` skips structural comparison for ordinary pairs, and converting
  Python lists, tuples and ranges to Scheme lists avoids an intermediate copy.
- The compiler turns eligible self tail calls in fixed-arity procedures into
  loops, avoiding a pending call allocation on each step. Calls still follow
  a changed binding after `set!` or redefinition.
- Compiled procedures can construct and inspect pairs directly with `cons`,
  `pair?`, `null?`, `car`, `cdr` and the two-step selectors such as `cadr`.
  List and tree walks can share a pair type check across selectors on
  the same local. Each call still checks the current procedure binding.
- List builders that finish with `(cons head (self ...))` can now run in
  constant stack space. This includes eligible fixed-arity procedures and
  named `let` loops, even when the result has a dotted or shared tail.
- Single-list `map`, `for-each` and SRFI 1 `fold` can inline simple lambda
  callbacks. Composed procedures avoid pending calls for fixed, plain
  callbacks, and SRFI 1 `fold` with `+` adds integers directly.

## [0.15.1] - 2026-12-18

### Fixed

- The [language server](docs/lsp.md#procedural-macros-and-incomplete-imports)
  resolves bindings generated by `define-class` and other supported procedural
  macros, keeps usable exports from partially analyzed libraries, and points
  to the keyword when a macro cannot be analyzed.

## [0.15.0] - 2026-12-18

### Added

- [Embed Scheme in Python](docs/python.md#using-scheme-from-python) with
  `ocotillo.load` and `ocotillo.eval`. Sessions share compiled code and
  keep independent Scheme library instances.
- [Reload embedded programs](docs/python.md#reloading-an-embedded-program)
  with `session.reload()`. Use `session.dependencies()` to watch source
  files and validate a proposed revision before replacing the working one.
- Discover Scheme sources in local editable installations with standard
  flat or `src` layouts, including in the language server.

### Changed

- **Breaking** — `ocotillo.Session` now provides `load`, `eval` and binding
  access by Scheme name. The low-level compiler remains available as
  `ocotillo.lang.module.Compiler`.
- Importing the runtime preserves Python's integer conversion and recursion
  limits. Standalone programs still raise the recursion limit.

## [0.14.9] - 2026-12-17

### Added

- `(srfi 222)` provides compound objects. Combine values in order, then
  retrieve the first match or map and filter their components.

## [0.14.8] - 2026-12-16

### Added

- Try `future-on-ready!` in `(srfi 290)` or `(ocotillo futures)`. Register a
  one-shot notification for success or failure and withdraw it independently
  of the job. This is an experimental addition to Ocotillo's implementation.

## [0.14.7] - 2026-12-16

### Added

- `(ocotillo python)` now exports Python's `None` singleton and a `none?`
  predicate. `None` stays distinct from `#f` and the empty list.

## [0.14.6] - 2026-12-16

### Fixed

- Installing Ocotillo no longer installs a generic `release` command or a
  top-level Python package named `tools`. Maintainers can use
  `make release-patch`, `make release-minor` or `make release-major` in the checkout.

## [0.14.5] - 2026-12-15

### Fixed

- Keep Scheme parameters, handlers, ports and thread identity separate across
  suspended Pyodide stacks. On Python 3.14, a generator could mistake its
  caller for itself and fail on the next call.

## [0.14.4] - 2026-12-15

### Added

- Browser hosts can opt into bounded retries for worker startup failures
  with `{ startupRetries: 1 }` as the fourth argument to `registerWorkerFactory`.
  Retries default to zero and never replay a call that may have run.

## [0.14.3] - 2026-12-15

### Added

- Embed `(ocotillo workers)` in Pyodide apps using the wheel's
  `browser_workers.js` helper. Register a Worker factory, mount application
  libraries and assets in each child, and use the same Scheme API as the REPL.

## [0.14.2] - 2026-12-15

### Added

- Run SRFI 18 tasks, futures and bounded executors cooperatively in the
  browser REPL using WebAssembly JavaScript Promise Integration (JSPI).
  Fetch requests can overlap while waiting for network I/O.
- Run isolated Scheme exports in reusable Web Workers with
  `(ocotillo workers)`. Each child has a private Pyodide interpreter.

## [0.14.1] - 2026-12-15

### Added

- Add experimental `(ocotillo workers)` for isolated calls to Scheme library
  exports. Reusable workers return ordinary futures, support bounded queues
  and can cancel pending jobs. Desktop Python 3.12–3.13 use spawned processes
  and CPython 3.14 uses subinterpreters.

## [0.14.0] - 2026-12-15

### Added

- Allow any class expression as the parent in `(ocotillo classes)`.
  A visible inherited method keeps its identity even when the parent is
  chosen at run time. Use `overrides` to require a specific method signature.
- Add `(ocotillo executors)` for bounded FIFO submission, timed admission and
  graceful shutdown. Share futures between `(srfi 290)` and
  `(ocotillo futures)`.

### Changed

- **Breaking** — Follow the proposed SRFI 290 revision. Replace `(future expr)`
  with `(async expr)` and `(future expr 'lazy)` with
  `(make-lazy-future (lambda () expr))`. Replace `make-future` and policy
  arguments with `make-eager-future` (also `spawn`) or `make-lazy-future`.
  Timed `touch` and `await` now raise on expiry unless given a timeout
  thunk. Use `(await f seconds (lambda () #f))` for the old default.

## [0.13.1] - 2026-12-15

### Added

- Add `(ocotillo classes)` with first-class class values, separate
  constructors, single inheritance, interfaces, instance fields, `init` clauses and
  methods with `self` and `super`. It shares reflection procedures with
  `(ocotillo python)`. Classes derived from Python types expose their
  methods to Python and can call inherited Python implementations with
  `super`.

## [0.13.0] - 2026-12-15

### Changed

- **Breaking change.** Replace `(scheme python)` with `(ocotillo python)`,
  `(concurrency futures)` with `(ocotillo futures)`, and `(net fetch)` with
  `(ocotillo fetch)`. The old names have no aliases. See the
  [migration guide](docs/compatibility.md#extension-imports).

## [0.12.4] - 2026-12-15

### Added

- Complete SRFI 211 with the combined `(srfi 211)` library and the
  `srfi-211` feature for `features` and `cond-expand`.
- Add `(srfi 211 presyntax)` for macro input containing both syntax identifiers
  and ordinary symbols.
- Add `(srfi 211 with-ellipsis)` to choose the repetition identifier in
  a lexical region, including patterns and templates of nested macros.
- Add the opt-in `(srfi 211 define-macro)` compatibility library for legacy
  Lisp-style macros, including SRFI 213 property lookup.
- Add `(srfi 211 implicit-renaming)` with hygienic output, explicit injection
  and definition-site lookup for SRFI 213.
- Add `(srfi 211 syntactic-closures)` with SC and RSC transformers, lexical
  environment capture and four-argument SRFI 213 property lookup.

## [0.12.3] - 2026-12-15

### Added

- Add `(srfi 211 syntax-case)` with hygienic pattern matching, clause guards,
  `with-syntax`, quasisyntax and syntax object conversions. SRFI 211 remains
  partially implemented.
- Add SRFI 188 splicing syntax bindings, preserving lexical macro scopes
  across definitions in the enclosing body or library.
- Add SRFI 212 identifier aliases that share variable and syntax bindings,
  including assignment and syntax-case pattern variables.
- Add SRFI 213 identifier properties with expansion-time lookup, lexical
  shadowing, re-exports and conflict checks. Lookup supports low-level,
  syntax-case and explicit-renaming transformers.

### Documentation

- Document the new macro facilities, their interaction and remaining SRFI 211
  limitations; synchronize the compatibility matrix and reference guides.

## [0.12.2] - 2026-12-14

### Changed

- Extend guarded native vector indexing, length queries and effect-position
  writes to calculated operands inside compiled procedures. Capture the
  procedure and operands once in left-to-right call order before checking
  receiver, index and element types. Preserve checked fallbacks, rebinding,
  packed representation checks and source-level debugger behavior.

- Eliminate redundant scalar guards for vector indices and packed setter
  values whose exact type, nonnegativity or element range is proven from
  literals, native arithmetic and nonnegative induction variables. Retain
  per-access procedure, receiver, representation and upper-bound checks.

## [0.12.1] - 2026-12-14

### Changed

- Accelerate binary division of built-in inexact real numbers (including
  mixed integer/float operands) and conversion of integral floats to exact
  integers. Retain exact rational and complex arithmetic, signed-zero and
  nonfinite behavior, and the checked paths for foreign numeric types.
  In Walk West's fixed-seed terrain benchmark on CPython 3.14.7t, the
  paired median cold-generation CPU time fell 5.3–8.9% across six isolated
  sites; warm gains were smaller and cache-hit timings inconclusive.

## [0.12.0] - 2026-12-14

### Changed

- Prove nonnegative exact integer induction variables in simple named-let
  and do loops, removing redundant vector index checks. Lower single
  unit-step vector loops with invariant bounds to a guarded Python range,
  preserving the original loop for other bounds and keeping receiver,
  procedure, element and upper-bound checks at each access.
- Compile eligible ordinary and SRFI 160 vector accesses to guarded native
  Python indexing, length queries and effect-only assignments. Preserve
  checked fallbacks for rebound procedures, foreign objects, invalid
  indices and values, and complex reads and writes.

### Fixed

- Check the receiver type of ordinary vector accesses with literal indices,
  consistently with dynamic indices and first-class procedure calls. Code
  that used the previous shortcut to index non-vector Python objects must
  use explicit Python interoperability instead.

## [0.11.5] - 2026-12-14

### Changed

- Reduce overhead in SRFI 160 packed numeric vector reads, writes, length
  queries and construction. Keep the existing packed representation, element
  validation, exact nonnegative index checks and disjoint vector types.
- Use native packed-storage operations for SRFI 160 fill, copy!, reversal,
  reverse-copy and concatenation. Preserve overlap safety, logical complex
  pairs, existing buffer views and checked ranges; bound fill temporaries.

### Fixed

- Preserve SRFI 160 homogeneous vector types through Python pickle and
  multiprocessing round trips, including vectors serialized by earlier
  versions. Restore the canonical type descriptor without unpacking the
  numeric storage.

## [0.11.4] - 2026-12-14

### Added

- Advertise SRFI 101 and SRFI 133 through `features` and `cond-expand`.
  Retain the documented SRFI 101 variadic append complexity qualification.
- Implement SRFI 115 numbered and named backreferences, ordered greedy and
  non-greedy repetition, and look-around with fixed-length look-behind.
  Advertise the corresponding optional regex features. Ordinary patterns
  retain the Thompson NFA; extended matching uses a capture-aware work list.
  Backreferences may require additional time and memory. Nonstandard list
  captures are not supported in extended patterns.

### Changed

- Optimize SRFI 144 fused multiply-add through the host's `math.fma` when
  available, independently of operating system and CPU architecture.
  Advertise `fl-fast-fl+*` on that path; retain exact-rational fused
  arithmetic without the speed flag on Python 3.12 and the current browser
  runtime.

### Fixed

- Reject negative, noninteger and boolean vector indices in the checked
  procedures and route dynamic and invalid literal indices through those
  checks rather than unchecked Python indexing.
- Validate fixed-width look-behind, preserve capture histories when matching
  backreferences, and retain lexical capture numbering across repetitions.
- Add the pinned upstream SRFI 133 suite (106 assertions), regex regression
  and browser tests, and focused cross-platform FMA semantic and timing
  checks.

## [0.11.3] - 2026-12-13

### Added

- Add SRFI 8 (`receive`), SRFI 26 (`cut` and `cute`), SRFI 31 (`rec`),
  SRFI 61 (generalized `cond`), and SRFI 219 (higher-order `define`)
  as opt-in syntax libraries, without provisional Yellow library names.
- Expose SRFI 111 boxes, SRFI 117 list queues, SRFI 121 historical
  generators, and SRFI 141 integer division under their own SRFI import
  names. The corresponding Scheme facades share the canonical bindings;
  `(scheme generator)` continues to follow SRFI 158.
- Implement SRFI 195 fixed-arity multiple-value boxes, sharing the four
  original box bindings with SRFI 111 and `(scheme box)`. Add SRFI 210
  multiple-value application, collection, assignment and composition.

### Fixed

- Register the new Scheme suites and feature identifiers, test shared
  facade binding identity, and keep the browser Akku installation demo
  independent of newly bundled SRFI 8 by using `(rapid receive)`.
- Synchronize the README, R7RS status and library guide with the current
  inventory: 50 bundled SRFI families and 81 import names.

## [0.11.2] - 2026-12-13

### Added

- Add SRFI 159 combinator formatting, SRFI 166 monadic formatting and
  the adopted `(scheme show)` facade. Share lazy formatting, exact numeric
  conversion, pretty printing, Unicode widths and coroutine-backed columns;
  keep the edition-specific state interfaces and defaults.
- Implement SRFI 146 ordered and hash mappings, including `(scheme mapping)`
  and `(scheme mapping hash)`, using persistent AVL trees and HAMTs.
  Include range selection, split/join, comparator-based equality and hashing,
  and both pinned upstream suites.
- Add SRFI 144 flonums and `(scheme flonum)`, with binary64 arithmetic,
  single-rounding fused multiply-add, signed quotient bits, and portable
  special functions.
- Add SRFI 115 Scheme regular expressions and `(scheme regex)` using the
  portable Thompson NFA, compact character sets and Unicode 17 grapheme
  data. Optional backreferences are absent.
- Implement SRFI 143 fixnums and `(scheme fixnum)` with a portable signed
  63-bit range, checked arithmetic, exact carries and bit-field operations.

### Fixed

- Audit the new Tangerine libraries: validate regexp capture fields and
  zero-count repetitions, preserve assertion contexts and full-match
  acceptance; truncate flonum quotients before rounding and preserve IEEE
  signs; correct character wrapping, padding, numeric fitting, ANSI scope,
  and file cleanup in formatting. Add high-precision Bessel reference
  cases, targeted contracts and browser smoke tests.

## [0.11.1] - 2026-12-13

### Added

- Implement SRFI 124 ephemerons and `(scheme ephemeron)`. Native pairs,
  records, mutable strings and ephemerons support GC-owned conditional
  associations, including datum-to-key cycles. Other keys use the
  conservative fallback explicitly permitted by SRFI 124.
- Implement SRFI 134 immutable deques and `(scheme ideque)` using a persistent
  two-stream banker's deque, with amortized constant-time end operations,
  eager callbacks and snapshotting list conversions.

## [0.11.0] - 2026-12-13

### Added

- Implement SRFI 41 streams and `(scheme stream)` with independently delayed
  heads and tails, memoized promises, stream matching and comprehensions.
- Implement SRFI 116 immutable pairs and lists and `(scheme ilist)`, with
  disjoint pair types, structural equality, conversions and comparators.
- Implement SRFI 127 lazy sequences and `(scheme lseq)` using ordinary pairs
  and generator-backed tails that are realized in place.
- Add SRFI 101 persistent random-access pairs and lists and `(scheme rlist)`
  using a segmented regular-digit forest of measured 2–3 trees. Support
  bounded end operations, logarithmic binary concatenation and compressed
  construction, index-sensitive finite-chain access, tail and updates,
  logical pair identity, identity hashing, and shared/cyclic quotation.
  The unrestricted variadic append complexity claim remains qualified.

### Fixed

- Synchronize Red Edition availability, feature identifiers, implementation
  notes, reference links and attribution. Keep SRFI 101 discoverable as a
  library without advertising an unconditional SRFI feature identifier.

## [0.10.3] - 2026-12-13

### Fixed

- Analyze Scheme dependency graphs with more than 128 source files in the
  language server, including incremental dependency-cache reuse. Bound the
  aggregate retained Scheme source text instead of the number of files while
  preserving the existing expansion-work and worker safeguards.

## [0.10.2] - 2026-12-13

### Added

- Implement SRFI 113 sets and bags and the Red Edition `(scheme set)`
  facade using shared comparator-aware hash tables. Support functional
  and linear updates, representative-aware search, bag multiplicities,
  nested collection comparators, and both map/unfold argument orders.

## [0.10.1] - 2026-12-13

### Added

- Implement SRFI 125 comparator-based hash tables and the Red Edition
  `(scheme hash-table)` facade, including immutable tables, scoped callback
  traversal, variadic updates, multiple values, and left-biased set operations.
  Unify hash-table storage across SRFI 69 and SRFI 125, with interoperable
  tables and API-specific copy/merge/reflection behavior. Correct the
  legacy case-insensitive default hash and identity hashing of immediate
  values; keep default hash results nonnegative. Share stack-safe structural
  hashing between SRFI 69 and SRFI 128, support equal cyclic keys, remove
  the representation-dependent fallback for foreign objects, and improve
  numeric hash distribution with a process-random salt.

## [0.10.0] - 2026-12-13

### Changed

- Implement SRFI 64 independent runners, callbacks, result properties, scoped
  test selection, skipped groups, expected failures and unexpected successes.
  Automatically created runners are uninstalled at the end of the outermost
  group; select an explicit runner to inspect it afterward. Result kinds are
  Scheme symbols instead of strings. Preserve the simple summary, Python
  exception-type support and `test-exit-code` (including unexpected passes).

## [0.9.4] - 2026-12-13

### Added

- Complete public implicit Python builtin names in expression positions and
  resolve receiver methods on direct known builtin constructors and single
  initializers. Respect Scheme-reserved names, lexical/module shadowing,
  explicit imports and subsequent writes without executing application code.

## [0.9.3] - 2026-12-13

### Added

- Search Scheme binding references across a bounded editor workspace and
  prepare and verify binding-aware rename edits by reanalyzing the proposed
  sources. Include written import/export occurrences and unsaved overlays;
  refuse unsafe or incomplete refactorings. Support larger workspace inventories,
  fast lexical references and bounded, resumable project reference searches.

## [0.9.2] - 2026-12-12

### Added

- Discover installed Scheme library wheels from declarative
  `ocotillo.library_sources` entry points in runtime and language-server
  discovery, without importing Python providers. Preserve legacy runtime
  entry points and track metadata and library resolution changes.

## [0.9.1] - 2026-12-12

### Added

- Resolve adjacent Python .pyi files and installed stub packages in source-only
  language-server analysis. Preserve written overload alternatives, stub
  reexports and conservative constructor/receiver metadata for native APIs.

## [0.9.0] - 2026-12-12

### Added

- Reuse complete dependency analysis across entry-buffer edits, restoring
  fresh lexical and macro environments for each snapshot. Invalidate cached
  analysis when source, include, Python metadata or library resolution changes.

### Fixed

- Keep large-buffer editing responsive with incremental LSP text changes,
  a bounded input queue and debounced push diagnostics. Interactive queries
  and saves can refresh diagnostics immediately.
- Reuse the current semantic snapshot for signature help, including negative
  results, instead of expanding the document again. Skip cancelled queued LSP
  requests before starting analysis. Reuse complete ordinary identifier
  candidates as the prefix grows in an otherwise unchanged context.
- Preserve complete completion and signature-help results across unrelated
  edits to already-open buffers. Entry and dependency edits still rebuild
  affected queries; partial and unresolved queries remain conservative.

## [0.8.0] - 2026-12-12

### Added

- Add the `ocotillo dap` Debug Adapter Protocol server for local Scheme
  programs, using optional debugpy in the project's Python environment.
  Launch a Scheme entry point from an editor, set source breakpoints in
  programs and libraries, step through code, and inspect stack frames and
  local variables with Scheme identifier names. The adapter filters out
  Ocotillo's Python runtime frames by default. See the
  [debugger guide](docs/debugger.md) for Emacs/Dape configuration,
  other DAP clients, and the limits of source-level debugging.
- Add `--source-libraries` to compile libraries with original Scheme
  filenames and line locations without reading or writing the normal
  compiled library cache. This mode is used by the debugger; ordinary
  execution and the browser build do not require debugpy.

### Fixed

- Increase the bounded language-server analysis work budget so larger
  projects with transitive Scheme imports can be indexed. Preserve the
  existing worker timeout, source limits and runaway macro protection.
- Resolve unshadowed implicit Python builtin references such as `str`
  and `len` in source analysis, including hover metadata and available
  signature help, while preserving Scheme bindings and reserved names.

## [0.7.0] - 2026-12-12

### Added

- Add the `ocotillo lsp` stdio language server. Share the real
  Scheme compiler's lexical binding and macro expansion rules with source
  analysis, including hygienic occurrence tracking, hover, definition and
  implementation navigation, document references and highlights, diagnostics,
  expression/import completion and signature help. Resolve source-visible
  Python APIs and conservative receiver types without importing workspace
  modules or executing application code. Run analysis in a bounded worker.
  See [editor setup and limitations](docs/lsp.md).

## [0.6.2] - 2026-12-11

### Fixed

- Decode URL-encoded form fields from bytes in WHATWG order: split fields,
  replace plus signs, percent-decode, then decode UTF-8. Preserve characters
  split between literal and escaped bytes, including a literal BOM.

## [0.6.1] - 2026-12-11

### Fixed

- Validate native Fetch HTTP/1.1 response framing, including identical
  repeated Content-Length values, invalid lengths and transfer codings,
  chunk delimiters and complete trailers. Normalize received header values.
  Extend the portable Fetch suite with raw HTTP framing regressions.

## [0.6.0] - 2026-12-11

### Documentation

- Correct the R7RS-large progress table to track the published edition
  ballots, including the implemented `(scheme charset)` and `(scheme text)`
  libraries, and distinguish edition selections from final standard conformance.

### Added

- Complete the server-side Fetch streaming contract: non-consuming readiness,
  interim response handling, bounded gzip/deflate decoding, and validation of
  multipart media types and boundaries. Add a standalone portable test suite.

- Add Fetch deadline and combined cancellation signals
  (`abort-signal-timeout`, `abort-signal-any`, `timeout-error?`).
  Preserve cancellation causes across redirects, clones and body reads.

- Implement SRFI 275 URI, IRI, path, normalization and utility libraries,
  with persistent updates, strict UTF-8 percent encoding and RFC 3986/3987
  parsing and resolution.

- Add SRFI 48 intermediate format strings, sharing a formatter with SRFI 28
  while preserving the basic library's directive set.

- Implement SRFI 152's reduced string library and SRFI 135 immutable texts,
  including `(srfi 135 texts)` and the adopted `(scheme text)` facade.
  Both use shared Unicode string algorithms; R7RS-small bindings are unchanged.

- Implement SRFI 14 character sets and the adopted `(scheme charset)` library,
  using compact immutable Unicode ranges and functional linear updates.

- Add `(ocotillo keywords)` with first-class `apply/kw` for Scheme keyword
  association lists and native Python mappings. Re-export the keyword forms
  and `apply/kw` from `(scheme python)`.

### Changed

- **Breaking:** `fetch` and `make-request` now accept a single optional
  association list of named options rather than positional options.
  Requests retain explicit configuration; per-call options take precedence.
  Add `headers-contains?` and enforce the generated multipart Content-Type.

- Use WHATWG URL for Fetch parsing, serialization, redirect resolution and
  origin checks. Preserve the canonical request target across native transports.
  **Breaking:** request URLs follow WHATWG serialization, including fragments,
  omitted default ports, numeric IPv4 and encoded dot-segment normalization.
  Public SRFI 275 behavior is unchanged.

- Restore the ordinary `**` keyword in SRFI 177. **Breaking:** replace
  `(call/kw proc arg ... (** options))` with
  `(apply/kw proc arg ... options)` from `(ocotillo keywords)` or `(scheme python)`.

## [0.5.12] - 2026-12-11

### Fixed

- Initialize each SRFI 18 thread with its own exception handler instead of
  inheriting the creator's handlers. Preserve creation-time parameter
  bindings and deliver uncaught exceptions to joining threads.

## [0.5.11] - 2026-12-11

### Changed

- License Ocotillo's original code under MIT instead of Apache-2.0.
  Preserve third-party notices and the licenses of previous releases.

## [0.5.10] - 2026-12-11

### Added

- Add optional timeouts and fallback values to `await` and `touch`.
  Timing out does not cancel the future.

## [0.5.9] - 2026-12-11

### Fixed

- Inherit active parameter bindings when creating SRFI 18 threads, including
  eager and lazy futures. Do not rerun parameter conversion procedures.

## [0.5.8] - 2026-12-11

### Fixed

- Make `await-all` explicitly reject zero or multiple values per future,
  rather than relying on implementation-specific `let-values` arity errors.

## [0.5.7] - 2026-12-11

### Added

- Add optional eager or lazy scheduling to futures. Eager remains the default;
  lazy futures start on demand, and polling never starts them. `await-all`
  starts all lazy inputs before collecting results in order.

## [0.5.6] - 2026-12-11

### Added

- Generate a searchable Scheme library reference and publish the existing guides
  alongside the browser REPL, with a Docs link and the same visual styling.

## [0.5.5] - 2026-12-11

### Fixed

- Remove a stale Scheme library source that prevented the browser build.

## [0.5.4] - 2026-12-11

### Added

- Add adopted `(scheme generator)` (SRFI 158), `(scheme list-queue)` (SRFI 117),
  and `(scheme bytevector)` (R6RS bytevectors with the adopted R7RS-small
  `bytevector-copy!` order), with focused Scheme and export tests. Availability
  does not imply full conformance.
- Add `(scheme string)` to the not-yet-implemented R7RS-large status table.

## [0.5.3] - 2026-12-10

### Changed

- Add a Red, Tangerine, and Yellow implementation-progress table to the README.

## [0.5.2] - 2026-12-10

### Added

- Implement adopted R7RS-large `(scheme box)` (SRFI 111) and `(scheme division)` (SRFI 141) libraries.

## [0.5.1] - 2026-12-10

### Added

- Add R7RS-large facades for lists, comparators, sorting, bitwise operations,
  ordinary vectors, and SRFI 160 numeric vectors.
- Implement SRFI 133 ordinary vectors and the `(scheme vector)` library.

### Fixed

- Correct SRFI 1 exports and improve SRFI 132 sorting/selection, SRFI 151
  bit-field reversal, and SRFI 158 accumulator EOF handling.

## [0.5.0] - 2026-12-09

### Added

- Release tooling under `uv run release` for patch, minor, and major version
  bumps. It promotes changelog notes, updates `ocotillo.__version__`, commits,
  tags, and can skip pushing with `--no-push`.
- GitHub Release creation in the tag-triggered release workflow, alongside the
  existing PyPI publish.
- Add "ocotillo.library_paths" to import providers and document its usage for scheme libraries.

## [0.4.0] - 2026-12-09

### Added

- Completed `(srfi 211 low-level)` with syntax templates (`syntax` and
  `#'template`), syntax unwrapping, identifier predicates and comparison,
  and fresh identifier generation. A one-argument procedure can now serve
  as a low-level transformer, including with `make-variable-transformer`.

### Changed

- Both the low-level and explicit-renaming libraries export `identifier?`.
  The low-level predicate recognizes syntax identifiers, while the
  explicit-renaming predicate also accepts symbols. When importing both
  libraries, use `only`, `rename`, or `prefix` to select the intended binding.

## [0.3.2] - 2026-12-09

### Added

- Explicit-renaming macros can call `(declaration-module)` to get the calling
  module's name for a top-level declaration, or `#f` for a lexical declaration.

## [0.3.1] - 2026-12-08

### Fixed

- Imported library variables now follow assignments in their defining library,
  including changes to exported procedures when a library is reloaded.
- Writing a cyclic record terminates, including when an error message prints
  a record that contains itself.

## [0.3.0] - 2026-12-08

The minor number goes up because the procedure of an
`er-macro-transformer` macro is now given identifiers where it was given
symbols. "Changed" below says what to write instead.

### Added

- `(srfi 139)`, syntax parameters: `define-syntax-parameter` and
  `syntax-parameterize`. A macro can give its user a keyword, such as
  `return`, that means something only inside the macro's body.
- Four of the libraries of SRFI 211, each whole:
  `(srfi 211 explicit-renaming)` with `er-macro-transformer` and
  `identifier?`, `(srfi 211 identifier-syntax)`,
  `(srfi 211 variable-transformer)` with `make-variable-transformer`, and
  `(srfi 211 syntax-parameter)`. A keyword can now stand for an expression
  where it's written alone, and say what `set!` of it does.
  [SRFI 211](https://vidjuheffex.github.io/ocotillo/docs/reference/srfi211/) lists the bundled interfaces.
- `(srfi 211 low-level)` with `identifier->symbol`, which gives the symbol
  an identifier was written as, and `construct-identifier`, which makes a
  name for whoever wrote another identifier. The rest of what the SRFI
  lists for the library isn't there yet.
- `(srfi 190)`, coroutine generators written as a body:
  `coroutine-generator`, `define-coroutine-generator` and `yield`. They are
  the generators of `(srfi 158)` and run as those do.
- Coroutine generators work in the browser REPL: `make-coroutine-generator`
  and `make-for-each-generator` of `(srfi 158)`, and `(srfi 190)`. The
  procedure runs on a WebAssembly stack of its own there, which needs a
  browser with WebAssembly stack switching (JavaScript Promise
  Integration). Before, the first call raised an error, as it still does in
  a browser without it. [SRFI 158](https://vidjuheffex.github.io/ocotillo/docs/reference/srfi158/) describes the browser differences.

### Changed

- The keyword of an `er-macro-transformer` macro written alone, such as `k`
  in `(list k)`, is a use of the macro, and the procedure is called with the
  identifier. Before, it was a syntax error, as a `syntax-rules` keyword
  written alone still is.
- `er-macro-transformer` is a procedure, as SRFI 211 has it, and no longer
  syntax. The transformer of a syntax definition can be any expression
  whose value it returned, evaluated while the program is compiled:
  `(define-syntax k (make-my-transformer 1))`. An import of it from
  `ocotillo.lang.core` still works.
- The procedure of `er-macro-transformer` is given the identifiers of its
  form as identifier objects, as SRFI 211 has it, and no longer as symbols.
  `symbol?` is false of one and `(eq? (cadr form) 'else)` is always false:
  use `identifier?`, `(compare (cadr form) (rename 'else))`, and
  `identifier->symbol` of `(srfi 211 low-level)` for the name. A macro that
  only puts the parts of its form in its result is unaffected.
- `rename` takes a whole form as well as a symbol. It renames the symbols
  the procedure wrote and leaves the identifiers of the macro's use as they
  are.
- A symbol that the procedure puts in its result means what it would where
  the macro's keyword was written, which matters when another macro's
  template wrote the keyword: before, such a symbol was looked up in the
  program that used that template.
- A keyword defined with `er-macro-transformer` where the module already
  had a variable of its name is the keyword from then on. Before, the name
  written alone was still the variable.

### Fixed

- A transformer procedure in `let-syntax`, `letrec-syntax` or a body that
  used a local variable of the procedure around it failed with an internal
  `ValueError`. It's a syntax error now that names the variable, since the
  procedure is called while the program is compiled.
- A circular literal in a program, such as `'#0=(a b . #0#)`, is the
  circular list it's written as. Before, compiling it never ended and used
  more and more memory.
- A part of a literal with a datum label is one object wherever the literal
  has it: in `'(#0=(a) #0#)` the two elements are `eq?`. Before, each was a
  list of its own.
- `equal?` returns for circular lists and vectors, as R7RS requires:
  `(equal? '#0=(a b . #0#) '#0=(a b a b . #0#))` is `#t`. Before, it never
  returned for circular lists and raised `RecursionError` for vectors, as
  it did for lists nested some thousands deep, which it now compares.
- A cycle in a program outside a literal is a syntax error, as R7RS has it
  as an error: a form that is a part of itself, such as `#0=(when #t #0#)`,
  a circular list where a form has a list, such as the arguments in
  `(+ . #0=(1 . #0#))`, and a cycle in a `syntax-rules` or
  `identifier-syntax` form, a quasiquote template, a `cond-expand`
  requirement or an import set. Before, compiling one never ended, and most
  used more and more memory.

## [0.2.1] - 2026-12-08

### Added

- `(srfi 158)`, generators and accumulators. A procedure given to
  `make-coroutine-generator` can call `yield` from anywhere. It runs on a
  thread of its own, in the dynamic environment of the call it is answering.
  [SRFI 158](https://vidjuheffex.github.io/ocotillo/docs/reference/srfi158/) describes the thread behavior. An
  import of `(srfi 158)` now finds this library ahead of one installed by
  Akku.

## [0.2.0] - 2026-12-08

Install it, run it: a program's libraries are compiled as it imports them,
so nothing is built first and no program keeps a list of them.

### Added

- The `ocotillo` command. Alone it starts the REPL, and `ocotillo FILE.scm
  ARG ...` runs a program with the rest as its command line.
  `python -m ocotillo` and `uvx ocotillo-scheme` are the same command.
- A program imports the libraries in the `.sld` files beside it. A library
  is compiled the first time it's imported and compiled again only when its
  source, a file it includes, a library it imports, or Ocotillo has changed.
- A `[tool.ocotillo]` table in `pyproject.toml` marks a project, and its
  `library-path` lists the directories of the project's libraries.
- `(world terrain)` can be the file `world_terrain.sld` as well as
  `world/terrain.sld`, and is the Python module `world_terrain`. Python
  imports a project's libraries by name once it has imported `ocotillo`.
- `ocotillo build ENTRY ... -o DIR` compiles the libraries that programs
  import, and a run with `OCOTILLO_PREBUILT=DIR` loads them without their
  sources.
- `ocotillo.run(path, argv)` and `ocotillo.repl()` in Python.
- A license: Ocotillo is released under the Apache License 2.0.

### Changed

- Compiled libraries are kept in `.scheme-build` in the project, or in the
  user's cache directory outside one, and no longer beside the package.
  `--build-dir` and `OCOTILLO_BUILD_DIR` choose another directory.
- A library found on the library path or in an Akku project is cached like a
  bundled one. A traceback through a cached library shows its generated
  Python, where one compiled in the same run shows the Scheme source.
- The REPL looks for libraries in the working directory.
- The REPL's module is `ocotillo.console`, since `ocotillo.repl` is now the
  function that starts it.
- The browser REPL keeps its sessions in tabs on one page. Demos open as tabs
  instead of new browser tabs, and **+** starts another session.
- A browser demo enters its steps one at a time, each followed by its output.
- A browser session starts by printing the Ocotillo version.

### Removed

- The `scheme-repl` and `scheme-test` commands. Use `ocotillo` and
  `python -m ocotillo.test`.
- `ocotillo.build`, with `build_core_libraries`. Nothing has to be called
  before a library is imported.
- `ocotillo.source_libraries` and `ocotillo.CORE_LIBRARY_PATHS`.
  `ocotillo.libraries` finds libraries now, and `ocotillo.core_library_files()`
  still lists the bundled ones.

## [0.1.0] - 2026-12-07

First release.

### Added

- An R7RS Scheme that compiles to Python: a reader, a hygienic macro expander
  (`syntax-rules` and `er-macro-transformer`), and a compiler that emits Python
  source with proper tail calls and Scheme line numbers.
- The R7RS-small libraries, including `(scheme eval)`, `(scheme repl)` and
  `(scheme r5rs)`.
- SRFI 1, 18, 27, 28, 64, 69, 128, 132, 151, 160, 170, 177, 180, 192 and 215.
- `(scheme python)` for calling Python from Scheme, with dot syntax
  (`obj.attr`, `(.method obj)`, `module..name`) in the modules that import it.
- `(net fetch)` and `(concurrency futures)`.
- A Scheme library is a Python module, so Python imports Scheme libraries by
  name. The README documents how Scheme names are spelled in Python.
- The `scheme-repl` and `scheme-test` commands, and a REPL that runs in the
  browser.
- Importing R7RS libraries installed by Akku.
- The feature identifiers `ocotillo` and `ocotillo-0.1.0`, and
  `scheme-repl --version`.

[Unreleased]: https://github.com/vidjuheffex/ocotillo/compare/v0.17.5...HEAD
[0.17.5]: https://github.com/vidjuheffex/ocotillo/compare/v0.17.4...v0.17.5
[0.17.4]: https://github.com/vidjuheffex/ocotillo/compare/v0.17.3...v0.17.4
[0.17.3]: https://github.com/vidjuheffex/ocotillo/compare/v0.17.2...v0.17.3
[0.17.2]: https://github.com/vidjuheffex/ocotillo/compare/v0.17.1...v0.17.2
[0.17.1]: https://github.com/vidjuheffex/ocotillo/compare/v0.17.0...v0.17.1
[0.17.0]: https://github.com/vidjuheffex/ocotillo/compare/v0.16.9...v0.17.0
[0.16.9]: https://github.com/vidjuheffex/ocotillo/compare/v0.16.8...v0.16.9
[0.16.8]: https://github.com/vidjuheffex/ocotillo/compare/v0.16.7...v0.16.8
[0.16.7]: https://github.com/vidjuheffex/ocotillo/compare/v0.16.6...v0.16.7
[0.16.6]: https://github.com/vidjuheffex/ocotillo/compare/v0.16.5...v0.16.6
[0.16.5]: https://github.com/vidjuheffex/ocotillo/compare/v0.16.4...v0.16.5
[0.16.4]: https://github.com/vidjuheffex/ocotillo/compare/v0.16.3...v0.16.4
[0.16.3]: https://github.com/vidjuheffex/ocotillo/compare/v0.16.2...v0.16.3
[0.16.2]: https://github.com/vidjuheffex/ocotillo/compare/v0.16.1...v0.16.2
[0.16.1]: https://github.com/vidjuheffex/ocotillo/compare/v0.16.0...v0.16.1
[0.16.0]: https://github.com/vidjuheffex/ocotillo/compare/v0.15.14...v0.16.0
[0.15.14]: https://github.com/vidjuheffex/ocotillo/compare/v0.15.13...v0.15.14
[0.15.13]: https://github.com/vidjuheffex/ocotillo/compare/v0.15.12...v0.15.13
[0.15.12]: https://github.com/vidjuheffex/ocotillo/compare/v0.15.11...v0.15.12
[0.15.11]: https://github.com/vidjuheffex/ocotillo/compare/v0.15.10...v0.15.11
[0.15.10]: https://github.com/vidjuheffex/ocotillo/compare/v0.15.9...v0.15.10
[0.15.9]: https://github.com/vidjuheffex/ocotillo/compare/v0.15.8...v0.15.9
[0.15.8]: https://github.com/vidjuheffex/ocotillo/compare/v0.15.7...v0.15.8
[0.15.7]: https://github.com/vidjuheffex/ocotillo/compare/v0.15.6...v0.15.7
[0.15.6]: https://github.com/vidjuheffex/ocotillo/compare/v0.15.5...v0.15.6
[0.15.5]: https://github.com/vidjuheffex/ocotillo/compare/v0.15.4...v0.15.5
[0.15.4]: https://github.com/vidjuheffex/ocotillo/compare/v0.15.3...v0.15.4
[0.15.3]: https://github.com/vidjuheffex/ocotillo/compare/v0.15.2...v0.15.3
[0.15.2]: https://github.com/vidjuheffex/ocotillo/compare/v0.15.1...v0.15.2
[0.15.1]: https://github.com/vidjuheffex/ocotillo/compare/v0.15.0...v0.15.1
[0.15.0]: https://github.com/vidjuheffex/ocotillo/compare/v0.14.9...v0.15.0
[0.14.9]: https://github.com/vidjuheffex/ocotillo/compare/v0.14.8...v0.14.9
[0.14.8]: https://github.com/vidjuheffex/ocotillo/compare/v0.14.7...v0.14.8
[0.14.7]: https://github.com/vidjuheffex/ocotillo/compare/v0.14.6...v0.14.7
[0.14.6]: https://github.com/vidjuheffex/ocotillo/compare/v0.14.5...v0.14.6
[0.14.5]: https://github.com/vidjuheffex/ocotillo/compare/v0.14.4...v0.14.5
[0.14.4]: https://github.com/vidjuheffex/ocotillo/compare/v0.14.3...v0.14.4
[0.14.3]: https://github.com/vidjuheffex/ocotillo/compare/v0.14.2...v0.14.3
[0.14.2]: https://github.com/vidjuheffex/ocotillo/compare/v0.14.1...v0.14.2
[0.14.1]: https://github.com/vidjuheffex/ocotillo/compare/v0.14.0...v0.14.1
[0.14.0]: https://github.com/vidjuheffex/ocotillo/compare/v0.13.1...v0.14.0
[0.13.1]: https://github.com/vidjuheffex/ocotillo/compare/v0.13.0...v0.13.1
[0.13.0]: https://github.com/vidjuheffex/ocotillo/compare/v0.12.4...v0.13.0
[0.12.4]: https://github.com/vidjuheffex/ocotillo/compare/v0.12.3...v0.12.4
[0.12.3]: https://github.com/vidjuheffex/ocotillo/compare/v0.12.2...v0.12.3
[0.12.2]: https://github.com/vidjuheffex/ocotillo/compare/v0.12.1...v0.12.2
[0.12.1]: https://github.com/vidjuheffex/ocotillo/compare/v0.12.0...v0.12.1
[0.12.0]: https://github.com/vidjuheffex/ocotillo/compare/v0.11.5...v0.12.0
[0.11.5]: https://github.com/vidjuheffex/ocotillo/compare/v0.11.4...v0.11.5
[0.11.4]: https://github.com/vidjuheffex/ocotillo/compare/v0.11.3...v0.11.4
[0.11.3]: https://github.com/vidjuheffex/ocotillo/compare/v0.11.2...v0.11.3
[0.11.2]: https://github.com/vidjuheffex/ocotillo/compare/v0.11.1...v0.11.2
[0.11.1]: https://github.com/vidjuheffex/ocotillo/compare/v0.11.0...v0.11.1
[0.11.0]: https://github.com/vidjuheffex/ocotillo/compare/v0.10.3...v0.11.0
[0.10.3]: https://github.com/vidjuheffex/ocotillo/compare/v0.10.2...v0.10.3
[0.10.2]: https://github.com/vidjuheffex/ocotillo/compare/v0.10.1...v0.10.2
[0.10.1]: https://github.com/vidjuheffex/ocotillo/compare/v0.10.0...v0.10.1
[0.10.0]: https://github.com/vidjuheffex/ocotillo/compare/v0.9.4...v0.10.0
[0.9.4]: https://github.com/vidjuheffex/ocotillo/compare/v0.9.3...v0.9.4
[0.9.3]: https://github.com/vidjuheffex/ocotillo/compare/v0.9.2...v0.9.3
[0.9.2]: https://github.com/vidjuheffex/ocotillo/compare/v0.9.1...v0.9.2
[0.9.1]: https://github.com/vidjuheffex/ocotillo/compare/v0.9.0...v0.9.1
[0.9.0]: https://github.com/vidjuheffex/ocotillo/compare/v0.8.0...v0.9.0
[0.8.0]: https://github.com/vidjuheffex/ocotillo/compare/v0.7.0...v0.8.0
[0.7.0]: https://github.com/vidjuheffex/ocotillo/compare/v0.6.2...v0.7.0
[0.6.2]: https://github.com/vidjuheffex/ocotillo/compare/v0.6.1...v0.6.2
[0.6.1]: https://github.com/vidjuheffex/ocotillo/compare/v0.6.0...v0.6.1
[0.6.0]: https://github.com/vidjuheffex/ocotillo/compare/v0.5.12...v0.6.0
[0.5.12]: https://github.com/vidjuheffex/ocotillo/compare/v0.5.11...v0.5.12
[0.5.11]: https://github.com/vidjuheffex/ocotillo/compare/v0.5.10...v0.5.11
[0.5.10]: https://github.com/vidjuheffex/ocotillo/compare/v0.5.9...v0.5.10
[0.5.9]: https://github.com/vidjuheffex/ocotillo/compare/v0.5.8...v0.5.9
[0.5.8]: https://github.com/vidjuheffex/ocotillo/compare/v0.5.7...v0.5.8
[0.5.7]: https://github.com/vidjuheffex/ocotillo/compare/v0.5.6...v0.5.7
[0.5.6]: https://github.com/vidjuheffex/ocotillo/compare/v0.5.5...v0.5.6
[0.5.5]: https://github.com/vidjuheffex/ocotillo/compare/v0.5.4...v0.5.5
[0.5.4]: https://github.com/vidjuheffex/ocotillo/compare/v0.5.3...v0.5.4
[0.5.3]: https://github.com/vidjuheffex/ocotillo/compare/v0.5.2...v0.5.3
[0.5.2]: https://github.com/vidjuheffex/ocotillo/compare/v0.5.1...v0.5.2
[0.5.1]: https://github.com/vidjuheffex/ocotillo/compare/v0.5.0...v0.5.1
[0.5.0]: https://github.com/vidjuheffex/ocotillo/compare/v0.4.0...v0.5.0
[0.4.0]: https://github.com/vidjuheffex/ocotillo/compare/v0.3.2...v0.4.0
[0.3.2]: https://github.com/vidjuheffex/ocotillo/compare/v0.3.1...v0.3.2
[0.3.1]: https://github.com/vidjuheffex/ocotillo/compare/v0.3.0...v0.3.1
[0.3.0]: https://github.com/vidjuheffex/ocotillo/compare/v0.2.1...v0.3.0
[0.2.1]: https://github.com/vidjuheffex/ocotillo/compare/v0.2.0...v0.2.1
[0.2.0]: https://github.com/vidjuheffex/ocotillo/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/vidjuheffex/ocotillo/releases/tag/v0.1.0

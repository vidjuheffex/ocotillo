# Mixed-library reload audit · Milestone 6C

**Keep the restart guard for mixed libraries.** Ocotillo at `42bbbb6` can
replace a module in place, but a procedure-only edit still runs the entire
library. Even an unchanged declaration can create a new record type or a new
location for macro-generated state. The narrow next experiment is compiler
support for replacing proven procedure bodies in their original environment.
This audit changes no runtime or compiler code.

## Reproduce the evidence

Run from the checkout. The last command opts into sibling sources.

```sh
uv run python -m unittest discover -s tests -p 'test_mixed_library_reload.py'
uv run python -m benchmarks.mixed_revisions
OCOTILLO_MIXED_SIBLINGS=1 uv run python -m unittest discover -s tests -p 'test_mixed_library_reload.py'
```

The [tests](../tests/test_mixed_library_reload.py) assert current behavior,
including failures of the desired experience. The generic fixture uses
ordinary libraries, SRFI 64, a Python factory and two hygienic slots.
The optional test copies Cairn (`13965a9`) session, model and their includes,
plus Reactive (`37cea9a`) libraries into a temporary directory. It runs
neither the application entry nor a renderer. The first edit changes only
`editable?` in the included state file. Later edits add a computed probe
and exports to the disposable copy. No declarations move between libraries.

| Observation | What the host can rely on today |
| --- | --- |
| Cairn procedure edit | New behavior visible. Both `app` and `shot` revert to false. A live slide fails the new predicate. This bypasses Bamboo's guard to measure the consequence of admitting the edit. |
| Same edit under Reactive | Frame 127 and selection 4 survive. Undo clears the selection and redo restores it. The history binding is not `eq?` to its predecessor. Test behavior as well as identity. |
| Added reactive cell and computed subscriber | Extra starts at 3, is set to 5, and the subscriber goes from 132 to 133 after changing the formula. A failing formula is rejected. Setting extra to 6 then delivers 134 through the prior formula. |
| Mutable variables and effects | Count resets, vector and hash contents revert, and a changed default of 100 takes effect. Adding one allocation causes two calls, including the preexisting initializer. A rejected attempt makes two more calls. |
| Partial library supplied as text | Omitting count removes it. The replacement procedure installs successfully and fails on invocation. A complete library declaration is required even with the string API. |
| Records | A retained predicate and accessor still work on their original instance. New predicate rejects it and the new accessor raises. Adding a procedure, changing constructor, adding, removing or renaming a field all create fresh types without a migration diagnostic. |
| Slots | Insertion, reordering and changing vector layout allocate fresh locations. The old reader still returns its decoder. The current binding reads false. Matching by position could silently exchange resources. |
| Included definitions | New mutually recursive procedures see a new private vector. Another edit replaces the vector. After removal a saved caller raises on the missing helper. |
| Failure | Reader, macro, injected Python code generation and initializer errors preserve prior bindings. Batch rejection restores the dependent result. Writes inside a preexisting vector and allocator effects survive. |

## Why a framework cannot patch this generally

[Session](../ocotillo/embedding.py) can replay successful loads, invalidate
transitive consumers and validate before switching generations. Its
dependency list flattens paths. The registry's private compilation records
track source digests, imports, availability and resolution, without a
cross-revision map from declarations to locations. Replay repeats startup.
Interactive eval targets the session top level. It offers no public way to
selectively edit a loaded library's private environment.

[In-place replacement](../ocotillo/runtime/reload.py) keeps the module
dictionary, replaces compilation metadata, carries the serial forward and
calls [libraries._compile](../ocotillo/libraries.py). Both file and string
entry points follow this path. [compile_library](../ocotillo/lang/module.py)
reads the declaration and resolves includes relative to the source.
The default [persistent compiler](../ocotillo/lang/cps_modules.py) interleaves
expansion, pending code execution and installing imports and transformers.
The direct path also executes units during compilation. A dry run of an
arbitrary edited library can itself have effects.

For a [Binding](../ocotillo/lang/syntax.py), the home globals dictionary and
munged name locate the value in that session. Imported assigned variables
follow their home. Other imports can hold published copies. Refresh uses
the previous import plan and origins, respecting local shadows. A rename,
prefix or re-export is a route to a binding. It supplies no independent
persistent state key. Private globals also matter to old bodies. A saved
`run` keeps its old increment while observing the current count. Lexical
captures, suspended callees and arbitrary saved values cannot be redirected
by changing an export. Bamboo can resolve known named callbacks again.

In the two-slot fixture the first generated names ended in
`1_storage` and `4_storage`, then `7_storage` and `10_storage` on reload.
The identifier transformer refers to a particular private vector.
`declaration-module` gives an ER transformer its use-site owner, which
helps Reactive key a named cell. It does not supply a persistent identity
for every definition a macro introduces. Neither line numbers nor expansion
serials survive general edits. For an unchanged declaration the safest
route is to keep the original syntax and storage together. A future matcher
would need resolved library and phase, source/include provenance, lexical
binding, transformer dependencies and unambiguous correspondence of
introduced definitions. Unknown, duplicated or effectful expansions must
be allowed to defeat matching.

[Record creation](../ocotillo/runtime/records.py) allocates a Python class
per execution. Preserve the entire unchanged declaration, including its
constructor, predicate and accessors. Equal field spelling alone proves
nothing about instance compatibility.

## Invalidation and transaction boundaries

| Edit | Conservative action |
| --- | --- |
| Private or exported body only | Direct late lookup can see new code. Keep clients only with unchanged resolution, calling contract and no compiled-in assumption or derived initializer. Refresh managed registrations. |
| Constant, initializer or internal dependency | Recompute affected consumers or restart. A digest can flag a changed default, but cannot decide whether to retain a live counter, reopen a connection or invalidate a cache. |
| New or removed name, changed import set or re-export | Re-resolve transformed imports and rebuild affected clients dependency first. Re-import for new exports. Reject broken required imports and unresolved references before dispatch. |
| Transformer or include | Invalidate owners and expansion consumers transitively. A changed include can contain just a body edit if proven after resolution. |
| Record, storage layout or ambiguous identity | Restart unless a separate owner can demonstrate compatibility and migration. |

In the imported macro test, replacing the transformer alone leaves the
client unchanged. After replacing its provider the prefixed client returns
`(2 9)` from new code and old storage. Recompiling the client yields
`(2 42)` and rebuilds its held record. Use ordered batches. Existing
`tests/test_hmr.py` covers replay through only, rename, re-export and prefix.
`tests/test_session_reload.py` covers cached macro and resolution changes.
The earlier audit and its tests are local untracked work at this baseline.

Pause dispatch on the owning thread. Use one synchronous
`call-with-reload-transaction` for the affected libraries, validate before
returning, and let errors escape. Registry maps and binding snapshots are
shallow. Rollback hooks see restored bindings. Commit hooks run after
publication and a throwing hook leaves the edit installed, as exercised by
`tests/test_reload.py`. Hooks run in reverse registration order. No automatic
undo covers I/O, native allocations, scheduled callbacks, worker activity
or mutations through shared references. Even validation must avoid those
effects or arrange compensation. See the [host contract](python.md#reload-libraries-with-retained-callbacks).

## First load and ownership

Bamboo working tree at `ca88f38` includes uncommitted 6B work. Its private
`launch.scm` discovers sources, inspects dependencies and preloads eligible
members under a revision scope before running the entry. `declarations.scm`
checks history brackets, writes and supported forms. Unknown forms create
boundaries. The REPL and revisions library stage ordered batches. This
explains why an extracted document fixture can pass while Cairn's session
still needs the guard.

The optional test selects the overlay before importing Reactive, then wraps
a separate import in `call-with-revision`. Compile user expressions that use
the imported syntax after this call returns. First-load participation is
possible for a known unit. There is no general per-library host wrapper
providing the resolved graph before initialization. Preloading selected
libraries can change effect order. If a second host needs automatic discovery,
consider a separate opt-in load wrapper receiving the resolved owner, source
and a once-only continuation at the normal load point, including cache hits.
It must preserve nesting, ordering and errors. A post-load path list arrives
too late. This hook alone cannot solve mixed replacement.

Reactive owns history, dependency edges, watchers, validation and disposal.
Its scope publishes the entries seen during a complete stage and retires
absent entries. **Never run a procedure-only patch as an empty Reactive
stage.** Leave the scope alone for such edits. For a complete supported
revision call `stage-revision!` once inside the transaction. Preserve order
around `current-history` and restore the prior dynamic context. Partial
computed changes would require explicit carry-forward semantics in Reactive
or a proven complete replay of its owned declarations in context.

Bamboo and Qt own safe points, UI and native lifetimes, watcher policy,
diagnostics, registration refresh and restarts. The application owns document
and resource semantics. Ocotillo should own compiler identity, resolution,
invalidation and transactional publication. No framework imports are needed.

## Proposed development API for a bounded experiment

| Approach | Result against the same mixed procedure edit |
| --- | --- |
| Full replacement, replay or restoring values afterward | Repeats effects and replaces record and syntax identities before restoration. |
| Metadata or host initializer filter alone | Useful for rejection. Cannot reconnect hidden bindings or safely infer dynamic context. |
| Preserved dictionary alone | Already implemented. Initializers overwrite it. |
| Compiler plan plus preserved environment | Can target just proven bodies and retain unchanged declaration groups. Needs compiler evidence before executing edits. |
| Stable identity across arbitrary expansion changes | Needed for broader edits. Defer until ambiguity, lifetime and macro effects have defensible rules. |

Propose one opt-in host operation, tentatively
`revise-procedures!(library)`, with an internal plan. This is a design sketch.
Use the existing transaction and compiler. Record development provenance
from first load, including cached inputs or reject when unavailable.
Compare complete source and includes before evaluating candidate forms.
Initially admit only unambiguous, unchanged-signature procedure definitions
with unchanged binding sets, imports, syntax and initializer dependencies.
Reject unknown transformer effects, changed optimization assumptions,
ambiguous references and startup-derived copies. A plain source diff cannot
establish these conditions.

Compile the affected recursive group against existing private homes and
syntax. Preserve every unrelated initializer, record and slot. Update imports,
keys and provenance together. A refusal should raise a structured condition
with owner, source span, binding if known and reason, before effects. Abort
the whole batch on error. Return changed names for host validation. Existing
APIs and ordinary production compilation keep their current semantics.

```scheme
;; Hypothetical host code, outside the application.
(call-with-reload-transaction
  (lambda ()
    (let ((changed (revise-procedures! '(cairn session))))
      (validate-registrations! changed)
      (reload-on-commit! refresh-dispatch!))))
```

Start with the actual `editable?` edit and require both handles, the slide,
history and all existing subscribers to survive. Demand bounded storage over
repeated accepted and rejected edits. New mutable definitions, reordered
macro invocations and changed defaults remain restart boundaries in this
first experiment. Admitting additions later requires proving order and
initializing exactly once on success, with compensation for failed effects.
No annotations, application imports, migration or second compiler pipeline.

## Lifetime measurements

[Benchmark](../benchmarks/mixed_revisions.py), one local CPython 3.15.3 run,
300 file edits per mode, then ten rejected initializers per mode. Each column
shows successive 100-edit batches. Tracing and instrumentation are enabled.
File writes and explicit collection are outside the latency sample.

| Metric | In place | Session replay |
| --- | --- | --- |
| Median reload ms | 10.84 / 10.90 / 11.05 | 22.27 / 23.17 / 22.80 |
| Median compiler iterator ms | 1.93 / 1.98 / 1.99 | 2.05 / 2.15 / 2.12 |
| Traced live KiB after GC | 181 / 252 / 335 | 178 / 190 / 196 |
| Current module slot vectors | 202 / 402 / 602 | 2 / 2 / 2 |
| Distinct dictionaries inside those vectors | 101 / 201 / 301 | 1 / 1 / 1 |
| Registry records / import edges | 6 / 6 throughout | 6 / 6 throughout |

Compiler iteration measures expansion and IR production, excluding later
persistent emission and execution. End-to-end time includes both. This is
a synthetic comparison, not a native memory or frame-time measurement.

After each batch one deliberately saved old procedure survived in both
modes. In place the shared module, one tracked environment and zero old
record classes survived. Replay retained zero old module objects, one old
environment and one old class through the saved function's globals. Releasing
it reduced replay survivors to zero. The in-place module remained live.
After rejection the result stayed 300, slot counts were unchanged and traced
memory was 386 / 237 KiB respectively. Dropping session and registry and
collecting cleared all four weak sets, with 152 / 89 KiB still traced.
These totals include Python caches and measurement overhead.

The in-place code tracker deliberately limits collection to known emitter
names. Generated syntax storage is outside that set. The saved benchmark
function reads only count. Keeping hundreds of obsolete vectors in the
current dictionary is a separate lifetime problem from retaining one
callback. The slot test also proves that deleting all previous vectors
would break live readers. Investigate reachability independently before
broadening collection. Neither path establishes bounded native lifetime.

## 6C.1 follow-up on the audit baseline

The [host guide](python.md#replace-procedure-bodies-in-a-running-library)
documents the implemented opt-in path. A host prepares a loaded library
before watching for edits. Preparation verifies the actual compilation
record against disk. The registry already retains those records. A
source-only launcher without a registry now keeps its record in private
module metadata as well. Ordinary cached compilation and the full
replacement policy are unchanged.

[Planning](../ocotillo/lang/revisions.py) uses the located Scheme reader
to compare exact source fragments outside procedure bodies. It follows
plain includes only within the recorded input set. It checks the loaded
function, home and binding before expanding the changed lambdas against
the original module. The restricted expander rejects procedural macros
before invocation. The ordinary persistent compiler selects and emits the
group. [Publication](../ocotillo/runtime/reload.py) refreshes importers,
the source record, library key and prepared baseline within the existing
transaction. Scheme-level source rewriting alone could neither verify
the private environment nor control expansion and publication this way.

This is a narrower guarantee than general declaration reconciliation.
The copied Cairn session now passes the single-body edit with both handle
bindings intact, the original slide accessible and the same document
history. The frame watcher and a subscriber reading the existing computed
index through `at-frame` still respond. The test then exercises the
original full replacement path and still observes its state losses.
Neither the renderer nor a real decoder was started.

### Storage investigation, independent of selective publication

On CPython 3.15.3 the updated benchmark measured these per-batch medians
in milliseconds, with tracing enabled. Each batch contains 100 edits.

| Mode | First | Second | Third | Slot vectors after 300 | Stand-in handles in those slots |
| --- | ---: | ---: | ---: | ---: | ---: |
| Selective | 2.24 | 2.74 | 2.77 | 2 | 1 |
| In-place full | 10.68 | 11.31 | 11.37 | 602 | 301 |
| Session replay | 24.17 | 25.64 | 26.47 | 2 | 1 |

Ten additional failures left each count unchanged. The selective case
rejects after installation but before commit. The other modes fail in an
initializer. The one surviving selective record class is the current
class. The saved old procedure disappears after release. A separate
1,000-edit probe alternating acceptance and rollback retained two slots
and 279 module globals at every 200-edit checkpoint. Traced live memory
rose from 140 to 167 KiB across those checkpoints. These are observations
about this fixture, without a bound on total process or native memory.

Full replacement still retains generated syntax globals. The existing
slot closure test demonstrates a live code reference. The separate
`test_full_reload_retained_transformer` saves the actual imported
identifier transformer under a second name, replaces the provider and
only then compiles new reads and writes through the old syntax. They
still operate on the old storage independently of the new slot. Scanning
live procedure code alone would miss this use. A weak reference to the
vector alone also cannot distinguish owners while the module dictionary
holds it strongly. Any future collection scheme needs to account for
transformer environments, generated binding homes and still-executable
code, including suspended and cached code. Keep conservative retention
until those roots can be proved absent. No full-reload collector change
is part of 6C.1.

### Adversarial review of 6C.1

Two counterexamples changed the implementation.

* A direct procedure followed by a macro that defines another procedure
  under the same name could pass the original source and function-name
  checks. Editing the first body then displaced the macro's live function.
  The expander now records which procedure names came from direct definitions
  and excludes repeated definitions and assigned names. This evidence travels
  in compilation records and cache manifests. Preparation only admits names
  with positive evidence. The regression checks both fresh and cached loads.
* A stream of rejected edits with distinct quoted literals kept adding
  entries to the code tracker. The original alternating benchmark masked
  this because successful commits sweep the tracker. Rollback now discards
  tracking entries for absent candidate helpers and prunes dead references
  for surviving names. It leaves restored globals alone. With 1,000
  consecutive rejected edits, each using a new symbol and a shared one,
  the four 250-edit checkpoints each had two slot vectors, one tracked
  helper name and three weak references. The original procedure continued
  to return its original literal. This measurement concerns tracking
  metadata only. Interned symbols and other runtime caches have separate
  lifetimes.

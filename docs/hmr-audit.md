# How much hot reload belongs in Ocotillo?

Design review against Ocotillo `42bbbb6`. No runtime change proposed for immediate adoption.

**Start with a host adapter using the existing APIs.** A framework can already
register a stable callback once and look up a known Scheme entry point on
each event. It can validate a replacement before publication. We demonstrated
both in `RevisionTests.test_host_owned_dispatch`. This leaves ordinary Scheme
calls untouched. It does require the host to know what to look up.

The strongest candidate for a small core change is read-only information
about the loaded import graph. Bamboo currently reconstructs part of it.
Prove that a host needs more than `Session.dependencies()` before adding an
API. Keep both existing revision paths and their distinct semantics.

## Evidence and capability matrix

The [embedding guide](python.md#reload-libraries-with-retained-callbacks)
defines today's contract. The new [characterization tests](../tests/test_hmr.py)
use ordinary Scheme and drive edits from Python. Passing tests include
assertions about **undesirable current outcomes**. They do not certify HMR.
The desired outcomes below apply to an opt-in development environment.
Keep the existing APIs usable by callers relying on snapshots.

| Edit or observation | Current evidence | Development target and owner |
| --- | --- | --- |
| Replace a procedure | In place, a fresh call returns 2. A saved variable, list, vector, record, closure and Python handler all return 1. | Host dispatch for known callbacks. Arbitrary escaped values remain unresolved. |
| Edit a closure factory | The existing ticker goes from 1 to 2 with its old increment. Existing reload tests also show old bodies reading new globals. | Keep compatible captures where proven. Rebuild the owning component otherwise. |
| Edit only the increment | In place, count goes from 3 to 0, then 2. A changed initializer of 10 followed by a step of 3 gives 13. | Aim for 5 on the first edit. Host must distinguish editable defaults from live state. |
| Mutable objects | Mutated record, vector, SRFI 69 table and Python dict all lose identity after reinitialization. | Preserve owned instances only while their representation and owner remain compatible. |
| Transitive imports | Session replay follows only, rename, re-export and prefix together. Unrelated procedure identity survives. | Use existing invalidation. Identity alone does not measure compilation cost. |
| Macros and includes | Session tests cover transitive macro edits and cached libraries. In-place refresh cannot rewrite existing expansions. | Rebuild consumers in dependency order, conservatively including ordinary importers. |
| Entry file include | Session discovers the include and replays startup. Two handlers now return 1 and 2. | Host stages registrations, replaces one owner and disposes old subscriptions. |
| Remove or rename export | A required selective import rejects the rename. Existing tests cover removal of a value and syntax. | Rebuild clients as a unit. In-place import refresh iterates previous names, so re-import to see added exports. |
| Change arity | Replay succeeds but the next call fails. A host validator rejects the same incompatible edit for a known pure query. | Validate known contracts without invoking arbitrary effectful callbacks. |
| Change record shape or imports | A new record declaration may invalidate old predicates and accessors. Resolution changes are checked on replay. | Reconstruct dependents or migrate explicitly. Record layout migration remains untested. |
| Broken edit | Reader, syntax, macro expansion, missing library and failing initializer preserve the previous callable. A corrected edit succeeds. | Report diagnostic and retry. Add emitter fault injection before extending rollback guarantees. |
| Multiple libraries | Existing transaction test rolls back a second library's failure, including first library macros and keys. | Host pauses dispatch. External effects require host cleanup. |
| Sessions and workers | Existing tests isolate two sessions. Worker transfers accept a restricted data graph. | Coordinate each worker independently. No cross-worker publication guarantee. |
| Repeated edits | One deliberately retained old procedure survives each benchmark. | Track native subscriptions, resources and old environments separately in host trials. |

### Where the behavior comes from

- [Session](../ocotillo/embedding.py) walks loaded programs dependency first.
  [Compilation records](../ocotillo/libraries.py) retain source digests,
  import keys, locations and library availability checks, including cached
  manifests. Resolution changes and edited dependencies invalidate consumers.
  The watch list is a flattened set of paths. It cannot tell a host which
  library owns an include. A path list alone can also miss a newly preferred
  library. Replay rebuilds loaded programs with injected bindings, skips
  interactive eval history and reuses unaffected libraries. A candidate can
  touch shared state before validation.
- [In-place replacement](../ocotillo/runtime/reload.py) recompiles loaded
  project libraries into existing dictionaries. It consults live module
  environments and [import plans](../ocotillo/lang/module.py), respecting
  origins, assigned binding homes and later shadowing. Publication refreshes
  importers. A binding and a value copied out of it have different lifetimes.
  During initialization, reads may see a mixture of revisions. Transactions
  snapshot bindings and registry maps. Rollback cannot undo writes inside
  objects, file operations or scheduled work. A commit hook can fail after
  publication. Treat that as a host recovery problem.
- [Emission](../ocotillo/lang/emit.py) tracks captured variables and emits
  Python functions. Python references, trampoline wrappers, generated guards,
  expanded syntax and [resumable code](../ocotillo/runtime/cooperative.py)
  can outlive an edit. Matching free-variable counts cannot establish lexical
  identity. A suspension may already have selected a callee. Leave active
  frames alone. The code tracker weakly follows nested code and sweeps a
  subset of generated globals. See [helper and frame lifetime tests](../tests/test_reload.py)
  and [generation collection tests](../tests/test_session_reload.py).
- [Workers](../ocotillo/runtime/workers.py) reuse interpreters or processes.
  [Executors](../ocotillo/runtime/executors.py) also use native threads.
  Pause same-session users at an owner-thread safe point. Drain or replace
  isolated workers and discard late results by host generation. Never
  transfer live procedures between interpreters.

## What the hosts already own

Read-only source review of sibling checkouts. No sibling application was run.

| Checkout | Current mechanism and practical boundary |
| --- | --- |
| ocotillo-reactive `c8a3705` | `src/ocotillo_reactive/scheme/reactive/core.sld` supplies disposal scoping. Qt's `reactive/qt/live/program.sld` retains cells by owner and name, validates views via session replay, cleans rejected views and disposes the prior program on success. It guards engine changes. Keep reactive identity and Qt widget lifetimes here. |
| ocotillo-bamboo `7ac82d8` | `bamboo/development-sources.scm` reads declarations, transformed imports, conditional branches and includes. `bamboo/repl.sld` targets a registry and runs ordered batches inside one transaction. Bamboo knows when a frame is safe, which resources are mounted and which worker owns them. |
| ocotillo-roadrunner `302283d` | `development.py` instruments development source. `scheme/roadrunner/reload.sld` restores keyed wire-compatible values. `dev.js` polls generations, attempts replacement and falls back to page reload. Share diagnostic concepts and test scenarios. Browser generations need their own transfer protocol. |
| cairn `1070574` | `src/main.scm` includes startup files. `src/app/window.scm` lists reloadable libraries, marks session, decoder and widgets for restart, refreshes media and checkpoints before restart. `app/state.scm` preserves pointer capture. These are concrete responsibilities to move into Bamboo where repeatable. Saving unsaved work remains domain-specific. |

**Cairn acceptance trial.** In a disposable project, open a shot, make an
unsaved edit, start playback and drag a control. Edit presentation, behavior
and an included entry definition separately. Check the same window, decoder,
undo stack, playhead and pointer capture, one event per input and updated
output on the next safe frame. Break and repair a macro. Then change a
decoder contract and simulate a failed checkpoint. Keep the old window
available for saving. Repeat without the application's explicit watch list
once Bamboo can infer ownership. This is a proposed trial, not a measured result.

## Decisions for a development host

1. Watch recorded inputs, debounce and serialize changes per session. Keep a
   host-local generation counter. Retain the last good watch set plus failed
   lookup candidates where available. Recheck resolution on search-root
   changes. Avoid scanning the whole tree per frame.
2. Choose replay for reconstructible programs and macro or interface changes.
   Use an ordered in-place transaction for known libraries with safe
   initializers. Never nest the two paths. Stage resources under a candidate
   owner, validate, publish, then disconnect obsolete registrations. Reject
   stale asynchronous work. Distinguish rejected edits, published edits and
   post-publication cleanup failures.
3. For known named handlers, resolve through the session at dispatch or
   refresh a host-owned slot after commit. For anonymous callbacks, rebuild
   the registering owner. Do not guess a binding from Python object identity.
   A saved Scheme value can intentionally be a snapshot. Replacing Python
   function code risks incompatible captures and stale optimized code.
   Universal wrappers change identity and call costs. Neither is justified
   by the named-handler experiment.
4. Prefer retention for compatible state with unchanged initializers. Apply
   changed pure defaults to known pristine values. Preserve dirty values
   until the owner can reconcile them. Equal values do not prove pristine
   state. A definition can allocate a window, and an unchanged expression
   can depend on changed code. Without ownership or trustworthy provenance,
   avoid replaying effects blindly. Rebuild a safe scope or keep the last
   good revision. Ordinary Scheme currently has no general dirty tracking.
5. Escalate from replacement to component rebuild, subtree remount, then
   application rebuild inside the host. Replace a worker or process only
   when required, for example by non-unloadable native code or a singleton
   with no safe reset. A Scheme signature change alone does not require a
   process restart. Block destructive recovery if unsaved state cannot be
   transferred safely.

## Incremental plan and decision gate

**First milestone, zero core changes.** The named-handler test is the
smallest working prototype. Next, trial it at one existing framework
registration boundary, measuring dispatch overhead, duplicate subscriptions
and failed validation. Test anonymous callbacks via scoped re-registration.
No application annotations. Keep existing host recovery available.

**Graph experiment.** On the panel fixture in
[the session tests](../tests/test_session_reload.py), two loads exposed the
same six public watch paths. Private records associated `format.scm` with
`style` and showed that `view` imports both `style` and `engine`. After an
edit to the included macro, only `engine` of those three was in the reuse
set. A host that accepts replay already gets this behavior for free.
Bamboo's `reload-code!` also reads *pending* declarations before applying
a batch and retains inputs on failure. A loaded snapshot alone would
leave that work in place. Measure how much duplication it actually removes.

**Smallest conditional runtime milestone.** If Bamboo cannot select a safe
batch through public APIs, prototype an immutable session-scoped snapshot of
loaded program roots, resolved library names, direct import edges and source
paths from existing records. Compare it against Bamboo's traversal on cached
and fresh loads, shared includes, shadowing, cycles, missing files and
conditional imports. A loaded graph cannot predict imports added by an
uncompiled edit. Keep failed lookup handling and stale-plan rejection in
the host. Require no evaluation, mutable registry exposure, extra production
bookkeeping or duplicate compiler analysis. Drop this proposal if the
adapter can use the existing flat watch list and replay.

**Later, only with evidence.** Trial Qt and Bamboo separately before
extracting common tooling. Compare development-only compiler assistance
against host reconstruction for escaping closures and mixed startup files.
Require tests for lexical shadowing, changed captures, macros, record
changes, interactive definitions, rollback and suspended calls. Measure
production call cost and browser portability before adopting instrumentation.
Do not introduce a package, revision protocol or compiler change in this phase.

## Reproduction and baseline

From the repository root run

```sh
uv run python -m unittest discover -s tests -p 'test_*reload.py'
uv run python -m unittest discover -s tests -p test_hmr.py
uv run python -m benchmarks.revisions
make test
```

On Darwin arm64, Python 3.15.3, the two focused runs passed 26 existing
and six new Python tests, including 11 new SRFI 64 assertions.
The six tests also passed in isolated Python 3.12, 3.13 and 3.14 runs.
[The benchmark](../benchmarks/revisions.py) edits one tiny library 500
times per mode. Timings include the public reload call, including Scheme
eval for in-place edits, with allocation tracing enabled. They exclude
writing the file, callback checks and explicit collection between batches.

| Mode | Median first 100 | Median last 100 | Traced live memory after 100 → 500 | Old procedures alive after 500 |
| --- | ---: | ---: | ---: | ---: |
| 3.15.3 in place | 1.84 ms | 1.83 ms | 90 → 119 KiB | 1 |
| 3.15.3 session replay | 12.80 ms | 13.34 ms | 149 → 159 KiB | 1 |
| 3.14.7 in place | 1.84 ms | 1.91 ms | 85 → 123 KiB | 1 |
| 3.14.7 session replay | 13.32 ms | 14.67 ms | 169 → 180 KiB | 1 |

The 3.14 run overlapped the full suite. Every edit checked the original
callback and a host lookup. Only the
intentionally saved callback remained in the weak set after each batch.
Memory grew in both runs. This synthetic workload cannot establish
a leak bound, isolate compilation cost, measure native memory or predict
application latency. Repeat on supported Python versions and real hosts
before choosing a strategy on performance grounds.

The complete `make test` passed on Python 3.14.7 in a temporary environment
after rebuilding the local package with `uv sync --reinstall-package ocotillo-scheme`.
The first 3.15.3 run stopped at the REPL version assertion because the
installed metadata reported 0.17.2 while the checkout reported 0.17.3.
The original environment was left unchanged.

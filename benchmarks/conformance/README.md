# R7RS-small audit after shared CPS

See the [current coverage matrix](../../docs/r7rs-conformance.md) for later
changes to standard callbacks, Scheme evaluation and initialization.
The measurements below describe the revisions named in each section.

## Numeric and equality follow-up

The original observations in sections 3 and 4 below describe the merged
#184 baseline. The numeric changes in #186 address roadmap items 4 and 5.
Run [values.py](values.py) for the diagnostic matrix and
`python -m unittest tests.test_cps_parity tests.test_numeric_runtime tests.test_hashing`
for executable expectations. The diagnostics include unrelated operations
that remain outside the JavaScript subset.

| Probe | Result after the change |
|---|---|
| `(= #t 1)`, `(= "abc" "abc")`, `(+ "a" "b")`, `(* "a" 3)`, `(+ #t 1)`, `(< "a" "b")` | Catchable numeric domain errors on both targets |
| `(equal? #t 1)`, `(eqv? #f 0)` | Both false |
| `(= 1 1.0)`, `(eqv? 1 1.0)`, `(eqv? (+ 1 1.0) 2.0)` | True, false, true with or without an unrelated rational literal |
| `(= 1/10 0.1)`, `(= 9007199254740993 9007199254740992.0)` | Both false without rounding the exact side |
| `(truncate-remainder 3/2 2)`, `(floor-quotient #t 1)` | Rejected before conversion |
| `(floor/ -5.0 2)` | Two inexact values, −3.0 and 1.0 |
| `(max 2 +nan.0)`, `(min 2 +nan.0)` | Both return NaN |
| Two distinct Python objects with a value-based `__eq__` | Distinct under `equal?` and as SRFI 69 keys, including inside a vector |

R7RS §§6.1 and 6.2 distinguish valid equivalence results from numeric
procedure domains. Signaling a domain error consistently is Ocotillo's
policy for erroneous programs under §1.3.2. SRFI 128's default comparator
continues to use mathematical equality for numbers. A default set can
therefore coalesce 1 and 1.0 even when an `eqv?` table stores both.

## Results after the first three fixes

The investigation below records the original #184 baseline. Repeating the
same probes after the binding, case and tail changes gives these peaks in
live host frames. Each entry stayed constant at 8, 64, 512 and 4,096 steps.

| Path | Python default | Python with capture | Node |
|---|---:|---:|---:|
| `case` recipient | 13 | 13 | 13 |
| `call/cc` receiver ignores k | 14 | 13 | 13 |
| `apply` and values consumer | 13 | 13 | 13 |
| `eval` | 13 | 13 | unavailable |
| Rebound leaf | 13 | 13 | unmeasured |
| Keyword loop | 13 | 14 | unavailable |

The direct non-tail control still grew to 524 frames at 512 iterations.
All three mutable aliases returned 12 then 22. The selected case returned
42. The signed-zero table had two entries. A keyword capture returned
12, 17 and 19. The cooperative receiver test also bounds suspended machine
frames across a wait. See [tail transfers](../../tests/test_tail_transfers.py),
[cross-target checks](../../tests/test_cps_parity.py) and
[cooperative tests](../../tests/test_cooperative.py).

These results address the first three roadmap entries and the signed-zero
and keyword cases they depend on. They do not establish bounded space for
all programs. Re-entry through Scheme `eval` and `load` failed at that revision in the
boundary probes. Other numerical and host qualifications remain separate.

## Original investigation

**Baseline** [b3b3ea0](https://github.com/vidjuheffex/ocotillo/commit/b3b3ea08768176b5920bec864277d5ed8ac27868)
(the merge of [#184](https://github.com/vidjuheffex/ocotillo/pull/184)), compared with its parent
[dba518c](https://github.com/vidjuheffex/ocotillo/commit/dba518c0db5e953d981d6fc59d20c057eea374c9).
Linux x86-64, CPython 3.14.11, recursion limit 1,000, Node 24.24.0.
This is an investigation for [#56](https://github.com/vidjuheffex/ocotillo/issues/56)
and [#57](https://github.com/vidjuheffex/ocotillo/issues/57). The original probes measure behavior without changing the runtime. The parent had no JavaScript compiler in this tree.
Code paths below are relative to `ocotillo/`, with the enclosing directory
omitted for neighboring files.

**First fix the valid programs that fail.** A saved continuation can now run more
than once, but a direct receiver can still exhaust the stack. Selecting the
same procedure for CPS fixes that path and exposes missing `case` lowering.
Selected procedures can also call a stale value after a later assignment.
These are compiler issues. No Python callback is necessary to reproduce them.

## Reproduce

From the repository root, using a project Python with its dependencies installed,
run these diagnostic scripts. They print observations, including failures,
rather than making today's incorrect results permanent test expectations.

```sh
export PYTHONPATH=.
python benchmarks/conformance/tails.py
python benchmarks/conformance/tails.py --capture
python benchmarks/conformance/js_depth.py
python benchmarks/conformance/values.py
python benchmarks/conformance/boundaries.py
python benchmarks/conformance/qualifications.py
```

For the parent, put a clean checkout of dba518c first on PYTHONPATH instead
of the current root, use the same interpreter and the same script paths, and
run tails without the flag, values and boundaries. Use separate clean
OCOTILLO_BUILD_DIR directories for repeatable cache comparisons. The values
columns are Scheme text, default Python evaluation, generated Python in a fresh
namespace, escape-only Python, a deliberately selected Python procedure and Node. The last three
are omitted on the parent. Node is optional for values. A compilation exception
in the generated column can occur while building, before replay.
The selected wrapper uses an alias for call/cc and checks that selection happened.
The default path can itself select CPS. Errors are reported by class and text.
Treat a missing backend operation separately from a different returned value.

Specification references below use the [corrected R7RS](https://standards.scheme.org/corrected-r7rs/).
[§1.3.2](https://standards.scheme.org/corrected-r7rs/r7rs-Z-H-3.html) distinguishes
mandatory signaling from erroneous programs for which detection is encouraged.
An unspecified result supplies no portable oracle. Labeling every accepted
invalid operand a violation would obscure the following failures.

## 1. Tail contexts and live space

[§3.5](https://standards.scheme.org/corrected-r7rs/r7rs-Z-H-5.html) requires an
unbounded number of active tail calls, including returns through saved
continuations. A successful run under a large recursion limit proves little.
[tails.py](tails.py) counts the live Python frame chain at every entry with
a non-retaining observer and checks the visit count and returned value. The
sample call is a sibling preceding the tail expression. Removing it still
reproduced overflow at 2,000 steps for the four growing cases on the merged
embedded evaluator. Standalone launchers may raise the limit. Absolute frame
counts include the harness and compiler, so compare growth within columns.

| Path | Parent peak at 8 / 64 | Merged peak at 8 / 64 | Merged at 512 / 4,096 | Merged with capturing base case at 4,096 |
|---|---:|---:|---:|---:|
| Ordinary lambda and direct syntactic contexts below | 8 / 8 | 13 / 13 | 13 / 13 | 13 except case |
| apply, call-with-values consumer | 8 / 8 | 13 / 13 | 13 / 13 | 13 |
| call/cc receiver ignores k, either spelling | 31 / 199 | 36 / 204 | overflow / overflow | 13 |
| Receiver saves k, overwriting previous k | 31 / 199 | 13 / 13 | 13 / 13 | 13 |
| apply to call/cc | 24 / 136 | 13 / 13 | 13 / 13 | 13 |
| eval in interaction environment | 55 / 391 | 60 / 396 | overflow / overflow | overflow |
| Earlier leaf rebound with set! | 23 / 135 | 28 / 140 | overflow / overflow | 13 |
| SRFI 177 keyword call | 15 / 71 | 20 / 76 | 524 / overflow | unsupported Lambda |
| Non-tail addition control | 15 / 71 | 20 / 76 | 524 / overflow | 13 |

The direct context sweep includes final expressions of lambda and case-lambda,
both if arms and the two-operand form, cond and case clauses and else,
both implied recipient calls, final and/or operands, when/unless, ordinary
and named let, let*, letrec, letrec*, let-values, let*-values, let-syntax,
letrec-syntax, begin, internal definitions and do termination results.
The recipient expression itself, initializers, tests, loop steps, non-final
expressions and the producer of call-with-values have no such tail guarantee.
The probes exercise representative paths in each category, not all nesting
combinations. The capturing variant places a real save in the base case to
change selection without adding work on each recursive edge.

[js_depth.py](js_depth.py) inserts a stack sampler at emitted Scheme procedure
arity checks in a copy of generated JS, with uncapped Error stacks. It samples
the initial and power-of-two entries. Ordinary calls, apply, the receiver,
the values consumer and cond => stayed at 13 frames through 4,096. The non-tail
control grew 27 / 139 / 1,035 at 8 / 64 / 512. Case was rejected. The
uninstrumented 20,000-step receiver in [values.py](values.py) returns 42
in Node and forced Python CPS but overflows on default and generated Python.

**Limits of this evidence.** Frame growth falsifies proper tail recursion.
Flat samples cannot prove constant retained heap or rule out peaks between
entries. A non-tail CPS control can use heap continuations while keeping the
host stack flat. Add a live-space check after collection at geometric sizes,
with fixed input and no retained history, tracking reachable continuation
and wind nodes separately. Compare against a deliberate accumulating control.
Do not count a user's list of saved continuations as a compiler leak.

### Minimal witnesses and causes

Each example is a separate program. For the embedded limit, prepend
`(import (scheme base))` except where imports are shown.

```scheme
(let loop ((n 20000))
  (if (= n 0) 42 (call/cc (lambda (k) (loop (- n 1))))))
```

* **Receiver, mandatory.** In `ocotillo/lang/cps_selection.py:_escape_only`
  the unused k qualifies for direct execution. That proves a lifetime
  property, not that the receiver returns immediately.
  `runtime/control_runtime.py:call_cc` calls the receiver inside try/finally
  and retains its frame. Keep the direct optimization for provably local
  escapes, but send a tail-entering receiver through the shared
  `cps.Capture` / `Transfer` path or use a trampoline-owned escape scope.
  Retire the scope at the logical return, including exceptional exit.
  Simply returning a pending call from inside the finally would invalidate k
  too early. Test both escaping and returning through nested winds.

```scheme
(define (target x) x)
(define (loop n) (if (= n 0) 0 (target (- n 1))))
(set! target (lambda (x) (loop x)))
(loop 2000)
```

* **Mutable target, mandatory.** The new procedure is called, but the old
  leaf assumption loses the tail edge. `lang/expand.py:_application` clears
  tail for a known non-trampolined callable. `lang/cps_modules.py:_refine_calls`
  repeats this decision for batched definitions. Preserve syntactic tail
  position in IR and store the proof separately. Keep unconditional direct
  calls for immutable proven leaves. For mutable cells, read the actual
  operator once, guard its identity and use the normal tail transfer on a miss.
  Cover later submissions, same-unit mutation, assignment from a closure and
  side effects during operand evaluation. Do not mutate imported bindings
  in a supposedly portable test.

```scheme
(import (scheme base) (scheme eval) (scheme repl))
(define (loop n)
  (if (= n 0) 0 (eval (list 'loop (- n 1)) (interaction-environment))))
(loop 2000)
```

* **eval, mandatory when supplied.** This witness uses the supplied interaction
  environment. `runtime/eval_runtime.py:eval` calls `Compiler.evaluate`
  synchronously in `lang/module.py`. A nested evaluator stays on the stack.
  Compile the datum in its environment to an entry that accepts the existing
  continuation and returns a transfer. Preserve environment ownership, source
  information, multiple values and the live registry. A new top-level driver
  per iteration would reproduce the problem.

```scheme
(import (scheme base) (srfi 177))
(define loop (lambda/kw (n (flag))
  (if (= n 0) 0 (call/kw loop (- n 1) (flag #t)))))
(loop 2000)
```

* **Keyword calls, extension.** `lang/emit.py:_call_node` returns a Python
  call before testing tail position. `lang/cps.py:lower` accepts positional
  lambdas and calls only. An ordinary keyword loop grows the stack. A
  capturing keyword lambda in [boundaries.py](boundaries.py) previously
  returned 12 before rejecting re-entry and now fails during lowering.
  Extend transfer with optional keyword operands, retaining the positional
  representation on hot paths. Resolve defaults, arity, duplicate names and
  argument order exactly once. Only an actual opaque Python call needs a
  boundary. This is valuable interoperability work outside the R7RS-small gate.

The working paths provide templates. `runtime/control_runtime.py:_apply_raw`
and `_call_with_values_raw` pass on pending calls. Shared `cps.Receive` models
the consumer and result packet. Avoid treating every call as a full capture.

## 2. Control semantics that depend on selection

### A valid program fails before its case arm runs

```scheme
(import (scheme base))
(define saved #f)
(define (f x)
  (case x ((1) 42)
          (else (call/cc (lambda (k) (set! saved k) 0)))))
(f 1)
```

Parent and merged direct-only evaluation give 42. Merged default raises
`NotImplementedError: CPS lowering: CaseTest`. Changing the first clause
to `((1) => (lambda (v) 42))` reproduces it. This is a regression on valid
Scheme under [§4.2.1](https://standards.scheme.org/corrected-r7rs/r7rs-Z-H-6.html)
even though no continuation escapes at run time. `lang/expand.py` produces
`ir.CaseTest` and `emit.py:_case_test` implements the direct check.
`cps.lower` and the JS emitter lack it. Lower the single evaluated key
and literal alternatives to a shared equivalence test. Preserve the key
for the recipient, pass its result to the original continuation and retain
typed fast comparisons where justified. Test bool versus integer, exact
versus inexact, symbols, signed zeros, side effects in the key, receiver
creation exactly once and re-entry from either arm.

### A mutable alias can retain its original control operation

Submit each numbered group separately to the **same** evaluator. See
[boundaries.py](boundaries.py). Here cc is a user variable.

```scheme
;; 1
(import (scheme base))
(define saved #f)
(define cc call/cc)
;; 2
(define (go)
  (+ (call/cc (lambda (k) (set! saved k) 2))
     (cc (lambda (k) 10))))
;; 3
(go)
;; 4
(set! cc (lambda args 20))
;; 5
(go)
```

Parent returns 12 then 22. Merged returns 12 twice. The same stale result
occurs for aliases initially holding values and call-with-values. Defining
and replacing the alias together in one batch gave 22. This is an interactive
binding regression under §4.1.6 and §5.7, distinct from tail growth.
`python_cps.py:_resolver` recognizes values by identity outside the current
definitions. `cps.py:lower` can consequently replace a reference by a
control constant or Capture, erasing the load. A value known **now** does
not establish that its cell is immutable. Include binding provenance in
resolution, or keep a dynamic operator and use `python_cps._invoke` on a
guard miss. Test before and after resumption as well as ordinary return.
Retain the original values of operands already evaluated before capture.

### What the continuation architecture actually buys

* In the normal addition witness, a capture producing 2 under pending +10
  returns 12. Later calls with 7 and 9 return 17 and 19 on merged. The
  parent rejects the first re-entry. This is the intended extension of
  [§6.10](https://standards.scheme.org/corrected-r7rs/r7rs-Z-H-8.html).
* With the capture inside Scheme eval the initial result is 12 but both
  revisions reject the first re-entry. A temporary file loaded with Scheme
  load stores k and both reject its later invocation. The initial value
  of load itself has no portable test oracle. `runtime/load_runtime.py`,
  `lang/module.py:execute` and `evaluate_scheme_file` still use direct units.
  Under §§6.12–6.13, preserve incremental reading, already performed effects,
  error order and the remaining runtime suffix. Do not replay file reads,
  macro expansion or the entire loader on a jump. Load has no special
  §3.5 receiver requirement.
* `lang/cps_modules.py:_execute` and `cps_output.py:direct` preserve pending
  initialization within a batch. Library import is a separate boundary.
  `tests/test_cps_integration.py:test_library_initializer_limits_capture`
  explicitly expects a boundary error for an exported saved initializer.
  Review §5.6.2 initialization and §6.10 together. Separate publishing the
  library once from resuming Scheme computations. The registry and loader
  lock cannot simply be re-entered. Do not promise replay of Python import
  machinery or infer a general exemption for Scheme code.
* `cps_output.Output.factory` checks the nesting budget. Optional companion
  emission can catch NotImplementedError or RecursionError and leave only
  a direct procedure. This is an implementation limit. Split large
  continuations into named blocks, using a flat driver for pathological
  regions only. Add synthetic tests around the emission threshold, for
  freshly evaluated and reloaded artifacts. Keep a specific reason and
  source location when a necessary companion really cannot be supplied.
  The threshold is source-reviewed, not a measured universal program limit.
* `python_cps.py:_Saved`, `_foreign` and `python_cps_dynamic.py` separate the
  driver, foreign extent and current execution owner. Retain explicit errors
  for reinstating an arbitrary Python callback stack or jumping into another
  thread or task. A synchronous callback returning normally, a live escape,
  re-entry after a host call and a cooperative wait are different cases.
  Offer an explicit adapter or resumable entry for cooperative libraries.
  Errors should identify the operation, Scheme location, crossed boundary
  and supported alternative. Never duplicate a foreign side effect to
  simulate return. Existing host and cooperative tests exercise exceptions,
  cancellation and waits. Keep them alongside ordinary Scheme re-entry tests.

## 3. Numbers, equivalence and Python leakage

[§§6.1–6.2](https://standards.scheme.org/corrected-r7rs/r7rs-Z-H-8.html)
distinguish mathematical equality, object equivalence and recursive equality.
Of the 100 expressions in [values.py](values.py), the default Python outcomes
including error classes and messages printed by the script matched the parent.
Generated replay and escape-only evaluation matched merged default on these probes. Selected Python
differed on the case test and the 20,000-step receiver. This is finite
evidence about these expressions only.

### Wrong results on supported inputs

* **Signed zero.** `(eqv? 0.0 -0.0)` and `(equal? 0.0 -0.0)` both gave
  true. Numeric `=` correctly gives true. Support for signed zero is optional,
  but this implementation distinguishes the signs in arithmetic. Dividing
  1.0 by these zeros gives opposite infinities. §§6.1 and 6.2.4 therefore
  require the equivalence distinction. `(case -0.0 ((0.0) 1) (else 2))`
  returned 1. In an SRFI 125 eqv? table inserting both keys left **one** entry.
  Fix `runtime/base_runtime.py:eqv_q`, the float shortcut in
  `lang/emit.py:_case_test` and all specialized comparators together.
  Handle complex components and nested structures. Do not globally change
  numeric `=` or make equivalent numeric keys produce different hashes.
* **JavaScript numeric semantics depend on unrelated syntax.** In Node,
  `(= 1 1.0)` is false and `(+ 1 1.0)` throws a BigInt/Number TypeError.
  Prepending an inert rational as in `(begin 1/2 (= 1 1.0))` produces true,
  and `(begin 1/2 (+ 1 1.0))` produces 2. Python gives true and 2.0.
  `lang/javascript.py:operation` chooses strict equality or native arithmetic
  unless the module requested the numbers helper. Decimal literals alone
  do not force it. Use operand semantics to choose the fast path. Ensure
  the result of mixed addition is inexact, even if printed as 2. Include
  comparisons near 2^53 where conversion of both sides to double loses
  information. The broad JS helper also needs its own tests. Node rejected
  a three-argument primitive comparison and lacked eq?, eqv? and equal?
  in this expression backend. Those are unsupported features, not false results.

### Invalid input accepted by the host

| Expression | Both Python revisions | JS expression target |
|---|---|---|
| `(= #t 1)` | #t | #f |
| `(= "abc" "abc")` | #t | #f |
| `(+ "a" "b")` | "ab" | "ab" |
| `(* "a" 3)` | "aaa" | TypeError |
| `(+ #t 1)` | 2 | TypeError |
| `(equal? #t 1)` | #f | unsupported |
| `(eqv? #f 0)` | #f | unsupported |
| `(< "a" "b")` | #t | #t |

The last two equality predicates accept arbitrary Scheme objects and
return the correct answers on Python. The numeric calls have invalid
operands. Under §1.3.2, their acceptance is a poor default for Ocotillo,
not by itself proof of a missing mandatory signal. Prefer a catchable
procedure-specific error identifying the operand and expected domain.
Offer host dispatch deliberately through Python interop, including an
explicit operator call when concatenation or overloaded arithmetic is intended.

`lang/expand.py:_primitive` knows the procedure binding but does not prove
operand types. Direct `emit.py:_primitive` emits BinOp/Compare.
`python_cps.py:_compile` emits corresponding native expressions.
`runtime/arithmetic.py` also applies Python operators for first-class calls.
Both `(apply + (list #t 1))` and `(apply = (list #t 1))` reproduced the leak.
A supplied Python object implementing addition and equality returned 73
and true. A trivial int subclass was a number and exact but not an integer.
`(odd? #t)` and `(abs #t)` returned true and 1. Number? and integer? on
#t were false and exact, inexact, exact? and zero? rejected the boolean on
Python. The JS results included `(exact? #t)` and `(zero? #f)` returning true.
Unify the admission rules for host subclasses before optimizing them.

### Numeric cases that need care

* Exact and inexact 1 compare numerically equal but not eqv? or equal?.
  1/2 and 0.5 behave analogously. Mixed exact/inexact rectangular complex
  values 1+2i and 1.0+2.0i are numerically equal but not eqv? in Python.
  `(= (exact 0.1) 1/10)` was false, consistent with exact conversion of a
  binary floating value. `(= 9007199254740993 9007199254740992.0)` was false.
* `(= +nan.0 +nan.0)` was false, positive infinity equaled itself, and
  neither NaN nor infinity was accepted as an integer by the relevant
  domain logic. The NaN eqv? result is unspecified. Do not turn an observed
  NaN representation or object identity into a portable assertion.
* **NaN propagation.** `(max +nan.0 2)` returns NaN but `(max 2 +nan.0)`
  and `(min 2 +nan.0)` both return 2.0. Under §§6.2.4 and 6.2.6, replacing
  the NaN by a rational can change either extremum, so the exception to
  propagation does not apply. `base_runtime.py:max_` and `min_` delegate
  selection to Python, where unordered comparisons can leave the first
  value in place. Detect NaNs while scanning uncertain real inputs.
  Test every argument position and retain the exact-integer fast path.
* Python reports real? and integer? false on 3.0+0.0i, JS reports true.
  §6.2.6 gives a false example for an inexact zero imaginary component.
  Test this separately from exact zero imaginary components, which can
  normalize away. Preserve the distinction in the shared numeric model.
* Integer division in §6.2.6 takes integer arguments, including integral
  inexact reals. It need not implement a quotient for arbitrary rationals
  or non-real complex numbers. `(floor-quotient -5.0 2)` gave -3.0,
  `(truncate-remainder -5 2)` gave -1, 4/2 and 1+0i normalized correctly,
  3/2 and #t were rejected and a zero divisor raised ZeroDivisionError.
  `base_runtime.py:_check_integer` and the int-based quotient/remainder
  paths are a good starting point. Preserve the quotient/remainder identity,
  signs and result exactness, especially for values beyond the float mantissa.
  The compatibility text's “full numeric tower” qualification should not
  imply a duty to accept non-integers here.

## 4. Other observable semantics

| Surface | Evidence and classification | Implementation and next test |
|---|---|---|
| Truth, §§3.2, 4.1.5 and 6.3 | Zero, empty string, empty list and empty vector all selected the true branch. Or returned 0 rather than 3. Both backends passed. | `emit.py:_test` compares by identity with False for unknowns. JS tests against false. Keep native boolean tests only for proven booleans. Test a foreign object whose truth conversion raises before extending boolean inference. |
| Identity and locations, §§3.4 and 6.1 | Two fresh nonempty string copies, two make-string results and two fresh vectors did not collapse. Reusing a vector or string did. The interned symbol compared identical. | `base_runtime.py:eq_q` and `eqv_q` handle immediate values and random-access pair locations specially. Preserve location identity for fresh mutable results. Python interning is not an oracle for Scheme numbers, characters, empty objects or pooled constants. Audit host str versus mutable Text separately. |
| Trees, cycles and hashes | Equal? rejected lists containing 1 versus 1.0. A one-node list cycle equaled a two-node cycle of ones. Two self-referential vectors compared equal. An SRFI 69 lookup with the alternate cycle returned 42. | `base_runtime.py:_equal_trees/_equal_graphs` and `runtime/hashing.py:structural_hash` use graph fallback and a conservative cycle code. Preserve termination and equal-implies-same-hash, not graph isomorphism. Test unequal cycles and shared subtrees under collision. |
| Comparator choice | The SRFI 128 default comparator considered 1 and 1.0 equal and gave matching hashes. An SRFI 113 set of those and #t had size two. This differs intentionally from eqv?. | See `runtime/hash_tables.py:eqv_hash`, `hashing.py:number_hash/equal_hash`, `srfi/128.body*.scm`. A collision between distinct keys is legal. Check lookup, deletion and overwrite in 69/125, 113 sets and bags, 146 mappings and 128/162 comparators. The latter families were not exhaustively exercised. |
| Indexing, §§6.4, 6.7–6.9 | Negative list, string, vector and bytevector indices did not wrap on Python. A boolean vector index was rejected. JS rejected negative list, string and vector indices. | `runtime/pairs.py:list_ref/vector_ref/vector_set_bang`, string and bytevector accessors and `emit.py:_vector_access` need consistent bounds and exact-integer checks. The negative list case produced a misleading cdr error. Invalid indices are diagnostics, not successful legal accesses. |
| Literal mutation, §§3.4 and 4.1.2 | Both targets accepted mutation of quoted pair and vector literals. Python rejected mutation of a literal string, JS accepted it. Altering constants is already an error in the program. | If diagnosed, mark immutable provenance during literal construction, including shared/cyclic constants. Guard specialized stores as well as runtime mutators. Avoid freezing fresh vectors, copies or quasiquoted data indiscriminately. |
| Values and exceptions, §§6.10–6.11 | Zero values reached a variadic consumer as zero arguments, two values reached +, and let-values produced 3. Guard caught explicit error, bad car, exact zero division and negative vector access on tested paths. | Preserve result packets through `cps.Receive`, `control_runtime.Values`, returned continuations and cooperative waits. A wrong count in an arbitrary single-value context is not a portable exception oracle. Check each form's own contract. |
| Host exceptions and objects | Outside a guard, bad indexing and division surfaced as IndexError and ZeroDivisionError. Inside guard the fallback ran. Equal? can invoke same-class host equality for objects outside Scheme's native set. | `base_runtime.py:_equal_atoms` and `python_cps.py:_foreign` are policy boundaries. Normalize mandatory Scheme signals where specified, retaining cause and operation. Add explicit file-error? and read-error? tests. Do not blanket-catch interrupts, continuation transfers or genuine foreign exceptions. |

### Other standards and host qualifications

[qualifications.py](qualifications.py) and [boundaries.py](boundaries.py)
exercise the host cases. Where noted, findings are based on code and
specification review rather than an exhaustive suite.

* **Ports, §6.13.** On “ab”, peek-char, Python read(1), then Scheme read-char
  produced a, b, a. The byte analogue produced 97, b'b', 97.
  `runtime/ports.py:_read/_push_back` owns pending data. A raw host read is
  outside the Scheme contract. Document exclusive ownership or provide a
  buffer-aware Python adapter. Scheme-only peek/read must retain order.
* **Time, §6.14.** With the TAI clock mocked unavailable, POSIX 1000 yielded
  1037. This tests the fallback formula only. `runtime/system_interface.py` function
  `current_second` uses CLOCK_TAI when possible. The report explicitly allows
  a suitable UTC offset approximation. Check offset freshness and host clock
  configuration. [SRFI 19](https://srfi.schemers.org/srfi-19/srfi-19.html)
  calendar conversion is a separate concern. `srfi/19.scm:tm:leap-second-table`
  needs historical transition fixtures and a table maintenance policy.
* **[SRFI 64](https://srfi.schemers.org/srfi-64/srfi-64.html), result properties.**
  Locations are conditional on being known. `srfi/srfi64-runner.scm` records
  source-form but not source-file or source-line. Preserve available reader
  spans through macro and include expansion. Leave unavailable locations
  absent. This is a tooling gap, not an unconditional R7RS requirement.
* **[SRFI 125](https://srfi.schemers.org/srfi-125/srfi-125.html), constructors.**
  A capacity of 16 created an empty table. Code inspection of
  `runtime/srfi125_runtime.py:make_table` shows no reservation. Capacity
  interpretation is conditional on support. Weak keys raised ValueError.
  The listed weak, ephemeral and thread-safe options are recommendations
  with implementation-dependent option handling. Keep explicit rejection
  until retention or synchronization semantics can actually be delivered.
* **[SRFI 101](https://srfi.schemers.org/srfi-101/srfi-101.html), append.**
  [#45](https://github.com/vidjuheffex/ocotillo/issues/45) concerns more
  than exports. The published logarithmic bound in total elements cannot
  cover arbitrary argument counts, including many empty lists.
  `runtime/random_access_lists.py:rappend` iterates right-to-left and calls
  `rlist_segmented.concat` for each nonempty prefix. Document the argument
  scan and sum of join costs separately from the binary bound. Test fixed
  arity with increasing sizes and fixed total length with growing arity.
  This analysis does not establish a new asymptotic proof.
* **[SRFI 18](https://srfi.schemers.org/srfi-18/srfi-18.html), thread-terminate!.**
  An attempt to terminate another running thread blocked on a Python event
  raised NotImplementedError. The harness releases and joins it.
  `runtime/srfi18_runtime.py:thread_terminate_bang` handles self, new and
  already terminated cases separately. The SRFI requires termination before
  the other caller returns and specifies abandoned mutexes and join behavior.
  This is a real gap in SRFI 18, separate from R7RS-small. CPython cannot
  safely interrupt arbitrary native code. Cooperative cancellation at
  Scheme safe points is useful but does not by itself meet that promise.

## 5. Implementation plan and performance contract

Use the same **resolved** operator and binding facts before both emitters.
The common layer should describe domain, arity, result multiplicity,
mutability, possible control transfer and numeric promotion. Python and JS
remain responsible for representations, error formatting and cheap tests.
Do not decide by Scheme identifier spelling or by whether a helper happens
to have been included elsewhere.

For arithmetic, start with exact literals, guaranteed predicate branches
and the induction proofs already used by `lang/loop_analysis.py`. Track exact
integer separately from boolean. Propagate through immutable locals, join
conservatively and invalidate across assignment, escaping mutable locations
and unknown callbacks. Exact integer addition and multiplication can remain
native if both binding and operands are proven. Division can produce a
rational. Mixed operations require promotion, not blind coercion to float.
For uncertain values, evaluate once into temporaries, check exact native
types on the fast path and dispatch to a domain-checked helper otherwise.
Use those same checked helpers for first-class operators and apply. A fast
path must respect evaluation of every argument even when an earlier
comparison fails. The side-effecting chained comparison in values.py passed,
and `expand._primitive` already limits chaining to suitable operands.

| Proposed PR | Scope and acceptance criterion |
|---|---|
| 1. Mutable bindings | Fix stale control aliases across submissions and preserve tail metadata across leaf replacement. Cover direct, fresh generated, warm library and dynamic calls, including a continuation captured before replacement. Keep the no-mutation path fast. |
| 2. Shared case | Lower CaseTest in shared IR, implement equivalent key comparison for both targets, check all tail recipients, key side effects, source positions and a capture in a sibling arm. Do not disable CPS for the whole procedure. |
| 3. Receiver and eval | Make a tail-entering call/cc receiver independent of escape analysis. Then reuse the entry protocol for eval. Require bounded live frames and retained space, through both names, apply, multiple values and nested winds. Split eval out if registry work warrants it. |
| 4. Numerical equivalence | Repair signed-zero equivalence, case and collection behavior together. Fix JS mixed arithmetic with and without unused numeric literals. Test signed real/imaginary parts, exact rationals, NaNs, infinities and precision boundaries. |
| 5. Operand policy | Add shared domain facts and guarded arithmetic. Explicitly define host subtype conversion, preserve intentional Python calls, test native exceptions and include a migration note for programs using Scheme + for strings. |
| 6. Resumption across compilation boundaries | Make Scheme load and batch suffixes resumable, specify one-time library publication, split large generated blocks. Guard callbacks across reloads. Keep foreign and task errors precise. |
| 7. Extensions and diagnostics | Add keyword-aware tail transfers and keyword CPS, preserve positional ABI, then improve literal diagnostics, source spans and port adapters in separate targeted changes. Track SRFI-specific gaps separately. |

### Gates for every implementation PR

Keep [the established protocol](../shared_cps/README.md) and fixtures.
The semantic probes establish no speed claim. Compare the unmodified merged baseline
with each candidate on the same pinned CPU and Python, with identical GC
settings, balanced order, stock-versus-stock controls and reported variance.

* Execution ceilings remain **+2% standalone, +5% mixed, +10% escape-only**.
  Use 240 mirrored blocks per existing workload. Inspect wrapped and raw
  code objects and allocations. If a path misses, report it even when the
  code objects compare equal.
* Compilation uses the existing 96 paired blocks for all 28 combinations.
  The allowed standalone increase is the greater of 20% and 0.5 ms. Mixed
  gets another 1 ms. A valid warm callback import must recompile zero Scheme
  units. Keep the separate 1.75× generated world-module size ceiling.
* Add, without replacing the existing gates, monomorphic integer loops,
  alternating exact/inexact values, host subclass rejection, rebound leaf
  misses, receiver loops, eval handoff, case dispatch, deep lowering and
  cyclic collection lookup. Report per-call cost and cold versus warm
  import costs separately. Measure memory without frame instrumentation
  during timed runs. Include first invocation of a lazy companion.
* Test Python immediate, emitted and source-free prebuilt modules, cooperative
  entry, Node and browser execution where available. Add SRFI 64 legal-input
  regressions plus backend-specific depth and resource assertions. Keep
  unsupported extensions out of portable conformance totals. Rerun downstream
  clients for changes to operator dispatch or library initialization.

This audit does not cover every library operation, macro hygiene rule,
reader edge, Unicode case or numeric representation. Passing these tests is
a prerequisite for closing the identified gaps, not a claim of full R7RS.

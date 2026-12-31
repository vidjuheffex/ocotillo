# Ocotillo performance audit, 2026-12-31

The default continuation compiler keeps ordinary arithmetic workloads on
the direct emitter. The largest reproducible regression in this audit
appeared when arithmetic checks changed in `67adcba`. It affects both
execution modes. The candidate in `37ba74a` removes most of the
extra execution time on a floating-point loop. It leaves the public continuation API
unchanged.

## Which change mattered?

[Five rotating trials](results/trials.json) used fresh processes and
separate build directories on macOS arm64 with CPython 3.14.7. Each
execution figure is the median of five per-process medians of 15 checked
calls after two warmups. Times are milliseconds. Startup measures elapsed
time until a CLI program imports base and write, prints 3 and exits.
Cold means an empty Scheme cache. Warm runs reuse it in another process.
Execution uses process CPU time after compilation.

| Revision and mode | Cold | Warm | Mandelbrot | Callbacks | Closures | Python isqrt loop |
|---|---:|---:|---:|---:|---:|---:|
| 0.15.14 | 135.1 | 87.9 | 2.65 | 1.42 | 3.73 | 5.00 |
| CPS integration b3b3ea0 | 160.5 | 99.4 | 2.71 | 1.45 | 3.86 | 4.87 |
| b3b3ea0 escape | 114.2 | 88.0 | 2.85 | 1.54 | 4.00 | 5.07 |
| Arithmetic guards 67adcba | 228.7 | 103.9 | 41.00 | 0.50 | 1.38 | 9.28 |
| 67adcba escape | 139.5 | 90.6 | 40.45 | 0.51 | 1.36 | 9.21 |
| 0.16.7 | 155.7 | 93.2 | 39.58 | 0.50 | 1.35 | 9.09 |
| Main 6094b6b | 148.0 | 88.9 | 38.57 | 0.51 | 1.35 | 9.04 |
| Main escape | 126.3 | 92.1 | 40.18 | 0.53 | 1.34 | 9.17 |

The [broader 17-workload comparison](results/history.json) recorded
a 53% median increase in compile and setup time from 0.15.14. This includes
top-level evaluation and Python source generation. Newer releases also
speed up several workloads. The initial comparison used wall time and
short runs, so the table above checks the largest changes with CPU time
and intervening commits. The machine was unpinned and other tests and
benchmarks overlapped. Small differences, especially across processes,
are inconclusive.

## Guard experiment

The emitter checked each unknown local against Python's exact integer
type. A float in a pure arithmetic expression sent the entire tree through
the checked Scheme helpers on every iteration. The first experiment
allowed exact built-in floats at every such site. It [reduced Mandelbrot
time by 75%](results/float-guard.json) but generated more checks even in
straight-line code. The macro workload took 113 ms versus 91 ms.

The [loop-only version](results/loop-guard.json) generates identical Python
for that macro workload. It keeps the checks on integer-specific recursion,
indexes and accumulator optimizations. Booleans, numeric subclasses and
rational inputs still take the checked fallback. A Scheme library cannot
change these inline type tests. The optimization belongs in the Python emitter.

A [same-process comparison](results/paired.json) built both variants,
verified every answer and alternated execution order over 40 measured
pairs after four warmups. Median thread CPU time for Mandelbrot dropped
from **38.11 to 9.54 ms**, with a paired ratio of 0.255 in both orders.
Five of 17 programs changed generated Python. The other 12 are controls.
The separate wall-time comparison saw a 3.9% median increase across all
workloads, which did not reproduce in the paired run. No broad speedup is
claimed. The earlier unchecked implementation still ran this loop faster.

## Continuations and compilation

- [Main](results/continuations.txt) delivered a saved shallow return in
  0.89 µs and a return through dynamic state in 7.99 µs. At depth 100,
  compact pending operands reduced capture from 55.1 to 24.4 µs and
  resumption from 13.4 to 5.2 µs relative to the ordinary CPS representation.
  Escape-only execution cannot perform that re-entry.
- A cold capture branch inside recursive code ran at 1.005 times the
  direct baseline with the guarded region enabled. Forcing CPS cost 1.97
  times the direct baseline. Preserving direct regions matters.
- A [capturing library import](results/imports.txt) with base already warm
  took 1.75 ms with a forced miss and 0.45 ms on a cache hit. The compiler
  [profile](results/runtime.json) of 200 arithmetic definitions and one
  capturing procedure assigned about 26% of exclusive time to Python AST
  operations, 13% to the emitter, 11% to reading and 1.7% to CPS selection.
  The profiler adds overhead. These shares guide investigation only.
- [Short main compilation checks](results/compile.txt) exceeded one budget
  for callback setup. [Short candidate checks](results/loop-compile.txt)
  exceeded two for callback and mapfold emission. The callback fixture
  includes building a 10,000-element list. The [short execution runs](results/loop-cps.txt)
  also fluctuated around the 2% standalone ceiling.
- [Longer candidate controls](results/controls.txt) passed all 28 compile
  budgets over 96 pairs. Across 120 mirrored blocks per fixture with GC
  enabled, the largest selective overhead was 0.95% standalone and 1.73%
  mixed. The escaping call/cc case was within 0.5% in both groups. The
  harness verifies identical direct Python procedure and wrapper code.
  Stock-to-stock medians ranged from −2.41% to +0.30%, so this run cannot
  establish equivalence within 2% on this host.

## Scheduling and retained state

The [embedding probe](results/runtime.json) includes Python loop overhead.
On main a host call to a Scheme leaf took 34 ns and a Scheme round trip
through a Python callback took 254 ns. A fresh cooperative machine running
the leaf took 7.8 µs. Parking on an unresolved future took 230 µs on the
first call, then 13 µs warm, and resumption took 10 µs. These exclude
event-loop queue delay and worker execution. Escape-only measurements
were similar once warm.

Retaining ten procedures during 500 edits grew the helper count to 16.
After dropping the references, collecting and reloading three more times
it fell to seven. Two further 2,000-edit runs held no old procedures.
[Reusing a symbol](results/retention-fixed.json) kept seven helpers and
136 KB of live traced Python allocations. [Changing the symbol every edit](results/retention-unique.json)
kept nine helpers, added 2,000 interned symbols and reached 2.07 MB.
The symbol table strongly interns spellings. Traced memory includes
compiler and interpreter caches too. This is not a measurement of RSS
or evidence that every retained byte is a symbol.

## Browser

Four fresh Chromium pages per runtime loaded local Pyodide, unpacked a
source archive and started a session. Each page alternated which mode
ran first and measured nine runs after two warmups. Engine startup excludes
loading the JS script. Session creation excludes archive extraction.
This is a source install on localhost. Production prebuilt startup and
network transfer have different costs.

| Pyodide | Engine ms | First session ms | Main compile ms | Main run ms | Escape run ms | Candidate run ms |
|---|---:|---:|---:|---:|---:|---:|
| 0.27.7 | 934 | 407 | 2.80 | 95.25 | 95.20 | 23.25 |
| 314.0.8 | 1142 | 444 | 2.95 | 127.50 | 126.60 | 34.40 |

These are page medians for [main](results/browser.json) and the
[loop guard](results/loop-browser.json) on the same Mandelbrot input.
The browser gain applies to that loop only.

## Bamboo and Walk West

The audit used clean Git archives of Bamboo `c4aa628` and Walk West
`84c9966` in a temporary directory. It did not use the working trees'
uncommitted edits. Bamboo ran offscreen with its own dispatch harness.
Walk West ran its CPU mesh jobs without drawing. These are application
component measurements, not frame rates.

| Main build | Default | Escape only |
|---|---:|---:|
| Empty update, µs | 4.04 | 3.48 |
| Arithmetic update, µs | 3.77 | 3.68 |
| Update calling a helper, µs | 26.62 | 22.53 |
| Detailed ground (0, 0), ms | 524 | 495 |
| Detailed ground (0, 4), ms | 241 | 237 |
| Detailed ground (−21, −49), ms | 327 | 318 |
| Distant ground (0, 0), ms | 169 | 168 |

[Default dispatch](results/dispatch-default.txt) and [escape dispatch](results/dispatch-escape.txt)
report median owner-thread time over five batches of 10,000 updates.
The helper case costs about six times an empty update in both modes.
Trace scheduler classification and machine creation before changing the
direct-call proof. A wrong proof could prevent a callback from suspending.

[Default terrain](results/mesh-default.txt) and [escape terrain](results/mesh-escape.txt)
report medians over five repeat visits after one excluded pass. The first
visit to (0, 0) alone took several seconds. Visit order and cache reuse
matter. Separate runs with the [loop candidate](results/loop-mesh-default.txt)
appeared 24–29% slower on those tiles, during competing measurements.
The modes ran in fixed order. These samples cannot isolate a compiler effect.

A [paired follow-up](results/terrain.json) compiled the game in two
independent registries with separate caches, toggling only the extra float
guard. It alternated which variant went first, collected garbage outside
the timer and compared every returned ground position element for equality.
After excluding the first visit, ten paired passes over the four tiles
had a median candidate-to-original total time ratio of **1.003**. Individual
tile ratios ranged from 0.972 to 0.995 by paired median, with larger swings
when split by order. The apparent slowdown did not reproduce. There is
no clear terrain speedup either. Geometry equality here covers positions
only, not other mesh channels or rendering.


## What to do next

1. **Keep selective CPS as the default.** The compiler already chooses
   direct code on all seven steady-state fixtures. Use the REPL's
   `--show-cps` when investigating unexpected selection. Before retiring
   `--escape-only`, address cold source startup, preserve an internal
   benchmark control, and plan a migration for Python callers that expect
   expired continuations to raise. Removing the switch is a breaking change.
2. **Profile startup and interop separately.** Measure import discovery,
   cache validation and AST construction. The isqrt loop combines a foreign
   call and checked accumulation. A fast numeric result path would require
   evidence about the returned object, including handling rebinding.
3. **Investigate retention under generated names.** Avoid generating unique
   symbol spellings on every edit. Measure real editor sessions before
   changing the process-wide interning policy or its identity guarantees.
4. **Do not generalize the arithmetic optimization to every expression.**
   Keep a mixed-number workload and the terrain probe in future comparisons.
   Optimize more loop shapes only after the checked fallback and application
   results have been verified.

## Reproduction

Run from the repository root. Use CPython 3.14.7 to match these trials.
The source snapshots require local Git history for the tags and commits
named above. The scripts print their reports to standard output unless
otherwise noted. Run sequentially on an idle host for release decisions.

```sh
root=$(mktemp -d)
for ref in v0.15.14 v0.16.7 6094b6b; do
    mkdir "$root/$ref"
    git archive "$ref" ocotillo | tar -xf - -C "$root/$ref"
done
python3.14 benchmarks/audit/history.py
python3.14 -m benchmarks.audit.paired
python3.14 -m benchmarks.audit.controls
python3.14 benchmarks/compare_compiler.py --baseline "$root/6094b6b"
python3.14 -m benchmarks.shared_cps.compare
python3.14 -m benchmarks.shared_cps.compilation
node benchmarks/audit/browser.mjs 6094b6b
node benchmarks/audit/browser.mjs 37ba74a
```

For the original 17-workload comparison run `compare_compiler.py` in a
6094b6b checkout with `--baseline "$root/v0.15.14" --previous "$root/v0.16.7"`.
The script labels the 0.16.7 subset `previous_lsp_comparison`. The exploratory
[all-expression trial](results/float-guard.json) used the same type guard
as 37ba74a with `allow_float=True` in `Emitter._primitive`. The submitted
version restricts that guard to loops. For the original runtime probes
run the following with the audit directory available and the archived
main package first on the import path.

```sh
PYTHONPATH="$root/6094b6b" python3.14 benchmarks/audit/runtime.py
for mode in fixed unique; do
    PYTHONPATH="$root/6094b6b" python3.14 benchmarks/audit/retention.py "$mode"
done
python3.14 -m benchmarks.shared_cps.imports
```

The browser probe requires the web dependencies and Chromium installed.
Application checks require sibling Bamboo and Walk West Git repositories,
Bamboo's desktop Python environment, and platformdirs. Use an absolute
interpreter path. The shell harness writes output into `results/` with
the supplied prefix. Use a fresh temporary directory for each comparison.

```sh
app=$(mktemp -d)
python=$(cd ../ocotillo-bamboo && pwd)/.venv/bin/python
sh benchmarks/audit/apps.sh "$app" "$python" repeat-
HOME="$app/home" XDG_CACHE_HOME="$app/home/cache" \
    PYTHONPATH="$PWD:$app/bamboo/src:$app/deps" \
    "$python" -m benchmarks.audit.terrain "$app"
```

The local run supplied platformdirs 4.14.9 in `$app/deps`. The two
single-mode terrain runs reused the same temporary game directory.
The paired script creates separate cache directories and requires both
to be absent when it starts.

## 0.16.9 profiling baseline

Use Python 3.14 and the same machine for both trees. This probe alternates
the order of the trees over ten rounds. Each round uses a fresh Scheme
library cache, then reuses it from a new process. Startup is wall time.
The mixed module (200 definitions and a capture) and the seven checked
execution workloads use process CPU time in milliseconds.

```sh
base=$(mktemp -d)
git archive v0.16.9 ocotillo | tar -xf - -C "$base"
python3.14 benchmarks/audit/startup.py "$base" .
```

The initial 0.16.9 mixed module profile from `runtime.py` attributed 26.2%
of exclusive CPU time to Python AST helpers and 1.7% to selection.
`--profile-compile` on a cold base and write import showed 6,779
`iter_child_nodes` calls and 3,497 location visits. Both dropped out of
the top five on a cache hit. After 2,000 reloads, fixed symbol names left
139,064 traced bytes and seven generated helpers. Unique spellings added
2,000 symbols, leaving 2,072,217 traced bytes and nine helpers. These
synthetic edits do not establish an application leak.

A separate ten-round comparison on CPython 3.14 with the generated-location
optimization changed mixed compilation from 34.81 to 28.09 ms (−19%).
Cold CLI medians were 133.05 and 131.94 ms. Warm medians were 92.98 and
88.06 ms, but the warm result reversed in another run under load.
Treat the improvement as specific to compilation. All seven execution
medians were within 1.2% of the baseline.

## Bamboo Atlas on the desktop

The 360-material workbench used the in-progress Bamboo sources based on
`4269925`, including its layout and preview changes, Reactive 0.9.0 and
TinyDisplay on macOS arm64 with CPython 3.14.7. A single temporary copy of
the Bamboo tree kept the application fixed. Use the same native environment
for both Ocotillo trees and separate build directories. From that copy run
the following for each tree, setting `PYTHONPATH` to put its checkout first.

```sh
python -m ocotillo --build-dir "$cache" demos/workbench.scm --check --benchmark --trace
python -m ocotillo --source-libraries demos/workbench.scm --check --benchmark --profile-frames --trace
```

The table gives medians of four unprofiled process runs per version, in ms.
The order was control, candidate, control, candidate, candidate, control,
control, candidate. Each process passed the workbench checks and all 18
paint traces had identical frame numbers and rendering counters. Scroll
had four paints and 56 slides. All 12 hovers painted. Drag and resize
each painted once in 30 frames.

| Interaction | 0.16.9 mean | Candidate mean | 0.16.9 p95 | Candidate p95 |
| --- | ---: | ---: | ---: | ---: |
| Scroll | 6.77 | 5.83 | 57.99 | 49.14 |
| Hover | 55.88 | 50.10 | 82.05 | 79.52 |
| Drag | 2.79 | 2.50 | 2.09 | 1.86 |
| Resize | 2.41 | 2.14 | 1.92 | 1.63 |

Compared with Bamboo's supplied 0.16.9 profile, the instrumented candidate
reduced calls to `eq_q` from 51,124 to 9,638 on scroll frame 18 and from
49,994 to 13,685 on hover frame 4. Symbol keys allow `assq` to compare by
identity. Guarded record operations reduced scheduler dispatches from
19,436 to 13,963 and 13,373 to 8,812 respectively. Accessor counts stayed
at 24,741 and 27,366. Exact record instances now avoid a separate check
call. Subclasses and other values still go through the existing validator.

These short samples measure the combined changes. Hover p95 is the single
slowest frame per run. Both hover and scroll refills still exceed a 16.7 ms
frame budget. Use unprofiled runs for timing comparisons.

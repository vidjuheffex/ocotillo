# Internals

## Language stack

Source goes through four steps, one top-level form at a time, since a form
can define the macros and import the libraries that the next one uses:

```text
source text -> read -> data -> expand -> core forms -> emit -> Python
```

- `ocotillo/lang/read.py` is the reader. It serves source files, the REPL,
  `include`, `load`, and the `read` procedure, and records where each list
  began for error messages.
- `ocotillo/lang/syntax.py` has identifiers and the compile-time
  environments that give them meaning. `lang/expand.py` is the macro expander:
  it resolves every identifier to a local variable, a module variable, a
  macro, or a core form, and produces the small core language of
  `lang/ir.py`. Macros are hygienic by renaming: an identifier that a
  template introduces keeps the meaning it has where the macro was defined.
  The core forms (`define`, `lambda`, `if`, `set!`, the `let` family, `do`,
  `case`, `quote`, `quasiquote`, `define-syntax`, and the others) are
  bindings like any other, so a library can rename or shadow them.
  `lang/derived.py` has the transformers of the derived forms that compute
  their expansion (`guard`, `parameterize`, `define-record-type`,
  `define-values`, `let-values`, `cond-expand`, `case-lambda`).
- `ocotillo/lang/emit.py` compiles core forms to a Python syntax tree,
  which is compiled directly. The same tree, written out as Python source, is
  what the library cache stores. A procedure is a `def` whose body is
  statements, so the Python reads like what a person would write:

  ```scheme
  (define (sum-to n)
    (let loop ((i 0) (acc 0))
      (if (= i n) acc (loop (+ i 1) (+ acc i)))))
  ```

  ```python
  def sum__to(n):
      i = 0
      acc = 0
      while True:
          if i == n:
              return acc
          i, acc = (i + 1, acc + i)
  ```

  Code compiled from a Scheme file keeps the file's name and line numbers.
  A traceback through a program, a loaded file, or a library compiled in
  this run shows the Scheme line of each call, and Python's debuggers and
  profilers see the same. A library loaded from the cache is located in its
  generated Python.
- `ocotillo/lang/module.py` drives the steps for a module, and has
  `import`, library exports, `load`, and compiling a file.
- `ocotillo/libraries.py` finds the source of a library that's imported and
  is the loader of its Python module. It compiles the library the first
  time and keeps the Python, with a record of the compiler, the files, and
  the libraries that it came from. A later import runs the kept Python
  while all of those are the same.

A Scheme module is a Python module. Its variables are the module's globals
under the [names Python can have](python.md#names-in-python), its macros are in its
`_macro_` namespace, and a library lists what it exports in
`__scheme_exports__` and `__scheme_macros__`. A module starts with two
bindings, `import` and `define-library`. Everything else is imported. Python
names are used through imports, or as `module..name` where the module has
the [dot syntax](python.md#the-dot-syntax), as in `(operator..contains d key)`.

`ocotillo/runtime/control_runtime.py` is the runtime that compiled
procedures use: the tail-call trampoline, escape continuations,
`dynamic-wind`, the exception-handler stack, multiple values, and parameter
objects.

`ocotillo/runtime/base_runtime.py` implements the `(scheme base)` numeric
tower, `eqv?`/`equal?`, and the R7RS list procedures. `runtime/pairs.py` has
the `Pair` type, the fundamental list procedures, and the vectors, which are
Python lists. `runtime/ports.py` has the port procedures,
`runtime/bytevectors.py` the bytevector procedures, `runtime/records.py` the
record types, and `runtime/features.py` the `features`/`cond-expand` feature
list. `runtime/symbols.py` defines the `Symbol` type and `runtime/printer.py`
the `write`/`display` notation.

`ocotillo/scheme/scheme_base.sld` is the `(scheme base)` library. It
exports the core syntax, defines the derived syntax (`and`, `or`, `cond`,
`when`, `unless` with `syntax-rules`), and binds the base procedures to the
runtime.

`ocotillo/extensions/ocotillo_python.sld` is the explicit `(ocotillo python)`
interop library. It owns conversion helpers for Python-native dictionaries,
tuples, Python lists, and runtime attribute access, and exports the
[dot syntax](python.md#the-dot-syntax). It is not a Python prelude and it does not
re-export SRFI libraries.

## Continuations in generated Python

After expansion, `lang/cps_modules.py` indexes calls and global references.
The shared pass in `lang/cps.py` selects procedure groups and initializers
that need explicit return points. A pending definition shadows an imported
value even before the initializer runs. This matters for tail calls when a
program redefines a primitive.

`lang/cps_output.py` emits Python factories for selected entries and
companions for supported direct procedures that call or forward callbacks.
On import, `lang/python_cps.py` binds each factory to the receiving module,
its libraries and its literal pool. An initializer can revisit the remaining
statements through their original module globals. The cache manifest records
the compilation mode. It stores neither continuations nor session globals.
Bundled libraries keep direct initialization order for macros and supply
callback entries when needed.

## What the compiler emits

The recursive `fib` procedure in the [benchmarks](benchmarks.md#results)
checks its argument type and procedure binding once at entry. The private
integer path then recurses with native Python arithmetic. Calling a saved
alias after rebinding `fib` takes the checked path and sees the new binding.
The following examples show how `ocotillo/lang/emit.py` translates common
Scheme forms into Python.

- A procedure is a `def`, named for the variable it's defined as. Its
  body is statements: `if` is an `if` statement that returns from each
  branch, `let` and internal `define` assign local variables, and `set!`
  is an assignment, with `nonlocal` where a closure assigns a variable of
  the procedure around it. Where Python needs an expression, as in an
  argument, `if` is a conditional expression and `let` binds with `:=`. A
  `lambda` there is a `def` just before the statement, named `lambda_`.
  A documentation string is the `def`'s docstring.
- For resolved arithmetic and comparison bindings, the emitter uses
  native operators on proven integer or float operands. It checks every
  back edge before trusting a loop accumulator and can validate a stable
  bound once before the first comparison. A small tree of locals and
  literals can share an integer guard. Calls, boxed reads and effects stay
  in the checked path. In particular, every operand of a chained comparison
  runs even when its first two values already decide the answer.
- First-class numeric procedures, failed guards and persistent Python
  entries share `runtime/arithmetic.py`. This includes saved binary returns
  and compacted folds. The type check precedes host dispatch so a Python
  subclass cannot supply an implicit arithmetic operation. An explicit
  call like `(operator..add a b)` with dot syntax enabled retains Python
  semantics. For Scheme strings use `string-append`.
- Inside procedures, direct calls to the pair primitives from `(scheme base)`
  check the current procedure against the runtime binding. A matching
  `cons` constructs a `Pair` directly. `pair?` uses Python's `isinstance`,
  and `null?` skips equality for ordinary pairs while preserving Python
  equality with `()` for other values. `car`, `cdr`, `caar`, `cadr`, `cdar`
  and `cddr` read fields only after checking each receiver's exact type.
  Other receivers go through the checked selector. Renamed imports work
  the same way, and a replacement procedure receives the original operands.
  Top-level expressions and source debugging keep ordinary calls.
- When a statement tests an unassigned local with `pair?` or `null?` and
  at least two selectors use it, the compiler can share the exact `Pair`
  check. A tree walk computes it in the true branch of `pair?`, since
  `isinstance` also accepts subclasses. A list walk saves the check used by
  `null?`, since a nonempty value can still be an atom. The check runs
  again on each loop iteration. Each selector still checks its own binding,
  reads the current fields and checks any inner receiver. This assumes
  Python code leaves the cell's class unchanged during the branch.
- Direct calls to ordinary vector and SRFI 160 read, length and effect-only
  write procedures can use guarded Python indexing, `len` and assignment.
  The compiler recognizes the actual procedure binding, not its spelling.
  It only repeats unassigned lexical references and scalar literals, guards
  the current procedure, exact receiver type, nonnegative exact index and
  (for packed writes) element type and range, and otherwise calls the original
  checked procedure. For complex vectors only length is specialized; reads
  and writes use the checked interleaved storage implementation. No loop
  bounds or receiver types are assumed from the spelling of a variable.
  In simple loops the compiler can prove that an unassigned counter starts
  at a nonnegative exact integer and is unchanged or increased by an exact
  nonnegative literal on every back edge. Such counters need no repeated
  exact-integer or lower-bound check. Receiver, procedure, element and
  upper-bound checks remain at the point of access.
  Unlike the old literal-index shortcut, ordinary vector access checks its
  receiver type even with a literal index.
- A `syntax-rules` template that names one of those procedures compiles
  the same way wherever the macro is used, including a module that binds
  the name to something else, so a macro such as
  `(define-syntax slot (syntax-rules () ((_ v) (vector-ref v 3))))` costs
  what `(vector-ref v 3)` does. Each expansion asks what the name means in
  the macro's own module at that moment, as a call written there would.
- A quoted symbol is interned once per module. It's a module global,
  such as `_Z_symbol_done` for `'done`, assigned before the first
  top-level form that uses it. The runtime procedures that compiled code
  calls, characters and non-integer numbers are globals of the same kind.
- `case` compares its key with each label in place: a symbol or boolean
  with `is`, a number with `==` when the key has the label's Python class,
  and anything else with `eqv?`.
- A procedure whose body makes no tail calls is the bare `def`. One that
  makes them has a decorator, which runs the calls it returns.
- A fixed-arity procedure can turn direct calls to itself in tail position
  into a Python `while` loop. The compiler checks the resolved binding and
  arity. Each iteration saves the operator before evaluating the arguments,
  updates the parameters together, and loops if the saved procedure is the
  one that was called on entry. A replacement installed by `set!` or a new
  definition receives the arguments through the trampoline. Captured locals
  need fresh bindings on each call, so those procedures keep the trampoline.
  Source debugging also keeps the original calls.
- Tail recursion modulo `cons` uses the same loop for a final expression
  like `(cons x (build (+ x 1) end))` in `build`. This also works for a
  named `let`. The emitter saves the constructor, evaluates the head, then
  saves the recursive procedure and evaluates its arguments. If both
  procedures still match, the loop links a fresh pair onto a private
  chain. Otherwise it calls the saved procedures with those values.
  The base case supplies the final cdr, so a dotted or shared tail keeps
  its identity. With a nonempty chain, a pending tail call must finish
  before its result can become that cdr. The loop uses constant auxiliary
  space beyond the result.
- For single-list `map`, `for-each` and SRFI 1 `fold`, the compiler can
  put a literal lambda's expression inside the traversal loop. The loop
  binds each element once and shares the callback's outer bindings. A
  replacement iterator receives the original callback and arguments.
  `map` links fresh pairs in order, and `fold` passes the element before
  the accumulator. Nested procedure calls or bindings, escaping parameters,
  rest arguments and source debugging keep the ordinary callback.
  When the next `for-each` alone consumes a local `map` result, the
  emitter can keep a private flat buffer instead of allocating pairs.
  Mapping still finishes before the consumer binding is read. A replacement
  consumer receives fresh Scheme pairs, and a replacement mapper passes its
  result through unchanged. For a private integer accumulator the mapper's
  existing operand checks can prove the entire buffer contains integers.
  A single failed check keeps checked arithmetic throughout the consumer.
  Single-list SRFI 1 `fold` with `+` adds exact Python integers directly
  until it encounters another type.
- A local binding can combine two to four unary arithmetic lambdas into
  one callback. The emitter recognizes a factory that composes its
  parameters, checks its identity at the binding, and preserves the order
  of the calls. Each stage must use only its argument, integer literals,
  and `+`, `-` or `*`. One exact integer check then covers the entire
  chain. Other inputs use checked arithmetic at each stage. Replacing the
  factory passes it the original lambdas. Captured variables, effects,
  debug builds and cooperative execution keep ordinary calls.
- A factory that returns a closure updating and returning a single numeric
  cell can sometimes avoid allocating the closure. The emitter requires a
  known numeric step, a fixed integer seed and a sequence of local uses
  where the closure cannot escape. Each factory call checks the current
  binding against the original procedure before replacing the cell with a
  fresh local. Rebinding takes the ordinary call path. Escaping closures
  keep their independent locations.
- A closure whose body calls an unassigned parameter of an enclosing
  procedure, as in `(lambda (x) (f (g x)))`, can select how to call `f`
  when the closure is created. It invokes a plain callback directly and
  returns a pending call for a trampolined target. A parameter that can
  change through `set!` is still read on each call.
- An imported leaf with no mutable library binding can be called directly.
  Expansion retains tail position on mutable globals. For a simple
  forwarder such as `(define (read obj) (get obj))`, the compiler can save
  the original leaf at definition time. The generated procedure reads the
  current operator once. On an identity match it calls the leaf directly.
  On a miss it transfers to the replacement, starting a driver only for
  external calls. Both entries share the same Python code. Replaying the
  generated module establishes the guard against its own bindings.
- The same distinction applies when lowering a call to a control primitive.
  Imports can name a fixed operation. A user variable initialized to
  `call/cc` still denotes a location. The shared pass saves the actual
  operator before evaluating operands. A later `set!` changes future
  lookups without changing the operator of a suspended application.
- A direct `call/cc` keeps its escape valid while following pending calls.
  Adjacent tail receivers share the return point. A non-tail application
  establishes a new one. The cooperative driver uses the same rule when
  an escape delimiter is the immediate parent. Selected code uses the
  shared explicit continuation. Scheme `eval` can hand its last expanded
  expression back to the caller's driver, including after a spliced
  `begin`. In persistent mode each dynamic form gets a memoized successor.
  A jump back into `load` reuses the compiled suffix and its original
  environment. Definitions and imports take effect before expansion proceeds.
  Long generated continuations are split into driver steps before reaching
  Python's indentation limit. The compiler passes live lexical locations
  to those steps so mutable bindings remain shared across visits.
- A keyword application carries options separately from ordinary positional
  arguments. Selected Python code uses a keyword transfer and normalizes
  optional arguments at the receiving procedure. Direct keyword calls bind
  options on the pending target. Positional calls retain their usual layout.
- A named `let` that only calls its tag from its own tail positions is
  a `while` loop, as `do` is: an iteration assigns the loop variables and
  makes no call. When a closure captures a variable bound in the loop,
  each iteration is a call instead, so that every closure gets the
  variables of its own iteration. A tag used any other way (as a value,
  in a nested `lambda`, or in a call that isn't a tail call) makes a
  procedure.
- For a simple vector loop with one unit-step back edge, a nonnegative
  counter and an invariant lexical or literal termination bound, the
  emitter can generate a Python `for` over `range`. The fast branch
  requires an exact integer bound at least as large as the initial counter;
  otherwise the original comparison controls a `while` loop. Both paths
  retain the per-access checks and simultaneous non-counter updates, and
  the final counter retains its Scheme value. Captured/assigned counters,
  changing bounds and loops with multiple back edges retain the ordinary
  loop strategy. Nested versions are capped to avoid exponential code growth.
  Source-level debugging retains the ordinary loop and per-access index
  checks, so editing a local in the debugger does not invalidate a proof.
- `max`, `list`, `map` and the other library names that are also Python
  builtins are plain references once the module has imported them. A use
  before the import is still checked when it runs, so an unbound one
  raises instead of reaching Python's builtin.

## Language server

The language server shares the compiler's reader, expander, import planner,
and binding identities rather than implementing another Scheme scope engine.
The annotated reader records each written identifier's source span without
changing its binding identity; hygienic macro expansion retains that
provenance. Ordinary execution uses the standard reader and emitter.

`ocotillo.lang.analysis` stages declarations into inert module environments.
It does not evaluate application expressions, load workspace Python modules,
or invoke arbitrary procedural transformers. Python source metadata comes
from ASTs and selected interpreter-owned builtins. Included source buffers
use their enclosing library's compiler context where it can be resolved.
The LSP worker builds bounded snapshots and cursor queries from these
identities, with source caches and dependency stamps. The server translates
them to UTF-16 protocol positions and serves stdio JSON-RPC.
See [Language server](lsp.md) for supported editor features and limits.

## Repository layout

```text
ocotillo/
  lang/              the reader, macro expander, compiler, and source analysis
  lsp/               language-server protocol and analysis worker
  scheme/            bundled `(scheme ...)` source libraries
  srfi/              bundled `(srfi ...)` source libraries
  extensions/        bundled `(ocotillo ...)` source libraries
  runtime/           Python runtime used by compiled code and the libraries
  names.py           how Scheme names are spelled in Python
  libraries.py       finding, compiling, and caching libraries
  cli.py             the `ocotillo` command
  console.py         the REPL's console
  test.py            package test runner
tests/               Scheme/SRFI/compiler test suites
  lsp/               compiler-analysis and language-server regressions
benchmarks/          the benchmark runner and its workloads
```

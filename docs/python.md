# Scheme and Python

A Scheme library is a Python module, so each language imports the other.
This page covers importing Python from Scheme, the dot syntax, how Scheme
names are spelled in Python, and running Scheme from a Python program.
The [JavaScript FFI](javascript-experiment.md#javascript-interoperability)
shares its object operation names and dot syntax, with target-specific
conversion rules.

## Importing Python modules

`import` takes a Python module name where it takes a library name, with the
same import sets:

```scheme
(import (only os.path basename)
        (prefix json json-))

(basename "levels/forest.scm")       ; => "forest.scm"
(json-dumps (make-dict "level" 4))   ; => "{\"level\": 4}"
```

With a Python module, `only` looks up each requested attribute by name. For
example, `(import (only builtins __import__))` binds `__import__` in the
caller. Importing a whole Python module uses its public names.

Bare names shared by a bundled Scheme procedure and a Python builtin require
a binding. For example, `filter` raises an unbound-identifier error until it
is imported or defined. Use `builtins..filter` to access Python's iterator,
in a module that has the dot syntax.

## Running a standalone asyncio program

Use `(run-asyncio main)` in a desktop script to start a fresh asyncio
loop and run a zero-argument Scheme procedure on it. Pass the procedure
itself so the loop is running when the first `async` expression executes.

```scheme
(import (scheme base) (scheme write) (ocotillo python) (srfi 290))

(define (load-data)
  (async (+ 20 22)))

(define (main)
  (display (await (load-data)))
  (newline))

(run-asyncio main)  ; prints 42
```

`main` can suspend directly at `await`. When it finishes, the runner
shuts down the loop and returns the values of `main` or raises its
exception. Await any tasks you need before returning. A future returned
as a value is not automatically awaited, and shutdown cancels unfinished
asyncio tasks. Use `spawn` for blocking work that belongs on a worker.

Call `run-asyncio` only at the standalone entry point. It rejects a
running asyncio loop, a bound host scheduler and the browser. In those
environments, use the [host's scheduling](fetch-futures.md#desktop-event-loops)
directly. Importing `(ocotillo python)` leaves scheduling unchanged.

## Python `None`

`(ocotillo python)` exports Python's `None` singleton and the predicate
`none?`. You can pass `None` directly to Python and test for it on return.
Only `#f` is false in Scheme, so `(or None "default")` returns `None`.
Use `none?` to choose a fallback explicitly.

```scheme
(import (scheme base) (ocotillo python) (only json dumps))

(define task (make-dict "name" "Animation" "due_date" None))
(define due (task.get "due_date"))
(if (none? due) "Unscheduled" due)              ; => "Unscheduled"
(dumps due)                                    ; => "null"
```

Python's `dict.get` also returns `None` for a missing key by default.
Use `dict-exists?` or supply a distinct default to tell the cases apart.

```scheme
(dict-ref/default task "due_date" 'missing)    ; => None
(dict-ref/default task "owner" 'missing)       ; => missing
```

## Keyword arguments

`(ocotillo python)` re-exports the three keyword forms from the withdrawn
[SRFI 177](https://srfi.schemers.org/srfi-177/) and the first-class
`apply/kw` procedure from
[`(ocotillo keywords)`](https://vidjuheffex.github.io/ocotillo/docs/reference/ocotillo_keywords/).

```scheme
(import (scheme base) (ocotillo python) (only json dumps))

(define data (make-dict "level" 4))
(call/kw dumps data (indent 2 sort-keys #t))

;; The final mapping is evaluated at runtime, like Python's **options.
(define options (make-dict "indent" 2 "sort_keys" #t))
(apply/kw dumps data options)

;; A Scheme association list works as well.
(apply/kw dumps data '((indent . 2) (sort-keys . #t)))
```

`apply/kw` accepts zero or more positional arguments followed by a required
keyword association list or Python mapping. An empty list means no keywords.
Association lists use Scheme symbols as keys; for Python procedures, hyphens
translate to underscores just as in `call/kw`. Python mapping keys are passed
unchanged to Python procedures. Duplicate alist keys (including collisions
after translation) raise an error.

For Scheme keyword procedures, association list symbols and mapping strings
name keywords by their Scheme source spelling, including distinct names such
as `wave-height` and `wave_height`. The extension can be used without importing
`(ocotillo python)`.

The old `(call/kw proc arg ... (** options))` unpacking syntax has been
replaced by `(apply/kw proc arg ... options)`. In SRFI 177, `**` is now
an ordinary keyword name, not an unpacking marker.

## The dot syntax

An identifier with a dot in it is an identifier like any other, as R7RS has
it: `(define point.x 1)` defines a variable, and `.x`, `a..b` and `a...` are
names too.

`(ocotillo python)` exports `dot-syntax`. A program or library that imports it
writes Python access with dots:

```scheme
(import (scheme base) (ocotillo python))

port.name             ; the attribute `name` of `port`
(.upper "abc")        ; the method `upper` of "abc"
(math..floor 3.5)     ; the name `floor` in the module `math`
math..floor.__name__  ; an attribute of it
```

`(import (only (ocotillo python) dot-syntax))` brings the syntax alone, and
`(import (except (ocotillo python) dot-syntax))` brings the library without it.

- It belongs to the module that imports it. A library with the dot syntax
  can be used from one without, and the other way round. A macro's template
  keeps the meaning it has in the library that wrote it.
- Only a name with one of those shapes reaches into Python. `a...` is still a
  variable. A name that does can't also be a variable there, so
  `(define a.b 1)` sets the attribute `b` of `a`.
- A quoted name is the same symbol either way: `'a.b` is
  `(string->symbol "a.b")`.
- `eval` reads its expression with the syntax when the environment has the
  binding, as with `(environment '(scheme base) '(ocotillo python))`.
- In a `syntax-rules` template, only what comes before the first dot is an
  identifier. With a pattern variable `object`, `object.name` is the
  attribute `name` of what `object` matched.

This is an extension, and R7RS programs don't see it. R7RS has no form that
changes how identifiers are read, so `dot-syntax` isn't a macro a library
could write. It is a binding the compiler looks for, like `else`.

## The `(ocotillo python)` library

Scheme lists are pairs, and Scheme hash tables use a shared representation
for SRFI 69 and SRFI 125. A Python API that wants a `list`, `tuple` or `dict`
needs a conversion. `hash-table->dict` accepts either Scheme constructor;
`dict->hash-table` uses the SRFI 69 default.
`(ocotillo python)` exports:

- [`run-asyncio`](#running-a-standalone-asyncio-program) for standalone desktop programs.
- Keyword arguments: `call/kw`, `lambda/kw`, `define/kw`, and `apply/kw`.
- `None` and `none?` for Python's null value.
- Conversions: `list->python-list`, `python-list->list`, `vector->python-list`,
  `python-list->vector`, `list->tuple`, `tuple->list`, `vector->tuple`,
  `tuple->vector`, `dict->hash-table` and `hash-table->dict`.
- Dictionaries: `make-dict`, `dict?`, `dict-ref`, `dict-ref/default`,
  `dict-set!`, `dict-delete!`, `dict-exists?`, `dict-keys`, `dict-values`,
  `dict-items`, `dict-copy` and `dict-update!`.
- Tuples and items: `make-tuple`, `tuple?`, `tuple-ref`, `tuple-length`,
  `item-ref`, `item-set!` and `item-delete!`.
- Objects and classes: `attribute-ref`, `attribute-ref/default`,
  `attribute-set!`, `attribute-delete!`, `attribute-exists?`, `method-ref`,
  `call-method`, `make-object`, `object?`, `class?`, `object-class`,
  `class-name`, `is-a?` and `subclass?`.
- `dot-syntax`, described above.

The [classes library](https://vidjuheffex.github.io/ocotillo/docs/reference/ocotillo_classes/)
shares the same `class?`, `object-class`, `class-name`, `is-a?` and `subclass?`
bindings. Importing both libraries together is safe. Scheme instances use
native Python types. For these instances `object-class` returns the Scheme
class descriptor and Python's `type` returns its backing type. Construct
Scheme instances with their generated constructors. `make-object` takes
a Python class.

Use a Python type as the parent in `define-class` to create a native
subclass. Python can call its Scheme methods through ordinary attribute
lookup. See [Subclassing Python types](https://vidjuheffex.github.io/ocotillo/docs/reference/ocotillo_classes/#subclassing-python-types)
for a complete example and the initialization order.

| Scheme value | Python representation |
| --- | --- |
| Ordinary list | Scheme `Pair` chain |
| Ordinary vector | `list` |
| Bytevector | `bytearray` |
| String literal / native Python string | Immutable `str` |
| Scheme string from constructors / `string-copy` | Mutable Scheme string |
| Symbol | Interned `Symbol`, a distinct `str` subclass |
| Exact integer / rational | `int` / `fractions.Fraction` |
| Inexact real / complex | `float` / `complex` |

Exact complex values retain exact components. Records are Python classes
with slots for their fields. Use `(string-copy text)` to obtain a mutable
Scheme string or `(str text)` to pass a native string snapshot to Python.
Concrete hash codes are not portable across processes.
See [Standards & Compatibility](compatibility.md) for semantic differences.

## Names in Python

A Scheme variable is a Python variable, so each name has a Python spelling
(`ocotillo/names.py`):

| Scheme | Python | |
| --- | --- | --- |
| `x`, `double_sided`, `__file__` | the same | A Python name is itself. |
| `count-down` | `count__down` | A hyphen between letters or digits is two underscores. |
| `null?` | `null_Zq_` | Any other character is a word between `_Z` and `_`. |
| `set-car!` | `set__car_Zbang_` | |
| `list->vector` | `list_Zto_vector` | |
| `*` | `_Zstar_` | |
| `a,b` | `a_Zx2c_b` | A character with no word is its code point. |
| `point.x` | `point_Zdot_x` | |
| `if` | `_Z_kw_if` | A Python keyword gets a prefix. |

No two names have one spelling. A name written with a spelling in it, such
as `count__down` or `null_Zq_`, is still its own identifier and symbol: its
underscores are spelled out (`count_Zu__Zu_down`). The compiler's own names
start with `_Z_`, which no Scheme name's spelling does.

`ocotillo.names.munge` gives the Python name of a Scheme name, and
`demunge` the Scheme name of a Python one.

## Using Scheme from Python

Use `ocotillo.load` to run a program and call its procedures from Python.
For example, save this as `cart.scm`.

```scheme
(import (scheme base))
(define total 0)
(define (add-item! price)
  (set! total (+ total price))
  total)
```

Each load creates a new session. Use the Scheme spelling of a name to
retrieve a procedure or read the current value of a variable.

```python
from pathlib import Path
import ocotillo

cart = ocotillo.load(Path("cart.scm"))
cart["add-item!"](12)
cart["total"]                       # 12
cart.eval("(add-item! 5)")          # 17
another = ocotillo.load("cart.scm")
another["total"]                    # 0
```

For source text, pass `source=` and optionally a `filename=` for error
locations, relative includes and library discovery. Both forms of
`ocotillo.load` start with the program's explicit imports. Python objects
and callbacks pass directly between the two languages.

```python
scheme = ocotillo.load(source="""
    (import (scheme base))
    (define (visit obj notify) (notify obj) obj)
""", filename="visitor.scm")
events = []
document = object()
assert scheme["visit"](document, events.append) is document
assert events[0] is document
```

### Interactive evaluation

`ocotillo.eval("(+ 2 3)")` returns `5` in a fresh session. Create a
`Session` to keep definitions, assign Python objects or load more files
into the same top level. Both start with `(scheme base)` available.
Use `Session(import_base=False)` to start with only the bootstrap syntax.

```python
scheme = ocotillo.Session()
scheme["record!"] = events.append
scheme.load("cart.scm")
scheme.eval("(add-item! 7) (record! total)")
assert events[-1] == 7
```

- `eval` reads the whole input, then executes forms in order. It returns
  the last result without printing it. Empty input, declarations and
  top-level assignments return `None`. Zero or multiple Scheme values
  retain their runtime representation, with a tuple in `.items`.
- A missing name or syntax keyword raises `KeyError`. Assignment through
  Python creates or updates local variables. Imported bindings, aliases
  and syntax are read-only through this interface.
- Exceptions propagate to Python. A read error prevents execution of the
  input. An error during expansion or execution can leave earlier effects
  in place.

### Library ownership

Each session owns its Scheme library instances, including dependencies.
Repeated imports in the session share variables and record types. Other
sessions can use the same compiled code with fresh state. A procedure
retained by Python keeps its Scheme bindings alive.

Pass `library_path=[directory, ...]` to `Session`, `ocotillo.load` or
`ocotillo.eval` to search those directories after bundled libraries and
before sibling and project libraries. Each named source selects the search
paths for subsequent imports. Libraries already loaded keep their bindings.
To use different search paths side by side, start a second session.
See [library discovery](repl.md#where-libraries-are-found) and
[editable installations](packaging.md#editable-installations-and-editor-support).

Embedding preserves the host's `__main__`, arguments, Python search path,
working directory, environment variables and interpreter limits. Python
modules, runtime primitives and process resources are shared. Run trusted
code only. Scheme and imported Python code can change the host themselves.

Earlier versions exposed the compiler as `ocotillo.Session`. Replace
`session.run(text)` with `session.eval(text)` and `session.env["add__item_Zbang_"]`
with `session["add-item!"]`. Tools that compile into an existing Python
module can use `ocotillo.lang.module.Compiler(globals).run(text)`.

### Reloading an embedded program

Call `session.reload()` after an edit. It returns `False` when the inputs
are unchanged. A successful rebuild returns `True`. Fetch procedures from
the session again to get the new definitions.

```python
app = ocotillo.load("cart.scm")
files_to_watch = app.dependencies()

def check_cart(candidate):
    if not callable(candidate["add-item!"]):
        raise TypeError("cart.scm must define add-item!")

# Run this on the host's file-change event.
if app.reload(validate=check_cart):
    files_to_watch = app.dependencies()
    add_item = app["add-item!"]
```

`dependencies()` returns a sorted tuple of absolute paths for loaded
programs, their Scheme libraries and included files. It omits bundled
libraries, Python modules and generated cache files. Refresh the watch
list after each successful reload. A file watcher belongs to the host.
Watch parent directories too if an editor replaces files by renaming them.

Ocotillo rebuilds changed libraries and the libraries that depend on
them, including users of changed macros. Unaffected libraries retain
their state and record types. The session rebuilds its top level by
replaying successful `load` calls and Python binding assignments in
order. Use `app.load(source=text, filename=path)` for a persistent inline
program. Reload reuses its text and rereads includes. The filename only
locates the source. Interactive `eval` calls are transient, so testing
`app.eval("(add-item! 5)")` won't add another item during reload.
Use `force=True` to replay the programs even if no files changed.

The optional `validate` callback receives the proposed session after
evaluation. Raise an exception to reject it. A failed rebuild or validation
propagates the exception and keeps the previous top level, library bindings
and watch list. Correct the source and call `reload()` again.

Run reloads between calls into the same session. Treat the candidate as
temporary. Previously returned procedures retain their compiled code.
Ocotillo restores direct variable assignments on failure, but cannot undo
I/O, Python callbacks, changes inside mutable objects or closure state.
Hosts should clean up resources created during a rejected build and swap
visible UI only after success.

### Python module imports and standalone programs

Importing `ocotillo` lets Python's `import` find Scheme libraries. The
bundled ones are modules such as `scheme_base` and `srfi1`, and a project's
own are named the same way, so `(shapes)` is `shapes` and `(world terrain)`
is `world_terrain`:

```python
import ocotillo
import shapes  # compiles src/shapes.sld the first time

shapes.area(3, 4)  # => 12
```

A name Python can't write, such as `unit-square?`, is an attribute under its
[Python spelling](#names-in-python), `shapes.unit__square_Zq_`.

Python looks for a project's libraries in the directories that its
`pyproject.toml` lists, each relative to that file:

```toml
[tool.ocotillo]
library-path = ["src"]
```

The project is looked for from the working directory. For distributing
Scheme libraries as installed Python packages, see the
[packaging guide](packaging.md).
[Where libraries are found](repl.md#where-libraries-are-found) has the rest
of the search, and [the cache](repl.md#the-cache) says where the compiled
libraries are kept. Libraries from Akku packages have private module names,
so Python doesn't import those by name.

`ocotillo.run` runs a program from a file as the `ocotillo` command does. The
program is `__main__`, and the list is the rest of its command line:

```python
ocotillo.run("src/main.scm", ["--level", "forest"])
```

Its libraries are looked for beside it and in the project around it.
`ocotillo.repl()` starts the REPL.

`ocotillo.transpile_scheme_file(path, output_dir=directory)` compiles one
file and writes its Python to `directory`, or beside the source without one.
To reload a Scheme library already imported into Python, call
`importlib.reload(library_module)`. Importers of that Python module see
its new exports. Embedded sessions keep their own library instances. Forms that use a changed
macro need to be compiled again.

### Reload libraries with retained callbacks

For a host that keeps Scheme callbacks between edits, import
`(ocotillo reload)` in the same session as the application. Load the
libraries normally first. Between event-loop turns, after editing their
source, evaluate a reload in dependency order.

```scheme
(import (ocotillo reload))
(call-with-reload-transaction
  (lambda ()
    (reload-library! '(world animation))
    (reload-library! '(world player))
    (reload-library! '(world game))))
```

A single `reload-library!` has its own rollback boundary. A transaction
returns the thunk's result. Keep the thunk synchronous and run it on the
owner thread with other users of the session paused. The host chooses
which libraries to reload and when to refresh application state.

Old callbacks keep their compiled bodies and captured cells. Global reads
use the same module dictionary, so an initializer calling a saved procedure
sees new definitions already installed and previous definitions awaiting
replacement. A suspended callback keeps values it already evaluated,
including a callee selected before a wait. Global lookups after the wait
see the new bindings. Store snapshots in a separate state library. After success,
removed definitions and macros disappear. Reload consumers of changed
macros, re-exports or interfaces as well. Existing compiled code keeps its
macro expansions and optimizations. An explicit import set that requires
a removed export can prevent the reload.

If compilation or initialization raises, Ocotillo restores module bindings,
imports and compiler records. Mutations inside captured cells or shared
objects, I/O and scheduled work survive rollback. Capture application state
in the coordinator and register thunks for the actions the host controls.

```scheme
(call-with-reload-transaction
  (lambda ()
    (let ((snapshot (save-scene)))
      (reload-on-rollback! (lambda () (restore-scene! snapshot)))
      (reload-on-commit! (lambda () (refresh-scene!)))
      (reload-library-from-string! '(world game) edited-source))))
```

Both kinds of hooks run synchronously in reverse registration order after
the transaction closes. Rollback hooks see the restored bindings. Commit
hooks see the published revision. If a hook raises, remaining hooks still
run and the error propagates. A commit hook error leaves the revision in
place. Register hooks inside a transaction and keep their dependencies in
the coordinator or an unchanged library.

`reload-library-from-string!` takes a complete library declaration. It
uses the loaded library's filename for diagnostics and relative includes
and leaves the source file and compiled cache untouched. This works in
Pyodide with a project library loaded from the virtual filesystem. A
subsequent `reload-library!` reads the file again.

Successful reloads reclaim tracked literals, factory aliases, and scheduler
guards once no live compiled code needs them. Collection can lag until a
later reload and a Python garbage collection cycle. Ocotillo conservatively
keeps helpers present before tracking began and names that macros or
library bindings can reach indirectly.

Python hosts can use `ocotillo.runtime.reload.missing_bindings(callback)`
to list unresolved global reads, including those in a cached cooperative
entry. This check includes untaken branches and excludes indirect callees.
`ocotillo.runtime.reload.runtime_bindings(module)` returns the generated
names Ocotillo conservatively retains. Applications can leave all binding
management to the reload procedures.

### Replace procedure bodies in a running library

A development host can opt into a narrower operation when a library owns
state that cannot be initialized twice. Run this in the application's
session after the ordinary import and **before the first edit**.

```scheme
(import (ocotillo reload))
(prepare-procedures! '(world game))
```

After a file save, pause dispatch and run the following on the owner thread.
Both operations can also run alone in an implicit reload transaction.

```scheme
(call-with-reload-transaction
  (lambda ()
    (let ((changed (revise-procedures! '(world game))))
      (validate-registrations! changed)
      (reload-on-commit! refresh-dispatch!)
      changed)))
```

The two callbacks in the example belong to the host. The result is a list
of changed local procedure names in source order, including private names.
Preparation and unchanged revisions return the empty list. Prepare again
after full replacement. Use a session with recorded source inputs or a
source-mode launcher. Preparation verifies the loaded source digests.
Prebuilt modules without source records cannot participate.

Only the body after the formal parameters in a direct
`(define (name args ...) body ...)` may change. Plain `begin` and literal
`include` files are supported. Even comments or whitespace outside those
bodies must stay identical. Changes to imports, exports, declarations,
initializers, record layouts and syntax require a different host decision.
Repeated includes, reader directives, datum labels, ambiguous bindings,
changed loaded dependencies and unsupported expansion are grounds for
refusal. In particular, revising a provider changes its loaded key. A
prepared consumer can still call the updated procedure, but a subsequent
selective edit to that consumer is refused until its inputs are rebuilt.
Editing both in one transaction can therefore reject the entire batch.
The scanner conservatively detects directive and label spellings
even in comments and strings. Keep the source stable during a revision.

The compiler checks the entire changed group against the existing library
environment before installing procedures. Ordinary calls, simple control
forms and existing identifier syntax can access private variables and
hygienic slots. Existing `syntax-rules` macros such as `when`, `unless`,
`and`, `or` and `cond` can expand within a per-procedure work limit.
Each nested expansion is checked, including forms introduced by templates.
The compiler refuses procedural transformers before invoking them.
New global assignments and direct Python interop may also be refused.
No application initializer or external revision scope runs. Leave any
scope that retires unseen declarations untouched. Rebuild derived registrations separately.
An escaped procedure retains its body, and other modules retain compiled
macro expansions and snapshots. Hosts remain responsible for deciding
whether those uses permit the edit.

Catch errors **outside** the transaction. For a selective refusal,
`error-object-irritants` contains `(reason path binding line)`. Binding and
line are false when unknown. Reasons include `parse`, `source`, `body`,
`structure`, `reader`, `provenance`, `ambiguous`, `binding`, `dependency`,
`unprepared` and `stale`. Use `error-object-message` for the explanation.
For an unsupported macro the message names the keyword and gives the
source path and line. A body refusal can mean invalid code or unsupported
syntax. Keep the working revision and report it. Never retry a refusal by
replaying stateful initializers. Ordinary transaction and compiler errors
can also propagate. The same rollback and post-commit limits apply as for
whole-library reload.

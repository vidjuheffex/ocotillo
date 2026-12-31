# The command and the REPL

## The `ocotillo` command

```sh
ocotillo                           # start the REPL
ocotillo main.scm --level forest   # run a program
ocotillo build main.scm -o build   # compile a program and its libraries
ocotillo lsp                       # language server
ocotillo dap                       # debug adapter (requires debugpy)
```

`python -m ocotillo` is the same command, and `ocotillo --help` lists its
options.

For editor configuration, see the [language server guide](lsp.md).

For debugging with Emacs/Dape or another DAP client, see the
[debugger guide](debugger.md).

### Running a program

`ocotillo FILE` runs the top-level forms of a file in order. What follows
the file's name is the program's own command line, so `(command-line)` there
is `("main.scm" "--level" "forest")`. The status of the command is the one
the program gives `exit`, or 1 after an uncaught error. Ctrl+C lets cleanup
handlers run and exits quietly with status 130.

Errors go to standard error. Ocotillo shows Scheme irritants in written form
and up to 20 available Scheme frames, innermost first. A cached procedure
can show its definition line instead of the failing expression. Use
`--source-libraries` for more precise library locations. Tail calls and
continuations can leave no frame to display. Python exceptions from interop
retain their exception type and message.

For the full Python traceback, run `ocotillo --traceback main.scm` or
`ocotillo build --traceback main.scm -o build`. Put the option before the
program filename when running a script.

The program is Python's `__main__` module. It can import the Python modules
beside it as well as the Scheme libraries.

### The REPL

`ocotillo` alone imports `(scheme base)` and evaluates Scheme forms
interactively. Use `--no-base` to start with only `import` and
`define-library`. To inspect a submission, combine any of these REPL options.
Diagnostics go to standard error. Results still go to standard output.

| Option | What it shows |
| --- | --- |
| `--show-ir` | Expanded intermediate forms after resolving identifiers and macros |
| `--show-cps` | Which top-level forms use direct Python or continuation-passing style (CPS) and why |
| `--show-python` | Generated Python for each compiled unit before it runs |

Try `ocotillo --show-cps --show-python` with these forms.

```scheme
(define saved #f)
(+ 100 (call/cc (lambda (k) (set! saved k) 0)))
(saved 42)
```

The addition returns `100`. The compiler selects CPS because the continuation
can escape. Invoking it later returns `142`. A call such as
`(call/cc (lambda (k) (k 7)))` can run directly because the continuation
stays inside the call. Generated snippets depend on the live REPL namespace
and runtime helpers. The display omits REPL result handling and the internals
of imported libraries.

### Where libraries are found

`(import (world terrain))` looks for the library in this order:

1. The libraries bundled with Ocotillo, which nothing replaces.
2. Each `--library-path DIR`.
3. The program's directory, or the working directory for the REPL.
4. The directories of the project's `library-path`.
5. The directories in `OCOTILLO_LIBRARY_PATH`.
6. The Akku project's libraries, then each directory in `R7RS_PATH`.
7. Scheme directories advertised by installed Python packages.

A project is the nearest directory, at or above the program's, that has a
`pyproject.toml` with a `[tool.ocotillo]` table, an `Akku.manifest`, or an
`.akku` directory. The table lists the directories of the project's
libraries, relative to the file:

```toml
[tool.ocotillo]
library-path = ["src"]
```

In a directory, `(world terrain)` is the file `world/terrain.sld`. In the
directories of 2 to 4 it can also be `world_terrain.sld`, named for the
Python module that the library is. [Scheme and Python](python.md#using-scheme-from-python)
covers importing that module from Python.

### Distributing Scheme libraries in a Python wheel

For installing, building and publishing reusable libraries, including the
`ocotillo.library_sources` entry-point convention, see
[Creating and distributing Scheme libraries](packaging.md).

### The cache

A library is compiled the first time it's imported, and its Python is kept
for later runs. It's compiled again when its source, a file it includes, a
library it imports, or Ocotillo itself has changed.

The compiled libraries are in `.scheme-build` in the project. Outside a
project they're in the user's cache directory: `~/Library/Caches/ocotillo` on
macOS, `$XDG_CACHE_HOME/ocotillo` or `~/.cache/ocotillo` on Linux, and
`%LOCALAPPDATA%\ocotillo` on Windows. `--build-dir DIR` or the environment
variable `OCOTILLO_BUILD_DIR` chooses another directory. Any of them can be
deleted, and where the directory can't be written, the libraries are
compiled on each run.

A run exports its library path and cache directory as `OCOTILLO_LIBRARY_PATH`
and `OCOTILLO_BUILD_DIR`, so the processes it starts find the same libraries.

### Compiling ahead

Build a program after installing its Akku dependencies, then copy the entire
output directory to a machine with a compatible Python and Ocotillo installed.

```sh
ocotillo build src/main.scm -o dist
python dist --level forest
```

The build compiles the program and follows its declared imports recursively,
including project, bundled and Akku libraries. It evaluates imported libraries
and expands syntax during compilation. The program body runs at launch.
The target needs no Akku installation, Scheme sources for these imports or
build cache. Supply any Python dependencies, data files and files opened
with `load` separately.

The first program becomes `__main__.py`. The `ocotillo.json` manifest lists
each program's launcher and maps Scheme library names to Python modules.
Package modules have private names independent of the installation path, so
a Scheme library named `(random)` can coexist with Python's `random`.
Use a fresh output directory when rebuilding to avoid stale files.

Pass additional library source files as entries for imports discovered only
at runtime through `eval` or `environment`. A build with only library entries
produces no launcher. You can also use the compiled libraries with a source
program. Rebuild after changing them because the loader skips their sources.

```sh
OCOTILLO_PREBUILT=dist ocotillo src/main.scm
```

A prebuilt library can be a generated `name.py` or a standalone `name.pyc`
beside it. Source takes precedence. For bytecode-only distribution, use the
target Python runtime to compile the generated libraries directly to these
flat paths before removing their generated sources. Keep the build manifest
and program entry point. Python bytecode must match the target interpreter.
A file under `__pycache__` alone does not qualify. Ordinary build caches
continue to use generated source.

### Compiling to JavaScript

For a standalone ES module rather than a Python deployment directory, use
`ocotillo build --target javascript app.scm -o app.mjs`. See the
[JavaScript target guide](javascript-experiment.md) for named exports,
the Python compilation API and the supported subset.

### Akku packages

Akku handles package selection, version locking, and installation for a project.
Programs and the REPL can import the R7RS source libraries Akku installs.
From an Akku project with Ocotillo on your path, install SRFI 8 and start the REPL.

```sh
akku install '(srfi 8)'
ocotillo
```

```scheme
(import (srfi 8))
(receive (a b) (values 19 23) (+ a b)) ; => 42
```

Ocotillo uses the activated project (`AKKU_ENV`) or finds the nearest ancestor's
`.akku/lib`. You can also pass `--library-path DIR` more than once, or use
`R7RS_PATH`. Explicit directories come first among external sources. Bundled
libraries retain their usual bindings. Source imports follow symlinks, resolve
relative includes, and load dependencies and macros on demand.

Compatibility is per library. The source must use R7RS forms and imports that
Ocotillo implements. R6RS libraries, shared-library FFI extensions, and
branches requiring another implementation need a port. Akku's upstream
implementation scanner has no Ocotillo target. [Akku manual](https://akkuscm.org/docs/manpage.html)

## Browser REPL

[Open the browser REPL](https://vidjuheffex.github.io/ocotillo/)

The browser runs the same console in a Pyodide WebAssembly worker. Press
**Enter** to evaluate a form or **Shift + Enter** to insert a newline. An
unfinished form gets a continuation prompt. Definitions and files last for
the session. **Restart** interrupts running code and starts a fresh session. In a demo it replays the steps and restores the example.
The editor supplies Scheme forms. Reads from the default input port return EOF.

The page opens with one session, which prints the Ocotillo version above an
empty prompt. Each session is a tab with its own interpreter. Press **+** to
add another, and close a tab to end its session.

In a browser with WebAssembly JavaScript Promise Integration (JSPI),
[use futures and executors](fetch-futures.md#browser-scheduling) to overlap
network requests in a session. For parallel CPU work, [worker pools](fetch-futures.md#workers)
start additional interpreters in nested Web Workers.

The demo strip opens Scheme packages, Python packages, pattern macros, and
lazy streams as new session tabs. A demo enters its steps one at a time, each
followed by its output, and then leaves an expression to edit. An error stops
the remaining steps.

### Scheme packages

The browser preloads `(web repl)`. Paste these forms together to install an
Akku-indexed Scheme package, import its macro, and use it in the current session.

```scheme
(available-scheme-packages)              ; package names accepted by the installer
(scheme-package-libraries '(srfi 8))     ; => ((srfi 8))
(install-scheme-package '(srfi 8))
(import (srfi 8))
(receive (a b) (values 19 23) (+ a b))   ; => 42
```

The installer also accepts a printed package name such as `"(srfi 8)"`.
It fetches the pinned release and its dependencies from the Pages site, checks
their SHA-256 digests, and makes their libraries available together. Restart
starts a fresh package session. The catalog lists the libraries that
imported in Pyodide when the snapshot was made, which checked their
initialization and macro expansion during loading. CI doesn't import them
again: a package that isn't R7RS fails where it's imported or used.
Individual procedures may have additional host requirements.

### Python packages

Use `install-python-package` for Python packages on PyPI.

```scheme
(install-python-package "humanize")
(import (only humanize intcomma))
(intcomma 1234567)  ; => "1,234,567"
```

Use the installer as a top-level form. The REPL waits before compiling the
next form, and an installation error stops the submission. The first install
loads micropip on demand. Packages need a pure-Python or compatible Pyodide
wheel and are installed for the current session.

[Development](development.md#building-the-browser-repl) covers building and
serving the page locally and refreshing the Akku snapshot.

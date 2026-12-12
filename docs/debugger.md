# Debugger

Ocotillo provides a Debug Adapter Protocol (DAP) server for local Scheme
programs. It uses the Python debugger debugpy to run, pause and inspect
the compiled code, with a Scheme-aware presentation layer. It is separate
from the [language server](lsp.md), and intentionally executes the program.

## Install and launch

Install debugpy in the Python environment where Ocotillo and the program's
dependencies are installed:

```sh
pip install ocotillo-scheme debugpy
```


For a project managed by uv, `uv add --dev debugpy` installs the optional
debugging dependency without making it an application dependency. Choose
the project's executable (typically `.venv/bin/ocotillo` on Unix-like
systems) when configuring the editor.

`ocotillo dap` serves DAP over standard input and output. A client should
start it as a subprocess; there is no terminal prompt or network listener
for the editor connection. Use trusted source and Python environments.

## Emacs and Dape

Install Dape from GNU ELPA (Emacs 29.1 or later). Add this configuration
to your init file:

```elisp
(with-eval-after-load 'dape
  (add-to-list 'dape-configs
               '(ocotillo
                 modes (scheme-mode)
                 ensure dape-ensure-command
                 command "ocotillo"
                 command-args ("dap")
                 command-cwd dape-command-cwd
                 :type "python"
                 :request "launch"
                 :cwd dape-cwd
                 :program (buffer-file-name)
                 :args []
                 :console "internalConsole"
                 :redirectOutput t
                 :justMyCode t
                 :subProcess nil)))
```


If Emacs cannot find Ocotillo, set `command` to the absolute path of the
project's executable. Dape starts the adapter and the debuggee in the
same Python environment. Save your Scheme files before debugging.

Open the program's entry file, put point on an executable line, and use
M-x dape-breakpoint-toggle. Run M-x dape and choose `ocotillo`.
The current Scheme file is the default entry point. To launch a program
while visiting one of its library fragments, override the entry file in
the minibuffer, for example:

```text
ocotillo :program "src/main.scm" :args ["--level" "forest"]
```


Relative entry filenames are relative to `:cwd`. For a multi-file project,
use the project root and set its `[tool.ocotillo] library-path` as usual.
A library or include file is not itself the program to launch. Set
breakpoints in any of those files before starting the entry point.

| Action | Emacs command |
| --- | --- |
| Start debugging | M-x dape |
| Toggle a breakpoint | M-x dape-breakpoint-toggle |
| Continue | M-x dape-continue |
| Step over | M-x dape-next |
| Step into | M-x dape-step-in |
| Step out | M-x dape-step-out |
| Inspect the stack and variables | M-x dape-info |
| Show program output | M-x dape-repl |
| End the session | M-x dape-quit |

Eglot can remain enabled in your Scheme buffers. Dape and Eglot use
independent connections. CI exercises Dape 0.27.1 with the installed
Ocotillo wheel and debugpy 1.8.20; other editor releases can work but
are not covered by that check.

## Other DAP clients

Start the same adapter command and send a launch request with an entry
point, working directory and argument array, for example:

```json
{
  "type": "python",
  "request": "launch",
  "program": "/path/to/main.scm",
  "args": ["--level", "forest"],
  "cwd": "/path/to/project",
  "console": "internalConsole",
  "redirectOutput": true,
  "justMyCode": true,
  "subProcess": false
}
```


The adapter converts a .scm program launch to Ocotillo's usual Python
module invocation with source libraries enabled. Use an array of
literal arguments, not a shell command. A client must be able to start a
custom stdio adapter; merely selecting a stock Python launch configuration
will normally bypass Ocotillo's adapter.

Clients that need Ocotillo's command-line options (such as repeatable
library paths) can use the explicit module launch form instead:

```json
{
  "request": "launch",
  "module": "ocotillo",
  "args": ["--source-libraries", "--library-path", "/path/to/lib", "/path/to/main.scm"],
  "cwd": "/path/to/project",
  "console": "internalConsole",
  "redirectOutput": true,
  "justMyCode": true,
  "subProcess": false
}
```

## Source libraries and supported scope

The adapter runs programs with `--source-libraries` to retain
the Scheme filenames and line tables of its libraries, even when a normal
compiled cache exists. This mode uses the same library discovery rules as an
ordinary run, but neither reads nor writes the generated library cache.
A library's Python module has its source file as `__file__` in this mode.
It cannot be combined with `OCOTILLO_PREBUILT`, which may have no sources.

Breakpoints in programs, libraries and their directly written top-level
included forms use the original Scheme filenames and executable line numbers.
This includes `include-ci` and forms in included library declarations. A
single Python code object has one filename: an include inside a procedure
cannot yet expose separate line locations for both files in that procedure.
Macro-generated forms also do not necessarily have their own executable
locations. Scheme frames and their direct local and global bindings use Scheme
identifier spellings. Renamed bindings carry a distinct binding number;
Python locals can outlive their Scheme lexical region, so these are not
a guarantee that the binding is visible to a Scheme expression at the
current line. Compiler internals may still be visible. Booleans, strings,
and literal vectors use Scheme notation; pairs and symbols use their
runtime representation. Foreign objects keep their Python representation
where no reliable translation is available. Python frames and object
members retain their Python names. Watches, variable edits and expressions
still use Python syntax and the original evaluation names, not Scheme.
The adapter uses debugpy file-filter rules to skip Ocotillo's own Python
implementation during local Scheme launches (tested with debugpy 1.8.20).
Stack traces omit those frames; user Python code remains subject to
debugpy's ordinary `justMyCode` setting. Set `"showRuntimeFrames": true`
in the launch request to disable Ocotillo's filter, for example to debug
the compiler or runtime itself. Other client-supplied debugpy rules
remain in effect. Use the same Python environment for the adapter and
debuggee so that the installation path matches.

Proper tail calls replace the current Scheme frame, rather than growing
the stack. Stepping into or over a tail call can land in the next invocation;
stepping out returns to the surviving caller. These are actual Python code
locations, not reconstructed Scheme call history. A tail-recursive named
let may instead be compiled to a loop. This is line-level debugging,
not Scheme expression evaluation or expression-level stepping.
The debugger is optional and is not part of the browser build.

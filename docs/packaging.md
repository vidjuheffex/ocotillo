# Creating and distributing Scheme libraries

Ocotillo can load Scheme libraries from a project's source tree or from
installed Python distributions. A Python wheel can contain entirely Scheme
library implementations; no Python wrapper is required for each library.
The declarative wheel convention described here is available in Ocotillo 0.9.2
and later, including in the language server.

## Local project libraries

For an application or a library that is not yet packaged, put its source files
in a directory listed in the project's `pyproject.toml`:

```toml
[tool.ocotillo]
library-path = ["src"]
```

For example:

```text
my-project/
├── pyproject.toml
├── main.scm
└── src/
    └── example/
        └── greeting.sld
```

Write the library in `src/example/greeting.sld`:

```scheme
(define-library (example greeting)
  (export greet)
  (import (scheme base))
  (begin
    (define (greet name)
      (string-append "Hello, " name "!"))))
```

In `main.scm`, use the library by its Scheme name:

```scheme
(import (scheme base) (scheme write) (example greeting))
(display (greet "Scheme"))
(newline)
```

From the project directory, run `ocotillo main.scm` (or
`uv run ocotillo main.scm` in a uv project with `ocotillo-scheme` installed).
It prints `Hello, Scheme!`.

The `library-path` entries are relative to `pyproject.toml`, not to the
current working directory. They are local project configuration, not an
advertisement to other installed packages. Ocotillo looks for the nearest
project from the program's directory, or the working directory for the REPL.
See [where libraries are found](repl.md#where-libraries-are-found) for the
complete search order, including explicit paths, environment variables and Akku.

## Creating a distributable package

Python distributions provide dependency resolution, installation and publishing
for Scheme libraries as well as Python code. To let another project install
the library above, use a conventional Python package to carry its Scheme
source files:

```text
ocotillo-example-greeting/
├── pyproject.toml
├── demo.scm
└── src/
    └── ocotillo_example_greeting/
        ├── __init__.py
        └── scheme/
            └── example/
                └── greeting.sld
```

The `__init__.py` can be empty. Copy the greeting library from the first
example into the new location and the program into `demo.scm`.

Here is a complete `pyproject.toml` using setuptools:

```toml
[build-system]
requires = ["setuptools>=77"]
build-backend = "setuptools.build_meta"

[project]
name = "ocotillo-example-greeting"
version = "0.1.0"
requires-python = ">=3.12,<3.15"
dependencies = ["ocotillo-scheme>=0.9.2"]

[project.entry-points."ocotillo.library_sources"]
greeting = "ocotillo_example_greeting.scheme"

[tool.setuptools.packages.find]
where = ["src"]
include = ["ocotillo_example_greeting"]

[tool.setuptools.package-data]
ocotillo_example_greeting = ["scheme/**/*.sld", "scheme/**/*.scm"]

[tool.ocotillo]
library-path = ["src/ocotillo_example_greeting/scheme"]
```

The distribution name (`ocotillo-example-greeting`), carrier package name
(`ocotillo_example_greeting`), entry-point name (`greeting`) and Scheme
library name (`(example greeting)`) are distinct. Choose your own names
when distributing a real library.

The package-data setting includes the library declarations and their
included Scheme source files in the wheel. Add patterns for any other files
your libraries need. The local `library-path` allows the package's own
examples, tests and language server to find the sources during development;
it does not expose the package to its consumers.

Run the demo in the package checkout:

```sh
uv sync
uv run ocotillo demo.scm
```

## How installed library discovery works

The `ocotillo.library_sources` entry point is the public convention for
installed Scheme source directories:

```toml
[project.entry-points."ocotillo.library_sources"]
greeting = "ocotillo_example_greeting.scheme"
```

The value denotes the directory `ocotillo_example_greeting/scheme` beside
the installed distribution's `.dist-info` directory, not a Python object to
import. Both the runtime and the language server read the installed metadata
without loading the provider's Python code.

The source root can contain several libraries, organized by their Scheme
names (for example, `example/greeting.sld` for `(example greeting)`). The
root need not itself be a Python package. Use a dotted sequence of
identifiers, without a colon, extras, absolute paths or parent traversal.
Missing, unreadable and invalid declarations are ignored; the directory
must resolve within the installation root or its declared editable checkout.

Installed declarative directories are searched in entry-point-name order,
then by value and installation root, before legacy providers. Bundled
libraries and explicit, project, environment and Akku/R7RS paths retain
their priority.

## Build and test the distribution

Build the source distribution and wheel with uv:

```sh
uv build
```

Test the wheel in a separate consumer project, rather than relying on the
source checkout or its editable installation. For example, from the parent
directory of the package project:

```sh
uv init --bare consumer
cd consumer
uv add ../ocotillo-example-greeting/dist/ocotillo_example_greeting-0.1.0-py3-none-any.whl
```

Copy the earlier demo program into the consumer as `main.scm` and run it:

```sh
uv run ocotillo main.scm
```

The consumer does not need a `[tool.ocotillo]` table or an extra library
path for this import: the installed wheel advertises its library root.
Use the consumer's Python environment for `ocotillo lsp` as well.
A regular wheel installation is the best way to verify that the package
contains all its Scheme files and that installed discovery works.

## Publishing and consuming packages

When your real package is ready to publish, choose an available distribution
name, set its version, build it and use your configured PyPI credentials
or trusted publishing workflow. With uv, the commands are:

```sh
uv build
uv publish
```

See [uv's publishing guide](https://docs.astral.sh/uv/guides/package/) and
the [Python Packaging User Guide](https://packaging.python.org/en/latest/tutorials/packaging-projects/)
for release and authentication details.

After a package is published, consumers can install it from PyPI using
`uv add YOUR-DISTRIBUTION-NAME` in a project or
`python -m pip install YOUR-DISTRIBUTION-NAME` in their chosen environment.
Then use the Scheme library's declared name with `import`, not the Python
distribution name. No manual Scheme compilation step is needed.
For libraries with Python dependencies, list those dependencies in the
package's `[project]` metadata as usual.

## Editable installations and editor support

The runtime and language server read the local checkout recorded in an
editable distribution's `direct_url.json`. For an entry such as
`ocotillo_example_greeting.scheme`, they look for
`src/ocotillo_example_greeting/scheme` and then
`ocotillo_example_greeting/scheme` in that checkout. Discovery reads
metadata without importing the provider.

For other layouts, add the provider's Scheme source directory to the
consumer's `library-path`, pass `library_path=[directory]` when embedding,
or set `OCOTILLO_LIBRARY_PATH`. The CLI and LSP also accept explicit paths.

```sh
ocotillo --library-path /path/to/provider/src/ocotillo_example_greeting/scheme main.scm
ocotillo lsp --library-path /path/to/provider/src/ocotillo_example_greeting/scheme
```

Zip-only installs and custom metadata finders also require explicit paths
for editor analysis. See [editor support](lsp.md#project-libraries-and-limits)
for language-server configuration and invalidation behavior.

## Compatibility with older Ocotillo releases

The older runtime convention remains supported:

```toml
[project.entry-points."ocotillo.library_paths"]
greeting = "ocotillo_example_greeting:LIBRARY_DIR"
```

The referenced attribute must be an absolute directory path (a string or
path-like object), or a zero-argument function returning one. For the layout
above, a legacy provider could define the following in `__init__.py`:

```python
from pathlib import Path

LIBRARY_DIR = Path(__file__).resolve().parent / "scheme"
```

Runtime discovery imports this provider. The language server never loads it.
Packages that need to support older releases may advertise both entry-point
groups (and set an appropriate minimum Ocotillo version in their dependencies).
The legacy provider still runs at runtime when both are present, so new
packages that only need Ocotillo 0.9.2 or later should use the declarative
group alone.

For libraries shared with other Scheme implementations, keep the Scheme
source portable where possible. [Using libraries](libraries.md) and
[the compatibility guide](compatibility.md) describe Ocotillo's compatibility limits.

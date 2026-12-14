# Formatting: shared implementation

The Tangerine `(scheme show)` facade re-exports SRFI 159, not SRFI 166.
The two SRFIs share one streaming formatting engine and the portable
Chibi formatting algorithms ([upstream license](https://github.com/vidjuheffex/ocotillo/blob/main/ocotillo/srfi/166.LICENSE)).
SRFI 159's state macros resolve symbol names; SRFI 166's state variables
are distinct first-class objects, with lexical binding and optional
immutability. Forks isolate their state and scoped updates restore
the bound variables. Each show invocation has its own state.

SRFI 159 retains its binary SI-prefix default, fixed-point behavior
for small values, and legacy numeric/comma argument convention.
SRFI 166 supplies the newer decimal default, shared-structure variants,
Unicode and color formatters. Numeric rounding uses exact arithmetic
and decimal notation for binary64 decimal formatting. Terminal widths
use the host Unicode database; ANSI SGR sequences are zero-width.
Columns stream through the existing SRFI 158 coroutine backend (desktop
threads and WebAssembly stack switching); truncation escapes within the
active formatter execution. Private adapters do not claim SRFI 130 or
SRFI 165 availability. No new external dependencies are required.

Both published interfaces and their sublibraries are present. The upstream
suites, edition-specific state tests and browser smoke checks exercise the
same engine. Additional regression tests cover character wrapping across
output chunks, blank lines, double-width padding, invalid ellipsis widths,
fixed-width numeric fallback, nested ANSI attributes, and file lifetime
on lazy truncation. Padding uses ordinary spaces when the chosen character
cannot fill the exact remaining column count. Terminal widths follow the
host database, not an individual terminal's font or rendering behavior.

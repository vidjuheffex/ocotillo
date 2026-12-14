# Formatting: the adopted interface

The Tangerine `(scheme show)` facade re-exports SRFI 159, not SRFI 166.
SRFI 159 retains the legacy symbol-based state interface, binary SI-prefix
default, fixed-point behavior for small values and legacy numeric/comma
argument convention. See [SRFI 166](srfi166.md) for details of the shared
formatting engine, Unicode widths, streaming columns and portability.

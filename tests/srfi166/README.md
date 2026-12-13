# SRFI 166 / SRFI 159

The modern upstream suite is from Chibi Scheme commit
f4e6258c44a49fb58d91386c48f7de05c0dc7fd0, lib/srfi/166/test.sld
(Git blob 8a9e72e5bcd2a16d09e0c76535d1bcbe13c4d859). The original fixture is preserved.
The legacy fixture is from the official SRFI 159 repository,
commit ed97d0fd27ac7a13ca7effca5524b0de00c311c2,
contrib/duy-nguyen/test.scm (Git blob fd9699f3e56aee248d3a1be962b514ca7554f3a3).
Both use Alex Shinn's BSD-licensed formatting code; the source notices
and license in ocotillo/srfi/166.LICENSE apply.

Adapters change the test harness to SRFI 64; the legacy suite imports
show-columns from the private implementation since it is a Chibi
extension rather than a published SRFI 159 identifier. The modern
suite uses the SRFI 166 interface; the legacy suite uses SRFI 159.
Both retain the different SI-prefix, precision, color and wrapping-newline
expectations. The Chibi-specific `complex` condition in each fixture is
mapped to the R7RS `exact-complex` feature so its complex-number assertions
run on Ocotillo.
Additional contracts exercise state identity, dynamic scopes and forks,
immutable variables, reusable captures, bounded infinite output, legacy
symbol names and the Tangerine facade. Validation is pending CI.

The reference algorithms (show.scm, write.scm, pretty.scm, column.scm,
color.scm, and shared.sld) are from the same pinned Chibi commit.
Adaptations use private scalar-cursor and state helpers, exact numeric
formatting, active dynamic escapes rather than expired continuations,
SRFI 158 streaming column generators, and the host Unicode database.

Audit tests additionally cover chunk-independent character wrapping, blank
lines, terminal-width padding, overlong ellipses, fixed-width numeric
fallback, color nesting and cancellation-safe file output. The browser
smoke test exercises both state interfaces and streaming column output.

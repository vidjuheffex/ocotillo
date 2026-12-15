# Chez SOOP regression suite

Run `uv run python tests/soop/run.py` or `make test`. The adapter checks the
SHA-256 of the unmodified [Chez Scheme mats/oop.ms](https://github.com/cisco/ChezScheme/blob/36fbf6d10706f088a3df82ad22b5ff713bde65fe/mats/oop.ms)
before using its line numbers. Copyright 1984–2017 Cisco Systems, Inc.
The upstream file is distributed under the [Apache License 2.0](COPYING).

After the harness setup there are 241 active top-level cases, including
declarations used by later tests. The runner checks 230 against the original
expectations, checks three against Ocotillo's semantics and omits eight.

| Lines in oop.ms | Treatment |
| --- | --- |
| 337 | Each evaluation creates a fresh class, even without fields or methods. Chez reuses the type here. |
| 437, 1216 | Imported and local class names are valid expressions in Ocotillo. Chez expects syntax errors. |
| 178, 188, 298, 321 | Omitted. These use nested Chez modules, aliases or selective access to hidden methods. Separate tests in `tests/test_macro_libraries.py` cover renamed and hidden methods across R7RS libraries. |
| 359, 369, 379, 389 | Omitted. These require Chez gensym literals and their record identity rules. |

The adapter replaces the Chez test harness, translates brackets and sized
vectors, supplies zero-filled vectors and a few Scheme helpers, and uses
R7RS `define-record-type` in the unrelated receiver test at line 261. That
test checks for a dispatch failure from `fish`. The Chez record printer is
irrelevant to dispatch. Negative cases check exception types and unbound
names so that a missing test dependency cannot silently satisfy them.

The named module and library groups starting at lines 420, 809 and 960
become temporary R7RS libraries. Each consumer imports its dependencies in
a fresh session. This preserves export boundaries and exercises the actual
library loader. No Chez installation is required.

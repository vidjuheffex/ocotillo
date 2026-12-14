# SRFI 115 optional feature audit

This change adds a capture-aware explicit work list for optional SRE forms.
The core NFA remains unchanged for ordinary patterns. Backreference states
compare slices using the same Unicode simple folds as character sets;
repeated subexpressions retain their lexical capture slots. Ordered forks
implement greedy/lazy preference. Fixed-length look-behind is checked at
compilation, and positive assertions can supply captures.

The upstream suite and new contracts exercise mixed repetition, numbered
and named captures, distinct capture histories, zero-width matching,
Unicode case-folding, selected regions, fixed-width restrictions and
assertion capture visibility. Browser smoke exercises the same engine.

Backreferences are not guaranteed linear time; the search work list can
retain multiple histories. Nonstandard list captures are not supported
in extended patterns. The merged change passed the project CI matrix;
the tests do not constitute an exhaustive audit of all SRE combinations.

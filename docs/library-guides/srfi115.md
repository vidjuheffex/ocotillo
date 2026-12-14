# Regular expressions

The portable Thompson NFA shares the existing SRFI 14 character sets.
Unicode 17 data supplies simple case-fold equivalence classes and extended
grapheme boundaries. String indices are scalar indices; repeated searches
retain their selected bounds. Optional patterns preserve distinct capture
histories, support numbered and named backreferences, prioritize greedy
and lazy forks, and validate fixed-width look-behind. Ordinary patterns
retain the Thompson NFA. Backreferences can require substantially more
time and memory than regular matching; deeply nested patterns remain
subject to Python's recursion limit. Nonstandard list captures are not
supported in extended patterns. The three optional feature identifiers
are advertised. As in the published
examples and upstream suite, whitespace includes tab and newline (the
Unicode category description alone would exclude them). Character set
properties follow the host Unicode database; case-fold and grapheme data
are pinned to Unicode 17.0.

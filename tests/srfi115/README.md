# SRFI 115

Engine: Chibi Scheme f4e6258c44a49fb58d91386c48f7de05c0dc7fd0, lib/chibi/regexp.scm
(blob 1f411fd0e241ef0226eb6450e23e72e8a5a2febb). Copyright Alex Shinn; BSD license is retained in
ocotillo/srfi/115.LICENSE. The portable fixture comes from
the official SRFI 115 repository de51eec68752c5f64c4d470d620116eaa3bce9af, contrib/duy-nguyen/srfi/115/test.sld
(blob 75287c68ae43e6fc0da4ec68c44d6a1614b691d7). The fixture's original BSD notice is retained;
its harness is adapted to SRFI 64 and scalar string indices.

Unicode data: Unicode Character Database 17.0.0 at dab2709cbea876ec702b6cb150921e8e611e4891.
The generated interval module derives from GraphemeBreakProperty.txt
(19b13571f347af21a499eeb5ac0f27fc4602dacd), emoji-data.txt (450252c4df3fc9477f6df6635f7b4aaf61db5a0f), DerivedCoreProperties.txt
(f327784bf3956436efeb85e213fc637d7b3c0207), and CaseFolding.txt (a0b0f07fd64598e698fc7da3e55ca72077dd6071). GraphemeBreakTest.txt
(e1215547c58f959a0eec9928e1915901c168f6a9) is pinned unmodified. Unicode license is in
ocotillo/srfi/115.UNICODE-LICENSE.

The adaptation replaces old grapheme data with modern UAX #29 boundaries,
uses compact charset expressions and simple case-fold equivalence classes,
checks bounds, fixes CR/LF line assertions and ASCII-scoped sets, and
preserves the original search bounds across repeated searches. Empty
matches advance without dropping intervening text. Backreferences are not
implemented (optional in SRFI 115). The optional feature identifiers and
unconditional SRFI claim are withheld pending full CI and audit.

Additional audit contracts cover out-of-range capture fields, first matching
repeated capture names, validation of zero-count repetitions, full-region
non-greedy acceptance, and assertion options and original boundaries.
Backreferences remain intentionally unimplemented; additional optional
feature claims require their respective conformance checks.

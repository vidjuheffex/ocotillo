# Tangerine conformance audit

The final Red and Tangerine library names are present. This audit addresses
the qualifications carried by the initial SRFI 115, 144, 159 and 166 ports.

| Library | Added evidence / corrections | Remaining qualifications |
| --- | --- | --- |
| SRFI 115 | capture field checks; duplicate capture name order; zero repetitions; full-match acceptance; look-around bounds and options; existing UAX #29 suite | Backreferences are not provided; optional non-greedy and look-around identifiers are withheld pending mixed-pattern and fixed-length audits. Named character sets use host Unicode data. |
| SRFI 144 | quotient truncation before rounding; nextafter signed zero; gamma overflow sign; bignum J underflow bound; 66 independent high-precision J/Y cases | No claim of correctly rounded Bessel results for every input; large orders can be expensive. |
| SRFI 159 | legacy newline, state, color and numeric defaults; streaming wrapping; cancellation-safe file lifetime | Formatter widths depend on the host Unicode data and width policy; ordinary spaces fill remaining columns when a pad character is too wide. |
| SRFI 166 | same engine, lexical state, invalid base and ellipsis widths, wide padding, ANSI controls and numeric fitting; browser integration | Same width qualifications; SRFI 165 is not separately implemented. |

The base feature identifiers srfi-115, srfi-144, srfi-159 and srfi-166 and
regexp-unicode are enabled in this change, subject to the complete CI matrix
passing. No new claim is made for the optional regexp-backrefs,
regexp-non-greedy, regexp-look-around or fl-fast-fl+* features.

The existing SRFI 101 complexity qualification is independent of this work
and remains in place. No changes to general continuation semantics are made.
The browser smoke test includes actual Scheme evaluation of both show
interfaces, a streaming column, regex, and binary64 special functions.
The release should be cut only from a green merge of the audit changes.

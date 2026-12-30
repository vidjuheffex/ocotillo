# JavaScript target base procedures

The standalone compiler resolves all 200 procedure exports of
`(scheme base)`. Version 0.16.3 resolved 197 and 0.16.2 resolved 125.
The count excludes 38 syntax and auxiliary identifiers.
[Run the probe](../benchmarks/javascript_base.py) from the repository root
with `PYTHONPATH=. uv run python benchmarks/javascript_base.py`. It compiles
each binding as a first-class value and also measures the browser fixtures.
Availability alone does not establish behavioral conformance.

## Other deployment libraries

These libraries have separate imports and do not change the 200-procedure
base count. The counts include previously available procedures.

| Library | Procedures linked | Coverage |
| --- | ---: | --- |
| `(scheme char)` | 22 | Character properties, digits, simple and full case operations, comparisons |
| `(scheme cxr)` | 24 | Three- and four-step pair accessors |
| `(scheme complex)` | 6 | Rectangular and polar construction and components |
| `(scheme inexact)` | 12 | Elementary functions and non-finite predicates |
| `(scheme time)` | 3 | Wall and monotonic clocks |
| `(srfi 180)` | 12 | JSON, including two parameters, generators and accumulators |

See [the deployment guide](javascript-experiment.md#standard-libraries) for
Unicode and clock qualifications and [JSON](javascript-experiment.md#json)
for streaming and buffering behavior.

## Rational approximation and error predicates

`rationalize` finds the simplest fraction in a closed interval. The numeric
runtime links the continued-fraction algorithm only when the procedure is
referenced. See [rational approximation](javascript-experiment.md#rational-approximation).

`read-error?` and `file-error?` recognize distinct private Scheme condition
types. Standalone JavaScript has no datum reader or file opener yet, so
ordinary Scheme programs on this target cannot currently raise either
condition through those operations. See [error classification](javascript-experiment.md#error-classification).

## Conversions, comparisons and sequences added in 0.16.3

`assq` `assv` `boolean=?` `boolean?` `bytevector-append` `bytevector-copy!` `caar` `cadr` `cdar` `cddr` `char<=?` `char<?` `char=?` `char>=?` `char>?` `list-copy` `memq` `memv` `number->string` `string->number` `string->symbol` `string->utf8` `string-copy!` `string-fill!` `string<=?` `string<?` `string>=?` `string>?` `symbol->string` `symbol=?` `symbol?` `utf8->string` `vector-copy!` `vector-fill!`

See [numeric conversion rules](javascript-experiment.md#number-conversions).
Character and string ordering compares Unicode scalar values. Symbols use
their Scheme spelling, including punctuation. UTF-8 conversions require
`TextEncoder` and `TextDecoder`. Input retains U+FEFF and malformed UTF-8
signals an error. Copy operations take a snapshot of the source range so
overlap is safe. Searches return the original pair or list tail. The emitter
links helpers on demand. A formatter alone brings in no parser or UTF-8 codec.

## In-memory ports

[Use string and bytevector ports](javascript-experiment.md#in-memory-ports)
for synchronous I/O. Storage grows with the input or accumulated output.
The compiler links only the operations used by the program.

| Area | Procedures |
| --- | --- |
| String and bytevector ports | `get-output-bytevector` `get-output-string` `open-input-bytevector` `open-input-string` `open-output-bytevector` `open-output-string` |
| Port identity and lifetime | `binary-port?` `close-input-port` `close-output-port` `close-port` `input-port-open?` `input-port?` `output-port-open?` `output-port?` `port?` `textual-port?` |
| End of input and lookahead | `char-ready?` `eof-object` `eof-object?` `peek-char` `peek-u8` `u8-ready?` |
| Text input and output | `newline` `read-char` `read-line` `read-string` `write-char` `write-string` |
| Binary input and output | `read-bytevector` `read-bytevector!` `read-u8` `write-bytevector` `write-u8` |
| Dynamic ports and callbacks | `call-with-port` `current-error-port` `current-input-port` `current-output-port` `flush-output-port` |

## Already available in 0.16.2

`*` `+` `-` `/` `<` `<=` `=` `>` `>=` `abs` `append` `apply` `assoc` `bytevector` `bytevector-copy` `bytevector-length` `bytevector-u8-ref` `bytevector-u8-set!` `bytevector?` `call-with-current-continuation` `call-with-values` `call/cc` `car` `cdr` `ceiling` `char->integer` `char?` `complex?` `cons` `denominator` `dynamic-wind` `eq?` `equal?` `eqv?` `error` `error-object-irritants` `error-object-message` `error-object?` `even?` `exact` `exact-integer-sqrt` `exact-integer?` `exact?` `expt` `features` `floor` `floor-quotient` `floor-remainder` `floor/` `for-each` `gcd` `inexact` `inexact?` `integer->char` `integer?` `lcm` `length` `list` `list->string` `list->vector` `list-ref` `list-set!` `list-tail` `list?` `make-bytevector` `make-list` `make-parameter` `make-string` `make-vector` `map` `max` `member` `min` `modulo` `negative?` `not` `null?` `number?` `numerator` `odd?` `pair?` `positive?` `procedure?` `quotient` `raise` `raise-continuable` `rational?` `real?` `remainder` `reverse` `round` `set-car!` `set-cdr!` `square` `string` `string->list` `string->vector` `string-append` `string-copy` `string-for-each` `string-length` `string-map` `string-ref` `string-set!` `string=?` `string?` `substring` `truncate` `truncate-quotient` `truncate-remainder` `truncate/` `values` `vector` `vector->list` `vector->string` `vector-append` `vector-copy` `vector-for-each` `vector-length` `vector-map` `vector-ref` `vector-set!` `vector?` `with-exception-handler` `zero?`

# JavaScript target base procedures

The standalone compiler resolves 153 of the 200 procedure exports of
`(scheme base)` on this branch. Version 0.16.1 resolves 119. The other 38
entries are syntax or auxiliary identifiers and are outside this count.
[Run the probe](../benchmarks/javascript_base.py) from the repository root
with `PYTHONPATH=. uv run python benchmarks/javascript_base.py`. It compiles
each binding as a first-class value and also measures the browser fixtures.
Availability alone does not establish behavioral conformance.

## Newly available

`assq` `assv` `boolean=?` `boolean?` `bytevector-append` `bytevector-copy!` `caar` `cadr` `cdar` `cddr` `char<=?` `char<?` `char=?` `char>=?` `char>?` `list-copy` `memq` `memv` `number->string` `string->number` `string->symbol` `string->utf8` `string-copy!` `string-fill!` `string<=?` `string<?` `string>=?` `string>?` `symbol->string` `symbol=?` `symbol?` `utf8->string` `vector-copy!` `vector-fill!`

See [numeric conversion rules](javascript-experiment.md#number-conversions).
Character and string ordering compares Unicode scalar values. Symbols use
their Scheme spelling, including punctuation. UTF-8 conversions require
`TextEncoder` and `TextDecoder`. Input retains U+FEFF and malformed UTF-8
signals an error. Copy operations take a snapshot of the source range so
overlap is safe. Searches return the original pair or list tail. The emitter
links helpers on demand. A formatter alone brings in no parser or UTF-8 codec.

## Already available in 0.16.1

`*` `+` `-` `/` `<` `<=` `=` `>` `>=` `abs` `append` `apply` `bytevector` `bytevector-copy` `bytevector-length` `bytevector-u8-ref` `bytevector-u8-set!` `bytevector?` `call-with-current-continuation` `call-with-values` `call/cc` `car` `cdr` `ceiling` `char->integer` `char?` `complex?` `cons` `denominator` `dynamic-wind` `eq?` `equal?` `eqv?` `error` `error-object-irritants` `error-object-message` `error-object?` `even?` `exact` `exact-integer-sqrt` `exact-integer?` `exact?` `expt` `features` `floor` `floor-quotient` `floor-remainder` `floor/` `for-each` `gcd` `inexact` `inexact?` `integer->char` `integer?` `lcm` `length` `list` `list->string` `list->vector` `list-ref` `list-set!` `list-tail` `list?` `make-bytevector` `make-list` `make-parameter` `make-string` `make-vector` `map` `max` `min` `modulo` `negative?` `not` `null?` `number?` `numerator` `odd?` `pair?` `positive?` `procedure?` `quotient` `raise` `raise-continuable` `rational?` `real?` `remainder` `reverse` `round` `set-car!` `set-cdr!` `square` `string` `string->list` `string->vector` `string-append` `string-copy` `string-length` `string-ref` `string-set!` `string=?` `string?` `substring` `truncate` `truncate-quotient` `truncate-remainder` `truncate/` `values` `vector` `vector->list` `vector->string` `vector-append` `vector-copy` `vector-length` `vector-ref` `vector-set!` `vector?` `with-exception-handler` `zero?`

## Outstanding procedures

The estimates below apply to every binding in the row. Usefulness refers
to browser applications and shared libraries. Runtime cost assumes the
procedure is linked. Implement in-memory ports before adding any adapter
for an asynchronous browser stream. Reuse the dynamic control machinery for
`call-with-port` and parameter restoration. The six callback procedures in
[#193](https://github.com/vidjuheffex/ocotillo/pull/193) are independent of this change.

| Area and bindings | Usefulness | Complexity | Runtime cost and dependencies |
| --- | --- | --- | --- |
| String and bytevector ports — `get-output-bytevector` `get-output-string` `open-input-bytevector` `open-input-string` `open-output-bytevector` `open-output-string` | High | Medium | Buffers proportional to the data. Start with in-memory ports. |
| Port identity and lifetime — `binary-port?` `close-input-port` `close-output-port` `close-port` `input-port-open?` `input-port?` `output-port-open?` `output-port?` `port?` `textual-port?` | High | Low | Small tagged state and direction checks. |
| End of input and lookahead — `char-ready?` `eof-object` `eof-object?` `peek-char` `peek-u8` `u8-ready?` | High | Low | One sentinel and a buffered character or byte per input. |
| Text input and output — `newline` `read-char` `read-line` `read-string` `write-char` `write-string` | High | Medium | Code point indexing, line ending recognition and buffered writes. |
| Binary input and output — `read-bytevector` `read-bytevector!` `read-u8` `write-bytevector` `write-u8` | High | Medium | Bounds checks and byte copies. Preserve offsets on partial reads. |
| Dynamic and host ports — `call-with-port` `current-error-port` `current-input-port` `current-output-port` `flush-output-port` | Medium | High | Parameter restoration, continuation re-entry and a host stream policy. |
| Error classification — `file-error?` `read-error?` | Medium | Low | Tag actual read and file conditions when the input layer exists. |
| Numerical approximation — `rationalize` | Low | Medium | Use exact fractions and continued fractions. Share Scheme code if practical. |
| Search with an optional comparator — `assoc` `member` | High | Medium | Retain a tail and resume the comparator. Covered separately in #193. |
| Collection callbacks — `string-for-each` `string-map` `vector-for-each` `vector-map` | High | High | Retain partial results across continuation re-entry. Covered separately in #193. |

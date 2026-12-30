# R7RS-small coverage

Scope is the default persistent Python implementation of the
[corrected report](https://standards.scheme.org/corrected-r7rs/r7rs-Z-H-1.html).
The [JavaScript target](javascript-experiment.md) supports a subset. The
[parity suite](../tests/test_cps_parity.py) runs the same programs against
independent expected results wherever both targets implement the operations.
The explicit escape-only switch deliberately restricts continuations.

**How to read the tables.** A test name points to executable evidence in
[tests](../tests/). Each example exercises part of a requirement. Green tests
alone cannot certify every valid Scheme program. The last column identifies
the particular checks or limits that matter when interpreting a result.
The pinned [Chibi examples](../tests/chibi/README.md) provide a second source
of expectations across the chapters. The adapter replaces the harness and
omits one disputed hexadecimal example. There are no expected failures.

## Language and programs

| Report | Evidence | Checks and qualifications |
| --- | --- | --- |
| 1.1–1.3 Overview, conventions and errors | test_control.scm, test_numeric_runtime.py | Distinguish required signals from erroneous inputs and unspecified results. A negative index or boolean operand can be rejected as policy even when the report requires no particular diagnostic. |
| 2.1 Identifiers | test_reader.scm, test_library_identifiers.py | Escapes, vertical bars, symbols and case directives. Python names use a separate encoding. |
| 2.2 Whitespace and comments | test_reader.scm, r7rs/data.scm | Nested comments and datum comments. |
| 2.3 Other notations | test_literals.scm, test_scheme_read.scm | Quoting, dots, vectors, bytevectors and character syntax. |
| 2.4 Datum labels | test_scheme_read.scm, test_scheme_write.scm | Shared references, cycles, undefined labels and round trips. |
| 3.1–3.2 Binding and types | test_library_variables.py, test_r7rs.scm | Lexical identity, mutation, disjoint predicates and false as the only false value. |
| 3.3–3.4 Representations and storage | test_literals.scm, test_mutable_strings.py, r7rs/data.scm | Mutating a literal is an error. Some pair and vector literals still permit mutation. Portable tests mutate fresh copies and check the original. |
| 3.5 Proper tail recursion | test_tail_transfers.py, benchmarks/conformance/tails.py | Compare peak live frames across increasing depths, including recipients, apply, values, eval and rebound operators. The non-tail control should grow. |
| 4.1 Primitive expressions | test_base_syntax.scm, test_r7rs.scm | Variables, literals, calls, lambdas, conditionals, assignment and inclusion. Avoid assuming operand order. |
| 4.2.1–4.2.4 Conditionals, binding, sequencing and iteration | test_base_syntax.scm, test_tail_transfers.py | Recipient calls, local definitions, named let, multiple bindings and loop transfers. |
| 4.2.5–4.2.7 Delay, dynamic bindings and exceptions | test_r7rs.scm, test_shared_cps.py, r7rs/control.scm | Promise memoization, parameter restoration on re-entry, guard and continuable raises. |
| 4.2.8–4.2.9 Quasiquotation and case-lambda | test_r7rs.scm, test_cps_integration.py | Splicing, fixed and rest arities, capture inside clauses. |
| 4.3.1–4.3.3 Macros | test_syntax_rules.scm, test_macro_libraries.py | Keyword scope, patterns, hygiene and syntax errors. |
| 5.1–5.2 Programs and imports | test_library_imports.scm, test_build.py | Import sets, library search and generated code. |
| 5.3–5.5 Definitions | test_base_syntax.scm, test_cps_integration.py | Internal, multiple-value, syntax and record definitions. |
| 5.6 Libraries | test_cps_integration.py, test_library_variables.py | After successful publication an initializer may revisit the remaining Scheme forms with the same bindings. Import transactions and failed or replaced instances cannot be resumed. |
| 5.7 REPL | test_repl.py, test_cps_integration.py | Bindings and reusable continuations across submissions in one session. |

## Standard procedures and formal description

| Report | Evidence | Checks and qualifications |
| --- | --- | --- |
| 6.1 Equivalence | test_numeric_runtime.py, test_hashing.py, test_cps_parity.py | Identity, exactness, signed zero and cyclic pairs and vectors. Avoid relying on identity of reused immutable constants or a specific NaN identity. |
| 6.2.1–6.2.4 Numerical types | test_numeric_runtime.py, test_r7rs.scm | Integers, rationals, exact complex numbers and inexact values. Python booleans and arbitrary numeric subclasses stay outside the tower. |
| 6.2.5–6.2.7 Syntax, operations and conversions | test_scheme_read.scm, test_numeric_runtime.py, test_r7rs.scm, test_cps_parity.py, r7rs/data.scm | Signed-zero logarithms, inverse trig branch cuts, exact radix round trips on both targets. Polar and rectangular forms, radix and exactness prefixes, integer division, infinities and NaNs. Inexact range and transcendental accuracy depend on the host. |
| 6.3–6.5 Booleans, lists and symbols | test_pairs.py, test_scheme_base.scm, r7rs/data.scm | Truth, proper and cyclic lists, membership, association, equality and interning. |
| 6.6–6.7 Characters and strings | test_r7rs.scm, test_strings.scm, test_mutable_strings.py, test_cps_parity.py | Unicode Alphabetic and White_Space shared with SRFI 14, case operations, fresh storage, UTF-8 and character callbacks. |
| 6.8–6.9 Vectors and bytevectors | test_vector_fast_paths.py, test_bytevectors.scm | Bounds, mutation, contents and independent results after callback re-entry. |
| 6.10 Control | test_control.scm, test_cps_parity.py, r7rs/control.scm, r7rs/indirect.scm, test_cps_integration.py | Indirect calls through aggregates, promises and cached libraries. Escape and repeated re-entry, shortest input, multiple values, wind order, parameters and pending callbacks. A consumer accepting zero values differs from a single-value context receiving the wrong count. |
| 6.11 Exceptions | test_control.scm, test_scheme_read.scm, test_scheme_load.scm | Raised Scheme objects, continuable handlers, guard, file and read errors. Foreign exceptions can also be caught. |
| 6.12 Evaluation | test_scheme_eval.scm, test_r7rs_conformance.py | Restricted environments, macros, renamed eval via apply, return into the original caller and repeated visits. |
| 6.13.1 Ports | test_ports.scm, test_scheme_file.scm, test_r7rs_conformance.py | Normal return closes a port and forwards all values. An escape leaves it available for re-entry. Direct host reads bypass Scheme lookahead. |
| 6.13.2–6.13.3 Input and output | test_ports.scm, test_scheme_read.scm, test_scheme_write.scm, r7rs/data.scm | CR, LF and CRLF with lookahead, retrieval after closing accumulating ports, text, binary, EOF, datum labels, error predicates and representation round trips. |
| 6.14 System interface | test_scheme_load.scm, test_environment.py, test_cli.py | File effects, interaction environment, arguments and process interfaces. The fallback TAI offset requires maintenance when leap seconds change. |
| 7.1.1–7.1.7 Grammar | test_reader.scm, test_syntax_rules.scm, test_library_imports.scm | Positive and negative examples cover tokens through library declarations. Exhaustive grammar generation remains open. |
| 7.2.1–7.2.4 Formal semantics | test_shared_cps.py, test_tail_transfers.py | Operational checks on evaluation, stores and continuations. No mechanized equivalence proof. |
| 7.3 Derived forms | test_base_syntax.scm, test_control.scm | Behavioral checks of expanded syntax and tail contexts. |
| B Feature identifiers | test_javascript_cond_expand.py, test_library_imports.scm | Test target-specific identifiers and library availability separately. |

## Appendix A binding inventory

[appendix-a.txt](../tests/r7rs/appendix-a.txt) lists the standard identifiers
independently of the compiler's export tables. The [inventory test](../tests/test_r7rs_conformance.py)
checks the union of syntax and value exports for each library. Counts include
a name once per library. The additional `read-line` export from `(scheme read)`
is a legacy extension. Portable code imports it from `(scheme base)`.

| Library under scheme | Entries | Representative behavioral test |
| --- | ---: | --- |
| base | 238 | test_scheme_base.scm |
| case-lambda | 1 | test_r7rs.scm |
| char | 22 | test_strings.scm |
| complex | 6 | test_r7rs.scm |
| cxr | 24 | chibi/r7rs-tests.scm |
| eval | 2 | test_scheme_eval.scm |
| file | 10 | test_scheme_file.scm |
| inexact | 12 | test_r7rs.scm |
| lazy | 5 | test_r7rs.scm |
| load | 1 | test_scheme_load.scm |
| process-context | 5 | test_cli.py |
| read | 1 | test_scheme_read.scm |
| repl | 1 | test_scheme_eval.scm |
| time | 3 | chibi/r7rs-tests.scm |
| write | 4 | test_scheme_write.scm |
| r5rs | 222 | test_scheme_r5rs.scm |

## Reproduce

```sh
make test
uv run python tests/chibi/run.py --strict
uv run python -m unittest tests.test_r7rs_conformance tests.test_cps_parity tests.test_tail_transfers
PYTHONPATH=. uv run python benchmarks/conformance/boundaries.py
PYTHONPATH=. uv run python benchmarks/conformance/values.py
PYTHONPATH=. uv run python benchmarks/conformance/tails.py --capture
for file in tests/r7rs/*.scm; do
    guile --no-auto-compile --r7rs "$file"
    gosh -r7 "$file"
done
```

The three standalone programs require only standard libraries. Each fails
with a labeled error on a mismatch. The Python tests run both source and
generated code. The diagnostic scripts also include invalid programs and
unsupported JavaScript operations. Their output requires interpretation.

The default Scheme suite also runs [SRFI 225](../tests/test_srfi225.scm).
For each of six dictionary implementations it skips the 15 operation groups
for the other mutability contract. Those 90 skips are outside the R7RS
programs. Run the dictionary suite separately when investigating a change
in the skip count.

The [performance gates](../benchmarks/shared_cps/README.md) remain +2%
standalone, +5% mixed and +10% escape-only. Compilation uses paired
source and emission measurements, with the larger of 0.5 ms or 20% of
direct time, plus 1 ms for mixed code. Keep those comparisons separate
from the cost of programs actually capturing continuations.

A saved continuation cannot reconstruct a foreign Python activation,
change thread or task, or re-enter a finished scheduler job. Deep input
syntax can still exhaust compiler resources even though long generated
continuation chains now use bounded-indentation steps. These limits and
the other [compatibility qualifications](compatibility.md) are separate
from the availability of library names.

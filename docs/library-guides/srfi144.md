# Flonum implementation and portability

Python binary64 floats are the flonum type. Elementary functions use the
standard library; IEEE special cases are handled explicitly. Fused
multiply-add has an exact-rational fallback on Python 3.12; remquo returns
three signed quotient bits. Bessel functions use portable numerical
algorithms with no native extension. The numerical oracle tests roots,
turning points, the series/asymptotic transition, orders through 1000,
subnormals, overflow and arguments through 1e308 against 85-digit reference
values. They use a relative tolerance of 1e-10, not an exhaustive proof of
correct rounding. Very large orders comparable to their arguments can
require long recurrence evaluations. When the host provides `math.fma`,
Ocotillo uses it and advertises `fl-fast-fl+*` on any operating system or
architecture. The runtime constant and compile-time feature share the same
capability decision. This is a policy about the relative cost of Scheme
procedure calls, not a guarantee of a hardware instruction or identical
timings for every input and host library. Without `math.fma` (including
Python 3.12 and the current browser runtime), exact-rational fused
arithmetic is retained without the speed flag. The focused portability CI
measures compiled Scheme calls; see [the FMA performance tests](https://github.com/vidjuheffex/ocotillo/blob/main/tests/test_fma_performance.py).

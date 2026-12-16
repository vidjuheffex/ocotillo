# SRFI 144

Pinned official SRFI 144 commit 24596a7b2bb180d4eacbd2171ea7d89ad5327338:
- tests/scheme/flonum.sld (1800a2bcaafb7e47d850f90a34f89e2770e51c4d)
- tests/scheme/test.sld (db878bffe0fda5bc21cfaa0096d4b3e43156255d)
- srfi/144.constants.scm (6581a020e3d857b6743b4dca5a81ba8f8b6d57b1)

The fixture and its MIT copyright are retained. The test runner adapts
the upstream test-deny macro's mismatched pattern name, NaN comparisons
inside lists, the overflow-prone frexp reconstruction, and the cube
oracle's use of generic exponentiation. The cube oracle now uses two
successive generic multiplications, which preserves IEEE overflow and
the permitted intermediate rounding.

The check for `1 + expm1(1)` accepts `fl-e` or the next larger binary64
value. On macOS, adding 1 to the correctly rounded `expm1(1)` produces a
midpoint that rounds to the larger value. All 1,282 upstream checks run.
Additional contracts check `flexp-1` directly at one and near zero, signed
zero, poles, FMA cancellation, extreme quotient bits, subnormals, and
Bessel values.

The Bessel algorithm is independent of native libraries. The additional
frozen mpmath oracle covers 66 J/Y evaluations, including roots, turning
points, the series/asymptotic transition, orders through 1000, subnormals,
overflow and arguments through 1e308. Relative tolerance is 1e-10 (one
subnormal ULP at zero). This is not an exhaustive correct-rounding proof.
The large-order recurrence can take time proportional to the order.
The underflow bound avoids converting extremely large J orders to float
when the argument is sufficiently small.

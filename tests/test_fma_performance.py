"""SRFI 144 fused semantics and an informational compiled-Scheme speed probe."""
import math
import platform
import statistics
import sys
import timeit
import unittest
from unittest.mock import patch

from ocotillo.lang.module import Session
from ocotillo.runtime import flonums
from ocotillo.runtime.features import FEATURES


class FmaTests(unittest.TestCase):
    def test_feature_and_fallback(self):
        self.assertEqual("fl-fast-fl+*" in FEATURES, flonums.FL_FAST_FMA)
        # Compare both paths where native FMA is available; special IEEE
        # results are checked independently, including the sign of zero.
        cases = [
            (1e11, 1e12, 1.0),
            (1e11, 1e12, -1.0),
            (sys.float_info.max, 2.0, -sys.float_info.max),
            (sys.float_info.max, 2.0, sys.float_info.max),
            (-sys.float_info.max, 2.0, -sys.float_info.max),
            (math.ulp(0.0), 0.5, 0.0),
            (-0.0, 2.0, -0.0),
            (math.inf, 2.0, -math.inf),
            (0.0, math.inf, 0.0),
            (1.0, 1.0, -1.0),
        ]
        for args in cases:
            with self.subTest(args=args):
                got = flonums.flfma(*args)
                with patch.object(flonums, "_NATIVE_FMA", None):
                    expected = flonums.flfma(*args)
                if math.isnan(expected):
                    self.assertTrue(math.isnan(got))
                else:
                    self.assertEqual(got, expected)
                    self.assertEqual(math.copysign(1.0, got), math.copysign(1.0, expected))

    def test_compiled_scheme_speed_probe(self):
        # Both functions are compiled by Ocotillo. Measure the actual Scheme
        # procedure calls, rather than benchmarking bare Python math.fma.
        session = Session({"__name__": "fma_benchmark"})
        session.run("""
          (import (scheme base) (scheme flonum))
          (define (fused x y z) (fl+* x y z))
          (define (split x y z) (fl+ (fl* x y) z))
        """)
        fused, split = session.env["fused"], session.env["split"]
        self.assertEqual(fused(2.0, 3.0, 4.0), split(2.0, 3.0, 4.0))
        args = (1.2345, 6.789, -3.2)
        samples = [[], []]
        # Alternate measurement order to reduce warm-up and scheduling bias.
        for turn in range(7):
            for i in (range(2) if turn % 2 == 0 else reversed(range(2))):
                proc = (fused, split)[i]
                samples[i].append(timeit.timeit(lambda: proc(*args), number=30000))
        fused_time, split_time = map(statistics.median, samples)
        print(f"FMA probe: {platform.platform()} {sys.version.split()[0]} "
              f"fused/split={fused_time / split_time:.3f}; "
              f"advertised={flonums.FL_FAST_FMA}", flush=True)
        # Wall-clock assertions are intentionally not CI gates. Review the
        # reported ratio before expanding or accepting an advertised target.

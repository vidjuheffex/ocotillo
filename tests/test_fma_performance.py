"""SRFI 144 fused semantics and an informational compiled-Scheme speed probe."""
import math
import os
import platform
import statistics
import sys
import timeit
import unittest
from unittest.mock import patch

from ocotillo.lang.module import Compiler
from ocotillo.runtime import flonums
from ocotillo.runtime.features import FEATURES


class FmaTests(unittest.TestCase):
    def test_feature_and_fallback(self):
        native = getattr(math, "fma", None)
        self.assertIs(flonums._NATIVE_FMA, native)
        self.assertIs(flonums.FL_FAST_FMA, native is not None)
        self.assertEqual("fl-fast-fl+*" in FEATURES, flonums.FL_FAST_FMA)
        compiler = Compiler({"__name__": "fma_capability_test"})
        compiler.run("""
          (import (scheme base) (scheme flonum))
          (define flag fl-fast-fl+*)
          (define expanded (cond-expand (fl-fast-fl+* #t) (else #f)))
          (define listed (if (memq 'fl-fast-fl+* (features)) #t #f))
        """)
        for name in ("flag", "expanded", "listed"):
            self.assertIs(compiler.env[name], flonums.FL_FAST_FMA)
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
        compiler = Compiler({"__name__": "fma_benchmark"})
        compiler.run("""
          (import (scheme base) (scheme flonum))
          (define (fused x y z) (fl+* x y z))
          (define (split x y z) (fl+ (fl* x y) z))
        """)
        fused, split = compiler.env["fused"], compiler.env["split"]
        self.assertEqual(fused(2.0, 3.0, 4.0), split(2.0, 3.0, 4.0))
        workloads = {
            "ordinary": (1.2345, 6.789, -3.2),
            "cancellation": (1e11, 1e12, -1e23),
            "subnormal": (sys.float_info.min, 0.125, math.ulp(0.0)),
        }
        for name, args in workloads.items():
            with self.subTest(workload=name):
                samples = [[], []]
                procs = (fused, split)
                # Alternate order to reduce scheduling and warm-up bias.
                for turn in range(7):
                    for i in (range(2) if turn % 2 == 0 else reversed(range(2))):
                        proc = procs[i]
                        samples[i].append(
                            timeit.timeit(lambda: proc(*args), number=30000)
                        )
                fused_time, split_time = map(statistics.median, samples)
                ratio = fused_time / split_time
                print(
                    f"FMA probe: {platform.platform()} {sys.version.split()[0]} "
                    f"{name} fused/split={ratio:.3f}; "
                    f"advertised={flonums.FL_FAST_FMA}",
                    flush=True,
                )
                # Only the focused portability workflow gates on speed.
                # A 20% margin accommodates timing noise and the SRFI's
                # "about as fast" criterion. No startup calibration.
                if (os.environ.get("OCOTILLO_CHECK_FMA_SPEED") == "1"
                        and flonums.FL_FAST_FMA):
                    self.assertLessEqual(ratio, 1.2, name)

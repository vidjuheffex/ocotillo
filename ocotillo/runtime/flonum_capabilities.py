"""Shared host capability for SRFI 144's fused multiply-add.

The native math operation is the fast path relative to two separate Scheme
flonum procedure calls. This does not require a particular CPU instruction,
operating system, or architecture. Keep the decision stable at compile time;
cross-platform timing tests validate the policy outside of imports.
"""
import math

NATIVE_FMA = getattr(math, "fma", None)
FL_FAST_FMA = NATIVE_FMA is not None

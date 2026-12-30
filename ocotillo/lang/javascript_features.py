"""The standalone JavaScript target's compile-time capability view.

Do not inherit the Python runtime's OS, architecture or library features.
A target-independent ES module does not know its eventual host environment.
"""

from ocotillo import __version__

# The standalone target implements a subset of R7RS and several partial
# libraries. Do not advertise conformance or completed SRFIs from the host.
FEATURES = (
    "ocotillo", f"ocotillo-{__version__}", "javascript",
    "ieee-float", "ratios", "exact-complex", "srfi-180",
)
STANDARD_LIBRARIES = frozenset((
    ("scheme", "base"), ("scheme", "char"), ("scheme", "complex"),
    ("scheme", "cxr"), ("scheme", "time"),
    ("scheme", "inexact"), ("scheme", "lazy"), ("scheme", "case__lambda"),
    ("srfi", 211, "identifier__syntax"),
))
FFI_LIBRARY = ("ocotillo", "javascript")
FUTURE_LIBRARIES = frozenset((("srfi", 290), ("ocotillo", "futures")))
FETCH_LIBRARIES = frozenset((("srfi", 291), ("ocotillo", "fetch")))
JSON_LIBRARY = ("srfi", 180)
BUILTIN_LIBRARIES = (STANDARD_LIBRARIES | FUTURE_LIBRARIES | FETCH_LIBRARIES
                     | {FFI_LIBRARY, JSON_LIBRARY})

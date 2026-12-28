"""R7RS feature identifiers for `features` and `cond-expand`."""

from __future__ import annotations

import os
import platform
import sys

from ocotillo import __version__
from ocotillo.runtime.flonum_capabilities import FL_FAST_FMA

_IMPLEMENTATION = (
    "r7rs",
    "exact-closed",
    "exact-complex",
    "ieee-float",
    "full-unicode",
    "ratios",
    "ocotillo",
    f"ocotillo-{__version__}",
    "python",
    "regexp-backrefs",
    "regexp-non-greedy",
    "regexp-look-around",
)

_SRFIS = tuple(f"srfi-{n}" for n in (
    1, 2, 5, 8, 13, 14, 18, 19, 26, 27, 28, 31, 37, 39, 41, 48, 61, 64, 69, 101, 111, 112, 113, 115,
    116, 117, 121, 124, 125, 127, 128, 132, 133, 134, 135, 139, 141, 143, 144, 145, 146, 151,
    152, 156, 158, 159, 160, 166, 170, 171, 175, 177, 180, 188, 189, 190, 192, 193, 194, 195,
    196, 197, 210, 211, 212, 213, 214, 215, 217, 219, 222, 224, 225, 227, 232, 233, 234, 235,
    239, 250, 272, 275,
))


def _platform_features():
    found = ["posix" if os.name == "posix" else "windows"]
    system = platform.system().lower()
    if system == "darwin":
        found += ["darwin", "macosx", "unix"]
    elif system == "linux":
        found += ["linux", "unix"]
    elif system:
        found.append(system)
    machine = platform.machine().lower().replace("_", "-")
    if machine in {"amd64", "x86-64"}:
        machine = "x86-64"
    if machine:
        found.append(machine)
    found.append(f"{sys.byteorder}-endian")
    return found


_FMA_FEATURES = ("fl-fast-fl+*",) if FL_FAST_FMA else ()
FEATURES = tuple(dict.fromkeys((*_IMPLEMENTATION, *_SRFIS, "regexp-unicode", *_FMA_FEATURES, *_platform_features())))


def feature_q(name):
    return name in FEATURES


def library_available_q(spec):
    from ocotillo.lang.module import library_available

    return library_available(spec)


def features():
    from ocotillo.runtime.pairs import py_to_list

    from ocotillo.runtime.symbols import string_to_symbol

    return py_to_list([string_to_symbol(name) for name in FEATURES])

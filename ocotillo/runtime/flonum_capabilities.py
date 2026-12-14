"""Conservative, stable target capability for SRFI 144's fast FMA flag.

Do not calibrate wall-clock timings during imports or macro expansion.
Advertise only the native Linux x86-64 CPython hardware-FMA target covered
by the speed probe. Other platforms retain the fused operation but not its
optional performance claim.
"""
import math
from pathlib import Path
import platform
import sys


def _fast_fma():
    if (
        not hasattr(math, "fma")
        or sys.implementation.name != "cpython"
        or sys.platform != "linux"
        or platform.machine().lower() not in ("x86_64", "amd64")
    ):
        return False
    try:
        cpuinfo = Path("/proc/cpuinfo").read_text(encoding="utf-8")
    except OSError:
        return False
    flags = [
        line.partition(":")[2].split()
        for line in cpuinfo.splitlines()
        if line.partition(":")[0].strip() == "flags"
    ]
    return bool(flags) and all("fma" in row for row in flags)


FL_FAST_FMA = _fast_fma()

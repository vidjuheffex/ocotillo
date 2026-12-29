"""Time a capturing library in fresh sessions, with the base library already cached."""

from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import process_time_ns
from unittest.mock import patch

from ocotillo import Session


def compare(samples=48):
    with TemporaryDirectory() as root, patch.dict("os.environ", {"OCOTILLO_BUILD_DIR": root}):
        path = Path(root) / "control.sld"
        path.write_text("""
            (define-library (control)
              (import (scheme base))
              (export take resume)
              (begin (define saved #f)
                     (define (take)
                       (call/cc (lambda (k) (set! saved k) 0)))
                     (define (resume n) (saved n))))""", encoding="utf8")
        times = {False: [], True: []}
        for i in range(samples + 4):
            for warm in (False, True):
                if not warm:
                    (Path(root) / ".manifest/control.json").unlink(missing_ok=True)
                session = Session(library_path=[root])
                start = process_time_ns()
                session.eval("(import (control))")
                elapsed = process_time_ns() - start
                assert session.eval("(+ 2 (take))") == 2
                assert session.eval("(resume 40)") == 42
                assert session.eval("(resume 5)") == 7
                if i >= 4:
                    times[warm].append(elapsed / 1e6)
        print("cold_ms", round(median(times[False]), 4), "repeat_ms", round(median(times[True]), 4))


if __name__ == "__main__":
    compare()

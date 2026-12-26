"""Stage the historical SSAX-SXML regression programs for an R7RS runner."""

import argparse
import hashlib
import io
import tarfile
from pathlib import Path

SHA256 = "935edf5f83d32554c179ffd96a9fea31aae99999966a86cbf518dd101cda4e2e"
SUITES = ("vsxpathlib", "vsxpath-ext", "vtxpath", "vcontext", "vddo", "vmodif")

# Replace the Gambit define-macro harness and unconditional success banners.
HARNESS = """(import (scheme base) (scheme cxr) (scheme char) (scheme write)
        (scheme process-context) (srfi 64) (ssax private output)
        (sxml sxpathlib) (sxml sxpath-ext) (sxml sxml-tools) (sxml txpath)
        (sxml sxpath) (sxml xpath-context--xlink) (sxml ddo-axes)
        (sxml ddo-txpath) (sxml modif))
(test-begin "{name}")
(define runner (test-runner-current))
(define-syntax xtest-assert
  (syntax-rules ()
    ((_ expected selector args ...) (test-equal expected (selector args ...)))))
(define-syntax sxp:run-test
  (syntax-rules ()
    ((_ selector node expected) (test-equal expected (selector node)))))
(define-syntax vcntxt:run-test
  (syntax-rules ()
    ((_ selector node expected) (test-equal expected (selector node)))))
"""
END = """(test-end "{name}")
(exit (zero? (test-runner-fail-count runner)))
"""


def prepare(archive: Path, destination: Path) -> None:
    """Convert the six pinned test bodies without unpacking other files.

    Args:
        archive: Original ssax-sxml-gambit-060529.tgz distribution.
        destination: Directory for the standalone Scheme programs.
    """
    data = archive.read_bytes()
    if hashlib.sha256(data).hexdigest() != SHA256:
        raise ValueError("Expected the original ssax-sxml-gambit-060529.tgz")
    destination.mkdir(parents=True, exist_ok=True)
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as source:
        for name in SUITES:
            with source.extractfile(f"ssax-sxml/sxml-tools/tests/{name}.scm") as file:
                body = file.read().decode("utf-8")
            body = "\n".join(
                line for line in body.splitlines()
                if not line.startswith(("(include ", "(cout nl "))
            )
            # Match the WAK node-test symbols in a case-sensitive reader.
            body = body.replace("*text*", "*TEXT*").replace("*any*", "*ANY*")
            program = HARNESS.format(name=name) + body + "\n" + END.format(name=name)
            (destination / f"{name}.scm").write_text(program, encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    prepare(args.archive, args.destination)

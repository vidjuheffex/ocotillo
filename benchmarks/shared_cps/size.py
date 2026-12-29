"""Compare emitted Walk West world modules from two clean build directories."""

import argparse
from pathlib import Path


def sizes(root):
    files = {p.name: p.stat().st_size for p in root.glob("world*.py")}
    if not files or not all(files.values()):
        raise ValueError(f"missing or empty world modules in {root}")
    return files


def compare(baseline, candidate):
    before, after = sizes(baseline), sizes(candidate)
    if before.keys() != after.keys():
        raise ValueError(f"unmatched modules: {sorted(before.keys() ^ after.keys())}")
    direct, persistent = sum(before.values()), sum(after.values())
    print(f"{len(before)} modules, {direct} -> {persistent} bytes ({persistent/direct:.4f}x)")
    return persistent * 4 > direct * 7


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline", type=Path)
    parser.add_argument("candidate", type=Path)
    args = parser.parse_args()
    raise SystemExit(compare(args.baseline, args.candidate))

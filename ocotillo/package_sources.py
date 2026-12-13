"""Declarative Scheme source roots advertised by installed distributions.

Entry points in ocotillo.library_sources contain dotted directory names,
not references to Python objects. Inspect filesystem metadata directly:
neither package imports nor custom metadata/path finders are needed.
"""

from __future__ import annotations

import configparser
import os
import re
import sys
from pathlib import Path

GROUP = "ocotillo.library_sources"
MAX_METADATA = 256 * 1024


def _entry_points(path):
    """Read bounded entry-point metadata, ignoring unreadable/malformed files."""
    try:
        if not path.is_file():
            return ()
        with path.open(encoding="utf-8") as stream:
            text = stream.read(MAX_METADATA + 1)
        if len(text) > MAX_METADATA:
            return ()
        config = configparser.ConfigParser(
            interpolation=None, delimiters=("=",), strict=True,
        )
        config.optionxform = str
        config.read_string(text)
        if not config.has_section(GROUP):
            return ()
        # Defaults are not declarations in this group.
        if config.defaults():
            return ()
        return tuple(config.items(GROUP))
    except (OSError, UnicodeError, configparser.Error):
        return ()


def _distribution_name(name):
    # Wheel .dist-info names normalize the distribution component. The
    # version follows the final hyphen; choose the first matching distribution
    # on sys.path, just as installed entry-point discovery does.
    stem = name.removesuffix(".dist-info")
    return re.sub(r"[-_.]+", "-", stem.rpartition("-")[0] or stem).lower()


def source_directories(*, watch=None, paths=None):
    """Return installed, distribution-relative directories in stable order.

    Track search roots and metadata candidates even when absent. An install,
    uninstall, changed entry point or newly created advertised directory
    must invalidate existing editor snapshots. No executable provider is
    consulted, including for malformed or missing directories.
    """
    def stamp(path):
        if watch is not None:
            watch(path)

    roots = set()
    distributions = set()
    found = []
    for item in sys.path if paths is None else paths:
        if not isinstance(item, str):
            continue
        try:
            original = Path(item or ".").absolute()
            root = original.resolve()
        except (OSError, RuntimeError, ValueError):
            continue
        stamp(original)
        if root in roots:
            continue
        roots.add(root)
        if original != root:
            stamp(root)
        if not root.is_dir():
            continue
        try:
            with os.scandir(root) as entries:
                metadata_dirs = sorted(
                    Path(entry.path) for entry in entries
                    if entry.name.endswith(".dist-info") and entry.is_dir()
                )
        except (OSError, RuntimeError, ValueError):
            continue
        for metadata in metadata_dirs:
            distribution = _distribution_name(metadata.name)
            if distribution in distributions:
                continue
            distributions.add(distribution)
            stamp(metadata)
            entry_points = metadata / "entry_points.txt"
            stamp(entry_points)
            for name, value in _entry_points(entry_points):
                parts = value.split(".")
                if not name or len(parts) > 32 or not all(part.isidentifier() for part in parts):
                    continue
                directory = root.joinpath(*parts)
                # Record intermediate names as well as the final target so
                # moving/replacing a symlink cannot preserve a stale answer.
                current = root
                for part in parts:
                    current /= part
                    stamp(current)
                try:
                    target = directory.resolve()
                    if not target.is_relative_to(root) or not target.is_dir():
                        continue
                except (OSError, RuntimeError, ValueError):
                    continue
                if target != directory:
                    stamp(target)
                found.append((name, value, str(root), target))
    return tuple(dict.fromkeys(directory for _, _, _, directory in sorted(found)))

"""Declarative Scheme source roots advertised by installed distributions.

Entry points in ocotillo.library_sources contain dotted directory names,
not references to Python objects. Inspect filesystem metadata directly:
neither package imports nor custom metadata/path finders are needed.
"""

from __future__ import annotations

import configparser
import json
import os
import re
import sys
from pathlib import Path
from urllib.parse import unquote, urlsplit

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


def _editable_root(file):
    """Read the local checkout of an editable distribution without importing it."""
    try:
        if not file.is_file() or file.stat().st_size > MAX_METADATA:
            return None
        data = json.loads(file.read_text(encoding="utf-8"))
        if data["dir_info"]["editable"] is not True or not isinstance(data["url"], str):
            return None
        url = urlsplit(data["url"])
        if url.scheme != "file" or url.netloc not in ("", "localhost"):
            return None
        path = unquote(url.path)
        if os.name == "nt" and path.startswith("/"):
            path = path[1:]
        checkout = Path(path)
        if checkout.is_absolute():
            return checkout.resolve()
    except (OSError, ValueError, KeyError, TypeError, RuntimeError, RecursionError):
        pass
    return None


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
            entries = _entry_points(entry_points)
            if not entries:
                continue
            direct = metadata / "direct_url.json"
            stamp(direct)
            checkout = _editable_root(direct)
            for name, value in entries:
                parts = value.split(".")
                if not name or len(parts) > 32 or not all(part.isidentifier() for part in parts):
                    continue
                # Editable wheels commonly install a .pth for the source
                # tree. Only accept declared paths within that checkout.
                base = root
                if checkout is not None:
                    for candidate in (checkout / "src", checkout):
                        stamp(candidate)
                        stamp(candidate.joinpath(*parts))
                        if candidate.joinpath(*parts).is_dir():
                            base = candidate
                            break
                directory = base.joinpath(*parts)
                # Record intermediate names as well as the final target so
                # moving/replacing a symlink cannot preserve a stale answer.
                current = base
                for part in parts:
                    current /= part
                    stamp(current)
                try:
                    target = directory.resolve()
                    boundary = root if base == root else checkout
                    if not target.is_relative_to(boundary) or not target.is_dir():
                        continue
                except (OSError, RuntimeError, ValueError):
                    continue
                if target != directory:
                    stamp(target)
                found.append((name, value, str(root), target))
    return tuple(dict.fromkeys(directory for _, _, _, directory in sorted(found)))

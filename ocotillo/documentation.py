"""Generate a reference from Scheme library exports and Scribble comments."""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

from ocotillo import libraries
from ocotillo.lang.read import SourceReader
from ocotillo.runtime.control_runtime import SchemeError
from ocotillo.runtime.pairs import Pair, scheme_list


def located_forms(text, fold_case):
    """Pair unexpanded Scheme forms with a lookup for their opening line.

    Scheme's read discards the positions needed to associate comments.
    Keeping the reader here also preserves Ocotillo's lexical conventions.
    """
    reader = SourceReader(str(text), fold_case=fold_case)

    def line(form):
        return reader.location(form)[0]

    return Pair(scheme_list(*reader), line)


def scribble():
    """Return the installed Scheme API in the active library environment."""
    return libraries.load(("ocotillo", "scribble")).__scheme_exports__


def source_records(path, *, fold_case=False, active=()):
    """Yield (file, record) pairs, expanding relative includes in source order."""
    path = path.resolve()
    if path in active:
        raise ValueError(f"circular documentation include: {path}")
    try:
        rows = scribble()["documentation-source"](path.read_text(encoding="utf-8"), fold_case)
    except (SyntaxError, SchemeError, ValueError, TypeError) as exc:
        raise ValueError(f"{path}: {exc}") from exc
    for row in rows:
        if row.car.name == "include":
            _, filename, fold = row
            yield from source_records(path.parent / str(filename), fold_case=fold,
                                      active=(*active, path))
        else:
            yield path, row


def inventories(sources):
    """Read library files as data, preserving separate declaration scopes."""
    files = set()
    for path in sources:
        if not path.exists():
            raise FileNotFoundError(path)
        paths = sorted(path.rglob("*.sld")) if path.is_dir() else [path]
        for candidate in paths:
            file = candidate.resolve()
            if file in files:
                continue
            files.add(file)
            rows = []
            for _, row in source_records(file):
                if row.car.name == "library":
                    if rows:
                        yield scheme_list(*rows)
                    rows = [row]
                elif rows:
                    rows.append(row)
            if rows:
                yield scheme_list(*rows)


def generate(sources, output, backend):
    """Render all requested libraries before touching the destination."""
    formats = {".md": "markdown", ".markdown": "markdown", ".html": "html", ".xml": "xml"}
    if output.is_dir() or not output.suffix:
        backend = backend or "markdown"
        extension = "md" if backend == "markdown" else backend
        output = output / f"index.{extension}"
    else:
        inferred = formats.get(output.suffix.lower())
        if not inferred or backend and inferred != backend:
            raise ValueError("use a directory or a file extension matching the format")
        backend = inferred
    api = scribble()
    inputs = list(inventories(sources))
    if not inputs:
        raise ValueError("no Scheme libraries found")
    tree = api["documentation-reference"](scheme_list(*inputs))
    text = str(api["documentation->" + backend](tree))
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(text.rstrip() + "\n", encoding="utf-8")


def main(argv):
    """Generate an offline API reference with bundled libraries only."""
    parser = argparse.ArgumentParser(prog="ocotillo docs", description=__doc__)
    parser.add_argument("--source", "-s", type=Path, action="append", required=True,
                        help="library file or directory of .sld files (repeatable)")
    parser.add_argument("--output", "-o", type=Path, required=True,
                        help="destination file or directory for an index page")
    parser.add_argument("--format", choices=("markdown", "html", "xml"),
                        help="defaults to the output extension or Markdown for directories")
    args = parser.parse_args(argv)
    with TemporaryDirectory(prefix="ocotillo-docs-") as cache:
        libraries.configure(library_path=[], package_path=[], build_dir=Path(cache), prebuilt=None)
        try:
            generate(args.source, args.output, args.format)
        except (OSError, SyntaxError, ValueError, TypeError, SchemeError) as exc:
            parser.error(str(exc))
    return 0

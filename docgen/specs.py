"""Read API descriptions from the pinned Scheme standards snapshots."""

import hashlib
import json
import re
from pathlib import Path
from typing import NamedTuple
from zipfile import ZipFile

SOURCES = Path(__file__).with_name("sources")
REPORT_ARCHIVE = SOURCES / "r7rs.zip"
REPORT = "https://standards.scheme.org/corrected-r7rs/"
SMALL = frozenset(
    "base case-lambda char complex cxr eval file inexact lazy load "
    "process-context r5rs read repl time write".split()
)
LARGE = {
    "box": 111, "comparator": 128, "list": 1, "list-queue": 117,
    "sort": 132, "vector": 133, "bitwise": 151, "division": 141, "fixnum": 143, "regex": 115, "flonum": 144, "mapping": 146, "show": 159,
    "lseq": 127, "stream": 41, "ilist": 116, "rlist": 101, "ideque": 134, "ephemeron": 124,
    "generator": 158, "charset": 14, "text": 135, "hash-table": 125, "set": 113,
}


class Srfi(NamedTuple):
    """Short display name and optional R7RS-large docket for a bundled family."""

    name: str
    docket: str | None = None


# Follow the compatibility matrix, including the original Red generators
# and the SRFIs that supply Ocotillo's Yellow features.
SRFIS = {
    1: Srfi("Lists", "Red"),
    2: Srfi("AND-LET*: Conditional Bindings"),
    5: Srfi("Extended let"),
    8: Srfi("Receiving Multiple Values", "Yellow"),
    13: Srfi("String libraries"),
    14: Srfi("Character Sets", "Red"),
    18: Srfi("Multithreading"),
    19: Srfi("Time Data Types and Procedures"),
    26: Srfi("Partial Application with cut and cute", "Yellow"),
    27: Srfi("Random Bits"),
    28: Srfi("Basic Format Strings"),
    31: Srfi("Recursion with rec", "Yellow"),
    37: Srfi("Argument Processing"),
    39: Srfi("Parameter Objects"),
    41: Srfi("Streams", "Red"),
    48: Srfi("Intermediate Format Strings"),
    61: Srfi("Generalized cond", "Yellow"),
    64: Srfi("Test Suites"),
    69: Srfi("Basic Hash Tables"),
    101: Srfi("Random-Access Lists", "Red"),
    111: Srfi("Boxes", "Red"),
    112: Srfi("Environment Inquiry"),
    113: Srfi("Sets and Bags", "Red"),
    115: Srfi("Regular Expressions", "Tangerine"),
    116: Srfi("Immutable Lists", "Red"),
    117: Srfi("List Queues", "Red"),
    121: Srfi("Generators", "Red"),
    124: Srfi("Ephemerons", "Red"),
    125: Srfi("Intermediate Hash Tables", "Red"),
    127: Srfi("Lazy Sequences", "Red"),
    128: Srfi("Comparators", "Red"),
    132: Srfi("Sorting", "Red"),
    133: Srfi("Vectors", "Red"),
    134: Srfi("Immutable Deques", "Red"),
    135: Srfi("Immutable Texts", "Red"),
    139: Srfi("Syntax Parameters", "Yellow"),
    141: Srfi("Integer Division", "Tangerine"),
    143: Srfi("Fixnums", "Tangerine"),
    144: Srfi("Flonums", "Tangerine"),
    145: Srfi("Assumptions"),
    146: Srfi("Mappings", "Tangerine"),
    151: Srfi("Bitwise Operations", "Tangerine"),
    152: Srfi("Strings"),
    156: Srfi("Predicate Combiners"),
    158: Srfi("Generators and Accumulators", "Tangerine"),
    159: Srfi("Combinator Formatting", "Tangerine"),
    160: Srfi("Homogeneous Numeric Vectors", "Tangerine"),
    166: Srfi("Monadic Formatting"),
    170: Srfi("POSIX API"),
    171: Srfi("Transducers"),
    175: Srfi("ASCII"),
    177: Srfi("Keyword Arguments"),
    180: Srfi("JSON"),
    188: Srfi("Splicing Syntax Bindings", "Yellow"),
    189: Srfi("Maybe and Either"),
    190: Srfi("Coroutine Generators"),
    192: Srfi("Port Positioning"),
    193: Srfi("Command Line"),
    194: Srfi("Random Data Generators"),
    195: Srfi("Multiple-Value Boxes", "Yellow"),
    196: Srfi("Range Objects"),
    197: Srfi("Pipeline Operators"),
    210: Srfi("Multiple Values", "Yellow"),
    211: Srfi("Macro Libraries", "Yellow"),
    212: Srfi("Identifier Aliases", "Yellow"),
    213: Srfi("Identifier Properties", "Yellow"),
    214: Srfi("Flexvectors"),
    215: Srfi("Central Log Exchange"),
    217: Srfi("Integer Sets"),
    219: Srfi("Higher-Order Definitions", "Yellow"),
    222: Srfi("Compound Objects"),
    224: Srfi("Integer Mappings"),
    225: Srfi("Dictionaries"),
    227: Srfi("Optional Arguments"),
    232: Srfi("Flexible Curried Procedures"),
    233: Srfi("INI Files"),
    234: Srfi("Topological Sorting"),
    235: Srfi("Combinators"),
    239: Srfi("Destructuring Lists"),
    250: Srfi("Insertion-Ordered Hash Tables"),
    272: Srfi("Pretty Printing"),
    275: Srfi("URIs, IRIs, and Paths"),
    290: Srfi("Futures"),
    291: Srfi("Fetch-style HTTP client"),
}


def git_blob_hash(data):
    return hashlib.sha1(f"blob {len(data)}\0".encode() + data).hexdigest()


def verify_sources():
    manifest = json.loads((SOURCES / "sources.json").read_text(encoding="utf-8"))
    expected = {item["file"] for item in manifest["sources"] if item["file"].startswith("r7rs/")}
    with ZipFile(REPORT_ARCHIVE) as archive:
        if sorted(archive.namelist()) != sorted(expected):
            raise ValueError("R7RS archive entries differ from the pinned source manifest")
        for item in manifest["sources"]:
            name = item["file"]
            data = archive.read(name) if name in expected else (SOURCES / name).read_bytes()
            if git_blob_hash(data) != item["git_blob"]:
                raise ValueError(f"Documentation source hash mismatch: {name}")


def report_text(name, archive=REPORT_ARCHIVE):
    # Read the pinned bytes directly; no extraction directory or network access.
    with ZipFile(archive) as report:
        return report.read("r7rs/" + name).decode("utf-8")


def braced(text, start):
    while start < len(text) and text[start].isspace():
        start += 1
    if text[start] != "{":
        raise ValueError(f"Expected TeX group at {start}")
    depth = 1
    index = start + 1
    while index < len(text):
        char = text[index]
        if char == "\\" and index + 1 < len(text) and text[index + 1] in "{}%":
            index += 2
            continue
        if char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return text[start + 1:index], index + 1
        index += 1
    raise ValueError("Unclosed TeX group")


def tex_text(text):
    """Render common inline commands; omit unfamiliar TeX rather than guess."""
    text = re.sub(r"(?<!\\)%[^\n]*", "", text)
    text = re.sub(
        r"\\(vari|varii|variii|hyperi|hyperii|hyperiii)\{([^{}]+)\}",
        lambda m: m[2] + str({"vari": 1, "varii": 2, "variii": 3,
                             "hyperi": 1, "hyperii": 2, "hyperiii": 3}[m[1]]),
        text,
    )
    text = re.sub(r"\\(?:var|hyper|ide|texttt|emph)\{([^{}]+)\}", r"\1", text)
    text = re.sub(r"\{\\(?:cf|it|em|tt)\s+([^{}]+)\}", r"\1", text)
    text = re.sub(r"\\(?:mainindex|index|mainschindex|schindex)\{[^{}]*\}", "", text)
    for before, after in (
        (r"\dotsfoo", "..."), (r"\schtrue", "#t"), (r"\schfalse", "#f"),
        (r"\sharpsign", "#"), (r"\#", "#"), (r"\%", "%"),
        (r"\ ", " "), ("{}", ""), ("~", " "),
        (chr(96) * 2, '"'), ("''", '"'),
    ):
        text = text.replace(before, after)
    if any(ch in text for ch in "\\{}$"):
        return None
    return " ".join(text.split())


def r7rs_entries(archive=REPORT_ARCHIVE):
    result = {}
    for file in ("procs.tex", "expr.tex", "prog.tex"):
        text = report_text(file, archive)
        for match in re.finditer(r"\\begin\{entry\}", text):
            header, after = braced(text, match.end())
            end = text.index(r"\end{entry}", after)
            paragraph = re.split(r"\n\s*\n", text[after:end].strip(), maxsplit=1)[0]
            description = tex_text(paragraph)
            for proto in re.finditer(r"\\(proto|rproto|vproto)\b", header):
                name, cursor = braced(header, proto.end())
                if proto[1] == "vproto":
                    signature = name
                else:
                    args, _ = braced(header, cursor)
                    rendered = tex_text(args)
                    signature = None if rendered is None else f"({name}{' ' + rendered if rendered else ''})"
                entry = result.setdefault(name, {"signatures": [], "description": description})
                if signature and signature not in entry["signatures"]:
                    entry["signatures"].append(signature)
                if not entry["description"]:
                    entry["description"] = description
    return result


def load_specs():
    return {"r7rs": r7rs_entries()}


def standard(library):
    if library[0] == "srfi":
        return library[1], f"https://srfi.schemers.org/srfi-{library[1]}/"
    if library[0] != "scheme":
        return None, None
    name = library[1]
    if len(library) == 2 and name in SMALL:
        return "r7rs", REPORT
    if name == "vector" and len(library) > 2:
        return 160, "https://srfi.schemers.org/srfi-160/"
    if name == "bytevector":
        return None, "https://www.r6rs.org/"
    if name in LARGE:
        number = LARGE[name]
        return number, f"https://srfi.schemers.org/srfi-{number}/"
    return None, None


def report_permission(archive=REPORT_ARCHIVE):
    report = report_text("intro.tex", archive)
    permission = re.search(r"We intend this report.*?as\s+necessary\.", report, re.S)
    if not permission:
        raise ValueError("Missing R7RS permission notice")
    return permission[0]


def credits():
    result = [
        ("R7RS", "Alex Shinn, John Cowan and Arthur A. Gleckler (editors).\n\n"
         + report_permission()),
    ]
    result.append(("Chibi Scribble", (SOURCES.parents[1] / "ocotillo" / "chibi" / "COPYING").read_text(encoding="utf-8")))
    return result

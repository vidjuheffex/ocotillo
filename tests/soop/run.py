"""Run the pinned Chez SOOP cases in source order. See README.md."""

from hashlib import sha256
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from ocotillo import libraries
from ocotillo.lang.module import Compiler, main_module
from ocotillo.lang.read import SourceReader
from ocotillo.names import demunge_symbol
from ocotillo.runtime.pairs import list_to_py
from ocotillo.runtime.printer import write_string

SOURCE = Path(__file__).with_name("oop.ms")
DIGEST = "e39514a6a90e49704ee61468fe5f7dbf52d72a72a87f986e67fd876f83d80593"
OMIT = {178, 188, 298, 321, 359, 369, 379, 389}
SYNTAX_ERRORS = {
    118, 202, 214, 223, 232, 241, 269, 442, 448, 472, 476, 1074, 1079, 1106,
    1111, 1115, 1127, 1132, 1138, 1173, 1185,
}
TYPE_ERRORS = {35, 37, 44, 46, 48, 257, 259, 261, 589, 591, 623, 625, 627, 629}
PRELUDE = """
(import (scheme base) (scheme write) (scheme cxr) (ocotillo classes)
        (srfi 211 syntax-case) (srfi 211 identifier-syntax))
(define (void) (if #f #t))
(define (sub1 n) (- n 1))
(define (add1 n) (+ n 1))
(define (zero-vector n) (make-vector n 0))
"""


def read_cases():
    raw = SOURCE.read_bytes()
    if sha256(raw).hexdigest() != DIGEST:
        raise ValueError("Review SOOP source line mappings before updating the pin")
    source = raw.decode().replace("(mat oop", "").rstrip()[:-1]
    source = source.replace("[", "(").replace("]", ")")
    source = source.replace("(import (oop))", "").replace("(import (only scheme list))", "")
    # Preserve line numbers for diagnostics and the exception expectations.
    lines = source.splitlines()
    lines[262:266] = ["(define-record-type frob (make-frob) frob?)", "", "", ""]
    source = "\n".join(lines).replace("(make-vector", "(zero-vector")
    source = re.sub(r"#{[^}]*}", "ignored-gensym", source)
    # Chez repeats the last element of a short vector with a declared size.
    def expand_vector(match):
        items = match[1].split()
        items.extend([items[-1]] * (74 - len(items)))
        return "#(" + " ".join(items) + ")"

    source = re.sub(r"#74\(([0-9 ]+)\)", expand_vector, source.replace("#4(", "#("))
    reader = SourceReader(source, str(SOURCE))
    return [(reader.location(form)[0], form) for form in reader]


def module_case(line, form, root, setup):
    # Two independent groups reuse the names test-1, test-2, etc.
    prefix = "iface" if line >= 960 else "cls"
    compiler = Compiler()
    compiler.run(PRELUDE)
    compiler.evaluate(setup)
    if form.car.name == "begin":
        for declaration in list_to_py(form)[0][1:-1]:
            kind, name, exports, *body = list_to_py(declaration)[0]
            if kind.name == "library":
                name = name.car
                exports = exports.cdr
                body = body[1:]  # replace Chez imports
            imports = []
            while body[0].car.name == "import":
                imports.append(f"({prefix}{body.pop(0).cdr.car.name})")
            library = prefix + name.name
            (root / f"{library}.sld").write_text(f"""
                (define-library ({library})
                  (export {' '.join(map(write_string, list_to_py(exports)[0]))})
                  (import (scheme base) (ocotillo classes) {' '.join(imports)})
                  (begin {' '.join(map(write_string, body))}))
            """, encoding="utf8")
            compiler.run(f"(import ({library}))")
        return True
    expression = write_string(form.cdr.car if line == 437 else form)
    match = re.search(r"\(import (\(L1\)|test-\d)\)", expression)
    name = match[1].strip("()")
    compiler.run(f"(import ({prefix}{name}))")
    expression = expression.replace(match.group(), "")
    if line == 437:
        expression = f"(class? {expression})"
    return compiler.evaluate(next(iter(SourceReader(expression, str(SOURCE)))))


def check(compiler, line, form):
    if line == 337:
        return compiler.evaluate(form) is False
    if line == 1216:
        value = compiler.evaluate(form.cdr.car)
        return type(value) is int and value == 0
    if getattr(form.car, "name", None) != "error?":
        return compiler.evaluate(form) is True
    error = SyntaxError if line in SYNTAX_ERRORS else TypeError if line in TYPE_ERRORS else NameError
    try:
        compiler.evaluate(form.cdr.car)
    except error as exc:
        if error is NameError:
            if line in {1142, 1147, 1161, 1165, 1169}:
                expected = "unbound"
            elif line in {50, 52, 2559}:
                expected = form.cdr.car.car.name
            else:
                expected = {
                    481: "blast-x-set!", 1151: "j", 1205: "ingnacious", 2015: "oop-x1",
                }.get(line, getattr(form.cdr.car, "name", None))
            return demunge_symbol(exc.name) == expected
        if line == 261:
            return "fish: no applicable method" in str(exc)
        return True
    return False


def run(root):
    libraries.configure(library_path=[root], build_dir=root / "build")
    cases = read_cases()
    compiler = Compiler(main_module().__dict__, filename=str(SOURCE))
    compiler.run(PRELUDE)
    passed = 0
    for line, form in cases:
        if line in OMIT:
            continue
        try:
            if 420 <= line <= 437 or 809 <= line <= 857 or 960 <= line <= 1047:
                value = module_case(line, form, root, cases[0][1])
                ok = value is True
            else:
                ok = check(compiler, line, form)
        except Exception as exc:
            raise RuntimeError(f"oop.ms:{line}") from exc
        if not ok:
            raise AssertionError(f"oop.ms:{line} unexpected result")
        if line not in {17, 337, 437, 1216}:
            passed += 1
    assert passed == 230
    print(f"SOOP: {passed} passed, 3 deliberate differences verified, {len(OMIT)} omitted")


if __name__ == "__main__":
    with TemporaryDirectory() as directory:
        run(Path(directory))

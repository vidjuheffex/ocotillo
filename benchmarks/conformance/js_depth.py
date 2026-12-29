"""Instrument the emitted arity sites of Scheme functions in Node, on a copy only."""

import subprocess

from ocotillo.lang.javascript import compile_expression


CASES = {
    "ordinary": "(loop (- n 1))",
    "apply": "(apply loop (list (- n 1)))",
    "receiver": "(call/cc (lambda (k) (loop (- n 1))))",
    "consumer": "(call-with-values (lambda () (- n 1)) loop)",
    "cond": "(cond ((- n 1) => loop))",
    "case": "(case (- n 1) ((0) => loop) (else => loop))",
    "control": "(+ 1 (loop (- n 1)))",
}


def measure(name, body, size):
    source = f"(define (loop n) (if (= n 0) 0 {body})) (loop {size})"
    target = "$arity(arguments.length-"
    emitted = compile_expression(source)
    if target not in emitted:
        raise AssertionError("Compiler changed, update instrumentation")
    instrumented = emitted.replace(target, "sample(); " + target)
    script = (
        r"""
        Error.stackTraceLimit = Infinity;
        let peak = 0, calls = 0;
        function sample() {
            calls++;
            if (calls <= 4 || !(calls & (calls - 1))) {
                peak = Math.max(peak, new Error().stack.split("\n").length - 1);
            }
        }
    """
        + f"""
        const result = {instrumented};
        if (result !== {size if name == "control" else 0}n || calls < {size + 1})
            throw Error('unexpected result or missing samples');
        console.log(peak);
    """
    )
    return subprocess.check_output(
        ["node", "-e", script], text=True, timeout=15
    ).strip()


if __name__ == "__main__":
    for key, expression in CASES.items():
        sizes = (8, 64, 512) if key == "control" else (8, 64, 512, 4096)
        try:
            print(key, *(measure(key, expression, n) for n in sizes), flush=True)
        except NotImplementedError as exc:
            print(key, exc)

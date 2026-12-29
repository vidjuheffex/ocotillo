"""Compare named-loop dispatch with direct regions off and fold loops on."""

import dis
import platform
import sys
from statistics import median
from time import perf_counter_ns
from types import CodeType

from benchmarks.shared_cps.compare import COLD
from ocotillo.lang.python_cps import compile_module


def workload(test):
    return f"""
        (define visits 0)
        (define saved #f)
        (define (work i)
          (set! visits (+ visits 1))
          (if {test} (call/cc (lambda (k) (set! saved k) i)) i))
        (define (run)
          (let loop ((i 0) (total 0))
            (if (= i 500) total (loop (+ i 1) (+ total (work i))))))
    """


def count_functions(run):
    """Count actual MAKE_FUNCTION executions in run and its nested code only."""
    monitor = sys.monitoring
    tool = next(i for i in range(6) if monitor.get_tool(i) is None)
    created = 0
    codes = []

    def instruction(code, offset):
        nonlocal created
        if code.co_code[offset] == dis.opmap["MAKE_FUNCTION"]:
            created += 1

    def watch(code):
        codes.append(code)
        monitor.set_local_events(tool, code, monitor.events.INSTRUCTION)
        for child in code.co_consts:
            if isinstance(child, CodeType):
                watch(child)

    monitor.use_tool_id(tool, "outer-loop benchmark")
    try:
        monitor.register_callback(tool, monitor.events.INSTRUCTION, instruction)
        watch(run.start.__code__)
        run()
    finally:
        for code in codes:
            monitor.set_local_events(tool, code, 0)
        monitor.register_callback(tool, monitor.events.INSTRUCTION, None)
        monitor.free_tool_id(tool)
    return created


def compare(label, source, last_capture):
    envs = [compile_module(source, regions=False, outer=flag)[0] for flag in (False, True)]
    expected = 39000 if last_capture is None else sum(range(500))
    samples = [[], []]
    calls = 8
    for i in range(36):
        for j in (i % 2, 1 - i % 2):
            env = envs[j]
            run = env["run"]
            before = env.get("visits", 0)
            start = perf_counter_ns()
            for _ in range(calls):
                result = run()
            elapsed = perf_counter_ns() - start
            if result != expected:
                raise AssertionError(result)
            if last_capture is None:
                if env["saved"] is not False:
                    raise AssertionError("unexpected capture")
            else:
                if env["visits"] != before + calls * 500:
                    raise AssertionError("incorrect visit count")
                resume = env["saved"]
                for value in (-5, 3):
                    before = env["visits"]
                    if resume(value) != expected - last_capture + value:
                        raise AssertionError("incorrect resumption")
                    if env["visits"] != before + 499 - last_capture:
                        raise AssertionError("incorrect suffix")
            if i >= 4:
                samples[j].append(elapsed / calls / 1000)
    ratio = median(b / a for a, b in zip(*samples, strict=True))
    created = [count_functions(env["run"]) for env in envs]
    print(label, *(round(median(group), 3) for group in samples), round(ratio, 4), *created)


if __name__ == "__main__":
    print(platform.python_version(), platform.machine())
    print("case baseline_us outer_us paired_ratio baseline_functions outer_functions")
    compare("cold", COLD, None)
    compare("middle", workload("(= i 250)"), 250)
    compare("every", workload("(>= i 0)"), 499)

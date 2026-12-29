"""Compare compact CPS with and without recursive loop formation."""

import platform
import tracemalloc
from statistics import median
from time import perf_counter_ns

from benchmarks.shared_cps.compare import COLD, RECURSIVE_CAPTURE
from ocotillo.lang.python_cps import compile_module


def variants(source):
    envs = []
    for enabled in (False, True):
        env, routes = compile_module(source, regions=False, loops=enabled, outer=False)
        if any(env[key].direct is not None for key in routes):
            raise AssertionError("direct path enabled")
        envs.append(env)
    return envs


def compare(envs, name, args, expected, calls, visits=0):
    samples = [[], []]
    for i in range(28):
        for j in (i % 2, 1 - i % 2):
            env = envs[j]
            fn = env[name]
            before = env.get("visits", 0)
            start = perf_counter_ns()
            for _ in range(calls):
                result = fn(*args)
            elapsed = perf_counter_ns() - start
            if result != expected or env.get("visits", 0) != before + visits * calls:
                raise AssertionError((name, result, env.get("visits")))
            if i >= 4:
                samples[j].append(elapsed / calls / 1000)
    ratio = median(b / a for a, b in zip(*samples, strict=True))
    print(name, *(round(median(group), 3) for group in samples), round(ratio, 4))


def storage(depth):
    # Run after timings. Retain the actual saved continuation while measuring.
    for enabled, env in zip((False, True), variants(RECURSIVE_CAPTURE), strict=True):
        tracemalloc.start()
        try:
            result = env["walk"](depth)
            live, peak = tracemalloc.get_traced_memory()
        finally:
            tracemalloc.stop()
        if result != depth * (depth + 1) // 2 + 1 or env["saved"](7) != result + 6:
            raise AssertionError("bad deep capture")
        print("bytes", depth, enabled, live, peak)


def main():
    print(platform.python_version(), platform.machine())
    print("operation compact_us loop_us paired_ratio")
    cold = variants(COLD)
    compare(cold, "run", (), 39000, 6)
    if any(env["saved"] is not False for env in cold):
        raise AssertionError("unexpected capture")
    for depth in (12, 100):
        print("depth", depth)
        envs = variants(RECURSIVE_CAPTURE)
        total = depth * (depth + 1) // 2
        compare(envs, "walk", (depth,), total + 1, 200, depth + 1)
        compare(envs, "saved", (7,), total + 7, 500)
    print("unit depth loops retained peak")
    storage(10000)


if __name__ == "__main__":
    main()

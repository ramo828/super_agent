from __future__ import annotations

import random
from collections.abc import Callable, Iterable, Sequence


def seeded_inputs(generator: Callable[[random.Random], object], *, seed: int = 20240601, count: int = 500) -> list[object]:
    rng = random.Random(seed)
    return [generator(rng) for _ in range(count)]


def differential_check(
    candidate: Callable[[object], object],
    oracle: Callable[[object], object],
    inputs: Iterable[object],
) -> tuple[bool, object | None, object | None]:
    for value in inputs:
        actual = candidate(value)
        expected = oracle(value)
        if actual != expected:
            return False, value, {"actual": actual, "expected": expected}
    return True, None, None


def shrink_int_list(values: Sequence[int]) -> list[int]:
    """Small deterministic shrink: remove elements greedily to help locate a minimal counterexample."""
    result = list(values)
    index = 0
    while index < len(result):
        trial = result[:index] + result[index + 1:]
        if trial != result:
            result = trial
        else:
            index += 1
    return result

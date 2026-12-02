from __future__ import annotations

import math
import time
from collections.abc import Callable


def complexity_table() -> dict[str, str]:
    return {
        "12": "üstel/permütasyon",
        "25": "meet-in-the-middle/bitmask",
        "500": "O(N^3)",
        "5000": "O(N^2)",
        "200000": "O(N log N)",
        "10000000": "O(N)",
    }


def empirical_complexity(function: Callable[[object], object], sizes: list[int], generator: Callable[[int], object]) -> dict:
    elapsed = []
    peak_memory = []
    for size in sizes:
        value = generator(size)
        start = time.perf_counter()
        function(value)
        elapsed.append(time.perf_counter() - start)
    if len(sizes) < 2:
        return {"sizes": sizes, "seconds": elapsed, "empirical_exponent": None}
    exponents = []
    for index in range(1, len(sizes)):
        if elapsed[index - 1] > 0 and elapsed[index] > 0:
            exponents.append(
                math.log(elapsed[index] / elapsed[index - 1]) /
                math.log(sizes[index] / sizes[index - 1])
            )
    return {
        "sizes": sizes,
        "seconds": elapsed,
        "peak_memory_bytes": peak_memory,
        "empirical_exponent": round(sum(exponents) / len(exponents), 3) if exponents else None,
    }

from __future__ import annotations

from bisect import bisect_left


def brute_force_lis(values: list[int]) -> int:
    """Unambiguous brute-force LIS oracle for small inputs."""
    best = 0
    n = len(values)
    for mask in range(1, 1 << n):
        selected = [values[i] for i in range(n) if mask & (1 << i)]
        if all(selected[i] < selected[i + 1] for i in range(len(selected) - 1)):
            best = max(best, len(selected))
    return best


def lis_upper_bound(values: list[int]) -> int:
    tails: list[int] = []
    for value in values:
        pos = bisect_left(tails, value)
        if pos == len(tails):
            tails.append(value)
        else:
            tails[pos] = value
    return len(tails)


def edit_distance_with_operations(source: str, target: str) -> tuple[int, list[str]]:
    n, m = len(source), len(target)
    dp = [[0] * (m + 1) for _ in range(n + 1)]
    for i in range(n + 1):
        dp[i][0] = i
    for j in range(m + 1):
        dp[0][j] = j
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            dp[i][j] = dp[i - 1][j - 1] if source[i - 1] == target[j - 1] else 1 + min(
                dp[i - 1][j], dp[i][j - 1], dp[i - 1][j - 1]
            )
    operations = []
    i, j = n, m
    while i or j:
        if i and j and source[i - 1] == target[j - 1]:
            i -= 1
            j -= 1
        elif i and j and dp[i][j] == dp[i - 1][j - 1] + 1:
            operations.append(f"degistir:{i - 1}:{source[i - 1]}->{target[j - 1]}")
            i -= 1
            j -= 1
        elif i and dp[i][j] == dp[i - 1][j] + 1:
            operations.append(f"sil:{i - 1}:{source[i - 1]}")
            i -= 1
        else:
            operations.append(f"ekle:{j - 1}:{target[j - 1]}")
            j -= 1
    operations.reverse()
    return dp[n][m], operations

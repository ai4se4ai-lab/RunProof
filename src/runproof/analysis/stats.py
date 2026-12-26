"""Small, documented statistics."""

from __future__ import annotations

import math
from collections.abc import Sequence


def nearest_rank(values: Sequence[int], percent: int) -> int | None:
    """The sorted value at one-based index ceil(percent/100 * n). None for an empty sample."""
    if not values:
        return None
    index = -(-percent * len(values) // 100)  # integer ceiling, free of rounding error
    return sorted(values)[max(1, index) - 1]


def median(values: Sequence[int]) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    middle = len(ordered) // 2
    if len(ordered) % 2:
        return float(ordered[middle])
    return math.fsum((ordered[middle - 1], ordered[middle])) / 2

from __future__ import annotations

import math


def nice_length(target: float) -> float:
    """Largest 1-2-5 value (..., 0.5, 1, 2, 5, 10, 20, 50, ...) not above target."""
    if target <= 0 or not math.isfinite(target):
        return 0.0
    base = 10.0 ** math.floor(math.log10(target))
    for factor in (5, 2, 1):
        if factor * base <= target * (1 + 1e-9):
            return factor * base
    return base

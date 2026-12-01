"""The statistics the write-up needs: an interval for a rate, and a paired bootstrap.

D-009 settles the approach: Wilson intervals for rates, and a bootstrap resampled by instance
for differences between conditions, because several rollouts of one instance are correlated
and the instance is the unit that repeats across conditions.
"""

from __future__ import annotations

import math
import random

Z95 = 1.959963984540054  # the two-sided 95% normal quantile


def wilson(passed: int, total: int, z: float = Z95) -> tuple[float, float, float]:
    """A rate and its Wilson score interval: (rate, low, high).

    Wilson rather than the textbook normal interval because these counts are small and the
    rates sit near 0 and 1, where the normal interval runs past them and is far too narrow.
    """
    if total <= 0:
        return (0.0, 0.0, 1.0)
    if not 0 <= passed <= total:
        raise ValueError(f"{passed} passes out of {total}")
    rate = passed / total
    denominator = 1 + z**2 / total
    middle = rate + z**2 / (2 * total)
    spread = z * math.sqrt(rate * (1 - rate) / total + z**2 / (4 * total**2))
    low = max(0.0, (middle - spread) / denominator)
    high = min(1.0, (middle + spread) / denominator)
    # At 0 of n and n of n, rounding can put a bound a hair past the estimate. An interval
    # that does not contain its own estimate would read as a mistake in a figure.
    return (rate, min(low, rate), max(high, rate))


def format_rate(passed: int, total: int) -> str:
    """'45% [31, 60] (18/40)', the shape every rate in the write-up takes."""
    rate, low, high = wilson(passed, total)
    return f"{rate:.0%} [{low:.0%}, {high:.0%}] ({passed}/{total})"


def paired_bootstrap(
    pairs: list[tuple[float, float]], draws: int = 10_000, seed: int = 0
) -> tuple[float, float, float]:
    """The mean difference (second minus first) and its interval, resampling by instance.

    `pairs` holds one (before, after) per instance, each already averaged over that
    instance's rollouts, so correlated rollouts cannot inflate the sample size.
    """
    if not pairs:
        return (0.0, 0.0, 0.0)
    observed = sum(after - before for before, after in pairs) / len(pairs)
    rng = random.Random(seed)
    means = []
    for _ in range(draws):
        sample = [pairs[rng.randrange(len(pairs))] for _ in pairs]
        means.append(sum(after - before for before, after in sample) / len(sample))
    means.sort()
    low = means[int(0.025 * (draws - 1))]
    high = means[int(0.975 * (draws - 1))]
    return (observed, low, high)

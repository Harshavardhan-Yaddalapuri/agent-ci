import math

from agent_ci.types import GateResult

Z_95 = 1.959963984540054


def wilson_interval(successes: int, n: int, z: float = Z_95) -> tuple[float, float]:
    if n <= 0:
        return (0.0, 1.0)
    proportion = successes / n
    z2 = z * z
    denom = 1 + z2 / n
    center = (proportion + z2 / (2 * n)) / denom
    margin = (z / denom) * math.sqrt(proportion * (1 - proportion) / n + z2 / (4 * n * n))
    return (max(0.0, center - margin), min(1.0, center + margin))


def newcombe_interval(successes_a: int, n_a: int, successes_b: int, n_b: int, z: float = Z_95):
    if n_a <= 0 or n_b <= 0:
        return (0.0, -1.0, 1.0)
    rate_a = successes_a / n_a
    rate_b = successes_b / n_b
    low_a, high_a = wilson_interval(successes_a, n_a, z)
    low_b, high_b = wilson_interval(successes_b, n_b, z)
    diff = rate_a - rate_b
    low = diff - math.sqrt((rate_a - low_a) ** 2 + (high_b - rate_b) ** 2)
    high = diff + math.sqrt((high_a - rate_a) ** 2 + (rate_b - low_b) ** 2)
    return (diff, low, high)


def gate_from_counts(
    baseline_ref: str,
    candidate_ref: str,
    candidate_successes: int,
    candidate_n: int,
    baseline_successes: int,
    baseline_n: int,
) -> GateResult:
    diff, low, high = newcombe_interval(
        candidate_successes,
        candidate_n,
        baseline_successes,
        baseline_n,
    )
    verdict = "regression" if high < 0 else "pass"
    return GateResult(baseline_ref, candidate_ref, diff, low, high, verdict)

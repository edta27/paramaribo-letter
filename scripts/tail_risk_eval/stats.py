"""Stdlib statistics used by the evaluation harness."""

from __future__ import annotations

import math
import random
from typing import Sequence

from forecast_intelligence.common import norm_cdf, norm_ppf, percentile, stdev


def mean(values: Sequence[float]) -> float | None:
    if not values:
        return None
    return sum(values) / len(values)


def log_returns_from_closes(closes: Sequence[float]) -> list[float]:
    out = [0.0]
    for i in range(1, len(closes)):
        out.append(math.log(closes[i] / closes[i - 1]))
    return out


def sample_stdev(values: Sequence[float]) -> float | None:
    return stdev(values)


def empirical_quantile(values: Sequence[float], q: float) -> float | None:
    clean = sorted(v for v in values if v is not None and math.isfinite(v))
    if not clean:
        return None
    return percentile(clean, q)


def pinball(realized: float, predicted: float, q: float) -> float:
    delta = realized - predicted
    return q * delta if delta >= 0 else (q - 1.0) * delta


def wilson_interval(k: int, n: int, z: float = 1.96) -> tuple[float, float] | None:
    if n <= 0:
        return None
    phat = k / n
    denom = 1 + z * z / n
    centre = (phat + z * z / (2 * n)) / denom
    half = z * math.sqrt(phat * (1 - phat) / n + z * z / (4 * n * n)) / denom
    return max(0.0, centre - half), min(1.0, centre + half)


def brier(p: float, outcome: int) -> float:
    return (p - outcome) ** 2


def block_bootstrap_mean(values: Sequence[float], block: int, draws: int, seed: int) -> dict:
    n = len(values)
    if n == 0:
        return {"n": 0, "mean": None, "ci95": None}
    mu = sum(values) / n
    if n < block * 2:
        return {"n": n, "mean": mu, "ci95": None, "reason": "too few points for block bootstrap"}
    rng = random.Random(seed)
    estimates = []
    for _ in range(draws):
        sample = []
        while len(sample) < n:
            start = rng.randrange(0, n - block + 1)
            sample.extend(values[start:start + block])
        sample = sample[:n]
        estimates.append(sum(sample) / n)
    estimates.sort()
    lo = estimates[int(0.025 * draws)]
    hi = estimates[min(draws - 1, int(0.975 * draws))]
    return {"n": n, "mean": mu, "ci95": [lo, hi], "block": block, "draws": draws}


def student_t_ppf(p: float, df: float) -> float:
    """Inverse CDF of Student-t by bisection on a numerically integrated PDF."""
    if not 0.0 < p < 1.0:
        raise ValueError("p must be in (0, 1)")
    if df <= 0:
        raise ValueError("df must be positive")
    lo, hi = -50.0, 50.0
    for _ in range(80):
        mid = 0.5 * (lo + hi)
        if student_t_cdf(mid, df) < p:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


def student_t_pdf(x: float, df: float) -> float:
    return math.exp(math.lgamma((df + 1) / 2) - math.lgamma(df / 2)) / math.sqrt(df * math.pi) * (
        1 + x * x / df
    ) ** (-(df + 1) / 2)


def student_t_cdf(x: float, df: float) -> float:
    if x == 0:
        return 0.5
    # Composite Simpson integration from 0 to |x|.
    n = 400
    a, b = 0.0, abs(x)
    h = (b - a) / n
    acc = student_t_pdf(a, df) + student_t_pdf(b, df)
    for i in range(1, n):
        acc += student_t_pdf(a + i * h, df) * (4 if i % 2 else 2)
    mass = acc * h / 3.0
    return 0.5 + mass if x > 0 else 0.5 - mass


def gbm_min_cdf(log_level: float, sigma: float, horizon_days: float, mu: float = 0.0) -> float:
    """P(minimum log-price <= log_level) for BM with drift mu. log_level is relative to spot."""
    if log_level >= 0:
        return 1.0
    if sigma <= 0 or horizon_days <= 0:
        return 0.0
    sT = sigma * math.sqrt(horizon_days)
    first = norm_cdf((log_level - mu * horizon_days) / sT)
    expo = 2.0 * mu * log_level / (sigma * sigma)
    second = math.exp(expo) * norm_cdf((log_level + mu * horizon_days) / sT) if expo < 50 else 1.0
    return min(1.0, first + second)


def gbm_min_quantile(spot: float, sigma: float, horizon_days: float, q: float, mu: float = 0.0) -> float:
    """q-quantile of the continuous minimum of lognormal GBM.

    Default mu=0 is zero log-return drift, matching live FI-LN-1.
    The published weekly-low audit uses zero expected price growth, mu=-sigma^2/2.
    """
    if q <= 0 or q >= 1:
        raise ValueError("q must be in (0, 1)")
    if mu == 0.0:
        z = norm_ppf(q / 2.0)
        return spot * math.exp(sigma * math.sqrt(horizon_days) * z)
    lo, hi = -12.0, 0.0
    for _ in range(80):
        mid = 0.5 * (lo + hi)
        if gbm_min_cdf(mid, sigma, horizon_days, mu) < q:
            lo = mid
        else:
            hi = mid
    return spot * math.exp(0.5 * (lo + hi))


def gbm_touch_prob(spot: float, level: float, sigma: float, horizon_days: float, mu: float = 0.0) -> float:
    if level >= spot:
        return 1.0
    return gbm_min_cdf(math.log(level / spot), sigma, horizon_days, mu)


def zero_price_growth_drift(sigma: float) -> float:
    """Log drift that makes E[S_T] = S_0."""
    return -0.5 * sigma * sigma


def scaled_student_t_quantile(df: float, q: float) -> float:
    """Quantile of a unit-variance Student-t."""
    raw = student_t_ppf(q, df)
    scale = math.sqrt(df / (df - 2.0)) if df > 2 else 1.0
    return raw / scale

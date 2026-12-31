"""Shared helpers: paths, time handling, safe numbers, statistics and hashing."""

from __future__ import annotations

import bisect
import hashlib
import json
import math
import re
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable, Sequence

from . import MODEL_VERSION

ROOT = Path(__file__).resolve().parents[2]
PUBLIC = ROOT / "public"
RESEARCH = ROOT / "research"
FI_DIR = RESEARCH / "forecast-intelligence"
DATA_DIR = FI_DIR / "data"
LEDGER_PATH = FI_DIR / "ledger.jsonl"
ASSETS_PATH = FI_DIR / "assets.json"
HYPOTHESES_PATH = FI_DIR / "prior-hypotheses.json"
INSTITUTIONS_PATH = FI_DIR / "institutional-research.json"
OUTPUT_PATH = PUBLIC / "forecast-intelligence.json"
PUBLIC_LEDGER_PATH = PUBLIC / "forecast-ledger.json"

__all__ = [
    "MODEL_VERSION", "ROOT", "PUBLIC", "RESEARCH", "FI_DIR", "DATA_DIR", "LEDGER_PATH",
    "ASSETS_PATH", "HYPOTHESES_PATH", "INSTITUTIONS_PATH", "OUTPUT_PATH", "PUBLIC_LEDGER_PATH",
    "Observation", "utcnow", "parse_time", "parse_day", "iso", "finite", "canonical_json",
    "sha256_hex", "read_js_assignment", "mean", "stdev", "percentile", "percentile_rank",
    "norm_cdf", "norm_ppf", "pearson", "log_returns", "round_sig", "iso_week_id",
]


@dataclass
class Observation:
    """One traceable piece of evidence.

    kind is one of: observation (a measured value from a source), derived (computed by an
    engine from observations listed in derived_from), interpretation (a conclusion that must
    cite observations) or hypothesis (a registered idea that is never counted as evidence).
    """

    id: str
    metric: str
    label: str
    value: float | None
    unit: str
    source_id: str
    observed_at: str | None
    retrieved_at: str | None = None
    kind: str = "observation"
    cadence: str = "daily_trading"
    derived_from: list[str] = field(default_factory=list)
    family: str | None = None
    note: str | None = None
    url: str | None = None
    required: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


def parse_time(value: Any) -> datetime | None:
    """Parse ISO dates and datetimes into aware UTC datetimes. Dates map to 00:00 UTC."""
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    if isinstance(value, date):
        return datetime(value.year, value.month, value.day, tzinfo=timezone.utc)
    text = str(value).strip()
    try:
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
            day = date.fromisoformat(text)
            return datetime(day.year, day.month, day.day, tzinfo=timezone.utc)
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def parse_day(value: Any) -> date | None:
    parsed = parse_time(value)
    return parsed.astimezone(timezone.utc).date() if parsed else None


def iso(value: datetime | date | None) -> str | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.astimezone(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    return value.isoformat()


def finite(value: Any) -> float | None:
    """Return a finite float or None. Never converts missing data into zero."""
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def canonical_json(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


def sha256_hex(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def read_js_assignment(path: Path) -> dict[str, Any] | None:
    """Read `window.NAME = {...};` files written by the existing Emily scripts."""
    if not path.exists():
        return None
    text = path.read_text(encoding="utf-8")
    start = text.find("{")
    end = text.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        return json.loads(text[start:end + 1])
    except json.JSONDecodeError:
        return None


def mean(values: Iterable[float]) -> float | None:
    items = [v for v in values if v is not None]
    return sum(items) / len(items) if items else None


def stdev(values: Sequence[float]) -> float | None:
    items = [v for v in values if v is not None]
    if len(items) < 2:
        return None
    m = sum(items) / len(items)
    return math.sqrt(sum((v - m) ** 2 for v in items) / (len(items) - 1))


def percentile(sorted_values: Sequence[float], q: float) -> float | None:
    """Linear-interpolation percentile of an already sorted sequence (q in [0, 1])."""
    n = len(sorted_values)
    if n == 0:
        return None
    if n == 1:
        return float(sorted_values[0])
    q = min(1.0, max(0.0, q))
    pos = q * (n - 1)
    lo = int(math.floor(pos))
    hi = min(n - 1, lo + 1)
    frac = pos - lo
    return float(sorted_values[lo] + (sorted_values[hi] - sorted_values[lo]) * frac)


def percentile_rank(values: Sequence[float], x: float) -> float | None:
    """Share (0-100) of values at or below x."""
    items = sorted(v for v in values if v is not None)
    if not items:
        return None
    return bisect.bisect_right(items, x) / len(items) * 100.0


def norm_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def norm_ppf(p: float) -> float:
    """Inverse standard normal CDF (Acklam's rational approximation, |error| < 1.2e-9)."""
    if not 0.0 < p < 1.0:
        if p == 0.0:
            return -math.inf
        if p == 1.0:
            return math.inf
        raise ValueError("p must be in [0, 1]")
    a = [-3.969683028665376e+01, 2.209460984245205e+02, -2.759285104469687e+02,
         1.383577518672690e+02, -3.066479806614716e+01, 2.506628277459239e+00]
    b = [-5.447609879822406e+01, 1.615858368580409e+02, -1.556989798598866e+02,
         6.680131188771972e+01, -1.328068155288572e+01]
    c = [-7.784894002430293e-03, -3.223964580411365e-01, -2.400758277161838e+00,
         -2.549732539343734e+00, 4.374664141464968e+00, 2.938163982698783e+00]
    d = [7.784695709041462e-03, 3.224671290700398e-01, 2.445134137142996e+00,
         3.754408661907416e+00]
    plow = 0.02425
    if p < plow:
        q = math.sqrt(-2 * math.log(p))
        return (((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / \
               ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1)
    if p > 1 - plow:
        q = math.sqrt(-2 * math.log(1 - p))
        return -(((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / \
                ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1)
    q = p - 0.5
    r = q * q
    return (((((a[0] * r + a[1]) * r + a[2]) * r + a[3]) * r + a[4]) * r + a[5]) * q / \
           (((((b[0] * r + b[1]) * r + b[2]) * r + b[3]) * r + b[4]) * r + 1)


def pearson(xs: Sequence[float], ys: Sequence[float]) -> float | None:
    n = min(len(xs), len(ys))
    if n < 3:
        return None
    mx = sum(xs[:n]) / n
    my = sum(ys[:n]) / n
    sxx = sum((x - mx) ** 2 for x in xs[:n])
    syy = sum((y - my) ** 2 for y in ys[:n])
    if sxx <= 0 or syy <= 0:
        return None
    sxy = sum((xs[i] - mx) * (ys[i] - my) for i in range(n))
    return sxy / math.sqrt(sxx * syy)


def log_returns(prices: Sequence[float]) -> list[float]:
    return [math.log(prices[i] / prices[i - 1]) for i in range(1, len(prices)) if prices[i] > 0 and prices[i - 1] > 0]


def round_sig(value: float | None, digits: int = 4) -> float | None:
    if value is None or value == 0 or not math.isfinite(value):
        return value
    return round(value, -int(math.floor(math.log10(abs(value)))) + (digits - 1))


def iso_week_id(moment: datetime) -> str:
    year, week, _ = moment.astimezone(timezone.utc).isocalendar()
    return f"{year}W{week:02d}"


def days_between(a: date, b: date) -> int:
    return (b - a).days


def add_days(day: date, n: int) -> date:
    return day + timedelta(days=n)

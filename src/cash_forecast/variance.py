"""Forecast vs actual for the weeks that have passed since a prior snapshot.

* A prior snapshot is the JSON written by ``cash-forecast run --format json``.
* Actuals are cash lines: ``date, category, direction, amount`` (direction is optional
  when the category appears in the snapshot).
* A week is elapsed when its last day is on or before ``through``. By default ``through``
  is the last day of the week that holds the latest actual line, so actuals are assumed
  complete for that week; pass ``through`` to leave out a partial week.
* Variance = actual - forecast. MAPE for a category = mean of |actual - forecast| / |actual|
  over elapsed weeks whose actual is not zero. Weeks with a zero actual are skipped and
  counted, because a percentage error against zero is undefined. WAPE
  (sum |A - F| / sum |A|) is shown next to it as a steadier summary.
"""

from __future__ import annotations

import csv
import json
from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from pathlib import Path

from .dates import parse_date
from .inputs import InputError
from .money import cents, to_decimal

ZERO = Decimal(0)


@dataclass(frozen=True)
class ActualLine:
    date: date
    category: str
    direction: str
    amount: Decimal


@dataclass
class CategoryVariance:
    category: str
    direction: str
    forecast: list[Decimal]
    actual: list[Decimal]
    mape: Decimal | None
    wape: Decimal | None
    zero_actual_weeks: int

    @property
    def variance(self) -> list[Decimal]:
        return [a - f for a, f in zip(self.actual, self.forecast, strict=True)]

    @property
    def total_forecast(self) -> Decimal:
        return sum(self.forecast, ZERO)

    @property
    def total_actual(self) -> Decimal:
        return sum(self.actual, ZERO)


@dataclass
class VarianceReport:
    prior_as_of: date
    through: date
    scenario: str
    weeks: list[dict]  # elapsed week dicts from the snapshot
    categories: list[CategoryVariance]
    net_forecast: list[Decimal]
    net_actual: list[Decimal]
    net_mape: Decimal | None
    unmatched: int  # actual lines dated outside the snapshot's weeks


def mape(forecast: list[Decimal], actual: list[Decimal]) -> tuple[Decimal | None, int]:
    """Mean absolute percentage error in percent, skipping zero actuals. Returns (mape, zero weeks)."""
    terms, zeros = [], 0
    for f, a in zip(forecast, actual, strict=True):
        if a == 0:
            zeros += 1
            continue
        terms.append(abs(a - f) / abs(a))
    if not terms:
        return None, zeros
    return (sum(terms, ZERO) / len(terms) * 100).quantize(Decimal("0.1")), zeros


def wape(forecast: list[Decimal], actual: list[Decimal]) -> Decimal | None:
    den = sum((abs(a) for a in actual), ZERO)
    if den == 0:
        return None
    num = sum((abs(a - f) for f, a in zip(forecast, actual, strict=True)), ZERO)
    return (num / den * 100).quantize(Decimal("0.1"))


def load_snapshot(path: str | Path) -> dict:
    p = Path(path)
    try:
        snap = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise InputError(f"{p.name}: cannot read snapshot ({exc})") from exc
    if snap.get("tool") != "cash-forecast" or "scenarios" not in snap:
        raise InputError(f"{p.name}: not a cash-forecast JSON snapshot")
    return snap


def load_actuals(path: str | Path) -> list[ActualLine]:
    p = Path(path)
    out = []
    with p.open(newline="", encoding="utf-8-sig") as fh:
        reader = csv.DictReader(fh)
        cols = [c.strip() for c in reader.fieldnames or []]
        for c in ("date", "category", "amount"):
            if c not in cols:
                raise InputError(f"{p.name}: missing column {c}")
        for i, row in enumerate(reader, 2):
            r = {(k or "").strip(): (v or "").strip() for k, v in row.items()}
            if not any(r.values()):
                continue
            try:
                direction = (r.get("direction") or "").lower()
                if direction not in ("", "in", "out"):
                    raise ValueError(f"direction must be in or out, got {direction!r}")
                out.append(ActualLine(parse_date(r["date"]), r["category"], direction, to_decimal(r["amount"])))
            except ValueError as exc:
                raise InputError(f"{p.name} row {i}: {exc}") from exc
    return out


def compare(snapshot: dict, actuals: list[ActualLine], through: date | None = None,
            scenario: str = "base") -> VarianceReport:
    if scenario not in snapshot["scenarios"]:
        raise InputError(f"snapshot has no {scenario!r} scenario")
    weeks = snapshot["scenarios"][scenario]["weeks"]
    if through is None:
        if not actuals:
            raise InputError("no actual lines and no --through date")
        last = max(a.date for a in actuals)
        through = next((parse_date(w["end"]) for w in weeks
                        if parse_date(w["start"]) <= last <= parse_date(w["end"])), last)
    elapsed = [w for w in weeks if parse_date(w["end"]) <= through]
    if not elapsed:
        raise InputError("no forecast week has fully elapsed by the through date")

    dir_of: dict[str, str] = {}
    for w in weeks:
        for c in w["receipts"]:
            dir_of[c] = "in"
        for c in w["disbursements"]:
            dir_of.setdefault(c, "out")
    n = len(elapsed)
    act: dict[tuple[str, str], list[Decimal]] = defaultdict(lambda: [ZERO] * n)
    unmatched = 0
    for a in actuals:
        direction = a.direction or dir_of.get(a.category)
        if direction is None:
            raise InputError(f"actual category {a.category!r} is not in the snapshot; add a direction column")
        idx = next((i for i, w in enumerate(elapsed) if parse_date(w["start"]) <= a.date <= parse_date(w["end"])),
                   None)
        if idx is None:
            unmatched += 1
            continue
        act[(a.category, direction)][idx] += a.amount

    fc: dict[tuple[str, str], list[Decimal]] = defaultdict(lambda: [ZERO] * n)
    for i, w in enumerate(elapsed):
        for c, v in w["receipts"].items():
            fc[(c, "in")][i] += Decimal(v)
        for c, v in w["disbursements"].items():
            fc[(c, "out")][i] += Decimal(v)

    keys = sorted(set(fc) | set(act), key=lambda k: (k[1] != "in", k[0]))
    cats = []
    for k in keys:
        f, a = fc[k], act[k]
        if not any(f) and not any(a):
            continue
        m, z = mape(f, a)
        cats.append(CategoryVariance(k[0], k[1], [cents(x) for x in f], [cents(x) for x in a], m, wape(f, a), z))
    sign = {"in": 1, "out": -1}
    net_f = [sum((sign[c.direction] * c.forecast[i] for c in cats), ZERO) for i in range(n)]
    net_a = [sum((sign[c.direction] * c.actual[i] for c in cats), ZERO) for i in range(n)]
    return VarianceReport(parse_date(snapshot["as_of"]), through, scenario, elapsed, cats, net_f, net_a,
                          mape(net_f, net_a)[0], unmatched)

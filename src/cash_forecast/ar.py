"""AR collections: days-late profiles from payment history and expected receipt dates.

Method
------
* days late = paid date - due date (negative means paid early).
* Each customer with at least ``min_history`` paid invoices gets its own profile:
  median, p25 and p75 of days late, using linear interpolation between order
  statistics (the "type 7" rule used by most spreadsheets: position = (n - 1) * q).
* Customers with less history use the portfolio profile, pooled from every paid invoice.
* Point method: expected date = due date + round(days late for the scenario quantile),
  rounding half away from zero. Dates before the as-of date move to the as-of date;
  then the date rolls to a business day.
* Empirical method: the invoice is split into equal parts, one per historical
  observation, each landing on due date + that observation's days late (shifted by the
  scenario quantile minus the median). Parts are allocated in cents with the
  largest-remainder rule, so they always sum to the invoice amount exactly.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from .dates import BusinessCalendar
from .inputs import OpenInvoice, PaidInvoice
from .money import allocate, cents


def percentile(values: list[int] | tuple[int, ...], q: Decimal | str) -> Decimal:
    """Linear-interpolation percentile (type 7). ``q`` in [0, 1]."""
    if not values:
        raise ValueError("percentile of an empty list")
    q = Decimal(str(q))
    if not Decimal(0) <= q <= Decimal(1):
        raise ValueError("q must be between 0 and 1")
    xs = sorted(values)
    pos = (len(xs) - 1) * q
    lo = int(pos)
    frac = pos - lo
    if lo + 1 >= len(xs):
        return Decimal(xs[-1])
    return Decimal(xs[lo]) + (Decimal(xs[lo + 1]) - Decimal(xs[lo])) * frac


def round_days(x: Decimal) -> int:
    """Round half away from zero: 1.5 -> 2, -0.5 -> -1."""
    return int(x.quantize(Decimal(1), rounding=ROUND_HALF_UP))


@dataclass(frozen=True)
class Profile:
    customer: str
    source: str  # customer | portfolio
    values: tuple[int, ...]
    median: Decimal
    p25: Decimal
    p75: Decimal

    @property
    def n(self) -> int:
        return len(self.values)

    def quantile(self, name: str) -> Decimal:
        return {"median": self.median, "p25": self.p25, "p75": self.p75}[name]


def make_profile(customer: str, source: str, values: list[int]) -> Profile:
    vals = tuple(sorted(values))
    return Profile(customer, source, vals, percentile(vals, "0.5"), percentile(vals, "0.25"),
                   percentile(vals, "0.75"))


def build_profiles(history: tuple[PaidInvoice, ...] | list[PaidInvoice], min_history: int = 3):
    """Return (customer profiles, portfolio profile or None, raw counts per customer)."""
    by_cust: dict[str, list[int]] = defaultdict(list)
    for h in history:
        by_cust[h.customer].append(h.days_late)
    pooled = [v for vs in by_cust.values() for v in vs]
    portfolio = make_profile("(portfolio)", "portfolio", pooled) if pooled else None
    profiles = {c: make_profile(c, "customer", vs) for c, vs in by_cust.items() if len(vs) >= max(1, min_history)}
    counts = {c: len(vs) for c, vs in by_cust.items()}
    return profiles, portfolio, counts


ZERO_PROFILE = Profile("(none)", "default", (0,), Decimal(0), Decimal(0), Decimal(0))


def profile_for(customer: str, profiles: dict[str, Profile], portfolio: Profile | None) -> Profile:
    if customer in profiles:
        return profiles[customer]
    return portfolio or ZERO_PROFILE


def schedule_invoice(
    inv: OpenInvoice,
    profile: Profile,
    lateness: str,
    method: str,
    cal: BusinessCalendar,
    as_of: date,
    roll: str = "following",
    amount: Decimal | None = None,
) -> list[tuple[date, Decimal]]:
    """Expected (date, amount) receipts for one open invoice. Parts sum to ``amount`` exactly."""
    amt = cents(inv.amount if amount is None else amount)

    def land(d: date) -> date:
        return cal.roll(max(d, as_of), roll)

    if method == "point":
        return [(land(inv.due_date + timedelta(days=round_days(profile.quantile(lateness)))), amt)]
    if method != "empirical":
        raise ValueError(f"unknown collection method {method!r}")
    shift = round_days(profile.quantile(lateness)) - round_days(profile.median)
    parts = allocate(amt, [Decimal(1)] * len(profile.values))
    merged: dict[date, Decimal] = defaultdict(Decimal)
    for v, part in zip(profile.values, parts, strict=True):
        merged[land(inv.due_date + timedelta(days=v + shift))] += part
    return sorted(merged.items())

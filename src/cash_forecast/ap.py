"""AP terms, early-pay discount math and the payables plan.

Annualized cost of skipping a discount (simple interest)::

    rate = d / (1 - d) * day_count / (net_days - discount_days)

For 2/10 net 30 with a 365-day year: 2/98 * 365/20 = 0.3724 (37.2%).
With a 360-day year the same terms give 2/98 * 360/20 = 0.3673 (36.7%).

Policy: every bill is paid on its due date (rolled to the preceding business day by
default) unless its vendor is on the hold list. A bill with a discount is paid early on
its discount deadline when doing so keeps the projected ending cash of every week from
the payment week to the end of the horizon at or above the minimum cash plus the
discount buffer, without borrowing. Candidates are taken in order of deadline, then
highest annualized rate.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from .dates import BusinessCalendar, WeekGrid
from .inputs import Bill
from .money import cents

_TERMS = re.compile(
    r"^\s*(?:(?P<d>\d+(?:\.\d+)?)\s*%?\s*/\s*(?P<dd>\d+)\s*,?\s*)?(?:n(?:et)?\s*/?\s*(?P<net>\d+))?\s*$",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Terms:
    discount_pct: Decimal
    discount_days: int
    net_days: int

    @property
    def has_discount(self) -> bool:
        return self.discount_pct > 0


def parse_terms(text: str) -> Terms:
    """Parse '2/10 net 30', '2/10 n30', '1.5/15 net 45', 'net 30', 'n/30' or 'due on receipt'."""
    s = (text or "").strip()
    if s.lower() in ("due on receipt", "cod", "receipt", "net 0"):
        return Terms(Decimal(0), 0, 0)
    m = _TERMS.match(s)
    if not m or not (m.group("net") or m.group("d")):
        raise ValueError(f"cannot read payment terms {text!r}; use forms like '2/10 net 30' or 'net 30'")
    net = int(m.group("net")) if m.group("net") else 30
    if m.group("d"):
        d, dd = Decimal(m.group("d")), int(m.group("dd"))
        if dd >= net:
            raise ValueError(f"discount period must be shorter than the net period in {text!r}")
        if not Decimal(0) <= d < Decimal(100):
            raise ValueError(f"discount percent out of range in {text!r}")
        return Terms(d, dd, net)
    return Terms(Decimal(0), 0, net)


def annualized_rate(terms: Terms, day_count: int = 365) -> Decimal:
    """Simple annualized return from taking the discount (as a fraction, not a percent)."""
    if not terms.has_discount:
        return Decimal(0)
    d = terms.discount_pct / 100
    return d / (1 - d) * Decimal(day_count) / Decimal(terms.net_days - terms.discount_days)


ACTIONS = {
    "pay_on_due": "Pay on the due date",
    "take_discount": "Pay early, take the discount",
    "discount_missed_cash": "Discount missed: cash would fall below the minimum",
    "discount_declined_policy": "Discount not taken: policy is off",
    "discount_expired": "Discount window closed before the as-of date",
    "held": "On hold, not scheduled",
    "beyond_horizon": "Due after the forecast horizon",
}


@dataclass(frozen=True)
class PayDecision:
    bill: Bill
    terms: Terms
    action: str  # see ACTIONS
    pay_date: date | None
    pay_amount: Decimal
    discount: Decimal  # discount taken (positive) or available but missed
    rate: Decimal
    overdue: bool = False


@dataclass
class ApPlan:
    decisions: list[PayDecision]

    def _sum(self, actions: tuple[str, ...], attr: str) -> Decimal:
        return sum((getattr(d, attr) for d in self.decisions if d.action in actions), Decimal(0))

    @property
    def discounts_taken(self) -> Decimal:
        return self._sum(("take_discount",), "discount")

    @property
    def discounts_missed(self) -> Decimal:
        return self._sum(("discount_missed_cash", "discount_expired", "discount_declined_policy"), "discount")

    @property
    def held(self) -> Decimal:
        return self._sum(("held",), "pay_amount")


def discount_deadline(bill: Bill, terms: Terms, cal: BusinessCalendar) -> date:
    return cal.roll(bill.bill_date + timedelta(days=terms.discount_days), "preceding")


def plan_payables(
    bills: tuple[Bill, ...] | list[Bill],
    *,
    grid: WeekGrid,
    cal: BusinessCalendar,
    roll: str,
    hold_vendors: tuple[str, ...],
    take_discounts: bool,
    threshold: Decimal,
    projected_close: list[Decimal],
    day_count: int = 365,
) -> ApPlan:
    """Decide how and when to pay each bill.

    ``projected_close`` is the pre-borrowing ending cash for each week with every bill
    paid on its due date. It is updated in place as discounts are accepted.
    """
    as_of = grid.as_of
    held = {v.strip().lower() for v in hold_vendors}
    out: list[PayDecision] = []
    candidates: list[tuple[date, Decimal, str, int]] = []
    base: list[PayDecision] = []
    for b in bills:
        t = parse_terms(b.terms)
        rate = annualized_rate(t, day_count)
        amt = cents(b.amount)
        if b.hold or b.vendor.strip().lower() in held:
            base.append(PayDecision(b, t, "held", None, amt, Decimal(0), rate))
            continue
        pay = cal.roll(max(cal.roll(b.due_date, roll), as_of), "following")
        overdue = b.due_date < as_of
        action = "pay_on_due" if grid.index_of(pay) else "beyond_horizon"
        disc = Decimal(0)
        if t.has_discount:
            disc = cents(amt * t.discount_pct / 100)
            if discount_deadline(b, t, cal) < as_of:
                action = "discount_expired" if action == "pay_on_due" else action
        base.append(PayDecision(b, t, action, pay if action != "beyond_horizon" else None, amt, disc, rate, overdue))
        if t.has_discount and discount_deadline(b, t, cal) >= as_of:
            candidates.append((discount_deadline(b, t, cal), -rate, b.bill_id, len(base) - 1))

    n = len(grid)
    for deadline, _neg_rate, _bid, i in sorted(candidates):
        dec = base[i]
        w_disc = grid.index_of(deadline)
        if w_disc is None:
            continue  # discount window is past the horizon; the bill keeps its plan
        net_amt = dec.pay_amount - dec.discount
        w_due = grid.index_of(dec.pay_date) if dec.pay_date else None
        delta = [Decimal(0)] * n
        for k in range(w_disc - 1, n):
            delta[k] -= net_amt
        if w_due is not None:
            for k in range(w_due - 1, n):
                delta[k] += dec.pay_amount
        after = [projected_close[k] + delta[k] for k in range(n)]
        ok = take_discounts and all(after[k] >= threshold for k in range(w_disc - 1, n))
        if ok:
            projected_close[:] = after
            base[i] = PayDecision(dec.bill, dec.terms, "take_discount", deadline, net_amt, dec.discount, dec.rate,
                                  False)
        elif dec.action in ("pay_on_due", "beyond_horizon"):
            reason = "discount_missed_cash" if take_discounts else "discount_declined_policy"
            base[i] = PayDecision(dec.bill, dec.terms, reason, dec.pay_date, dec.pay_amount,
                                  dec.discount, dec.rate, dec.overdue)
    out.extend(base)
    return ApPlan(out)

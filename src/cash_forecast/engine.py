"""The 13-week direct-method engine: build dated cash lines, bucket them, run the revolver."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import ROUND_CEILING, Decimal

from .ap import ApPlan, plan_payables
from .ar import Profile, build_profiles, profile_for, schedule_invoice
from .dates import BusinessCalendar, WeekGrid, add_months, day_in_month, week_grid, weekday_index
from .inputs import Dataset, PayrollGroup, RecurringItem, Scenario
from .money import allocate, cents

SCENARIOS = ("base", "downside", "upside")
ZERO = Decimal(0)

LABELS = {
    "ar_collections": "AR collections",
    "pipeline_collections": "New sales collections",
    "other_receipts": "Other receipts",
    "ap_payments": "Vendor payments (AP)",
    "forecast_purchases": "Forecast purchases",
    "payroll": "Payroll (gross)",
    "payroll_tax": "Employer payroll taxes",
    "rent": "Rent",
    "debt_service": "Loan payments",
    "subscriptions": "Subscriptions",
    "insurance": "Insurance",
    "taxes": "Estimated taxes",
    "capex": "Capital spending",
    "revolver_interest": "Revolver interest",
}
RECEIPT_ORDER = ("ar_collections", "pipeline_collections", "other_receipts")
DISB_ORDER = ("ap_payments", "forecast_purchases", "payroll", "payroll_tax", "rent", "debt_service",
              "subscriptions", "insurance", "taxes", "capex", "revolver_interest")


def label(category: str) -> str:
    return LABELS.get(category, category.replace("_", " ").capitalize())


def ordered(cats, order) -> list[str]:
    known = [c for c in order if c in cats]
    return known + sorted(c for c in cats if c not in order)


@dataclass(frozen=True)
class Line:
    week: int | None  # None = after the horizon
    date: date
    category: str
    direction: str  # in | out
    amount: Decimal
    source: str
    ref: str
    counterparty: str = ""
    note: str = ""


@dataclass
class WeekResult:
    index: int
    start: date
    end: date
    opening: Decimal
    receipts: dict[str, Decimal]
    disbursements: dict[str, Decimal]
    draw: Decimal
    repay: Decimal
    closing: Decimal
    revolver_open: Decimal
    revolver_close: Decimal
    draw_needed: bool
    breach: bool
    shortfall: Decimal

    @property
    def total_receipts(self) -> Decimal:
        return sum(self.receipts.values(), ZERO)

    @property
    def total_disbursements(self) -> Decimal:
        return sum(self.disbursements.values(), ZERO)

    @property
    def net_flow(self) -> Decimal:
        return self.total_receipts - self.total_disbursements

    @property
    def net_cash(self) -> Decimal:
        return self.closing - self.revolver_close

    def reconciles(self) -> bool:
        return self.opening + self.total_receipts - self.total_disbursements + self.draw - self.repay == self.closing


@dataclass
class CustomerCollections:
    customer: str
    history_n: int
    profile: Profile
    open_amount: Decimal = ZERO
    overdue_amount: Decimal = ZERO
    invoices: int = 0
    by_week: list[Decimal] = field(default_factory=list)
    beyond: Decimal = ZERO
    haircut: Decimal = ZERO

    @property
    def in_horizon(self) -> Decimal:
        return sum(self.by_week, ZERO)


@dataclass
class ScenarioResult:
    scenario: Scenario
    weeks: list[WeekResult]
    lines: list[Line]
    beyond: list[Line]
    haircut: Decimal
    collections: dict[str, CustomerCollections]

    @property
    def ending_cash(self) -> Decimal:
        return self.weeks[-1].closing

    @property
    def lowest(self) -> WeekResult:
        return min(self.weeks, key=lambda w: (w.closing, w.index))

    @property
    def draw_weeks(self) -> list[int]:
        return [w.index for w in self.weeks if w.draw > 0]

    @property
    def breach_weeks(self) -> list[int]:
        return [w.index for w in self.weeks if w.breach]

    @property
    def peak_revolver(self) -> Decimal:
        return max((w.revolver_close for w in self.weeks), default=ZERO)

    @property
    def total_interest(self) -> Decimal:
        return sum((w.disbursements.get("revolver_interest", ZERO) for w in self.weeks), ZERO)


@dataclass
class Forecast:
    dataset: Dataset
    grid: WeekGrid
    calendar: BusinessCalendar
    ap_plan: ApPlan
    profiles: dict[str, Profile]
    portfolio: Profile | None
    history_counts: dict[str, int]
    results: dict[str, ScenarioResult]

    @property
    def as_of(self) -> date:
        return self.grid.as_of

    def categories(self) -> tuple[list[str], list[str]]:
        rec, dis = set(), set()
        for r in self.results.values():
            for w in r.weeks:
                rec.update(k for k, v in w.receipts.items() if v)
                dis.update(k for k, v in w.disbursements.items() if v)
        return ordered(rec, RECEIPT_ORDER), ordered(dis, DISB_ORDER)


class _Placer:
    """Clamp a nominal date to the as-of date and roll it to a business day."""

    def __init__(self, grid: WeekGrid, cal: BusinessCalendar):
        self.grid, self.cal = grid, cal

    def __call__(self, d: date, roll: str) -> date:
        r = self.cal.roll(d, roll)
        if r < self.grid.as_of:
            r = self.cal.roll(self.grid.as_of, "following")
        return r


def payroll_dates(g: PayrollGroup, start: date, end: date) -> list[date]:
    out: list[date] = []
    if g.frequency in ("weekly", "biweekly"):
        step = 7 if g.frequency == "weekly" else 14
        k = (start - g.anchor).days // step
        d = g.anchor + timedelta(days=step * k)
        while d <= end:
            if d >= start:
                out.append(d)
            d += timedelta(days=step)
        return out
    days = g.days if g.frequency == "semimonthly" else (g.day,)
    y, m = start.year, start.month
    while date(y, m, 1) <= end:
        for dd in days:
            d = day_in_month(y, m, dd)
            if start <= d <= end:
                out.append(d)
        y, m = add_months(y, m, 1)
    return sorted(out)


def recurring_dates(it: RecurringItem, start: date, end: date) -> list[date]:
    lo = max(start, it.start) if it.start else start
    hi = min(end, it.end) if it.end else end
    out: list[date] = []
    if lo > hi:
        return out
    if it.frequency in ("weekly", "biweekly"):
        wd = weekday_index(it.day)
        if it.frequency == "weekly":
            d = lo + timedelta(days=(wd - lo.weekday()) % 7)
            step = 7
        else:
            first = it.start + timedelta(days=(wd - it.start.weekday()) % 7)
            k = max(0, -(-(lo - first).days // 14))
            d = first + timedelta(days=14 * k)
            step = 14
        while d <= hi:
            out.append(d)
            d += timedelta(days=step)
        return out
    months = range(1, 13) if it.frequency == "monthly" else it.months
    y, m = lo.year, lo.month
    while date(y, m, 1) <= hi:
        if m in months:
            d = day_in_month(y, m, it.day)
            if lo <= d <= hi:
                out.append(d)
        y, m = add_months(y, m, 1)
    return out


def _receipts(ds: Dataset, sc: Scenario, grid: WeekGrid, cal: BusinessCalendar, place: _Placer,
              profiles, portfolio, counts):
    cfg = ds.config
    n = len(grid)
    keep = 1 - sc.haircut_pct / 100
    lines: list[Line] = []
    haircut = ZERO
    detail: dict[str, CustomerCollections] = {}
    for inv in sorted(ds.ar_open, key=lambda i: (i.customer, i.due_date, i.invoice_id)):
        prof = profile_for(inv.customer, profiles, portfolio)
        cc = detail.setdefault(inv.customer, CustomerCollections(inv.customer, counts.get(inv.customer, 0), prof,
                                                                 by_week=[ZERO] * n))
        amt = cents(inv.amount)
        collect = cents(amt * keep)
        cc.open_amount += amt
        cc.invoices += 1
        cc.haircut += amt - collect
        haircut += amt - collect
        if inv.due_date < grid.as_of:
            cc.overdue_amount += amt
        for d, part in schedule_invoice(inv, prof, sc.lateness, cfg.ar_method, cal, grid.as_of, cfg.receipt_roll,
                                        collect):
            wk = grid.index_of(d)
            note = f"{prof.source} profile, {sc.lateness} days late"
            lines.append(Line(wk, d, "ar_collections", "in", part, "ar", inv.invoice_id, inv.customer, note))
            if wk:
                cc.by_week[wk - 1] += part
            else:
                cc.beyond += part
    lag = list(cfg.pipeline_lag)
    for p in sorted(ds.pipeline, key=lambda p: p.week_start):
        if p.week_start < grid.start or p.week_start > grid.end:
            continue
        idx = grid.index_of(p.week_start)
        amount = cents(p.sales * sc.pipeline_factor)
        collect = cents(amount * keep)
        haircut += amount - collect
        for k, part in enumerate(allocate(collect, lag)):
            if not part:
                continue
            wk = idx + k
            ref = f"sales {p.week_start.isoformat()}"
            if wk <= n:
                d = place(grid.weeks[wk - 1].start, cfg.receipt_roll)
                lines.append(Line(grid.index_of(d), d, "pipeline_collections", "in", part, "pipeline", ref, "",
                                  f"lag {k} week(s)"))
            else:
                d = grid.end + timedelta(days=7 * (wk - n))
                lines.append(Line(None, d, "pipeline_collections", "in", part, "pipeline", ref, "", f"lag {k}"))
        if p.purchases:
            wk = idx + cfg.ap_purchase_lag_weeks
            ref = f"purchases {p.week_start.isoformat()}"
            amt = cents(p.purchases)
            if wk <= n:
                d = place(grid.weeks[wk - 1].start, "following")  # stay inside the target week
                lines.append(Line(grid.index_of(d), d, "forecast_purchases", "out", amt, "pipeline", ref))
            else:
                lines.append(Line(None, grid.end + timedelta(days=7 * (wk - n)), "forecast_purchases", "out", amt,
                                  "pipeline", ref))
    return lines, haircut, detail


def _fixed_disbursements(ds: Dataset, grid: WeekGrid, place: _Placer) -> list[Line]:
    cfg = ds.config
    lines: list[Line] = []
    for g in cfg.payroll:
        for d0 in payroll_dates(g, grid.as_of, grid.end):
            d = place(d0, cfg.payment_roll)
            wk = grid.index_of(d)
            ref = f"{g.name} {d0.isoformat()}"
            lines.append(Line(wk, d, "payroll", "out", cents(g.gross), "payroll", ref, g.name))
            tax = cents(g.gross * g.employer_tax_pct / 100)
            if tax:
                lines.append(Line(wk, d, "payroll_tax", "out", tax, "payroll", ref, g.name,
                                  f"{g.employer_tax_pct}% of gross"))
    for it in ds.recurring:
        roll = cfg.receipt_roll if it.direction == "in" else cfg.payment_roll
        for d0 in recurring_dates(it, grid.as_of, grid.end):
            d = place(d0, roll)
            lines.append(Line(grid.index_of(d), d, it.category, it.direction, cents(it.amount), "recurring",
                              f"{it.name} {d0.isoformat()}", it.name))
    for o in ds.oneoffs:
        if grid.as_of <= o.date <= grid.end:
            roll = cfg.receipt_roll if o.direction == "in" else cfg.payment_roll
            d = place(o.date, roll)
            lines.append(Line(grid.index_of(d), d, o.category, o.direction, cents(o.amount), "oneoff",
                              o.description, o.description))
    return lines


def _ap_lines(plan: ApPlan, grid: WeekGrid) -> list[Line]:
    out = []
    for dec in plan.decisions:
        if dec.pay_date is None or dec.action == "held":
            continue
        note = "early pay, discount taken" if dec.action == "take_discount" else "due date"
        if dec.overdue:
            note = "past due, paid now"
        out.append(Line(grid.index_of(dec.pay_date), dec.pay_date, "ap_payments", "out", dec.pay_amount, "ap",
                        dec.bill.bill_id, dec.bill.vendor, note))
    return out


def _bucket(lines: list[Line], n: int):
    rec = [defaultdict(Decimal) for _ in range(n)]
    dis = [defaultdict(Decimal) for _ in range(n)]
    for ln in lines:
        if ln.week is None:
            continue
        (rec if ln.direction == "in" else dis)[ln.week - 1][ln.category] += ln.amount
    return rec, dis


def projected_close(opening: Decimal, lines: list[Line], n: int) -> list[Decimal]:
    """Cumulative ending cash per week before any borrowing."""
    rec, dis = _bucket(lines, n)
    out, cash = [], opening
    for w in range(n):
        cash += sum(rec[w].values(), ZERO) - sum(dis[w].values(), ZERO)
        out.append(cash)
    return out


def run_cash(ds: Dataset, grid: WeekGrid, lines: list[Line]) -> tuple[list[WeekResult], list[Line]]:
    cfg, rv = ds.config, ds.config.revolver
    n = len(grid)
    rec, dis = _bucket(lines, n)
    extra: list[Line] = []
    bal = rv.opening_balance if rv.enabled else ZERO
    cash = ds.opening_cash
    weeks: list[WeekResult] = []
    for w, wk in enumerate(grid.weeks):
        bal_open = bal
        if rv.enabled and bal > 0 and rv.rate_pct:
            interest = cents(bal * rv.rate_pct / 100 * 7 / Decimal(rv.day_count))
            if interest:
                dis[w]["revolver_interest"] += interest
                extra.append(Line(wk.index, wk.end, "revolver_interest", "out", interest, "revolver",
                                  f"interest week {wk.index}", "Revolver", f"{rv.rate_pct}% on {bal}"))
        opening = cash
        pre = opening + sum(rec[w].values(), ZERO) - sum(dis[w].values(), ZERO)
        draw = repay = ZERO
        if rv.enabled:
            if pre < cfg.min_cash:
                need = cfg.min_cash - pre
                inc = rv.draw_increment if rv.draw_increment > 0 else Decimal("0.01")
                want = (need / inc).to_integral_value(rounding=ROUND_CEILING) * inc
                draw = max(ZERO, min(want, rv.limit - bal))
            elif rv.auto_repay and bal > 0:
                excess = pre - (cfg.min_cash + rv.repay_cushion)
                if excess > 0:
                    repay = min(bal, excess)
        cash = pre + draw - repay
        bal = bal + draw - repay
        weeks.append(WeekResult(
            wk.index, wk.start, wk.end, opening, dict(rec[w]), dict(dis[w]), draw, repay, cash, bal_open, bal,
            pre < cfg.min_cash, cash < cfg.min_cash, max(ZERO, cfg.min_cash - cash),
        ))
    return weeks, extra


def forecast(ds: Dataset, as_of: date) -> Forecast:
    cfg = ds.config
    grid = week_grid(as_of, cfg.week_start, cfg.weeks)
    cal = BusinessCalendar(cfg.holidays)
    place = _Placer(grid, cal)
    profiles, portfolio, counts = build_profiles(ds.ar_history, cfg.ar_min_history)
    fixed = _fixed_disbursements(ds, grid, place)

    # The payables plan is decided once, on the base scenario, and applied to every scenario.
    base_sc = cfg.scenarios["base"]
    base_rec, _, _ = _receipts(ds, base_sc, grid, cal, place, profiles, portfolio, counts)
    common = dict(grid=grid, cal=cal, roll=cfg.payment_roll, hold_vendors=cfg.ap_hold_vendors,
                  day_count=cfg.ap_day_count)
    due_plan = plan_payables(ds.ap_open, take_discounts=False, threshold=ZERO,
                             projected_close=[ZERO] * len(grid), **common)
    proj = projected_close(ds.opening_cash, base_rec + fixed + _ap_lines(due_plan, grid), len(grid))
    plan = plan_payables(ds.ap_open, take_discounts=cfg.ap_take_discounts,
                         threshold=cfg.min_cash + cfg.ap_discount_buffer, projected_close=proj, **common)
    ap_lines = _ap_lines(plan, grid)

    results: dict[str, ScenarioResult] = {}
    for name in SCENARIOS:
        sc = cfg.scenarios[name]
        rec_lines, haircut, detail = _receipts(ds, sc, grid, cal, place, profiles, portfolio, counts)
        all_lines = rec_lines + fixed + ap_lines
        weeks, extra = run_cash(ds, grid, all_lines)
        dated = sorted([ln for ln in all_lines + extra if ln.week is not None],
                       key=lambda ln: (ln.week, ln.date, ln.direction, ln.category, ln.ref))
        beyond = sorted([ln for ln in all_lines if ln.week is None], key=lambda ln: (ln.date, ln.ref))
        results[name] = ScenarioResult(sc, weeks, dated, beyond, haircut, detail)
    return Forecast(ds, grid, cal, plan, profiles, portfolio, counts, results)

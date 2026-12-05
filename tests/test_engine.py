from datetime import date
from decimal import Decimal as D

import pytest
from conftest import run

from cash_forecast.dates import parse_date
from cash_forecast.engine import (
    SCENARIOS,
    label,
    payroll_dates,
    recurring_dates,
)
from cash_forecast.inputs import PayrollGroup, RecurringItem

START, END = date(2026, 12, 7), date(2027, 3, 7)

REVOLVER = """
[revolver]
enabled = true
limit = "{limit}"
rate_pct = "10"
opening_balance = "{bal}"
draw_increment = "1000"
auto_repay = {repay}
repay_cushion = "500"
"""

ONEOFF_HEAD = ["date", "description", "category", "direction", "amount"]


def rv(limit="50000", bal="0", repay="true"):
    return REVOLVER.format(limit=limit, bal=bal, repay=repay)


# ---------- calendars for payroll and recurring items ----------

@pytest.mark.parametrize(
    "freq, kw, n, first, last",
    [
        ("biweekly", {"anchor": date(2026, 12, 11)}, 7, date(2026, 12, 11), date(2027, 3, 5)),
        ("biweekly", {"anchor": date(2024, 12, 27)}, 7, date(2026, 12, 11), date(2027, 3, 5)),  # old anchor, same cycle
        ("weekly", {"anchor": date(2026, 12, 11)}, 13, date(2026, 12, 11), date(2027, 3, 5)),
        ("semimonthly", {}, 6, date(2026, 12, 15), date(2027, 2, 28)),
        ("monthly", {"day": "last"}, 3, date(2026, 12, 31), date(2027, 2, 28)),
        ("monthly", {"day": "25"}, 3, date(2026, 12, 25), date(2027, 2, 25)),
    ],
)
def test_payroll_dates(freq, kw, n, first, last):
    g = PayrollGroup("p", freq, D(1000), D("7.65"), **kw)
    ds = payroll_dates(g, START, END)
    assert len(ds) == n and ds[0] == first and ds[-1] == last


def item(freq, day, months=(), start=None, end=None):
    return RecurringItem("x", "rent", "out", D(100), freq, day, months, start, end)


@pytest.mark.parametrize(
    "it, want",
    [
        (item("monthly", "1"), [date(2027, 1, 1), date(2027, 2, 1), date(2027, 3, 1)]),
        (item("monthly", "31"), [date(2026, 12, 31), date(2027, 1, 31), date(2027, 2, 28)]),
        (item("quarterly", "15", (1, 4, 6, 9)), [date(2027, 1, 15)]),
        (item("annual", "15", (2,)), [date(2027, 2, 15)]),
        (item("monthly", "1", end=date(2027, 1, 31)), [date(2027, 1, 1)]),
        (item("monthly", "1", start=date(2027, 2, 1)), [date(2027, 2, 1), date(2027, 3, 1)]),
        (item("biweekly", "WED", start=date(2026, 12, 2)),
         [date(2026, 12, 16), date(2026, 12, 30), date(2027, 1, 13), date(2027, 1, 27), date(2027, 2, 10),
          date(2027, 2, 24)]),
    ],
)
def test_recurring_dates(it, want):
    assert recurring_dates(it, START, END) == want


def test_recurring_weekly():
    ds = recurring_dates(item("weekly", "FRI"), START, END)
    assert len(ds) == 13 and all(d.weekday() == 4 for d in ds)


def test_recurring_outside_window():
    assert recurring_dates(item("monthly", "1", end=date(2026, 11, 30)), START, END) == []


def test_label():
    assert label("ar_collections") == "AR collections"
    assert label("my_custom_line") == "My custom line"


# ---------- revolver ----------

def test_revolver_draw_increment_repay_and_interest(tmp_path):
    fc = run(tmp_path, min_cash="5000", extra=rv(), oneoffs=[
        ONEOFF_HEAD, ["2026-12-09", "Big payment", "capex", "out", "12300"],
        ["2026-12-23", "Customer deposit", "other_receipts", "in", "20000"]])
    w = fc.results["base"].weeks
    # week 1: 10,000 - 12,300 = -2,300; need 7,300, drawn in 1,000 steps = 8,000
    assert (w[0].draw, w[0].closing, w[0].revolver_close) == (D("8000"), D("5700.00"), D("8000"))
    assert w[0].draw_needed and not w[0].breach
    # week 2: interest 8,000 x 10% x 7 / 365 = 15.34; cash 5,684.66 is above 5,000 + 500 cushion, repay 184.66
    assert w[1].disbursements["revolver_interest"] == D("15.34")
    assert w[1].repay == D("184.66") and w[1].closing == D("5500.00")
    # week 3: interest on 7,815.34 = 14.99; the receipt repays the rest
    assert w[2].disbursements["revolver_interest"] == D("14.99")
    assert w[2].repay == D("7815.34") and w[2].revolver_close == 0
    assert w[2].closing == D("5500.00") + D("20000") - D("14.99") - D("7815.34")


def test_revolver_interest_hand_checked(tmp_path):
    # 100,000 x 8.5% x 7 / 365 = 163.0137 -> 163.01 per week
    extra = rv(limit="250000", bal="100000", repay="false").replace('rate_pct = "10"', 'rate_pct = "8.5"')
    fc = run(tmp_path, extra=extra)
    w = fc.results["base"].weeks
    assert all(x.disbursements["revolver_interest"] == D("163.01") for x in w)
    assert fc.results["base"].total_interest == D("163.01") * 13


def test_breach_when_full_draw_is_not_enough(tmp_path):
    fc = run(tmp_path, min_cash="5000", extra=rv(limit="2000"), oneoffs=[
        ONEOFF_HEAD, ["2026-12-09", "Big payment", "capex", "out", "12300"]])
    w = fc.results["base"].weeks[0]
    assert w.draw == D("2000") and w.closing == D("-300.00")
    assert w.breach and w.shortfall == D("5300.00")
    assert fc.results["base"].breach_weeks[0] == 1


def test_limit_already_used_means_no_draw(tmp_path):
    fc = run(tmp_path, min_cash="20000", extra=rv(limit="5000", bal="5000", repay="false"))
    w = fc.results["base"].weeks[0]
    assert w.draw == 0 and w.breach


def test_no_revolver_flags_breach(tmp_path):
    fc = run(tmp_path, min_cash="20000")
    assert fc.results["base"].breach_weeks == list(range(1, 14))
    assert all(w.draw == 0 for w in fc.results["base"].weeks)


def test_auto_repay_off_keeps_balance(tmp_path):
    fc = run(tmp_path, min_cash="0", extra=rv(bal="3000", repay="false"))
    assert all(w.revolver_close == D("3000") for w in fc.results["base"].weeks)


def test_auto_repay_stops_at_zero_balance(tmp_path):
    fc = run(tmp_path, min_cash="0", extra=rv(bal="3000"))
    w = fc.results["base"].weeks
    assert w[0].repay == D("3000") and w[0].revolver_close == 0 and w[1].repay == 0


# ---------- payroll, pipeline, rolling ----------

PAYROLL = """
[[payroll]]
name = "Crew"
frequency = "biweekly"
anchor = "2026-12-11"
gross = "10000"
employer_tax_pct = "7.65"
"""


def test_payroll_lines_and_tax(tmp_path):
    fc = run(tmp_path, extra=PAYROLL, holidays='["2026-12-25"]')
    lines = [ln for ln in fc.results["base"].lines if ln.source == "payroll"]
    gross = [ln for ln in lines if ln.category == "payroll"]
    tax = [ln for ln in lines if ln.category == "payroll_tax"]
    assert len(gross) == len(tax) == 7
    assert all(t.amount == D("765.00") for t in tax)
    # 12-25 is a holiday in this test; the payment moves back to Thursday 12-24
    assert gross[1].date == date(2026, 12, 24)


def test_pipeline_lag_split_and_purchases(tmp_path):
    extra = '[pipeline]\nlag_weeks = ["0.5", "0.5"]\n[ap]\npurchase_lag_weeks = 4\n'
    fc = run(tmp_path, extra=extra, pipeline=[["week_start", "sales", "purchases"], ["2026-12-07", "1000.01", "400"]])
    lines = fc.results["base"].lines
    p = [ln for ln in lines if ln.category == "pipeline_collections"]
    assert [(ln.week, ln.amount) for ln in p] == [(1, D("500.01")), (2, D("500.00"))]
    buy = [ln for ln in lines if ln.category == "forecast_purchases"]
    assert [(ln.week, ln.amount) for ln in buy] == [(5, D("400.00"))]


def test_pipeline_scenario_factor_and_haircut(tmp_path):
    fc = run(tmp_path, pipeline=[["week_start", "sales"], ["2026-12-14", "1000"]])
    tot = {n: sum(ln.amount for ln in fc.results[n].lines if ln.category == "pipeline_collections")
           for n in SCENARIOS}
    # downside: 1,000 x 0.85 = 850, less a 5% haircut = 807.50; upside: 1,000 x 1.10 = 1,100
    assert tot == {"base": D("1000.00"), "downside": D("807.50"), "upside": D("1100.00")}
    assert fc.results["downside"].haircut == D("42.50")


def test_pipeline_rows_outside_horizon_ignored(tmp_path):
    fc = run(tmp_path, pipeline=[["week_start", "sales"], ["2026-11-30", "1000"], ["2027-06-07", "1000"]])
    assert not [ln for ln in fc.results["base"].lines if ln.source == "pipeline"]


def test_receipts_after_horizon_reported(tmp_path):
    fc = run(tmp_path, ar_open=[["customer", "invoice_id", "invoice_date", "due_date", "amount"],
                                ["A", "I1", "2026-12-01", "2027-05-01", "500"]])
    r = fc.results["base"]
    assert not [ln for ln in r.lines if ln.source == "ar"]
    assert r.beyond[0].amount == D("500.00") and r.beyond[0].week is None


def test_oneoff_before_as_of_skipped(tmp_path):
    fc = run(tmp_path, oneoffs=[ONEOFF_HEAD, ["2026-12-01", "Old", "capex", "out", "999"]])
    assert not fc.results["base"].lines


def test_ar_haircut_accounting(tmp_path):
    fc = run(tmp_path, ar_open=[["customer", "invoice_id", "invoice_date", "due_date", "amount"],
                                ["A", "I1", "2026-11-01", "2026-12-01", "333.33"],
                                ["B", "I2", "2026-11-15", "2026-12-15", "1000.00"]])
    down = fc.results["downside"]
    got = sum(ln.amount for ln in down.lines if ln.source == "ar")
    # 333.33 x 0.95 = 316.66 (316.6635 rounded); 1000 x 0.95 = 950.00
    assert got == D("1266.66") and down.haircut == D("66.67")
    assert got + down.haircut == D("1333.33")


# ---------- whole-forecast invariants on the demo ----------

def test_reconciliation_identity_every_week_every_scenario(demo_fc):
    for name in SCENARIOS:
        for w in demo_fc.results[name].weeks:
            assert w.opening + w.total_receipts - w.total_disbursements + w.draw - w.repay == w.closing
            assert w.reconciles()


def test_weeks_chain(demo_fc):
    for name in SCENARIOS:
        ws = demo_fc.results[name].weeks
        assert ws[0].opening == demo_fc.dataset.opening_cash
        for a, b in zip(ws, ws[1:], strict=False):
            assert b.opening == a.closing and b.revolver_open == a.revolver_close


def test_lines_sum_to_grid(demo_fc):
    for name in SCENARIOS:
        r = demo_fc.results[name]
        for w in r.weeks:
            rec = sum(ln.amount for ln in r.lines if ln.week == w.index and ln.direction == "in")
            dis = sum(ln.amount for ln in r.lines if ln.week == w.index and ln.direction == "out")
            assert rec == w.total_receipts and dis == w.total_disbursements


def test_scenario_ordering_on_demo(demo_fc):
    b, d, u = (demo_fc.results[n] for n in ("base", "downside", "upside"))
    assert d.ending_cash <= b.ending_cash <= u.ending_cash
    for wd, wb, wu in zip(d.weeks, b.weeks, u.weeks, strict=True):
        assert wd.net_cash <= wb.net_cash <= wu.net_cash
    cum = {n: D(0) for n in SCENARIOS}
    for i in range(13):
        for n in SCENARIOS:
            cum[n] += demo_fc.results[n].weeks[i].total_receipts
        assert cum["downside"] <= cum["base"] <= cum["upside"]


def test_demo_has_a_tight_week_that_draws(demo_fc):
    base = demo_fc.results["base"]
    assert base.draw_weeks, "the demo should show at least one revolver draw"
    assert not base.breach_weeks
    assert base.lowest.closing >= demo_fc.dataset.config.min_cash


def test_ap_plan_is_shared_by_scenarios(demo_fc):
    ap = {n: [(ln.ref, ln.date, ln.amount) for ln in demo_fc.results[n].lines if ln.source == "ap"]
          for n in SCENARIOS}
    assert ap["base"] == ap["downside"] == ap["upside"]


def test_demo_takes_and_misses_discounts(demo_fc):
    acts = {d.action for d in demo_fc.ap_plan.decisions}
    assert {"take_discount", "held", "pay_on_due"} <= acts
    assert demo_fc.ap_plan.discounts_taken > 0


def test_all_line_dates_are_business_days_in_week(demo_fc):
    cal = demo_fc.calendar
    for ln in demo_fc.results["base"].lines:
        wk = demo_fc.grid.weeks[ln.week - 1]
        assert wk.start <= ln.date <= wk.end
        if ln.source != "revolver":
            assert cal.is_business_day(ln.date), ln
        assert ln.date >= demo_fc.as_of


def test_holiday_respected_in_demo(demo_fc):
    assert not [ln for ln in demo_fc.results["base"].lines if ln.date == parse_date("2026-12-25")]

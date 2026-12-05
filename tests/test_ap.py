from datetime import date, timedelta
from decimal import Decimal as D

import pytest

from cash_forecast.ap import ACTIONS, Terms, annualized_rate, discount_deadline, parse_terms, plan_payables
from cash_forecast.dates import BusinessCalendar, week_grid
from cash_forecast.inputs import Bill

CAL = BusinessCalendar([])
GRID = week_grid(date(2026, 12, 7), "MON", 13)


@pytest.mark.parametrize(
    "text, want",
    [
        ("2/10 net 30", Terms(D(2), 10, 30)),
        ("2/10 n30", Terms(D(2), 10, 30)),
        ("2/10, net 30", Terms(D(2), 10, 30)),
        ("1.5/15 net 45", Terms(D("1.5"), 15, 45)),
        ("2%/10 net 30", Terms(D(2), 10, 30)),
        ("net 30", Terms(D(0), 0, 30)),
        ("Net 45", Terms(D(0), 0, 45)),
        ("n/30", Terms(D(0), 0, 30)),
        ("due on receipt", Terms(D(0), 0, 0)),
        ("1/10", Terms(D(1), 10, 30)),
    ],
)
def test_parse_terms(text, want):
    assert parse_terms(text) == want


@pytest.mark.parametrize("bad", ["whenever", "2/40 net 30", "net", "", "150/10 net 30"])
def test_parse_terms_rejects(bad):
    with pytest.raises(ValueError):
        parse_terms(bad)


def test_annualized_rate_2_10_net_30_hand_checked():
    # 2 / 98 * 365 / 20 = 0.372448..., i.e. 37.2% a year
    r = annualized_rate(parse_terms("2/10 net 30"), 365)
    assert r.quantize(D("0.0001")) == D("0.3724")
    # the same terms on a 360-day year: 2 / 98 * 360 / 20 = 0.367346..., the often-quoted 36.7%
    r360 = annualized_rate(parse_terms("2/10 net 30"), 360)
    assert r360.quantize(D("0.001")) == D("0.367")


@pytest.mark.parametrize(
    "terms, pct",
    [("1/10 net 30", "18.4"), ("1.5/15 net 45", "18.5"), ("2/10 net 60", "14.9"), ("3/15 net 45", "37.6")],
)
def test_annualized_rate_table(terms, pct):
    assert (annualized_rate(parse_terms(terms)) * 100).quantize(D("0.1")) == D(pct)


def test_no_discount_rate_is_zero():
    assert annualized_rate(parse_terms("net 30")) == 0
    assert not parse_terms("net 30").has_discount


def bill(bid, vendor="V", bdate=date(2026, 12, 4), terms="2/10 net 30", amount="1000.00", due=None, hold=False):
    t = parse_terms(terms)
    return Bill(vendor, bid, bdate, due or bdate + timedelta(days=t.net_days), D(amount), terms, hold)


def plan(bills, cash, threshold="0", take=True, hold=()):
    proj = [D(cash)] * 13
    p = plan_payables(bills, grid=GRID, cal=CAL, roll="preceding", hold_vendors=hold, take_discounts=take,
                      threshold=D(threshold), projected_close=proj)
    return p, proj


def test_discount_deadline_rolls_back():
    b = bill("B1", bdate=date(2026, 12, 3))  # +10 = Sun 12-13 -> Fri 12-11
    assert discount_deadline(b, parse_terms(b.terms), CAL) == date(2026, 12, 11)


def test_take_discount_when_cash_allows():
    p, proj = plan([bill("B1")], "50000", threshold="10000")
    d = p.decisions[0]
    assert d.action == "take_discount"
    assert d.pay_date == date(2026, 12, 14)  # 12-04 + 10 days
    assert d.pay_amount == D("980.00") and d.discount == D("20.00")
    assert p.discounts_taken == D("20.00")
    # cash is 980 lower from week 2 until the due-date week (due Sun 01-03 -> Fri 01-01, week 4), then 20 higher
    assert proj[0] == D("50000") and proj[1] == proj[2] == D("49020.00") and proj[3] == D("50020.00")


def test_discount_missed_when_cash_too_low():
    p, proj = plan([bill("B1")], "10500", threshold="10000")
    d = p.decisions[0]
    assert d.action == "discount_missed_cash"
    assert d.pay_date == date(2027, 1, 1)  # due Fri 01-01 (no holiday in this calendar)
    assert p.discounts_missed == D("20.00")
    assert proj == [D("10500")] * 13


def test_discount_declined_by_policy():
    p, _ = plan([bill("B1")], "999999", take=False)
    assert p.decisions[0].action == "discount_declined_policy"


def test_discount_expired_before_as_of():
    p, _ = plan([bill("B1", bdate=date(2026, 11, 20))], "999999")
    d = p.decisions[0]
    assert d.action == "discount_expired"
    assert d.pay_date == date(2026, 12, 18)  # 11-20 + 30 = Sun 12-20 -> Fri 12-18


def test_hold_list_and_hold_flag():
    p, _ = plan([bill("B1", vendor="Disputed Vendor"), bill("B2", hold=True), bill("B3")], "999999",
                hold=("disputed vendor",))
    acts = {d.bill.bill_id: d.action for d in p.decisions}
    assert acts == {"B1": "held", "B2": "held", "B3": "take_discount"}
    assert p.held == D("2000.00")


def test_overdue_bill_paid_on_as_of():
    p, _ = plan([bill("B1", terms="net 15", bdate=date(2026, 11, 1))], "0")
    d = p.decisions[0]
    assert d.overdue and d.pay_date == date(2026, 12, 7) and d.action == "pay_on_due"


def test_bill_beyond_horizon():
    p, _ = plan([bill("B1", terms="net 30", due=date(2027, 4, 1))], "0")
    assert p.decisions[0].action == "beyond_horizon" and p.decisions[0].pay_date is None


def test_greedy_takes_higher_rate_first_when_cash_is_limited():
    b1 = bill("B1", terms="1/10 net 30", amount="1000.00")
    b2 = bill("B2", terms="2/10 net 30", amount="1000.00")
    # Only one early payment fits: 10000 + 1000 room. Both share a deadline, the 2% one wins.
    p, _ = plan([b1, b2], "11500", threshold="10000")
    acts = {d.bill.bill_id: d.action for d in p.decisions}
    assert acts == {"B1": "discount_missed_cash", "B2": "take_discount"}


def test_check_covers_every_later_week():
    # A dip in week 3 blocks an early payment made in week 2, even though week 2 itself has room.
    proj = [D("50000")] * 13
    proj[2] = D("10500")
    p = plan_payables([bill("B1")], grid=GRID, cal=CAL, roll="preceding", hold_vendors=(), take_discounts=True,
                      threshold=D("10000"), projected_close=proj)
    assert p.decisions[0].action == "discount_missed_cash"


def test_every_action_has_a_label():
    assert set(ACTIONS) >= {"pay_on_due", "take_discount", "discount_missed_cash", "discount_declined_policy",
                            "discount_expired", "held", "beyond_horizon"}

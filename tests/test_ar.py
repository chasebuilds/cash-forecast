from datetime import date, timedelta
from decimal import Decimal as D

import pytest

from cash_forecast.ar import (
    ZERO_PROFILE,
    build_profiles,
    make_profile,
    percentile,
    profile_for,
    round_days,
    schedule_invoice,
)
from cash_forecast.dates import BusinessCalendar
from cash_forecast.inputs import OpenInvoice, PaidInvoice

CAL = BusinessCalendar(["2026-12-25"])
AS_OF = date(2026, 12, 7)


def paid(cust, late, n=0):
    due = date(2026, 6, 1) + timedelta(days=n)
    return PaidInvoice(cust, f"P{n}", due - timedelta(days=30), due, due + timedelta(days=late), D("100"))


def inv(due, amount="1000.00", cust="A"):
    return OpenInvoice(cust, "I1", due - timedelta(days=30), due, D(amount))


# Hand-checked on the small history -2, 0, 3, 10:
#   position = (n - 1) * q = 3q
#   median: pos 1.5 -> 0 + 0.5 * (3 - 0) = 1.5
#   p25:    pos 0.75 -> -2 + 0.75 * (0 - -2) = -0.5
#   p75:    pos 2.25 -> 3 + 0.25 * (10 - 3) = 4.75
@pytest.mark.parametrize("q, want", [("0.5", "1.5"), ("0.25", "-0.5"), ("0.75", "4.75"), ("0", "-2"), ("1", "10")])
def test_percentile_hand_checked(q, want):
    assert percentile([10, -2, 3, 0], q) == D(want)


@pytest.mark.parametrize(
    "vals, med, p25, p75",
    [
        ([5], "5", "5", "5"),
        ([1, 3], "2", "1.5", "2.5"),
        ([0, 10, 20], "10", "5", "15"),
        ([2, 4, 6, 8, 100], "6", "4", "8"),
        ([7, 7, 7, 7], "7", "7", "7"),
    ],
)
def test_percentile_small_histories(vals, med, p25, p75):
    p = make_profile("c", "customer", vals)
    assert (p.median, p.p25, p.p75) == (D(med), D(p25), D(p75))


def test_percentile_errors():
    with pytest.raises(ValueError):
        percentile([], "0.5")
    with pytest.raises(ValueError):
        percentile([1], "1.5")


@pytest.mark.parametrize("x, want", [("1.5", 2), ("2.4", 2), ("-0.5", -1), ("-1.5", -2), ("4.75", 5), ("0", 0)])
def test_round_days_half_away_from_zero(x, want):
    assert round_days(D(x)) == want


def test_days_late_sign():
    assert paid("A", -3).days_late == -3
    assert paid("A", 12).days_late == 12


def test_build_profiles_min_history_and_portfolio():
    hist = [paid("A", v, i) for i, v in enumerate([-2, 0, 3, 10])] + [paid("B", 40, 9), paid("B", 50, 10)]
    profiles, port, counts = build_profiles(hist, min_history=3)
    assert set(profiles) == {"A"}
    assert profiles["A"].median == D("1.5")
    assert counts == {"A": 4, "B": 2}
    # portfolio pools all six: -2, 0, 3, 10, 40, 50 -> median at pos 2.5 = (3 + 10) / 2
    assert port.n == 6 and port.median == D("6.5")
    assert profile_for("B", profiles, port) is port
    assert profile_for("NEW", profiles, port) is port
    assert profile_for("A", profiles, port).source == "customer"


def test_no_history_falls_back_to_due_date():
    profiles, port, _ = build_profiles([], 3)
    assert port is None
    assert profile_for("X", profiles, port) is ZERO_PROFILE


def test_point_schedule_hand_checked():
    prof = make_profile("A", "customer", [-2, 0, 3, 10])
    # due Thu 2026-12-10 + round(1.5) = 2 days -> Sat 12-12 -> rolls to Mon 12-14
    assert schedule_invoice(inv(date(2026, 12, 10)), prof, "median", "point", CAL, AS_OF) == [
        (date(2026, 12, 14), D("1000.00"))]
    # p75 4.75 -> 5 days -> Tue 12-15
    assert schedule_invoice(inv(date(2026, 12, 10)), prof, "p75", "point", CAL, AS_OF)[0][0] == date(2026, 12, 15)
    # p25 -0.5 -> -1 day -> Wed 12-09
    assert schedule_invoice(inv(date(2026, 12, 10)), prof, "p25", "point", CAL, AS_OF)[0][0] == date(2026, 12, 9)


def test_point_schedule_overdue_moves_to_as_of():
    prof = make_profile("A", "customer", [0, 0, 0])
    out = schedule_invoice(inv(date(2026, 10, 1)), prof, "median", "point", CAL, AS_OF)
    assert out == [(AS_OF, D("1000.00"))]


def test_point_schedule_holiday_roll():
    prof = make_profile("A", "customer", [0, 0, 0])
    assert schedule_invoice(inv(date(2026, 12, 25)), prof, "median", "point", CAL, AS_OF)[0][0] == date(2026, 12, 28)


def test_point_schedule_amount_override():
    prof = make_profile("A", "customer", [0])
    out = schedule_invoice(inv(date(2026, 12, 9)), prof, "median", "point", CAL, AS_OF, amount=D("950.004"))
    assert out[0][1] == D("950.00")


def test_empirical_split_sums_exactly_and_spreads():
    prof = make_profile("A", "customer", [0, 7, 14])
    out = schedule_invoice(inv(date(2026, 12, 9), "100.00"), prof, "median", "empirical", CAL, AS_OF)
    assert [d for d, _ in out] == [date(2026, 12, 9), date(2026, 12, 16), date(2026, 12, 23)]
    assert [a for _, a in out] == [D("33.34"), D("33.33"), D("33.33")]
    assert sum(a for _, a in out) == D("100.00")


def test_empirical_scenario_shift():
    prof = make_profile("A", "customer", [0, 7, 14])  # median 7, p75 10.5 -> shift round(10.5) - 7 = 4
    out = schedule_invoice(inv(date(2026, 12, 9), "90.00"), prof, "p75", "empirical", CAL, AS_OF)
    assert [d for d, _ in out] == [date(2026, 12, 14), date(2026, 12, 21), date(2026, 12, 28)]


def test_empirical_merges_same_dates():
    prof = make_profile("A", "customer", [0, 0, 1])
    out = schedule_invoice(inv(date(2026, 12, 9), "10.00"), prof, "median", "empirical", CAL, AS_OF)
    assert out == [(date(2026, 12, 9), D("6.67")), (date(2026, 12, 10), D("3.33"))]


def test_unknown_method():
    with pytest.raises(ValueError):
        schedule_invoice(inv(date(2026, 12, 9)), ZERO_PROFILE, "median", "magic", CAL, AS_OF)


@pytest.mark.parametrize("amount", ["0.01", "0.02", "1.00", "999.99", "123456.78"])
@pytest.mark.parametrize("hist", [[0], [1, 2], [-5, 0, 5, 30], list(range(-3, 20))])
def test_empirical_split_always_sums(amount, hist):
    prof = make_profile("A", "customer", hist)
    out = schedule_invoice(inv(date(2026, 12, 20), amount), prof, "median", "empirical", CAL, AS_OF)
    assert sum(a for _, a in out) == D(amount)
    assert all(CAL.is_business_day(d) and d >= AS_OF for d, _ in out)

from datetime import date

import pytest

from cash_forecast.dates import (
    BusinessCalendar,
    add_months,
    day_in_month,
    month_end,
    parse_date,
    week_grid,
    weekday_index,
)

CAL = BusinessCalendar(["2026-12-25", "2027-01-01"])


def test_parse_date():
    assert parse_date("2026-12-07") == date(2026, 12, 7)
    assert parse_date(date(2026, 1, 1)) == date(2026, 1, 1)
    with pytest.raises(ValueError):
        parse_date("12/07/2026")


@pytest.mark.parametrize("name, idx", [("MON", 0), ("tue", 1), ("Wednesday", 2), ("SUN", 6), (4, 4)])
def test_weekday_index(name, idx):
    assert weekday_index(name) == idx


@pytest.mark.parametrize("bad", ["XYZ", 7, -1])
def test_weekday_index_bad(bad):
    with pytest.raises(ValueError):
        weekday_index(bad)


def test_month_helpers():
    assert month_end(2027, 2) == date(2027, 2, 28)
    assert month_end(2028, 2) == date(2028, 2, 29)
    assert day_in_month(2027, 2, 31) == date(2027, 2, 28)
    assert day_in_month(2026, 12, "last") == date(2026, 12, 31)
    assert add_months(2026, 12, 1) == (2027, 1)
    assert add_months(2026, 1, -1) == (2025, 12)
    assert add_months(2026, 11, 14) == (2028, 1)
    with pytest.raises(ValueError):
        day_in_month(2026, 1, 0)


@pytest.mark.parametrize(
    "d, ok",
    [(date(2026, 12, 7), True), (date(2026, 12, 12), False), (date(2026, 12, 13), False),
     (date(2026, 12, 25), False), (date(2027, 1, 1), False), (date(2026, 12, 24), True)],
)
def test_is_business_day(d, ok):
    assert CAL.is_business_day(d) is ok


@pytest.mark.parametrize(
    "d, conv, want",
    [
        (date(2026, 12, 12), "following", date(2026, 12, 14)),  # Saturday -> Monday
        (date(2026, 12, 12), "preceding", date(2026, 12, 11)),  # Saturday -> Friday
        (date(2026, 12, 25), "following", date(2026, 12, 28)),  # Friday holiday -> Monday
        (date(2026, 12, 25), "preceding", date(2026, 12, 24)),
        (date(2027, 1, 1), "preceding", date(2026, 12, 31)),
        (date(2027, 1, 1), "following", date(2027, 1, 4)),
        (date(2027, 1, 30), "modified_following", date(2027, 1, 29)),  # Sat at month end stays in January
        (date(2027, 1, 2), "modified_preceding", date(2027, 1, 4)),  # back would cross into December
        (date(2027, 1, 2), "none", date(2027, 1, 2)),
        (date(2026, 12, 9), "following", date(2026, 12, 9)),
    ],
)
def test_roll(d, conv, want):
    assert CAL.roll(d, conv) == want


def test_roll_unknown_convention():
    with pytest.raises(ValueError):
        CAL.roll(date(2026, 12, 12), "nearest")


def test_custom_weekend():
    cal = BusinessCalendar([], weekend=(4, 5))  # Friday-Saturday weekend
    assert cal.roll(date(2026, 12, 11), "following") == date(2026, 12, 13)


def test_week_grid_monday_start():
    g = week_grid(date(2026, 12, 7), "MON", 13)
    assert len(g) == 13
    assert g.start == date(2026, 12, 7)
    assert g.end == date(2027, 3, 7)
    assert g.weeks[0].end == date(2026, 12, 13)
    assert all((w2.start - w1.start).days == 7 for w1, w2 in zip(g.weeks, g.weeks[1:], strict=False))


def test_week_grid_mid_week_as_of_snaps_back():
    g = week_grid(date(2026, 12, 9), "MON", 13)  # Wednesday
    assert g.start == date(2026, 12, 7)
    assert g.as_of == date(2026, 12, 9)


@pytest.mark.parametrize(
    "ws, start", [("SUN", date(2026, 12, 6)), ("SAT", date(2026, 12, 5)), ("TUE", date(2026, 12, 1))]
)
def test_week_grid_other_starts(ws, start):
    assert week_grid(date(2026, 12, 7), ws, 4).start == start


def test_index_of():
    g = week_grid(date(2026, 12, 7), "MON", 13)
    assert g.index_of(date(2026, 12, 7)) == 1
    assert g.index_of(date(2026, 12, 13)) == 1
    assert g.index_of(date(2026, 12, 14)) == 2
    assert g.index_of(date(2027, 3, 7)) == 13
    assert g.index_of(date(2027, 3, 8)) is None
    assert g.index_of(date(2026, 11, 1)) == 1  # overdue items move into week 1


def test_week_grid_needs_a_week():
    with pytest.raises(ValueError):
        week_grid(date(2026, 12, 7), "MON", 0)


def test_week_contains():
    w = week_grid(date(2026, 12, 7)).weeks[1]
    assert w.contains(date(2026, 12, 20)) and not w.contains(date(2026, 12, 21))

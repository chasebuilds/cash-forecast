from decimal import Decimal as D

import pytest

from cash_forecast.money import allocate, cents, fmt, money_str, to_decimal


@pytest.mark.parametrize(
    "raw, want",
    [
        ("1,234.56", D("1234.56")),
        ("$99.10", D("99.10")),
        ("(42.00)", D("-42.00")),
        (" 7 ", D("7")),
        (8.5, D("8.5")),
        (3, D("3")),
        (D("1.005"), D("1.005")),
    ],
)
def test_to_decimal(raw, want):
    assert to_decimal(raw) == want


@pytest.mark.parametrize("bad", ["abc", "", "1.2.3", True])
def test_to_decimal_rejects(bad):
    with pytest.raises(ValueError):
        to_decimal(bad)


@pytest.mark.parametrize(
    "raw, want", [("1.005", "1.01"), ("1.004", "1.00"), ("-1.005", "-1.01"), ("2.5", "2.50"), ("0.125", "0.13")]
)
def test_cents_half_away_from_zero(raw, want):
    assert cents(D(raw)) == D(want)


def test_allocate_equal_split_with_leftover_cents():
    assert allocate(D("100.00"), [D(1)] * 3) == [D("33.34"), D("33.33"), D("33.33")]


def test_allocate_weighted():
    parts = allocate(D("1000.00"), [D("0.10"), D("0.50"), D("0.30"), D("0.10")])
    assert parts == [D("100.00"), D("500.00"), D("300.00"), D("100.00")]


def test_allocate_largest_remainder_goes_to_biggest_fraction():
    # 0.10 split 1:2 -> raw 3.333 and 6.667 cents; the leftover cent goes to the second part
    assert allocate(D("0.10"), [D(1), D(2)]) == [D("0.03"), D("0.07")]


def test_allocate_negative_total():
    parts = allocate(D("-10.00"), [D(1)] * 3)
    assert sum(parts) == D("-10.00")
    assert parts == [D("-3.34"), D("-3.33"), D("-3.33")]


def test_allocate_zero_weight_gets_nothing():
    assert allocate(D("5.00"), [D(0), D(1)]) == [D("0"), D("5.00")]


@pytest.mark.parametrize("weights", [[], [D(0), D(0)], [D(-1), D(2)]])
def test_allocate_bad_weights(weights):
    with pytest.raises(ValueError):
        allocate(D("1.00"), weights)


@pytest.mark.parametrize("total", ["0.01", "0.07", "99.99", "12345.67", "1000000.00"])
@pytest.mark.parametrize("k", [1, 2, 3, 7, 13])
def test_allocate_sums_exactly(total, k):
    parts = allocate(D(total), [D(i + 1) for i in range(k)])
    assert sum(parts) == D(total)
    assert all(p >= 0 for p in parts)


def test_fmt_and_money_str():
    assert fmt(D("1234567.891")) == "1,234,568"
    assert fmt(D("-1234.5"), 2) == "-1,234.50"
    assert fmt(D("-0.2")) == "0"
    assert money_str(D("-0.001")) == "0.00"
    assert money_str(D("12")) == "12.00"

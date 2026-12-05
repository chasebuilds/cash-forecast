import json
from datetime import date
from decimal import Decimal as D

import pytest

from cash_forecast.inputs import InputError
from cash_forecast.variance import ActualLine, compare, load_actuals, load_snapshot, mape, wape


def test_mape_hand_checked():
    # |110-100|/110 = 0.0909, |90-100|/90 = 0.1111 -> mean 0.1010 -> 10.1%
    assert mape([D(100), D(100)], [D(110), D(90)]) == (D("10.1"), 0)


def test_mape_zero_actual_guard():
    m, zeros = mape([D(100), D(50), D(0)], [D(80), D(0), D(0)])
    assert zeros == 2
    assert m == D("25.0")  # only the first week counts: 20 / 80


def test_mape_all_zero_actual_is_none():
    assert mape([D(5)], [D(0)]) == (None, 1)


def test_wape_hand_checked():
    # (10 + 10) / (110 + 90) = 10%
    assert wape([D(100), D(100)], [D(110), D(90)]) == D("10.0")
    assert wape([D(1)], [D(0)]) is None


def snapshot():
    def wk(i, start, end, rec, dis):
        return {"index": i, "start": start, "end": end, "receipts": rec, "disbursements": dis}

    weeks = [
        wk(1, "2026-11-23", "2026-11-29", {"ar_collections": "1000.00"}, {"payroll": "500.00", "rent": "0.00"}),
        wk(2, "2026-11-30", "2026-12-06", {"ar_collections": "2000.00"}, {"payroll": "500.00", "rent": "300.00"}),
        wk(3, "2026-12-07", "2026-12-13", {"ar_collections": "1500.00"}, {"payroll": "500.00"}),
    ]
    return {"tool": "cash-forecast", "as_of": "2026-11-23", "scenarios": {"base": {"weeks": weeks}}}


def actuals():
    return [
        ActualLine(date(2026, 11, 24), "ar_collections", "", D("800")),
        ActualLine(date(2026, 11, 26), "ar_collections", "", D("100")),
        ActualLine(date(2026, 12, 2), "ar_collections", "", D("2200")),
        ActualLine(date(2026, 11, 27), "payroll", "", D("500")),
        ActualLine(date(2026, 12, 4), "payroll", "", D("520")),
        ActualLine(date(2026, 12, 1), "rent", "", D("300")),
        ActualLine(date(2026, 12, 3), "bank_fees", "out", D("25")),
    ]


def test_compare_elapsed_weeks_and_variance():
    v = compare(snapshot(), actuals())
    # the latest actual (Fri 12-04) is in week 2, so weeks 1 and 2 count; week 3 has no actuals yet
    assert [w["index"] for w in v.weeks] == [1, 2] and v.through == date(2026, 12, 6)
    cats = {c.category: c for c in v.categories}
    ar = cats["ar_collections"]
    assert ar.forecast == [D("1000.00"), D("2000.00")] and ar.actual == [D("900.00"), D("2200.00")]
    assert ar.variance == [D("-100.00"), D("200.00")]
    # |900-1000|/900 = 0.1111, |2200-2000|/2200 = 0.0909 -> 10.1%
    assert ar.mape == D("10.1")
    assert cats["rent"].zero_actual_weeks == 1 and cats["rent"].mape == D("0.0")
    assert cats["bank_fees"].direction == "out" and cats["bank_fees"].forecast == [D(0), D(0)]
    assert cats["bank_fees"].mape == D("100.0")


def test_compare_net_flow():
    v = compare(snapshot(), actuals())
    assert v.net_forecast == [D("500.00"), D("1200.00")]
    assert v.net_actual == [D("400.00"), D("1355.00")]


def test_compare_through_date_and_unmatched():
    v = compare(snapshot(), actuals() + [ActualLine(date(2026, 12, 20), "payroll", "", D("1"))],
                through=date(2026, 12, 13))
    assert len(v.weeks) == 3 and v.unmatched == 1


def test_compare_errors():
    with pytest.raises(InputError, match="no forecast week"):
        compare(snapshot(), actuals(), through=date(2026, 11, 25))
    with pytest.raises(InputError, match="direction"):
        compare(snapshot(), [ActualLine(date(2026, 11, 24), "mystery", "", D(1))], through=date(2026, 11, 29))
    with pytest.raises(InputError, match="scenario"):
        compare(snapshot(), actuals(), scenario="upside")
    with pytest.raises(InputError):
        compare(snapshot(), [])


def test_load_snapshot_and_actuals(tmp_path):
    p = tmp_path / "snap.json"
    p.write_text(json.dumps(snapshot()), encoding="utf-8")
    assert load_snapshot(p)["as_of"] == "2026-11-23"
    bad = tmp_path / "bad.json"
    bad.write_text('{"tool": "other"}', encoding="utf-8")
    with pytest.raises(InputError, match="not a cash-forecast"):
        load_snapshot(bad)
    with pytest.raises(InputError):
        load_snapshot(tmp_path / "missing.json")
    a = tmp_path / "a.csv"
    a.write_text("date,category,amount\n2026-11-24,ar_collections,\"1,000.00\"\n\n", encoding="utf-8")
    assert load_actuals(a) == [ActualLine(date(2026, 11, 24), "ar_collections", "", D("1000.00"))]
    a.write_text("date,amount\n", encoding="utf-8")
    with pytest.raises(InputError, match="category"):
        load_actuals(a)
    a.write_text("date,category,direction,amount\n2026-11-24,x,up,1\n", encoding="utf-8")
    with pytest.raises(InputError, match="row 2"):
        load_actuals(a)

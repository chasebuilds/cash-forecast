"""Property-style tests driven by random.Random with fixed seeds (no hypothesis dependency)."""

import random
from datetime import date, timedelta
from decimal import Decimal as D

import pytest
from conftest import run

from cash_forecast.ar import make_profile, percentile
from cash_forecast.dates import ROLLS, BusinessCalendar
from cash_forecast.engine import SCENARIOS
from cash_forecast.money import allocate

SEEDS = [3, 17, 101, 2026]


@pytest.mark.parametrize("seed", SEEDS)
def test_allocate_random(seed):
    rng = random.Random(seed)
    for _ in range(200):
        total = D(rng.randint(-10_000_000, 10_000_000)) / 100
        weights = [D(rng.randint(0, 1000)) / 100 for _ in range(rng.randint(1, 15))]
        if sum(weights) == 0:
            weights[0] = D(1)
        parts = allocate(total, weights)
        assert sum(parts) == total
        assert len(parts) == len(weights)
        # every part is within one cent of its exact share
        wsum = sum(weights)
        for p, w in zip(parts, weights, strict=True):
            assert abs(p - total * w / wsum) < D("0.01")


@pytest.mark.parametrize("seed", SEEDS)
def test_percentile_random(seed):
    rng = random.Random(seed)
    for _ in range(200):
        vals = [rng.randint(-20, 90) for _ in range(rng.randint(1, 25))]
        p = make_profile("c", "customer", vals)
        assert min(vals) <= p.p25 <= p.median <= p.p75 <= max(vals)
        qs = sorted(D(rng.randint(0, 100)) / 100 for _ in range(3))
        got = [percentile(vals, q) for q in qs]
        assert got == sorted(got)


@pytest.mark.parametrize("seed", SEEDS)
def test_roll_random(seed):
    rng = random.Random(seed)
    base = date(2026, 1, 1)
    hol = [base + timedelta(days=rng.randint(0, 730)) for _ in range(30)]
    cal = BusinessCalendar(hol)
    for _ in range(300):
        d = base + timedelta(days=rng.randint(0, 730))
        for conv in ROLLS[1:]:
            r = cal.roll(d, conv)
            assert cal.is_business_day(r)
            if cal.is_business_day(d):
                assert r == d
        assert cal.roll(d, "following") >= d >= cal.roll(d, "preceding")
        for conv in ("modified_following", "modified_preceding"):
            r = cal.roll(d, conv)
            assert r.month == d.month or abs((r - d).days) <= 10


def random_dataset(rng):
    as_of = date(2026, 12, 7)
    cust = [f"Cust {i}" for i in range(rng.randint(1, 8))]
    hist = [["customer", "invoice_id", "invoice_date", "due_date", "paid_date", "amount"]]
    for i in range(rng.randint(0, 40)):
        c = rng.choice(cust)
        inv = as_of - timedelta(days=rng.randint(60, 300))
        due = inv + timedelta(days=30)
        hist.append([c, f"H{i}", inv, due, due + timedelta(days=rng.randint(-5, 45)), "100"])
    ar = [["customer", "invoice_id", "invoice_date", "due_date", "amount"]]
    for i in range(rng.randint(0, 20)):
        inv = as_of - timedelta(days=rng.randint(0, 60))
        ar.append([rng.choice(cust), f"I{i}", inv, inv + timedelta(days=rng.choice([15, 30, 45])),
                   f"{rng.randint(100, 900000) / 100:.2f}"])
    ap = [["vendor", "bill_id", "bill_date", "amount", "terms"]]
    for i in range(rng.randint(0, 15)):
        ap.append([f"Vendor {rng.randint(1, 5)}", f"B{i}", as_of - timedelta(days=rng.randint(0, 40)),
                   f"{rng.randint(100, 500000) / 100:.2f}", rng.choice(["2/10 net 30", "net 30", "1/15 net 45"])])
    pipe = [["week_start", "sales", "purchases"]]
    for k in range(13):
        pipe.append([as_of + timedelta(days=7 * k), rng.randint(0, 50000), rng.randint(0, 20000)])
    one = [["date", "description", "category", "direction", "amount"],
           [as_of + timedelta(days=rng.randint(0, 80)), "Big buy", "capex", "out", rng.randint(0, 90000)]]
    extra = f"""
[revolver]
enabled = true
limit = "{rng.randint(0, 100000)}"
rate_pct = "{rng.choice(['0', '6.5', '12'])}"
opening_balance = "{rng.randint(0, 20000)}"
draw_increment = "{rng.choice(['0.01', '1000', '5000'])}"
repay_cushion = "{rng.randint(0, 10000)}"

[ar]
method = "{rng.choice(['point', 'empirical'])}"
min_history = {rng.randint(1, 4)}
"""
    return dict(min_cash=str(rng.randint(0, 40000)), holidays='["2026-12-25", "2027-01-01"]', extra=extra,
                accounts=(("Op", str(rng.randint(0, 80000))),), ar_history=hist, ar_open=ar, ap_open=ap,
                pipeline=pipe, oneoffs=one)


@pytest.mark.parametrize("seed", range(12))
def test_random_forecasts_reconcile_and_order(tmp_path, seed):
    rng = random.Random(1000 + seed)
    fc = run(tmp_path, **random_dataset(rng))
    for name in SCENARIOS:
        r = fc.results[name]
        for w in r.weeks:
            assert w.reconciles()
            assert w.revolver_close >= 0
            assert w.revolver_close <= max(fc.dataset.config.revolver.limit, fc.dataset.config.revolver.opening_balance)
            assert w.breach == (w.closing < fc.dataset.config.min_cash)
        rec = sum(ln.amount for ln in r.lines if ln.direction == "in")
        assert rec == sum(w.total_receipts for w in r.weeks)
    b, d, u = (fc.results[n] for n in ("base", "downside", "upside"))
    cum = {n: D(0) for n in SCENARIOS}
    for i in range(13):
        for n in SCENARIOS:
            cum[n] += fc.results[n].weeks[i].total_receipts
        assert cum["downside"] <= cum["base"] <= cum["upside"]

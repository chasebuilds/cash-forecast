"""JSON, text and CSV renderers. None of them write local paths."""

from __future__ import annotations

import csv
import io
import json
from decimal import Decimal

from . import __version__
from .ap import ACTIONS
from .engine import SCENARIOS, Forecast, ScenarioResult, label
from .money import fmt, money_str
from .variance import VarianceReport

ZERO = Decimal(0)


def _m(x: Decimal) -> str:
    return money_str(x)


def _pct(x: Decimal | None) -> str | None:
    return None if x is None else f"{x}"


def band(fc: Forecast) -> list[dict]:
    out = []
    for i, wk in enumerate(fc.grid.weeks):
        vals = {n: fc.results[n].weeks[i] for n in SCENARIOS}
        closes = [v.closing for v in vals.values()]
        out.append({
            "week": wk.index, "start": wk.start.isoformat(),
            **{n: _m(v.closing) for n, v in vals.items()},
            "low": _m(min(closes)), "high": _m(max(closes)),
            "net_cash": {n: _m(v.net_cash) for n, v in vals.items()},
        })
    return out


def _summary(r: ScenarioResult, fc: Forecast) -> dict:
    low = r.lowest
    return {
        "opening_cash": _m(fc.dataset.opening_cash),
        "ending_cash": _m(r.ending_cash),
        "ending_revolver": _m(r.weeks[-1].revolver_close),
        "ending_net_cash": _m(r.weeks[-1].net_cash),
        "lowest_cash": _m(low.closing),
        "lowest_week": low.index,
        "total_receipts": _m(sum((w.total_receipts for w in r.weeks), ZERO)),
        "total_disbursements": _m(sum((w.total_disbursements for w in r.weeks), ZERO)),
        "total_draws": _m(sum((w.draw for w in r.weeks), ZERO)),
        "total_repayments": _m(sum((w.repay for w in r.weeks), ZERO)),
        "peak_revolver": _m(r.peak_revolver),
        "revolver_interest": _m(r.total_interest),
        "draw_weeks": r.draw_weeks,
        "breach_weeks": r.breach_weeks,
        "haircut_uncollected": _m(r.haircut),
        "receipts_after_horizon": _m(sum((ln.amount for ln in r.beyond if ln.direction == "in"), ZERO)),
        "disbursements_after_horizon": _m(sum((ln.amount for ln in r.beyond if ln.direction == "out"), ZERO)),
    }


def _week(w) -> dict:
    return {
        "index": w.index, "start": w.start.isoformat(), "end": w.end.isoformat(),
        "opening": _m(w.opening),
        "receipts": {k: _m(v) for k, v in sorted(w.receipts.items())},
        "disbursements": {k: _m(v) for k, v in sorted(w.disbursements.items())},
        "total_receipts": _m(w.total_receipts), "total_disbursements": _m(w.total_disbursements),
        "net_flow": _m(w.net_flow), "draw": _m(w.draw), "repay": _m(w.repay), "closing": _m(w.closing),
        "revolver_open": _m(w.revolver_open), "revolver_close": _m(w.revolver_close), "net_cash": _m(w.net_cash),
        "draw_needed": w.draw_needed, "breach": w.breach, "shortfall": _m(w.shortfall),
    }


def _line(ln) -> dict:
    return {"week": ln.week, "date": ln.date.isoformat(), "direction": ln.direction, "category": ln.category,
            "amount": _m(ln.amount), "source": ln.source, "ref": ln.ref, "counterparty": ln.counterparty,
            "note": ln.note}


def collections(fc: Forecast) -> list[dict]:
    base = fc.results["base"].collections
    rows = []
    for cust in sorted(base, key=lambda c: (-base[c].open_amount, c)):
        b = base[cust]
        p = b.profile
        rows.append({
            "customer": cust, "invoices": b.invoices, "history_n": b.history_n, "profile": p.source,
            "median_days_late": f"{p.median}", "p25_days_late": f"{p.p25}", "p75_days_late": f"{p.p75}",
            "open": _m(b.open_amount), "overdue": _m(b.overdue_amount),
            "by_week": [_m(x) for x in b.by_week], "after_horizon": _m(b.beyond),
            "in_horizon": {n: _m(fc.results[n].collections[cust].in_horizon) for n in SCENARIOS},
        })
    return rows


def payables(fc: Forecast) -> dict:
    plan = fc.ap_plan
    bills = []
    for d in sorted(plan.decisions, key=lambda d: (d.pay_date or d.bill.due_date, d.bill.vendor, d.bill.bill_id)):
        bills.append({
            "vendor": d.bill.vendor, "bill_id": d.bill.bill_id, "bill_date": d.bill.bill_date.isoformat(),
            "due_date": d.bill.due_date.isoformat(), "amount": _m(d.bill.amount), "terms": d.bill.terms,
            "action": d.action, "action_label": ACTIONS[d.action],
            "pay_date": d.pay_date.isoformat() if d.pay_date else None,
            "week": fc.grid.index_of(d.pay_date) if d.pay_date else None,
            "pay_amount": _m(d.pay_amount), "discount": _m(d.discount),
            "annualized_rate_pct": f"{(d.rate * 100).quantize(Decimal('0.1'))}" if d.terms.has_discount else None,
            "overdue": d.overdue,
        })
    counts: dict[str, int] = {}
    for d in plan.decisions:
        counts[d.action] = counts.get(d.action, 0) + 1
    return {
        "summary": {"discounts_taken": _m(plan.discounts_taken), "discounts_missed": _m(plan.discounts_missed),
                    "held": _m(plan.held), "counts": dict(sorted(counts.items()))},
        "bills": bills,
    }


def assumptions(fc: Forecast) -> dict:
    cfg = fc.dataset.config
    rv = cfg.revolver
    port = fc.portfolio
    return {
        "week_start": cfg.week_start, "weeks": cfg.weeks, "receipt_roll": cfg.receipt_roll,
        "payment_roll": cfg.payment_roll, "holidays": [h.isoformat() for h in cfg.holidays],
        "min_cash": _m(cfg.min_cash),
        "revolver": {"enabled": rv.enabled, "limit": _m(rv.limit), "rate_pct": f"{rv.rate_pct}",
                     "opening_balance": _m(rv.opening_balance), "draw_increment": _m(rv.draw_increment),
                     "auto_repay": rv.auto_repay, "repay_cushion": _m(rv.repay_cushion), "day_count": rv.day_count},
        "ar": {"method": cfg.ar_method, "min_history": cfg.ar_min_history,
               "portfolio": None if port is None else {"n": port.n, "median": f"{port.median}", "p25": f"{port.p25}",
                                                       "p75": f"{port.p75}"}},
        "ap": {"take_discounts": cfg.ap_take_discounts, "discount_buffer": _m(cfg.ap_discount_buffer),
               "hold_vendors": list(cfg.ap_hold_vendors), "day_count": cfg.ap_day_count,
               "purchase_lag_weeks": cfg.ap_purchase_lag_weeks},
        "pipeline_lag": [f"{x}" for x in cfg.pipeline_lag],
        "payroll": [{"name": g.name, "frequency": g.frequency, "gross": _m(g.gross),
                     "employer_tax_pct": f"{g.employer_tax_pct}"} for g in cfg.payroll],
        "scenarios": {n: {"lateness": s.lateness, "haircut_pct": f"{s.haircut_pct}",
                          "pipeline_factor": f"{s.pipeline_factor}"} for n, s in cfg.scenarios.items()},
        "inputs": {"accounts": len(fc.dataset.accounts), "open_invoices": len(fc.dataset.ar_open),
                   "paid_invoices": len(fc.dataset.ar_history), "customers_with_profile": len(fc.profiles),
                   "open_bills": len(fc.dataset.ap_open), "recurring_items": len(fc.dataset.recurring),
                   "one_off_items": len(fc.dataset.oneoffs), "pipeline_weeks": len(fc.dataset.pipeline)},
    }


def variance_dict(v: VarianceReport) -> dict:
    return {
        "prior_as_of": v.prior_as_of.isoformat(), "through": v.through.isoformat(), "scenario": v.scenario,
        "weeks": [{"index": w["index"], "start": w["start"], "end": w["end"]} for w in v.weeks],
        "categories": [{"category": c.category, "direction": c.direction,
                        "forecast": [_m(x) for x in c.forecast], "actual": [_m(x) for x in c.actual],
                        "variance": [_m(x) for x in c.variance], "total_forecast": _m(c.total_forecast),
                        "total_actual": _m(c.total_actual), "mape_pct": _pct(c.mape), "wape_pct": _pct(c.wape),
                        "zero_actual_weeks": c.zero_actual_weeks} for c in v.categories],
        "net_forecast": [_m(x) for x in v.net_forecast], "net_actual": [_m(x) for x in v.net_actual],
        "net_mape_pct": _pct(v.net_mape), "unmatched_actual_lines": v.unmatched,
    }


def to_dict(fc: Forecast, scenarios: tuple[str, ...] = SCENARIOS, variance: VarianceReport | None = None) -> dict:
    cfg = fc.dataset.config
    out = {
        "tool": "cash-forecast", "version": __version__, "company": cfg.company, "currency": cfg.currency,
        "as_of": fc.as_of.isoformat(), "min_cash": _m(cfg.min_cash), "opening_cash": _m(fc.dataset.opening_cash),
        "accounts": [{"account": a.name, "balance": _m(a.balance), "include": a.include} for a in fc.dataset.accounts],
        "weeks": [{"index": w.index, "start": w.start.isoformat(), "end": w.end.isoformat()} for w in fc.grid.weeks],
        "scenarios": {},
        "band": band(fc),
        "collections": collections(fc),
        "payables": payables(fc),
        "assumptions": assumptions(fc),
        "reconciled": all(w.reconciles() for r in fc.results.values() for w in r.weeks),
    }
    for n in scenarios:
        r = fc.results[n]
        out["scenarios"][n] = {"summary": _summary(r, fc), "weeks": [_week(w) for w in r.weeks],
                               "lines": [_line(ln) for ln in r.lines]}
    if variance is not None:
        out["variance"] = variance_dict(variance)
    return out


def to_json(fc: Forecast, scenarios=SCENARIOS, variance=None) -> str:
    return json.dumps(to_dict(fc, scenarios, variance), indent=2) + "\n"


# ---------- grid rows shared by text and CSV ----------

def grid_rows(fc: Forecast, name: str) -> list[tuple[str, str, str, list[Decimal]]]:
    """(section, key, label, 13 values) rows for one scenario."""
    r = fc.results[name]
    rec, dis = fc.categories()
    ws = r.weeks
    rows = [("cash", "opening", "Opening cash", [w.opening for w in ws])]
    rows += [("receipts", c, label(c), [w.receipts.get(c, ZERO) for w in ws]) for c in rec]
    rows.append(("receipts", "total_receipts", "Total receipts", [w.total_receipts for w in ws]))
    rows += [("disbursements", c, label(c), [w.disbursements.get(c, ZERO) for w in ws]) for c in dis]
    rows.append(("disbursements", "total_disbursements", "Total disbursements", [w.total_disbursements for w in ws]))
    rows.append(("cash", "net_flow", "Net cash flow", [w.net_flow for w in ws]))
    rows.append(("revolver", "draw", "Revolver draw", [w.draw for w in ws]))
    rows.append(("revolver", "repay", "Revolver repayment", [w.repay for w in ws]))
    rows.append(("cash", "closing", "Closing cash", [w.closing for w in ws]))
    rows.append(("revolver", "balance", "Revolver balance", [w.revolver_close for w in ws]))
    rows.append(("cash", "net_cash", "Cash net of revolver", [w.net_cash for w in ws]))
    return rows


_TOTALLED = {"receipts", "disbursements", "revolver"}


def _row_total(section: str, key: str, vals: list[Decimal]) -> Decimal | None:
    if key == "opening":
        return vals[0]
    if key in ("closing", "net_cash", "balance"):
        return vals[-1]
    if section in _TOTALLED or key == "net_flow":
        return sum(vals, ZERO)
    return None


def to_csv_grid(fc: Forecast, scenarios=SCENARIOS) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(["scenario", "section", "category", "label"] + [wk.start.isoformat() for wk in fc.grid.weeks]
               + ["total"])
    for n in scenarios:
        for section, key, lab, vals in grid_rows(fc, n):
            t = _row_total(section, key, vals)
            w.writerow([n, section, key, lab] + [_m(v) for v in vals] + ["" if t is None else _m(t)])
    return buf.getvalue()


def to_csv_lines(fc: Forecast, scenarios=SCENARIOS) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(["scenario", "week", "week_start", "date", "direction", "category", "amount", "source", "ref",
                "counterparty", "note"])
    for n in scenarios:
        for ln in fc.results[n].lines:
            w.writerow([n, ln.week, fc.grid.weeks[ln.week - 1].start.isoformat(), ln.date.isoformat(), ln.direction,
                        ln.category, _m(ln.amount), ln.source, ln.ref, ln.counterparty, ln.note])
    return buf.getvalue()


def to_text(fc: Forecast, scenarios=SCENARIOS, variance: VarianceReport | None = None) -> str:
    cfg = fc.dataset.config
    out = io.StringIO()
    p = lambda s="": out.write(s + "\n")  # noqa: E731
    p(f"{cfg.company}: 13-week cash forecast ({cfg.currency}), as of {fc.as_of.isoformat()}")
    p(f"Weeks start {cfg.week_start}, {fc.grid.start.isoformat()} to {fc.grid.end.isoformat()}. "
      f"Minimum cash {fmt(cfg.min_cash)}. Opening cash {fmt(fc.dataset.opening_cash)}.")
    p()
    p("Scenario summary")
    p(f"  {'scenario':<10}{'ending cash':>14}{'lowest cash':>14}{'low wk':>8}{'peak revolver':>15}"
      f"{'draw wks':>10}{'breach wks':>12}")
    for n in scenarios:
        r = fc.results[n]
        p(f"  {n:<10}{fmt(r.ending_cash):>14}{fmt(r.lowest.closing):>14}{r.lowest.index:>8}"
          f"{fmt(r.peak_revolver):>15}{len(r.draw_weeks):>10}{len(r.breach_weeks):>12}")
    for n in scenarios:
        p()
        p(f"13-week grid: {n} (whole {cfg.currency})")
        head = f"{'':<26}" + "".join(f"{wk.start.strftime('%m-%d'):>10}" for wk in fc.grid.weeks) + f"{'total':>11}"
        p(head)
        for section, key, lab, vals in grid_rows(fc, n):
            t = _row_total(section, key, vals)
            p(f"{lab[:25]:<26}" + "".join(f"{fmt(v):>10}" for v in vals) + f"{'' if t is None else fmt(t):>11}")
        r = fc.results[n]
        flags = []
        if r.draw_weeks:
            flags.append("revolver draw in week(s) " + ", ".join(map(str, r.draw_weeks)))
        if r.breach_weeks:
            flags.append("BELOW MINIMUM even after a full draw in week(s) " + ", ".join(map(str, r.breach_weeks)))
        if flags:
            p("  Flags: " + "; ".join(flags))
    p()
    p("Ending cash band (closing cash by scenario)")
    p(f"  {'week':<6}{'start':<12}{'downside':>12}{'base':>12}{'upside':>12}")
    for b in band(fc):
        p(f"  {b['week']:<6}{b['start']:<12}{fmt(Decimal(b['downside'])):>12}{fmt(Decimal(b['base'])):>12}"
          f"{fmt(Decimal(b['upside'])):>12}")
    plan = fc.ap_plan
    p()
    p(f"Payables: discounts taken {fmt(plan.discounts_taken, 2)}, discounts missed {fmt(plan.discounts_missed, 2)}, "
      f"held {fmt(plan.held, 2)}")
    for d in plan.decisions:
        if d.action == "take_discount":
            p(f"  take {d.bill.terms:<14} {d.bill.vendor:<28} {d.bill.bill_id:<8} pay {d.pay_date.isoformat()} "
              f"save {fmt(d.discount, 2):>9}  ({(d.rate * 100).quantize(Decimal('0.1'))}% annualized)")
    if variance is not None:
        p()
        p(text_variance(variance))
    p()
    p("Planning estimate from the inputs given; not financial advice.")
    return out.getvalue()


def text_variance(v: VarianceReport) -> str:
    out = io.StringIO()
    p = lambda s="": out.write(s + "\n")  # noqa: E731
    p(f"Variance: prior forecast as of {v.prior_as_of.isoformat()} vs actuals through {v.through.isoformat()} "
      f"({len(v.weeks)} elapsed week(s), {v.scenario} scenario)")
    p(f"  {'category':<26}{'dir':<5}{'forecast':>12}{'actual':>12}{'variance':>12}{'MAPE %':>9}{'WAPE %':>9}"
      f"{'zero wks':>9}")
    for c in v.categories:
        p(f"  {label(c.category)[:25]:<26}{c.direction:<5}{fmt(c.total_forecast):>12}{fmt(c.total_actual):>12}"
          f"{fmt(c.total_actual - c.total_forecast):>12}{c.mape if c.mape is not None else 'n/a':>9}"
          f"{c.wape if c.wape is not None else 'n/a':>9}{c.zero_actual_weeks:>9}")
    p(f"  Net cash flow MAPE: {v.net_mape if v.net_mape is not None else 'n/a'}%")
    if v.unmatched:
        p(f"  {v.unmatched} actual line(s) fell outside the snapshot weeks and were ignored.")
    return out.getvalue().rstrip("\n")


def csv_variance(v: VarianceReport) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(["week", "week_start", "category", "direction", "forecast", "actual", "variance"])
    for c in v.categories:
        for i, wk in enumerate(v.weeks):
            w.writerow([wk["index"], wk["start"], c.category, c.direction, _m(c.forecast[i]), _m(c.actual[i]),
                        _m(c.actual[i] - c.forecast[i])])
    w.writerow([])
    w.writerow(["category", "direction", "total_forecast", "total_actual", "mape_pct", "wape_pct",
                "zero_actual_weeks"])
    for c in v.categories:
        w.writerow([c.category, c.direction, _m(c.total_forecast), _m(c.total_actual),
                    "" if c.mape is None else c.mape, "" if c.wape is None else c.wape, c.zero_actual_weeks])
    return buf.getvalue()

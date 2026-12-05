"""Deterministic synthetic demo data for a fictional company, Example Supply Co.

Every name here is made up. The generator uses ``random.Random`` with a fixed seed and
never hashes strings, so the files are byte-identical on every machine and Python version.
"""

from __future__ import annotations

import csv
import random
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

SEED = 20261207
AS_OF = date(2026, 12, 7)
PRIOR_AS_OF = date(2026, 11, 23)

_FIRST = ["Alder", "Birchline", "Cobalt", "Driftwood", "Elmstead", "Fernhill", "Granite", "Hollow Oak", "Ironleaf",
          "Juniper", "Kettle", "Larkspur", "Millrace", "Northgate", "Oxbow", "Pinecrest", "Quarry", "Redfern",
          "Saltmarsh", "Thistle", "Upland", "Vervain", "Willowmere", "Yarrow"]
_KIND = ["Builders", "Cafe", "Dental Studio", "Fitness", "Hardware", "Landscaping", "Market", "Print Shop",
         "Property Care", "Bakery", "Auto Works", "Veterinary", "Outfitters", "Florist", "Brewing", "Clinic"]
_VENDOR_KIND = ["Packaging", "Freight", "Fasteners", "Paper Goods", "Janitorial Supply", "Steel Stock", "Labels",
                "Pallets", "Chemicals", "Safety Gear", "Office Supply", "Electrical", "Plumbing Parts", "Tooling",
                "Fuel Service"]

HEADER = {
    "accounts.csv": ["account", "balance", "include"],
    "ar_open.csv": ["customer", "invoice_id", "invoice_date", "due_date", "amount"],
    "ar_history.csv": ["customer", "invoice_id", "invoice_date", "due_date", "paid_date", "amount"],
    "ap_open.csv": ["vendor", "bill_id", "bill_date", "due_date", "amount", "terms", "hold"],
    "recurring.csv": ["name", "category", "direction", "amount", "frequency", "day", "months", "start", "end"],
    "oneoffs.csv": ["date", "description", "category", "direction", "amount"],
    "pipeline.csv": ["week_start", "sales", "purchases"],
}

CONFIG = """# Example Supply Co. (fictional) 13-week cash forecast settings.
[company]
name = "Example Supply Co."
currency = "USD"

[forecast]
weeks = 13
week_start = "MON"
receipt_roll = "following"   # customer receipts that land on a weekend or holiday move to the next business day
payment_roll = "preceding"   # payments move to the previous business day so they are not late
holidays = ["2026-12-25", "2027-01-01", "2027-01-18", "2027-02-15"]

[cash]
min_cash = "75000"

[revolver]
enabled = true
limit = "250000"
rate_pct = "8.5"
opening_balance = "40000"
draw_increment = "5000"
auto_repay = true
repay_cushion = "25000"
day_count = 365

[ar]
method = "point"     # or "empirical" to spread each invoice over the customer's history
min_history = 3

[ap]
take_discounts = true
discount_buffer = "10000"
hold_vendors = ["Quarry Pallets"]
day_count = 365
purchase_lag_weeks = 4

[pipeline]
# share of each week's new invoicing collected 0, 1, 2, ... weeks later
lag_weeks = ["0", "0.05", "0.15", "0.30", "0.30", "0.15", "0.05"]

[[payroll]]
name = "Hourly crew"
frequency = "biweekly"
anchor = "2026-12-11"
gross = "46000"
employer_tax_pct = "7.65"

[[payroll]]
name = "Salaried staff"
frequency = "semimonthly"
days = ["15", "last"]
gross = "31000"
employer_tax_pct = "7.65"

[scenarios.base]
lateness = "median"
haircut_pct = "0"
pipeline_factor = "1.00"

[scenarios.downside]
lateness = "p75"
haircut_pct = "5"
pipeline_factor = "0.85"

[scenarios.upside]
lateness = "p25"
haircut_pct = "0"
pipeline_factor = "1.10"
"""


def _money(rng: random.Random, lo: int, hi: int) -> str:
    return f"{Decimal(rng.randint(lo * 100, hi * 100)) / 100:.2f}"


def _names(rng: random.Random, kinds: list[str], n: int) -> list[str]:
    combos = [f"{a} {k}" for a in _FIRST for k in kinds]
    rng.shuffle(combos)
    return sorted(combos[:n])


def build_rows(seed: int = SEED) -> dict[str, list[list[str]]]:
    rng = random.Random(seed)
    rows: dict[str, list[list[str]]] = {k: [] for k in HEADER}
    rows["accounts.csv"] = [
        ["Operating checking", "176350.18", "yes"],
        ["Payroll checking", "24200.00", "yes"],
        ["Tax reserve savings", "60000.00", "no"],
    ]

    customers = _names(rng, _KIND, 40)
    inv_no = 5000
    for ci, cust in enumerate(customers):
        terms = rng.choice([15, 30, 30, 30, 45])
        habit = rng.choice([-3, 0, 2, 5, 8, 12, 18, 25, 35])
        spread = rng.choice([2, 4, 7, 10])
        size = rng.choice([1500, 2600, 4000, 6000, 8500])
        new_customer = ci % 13 == 7  # three customers have no payment history yet
        if not new_customer:
            for _ in range(rng.randint(3, 14)):
                inv_no += 1
                idate = date(2026, 1, 5) + timedelta(days=rng.randint(0, 290))
                due = idate + timedelta(days=terms)
                late = habit + rng.randint(-spread, spread)
                paid = due + timedelta(days=late)
                if paid >= date(2026, 11, 20) or paid <= idate:
                    continue
                rows["ar_history.csv"].append([cust, f"INV-{inv_no}", idate.isoformat(), due.isoformat(),
                                               paid.isoformat(), _money(rng, size // 2, size * 2)])
        for _ in range(rng.randint(1, 3)):
            inv_no += 1
            idate = AS_OF - timedelta(days=rng.randint(2, 48))
            rows["ar_open.csv"].append([cust, f"INV-{inv_no}", idate.isoformat(),
                                        (idate + timedelta(days=terms)).isoformat(), _money(rng, size // 2, size * 2)])
    rows["ar_history.csv"].sort(key=lambda r: (r[0], r[2], r[1]))
    rows["ar_open.csv"].sort(key=lambda r: (r[0], r[2], r[1]))

    vendors = _names(rng, _VENDOR_KIND, 30)
    if "Quarry Pallets" not in vendors:
        vendors[0] = "Quarry Pallets"
        vendors.sort()
    bill_no = 700
    for v in vendors:
        terms = rng.choice(["2/10 net 30", "1/10 net 30", "net 30", "net 30", "net 15", "net 45", "1.5/15 net 45"])
        for _ in range(rng.randint(1, 4)):
            bill_no += 1
            bdate = AS_OF - timedelta(days=rng.randint(0, 40))
            net = int(terms.split("net")[1])
            rows["ap_open.csv"].append([v, f"B-{bill_no}", bdate.isoformat(),
                                        (bdate + timedelta(days=net)).isoformat(), _money(rng, 600, 5200), terms, ""])
    rows["ap_open.csv"].sort(key=lambda r: (r[3], r[0], r[1]))

    rows["recurring.csv"] = [
        ["Warehouse lease", "rent", "out", "14500.00", "monthly", "1", "", "", ""],
        ["Forklift loan", "debt_service", "out", "3200.00", "monthly", "15", "", "", ""],
        ["Delivery van loan", "debt_service", "out", "1150.00", "monthly", "20", "", "", ""],
        ["Accounting software", "subscriptions", "out", "420.00", "monthly", "3", "", "", ""],
        ["Inventory system", "subscriptions", "out", "890.00", "monthly", "10", "", "", ""],
        ["Phones and internet", "subscriptions", "out", "610.00", "monthly", "last", "", "", ""],
        ["Fuel cards", "other_disbursements", "out", "2300.00", "weekly", "FRI", "", "", ""],
        ["General liability insurance", "insurance", "out", "9800.00", "quarterly", "5", "1;4;7;10", "", ""],
        ["Estimated income tax", "taxes", "out", "26000.00", "quarterly", "15", "1;4;6;9", "", ""],
        ["Scrap metal rebate", "other_receipts", "in", "650.00", "biweekly", "WED", "", "2026-12-02", ""],
    ]
    rows["oneoffs.csv"] = [
        ["2026-12-28", "Replacement box truck", "capex", "out", "68000.00"],
        ["2026-12-31", "Year-end bonuses", "payroll", "out", "18000.00"],
        ["2027-01-22", "Insurance claim settlement", "other_receipts", "in", "12400.00"],
        ["2027-02-10", "Racking upgrade", "capex", "out", "21500.00"],
    ]
    start = AS_OF - timedelta(days=AS_OF.weekday())
    for k in range(13):
        wk = start + timedelta(days=7 * k)
        season = Decimal("0.80") if wk.month == 12 and wk.day > 20 else Decimal("1.00")
        sales = (Decimal(rng.randint(8200000, 9800000)) / 100 * season).quantize(Decimal("0.01"))
        purchases = (sales * Decimal("0.36")).quantize(Decimal("0.01"))
        rows["pipeline.csv"].append([wk.isoformat(), f"{sales:.2f}", f"{purchases:.2f}"])
    return rows


def write_dataset(out_dir: str | Path, seed: int = SEED) -> Path:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / "config.toml").write_text(CONFIG, encoding="utf-8", newline="\n")
    for name, rows in build_rows(seed).items():
        with (out / name).open("w", encoding="utf-8", newline="") as fh:
            w = csv.writer(fh, lineterminator="\n")
            w.writerow(HEADER[name])
            w.writerows(rows)
    return out


def synthetic_actuals(snapshot: dict, through: date, seed: int = SEED) -> list[list[str]]:
    """Make actual cash lines for the elapsed weeks of a prior snapshot: forecast times noise."""
    rng = random.Random(seed + 1)
    out: list[list[str]] = []
    base = snapshot["scenarios"]["base"]
    for wk in base["weeks"]:
        end = date.fromisoformat(wk["end"])
        if end > through:
            continue
        for direction, key in (("in", "receipts"), ("out", "disbursements")):
            for cat, amt in sorted(wk[key].items()):
                f = Decimal(amt)
                if not f:
                    continue
                noise = Decimal(rng.randint(-18, 12)) / 100 if direction == "in" else Decimal(rng.randint(-6, 9)) / 100
                a = (f * (1 + noise)).quantize(Decimal("0.01"))
                day = date.fromisoformat(wk["start"]) + timedelta(days=rng.randint(0, 4))
                out.append([day.isoformat(), cat, direction, f"{a:.2f}"])
    out.sort()
    return out

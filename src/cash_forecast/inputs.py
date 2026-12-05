"""Load the TOML config and CSV inputs into plain dataclasses.

Every CSV is optional except ``accounts.csv``. Amounts are parsed as Decimal.
"""

from __future__ import annotations

import csv
import tomllib
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

from .dates import ROLLS, parse_date, weekday_index
from .money import to_decimal

FILES = {
    "config": "config.toml",
    "accounts": "accounts.csv",
    "ar_open": "ar_open.csv",
    "ar_history": "ar_history.csv",
    "ap_open": "ap_open.csv",
    "recurring": "recurring.csv",
    "oneoffs": "oneoffs.csv",
    "pipeline": "pipeline.csv",
}

LATENESS = ("median", "p25", "p75")


class InputError(ValueError):
    """Raised for a bad input file or setting, with the file and row in the message."""


@dataclass(frozen=True)
class Scenario:
    name: str
    lateness: str = "median"
    haircut_pct: Decimal = Decimal("0")
    pipeline_factor: Decimal = Decimal("1")


@dataclass(frozen=True)
class PayrollGroup:
    name: str
    frequency: str  # weekly | biweekly | semimonthly | monthly
    gross: Decimal
    employer_tax_pct: Decimal
    anchor: date | None = None  # a known pay date for weekly / biweekly
    days: tuple[str, ...] = ("15", "last")  # semimonthly pay days
    day: str = "last"  # monthly pay day


@dataclass(frozen=True)
class RevolverConfig:
    enabled: bool = False
    limit: Decimal = Decimal("0")
    rate_pct: Decimal = Decimal("0")
    opening_balance: Decimal = Decimal("0")
    draw_increment: Decimal = Decimal("0.01")
    auto_repay: bool = True
    repay_cushion: Decimal = Decimal("0")
    day_count: int = 365


@dataclass(frozen=True)
class Config:
    company: str = "Example Supply Co."
    currency: str = "USD"
    weeks: int = 13
    week_start: str = "MON"
    receipt_roll: str = "following"
    payment_roll: str = "preceding"
    holidays: tuple[date, ...] = ()
    min_cash: Decimal = Decimal("0")
    revolver: RevolverConfig = field(default_factory=RevolverConfig)
    ar_method: str = "point"
    ar_min_history: int = 3
    ap_take_discounts: bool = True
    ap_discount_buffer: Decimal = Decimal("0")
    ap_hold_vendors: tuple[str, ...] = ()
    ap_day_count: int = 365
    ap_purchase_lag_weeks: int = 4
    pipeline_lag: tuple[Decimal, ...] = (Decimal("1"),)
    payroll: tuple[PayrollGroup, ...] = ()
    scenarios: dict[str, Scenario] = field(default_factory=dict)


@dataclass(frozen=True)
class Account:
    name: str
    balance: Decimal
    include: bool = True


@dataclass(frozen=True)
class OpenInvoice:
    customer: str
    invoice_id: str
    invoice_date: date
    due_date: date
    amount: Decimal


@dataclass(frozen=True)
class PaidInvoice:
    customer: str
    invoice_id: str
    invoice_date: date
    due_date: date
    paid_date: date
    amount: Decimal

    @property
    def days_late(self) -> int:
        return (self.paid_date - self.due_date).days


@dataclass(frozen=True)
class Bill:
    vendor: str
    bill_id: str
    bill_date: date
    due_date: date
    amount: Decimal
    terms: str
    hold: bool = False


@dataclass(frozen=True)
class RecurringItem:
    name: str
    category: str
    direction: str  # in | out
    amount: Decimal
    frequency: str  # weekly | biweekly | monthly | quarterly | annual
    day: str  # weekday name for weekly/biweekly, day of month or 'last' otherwise
    months: tuple[int, ...] = ()
    start: date | None = None
    end: date | None = None


@dataclass(frozen=True)
class OneOff:
    date: date
    description: str
    category: str
    direction: str
    amount: Decimal


@dataclass(frozen=True)
class PipelineWeek:
    week_start: date
    sales: Decimal
    purchases: Decimal


@dataclass(frozen=True)
class Dataset:
    config: Config
    accounts: tuple[Account, ...]
    ar_open: tuple[OpenInvoice, ...] = ()
    ar_history: tuple[PaidInvoice, ...] = ()
    ap_open: tuple[Bill, ...] = ()
    recurring: tuple[RecurringItem, ...] = ()
    oneoffs: tuple[OneOff, ...] = ()
    pipeline: tuple[PipelineWeek, ...] = ()

    @property
    def opening_cash(self) -> Decimal:
        return sum((a.balance for a in self.accounts if a.include), Decimal("0"))


DEFAULT_SCENARIOS = {
    "base": Scenario("base"),
    "downside": Scenario("downside", "p75", Decimal("5"), Decimal("0.85")),
    "upside": Scenario("upside", "p25", Decimal("0"), Decimal("1.10")),
}


def _bool(v: object) -> bool:
    if isinstance(v, bool):
        return v
    s = str(v).strip().lower()
    if s in ("1", "true", "yes", "y"):
        return True
    if s in ("", "0", "false", "no", "n"):
        return False
    raise ValueError(f"not a yes/no value: {v!r}")


def _dec(v: object, what: str) -> Decimal:
    try:
        return to_decimal(v)
    except ValueError as exc:
        raise InputError(f"{what}: {exc}") from exc


def parse_config(raw: dict) -> Config:
    comp = raw.get("company", {})
    fc = raw.get("forecast", {})
    cash = raw.get("cash", {})
    rv = raw.get("revolver", {})
    ar = raw.get("ar", {})
    ap = raw.get("ap", {})
    pl = raw.get("pipeline", {})
    for key in ("receipt_roll", "payment_roll"):
        if fc.get(key, "following") not in ROLLS:
            raise InputError(f"config [forecast] {key}: unknown roll {fc.get(key)!r}")
    try:
        weekday_index(fc.get("week_start", "MON"))
    except ValueError as exc:
        raise InputError(f"config [forecast] week_start: {exc}") from exc
    method = ar.get("method", "point")
    if method not in ("point", "empirical"):
        raise InputError(f"config [ar] method must be point or empirical, got {method!r}")
    lag = tuple(_dec(x, "config [pipeline] lag_weeks") for x in pl.get("lag_weeks", ["1"]))
    if not lag or any(x < 0 for x in lag) or sum(lag) <= 0:
        raise InputError("config [pipeline] lag_weeks must be non-negative shares with a positive sum")
    scen = dict(DEFAULT_SCENARIOS)
    for name, s in raw.get("scenarios", {}).items():
        if name not in DEFAULT_SCENARIOS:
            raise InputError(f"config [scenarios.{name}]: only base, downside and upside are supported")
        lat = s.get("lateness", scen[name].lateness)
        if lat not in LATENESS:
            raise InputError(f"config [scenarios.{name}] lateness must be one of {', '.join(LATENESS)}")
        scen[name] = Scenario(
            name,
            lat,
            _dec(s.get("haircut_pct", scen[name].haircut_pct), f"[scenarios.{name}] haircut_pct"),
            _dec(s.get("pipeline_factor", scen[name].pipeline_factor), f"[scenarios.{name}] pipeline_factor"),
        )
    payroll = []
    for i, p in enumerate(raw.get("payroll", []), 1):
        freq = p.get("frequency", "")
        if freq not in ("weekly", "biweekly", "semimonthly", "monthly"):
            raise InputError(f"config [[payroll]] #{i}: frequency must be weekly, biweekly, semimonthly or monthly")
        anchor = parse_date(p["anchor"]) if "anchor" in p else None
        if freq in ("weekly", "biweekly") and anchor is None:
            raise InputError(f"config [[payroll]] #{i}: {freq} payroll needs an anchor pay date")
        payroll.append(
            PayrollGroup(
                name=p.get("name", f"Payroll {i}"),
                frequency=freq,
                gross=_dec(p.get("gross", "0"), f"[[payroll]] #{i} gross"),
                employer_tax_pct=_dec(p.get("employer_tax_pct", "0"), f"[[payroll]] #{i} employer_tax_pct"),
                anchor=anchor,
                days=tuple(str(d) for d in p.get("days", ["15", "last"])),
                day=str(p.get("day", "last")),
            )
        )
    weeks = int(fc.get("weeks", 13))
    if weeks < 1:
        raise InputError("config [forecast] weeks must be at least 1")
    return Config(
        company=comp.get("name", "Example Supply Co."),
        currency=comp.get("currency", "USD"),
        weeks=weeks,
        week_start=fc.get("week_start", "MON"),
        receipt_roll=fc.get("receipt_roll", "following"),
        payment_roll=fc.get("payment_roll", "preceding"),
        holidays=tuple(sorted(parse_date(h) for h in fc.get("holidays", []))),
        min_cash=_dec(cash.get("min_cash", "0"), "[cash] min_cash"),
        revolver=RevolverConfig(
            enabled=_bool(rv.get("enabled", bool(rv))),
            limit=_dec(rv.get("limit", "0"), "[revolver] limit"),
            rate_pct=_dec(rv.get("rate_pct", "0"), "[revolver] rate_pct"),
            opening_balance=_dec(rv.get("opening_balance", "0"), "[revolver] opening_balance"),
            draw_increment=_dec(rv.get("draw_increment", "0.01"), "[revolver] draw_increment"),
            auto_repay=_bool(rv.get("auto_repay", True)),
            repay_cushion=_dec(rv.get("repay_cushion", "0"), "[revolver] repay_cushion"),
            day_count=int(rv.get("day_count", 365)),
        ),
        ar_method=method,
        ar_min_history=int(ar.get("min_history", 3)),
        ap_take_discounts=_bool(ap.get("take_discounts", True)),
        ap_discount_buffer=_dec(ap.get("discount_buffer", "0"), "[ap] discount_buffer"),
        ap_hold_vendors=tuple(ap.get("hold_vendors", [])),
        ap_day_count=int(ap.get("day_count", 365)),
        ap_purchase_lag_weeks=int(ap.get("purchase_lag_weeks", 4)),
        pipeline_lag=lag,
        payroll=tuple(payroll),
        scenarios=scen,
    )


def _rows(path: Path, required: tuple[str, ...]) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8-sig") as fh:
        reader = csv.DictReader(fh)
        cols = [c.strip() for c in (reader.fieldnames or [])]
        missing = [c for c in required if c not in cols]
        if missing:
            raise InputError(f"{path.name}: missing column(s) {', '.join(missing)}")
        out = []
        for row in reader:
            clean = {(k or "").strip(): (v or "").strip() for k, v in row.items()}
            if any(clean.values()):
                out.append(clean)
        return out


def _wrap(path: Path, n: int, fn):
    try:
        return fn()
    except (ValueError, KeyError) as exc:
        raise InputError(f"{path.name} row {n}: {exc}") from exc


def _direction(v: str) -> str:
    s = v.strip().lower()
    if s not in ("in", "out"):
        raise ValueError(f"direction must be in or out, got {v!r}")
    return s


def load_dataset(data_dir: str | Path) -> Dataset:
    d = Path(data_dir)
    cfg_path = d / FILES["config"]
    if not cfg_path.is_file():
        raise InputError(f"{FILES['config']} not found in the data folder")
    with cfg_path.open("rb") as fh:
        try:
            raw = tomllib.load(fh, parse_float=Decimal)
        except tomllib.TOMLDecodeError as exc:
            raise InputError(f"{FILES['config']}: {exc}") from exc
    config = parse_config(raw)

    def load(key, required, build):
        p = d / FILES[key]
        if not p.is_file():
            if key == "accounts":
                raise InputError(f"{FILES[key]} not found in the data folder")
            return ()
        return tuple(_wrap(p, i, lambda r=r: build(r)) for i, r in enumerate(_rows(p, required), 2))

    accounts = load(
        "accounts",
        ("account", "balance"),
        lambda r: Account(r["account"], to_decimal(r["balance"]), _bool(r.get("include", "yes") or "yes")),
    )
    ar_open = load(
        "ar_open",
        ("customer", "invoice_id", "invoice_date", "due_date", "amount"),
        lambda r: OpenInvoice(
            r["customer"], r["invoice_id"], parse_date(r["invoice_date"]), parse_date(r["due_date"]),
            to_decimal(r["amount"]),
        ),
    )
    ar_history = load(
        "ar_history",
        ("customer", "invoice_id", "invoice_date", "due_date", "paid_date", "amount"),
        lambda r: PaidInvoice(
            r["customer"], r["invoice_id"], parse_date(r["invoice_date"]), parse_date(r["due_date"]),
            parse_date(r["paid_date"]), to_decimal(r["amount"]),
        ),
    )

    def bill(r):
        from .ap import parse_terms  # local import avoids a cycle

        terms = r.get("terms", "") or "net 30"
        t = parse_terms(terms)
        bd = parse_date(r["bill_date"])
        due = parse_date(r["due_date"]) if r.get("due_date") else bd + timedelta(days=t.net_days)
        return Bill(r["vendor"], r["bill_id"], bd, due, to_decimal(r["amount"]), terms, _bool(r.get("hold", "")))

    ap_open = load("ap_open", ("vendor", "bill_id", "bill_date", "amount"), bill)

    def recurring(r):
        freq = r["frequency"].lower()
        if freq not in ("weekly", "biweekly", "monthly", "quarterly", "annual"):
            raise ValueError(f"frequency must be weekly, biweekly, monthly, quarterly or annual, got {freq!r}")
        months = tuple(int(m) for m in r.get("months", "").replace(",", ";").split(";") if m.strip())
        if freq in ("quarterly", "annual") and not months:
            raise ValueError(f"{freq} items need a months list like 1;4;6;9")
        if freq in ("weekly", "biweekly"):
            weekday_index(r["day"])
        if freq == "biweekly" and not r.get("start"):
            raise ValueError("biweekly items need a start date to fix the cycle")
        return RecurringItem(
            r["name"], r["category"], _direction(r["direction"]), to_decimal(r["amount"]), freq, r["day"],
            months, parse_date(r["start"]) if r.get("start") else None,
            parse_date(r["end"]) if r.get("end") else None,
        )

    recurring_items = load(
        "recurring", ("name", "category", "direction", "amount", "frequency", "day"), recurring
    )
    oneoffs = load(
        "oneoffs",
        ("date", "description", "category", "direction", "amount"),
        lambda r: OneOff(parse_date(r["date"]), r["description"], r["category"], _direction(r["direction"]),
                         to_decimal(r["amount"])),
    )
    pipeline = load(
        "pipeline",
        ("week_start", "sales"),
        lambda r: PipelineWeek(parse_date(r["week_start"]), to_decimal(r["sales"]),
                               to_decimal(r.get("purchases") or "0")),
    )
    return Dataset(config, accounts, ar_open, ar_history, ap_open, recurring_items, oneoffs, pipeline)


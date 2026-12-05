from __future__ import annotations

import csv
from datetime import date
from pathlib import Path

import pytest

from cash_forecast.engine import forecast
from cash_forecast.inputs import load_dataset
from cash_forecast.synth import AS_OF, write_dataset

ROOT = Path(__file__).resolve().parents[1]
MONDAY = date(2026, 12, 7)

MIN_CONFIG = """
[company]
name = "Test Co."
currency = "USD"

[forecast]
weeks = 13
week_start = "MON"
holidays = {holidays}

[cash]
min_cash = "{min_cash}"
{extra}
"""


def write_data(tmp: Path, *, min_cash="0", holidays="[]", extra="", accounts=(("Operating", "10000.00"),),
               **files) -> Path:
    """Write a small dataset. ``files`` maps a CSV stem to a list of rows; the first row is the header."""
    tmp.mkdir(parents=True, exist_ok=True)
    (tmp / "config.toml").write_text(MIN_CONFIG.format(min_cash=min_cash, holidays=holidays, extra=extra),
                                     encoding="utf-8")
    rows = {"accounts": [["account", "balance"], *[list(a) for a in accounts]], **files}
    for stem, data in rows.items():
        with (tmp / f"{stem}.csv").open("w", newline="", encoding="utf-8") as fh:
            csv.writer(fh, lineterminator="\n").writerows(data)
    return tmp


def run(tmp: Path, as_of: date = MONDAY, **kw):
    return forecast(load_dataset(write_data(tmp, **kw)), as_of)


@pytest.fixture(scope="session")
def demo_dir(tmp_path_factory) -> Path:
    return write_dataset(tmp_path_factory.mktemp("demo") / "data")


@pytest.fixture(scope="session")
def demo_fc(demo_dir):
    return forecast(load_dataset(demo_dir), AS_OF)

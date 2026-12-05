from decimal import Decimal as D

import pytest
from conftest import write_data

from cash_forecast.inputs import DEFAULT_SCENARIOS, InputError, load_dataset, parse_config


def test_defaults():
    cfg = parse_config({})
    assert cfg.weeks == 13 and cfg.week_start == "MON"
    assert cfg.receipt_roll == "following" and cfg.payment_roll == "preceding"
    assert not cfg.revolver.enabled
    assert cfg.scenarios == DEFAULT_SCENARIOS


def test_toml_floats_become_exact_decimals(tmp_path):
    d = write_data(tmp_path, extra="[revolver]\nenabled = true\nrate_pct = 8.5\nlimit = 1000.10\n")
    cfg = load_dataset(d).config
    assert cfg.revolver.rate_pct == D("8.5") and cfg.revolver.limit == D("1000.10")


def test_accounts_include_flag(tmp_path):
    d = write_data(tmp_path, accounts=())
    (d / "accounts.csv").write_text("account,balance,include\nA,100.50,yes\nB,\"1,000\",no\nC,(5.00),\n",
                                    encoding="utf-8")
    ds = load_dataset(d)
    assert [a.include for a in ds.accounts] == [True, False, True]
    assert ds.opening_cash == D("95.50")


def test_bill_due_date_from_terms(tmp_path):
    d = write_data(tmp_path, ap_open=[["vendor", "bill_id", "bill_date", "amount", "terms"],
                                      ["V", "B1", "2026-12-01", "100", "2/10 net 30"],
                                      ["V", "B2", "2026-12-01", "50", ""]])
    bills = load_dataset(d).ap_open
    assert str(bills[0].due_date) == "2026-12-31"
    assert bills[1].terms == "net 30"


def test_optional_files_missing_is_fine(tmp_path):
    ds = load_dataset(write_data(tmp_path))
    assert ds.ar_open == () and ds.ap_open == () and ds.pipeline == ()


@pytest.mark.parametrize(
    "extra, msg",
    [
        ('[forecast]\nweek_start = "XYZ"\n', "week_start"),
        ('[ar]\nmethod = "magic"\n', "point or empirical"),
        ('[pipeline]\nlag_weeks = ["0", "0"]\n', "lag_weeks"),
        ('[scenarios.sideways]\nlateness = "p50"\n', "only base"),
        ('[scenarios.downside]\nlateness = "p90"\n', "lateness"),
        ('[[payroll]]\nfrequency = "daily"\n', "frequency"),
        ('[[payroll]]\nfrequency = "biweekly"\ngross = "1"\n', "anchor"),
        ('[revolver]\nlimit = "lots"\n', "limit"),
    ],
)
def test_bad_config(tmp_path, extra, msg):
    d = write_data(tmp_path)
    text = (d / "config.toml").read_text(encoding="utf-8")
    if extra.startswith("[forecast]"):
        text = text.replace('week_start = "MON"', 'week_start = "XYZ"')
        extra = ""
    (d / "config.toml").write_text(text + extra, encoding="utf-8")
    with pytest.raises(InputError, match=msg):
        load_dataset(d)


def test_bad_toml(tmp_path):
    d = write_data(tmp_path)
    (d / "config.toml").write_text("[cash\n", encoding="utf-8")
    with pytest.raises(InputError, match="config.toml"):
        load_dataset(d)


def test_missing_config_and_accounts(tmp_path):
    with pytest.raises(InputError, match="config.toml"):
        load_dataset(tmp_path)
    d = write_data(tmp_path / "x")
    (d / "accounts.csv").unlink()
    with pytest.raises(InputError, match="accounts.csv"):
        load_dataset(d)


@pytest.mark.parametrize(
    "stem, rows, msg",
    [
        ("ar_open", [["customer", "invoice_id", "invoice_date", "due_date"]], "missing column"),
        ("ar_open", [["customer", "invoice_id", "invoice_date", "due_date", "amount"],
                     ["A", "1", "2026-13-01", "2026-12-01", "1"]], "ar_open.csv row 2"),
        ("ap_open", [["vendor", "bill_id", "bill_date", "amount", "terms"], ["V", "B", "2026-12-01", "1", "soon"]],
         "row 2"),
        ("recurring", [["name", "category", "direction", "amount", "frequency", "day"],
                       ["R", "rent", "sideways", "1", "monthly", "1"]], "direction"),
        ("recurring", [["name", "category", "direction", "amount", "frequency", "day"],
                       ["R", "rent", "out", "1", "hourly", "1"]], "frequency"),
        ("recurring", [["name", "category", "direction", "amount", "frequency", "day", "months"],
                       ["R", "tax", "out", "1", "quarterly", "15", ""]], "months"),
        ("recurring", [["name", "category", "direction", "amount", "frequency", "day"],
                       ["R", "x", "out", "1", "biweekly", "FRI"]], "start date"),
        ("pipeline", [["week_start", "sales"], ["2026-12-07", "abc"]], "pipeline.csv row 2"),
    ],
)
def test_bad_rows_name_file_and_row(tmp_path, stem, rows, msg):
    with pytest.raises(InputError, match=msg):
        load_dataset(write_data(tmp_path, **{stem: rows}))


def test_blank_rows_skipped(tmp_path):
    d = write_data(tmp_path, oneoffs=[["date", "description", "category", "direction", "amount"], ["", "", "", "", ""],
                                      ["2026-12-10", "X", "capex", "OUT", "5"]])
    assert len(load_dataset(d).oneoffs) == 1

import csv
import io
import json
import os
import re
import subprocess
import sys
from decimal import Decimal as D

import pytest
from conftest import ROOT

from cash_forecast.cli import build_demo, main

AS_OF = "2026-12-07"
ABS_PATH = re.compile(r"[A-Za-z]:[\\/]|[\\/](Users|home)[\\/]")


def run_cli(args, capsys):
    code = main(args)
    out = capsys.readouterr()
    return code, out.out, out.err


def test_run_text(demo_dir, capsys):
    code, out, _ = run_cli(["run", "--data", str(demo_dir), "--as-of", AS_OF], capsys)
    assert code == 0
    assert "Example Supply Co.: 13-week cash forecast" in out
    assert "13-week grid: base" in out and "13-week grid: upside" in out
    assert "not financial advice" in out
    assert not ABS_PATH.search(out)


def test_run_single_scenario_text(demo_dir, capsys):
    _, out, _ = run_cli(["run", "--data", str(demo_dir), "--as-of", AS_OF, "--scenario", "downside"], capsys)
    assert "13-week grid: downside" in out and "13-week grid: base" not in out


def test_run_json(demo_dir, capsys):
    _, out, _ = run_cli(["run", "--data", str(demo_dir), "--as-of", AS_OF, "--format", "json"], capsys)
    data = json.loads(out)
    assert data["tool"] == "cash-forecast" and data["as_of"] == AS_OF
    assert set(data["scenarios"]) == {"base", "downside", "upside"}
    assert len(data["weeks"]) == 13 and len(data["band"]) == 13
    assert data["reconciled"] is True
    for s in data["scenarios"].values():
        for w in s["weeks"]:
            total = (D(w["opening"]) + D(w["total_receipts"]) - D(w["total_disbursements"]) + D(w["draw"])
                     - D(w["repay"]))
            assert total == D(w["closing"])
    assert not ABS_PATH.search(out)


def test_run_json_scenario_filter(demo_dir, capsys):
    _, out, _ = run_cli(["run", "--data", str(demo_dir), "--as-of", AS_OF, "--format", "json", "--scenario", "base"],
                        capsys)
    assert list(json.loads(out)["scenarios"]) == ["base"]


def test_run_csv_stdout(demo_dir, capsys):
    _, out, _ = run_cli(["run", "--data", str(demo_dir), "--as-of", AS_OF, "--format", "csv", "--scenario", "base"],
                        capsys)
    rows = list(csv.reader(io.StringIO(out)))
    assert rows[0][:4] == ["scenario", "section", "category", "label"] and len(rows[0]) == 4 + 13 + 1
    keys = [r[2] for r in rows[1:]]
    assert keys[0] == "opening" and "closing" in keys and "total_receipts" in keys


def test_run_csv_files(demo_dir, tmp_path, capsys):
    out_file = tmp_path / "grid.csv"
    code, out, _ = run_cli(["run", "--data", str(demo_dir), "--as-of", AS_OF, "--format", "csv", "-o", str(out_file)],
                           capsys)
    assert code == 0 and "wrote grid.csv" in out and "wrote grid-lines.csv" in out
    assert not ABS_PATH.search(out)
    lines = list(csv.DictReader((tmp_path / "grid-lines.csv").open(encoding="utf-8")))
    grid = list(csv.DictReader(out_file.open(encoding="utf-8")))
    # line detail sums to the grid totals for every scenario and week
    for scen in ("base", "downside", "upside"):
        tr = next(r for r in grid if r["scenario"] == scen and r["category"] == "total_receipts")
        weeks = [k for k in tr if re.fullmatch(r"\d{4}-\d{2}-\d{2}", k)]
        for i, wk in enumerate(weeks, 1):
            got = sum(D(r["amount"]) for r in lines if r["scenario"] == scen and r["week"] == str(i)
                      and r["direction"] == "in")
            assert got == D(tr[wk])


def test_run_html(demo_dir, tmp_path, capsys):
    out_file = tmp_path / "r.html"
    code, _, _ = run_cli(["run", "--data", str(demo_dir), "--as-of", AS_OF, "--format", "html", "-o", str(out_file)],
                         capsys)
    html = out_file.read_text(encoding="utf-8")
    assert code == 0 and html.startswith("<!doctype html>")
    assert not ABS_PATH.search(html)


def test_run_all_with_variance(tmp_path, capsys):
    paths = build_demo(tmp_path / "demo")
    out_dir = tmp_path / "out"
    code, out, _ = run_cli(["run", "--data", str(paths["data"]), "--as-of", AS_OF, "--format", "all", "-o",
                            str(out_dir), "--prior", str(paths["prior"]), "--actuals", str(paths["actuals"])], capsys)
    assert code == 0
    assert sorted(p.name for p in out_dir.iterdir()) == ["forecast.json", "forecast.txt", "grid.csv", "lines.csv",
                                                         "report.html"]
    data = json.loads((out_dir / "forecast.json").read_text(encoding="utf-8"))
    assert data["variance"]["prior_as_of"] == "2026-11-23" and len(data["variance"]["weeks"]) == 2
    assert "Forecast vs actual" in (out_dir / "report.html").read_text(encoding="utf-8")
    for p in out_dir.iterdir():
        assert not ABS_PATH.search(p.read_text(encoding="utf-8")), p.name


@pytest.mark.parametrize("fmt, marker", [("text", "Net cash flow MAPE"), ("json", '"net_mape_pct"'),
                                         ("csv", "week,week_start,category")])
def test_variance_command(tmp_path, capsys, fmt, marker):
    paths = build_demo(tmp_path / "demo")
    code, out, _ = run_cli(["variance", "--prior", str(paths["prior"]), "--actuals", str(paths["actuals"]),
                            "--format", fmt], capsys)
    assert code == 0 and marker in out
    assert not ABS_PATH.search(out)


def test_variance_to_file(tmp_path, capsys):
    paths = build_demo(tmp_path / "demo")
    code, out, _ = run_cli(["variance", "--prior", str(paths["prior"]), "--actuals", str(paths["actuals"]),
                            "--through", "2026-11-29", "-o", str(tmp_path / "v.txt")], capsys)
    assert code == 0 and "wrote v.txt" in out
    assert "1 elapsed week" in (tmp_path / "v.txt").read_text(encoding="utf-8")


def test_demo_command(tmp_path, capsys):
    code, out, _ = run_cli(["demo", "-o", str(tmp_path / "d")], capsys)
    assert code == 0
    assert "synthetic" in out and "Variance" in out
    assert (tmp_path / "d" / "output" / "report.html").is_file()
    assert (tmp_path / "d" / "data" / "config.toml").is_file()
    assert not ABS_PATH.search(out)


def test_errors_exit_2(tmp_path, capsys):
    code, _, err = run_cli(["run", "--data", str(tmp_path), "--as-of", AS_OF], capsys)
    assert code == 2 and "config.toml not found" in err
    assert not ABS_PATH.search(err)
    code, _, err = run_cli(["run", "--data", str(tmp_path), "--as-of", "07/12/2026"], capsys)
    assert code == 2


def test_prior_without_actuals(demo_dir, capsys):
    code, _, err = run_cli(["run", "--data", str(demo_dir), "--as-of", AS_OF, "--prior", "x.json"], capsys)
    assert code == 2 and "go together" in err


def test_version(capsys):
    with pytest.raises(SystemExit):
        main(["--version"])
    assert "cash-forecast 0.1.0" in capsys.readouterr().out


def test_module_entry_point():
    r = subprocess.run([sys.executable, "-m", "cash_forecast", "--help"], capture_output=True, text=True,
                       env={**os.environ, "PYTHONPATH": "src"}, cwd=ROOT)
    assert r.returncode == 0 and "variance" in r.stdout

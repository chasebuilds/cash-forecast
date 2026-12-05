"""Command line: run, variance, demo."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import __version__
from .dates import parse_date
from .engine import SCENARIOS, forecast
from .html import to_html
from .inputs import InputError, load_dataset
from .output import csv_variance, text_variance, to_csv_grid, to_csv_lines, to_dict, to_json, to_text, variance_dict
from .variance import compare, load_actuals, load_snapshot

FORMATS = ("text", "json", "csv", "html", "all")


def _scen(s: str) -> tuple[str, ...]:
    return SCENARIOS if s == "all" else (s,)


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")
    print(f"wrote {path.name}")


def _emit(fc, scenarios, fmt: str, out: str | None, variance=None) -> None:
    if fmt == "all":
        d = Path(out or "cash-forecast-out")
        _write(d / "forecast.txt", to_text(fc, scenarios, variance))
        _write(d / "forecast.json", to_json(fc, scenarios, variance))
        _write(d / "grid.csv", to_csv_grid(fc, scenarios))
        _write(d / "lines.csv", to_csv_lines(fc, scenarios))
        _write(d / "report.html", to_html(to_dict(fc, SCENARIOS, variance)))
        return
    if fmt == "text":
        text = to_text(fc, scenarios, variance)
    elif fmt == "json":
        text = to_json(fc, scenarios, variance)
    elif fmt == "html":
        text = to_html(to_dict(fc, SCENARIOS, variance))
    else:
        text = to_csv_grid(fc, scenarios)
        if out:
            p = Path(out)
            _write(p, text)
            _write(p.with_name(p.stem + "-lines" + (p.suffix or ".csv")), to_csv_lines(fc, scenarios))
            return
    if out:
        _write(Path(out), text)
    else:
        sys.stdout.write(text)


def cmd_run(a) -> int:
    ds = load_dataset(a.data)
    fc = forecast(ds, parse_date(a.as_of))
    var = None
    if a.prior or a.actuals:
        if not (a.prior and a.actuals):
            raise InputError("--prior and --actuals go together")
        var = compare(load_snapshot(a.prior), load_actuals(a.actuals), None, "base")
    _emit(fc, _scen(a.scenario), a.format, a.output, var)
    return 0


def cmd_variance(a) -> int:
    v = compare(load_snapshot(a.prior), load_actuals(a.actuals), parse_date(a.through) if a.through else None,
                a.scenario)
    if a.format == "json":
        text = json.dumps(variance_dict(v), indent=2) + "\n"
    elif a.format == "csv":
        text = csv_variance(v)
    else:
        text = text_variance(v) + "\n"
    if a.output:
        _write(Path(a.output), text)
    else:
        sys.stdout.write(text)
    return 0


def build_demo(out_dir: Path) -> dict:
    """Write the synthetic dataset, a prior snapshot and actuals into ``out_dir``; return paths."""
    import csv
    from datetime import timedelta

    from .synth import AS_OF, PRIOR_AS_OF, synthetic_actuals, write_dataset

    data = write_dataset(out_dir / "data")
    prior = forecast(load_dataset(data), PRIOR_AS_OF)
    snap = to_dict(prior, ("base",))
    snap_path = out_dir / "prior_snapshot.json"
    snap_path.write_text(json.dumps(snap, indent=2) + "\n", encoding="utf-8", newline="\n")
    actuals_path = out_dir / "actuals.csv"
    through = AS_OF - timedelta(days=1)
    with actuals_path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(["date", "category", "direction", "amount"])
        w.writerows(synthetic_actuals(snap, through))
    return {"data": data, "prior": snap_path, "actuals": actuals_path, "as_of": AS_OF, "through": through}


def cmd_demo(a) -> int:
    out = Path(a.output or "cash-forecast-demo")
    paths = build_demo(out)
    fc = forecast(load_dataset(paths["data"]), paths["as_of"])
    var = compare(load_snapshot(paths["prior"]), load_actuals(paths["actuals"]), paths["through"])
    _emit(fc, SCENARIOS, "all", str(out / "output"), var)
    sys.stdout.write(to_text(fc, ("base",), var))
    print("Demo data is synthetic (fictional Example Supply Co.). Open output/report.html in a browser.")
    return 0


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="cash-forecast", description="13-week direct-method cash flow forecast.")
    p.add_argument("--version", action="version", version=f"cash-forecast {__version__}")
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="forecast from a data folder")
    r.add_argument("--data", required=True, help="folder with config.toml and the CSV inputs")
    r.add_argument("--as-of", required=True, help="forecast start date, YYYY-MM-DD")
    r.add_argument("--scenario", choices=SCENARIOS + ("all",), default="all")
    r.add_argument("--format", choices=FORMATS, default="text")
    r.add_argument("-o", "--output", help="output file (a folder for --format all)")
    r.add_argument("--prior", help="prior JSON snapshot, for the variance view")
    r.add_argument("--actuals", help="actual cash lines CSV, for the variance view")
    r.set_defaults(fn=cmd_run)
    v = sub.add_parser("variance", help="compare a prior snapshot against actuals")
    v.add_argument("--prior", required=True)
    v.add_argument("--actuals", required=True)
    v.add_argument("--through", help="last actual date counted (default: latest actual)")
    v.add_argument("--scenario", choices=SCENARIOS, default="base")
    v.add_argument("--format", choices=("text", "json", "csv"), default="text")
    v.add_argument("-o", "--output")
    v.set_defaults(fn=cmd_variance)
    d = sub.add_parser("demo", help="write synthetic demo data and every output")
    d.add_argument("-o", "--output", help="folder for the demo (default cash-forecast-demo)")
    d.set_defaults(fn=cmd_demo)
    return p


def main(argv: list[str] | None = None) -> int:
    a = parser().parse_args(argv)
    try:
        return a.fn(a)
    except (InputError, ValueError) as exc:
        print(f"cash-forecast: error: {exc}", file=sys.stderr)
        return 2

import os
import re
import tomllib

import pytest
from conftest import ROOT

SKIP_DIRS = {"venv", "env", "build", "dist", "__pycache__", "node_modules"}
TEXT_EXT = {".py", ".md", ".toml", ".txt", ".csv", ".json", ".html", ".yml", ".yaml", ".cfg", ".ini", ""}
ABS_PATH = re.compile(r"\b[A-Za-z]:[\\/]|[\\/](Users|home)[\\/]")
ALLOWED_URL_PREFIXES = (
    "https://github.com/chasebuilds/",
    "https://en.wikipedia.org/wiki/Mean_absolute_percentage_error",
    "https://en.wikipedia.org/wiki/Percentile",
    "https://en.wikipedia.org/wiki/Cash_flow_forecasting",
)


def repo_files():
    for dirpath, dirnames, filenames in os.walk(ROOT):
        dirnames[:] = [d for d in dirnames if (not d.startswith(".") or d == ".github") and d not in SKIP_DIRS
                       and not d.endswith(".egg-info")]
        for f in filenames:
            yield os.path.join(dirpath, f)


def text_files():
    for p in repo_files():
        if os.path.splitext(p)[1].lower() in TEXT_EXT or os.path.basename(p).startswith("."):
            yield p


def test_no_em_dash_anywhere():
    dash = chr(0x2014)
    bad = []
    for p in text_files():
        with open(p, encoding="utf-8", errors="ignore") as fh:
            if dash in fh.read():
                bad.append(os.path.relpath(p, ROOT))
    assert not bad, bad


def test_no_local_paths_in_docs_and_examples():
    bad = []
    for sub in ("docs", "examples", "README.md"):
        base = ROOT / sub
        paths = [base] if base.is_file() else [p for p in base.rglob("*") if p.is_file() and p.suffix != ".png"]
        for p in paths:
            if ABS_PATH.search(p.read_text(encoding="utf-8")):
                bad.append(p.name)
    assert not bad, bad


def test_readme_urls_allowlisted():
    text = (ROOT / "README.md").read_text(encoding="utf-8")
    urls = re.findall(r"https?://[^\s)>\"']+", text)
    assert urls, "README should cite its sources"
    for u in urls:
        assert u.startswith(ALLOWED_URL_PREFIXES), u


def test_readme_structure():
    text = (ROOT / "README.md").read_text(encoding="utf-8")
    first = text.splitlines()[0]
    assert first.startswith("# cash-forecast")
    for heading in ("## Quickstart", "## Method", "## Sample output", "## Honest limits", "## License"):
        assert heading in text
    assert "docs/screenshot-overview-light.png" in text
    assert "not financial advice" in text.lower()


def test_license():
    text = (ROOT / "LICENSE").read_text(encoding="utf-8")
    assert text.startswith("MIT License") and "Copyright (c) 2026 chasebuilds" in text


def test_pyproject():
    data = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert data["project"]["requires-python"] == ">=3.11"
    assert data["project"]["scripts"]["cash-forecast"] == "cash_forecast.cli:main"
    opts = data["tool"]["pytest"]["ini_options"]
    assert opts["pythonpath"] == ["src"] and "-q" not in str(opts.get("addopts", ""))


def test_ci_matrix():
    ci = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    for s in ("ubuntu-latest", "windows-latest", '"3.11"', '"3.14"', "actions/checkout@v7", "actions/setup-python@v7",
              "contents: read", "ruff check", "pytest"):
        assert s in ci


def test_gitattributes():
    text = (ROOT / ".gitattributes").read_text(encoding="utf-8")
    assert "* text=auto eol=lf" in text and "*.png binary" in text


@pytest.mark.parametrize("name", ["screenshot-overview-light.png", "screenshot-grid-dark.png"])
def test_screenshots_exist(name):
    p = ROOT / "docs" / name
    assert p.is_file() and p.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"

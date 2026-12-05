"""Take the README screenshots of the demo report with headless Microsoft Edge.

Usage: python scripts/screenshots.py [report.html] [out_dir]
Defaults: docs/example-report.html -> docs/. Set EDGE to the browser path if it is not found.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SHOTS = [("overview", "light", "screenshot-overview-light.png"), ("grid", "dark", "screenshot-grid-dark.png")]


def find_edge() -> str:
    if os.environ.get("EDGE"):
        return os.environ["EDGE"]
    for var in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA"):
        base = os.environ.get(var)
        if base:
            p = Path(base) / "Microsoft" / "Edge" / "Application" / "msedge.exe"
            if p.is_file():
                return str(p)
    for name in ("msedge", "microsoft-edge", "microsoft-edge-stable"):
        found = shutil.which(name)
        if found:
            return found
    raise SystemExit("Microsoft Edge not found; set EDGE to its path")


def main() -> int:
    report = Path(sys.argv[1] if len(sys.argv) > 1 else ROOT / "docs" / "example-report.html").resolve()
    out = Path(sys.argv[2] if len(sys.argv) > 2 else ROOT / "docs").resolve()
    edge = find_edge()
    for view, theme, name in SHOTS:
        with tempfile.TemporaryDirectory() as profile:
            subprocess.run([
                edge, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--no-first-run",
                f"--user-data-dir={profile}", "--window-size=1280,1500", "--force-prefers-reduced-motion",
                "--virtual-time-budget=3000", f"--screenshot={out / name}",
                f"{report.as_uri()}?theme={theme}#{view}",
            ], check=True, capture_output=True, timeout=120)
        print(f"wrote {name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Which suites of focused-qt.yml a pull request touches.

The seven former workflows each had a path filter; the lists are now in
``atlas_doctor_lib/focused_qt_routes.json``. A diff that cannot be read fails the
job: it never means "nothing to run".
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
from pathlib import Path

from tools.ci_workflows import _glob

ROOT = Path(__file__).resolve().parents[1]
ROUTES = Path(__file__).with_name("atlas_doctor_lib") / "focused_qt_routes.json"
MANUAL = ("ganymede",)  # The only suite that ever had a manual start.


def touched(paths: list[str], routes: dict[str, list[str]]) -> list[str]:
    return [suite for suite, patterns in routes.items()
            if any(_glob(pattern).match(path) for pattern in patterns for path in paths)]


def changed(base: str, root: Path = ROOT) -> list[str]:
    """Both names of a renamed file; merged main is not a change of the PR."""
    if not re.fullmatch(r"[0-9a-f]{40}", base):
        raise ValueError("An exact base SHA is required")
    output = subprocess.run(["git", "diff", "--name-only", "--no-renames", "-z", f"{base}...HEAD"],
                            cwd=root, check=True, capture_output=True).stdout
    return [name for name in output.decode("utf-8").split("\0") if name]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", required=True, help="PR base SHA; empty for a manual start.")
    args = parser.parse_args(argv)
    routes = json.loads(ROUTES.read_text(encoding="utf-8"))
    suites = touched(changed(args.base), routes) if args.base else list(MANUAL)
    print("Suites:", ", ".join(suites) or "none", "| not touched:",
          ", ".join(name for name in routes if name not in suites) or "none")
    if target := os.environ.get("GITHUB_OUTPUT"):
        with Path(target).open("a", encoding="utf-8") as stream:
            stream.write(f"suites={json.dumps(suites)}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

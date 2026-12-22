"""What each test already caught, from the CI logs GitHub still keeps.

``collect`` is read-only on GitHub (``gh api``) and needs network access.
``classify`` is offline: it compares the last failing commit of a branch with
the first later commit where the same workflow passed.

* ``code``     product or tooling code changed, the test did not: real defect;
* ``test``     only tests changed: the test was wrong or outdated;
* ``mixed``    both changed: not decidable from the diff alone;
* ``flaky``    the same commit failed then passed;
* ``open``     no later green run of that workflow on the branch, or commits gone.

A test absent from the history has no *known* failure in the period. It is
never proof that it is useless.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
from collections import defaultdict
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from tools.test_audit.runner import RAW, ROOT

HISTORY = ROOT / "docs" / "audits" / "tests" / "ci-history.json"
VERDICTS = ("code", "test", "mixed", "flaky", "open")
# Workflows without unit tests, whose failures are frequent and unrelated.
IGNORED_WORKFLOWS = ("delivery-guard.yml", "ai-context-ci.yml")

_ANSI = re.compile(r"\x1b\[[0-9;]*m")
_FAILED = re.compile(r"(?:^|\s)(?:FAIL|ERROR): (test\w+) \(([\w.]+)\)")
_LOADER = re.compile(r"(?:^|\s)ERROR: ([\w.]*test_\w+) \(unittest\.loader\._FailedTest")


def failed_tests(log: str) -> set[str]:
    """Canonical ``tests.module.Class.test`` ids of the failures of one log."""
    found = set()
    for line in log.splitlines():
        line = _ANSI.sub("", line)
        match = _FAILED.search(line)
        if match and not match.group(2).startswith("unittest.loader"):
            name, owner = match.groups()
            identifier = owner if owner.endswith("." + name) else f"{owner}.{name}"
            found.add(identifier if identifier.startswith("tests.") else f"tests.{identifier}")
        match = _LOADER.search(line)
        if match:
            module = match.group(1)
            found.add((module if module.startswith("tests.") else f"tests.{module}") + ".(import)")
    return found


def changed_kind(paths: Iterable[str], test_path: str) -> str:
    """Kind of fix: ``code``, ``test``, ``mixed`` or ``open`` when nothing relevant changed."""
    paths = list(paths)
    own = test_path in paths
    product = any(path.startswith(("app/", "data/", "local_dofus_data/", "tools/", "scripts/", ".github/"))
                  or path in {"main.py", "launch.py", "DOFUS.bat"} for path in paths)
    if own:
        return "mixed" if product else "test"
    return "code" if product else "open"


def classify(failures: list[dict[str, Any]], green: list[dict[str, Any]],
             diff: Callable[[str, str], list[str] | None]) -> dict[str, dict[str, Any]]:
    """Group failures by test and branch, then judge each episode once."""
    passed: dict[tuple[str, str], list[tuple[str, str]]] = defaultdict(list)
    passed_commits: dict[tuple[str, str], set[str]] = defaultdict(set)
    for run in green:
        passed[run["path"], run["head_branch"]].append((run["created_at"], run["head_sha"]))
        passed_commits[run["path"], run["head_branch"]].add(run["head_sha"])
    episodes: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for failure in failures:
        for test in failure["tests"]:
            episodes[test, failure["head_branch"]].append(failure)
    history: dict[str, dict[str, Any]] = {}
    for (test, branch), rows in sorted(episodes.items()):
        rows.sort(key=lambda row: row["created_at"])
        last = rows[-1]
        key = last["path"], branch
        path = "/".join(test.split(".")[:2]) + ".py"
        if any(row["head_sha"] in passed_commits[row["path"], branch] for row in rows):
            verdict = "flaky"
        else:
            later = sorted(row for row in passed[key] if row[0] > last["created_at"])
            paths = diff(last["head_sha"], later[0][1]) if later else None
            verdict = changed_kind(paths, path) if paths is not None else "open"
        entry = history.setdefault(test, {"runs": 0, "last": "", **dict.fromkeys(VERDICTS, 0)})
        entry["runs"] += len({row["run"] for row in rows})
        entry["last"] = max(entry["last"], last["created_at"][:10])
        entry[verdict] += 1
    return history


def git_diff(before: str, after: str) -> list[str] | None:
    done = subprocess.run(["git", "diff", "--name-only", before, after], cwd=ROOT,
                          capture_output=True, text=True, check=False)
    return done.stdout.splitlines() if done.returncode == 0 else None


def _api(path: str) -> bytes | None:
    done = subprocess.run(["gh", "api", path], capture_output=True, check=False)
    return done.stdout if done.returncode == 0 else None


def _runs(repository: str, status: str, day: str) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for page in range(1, 11):
        raw = _api(f"repos/{repository}/actions/runs?status={status}&created={day}&per_page=100&page={page}")
        if raw is None:
            raise RuntimeError(f"GitHub runs unavailable for {day}")
        batch = json.loads(raw)["workflow_runs"]
        rows += [{key: run[key] for key in ("id", "path", "head_branch", "head_sha", "created_at")}
                 for run in batch if not run["path"].endswith(IGNORED_WORKFLOWS)]
        if len(batch) < 100:
            break
    return rows


def _failures(repository: str, run: dict[str, Any]) -> dict[str, Any]:
    raw = _api(f"repos/{repository}/actions/runs/{run['id']}/jobs?per_page=100&filter=all")
    jobs = [job for job in (json.loads(raw)["jobs"] if raw else []) if job["conclusion"] == "failure"]
    tests: set[str] = set()
    missing = 0 if raw else 1
    for job in jobs:
        log = _api(f"repos/{repository}/actions/jobs/{job['id']}/logs")
        if log is None:
            missing += 1
        else:
            tests |= failed_tests(log.decode("utf-8", "replace"))
    return {"run": run["id"], **{key: run[key] for key in ("path", "head_branch", "head_sha", "created_at")},
            "tests": sorted(tests), "missing_logs": missing}


def collect(repository: str, start: date, end: date, output: Path) -> None:
    days = [(start + timedelta(offset)).isoformat() for offset in range((end - start).days + 1)]
    with ThreadPoolExecutor(12) as pool:
        red = [run for rows in pool.map(lambda day: _runs(repository, "failure", day), days) for run in rows]
        green = [run for rows in pool.map(lambda day: _runs(repository, "success", day), days) for run in rows]
        failures = list(pool.map(lambda run: _failures(repository, run), red))
    output.mkdir(parents=True, exist_ok=True)
    (output / "failures.json").write_text(json.dumps(failures), encoding="utf-8")
    (output / "green.json").write_text(json.dumps(green), encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("collect", "classify"))
    parser.add_argument("--repository", default="r9327/dof-atlas")
    parser.add_argument("--since", type=date.fromisoformat, default=date.today() - timedelta(90))
    parser.add_argument("--until", type=date.fromisoformat, default=date.today())
    parser.add_argument("--raw", type=Path, default=RAW / "ci")
    args = parser.parse_args(argv)
    if args.action == "collect":
        collect(args.repository, args.since, args.until, args.raw)
        return 0
    failures = json.loads((args.raw / "failures.json").read_text(encoding="utf-8"))
    green = json.loads((args.raw / "green.json").read_text(encoding="utf-8"))
    history = classify(failures, green, git_diff)
    payload = {"schema_version": 1, "kind": "test_ci_history",
               "since": args.since.isoformat(), "until": args.until.isoformat(),
               "failed_runs": len(failures),
               "runs_with_failed_tests": sum(bool(row["tests"]) for row in failures),
               "missing_logs": sum(row["missing_logs"] for row in failures),
               "tests": history}
    HISTORY.parent.mkdir(parents=True, exist_ok=True)
    HISTORY.write_text(json.dumps(payload, indent=1, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({key: value for key, value in payload.items() if key != "tests"}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

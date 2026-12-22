"""What each test already caught, from the CI logs GitHub still keeps.

``collect`` is read-only on GitHub (``gh api``) and needs network access.
``classify`` checks that the job itself passed, then compares the last failing commit of a branch with
the first later commit where the same job passed.

* ``code``     product or tooling code changed, the test did not: real defect;
* ``test``     only tests changed: the test was wrong or outdated;
* ``mixed``    both changed: not decidable from the diff alone;
* ``flaky``    the same commit failed and passed, with few tests failing together;
* ``incident`` same, but a whole group failed at once: environment, not the test;
* ``open``     no later green run of that job on the branch, or commits gone, or a
  run started by a comment or by hand: GitHub records the SHA of ``main`` for it,
  not the commit it tested, so two such runs are not comparable.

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

from tools.test_audit.measure import test_bodies
from tools.test_audit.runner import RAW, ROOT

HISTORY = ROOT / "docs" / "audits" / "tests" / "ci-history.json"
VERDICTS = ("code", "test", "mixed", "flaky", "incident", "open")
GROUP = 5
# Events whose recorded SHA is the tested commit.
COMMIT_EVENTS = ("push", "pull_request")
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


def classify(failures: list[dict[str, Any]], runs: list[dict[str, Any]],
             passed_jobs: Callable[[int], set[str]],
             diff: Callable[[str, str], list[str] | None]) -> dict[str, dict[str, Any]]:
    """Group failures by test, job and branch, then judge each episode once.

    A run only counts as green when the *same job* succeeded in it: a workflow
    can be green while the job was skipped, which proves nothing.
    """
    timeline: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for run in runs:
        timeline[run["path"], run["head_branch"]].append(run)
    for rows in timeline.values():
        rows.sort(key=lambda run: (run["created_at"], run["id"]))
    episodes: dict[tuple[str, str, str, str], list[dict[str, Any]]] = defaultdict(list)
    for failure in failures:
        for job, tests in failure["jobs"].items():
            for test in tests:
                episodes[test, failure["path"], failure["head_branch"], job].append(failure)
    # One verdict per test and branch: the same defect often fails several jobs.
    found: dict[tuple[str, str], list[tuple[str, str, set[int]]]] = defaultdict(list)
    for (test, path, branch, job), rows in episodes.items():
        rows.sort(key=lambda row: row["created_at"])
        last = rows[-1]
        red = {row["head_sha"] for row in rows}
        # A rerun keeps its run id: the same run then holds a red and a green attempt.
        green = [run for run in timeline[path, branch]
                 if run["id"] not in {row["id"] for row in rows} or run.get("run_attempt", 1) > 1]
        verdict = "open"
        if last.get("event", "push") not in COMMIT_EVENTS:
            pass
        elif any(run["head_sha"] in red and job in passed_jobs(run["id"]) for run in green):
            together = min(len(row["jobs"][job]) for row in rows)
            verdict = "flaky" if together <= GROUP else "incident"
        else:
            fixed = next((run for run in green if run["created_at"] > last["created_at"]
                          and job in passed_jobs(run["id"])), None)
            paths = diff(last["head_sha"], fixed["head_sha"]) if fixed else None
            if paths is not None:
                verdict = changed_kind(paths, "/".join(test.split(".")[:2]) + ".py")
        found[test, branch].append((verdict, last["created_at"][:10], {row["id"] for row in rows}))
    history: dict[str, dict[str, Any]] = {}
    for (test, _branch), rows in sorted(found.items()):
        entry = history.setdefault(test, {"runs": 0, "last": "", **dict.fromkeys(VERDICTS, 0)})
        entry["runs"] += len(set().union(*(row[2] for row in rows)))
        entry["last"] = max(entry["last"], *(row[1] for row in rows))
        entry[min((row[0] for row in rows), key=("flaky", "code", "mixed", "test", "incident", "open").index)] += 1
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
        rows += [{key: run[key] for key in ("id", "path", "head_branch", "head_sha", "created_at",
                                          "event", "run_attempt")}
                 for run in batch if not run["path"].endswith(IGNORED_WORKFLOWS)]
        if len(batch) < 100:
            break
    return rows


def _jobs(repository: str, run: int) -> list[dict[str, Any]]:
    raw = _api(f"repos/{repository}/actions/runs/{run}/jobs?per_page=100&filter=all")
    if raw is None:
        raise RuntimeError(f"GitHub jobs unavailable for run {run}")
    return json.loads(raw)["jobs"]


def _failures(repository: str, run: dict[str, Any]) -> dict[str, Any]:
    jobs: dict[str, list[str]] = {}
    missing = 0
    for job in _jobs(repository, run["id"]):
        if job["conclusion"] != "failure":
            continue
        log = _api(f"repos/{repository}/actions/jobs/{job['id']}/logs")
        if log is None:
            missing += 1
            continue
        tests = failed_tests(log.decode("utf-8", "replace"))
        if tests:
            jobs[job["name"]] = sorted(tests)
    return {**run, "jobs": jobs, "missing_logs": missing}


def collect(repository: str, start: date, end: date, output: Path) -> None:
    days = [(start + timedelta(offset)).isoformat() for offset in range((end - start).days + 1)]
    with ThreadPoolExecutor(12) as pool:
        red = [run for rows in pool.map(lambda day: _runs(repository, "failure", day), days) for run in rows]
        green = [run for rows in pool.map(lambda day: _runs(repository, "success", day), days) for run in rows]
        # A run that ends green may hide a red first attempt.
        retried = [run for run in green if run["run_attempt"] > 1]
        failures = list(pool.map(lambda run: _failures(repository, run), red + retried))
    output.mkdir(parents=True, exist_ok=True)
    (output / "failures.json").write_text(json.dumps(failures), encoding="utf-8")
    (output / "runs.json").write_text(json.dumps(red + green), encoding="utf-8")


class _PassedJobs:
    """Successful job names of a run, fetched once and kept on disk."""

    def __init__(self, repository: str, cache: Path) -> None:
        self.repository = repository
        self.cache = cache
        self.known = json.loads(cache.read_text(encoding="utf-8")) if cache.is_file() else {}

    def __call__(self, run: int) -> set[str]:
        if str(run) not in self.known:
            self.known[str(run)] = sorted({job["name"] for job in _jobs(self.repository, run)
                                           if job["conclusion"] == "success"})
            if len(self.known) % 100 == 0:
                self.save()
        return set(self.known[str(run)])

    def save(self) -> None:
        self.cache.write_text(json.dumps(self.known), encoding="utf-8")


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
    runs = json.loads((args.raw / "runs.json").read_text(encoding="utf-8"))
    passed = _PassedJobs(args.repository, args.raw / "passed_jobs.json")
    history = classify(failures, runs, passed, git_diff)
    passed.save()
    known = {f"tests.{path.stem}.{name}" for path in (ROOT / "tests").glob("test_*.py") for name in test_bodies(path)}
    gone = len(history) - len(history.keys() & known)
    history = {name: {key: value for key, value in row.items() if value}
               for name, row in sorted(history.items()) if name in known}
    payload = {"schema_version": 1, "kind": "test_ci_history",
               "since": args.since.isoformat(), "until": args.until.isoformat(),
               "failed_runs": len(failures),
               "runs_with_failed_tests": sum(bool(row["jobs"]) for row in failures),
               "missing_logs": sum(row["missing_logs"] for row in failures),
               "failed_tests_gone_since": gone, "tests": history}
    HISTORY.parent.mkdir(parents=True, exist_ok=True)
    head = json.dumps({key: value for key, value in payload.items() if key != "tests"}, indent=1)[:-2]
    rows = ",\n".join(f"  {json.dumps(name)}: {json.dumps(row)}" for name, row in history.items())
    HISTORY.write_text(f'{head},\n "tests": {{\n{rows}\n }}\n}}\n', encoding="utf-8")
    print(json.dumps({key: value for key, value in payload.items() if key != "tests"}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

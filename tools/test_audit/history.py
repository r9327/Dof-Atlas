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

``trend`` compares recent PR certifications with ``ci-trend.json``: duration, cost
of each job, unstable tests. It exits 0 when within the limits, 1 on an alert and 2
when not measured: missing data is never good news.
"""
from __future__ import annotations

import argparse
import io
import json
import os
import re
import statistics
import subprocess
import time
import zipfile
from collections import defaultdict
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from tools.test_audit.measure import test_bodies
from tools.test_audit.runner import RAW, ROOT
from tools.test_audit.stability import load as quarantined

HISTORY = ROOT / "docs" / "audits" / "tests" / "ci-history.json"
VERDICTS = ("code", "test", "mixed", "flaky", "incident", "open")
GROUP = 5
# Events whose recorded SHA is the tested commit.
COMMIT_EVENTS = ("push", "pull_request")
# Workflows without unit tests, whose failures are frequent and unrelated.
IGNORED_WORKFLOWS = ("delivery-guard.yml", "ai-context-ci.yml")

TREND = ROOT / "docs" / "audits" / "tests" / "ci-trend.json"
CERTIFICATION = "phase-certification.yml"
EVIDENCE = "domain_test_evidence.json"
LISTED = 100  # green runs whose duration is read, in one call
WINDOW = 30  # most recent runs whose jobs, and whose test evidence, are read
MIN_RUNS = 20  # green runs, for the durations and costs of a PR
MIN_SAMPLES = 5  # for one job, and for the runs whose test evidence is readable
MAX_CALLS = 100
SPACING = 1.0
MAX_EVIDENCE = 8_000_000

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


class NotMeasured(Exception):
    """The data is missing, partial or too scarce to conclude."""


class _Spaced:
    """GitHub reads one at a time, spaced and capped. The first refusal ends them all."""

    def __init__(self, limit: int = MAX_CALLS, spacing: float = SPACING) -> None:
        self.left = limit
        self.spacing = spacing
        self.stopped = ""

    def __call__(self, path: str) -> bytes:
        if not self.stopped and self.left <= 0:
            self.stopped = "plafond d'appels atteint ; relancer reprend où la lecture s'est arrêtée"
        if self.stopped:
            raise NotMeasured(self.stopped)
        self.left -= 1
        time.sleep(self.spacing)
        done = subprocess.run(["gh", "api", path], capture_output=True, check=False)
        if done.returncode:
            quota = b"rate limit" in (done.stdout + done.stderr).lower()
            self.stopped = "quota GitHub atteint" if quota else f"GitHub ne répond pas pour {path.split('?')[0]}"
            raise NotMeasured(self.stopped)
        return done.stdout


def _minutes(start: str, end: str) -> float:
    first, last = (datetime.fromisoformat(text.replace("Z", "+00:00")) for text in (start, end))
    return max(0.0, (last - first).total_seconds() / 60)


def _system(labels: Iterable[str]) -> str:
    names = " ".join(labels).lower()
    return "windows" if "windows" in names else "linux" if "ubuntu" in names or "linux" in names else "autre"


def _run_jobs(api: Callable[[str], bytes], base: str, run: dict[str, Any]) -> list[dict[str, Any]]:
    """Minutes of each job of a run, reruns included: they cost too."""
    body = json.loads(api(f"{base}/runs/{run['id']}/jobs?per_page=100&filter=all"))
    if body["total_count"] != len(body["jobs"]):
        raise NotMeasured(f"liste de jobs incomplète pour le run {run['id']}")
    ran = [job for job in body["jobs"] if job["conclusion"] != "skipped" and job["started_at"] and job["completed_at"]]
    if not ran:
        raise NotMeasured(f"aucun job dans le run {run['id']}")
    return [{"name": job["name"], "system": _system(job["labels"]),
             "minutes": _minutes(job["started_at"], job["completed_at"])} for job in ran]


def _run_unstable(api: Callable[[str], bytes], base: str, run: dict[str, Any]) -> dict[str, str] | None:
    """Verdict of each rerun test, or ``None`` when the run left no readable evidence."""
    name = f"phase-certification-{run['id']}-{run['run_attempt']}"
    found = [row for row in json.loads(api(f"{base}/runs/{run['id']}/artifacts?per_page=100"))["artifacts"]
             if row["name"] == name and not row["expired"]]
    if not found:
        return None
    try:
        with zipfile.ZipFile(io.BytesIO(api(f"{base}/artifacts/{found[0]['id']}/zip"))) as archive:
            members = [item for item in archive.infolist()
                       if item.filename.split("/")[-1] == EVIDENCE and item.file_size <= MAX_EVIDENCE]
            tests = json.loads(archive.read(members[0])).get("unstable_tests") if len(members) == 1 else None
            return None if tests is None else {test: str(row["verdict"]) for test, row in tests.items()}
    except (zipfile.BadZipFile, ValueError, AttributeError, KeyError, TypeError):
        return None


def gather(api: Callable[[str], bytes], repository: str, cache: Path) -> dict[str, Any]:
    """Recent certifications of PRs. A finished run never changes: it is read once."""
    base = f"repos/{repository}/actions"

    def recent(status: str, count: int) -> list[dict[str, Any]]:
        return json.loads(api(f"{base}/workflows/{CERTIFICATION}/runs?event=pull_request&status={status}"
                              f"&per_page={count}"))["workflow_runs"]

    def once(kind: str, run: dict[str, Any], read: Callable[..., Any]) -> Any:
        path = cache / f"{kind}-{run['id']}-{run['run_attempt']}.json"
        if not path.is_file():
            value = json.dumps(read(api, base, run))
            cache.mkdir(parents=True, exist_ok=True)
            path.write_text(value, encoding="utf-8")
        return json.loads(path.read_text(encoding="utf-8"))

    green = recent("success", LISTED)
    both = sorted(green + recent("failure", WINDOW), key=lambda run: run["created_at"], reverse=True)[:WINDOW]
    data = {"days": sorted(run["created_at"][:10] for run in green),
            "durations": [_minutes(run["run_started_at"], run["updated_at"]) for run in green],
            "runs": [once("jobs", run, _run_jobs) for run in green[:WINDOW]], "unstable": [], "missing": ""}
    try:
        data["unstable"] = [once("tests", run, _run_unstable) for run in both]
    except NotMeasured as reason:  # The durations above are complete; a part of the evidence is worth nothing.
        data["missing"] = str(reason)
    return data


def measured(data: dict[str, Any], quarantine: int) -> dict[str, Any]:
    """Current values; one that has too few runs behind it is ``None``."""
    runs = data["runs"]
    if len(runs) < MIN_RUNS:
        raise NotMeasured(f"{len(runs)} runs verts, {MIN_RUNS} au moins")
    jobs: dict[str, list[float]] = defaultdict(list)
    for run in runs:
        for job in run:
            jobs[f"{job['name']} ({job['system']})"].append(job["minutes"])
    durations = data["durations"]
    values: dict[str, Any] = {"pr_median": statistics.median(durations), "pr_max": max(durations)}
    for system in ("windows", "linux"):
        values[f"{system}_per_pr"] = statistics.median(
            sum(job["minutes"] for job in run if job["system"] == system) for run in runs)
    readable = [tests for tests in data["unstable"] if tests is not None]
    unstable = {test for tests in readable for test, verdict in tests.items() if verdict.startswith("UNSTABLE")}
    return {"values": {name: round(value, 1) for name, value in values.items()},
            "jobs": {name: {"runs": len(seen), "total": round(sum(seen), 1),
                            "median": round(statistics.median(seen), 1) if len(seen) >= MIN_SAMPLES else None}
                     for name, seen in jobs.items()},
            "tests": {"rerun": len({test for tests in readable for test in tests}) if len(readable) >= MIN_SAMPLES
                      else None,
                      "unstable": len(unstable) if len(readable) >= MIN_SAMPLES else None,
                      "quarantined": quarantine},
            "evidence_runs": len(readable), "missing": data["missing"], "runs": len(durations), "costed_runs": len(runs), "since": data["days"][0], "until": data["days"][-1]}


def alerts(now: dict[str, Any], reference: dict[str, Any]) -> list[str]:
    """Values above the reference by more than the written percentage *and* minutes."""
    def grown(name: str, value: float, before: float, limit: dict[str, float]) -> list[str]:
        over = value > before * (1 + limit["percent"] / 100) and value > before + limit["minutes"]
        return [f"{name} : {value:.1f} min, référence {before:.1f} min"] if over else []

    limits, found = reference["thresholds"], []
    for name, value in now["values"].items():
        found += grown(LABELS[name], value, reference["values"][name], limits[name])
    for name, row in now["jobs"].items():
        if row["median"] is not None and name in reference["jobs"]:
            found += grown(name, row["median"], reference["jobs"][name], limits["job"])
    for name in ("unstable", "quarantined"):
        if now["tests"][name] is not None and now["tests"][name] > limits[name]:
            found.append(f"{LABELS[name]} : {now['tests'][name]}, {limits[name]} au plus")
    return found


LABELS = {"pr_median": "Durée médiane d'une PR", "pr_max": "Durée maximale d'une PR",
          "windows_per_pr": "Minutes Windows par PR", "linux_per_pr": "Minutes Linux par PR",
          "unstable": "Tests instables vus", "quarantined": "Tests en quarantaine"}


def trend_report(now: dict[str, Any], reference: dict[str, Any], found: list[str]) -> str:
    def cell(value: float | None) -> str:
        return "non mesuré" if value is None else f"{value:g}".replace(".", ",")

    verdict = "ALERTE" if found else "NON MESURÉ : tests instables" if now["tests"]["unstable"] is None else "OK"
    lines = [f"## Suivi de la CI : {verdict}", "",
             f"{now['runs']} certifications de PR vertes, du {now['since']} au {now['until']}. "
             f"Coût lu sur les {now['costed_runs']} dernières. Preuves de tests lues : {now['evidence_runs']}{', ' + now['missing'] if now['missing'] else ''}.", "",
             *(f"- **{line}**" for line in found), *([""] if found else []),
             "| Mesure (min) | Actuel | Référence |", "|---|---:|---:|"]
    lines += [f"| {LABELS[name]} | {cell(value)} | {cell(reference['values'][name])} |"
              for name, value in now["values"].items()]
    lines += ["", f"Tests relancés : {cell(now['tests']['rerun'])}, dont instables : {cell(now['tests']['unstable'])}. "
              f"En quarantaine : {now['tests']['quarantined']}.", "",
              *(head := ["| Job | Passages | Médiane (min) | Référence | Cumul (min) |", "|---|---:|---:|---:|---:|"])]
    rare = []
    for name, row in sorted(now["jobs"].items(), key=lambda item: -item[1]["total"]):
        before = cell(reference["jobs"][name]) if name in reference["jobs"] else "aucune"
        (rare if row["median"] is None else lines).append(
            f"| {name.replace('|', '/')} | {row['runs']} | {cell(row['median'])} | {before} | {cell(row['total'])} |")
    if rare:
        lines += ["", f"<details><summary>{len(rare)} jobs lancés moins de {MIN_SAMPLES} fois : "
                  "médiane non mesurée</summary>", "", *head, *rare, "", "</details>"]
    return "\n".join(lines)


def trend(repository: str, cache: Path, *, lock: bool = False, api: Callable[[str], bytes] | None = None,
          path: Path = TREND) -> int:
    reference = json.loads(path.read_text(encoding="utf-8"))
    try:
        now = measured(gather(api or _Spaced(), repository, cache), len(quarantined(ROOT)))
    except NotMeasured as reason:
        text, found, code = f"## Suivi de la CI : NON MESURÉ\n\n{reason}.", [], 2
    else:
        if lock:
            reference |= {"since": now["since"], "until": now["until"], "runs": now["runs"],
                          "costed_runs": now["costed_runs"], "values": now["values"],
                          "jobs": {name: row["median"] for name, row in sorted(now["jobs"].items())
                                   if row["median"] is not None}}
            path.write_text(json.dumps(reference, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        found = alerts(now, reference)
        text, code = trend_report(now, reference, found), 1 if found else 2 if now["tests"]["unstable"] is None else 0
    print(text)
    for line in found:
        print(f"::error title=La CI regrossit::{line}")
    if target := os.environ.get("GITHUB_STEP_SUMMARY"):
        with Path(target).open("a", encoding="utf-8") as summary:
            summary.write(text + "\n")
    return code


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("collect", "classify", "trend"))
    parser.add_argument("--repository", default="r9327/dof-atlas")
    parser.add_argument("--since", type=date.fromisoformat, default=date.today() - timedelta(90))
    parser.add_argument("--until", type=date.fromisoformat, default=date.today())
    parser.add_argument("--raw", type=Path, default=RAW / "ci")
    parser.add_argument("--lock", action="store_true", help="trend: the current values become the reference")
    args = parser.parse_args(argv)
    if args.action == "trend":
        return trend(args.repository, args.raw / "trend", lock=args.lock)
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

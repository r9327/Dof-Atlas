"""Unstable tests: bounded rerun, visible quarantine, exit on proof only.

A rerun is a diagnosis, never a pardon:

* ``DEFECT``       failed again every time: a real defect, blocks;
* ``UNSTABLE_NEW`` passed on a rerun but is not in quarantine: blocks, open an
  issue. A test that only passes alone may also depend on the test order;
* ``UNSTABLE_KNOWN`` passed on a rerun and is in quarantine with its issue: does
  not block, is reported as unstable and never as a success;
* ``INCIDENT``     too many failures at once: nothing is rerun, blocks.

``quarantine.json`` is the only list. A test leaves ``quarantined`` for
``released`` with the result of ``prove``: fresh processes on a loaded machine.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from tools.test_audit.runner import ROOT

QUARANTINE = "tools/test_audit/quarantine.json"
MAX_TESTS = 5
RERUNS = 2
PROOF_RUNS = 20
TIMEOUT = 120
TEST_ID = re.compile(r"tests\.test_\w+\.\w+\.test\w*")


def validated(payload: Any) -> dict[str, Any]:
    """The quarantine file, or ``ValueError`` when an entry lacks its evidence."""
    if not isinstance(payload, dict) or payload.get("schema_version") != 1:
        raise ValueError("Quarantine: unknown schema")
    seen: set[str] = set()
    for state in ("quarantined", "released"):
        rows = payload.get(state)
        if not isinstance(rows, list):
            raise ValueError(f"Quarantine: {state} must be a list")
        for row in rows:
            test = row.get("test") if isinstance(row, dict) else None
            if not isinstance(test, str) or not TEST_ID.fullmatch(test) or test in seen:
                raise ValueError(f"Quarantine: invalid or repeated test {test!r}")
            seen.add(test)
            if type(row.get("issue")) is not int or row["issue"] < 1 or not str(row.get("cause") or "").strip():
                raise ValueError(f"Quarantine: {test} needs its issue and its cause")
            if state == "released" and not proven(row.get("proof")):
                raise ValueError(f"Quarantine: {test} left without {PROOF_RUNS} loaded runs and zero failure")
    return payload


def proven(proof: Any) -> bool:
    return (isinstance(proof, dict) and type(proof.get("runs")) is int and proof["runs"] >= PROOF_RUNS
            and proof.get("failures") == 0 and type(proof.get("load")) is int and proof["load"] >= 1)


def load(root: Path, *, base: str | None = None, critical: Iterable[str] = ()) -> dict[str, int]:
    """Quarantined tests and their issue, checked against the base version of the file."""
    current = validated(json.loads((root / QUARANTINE).read_text(encoding="utf-8")))
    known = {row["test"]: row["issue"] for row in current["quarantined"]}
    if forbidden := known.keys() & set(critical):
        raise ValueError(f"Quarantine: critical tests are never quarantined: {sorted(forbidden)}")
    if base:
        released = {row["test"] for row in current["released"]}
        before = {row["test"] for row in validated(json.loads(base))["quarantined"]}
        if lost := before - known.keys() - released:
            raise ValueError(f"Quarantine: left without proof: {sorted(lost)}")
    return known


def run_alone(test: str, root: Path = ROOT) -> bool:
    """Run one test in a fresh process with its own home; a skip is not a pass."""
    code = ("import sys,unittest\n"
            "r=unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromName(sys.argv[1]))\n"
            "sys.exit(not(r.wasSuccessful() and r.testsRun==1 and not r.skipped and not r.expectedFailures))")
    with tempfile.TemporaryDirectory(prefix="atlas-rerun-", ignore_cleanup_errors=True) as home:
        environment = {**os.environ, "HOME": home, "TMPDIR": home, "TEMP": home, "TMP": home}
        try:
            return subprocess.run([sys.executable, "-X", "utf8", "-c", code, test], cwd=root, env=environment,
                                  capture_output=True, timeout=TIMEOUT, check=False).returncode == 0
        except subprocess.TimeoutExpired:
            return False


def unsuccessful(result: unittest.TestResult) -> list[str]:
    """Identity behind each failure; fixtures and subtests keep their own owner."""
    owners = [getattr(test, "test_case", test).id() for test, _ in (*result.failures, *result.errors)]
    owners += [test.id() for test in result.unexpectedSuccesses]
    return sorted({name if name.startswith("tests.") else f"tests.{name}" for name in owners})


def review(failed: Iterable[str], known: dict[str, int],
           rerun: Callable[[str], bool] = run_alone) -> dict[str, Any]:
    """Verdict on each failed test. ``blocking`` is false only if all are known unstable."""
    failed = sorted(set(failed))
    tests: dict[str, dict[str, Any]] = {}
    for test in failed:
        outcomes: list[bool] = []
        if len(failed) > MAX_TESTS or not TEST_ID.fullmatch(test):
            verdict = "INCIDENT"
        else:
            while len(outcomes) < RERUNS and not any(outcomes):
                outcomes.append(rerun(test))
            verdict = "DEFECT" if not any(outcomes) else "UNSTABLE_KNOWN" if test in known else "UNSTABLE_NEW"
        tests[test] = {"verdict": verdict, "issue": known.get(test),
                       "reruns": ["ok" if passed else "fail" for passed in outcomes]}
    return {"tests": tests, "blocking": any(row["verdict"] != "UNSTABLE_KNOWN" for row in tests.values())}


def announce(report: dict[str, Any], known: dict[str, int]) -> None:
    """Show failures and the whole quarantine in the log and the job summary."""
    if not report["tests"] and not known:
        return
    lines = ["## Tests instables", ""]
    for test, row in report["tests"].items():
        issue = f", #{row['issue']}" if row["issue"] else ""
        lines.append(f"- `{test}` : {row['verdict']}{issue}, relances : {', '.join(row['reruns']) or 'aucune'}")
        level = "warning" if row["verdict"] == "UNSTABLE_KNOWN" else "error"
        print(f"::{level} title=Test {row['verdict']}::{test}{issue}", flush=True)
    lines += [f"- En quarantaine : `{test}` (#{issue})" for test, issue in sorted(known.items())]
    print("\n".join(lines), flush=True)
    if target := os.environ.get("GITHUB_STEP_SUMMARY"):
        with Path(target).open("a", encoding="utf-8") as summary:
            summary.write("\n".join(lines) + "\n")


def prove(test: str, root: Path, runs: int, jobs: int) -> dict[str, Any]:
    """Repeat one test in fresh processes while every core is already busy."""
    load_processes = (os.cpu_count() or 1) + 1
    burners = [subprocess.Popen([sys.executable, "-c", "while True: pass"]) for _ in range(load_processes)]
    try:
        with ThreadPoolExecutor(jobs) as pool:
            outcomes = list(pool.map(lambda _: run_alone(test, root), range(runs)))
    finally:
        for burner in burners:
            burner.kill()
            burner.wait()
    return {"runs": runs, "failures": outcomes.count(False), "load": load_processes}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("action", choices=("run", "prove", "list"))
    parser.add_argument("tests", nargs="*", help="run: unittest names; prove: exact test identities")
    parser.add_argument("--runs", type=int, default=PROOF_RUNS)
    parser.add_argument("--jobs", type=int, default=2, help="prove: runs in parallel, which adds load")
    args = parser.parse_args(argv)
    known = load(ROOT)
    if args.action == "list":
        print(json.dumps(known, indent=1))
        return 0
    if not args.tests:
        parser.error("name at least one test")
    if args.action == "prove":
        proofs = {test: prove(test, ROOT, args.runs, args.jobs) for test in args.tests}
        print(json.dumps(proofs, indent=1))
        return 0 if all(map(proven, proofs.values())) else 1
    result = unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromNames(args.tests))
    report = review(unsuccessful(result), known)
    announce(report, known)
    return 1 if report["blocking"] or not result.testsRun else 0


if __name__ == "__main__":
    raise SystemExit(main())

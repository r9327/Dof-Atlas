"""`agent check --run-tests`: the tests the PR certificate would run, before the push.

Same engine as CI (`ci_domain_certification.select_domain_tests`), applied to a
snapshot of the work tree: a Git commit object that no branch points to. The tests
run in one child process, at-risk first, until a time limit. What was not run, or
cannot be reproduced on this machine, is listed: it is never a success.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import contextlib
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time
from typing import Any
import unittest

from tools.atlas_full_suite_proof import ProofResult

MARGIN_SECONDS = 60
MIN_SECONDS, MAX_SECONDS = 90, 1800
LFS_POINTER = b"version https://git-lfs.github.com/spec/v1"
# Prepared by the runner before the tests; ignored by Git or stored in LFS.
FIXTURES = {
    "images LFS": ("data/images/misc/dofus_atlas_logo.png",
                   'git lfs pull --include="data/images/misc/**,data/encyclopedia/images/quests/**"'),
    "catalogue des quêtes": ("data/cache/dofus_maps/raw/doduda_cli",
                             "python -m scripts.windows.quest_assets --download"),
}
# Fast checks at the start of every PR run.
QUICK = {
    "index IA non versionné": ("tools.ai_context", "check"),
    "références des workflows": ("tools.ci_workflows", "check"),
}
DEBT_LABEL = "dette statique : "
DEBT_TOOLS = ("atlas", "ruff", "vulture", "pyright")


def _git(root: Path, *args: str, env: dict[str, str] | None = None) -> str:
    return subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, encoding="utf-8",
                          check=True, timeout=120, env=env).stdout.strip()


def snapshot(root: Path) -> str:
    """Commit object holding the present work tree. Index, branch and files are untouched."""
    head = _git(root, "rev-parse", "HEAD")
    if not _git(root, "status", "--porcelain"):
        return head
    with tempfile.TemporaryDirectory(prefix="atlas-check-") as folder:
        env = {**os.environ, "GIT_INDEX_FILE": str(Path(folder) / "index")}
        for name in ("AUTHOR", "COMMITTER"):
            env |= {f"GIT_{name}_NAME": "atlas-check", f"GIT_{name}_EMAIL": "atlas-check@invalid"}
        _git(root, "read-tree", "HEAD", env=env)
        _git(root, "add", "-A", env=env)
        return _git(root, "commit-tree", _git(root, "write-tree", env=env), "-p", head,
                    "-m", "atlas agent check snapshot", env=env)


def select(root: Path, base_ref: str) -> dict[str, Any]:
    """The plan of the PR certificate for this work tree, and its exact modules."""
    from tools import ci_domain_certification as ci

    candidate = snapshot(root)
    base = _git(root, "rev-parse", "--verify", base_ref + "^{commit}")
    paths, deleted = ci.exact_git_diff(base, candidate)
    if not paths:
        return {"status": "NO_CHANGES", "candidate_sha": candidate, "base_sha": base, "modules": [], "reasons": []}
    owners = tuple(ci.scope_owners_at(sha, paths) for sha in (base, candidate))
    plan = ci.plan_domains(base_sha=base, candidate_sha=candidate, paths=paths, deleted=deleted, scope_owners=owners)
    report = {"candidate_sha": candidate, "base_sha": base, "changed_paths": paths, "domains": plan["domains"],
              "unknown_paths": plan["unknown_paths"], "deleted_paths": plan["deleted_paths"]}
    if plan["status"] != "READY_TO_EXECUTE":
        return {**report, "status": "BLOCKED", "modules": [], "reasons": plan["reasons"]}
    chosen = ci.select_domain_tests(plan, root=root, base_sha=base, head=candidate)
    return {**report, "status": "READY", "modules": chosen["mandatory"], "mode": chosen["selection"]["mode"],
            "reasons": chosen["selection"]["reasons"], "first": ci.at_risk(root, chosen["mandatory"], paths)}


def missing_fixtures(root: Path) -> dict[str, str]:
    """What the CI runner prepares and this machine does not have, with its command."""
    missing = {}
    for label, (relative, command) in FIXTURES.items():
        path = root / relative
        absent = not path.exists() or (path.is_dir() and not any(path.iterdir()))
        if absent or (path.is_file() and path.read_bytes()[:len(LFS_POINTER)] == LFS_POINTER):
            missing[label] = command
    return missing


def time_limit(root: Path, modules: list[str], asked: int | None) -> int:
    """Twice the measured cost of the selection, unless a limit is given."""
    if asked is not None:
        return asked
    from .ci_test_order import UNKNOWN_SECONDS, measured_costs

    try:
        costs = measured_costs(root)
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        costs = {}
    expected = sum(costs.get(name, UNKNOWN_SECONDS / 10) for name in modules)
    return int(min(MAX_SECONDS, max(MIN_SECONDS, 2 * expected + MARGIN_SECONDS)))


def quick_checks(root: Path, base_ref: str) -> list[dict[str, Any]]:
    """Static checks of a PR. An analyser that is not installed is NOT_RUN."""
    commands = {**QUICK, **{DEBT_LABEL + tool: ("tools.static_debt", "--tools", tool, "--base-ref", base_ref)
                            for tool in DEBT_TOOLS}}

    def one(item: tuple[str, tuple[str, ...]]) -> dict[str, Any]:
        label, command = item
        try:
            done = subprocess.run([sys.executable, "-m", *command], cwd=root, capture_output=True, text=True,
                                  encoding="utf-8", errors="replace", timeout=300, check=False)
        except (OSError, subprocess.SubprocessError) as error:
            return {"check": label, "status": "NOT_RUN", "detail": type(error).__name__}
        detail = (done.stdout + done.stderr).strip()[-600:]
        # Only a written verdict is a failure of the change; a missing tool is not.
        judged = label in QUICK or done.stdout.startswith("Static debt: FAIL")
        return {"check": label, "status": "PASS" if not done.returncode else "FAIL" if judged else "NOT_RUN",
                "detail": detail if done.returncode else ""}

    with ThreadPoolExecutor(max_workers=3) as pool:
        return list(pool.map(one, commands.items()))


def _outcome(modules: list[str], completed: list[list[str]], end: str, code: int | None) -> dict[str, Any]:
    """A module that was cut before its last test counts as not executed."""
    bad = sorted({test for test, status in completed if status not in ("ok", "skip")})
    seen = {module for module in modules if any(module + "." in test + "." for test, _status in completed)}
    if not end and completed:
        seen -= {module for module in modules if module + "." in completed[-1][0] + "."}
    # Without an end, a process that returned a code died: a crash, not a delay.
    passed = end == "end" and code == 0 and not bad
    return {
        "status": "PASS" if passed else "TIMEOUT" if code is None and not bad else "FAIL",
        "failed_tests": bad, "not_run_modules": [] if end == "end" else sorted(set(modules) - seen),
        "skipped_tests": sum(status == "skip" for _test, status in completed),
        "tests_run": len({test for test, _status in completed}),
    }


def _bounded(command: list[str], root: Path, output: Path, limit: int) -> int | None:
    """Exit code, or None at the limit. Tests start processes: the whole tree is stopped."""
    windows = os.name == "nt"
    with output.open("wb") as stream:
        process = subprocess.Popen(command, cwd=root, stdin=subprocess.DEVNULL, stdout=stream,
                                   stderr=subprocess.STDOUT, start_new_session=not windows)
        try:
            return process.wait(timeout=limit)
        except subprocess.TimeoutExpired:
            if windows:
                subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"], capture_output=True, check=False)
            else:
                os.killpg(process.pid, signal.SIGKILL)
            process.kill()
            process.wait(timeout=30)
            return None


def run(root: Path, selection: dict[str, Any], limit: int) -> dict[str, Any]:
    """Run the selected modules in a child process that keeps a journal of results."""
    modules = selection["modules"]
    if not modules:
        return {"status": "NOT_REQUIRED", "modules": [], "tests_executed": False, "exit_code": None,
                "failed_tests": [], "not_run_modules": [], "skipped_tests": 0, "tests_run": 0, "duration_seconds": 0.0}
    started = time.perf_counter()
    with tempfile.TemporaryDirectory(prefix="atlas-check-", ignore_cleanup_errors=True) as folder:
        request, journal = Path(folder) / "request.json", Path(folder) / "journal.jsonl"
        request.write_text(json.dumps({"modules": modules, "first": selection["first"]}), encoding="utf-8")
        command = [sys.executable, "-X", "faulthandler", "-m", "tools.atlas_doctor_lib.local_ci",
                   str(request), str(journal)]
        output = Path(folder) / "output.txt"
        code = _bounded(command, root, output, limit)
        tail = output.read_text(encoding="utf-8", errors="replace").splitlines()[-40:]
        lines = journal.read_text(encoding="utf-8").splitlines() if journal.is_file() else []
    rows = [json.loads(line) for line in lines if line.endswith("]")]
    end = rows.pop()[1] if rows and not rows[-1][0] else ""
    outcome = _outcome(modules, rows, end, code)
    return {**outcome, "modules": modules, "exit_code": code, "tests_executed": True, "limit_seconds": limit,
            "output_tail": tail if outcome["status"] != "PASS" else [],
            "duration_seconds": round(time.perf_counter() - started, 1)}


def check(root: Path, base_ref: str, *, limit: int | None = None) -> dict[str, Any]:
    """Selection of the certificate, quick checks, and the tests really executed."""
    try:
        with contextlib.redirect_stdout(sys.stderr):  # The report of `--json` owns stdout.
            selection = select(root, base_ref)
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        selection = {"status": "UNAVAILABLE", "modules": [], "reasons": [f"{type(error).__name__}: {error}"[:300]]}
    report: dict[str, Any] = {"selection": selection, "quick_checks": quick_checks(root, base_ref),
                              "missing_fixtures": missing_fixtures(root), "execution": None}
    if selection["status"] == "READY":
        report["execution"] = run(root, selection, time_limit(root, selection["modules"], limit))
    return report


def not_covered(report: dict[str, Any]) -> list[str]:
    """In plain words, what the PR will run and this check did not."""
    selection, execution = report["selection"], report["execution"]
    lines = []
    if selection["status"] in {"BLOCKED", "UNAVAILABLE"}:
        detail = ", ".join(selection.get("unknown_paths") or selection.get("deleted_paths") or [])[:300]
        lines.append(f"Sélection de la CI impossible ({'; '.join(selection['reasons'])}) {detail}".strip()
                     + " : seuls les tests ciblés de Doctor ont été lancés.")
    if execution and execution["not_run_modules"]:
        names = execution["not_run_modules"]
        why = (f"limite de {execution['limit_seconds']} s ; relancer avec --timeout-seconds {MAX_SECONDS}"
               if execution["status"] == "TIMEOUT" else "arrêt après un échec")
        lines.append(f"{len(names)} modules non lancés ({why}) : " + ", ".join(names[:10])
                     + (" …" if len(names) > 10 else ""))
    if execution and execution["skipped_tests"]:
        lines.append(f"{execution['skipped_tests']} tests sautés sur cette machine : la CI Windows les lance.")
    lines += [f"Manque ici : {label}. Des tests peuvent échouer sans défaut. Préparer : {command}"
              for label, command in report["missing_fixtures"].items()]
    lines += [f"Non lancé : {row['check']} (outil épinglé absent)"
              for row in report["quick_checks"] if row["status"] == "NOT_RUN"]
    return lines + ["Jobs spécialisés, Windows et contrat de livraison : seulement dans la CI."]


def _child(request: Path, journal: Path) -> int:
    from .ci_test_order import run_ordered

    asked = json.loads(request.read_text(encoding="utf-8"))
    with journal.open("a", encoding="utf-8", newline="\n") as stream:
        def write(test: str, status: str) -> None:
            stream.write(json.dumps([test, status]) + "\n")
            stream.flush()

        class Journal(ProofResult):
            def _record(self, test: unittest.case.TestCase, status: str) -> None:
                super()._record(test, status)
                write(*self.completed[-1])

        loader = unittest.TestLoader()
        suites = {name: loader.loadTestsFromName(name) for name in asked["modules"]}
        result, stopped = run_ordered(suites, asked["first"], (), Journal)
        for test, _trace in result.errors:  # A class fixture or an import has no identity of its own.
            write(test.id(), "error")
        write("", "stopped" if stopped else "end")
    return 0 if result.wasSuccessful() and not stopped else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("request", type=Path)
    parser.add_argument("journal", type=Path)
    args = parser.parse_args(argv)
    return _child(args.request, args.journal)


if __name__ == "__main__":
    raise SystemExit(main())

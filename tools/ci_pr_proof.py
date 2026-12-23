"""Find the previous green certificate of a pull request, from GitHub itself.

A later commit of a PR (most often an update from main) may reuse what an
earlier commit already proved. This module only authenticates that proof: which
commit, which tree, which run, which test modules and jobs. What the new commit
may take from it is decided by ``atlas_doctor_lib.ci_proof_reuse``.

Every missing, stale, altered or unexpected answer is a refusal: the caller
then runs everything, as if this file did not exist.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import io
import json
import os
import re
import subprocess
import urllib.error
import urllib.request
import zipfile
from collections.abc import Callable
from pathlib import Path
from typing import Any
from urllib.parse import quote

from tools.atlas_doctor_lib.ci_test_selection import CONTRACTS
from tools.atlas_doctor_lib.impact_tests import ENGINE_FILES

WORKFLOW = ".github/workflows/phase-certification.yml"
CERTIFY_JOB = "Phase Certification / Domain or Release Validation"
TESTS_STEP = "Run independently required domain certification"
# These files decide what is run, proved and reused: no proof survives them.
TRUST_FILES = tuple(sorted({
    WORKFLOW, "tools/atlas_full_suite_proof.py", "tools/atlas_doctor_lib/ci_orchestrator.py",
    "tools/test_audit/stability.py", *ENGINE_FILES}))
MAX_AGE = dt.timedelta(days=7)
MAX_BYTES = 8_000_000
SHA = re.compile(r"[0-9a-f]{40}")
MODULE = re.compile(r"tests\.test_\w+")


class Refused(Exception):
    """This proof cannot be trusted for this candidate."""


def _git(root: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", *args], cwd=root, capture_output=True, text=True,
                          timeout=60, check=check)


def _moment(text: Any) -> dt.datetime:
    return dt.datetime.fromisoformat(str(text).replace("Z", "+00:00"))


def _eligible(run: dict[str, Any], *, repo: str, branch: str, now: dt.datetime) -> bool:
    return (run.get("name") == "Phase Certification" and run.get("path") == WORKFLOW
            and run.get("event") == "pull_request" and run.get("head_branch") == branch
            and run.get("status") == "completed" and run.get("conclusion") == "success"
            and (run.get("repository") or {}).get("full_name") == repo
            and (run.get("head_repository") or {}).get("full_name") == repo
            and bool(SHA.fullmatch(str(run.get("head_sha"))))
            and dt.timedelta(0) <= now - _moment(run.get("updated_at")) <= MAX_AGE)


def _same_tree(root: Path, run: dict[str, Any], candidate: str) -> bool:
    commit = run.get("head_commit") or {}
    return (commit.get("id") == run["head_sha"]
            and commit.get("tree_id") == _git(root, "rev-parse", candidate + "^{tree}").stdout.strip())


def _green_jobs(body: dict[str, Any], head: str) -> list[str]:
    """Specialist workflows whose every job succeeded, once the certificate did."""
    jobs = body.get("jobs") or []
    certificates = [job for job in jobs if job.get("name") == CERTIFY_JOB]
    if (body.get("total_count") != len(jobs) or len(certificates) != 1
            or certificates[0].get("conclusion") != "success"
            or certificates[0].get("head_sha") != head
            or not any(step.get("name") == TESTS_STEP and step.get("conclusion") == "success"
                       for step in certificates[0].get("steps") or [])):
        raise Refused("NO_GREEN_CERTIFICATE")
    outcomes: dict[str, set[str]] = {}
    contracts = {check: name for name, check in CONTRACTS.items()}
    for job in jobs:
        caller, called, name = str(job.get("name")).partition(" / ")
        caller = contracts.get(name, "") if caller == "contracts" else caller
        if called:
            outcomes.setdefault(caller.replace("_", "-"), set()).add(job.get("conclusion"))
    return sorted(name for name, seen in outcomes.items()
                  if seen == {"success"} and re.fullmatch(r"[a-z0-9-]+", name))


def _read_json(raw: bytes, digest: str, name: str) -> dict[str, Any]:
    if digest != "sha256:" + hashlib.sha256(raw).hexdigest():
        raise Refused("ARTIFACT_DIGEST_MISMATCH")
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        members = [item for item in archive.infolist()
                   if item.filename.split("/")[-1] == name and item.file_size <= MAX_BYTES]
        if len(members) != 1:
            raise Refused("ARTIFACT_CONTENT: " + name)
        payload = json.loads(archive.read(members[0]))
    if not isinstance(payload, dict):
        raise Refused("ARTIFACT_CONTENT: " + name)
    return payload


def _proven_modules(evidence: dict[str, Any], origin: dict[str, Any],
                    now: dt.datetime) -> dict[str, dict[str, Any]]:
    """Modules this run executed, and those it had itself validly reused."""
    if (evidence.get("kind") != "atlas_domain_tests_exact_sha"
            or evidence.get("candidate_sha") != origin["proven_sha"]
            or evidence.get("status") != "PASS_DOMAIN_TESTS_NOT_PHASE_CERTIFIED"
            or not isinstance(evidence.get("environment"), dict)):
        raise Refused("INVALID_EVIDENCE")
    modules = {name: row for name, row in (evidence.get("reused_modules") or {}).items()
               if dt.timedelta(0) <= now - _moment(row["proven_at"]) <= MAX_AGE}
    # A module with an unstable or skipped test did not pass entirely: never reuse it.
    unstable = {name.rsplit(".", 2)[0] for key in ("unstable_tests", "skipped_registry_tests")
                for name in evidence.get(key) or ()}
    modules |= dict.fromkeys(set(evidence["required_modules"]) - unstable, origin)
    if not all(MODULE.fullmatch(name) for name in modules):
        raise Refused("INVALID_EVIDENCE")
    return modules


def _changed_trust(root: Path, base: str, proven: str, candidate: str,
                   identical: bool) -> list[str]:
    spans = [base + "..." + candidate] + ([] if identical else [proven + ".." + candidate])
    return [path for span in spans for path in
            _git(root, "diff", "--name-only", span, "--", *TRUST_FILES).stdout.split()]


def find_proof(*, root: Path, repo: str, branch: str, base: str, candidate: str,
               fetch: Callable[[str], Any], download: Callable[[int], bytes],
               now: dt.datetime) -> dict[str, Any]:
    """The newest usable certificate of this PR, or the reason there is none."""
    report: dict[str, Any] = {
        "schema_version": 1, "kind": "atlas_previous_pr_proof", "status": "NONE",
        "reason": "NO_PREVIOUS_RUN", "candidate_sha": candidate, "proven_sha": None,
        "identical_tree": False, "run_id": None, "run_url": None, "environment": None,
        "modules": {}, "jobs": [], "ui_scenarios": [],
    }
    try:
        runs = fetch("actions/workflows/phase-certification.yml/runs?event=pull_request"
                     f"&status=success&branch={quote(branch, safe='')}&per_page=30")["workflow_runs"]
        for run in sorted(runs, key=lambda item: item["id"], reverse=True):
            if not _eligible(run, repo=repo, branch=branch, now=now):
                report["reason"] = "INELIGIBLE_RUN"
                continue
            proven = run["head_sha"]
            identical = _same_tree(root, run, candidate)
            if not identical and _git(root, "merge-base", "--is-ancestor", proven, candidate,
                                      check=False).returncode:
                report["reason"] = "NOT_AN_ANCESTOR"
                continue
            return {**report, **_authenticate(
                run, root=root, base=base, candidate=candidate, identical=identical,
                fetch=fetch, download=download, now=now)}
    except Refused as exc:
        report["reason"] = str(exc)
    except Exception as exc:  # Fail closed: an unexpected answer proves nothing.
        report["reason"] = f"{type(exc).__name__}: {exc}"[:300]
    return report


def _authenticate(run: dict[str, Any], *, root: Path, base: str, candidate: str,
                  identical: bool, fetch: Callable[[str], Any],
                  download: Callable[[int], bytes], now: dt.datetime) -> dict[str, Any]:
    proven, run_id = run["head_sha"], int(run["id"])
    jobs = _green_jobs(fetch(f"actions/runs/{run_id}/jobs?per_page=100"), proven)
    listed = fetch(f"actions/runs/{run_id}/artifacts?per_page=100")["artifacts"]

    def artifact(prefix: str, member: str) -> dict[str, Any]:
        name = f"{prefix}-{run_id}-{run['run_attempt']}"
        found = [row for row in listed if row["name"] == name and not row["expired"]
                 and row["size_in_bytes"] <= MAX_BYTES]
        if len(found) != 1:
            raise Refused("ARTIFACT_MISSING: " + name)
        return _read_json(download(int(found[0]["id"])), found[0]["digest"], member)

    evidence = artifact("phase-certification", "domain_test_evidence.json")
    plan = artifact("doctor-ci-plan", "plan.json")
    if plan.get("candidate_sha") != proven:
        raise Refused("INVALID_EVIDENCE")
    origin = {"proven_sha": proven, "run_id": run_id, "proven_at": run["updated_at"]}
    modules = _proven_modules(evidence, origin, now)
    # Last, so that the log of a PR changing them still shows a readable proof.
    if changed := _changed_trust(root, base, proven, candidate, identical):
        raise Refused(f"TRUST_SOURCE_CHANGED: {changed[0]} (run {run_id}, {len(modules)} modules)")
    return {
        "status": "FOUND", "reason": "GREEN_CERTIFICATE_OF_THIS_PR", "proven_sha": proven,
        "identical_tree": identical, "run_id": run_id, "run_url": run.get("html_url"),
        "environment": evidence["environment"], "modules": modules, "jobs": jobs,
        "ui_scenarios": list(plan["ui_plan"]["selected_scenarios"]),
    }


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Artifact storage is another host: it must never receive the GitHub token."""

    def redirect_request(self, *_args: Any, **_kwargs: Any) -> None:
        return None


class GitHub:
    def __init__(self, repo: str, token: str) -> None:
        self.url, self.token = f"https://api.github.com/repos/{repo}/", token

    def _open(self, path: str) -> bytes:
        request = urllib.request.Request(self.url + path, headers={
            "Accept": "application/vnd.github+json", "Authorization": "Bearer " + self.token,
            "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "Atlas-CI-PR-Proof"})
        try:
            with urllib.request.build_opener(_NoRedirect).open(request, timeout=20) as answer:
                return _bounded(answer)
        except urllib.error.HTTPError as exc:
            target = exc.headers.get("Location", "")
            if exc.code != 302 or not target.startswith("https://"):
                raise
        with urllib.request.urlopen(target, timeout=60) as answer:
            return _bounded(answer)

    def fetch(self, path: str) -> Any:
        return json.loads(self._open(path))

    def download(self, artifact: int) -> bytes:
        return self._open(f"actions/artifacts/{artifact}/zip")


def _bounded(answer: Any) -> bytes:
    raw = answer.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise Refused("OVERSIZED_ANSWER")
    return raw


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", required=True)
    parser.add_argument("--branch", required=True)
    parser.add_argument("--base-sha", required=True)
    parser.add_argument("--candidate-sha", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    api = GitHub(args.repo, os.environ.get("GITHUB_TOKEN", ""))
    proof = find_proof(root=Path.cwd(), repo=args.repo, branch=args.branch, base=args.base_sha,
                       candidate=args.candidate_sha, fetch=api.fetch, download=api.download,
                       now=dt.datetime.now(dt.UTC))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(proof, indent=2) + "\n", encoding="utf-8")
    print(f"Previous proof of this PR: {proof['status']} - {proof['reason']};",
          f"{len(proof['modules'])} modules, jobs {proof['jobs']}, {proof['run_url']}")
    return 0  # A missing proof is not a failure: everything simply runs.


if __name__ == "__main__":
    raise SystemExit(main())

"""What a new commit may take from the previous green certificate of its PR.

A module or job is reused only if it was green on an authenticated earlier
commit (``tools.ci_pr_proof``) and Doctor's impact engine proves that nothing
changed since can reach it, or the Git tree is identical. Any doubt runs it.
"""
from __future__ import annotations

import hashlib
import importlib.metadata
import json
import os
import platform
from collections.abc import Collection, Mapping
from pathlib import Path
from typing import Any

from .ci_test_selection import JOB_ENTRYPOINTS
from .impact_tests import NOT_REACHED


def load_proof(path: Path | None) -> dict[str, Any] | None:
    """The proof file, or nothing: an absent or unreadable one never blocks."""
    try:
        proof = json.loads(path.read_text(encoding="utf-8")) if path else None
    except (OSError, ValueError):
        return None
    return proof if isinstance(proof, dict) else None


def environment() -> dict[str, str]:
    """Identity of the machine a test result is valid for."""
    packages = sorted(f"{item.metadata['Name']}=={item.version}"
                      for item in importlib.metadata.distributions())
    return {
        "python": platform.python_version(), "platform": platform.platform(),
        "image": f"{os.environ.get('ImageOS', '')} {os.environ.get('ImageVersion', '')}".strip(),
        "packages": hashlib.sha256("\n".join(packages).encode()).hexdigest(),
    }


def _doubt(proof: Mapping[str, Any] | None, since: Mapping[str, Any] | None,
           candidate_sha: str) -> str:
    """Why nothing can be reused; empty when the verdicts are usable."""
    if not proof or proof.get("status") != "FOUND":
        return str((proof or {}).get("reason") or "NO_PROOF")
    if proof.get("candidate_sha") != candidate_sha:
        return "PROOF_FOR_ANOTHER_CANDIDATE"
    if proof.get("identical_tree") is True:
        return ""
    if not since:
        return "NO_ANALYSIS_SINCE_PROOF"
    if since.get("status") != "CONFIRMED":
        return "; ".join(map(str, since.get("reasons") or ())) or "UNCERTAIN_ANALYSIS"
    if (since.get("candidate_sha"), since.get("base_sha")) != (candidate_sha, proof["proven_sha"]):
        return "ANALYSIS_OF_ANOTHER_DIFF"
    return ""


def reusable_modules(proof: Mapping[str, Any] | None, *, wanted: Collection[str],
                     always: Collection[str], since: Mapping[str, Any] | None,
                     candidate_sha: str) -> dict[str, Any]:
    """Split of ``wanted``: proven modules not to run again, with their origin."""
    reason = _doubt(proof, since, candidate_sha)
    if not reason and proof and proof.get("environment") != environment():
        reason = "ANOTHER_ENVIRONMENT"
    if reason or not proof:
        return {"modules": {}, "proven_sha": None, "reason": reason}
    verdicts = {name: row["verdict"] for name, row in (since or {}).get("tests", {}).items()}
    kept = {
        name: proof["modules"][name] for name in sorted(set(wanted) - set(always))
        if name in proof["modules"]
        and (proof["identical_tree"] is True or verdicts.get(name) == NOT_REACHED)}
    return {"modules": kept, "proven_sha": proof["proven_sha"],
            "reason": "Green on the proven commit and unreached since"}


def reusable_jobs(proof: Mapping[str, Any] | None, *, since: Mapping[str, Any] | None,
                  scenarios: Collection[str], candidate_sha: str) -> frozenset[str]:
    """Specialist jobs green on the proven commit that nothing reached since."""
    if _doubt(proof, since, candidate_sha) or not proof:
        return frozenset()
    verdicts = (since or {}).get("entrypoints", {})
    changed = (since or {}).get("changed_paths", ())
    reusable = {
        job for job, paths in JOB_ENTRYPOINTS.items()
        if job in proof["jobs"] and f".github/workflows/{job}.yml" not in changed
        and (proof["identical_tree"] is True
             or all(verdicts.get(path) == NOT_REACHED for path in paths))}
    if not set(scenarios) <= set(proof["ui_scenarios"]):
        reusable.discard("doctor-ui")
    return frozenset(reusable)

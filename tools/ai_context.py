from __future__ import annotations

import argparse
from importlib import metadata
import json
import posixpath
import re
import subprocess
from statistics import median
from pathlib import Path
from typing import Iterable


ROOT = Path(__file__).resolve().parents[1]
INDEX_PATH = Path(".ai/context_index.json")
INDEX_EXCLUDED_TOP_LEVEL = frozenset({".ai"})
QUALITY_ROOT_FILES = frozenset(
    {
        ".gitattributes",
        ".gitignore",
        "AGENTS.md",
        "AI_CONTEXT.md",
        "AI_ENTRYPOINT.md",
        "docs/AI_AGENT_RULES.md",
        "docs/outils.md",
        "CLAUDE.md",
        ".cursor/rules/atlas-doctor.mdc",
        "DEVELOPMENT_GUARDRAILS.md",
        "GITHUB_PROTECTION.md",
        "PERFORMANCE_GUARDRAILS.md",
        "PHASE_CERTIFICATION.md",
        "ROAD_IA.md",
        "ZERO_TRUST_RULES.md",
        "requirements-pyside.txt",
    }
)
DOMAIN_TEST_MODULES: dict[str, tuple[str, ...]] = {
    "core": ("tests.test_character_identity_guardrails",),
    "data": ("tests.test_critical_json_schema",),
    "encyclopedia": (
        "tests.test_encyclopedia_on_demand_loading",
        "tests.test_encyclopedia_tab_demand_loading",
    ),
    "guide": (
        "tests.test_guide_ultime_manual_prerequisites",
        "tests.test_guide_ultime_final_coverage_catalog",
    ),
    "quality": (
        "tests.test_ai_context",
        "tests.test_repository_git_hooks",
        "tests.test_meta_integrity",
    ),
    "runtime": ("tests.test_startup_resource_contracts",),
    "ui": ("tests.test_performance_guardrails",),
}
DOMAIN_CANONICAL_PATHS: dict[str, tuple[str, ...]] = {
    "guide": (
        "data/routes/guide_ultime_manual/manifest_v1.json",
        "GUIDE_ULTIME_STATUS.md",
    ),
    "quality": (
        "ROAD_IA.md",
        "ZERO_TRUST_RULES.md",
        "PHASE_CERTIFICATION.md",
        "tests/critical_regression_inventory.json",
    ),
    "ui": (
        "app/ui/theme.py",
        "app/ui/components.py",
    ),
}


def _git(root: Path, *arguments: str, check: bool = True) -> str:
    completed = subprocess.run(
        ["git", *arguments],
        cwd=root,
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        check=False,
    )
    if check and completed.returncode != 0:
        raise RuntimeError(completed.stderr.strip() or f"git {' '.join(arguments)} failed")
    return completed.stdout.strip()


def committed_tree_sha(root: Path, ref: str = "HEAD") -> str:
    return _git(root, "rev-parse", f"{ref}^{{tree}}")


def _tree_entries(root: Path, tree_sha: str) -> dict[str, dict[str, str]]:
    entries: dict[str, dict[str, str]] = {}
    output = _git(root, "ls-tree", tree_sha)
    for line in output.splitlines():
        if not line.strip():
            continue
        metadata, path = line.split("\t", 1)
        mode, object_type, sha = metadata.split(" ", 2)
        if path in INDEX_EXCLUDED_TOP_LEVEL:
            continue
        entries[path] = {"mode": mode, "type": object_type, "sha": sha}
    return entries


def build_index(root: Path, tree_sha: str) -> dict[str, object]:
    return {
        "schema_version": 2,
        "source": "git-top-level-fingerprints",
        "excluded_top_level": sorted(INDEX_EXCLUDED_TOP_LEVEL),
        "entries": _tree_entries(root, tree_sha),
    }


def render_index(payload: dict[str, object]) -> str:
    return json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def sync_index(root: Path = ROOT) -> bool:
    """Drop a stored index: it is computed on demand, so it can never conflict.

    Works on an unmerged path too, which settles the last conflict of a branch
    that still carries the file.
    """
    root = root.resolve()
    path = INDEX_PATH.as_posix()
    stored = bool(_git(root, "ls-files", "--", path))
    if stored:
        _git(root, "rm", "-q", "-f", "--", path)
    return stored


def check_index(root: Path = ROOT, *, ref: str = "HEAD") -> bool:
    """True when ``ref`` does not store the generated index."""
    return not _git(root.resolve(), "ls-tree", "--name-only", ref, "--", INDEX_PATH.as_posix())


# Documentation budget (#671). One subject = one file, corrected in place. Plans,
# audits and reports live in issues. These limits only go down, never up.
DOCS_MAX_FILES = 93
DOCS_MAX_WORDS = 1500
DOCS_LONG_LEGACY = {
    "DOCTOR_ADAPTIVE_CERTIFICATION.md": 4350,
    "PHASE_CERTIFICATION.md": 4150,
    "docs/audits/tests/code-mort.md": 2500,
    "docs/audits/tests/mesure.md": 2050,
    "docs/audits/tests/registre.md": 2350,
    "docs/distribution/LAUNCHER_V2_IMPLEMENTATION.md": 2950,
    "docs/distribution/SETUP.md": 2650,
    "docs/guide_source_runtime_contract.md": 6350,
    "docs/guides/ATLAS_GUIDE_CONFORMITY.md": 8950,
    "docs/guides/GENERATEUR_PARCOURS_HORS_LIGNE.md": 8400,
    "docs/organizer/mirror-feasibility.md": 17550,
    "docs/performance/ci-impact-selection.md": 2400,
    "docs/performance/launcher-v2-startup-contract.md": 1900,
    "docs/plans/atlas-v4-02-ai-context.md": 2350,
    "docs/plans/guides-2026-10-24/04-entete-guide-succes-maquette.md": 1650,
    "docs/plans/guides-2026-10-24/05-navigation-ergonomie-colonne-droite.md": 1750,
    "docs/roadmap/ATLAS_IDEES_AMELIORATIONS_2026-10-28.md": 2050,
    "docs/roadmap/GITHUB_OPEN_SOURCE_INTEGRATION_2026-10-31.md": 4950,
}
DOCS_DATED_LEGACY = frozenset({
    "docs/plans/guides-2026-10-24/02-progression-valider-equipe.md",
    "docs/plans/guides-2026-10-24/03-preparation-besoins-quantites.md",
    "docs/plans/guides-2026-10-24/04-entete-guide-succes-maquette.md",
    "docs/plans/guides-2026-10-24/05-navigation-ergonomie-colonne-droite.md",
    "docs/plans/guides-2026-10-24/06-accueil-guides-bibliotheque.md",
    "docs/roadmap/ATLAS_IDEES_AMELIORATIONS_2026-10-28.md",
    "docs/roadmap/GITHUB_OPEN_SOURCE_INTEGRATION_2026-10-31.md",
})
_DOCS_DATE = re.compile(r"20\d{2}-?(?:0[1-9]|1[0-2])-?(?:0[1-9]|[12]\d|3[01])")
_DOCS_LINK = re.compile(r"\]\((?!https?:|mailto:|#)([^)#\s]+)")


def docs_problems(root: Path = ROOT) -> list[str]:
    """Documentation that piles up, grows too long, is dated or links to nothing."""
    tracked = [path for path in _git(root, "ls-files", "-z").split("\0") if path]
    known = set(tracked) | {parent.as_posix() for path in tracked for parent in Path(path).parents}
    docs = [path for path in tracked if path.endswith(".md")]
    problems = []
    if len(docs) > DOCS_MAX_FILES:
        problems.append(f"{len(docs)} .md files, limit {DOCS_MAX_FILES}: update an existing one")
    for path in docs:
        if _DOCS_DATE.search(path) and path not in DOCS_DATED_LEGACY:
            problems.append(f"{path}: dated document, use an issue")
        source = root / path  # Sparse CI checkouts omit some files: read them from Git.
        text = source.read_text(encoding="utf-8") if source.is_file() else _git(root, "show", f":{path}")
        words, limit = len(text.split()), DOCS_LONG_LEGACY.get(path, DOCS_MAX_WORDS)
        if words > limit:
            problems.append(f"{path}: {words} words, limit {limit}")
        for link in _DOCS_LINK.findall(text):
            target = posixpath.normpath(posixpath.join(posixpath.dirname(path), link))
            if target not in known:
                problems.append(f"{path}: broken link {link}")
    return problems


def normalize_path(path: str) -> str:
    normalized = path.strip().replace("\\", "/")
    while normalized.startswith("./"):
        normalized = normalized[2:]
    return normalized


def classify_path(path: str) -> str:
    normalized = normalize_path(path)
    lowered = normalized.casefold()
    name = Path(normalized).name.casefold()

    if normalized in QUALITY_ROOT_FILES or lowered.startswith(".ai/"):
        return "quality"
    if "guide" in lowered and (
        lowered.startswith("app/modules/encyclopedia/")
        or lowered.startswith("data/routes/")
        or lowered.startswith("tools/")
        or lowered.startswith("tests/")
    ):
        return "guide"
    if lowered.startswith("app/modules/encyclopedia/") or lowered.startswith("data/encyclopedia/"):
        return "encyclopedia"
    if lowered.startswith("app/core/") or lowered.startswith("app/services/"):
        return "core"
    if lowered.startswith("app/ui/") or lowered.startswith("app/pages/") or name == "main.py":
        return "ui"
    if lowered.startswith("app/") or lowered.startswith("local_dofus_data/"):
        return "runtime"
    if lowered.startswith("data/") or lowered.startswith("config/"):
        return "data"
    if lowered.startswith("tests/"):
        return "tests"
    if (
        lowered.startswith("tools/")
        or lowered.startswith("scripts/")
        or lowered.startswith(".github/")
        or lowered.startswith(".githooks/")
        or lowered.startswith(".agents/skills/")
        or lowered.startswith(".codex/")
    ):
        return "quality"
    return "repository"


def recommended_context(paths: Iterable[str]) -> list[str]:
    """Navigation inventory, not the mandatory reading queue; Doctor owns rule selection."""
    domains = {classify_path(path) for path in paths}
    documents = [
        "AGENTS.md", "AI_CONTEXT.md", "docs/AI_AGENT_RULES.md",
        "DEVELOPMENT_GUARDRAILS.md",
    ]
    if domains & {"ui", "runtime", "encyclopedia", "guide"}:
        documents.append("PERFORMANCE_GUARDRAILS.md")
    if "guide" in domains:
        documents.append("GUIDE_ULTIME_STATUS.md")
    if domains & {"quality", "tests"}:
        documents.append("ROAD_IA.md")
        documents.append("ZERO_TRUST_RULES.md")
    if domains & {"quality", "tests", "guide"}:
        documents.append("PHASE_CERTIFICATION.md")
    return list(dict.fromkeys(documents))


def _test_module_path(module: str) -> Path:
    return Path(*module.split(".")).with_suffix(".py")


def recommended_tests(root: Path, paths: Iterable[str]) -> list[str]:
    normalized_paths = [normalize_path(path) for path in paths]
    modules: list[str] = []

    for path in normalized_paths:
        path_obj = Path(path)
        if path.startswith("tests/") and path_obj.suffix.casefold() == ".py" and path_obj.name.startswith("test_"):
            modules.append(".".join(path_obj.with_suffix("").parts))
            continue
        if path_obj.suffix.casefold() == ".py":
            exact = Path("tests") / f"test_{path_obj.stem}.py"
            if (root / exact).is_file():
                modules.append(".".join(exact.with_suffix("").parts))

    # Scope-to-test ownership: Doctor's existing targeted unittest runner
    # must reach the OSS adapter tests when those modules change. Do not add
    # another test executor or run a full suite for a small router edit.
    if any(path in {
            "app/distribution/disk_space.py",
            "app/distribution/install_location.py",
        } for path in normalized_paths):
        # The launcher owner can exercise the existing stdlib and optional
        # generative property tests; this never invokes Qt or an installer.
        try:
            metadata.version("hypothesis")
        except metadata.PackageNotFoundError:
            pass
        else:
            modules.append("tests.test_doctor_oss_hypothesis")
    if any(path == "tools/atlas_doctor_lib/oss_router.py"
           for path in normalized_paths):
        modules.extend(("tests.test_doctor_oss_routing",
                        "tests.test_doctor_oss_live",
                        "tests.test_doctor_auto_oss"))
        # Run real generative route checks only in an environment where the
        # optional dev dependency is installed; absent is not a hidden PASS.
        try:
            metadata.version("hypothesis")
        except metadata.PackageNotFoundError:
            pass
        else:
            modules.append("tests.test_doctor_oss_hypothesis")
    if any(path == "tools/atlas_doctor_lib/oss_intelligence.py"
           for path in normalized_paths):
        modules.extend(("tests.test_doctor_oss_intelligence",
                        "tests.test_doctor_auto_oss"))
    if any(path == "tools/atlas_doctor.py" for path in normalized_paths):
        modules.append("tests.test_doctor_auto_oss")
    domains = {classify_path(path) for path in normalized_paths}
    for domain in sorted(domains):
        modules.extend(DOMAIN_TEST_MODULES.get(domain, ()))

    existing = [module for module in modules if (root / _test_module_path(module)).is_file()]
    return list(dict.fromkeys(existing))


def recommended_canonical_paths(root: Path, paths: Iterable[str]) -> list[str]:
    paths = list(paths)
    candidates: list[str] = []
    fallback_paths = paths
    if paths:
        from tools import agent

        if (root / agent.CONTEXT_MAP).is_file():
            impact = agent.impact_payload(root, paths)
            candidates = [path for path in impact["canonical_entries"] if (root / path).exists()]
            if candidates:
                fallback_paths = [*impact["unowned_paths"], *impact["ambiguous_paths"]]
    for domain in sorted({classify_path(path) for path in fallback_paths}):
        candidates.extend(DOMAIN_CANONICAL_PATHS.get(domain, ()))
    return list(dict.fromkeys(path for path in candidates if (root / path).exists()))


def _changed_paths(root: Path) -> list[str]:
    paths: set[str] = set()
    for arguments in (
        ("diff", "--name-only"),
        ("diff", "--cached", "--name-only"),
        ("ls-files", "--others", "--exclude-standard"),
    ):
        output = _git(root, *arguments)
        paths.update(line for line in output.splitlines() if line.strip())
    return sorted(paths)


def _committed_changed_paths(root: Path, base_sha: str, head_sha: str) -> list[str]:
    output = _git(root, "diff", "--name-only", f"{base_sha}...{head_sha}")
    return [line for line in output.splitlines() if line.strip()]


def drift_report(root: Path, paths: Iterable[str] | None = None) -> dict[str, object]:
    return startup_context(root, head="HEAD", paths=paths)


def handoff_payload(
    root: Path,
    *,
    base_ref: str,
    objective: str = "",
    verified: Iterable[str] = (),
    tests_run: Iterable[str] = (),
    blockers: Iterable[str] = (),
    next_action: str = "",
) -> dict[str, object]:
    head_sha = _git(root, "rev-parse", "HEAD")
    base_sha = _git(root, "rev-parse", "--verify", "--end-of-options", f"{base_ref}^{{commit}}")
    changed_files = _committed_changed_paths(root, base_sha, head_sha)
    working_tree = _git(root, "status", "--short").splitlines()
    # Keep committed provenance separate; local changes only guide the next checks.
    test_paths = list(dict.fromkeys([*changed_files, *(_changed_paths(root) if working_tree else [])]))
    return {
        "branch": _git(root, "branch", "--show-current"),
        "sha": head_sha,
        "base_ref": base_ref,
        "base_sha": base_sha,
        "objective": objective.strip(),
        "changed_files": changed_files,
        "working_tree": working_tree,
        "context_index_current": check_index(root, ref=head_sha),
        "verified": [item for item in verified if item.strip()],
        "tests_run": [item for item in tests_run if item.strip()],
        "blockers": [item for item in blockers if item.strip()],
        "next_action": next_action.strip(),
        "suggested_tests": recommended_tests(root, test_paths),
    }


def compare_handoff(current: dict[str, object], previous: object) -> dict[str, object]:
    """Compare Git context, without importing evidence from a previous handoff."""
    reasons = []
    if not isinstance(previous, dict):
        reasons.append("PREVIOUS_CONTEXT_UNAVAILABLE")
    else:
        for field in ("branch", "sha", "base_sha", "objective", "changed_files"):
            if field not in previous or previous[field] != current[field]:
                reasons.append(f"CHANGED_OR_UNKNOWN:{field}")
        if previous.get("working_tree") != [] or current["working_tree"] != []:
            reasons.append("CLEAN_WORKTREE_REQUIRED")
        if previous.get("context_index_current") is not True or current["context_index_current"] is not True:
            reasons.append("CURRENT_INDEX_REQUIRED")
    return {
        "status": "REPLAN_REQUIRED" if reasons else "SAME_CLEAN_GIT_CONTEXT",
        "reasons": reasons,
        "previous_evidence_reused": False,
    }


def render_handoff(payload: dict[str, object]) -> str:
    lines = [
        "# Dofus Atlas — Agent Handoff",
        "",
        f"- Branch: `{payload['branch']}`",
        f"- SHA: `{payload['sha']}`",
        f"- Base: `{payload['base_ref']}` (`{payload.get('base_sha', 'unavailable')}`)",
        f"- Objective: {payload['objective'] or 'not specified'}",
        "",
        "## Changed files",
    ]
    changed_files = payload["changed_files"]
    if changed_files:
        lines.extend(f"- `{path}`" for path in changed_files)
    else:
        lines.append("- none")

    lines.extend(["", "## Verified"])
    verified = payload["verified"]
    lines.extend(f"- {item}" for item in verified) if verified else lines.append("- none recorded")

    lines.extend(["", "## Tests run"])
    tests_run = payload["tests_run"]
    lines.extend(f"- `{item}`" for item in tests_run) if tests_run else lines.append("- none recorded")

    lines.extend(["", "## Blockers"])
    blockers = payload["blockers"]
    lines.extend(f"- {item}" for item in blockers) if blockers else lines.append("- none")

    lines.extend(["", "## Next action", payload["next_action"] or "Not specified."])

    working_tree = payload["working_tree"]
    if working_tree:
        lines.extend(["", "## Working tree", *[f"- `{line}`" for line in working_tree]])

    suggested_tests = payload["suggested_tests"]
    if suggested_tests:
        lines.extend(["", "## Suggested targeted tests", *[f"- `{item}`" for item in suggested_tests]])
    if comparison := payload.get("comparison"):
        lines.extend(["", f"- Previous Git context: `{comparison['status']}`"])
        lines.extend(f"  - `{reason}`" for reason in comparison["reasons"])

    return "\n".join(lines) + "\n"


def startup_context(root: Path, *, head: str, paths: Iterable[str] | None = None) -> dict[str, object]:
    """Context owner's lightweight preflight; Doctor owns navigation/tests."""
    inspected = _changed_paths(root) if paths is None else list(paths)
    current = check_index(root, ref=head)
    unknown = sorted({path for path in inspected if classify_path(path) == "repository"})
    return {"index_current": current, "unclassified_changes": unknown,
            "status": "BLOCKED" if not current else "WARN" if unknown else "PASS"}


def _status_payload(root: Path) -> dict[str, object]:
    paths = _changed_paths(root)
    domains: dict[str, list[str]] = {}
    for path in paths:
        domains.setdefault(classify_path(path), []).append(path)
    context = drift_report(root, paths)
    return {
        "branch": _git(root, "branch", "--show-current"),
        "head": _git(root, "rev-parse", "HEAD"),
        "remote": _git(root, "remote", "get-url", "origin", check=False),
        "changed_paths": paths,
        "domains": domains,
        "recommended_context": recommended_context(paths),
        "reading_authority": "Doctor rule_receipt; this list is navigation only",
        "recommended_tests": recommended_tests(root, paths),
        "canonical_anchors": recommended_canonical_paths(root, paths),
        "drift": context,
        "committed_index_current": context["index_current"],
    }


def _print_status(payload: dict[str, object]) -> None:
    print(f"branch: {payload['branch']}")
    print(f"head: {payload['head']}")
    if payload.get("remote"):
        print(f"remote: {payload['remote']}")
    print(f"context index: {'COMPUTED' if payload['committed_index_current'] else 'STORED (run: python -m tools.ai_context sync)'}")
    changed_paths = payload["changed_paths"]
    if not changed_paths:
        print("working tree: no tracked/untracked content changes")
    else:
        print("changed domains:")
        for domain, domain_paths in payload["domains"].items():
            print(f"  {domain}: {len(domain_paths)}")
            for path in domain_paths[:8]:
                print(f"    - {path}")
            if len(domain_paths) > 8:
                print(f"    - ... +{len(domain_paths) - 8}")
    print("Navigation only (use Doctor rule_receipt for required reading):")
    for document in payload["recommended_context"]:
        print(f"  - {document}")
    if payload["canonical_anchors"]:
        print("canonical anchors:")
        for path in payload["canonical_anchors"]:
            print(f"  - {path}")
    if payload["recommended_tests"]:
        print("targeted tests:")
        for module in payload["recommended_tests"]:
            print(f"  - {module}")
    drift = payload["drift"]
    if drift["unclassified_changes"]:
        print("architecture/context drift warnings:")
        for path in drift["unclassified_changes"]:
            print(f"  - no context route: {path}")


READING_KINDS = frozenset({"bootstrap", "user", "document", "tool_call", "tool_result", "assistant"})


def measure_reading_trace(trace: object) -> dict[str, object]:
    """Count captured session payloads, including repetitions, before the first patch.

    This is an observation aid, not proof of hidden provider context or an
    authorization to edit. Never copy payload text into the summary.
    """
    if not isinstance(trace, dict) or trace.get("schema_version") != 1:
        raise ValueError("Reading trace schema_version 1 required")
    sha = trace.get("candidate_sha")
    if (not isinstance(sha, str) or len(sha) != 40
            or any(c not in "0123456789abcdef" for c in sha)):
        raise ValueError("Exact candidate SHA required")
    for field in ("scenario", "variant", "environment"):
        value = trace.get(field)
        if not isinstance(value, str) or not value.strip() or len(value) > 160:
            raise ValueError(f"Missing or invalid {field}")
    events = trace.get("events")
    if not isinstance(events, list) or not events:
        raise ValueError("Ordered captured events required")
    totals = {kind: {"count": 0, "characters": 0, "utf8_bytes": 0}
              for kind in sorted(READING_KINDS)}
    previous_ms = -1
    first_patch_ms = None
    for event in events:
        if not isinstance(event, dict):
            raise ValueError("Invalid trace event")
        at = event.get("elapsed_ms")
        if type(at) is not int or at < 0 or at < previous_ms:
            raise ValueError("Trace elapsed_ms must be nonnegative and monotonic")
        previous_ms = at
        kind = event.get("kind")
        if kind == "first_patch":
            first_patch_ms = at
            break
        if not isinstance(kind, str) or kind not in READING_KINDS:
            raise ValueError("Unknown trace event kind")
        text = event.get("text")
        if not isinstance(text, str):
            raise ValueError("Exact observed payload text required")
        row = totals[kind]
        row["count"] += 1
        row["characters"] += len(text)
        row["utf8_bytes"] += len(text.encode("utf-8"))
    bootstrap = totals["bootstrap"]["characters"]
    observed = sum(row["count"] for row in totals.values())
    if not observed:
        raise ValueError("No payload observed before patch")
    return {
        "schema_version": 1,
        "candidate_sha": sha,
        "scenario": trace["scenario"],
        "variant": trace["variant"],
        "environment": trace["environment"],
        "status": "OBSERVED_TO_FIRST_PATCH" if first_patch_ms is not None else "PARTIAL_NO_PATCH",
        "first_patch_elapsed_ms": first_patch_ms,
        "payloads": observed,
        "characters": sum(row["characters"] for row in totals.values()),
        "utf8_bytes": sum(row["utf8_bytes"] for row in totals.values()),
        "tool_calls": totals["tool_call"]["count"],
        "by_kind": totals,
        "bootstrap_budget": {"target_characters": 3000, "alert_characters": 5000,
                             "observed_characters": bootstrap,
                             "observed": bool(totals["bootstrap"]["count"]),
                             "alert": bootstrap > 5000 if totals["bootstrap"]["count"] else None},
        "provider_tokens": "NOT_MEASURED",
        "coverage": "OBSERVED_PAYLOADS_ONLY",
        "limits": "Repeated payloads counted separately. Hidden injection, provider envelopes and unrecorded reads are not measured; no claim of rule application or certification.",
    }


def compare_reading_traces(traces: Iterable[object]) -> dict[str, object]:
    """Describe matched, explicitly captured A/B repetitions; no qualification."""
    groups = {}
    seen = set()
    for trace in traces:
        row = measure_reading_trace(trace)
        capture_id = trace.get("capture_id")
        task_key = trace.get("task_key")
        if (not isinstance(capture_id, str) or not capture_id.strip() or len(capture_id) > 160
                or not isinstance(task_key, str) or not task_key.strip() or len(task_key) > 160
                or capture_id in seen or row["variant"] not in {"A", "B"}):
            raise ValueError("Distinct capture_id, matched task_key and A/B variant required")
        seen.add(capture_id)
        key = (row["scenario"], row["environment"], task_key)
        groups.setdefault(key, {"A": [], "B": []})[row["variant"]].append(row)
    if not groups:
        raise ValueError("At least one trace required")
    fields = ("characters", "utf8_bytes", "tool_calls", "first_patch_elapsed_ms")

    def summarize(rows):
        shas = {row["candidate_sha"] for row in rows}
        if len(shas) > 1:
            raise ValueError("One exact candidate SHA per variant required")
        complete = [row for row in rows if row["status"] == "OBSERVED_TO_FIRST_PATCH"]
        metrics = {}
        for field in fields:
            values = [row[field] for row in complete]
            if values:
                metrics[field] = {"median": median(values), "min": min(values), "max": max(values)}
        return {"candidate_sha": next(iter(shas), None), "samples": len(rows),
                "complete_samples": len(complete), "partial_samples": len(rows) - len(complete),
                "metrics": metrics,
                "observations": [{key: row[key] for key in ("status", *fields, "bootstrap_budget")}
                                 for row in rows]}

    comparisons = []
    for (scenario, environment, task_key), variants in sorted(groups.items()):
        a, b = summarize(variants["A"]), summarize(variants["B"])
        matched = bool(a["candidate_sha"] and b["candidate_sha"]
                       and a["candidate_sha"] != b["candidate_sha"])
        enough = matched and all(v["complete_samples"] >= 3 and not v["partial_samples"]
                                 for v in (a, b))
        differences = {}
        if enough:
            for field in fields:
                baseline = a["metrics"][field]["median"]
                candidate = b["metrics"][field]["median"]
                differences[field] = {"absolute": candidate - baseline,
                                      "percent": round((candidate - baseline) * 100 / baseline, 2)
                                      if baseline else None}
        comparisons.append({"scenario": scenario, "environment": environment, "task_key": task_key,
                            "status": "DESCRIPTIVE_COMPARISON" if enough else (
                                "INSUFFICIENT_COMPLETE_SAMPLES" if matched else "UNMATCHED_VARIANTS"),
                            "A": a, "B": b, "median_difference_B_minus_A": differences})
    return {"schema_version": 1, "comparisons": comparisons,
            "provider_tokens": "NOT_MEASURED", "coverage": "OBSERVED_PAYLOADS_ONLY",
            "qualification": "NOT_VERIFIED",
            "limits": ("Capture IDs and task keys are declarations, not proof of independence, "
                       "coverage, equivalent task quality or first-patch validity. "
                       "Three complete repetitions permit descriptive medians/ranges only.")}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Compact live context router for Dofus Atlas agents.")
    subparsers = parser.add_subparsers(dest="command")

    status_parser = subparsers.add_parser("status", help="Show live repository context for an agent.")
    status_parser.add_argument("--json", action="store_true")

    route_parser = subparsers.add_parser("route", help="Route one or more paths to useful context and tests.")
    route_parser.add_argument("paths", nargs="+")
    route_parser.add_argument("--json", action="store_true")

    sync_parser = subparsers.add_parser("sync", help="Stop tracking a stored context index, even mid-merge.")
    sync_parser.add_argument("--stage", action="store_true", help="Accepted for compatibility; removal is always staged.")

    index_parser = subparsers.add_parser("index", help="Print the context index computed from a ref.")
    index_parser.add_argument("--ref", default="HEAD")

    check_parser = subparsers.add_parser("check", help="Fail if a ref stores the generated context index.")
    check_parser.add_argument("--ref", default="HEAD")

    drift_parser = subparsers.add_parser("drift", help="Report unclassified changes and stale context metadata.")
    drift_parser.add_argument("paths", nargs="*")
    drift_parser.add_argument("--json", action="store_true")

    handoff_parser = subparsers.add_parser("handoff", help="Render a compact agent-to-agent work handoff.")
    handoff_parser.add_argument("--base-ref", default="HEAD^")
    handoff_parser.add_argument("--objective", default="")
    handoff_parser.add_argument("--verified", action="append", default=[])
    handoff_parser.add_argument("--test", dest="tests_run", action="append", default=[])
    handoff_parser.add_argument("--blocker", action="append", default=[])
    handoff_parser.add_argument("--next", dest="next_action", default="")
    handoff_parser.add_argument("--against", type=Path, help="Compare Git context with a saved JSON handoff.")
    handoff_parser.add_argument("--json", action="store_true")

    reading_parser = subparsers.add_parser("reading-budget", help="Measure observed payloads before the first patch; local trace only.")
    reading_parser.add_argument("--trace", type=Path, required=True, action="append",
                                help="Repeat for matched A/B traces (capture_id and task_key required).")

    args = parser.parse_args(argv)
    root = ROOT.resolve()
    command = args.command or "status"

    if command == "status":
        payload = _status_payload(root)
        if getattr(args, "json", False):
            print(json.dumps(payload, indent=2, ensure_ascii=False))
        else:
            _print_status(payload)
        return 0

    if command == "route":
        payload = {
            "domains": {path: classify_path(path) for path in args.paths},
            "recommended_context": recommended_context(args.paths),
            "reading_authority": "Doctor rule_receipt; this list is navigation only",
            "canonical_anchors": recommended_canonical_paths(root, args.paths),
            "recommended_tests": recommended_tests(root, args.paths),
        }
        if args.json:
            print(json.dumps(payload, indent=2, ensure_ascii=False))
        else:
            for path, domain in payload["domains"].items():
                print(f"{domain}: {path}")
            print("Navigation only (use Doctor rule_receipt for required reading):")
            for document in payload["recommended_context"]:
                print(f"  - {document}")
            if payload["canonical_anchors"]:
                print("canonical anchors:")
                for path in payload["canonical_anchors"]:
                    print(f"  - {path}")
            if payload["recommended_tests"]:
                print("targeted tests:")
                for module in payload["recommended_tests"]:
                    print(f"  - {module}")
        return 0

    if command == "sync":
        print("Stored AI context index removed" if sync_index(root) else "AI context index is computed; nothing to do")
        return 0

    if command == "index":
        print(render_index(build_index(root, committed_tree_sha(root, args.ref))), end="")
        return 0

    if command == "check":
        ok = check_index(root, ref=args.ref)
        print("AI context index: PASS" if ok else "AI context index: STORED (run: python -m tools.ai_context sync)")
        problems = docs_problems(root)
        for problem in problems:
            print(f"documentation: {problem}")
        print("Documentation budget: " + ("FAIL" if problems else "PASS"))
        return 0 if ok and not problems else 1

    if command == "drift":
        payload = drift_report(root, args.paths or None)
        if args.json:
            print(json.dumps(payload, indent=2, ensure_ascii=False))
        else:
            print(f"AI context drift: {payload['status']}")
            print(f"context index: {'COMPUTED' if payload['index_current'] else 'STORED (run: python -m tools.ai_context sync)'}")
            for path in payload["unclassified_changes"]:
                print(f"warning: no context route: {path}")
        return 1 if payload["status"] == "BLOCKED" else 0

    if command == "reading-budget":
        try:
            traces = [json.loads(path.read_text(encoding="utf-8-sig")) for path in args.trace]
            report = measure_reading_trace(traces[0]) if len(traces) == 1 else compare_reading_traces(traces)
        except (OSError, ValueError, UnicodeError):
            parser.error("Invalid or unavailable reading trace; no measurement produced")
        print(json.dumps(report, indent=2, ensure_ascii=False))
        return 0

    if command == "handoff":
        payload = handoff_payload(
            root,
            base_ref=args.base_ref,
            objective=args.objective,
            verified=args.verified,
            tests_run=args.tests_run,
            blockers=args.blocker,
            next_action=args.next_action,
        )
        if args.against:
            try:
                previous = json.loads(args.against.read_text(encoding="utf-8-sig"))
            except (OSError, UnicodeError, json.JSONDecodeError):
                previous = None
            payload["comparison"] = compare_handoff(payload, previous)
        if args.json:
            print(json.dumps(payload, indent=2, ensure_ascii=False))
        else:
            print(render_handoff(payload), end="")
        return int(payload.get("comparison", {}).get("status") == "REPLAN_REQUIRED")

    parser.error(f"unsupported command: {command}")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())

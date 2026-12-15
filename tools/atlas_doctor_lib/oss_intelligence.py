from __future__ import annotations

"""Select relevant OSS candidates from the canonical study, without a second registry.

Planning is advisory. Only the existing Doctor owner may execute explicitly
approved and opted-in diagnostic adapters; a candidate is never certified merely
because it was selected, detected or named in the study.
"""

from pathlib import Path
from typing import Any, Iterable

from tools.ai_context import classify_path

# Selection *policy*, not an inventory. Candidate names, study decisions and
# descriptions remain exclusively in the ATOSS study consumed by oss_router.
_SCOPES: dict[str, tuple[str, ...]] = {
    "python": ("ATOSS-20", "ATOSS-18", "ATOSS-19"),
    "workflow": ("ATOSS-21", "ATOSS-22"),
    "qt": ("ATOSS-01", "ATOSS-02"),
    "guide": ("ATOSS-02", "ATOSS-15"),
    "launcher": ("ATOSS-03", "ATOSS-02", "ATOSS-14", "AT-SUP-02", "AT-SUP-03"),
    "json": ("ATOSS-11", "ATOSS-12", "ATOSS-13", "ATOSS-14", "AT-SUP-01", "AT-SUP-05"),
    "perf": ("ATOSS-06", "ATOSS-10", "ATOSS-07", "ATOSS-08", "ATOSS-09", "ATOSS-04", "ATOSS-25"),
    "assets": ("ATOSS-16", "ATOSS-17"),
    "dependencies": ("ATOSS-23", "AT-SUP-04"),
    "test_tools": ("ATOSS-05", "ATOSS-02", "ATOSS-01"),
    "agent_eval": ("ATOSS-24",),
}
# Dedicated adapters, never expanded automatically to other discovered tools.
_EXECUTABLE = frozenset({"ATOSS-20", "ATOSS-21"})
_EXISTING = frozenset({"ATOSS-06", "ATOSS-10"})
_REJECTED = frozenset({"ATOSS-28", "ATOSS-29"})
_EXTERNAL_OWNER = frozenset({"ATOSS-26", "ATOSS-27"})
# Lower value is preferred. Not a certificate or license assessment.
_PRIORITY = {
    "ATOSS-20": 0, "ATOSS-21": 0,
    "ATOSS-01": 1, "ATOSS-02": 1, "ATOSS-03": 1,
    "ATOSS-06": 1, "ATOSS-10": 1, "ATOSS-11": 1,
    "ATOSS-15": 2, "ATOSS-16": 2,
}
# Exact developer-only opt-in entry points that already exist in this PR.
# These are callable trials, NEVER automatic execution or evidence of adoption.
# This table routes policy; the ATOSS study remains the candidate inventory.
_OPTIONAL_TRIAL_ROUTES = {
    "ATOSS-02": "tools.ai_context.recommended_tests (Hypothesis installed; scoped tests only)",
    # Select the isolated parser/RSS trial for performance decisions. The
    # original warm-only --compare-parsers stays available as a manual probe.
    "ATOSS-11": "tools.atlas_json_benchmark --compare-process",
    "ATOSS-12": "tools.atlas_json_benchmark --compare-process",
    "ATOSS-13": "tools.atlas_json_benchmark --compare-streaming",
    "ATOSS-14": "tools.atlas_json_benchmark --compare-compression",
    "ATOSS-16": "tools.atlas_doctor oss --asset-trial (manual-only ImageHash)",
    "ATOSS-17": "tools.atlas_doctor oss --font-trial (manual-only fontTools)",
}

# Only lookup aliases for read-only local package metadata (never imports or installs).
# Candidate names, IDs and acceptance decisions still come from the study.
_DISTRIBUTIONS = {
    "ATOSS-01": "pytest-qt", "ATOSS-02": "hypothesis",
    "ATOSS-03": "pywinauto", "ATOSS-04": "pytest-benchmark",
    "ATOSS-05": "pytest-xdist", "ATOSS-06": "py-spy",
    "ATOSS-07": "viztracer", "ATOSS-08": "scalene",
    "ATOSS-09": "pyinstrument", "ATOSS-10": "psutil",
    "ATOSS-11": "msgspec", "ATOSS-12": "orjson",
    "ATOSS-13": "ijson", "ATOSS-14": "zstandard",
    "ATOSS-15": "rapidfuzz", "ATOSS-16": "ImageHash",
    "ATOSS-17": "fonttools", "ATOSS-19": "semgrep",
    "ATOSS-20": "ruff", "ATOSS-21": "zizmor",
    "ATOSS-25": "opentelemetry-api",
    "AT-SUP-01": "jsonschema", "AT-SUP-02": "pyinstaller",
    "AT-SUP-04": "pip-audit", "AT-SUP-05": "pydantic",
}
# Executable aliases are only probed on PATH. Neither provenance nor CLI
# compatibility is implied by a positive result.
_BINARIES = {
    "ATOSS-18": "ast-grep",
    "ATOSS-22": "gitleaks",
    "ATOSS-23": "osv-scanner",
}
_MAX_RECOMMENDATIONS = 8


def classify_scope(paths: Iterable[str]) -> list[str]:
    """Compose canonical AI context ownership with precise specialist hints."""
    scopes: set[str] = set()
    for path in paths:
        lowered = path.casefold()
        domain = classify_path(path)
        if lowered.endswith((".py", ".pyi")):
            scopes.add("python")
        if lowered.startswith("tests/") and lowered.endswith(".py"):
            scopes.add("test_tools")
        if any(token in lowered for token in ("local_ai", "agent_task", "agent_protocol")):
            scopes.add("agent_eval")
        if lowered.startswith(".github/workflows/") and lowered.endswith((".yaml", ".yml")):
            scopes.add("workflow")
        if domain in {"ui"} or any(token in lowered for token in (
                "qt_", "qt/", "widget", "unity_skin", "theme.py")):
            scopes.add("qt")
        if domain == "guide" or any(token in lowered for token in (
                "ganymede", "guide_ultime", "quest_source", "progression", "achievement")):
            scopes.add("guide")
        if any(token in lowered for token in (
                "distribution/", "launcher", "install", "updater", "release_client")):
            scopes.add("launcher")
        if lowered.endswith(".json") or any(token in lowered for token in (
                "json_", "json/", "quest_source_index", "/providers/")):
            scopes.add("json")
        if any(token in lowered for token in (
                "benchmark", "performance", "ram_", "perf_lab", "phase8", "cost_attribution")):
            scopes.add("perf")
        if lowered.endswith((".png", ".jpg", ".jpeg", ".webp", ".ttf", ".otf")):
            scopes.add("assets")
        if lowered in {"requirements-pyside.txt", "pyproject.toml"} or any(
                token in lowered for token in ("requirements-", "dependency_lock")):
            scopes.add("dependencies")
    return sorted(scopes)


def intelligent_plan(paths: Iterable[str], inventory: dict[str, Any],
                     *, limit: int = _MAX_RECOMMENDATIONS) -> dict[str, Any]:
    """Bounded, reproducible explanation of why a specialist was selected."""
    if not 1 <= limit <= _MAX_RECOMMENDATIONS:
        raise ValueError("recommendation limit must be 1..8")
    scopes = classify_scope(paths)
    priority: dict[str, int] = {}
    reasons: dict[str, list[str]] = {}
    for scope in scopes:
        for position, candidate_id in enumerate(_SCOPES[scope]):
            priority[candidate_id] = min(priority.get(candidate_id, 999),
                                         _PRIORITY.get(candidate_id, 10) + position)
            reasons.setdefault(candidate_id, []).append(scope)

    source = [*inventory.get("candidates", []), *inventory.get("supplemental", [])]
    source_map = {row["id"]: row for row in source if isinstance(row, dict)
                  and isinstance(row.get("id"), str)}
    rows: list[dict[str, Any]] = []
    for cid in sorted(priority, key=lambda c: (priority[c], c)):
        found = source_map.get(cid)
        if not found:
            continue
        state = ("REJECTED" if cid in _REJECTED
                 else "EXTERNAL_OWNER" if cid in _EXTERNAL_OWNER
                 else "REUSE_EXISTING" if cid in _EXISTING
                 else "OPT_IN_APPROVED_ADAPTER" if cid in _EXECUTABLE
                 else "OPT_IN_TRIAL_AVAILABLE" if cid in _OPTIONAL_TRIAL_ROUTES
                 else "EVALUATION_REQUIRED")
        if "REJECT" in found.get("study_decision", ""):
            state = "REJECTED"
        if found.get("final_decision") == "REJECTED":
            state = "REJECTED"
        elif found.get("final_decision") == "HOLDING_ONLY":
            state = "EXTERNAL_OWNER"
        rows.append({
            "id": cid, "name": found.get("name"), "decision": state,
            "final_policy_decision": found.get("final_decision"),
            "reason_scopes": sorted(reasons[cid]),
            "priority": priority[cid],
            "tool_executed": False,
            "licensed_for_automation": False,
            "local_distribution": _DISTRIBUTIONS.get(cid),
            "local_binary": _BINARIES.get(cid),
            "opt_in_trial_route": _OPTIONAL_TRIAL_ROUTES.get(cid),
            "trial_executed": False,
            "adoption_qualified": False,
        })
    # Never truncate executable recommendations behind multiple optional
    # alternatives; the full inventory remains accessible separately.
    included = rows[:limit]
    omitted = len(rows) - len(included)
    native_routes = []
    if "workflow" in scopes:
        native_routes.append("tools.atlas_doctor ci (canonical CI plan)")
    if "qt" in scopes:
        native_routes.append("tools.atlas_doctor ui (existing Qt scenarios)")
    if "guide" in scopes:
        # Guide development must never silently dispatch certification.
        native_routes.append("tools.atlas_doctor agent check (Guide scoped owner)")
        native_routes.append("tools.atlas_doctor graph (Guide dependency impact)")
    if "perf" in scopes:
        native_routes.append("tools.atlas_doctor perf (single Perf Lab)")
    if "json" in scopes:
        native_routes.append("tools.atlas_json_inventory (existing JSON owner)")
        native_routes.append("tools.atlas_json_benchmark (explicit parser/stream/compression trials)")
    if "launcher" in scopes:
        native_routes.append("tools.atlas_doctor agent check (Launcher scoped owner)")
    if "test_tools" in scopes:
        native_routes.append("tools.ai_context recommended_tests (existing unittest owner)")
    if "assets" in scopes:
        native_routes.append("tools.atlas_doctor file-audit (asset review, no deletion)")
        native_routes.append("tools.atlas_doctor oss --asset-trial (explicit ImageHash comparison, no deletion)")
        native_routes.append("tools.atlas_doctor oss --font-trial (explicit fontTools metadata, no font mutation)")
    if "dependencies" in scopes:
        native_routes.append("tools.tool_catalog (local package metadata only)")
    if "python" in scopes:
        native_routes.append("tools.atlas_doctor agent check (existing targeted tests)")
    complete_inventory = {
        "canonical_count": inventory.get("count", 0),
        "supplemental_count": inventory.get("supplemental_count", 0),
        "candidate_total": len(source),
        "recommended_total": len(rows),
        "evaluated_not_executed": sum(row["decision"] == "EVALUATION_REQUIRED"
                                       for row in rows),
        "rejected_in_selection": sum(row["decision"] == "REJECTED"
                                      for row in rows),
        "execution_evidence_count": 0,
        "note": "Recommendation does not prove installation or execution",
    }
    return {
        "schema_version": 1,
        "source": "canonical ATOSS study + ai_context.classify_path",
        "status": "ADVISORY_ONLY" if inventory.get("status") == "INVENTORIED_NOT_CERTIFIED"
                  else "REVIEW",
        "scopes": scopes,
        "recommended": included,
        "evaluated_candidates": rows,
        "omitted_candidates": rows[limit:],
        "omitted_count": omitted,
        "native_routes": list(dict.fromkeys(native_routes)),
        "inventory_coverage": complete_inventory,
        "local_package_probes": [
            {"id": row["id"], "distribution": row["local_distribution"]}
            for row in included
            if row["decision"] not in {"REJECTED", "EXTERNAL_OWNER"}
            and row["local_distribution"]
        ],
        "local_binary_probes": [
            {"id": row["id"], "binary": row["local_binary"]}
            for row in included
            if row["decision"] not in {"REJECTED", "EXTERNAL_OWNER"}
            and row["local_binary"]
        ],
        "no_automatic_installation": True,
        "certified": False,
    }


def ai_tool_workflow(action: str, core_report: dict[str, Any],
                     selection: dict[str, Any], *,
                     advisory: dict[str, Any] | None = None,
                     dispatch: dict[str, Any] | None = None) -> dict[str, Any]:
    """Expose the *actual* Doctor-driven agent workflow, not a new runner.

    Native routes are suggestions until their canonical owner is invoked.
    Only explicit Ruff/zizmor adapters can have external execution witnesses.
    This is an explanation contract; it never alters Doctor verdicts.
    """
    phases = (
        {"id": "doctor_plan", "when": "BEFORE_CODE", "required": True,
         "command": "py -3.13 -m tools.atlas_doctor agent plan <paths> --json"},
        {"id": "targeted_code_change", "when": "DEVELOPMENT", "required": True,
         "command": None},
        {"id": "doctor_check", "when": "AFTER_CODE", "required": True,
         "command": "py -3.13 -m tools.atlas_doctor agent check <paths> --run-tests --json"},
        {"id": "doctor_validate", "when": "BEFORE_PR_READY", "required": True,
         "command": "py -3.13 -m tools.atlas_doctor agent validate <paths> --json"},
        {"id": "commit_audit_and_phase_certification", "when": "PR_READY", "required": True,
         "command": None},
    )
    # The bounded top 8 are suggested for immediate execution/preflight,
    # but agents must still be able to inspect EVERY contextual alternative.
    selection_rows = (selection.get("evaluated_candidates")
                      or selection.get("recommended") or [])
    observed_packages = {
        row["id"]: row for row in (selection.get("local_preflight") or {}).get("tools", [])
        if isinstance(row, dict) and isinstance(row.get("id"), str)
    }
    special = [
        {"tool_id": row.get("id"), "name": row.get("name"),
         "decision": row.get("decision"),
         "final_policy_decision": row.get("final_policy_decision"),
         "reason_scopes": list(row.get("reason_scopes") or []),
         "shortlisted": row.get("id") in {
             item.get("id") for item in selection.get("recommended", [])
             if isinstance(item, dict)
         },
         "local_distribution": row.get("local_distribution"),
         "local_binary": row.get("local_binary"),
         "opt_in_trial_route": row.get("opt_in_trial_route"),
         "adoption_qualified": False,
         "trial_executed": False,
         "locally_available": observed_packages.get(row.get("id"), {}).get("available"),
         "installed_version_claim": observed_packages.get(row.get("id"), {}).get("version_claim"),
         "automatic_execution": False}
        for row in selection_rows if isinstance(row, dict)
    ]
    expected = (["ruff"] if "python" in (selection.get("scopes") or []) else []) + (
        ["zizmor"] if "workflow" in (selection.get("scopes") or []) else [])
    summary = (advisory or {}).get("execution_summary") or {}
    reported_rows = (advisory or {}).get("execution_results", [])
    if not isinstance(reported_rows, list):
        reported_rows = []
    witnessed = {
        row.get("tool"): row.get("status")
        for row in reported_rows
        if isinstance(row, dict) and isinstance(row.get("tool"), str)
    }
    # The status alone is not a witness. Only the canonical adapter can
    # attest execution, and the exact named tools, integrity snapshot and
    # correctly named execution summary must agree. A partial scan retains
    # individual real witnesses, but never claims ALL tools executed.
    attested = (
        action == "check"
        and (advisory or {}).get("source") == "tools.atlas_doctor_lib.oss_router.route_oss"
        and (advisory or {}).get("status") == "ADVISORY_ONLY"
        and (advisory or {}).get("input_integrity_verified") is True
        and (advisory or {}).get("files_modified") is False
        # Contradictory summaries must never attest a diagnostic: each
        # COMPLETE requires every named tool to have executed. A genuine
        # INCOMPLETE scan may still retain individual real tool witnesses.
        and summary.get("status") == (
            "COMPLETE" if all(
                isinstance(row, dict) and row.get("status") in {"CLEAN", "FINDINGS"}
                for row in reported_rows
            ) else "INCOMPLETE"
        )
        and summary.get("expected_tools") == expected
        # The actual Doctor adapter reports both totals and individual gaps.
        # Reject contradictory counters instead of trusting a COMPLETE flag.
        and type(summary.get("confirmed_executions")) is int
        and summary["confirmed_executions"] == sum(
            isinstance(row, dict) and row.get("status") in {"CLEAN", "FINDINGS"}
            for row in reported_rows
        )
        and summary.get("gaps") == [
            {"tool": row.get("tool"), "status": row.get("status")}
            for row in reported_rows
            if not isinstance(row, dict)
            or row.get("status") not in {"CLEAN", "FINDINGS"}
        ]
        and len(reported_rows) == len(expected)
        and all(isinstance(row, dict) and row.get("tool") == expected[i]
                for i, row in enumerate(reported_rows))
    )
    tools = []
    for name in expected:
        observed = witnessed.get(name)
        executed = bool(attested and observed in {"CLEAN", "FINDINGS"})
        tools.append({
            "name": name,
            "selected": True,
            "status": ("UNVERIFIED" if observed in {"CLEAN", "FINDINGS"} and not executed
                       else observed or "NOT_RUN"),
            "reported_status": observed,
            "executed": executed,
            "missing_or_incomplete": not executed,
        })
    blockers = [
        {"tool": row["name"], "status": row["status"]}
        for row in tools if row["missing_or_incomplete"]
    ]
    truncated = bool((dispatch or {}).get("truncated_count"))
    if truncated:
        blockers.append({"tool": "scope", "status": "TRUNCATED"})
    return {
        "schema_version": 1,
        "source": "tools.atlas_doctor_lib.oss_intelligence.ai_tool_workflow",
        "action": action,
        "doctor_status": core_report.get("status", "BLOCKED"),
        "doctor_exit_code": core_report.get("exit_code", 2),
        "required_phases": list(phases),
        "native_routes": list(selection.get("native_routes") or []),
        "native_routes_executed_by_selection": False,
        "oss_recommendations": special,
        "approved_oss_execution": {
            "expected_tools": expected,
            "tools": tools,
            "all_executed": bool(expected) and not blockers,
            "witness_integrity_verified": bool(attested),
            "coverage_incomplete": truncated,
            "reported_execution_summary_status": summary.get("status", "NOT_RUN"),
            "gaps": blockers,
        },
        "may_claim_full_certification": False,
        "phase_certification_authority": "exact-SHA Phase Certification workflow",
        "agent_instructions": [
            "Start with AGENTS.md; read exact selected AI_ENTRYPOINT.md and nested rules (full fallback).",
            "Do not edit a non-trivial scope without an actual Doctor plan.",
            "Inspect the source and exact-SHA Graphify before structural edits.",
            "Invoke selected native owners separately when relevant; selection is not execution.",
            "Do not claim a recommended, unavailable or mocked OSS tool was executed.",
            "Audit each commit and the full PR before exact-SHA Phase Certification.",
        ],
    }

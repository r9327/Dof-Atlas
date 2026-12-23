from __future__ import annotations

"""Compact, stable Atlas Doctor protocol for coding agents."""

import json
from hashlib import sha1, sha256
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Any, Iterable

from .core import git_state


PROTOCOL = "atlas-doctor-agent/v1"
STATUSES = ("READY", "PASS", "REVIEW", "BLOCKED", "FAIL")
PROTECTED_PATHS = (
    "data/local/zaaps.json",
    ".github/workflows/",
    ".github/rulesets/",
    "tools/atlas_integrity_policy.json",
    "PHASE_CERTIFICATION.md",
)
FORBIDDEN_CLAIMS = (
    "Do not claim FULL_CERTIFIED from a plan, check, targeted validation or local JSON.",
    "Do not claim a file is dead from graph isolation or missing static references alone.",
    "Do not hide failures with skip, xfail, ignore, whitelist or weakened gates.",
    "Do not modify persistent user data without an explicit compatibility or migration proof.",
)


_OSS_SHARED_FIELDS = (
    "name", "decision", "final_policy_decision", "reason_scopes",
    "local_distribution", "local_binary", "opt_in_trial_route",
    "adoption_qualified", "trial_executed",
)


def _same_json(left: Any, right: Any) -> bool:
    # Preserve type distinctions, including False vs 0, and nested values.
    return json.dumps(left, sort_keys=True, ensure_ascii=False) == json.dumps(
        right, sort_keys=True, ensure_ascii=False)


def _compact_oss_rows(selection: dict[str, Any], workflow: dict[str, Any],
                      omitted: dict[str, str]) -> None:
    recommended = selection.get("recommended")
    remaining = selection.get("omitted_candidates")
    witnesses = workflow.get("oss_recommendations")
    if (not isinstance(recommended, list) or not isinstance(remaining, list)
            or not isinstance(witnesses, list)):
        return
    rows = recommended + remaining
    if not rows or len(rows) != len(witnesses):
        return
    ids: set[str] = set()
    for i, (row, witness) in enumerate(zip(rows, witnesses, strict=True)):
        if not isinstance(row, dict) or not isinstance(witness, dict):
            return
        cid = row.get("id")
        if (not isinstance(cid, str) or not cid or cid in ids
                or witness.get("tool_id") != cid
                or witness.get("shortlisted") is not (i < len(recommended))
                or any(field not in row or field not in witness
                       or not _same_json(row[field], witness[field])
                       for field in _OSS_SHARED_FIELDS)):
            return
        ids.add(cid)
    # The workflow remains complete; all unique inventory fields stay here.
    projected = [{key: value for key, value in row.items()
                  if key not in _OSS_SHARED_FIELDS} for row in rows]
    selection["recommended"] = projected[:len(recommended)]
    selection["omitted_candidates"] = projected[len(recommended):]
    omitted["oss_selection.recommended/omitted_candidates.shared_fields"] = (
        "Join each id to ai_tool_workflow.oss_recommendations.tool_id; restore "
        + ", ".join(_OSS_SHARED_FIELDS)
    )


def _pack_rows(rows: Any) -> Any:
    """Lossless columnar encoding for homogeneous advisory dictionaries."""
    if not isinstance(rows, list) or len(rows) < 2 or not isinstance(rows[0], dict):
        return rows
    columns = list(rows[0])
    if not columns or not all(isinstance(row, dict) and set(row) == set(columns)
                              for row in rows):
        return rows
    table = {"columns": columns, "rows": [[row[column] for column in columns] for row in rows]}
    # Repeated values (including null/false) are often the majority of an
    # advisory table. Store an exactly equal column once, never infer values.
    shared = {key: rows[0][key] for key in columns
              if all(_same_json(row[key], rows[0][key]) for row in rows[1:])}
    varying = [key for key in columns if key not in shared]
    measure = lambda value: len(json.dumps(value, ensure_ascii=False, separators=(",", ":")))
    if shared:
        factored = {"shared": shared, "columns": varying,
                    "rows": [[row[key] for key in varying] for row in rows]}
        if measure(factored) < measure(table):
            table = factored
    return table if measure(table) < measure(rows) else rows


def compact_agent_plan(report: dict[str, Any], *, startup_tables: bool = True) -> dict[str, Any]:
    """Project a READY plan for reading, never change the canonical verdict.

    All decisions, rules, tests, errors and OSS execution witnesses stay in
    the view. Non-READY or unrecognized reports retain their full contents.
    Only redundant fields and successful AST definition inventories can be
    omitted. The normal --json command remains the detailed view.
    """
    view = dict(report)
    omitted: dict[str, str] = {}
    tables: list[str] = []
    if (report.get("schema_version") == 1 and report.get("protocol") == PROTOCOL
            and report.get("action") == "plan" and report.get("status") == "READY"
            and type(report.get("exit_code")) is int and report["exit_code"] == 0):
        source = report.get("source_evidence")
        if isinstance(source, dict):
            anchors = source.get("source_anchors")
            if (source.get("source_inventory_status") == "PASS"
                    and source.get("diagnostics") == [] and isinstance(anchors, list)
                    and anchors and all(isinstance(row, dict)
                        and set(row) == {"path", "symbol", "line", "evidence_level"}
                        and row["evidence_level"] == "SOURCE_DEFINITION_ONLY"
                        for row in anchors)):
                view["source_evidence"] = dict(source)
                del view["source_evidence"]["source_anchors"]
                view["source_evidence"]["source_anchors_omitted"] = len(anchors)
                omitted["source_evidence.source_anchors"] = "Definition inventory only; use detailed --json."
        selection = report.get("oss_selection")
        if isinstance(selection, dict):
            compact_selection = dict(selection)
            recommended = selection.get("recommended")
            remaining = selection.get("omitted_candidates")
            if (isinstance(recommended, list) and isinstance(remaining, list)
                    and _same_json(selection.get("evaluated_candidates"), recommended + remaining)):
                del compact_selection["evaluated_candidates"]
                omitted["oss_selection.evaluated_candidates"] = "oss_selection.recommended + oss_selection.omitted_candidates"
            if ("local_preflight" in selection and "oss_local_preflight" in report
                    and _same_json(selection["local_preflight"], report["oss_local_preflight"])):
                del compact_selection["local_preflight"]
                omitted["oss_selection.local_preflight"] = "oss_local_preflight"
            workflow = report.get("ai_tool_workflow")
            if isinstance(workflow, dict):
                if ("native_routes" in selection and "native_routes" in workflow
                        and _same_json(selection["native_routes"], workflow["native_routes"])):
                    del compact_selection["native_routes"]
                    omitted["oss_selection.native_routes"] = "ai_tool_workflow.native_routes"
                if "oss_selection.evaluated_candidates" in omitted:
                    _compact_oss_rows(compact_selection, workflow, omitted)
            view["oss_selection"] = compact_selection
        checks = report.get("selected_checks")
        if isinstance(checks, dict) and isinstance(checks.get("tests"), list):
            source = view.get("source_evidence")
            if (isinstance(source, dict) and "selected_tests" in source
                    and _same_json(source["selected_tests"], checks["tests"])):
                view["source_evidence"] = dict(source)
                del view["source_evidence"]["selected_tests"]
                omitted["source_evidence.selected_tests"] = "selected_checks.tests"
            guardians = report.get("guardians")
            execution = guardians.get("execution") if isinstance(guardians, dict) else None
            if (isinstance(execution, dict) and "test_modules" in execution
                    and _same_json(execution["test_modules"], checks["tests"])):
                view["guardians"] = dict(guardians)
                view["guardians"]["execution"] = dict(execution)
                del view["guardians"]["execution"]["test_modules"]
                omitted["guardians.execution.test_modules"] = "selected_checks.tests"
        # Only the new grouped startup reader uses the lossless table format.
        # Legacy --compact and all detailed reports keep their existing shape.
        if startup_tables and (report.get("startup_preflight") or {}).get("status") == "PASS":
            for section, fields in (
                ("ai_tool_workflow", ("oss_recommendations",)),
                ("oss_selection", ("recommended", "omitted_candidates")),
            ):
                owner = view.get(section)
                if not isinstance(owner, dict):
                    continue
                replacement = dict(owner)
                for field in fields:
                    packed = _pack_rows(owner.get(field))
                    if packed is not owner.get(field):
                        replacement[field] = packed
                        tables.append(f"{section}.{field}")
                view[section] = replacement
    full_text = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    compact_text = json.dumps(view, ensure_ascii=False, separators=(",", ":")) + "\n"
    view["reading_transport"] = {
        "schema_version": 1,
        "view": "COMPACT_STARTUP_PLAN" if tables else "COMPACT_PLAN",
        "omitted_fields": omitted,
        "full_pretty_characters": len(full_text),
        "full_pretty_utf8_bytes": len(full_text.encode("utf-8")),
        "compact_payload_characters": len(compact_text),
        "compact_payload_utf8_bytes": len(compact_text.encode("utf-8")),
        "measurement_excludes": "reading_transport metadata, provider/tool envelopes and other reads",
        "provider_tokens": "NOT_MEASURED",
        "detailed_view": "Repeat the same plan without --compact; verify SHA and worktree before using it.",
    }
    if tables:
        view["reading_transport"]["row_tables"] = tables
        view["reading_transport"]["row_table_rule"] = (
            "Restore each row as shared (if present) plus zip(columns, row); "
            "then resolve omitted_fields. Shared values apply to every row."
        )
    return view


def _unique(values: Iterable[str], *, limit: int = 80) -> list[str]:
    return list(dict.fromkeys(str(value) for value in values if value))[:limit]


def _status(value: str, *, automation_safe: bool = False) -> str:
    value = str(value).upper()
    if value in {"FAIL"}:
        return "FAIL"
    if value in {"BLOCKED"}:
        return "BLOCKED"
    if value in {"PASS", "FOCUSED_CHECKED"}:
        return "PASS"
    if value in {"READY", "READY_TO_RUN_SCOPED"} and automation_safe:
        return "READY"
    return "REVIEW"


def _exit_code(status: str) -> int:
    return 0 if status in {"READY", "PASS"} else 1 if status == "REVIEW" else 2


def _plan_summary(plan: dict[str, Any]) -> dict[str, Any]:
    architecture = plan.get("architecture_preflight") or {}
    return {
        "risk": (plan.get("risk") or {}).get("risk", "UNKNOWN"),
        "level": plan.get("level", "UNKNOWN"),
        "integrity_mode": plan.get("minimum_integrity_mode", "FAST"),
        "graph_required": bool(architecture.get("required")),
        "graph_status": architecture.get("status", "OPTIONAL"),
        "tests": _unique(plan.get("execution_tests", []), limit=40),
        "rules": _unique(plan.get("rules", []), limit=30),
    }



# The canonical documents still own every clause. This is a conservative reading
# schedule, pinned to audited Git blobs (LF normalized); it does not select edit
# ownership, tests or authorization. Unknown/changed sections fall back to FULL.
_READING_POLICIES = {
    "docs/AI_AGENT_RULES.md": [
        "2c399b1f05848c019f6cc43cc4516e01f7f4b25b",
        {
            "## Atlas Delivery Guard (scope and forgotten-commit prevention)": "BEFORE_EDIT",
            "## Permanent PR numbering and delivery order": "BEFORE_PR_METADATA",
            "## Universal PR CI cadence (all current and future PRs)": "BEFORE_EDIT",
            "## Universal PR CI cadence (all current and future PRs) / ### Final certification": "BEFORE_READY",
            "## Mandatory PR logic audit (each commit, then whole PR)": "BEFORE_READY",
            "## Audit agent, AI and policy rules when they change": "POLICY",
            "## Library documentation (Context7)": "BEFORE_SPECIALIST",
            "## Mandatory project contract": "BEFORE_EDIT",
            "## Project": "BEFORE_EDIT",
            "## Working method": "BEFORE_EDIT",
            "## Autonomy": "BEFORE_EDIT",
            "## Tools, plugins and task-specific skills": "BEFORE_EDIT",
            "## Existing behavior": "BEFORE_EDIT",
            "## UI": "PRESENTATION",
            "## Layout and scrolling": "PRESENTATION",
            "## Architecture and data": "BEFORE_EDIT",
            "## Reliability": "BEFORE_EDIT",
            "## Validation": "BEFORE_EDIT",
            "## Scope": "BEFORE_EDIT",
            "## Final review": "BEFORE_COMMIT"
        }
    ],
    "DEVELOPMENT_GUARDRAILS.md": [
        "78d85efafc523266d695d95dba6f08bf65c05b3c",
        {
            "## 1. Workflow permanent par micro-lot": "BEFORE_EDIT",
            "## 1. Workflow permanent par micro-lot / ### Après le lot": "BEFORE_COMMIT",
            "## 2. Source de vérité du Guide Ultime": "GUIDE_CONTENT",
            "## 2. Source de vérité du Guide Ultime / ### Règles obligatoires": "GUIDE",
            "## 2. Source de vérité du Guide Ultime / ### Données métier à préserver sous forme structurée": "GUIDE_CONTENT",
            "## 3. Règles de données Dofus": "PRODUCT",
            "## 4. Progression utilisateur et persistence partagée": "PRODUCT",
            "## 5. UI globale — règles obligatoires": "PRESENTATION",
            "## 6. Architecture — sources de vérité et dépendances": "BEFORE_EDIT",
            "## 6. Architecture — sources de vérité et dépendances / ### Identité personnage — règle absolue": "PRODUCT",
            "## 6. Architecture — sources de vérité et dépendances / ### Sources de vérité métier": "PRODUCT",
            "## 6. Architecture — sources de vérité et dépendances / ### Direction des dépendances": "BEFORE_EDIT",
            "## 7. Runtime Windows / hooks / macros": "WINDOWS",
            "## 7. Runtime Windows / hooks / macros / ### Capture réseau privilégiée": "CAPTURE",
            "## 8. Threads et préchargement": "PRODUCT",
            "## 9. JSON / cache / SQLite": "PRODUCT",
            "## 10. Launcher / installation": "LAUNCHER",
            "## 11. Git et fichiers générés": "BEFORE_EDIT",
            "## 11. Git et fichiers générés / ### Nettoyage Git de fin de phase": "BEFORE_READY",
            "## 12. Tests minimum par type de changement": "BEFORE_EDIT",
            "## 12. Tests minimum par type de changement / ### Progression / persistence": "PRODUCT",
            "## 12. Tests minimum par type de changement / ### Guide Ultime": "GUIDE",
            "## 12. Tests minimum par type de changement / ### UI": "PRODUCT",
            "## 12. Tests minimum par type de changement / ### Runtime Windows": "WINDOWS",
            "## 12. Tests minimum par type de changement / ### Base de données": "PRODUCT",
            "## 13. Tests / CI — politique de statut": "BEFORE_EDIT",
            "## 14. FEATURE CHECK — checklist réutilisable": "BEFORE_COMMIT",
            "## 15. Ordre de priorité quand plusieurs problèmes existent": "BEFORE_EDIT",
            "## 16. Definition of Done commune": "BEFORE_COMMIT",
            "## 17. Fichiers à lire en priorité selon la zone": "PRODUCT",
            "## 17. Fichiers à lire en priorité selon la zone / ### Guide Ultime": "GUIDE_CONTENT",
            "## 17. Fichiers à lire en priorité selon la zone / ### Progression": "PRODUCT",
            "## 17. Fichiers à lire en priorité selon la zone / ### Personnages": "PRODUCT",
            "## 17. Fichiers à lire en priorité selon la zone / ### UI": "PRESENTATION",
            "## 17. Fichiers à lire en priorité selon la zone / ### Runtime": "WINDOWS",
            "## 17. Fichiers à lire en priorité selon la zone / ### Données locales": "PRODUCT",
            "## 17. Fichiers à lire en priorité selon la zone / ### Démarrage": "LAUNCHER",
            "## 18. Dette connue — baseline mise en pause": "PRODUCT",
            "## 19. Simplicité de l'architecture": "BEFORE_EDIT"
        }
    ],
    "AI_ENTRYPOINT.md": [
        "21faf2e0547ac60918ec620b9232df722a2eb874",
        {
            "## Required loop": "BEFORE_EDIT",
            "## Required loop / ### Specialist diagnostics": "BEFORE_SPECIALIST",
            "## Machine-readable tool execution contract": "BEFORE_EDIT",
            "## Machine-readable tool execution contract / ### Plan": "BEFORE_EDIT",
            "## Machine-readable tool execution contract / ### Check": "BEFORE_CHECK",
            "## Machine-readable tool execution contract / ### Validate": "BEFORE_READY",
            "## Machine-readable tool execution contract / ### Specialists": "BEFORE_SPECIALIST",
            "## Machine-readable tool execution contract / ### Windows qualification": "BEFORE_SPECIALIST",
            "## Required PR review": "BEFORE_READY",
            "## Agent and AI rule changes": "POLICY",
            "## Machine contract": "BEFORE_EDIT"
        }
    ],
    "PERFORMANCE_GUARDRAILS.md": [
        "dc57372db669fa795a18a610d4f0e7e15876194f",
        {
            "## Quêtes": "QUEST_PERF",
            "## Démarrage": "STARTUP_PERF",
            "## QtWebEngine": "WEBENGINE",
            "## Images": "PRODUCT",
            "## Refresh UI": "PRODUCT",
            "## Mesure": "BEFORE_EDIT"
        }
    ],
    "PHASE_CERTIFICATION.md": [
        "4ce7e68b8ad867df896a7d16b6f65cafcedb85c6",
        {
            "## Principe": "BEFORE_EDIT",
            "## Doctor en premier : orchestration automatique": "BEFORE_READY",
            "## Tests à risque en premier (#590, 10/n)": "BEFORE_READY",
            "## Code ajouté sans test (#590, 15/n)": "BEFORE_READY",
            "## Images LFS en cache pour la validation complète (#590, 11/n)": "BEFORE_READY",
            "## Commentaire d'échec sur une PR rouge (#628)": "BEFORE_READY",
            "## EXE Windows à la synchronisation, benchmarks si la PR les concerne (#590, #624)": "BEFORE_READY",
            "## Réutilisation contrôlée des tests dans la FULL": "BEFORE_READY",
            "## Après fusion sur main : une FULL propriétaire unique": "BEFORE_READY",
            "## Source machine de vérité": "BEFORE_READY",
            "## Dette préexistante et non-régression": "GUIDE",
            "## CI": "BEFORE_READY",
            "## Règles de travail": "BEFORE_EDIT",
            "## Verrou cumulatif Phase 7D après Phase 7E": "BEFORE_READY",
            "## Phase 8 — état initial": "STARTUP_PERF",
            "## Rapport final": "BEFORE_COMMIT",
            "## Doctor shadow on a completed FULL (Phase 8 certification)": "BEFORE_READY",
            "## Un contrôle sauté n'est pas un contrôle vert (#629)": "BEFORE_READY",
            "## Certification Policy / Merge Gate (AT-026)": "BEFORE_READY"
        }
    ]
}

_PRODUCT_SCOPES = frozenset({
    "home", "character", "organizer", "equipment", "craft", "zaap", "travel",
    "world_scan", "encyclopedia_shell", "encyclopedia_quests", "encyclopedia_achievements",
    "encyclopedia_guide", "encyclopedia_bestiary", "cartography", "persistence_identity",
    "startup_lifecycle", "network_capture", "dofus_data", "shared_ui", "windows_qt_runtime",
    "input_hotkeys", "macro_runtime",
})
_KNOWN_READING_SCOPES = _PRODUCT_SCOPES | {"quality_ci", "project_docs"}
_GUIDE_READING_SCOPES = frozenset({
    "home", "character", "organizer", "encyclopedia_shell", "encyclopedia_quests",
    "encyclopedia_achievements", "encyclopedia_guide", "dofus_data", "persistence_identity",
})
_WINDOWS_READING_SCOPES = frozenset({
    "home", "organizer", "zaap", "travel", "world_scan", "startup_lifecycle",
    "network_capture", "windows_qt_runtime", "input_hotkeys", "macro_runtime",
})
# Domain content/technical triggers are distinct from ownership or tests.
# A persistence dependency retains Guide progress invariants without implying
# that the lot changes Guide content. Direct persistence changes stay broad.
_GUIDE_CONTENT_SCOPES = frozenset({
    "home", "encyclopedia_shell", "encyclopedia_quests", "encyclopedia_achievements",
    "encyclopedia_guide", "dofus_data",
})
_STARTUP_PERF_SCOPES = frozenset({"home", "equipment", "startup_lifecycle"})
_OPTIONAL_READING_DOCS = frozenset({"PHASE_CERTIFICATION.md", "PERFORMANCE_GUARDRAILS.md"})
_CONTEXT_ONLY_PATHS = frozenset({
    "AGENTS.md", "AI_ENTRYPOINT.md", "AI_CONTEXT.md", "ROAD_IA.md", "CLAUDE.md",
    "docs/AI_AGENT_RULES.md", "docs/AI_READING_P0.md", ".ai/context-map.yaml",
    ".ai/context_index.json", ".ai/scopes/quality_ci.yaml", ".github/copilot-instructions.md",
    ".cursor/rules/atlas-doctor.mdc", "tools/agent.py", "tools/agent_planner.py",
    "tools/ai_context.py", "tools/atlas_doctor_lib/agent_protocol.py",
    "tests/test_ai_context.py", "tests/test_agent_planner_metadata.py",
    "tests/test_atlas_doctor_agent_protocol.py", "tests/test_ai_workflow_skills.py",
})


def _git_blob_sha(text: str) -> str:
    data = text.replace("\r\n", "\n").encode("utf-8")
    return sha1(f"blob {len(data)}\0".encode("ascii") + data, usedforsecurity=False).hexdigest()


def _append_read_range(ranges: list[list[int]], first: int, last: int) -> None:
    if ranges and ranges[-1][1] == first - 1:
        ranges[-1][1] = last
    else:
        ranges.append([first, last])


def _reading_route(plan: dict[str, Any], texts: dict[str, str],
                   policies: dict[str, Any], *, receipt_status: str) -> dict[str, Any]:
    """Partition exact, audited rule texts; never remove a rule or authorize a write."""
    full_chars = sum(len(text) for text in texts.values())
    full_bytes = sum(len(text.encode("utf-8")) for text in texts.values())
    common = {
        "full_characters": full_chars,
        "full_utf8_bytes": full_bytes,
        "measurement": "Distinct required text, not actual provider reads; duplicates and tool envelopes are separate.",
        "provider_read": "NOT_VERIFIED",
    }

    def full(reason: str) -> dict[str, Any]:
        return {**common, "status": "FULL", "reason": reason,
                "before_edit_characters": full_chars, "before_edit_utf8_bytes": full_bytes,
                "partial_documents": {}}

    scopes = plan.get("scopes")
    rule_scopes = plan.get("rule_scopes")
    paths = plan.get("paths")
    if (receipt_status != "LOCATED" or plan.get("status") != "READY"
            or plan.get("automation_safe") is not True
            or plan.get("level") not in {"SOFT", "MEDIUM"}
            or (plan.get("risk") or {}).get("risk") not in {"LOW", "MEDIUM"}
            or (plan.get("ownership") or {}).get("review_required") is not False
            or (plan.get("source_diagnostics") or {}).get("status") != "PASS"
            or (plan.get("architecture_preflight") or {}).get("required") is not False
            or not isinstance(scopes, list) or not scopes
            or not isinstance(rule_scopes, list) or not rule_scopes
            or not isinstance(paths, list) or not paths
            or not all(isinstance(item, str) for item in [*scopes, *rule_scopes, *paths])):
        return full("Plan, exact source, ownership or risk not eligible for audited ranges.")
    scope_set = set(rule_scopes)
    if not set(scopes) <= scope_set <= _KNOWN_READING_SCOPES:
        return full("Unknown or incomplete transitive scope.")
    if not (set(policies) - _OPTIONAL_READING_DOCS) <= texts.keys():
        return full("Audited rule documents not all present.")
    pure_context = (not scope_set & _PRODUCT_SCOPES
                    and set(paths) <= _CONTEXT_ONLY_PATHS)
    broad_nonproduct = bool(scope_set & {"quality_ci", "project_docs"}) and not pure_context
    direct = set(scopes)
    # Only presentation-specific styling/layout is deferred for a narrow
    # non-UI service/data lot. UI behavior, lifecycle, persistence and
    # minimum UI validation remain governed by their existing triggers.
    # Unknown paths, direct UI ownership or mixed/broad lots stay conservative.
    non_presentation_paths = all(
        path.startswith(("app/services/", "app/core/", "app/cartography/", "local_dofus_data/"))
        for path in paths
    )
    presentation = (not pure_context and
                    (broad_nonproduct or "shared_ui" in direct or not non_presentation_paths))
    active = {
        "BEFORE_EDIT": True,
        "POLICY": bool(scope_set & {"quality_ci", "project_docs"}),
        "PRODUCT": not pure_context,
        "PRESENTATION": presentation,
        "GUIDE": broad_nonproduct or bool(scope_set & _GUIDE_READING_SCOPES),
        "WINDOWS": broad_nonproduct or bool(scope_set & _WINDOWS_READING_SCOPES),
        "GUIDE_CONTENT": broad_nonproduct or bool(scope_set & _GUIDE_CONTENT_SCOPES)
                         or "persistence_identity" in direct,
        "CAPTURE": broad_nonproduct or bool(scope_set & {"network_capture", "startup_lifecycle"}),
        "LAUNCHER": broad_nonproduct or "startup_lifecycle" in scope_set
                    or "windows_qt_runtime" in direct,
        "QUEST_PERF": broad_nonproduct or bool(scope_set & _GUIDE_CONTENT_SCOPES)
                      or "persistence_identity" in direct,
        "STARTUP_PERF": broad_nonproduct or bool(scope_set & _STARTUP_PERF_SCOPES)
                        or "windows_qt_runtime" in direct,
        "WEBENGINE": broad_nonproduct or bool(scope_set & {"equipment", "startup_lifecycle"})
                     or "windows_qt_runtime" in direct,
    }
    partial: dict[str, Any] = {}
    before_chars = full_chars
    before_bytes = full_bytes
    for path, (expected_sha, sections) in policies.items():
        # Specialist documents are selected by the canonical scope/risk plan.
        if path in _OPTIONAL_READING_DOCS and path not in texts:
            continue
        text = texts[path]
        if _git_blob_sha(text) != expected_sha:
            return full(f"Audited rule changed: {path}.")
        lines = text.splitlines(keepends=True)
        # Subsections inherit the parent unless explicitly audited. Each line
        # belongs to exactly one range, including parent introductions.
        starts: list[tuple[int, str]] = []
        seen: list[str] = []
        parent = ""
        for i, line in enumerate(lines):
            heading = line.rstrip("\r\n")
            if heading.startswith("## "):
                parent = heading
                if parent not in sections:
                    return full(f"Unrecognized section boundaries: {path}.")
                key = parent
            elif heading.startswith("### ") and parent:
                key = f"{parent} / {heading}"
            else:
                continue
            if key in sections:
                seen.append(key)
            starts.append((i, key if key in sections else parent))
        if not starts or seen != list(sections):
            return full(f"Unrecognized section boundaries: {path}.")
        ranges: dict[str, list[list[int]]] = {"BEFORE_EDIT": []}
        if starts[0][0]:
            _append_read_range(ranges["BEFORE_EDIT"], 1, starts[0][0])
        for i, (start, heading) in enumerate(starts):
            end = starts[i + 1][0] if i + 1 < len(starts) else len(lines)
            trigger = sections[heading]
            # CI and policy owners need the entire certification contract before edits.
            if path == "PHASE_CERTIFICATION.md" and broad_nonproduct:
                trigger = "BEFORE_EDIT"
            if trigger in active:
                phase = "BEFORE_EDIT" if active[trigger] else "IF_SCOPE_OR_BEHAVIOR_EXPANDS"
            elif trigger in {"BEFORE_COMMIT", "BEFORE_READY", "BEFORE_PR_METADATA",
                             "BEFORE_CHECK", "BEFORE_SPECIALIST"}:
                phase = trigger
            else:
                return full(f"Unknown rule trigger: {path}.")
            _append_read_range(ranges.setdefault(phase, []), start + 1, end)
        required_text = "".join("".join(lines[first - 1:last])
                                for first, last in ranges["BEFORE_EDIT"])
        before_chars += len(required_text) - len(text)
        before_bytes += len(required_text.encode("utf-8")) - len(text.encode("utf-8"))
        partial[path] = {"line_count": len(lines), "ranges": ranges}
    return {**common, "status": "SCOPED_EXACT", "rule_scopes": sorted(scope_set),
            "before_edit_characters": before_chars, "before_edit_utf8_bytes": before_bytes,
            "partial_documents": partial,
            "rule": "Read full unlisted documents and all BEFORE_EDIT ranges. Read deferred rules BEFORE editing behavior they govern or taking their action (including PR creation/rank changes). Replan on expansion. CI/validation selection/certification changes require full PHASE_CERTIFICATION.md before editing."}


def reading_delta(receipt: dict[str, Any], retained: object) -> dict[str, Any]:
    """A same-context reading queue, never a proof of receipt or application.

    Retained ranges are explicit declarations of complete text still available
    in the active context. Match the entire current raw-byte document hash.
    Invalid or unknown ranges cause a conservative reread of that document.
    """
    route = receipt.get("reading_route") or {}
    declared: dict[str, Any] = {}
    if isinstance(retained, dict) and retained.get("schema_version") == 1 and retained.get("same_active_context") is True:
        rows = retained.get("documents")
        if isinstance(rows, list) and len(rows) <= 128:
            for row in rows:
                if not isinstance(row, dict) or not isinstance(row.get("path"), str) or row["path"] in declared:
                    declared.clear()
                    break
                declared[row["path"]] = row
    pending = []
    reused_lines = required_lines = 0
    for doc in receipt.get("documents", []):
        path, count = doc["path"], doc["line_count"]
        if route.get("status") == "SCOPED_EXACT" and path in route["partial_documents"]:
            required = route["partial_documents"][path]["ranges"]["BEFORE_EDIT"]
        else:
            required = [[1, count]]
        required_set = {n for a, b in required for n in range(a, b + 1)}
        required_lines += len(required_set)
        row = declared.get(path, {})
        ranges = row.get("ranges")
        covered: set[int] = set()
        if (row.get("sha256") == doc["sha256"] and isinstance(ranges, list)
                and len(ranges) <= 1024
                and all(isinstance(pair, list) and len(pair) == 2
                        and all(type(n) is int for n in pair)
                        and 1 <= pair[0] <= pair[1] <= count for pair in ranges)):
            for a, b in ranges:
                covered.update(range(a, b + 1))
        reused_lines += len(required_set & covered)
        missing: list[list[int]] = []
        for n in sorted(required_set - covered):
            _append_read_range(missing, n, n)
        if missing:
            pending.append({"path": path, "sha256": doc["sha256"], "ranges": missing})
    return {"status": "UNAVAILABLE" if receipt.get("status") != "LOCATED" else "QUEUE_ONLY",
            "required_lines": required_lines, "declared_retained_lines": reused_lines,
            "pending": pending, "unavailable": receipt.get("unavailable", []),
            "provider_read": "NOT_VERIFIED", "previous_evidence_reused": False,
            "rule": "Use only if exact complete text is still available in the active context; otherwise read all required ranges. Replan on scope or source change."}


def _read_rule_bytes(root: Path, rule: str) -> bytes:
    relative = PurePosixPath(rule)
    if (PureWindowsPath(rule).anchor or "\\" in rule or ":" in rule
            or ".." in relative.parts or relative.suffix.lower() != ".md"):
        raise ValueError("Invalid rule path")
    path = (root / relative).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        raise ValueError("Unavailable rule")
    return path.read_bytes()


def rule_reading_bundle(root: Path, report: dict[str, Any], retained: object = None) -> dict[str, Any]:
    """Collect exact missing BEFORE_EDIT text; never attest that the model read it."""
    root = root.resolve()
    receipt = report.get("rule_receipt") or {}
    edit = report.get("edit_contract") or {}
    paths = edit.get("planned_paths")
    if (report.get("schema_version") != 1 or report.get("protocol") != PROTOCOL
            or report.get("action") != "plan" or report.get("status") != "READY"
            or type(report.get("exit_code")) is not int or report["exit_code"] != 0
            or receipt.get("status") != "LOCATED" or receipt.get("unavailable") != []
            or (report.get("startup_preflight") or {}).get("status") != "PASS"
            or not isinstance(report.get("base_ref"), str) or not report["base_ref"]
            or not isinstance(paths, list) or not paths
            or not all(isinstance(path, str) and path for path in paths)):
        raise ValueError("A READY grouped plan with located rules is required")
    state = git_state(root)
    if (report.get("exact_sha") != state["head"]
            or report.get("worktree") != {"dirty": state["dirty"], "dirty_digest": state["dirty_digest"]}):
        raise ValueError("Stale rule bundle plan")
    delta = reading_delta(receipt, retained)
    required = reading_delta(receipt, None)
    all_ranges = {row["path"]: row["ranges"] for row in required["pending"]}
    missing = {row["path"]: row["ranges"] for row in delta["pending"]}
    documents = []
    text_characters = text_utf8_bytes = required_characters = required_utf8_bytes = 0
    for doc in receipt["documents"]:
        path = doc["path"]
        data = _read_rule_bytes(root, path)
        lines = data.decode("utf-8").splitlines(keepends=True)
        if (sha256(data).hexdigest() != doc["sha256"] or len(lines) != doc["line_count"]
                or len(data) != doc["utf8_bytes"] or sum(map(len, lines)) != doc["characters"]):
            raise ValueError("Rule changed after plan")
        for first, last in all_ranges.get(path, []):
            text = "".join(lines[first - 1:last])
            required_characters += len(text)
            required_utf8_bytes += len(text.encode("utf-8"))
        ranges = []
        for first, last in missing.get(path, []):
            text = "".join(lines[first - 1:last])
            text_characters += len(text)
            text_utf8_bytes += len(text.encode("utf-8"))
            ranges.append({"lines": [first, last], "text": text})
        if ranges:
            documents.append({"path": path, "sha256": doc["sha256"], "ranges": ranges})
    if git_state(root) != state:
        raise ValueError("Git context changed while collecting rules")
    route = receipt["reading_route"]
    if (required_characters != route["before_edit_characters"]
            or required_utf8_bytes != route["before_edit_utf8_bytes"]):
        raise ValueError("Rule reading route does not match exact text")
    receipt_digest = sha256(json.dumps(receipt, sort_keys=True, ensure_ascii=False,
                                        separators=(",", ":")).encode("utf-8")).hexdigest()
    return {"schema_version": 1, "status": "EXACT_TEXT_NOT_READ_PROOF",
            "exact_sha": state["head"], "worktree": report["worktree"],
            "base_ref": report["base_ref"], "planned_paths": paths,
            "receipt_sha256": receipt_digest,
            "required_characters": required_characters, "required_utf8_bytes": required_utf8_bytes,
            "declared_retained_characters": required_characters - text_characters,
            "declared_retained_utf8_bytes": required_utf8_bytes - text_utf8_bytes,
            "documents": documents, "required_lines": delta["required_lines"],
            "declared_retained_lines": delta["declared_retained_lines"],
            "text_characters": text_characters, "text_utf8_bytes": text_utf8_bytes,
            "provider_read": "NOT_VERIFIED", "previous_evidence_reused": False,
            "rule": "Read every provided range in full; retained ranges must still be available verbatim. Deferred rules remain required before their action or behavior changes."}


def render_rule_reading_bundle(bundle: dict[str, Any]) -> str:
    """Human/agent text projection of the same verified bundle; no new authority."""
    if bundle.get("status") != "EXACT_TEXT_NOT_READ_PROOF":
        raise ValueError("Verified text bundle required")
    parts = [f"Atlas exact rule bundle — {bundle['exact_sha']}\n",
             f"Base {bundle['base_ref']}; receipt SHA256 {bundle['receipt_sha256']}\n",
             "Planned paths: " + json.dumps(bundle["planned_paths"], ensure_ascii=False) + "\n",
             bundle["rule"] + "\n"]
    for document in bundle["documents"]:
        parts.append(f"\n--- {document['path']} SHA256 {document['sha256']} ---\n")
        for region in document["ranges"]:
            first, last = region["lines"]
            parts.append(f"\n[Source lines {first}-{last}]\n")
            parts.append(region["text"])
            parts.append("\n")
    return "".join(parts)


def _rule_receipt(root: Path, rules: Iterable[str], plan: dict[str, Any]) -> dict[str, Any]:
    """Measure the selected local contracts without embedding them in the plan."""
    root = root.resolve()
    documents = []
    texts: dict[str, str] = {}
    unavailable = []
    for rule in dict.fromkeys(rules):
        try:
            data = _read_rule_bytes(root, rule)
            text = data.decode("utf-8")
        except (OSError, UnicodeError, RuntimeError, ValueError):
            unavailable.append(rule)
            continue
        if not text.strip():
            unavailable.append(rule)
            continue
        texts[rule] = text
        documents.append({
            "path": rule, "sha256": sha256(data).hexdigest(),
            "characters": len(text), "utf8_bytes": len(data),
            "line_count": len(text.splitlines()),
        })
    entrypoint = next((item for item in documents if item["path"] == "AGENTS.md"), None)
    characters = entrypoint["characters"] if entrypoint else None
    receipt_status = "UNAVAILABLE" if unavailable or not documents else "LOCATED"
    return {
        "status": receipt_status,
        "reading_route": _reading_route(plan, texts, _READING_POLICIES, receipt_status=receipt_status),
        "documents": documents,
        "unavailable": unavailable,
        "selected_characters": sum(item["characters"] for item in documents),
        "selected_utf8_bytes": sum(item["utf8_bytes"] for item in documents),
        "rule_files_measured": len(documents),
        "local_entrypoint_budget": {
            "path": "AGENTS.md",
            "characters": characters,
            "target_characters": 3000,
            "alert_characters": 5000,
            "alert": characters > 5000 if characters is not None else None,
        },
        "provider_injection": "NOT_MEASURED",
        "provider_tokens": "NOT_MEASURED",
        "agent_read_or_applied": "NOT_VERIFIED",
    }


def _review_causes(plan: dict[str, Any], result: dict[str, Any]) -> list[str]:
    causes: list[str] = []
    direct = result.get("primary_cause") or result.get("reason") or plan.get("reason")
    if direct:
        causes.append(str(direct))
    ownership = plan.get("ownership") or {}
    unresolved = _unique([
        *ownership.get("unowned_paths", []),
        *ownership.get("ambiguous_paths", []),
    ], limit=20)
    if unresolved:
        causes.append("Resolve scope ownership before editing: " + ", ".join(unresolved))
    for field, label in (
        ("unsafe_recommended_tools", "Unsafe tools require review"),
        ("non_automated_recommended_tools", "Tools are not automation-ready"),
        ("missing_validation_tools", "Required validation tools are missing"),
    ):
        values = _unique(plan.get(field, []), limit=20)
        if values:
            causes.append(label + ": " + ", ".join(values))
    source = plan.get("source_diagnostics") or {}
    if source.get("status") in {"FAIL", "REVIEW"}:
        causes.append("Inspect incomplete or invalid source diagnostics before editing.")
    return _unique(causes, limit=10)


def _source_provenance(plan: dict[str, Any], state: dict[str, Any],
                       result: dict[str, Any], checks: dict[str, Any]) -> dict[str, Any]:
    """Agent-readable evidence; AST source anchors are never defect findings."""
    inventory = plan.get("source_diagnostics") or {}
    raw_files = inventory.get("files") if isinstance(inventory, dict) else None
    anchors: list[dict[str, Any]] = []
    findings: list[dict[str, Any]] = []
    if isinstance(raw_files, list):
        for file in raw_files[:40]:
            if not isinstance(file, dict) or not isinstance(file.get("path"), str):
                continue
            path = file["path"]
            symbols = file.get("symbols")
            if isinstance(symbols, list):
                for symbol in symbols[:80]:
                    if not isinstance(symbol, dict):
                        continue
                    name, line = symbol.get("name"), symbol.get("line")
                    if isinstance(name, str) and type(line) is int and line > 0:
                        anchors.append({
                            "path": path, "symbol": name, "line": line,
                            "evidence_level": "SOURCE_DEFINITION_ONLY",
                        })
            if file.get("status") == "FAIL":
                findings.append({
                    "path": path, "symbol": None, "line": None,
                    "status": "FAIL", "reason": str(file.get("reason") or "SOURCE_ERROR"),
                    "priority": "UNASSESSED", "proposed_action": "Inspect source error",
                    "selected_tests": checks["tests"],
                    "ci_run_url": None, "independently_attested": False,
                })
    return {
        "schema_version": 1,
        "source_sha": state["head"],
        "source_inventory_status": inventory.get("status", "NOT_PROVIDED") if isinstance(inventory, dict) else "BLOCKED",
        "source_anchors": anchors[:100],
        "diagnostics": findings[:40],
        "selected_tests": checks["tests"],
        "execution_status": result.get("status", "NOT_RUN"),
        "ci_run_url": None,
        "ci_run_id": None,
        "independent_ci_attested": False,
        "limits": (
            "Source anchors are AST inventory, not proven defects. Missing line, "
            "function, priority, run link or attestation stays null/UNASSESSED; "
            "local check and scoped validation never certify the release."
        ),
    }


def _verified_check_modules(result: dict[str, Any]) -> list[str]:
    """Export names ONLY if the focused unittest process actually passed.

    A boolean tests_executed=True is not proof of which tests ran. Reconcile
    execution and selection modules from the same bounded development run.
    """
    if not isinstance(result, dict) or result.get("status") != "FOCUSED_CHECKED":
        return []
    execution = result.get("targeted_test_execution")
    selection = result.get("targeted_test_selection")
    if not isinstance(execution, dict) or not isinstance(selection, dict):
        return []
    modules = execution.get("modules")
    selected = selection.get("selected")
    if (execution.get("status") != "PASS"
            or execution.get("tests_executed") is not True
            or result.get("tests_executed") is not True
            or type(execution.get("exit_code")) is not int
            or execution["exit_code"] != 0
            or selection.get("status") != "READY"
            or not isinstance(modules, list) or not 1 <= len(modules) <= 5000
            or modules != selected
            or any(type(name) is not str or not 1 <= len(name) <= 240
                   or not name.startswith("tests.")
                   or not all(part.isidentifier() for part in name.split("."))
                   for name in modules)
            or len(set(modules)) != len(modules)):
        return []
    return modules


def _envelope(root: Path, *, action: str, paths: list[str], base_ref: str,
              plan: dict[str, Any], result: dict[str, Any] | None = None) -> dict[str, Any]:
    from .guardian_packs import guardian_plan

    state = git_state(root)
    result = result or {}
    raw_status = result.get("status", plan.get("status", "REVIEW"))
    status = _status(raw_status, automation_safe=bool(plan.get("automation_safe")))
    # Never turn an unqualified boolean into scoped PASS. In the focused
    # development path, independently reconcile the actual unittest module
    # list with the modules selected before running it.
    check_modules = _verified_check_modules(result) if action == "check" else []
    if action == "check" and status == "PASS" and not check_modules:
        status = "REVIEW"
    requested = _unique(paths)
    planned = _unique(plan.get("paths", requested))
    checks = _plan_summary(plan)
    next_actions = []
    receipt = _rule_receipt(root, plan.get("rules", []), plan)
    if status == "READY" and receipt["status"] != "LOCATED":
        status = "BLOCKED"
        next_actions.append("Restore the selected rule files before editing.")
    if checks["graph_required"] and checks["graph_status"] != "PASS":
        next_actions.append("Rebuild and inspect exact-SHA Graphify evidence before structural edits.")
    if status in {"BLOCKED", "FAIL", "REVIEW"}:
        next_actions.extend(_review_causes(plan, result))
    if not next_actions:
        if status == "READY":
            next_actions.append("Apply only the requested change, then run `doctor agent check`.")
        elif status == "PASS" and action == "validate":
            next_actions.append("Scoped validation passed; await required CI and exact-SHA certification.")
        elif status == "PASS":
            next_actions.append("Focused checks passed; run `doctor agent validate` before proposing merge.")
        else:
            next_actions.append(
                "Inspect the full plan evidence; automatic editing is not authorized while status is REVIEW."
            )
    certification = "SCOPED_VALIDATED" if action == "validate" and status == "PASS" else "NOT_RUN"
    payload = {
        "schema_version": 1,
        "protocol": PROTOCOL,
        "action": action,
        "status": status,
        "exit_code": _exit_code(status),
        "exact_sha": state["head"],
        "base_ref": base_ref,
        "worktree": {"dirty": state["dirty"], "dirty_digest": state["dirty_digest"]},
        "edit_contract": {
            "requested_paths": requested,
            "planned_paths": planned,
            "expansion_requires_replan": True,
            "protected_paths": list(PROTECTED_PATHS),
        },
        "selected_checks": checks,
        "rule_receipt": receipt,
        "source_evidence": _source_provenance(plan, state, result, checks),
        "guardians": guardian_plan(plan),
        "budgets": {
            "save_seconds": 1,
            "pre_commit_seconds": 10,
            "pre_push_seconds": 90,
            "full_during_development": False,
        },
        "certification": {
            "status": certification,
            "full_certified": False,
            "release_certified": False,
            "exact_sha_required": True,
        },
        "next_actions": _unique(next_actions, limit=10),
        "forbidden_claims": list(FORBIDDEN_CLAIMS),
    }
    if action in {"check", "validate"}:
        payload["execution"] = {
            "status": result.get("status", "NOT_RUN"),
            "checks": result.get("checks", []),
            "tests_executed": check_modules if action == "check" else result.get("tests_executed", []),
            "duration_ms": result.get("duration_ms"),
        }
        if ci := result.get("ci_selection"):
            payload["ci_selection"] = ci
            payload["not_covered"] = [
                *(["Graphify local absent ou d'un autre commit : aucune preuve de structure."]
                  if checks["graph_status"] not in {"PASS", "OPTIONAL"} else []), *ci["not_covered"]]
    if action == "explain":
        payload["explanation"] = {
            "planning_reasons": _unique(plan.get("planning_reasons", []), limit=12),
            "ownership": plan.get("ownership", {}),
            "policy": plan.get("policy", {}),
        }
    return payload


def run_agent_action(
    root: Path,
    *,
    action: str,
    paths: Iterable[str],
    base_ref: str = "HEAD",
    structural: bool = False,
    level: str | None = None,
    run_tests: bool = False,
    max_tests: int | None = None,
    timeout_seconds: int | None = None,
) -> dict[str, Any]:
    """Compose existing Agent and Doctor engines; never create a parallel gate."""
    from tools import agent

    normalized = _unique(paths)
    if not normalized:
        return {
            "schema_version": 1, "protocol": PROTOCOL, "action": action,
            "status": "BLOCKED", "exit_code": 2,
            "reason": "At least one repository-relative path is required.",
            "source_evidence": {"schema_version": 1, "source_inventory_status": "NOT_RUN",
                                "source_anchors": [], "diagnostics": [], "independent_ci_attested": False},
            "forbidden_claims": list(FORBIDDEN_CLAIMS),
        }
    try:
        plan = agent.plan_payload(
            root, normalized, level=level, structural=structural,
            base_ref=base_ref,
        )
        if action in {"plan", "explain"}:
            return _envelope(root, action=action, paths=normalized,
                             base_ref=base_ref, plan=plan)
        if action == "check":
            from .development_preflight import development_preflight
            # The selection of the PR certificate, unless a short list is asked for.
            result = development_preflight(
                root, base_ref=base_ref, run_tests=run_tests,
                max_tests=max_tests or 8, ci_selection=run_tests and max_tests is None,
                timeout_seconds=timeout_seconds if timeout_seconds or max_tests is None else 90,
            )
        elif action == "validate":
            result = agent.verify_payload(
                root, normalized, level=level, structural=structural,
                base_ref=base_ref, prepared_plan=plan,
            )
        else:
            raise ValueError(f"Unsupported agent action: {action}")
        return _envelope(root, action=action, paths=normalized,
                         base_ref=base_ref, plan=plan, result=result)
    except (agent.AgentConfigError, OSError, RuntimeError, ValueError) as exc:
        return {
            "schema_version": 1, "protocol": PROTOCOL, "action": action,
            "status": "BLOCKED", "exit_code": 2, "reason": str(exc),
            "source_evidence": {"schema_version": 1, "source_inventory_status": "BLOCKED",
                                "source_anchors": [], "diagnostics": [], "independent_ci_attested": False},
            "forbidden_claims": list(FORBIDDEN_CLAIMS),
        }

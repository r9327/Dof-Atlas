from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
from pathlib import Path
from typing import Any

# Preserve direct-script callers by delegating to the canonical module entry.
if __name__ == "__main__" and not __package__:
    import subprocess
    raise SystemExit(subprocess.call(
        [sys.executable, "-m", "tools.atlas_doctor", *sys.argv[1:]],
        cwd=Path(__file__).resolve().parents[1],
    ))

from tools.atlas_doctor_lib import (
    build_ai_report,
    cache_matches_git,
    compare_performance,
    compare_runs,
    evaluate_ponytail,
    git_state,
    load_json,
    project_root,
    inspect_live,
    run_audit,
    run_performance,
    runtime_dir,
)


def _print_json(payload: Any) -> None:
    print(json.dumps(payload, ensure_ascii=False, indent=2))


def _audit(
    root: Path,
    *,
    force: bool = False,
    integrity_mode: str | None = None,
) -> dict[str, Any]:
    state = git_state(root)
    cached = load_json(root, 'latest_audit')
    if not force and cache_matches_git(cached, state):
        ranks = {None: 0, 'FAST': 1, 'CRITICAL': 2, 'FULL': 3, 'DEEP': 4}
        cached_mode = cached.get('integrity_mode') if cached else None
        requested = integrity_mode.upper() if integrity_mode else None
        if ranks.get(cached_mode, 0) >= ranks.get(requested, 0):
            return cached or {}
    return run_audit(root, integrity_mode=integrity_mode, state=state)


def _summary(payload: dict[str, Any]) -> None:
    summary = payload.get('summary') or {}
    severity = summary.get('severity') or {}
    print(f"Verdict : {summary.get('verdict', 'N/A')}")
    print(' | '.join(f'{key} {severity.get(key, 0)}' for key in ('CRITICAL', 'HIGH', 'MEDIUM', 'LOW', 'INFO')))
    print(f"Problemes : {summary.get('issues_total', 0)} | Duree : {payload.get('duration_ms', 0)} ms")


def command_quick(root: Path, args) -> dict[str, Any]:
    payload = _audit(root, integrity_mode=None)
    if not args.json:
        _summary(payload)
    return payload


def command_graph(root: Path, args) -> dict[str, Any]:
    from tools import graphify
    from tools.atlas_doctor_lib.architecture import architecture
    if args.install:
        result = graphify.install_graphify()
        if result["status"] != "PASS":
            if not args.json:
                print(result.get("reason"))
            return result
    payload = architecture(root, rebuild=args.rebuild or args.install)
    if payload.get("status") == "PASS":
        from tools.atlas_doctor_lib.graph_audit import audit_current_graph
        payload["graph_audit"] = audit_current_graph(root, graph_evidence=payload)
    if not args.json:
        print(f"Architecture : {payload['status']}")
        print(payload.get("reason", ""))
        print(f"Graphify : {(payload.get('tool') or {}).get('status', 'see generation')}")
        summary = payload.get("summary") or {}
        if summary:
            print(f"Noeuds : {summary['node_count']} | Relations : {summary['link_count']}")
            for row in summary["most_connected_files"][:5]:
                print(f"  {row['path']} : {row['neighbor_file_count']} fichiers voisins")
        graph_triage = payload.get("graph_audit") or {}
        if graph_triage:
            metrics = graph_triage.get("metrics") or {}
            print(f"Audit des nœuds : {graph_triage.get('status')} | code peu lié : {metrics.get('weak_production_nodes_degree1', 0)}")
            print(f"Couplages à revoir : {metrics.get('high_fanout_app_files', 0)} | inversions confirmées : {metrics.get('confirmed_runtime_to_tools_imports', 0)}")
        print(f"HTML : {payload.get('html', root / 'graphify-out/graph.html')}")
        print(f"Rapport : {payload.get('report', root / 'graphify-out/GRAPH_REPORT.md')}")
        if payload["status"] != "PASS":
            print("Utiliser Graph > reconstruire (ou --rebuild); installation explicite : --install.")
    if getattr(args, "impact", None):
        from tools.agent import reverse_impact_payload
        payload["impact"] = reverse_impact_payload(root, args.impact, symbol=args.symbol, depth=args.depth)
        if not args.json:
            print(f"Impact : {payload['impact']['status']}")
            print("Fichiers : " + ", ".join(payload["impact"]["impacted_files"]))
        if payload["impact"]["status"] != "PASS" and payload["status"] == "PASS":
            payload["status"] = "REVIEW"
    if args.open and payload["status"] == "PASS":
        import webbrowser
        webbrowser.open(Path(payload["html"]).as_uri())
    return payload


def command_graph_audit(root: Path, args) -> dict[str, Any]:
    from tools.atlas_doctor_lib.graph_audit import audit_current_graph
    result = audit_current_graph(
        root, deep=getattr(args, "deep", False), weak_offset=getattr(args, "offset", 0),
        community_offset=getattr(args, "community_offset", 0),
        orphan_offset=getattr(args, "orphan_offset", 0),
        cohesion_offset=getattr(args, "cohesion_offset", 0),
        all_candidates=getattr(args, "all_candidates", False),
    )
    if not args.json:
        metrics = result.get("metrics") or {}
        print(f"Doctor + Graphify audit : {result['status']}")
        print(f"SHA : {result.get('candidate_sha', 'UNVERIFIED')} | nœuds : {metrics.get('node_count', 0)}")
        print(f"Isolés : {metrics.get('isolated_nodes', 0)} | communautés isolées : {metrics.get('isolated_communities', 0)}")
        print(f"Hubs : {metrics.get('high_fanout_app_files', 0)} | imports app->tools prouvés : {metrics.get('confirmed_runtime_to_tools_imports', 0)}")
        cycles = result.get("import_cycles") or {}
        plan = result.get("remediation_plan") or {}
        print(f"Cycles suspects : {cycles.get('suspected_cycles', 0)} | confirmés : {cycles.get('source_confirmed_cycles', 0)}")
        print(f"Corrections proposées : {plan.get('task_count', 0)}")
        print("Les nœuds isolés et communautés candidates ne prouvent pas du code mort.")
        if result.get("reason"):
            print(result["reason"])
    return result


def command_isolate_triage(root: Path, args) -> dict[str, Any]:
    from tools.atlas_doctor_lib.isolate_triage import triage_isolates
    result = triage_isolates(root, limit=args.limit, kind=args.kind, offset=args.offset,
                             trace_paths=args.trace)
    if not args.json:
        print(f"Doctor orphan triage: {result['status']}")
        print(f"Candidates checked: {result.get('candidates_inspected', 0)}")
        print("Isolation is not proof of unused code.")
    return result


def command_consumer_sites(root: Path, args) -> dict[str, Any]:
    from tools.atlas_doctor_lib.consumer_sites import inspect_consumer_sites
    result = inspect_consumer_sites(root, args.path)
    if not args.json:
        print(f"Doctor consumers: {result['status']} | {result['target']}")
        print(f"Confirmed static: {result['static_confirmed_count']} | dynamic leads: {result['dynamic_lead_count']}")
        print("Dynamic candidates are not a proof of dead code.")
    return result


def command_file_coverage(root: Path, args) -> dict[str, Any]:
    from tools.atlas_doctor_lib.file_coverage import file_coverage
    result = file_coverage(root)
    if not args.json:
        print(f"Doctor Graphify coverage: {result['status']}")
        print(f"Tracked Python: {result['tracked_python_files']} | represented: {result['represented_files']}")
        print("Graph node presence never proves a runtime consumer or dead code.")
    return result


def command_change_plan(root: Path, args) -> dict[str, Any]:
    from tools.atlas_doctor_lib.change_intelligence import build_change_plan
    result = build_change_plan(root, base_ref=args.base_ref,
                               cost_reports=getattr(args, "cost_report", []))
    if not args.json:
        print(f"Doctor change-plan: {result['status']} | {len(result['paths'])} chemins")
        print(f"Imports casses confirmes : {len(result.get('structural_findings', []))}")
        print(f"Tests proposes : {len(result.get('targeted_tests', []))} | executes : non")
        print(result.get('reason', ''))
    return result


def command_certification(root: Path, args) -> dict[str, Any]:
    """Inspect and optionally execute safe scoped tests; no phase/full waiver."""
    from tools.doctor_certification import run
    payload = run(argparse.Namespace(
        base_ref=args.base_ref,
        expected_sha=args.expected_sha,
        run=args.run_tests,
        shadow_full_report=args.shadow_full_report,
        cumulative_base_ref=args.cumulative_base_ref,
        trace=args.trace,
        prior_passport=args.prior_passport,
        scenario_report=args.scenario_report,
        memory_report=args.memory_report,
    ))
    if not args.json:
        print(f"Doctor certification: {payload['status']} ({payload['profile']})")
        print(f"Scoped execution: {payload['execution']['status']}")
        print("Phase/FULL certification is still governed by PHASE_CERTIFICATION.md.")
    return payload


def command_capabilities(root: Path, args) -> dict[str, Any]:
    from tools.atlas_doctor_lib.capability_matrix import capability_inventory
    from tools.atlas_doctor_lib.capability_evidence import (
        read_evidence, run_capability_witnesses, write_evidence,
    )
    evidence = None
    evidence_path = None
    if args.run_tests:
        evidence = run_capability_witnesses(root, timeout=args.timeout)
        evidence_path = write_evidence(root, args.output, evidence)
    elif args.evidence:
        evidence = read_evidence(args.evidence)
        evidence_path = args.evidence
    result = capability_inventory(root, evidence=evidence)
    result["evidence_path"] = str(evidence_path) if evidence_path else None
    if not args.json:
        print(f"Doctor capabilities: {result['source_present']}/18 source anchors; "
              f"{result['call_sites_wired']}/18 wiring call-sites")
        print(f"Behavioral evidence: {result['tested_count']}/18 tested; "
              "0/18 certified")
        if evidence_path:
            print(f"Evidence: {evidence_path}")
        print("Local test evidence never grants runtime or release certification.")
    return result


def command_agent(root: Path, args) -> dict[str, Any]:
    from tools.atlas_doctor_lib.agent_protocol import run_agent_action
    startup = getattr(args, "startup", False)
    start_state = git_state(root) if startup else None
    report = run_agent_action(
        root, action=args.agent_action, paths=args.paths,
        base_ref=args.base_ref, structural=args.structural,
        level=args.level, run_tests=args.run_tests,
        max_tests=args.max_tests, timeout_seconds=args.timeout_seconds,
    )
    # The canonical Doctor verdict and selected test evidence never change
    # because of a third-party advisory. The planning view is always cheap.
    from tools.atlas_doctor_lib.oss_router import (
        _open_source_inventory, route_oss, select_eligible_diagnostics,
    )
    from tools.atlas_doctor_lib.oss_intelligence import intelligent_plan
    report["oss_selection"] = intelligent_plan(
        args.paths, _open_source_inventory(root))
    # The selected distributions are inspected via installed metadata only.
    # No import, subprocess, download, installation or licence approval occurs.
    from tools.tool_catalog import local_candidate_preflight
    selected_packages = report["oss_selection"].get("local_package_probes", [])
    selected_binaries = report["oss_selection"].get("local_binary_probes", [])
    if selected_packages or selected_binaries:
        # Advisory discovery must never break the canonical Doctor report.
        # Fail closed and disclose the error type, not installed paths or logs.
        try:
            local = local_candidate_preflight(
                packages=[item["distribution"] for item in selected_packages],
                binaries=[item["binary"] for item in selected_binaries])
            found = {(item["kind"], item["name"].casefold()): item
                     for item in local["results"]}
            preflight_status = "OBSERVED_NOT_QUALIFIED"
        except (OSError, ValueError, TypeError, KeyError, AttributeError, RuntimeError) as exc:
            found = {}
            preflight_status = "ERROR"
            report["oss_preflight_error_type"] = type(exc).__name__
        requests = [
            {"id": item["id"], "kind": "python_distribution",
             "name": item["distribution"]}
            for item in selected_packages
        ] + [
            {"id": item["id"], "kind": "path_executable",
             "name": item["binary"]}
            for item in selected_binaries
        ]
        report["oss_local_preflight"] = {
            "status": preflight_status, "network_used": False,
            "tools": [
                {"id": item["id"], "kind": item["kind"], "distribution": item["name"],
                 "available": bool(found.get((item["kind"], item["name"].casefold()), {}).get("available")),
                 "version_claim": found.get((item["kind"], item["name"].casefold()), {}).get("version"),
                 "license_verified": False, "execution_verified": False}
                for item in requests
            ],
        }
    else:
        report["oss_local_preflight"] = {
            "status": "NOT_APPLICABLE", "tools": [], "network_used": False}
    report["oss_selection"]["local_preflight"] = report["oss_local_preflight"]
    requested = bool(getattr(args, "run_oss", False) or (
        args.agent_action == "check" and args.run_tests
        and not getattr(args, "no_oss", False)))
    if getattr(args, "no_oss", False):
        report["oss_advisory"] = {
            "status": "NOT_RUN", "reason": "Disabled by --no-oss",
            "phase_certified": False,
        }
    elif requested:
        if args.agent_action != "check" or report.get("status") in {"BLOCKED", "FAIL"}:
            report["oss_advisory"] = {
                "status": "NOT_RUN",
                "reason": "Only an unblocked agent check may run OSS",
                "phase_certified": False,
            }
        else:
            dispatch = select_eligible_diagnostics(root, args.paths)
            report["oss_dispatch"] = dispatch
            if not dispatch["files"]:
                report["oss_advisory"] = {
                    "status": "NOT_APPLICABLE",
                    "reason": "No scoped Python or GitHub Actions source eligible",
                    "phase_certified": False,
                }
            else:
                # Keep a separate small budget for external diagnostics. Running
                # Doctor's targeted tests remains the existing check owner's job.
                budget = (min(args.timeout_seconds, 60)
                          if getattr(args, "run_oss", False)
                          else min(20, max(1, args.timeout_seconds // 4)))
                try:
                    report["oss_advisory"] = route_oss(
                        root, dispatch["files"], run=True,
                        timeout_seconds=budget)
                except ValueError as exc:
                    report["oss_advisory"] = {
                        "status": "NOT_APPLICABLE",
                        "reason": str(exc),
                        "phase_certified": False,
                    }
            if dispatch["truncated_count"]:
                report["oss_advisory"]["scope_incomplete"] = True
                report["oss_advisory"]["reason"] = (
                    "Only the first 16 eligible files were scanned; review remainder")
    elif args.agent_action == "check":
        report["oss_advisory"] = {
            "status": "NOT_RUN",
            "reason": "Use --run-tests for automatic approved OSS checks or --run-oss",
            "phase_certified": False,
        }
    from tools.atlas_doctor_lib.oss_intelligence import ai_tool_workflow
    report["ai_tool_workflow"] = ai_tool_workflow(
        args.agent_action, report, report["oss_selection"],
        advisory=report.get("oss_advisory"),
        dispatch=report.get("oss_dispatch"),
    )
    if startup:
        _attach_startup_preflight(root, args, report, start_state)
    return report


def _attach_startup_preflight(root: Path, args, report: dict[str, Any],
                              start_state: dict[str, Any]) -> None:
    from tools import ai_context, agent_task_profiles
    from tools.atlas_doctor_lib.agent_protocol import reading_delta, rule_reading_bundle

    errors = []
    try:
        context = ai_context.startup_context(root, head=start_state["head"])
    except (OSError, ValueError, RuntimeError) as exc:
        context = {"status": "BLOCKED", "index_current": False,
                   "error_type": type(exc).__name__}
    try:
        card = agent_task_profiles.select_work_card(
            task_type=agent_task_profiles.infer_task_type(
                args.paths, structural=args.structural),
            requested_quality=getattr(args, "quality", None),
            config=agent_task_profiles.load_config(root / ".ai/task_profiles.json"))
    except (agent_task_profiles.TaskProfileError, OSError, ValueError, TypeError, KeyError) as exc:
        card = None
        errors.append("WORK_CARD:" + type(exc).__name__)
    if not context["index_current"]:
        errors.append("CONTEXT_INDEX_STALE_OR_UNAVAILABLE")
    state = git_state(root)
    if (start_state != state or report.get("exact_sha") != state["head"]
            or report.get("worktree") != {"dirty": state["dirty"], "dirty_digest": state["dirty_digest"]}):
        errors.append("GIT_CONTEXT_CHANGED_OR_UNBOUND")
    preflight = {
        "status": "REVIEW" if errors else "PASS",
        "doctor_status": report.get("status"), "branch": state["branch"],
        "context": context, "work_card": card, "errors": errors,
        "quality_routing_independent": True,
        "remote_pr_drift": "VERIFY_SEPARATELY",
    }
    report["startup_preflight"] = preflight
    receipt = report.get("rule_receipt")
    retained = None
    if receipt and report.get("status") == "READY" and not errors:
        if getattr(args, "received_rules", None):
            try:
                retained = json.loads(args.received_rules.read_text(encoding="utf-8-sig"))
            except (OSError, ValueError, UnicodeError):
                retained = None
            preflight["reading_delta"] = reading_delta(receipt, retained)
        if getattr(args, "include_rules", False):
            try:
                report["reading_bundle"] = rule_reading_bundle(root, report, retained)
            except (OSError, UnicodeError, RuntimeError, ValueError, KeyError) as exc:
                errors.append("RULE_BUNDLE:" + type(exc).__name__)
                preflight["status"] = "REVIEW"
                preflight.pop("reading_delta", None)
    if errors and report.get("status") == "READY":
        if receipt and "reading_route" in receipt:
            route = receipt["reading_route"]
            receipt["reading_route"] = {**route, "status": "FULL",
                "reason": "Grouped startup is invalid; replan before editing.",
                "before_edit_characters": route["full_characters"],
                "before_edit_utf8_bytes": route["full_utf8_bytes"],
                "partial_documents": {}}
        report["status"] = "REVIEW"
        report["exit_code"] = 1
        report["next_actions"] = ["Resolve startup_preflight errors before editing."]
        report["ai_tool_workflow"]["doctor_status"] = "REVIEW"
        report["ai_tool_workflow"]["doctor_exit_code"] = 1


def command_file_audit(root: Path, args) -> dict[str, Any]:
    from tools.atlas_doctor_lib.integrated_investigation import investigate_files
    report = investigate_files(root, args.paths, trace_path=args.trace,
                               cost_reports=args.cost_report,
                               graph_ui=args.graph_ui)
    if not args.json:
        print(f"Doctor/Graphify investigation: {report['status']}")
        print(f"Sources: {len(report['paths'])} | Graphify: "
              f"{report.get('graphify', {}).get('status', 'NOT_RUN')}")
        print(f"Tests suggérés : {len(report.get('canonical_test_intelligence', {}).get('recommended_tests', []))}, exécutés : zéro")
        if args.graph_ui:
            print("Vue Graphify : " + str(report.get("graphify_interactive_view", {}).get("path",
                                            report.get("graphify_interactive_view", {}).get("status", "UNAVAILABLE"))))
        print("No graph rebuild, test, benchmark, deletion or certification.")
    return report


def command_source_impact(root: Path, args) -> dict[str, Any]:
    from tools.atlas_doctor_lib.source_impact import source_reverse_impact
    result = source_reverse_impact(root, args.paths, depth=args.depth)
    if not args.json:
        print(f"Doctor source-impact: {result['status']} | "
              f"{len(result.get('consumer_files', []))} consumers")
        print("Source-confirmed imports, not proof of complete runtime coverage.")
    return result


def command_refactor_preview(root: Path, args) -> dict[str, Any]:
    from tools.atlas_doctor_lib.refactor_simulation import simulate_refactor
    result = simulate_refactor(root, args.paths, action=args.action,
                               replacement=args.to, depth=args.depth,
                               trace_path=getattr(args, "trace", None))
    if not args.json:
        print(f"Doctor refactor preview: {result['status']}")
        print(f"Consumer files: {len(result.get('consumer_files', []))} | no edits or tests executed")
        print(result.get("reason", ""))
    return result


def command_dev_event(root: Path, args) -> dict[str, Any]:
    from tools.atlas_doctor_lib.dev_events import dev_event
    result = dev_event(root, args.event, paths=args.paths, base_ref=args.base_ref)
    if not args.json:
        print(f"Doctor development event: {result['status']} ({result['changed_count']} files)")
        print(f"Selected test modules (not executed): {len(result['recommended_tests'])}")
    return result


def command_dev_check(root: Path, args) -> dict[str, Any]:
    from tools.atlas_doctor_lib.development_preflight import development_preflight
    result = development_preflight(
        root, base_ref=args.base_ref, run_tests=args.run_tests,
        max_tests=args.max_tests, timeout_seconds=args.timeout_seconds)
    if not args.json:
        print(f"Doctor development check: {result['status']}")
        print(f"Changed: {result.get('changed_count', 0)} | "
              f"Focused tests: {result.get('targeted_test_execution', {}).get('status', 'NOT_RUN')}")
        print("Not an Atlas Integrity, merge, RAM or preload certification.")
    return result


def command_graph_live(root: Path, args) -> dict[str, Any]:
    from tools.atlas_doctor_lib.live_graph import change_snapshot, serve_graph_live
    if args.once:
        import json
        from tools.atlas_doctor_lib.architecture import graph_status
        graph = graph_status(root)
        if graph.get("status") not in {"PASS", "STALE"}:
            result = {"status": "BLOCKED", "reason": graph.get("reason")}
        else:
            data = json.loads(Path(graph["graph"]).read_text(encoding="utf-8"))
            result = change_snapshot(root, data.get("built_at_commit"))
            result["graph_validation"] = graph["status"]
        if not args.json:
            print(f"Doctor Graphify LIVE status: {result['status']}")
        return result
    return serve_graph_live(root, port=args.port, open_browser=args.open)


def command_graph_ui(root: Path, args) -> dict[str, Any]:
    from tools.atlas_doctor_lib.doctor_graph_ui import export_interactive_graph
    payload = export_interactive_graph(root, trace_path=args.trace,
                                       baseline_path=getattr(args, "baseline_graph", None),
                                       save_snapshot=getattr(args, "save_snapshot", False),
                                       ide_links=getattr(args, "ide_links", False),
                                       extra_trace_paths=getattr(args, "extra_trace", None),
                                       scenario_trend_paths=getattr(args, "scenario_trend", None),
                                       inspect_files=getattr(args, "inspect_file", None))
    if payload.get("status") == "PASS" and args.open:
        import webbrowser
        webbrowser.open(Path(payload["path"]).as_uri())
    if not args.json:
        print(f"Doctor interactive Graphify: {payload['status']}")
        print(payload.get("path", payload.get("reason", "")))
    return payload


UI_SCENARIOS = {
    "qt": "tools.atlas_doctor_lib.qt_smoke_scenario",
    "equipment": "tools.atlas_doctor_lib.app_ui_smoke_scenario",
    "encyclopedia": "tools.atlas_doctor_lib.encyclopedia_deferred_smoke",
    "webengine": "tools.atlas_doctor_lib.webengine_lifecycle_scenario",
}


def command_ui(root: Path, args) -> dict[str, Any]:
    from tools.atlas_doctor_lib.doctor_ui import DEFAULT_SCENARIOS, run_ui

    payload = run_ui(root, scenarios=args.select or DEFAULT_SCENARIOS,
                     mode=args.mode, repeats=args.repeats, timeout=args.timeout)
    if not args.json:
        print(f"Doctor UI: {payload['status']} · {payload['session_path']}")
    return payload


def command_capture_ui(root: Path, args) -> dict[str, Any]:
    """Manually run one vetted offscreen Qt scenario; no normal app hooks."""
    if os.environ.get("QT_QPA_PLATFORM", "").lower() != "offscreen":
        return {"status": "BLOCKED",
                "reason": "Set QT_QPA_PLATFORM=offscreen before explicitly running Qt UI capture.",
                "tests_executed": False, "benchmarks_executed": False}
    from tools.atlas_doctor_lib.runtime_observation import run_traced_module
    module = UI_SCENARIOS[args.scenario]
    output = root / ".ai/runtime/atlas_doctor/traces" / (
        "atlas_ui_" + args.scenario + ".json"
    )
    result = run_traced_module(root, module, output, max_events=args.max_events)
    if not args.json:
        print(f"Doctor UI capture: {args.scenario} · {result['status']} · "
              f"{result['events_captured']} events")
        print(f"Trace: {output}")
    return {"status": result["status"], "scenario": args.scenario,
            "scenario_module": module, "trace_path": str(output),
            "events_captured": result["events_captured"],
            "truncated": result["truncated"],
            "benchmarks_executed": False, "normal_app_instrumented": False}


def command_runtime_trace(root: Path, args) -> dict[str, Any]:
    from tools.atlas_doctor_lib.runtime_observation import run_traced_module
    target = root / ".ai/runtime/atlas_doctor/traces" / (args.module.replace(".", "_") + ".json")
    payload = run_traced_module(root, args.module, target, max_events=args.max_events)
    if not args.json:
        print(f"Doctor runtime trace: {payload['status']} | {payload['events_captured']} events")
        print(f"Trace output: {target}")
    return {"status": payload["status"], "events_captured": payload["events_captured"],
            "truncated": payload["truncated"], "trace_path": str(target)}


def command_code_inspect(root: Path, args) -> dict[str, Any]:
    from tools.atlas_doctor_lib.deep_intelligence import inspect_code
    from tools import atlas_integrity
    paths = list(args.paths)
    if args.base_ref:
        paths.extend(atlas_integrity.changed_files(root, args.base_ref))
    paths = sorted({p for p in paths if p.endswith(".py") and (root / p).is_file()})
    payload = inspect_code(root, paths=paths, entrypoints=args.entrypoint,
                           baseline=args.baseline, trace_path=args.trace)
    if not args.json:
        summary = payload.get("source") or {}
        print(f"Doctor code-inspect: {payload['status']} | {len(summary.get('paths_inspected', []))} Python files")
        print(f"Exact duplicates: {(summary.get('counts') or {}).get('duplicate_groups', 0)} | "
              f"Near-duplicate review: {(summary.get('counts') or {}).get('near_duplicate_groups', 0)} | "
              f"Silent error candidates: {(summary.get('counts') or {}).get('silent_exceptions', 0)}")
        print("No tests executed; Graphify is never rebuilt implicitly.")
    return payload



def command_full_scope(root: Path, args) -> dict[str, Any]:
    """Full static inventory + Unity triage; no runtime/visual certification."""
    from tools.atlas_doctor_lib.full_scope import (
        audit_full_scope, write_full_scope_report,
    )
    if getattr(args, 'links_all', False) and (not args.with_links or not args.output):
        return {"status": "BLOCKED", "reason": "--links-all requires --with-links and --output under artifacts/"}
    result = audit_full_scope(root, expected_sha=args.expected_sha,
                              with_graph=args.with_graph, with_json=args.with_json,
                              with_links=args.with_links, links_offset=getattr(args, "links_offset", 0),
                              links_all=getattr(args, "links_all", False))
    if args.output:
        try:
            path = write_full_scope_report(root, args.output, result)
            result["report_path"] = str(path)
        except (OSError, ValueError) as exc:
            result["status"] = "BLOCKED"
            result["output_error"] = str(exc)
    if not args.json:
        coverage = result.get("source_coverage") or {}
        style = result.get("unity_style") or {}
        print(
            f"Doctor full-scope: {result['status']} | "
            f"{coverage.get('inspected', 0)}/{coverage.get('total', 0)} fichiers Python "
            f"| {coverage.get('functions_inspected', 0)} fonctions"
        )
        print(
            f"Unity style: {style.get('status', 'NOT_RUN')} "
            f"| {style.get('candidate_count', 0)} anomalies candidates "
            "| rendu Windows natif NOT_RUN"
        )
        print("Analyse statique seulement; aucune certification UI ou runtime implicite.")
    return result


def command_graph_compare(root: Path, args) -> dict[str, Any]:
    from tools.atlas_doctor_lib.architecture import graph_status
    from tools.atlas_doctor_lib.graph_intelligence import compare_graphs
    evidence = graph_status(root)
    if evidence.get("status") != "PASS":
        return {"status": "BLOCKED", "reason": evidence.get("reason", "Current graph required."),
                "rebuild_command": "python -m tools.atlas_doctor graph --rebuild"}
    try:
        baseline = json.loads(Path(args.baseline).read_text(encoding="utf-8"))
        candidate = json.loads(Path(evidence["graph"]).read_text(encoding="utf-8"))
        result = compare_graphs(baseline, candidate)
        if result["candidate_sha"] != evidence["git"]["head"]:
            raise ValueError("Candidate graph SHA differs from current checkout.")
    except (OSError, UnicodeError, ValueError, KeyError, TypeError) as exc:
        return {"status": "BLOCKED", "reason": str(exc)}
    if not args.json:
        print(f"Graphify {result['baseline_sha']} -> {result['candidate_sha']}")
        print(f"Nouveaux orphelins : {len(result['new_orphan_symbols'])} | nouveaux cycles : {len(result['new_candidate_import_cycles'])}")
        print("Les différences structurelles sont des pistes, pas des défauts confirmés.")
    return result


def command_scenario_diff(root: Path, args) -> dict[str, Any]:
    from tools.atlas_doctor_lib.trace_regressions import load_historical_scenario_diff
    result = load_historical_scenario_diff(root, args.before, args.after)
    if not args.json:
        print(f"Doctor scenario-diff: {result['status']} | "
              f"{result.get('lost_total', 0)} previously seen edges not observed now")
        print("Observation changes are not confirmed functional regressions; no tests run.")
    return result


def command_scenario_trend(root: Path, args) -> dict[str, Any]:
    from tools.atlas_doctor_lib.scenario_trends import load_scenario_trend
    result = load_scenario_trend(root, args.trace)
    if not args.json:
        print(f"Doctor scenario-trend: {result['status']} | "
              f"{result.get('repeated_absence_candidates', 0)} repeated absences")
        print("Historical scenario observations only; no tests or benchmarks run.")
    return result


def command_scenario_coverage(root: Path, args) -> dict[str, Any]:
    from tools.atlas_doctor_lib.scenario_coverage import load_scenario_coverage
    result = load_scenario_coverage(root, args.trace,
                                    required_files=args.require_file,
                                    required_symbols=args.require_symbol)
    if not args.json:
        print(f"Doctor scenario coverage: {result['status']} | "
              f"{result['traces_checked']} traces | "
              f"{result['observed_python_files_count']} Python files observed")
        if result["unobserved_required_files"]:
            print("Not observed in supplied scenarios (NOT proof of dead code): "
                  + ", ".join(result["unobserved_required_files"]))
        if result["unobserved_required_symbols"]:
            print("Symbols not observed entering (NOT proof of dead code): "
                  + ", ".join(result["unobserved_required_symbols"][:12]))
        print("No scenarios, tests, benchmarks or graph rebuild executed.")
    return result


def command_test_costs(root: Path, args) -> dict[str, Any]:
    from tools.atlas_doctor_lib.test_intelligence import test_cost_report
    result = test_cost_report(root, args.report)
    if not args.json:
        print(f"Doctor test-costs: {result['status']} | {len(result['reports'])} existing reports")
        for group in result["groups"][:20]:
            print(f"{group['group']}: median {group['median_seconds']}s ({group['samples']} samples)")
        print("No tests, benchmarks or graph rebuild executed.")
    return result


def command_ponytail(root: Path, args) -> dict[str, Any]:
    payload = evaluate_ponytail(root, base_ref=args.base_ref, required=True)
    if not args.json:
        summary = payload.get('summary') or {}
        print(f"Ponytail : {payload.get('status', 'N/A')} | Base : {payload.get('base_ref', 'N/A')}")
        print(
            f"Findings : {summary.get('findings_total', 0)} | "
            f"Fichiers : {summary.get('changed_files', 0)} | "
            f"Ajouts : {summary.get('added_lines', 0)} lignes"
        )
        for item in payload.get('findings', []):
            line = f":{item['line']}" if item.get('line') else ''
            print(f"[{item['severity']}] {item['rule']} - {item['path']}{line} - {item['title']}")
        graph = payload.get('graph_evidence') or {}
        print(f"Graphify evidence : {graph.get('status', 'N/A')}")
    return payload


def menu_diagnostics(root: Path) -> dict[str, Any]:
    # Asking first avoids a full-repository AST pass just to open a menu.
    choice = input(
        "D : precontrole des changements (rapide) | "
        "A : audit avec gate CRITICAL (long) | "
        "P : problemes | T : Ponytail | Entree : scan AST complet\n"
    ).strip().casefold()
    if choice == "d":
        base = input("Reference Git [HEAD pour changements non commites] : ").strip() or "HEAD"
        run_tests = input("Lancer les seuls tests cibles (o/N) ? ").strip().casefold() in {"o", "oui", "y", "yes"}
        return command_dev_check(root, argparse.Namespace(
            base_ref=base, run_tests=run_tests, max_tests=8,
            timeout_seconds=90, json=False))
    if choice == "a":
        return command_audit(root, argparse.Namespace(force=True, gate="critical", json=False))
    if choice == "p":
        return command_issues(root, argparse.Namespace(severity=None, json=False))
    if choice == "t":
        return command_ponytail(root, argparse.Namespace(base_ref=None, json=False))
    return command_quick(root, argparse.Namespace(json=False))

def menu_graph(root: Path) -> dict[str, Any]:
    payload = command_graph(root, argparse.Namespace(json=False, rebuild=False, install=False, open=False))
    choice = input("R : reconstruire | I : installer Graphify puis generer | A : auditer graphe | O : ouvrir HTML | Entree : retour\n").strip().casefold()
    if choice == "a":
        return command_graph_audit(root, argparse.Namespace(json=False))
    if choice in {"r", "i", "o"}:
        payload = command_graph(root, argparse.Namespace(
            json=False, rebuild=choice == "r", install=choice == "i", open=choice == "o",
        ))
    return payload


def _read_doctor_shared_evidence(root: Path, head: str | None) -> dict[str, Any]:
    """Read specialists' latest common evidence without rewriting their verdicts."""
    filename = root / "artifacts" / "doctor_complete" / "doctor_evidence.json"
    try:
        data = json.loads(filename.read_text(encoding="utf-8"))
    except (OSError, TypeError, ValueError, json.JSONDecodeError):
        return {"status": "NOT_RUN", "reason": "No collected Doctor specialist evidence"}
    if not head or data.get("git_head") != head:
        return {"status": "STALE", "reason": "Evidence does not match audited HEAD",
                "evidence_sha": data.get("git_head")}
    return data


def command_optimization_report(root: Path, args) -> dict[str, Any]:
    from tools.atlas_doctor_lib.optimization_report import generate
    report = generate(root, sha=args.sha, app_report=args.app_report,
                      hub_report=args.hub_report, baseline=args.baseline,
                      guides=args.guides, ci_costs=args.ci_costs, output=args.output)
    if not args.json:
        print(f"Doctor optimization: {report['status']} | {len(report['priority_findings'])} findings")
        print("Measured diagnosis only: no new benchmark or certification is executed.")
    return report


def command_evidence_hub(root: Path, args) -> dict[str, Any]:
    from tools.atlas_doctor_lib.evidence_hub import build_hub
    report = build_hub(root, sha=args.sha, sources=args.source, jobs_json=args.jobs_json,
                       output=args.output)
    if not args.json:
        print(f"Doctor evidence hub: {report['status']} | sources: {len(report['sources'])}")
        print(f"Unverified/missing: {', '.join(report['required_missing_or_bad'])}")
    return report


def command_audit(root: Path, args) -> dict[str, Any]:
    payload = _audit(root, force=args.force, integrity_mode=args.gate)
    payload["specialist_evidence"] = _read_doctor_shared_evidence(
        root, (payload.get("git") or {}).get("head"))
    if not args.json:
        _summary(payload)
        print(f"Snapshot : {root / '.ai/runtime/atlas_doctor/latest_audit.json'}")
    return payload


def command_live(root: Path, args) -> dict[str, Any]:
    _audit(root, force=False, integrity_mode=None)
    payload = inspect_live(
        root,
        sample_seconds=args.sample_seconds,
        trace_io=not args.no_io_trace,
        quiet=args.json,
    )
    if not args.json:
        summary = payload.get('summary') or {}
        print(f"Pic RAM : {summary.get('rss_peak_mb')} MiB | CPU pic : {summary.get('cpu_peak_total_percent')}% | Processus max : {summary.get('max_process_count')}")
        io_trace = payload.get('io_trace') or {}
        io_summary = io_trace.get('summary') or {}
        if io_summary:
            print(f"I/O : {io_summary.get('unique_files', 0)} fichiers | lecture {io_summary.get('read_ms', 0)} ms | JSON {io_summary.get('json_ms', 0)} ms")
    return payload


def command_perf_lab(root: Path, args) -> dict[str, Any]:
    """Doctor is the single public entrypoint for exhaustive guide profiling."""
    from tools.atlas_doctor_lib.exhaustive_performance import run_doctor_lab
    report = run_doctor_lab(
        root, cycles=args.cycles, output=args.output, timeout=args.timeout,
        diagnose_slow_ms=args.diagnose_slow_ms,
        diagnose_guides=tuple(args.diagnose_guide), py_spy=args.py_spy,
        checkpoints=args.checkpoints, profile_startup=args.profile_startup,
        profile_imports=args.profile_imports,
    )
    if not args.json:
        summary = report.get("summary", {})
        print(f"Doctor Performance Lab: {report['status']} "
              f"| guides {report.get('atlas_guides', 0)} "
              f"| mesures {report.get('measured_routes', 0)}/{report.get('expected_routes', 0)}")
        print(f"Open P50/P95/P99: {summary.get('open_p50_ms')} / "
              f"{summary.get('open_p95_ms')} / {summary.get('open_p99_ms')} ms")
        print(f"Qt delays >= 250 ms: {summary.get('freeze_count_250ms')}")
        candidates = report.get("bottleneck_candidates") or []
        for item in candidates[:8]:
            print(f"Diagnostic suspect [{item.get('kind')}]: "
                  f"{item.get('location')} · {item.get('cost_ms')} ms "
                  f"({item.get('evidence')})")
        if candidates:
            print("Observation ≠ causalité ; profils natifs Windows à confirmer.")
        for module in (report.get("startup_import_costs") or [])[:10]:
            print(f"Startup import: {module.get('module')} "
                  f"self={module.get('self_ms')} ms "
                  f"cumulative={module.get('cumulative_ms')} ms")
        for fn in (report.get("startup_cpu_functions") or [])[:10]:
            print(f"Startup CPU: {fn.get('file')}:{fn.get('line')} "
                  f"{fn.get('function')} {fn.get('cumulative_cpu_ms')} ms")
        for failure in report.get("failures", [])[:20]:
            print(f"FAIL guide {failure.get('guide_id')} cycle {failure.get('cycle')}: "
                  f"{failure.get('error')}")
        for reason in report.get("blocking_reasons", []):
            print(f"Doctor BLOCKED: {reason}")
    return report


def command_perf(root: Path, args) -> dict[str, Any]:
    if getattr(args, 'app', False):
        if args.deep or args.files_only or args.cycles not in (1, 2, 3, 5, 10):
            return {"status": "BLOCKED", "reason": "Incompatible Doctor app benchmark options"}
        if args.parallel_instances == 8:
            if args.one_core or args.idle_seconds or args.cycles != 1 or getattr(args, 'ram_forensics', False):
                return {"status": "BLOCKED", "reason": "Eight-Atlas scenario requires cycles=1, no idle/one-core"}
            from tools.atlas_doctor_lib.parallel_app import run_eight
            report = run_eight(root, output=root / args.output, max_seconds=args.max_seconds)
            if not args.json:
                print(f"Doctor eight Atlas processes: {report['status']} "
                      f"| {len(report.get('instances', []))}/8 actual processes")
            return report
        from tools.doctor_quick_app_probe import run as run_app_benchmark
        # Preserve the historical exact kwargs for all normal Doctor callers:
        # RAM forensics is an opt-in mode, never a changed default contract.
        forensic_options = (
            {'ram_forensics': True} if getattr(args, 'ram_forensics', False) else {}
        )
        report = run_app_benchmark(
            output=root / args.output, timeout=args.timeout,
            max_seconds=args.max_seconds, cycles=args.cycles,
            idle_seconds=args.idle_seconds, one_core=args.one_core,
            **forensic_options,
        )
        if not args.json:
            print(f"Doctor App Benchmark: {report['status']} "
                  f"| parcours {report.get('measured_routes')}/{report.get('planned_samples')}"
                  f" | preload {report.get('preload_status')}"
                  f" | idle {report.get('idle_seconds_requested')}s")
        return report
    if (getattr(args, 'one_core', False) or getattr(args, 'idle_seconds', 0.0)
            or getattr(args, 'parallel_instances', 1) != 1
            or getattr(args, 'ram_forensics', False)):
        return {"status": "BLOCKED", "reason": "App-only performance flags require Doctor perf --app"}
    if getattr(args, 'deep', False):
        return command_perf_lab(root, args)
    _audit(root, force=False, integrity_mode=None)
    payload = run_performance(root, include_runtime=not args.files_only)
    if not args.json:
        profile = payload.get('file_profile') or {}
        print(f"Fichiers mesures : {profile.get('files_measured', 0)}")
        print(f"Lecture cumulee : {profile.get('total_read_ms', 0)} ms | JSON parse : {profile.get('total_json_parse_ms', 0)} ms")
        runtime = payload.get('runtime') or {}
        if runtime:
            print(f"Benchmark runtime : {runtime.get('status', 'N/A')} ({runtime.get('duration_ms', 0)} ms)")
    return payload


def command_compare(root: Path, args) -> dict[str, Any]:
    audit_comparison = compare_runs(load_json(root, 'latest_audit'), load_json(root, 'previous_audit'))
    perf_comparison = compare_performance(load_json(root, 'latest_perf'), load_json(root, 'previous_perf'))
    payload = {'audit': audit_comparison, 'performance': perf_comparison}
    if not args.json:
        print(
            f"Audit - nouveaux : {len(audit_comparison.get('new_issues', []))} | "
            f"corriges : {len(audit_comparison.get('fixed_issues', []))} | "
            f"inchanges : {audit_comparison.get('unchanged_count', 0)}"
        )
        regressions = perf_comparison.get('regressions_15pct', [])
        improvements = perf_comparison.get('improvements_15pct', [])
        print(f"Perf - regressions >=15% : {len(regressions)} | ameliorations >=15% : {len(improvements)}")
        for row in regressions[:10]:
            print(f"  WARN {row['metric']}: {row['previous']} -> {row['current']} ({row['delta_percent']}%)")
    return payload


def command_issues(root: Path, args) -> dict[str, Any]:
    audit = _audit(root, force=False, integrity_mode=None)
    issues = audit.get('issues', [])
    if args.severity:
        allowed = {item.upper() for item in args.severity}
        issues = [item for item in issues if item.get('severity') in allowed]
    payload = {'count': len(issues), 'issues': issues}
    if not args.json:
        for item in issues:
            line = f":{item['line']}" if item.get('line') else ''
            print(f"[{item['severity']}] {item['rule']} - {item['path']}{line} - {item['title']} ({item['confidence']})")
    return payload


def command_verify(root: Path, args) -> dict[str, Any]:
    if getattr(args, "paths", None):
        if getattr(args, "gate", None):
            raise ValueError("--gate belongs to legacy verify; use --soft/--medium/--hard with paths.")
        from tools.agent import verify_payload, _verification_summary
        payload = verify_payload(root, args.paths, level=args.level, structural=args.structural,
                                 base_ref=args.base_ref or "HEAD", rebuild_graph=args.rebuild_graph,
                                 baseline_name=getattr(args, "baseline", None),
                                 save_baseline=getattr(args, "save_baseline", None))
        if not args.json:
            _verification_summary(payload)
        return payload
    if getattr(args, "baseline", None) or getattr(args, "save_baseline", None):
        raise ValueError("Named baselines require targeted verify paths.")
    before = load_json(root, 'latest_audit')
    explicit_base = getattr(args, 'base_ref', None)
    baseline_head = ((before or {}).get('git') or {}).get('head')
    base_ref = explicit_base or baseline_head or 'HEAD'
    current = run_audit(root, integrity_mode=getattr(args, 'gate', None) or 'critical', base_ref=base_ref)
    comparison = compare_runs(current, before)
    integrity = current.get('integrity') or {}
    summary = current.get('summary') or {}
    if summary.get('verdict') == 'FAIL' or integrity.get('status') == 'FAIL':
        status = 'FAIL'
    elif (integrity.get('status') != 'PASS' or summary.get('verdict') != 'PASS'
          or comparison.get('status') != 'PASS'):
        status = 'REVIEW'
    else:
        status = 'PASS'
    blockers = (integrity.get('report') or {}).get('blockers') or []
    reason = ', '.join(str(item) for item in blockers) or integrity.get('reason')
    if not reason and status == 'REVIEW':
        reason = comparison.get('reason') or 'Audit findings require review; no regression cause is inferred.'
    if not reason and status == 'FAIL':
        reason = 'Audit failed; inspect the recorded evidence.'
    payload = {
        'schema_version': 1, 'kind': 'verification', 'status': status,
        'base_ref': base_ref, 'audit': summary, 'integrity': integrity,
        'timings_ms': current.get('timings_ms', {}),
        'comparison': comparison, 'primary_cause': reason,
        'reproduction_command': integrity.get('command'),
        'next_action': 'Inspect the recorded blockers and reproduction command.' if status != 'PASS' else None,
    }
    if not args.json:
        print(f"Verification : {status} | Base : {base_ref}")
        if reason:
            print(reason)
        print(f"Nouveaux : {len(comparison.get('new_issues', []))} | Corriges : {len(comparison.get('fixed_issues', []))}")
        _summary(current)
    return payload


def command_report(root: Path, args) -> dict[str, Any]:
    audit = _audit(root, force=False, integrity_mode=None)
    payload = build_ai_report(root)
    payload["specialist_evidence"] = _read_doctor_shared_evidence(
        root, (audit.get("git") or {}).get("head"))
    if not args.json:
        print(f"Rapport IA : {root / '.ai/runtime/atlas_doctor/latest_report.json'}")
    return payload


def command_clean(root: Path, args) -> dict[str, Any]:
    path = runtime_dir(root)
    removed = 0
    for child in list(path.iterdir()):
        if child.is_file():
            child.unlink(missing_ok=True)
            removed += 1
        elif child.is_dir():
            shutil.rmtree(child)
            removed += 1
    payload = {'status': 'PASS', 'removed_entries': removed, 'path': str(path)}
    if not args.json:
        print(f'{removed} entree(s) temporaire(s) supprimee(s).')
    return payload


def command_all(root: Path, args) -> dict[str, Any]:
    audit = run_audit(root, integrity_mode='full')
    ponytail = evaluate_ponytail(root, required=True)
    perf = run_performance(root, include_runtime=True)
    report = build_ai_report(root)
    payload = {
        'audit': audit.get('summary'),
        'ponytail': ponytail,
        'performance_status': (perf.get('runtime') or {}).get('status'),
        'specialist_evidence': _read_doctor_shared_evidence(
            root, (audit.get('git') or {}).get('head')),
        'report': report,
    }
    if not args.json:
        _summary(audit)
        print(f"Ponytail : {ponytail.get('status', 'N/A')}")
        print(f"Performance runtime : {payload['performance_status']}")
        print(f"Rapport : {root / '.ai/runtime/atlas_doctor/latest_report.json'}")
    return payload


def command_oss(root: Path, args) -> dict[str, Any]:
    """Run safe, opt-in third-party diagnostics without changing Doctor gates."""
    from tools.atlas_doctor_lib.oss_router import (
        route_oss, qualify_live, trial_imagehash, trial_fonttools,
    )
    try:
        asset_trial = bool(getattr(args, "asset_trial", False))
        font_trial = bool(getattr(args, "font_trial", False))
        if (int(asset_trial) + int(font_trial)
                + int(bool(args.run)) + int(bool(args.verify_live)) > 1):
            raise ValueError("Select exactly one opt-in OSS diagnostic mode")
        if asset_trial:
            payload = trial_imagehash(root, args.paths)
        elif font_trial:
            payload = trial_fonttools(root, args.paths)
        elif args.verify_live:
            payload = qualify_live(root, args.paths,
                                   timeout_seconds=args.timeout_seconds)
        else:
            payload = route_oss(root, args.paths, run=args.run,
                                timeout_seconds=args.timeout_seconds)
    except ValueError as exc:
        payload = {"schema_version": 1, "status": "BLOCKED",
                   "reason": str(exc), "phase_certified": False}
    if not args.json:
        print("Doctor OSS : " + payload.get("status", "BLOCKED"))
        print("Execution : " + ((payload.get("execution") or {}).get("status")
                                 or payload.get("status", "NOT_RUN")))
    return payload


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description='Dofus Atlas Doctor - audit, performance et rapport IA.')
    parser.add_argument('--json', action='store_true', help='Sortie JSON machine-readable.')
    sub = parser.add_subparsers(dest='command')

    sub.add_parser('quick', help='Diagnostic statique rapide; aucun scan Graphify ni gate.')
    oss = sub.add_parser("oss", help="Routage OSS consultatif, opt-in, sans installation.")
    oss.add_argument("paths", nargs="+", help="Fichiers Python ou workflows explicites.")
    oss.add_argument("--run", action="store_true",
                     help="Exécuter Ruff/zizmor déjà installés, sans mutation.")
    oss.add_argument("--verify-live", action="store_true",
                     help="Attester l'exécution réelle locale des deux outils et l'intégrité des fichiers.")
    oss.add_argument("--asset-trial", action="store_true",
                     help="Essai ImageHash manuel sur images explicites; jamais de suppression.")
    oss.add_argument("--font-trial", action="store_true",
                     help="Essai fontTools manuel sur TTF/OTF explicites; aucune mutation.")
    oss.add_argument("--timeout-seconds", type=int, default=20,
                     help="Limite d'exécution de Ruff (1 à 60 secondes).")
    ci_plan = sub.add_parser('ci', help='Plan CI GitHub exact-SHA sans Qt ni execution de tests.')
    ci_plan.add_argument('--base-ref', required=True)
    ci_plan.add_argument('--expected-sha', required=True)
    ci_plan.add_argument('--event', choices=('pull_request', 'push', 'workflow_dispatch'), default='pull_request')
    ci_plan.add_argument('--output', type=Path, default=Path('artifacts/doctor_ci/plan.json'))
    ci_plan.add_argument('--github-output', type=Path)
    capabilities = sub.add_parser(
        'capabilities', help='Inventaire et preuves locales des 18 capacites.')
    evidence_mode = capabilities.add_mutually_exclusive_group()
    evidence_mode.add_argument('--run-tests', action='store_true',
                               help='Executer les 18 temoins positifs et 18 controles negatifs une seule fois.')
    evidence_mode.add_argument('--evidence', type=Path,
                               help='Verifier une preuve JSON existante sans test.')
    capabilities.add_argument('--output', type=Path,
                              default=Path('artifacts/doctor_capabilities/evidence.json'))
    capabilities.add_argument('--timeout', type=int, default=300)
    agent = sub.add_parser('agent', help='Protocole JSON compact pour agents IA.')
    agent.add_argument('agent_action', choices=('plan', 'check', 'validate', 'explain'))
    agent.add_argument('paths', nargs='*', help='Chemins relatifs du changement.')
    agent.add_argument('--compact', action='store_true',
                       help='Vue de lecture compacte pour agent plan --json; rapport détaillé sans ce flag.')
    agent.add_argument('--startup', action='store_true',
                       help='Group context index, independent work card and Doctor plan.')
    agent.add_argument('--quality', choices=('economy', 'balanced', 'best'))
    agent.add_argument('--received-rules', type=Path,
                       help='Explicit same-active-context retained exact ranges JSON; optional.')
    agent.add_argument('--include-rules', action='store_true',
                       help='Include exact missing BEFORE_EDIT rule text in grouped startup JSON.')
    agent.add_argument('--base-ref', default='HEAD')
    agent.add_argument('--structural', action='store_true')
    agent.add_argument('--level', choices=('SOFT', 'MEDIUM', 'HARD'))
    agent.add_argument('--run-tests', action='store_true', help='Autoriser les tests cibles pour check.')
    agent.add_argument('--run-oss', action='store_true',
                       help='Lancer le diagnostic OSS approuvé pour un check, consultatif uniquement.')
    agent.add_argument('--no-oss', action='store_true',
                       help='Désactiver les diagnostics OSS lors de check --run-tests.')
    agent.add_argument('--max-tests', type=int, choices=range(1, 9), default=8)
    agent.add_argument('--timeout-seconds', type=int, choices=range(10, 181), default=90)
    advisory = sub.add_parser('local-ai', help='Diagnostic IA locale facultatif, sans certification ni modification.')
    advisory.add_argument('evidence', type=Path, help='Enveloppe Doctor ADVISORY_ONLY')
    advisory.add_argument('--model', required=True, help='Nom du modele Ollama local')
    advisory.add_argument('--local-url', default='http://127.0.0.1:11434')
    advisory.add_argument('--timeout', type=float, default=30.0)
    advisory.add_argument('--validate-only', action='store_true')
    ui_advisory = sub.add_parser(
        'local-ai-ui-evidence',
        help='Extraire uniquement les identifiants des eches UI reellement verifies pour Doctor IA.')
    ui_advisory.add_argument('session', type=Path)
    ui_advisory.add_argument('--candidate-sha', required=True)
    ui_advisory.add_argument('--out', type=Path, required=True)
    ui_advisory.add_argument('--affected-path', action='append', default=[])
    sub.add_parser('file-coverage', help='Inventaire Git Python vs fichiers presents dans Graphify.')
    it = sub.add_parser('isolate-triage', help='Investiguer jusqu a 10 fichiers isoles en preservant leurs consommateurs.')
    it.add_argument('--limit', type=int, default=5)
    it.add_argument('--kind', choices=('mixed', 'weak', 'orphan', 'community'), default='mixed')
    it.add_argument('--offset', type=int, default=0)
    it.add_argument('--trace', action='append', type=Path, default=[],
                    help='Trace Doctor exacte-SHA opt-in, max 8, aucune execution.')
    cs = sub.add_parser('consumer-sites', help='Analyser les consommateurs statiques et dynamiques candidats.')
    cs.add_argument('path', help='Fichier Python cible relatif au depot.')
    cert = sub.add_parser('certify', help='Certification adaptative Doctor; aucune dispense FULL.')
    cert.add_argument('--base-ref', required=True, help='SHA ou ref Git de base explicite.')
    cert.add_argument('--expected-sha', default='', help='SHA exact attendu du candidat.')
    cert.add_argument('--run-tests', action='store_true',
                      help='Executer uniquement les tests cibles juges surs.')
    cert.add_argument('--cumulative-base-ref',
                      help='Base Git pour analyse cumulative, sans prétendre prouver une FULL.')
    cert.add_argument('--scenario-report', type=Path,
                      help='Preuve des tests de parcours exact-SHA, sans RAM implicite.')
    cert.add_argument('--memory-report', type=Path,
                      help='Verifier budget de mesures RAM locales, provenance non attestee.')
    cert.add_argument('--prior-passport', type=Path,
                      help='Comparer avec un ancien passeport sans sauter les tests.')
    cert.add_argument('--trace', type=Path, action='append', default=[],
                      help='Trace runtime Doctor existante du HEAD exact (aucun scenario lance).')
    cert.add_argument('--shadow-full-report', type=Path,
                      help='Comparer un ancien rapport FULL exact-SHA sans relancer de tests.')
    ch = sub.add_parser('change-plan', help='Plan diff Git + consommateurs Graphify + tests cibles; aucun test execute.')
    ch.add_argument('--base-ref', required=True, help='Ref Git explicite pour la comparaison.')
    ch.add_argument('--cost-report', type=Path, action='append', default=[],
                    help='Rapport Integrity historique pour ordre conseillé (aucune suite lancée).')
    ga = sub.add_parser('graph-audit', help='Audit Graphify : cycles, communautés, consommateurs, plan et RAM.')
    ga.add_argument('--deep', action='store_true', help='Rechercher les consommateurs dans les sources suivies.')
    ga.add_argument('--offset', type=int, default=0, help='Décalage parmi les candidats faiblement connectés (pages de 30).')
    ga.add_argument('--community-offset', type=int, default=0,
                    help='Décalage parmi les communautés isolées (pages de 30).')
    ga.add_argument('--orphan-offset', type=int, default=0,
                    help='Décalage parmi les nœuds orphelins (pages de 30).')
    ga.add_argument('--cohesion-offset', type=int, default=0,
                    help='Décalage parmi les candidats de cohésion (pages de 30).')
    ga.add_argument('--all-candidates', action='store_true',
                    help='Exporter tous les candidats d’un graphe chargé une fois (résultat JSON potentiellement volumineux).')
    fa = sub.add_parser('file-audit', help='Enquete unifiee Doctor / Graphify, aucune execution de tests.')
    fa.add_argument('paths', nargs='+', help='Un a huit fichiers Python actuels.')
    fa.add_argument('--trace', type=Path, help='Trace existante exacte-SHA sous .ai/runtime (optionnelle).')
    fa.add_argument('--cost-report', type=Path, action='append', default=[],
                    help='Rapports Integrity historiques, uniquement pour le classement.')
    fa.add_argument('--graph-ui', action='store_true',
                    help='Exporter sur demande la vue Graphify focalisee, sans rebuild ni tests.')
    si = sub.add_parser('source-impact', help='Analyse AST inverse du code courant, sans Graphify ni tests.')
    si.add_argument('paths', nargs='+', help='Fichiers Python suivis par Git, au maximum 32.')
    si.add_argument('--depth', type=int, choices=(1, 2), default=2)
    rp = sub.add_parser('refactor-preview', help='Simuler impact et tests requis sans modifier le code.')
    rp.add_argument('paths', nargs='+')
    rp.add_argument('--action', choices=('remove', 'move', 'consolidate'), default='remove')
    rp.add_argument('--to', help='Chemin relatif cible pour move/consolidate.')
    rp.add_argument('--depth', type=int, choices=(1, 2), default=2)
    rp.add_argument('--trace', type=Path, help='Trace runtime .ai/runtime du HEAD exact (optionnelle).')
    sd = sub.add_parser('scenario-diff', help='Comparer deux traces historiques du même scénario sans exécution.')
    sd.add_argument('--before', required=True, type=Path)
    sd.add_argument('--after', required=True, type=Path)
    st = sub.add_parser('scenario-trend', help='Historique de 2 a 8 traces du meme scenario sans execution.')
    st.add_argument('--trace', action='append', type=Path, required=True)
    sc = sub.add_parser('scenario-coverage', help='Comparer les preuves de plusieurs traces exact-SHA, sans exécuter de scénario.')
    sc.add_argument('--trace', action='append', type=Path, required=True,
                    help='Trace Doctor existante dans .ai/runtime, maximum 12.')
    sc.add_argument('--require-file', action='append', default=[],
                    help='Fichier Python à rechercher parmi les traces sans déduire un code mort.')
    sc.add_argument('--require-symbol', action='append', default=[],
                    help='Fonction path.py::qualified_name a retrouver parmi les entrees observees.')
    tc = sub.add_parser('test-costs', help='Coût des groupes réels depuis rapports Atlas Integrity existants; aucun test exécuté.')
    tc.add_argument('--report', action='append', type=Path, required=True,
                    help='Rapport JSON sous .ai/runtime (max 8, plusieurs --report possibles).')
    ev = sub.add_parser('dev-event', help='Analyse evenementielle code: save, pre-commit, push (lecture seule).')
    ev.add_argument('--event', choices=('save', 'pre-commit', 'push'), required=True)
    ev.add_argument('paths', nargs='*')
    ev.add_argument('--base-ref', help='Reference de comparaison explicite pour push.')
    dc = sub.add_parser('dev-check', help='Precontrole Git/AST borne, tests cibles opt-in; jamais un gate de merge.')
    dc.add_argument('--base-ref', required=True, help='Reference Git explicite de comparaison.')
    dc.add_argument('--run-tests', action='store_true', help='Lancer les seuls tests modules selectionnes (budget).')
    dc.add_argument('--max-tests', type=int, default=8, help='Maximum 1..8 modules selectionnes.')
    dc.add_argument('--timeout-seconds', type=int, default=90, help='Budget total pour les tests cibles (10..180s).')
    gl = sub.add_parser('graph-live', help='Suivi Git temps reel dans Graphify Web local, sans rebuilder.')
    gl.add_argument('--port', type=int, default=8765)
    gl.add_argument('--open', action='store_true')
    gl.add_argument('--once', action='store_true', help='Retourner seulement les changements courants.')
    gu = sub.add_parser('graph-ui', help='Exporter Graphify interactif local avec diagnostics Doctor.')
    gu.add_argument('--open', action='store_true', help='Ouvrir le rapport HTML dans le navigateur.')
    gu.add_argument('--ide-links', action='store_true', help='Ajouter des liens VS Code locaux (chemin absolu dans le HTML).')
    gu.add_argument('--trace', type=Path, help='Trace runtime JSON dans .ai/runtime pour enrichir les liens.')
    gu.add_argument('--inspect-file', action='append', default=[],
                    help='Examiner 1 a 8 fichiers representes, consommateurs AST et pistes dynamiques.')
    gu.add_argument('--extra-trace', type=Path, action='append', default=[],
                    help='Ajouter une autre trace complète du même SHA (max 8 au total).')
    gu.add_argument('--baseline-graph', type=Path,
                    help='Comparer un ancien graph.json sous graphify-out (lecture seule).')
    gu.add_argument('--scenario-trend', type=Path, action='append', default=[],
                    help='Historique de 2 a 8 traces du meme scenario, lecture seule.')
    gu.add_argument('--save-snapshot', action='store_true',
                    help='Conserver le graphe actuel dans graphify-out/history/<sha>.json (sans rebuild).')
    capture = sub.add_parser('capture-ui', help='Tracer un vrai scenario Qt offscreen explicitement, sans chargement complet.')
    capture.add_argument('scenario', choices=tuple(UI_SCENARIOS))
    capture.add_argument('--max-events', type=int, default=50000)
    from tools.atlas_doctor_lib.doctor_ui import MODES, SCENARIOS
    ui = sub.add_parser('ui', help='Valider, capturer et inspecter les vrais Guides dans une session Qt isolee.')
    ui.add_argument('scene', choices=('guides',))
    ui.add_argument('--mode', choices=MODES, default='all')
    ui.add_argument('--select', choices=SCENARIOS, action='append',
                    help='Scenario cible, repetable; defaut: les deux Guides et Guide → Quetes.')
    ui.add_argument('--repeats', type=int, choices=range(1, 6), default=2)
    ui.add_argument('--timeout', type=int, choices=range(1, 241), default=240)
    rt = sub.add_parser('runtime-trace', help='Tracer explicitement les appels Python d un module (mode instrumente).')
    rt.add_argument('--module', required=True, help='Module de scenario de test a executer.')
    rt.add_argument('--max-events', type=int, default=5000)
    ci = sub.add_parser('code-inspect', help='Inspecter AST, doublons, accessibilite et gardes architectures, sans tests.')
    ci.add_argument('paths', nargs='*', help='Fichiers Python explicitement cibles.')
    ci.add_argument('--base-ref', help='Inclure les fichiers modifies depuis la reference.')
    ci.add_argument('--entrypoint', action='append', help='Point entree connu (plusieurs possibles).')
    ci.add_argument('--baseline', type=Path, help='Ancien Graphify graph.json pour comparaison.')
    ci.add_argument('--trace', type=Path, help='Trace opt-in .ai/runtime du même commit.')
    full_scope = sub.add_parser(
        'full-scope', help='Inventaire complet des sources Python et triage du style Unity, sans runtime.')
    full_scope.add_argument('--expected-sha', help='Refuser un checkout different de ce SHA Git exact.')
    full_scope.add_argument('--with-graph', action='store_true',
                            help='Inclure tous les candidats du graphe Graphify exact SHA, sans rebuild.')
    full_scope.add_argument('--with-json', action='store_true',
                            help='Parser tous les JSON suivis, sans prétendre certifier leurs relations métier.')
    full_scope.add_argument('--with-links', action='store_true',
                            help='Trier les liens statiques JSON/assets sans suppression ni preuve runtime.')
    full_scope.add_argument('--links-offset', type=int, default=0,
                            help='Page de 40 ressources sans consommateur statique; --with-links requis.')
    full_scope.add_argument('--links-all', action='store_true',
                            help='Exporter tous les fichiers sans lien statique (requiert --with-links --output).')
    full_scope.add_argument('--output', type=Path,
                            help='Ecrire les preuves JSON sous artifacts/ uniquement (opt-in).')
    gc = sub.add_parser('graph-compare', help='Comparer l’ancien graph.json à celui du HEAD actuel.')
    gc.add_argument('--baseline', required=True, type=Path)
    graph = sub.add_parser('graph', help='Architecture Graphify; lecture du graph par defaut.')
    graph.add_argument('--rebuild', action='store_true', help='Generer explicitement le graph AST, clustering et HTML.')
    graph.add_argument('--install', action='store_true', help='Installer explicitement Graphify pinne via uv puis generer.')
    graph.add_argument('--open', action='store_true', help='Ouvrir le HTML du graph courant.')
    graph.add_argument('--impact', nargs='+', help='Consommateurs candidats confirmes par imports; aucune reconstruction implicite.')
    graph.add_argument('--symbol', help='Symbole top-level candidat; precision de liaison a revoir.')
    graph.add_argument('--depth', type=int, choices=(1, 2), default=1)

    ponytail = sub.add_parser('ponytail', help='Evaluer le diff avec la policy Ponytail partagee du depot.')
    ponytail.add_argument('--base-ref', help='Base Git explicite; sinon merge-base origin/main, puis HEAD~1.')

    audit = sub.add_parser('audit')
    audit.add_argument('--force', action='store_true')
    audit.add_argument('--gate', choices=('fast', 'critical', 'full', 'deep'), default='critical')

    live = sub.add_parser('live')
    live.add_argument('--sample-seconds', type=float, default=0.5)
    live.add_argument('--no-io-trace', action='store_true')

    perf = sub.add_parser('perf', help='Doctor Performance Lab, standard ou --deep tous les guides.')
    perf.add_argument('--files-only', action='store_true', help='Ne pas lancer le benchmark Qt runtime.')
    perf.add_argument('--deep', action='store_true',
                      help='Mode exhaustif par guide, sans relancer le bench standard.')
    perf.add_argument('--app', action='store_true',
                      help='Navigation de toutes les routes Atlas, via Doctor, sans second moteur.')
    perf.add_argument('--max-seconds', type=float, default=540.0,
                      help='Budget borné du bench complet des menus.')
    perf.add_argument('--idle-seconds', type=float, default=0.0,
                      help='Observation post-Home; ne prétend pas démontrer une fuite.')
    perf.add_argument('--one-core', action='store_true',
                      help='Affinité effective sur un cœur logique Windows; pas une machine bas de gamme.')
    perf.add_argument('--ram-forensics', action='store_true',
                      help='Python tracemalloc + Private Bytes Windows, opt-in, vitesse non comparable.')
    perf.add_argument('--parallel-instances', type=int, choices=(1, 8), default=1,
                      help='8 vrais processus Atlas CI isolés; jamais 8 comptes DOFUS.')
    perf.add_argument('--cycles', type=int, choices=(1, 2, 3, 5, 10), default=2)
    perf.add_argument('--checkpoints', type=int, choices=(0, 3), default=3,
                      help='Jalons de chaque guide: début/milieu/fin, ou 0.')
    perf.add_argument('--output', type=Path,
                      default=Path('artifacts/atlas_exhaustive/guides.json'))
    perf.add_argument('--timeout', type=float, default=45.0)
    perf.add_argument('--diagnose-slow-ms', type=float, default=1000.0)
    perf.add_argument('--diagnose-guide', action='append', default=[])
    perf.add_argument('--profile-imports', action='store_true',
                      help='Profilage des imports Python du démarrage (intrusif, opt-in).')
    perf.add_argument('--profile-startup', action='store_true',
                      help='Enregistrer les fonctions CPU les plus lentes lors du premier lancement.')
    perf.add_argument('--py-spy', action='store_true',
                      help='Profiler externe optionnel; nécessite installation séparée.')

    sub.add_parser('compare')
    issues = sub.add_parser('issues')
    issues.add_argument('--severity', nargs='*')
    verify = sub.add_parser('verify')
    verify.add_argument('paths', nargs='*', help='Targeted Agent plan / Doctor execution; omit for legacy audit comparison.')
    verify.add_argument('--gate', choices=('fast', 'critical', 'full', 'deep'), help='Legacy verify without paths; default critical.')
    verify.add_argument('--structural', action='store_true')
    verify.add_argument('--rebuild-graph', action='store_true')
    levels = verify.add_mutually_exclusive_group()
    levels.add_argument('--soft', dest='level', action='store_const', const='SOFT')
    levels.add_argument('--medium', dest='level', action='store_const', const='MEDIUM')
    levels.add_argument('--hard', dest='level', action='store_const', const='HARD')
    baselines = verify.add_mutually_exclusive_group()
    baselines.add_argument('--baseline', help='Comparer une baseline nommee et sa base SHA immuable.')
    baselines.add_argument('--save-baseline', help='Enregistrer une baseline avant modification; aucun ecrasement.')
    verify.add_argument('--base-ref', help='Base du changement; sinon HEAD du snapshot precedent, puis HEAD.')
    evidence = sub.add_parser('evidence-hub',
                              help='Rassembler les preuves Doctor/UI/Graphify/CI/Distribution au SHA exact.')
    evidence.add_argument('--sha', required=True)
    evidence.add_argument('--source', action='append', default=[],
                          help='specialist=artifacts/path.json; répétable, jamais un PASS implicite')
    evidence.add_argument('--jobs-json', type=Path,
                          help='Statuts GitHub Actions exacts sous artifacts/')
    evidence.add_argument('--output', type=Path,
                          default=Path('artifacts/doctor_complete/doctor_evidence.json'))
    optimization = sub.add_parser('optimization-report',
                                  help='Rapport d optimisation priorisé, sans relancer le bench.')
    optimization.add_argument('--sha', required=True)
    optimization.add_argument('--app-report', type=Path, required=True)
    optimization.add_argument('--hub-report', type=Path)
    optimization.add_argument('--baseline', type=Path)
    optimization.add_argument('--guides', type=Path)
    optimization.add_argument('--ci-costs', type=Path)
    optimization.add_argument('--output', type=Path,
                              default=Path('artifacts/doctor_complete/optimization.json'))
    sub.add_parser('report')
    sub.add_parser('clean')
    sub.add_parser('all')
    return parser


def menu_verify(root: Path) -> dict[str, Any]:
    import shlex
    paths = shlex.split(input("Chemins relatifs avec / (vide : verification historique) : ").strip())
    if not paths:
        return command_verify(root, argparse.Namespace(json=False))
    return command_verify(root, argparse.Namespace(
        json=False, paths=paths, gate=None, level=None, structural=False,
        base_ref="HEAD", rebuild_graph=False,
    ))


def _read_choice() -> str:
    if os.name == 'nt':
        import msvcrt

        while True:
            choice = msvcrt.getwch()
            if choice in '0123456789':
                print(choice)
                return choice
    return input('Choix : ').strip()


def menu(root: Path) -> int:
    actions = {
        '1': ('Precontrole rapide Git/AST / audit approfondi', lambda: menu_diagnostics(root)),
        '2': ('Inspecteur performances LIVE + I/O', lambda: command_live(root, argparse.Namespace(sample_seconds=0.5, no_io_trace=False, json=False))),
        '3': ('Performance Lab automatise', lambda: command_perf(root, argparse.Namespace(files_only=False, json=False))),
        '4': ('Comparer avec le dernier audit', lambda: command_compare(root, argparse.Namespace(json=False))),
        '5': ('Architecture / Graph', lambda: menu_graph(root)),
        '6': ('Validation ciblee / verifier les corrections', lambda: menu_verify(root)),
        '7': ('Exporter le rapport IA', lambda: command_report(root, argparse.Namespace(json=False))),
        '8': ('Nettoyer les fichiers temporaires Doctor', lambda: command_clean(root, argparse.Namespace(json=False))),
        '9': ('TOUT LANCER', lambda: command_all(root, argparse.Namespace(json=False))),
    }
    while True:
        print('\n=== DOFUS ATLAS - DEV DOCTOR ===')
        for key, (label, _) in actions.items():
            print(f'[{key}] {label}')
        print('[0] Quitter')
        print('Choix : ', end='', flush=True)
        choice = _read_choice()
        if choice == '0':
            return 0
        action = actions.get(choice)
        if not action:
            print('Choix invalide.')
            continue
        print(f'\n--- {action[0]} ---')
        try:
            action[1]()
        except KeyboardInterrupt:
            print('\nOperation interrompue.')
        except Exception as exc:
            print(f'ERREUR: {exc}', file=sys.stderr)


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    raw_argv = list(sys.argv[1:] if argv is None else argv)
    json_requested = '--json' in raw_argv
    raw_argv = [item for item in raw_argv if item != '--json']
    args = parser.parse_args(raw_argv)
    args.json = json_requested
    if args.command == 'agent' and args.compact and not (args.json and args.agent_action == 'plan'):
        parser.error('--compact requires agent plan --json')
    if args.command == 'agent':
        if args.startup and not (args.json and args.agent_action == 'plan'):
            parser.error('--startup requires agent plan --json')
        if (args.quality or args.received_rules or args.include_rules) and not args.startup:
            parser.error('--quality, --received-rules and --include-rules require --startup')
    if args.command == 'local-ai-ui-evidence':
        from tools.atlas_doctor_lib.local_ai_ui import main as ui_evidence_main
        args_for_ui = [str(args.session), '--candidate-sha', args.candidate_sha,
                       '--out', str(args.out)]
        for affected in args.affected_path:
            args_for_ui.extend(['--affected-path', affected])
        return ui_evidence_main(args_for_ui)
    if args.command == 'local-ai':
        # Reuse the isolated, advisory-only adapter: no Doctor verdict is changed.
        from tools.atlas_doctor_lib.local_ai_cli import main as local_ai_main
        advisory_args = [
            str(args.evidence), '--model', args.model,
            '--local-url', args.local_url, '--timeout', str(args.timeout),
        ]
        if args.validate_only:
            advisory_args.append('--validate-only')
        return local_ai_main(advisory_args)
    root = project_root(Path(__file__))
    if not args.command:
        return menu(root)
    from tools.atlas_doctor_lib.ci_orchestrator import command_ci
    handlers = {
        'ci': command_ci,
        'quick': command_quick,
        'capabilities': command_capabilities,
        'oss': command_oss,
        'agent': command_agent,
        'graph': command_graph,
        'graph-audit': command_graph_audit,
        'test-costs': command_test_costs,
        'scenario-coverage': command_scenario_coverage,
        'scenario-diff': command_scenario_diff,
        'scenario-trend': command_scenario_trend,
        'change-plan': command_change_plan,
        'certify': command_certification,
        'file-coverage': command_file_coverage,
        'consumer-sites': command_consumer_sites,
        'isolate-triage': command_isolate_triage,
        'code-inspect': command_code_inspect,
        'full-scope': command_full_scope,
        'runtime-trace': command_runtime_trace,
        'capture-ui': command_capture_ui,
        'ui': command_ui,
        'graph-ui': command_graph_ui,
        'graph-live': command_graph_live,
        'dev-event': command_dev_event,
        'dev-check': command_dev_check,
        'refactor-preview': command_refactor_preview,
        'source-impact': command_source_impact,
        'file-audit': command_file_audit,
        'graph-compare': command_graph_compare,
        'ponytail': command_ponytail,
        'audit': command_audit,
        'live': command_live,
        'perf': command_perf,
        'compare': command_compare,
        'issues': command_issues,
        'verify': command_verify,
        'report': command_report,
        'evidence-hub': command_evidence_hub,
        'optimization-report': command_optimization_report,
        'clean': command_clean,
        'all': command_all,
    }
    payload = handlers[args.command](root, args)
    if args.json:
        if args.command == 'agent' and args.compact:
            from tools.atlas_doctor_lib.agent_protocol import compact_agent_plan
            print(json.dumps(compact_agent_plan(payload), ensure_ascii=False, separators=(',', ':')))
        else:
            _print_json(payload)
    if args.command == 'certify':
        if payload.get('status') == 'BLOCKED' or payload.get('execution', {}).get('status') == 'BLOCKED':
            return 2
        return 1 if payload.get('execution', {}).get('exit_code') not in (None, 0) else 0
    if args.command == 'verify':
        return {'PASS': 0, 'REVIEW': 1, 'FAIL': 2}[payload['status']]
    if args.command == 'ponytail':
        return {'PASS': 0, 'REVIEW': 1, 'FAIL': 2, 'UNAVAILABLE': 2}.get(payload.get('status'), 2)
    if args.command == 'graph':
        if payload.get("status") != "PASS":
            return 1
        # The graph visualization passing does not override a failed Doctor
        # architectural audit (e.g. a source-confirmed app -> tools inversion).
        graph_audit = payload.get("graph_audit") or {}
        return 0 if graph_audit.get("status") in {"PASS", "REVIEW"} else 2
    if args.command == 'capabilities':
        return 2 if payload['status'] == 'BLOCKED' else 0
    if args.command == 'oss':
        if payload.get("status") == "BLOCKED":
            return 2
        if getattr(args, "asset_trial", False) or getattr(args, "font_trial", False):
            return 0 if payload.get("status") == "TRIAL_COMPLETE" else 1
        if getattr(args, "verify_live", False):
            return 0 if payload.get("status") == "LIVE_PASS" else 2 if payload.get("status") == "FAIL" else 1
        executions = payload.get("execution_results") or [payload.get("execution") or {}]
        return 1 if any(row.get("status") in (
            "ERROR", "TIMEOUT", "UNAVAILABLE", "NOT_AVAILABLE") for row in executions) else 0
    if args.command == 'agent':
        return int(payload.get('exit_code', 2))
    if args.command == 'evidence-hub':
        return 0 if payload.get('status') == 'PASS' else 2
    if args.command == 'optimization-report':
        return 0 if payload.get('status') == 'DIAGNOSTIC_READY' else 2
    if args.command == 'source-impact':
        return 2 if payload.get('status') == 'BLOCKED' else 0
    if args.command == 'file-audit':
        return 2 if payload.get('status') == 'BLOCKED' else 0
    if args.command == 'refactor-preview':
        return 2 if payload['status'] == 'BLOCKED' else 1
    if args.command == 'dev-event':
        return 0
    if args.command == 'dev-check':
        return 2 if payload['status'] in {'FAIL', 'BLOCKED'} else 1 if payload['status'] == 'PARTIAL_REVIEW' else 0
    if args.command == 'graph-live':
        return 2 if payload['status'] == 'BLOCKED' else 0
    if args.command == 'graph-ui':
        return 0 if payload['status'] == 'PASS' else 2
    if args.command == 'capture-ui':
        return 0 if payload['status'] == 'RECORDED' else 1
    if args.command == 'ui':
        return 0 if payload['status'] in {'PASS', 'RECORDED'} else 1
    if args.command == 'runtime-trace':
        return 0 if payload['status'] == 'RECORDED' else 1
    if args.command == 'full-scope':
        return {'REVIEW': 1, 'BLOCKED': 2}.get(payload['status'], 2)
    if args.command == 'code-inspect':
        return {'PASS': 0, 'REVIEW': 1, 'BLOCKED': 2}[payload['status']]
    if args.command == 'isolate-triage':
        return 2 if payload['status'] == 'BLOCKED' else 0
    if args.command == 'consumer-sites':
        return 0
    if args.command == 'file-coverage':
        return {'PASS': 0, 'REVIEW': 1, 'BLOCKED': 2}[payload['status']]
    if args.command == 'scenario-diff':
        return 0 if payload['status'] == 'NO_OBSERVATION_DROP' else 1
    if args.command == 'scenario-trend':
        return 0 if payload['status'] == 'NO_OBSERVATION_DROP' else 1
    if args.command == 'scenario-coverage':
        return 0 if payload['status'] == 'OBSERVED' else 1
    if args.command == 'test-costs':
        return 0 if payload['status'] == 'PASS' else 1
    if args.command == 'change-plan':
        return {'READY': 0, 'REVIEW': 1, 'BLOCKED': 2}[payload['status']]
    if args.command in {'graph-audit', 'graph-compare'}:
        return 0 if payload['status'] in {'PASS', 'REVIEW'} else 2
    if args.command in {'audit', 'quick'}:
        verdict = (payload.get('summary') or {}).get('verdict')
        return 2 if verdict == 'FAIL' else (1 if verdict == 'WARN' else 0)
    if args.command == 'perf' and (args.deep or args.app):
        return 0 if payload.get('status') == 'PASS' else 2
    if args.command == 'perf':
        runtime = payload.get('runtime') or {}
        if runtime and runtime.get('status') == 'FAIL':
            return 2
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

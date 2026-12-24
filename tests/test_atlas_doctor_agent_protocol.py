from __future__ import annotations

import json
import tempfile
from copy import deepcopy
import unittest
from hashlib import sha256
from pathlib import Path
from unittest import mock

from tools import atlas_doctor
from tools.atlas_doctor_lib.agent_protocol import (
    PROTOCOL, _READING_POLICIES, _OSS_SHARED_FIELDS, _git_blob_sha, _reading_route,
    reading_delta, rule_reading_bundle, render_rule_reading_bundle,
    compact_agent_plan, run_agent_action,
)


class DoctorAgentProtocolTests(unittest.TestCase):
    def plan(self):
        return {
            "status": "READY", "automation_safe": True,
            "paths": ["app/example.py"], "level": "SOFT",
            "minimum_integrity_mode": "FAST",
            "execution_tests": ["tests.test_example"],
            "rules": ["AGENTS.md"],
            "risk": {"risk": "LOW"},
            "architecture_preflight": {"required": False, "status": "OPTIONAL"},
        }

    def test_plan_is_compact_exact_sha_contract(self):
        state = {"head": "a" * 40, "dirty": False, "dirty_digest": ""}
        with mock.patch("tools.agent.plan_payload", return_value=self.plan()), mock.patch(
            "tools.atlas_doctor_lib.agent_protocol.git_state", return_value=state
        ):
            result = run_agent_action(Path("."), action="plan",
                                      paths=["app/example.py"])
        self.assertEqual(result["protocol"], PROTOCOL)
        self.assertEqual(result["status"], "READY")
        self.assertEqual(result["exit_code"], 0)
        self.assertFalse(result["certification"]["full_certified"])
        self.assertTrue(result["edit_contract"]["expansion_requires_replan"])
        self.assertIn("data/local/zaaps.json", result["edit_contract"]["protected_paths"])
        self.assertEqual(result["guardians"]["selected_ids"], ["core", "simplicity"])
        self.assertTrue(result["guardians"]["execution"]["deduplicated"])
        self.assertEqual(result["rule_receipt"]["status"], "LOCATED")
        self.assertEqual(result["rule_receipt"]["agent_read_or_applied"], "NOT_VERIFIED")

    def test_rule_receipt_measures_content_and_blocks_unavailable_rules(self):
        state = {"head": "a" * 40, "dirty": False, "dirty_digest": ""}
        plan = {**self.plan(), "rules": ["AGENTS.md", "AGENTS.md", "missing.md", "../outside.md"]}
        data = "Règle\n".encode("utf-8")
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "AGENTS.md").write_bytes(data)
            with mock.patch("tools.agent.plan_payload", return_value=plan), mock.patch(
                "tools.atlas_doctor_lib.agent_protocol.git_state", return_value=state
            ):
                result = run_agent_action(root, action="plan", paths=["app/example.py"])
        self.assertEqual(result["status"], "BLOCKED")
        self.assertEqual(result["exit_code"], 2)
        receipt = result["rule_receipt"]
        self.assertEqual(receipt["unavailable"], ["missing.md", "../outside.md"])
        self.assertEqual(receipt["selected_characters"], 6)
        self.assertEqual(receipt["selected_utf8_bytes"], 7)
        self.assertEqual(receipt["documents"][0]["sha256"], sha256(data).hexdigest())
        self.assertEqual(receipt["provider_injection"], "NOT_MEASURED")

    def test_entrypoint_budget_alert_preserves_rules_and_does_not_block(self):
        state = {"head": "a" * 40, "dirty": False, "dirty_digest": ""}
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "AGENTS.md").write_bytes(b"a" * 5001)
            with mock.patch("tools.agent.plan_payload", return_value=self.plan()), mock.patch(
                "tools.atlas_doctor_lib.agent_protocol.git_state", return_value=state
            ):
                result = run_agent_action(root, action="plan", paths=["app/example.py"])
        self.assertEqual(result["status"], "READY")
        self.assertEqual(result["rule_receipt"]["selected_characters"], 5001)
        self.assertTrue(result["rule_receipt"]["local_entrypoint_budget"]["alert"])
        self.assertEqual(result["rule_receipt"]["rule_files_measured"], 1)

    def test_agent_json_preserves_source_lines_without_inventing_corroboration(self):
        state = {"head": "e" * 40, "dirty": False, "dirty_digest": ""}
        plan = {**self.plan(), "source_diagnostics": {
            "status": "FAIL", "files": [
                {"path": "app/example.py", "symbols": [
                    {"name": "compute", "kind": "function", "line": 42}],
                 "status": "FAIL", "reason": "Cannot parse file"},
            ]}}
        with mock.patch("tools.agent.plan_payload", return_value=plan), mock.patch(
            "tools.atlas_doctor_lib.agent_protocol.git_state", return_value=state
        ):
            payload = run_agent_action(Path("."), action="plan", paths=["app/example.py"])
        evidence = payload["source_evidence"]
        self.assertEqual(evidence["source_sha"], "e" * 40)
        self.assertEqual(evidence["source_anchors"][0]["line"], 42)
        self.assertEqual(evidence["source_anchors"][0]["symbol"], "compute")
        self.assertEqual(evidence["source_anchors"][0]["evidence_level"], "SOURCE_DEFINITION_ONLY")
        self.assertEqual(evidence["diagnostics"][0]["status"], "FAIL")
        self.assertEqual(evidence["diagnostics"][0]["priority"], "UNASSESSED")
        self.assertIsNone(evidence["diagnostics"][0]["ci_run_url"])
        self.assertFalse(evidence["independent_ci_attested"])
        self.assertFalse(payload["certification"]["full_certified"])

    def test_empty_path_request_fails_closed(self):
        result = run_agent_action(Path("."), action="plan", paths=[])
        self.assertEqual(result["status"], "BLOCKED")
        self.assertEqual(result["exit_code"], 2)
        self.assertFalse(result["source_evidence"]["independent_ci_attested"])

    def test_validate_pass_is_scoped_not_full(self):
        state = {"head": "b" * 40, "dirty": True, "dirty_digest": "digest"}
        verified = {"status": "PASS", "checks": [], "tests_executed": ["x"],
                    "duration_ms": 12}
        prepared = self.plan()
        with mock.patch("tools.agent.plan_payload", return_value=prepared), mock.patch(
            "tools.agent.verify_payload", return_value=verified
        ) as verify, mock.patch(
            "tools.atlas_doctor_lib.agent_protocol.git_state", return_value=state
        ):
            result = run_agent_action(Path("."), action="validate",
                                      paths=["app/example.py"])
        self.assertEqual(result["certification"]["status"], "SCOPED_VALIDATED")
        self.assertFalse(result["certification"]["full_certified"])
        self.assertIs(verify.call_args.kwargs["prepared_plan"], prepared)
        self.assertIn("await required CI", result["next_actions"][0])

    def test_review_never_advises_editing_and_explains_blockers(self):
        state = {"head": "c" * 40, "dirty": False, "dirty_digest": ""}
        plan = {
            **self.plan(), "status": "REVIEW_REQUIRED", "automation_safe": False,
            "ownership": {"unowned_paths": ["misc/new.py"], "ambiguous_paths": []},
            "unsafe_recommended_tools": ["tools/unsafe.py"],
            "non_automated_recommended_tools": [], "missing_validation_tools": [],
        }
        with mock.patch("tools.agent.plan_payload", return_value=plan), mock.patch(
            "tools.atlas_doctor_lib.agent_protocol.git_state", return_value=state
        ):
            result = run_agent_action(Path("."), action="plan", paths=["misc/new.py"])
        self.assertEqual(result["status"], "REVIEW")
        actions = " ".join(result["next_actions"])
        self.assertIn("Resolve scope ownership", actions)
        self.assertIn("Unsafe tools require review", actions)
        self.assertNotIn("Apply only", actions)

    def test_focused_check_is_pass_but_not_certified(self):
        state = {"head": "d" * 40, "dirty": True, "dirty_digest": "work"}
        checked = {
            "status": "FOCUSED_CHECKED", "checks": [],
            "tests_executed": True, "duration_ms": 10,
            "targeted_test_selection": {
                "status": "READY", "selected": ["tests.test_example"],
            },
            "targeted_test_execution": {
                "status": "PASS", "exit_code": 0, "tests_executed": True,
                "modules": ["tests.test_example"],
            },
        }
        with mock.patch("tools.agent.plan_payload", return_value=self.plan()), mock.patch(
            "tools.atlas_doctor_lib.development_preflight.development_preflight",
            return_value=checked,
        ), mock.patch(
            "tools.atlas_doctor_lib.agent_protocol.git_state", return_value=state
        ):
            result = run_agent_action(Path("."), action="check",
                                      paths=["app/example.py"], run_tests=True)
        self.assertEqual(result["status"], "PASS")
        self.assertEqual(result["execution"]["tests_executed"], ["tests.test_example"])
        self.assertEqual(result["certification"]["status"], "NOT_RUN")
        self.assertIn("run `doctor agent validate`", result["next_actions"][0])

    def test_unverified_or_forged_focused_test_proof_downgrades_to_review(self):
        from copy import deepcopy
        valid = {
            "status": "FOCUSED_CHECKED", "tests_executed": True,
            "targeted_test_selection": {
                "status": "READY", "selected": ["tests.test_example"],
            },
            "targeted_test_execution": {
                "status": "PASS", "tests_executed": True, "exit_code": 0,
                "modules": ["tests.test_example"],
            },
        }
        mutations = (
            ("missing_selection", lambda x: x.pop("targeted_test_selection")),
            ("missing_execution", lambda x: x.pop("targeted_test_execution")),
            ("boolean_without_named_proof", lambda x: x["targeted_test_execution"].update(modules=True)),
            ("module_substitution", lambda x: x["targeted_test_execution"].update(modules=["tests.test_other"])),
            ("duplicate_modules", lambda x: (x["targeted_test_selection"].update(
                selected=["tests.test_example"] * 2), x["targeted_test_execution"].update(
                modules=["tests.test_example"] * 2))),
            ("non_tests_module", lambda x: (x["targeted_test_selection"].update(
                selected=["app.secrets"]), x["targeted_test_execution"].update(
                modules=["app.secrets"]))),
            ("nonzero_exit", lambda x: x["targeted_test_execution"].update(exit_code=1)),
            ("failed_execution", lambda x: x["targeted_test_execution"].update(status="FAIL")),
            ("selection_review", lambda x: x["targeted_test_selection"].update(status="REVIEW")),
            ("boolean_false", lambda x: x.update(tests_executed=False)),
        )
        state = {"head": "d" * 40, "dirty": True, "dirty_digest": "work"}
        for name, mutate in mutations:
            checked = deepcopy(valid)
            mutate(checked)
            with self.subTest(name=name), mock.patch(
                "tools.agent.plan_payload", return_value=self.plan()
            ), mock.patch(
                "tools.atlas_doctor_lib.development_preflight.development_preflight",
                return_value=checked
            ), mock.patch(
                "tools.atlas_doctor_lib.agent_protocol.git_state", return_value=state
            ):
                result = run_agent_action(Path("."), action="check",
                                          paths=["app/example.py"], run_tests=True)
            self.assertEqual(result["status"], "REVIEW")
            self.assertEqual(result["exit_code"], 1)
            self.assertEqual(result["execution"]["tests_executed"], [])
            self.assertEqual(result["certification"]["status"], "NOT_RUN")
            self.assertFalse(result["certification"]["full_certified"])

    def test_cli_exposes_four_agent_actions(self):
        parser = atlas_doctor.build_parser()
        for action in ("plan", "check", "validate", "explain"):
            args = parser.parse_args(["agent", action, "app/example.py"])
            self.assertEqual(args.agent_action, action)

    def test_every_ai_adapter_points_to_canonical_entrypoint(self):
        root = Path(__file__).resolve().parents[1]
        for relative in (
            "AGENTS.md", "CLAUDE.md", ".github/copilot-instructions.md",
            ".cursor/rules/atlas-doctor.mdc",
            "tools/skills/dofus-atlas-tools/SKILL.md",
        ):
            with self.subTest(relative=relative):
                self.assertIn("AI_ENTRYPOINT.md", (root / relative).read_text(encoding="utf-8"))



class CompactPlanTests(unittest.TestCase):
    def fixture(self):
        candidates = [
            {"id": "ATOSS-20", "name": "Ruff", "decision": "OPT_IN_APPROVED_ADAPTER"},
            {"id": "ATOSS-19", "name": "Optional candidate", "decision": "EVALUATION_REQUIRED"},
        ]
        preflight = {"status": "OBSERVED_NOT_QUALIFIED",
                     "tools": [{"id": "ATOSS-20", "available": False}]}
        return {
            "schema_version": 1, "protocol": PROTOCOL, "action": "plan",
            "status": "READY", "exit_code": 0, "exact_sha": "a" * 40,
            "base_ref": "HEAD", "worktree": {"dirty": False},
            "edit_contract": {"planned_paths": ["app/example.py"]},
            "selected_checks": {"rules": ["AGENTS.md"], "tests": ["tests.test_example"]},
            "rule_receipt": {"status": "LOCATED", "agent_read_or_applied": "NOT_VERIFIED"},
            "source_evidence": {
                "source_inventory_status": "PASS", "diagnostics": [],
                "source_anchors": [
                    {"path": "app/example.py", "symbol": f"function_{i}", "line": i + 1,
                     "evidence_level": "SOURCE_DEFINITION_ONLY"} for i in range(80)
                ],
            },
            "oss_selection": {
                "recommended": candidates[:1], "omitted_candidates": candidates[1:],
                "evaluated_candidates": candidates, "local_preflight": preflight,
            },
            "oss_local_preflight": preflight,
            "ai_tool_workflow": {
                "approved_oss_execution": {
                    "tools": [{"name": "ruff", "status": "NOT_RUN", "executed": False}]},
            },
            "certification": {"full_certified": False},
            "next_actions": ["Éditer seulement le périmètre"],
        }

    def test_compact_is_non_mutating_and_keeps_decision(self):
        report = self.fixture()
        original = deepcopy(report)
        view = compact_agent_plan(report)
        self.assertEqual(report, original)
        for field in ("status", "exit_code", "exact_sha", "base_ref", "worktree",
                      "edit_contract", "selected_checks", "rule_receipt",
                      "ai_tool_workflow", "certification", "next_actions"):
            self.assertEqual(view[field], original[field])
        self.assertEqual(view["source_evidence"]["source_anchors_omitted"], 80)
        self.assertEqual(view["oss_selection"]["recommended"] +
                         view["oss_selection"]["omitted_candidates"],
                         original["oss_selection"]["evaluated_candidates"])
        self.assertEqual(view["oss_local_preflight"],
                         original["oss_selection"]["local_preflight"])
        self.assertEqual(len(view["reading_transport"]["omitted_fields"]), 3)
        full = json.dumps(original, ensure_ascii=False, indent=2) + "\n"
        compact = json.dumps(view, ensure_ascii=False, separators=(",", ":")) + "\n"
        self.assertLess(len(compact), len(full) // 2)
        metadata = view.pop("reading_transport")
        projected = json.dumps(view, ensure_ascii=False, separators=(",", ":")) + "\n"
        self.assertEqual(metadata["full_pretty_characters"], len(full))
        self.assertEqual(metadata["compact_payload_characters"], len(projected))
        self.assertEqual(metadata["compact_payload_utf8_bytes"], len(projected.encode("utf-8")))

    def test_non_ready_and_unknown_schema_keep_all_fields(self):
        for changes in ({"status": "REVIEW", "exit_code": 1},
                        {"status": "BLOCKED", "exit_code": 2},
                        {"status": "FAIL", "exit_code": 2}, {"schema_version": 2},
                        {"action": "check"}, {"exit_code": False}):
            with self.subTest(changes=changes):
                report = {**self.fixture(), **changes}
                view = compact_agent_plan(report)
                self.assertEqual(view.pop("reading_transport")["omitted_fields"], {})
                self.assertEqual(view, report)

    def test_contradictory_evidence_and_unexpected_anchor_fields_remain(self):
        report = self.fixture()
        report["source_evidence"]["source_anchors"][0]["unexpected"] = "important"
        report["oss_selection"]["evaluated_candidates"] = [{"id": "unexpected"}]
        report["oss_selection"]["local_preflight"] = {"status": "ERROR"}
        view = compact_agent_plan(report)
        self.assertEqual(view.pop("reading_transport")["omitted_fields"], {})
        self.assertEqual(view, report)

    def test_exact_oss_join_and_duplicate_checks_preserve_all_unique_fields(self):
        report = self.fixture()
        rows = report["oss_selection"]["evaluated_candidates"]
        for row in rows:
            row.update(final_policy_decision="EVALUATED", reason_scopes=["python"],
                       local_distribution=None, local_binary=None,
                       opt_in_trial_route=None, adoption_qualified=False,
                       trial_executed=False, priority=5, licensed_for_automation=False)
        workflow = report["ai_tool_workflow"]
        workflow["oss_recommendations"] = [
            {"tool_id": row["id"], "shortlisted": i == 0,
             **{field: row[field] for field in _OSS_SHARED_FIELDS},
             "locally_available": None, "automatic_execution": False}
            for i, row in enumerate(rows)
        ]
        workflow["native_routes"] = ["canonical owner"]
        report["oss_selection"]["native_routes"] = ["canonical owner"]
        tests = report["selected_checks"]["tests"]
        report["source_evidence"]["selected_tests"] = tests
        report["guardians"] = {"execution": {"test_modules": tests, "deduplicated": True}}
        original = deepcopy(report)
        view = compact_agent_plan(report)
        self.assertEqual(report, original)
        self.assertEqual(view["ai_tool_workflow"], original["ai_tool_workflow"])
        selection = view["oss_selection"]
        reconstructed = []
        for row, witness in zip(selection["recommended"] + selection["omitted_candidates"],
                                workflow["oss_recommendations"], strict=True):
            self.assertTrue(set(_OSS_SHARED_FIELDS).isdisjoint(row))
            reconstructed.append({**row, **{key: witness[key] for key in _OSS_SHARED_FIELDS}})
        self.assertEqual(reconstructed, rows)
        self.assertNotIn("native_routes", selection)
        self.assertNotIn("selected_tests", view["source_evidence"])
        self.assertNotIn("test_modules", view["guardians"]["execution"])
        self.assertTrue(view["guardians"]["execution"]["deduplicated"])
        self.assertEqual(view["selected_checks"]["tests"], tests)
        # Any contradictory type or value retains the original candidate rows.
        for change in ({"adoption_qualified": 0}, {"decision": "REJECTED"},
                       {"shortlisted": False}, {"tool_id": rows[1]["id"]}):
            broken = deepcopy(original)
            broken["ai_tool_workflow"]["oss_recommendations"][0].update(change)
            projected = compact_agent_plan(broken)
            self.assertEqual(projected["oss_selection"]["recommended"],
                             broken["oss_selection"]["recommended"])
            self.assertEqual(projected["oss_selection"]["omitted_candidates"],
                             broken["oss_selection"]["omitted_candidates"])

    def test_grouped_startup_packs_advisory_rows_losslessly(self):
        report = self.fixture()
        report["startup_preflight"] = {"status": "PASS"}
        report["ai_tool_workflow"]["oss_recommendations"] = [
            {"tool_id": str(i), "name": f"Tool {i}", "decision": "EVALUATION_REQUIRED",
             "reason_scopes": ["python"], "shortlisted": i < 8,
             "automatic_execution": False, "adoption_qualified": False,
             "installed_version_claim": None, "locally_available": None}
            for i in range(16)
        ]
        original = deepcopy(report)
        legacy = compact_agent_plan(report, startup_tables=False)
        view = compact_agent_plan(report)
        self.assertEqual(report, original)
        self.assertEqual(view["reading_transport"]["view"], "COMPACT_STARTUP_PLAN")
        rows = view["ai_tool_workflow"]["oss_recommendations"]
        restored = [{**rows.get("shared", {}), **dict(zip(rows["columns"], row, strict=True))}
                    for row in rows["rows"]]
        self.assertIn("shared", rows)
        self.assertIs(rows["shared"]["automatic_execution"], False)
        self.assertEqual(restored, original["ai_tool_workflow"]["oss_recommendations"])
        self.assertEqual(view["ai_tool_workflow"]["approved_oss_execution"],
                         original["ai_tool_workflow"]["approved_oss_execution"])
        self.assertLess(len(json.dumps(view)), len(json.dumps(legacy)))
        for key in ("status", "exit_code", "selected_checks", "rule_receipt", "certification"):
            self.assertEqual(view[key], original[key])
        # Mixed schemas preserve all fields instead of guessing columns.
        report["ai_tool_workflow"]["oss_recommendations"][0]["unexpected"] = True
        mixed = compact_agent_plan(report)
        self.assertEqual(mixed["ai_tool_workflow"]["oss_recommendations"],
                         report["ai_tool_workflow"]["oss_recommendations"])
        report["status"], report["exit_code"] = "REVIEW", 1
        self.assertNotIn("row_tables", compact_agent_plan(report)["reading_transport"])

    def test_cli_compact_is_explicit_and_plan_only(self):
        report = self.fixture()
        with mock.patch("tools.atlas_doctor.command_agent", return_value=report) as command:
            with mock.patch("builtins.print") as printer:
                self.assertEqual(atlas_doctor.main(
                    ["agent", "plan", "app/example.py", "--json", "--compact"]), 0)
                view = json.loads(printer.call_args.args[0])
                self.assertIn("reading_transport", view)
            with mock.patch("builtins.print") as printer:
                self.assertEqual(atlas_doctor.main(
                    ["agent", "plan", "app/example.py", "--json"]), 0)
                self.assertEqual(json.loads(printer.call_args.args[0]), report)
            self.assertEqual(command.call_count, 2)
            for args in (["agent", "check", "app/example.py", "--json", "--compact"],
                         ["agent", "plan", "app/example.py", "--compact"]):
                with self.subTest(args=args), self.assertRaises(SystemExit) as exc:
                    atlas_doctor.main(args)
                self.assertEqual(exc.exception.code, 2)
            self.assertEqual(command.call_count, 2)


class ReadingRouteTests(unittest.TestCase):
    def plan(self, scope="quality_ci", paths=None):
        return {
            "status": "READY", "automation_safe": True, "level": "SOFT",
            "risk": {"risk": "LOW"}, "ownership": {"review_required": False},
            "source_diagnostics": {"status": "PASS"},
            "architecture_preflight": {"required": False},
            "scopes": [scope], "rule_scopes": [scope],
            "paths": paths or ["tools/ai_context.py"],
        }

    def fixture(self):
        text = ("# Règles\n\n## Global\nLire la règle.\n## Produit\nProtéger les données.\n"
                "## Guide\nVérifier la source.\n## Fin\nRelire le diff.\n")
        texts = {"rules.md": text, "AGENTS.md": "Bootstrap\n"}
        policy = {"rules.md": (_git_blob_sha(text), {
            "## Global": "BEFORE_EDIT", "## Produit": "PRODUCT",
            "## Guide": "GUIDE", "## Fin": "BEFORE_COMMIT",
        })}
        return texts, policy

    def test_exact_partition_and_measurement(self):
        texts, policies = self.fixture()
        report = _reading_route(self.plan(), texts, policies, receipt_status="LOCATED")
        self.assertEqual(report["status"], "SCOPED_EXACT")
        detail = report["partial_documents"]["rules.md"]
        lines = texts["rules.md"].splitlines(keepends=True)
        partition = sorted(n for ranges in detail["ranges"].values()
                           for a, b in ranges for n in range(a, b + 1))
        self.assertEqual(partition, list(range(1, len(lines) + 1)))
        selected = "".join("".join(lines[a-1:b])
                           for a, b in detail["ranges"]["BEFORE_EDIT"]) + texts["AGENTS.md"]
        self.assertEqual(report["before_edit_characters"], len(selected))
        self.assertEqual(report["before_edit_utf8_bytes"], len(selected.encode("utf-8")))
        self.assertLess(report["before_edit_characters"], report["full_characters"])
        self.assertIn("BEFORE_COMMIT", detail["ranges"])
        self.assertIn("IF_SCOPE_OR_BEHAVIOR_EXPANDS", detail["ranges"])

    def test_transitive_product_trigger_and_broad_tool_fallback(self):
        texts, policies = self.fixture()
        plan = self.plan("character", ["app/services/character_order_service.py"])
        plan["rule_scopes"].append("persistence_identity")
        report = _reading_route(plan, texts, policies, receipt_status="LOCATED")
        self.assertNotIn("IF_SCOPE_OR_BEHAVIOR_EXPANDS",
                         report["partial_documents"]["rules.md"]["ranges"])
        report = _reading_route(self.plan(paths=["tools/arbitrary_mutator.py"]),
                                texts, policies, receipt_status="LOCATED")
        self.assertNotIn("IF_SCOPE_OR_BEHAVIOR_EXPANDS",
                         report["partial_documents"]["rules.md"]["ranges"])

    def test_mixed_quality_and_product_scope_keeps_specialist_rules(self):
        texts, policies = self.fixture()
        plan = self.plan("character", ["app/services/character_order_service.py", "tools/arbitrary_mutator.py"])
        plan["rule_scopes"].append("quality_ci")
        report = _reading_route(plan, texts, policies, receipt_status="LOCATED")
        self.assertNotIn("IF_SCOPE_OR_BEHAVIOR_EXPANDS",
                         report["partial_documents"]["rules.md"]["ranges"])

    def test_phase_contract_optional_and_full_for_broad_quality_work(self):
        texts, policies = self.fixture()
        phase = "## Principe\nExact SHA.\n## Rapport final\nProof.\n"
        policies["PHASE_CERTIFICATION.md"] = (_git_blob_sha(phase), {
            "## Principe": "BEFORE_EDIT", "## Rapport final": "BEFORE_COMMIT",
        })
        report = _reading_route(self.plan(), texts, policies, receipt_status="LOCATED")
        self.assertEqual(report["status"], "SCOPED_EXACT")
        self.assertNotIn("PHASE_CERTIFICATION.md", report["partial_documents"])
        texts["PHASE_CERTIFICATION.md"] = phase
        narrow = _reading_route(self.plan(), texts, policies, receipt_status="LOCATED")
        self.assertIn("BEFORE_COMMIT", narrow["partial_documents"]["PHASE_CERTIFICATION.md"]["ranges"])
        broad = _reading_route(self.plan(paths=["tools/ci_domain_certification.py"]),
                               texts, policies, receipt_status="LOCATED")
        self.assertEqual(broad["partial_documents"]["PHASE_CERTIFICATION.md"]["ranges"],
                         {"BEFORE_EDIT": [[1, 4]]})

    def test_subsections_partition_and_inherit_without_dropping_lines(self):
        text = ("# Rules\n\n## Global\nParent intro.\n### Deferred\nLater.\n"
                "### Inherited\nNow.\n## Other\n### Deferred\nOther parent.\n")
        texts = {"rules.md": text}
        policy = {"rules.md": (_git_blob_sha(text), {
            "## Global": "BEFORE_EDIT",
            "## Global / ### Deferred": "BEFORE_COMMIT",
            "## Other": "BEFORE_EDIT",
        })}
        report = _reading_route(self.plan(), texts, policy, receipt_status="LOCATED")
        self.assertEqual(report["status"], "SCOPED_EXACT")
        ranges = report["partial_documents"]["rules.md"]["ranges"]
        self.assertEqual(ranges["BEFORE_EDIT"], [[1, 4], [7, 11]])
        self.assertEqual(ranges["BEFORE_COMMIT"], [[5, 6]])
        # Invalid routing inventory must not silently defer any text.
        policy["rules.md"][1]["## Other / ### Missing"] = "BEFORE_READY"
        self.assertEqual(_reading_route(self.plan(), texts, policy,
                                       receipt_status="LOCATED")["status"], "FULL")

    def test_specialist_scope_triggers_keep_shared_invariants(self):
        root = Path(__file__).resolve().parents[1]
        texts = {path: (root / path).read_bytes().decode("utf-8")
                 for path in _READING_POLICIES}
        def before(plan, path):
            route = _reading_route(plan, texts, _READING_POLICIES, receipt_status="LOCATED")
            self.assertEqual(route["status"], "SCOPED_EXACT")
            lines = texts[path].splitlines(keepends=True)
            return "".join("".join(lines[a-1:b])
                           for a, b in route["partial_documents"][path]["ranges"]["BEFORE_EDIT"])
        char = self.plan("character", ["app/services/character_order_service.py"])
        char["rule_scopes"] += ["persistence_identity", "shared_ui", "windows_qt_runtime"]
        guards = "DEVELOPMENT_GUARDRAILS.md"
        selected = before(char, guards)
        self.assertIn("### Règles obligatoires", selected)
        self.assertIn("### Contrat de mutation", selected)
        self.assertIn("### Identité personnage", selected)
        self.assertNotIn("### Données métier à préserver sous forme structurée", selected)
        self.assertNotIn("### Capture réseau privilégiée", selected)
        self.assertNotIn("## 10. Launcher", selected)
        self.assertNotIn("### Quêtes", selected)
        self.assertIn("### Refresh UI", selected)
        capture = self.plan("network_capture", ["app/network/example.py"])
        capture["rule_scopes"] += ["persistence_identity", "windows_qt_runtime"]
        self.assertIn("### Capture réseau privilégiée", before(capture, guards))
        persistence = self.plan("persistence_identity", ["app/core/json_store.py"])
        self.assertIn("### Données métier à préserver sous forme structurée", before(persistence, guards))
        self.assertIn("### Quêtes", before(persistence, guards))
        startup = self.plan("startup_lifecycle", ["main.py"])
        startup["rule_scopes"] += ["network_capture", "shared_ui", "windows_qt_runtime"]
        self.assertIn("## 10. Launcher", before(startup, guards))
        self.assertIn("### Démarrage", before(startup, guards))
        self.assertIn("### QtWebEngine", before(startup, guards))
        broad = self.plan(paths=["tools/arbitrary_mutator.py"])
        performance = texts[guards][texts[guards].index("## 17. Performance"):]
        self.assertIn("### Mesure", performance)
        self.assertTrue(before(broad, guards).endswith(performance))

    def test_presentation_deferral_keeps_behavior_and_validation(self):
        root = Path(__file__).resolve().parents[1]
        texts = {path: (root / path).read_bytes().decode("utf-8")
                 for path in _READING_POLICIES}
        def before(plan, path):
            route = _reading_route(plan, texts, _READING_POLICIES, receipt_status="LOCATED")
            self.assertEqual(route["status"], "SCOPED_EXACT")
            lines = texts[path].splitlines(keepends=True)
            return "".join("".join(lines[a-1:b])
                           for a, b in route["partial_documents"][path]["ranges"]["BEFORE_EDIT"])
        narrow = self.plan("character", ["app/services/character_order_service.py"])
        narrow["rule_scopes"] += ["shared_ui", "persistence_identity"]
        rules = "docs/AI_AGENT_RULES.md"
        guards = "DEVELOPMENT_GUARDRAILS.md"
        self.assertNotIn("## Layout and scrolling", before(narrow, rules))
        self.assertNotIn("## 5. UI globale", before(narrow, guards))
        self.assertIn("### Contrat de mutation", before(narrow, guards))
        self.assertIn("### UI", before(narrow, guards))
        self.assertIn("## 8. Threads", before(narrow, guards))
        for paths, scope in (
            (["app/pages/character_page.py"], "character"),
            (["app/services/maps/map_manifest.py", "app/ui/components.py"], "cartography"),
            (["app/services/example.py"], "shared_ui"),
            (["tools/arbitrary_mutator.py"], "quality_ci"),
        ):
            expanded = self.plan(scope, paths)
            self.assertIn("## Layout and scrolling", before(expanded, rules))
            self.assertIn("## 5. UI globale", before(expanded, guards))

    def test_procedure_ranges_remain_required_before_their_action(self):
        root = Path(__file__).resolve().parents[1]
        texts = {path: (root / path).read_bytes().decode("utf-8")
                 for path in _READING_POLICIES}
        report = _reading_route(self.plan("character", ["app/services/character_order_service.py"]),
                                texts, _READING_POLICIES, receipt_status="LOCATED")
        self.assertEqual(report["status"], "SCOPED_EXACT")
        path = "AI_ENTRYPOINT.md"
        lines = texts[path].splitlines(keepends=True)
        ranges = report["partial_documents"][path]["ranges"]
        def selected(phase):
            return "".join("".join(lines[a-1:b]) for a, b in ranges[phase])
        self.assertIn("### Plan", selected("BEFORE_EDIT"))
        self.assertIn("### Check", selected("BEFORE_CHECK"))
        self.assertIn("### Validate", selected("BEFORE_READY"))
        self.assertIn("### Specialists", selected("BEFORE_SPECIALIST"))
        self.assertIn("native_routes_executed_by_selection=false", selected("BEFORE_SPECIALIST"))
        self.assertIn("before", report["rule"].lower())
        policy = report["partial_documents"]["docs/AI_AGENT_RULES.md"]["ranges"]
        agent_lines = texts["docs/AI_AGENT_RULES.md"].splitlines(keepends=True)
        later = "".join("".join(agent_lines[a-1:b]) for a, b in policy["BEFORE_SPECIALIST"])
        self.assertIn("## Library documentation (Context7)", later)
        phase_lines = texts["PHASE_CERTIFICATION.md"].splitlines(keepends=True)
        phase = report["partial_documents"]["PHASE_CERTIFICATION.md"]["ranges"]
        final = "".join("".join(phase_lines[a-1:b]) for a, b in phase["BEFORE_READY"])
        self.assertIn("## Contrôles exigés pour fusionner", final)

    def test_windows_checkout_eol_preserves_git_pin_but_measures_raw(self):
        texts, policies = self.fixture()
        texts = {key: value.replace("\n", "\r\n") for key, value in texts.items()}
        report = _reading_route(self.plan(), texts, policies, receipt_status="LOCATED")
        self.assertEqual(report["status"], "SCOPED_EXACT")
        self.assertEqual(report["full_characters"], sum(map(len, texts.values())))

    def test_unknown_stale_or_unsafe_full(self):
        texts, policies = self.fixture()
        for changes in ({"status": "REVIEW"}, {"level": "HARD"},
                        {"risk": {"risk": "HIGH"}},
                        {"architecture_preflight": {"required": True}},
                        {"rule_scopes": ["new_scope"]},
                        {"source_diagnostics": {"status": "FAIL"}},
                        {"ownership": {"review_required": True}}):
            with self.subTest(changes=changes):
                report = _reading_route({**self.plan(), **changes}, texts, policies,
                                        receipt_status="LOCATED")
                self.assertEqual(report["status"], "FULL")
                self.assertEqual(report["before_edit_characters"], report["full_characters"])
        report = _reading_route(self.plan(), {**texts, "rules.md": texts["rules.md"] + "New rule\n"},
                                policies, receipt_status="LOCATED")
        self.assertEqual(report["status"], "FULL")
        self.assertEqual(_reading_route(self.plan(), texts, policies,
                                        receipt_status="UNAVAILABLE")["status"], "FULL")

    def test_audited_repository_rules_are_partitioned_without_losing_lines(self):
        root = Path(__file__).resolve().parents[1]
        texts = {path: (root / path).read_bytes().decode("utf-8")
                 for path in _READING_POLICIES}
        texts["AGENTS.md"] = (root / "AGENTS.md").read_bytes().decode("utf-8")
        self.assertLessEqual(len(texts["AGENTS.md"]), 3000)
        for scope, paths in (("quality_ci", ["tools/ai_context.py"]),
                             ("encyclopedia_guide", ["app/modules/encyclopedia/views/guides_view.py"])):
            with self.subTest(scope=scope):
                report = _reading_route(self.plan(scope, paths), texts, _READING_POLICIES,
                                        receipt_status="LOCATED")
                self.assertEqual(report["status"], "SCOPED_EXACT")
                for path, detail in report["partial_documents"].items():
                    partition = sorted(n for ranges in detail["ranges"].values()
                                       for a, b in ranges for n in range(a, b + 1))
                    self.assertEqual(partition, list(range(1, len(texts[path].splitlines()) + 1)))
                self.assertLess(report["before_edit_characters"], report["full_characters"])

    def test_repository_certification_procedures_deferred_only_for_narrow_work(self):
        root = Path(__file__).resolve().parents[1]
        texts = {path: (root / path).read_bytes().decode("utf-8")
                 for path in _READING_POLICIES}
        narrow = _reading_route(self.plan(), texts, _READING_POLICIES,
                                receipt_status="LOCATED")
        broad = _reading_route(self.plan(paths=["tools/ci_domain_certification.py"]),
                               texts, _READING_POLICIES, receipt_status="LOCATED")
        self.assertEqual(narrow["status"], "SCOPED_EXACT")
        phase = "PHASE_CERTIFICATION.md"
        self.assertIn("BEFORE_READY", narrow["partial_documents"][phase]["ranges"])
        self.assertEqual(broad["partial_documents"][phase]["ranges"],
                         {"BEFORE_EDIT": [[1, len(texts[phase].splitlines())]]})
        self.assertLess(narrow["before_edit_characters"], broad["before_edit_characters"])
        self.assertIn("before editing", narrow["rule"])

class RetainedReadingTests(unittest.TestCase):
    def test_exact_hash_and_ranges_only(self):
        receipt = {"status": "LOCATED", "documents": [
            {"path": "rules.md", "sha256": "a" * 64, "line_count": 8},
            {"path": "AGENTS.md", "sha256": "b" * 64, "line_count": 2}],
            "reading_route": {"status": "SCOPED_EXACT", "partial_documents": {
                "rules.md": {"ranges": {"BEFORE_EDIT": [[1, 3], [6, 8]]}}}}}
        retained = {"schema_version": 1, "same_active_context": True, "documents": [
            {"path": "rules.md", "sha256": "a" * 64, "ranges": [[2, 6]]},
            {"path": "AGENTS.md", "sha256": "b" * 64, "ranges": [[1, 2]]}]}
        result = reading_delta(receipt, retained)
        self.assertEqual(result["required_lines"], 8)
        self.assertEqual(result["declared_retained_lines"], 5)
        self.assertEqual(result["pending"], [
            {"path": "rules.md", "sha256": "a" * 64, "ranges": [[1, 1], [7, 8]]}])
        self.assertFalse(result["previous_evidence_reused"])
        self.assertEqual(result["provider_read"], "NOT_VERIFIED")
        for changed in (None, {**retained, "same_active_context": False},
                        {**retained, "documents": retained["documents"] * 2}):
            self.assertEqual(reading_delta(receipt, changed)["declared_retained_lines"], 0)
        broken = deepcopy(retained)
        broken["documents"][0]["sha256"] = "c" * 64
        self.assertEqual(reading_delta(receipt, broken)["declared_retained_lines"], 2)
        broken = deepcopy(retained)
        broken["documents"][0]["ranges"] = [[True, 8]]
        self.assertEqual(reading_delta(receipt, broken)["declared_retained_lines"], 2)
        receipt["reading_route"] = {"status": "FULL"}
        self.assertEqual(reading_delta(receipt, retained)["required_lines"], 10)


class RuleBundleTests(unittest.TestCase):
    def test_exact_unicode_crlf_bundle_delta_and_stale_rejection(self):
        state = {"head": "a" * 40, "dirty": False, "dirty_digest": ""}
        raw = "Règle 1\r\nRègle 2\r\nDifférée\r\nFin\r\n".encode("utf-8")
        digest = sha256(raw).hexdigest()
        required = "Règle 1\r\nRègle 2\r\nFin\r\n"
        report = {"schema_version": 1, "protocol": PROTOCOL, "action": "plan",
                  "status": "READY", "exit_code": 0, "base_ref": "HEAD",
                  "edit_contract": {"planned_paths": ["tools/example.py"]},
                  "exact_sha": state["head"], "worktree": {"dirty": False, "dirty_digest": ""},
                  "startup_preflight": {"status": "PASS"},
                  "rule_receipt": {"status": "LOCATED", "unavailable": [], "documents": [
                      {"path": "rules.md", "sha256": digest, "line_count": 4,
                       "characters": len(raw.decode("utf-8")), "utf8_bytes": len(raw)}],
                      "reading_route": {"status": "SCOPED_EXACT",
                          "before_edit_characters": len(required),
                          "before_edit_utf8_bytes": len(required.encode("utf-8")),
                          "partial_documents": {
                              "rules.md": {"ranges": {"BEFORE_EDIT": [[1, 2], [4, 4]]}}}}}}
        retained = {"schema_version": 1, "same_active_context": True, "documents": [
            {"path": "rules.md", "sha256": digest, "ranges": [[1, 1]]}]}
        with tempfile.TemporaryDirectory() as folder, mock.patch(
                "tools.atlas_doctor_lib.agent_protocol.git_state", return_value=state):
            root = Path(folder)
            path = root / "rules.md"
            path.write_bytes(raw)
            bundle = rule_reading_bundle(root, report, retained)
            ranges = bundle["documents"][0]["ranges"]
            self.assertEqual(ranges, [
                {"lines": [2, 2], "text": "Règle 2\r\n"},
                {"lines": [4, 4], "text": "Fin\r\n"}])
            self.assertEqual(bundle["text_characters"], len("Règle 2\r\nFin\r\n"))
            self.assertEqual(bundle["text_utf8_bytes"], len("Règle 2\r\nFin\r\n".encode("utf-8")))
            self.assertEqual(bundle["provider_read"], "NOT_VERIFIED")
            self.assertEqual(bundle["declared_retained_lines"], 1)
            self.assertEqual(bundle["required_characters"], len(required))
            self.assertEqual(bundle["declared_retained_characters"], len("Règle 1\r\n"))
            self.assertEqual(bundle["declared_retained_utf8_bytes"], len("Règle 1\r\n".encode("utf-8")))
            self.assertEqual(bundle["base_ref"], "HEAD")
            self.assertEqual(bundle["planned_paths"], ["tools/example.py"])
            self.assertEqual(bundle["receipt_sha256"], sha256(json.dumps(
                report["rule_receipt"], sort_keys=True, ensure_ascii=False,
                separators=(",", ":")).encode("utf-8")).hexdigest())
            rendered = render_rule_reading_bundle(bundle)
            self.assertIn(bundle["receipt_sha256"], rendered)
            self.assertIn("tools/example.py", rendered)
            self.assertIn("Règle 2\r\n", rendered)
            self.assertIn("Fin\r\n", rendered)
            self.assertNotIn("Différée", rendered)
            self.assertIn(digest, rendered)
            for changed in ({**report, "status": "REVIEW"},
                            {**report, "exact_sha": "b" * 40},
                            {**report, "schema_version": 2},
                            {**report, "edit_contract": {"planned_paths": []}}):
                with self.assertRaises(ValueError):
                    rule_reading_bundle(root, changed)
            inconsistent = deepcopy(report)
            inconsistent["rule_receipt"]["reading_route"]["before_edit_characters"] += 1
            with self.assertRaises(ValueError):
                rule_reading_bundle(root, inconsistent)
            path.write_bytes(raw + b"changed")
            with self.assertRaises(ValueError):
                rule_reading_bundle(root, report)
            traversal = deepcopy(report)
            traversal["rule_receipt"]["documents"][0]["path"] = "../rules.md"
            with self.assertRaises(ValueError):
                rule_reading_bundle(root, traversal)


class StartupPreflightTests(unittest.TestCase):
    def test_grouped_preflight_quality_and_fail_closed_context(self):
        from types import SimpleNamespace
        state = {"head": "a" * 40, "branch": "work", "dirty": False,
                 "dirty_digest": "", "status_lines": [], "remote": ""}
        args = SimpleNamespace(paths=["tools/ai_context.py"], structural=False,
                               quality="best", received_rules=None)
        root = Path(__file__).resolve().parents[1]
        fixture = {"status": "READY", "exit_code": 0, "exact_sha": state["head"],
                   "worktree": {"dirty": False, "dirty_digest": ""},
                   "ai_tool_workflow": {"doctor_status": "READY", "doctor_exit_code": 0}}
        for stale, drift in ((False, False), (True, False), (False, True)):
            with self.subTest(stale=stale, drift=drift):
                report = deepcopy(fixture)
                with mock.patch("tools.atlas_doctor.git_state",
                                return_value={**state, "dirty": drift}), mock.patch(
                    "tools.ai_context.startup_context",
                    return_value={"status": "BLOCKED" if stale else "PASS",
                                  "index_current": not stale}) as context:
                    atlas_doctor._attach_startup_preflight(root, args, report, state)
                context.assert_called_once_with(root, head=state["head"])
                self.assertEqual(report["startup_preflight"]["doctor_status"], "READY")
                self.assertEqual(report["startup_preflight"]["work_card"]["selected_quality"], "best")
                self.assertEqual(report["startup_preflight"]["work_card"]["doctor_validation"], "independent")
                self.assertEqual(report["status"], "REVIEW" if stale or drift else "READY")
                self.assertEqual(report["ai_tool_workflow"]["doctor_status"], report["status"])


class RealReadingScenarioTests(unittest.TestCase):
    def test_real_plan_scenarios_preserve_verdict_and_measure_transport(self):
        from types import SimpleNamespace
        root = Path(__file__).resolve().parents[1]
        cases = (
            ("character", ["app/services/character_order_service.py"], False),
            ("multi_scope", ["app/services/maps/map_manifest.py", "app/ui/components.py"], False),
            ("context", ["tools/ai_context.py"], False),
            ("structural", ["tools/ai_context.py"], True),
            ("unknown", ["unmapped/example.txt"], False),
        )
        def size(value):
            return len(json.dumps(value, ensure_ascii=False, separators=(",", ":")) + "\n")
        for name, paths, structural in cases:
            with self.subTest(scenario=name):
                args = SimpleNamespace(agent_action="plan", paths=paths, base_ref="HEAD",
                                       structural=structural, level=None, run_tests=False,
                                       max_tests=8, timeout_seconds=90, startup=True,
                                       quality="best", received_rules=None, include_rules=True)
                # One actual plan per scenario. Project views of that same plan.
                grouped = atlas_doctor.command_agent(root, args)
                self.assertIn(grouped["status"], ("READY", "REVIEW", "BLOCKED"))
                self.assertIn("rule_receipt", grouped, grouped.get("reason"))
                self.assertEqual(grouped["startup_preflight"]["status"], "PASS")
                self.assertEqual(grouped["startup_preflight"]["work_card"]["selected_quality"], "best")
                report = {key: value for key, value in grouped.items()
                          if key not in {"startup_preflight", "reading_bundle"}}
                receipt = report["rule_receipt"]
                self.assertEqual(receipt["status"], "LOCATED")
                route = receipt["reading_route"]
                view = compact_agent_plan(report)
                for key in ("status", "exit_code", "edit_contract", "selected_checks",
                            "rule_receipt", "ai_tool_workflow", "certification"):
                    self.assertEqual(view[key], report[key])
                self.assertFalse(report["certification"]["full_certified"])
                if report["status"] != "READY" or structural:
                    self.assertEqual(route["status"], "FULL")
                if report["status"] != "READY":
                    self.assertNotIn("reading_bundle", grouped)
                if name == "unknown":
                    self.assertNotEqual(report["status"], "READY")
                self.assertLessEqual(route["before_edit_utf8_bytes"], route["full_utf8_bytes"])
                grouped_plan = {key: value for key, value in grouped.items()
                                if key != "reading_bundle"}
                startup_view = compact_agent_plan(grouped_plan)
                startup_legacy = compact_agent_plan(grouped_plan, startup_tables=False)
                for key in ("status", "exit_code", "edit_contract", "selected_checks",
                            "rule_receipt", "certification", "startup_preflight"):
                    self.assertEqual(startup_view[key], grouped_plan[key])
                workflow = dict(startup_view["ai_tool_workflow"])
                recommendations = workflow.get("oss_recommendations")
                if isinstance(recommendations, dict):
                    workflow["oss_recommendations"] = [
                        {**recommendations.get("shared", {}),
                         **dict(zip(recommendations["columns"], row, strict=True))}
                        for row in recommendations["rows"]]
                self.assertEqual(workflow, grouped_plan["ai_tool_workflow"])
                if report["status"] == "READY":
                    bundle = grouped["reading_bundle"]
                    self.assertEqual(bundle["text_characters"], route["before_edit_characters"])
                    self.assertEqual(bundle["text_utf8_bytes"], route["before_edit_utf8_bytes"])
                    retained = {"schema_version": 1, "same_active_context": True,
                                "documents": [{"path": row["path"], "sha256": row["sha256"],
                                               "ranges": [part["lines"] for part in row["ranges"]]}
                                              for row in bundle["documents"]]}
                    repeat = rule_reading_bundle(root, grouped_plan, retained)
                    self.assertEqual(repeat["text_characters"], 0)
                    self.assertEqual(repeat["declared_retained_lines"], bundle["required_lines"])
                    self.assertEqual(repeat["declared_retained_characters"], bundle["text_characters"])
                    self.assertEqual(repeat["declared_retained_utf8_bytes"], bundle["text_utf8_bytes"])
                    self.assertEqual(repeat["receipt_sha256"], bundle["receipt_sha256"])
                    rendered = render_rule_reading_bundle(bundle)
                    print("GROUPED_READING_SCENARIO " + json.dumps({
                        "exact_sha": grouped["exact_sha"], "scenario": name,
                        "legacy_compact_chars": size(startup_legacy),
                        "startup_compact_chars": size(startup_view),
                        "first_text_chars": bundle["text_characters"],
                        "bundle_json_chars": size(bundle),
                        "bundle_text_transport_chars": len(rendered),
                        "cold_plan_plus_text_transport_chars": size(startup_view) + len(rendered),
                        "required_lines": bundle["required_lines"],
                        "repeat_text_chars_if_all_retained": repeat["text_characters"],
                        "provider_read": "NOT_VERIFIED",
                    }, ensure_ascii=False, separators=(",", ":")))
                print("READING_SCENARIO " + json.dumps({
                    "name": name, "exact_sha": report.get("exact_sha"),
                    "dirty": report.get("worktree", {}).get("dirty"),
                    "status": report["status"], "risk": report["selected_checks"]["risk"],
                    "level": report["selected_checks"]["level"],
                    "route": route["status"], "reason": route.get("reason"),
                    "rule_paths": [row["path"] for row in receipt["documents"]],
                    "rule_chars_full": route["full_characters"],
                    "rule_chars_before_edit": route["before_edit_characters"],
                    "json_chars_full": len(json.dumps(report, ensure_ascii=False, indent=2) + "\n"),
                    "json_chars_compact": size(view),
                    "provider_tokens": "NOT_MEASURED",
                }, ensure_ascii=False, separators=(",", ":")))


if __name__ == "__main__":
    unittest.main()

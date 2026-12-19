from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from tools import agent


ROOT = Path(__file__).resolve().parents[1]


class AgentScopeTestMappingTests(unittest.TestCase):
    def test_current_scope_test_map_is_explicit_and_resolves_existing_modules(self) -> None:
        context_map = agent._load_context_map(ROOT)
        self.assertEqual(len(context_map["scopes"]), 24)
        self.assertEqual(agent._scope_test_mapping_errors(ROOT, context_map), [])
        self.assertTrue(all("test_entries" in config for config in context_map["scopes"].values()))

    def test_public_docs_have_owned_paths_and_targeted_contract_tests(self) -> None:
        paths = ["README.md", "docs/CONTRIBUTING.md"]
        payload = agent.impact_payload(ROOT, paths)

        self.assertEqual(payload["scopes"], ["project_docs"])
        self.assertEqual(payload["unowned_paths"], [])
        self.assertEqual(payload["ambiguous_paths"], [])
        for path in paths:
            with self.subTest(path=path):
                self.assertEqual(payload["ownership"][path]["status"], "OWNED")
                self.assertEqual(payload["ownership"][path]["primary_scope"], "project_docs")
        self.assertEqual(
            payload["scope_tests"],
            ["tests.test_ai_context", "tests.test_agent_scope_tests"],
        )

    def test_inspect_exposes_scope_tests_without_inventing_placeholder_tests(self) -> None:
        guide = agent.inspect_scope(ROOT, "encyclopedia_guide")
        self.assertIn("tests.test_guide_ultime_manual_prerequisites", guide["test_entries"])
        self.assertIn("tests.test_guide_ultime_final_coverage_catalog", guide["test_entries"])

        bestiary = agent.inspect_scope(ROOT, "encyclopedia_bestiary")
        self.assertEqual(bestiary["implementation"], "placeholder")
        self.assertEqual(bestiary["test_entries"], [])

    def test_impact_prioritizes_scope_tests_before_generic_fallbacks(self) -> None:
        path = "app/modules/encyclopedia/views/guides_view.py"
        payload = agent.impact_payload(ROOT, [path])

        self.assertEqual(payload["scopes"], ["encyclopedia_guide"])
        self.assertEqual(
            payload["scope_tests"][:2],
            [
                "tests.test_guide_ultime_manual_prerequisites",
                "tests.test_guide_ultime_final_coverage_catalog",
            ],
        )
        self.assertEqual(payload["recommended_tests"][: len(payload["scope_tests"])], payload["scope_tests"])

    def test_guide_import_pipeline_has_one_exact_scope_owner(self) -> None:
        paths = [
            "app/modules/encyclopedia/models/guide.py",
            "app/modules/encyclopedia/services/guide_trusted_source_package.py",
            "app/modules/encyclopedia/views/shared_manual_guide_view.py",
            "tools/atlas_guide_package_publisher.py",
            "tests/test_atlas_guide_package_publisher.py",
            "docs/guides/ATLAS_GUIDE_CONFORMITY.md",
            "docs/guides/archive/pr-363-history-2026-12-01.md",
        ]

        payload = agent.impact_payload(ROOT, paths)

        self.assertEqual(payload["unowned_paths"], [])
        self.assertEqual(payload["ambiguous_paths"], [])
        for path in paths:
            with self.subTest(path=path):
                self.assertEqual(payload["ownership"][path]["status"], "OWNED")
                self.assertEqual(
                    payload["ownership"][path]["primary_scope"],
                    "encyclopedia_guide",
                )

    def test_development_lot_selector_has_one_quality_owner_and_test(self) -> None:
        paths = ["tools/doctor_dev_lot.py", "tests/test_doctor_dev_lot.py"]
        payload = agent.impact_payload(ROOT, paths)
        self.assertEqual(payload["scopes"], ["quality_ci"])
        self.assertEqual(payload["unowned_paths"], [])
        self.assertEqual(payload["ambiguous_paths"], [])
        for path in paths:
            with self.subTest(path=path):
                self.assertEqual(payload["ownership"][path]["status"], "OWNED")
                self.assertEqual(payload["ownership"][path]["primary_scope"], "quality_ci")
                self.assertEqual(payload["ownership"][path]["primary_anchor"], path)
        self.assertEqual(payload["scope_tests"].count("tests.test_doctor_dev_lot"), 1)
        quality = agent.inspect_scope(ROOT, "quality_ci")
        self.assertEqual(quality["canonical_entries"].count(paths[0]), 1)
        self.assertEqual(quality["test_entries"].count("tests.test_doctor_dev_lot"), 1)
        unreviewed = agent.ownership_payload(ROOT, ["tools/unknown_dev_lot.py"])
        self.assertEqual(unreviewed["unowned_paths"], ["tools/unknown_dev_lot.py"])

    def test_shared_test_helpers_have_one_infrastructure_owner(self) -> None:
        ownership = agent.impact_payload(ROOT, ["tests/helpers.py"])["ownership"]
        self.assertEqual(ownership["tests/helpers.py"]["status"], "OWNED")
        self.assertEqual(ownership["tests/helpers.py"]["primary_scope"], "quality_ci")

    def test_shell_consumers_and_tool_contracts_have_exact_owners(self) -> None:
        owners = {
            "app/modules/encyclopedia/tools/benchmark_guides_performance.py": "encyclopedia_guide",
            "app/session_manager.py": "startup_lifecycle",
            "app/session_manager_pyside.py": "startup_lifecycle",
            "tests/test_almanax_service.py": "home",
            "tests/test_application_runtime_characterization.py": "startup_lifecycle",
            "tests/test_character_hotkey_mapping.py": "input_hotkeys",
            "tests/test_craft_minimal_lazy.py": "craft",
            "tests/test_encyclopedia_on_demand_loading.py": "encyclopedia_shell",
            "tests/test_functional_preload_v2.py": "startup_lifecycle",
            "tests/test_popup_interaction_inventory.py": "shared_ui",
            "tests/test_pyside_shell.py": "shared_ui",
            "tests/test_quest_character_class_icon_identity.py": "encyclopedia_quests",
            "tests/test_shell_reliability.py": "startup_lifecycle",
            "tests/test_startup_resource_contracts.py": "startup_lifecycle",
            "tests/test_ui_foundation.py": "shared_ui",
            "tests/test_agent_graph.py": "quality_ci",
            "tests/test_tool_audit.py": "quality_ci",
            "tests/test_tool_catalog.py": "quality_ci",
            "tools/benchmark_phase8_preload.py": "quality_ci",
            "tools/doctor_quick_app_probe.py": "quality_ci",
            "scripts/windows/quest_assets.py": "quality_ci",
            "tests/test_distribution_quest_assets.py": "quality_ci",
            "docs/plans/atlas-v4-08-doctor-ci.md": "project_docs",
        }
        ownership = agent.ownership_payload(ROOT, owners)
        self.assertEqual(ownership["status"], "PASS")
        context_map = agent._load_context_map(ROOT)
        for path, scope in owners.items():
            with self.subTest(path=path):
                self.assertEqual(ownership["paths"][path]["primary_scope"], scope)
                self.assertEqual(ownership["paths"][path]["primary_anchor"], path)
                if path.startswith("tests/"):
                    module = "tests." + Path(path).stem
                    self.assertIn(module, context_map["scopes"][scope]["test_entries"])
        unknown = agent.ownership_payload(ROOT, ["tests/test_unreviewed_shell_consumer.py"])
        self.assertEqual(unknown["unowned_paths"], ["tests/test_unreviewed_shell_consumer.py"])

    def test_mapping_validation_rejects_missing_and_invalid_test_modules(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "tests").mkdir()
            (root / "tests/test_present.py").write_text("", encoding="utf-8")
            context_map = {
                "scopes": {
                    "demo": {
                        "test_entries": [
                            "tests.test_present",
                            "tests.test_missing",
                            "not_tests.module",
                        ]
                    },
                    "implicit": {},
                }
            }

            errors = agent._scope_test_mapping_errors(root, context_map)

        self.assertIn("demo: missing test module tests.test_missing", errors)
        self.assertIn("demo: invalid test module not_tests.module", errors)
        self.assertIn("implicit: test_entries must be an explicit list", errors)


if __name__ == "__main__":
    unittest.main()

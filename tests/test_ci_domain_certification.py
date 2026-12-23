from __future__ import annotations

import re
import unittest
from pathlib import Path
from unittest.mock import patch
from subprocess import CalledProcessError

from tools.test_audit import registry
from tools.ci_domain_certification import (
    plan_domains, owners_for, exact_git_diff, DOMAINS, SCOPE_DOMAINS, scope_owners_at,
)

B = "a" * 40
H = "b" * 40


class ModularDomainRoutingTests(unittest.TestCase):
    def test_reviewed_pr365_paths_are_routed_without_waiving_removal_review(self):
        network_owners = {"startup", "identity", "quests", "guides", "data", "ui", "organizer"}
        paths = {
            ".ai/scopes/encyclopedia_shell.yaml": {"ci"},
            ".ai/scopes/network_capture.yaml": {"ci"},
            ".ai/scopes/startup_lifecycle.yaml": {"ci"},
            "app/modules/encyclopedia/views/encyclopedia_bootstrap_views.py": {
                "startup", "quests", "guides", "ui",
            },
            "app/modules/encyclopedia/views/guide_home_image_cache.py": {"guides", "ui"},
            "app/network/controller.py": network_owners,
            "app/network/events.py": network_owners,
            "app/network/mapping_manifest.py": network_owners,
            "app/network/transport.py": network_owners,
            "app/network/wire.py": network_owners,
            "tests/test_known_session_recovery.py": network_owners,
            "tests/test_network_controller.py": network_owners,
            "tests/test_network_transport.py": network_owners,
            "tests/test_network_wire.py": network_owners,
            "tools/atlas_mutation.py": {"ci"},
        }
        for path, domains in paths.items():
            with self.subTest(path=path):
                self.assertEqual(owners_for(path), frozenset(domains))
        self.assertEqual(owners_for("app/network/unreviewed_runtime.py"), frozenset())
        for neighbor in ("app/network/events_future.py", "app/network/mapping_manifest_future.py"):
            self.assertEqual(owners_for(neighbor), frozenset())
            self.assertEqual(self.route([neighbor])["status"], "BLOCKED")
        deleted = ["app/modules/encyclopedia/views/guide_home_image_cache.py"]
        plan = plan_domains(base_sha=B, candidate_sha=H, paths=list(paths), deleted=deleted)
        self.assertEqual(plan["unknown_paths"], [])
        self.assertIn("REMOVAL_OR_RENAME_REQUIRES_REVIEW", plan["reasons"])

    def test_unowned_path_inherits_its_scope_domains_united_over_base_and_head(self):
        path = "app/core/unreviewed_scope_member.py"
        self.assertEqual(owners_for(path), frozenset())
        self.assertEqual(self.route([path])["status"], "BLOCKED")
        plan = plan_domains(base_sha=B, candidate_sha=H, paths=[path],
                            scope_owners=({path: "craft"}, {path: "equipment"}))
        self.assertEqual(plan["status"], "READY_TO_EXECUTE")
        self.assertEqual(set(plan["domains"]), SCOPE_DOMAINS["craft"] | {"ui"})
        self.assertEqual(plan["scope_routed_paths"], [path])
        # A scope without a reviewed domain line, or no scope, stays unknown.
        for owners in (({path: "new_unreviewed_scope"},), ({},)):
            blocked = plan_domains(base_sha=B, candidate_sha=H, paths=[path], scope_owners=owners)
            self.assertEqual(blocked["unknown_paths"], [path])

    def test_explicit_owner_rules_win_over_scope_routing(self):
        path = "tools/atlas_mutation.py"
        plan = plan_domains(base_sha=B, candidate_sha=H, paths=[path],
                            scope_owners=({path: "equipment"},))
        self.assertEqual(plan["domains"], ["ci"])
        self.assertEqual(plan["scope_routed_paths"], [])

    def test_every_reviewed_scope_line_names_a_real_scope_and_known_domains(self):
        from pathlib import Path
        scopes = {p.stem for p in (Path(__file__).resolve().parents[1] / ".ai" / "scopes").glob("*.yaml")}
        self.assertLessEqual(set(SCOPE_DOMAINS), scopes)
        for scope, domains in SCOPE_DOMAINS.items():
            with self.subTest(scope=scope):
                self.assertTrue(domains)
                self.assertLessEqual(domains, set(DOMAINS))

    def test_scope_owners_are_read_from_the_exact_commit_tree(self):
        import subprocess
        head = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True,
                              text=True, check=True).stdout.strip()
        owners = scope_owners_at(head, ["tools/agent.py", "no/such/unscoped_file.py"])
        self.assertEqual(owners.get("tools/agent.py"), "quality_ci")
        self.assertNotIn("no/such/unscoped_file.py", owners)
        with self.assertRaises(ValueError):
            scope_owners_at("HEAD", ["tools/agent.py"])

    def test_runtime_regression_contracts_keep_all_reviewed_consumers(self):
        domains = {"organizer", "guides", "identity", "data", "ui", "startup"}
        path = "tests/test_runtime_regression_contracts.py"
        self.assertEqual(owners_for(path), frozenset(domains))
        plan = self.route([path])
        self.assertEqual(set(plan["domains"]), domains)
        self.assertEqual(plan["unknown_paths"], [])
        unknown = "tests/test_runtime_unreviewed_contracts.py"
        self.assertEqual(owners_for(unknown), frozenset())
        self.assertEqual(self.route([unknown])["status"], "BLOCKED")

    def test_dev_runtime_entry_has_exact_startup_and_ui_owners(self):
        paths = ["app/dev_runtime.py", "tests/test_dev_runtime.py"]
        for path in paths:
            self.assertEqual(owners_for(path), frozenset({"startup", "ui"}))
        plan = self.route(paths)
        self.assertEqual(set(plan["domains"]), {"startup", "ui"})
        self.assertEqual(plan["unknown_paths"], [])
        for unknown in ("app/dev_runtime_future.py", "tests/test_dev_runtime_future.py"):
            self.assertEqual(owners_for(unknown), frozenset())
            self.assertEqual(self.route([unknown])["status"], "BLOCKED")

    def test_preload_priority_and_shell_reliability_have_exact_owners(self):
        self.assertEqual(owners_for("app/background_work.py"),
                         frozenset({"startup", "ui", "craft", "quests", "guides"}))
        self.assertEqual(owners_for("tests/test_shell_reliability.py"),
                         frozenset({"startup", "ui", "craft"}))
        plan = self.route(["app/background_work.py", "tests/test_shell_reliability.py"])
        self.assertEqual(plan["unknown_paths"], [])
        for unknown in ("app/background_work_future.py", "tests/test_shell_reliability_future.py"):
            self.assertEqual(owners_for(unknown), frozenset())
            self.assertEqual(self.route([unknown])["status"], "BLOCKED")

    def test_inherited_pyside_shell_base_keeps_all_real_consumer_owners(self):
        fixture = "tests/_pyside_shell_base.py"
        domains = {"craft", "quests", "guides", "ui", "startup",
                   "identity", "data", "organizer"}
        self.assertEqual(owners_for(fixture), frozenset(domains))
        plan = self.route([fixture])
        self.assertEqual(plan["status"], "READY_TO_EXECUTE")
        self.assertEqual(set(plan["domains"]), domains)
        self.assertEqual(plan["unknown_paths"], [])
        # Only this audited inherited shell fixture is allowed; future
        # private test helpers must still fail closed.
        unknown = "tests/_pyside_unreviewed_base.py"
        self.assertEqual(owners_for(unknown), frozenset())
        self.assertEqual(self.route([unknown])["status"], "BLOCKED")

    def test_organizer_shared_visual_host_has_exact_qt_owner(self):
        source = "app/pages/organizer/organizer_ui.py"
        test = "tests/test_organizer_ui.py"
        owners = frozenset({"organizer", "ui", "identity"})
        self.assertEqual(owners_for(source), owners)
        self.assertEqual(owners_for(test), owners)
        plan = self.route([source, test])
        self.assertEqual(plan["status"], "READY_TO_EXECUTE")
        self.assertEqual(set(plan["domains"]), set(owners))
        # The generic "ui_" fallback is intentional; this neighbor has
        # no reviewed Organizer/identity owner and must remain blocked.
        unreviewed = "tests/test_organizer_unreviewed.py"
        self.assertEqual(owners_for(unreviewed), frozenset())
        self.assertEqual(self.route([unreviewed])["status"], "BLOCKED")

    def test_shared_components_have_exact_qt_owner(self):
        source = "app/ui/components.py"
        test = "tests/test_components.py"
        self.assertEqual(owners_for(source), frozenset({"ui"}))
        self.assertEqual(owners_for(test), frozenset({"ui"}))
        self.assertEqual(self.route([source, test])["status"], "READY_TO_EXECUTE")
        neighbor = "tests/test_components_unreviewed.py"
        self.assertEqual(owners_for(neighbor), frozenset())
        self.assertEqual(self.route([neighbor])["status"], "BLOCKED")

    def test_theme_direct_source_and_regression_have_exact_ui_ownership(self):
        source = "app/ui/theme.py"
        test = "tests/test_theme.py"
        self.assertEqual(owners_for(source), frozenset({"ui"}))
        self.assertEqual(owners_for(test), frozenset({"ui"}))
        self.assertEqual(
            self.route([source, test])["status"], "READY_TO_EXECUTE"
        )
        unknown = "tests/test_theme_unreviewed.py"
        self.assertEqual(owners_for(unknown), frozenset())
        self.assertEqual(self.route([unknown])["status"], "BLOCKED")

    def test_stdlib_unity_palette_test_has_exact_ui_ownership(self):
        source = "app/ui/unity_palette.py"
        test = "tests/test_unity_palette.py"
        self.assertEqual(owners_for(source), frozenset({"ui"}))
        self.assertEqual(owners_for(test), frozenset({"ui"}))
        self.assertEqual(
            self.route([source, test])["status"], "READY_TO_EXECUTE"
        )
        unrelated = "tests/test_unity_palette_extra.py"
        self.assertEqual(owners_for(unrelated), frozenset())
        self.assertEqual(self.route([unrelated])["status"], "BLOCKED")

    def test_reviewed_entity_link_and_home_network_status_keep_exact_owners(self):
        entity_owners = frozenset({"quests", "guides", "ui"})
        for path in (
            "app/modules/encyclopedia/widgets/achievement_entity_section.py",
            "tests/test_entity_link_roles.py",
        ):
            with self.subTest(path=path):
                self.assertEqual(owners_for(path), entity_owners)
        network_paths = (
            "app/core/network_presentation.py",
            "tests/test_network_home_status.py",
            "tests/test_home_page.py",
        )
        for network_path in network_paths:
            with self.subTest(path=network_path):
                self.assertEqual(
                    owners_for(network_path), frozenset({"startup", "ui", "identity"})
                )
        plan = self.route([
            "app/modules/encyclopedia/widgets/achievement_entity_section.py",
            "tests/test_entity_link_roles.py",
            *network_paths,
        ])
        self.assertEqual(plan["unknown_paths"], [])
        self.assertEqual(
            set(plan["domains"]),
            {"quests", "guides", "ui", "startup", "identity"},
        )
        # An adjacent unreviewed test cannot inherit these owners.
        for unreviewed in (
            "app/core/network_presentation_unreviewed.py",
            "tests/test_network_home_status_unreviewed.py",
            "tests/test_home_page_unreviewed.py",
            "tests/test_entity_link_roles_unreviewed.py",
            "app/modules/encyclopedia/widgets/achievement_entity_section_future.py",
        ):
            self.assertEqual(owners_for(unreviewed), frozenset())

    def test_shared_guide_row_source_and_direct_test_keep_both_owners(self):
        source = "app/modules/encyclopedia/views/shared_manual_guide_view.py"
        test = "tests/test_shared_manual_guide_view.py"
        domains = frozenset({"guides", "ui"})
        self.assertEqual(owners_for(source), domains)
        self.assertEqual(owners_for(test), domains)
        self.assertEqual(self.route([source, test])["status"], "READY_TO_EXECUTE")
        # The broad historical 'guide' test family is already classified;
        # this adjacent unreviewed manual helper has no approved owners.
        unknown = "tests/test_shared_manual_roadbook_unreviewed.py"
        self.assertEqual(owners_for(unknown), frozenset())
        self.assertEqual(self.route([unknown])["status"], "BLOCKED")

    def test_continuous_guide_route_panel_has_exact_guide_ui_ownership(self):
        source = "app/modules/encyclopedia/views/guide_continuous_route_panel.py"
        test = "tests/test_guide_continuous_route_panel.py"
        domains = frozenset({"guides", "ui"})
        self.assertEqual(owners_for(source), domains)
        self.assertEqual(owners_for(test), domains)
        report = self.route([source, test])
        self.assertEqual(report["status"], "READY_TO_EXECUTE")
        self.assertEqual(set(report["domains"]), set(domains))
        self.assertEqual(report["unknown_paths"], [])
        unreviewed = "app/modules/encyclopedia/views/guide_route_overlay.py"
        self.assertEqual(owners_for(unreviewed), frozenset())
        self.assertEqual(self.route([unreviewed])["status"], "BLOCKED")

    def test_shared_quest_detail_sheet_has_exact_three_domain_ownership(self):
        source = "app/modules/encyclopedia/widgets/quest_detail_view.py"
        regression = "tests/test_quest_detail_view.py"
        domains = frozenset({"quests", "guides", "ui"})
        self.assertEqual(owners_for(source), domains)
        self.assertEqual(owners_for(regression), domains)
        report = self.route([source, regression])
        self.assertEqual(report["status"], "READY_TO_EXECUTE")
        self.assertEqual(set(report["domains"]), set(domains))
        self.assertEqual(report["unknown_paths"], [])
        self.assertFalse(report["phase_certified"])
        # No sibling wildcard: unreviewed executable widgets remain blocked.
        unexpected = "app/modules/encyclopedia/widgets/quest_detail_overlay.py"
        self.assertEqual(owners_for(unexpected), frozenset())
        self.assertEqual(self.route([unexpected])["status"], "BLOCKED")

    def test_shared_text_requires_all_product_domains_without_unknown_wildcard(self):
        domains = {"craft", "quests", "guides", "ui", "startup",
                   "identity", "data", "organizer"}
        for path in ("app/core/text.py", "tests/test_core_text.py"):
            with self.subTest(path=path):
                self.assertEqual(owners_for(path), frozenset(domains))
                plan = self.route([path])
                self.assertEqual(set(plan["domains"]), domains)
                self.assertEqual(plan["unknown_paths"], [])
        self.assertEqual(owners_for("app/core/text_unreviewed.py"), frozenset())
        self.assertEqual(self.route(["app/core/text_unreviewed.py"])["status"], "BLOCKED")

    def route(self, paths, deleted=()):
        return plan_domains(base_sha=B, candidate_sha=H, paths=paths, deleted=list(deleted))

    def test_exact_organizer_qt_capture_scripts_keep_strict_ownership(self):
        # Only the two audited, synthetic, offscreen screenshot producers are
        # owned. A future arbitrary capture executable is still blocked.
        domains = frozenset({"organizer", "ui", "identity"})
        for path in ("tests/capture_organizer_ui.py",
                     "tests/capture_organizer_shell.py"):
            with self.subTest(path=path):
                self.assertEqual(owners_for(path), domains)
                plan = self.route([path])
                self.assertEqual(plan["status"], "READY_TO_EXECUTE")
                self.assertEqual(plan["unknown_paths"], [])
                self.assertFalse(plan["phase_certified"])
        unknown = "tests/capture_organizer_unreviewed.py"
        self.assertEqual(owners_for(unknown), frozenset())
        self.assertEqual(self.route([unknown])["status"], "BLOCKED")

    def test_reviewed_organizer_files_get_strict_cross_domain_ownership(self):
        # Neither an unrelated macro nor a future native hook gets a free pass.
        cases = {
            # Shared module: all existing consumers must stay in the plan.
            "app/constants.py": {"craft", "quests", "guides", "ui",
                                 "startup", "identity", "data", "organizer"},
            "app/core/profile_settings.py": {"organizer", "ui",
                                             "startup", "identity", "data"},
            "app/core/settings.py": {"organizer", "ui",
                                    "startup", "identity", "data"},
            "app/macros/zaap.py": {"organizer", "ui", "identity"},
            "app/macros/direction.py": {"organizer", "ui", "identity"},
            "app/macros/mirror_plan.py": {"organizer", "ui", "identity"},
            "app/macros/mirror_input.py": {"organizer", "ui", "identity"},
            "app/pages/organizer/radial_selection.py": {"organizer", "ui", "identity"},
            "app/pages/organizer/radial_overlay.py": {"organizer", "ui", "identity"},
            "app/core/runtime_state.py": {"organizer", "ui", "startup", "identity"},
            "app/input/mouse_hooks.py": {"organizer", "ui", "startup", "identity"},
            "app/pages/organizer_page.py": {"organizer", "ui", "startup", "identity"},
            "app/pages/organizer/character_sessions.py": {"organizer", "ui", "identity", "data"},
            "app/windows/clicks.py": {"organizer", "ui", "startup", "identity"},
            "tests/test_direction.py": {"organizer", "ui", "identity"},
            "tests/test_hotkeys.py": {"organizer", "ui", "startup", "identity"},
            "tests/test_input_tools.py": {"organizer", "ui", "identity"},
            "tests/test_runtime_state.py": {"organizer", "ui", "startup", "identity"},
            "tests/test_organizer_switch_click_profile.py": {"organizer", "ui", "identity"},
            "tools/benchmark_organizer_mirror_windows.py": {"ci", "organizer"},
            "tests/test_organizer_mirror_windows_benchmark.py": {"ci", "organizer"},
            "tools/organizer_mirror_log_report.py": {"ci", "organizer"},
            "tests/test_organizer_mirror_log_report.py": {"ci", "organizer"},
            "tests/test_organizer_sendinput.py": {"organizer", "ui", "identity"},
            "tests/test_organizer_macro_reliability.py": {"organizer", "ui", "identity"},
            "tests/test_organizer_favorite_inflight.py": {"organizer", "ui", "identity"},
            "tests/test_organizer_mirror_plan.py": {"organizer", "ui", "identity"},
            "tests/test_organizer_mirror_ui.py": {"organizer", "ui", "identity"},
            "tests/test_organizer_radial_overlay.py": {"organizer", "ui", "identity"},
            "tests/test_organizer_hotkey_capture.py": {"organizer", "ui", "identity"},
            "docs/organizer/radial-selector.md": {"organizer", "ui", "identity"},
            "docs/organizer/mirror-feasibility.md": {"organizer", "ui", "identity"},
        }
        for path, expected in cases.items():
            with self.subTest(path=path):
                self.assertEqual(owners_for(path), frozenset(expected))
                planned = self.route([path])
                self.assertEqual(planned["status"], "READY_TO_EXECUTE")
                self.assertEqual(planned["unknown_paths"], [])
                self.assertIn("organizer", planned["domains"])
                self.assertFalse(planned["phase_certified"])
        for unknown in ("app/macros/unreviewed.py",
                        "app/core/unreviewed_runtime.py",
                        "tests/test_organizer_unreviewed_backend.py"):
            with self.subTest(unknown=unknown):
                self.assertFalse(owners_for(unknown))
                self.assertEqual(self.route([unknown])["status"], "BLOCKED")
        # Generic Markdown is classified as advisory metadata by the existing
        # planner, not an executable unknown owner. Preserve that contract:
        # it must not silently acquire the Organizer domain.
        generic_doc = "docs/organizer/unreviewed-contract.md"
        self.assertFalse(owners_for(generic_doc))
        self.assertNotIn("organizer", self.route([generic_doc])["domains"])

    def test_shared_win32_and_storage_dependencies_keep_real_cross_domain_owners(self):
        reviewed = {
            "app/windows/focus.py":
                {"organizer", "ui", "startup", "identity"},
            "app/windows/unity_windows.py":
                {"organizer", "ui", "startup", "identity"},
            "app/storage.py":
                {"craft", "quests", "guides", "ui", "startup",
                 "identity", "data", "organizer"},
        }
        for path, expected in reviewed.items():
            with self.subTest(path=path):
                self.assertEqual(owners_for(path), frozenset(expected))
                plan = self.route([path])
                self.assertEqual(plan["status"], "READY_TO_EXECUTE")
                self.assertEqual(plan["unknown_paths"], [])
                self.assertEqual(set(plan["domains"]), expected)
                self.assertFalse(plan["phase_certified"])
        # No wildcard for future Win32 sender helpers or parallel stores.
        for unknown in ("app/windows/new_injector.py",
                        "app/windows/new_hooks.py",
                        "app/storage_unreviewed.py"):
            with self.subTest(path=unknown):
                self.assertFalse(owners_for(unknown))
                self.assertEqual(self.route([unknown])["status"], "BLOCKED")

    def test_all_reviewed_organizer_p0_tests_get_explicit_ownership(self):
        # These tests are real PR #325 files, not future hypothetical paths.
        reviewed = (
            "tests/test_character_hotkey_mapping.py",
            "tests/test_organizer_focus_preflight.py",
            "tests/test_organizer_focus_topmost.py",
            "tests/test_organizer_hook_stop_race.py",
            "tests/test_organizer_identity_overflow.py",
            "tests/test_organizer_macro_generation.py",
            "tests/test_organizer_mirror_focus_admission.py",
            "tests/test_organizer_next_character.py",
            "tests/test_organizer_numeric_hook_guards.py",
            "tests/test_organizer_persisted_hwnd.py",
            "tests/test_organizer_pointer_lease_epoch.py",
            "tests/test_organizer_speed_lease.py",
            "tests/test_organizer_speed_presets.py",
            "tests/test_organizer_stop_hotkey_priority.py",
            "tests/test_organizer_zaap_popup.py",
        )
        for path in reviewed:
            with self.subTest(path=path):
                self.assertEqual(
                    owners_for(path), frozenset({"organizer", "ui", "identity"})
                )
                routed = self.route([path])
                self.assertEqual(routed["status"], "READY_TO_EXECUTE")
                self.assertEqual(routed["unknown_paths"], [])
                self.assertEqual(
                    routed["domains"], ["ui", "identity", "organizer"],
                )
        lazy = "tests/test_managed_hooks_lazy.py"
        self.assertEqual(
            owners_for(lazy),
            frozenset({"organizer", "startup", "ui", "identity"}),
        )
        self.assertEqual(
            self.route(list(reviewed) + [lazy])["status"],
            "READY_TO_EXECUTE",
        )
        # Keep the intent of the strict closed-world owner registry intact.
        for unreviewed in (
            "tests/test_organizer_new_backend.py",
            "tests/test_managed_hooks_unreviewed.py",
            "app/input/new_win32_injector.py",
        ):
            with self.subTest(unreviewed=unreviewed):
                self.assertFalse(owners_for(unreviewed))
                self.assertEqual(
                    self.route([unreviewed])["status"], "BLOCKED",
                )

    def test_new_organizer_ai_scope_manifests_have_exact_ci_owner(self):
        manifests = (
            ".ai/scopes/organizer.yaml",
            ".ai/scopes/macro_runtime.yaml",
            ".ai/scopes/persistence_identity.yaml",
        )
        for path in manifests:
            with self.subTest(path=path):
                self.assertEqual(owners_for(path), frozenset({"ci"}))
                self.assertEqual(self.route([path])["status"], "READY_TO_EXECUTE")
        self.assertEqual(self.route(list(manifests))["domains"], ["ci"])
        self.assertFalse(owners_for(".ai/scopes/mirror_unreviewed.yaml"))
        self.assertEqual(self.route([".ai/scopes/mirror_unreviewed.yaml"])["status"], "BLOCKED")

    def test_cartography_and_travel_ai_scope_manifests_have_exact_ci_owner(self):
        manifests = [
            ".ai/scopes/cartography.yaml",
            ".ai/scopes/travel.yaml",
        ]
        for path in manifests:
            with self.subTest(path=path):
                self.assertEqual(owners_for(path), frozenset({"ci"}))
                self.assertEqual(self.route([path])["status"], "READY_TO_EXECUTE")
        plan = self.route(manifests)
        self.assertEqual(plan["status"], "READY_TO_EXECUTE")
        self.assertEqual(plan["domains"], ["ci"])
        self.assertEqual(plan["unknown_paths"], [])
        self.assertFalse(plan["tests_executed"])
        self.assertFalse(plan["full_suite_executed"])
        self.assertFalse(plan["phase_certified"])
        self.assertFalse(plan["merge_authorized"])
        unknown = ".ai/scopes/cartography_unreviewed.yaml"
        self.assertFalse(owners_for(unknown))
        self.assertEqual(self.route(manifests + [unknown])["status"], "BLOCKED")
        self.assertEqual(self.route(manifests, deleted=[manifests[0]])["status"], "BLOCKED")

    def test_doctor_pr_on_demand_exact_owner_and_contract(self):
        # New on-demand runner is CI-only. Unknown sibling executables stay
        # blocked until individually reviewed; the new contract test is owned.
        changed = [
            "tools/doctor_pr_on_demand.py",
            "tools/doctor_dev_lot.py",
            "tools/atlas_tools_on_demand.py",
            "tests/test_atlas_tools_on_demand.py",
            ".github/workflows/atlas-tools-on-demand.yml",
            "tests/test_doctor_pr_on_demand.py",
            ".github/workflows/atlas-doctor-on-demand.yml",
            "GRAPHIFY.md",  # Reviewed root Graphify agent contract.
        ]
        for path in changed:
            with self.subTest(path=path):
                self.assertEqual(owners_for(path), frozenset({"ci"}))
        self.assertEqual(self.route(changed)["status"], "READY_TO_EXECUTE")
        self.assertFalse(owners_for("tools/doctor_unreviewed_entry.py"))
        self.assertEqual(self.route(["tools/doctor_unreviewed_entry.py"])["status"], "BLOCKED")

    def test_delivery_contract_and_guard_are_ci_owned(self):
        for path in ("tools/ci_delivery_guard.py",
                     ".github/pull_request_template.md", "AGENTS.md",
                     ".github/workflows/delivery-guard.yml",
                     "tests/test_ci_delivery_guard.py"):
            self.assertEqual(owners_for(path), frozenset({"ci"}), path)

    def test_pr303_bundled_preloads_and_qt_ram_contracts_have_exact_owners(self):
        exact = {
            "scripts/windows/build_guide_rewards.py": {"ci", "startup", "guides", "data"},
            "scripts/windows/build_guide_routes.py": {"ci", "startup", "guides", "data"},
            "scripts/windows/build_quest_index.py": {"ci", "startup", "quests", "data"},
            "docs/performance/atlas-ram-inventory-v1.json": {"ci"},
            "docs/performance/pr303-audit-candidats-20261031.json": {"ci"},
            "docs/performance/pr303-audit-commits-20261031.json": {"ci"},
            "tests/test_organizer_layout.py": {"ui", "identity"},
            "tests/test_world_scan_async_loading.py": {"ui"},
            "tests/test_startup_preload_window_visibility.py": {"startup", "ui"},
        }
        for path, owners in exact.items():
            with self.subTest(path=path):
                self.assertEqual(owners_for(path), frozenset(owners))
        plan = self.route(list(exact))
        self.assertEqual(plan["status"], "READY_TO_EXECUTE")
        self.assertEqual(plan["unknown_paths"], [])
        self.assertFalse(plan["full_suite_executed"])
        for path in (
            "scripts/windows/build_unreviewed_cache.py",
            "docs/performance/new-ram-registry.json",
            "docs/performance/pr303-audit-unreviewed.json",
            "tests/test_unknown_layout.py",
        ):
            self.assertFalse(owners_for(path), path)
            self.assertEqual(self.route([path])["status"], "BLOCKED")

    def test_pr303_release_fallback_and_final_audit_paths_have_exact_owners(self):
        release_owners = {"ci", "craft", "quests", "guides", "ui", "startup", "data"}
        exact = {
            "app/cartography/map_asset_loader.py": {"ui", "data"},
            "tests/test_cartography_asset_readonly_fallback.py": {"ui", "data"},
            "scripts/windows/release_lfs_assets.py": release_owners,
            "scripts/windows/release_lfs_assets_lock.json": release_owners,
            "scripts/windows/runtime_visual_assets.py": release_owners,
            "scripts/windows/runtime_visual_assets_lock.json": release_owners,
            "tests/test_distribution_runtime_assets.py": release_owners,
            "tests/test_ganymede_live_cutover_inventory.py": {"guides", "data"},
            "tests/test_pr303_commit_audit.py": {"ci"},
            "tools/audit_pr303_commits.py": {"ci"},
            "tools/doctor_candidate_worklist.py": {"ci"},
        }
        for path, expected in exact.items():
            with self.subTest(path=path):
                self.assertEqual(owners_for(path), frozenset(expected))
        plan = self.route(list(exact))
        self.assertEqual(plan["status"], "READY_TO_EXECUTE")
        self.assertEqual(plan["unknown_paths"], [])
        for path in (
            "scripts/windows/unreviewed_release_assets.py",
            "app/cartography/unreviewed_loader.py",
            "tools/doctor_unreviewed_worklist.py",
        ):
            with self.subTest(path=path):
                self.assertFalse(owners_for(path))
                self.assertEqual(self.route([path])["status"], "BLOCKED")

    def test_pinned_quest_acquisition_and_regression_contract_have_exact_owners(self):
        expected = frozenset({"ci", "quests", "guides", "ui", "startup", "data"})
        paths = ["scripts/windows/quest_assets.py", "tests/test_distribution_quest_assets.py"]
        for path in paths:
            self.assertEqual(owners_for(path), expected, path)
        plan = self.route(paths)
        self.assertEqual(plan["status"], "READY_TO_EXECUTE")
        self.assertEqual(set(plan["domains"]), expected)
        self.assertEqual(owners_for("tests/test_distribution_quest_assets_unreviewed.py"),
                         frozenset({"quests"}))  # Existing test-name fallback unchanged.
        for path in ("scripts/windows/unreviewed_quest_assets.py",
                     "tests/test_distribution_asset_unreviewed.py"):
            self.assertFalse(owners_for(path), path)
            self.assertEqual(self.route([path])["status"], "BLOCKED")

    def test_expensive_windows_specialists_wait_for_ready_not_draft(self):
        from pathlib import Path
        workflows = Path(__file__).resolve().parents[1] / ".github/workflows"
        for name in (
            "atlas-short-full-app.yml",
            "atlas-exhaustive-benchmark.yml",
        ):
            with self.subTest(workflow=name):
                content = (workflows / name).read_text(encoding="utf-8")
                self.assertIn("ready_for_review", content)
                self.assertIn("workflow_call:", content)
                self.assertIn("workflow_dispatch:", content)
                self.assertIn(
                    "if: ${{ github.event_name != 'pull_request' || "
                    "github.event.pull_request.draft == false }}",
                    content,
                )
        focused = (workflows / "focused-qt.yml").read_text(encoding="utf-8")
        self.assertIn("types: [opened, synchronize, reopened, ready_for_review]", focused)
        self.assertIn("'guides') && github.event.pull_request.draft == false\n", focused)

    def test_pr303_late_preload_and_doctor_paths_have_reviewed_owners(self):
        # The exact seven unknown paths surfaced by the SHA-specific Draft
        # domain closure are cross-domain; a filename heuristic must not
        # silently convert a Success/Qt test into Craft-only coverage.
        expected = {
            "app/modules/encyclopedia/views/memory_bound_encyclopedia_page.py":
                {"quests", "guides", "ui", "startup"},
            "app/startup_cache_domain_worker.py":
                {"startup", "quests", "guides", "data"},
            "tests/test_encyclopedia_success_detail_prewarm.py":
                {"startup", "quests", "guides", "ui"},
            "tests/test_success_async_detail_runtime.py":
                {"quests", "guides", "ui"},
            "tools/benchmark_phase8_preload.py":
                {"ci", "startup", "quests", "guides", "ui"},
            "tools/doctor_scenario_runner.py": {"ci"},
            "tools/tool_catalog.py": {"ci"},
        }
        for path, owners in expected.items():
            with self.subTest(path=path):
                self.assertEqual(owners_for(path), frozenset(owners))
                self.assertEqual(self.route([path])["status"], "READY_TO_EXECUTE")
        plan = self.route(list(expected))
        self.assertEqual(plan["status"], "READY_TO_EXECUTE")
        self.assertEqual(plan["unknown_paths"], [])
        self.assertEqual(plan["domains"],
                         ["ci", "quests", "guides", "ui", "startup", "data"])
        self.assertFalse(plan["full_suite_executed"])
        self.assertFalse(plan["merge_authorized"])
        for unknown in (
            "app/startup_cache_unreviewed_worker.py",
            "app/modules/encyclopedia/views/memory_bound_unreviewed_page.py",
            "tests/test_success_unreviewed_runtime.py",
            "tools/benchmark_phase8_unreviewed.py",
            "tools/doctor_unknown_runner.py",
        ):
            with self.subTest(unknown=unknown):
                self.assertFalse(owners_for(unknown))
                self.assertEqual(self.route([unknown])["status"], "BLOCKED")

    def test_batch_quest_evidence_has_guide_and_startup_consumers(self):
        for path in (
            "app/quest_catalog_details.py",
            "app/modules/encyclopedia/providers/quest_provider.py",
        ):
            with self.subTest(path=path):
                self.assertEqual(owners_for(path), frozenset({"quests", "guides", "startup"}))
                self.assertEqual(self.route([path])["status"], "READY_TO_EXECUTE")
        self.assertFalse(owners_for("app/unreviewed_backend_details.py"))
        self.assertEqual(self.route(["app/unreviewed_backend_details.py"])["status"], "BLOCKED")

    def test_achievement_qt_view_has_cross_domain_ownership_without_wildcards(self):
        path = "app/modules/encyclopedia/views/achievements_view.py"
        self.assertEqual(owners_for(path), frozenset({"quests", "guides", "ui"}))
        result = self.route([path])
        self.assertEqual(result["status"], "READY_TO_EXECUTE")
        self.assertEqual(result["domains"], ["quests", "guides", "ui"])
        self.assertEqual(result["unknown_paths"], [])
        for unknown in (
            "app/modules/encyclopedia/views/achievements_unreviewed_view.py",
            "app/modules/encyclopedia/views/unknown_success_detail.py",
        ):
            self.assertFalse(owners_for(unknown))
            self.assertEqual(self.route([unknown])["status"], "BLOCKED")

    def test_pr365_scope_manifests_and_success_filter_have_exact_owners(self):
        manifests = (
            ".ai/scopes/craft.yaml",
            ".ai/scopes/encyclopedia_achievements.yaml",
            ".ai/scopes/encyclopedia_guide.yaml",
            ".ai/scopes/encyclopedia_quests.yaml",
            ".ai/scopes/shared_ui.yaml",
        )
        for path in manifests:
            with self.subTest(path=path):
                self.assertEqual(owners_for(path), frozenset({"ci"}))

        filter_panel = "app/modules/encyclopedia/widgets/filter_panel.py"
        filter_owners = frozenset({"quests", "guides", "ui"})
        self.assertEqual(owners_for(filter_panel), filter_owners)
        doctor_ui_test = "tests/test_doctor_ui_qt.py"
        self.assertEqual(owners_for(doctor_ui_test), frozenset({"ci", "ui"}))

        report = self.route([*manifests, filter_panel, doctor_ui_test])
        self.assertEqual(report["status"], "READY_TO_EXECUTE")
        self.assertEqual(report["unknown_paths"], [])
        self.assertEqual(set(report["domains"]), {"ci", *filter_owners})
        self.assertFalse(report["phase_certified"])

        for unknown in (
            ".ai/scopes/pr365_unreviewed.yaml",
            "app/modules/encyclopedia/widgets/filter_panel_unreviewed.py",
            "tests/test_unreviewed_oracle_contract.py",
        ):
            with self.subTest(unknown=unknown):
                self.assertEqual(owners_for(unknown), frozenset())
                self.assertEqual(self.route([unknown])["status"], "BLOCKED")

    def test_shell_consumer_scope_manifests_have_exact_ci_owners(self):
        paths = [".ai/scopes/home.yaml", ".ai/scopes/input_hotkeys.yaml"]
        for path in paths:
            self.assertEqual(owners_for(path), frozenset({"ci"}))
        report = self.route(paths)
        self.assertEqual(report["status"], "READY_TO_EXECUTE")
        self.assertEqual(report["domains"], ["ci"])
        self.assertFalse(report["phase_certified"])
        self.assertEqual(self.route([*paths, ".ai/scopes/home_unreviewed.yaml"])["status"], "BLOCKED")
        self.assertEqual(self.route(paths, deleted=[paths[0]])["status"], "BLOCKED")

    def test_doctor_performance_lab_has_exact_ci_ownership_only(self):
        paths = [
            "tools/atlas_doctor.py",
            "tools/atlas_perf_attribution.py",
            "tools/benchmark_atlas_exhaustive.py",
            "tests/test_atlas_exhaustive_benchmark.py",
            "tests/test_atlas_doctor_full_scope.py",
        ]
        for path in paths:
            with self.subTest(path=path):
                self.assertEqual(owners_for(path), frozenset({"ci"}))
        plan = self.route(paths + [
            "tools/atlas_doctor_lib/exhaustive_performance.py",
            "tests/test_doctor_exhaustive_performance.py",
            ".github/workflows/atlas-exhaustive-benchmark.yml",
        ])
        self.assertEqual(plan["status"], "READY_TO_EXECUTE")
        self.assertEqual(plan["domains"], ["ci"])
        self.assertEqual(plan["unknown_paths"], [])
        for unrelated in (
            "tools/benchmark_unreviewed.py", "tools/atlas_perf_unreviewed.py",
            "tests/test_atlas_exhaustive_unreviewed.py",
        ):
            self.assertFalse(owners_for(unrelated))
            self.assertEqual(self.route([unrelated])["status"], "BLOCKED")

    def test_doctor_agent_protocol_test_is_explicit_ci_owned(self):
        known = "tests/test_atlas_doctor_agent_protocol.py"
        unknown = "tests/test_atlas_doctor_unreviewed.py"
        self.assertEqual(owners_for(known), frozenset({"ci"}))
        self.assertEqual(self.route([known])["status"], "READY_TO_EXECUTE")
        self.assertEqual(self.route([known])["unknown_paths"], [])
        self.assertFalse(owners_for(unknown))
        self.assertEqual(self.route([unknown])["status"], "BLOCKED")

    def test_atlas_v4_ai_paths_are_ci_owned_without_opening_siblings(self):
        paths = [
            ".ai/scopes/distribution_launcher.yaml",
            ".ai/scopes/project_docs.yaml",
            "tools/agent_graph.py",
            "tests/test_agent_graph.py",
            "tests/test_agent_tool.py",
            "tools/tool_audit.py",
            "tests/test_tool_audit.py",
        ]
        for path in paths:
            with self.subTest(path=path):
                self.assertEqual(owners_for(path), frozenset({"ci"}))
        report = self.route(paths)
        self.assertEqual(report["status"], "READY_TO_EXECUTE")
        self.assertEqual(report["domains"], ["ci"])
        self.assertEqual(report["unknown_paths"], [])
        self.assertFalse(report["tests_executed"])
        self.assertFalse(report["merge_authorized"])
        for unknown in (
            ".ai/scopes/distribution_launcher_preview.yaml",
            ".ai/scopes/project_docs_unreviewed.yaml",
            "tools/agent_graph_unreviewed.py",
            "tools/tool_audit_unreviewed.py",
            "tests/test_tool_audit_unreviewed.py",
            "tests/test_agent_tool_unreviewed.py",
        ):
            with self.subTest(unknown=unknown):
                blocked = self.route(paths + [unknown])
                self.assertEqual(blocked["status"], "BLOCKED")
                self.assertEqual(blocked["unknown_paths"], [unknown])

    def test_audit_edit_keeps_all_changed_tests_and_requires_direct_contracts(self):
        from tools.ci_domain_certification import _changed_domain_test_paths

        changed = ["tools/tool_audit.py", "tests/test_agent_tool.py", "tests/test_tool_catalog.py"]
        self.assertEqual(_changed_domain_test_paths(changed), {
            "tests/test_agent_tool.py", "tests/test_tool_audit.py", "tests/test_tool_catalog.py",
        })
        self.assertEqual(_changed_domain_test_paths(["tools/agent_graph.py", "tests/test_agent_graph.py"]),
                         {"tests/test_agent_graph.py"})

    def test_reviewed_ai_skills_are_ci_owned_without_opening_unknown_paths(self):
        from tools.ci_domain_certification import REVIEWED_CI_INSTRUCTION_PATHS

        # All 11 new paths reuse the existing, canonical reviewed-path set.
        new_paths = (
            ".ai/context-map.yaml",
            ".ai/scopes/quality_ci.yaml",
            "tests/test_ai_workflow_skills.py",
            ".agents/skills/codebase-navigation/SKILL.md",
            ".agents/skills/dofus-data-provenance/SKILL.md",
            ".agents/skills/evidence-driven-validation/SKILL.md",
            ".agents/skills/performance-triage/SKILL.md",
            ".agents/skills/persistence-safety/SKILL.md",
            ".agents/skills/pyside6-qtwebengine/SKILL.md",
            ".agents/skills/root-cause-debugging/SKILL.md",
            ".agents/skills/safe-architecture-cleanup/SKILL.md",
        )
        self.assertEqual(len(set(new_paths)), len(new_paths))
        self.assertTrue(set(new_paths).issubset(REVIEWED_CI_INSTRUCTION_PATHS))
        for path in new_paths:
            with self.subTest(path=path):
                self.assertEqual(owners_for(path), frozenset({"ci"}))
        plan = self.route(list(new_paths) + [
            ".github/workflows/contracts.yml", ".ai/context_index.json",
        ])
        self.assertEqual(plan["status"], "READY_TO_EXECUTE")
        self.assertEqual(plan["unknown_paths"], [])
        self.assertEqual(plan["domains"], ["ci"])
        for path in (
            ".agents/skills/unreviewed/SKILL.md",
            ".agents/skills/unreviewed/execute.py",
            ".ai/scopes/unreviewed.yaml",
            "tests/test_unknown_ai_workflow.py",
        ):
            self.assertFalse(owners_for(path), path)
            self.assertEqual(self.route([path])["status"], "BLOCKED", path)

    def test_ci_router_ui_exclusion_requires_independent_import_evidence(self):
        # Real UI classifier, not a caller-supplied UI_NONE stub. This regression
        # covers the Draft diagnostic that previously reported UNMAPPED_DEPENDENCY.
        from tools.atlas_doctor_lib.ci_orchestrator import select_workflows
        from tools.atlas_doctor_lib.doctor_ui_ci import classify_ui, ROOT

        paths = ["tools/ci_domain_certification.py", "tests/test_ci_domain_certification.py"]
        domain = self.route(paths)
        self.assertEqual(domain["domains"], ["ci"])
        ui = classify_ui(ROOT, paths, candidate_sha=H, base_sha=B)
        self.assertEqual(ui["status"], "NOT_APPLICABLE", ui["uncertainty"])
        self.assertEqual(ui["selected_scenarios"], [])
        selection = select_workflows(
            paths, event="pull_request", phase_route={"route": "FULL"},
            ui_plan=ui, domain_plan=domain, tooling_scope=False,
        )
        self.assertTrue(selection["full"])  # Risk marker, never evidence of FULL.
        self.assertFalse(selection["specialist_fallback"])
        self.assertFalse(selection["workflows"]["doctor-ui"]["selected"])
        self.assertTrue(selection["workflows"]["ai-context-ci"]["selected"])
        self.assertTrue(selection["workflows"]["signature-report"]["selected"])
        self.assertTrue(selection["workflows"]["graphify-targeted-ci"]["selected"])

    def test_ci_router_ui_exclusion_fails_closed_if_runtime_boundary_changes(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from tools.atlas_doctor_lib.doctor_ui_ci import classify_ui

        for source in (
            "from app import ui\n",
            "from app.ui import theme\n",
            "from PySide6 import QtWidgets\n",
            "__import__('app.ui.theme')\n",
            "import importlib\nimportlib.import_module('app.ui.theme')\n",
            "from importlib import import_module as load\nload('app.ui.theme')\n",
            "from builtins import __import__ as loader\nloader('app.ui.theme')\n",
        ):
            with self.subTest(source=source), TemporaryDirectory() as folder:
                root = Path(folder)
                target = root / "tools/ci_domain_certification.py"
                target.parent.mkdir(parents=True)
                target.write_text(source, encoding="utf-8")
                report = classify_ui(root, ["tools/ci_domain_certification.py"],
                                     candidate_sha=H, base_sha=B)
                self.assertEqual(report["status"], "REVIEW_REQUIRED")
                self.assertTrue(report["uncertainty"])

    def test_reviewed_ai_and_certification_instructions_are_ci_owned(self):
        from tools.phase_adaptive_gate import critical_changed
        paths = [
            "AGENTS.md", "AI_ENTRYPOINT.md", "CLAUDE.md",
            ".github/copilot-instructions.md", ".cursor/rules/atlas-doctor.mdc",
            "app/AGENTS.md", "data/AGENTS.md", "tests/AGENTS.md",
            "tools/AGENTS.md", "tools/skills/dofus-atlas-tools/SKILL.md",
            "PHASE_CERTIFICATION.md", "DOCTOR_ADAPTIVE_CERTIFICATION.md",
        ]
        for path in paths:
            with self.subTest(path=path):
                self.assertEqual(owners_for(path), frozenset({"ci"}))
                self.assertEqual(self.route([path])["domains"], ["ci"])
        plan = self.route(paths)
        self.assertEqual(plan["status"], "READY_TO_EXECUTE")
        self.assertEqual(plan["domains"], ["ci"])
        self.assertEqual(plan["unknown_paths"], [])
        self.assertFalse(plan["full_suite_executed"])
        self.assertFalse(plan["phase_certified"])
        # Domain ownership never relaxes the independent root-of-trust check.
        self.assertIn("PHASE_CERTIFICATION.md", critical_changed(paths))

    def test_reviewed_p0_agent_reading_paths_have_exact_ci_ownership(self):
        from tools.phase_adaptive_gate import critical_changed

        paths = [
            "DEVELOPMENT_GUARDRAILS.md", "tools/agent.py",
            "tools/agent_planner.py", "tests/test_agent_planner_metadata.py",
            "tools/ci_domain_certification.py", "tests/test_ci_domain_certification.py",
            "tools/atlas_doctor_lib/agent_protocol.py",
            ".github/workflows/atlas-doctor-on-demand.yml",
        ]
        for path in paths:
            with self.subTest(path=path):
                self.assertEqual(owners_for(path), frozenset({"ci"}))
        plan = self.route(paths)
        self.assertEqual(plan["status"], "READY_TO_EXECUTE")
        self.assertEqual(plan["domains"], ["ci"])
        self.assertEqual(plan["unknown_paths"], [])
        self.assertFalse(plan["tests_executed"])
        self.assertFalse(plan["full_suite_executed"])
        self.assertFalse(plan["phase_certified"])
        self.assertFalse(plan["merge_authorized"])
        self.assertIn("tools/atlas_doctor_lib/agent_protocol.py", critical_changed(paths))
        self.assertIn(".github/workflows/atlas-doctor-on-demand.yml", critical_changed(paths))
        for path in ("tools/agent_unreviewed.py", "tools/agent_planner_unreviewed.py",
                     "tests/test_agent_planner_unreviewed.py", "UNREVIEWED_DEVELOPMENT_GUARDRAILS.md"):
            with self.subTest(unknown=path):
                self.assertFalse(owners_for(path))
                self.assertEqual(self.route(paths + [path])["status"], "BLOCKED")
        self.assertEqual(self.route(paths, deleted=["tools/agent.py"])["status"], "BLOCKED")

    def test_unreviewed_agent_policies_still_fail_closed(self):
        for path in (
            ".cursor/rules/unreviewed.mdc",
            "tools/skills/unreviewed/SKILL.md",
            "app/modules/encyclopedia/AGENTS.md",
            "NEW_AGENT_POLICY.md",
            "UNREVIEWED_DEVELOPMENT_GUARDRAILS.md",
        ):
            with self.subTest(path=path):
                self.assertEqual(owners_for(path), frozenset())
                self.assertEqual(self.route([path])["status"], "BLOCKED")
        self.assertEqual(
            self.route(["AGENTS.md", "app/modules/encyclopedia/AGENTS.md"])["status"],
            "BLOCKED",
        )
        deleted = self.route(["AI_ENTRYPOINT.md"], deleted=["AI_ENTRYPOINT.md"])
        self.assertEqual(deleted["status"], "BLOCKED")
        self.assertIn("REMOVAL_OR_RENAME_REQUIRES_REVIEW", deleted["reasons"])

    def test_mixed_policy_and_application_domains_remain_separate(self):
        plan = self.route([
            "PHASE_CERTIFICATION.md", "AGENTS.md",
            "app/pages/guide_page.py",
        ])
        self.assertEqual(plan["status"], "READY_TO_EXECUTE")
        self.assertEqual(plan["domains"], ["ci", "guides", "ui"])
        self.assertNotIn("metadata", plan["domains"])

    def test_mixed_release_regression_test_has_explicit_reviewed_owners(self):
        path = "tests/test_release_certification_fixes.py"
        self.assertEqual(owners_for(path), frozenset({"ci", "craft", "guides"}))
        plan = self.route([path])
        self.assertEqual(plan["status"], "READY_TO_EXECUTE")
        self.assertEqual(plan["domains"], ["ci", "craft", "guides"])
        self.assertEqual(plan["unknown_paths"], [])
        self.assertEqual(owners_for("tests/test_unknown_release_contract.py"), frozenset())

    def test_extended_memory_workflow_regression_is_ci_and_craft_owned(self):
        path = "tests/test_phase8_lifecycle_extended_contract.py"
        self.assertEqual(owners_for(path), frozenset({"ci", "craft"}))
        plan = self.route([path])
        self.assertEqual(plan["status"], "READY_TO_EXECUTE")
        self.assertEqual(plan["domains"], ["ci", "craft"])
        self.assertEqual(plan["unknown_paths"], [])
        self.assertFalse(owners_for("tests/test_phase8_unreviewed_contract.py"))

    def test_manual_rtk_bootstrap_has_narrow_ci_ownership(self):
        paths = ["tools/install_rtk.ps1", "tests/test_install_rtk.py"]
        for path in paths:
            with self.subTest(path=path):
                self.assertEqual(owners_for(path), frozenset({"ci"}))
        plan = self.route(paths)
        self.assertEqual(plan["status"], "READY_TO_EXECUTE")
        self.assertEqual(plan["domains"], ["ci"])
        self.assertEqual(plan["unknown_paths"], [])
        self.assertFalse(owners_for("tools/install_unreviewed.ps1"))
        self.assertFalse(owners_for("tests/test_install_unreviewed.py"))

    def test_doctor_context_and_offline_json_trials_have_narrow_ci_owners(self):
        paths = [
            "tools/ai_context.py", "tests/test_ai_context.py",
            "tools/atlas_json_benchmark.py",
            "tests/test_atlas_json_benchmark.py",
        ]
        for path in paths:
            with self.subTest(path=path):
                self.assertEqual(owners_for(path), frozenset({"ci"}))
        plan = self.route(paths)
        self.assertEqual(plan["status"], "READY_TO_EXECUTE")
        self.assertEqual(plan["domains"], ["ci"])
        self.assertFalse(plan["full_suite_executed"])
        self.assertEqual(owners_for("tools/atlas_json_unreviewed.py"),
                         frozenset())
        self.assertEqual(owners_for("tests/test_json_unreviewed.py"),
                         frozenset())

    def test_oss_wheel_installer_has_exact_ci_owner_not_general_installers(self):
        for path in ("tools/doctor_oss_wheels.py",
                     "tests/test_doctor_oss_wheels.py",
                     "tools/setup_doctor_oss.ps1"):
            self.assertEqual(owners_for(path), frozenset({"ci"}), path)
        self.assertEqual(owners_for("tools/unreviewed_wheels.py"), frozenset())
        self.assertEqual(owners_for("tests/test_unreviewed_wheels.py"),
                         frozenset())
        plan = self.route([
            "tools/doctor_oss_wheels.py", "tests/test_doctor_oss_wheels.py",
        ])
        self.assertEqual(plan["status"], "READY_TO_EXECUTE")
        self.assertEqual(plan["domains"], ["ci"])
        self.assertFalse(plan["full_suite_executed"])

    def test_doctor_ai_workflow_and_explicit_bootstrap_are_ci_owned(self):
        paths = ["AI_CONTEXT.md", "tools/setup_doctor_oss.ps1",
                 "tests/test_doctor_ai_usage.py"]
        for path in paths:
            with self.subTest(path=path):
                self.assertEqual(owners_for(path), frozenset({"ci"}))
        plan = self.route(paths)
        self.assertEqual(plan["status"], "READY_TO_EXECUTE")
        self.assertEqual(plan["domains"], ["ci"])
        self.assertEqual(plan["unknown_paths"], [])
        self.assertFalse(owners_for("tools/setup_unreviewed_oss.ps1"))
        self.assertFalse(owners_for("UNREVIEWED_CONTEXT.md"))

    def test_ci_policy_change_never_fans_out_into_quests_or_guides(self):
        plan = self.route([
            ".github/workflows/phase-certification.yml",
            "tools/atlas_doctor_lib/ci_orchestrator.py",
            "tests/test_ci_runner_guardrails.py",
            ".ai/context_index.json",
        ])
        self.assertEqual(plan["status"], "READY_TO_EXECUTE")
        self.assertEqual(plan["domains"], ["ci"])
        self.assertFalse(plan["full_suite_executed"])
        self.assertFalse(plan["phase_certified"])
        self.assertFalse(plan["merge_authorized"])

    def test_craft_and_policy_changes_require_both_and_not_quests(self):
        plan = self.route(["app/pages/craft_page.py", "tools/ci_scope_gate.py",
                           "tests/test_craft_adapter_release.py"])
        self.assertEqual(plan["domains"], ["ci", "craft"])
        self.assertEqual(plan["status"], "READY_TO_EXECUTE")
        self.assertFalse(any(x in plan["domains"] for x in ("quests", "guides")))

    def test_real_quest_owner_selects_quests(self):
        self.assertEqual(self.route(["app/quest_catalog.py"])["domains"], ["quests"])
        self.assertEqual(self.route(["app/pages/quest_page.py"])["domains"], ["quests", "ui"])
        self.assertEqual(self.route(["main.py"])["domains"],
                         ["craft", "quests", "guides", "ui", "startup", "identity", "data"])

    def test_shared_manual_guide_view_requires_guide_and_ui_contracts(self):
        path = "app/modules/encyclopedia/views/shared_manual_guide_view.py"
        views = Path(__file__).resolve().parents[1] / "app/modules/encyclopedia/views"
        modules = sorted(views.glob("shared_manual_*.py"))
        self.assertGreater(len(modules), 1)
        for module in modules:
            self.assertEqual(owners_for("app/modules/encyclopedia/views/" + module.name),
                             frozenset({"guides", "ui"}), module.name)
        plan = self.route([path, "app/pages/craft_page.py"])
        self.assertEqual(plan["status"], "READY_TO_EXECUTE")
        self.assertEqual(plan["domains"], ["craft", "guides", "ui"])
        self.assertEqual(plan["unknown_paths"], [])
        self.assertEqual(owners_for("app/modules/encyclopedia/views/unknown.py"), frozenset())

    def test_classic_and_manual_guide_readers_require_both_domains(self):
        paths = [
            "app/modules/encyclopedia/views/guides_view.py",
            "app/modules/encyclopedia/views/guide_detail_rows.py",
            "app/modules/encyclopedia/views/guide_detail_widgets.py",
            "app/modules/encyclopedia/views/guide_image_widgets.py",
            "app/modules/encyclopedia/views/guide_quest_vm_access.py",
            "app/modules/encyclopedia/views/guide_titles.py",
            "app/modules/encyclopedia/views/guides_home_section.py",
            "app/modules/encyclopedia/views/guides_info_section.py",
            "app/modules/encyclopedia/views/guides_progress_section.py",
            "app/modules/encyclopedia/views/guides_steps_section.py",
            "app/modules/encyclopedia/views/guide_ultime_manual_view.py",
            "app/modules/encyclopedia/views/guide_ultime_universal_view.py",
            "app/modules/encyclopedia/views/shared_manual_guide_view.py",
        ]
        for path in paths:
            self.assertEqual(owners_for(path), frozenset({"guides", "ui"}))
        plan = self.route(paths)
        self.assertEqual(plan["status"], "READY_TO_EXECUTE")
        self.assertEqual(plan["domains"], ["guides", "ui"])
        self.assertEqual(plan["unknown_paths"], [])
        self.assertEqual(
            self.route(["app/modules/encyclopedia/views/another_reader.py"])["status"],
            "BLOCKED",
        )

    def test_encyclopedia_lazy_tab_regression_has_exact_shared_ui_owner(self):
        # The tab replacement is owned by the same Guide/UI shell used by
        # Bestiaire and Encyclopedia. Unknown siblings must still be blocked.
        source = "app/modules/encyclopedia/views/encyclopedia_page.py"
        regression = "tests/test_encyclopedia_page.py"
        domains = frozenset({"guides", "ui"})
        for path in (source, regression):
            self.assertEqual(owners_for(path), domains)
        report = self.route([source, regression])
        self.assertEqual(report["status"], "READY_TO_EXECUTE")
        self.assertEqual(set(report["domains"]), set(domains))
        self.assertEqual(report["unknown_paths"], [])
        self.assertFalse(report["phase_certified"])
        self.assertEqual(
            owners_for("tests/test_encyclopedia_page_unreviewed.py"), frozenset(),
        )

    def test_guide_catalog_and_local_skin_assets_have_real_domain_owners(self):
        guide_paths = [
            "app/modules/encyclopedia/views/encyclopedia_page.py",
            "app/modules/encyclopedia/views/guide_catalog_view.py",
            "app/modules/encyclopedia/views/guide_featured_home.py",
            "app/modules/encyclopedia/views/guide_library_sources.py",
            "app/modules/encyclopedia/widgets/guide_card.py",
        ]
        asset_paths = [
            "app/assets/themes/dofus_unity/background_selection_original.png",
            "app/assets/themes/dofus_unity/sprites/btn_green_normal.png",
            "app/assets/themes/dofus_unity/fonts/Lexend-Regular.ttf",
            "docs/design/dofus-unity/sources/atlas_unity_background_original.zip",
            "docs/design/dofus-unity/sources_manifest.json",
            "docs/plans/guides-2026-10-24/06b-dofus-unity-asset-manifest.csv",
        ]
        for path in guide_paths:
            self.assertEqual(owners_for(path), frozenset({"guides", "ui"}), path)
        for path in asset_paths:
            self.assertEqual(owners_for(path), frozenset({"ui", "data"}), path)
        self.assertEqual(owners_for("tools/assets/import_dofus_unity_ui.ps1"),
                         frozenset({"ci", "ui"}))
        self.assertEqual(owners_for("tests/test_unity_skin.py"), frozenset({"ui"}))
        self.assertEqual(owners_for("tests/test_theme_runtime_cache.py"),
                         frozenset({"ui"}))
        self.assertEqual(owners_for("tests/test_distribution_export.py"),
                         frozenset({"ci", "startup"}))
        self.assertEqual(owners_for("app/pages/_quests_page_impl.py"),
                         frozenset({"quests", "ui"}))
        route = self.route(guide_paths + asset_paths + [
            "tools/assets/import_dofus_unity_ui.ps1", "tests/test_unity_skin.py",
            "tests/test_theme_runtime_cache.py", "tests/test_distribution_export.py",
        ])
        self.assertEqual(route["status"], "READY_TO_EXECUTE")
        self.assertEqual(route["unknown_paths"], [])
        for path in (
            "app/assets/themes/dofus_unity/malware.exe",
            "docs/design/dofus-unity/sources/run.sh",
            "app/modules/encyclopedia/views/guide_unknown_new.py",
            "tests/test_unknown_misc_case.py",
        ):
            self.assertEqual(owners_for(path), frozenset(), path)
            self.assertEqual(self.route([path])["status"], "BLOCKED", path)

    def test_smart_installer_paths_have_explicit_shared_owners(self):
        reviewed = (
            "app/distribution/install.py",
            "app/distribution/release_client.py",
            "app/distribution/disk_space.py",
            "app/distribution/file_clone.py",
            "app/distribution/cleanup.py",
            "app/distribution/install_location.py",
            "app/distribution/setup.py",
            "tests/test_distribution_setup.py",
            "tests/test_distribution_disk_space.py",
            "tests/test_distribution_smart_update.py",
            "tests/test_distribution_packaging.py",
        )
        for path in reviewed:
            with self.subTest(path=path):
                self.assertEqual(
                    owners_for(path), frozenset({"ci", "startup", "data"})
                )
        plan = self.route(list(reviewed))
        self.assertEqual(plan["status"], "READY_TO_EXECUTE")
        self.assertEqual(plan["unknown_paths"], [])
        # Deliberately refuse not-yet-reviewed updater modules and tests.
        self.assertFalse(owners_for("app/distribution/unchecked_helper.py"))
        self.assertFalse(owners_for("tests/test_distribution_new_unchecked.py"))
        self.assertEqual(
            self.route(["app/distribution/unchecked_helper.py"])["status"],
            "BLOCKED",
        )

    def test_launcher_ui_and_qt_preload_have_exact_shared_owners(self):
        paths = [
            "app/distribution/launcher.py",
            "app/distribution/launcher_ui.py",
            "app/ui/preload_popup.py",
            "tests/test_distribution_launcher_branding.py",
        ]
        for path in paths[:3]:
            self.assertEqual(owners_for(path), frozenset({"startup", "ui"}), path)
        plan = self.route(paths)
        self.assertEqual(plan["status"], "READY_TO_EXECUTE")
        self.assertEqual(plan["unknown_paths"], [])
        self.assertEqual(plan["domains"], ["ui", "startup"])
        # Never approve arbitrary updater, helper or executable paths.
        for path in (
            "app/distribution/unreviewed_updater.py",
            "app/distribution/new_helper.exe",
        ):
            self.assertEqual(owners_for(path), frozenset(), path)
            self.assertEqual(self.route([path])["status"], "BLOCKED")

    def test_pr254_local_proofs_and_packaging_close_domains_without_wildcards(self):
        # Exact 10 paths independently identified by the Draft CI failure.
        expected = {
            "scripts/windows/package_release.py": {"ci", "ui", "startup", "data"},
            "scripts/windows/export_app_repository.py": {"ci", "startup"},
            "tests/test_distribution_package.py": {"ci", "startup"},
            "tests/test_unity_assets_inventory.py": {"ui", "data"},
            "tests/test_unity_cycle_metrics.py": {"guides", "ui"},
            "tests/test_unity_pre_ci_runner.py": {"ci", "startup"},
            "tests/test_unity_wallpaper_cleaner.py": {"ui", "data"},
            "tools/assets/clean_unity_wallpaper.py": {"ci", "ui", "data"},
            "tools/assets/inspect_unity_assets.py": {"ci", "ui", "data"},
            "tools/assets/unity_local_cycle_probe.py": {"ci", "guides", "ui"},
            "tools/assets/unity_pre_ci.py": {"ci", "guides", "ui", "startup", "data"},
        }
        for path, owners in expected.items():
            self.assertEqual(owners_for(path), frozenset(owners), path)
        route = self.route(sorted(expected))
        self.assertEqual(route["status"], "READY_TO_EXECUTE")
        self.assertEqual(route["unknown_paths"], [])
        self.assertEqual(
            route["domains"], ["ci", "guides", "ui", "startup", "data"]
        )
        for path in (
            "tools/assets/unknown_installer.py",
            "scripts/windows/unreviewed_export.py",
            "tests/test_unity_unknown_example.py",
        ):
            self.assertEqual(owners_for(path), frozenset(), path)
            self.assertEqual(self.route([path])["status"], "BLOCKED", path)

    def test_lanyel_shared_manual_ui_test_has_both_owners(self):
        path = "tests/test_lanyel_shared_manual_ui.py"
        self.assertEqual(owners_for(path), frozenset({"guides", "ui"}))
        plan = self.route([path, "app/modules/encyclopedia/views/shared_manual_guide_view.py"])
        self.assertEqual(plan["status"], "READY_TO_EXECUTE")
        self.assertEqual(plan["domains"], ["guides", "ui"])
        self.assertEqual(plan["unknown_paths"], [])
        self.assertEqual(owners_for("tests/test_unknown_misc_case.py"), frozenset())

    def test_existing_corrective_suites_have_exact_cross_domain_owners(self):
        expected = {
            "tests/test_truthful_module_availability.py": {"craft", "ui", "startup"},
            "tests/test_encyclopedia_corrective.py": {"quests", "guides", "ui", "data"},
            "tests/test_encyclopedia_final_mission.py": {"quests", "guides", "ui", "data"},
        }
        for path, owners in expected.items():
            self.assertEqual(owners_for(path), frozenset(owners), path)
        plan = self.route(sorted(expected))
        self.assertEqual(plan["status"], "READY_TO_EXECUTE")
        self.assertEqual(
            plan["domains"],
            ["craft", "quests", "guides", "ui", "startup", "data"],
        )
        self.assertEqual(plan["unknown_paths"], [])
        self.assertEqual(owners_for("tests/test_availability_unreviewed.py"), frozenset())

    def test_main_phase_evidence_is_critical_ci_domain_owner(self):
        from tools.ci_domain_certification import owners_for
        path = "tests/test_main_phase_evidence.py"
        self.assertEqual(owners_for(path), frozenset({"ci"}))
        self.assertEqual(self.route([path])["status"], "READY_TO_EXECUTE")
        self.assertEqual(self.route([path])["domains"], ["ci"])

    def test_shared_data_api_requires_all_current_consumers(self):
        plan = self.route(["app/local_data_cache.py", "tools/ci_scope_gate.py"])
        self.assertEqual(plan["domains"], ["ci", "craft", "quests", "guides", "data"])
        self.assertEqual(plan["status"], "READY_TO_EXECUTE")
        self.assertEqual(self.route(["app/pages/guide_page.py"])["domains"], ["guides", "ui"])
        self.assertEqual(self.route(["local_dofus_data/config.py"])["domains"],
                         ["craft", "quests", "guides", "data"])

    def test_smart_host_proof_is_explicit_ci_owner_without_weakening_unknowns(self):
        path = "tools/ci_smart_host_proof.py"
        self.assertEqual(owners_for(path), frozenset({"ci"}))
        plan = self.route([path, "tests/test_ci_smart_host_proof.py"])
        self.assertEqual(plan["status"], "READY_TO_EXECUTE")
        self.assertEqual(plan["domains"], ["ci"])
        self.assertEqual(plan["unknown_paths"], [])
        self.assertEqual(owners_for("tools/unknown_new_policy.py"), frozenset())
        self.assertEqual(self.route(["tools/unknown_new_policy.py"])["status"], "BLOCKED")

    def test_eight_atlas_shared_cache_files_have_reviewed_cross_domain_owners(self):
        affected = {
            "app/startup_cache_warmup.py": {"startup", "quests", "guides", "data"},
            "app/core/cache_write_lock.py": {"startup", "quests", "guides", "data"},
            "app/modules/encyclopedia/services/achievement_index_warmup.py":
                {"startup", "quests", "guides"},
        }
        for path, domains in affected.items():
            with self.subTest(path=path):
                self.assertEqual(owners_for(path), frozenset(domains))
        plan = self.route(list(affected) + [
            "tools/ci_domain_certification.py",
            ".github/workflows/atlas-doctor-complete-benchmark.yml",
        ])
        self.assertEqual(plan["status"], "READY_TO_EXECUTE")
        self.assertEqual(plan["unknown_paths"], [])
        self.assertEqual(set(plan["domains"]),
                         {"ci", "quests", "guides", "startup", "data"})
        # Do not create a loophole for a new cache worker or unrelated module.
        self.assertEqual(owners_for("app/startup_cache_unreviewed.py"), frozenset())
        self.assertEqual(owners_for("app/core/cache_write_lock_unreviewed.py"), frozenset())
        self.assertEqual(self.route(["app/core/cache_write_lock_unreviewed.py"])["status"], "BLOCKED")
        self.assertEqual(
            owners_for("app/modules/encyclopedia/services/achievement_unreviewed.py"),
            frozenset(),
        )

    def test_pr365_visual_assets_capture_and_guide_have_exact_owners(self):
        """The reviewed UI files are owned, but unrelated siblings fail closed."""
        verified = {
            "app/assets/themes/dofus_unity/sprites/atlas-control-check.svg":
                {"ui", "data"},
            "app/assets/themes/dofus_unity/sprites/atlas-control-down.svg":
                {"ui", "data"},
            "app/assets/themes/dofus_unity/sprites/atlas-control-mixed.svg":
                {"ui", "data"},
            "app/assets/themes/dofus_unity/sprites/atlas-control-up.svg":
                {"ui", "data"},
            "app/modules/encyclopedia/views/guide_ultime_generated_view.py":
                {"guides", "ui"},
            "tests/capture_app_shell_ui.py":
                {"ci", "ui", "startup", "craft", "quests", "guides", "identity"},
            "tests/capture_app_popups_ui.py":
                {"ci", "ui", "startup", "craft", "guides", "organizer"},
            "tests/test_popup_interaction_inventory.py":
                {"ci", "ui", "startup", "craft", "guides", "organizer"},
            "tests/test_equipment_deferred_start.py":
                {"startup", "ui"},
            "tools/dev_ui_snapshot.py":
                {"ci", "ui"},
        }
        for path, owners in verified.items():
            with self.subTest(path=path):
                self.assertEqual(owners_for(path), frozenset(owners))
        plan = self.route(list(verified))
        self.assertEqual(plan["status"], "READY_TO_EXECUTE")
        self.assertEqual(plan["unknown_paths"], [])
        self.assertFalse(plan["phase_certified"])
        for unknown in (
            "app/assets/themes/dofus_unity/sprites/atlas-control-external.svg",
            "app/assets/themes/dofus_unity/sprites/unknown.svg",
            "app/modules/encyclopedia/views/guide_ultime_unreviewed_view.py",
            "tests/capture_unreviewed_shell_ui.py",
            "tests/test_equipment_deferred_unknown.py",
            "tools/dev_ui_snapshot_experimental.py",
        ):
            with self.subTest(unknown=unknown):
                self.assertEqual(owners_for(unknown), frozenset())
                self.assertEqual(self.route([unknown])["status"], "BLOCKED")

    def test_pr365_svg_glyphs_are_passive_static_shapes(self):
        """Review four SVG assets without accepting embedded scripts or URLs."""
        from pathlib import Path
        from xml.etree import ElementTree

        root = Path(__file__).resolve().parents[1]
        names = ("check", "down", "mixed", "up")
        allowed_tags = {"svg", "g", "path"}
        allowed_attrs = {
            "width", "height", "viewBox", "fill", "stroke", "stroke-width",
            "stroke-linecap", "stroke-linejoin", "d",
        }
        for name in names:
            path = root / (
                "app/assets/themes/dofus_unity/sprites/"
                f"atlas-control-{name}.svg"
            )
            data = path.read_text(encoding="utf-8")
            self.assertLess(len(data), 4096)
            self.assertNotIn("http:", data.replace(
                "http://www.w3.org/2000/svg", ""
            ))
            self.assertNotIn("https:", data)
            drawing = ElementTree.fromstring(data)
            for element in drawing.iter():
                local_tag = element.tag.rsplit("}", 1)[-1]
                self.assertIn(local_tag, allowed_tags, path.name)
                self.assertTrue(
                    set(element.attrib).issubset(allowed_attrs),
                    (path.name, element.attrib),
                )

    def test_pr365_reviewed_paths_keep_closed_world_ownership(self):
        from tools.ci_domain_certification import PR365_REVIEWED_DOMAIN_OWNERS

        self.assertEqual(len(PR365_REVIEWED_DOMAIN_OWNERS), 115)
        for path, expected in PR365_REVIEWED_DOMAIN_OWNERS.items():
            with self.subTest(path=path):
                self.assertEqual(owners_for(path), expected)
                self.assertTrue(expected)
                adjacent = path.removesuffix(".py") + "_unreviewed.py"
                self.assertEqual(owners_for(adjacent), frozenset())
        plan = self.route(list(PR365_REVIEWED_DOMAIN_OWNERS))
        self.assertEqual(plan["unknown_paths"], [])
        self.assertFalse(plan["merge_authorized"])
        self.assertFalse(plan["full_suite_executed"])

    def test_unknown_owner_blocks_instead_of_launching_full(self):
        plan = self.route(["app/new_cross_domain_provider.py"])
        self.assertEqual(plan["status"], "BLOCKED")
        self.assertEqual(plan["unknown_paths"], ["app/new_cross_domain_provider.py"])
        self.assertNotIn("FULL_SUITE", plan["domains"])

    def test_craft_seed_builder_has_exact_shared_owners(self):
        self.assertEqual(
            owners_for("scripts/windows/craft_seed.py"),
            frozenset({"ci", "craft", "data", "startup"}),
        )
        self.assertEqual(owners_for("scripts/windows/new_seed_helper.py"), frozenset())

    def test_removal_and_type_changes_cannot_downscope(self):
        path = "tools/atlas_doctor_lib/ci_orchestrator.py"
        plan = self.route([path], [path])
        self.assertEqual(plan["status"], "BLOCKED")
        self.assertIn("REMOVAL_OR_RENAME_REQUIRES_REVIEW", plan["reasons"])

    def test_unsafe_duplicate_missing_identity_fails(self):
        for paths in ([], ["docs/a.md", "docs/a.md"], ["../escape.py"], ["a\\b.py"]):
            with self.subTest(paths=paths), self.assertRaises(ValueError):
                self.route(paths)
        with self.assertRaises(ValueError):
            plan_domains(base_sha="bad", candidate_sha=H, paths=["tools/ci_scope_gate.py"])
        with self.assertRaises(ValueError):
            self.route(["tools/ci_scope_gate.py"], ["app/missing.py"])

    def test_git_diff_uses_merge_base_and_zero_terminated_status(self):
        from tools import ci_domain_certification as domain
        with patch.object(domain, "_git", return_value="D\0docs/old.md\0A\0docs/new.md\0"):
            changed, deleted = exact_git_diff(B, H)
            self.assertEqual(changed, ["docs/old.md", "docs/new.md"])
            self.assertEqual(deleted, ["docs/old.md"])
        with patch.object(domain, "_git", return_value="R100\0old.py\0new.py\0"):
            with self.assertRaises(ValueError):
                exact_git_diff(B, H)

    def test_pr_workflow_runs_domain_proofs_not_full_suite(self):
        from pathlib import Path
        workflow = (Path(__file__).resolve().parents[1] /
                    ".github/workflows/phase-certification.yml").read_text(encoding="utf-8")
        self.assertIn("name: Phase Certification / Domain or Release Validation", workflow)
        self.assertIn("Run independently required domain certification", workflow)
        self.assertIn("Materialize selected domain fixtures", workflow)
        self.assertIn('if ($needsCatalog)', workflow)
        # The registry may add tests needing it: every file it measures prepares it.
        self.assertIn('$needsCatalog = $product -or', workflow)
        product = re.search(r'\$plan\.changed_paths \| Where-Object \{ \$_ -match "([^"]+)" \}', workflow)
        measured = {path for row in registry.load()["test_files"].values() for path in row["executes"]}
        self.assertTrue(measured)
        self.assertEqual({path for path in measured if not re.match(product[1], path)}, set())
        self.assertIn('if ($needsCraft)', workflow)
        self.assertIn('python -m scripts.windows.quest_assets --download', workflow)
        self.assertIn('python -m scripts.windows.craft_seed --download', workflow)
        self.assertIn("tools.ci_domain_certification", workflow)
        self.assertIn("github.event_name == 'pull_request'", workflow)
        full_step = workflow.split(
            "      - name: Run full Atlas phase certification gate", 1)[1].split(
            "      - name: Verify public dataset inputs", 1)[0]
        self.assertIn("(github.event_name != 'pull_request' || steps.pr_removals.outputs.required == 'true')", full_step)
        self.assertIn("from tools.ci_required_certification import candidate_paths", workflow)
        for step in ("domain_fixtures", "domains"):
            self.assertIn(
                f"id: {step}\n        if: github.event_name == 'pull_request' && steps.pr_removals.outputs.required == 'false'",
                workflow,
            )
        self.assertIn("PR removals require real FULL", workflow)
        enforce = workflow.split(
            "      - name: Enforce phase certification verdict", 1)[1].split(
            "      - name: Record final Phase outcome diagnostics", 1)[0]
        self.assertIn('steps.domains.outcome', enforce)
        self.assertIn('PASS_DOMAIN_TESTS_NOT_PHASE_CERTIFIED', enforce)
        self.assertIn('DOMAIN CERTIFICATION: PASS (NOT FULL/PHASE RELEASE)', enforce)
        self.assertIn('full_suite_executed', enforce)
        self.assertIn('merge_authorized', enforce)

    def test_draft_preflight_reports_unknown_domain_without_certifying_it(self):
        import contextlib
        import io
        import json
        import os
        import tempfile
        import textwrap
        from pathlib import Path

        workflow = (Path(__file__).resolve().parents[1] /
                    ".github/workflows/scoped-pr-ci.yml").read_text(encoding="utf-8")
        plan = workflow.index("--output artifacts/doctor_ci/plan.json --json")
        start = workflow.index("python - <<'PYDOMAIN'", plan)
        end = workflow.index("\n          PYDOMAIN", start)
        report = workflow.index("python -m tools.ci_pr_audit", end)
        self.assertLess(plan, start)
        self.assertLess(end, report)
        script = compile(textwrap.dedent(workflow[start:end].split("\n", 1)[1]),
                         "<draft-domain-preflight>", "exec")
        with tempfile.TemporaryDirectory() as directory:
            summary = Path(directory) / "summary.md"
            with patch.dict(os.environ, {"GITHUB_STEP_SUMMARY": str(summary)}):
                blocked = {"domain_plan": {"status": "BLOCKED", "unknown_paths": ["unknown.py"],
                                           "reasons": ["unowned path"]}}
                with patch.object(Path, "read_text", return_value=json.dumps(blocked)):
                    with contextlib.redirect_stdout(io.StringIO()) as output:
                        exec(script, {})
                    self.assertIn("Draft domain review required", output.getvalue())
                evidence = summary.read_text(encoding="utf-8")
                self.assertIn("REVIEW_REQUIRED (not certified)", evidence)
                self.assertIn("unknown.py", evidence)
                self.assertIn("Must be resolved before Ready/certification", evidence)
                with patch.object(Path, "read_text", return_value="{}"):
                    with self.assertRaises(SystemExit):
                        exec(script, {})

    def test_domain_executor_rejects_failed_skipped_and_missing_tests(self):
        import json
        import sys
        import types
        from pathlib import Path
        from tools import ci_domain_certification as domain
        from tools.test_audit import stability
        base_policy = json.dumps({
            "schema_version": 1,
            "groups": {
                "CI_INTEGRITY": {"runner": "unittest_modules", "critical": True, "modules": ["tests.test_doctor_ci_orchestrator"]},
                "ASYNC_LIFECYCLE": {"runner": "unittest_modules", "critical": True, "modules": ["tests.test_domain_mock_case"]},
                "RESOURCE_BUDGETS": {"runner": "unittest_modules", "critical": True, "modules": ["tests.test_domain_mock_case"]},
            },
        })
        def git(*args):
            if args == ("rev-parse", "HEAD"):
                return H
            if args == ("show", f"{B}:tools/atlas_integrity_policy.json"):
                return base_policy
            if args == ("show", f"{B}:tools/atlas_doctor_lib/ci_tooling_scope.py"):
                return 'TESTS = ("doctor_ci_orchestrator",)'
            if args == ("ls-tree", "--name-only", B, "--", stability.QUARANTINE):
                return ""
            if "-U0" in args and args[-3:] == (f"{B}...{H}", "--", "*.py"):
                return ""  # Report of untested added code: never a trust input.
            raise AssertionError("Unanticipated Git trust input: " + str(args))
        plan = self.route(["app/pages/craft_page.py"])
        name = "tests.test_domain_mock_case.Fixture.test_domain"
        for behavior, known, rerun, status in (
            ("ok", {}, True, "PASS_DOMAIN_TESTS_NOT_PHASE_CERTIFIED"),
            ("skipped", {name: 7}, True, "BLOCKED"),
            ("failure", {}, False, "BLOCKED"),
            ("failure", {}, True, "BLOCKED"),  # Passing on a rerun is not a pass.
            ("failure", {name: 7}, False, "BLOCKED"),  # Fails every time: a defect.
            ("failure", {name: 7}, True, "PASS_DOMAIN_TESTS_NOT_PHASE_CERTIFIED"),
        ):
            module = types.ModuleType("tests.test_domain_mock_case")
            def do_test(self, kind=behavior):
                if kind == "skipped":
                    self.skipTest("Mandatory testcase was skipped")
                if kind == "failure":
                    self.fail("Intentional mandatory test failure")
                self.assertTrue(True)
            case = type("Fixture", (unittest.TestCase,), {"test_domain": do_test})
            case.__module__ = module.__name__
            module.Fixture = case
            # The real tests package starts Qt at import time; these stdlib
            # tests execute on Ubuntu without installing PySide6. A synthetic
            # package models only unittest name resolution, not application Qt.
            fake_tests = types.ModuleType("tests")
            fake_tests.__path__ = []
            fake_tests.test_domain_mock_case = module
            with self.subTest(behavior=behavior, known=known, rerun=rerun), \
                 patch.object(domain, "registry_candidates", return_value={
                     "status": "READ", "reason": "", "costs": {}}), \
                 patch.object(stability, "load", return_value=known), \
                 patch.object(stability.review, "__defaults__", (lambda _test, passes=rerun: passes,)), \
                 patch.dict(sys.modules, {"tests": fake_tests, module.__name__: module}), \
                 patch.object(domain, "_git", side_effect=git), \
                 patch.object(domain, "_module_sources", return_value=[module.__name__]):
                evidence = domain.execute_domain_tests(plan, root=Path(__file__).resolve().parents[1], base_sha=B)
                self.assertEqual(evidence["tests_run"], 1)
                self.assertFalse(evidence["phase_certified"])
                self.assertFalse(evidence["merge_authorized"])
                self.assertFalse(evidence["full_suite_executed"])
                self.assertEqual(evidence["status"], status)
                self.assertEqual(evidence["successful_test_ids"], [name] if behavior == "ok" else [])
                self.assertEqual(list(evidence["unstable_tests"]), [name] if behavior == "failure" else [])

    def test_executor_cannot_remove_existing_baseline_ci_contracts(self):
        import json
        from pathlib import Path
        from tools import ci_domain_certification as domain
        policy = json.dumps({"schema_version": 1, "groups": {
            "CI_INTEGRITY": {"runner": "unittest_modules", "critical": True, "modules": ["tests.test_doctor_ci_orchestrator"]},
            "ARCHITECTURE": {"runner": "unittest_modules", "critical": True, "modules": ["tests.test_project_guardrails"]},
        }})
        def git(*args):
            if args == ("rev-parse", "HEAD"):
                return H
            if args == ("show", f"{B}:tools/atlas_doctor_lib/ci_tooling_scope.py"):
                return 'TESTS = ("legacy_mandatory_dropped",)'
            if args == ("show", f"{B}:tools/atlas_integrity_policy.json"):
                return policy
            raise AssertionError("Unexpected baseline provenance request")
        with patch.object(domain, "_git", side_effect=git), self.assertRaisesRegex(
            ValueError, "Candidate removed mandatory baseline CI contracts"
        ):
            domain.execute_domain_tests(self.route(["tools/ci_scope_gate.py"]),
                                        root=Path(__file__).resolve().parents[1], base_sha=B)

    def test_a_metadata_only_diff_is_not_application_certification(self):
        plan = self.route(["docs/readme.md", ".ai/context_index.json"])
        self.assertEqual(plan["domains"], ["metadata"])
        self.assertFalse(plan["phase_certified"])


    def test_repo_update_protocol_has_exact_distribution_ownership(self):
        # Only the reviewed pointer reader, offline producer, and its tests
        # are owned. No scripts/windows/* or app/distribution/* wildcard.
        files = (
            "app/distribution/manifest.py",
            "scripts/windows/build_repo_update_pointer.py",
            "tests/test_distribution_repo_update_pointer.py",
        )
        for path in files:
            with self.subTest(path=path):
                self.assertEqual(owners_for(path),
                                 frozenset({"ci", "startup", "data"}))
        # The static B/H domain fixture predates NRU. Only test exact
        # ownership here; actual head diff is checked by CI on real SHA.
        for path in ("app/distribution/repo_update_unreviewed.py",
                     "scripts/windows/rogue_pointer_publisher.py",
                     "tests/test_distribution_unreviewed_pointer.py"):
            self.assertEqual(owners_for(path), frozenset())

    def test_unicode_install_relocation_has_exact_distribution_ownership(self):
        path = "tests/test_distribution_install_location.py"
        self.assertEqual(owners_for(path), frozenset({"ci", "startup", "data"}))
        plan = self.route([path])
        self.assertEqual(plan["status"], "READY_TO_EXECUTE")
        self.assertEqual(plan["domains"], ["ci", "startup", "data"])
        self.assertEqual(plan["unknown_paths"], [])
        self.assertFalse(owners_for("tests/test_distribution_unknown_location.py"))
        self.assertEqual(
            self.route(["tests/test_distribution_unknown_location.py"])["status"],
            "BLOCKED",
        )


    def test_pr285_startup_trace_paths_are_reviewed_without_wildcard(self):
        expected = {
            "app/distribution/startup_trace.py": {"startup", "ui"},
            "app/distribution/health.py": {"startup", "ui"},
            "tests/test_distribution_health.py": {"startup", "ui"},
            "tools/startup_trace_report.py": {"ci", "startup"},
            "tools/analyze_startup.py": {"ci", "startup"},
        }
        for path, owners in expected.items():
            with self.subTest(path=path):
                self.assertEqual(owners_for(path), frozenset(owners))
        plan = self.route([
            *expected,
            "tests/test_startup_trace.py",
            "tests/test_startup_trace_report.py",
        ])
        self.assertEqual(plan["status"], "READY_TO_EXECUTE")
        self.assertEqual(plan["unknown_paths"], [])
        self.assertEqual(plan["domains"], ["ci", "ui", "startup"])
        self.assertFalse(plan["phase_certified"])
        self.assertFalse(plan["merge_authorized"])
        for path in (
            "app/distribution/unreviewed_startup_helper.py",
            "app/distribution/health_unknown.py",
            "tests/test_distribution_health_unknown.py",
            "tools/startup_trace_unknown.py",
        ):
            self.assertEqual(owners_for(path), frozenset(), path)
            self.assertEqual(self.route([path])["status"], "BLOCKED")


    def test_first_boot_integrity_regressions_have_only_reviewed_distribution_owner(self):
        # A real first-boot regression modifies the Launcher, verified slot
        # and bundled data. Keep the complete shared consumer closure instead
        # of silently skipping this changed test or opening a broad wildcard.
        owner = frozenset({"ci", "startup", "data"})
        path = "tests/test_distribution_first_boot.py"
        self.assertEqual(owners_for(path), owner)
        plan = self.route([path])
        self.assertEqual(plan["status"], "READY_TO_EXECUTE")
        self.assertEqual(plan["domains"], ["ci", "startup", "data"])
        self.assertEqual(plan["unknown_paths"], [])
        self.assertEqual(
            owners_for("tests/test_distribution_unreviewed_first_boot.py"),
            frozenset(),
        )

    def test_multipart_assembler_has_strict_distribution_ownership(self):
        paths = ["app/distribution/archive_parts.py", "tests/test_distribution_multipart.py"]
        for path in paths:
            self.assertEqual(owners_for(path), frozenset({"ci", "startup", "data"}))
        result = self.route(paths)
        self.assertEqual(result["status"], "READY_TO_EXECUTE")
        self.assertEqual(result["unknown_paths"], [])
        self.assertFalse(owners_for("app/distribution/unreviewed_archive.py"))


    def test_guide_metadata_model_has_exact_consumer_domains(self):
        path = "app/modules/encyclopedia/models/guide.py"
        self.assertEqual(owners_for(path), frozenset({"guides", "ui", "startup", "data"}))
        plan = self.route([path])
        self.assertEqual(plan["status"], "READY_TO_EXECUTE")
        self.assertEqual(set(plan["domains"]), {"guides", "ui", "startup", "data"})
        self.assertFalse(plan["phase_certified"])
        self.assertEqual(self.route(["app/modules/encyclopedia/models/guide_unknown_new.py"])["status"], "BLOCKED")

    def test_html_source_capture_has_exact_guide_owner_only(self):
        tool = "tools/atlas_guide_html_capture.py"
        test = "tests/test_atlas_guide_html_capture.py"
        self.assertEqual(owners_for(tool), frozenset({"guides"}))
        self.assertEqual(owners_for(test), frozenset({"guides"}))
        plan = self.route([tool, test])
        self.assertEqual(plan["status"], "READY_TO_EXECUTE")
        self.assertEqual(plan["unknown_paths"], [])
        self.assertFalse(plan["phase_certified"])
        # Future network collectors remain UNKNOWN until independently
        # reviewed; no tools/atlas_guide_* ownership wildcard.
        unknown = "tools/atlas_guide_unreviewed_scraper.py"
        self.assertEqual(owners_for(unknown), frozenset())
        self.assertEqual(self.route([unknown])["status"], "BLOCKED")

    def test_guide_conformity_tool_has_exact_guide_owner_without_wildcard(self):
        # A new executable under tools/ must never inherit Guide ownership
        # just because its name resembles the approved source comparator.
        source = "tools/atlas_guide_conformity.py"
        creator = "tools/atlas_guide_importer.py"
        publisher = "tools/atlas_guide_candidate_store.py"
        sequence_gate = "tools/atlas_guide_sequence_gate.py"
        pipeline = "tools/atlas_guide_pipeline.py"
        package = "tools/atlas_guide_package_publisher.py"
        self.assertEqual(owners_for(source), frozenset({"guides"}))
        self.assertEqual(owners_for(creator), frozenset({"guides"}))
        self.assertEqual(owners_for(publisher), frozenset({"guides"}))
        self.assertEqual(owners_for(sequence_gate), frozenset({"guides"}))
        self.assertEqual(owners_for(pipeline), frozenset({"guides"}))
        self.assertEqual(owners_for(package), frozenset({"guides"}))
        plan = self.route([
            source, creator, publisher, sequence_gate, pipeline, package,
            "tests/test_atlas_guide_conformity.py",
            "tests/test_atlas_guide_importer_preview.py",
            "tests/test_atlas_guide_candidate_store.py",
            "tests/test_atlas_guide_sequence_gate.py",
            "tests/test_atlas_guide_pipeline.py",
            "tests/test_atlas_guide_package_publisher.py",
        ])
        self.assertEqual(plan["status"], "READY_TO_EXECUTE")
        self.assertEqual(plan["unknown_paths"], [])
        self.assertIn("guides", plan["domains"])
        self.assertFalse(plan["phase_certified"])
        self.assertFalse(owners_for("tools/atlas_guide_conformity_unreviewed.py"))

    def test_source_entity_role_palette_test_is_owned_without_widening_unknown(self):
        self.assertEqual(
            owners_for("tests/test_entity_link_roles.py"),
            frozenset({"quests", "guides", "ui"}),
        )
        self.assertFalse(owners_for("tests/test_entity_link_roles_unknown.py"))

    def test_pr363_shared_test_helpers_have_exact_cross_domain_owners(self):
        helper = "tests/helpers.py"
        domains = {"craft", "data", "guides", "ui"}
        self.assertEqual(owners_for(helper), domains)
        plan = self.route([helper])
        self.assertEqual(plan["status"], "READY_TO_EXECUTE")
        self.assertEqual(set(plan["domains"]), domains)
        self.assertFalse(plan["phase_certified"])
        self.assertEqual(self.route(["tests/helpers_unknown.py"])["status"], "BLOCKED")

    def test_gps_route_builder_has_exact_guide_data_ownership(self):
        path = "tools/build_guide_ultime_gps_route.py"
        self.assertEqual(owners_for(path), {"guides", "data"})
        self.assertEqual(self.route([path])["status"], "READY_TO_EXECUTE")

    def test_pr363_guide_shell_panel_and_glyphs_have_exact_owners(self):
        guide_paths = (
            "app/modules/encyclopedia/views/ganymede_guide_shell.py",
            "app/modules/encyclopedia/views/guide_continuous_route_panel.py",
        )
        glyph_paths = (
            "app/assets/themes/dofus_unity/sprites/atlas-control-down.svg",
            "app/assets/themes/dofus_unity/sprites/atlas-control-up.svg",
        )
        for path in guide_paths:
            self.assertEqual(owners_for(path), frozenset({"guides", "ui"}))
        for path in glyph_paths:
            self.assertEqual(owners_for(path), frozenset({"ui", "data"}))

        plan = self.route([*guide_paths, *glyph_paths])
        self.assertEqual(plan["status"], "READY_TO_EXECUTE")
        self.assertEqual(plan["unknown_paths"], [])
        self.assertEqual(set(plan["domains"]), {"guides", "ui", "data"})
        self.assertFalse(plan["phase_certified"])

        for path in (
            "app/modules/encyclopedia/views/ganymede_guide_overlay.py",
            "app/assets/themes/dofus_unity/sprites/atlas-control-external.svg",
        ):
            self.assertEqual(owners_for(path), frozenset())
            self.assertEqual(self.route([path])["status"], "BLOCKED")

    def test_pr458_offline_guide_generator_exact_owners(self):
        from pathlib import Path
        from tools.ci_domain_certification import GUIDE_ROUTE_DEV_PATHS, _module_sources

        root = Path(__file__).resolve().parents[1]
        package = root / "tools/guide_routes"
        paths = {p.relative_to(root).as_posix() for p in package.rglob("*.py")}
        self.assertIn("tools/guide_routes/__main__.py", paths)
        paths.add("tests/test_guide_routes_dev.py")
        self.assertEqual(paths, GUIDE_ROUTE_DEV_PATHS)
        for path in sorted(paths):
            with self.subTest(path=path):
                self.assertEqual(owners_for(path), frozenset({"guides", "data"}))
        plan = self.route(sorted(paths) + [
            ".ai/context-map.yaml", ".ai/context_index.json",
            ".ai/scopes/encyclopedia_guide.yaml",
            "docs/guides/GENERATEUR_PARCOURS_HORS_LIGNE.md",
            "tools/ci_domain_certification.py", "tests/test_ci_domain_certification.py",
        ])
        self.assertEqual(plan["status"], "READY_TO_EXECUTE")
        self.assertEqual(plan["unknown_paths"], [])
        self.assertEqual(set(plan["domains"]), {"ci", "guides", "data"})
        self.assertIn("tests.test_guide_routes_dev", _module_sources(root, "guides"))
        self.assertFalse(plan["phase_certified"])
        self.assertFalse(plan["full_suite_executed"])
        self.assertFalse(plan["merge_authorized"])
        for unknown in (
            "tools/guide_routes/unreviewed.py",
            "tools/guide_routes/_engine/unreviewed.py",
            "tools/guide_routes/_engine/test_unreviewed.py",
        ):
            with self.subTest(unknown=unknown):
                self.assertFalse(owners_for(unknown))
                blocked = self.route(sorted(paths) + [unknown])
                self.assertEqual(blocked["status"], "BLOCKED")
                self.assertEqual(blocked["unknown_paths"], [unknown])
        removed = "tools/guide_routes/__main__.py"
        blocked = self.route(sorted(paths), [removed])
        self.assertEqual(blocked["status"], "BLOCKED")
        self.assertIn("REMOVAL_OR_RENAME_REQUIRES_REVIEW", blocked["reasons"])


if __name__ == "__main__":
    unittest.main()

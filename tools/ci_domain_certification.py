"""Exact-SHA, fail-closed owner/domain routing for modular PR certification.

This planner is NOT a FULL/Phase/release certificate. Unknown ownership must
block an automatic scoped certificate; it must never silently omit tests.
The baseline contract comes from the PR base, never from this PR's own plan.
"""
from __future__ import annotations

import argparse
import io
import json
from pathlib import Path
import re
import subprocess
import tarfile
import tempfile
from typing import Any, Iterable, Mapping

from tools.atlas_doctor_lib import ci_added_code
from tools.atlas_doctor_lib.ci_baseline import baseline_obligations
from tools.atlas_doctor_lib.ci_proof_reuse import environment, load_proof, reusable_modules
from tools.atlas_doctor_lib.ci_test_order import at_risk, run_ordered
from tools.atlas_doctor_lib.ci_test_selection import (
    changed_test_paths as _changed_domain_test_paths, domain_test_modules as _module_sources,
    registry_additions, registry_candidates, select_test_modules,
)
from tools.atlas_doctor_lib.impact_tests import tests_views

SHA = re.compile(r"^[0-9a-f]{40}$")
DOMAINS = ("ci", "craft", "quests", "guides", "ui", "startup", "identity", "data", "organizer")
# Historical critical groups are the independent BASELINE minimum. A domain
# owns every shared consumer test, not just modules matching filename globs.
# The candidate cannot remove tests from these baseline groups.
BASELINE_GROUPS = {
    "ci": ("ARCHITECTURE", "CI_INTEGRITY"),
    "craft": ("ASYNC_LIFECYCLE", "RESOURCE_BUDGETS"),
    "quests": ("PERSISTENCE", "LAZY_LOADING", "GOLDEN_FLOWS"),
    "guides": ("PERSISTENCE", "GOLDEN_FLOWS"),
    "ui": ("ASYNC_LIFECYCLE", "GOLDEN_FLOWS"),
    "startup": ("STARTUP", "LAZY_LOADING", "RESOURCE_BUDGETS"),
    "identity": ("IDENTITY", "PERSISTENCE"),
    "data": ("PERSISTENCE", "GOLDEN_FLOWS"),
    # Native hooks, character identity, Qt lifecycle all remain mandatory.
    "organizer": ("ASYNC_LIFECYCLE", "IDENTITY", "GOLDEN_FLOWS"),
}

# Unified ownership (one reviewed line per `.ai/scopes` scope). A tracked path
# with no explicit rule below inherits the CI domains of its primary AI scope,
# read at both the base and the candidate SHA and united: a PR can add test
# domains by moving a file, never drop them. A scope missing here, and any
# path without a scope, stays unknown and blocks (fail closed).
SCOPE_DOMAINS: dict[str, frozenset[str]] = {
    "cartography": frozenset({"ui", "data", "startup"}),
    "character": frozenset({"identity", "ui"}),
    "craft": frozenset({"craft", "data", "ui"}),
    "distribution_launcher": frozenset({"ci", "startup", "data"}),
    "dofus_data": frozenset({"data", "craft", "quests", "guides"}),
    "encyclopedia_achievements": frozenset({"guides", "quests", "ui"}),
    "encyclopedia_bestiary": frozenset({"data", "ui"}),
    "encyclopedia_guide": frozenset({"guides", "data", "ui"}),
    "encyclopedia_quests": frozenset({"quests", "ui"}),
    "encyclopedia_shell": frozenset({"quests", "guides", "ui"}),
    "equipment": frozenset({"ui"}),
    "home": frozenset({"startup", "ui"}),
    "input_hotkeys": frozenset({"identity", "organizer", "startup", "ui"}),
    "macro_runtime": frozenset({"identity", "organizer", "ui"}),
    "network_capture": frozenset({"identity", "organizer", "startup", "data", "ui"}),
    "organizer": frozenset({"organizer", "identity", "ui"}),
    "persistence_identity": frozenset({"identity", "data"}),
    "quality_ci": frozenset({"ci"}),
    "shared_ui": frozenset({"ui"}),
    "startup_lifecycle": frozenset({"startup", "ui"}),
    "travel": frozenset({"organizer", "ui"}),
    "windows_qt_runtime": frozenset({"startup", "ui"}),
    "world_scan": frozenset({"data", "ui"}),
    "zaap": frozenset({"organizer", "data", "ui"}),
}

# Explicitly reviewed AI entrypoints and certification policy documentation
# are CI-owned instructions, not unknown application modules or generic
# metadata. This ownership does NOT waive the independent root-of-trust/FULL
# decision for PHASE_CERTIFICATION.md or any executable policy change.
REVIEWED_CI_INSTRUCTION_PATHS = frozenset({
    "AGENTS.md", "AI_ENTRYPOINT.md", "AI_CONTEXT.md", "CLAUDE.md",
    "ROAD_IA.md", "docs/AI_READING_P0.md", "docs/AI_AGENT_RULES.md",
    "DEVELOPMENT_GUARDRAILS.md",  # Reviewed canonical development instructions, not runtime.
    "GRAPHIFY.md",  # Canonical architecture/agent instruction (not runtime)
    ".github/copilot-instructions.md", ".cursor/rules/atlas-doctor.mdc",
    "app/AGENTS.md", "data/AGENTS.md", "tests/AGENTS.md", "tools/AGENTS.md",
    "tools/skills/dofus-atlas-tools/SKILL.md",
    "PHASE_CERTIFICATION.md", "DOCTOR_ADAPTIVE_CERTIFICATION.md",
    # Additional reviewed AI guidance and skills; exact paths only.
    ".ai/context-map.yaml",
    ".ai/scopes/quality_ci.yaml",
    ".ai/scopes/distribution_launcher.yaml",  # AI routing metadata only.
    ".ai/scopes/project_docs.yaml",
    # Reviewed PR #365 scope manifests. These files only route AI context;
    # keep each path explicit so a future scope cannot inherit CI ownership.
    ".ai/scopes/craft.yaml",
    ".ai/scopes/encyclopedia_achievements.yaml",
    ".ai/scopes/encyclopedia_guide.yaml",
    ".ai/scopes/encyclopedia_quests.yaml",
    ".ai/scopes/encyclopedia_shell.yaml",
    ".ai/scopes/network_capture.yaml",
    ".ai/scopes/shared_ui.yaml",
    ".ai/scopes/startup_lifecycle.yaml",
    # Shell consumers: exact AI-context manifests, not executable runtime paths.
    ".ai/scopes/home.yaml",
    ".ai/scopes/input_hotkeys.yaml",
    # Reviewed Organizer Mirror scope manifests, not a broad scope wildcard.
    ".ai/scopes/organizer.yaml",
    ".ai/scopes/macro_runtime.yaml",
    ".ai/scopes/persistence_identity.yaml",
    # Reviewed Cartography/Travel AI context manifests; no runtime owner wildcard.
    ".ai/scopes/cartography.yaml",
    ".ai/scopes/travel.yaml",
    "tests/test_ai_workflow_skills.py",
    "tests/test_agent_scope_tests.py",
    ".agents/skills/codebase-navigation/SKILL.md",
    ".agents/skills/dofus-data-provenance/SKILL.md",
    ".agents/skills/evidence-driven-validation/SKILL.md",
    ".agents/skills/performance-triage/SKILL.md",
    ".agents/skills/persistence-safety/SKILL.md",
    ".agents/skills/pyside6-qtwebengine/SKILL.md",
    ".agents/skills/root-cause-debugging/SKILL.md",
    ".agents/skills/safe-architecture-cleanup/SKILL.md",
})
INFRA_PATHS = frozenset({
    ".ai/context_index.json", "README.md",
    ".gitattributes", ".gitignore",
})
# Exact, non-executable PR #303 Doctor audit registries. Their changes require
# CI/domain review; unrelated JSON files remain unknown and fail closed.
PR303_AUDIT_JSON_PATHS = frozenset({
    "docs/performance/pr303-audit-candidats-20261031.json",
    "docs/performance/pr303-audit-commits-20261031.json",
})
CI_FILES = frozenset({
    "tools/atlas_integrity.py", "tools/atlas_integrity_policy.json",
    "tools/atlas_meta_integrity.py", "tools/phase_certification_verdict.py",
    "tools/phase_adaptive_gate.py", "tools/ci_required_certification.py",
    "tools/ci_smart_host_proof.py",
    "tools/ci_scope_gate.py", "tools/ci_pr_audit.py",
    "tools/ci_delivery_guard.py",
    "tools/atlas_mutation.py",
    "tests/test_clean_foundation_guardrails.py",
    "tests/test_project_guardrails.py",
    "tools/ci_domain_certification.py", "tools/doctor_certification.py",
    "tools/doctor_pr_on_demand.py",  # Explicit CI owner: read-only PR diagnostics
    "tools/doctor_dev_lot.py",  # Explicit CI owner: bounded Draft lot diagnostics only
    "tools/atlas_tools_on_demand.py",  # Explicit CI owner: bounded PR tool router
    "tests/test_atlas_tools_on_demand.py",  # Its adversarial contract suite
    "tools/atlas_full_suite_proof.py", "tools/ci_verified_pr_full.py",
    "tools/ci_main_phase_evidence.py", "tools/ci_guide_full_evidence.py",
    "tools/doctor_policy_authority.py", "tools/ci_guide_full_evidence.py",
})
# Reviewed developer-only Doctor and AI context contract files. Their
# behavior does not change Atlas runtime data or packaged application modules.
# Keep the paths exact: unknown future benchmarks/tools still fail closed.
DOCTOR_OSS_CONTEXT_PATHS = frozenset({
    "tools/ai_context.py",
    "tests/test_ai_context.py",
    # Exact developer-only agent planner and its touched regression suite.
    "tools/agent.py", "tools/agent_planner.py",
    "tests/test_agent_planner_metadata.py",
    "tools/agent_graph.py",
    "tests/test_agent_graph.py",
    "tests/test_agent_tool.py",
    "tools/tool_audit.py",
    "tests/test_tool_audit.py",
    "tools/atlas_json_benchmark.py",
    "tests/test_atlas_json_benchmark.py",
})

# Explicitly audited Doctor-only profiling tools. These do not alter app
# runtime or Guide data; their real Qt Windows campaign remains independently
# required by atlas-exhaustive-benchmark.yml. Never permit a tools/* wildcard.
DOCTOR_PERF_TOOLS = frozenset({
    "tools/atlas_doctor.py",
    "tools/atlas_perf_attribution.py",
    "tools/benchmark_atlas_exhaustive.py",
    "tools/doctor_quick_app_probe.py",
    "tests/test_doctor_quick_app_probe.py",
    "tests/test_atlas_exhaustive_benchmark.py",
    "tests/test_atlas_doctor_full_scope.py",
    "tools/doctor_scenario_runner.py",
    "tools/tool_catalog.py",
    "tools/doctor_candidate_worklist.py",
    "tools/audit_pr303_commits.py",
    "tests/test_pr303_commit_audit.py",
})

# New developer-only wheel verification has one explicit source and test
# owner. Unknown installers remain unowned and fail closed.
DOCTOR_OSS_INSTALL_PATHS = frozenset({
    "tools/doctor_oss_wheels.py",
    "tests/test_doctor_oss_wheels.py",
})

# Reviewed Organizer ownership, restricted to concrete paths. Unknown input
# backends or other application modules must continue to block certification.
ORGANIZER_MACRO_PATHS = frozenset({
    "app/macros/auto_group.py", "app/macros/direction.py",
    "app/macros/input_tools.py", "app/macros/switch_character.py",
    "app/macros/switch_click.py", "app/macros/travel.py",
    "app/macros/zaap.py", "app/macros/mirror_plan.py",
    "app/macros/mirror_input.py",
})
ORGANIZER_UI_PATHS = frozenset({
    "app/pages/organizer_page.py", "app/pages/organizer/__init__.py",
    "app/pages/organizer/common.py", "app/pages/organizer/character_sessions.py",
    "app/pages/organizer/organizer_drag_drop.py",
    "app/pages/organizer/organizer_hotkeys.py",
    "app/pages/organizer/organizer_ui.py",
    "app/pages/organizer/radial_selection.py",
    "app/pages/organizer/radial_overlay.py",
})
ORGANIZER_RUNTIME_PATHS = frozenset({
    "app/core/runtime_state.py", "app/core/macro_lock.py",
    "app/input/input_state.py", "app/input/managed_hooks.py",
    "app/input/hotkeys.py", "app/windows/clicks.py",
    "app/input/mouse_hooks.py",
})
ORGANIZER_TEST_PATHS = frozenset({
    # Exact, Windows-offscreen screenshot producers for the Organizer UI;
    # neither path is a game-input backend or a general tests/* wildcard.
    "tests/capture_organizer_ui.py",
    "tests/capture_organizer_shell.py",
    "tests/test_organizer_character_order.py",
    "tests/test_organizer_character_icon_refresh.py",
    "tests/test_organizer_icon_cache.py",
    "tests/test_organizer_shutdown_guard.py",
    "tests/test_organizer_macro_reliability.py",
    "tests/test_organizer_favorite_inflight.py",
    "tests/test_organizer_radial_selection.py",
    "tests/test_organizer_radial_overlay.py",
    "tests/test_organizer_mirror_plan.py",
    "tests/test_organizer_mirror_ui.py",
    "tests/test_organizer_sendinput.py",
    "tests/test_organizer_hotkey_capture.py",
    "tests/test_runtime_lazy_macros.py",
    "tests/test_runtime_hook_lifecycle.py",
    "tests/test_direction.py",
    "tests/test_direction_macro.py",
    "tests/test_input_tools.py",
    "tests/test_zaap_shortcut_import_boundary.py",
    # Explicit P0 tests reviewed with Organizer #325. Do not broaden to a
    # tests/test_organizer* wildcard: unknown backends must remain BLOCKED.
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
    "tests/test_organizer_switch_click_profile.py",
    "tests/test_organizer_zaap_popup.py",
})

CRAFT_PATHS = frozenset({
    "app/local_data_cache.py", "app/craft_preload.py",
    "app/pages/craft_page.py", "app/pages/craft_leveling_dialog.py",
    "tools/benchmark_phase8_memory.py",
    "tools/phase8_memory_tolerance.py",
})


# Reviewed concrete #365 paths from the exact-SHA draft plan. Broad shared
# consumers retain conservative cross-domain coverage; no directory wildcard.
# This is ownership only, not a modular or FULL certificate.
PR365_REVIEWED_DOMAIN_GROUPS = (
    (frozenset({"craft", "data", "ui"}), frozenset({
        "app/core/craft_selection.py",
        "app/core/item_artwork.py",
        "tests/test_owned_items_normalization.py",
    })),
    (frozenset({"craft", "quests", "guides", "data", "startup"}), frozenset({
        "app/core/doduda_rows.py",
        "tests/test_core_doduda_rows.py",
    })),
    (frozenset({"ci", "startup", "data", "craft", "quests", "guides", "ui", "identity", "organizer"}), frozenset({
        "app/core/file_hash.py",
        "app/core/file_stamp.py",
        "app/core/numbers.py",
        "tests/test_core_file_hash.py",
        "tests/test_core_numbers.py",
        "tests/test_core_shared_state.py",
        "tests/test_json_store.py",
        "tests/test_release_signatures.py",
    })),
    (frozenset({"quests", "guides", "ui", "data", "organizer"}), frozenset({
        "app/core/map_coordinates.py",
        "tests/test_core_map_coordinates.py",
    })),
    (frozenset({"organizer", "ui", "startup", "data"}), frozenset({
        "app/core/zaap_shortcuts.py",
        "tests/test_zaap_clipboard_fallback.py",
    })),
    (frozenset({"quests", "guides", "identity", "data", "startup"}), frozenset({
        "app/modules/encyclopedia/services/achievement_progress_logic.py",
        "app/modules/encyclopedia/services/progress_service.py",
        "app/modules/encyclopedia/services/quest_graph_service.py",
        "app/modules/encyclopedia/services/quest_progress_service.py",
        "app/modules/encyclopedia/services/quest_search_text.py",
        "app/modules/encyclopedia/services/serialized_achievement_progress_service.py",
    })),
    (frozenset({"quests", "guides", "data"}), frozenset({
        "app/modules/encyclopedia/services/adventure_route_adapter.py",
        "app/modules/encyclopedia/tools/audit_quests_guides.py",
        "app/modules/encyclopedia/tools/audit_quests_guides_semantic.py",
        "app/modules/encyclopedia/tools/enrich_quests.py",
        "tests/test_normalize_text_canonical_boundary.py",
    })),
    (frozenset({"ci", "guides", "startup"}), frozenset({
        "app/modules/encyclopedia/tools/benchmark_guides_performance.py",
        "tests/test_atlas_doctor_runtime_benchmark.py",
    })),
    (frozenset({"guides", "ui"}), frozenset({
        "app/modules/encyclopedia/views/guide_home_image_cache.py",
        "app/modules/encyclopedia/views/guide_progress_presentation.py",
        "app/modules/encyclopedia/widgets/guide_progress_header.py",
        "app/modules/encyclopedia/widgets/guide_section_widget.py",
        "app/modules/encyclopedia/widgets/guide_step_widget.py",
    })),
    (frozenset({"quests", "guides", "ui", "identity"}), frozenset({
        "app/modules/encyclopedia/widgets/achievement_detail_widget.py",
        "app/modules/encyclopedia/widgets/achievement_objective_widget.py",
        "app/modules/encyclopedia/widgets/achievement_summary_widget.py",
        "app/modules/encyclopedia/widgets/dashboard.py",
        "app/modules/encyclopedia/widgets/detail_panel.py",
        "app/modules/encyclopedia/widgets/progress_card.py",
        "app/modules/encyclopedia/widgets/quest_item_row.py",
        "app/modules/encyclopedia/widgets/quest_widgets.py",
    })),
    (frozenset({"startup", "quests", "guides", "ui"}), frozenset({
        "app/modules/encyclopedia/constants.py",
        "app/modules/encyclopedia/views/encyclopedia_bootstrap_views.py",
        "app/modules/encyclopedia/widgets/__init__.py",
        "tests/test_encyclopedia_phase1.py",
        "tests/test_encyclopedia_widgets_lazy_exports.py",
        "tests/test_lazy_encyclopedia_public_view.py",
    })),
    (frozenset({"startup", "craft", "quests", "guides", "ui", "data"}), frozenset({
        "app/modules/encyclopedia/services/image_service.py",
    })),
    (frozenset({"startup", "identity", "quests", "guides", "data", "ui", "organizer"}), frozenset({
        "app/network/application_coordinator.py",
        "app/network/bootstrap.py",
        "app/network/calibration_bootstrap.py",
        "app/network/calibration_runtime.py",
        "app/network/calibrated_mapping_install.py",
        "app/network/character_resolver.py",
        "app/network/character_runtime_decoder.py",
        "app/network/character_runtime_state.py",
        "app/network/contracts.py",
        "app/network/controller.py",
        "app/network/correlated_identity_decoder.py",
        "app/network/current_protocol_profile.py",
        "app/network/deobfs_bundle.py",
        "app/network/diagnostics.py",
        "app/network/discovery.py",
        "app/network/discovery_probe.py",
        "app/network/elevated_capture.py",
        "app/network/events.py",
        "app/network/known_session_recovery.py",
        "app/network/mapped_decoder.py",
        "app/network/mapping_manifest.py",
        "app/network/normalizer.py",
        "app/network/progress_bridge.py",
        "app/network/protobuf_fields.py",
        "app/network/protocol_calibration.py",
        "app/network/protocol_extract.py",
        "app/network/protocol_status.py",
        "app/network/quest_completion_info_decoder.py",
        "app/network/quest_final_step_filter.py",
        "app/network/quest_journal_decoder.py",
        "app/network/quest_snapshot_decoder.py",
        "app/network/quest_snapshot_discovery.py",
        "app/network/request_response_diagnostics.py",
        "app/network/runtime.py",
        "app/network/source.py",
        "app/network/transport.py",
        "app/network/wire.py",
        "tests/test_known_session_recovery.py",
        "tests/test_network_application_coordinator.py",
        "tests/test_network_bootstrap.py",
        "tests/test_network_calibration_runtime_stop_lifecycle.py",
        "tests/test_network_catchup_lifecycle.py",
        "tests/test_network_controller.py",
        "tests/test_network_current_protocol_profile.py",
        "tests/test_network_elevated_capture.py",
        "tests/test_network_protocol_calibration.py",
        "tests/test_network_protocol_extract.py",
        "tests/test_network_runtime_robustness.py",
        "tests/test_network_runtime_stop_lifecycle.py",
        "tests/test_network_sha256_shared_contract.py",
        "tests/test_network_transport.py",
        "tests/test_network_wire.py",
    })),
    (frozenset({"ui", "startup", "data"}), frozenset({
        "app/services/almanax_service.py",
        "tests/test_almanax_service.py",
        "app/services/maps/cartography_asset_recovery.py",
        "app/services/maps/map_cache_builder.py",
        "app/services/maps/map_manifest.py",
        "tests/test_cartography_recovery_security.py",
    })),
    (frozenset({"identity", "organizer", "quests", "guides", "ui", "startup", "data"}), frozenset({
        "app/services/character_data_service.py",
        "app/services/character_order_logic.py",
        "app/services/character_order_service.py",
        "app/services/guide_participant_service.py",
        "app/services/profile_settings_service.py",
        "tests/test_profile_settings_service.py",
        "tests/test_shared_profile_and_manual_contracts.py",
    })),
)
PR365_REVIEWED_DOMAIN_OWNERS = {
    path: domains
    for domains, paths in PR365_REVIEWED_DOMAIN_GROUPS
    for path in paths
}


# Exact offline guide generator inventory reviewed in PR #458. These tools
# read native tables and prepare local Guide projections; they neither activate
# the reader nor publish data. Keep unknown future scripts fail-closed. The
# local snapshot regressions remain separate from the synthetic CI contracts.
GUIDE_ROUTE_DEV_PATHS = frozenset({
    "tools/guide_routes/__init__.py",
    "tools/guide_routes/__main__.py",
    "tools/guide_routes/_engine/analyser-criteres.py",
    "tools/guide_routes/_engine/appliquer-passages-atlas.py",
    "tools/guide_routes/_engine/auditer-detours.py",
    "tools/guide_routes/_engine/compiler-actions-avant-sortie.py",
    "tools/guide_routes/_engine/compiler-alignements-atlas.py",
    "tools/guide_routes/_engine/compiler-alternatives-inventaire.py",
    "tools/guide_routes/_engine/compiler-arrets-mixtes.py",
    "tools/guide_routes/_engine/compiler-ateliers-partages.py",
    "tools/guide_routes/_engine/compiler-bilan-parcours.py",
    "tools/guide_routes/_engine/compiler-blocs-actifs.py",
    "tools/guide_routes/_engine/compiler-briefings-combat.py",
    "tools/guide_routes/_engine/compiler-calendrier-almanax.py",
    "tools/guide_routes/_engine/compiler-chasses-en-serie.py",
    "tools/guide_routes/_engine/compiler-collectes-combats.py",
    "tools/guide_routes/_engine/compiler-combats-conditionnels.py",
    "tools/guide_routes/_engine/compiler-conditions-combat-atlas.py",
    "tools/guide_routes/_engine/compiler-conditions-croisees.py",
    "tools/guide_routes/_engine/compiler-connaissance-parcours.py",
    "tools/guide_routes/_engine/compiler-fenetres-lancement.py",
    "tools/guide_routes/_engine/compiler-journal-global.py",
    "tools/guide_routes/_engine/compiler-lot-depart.py",
    "tools/guide_routes/_engine/compiler-lots-de-succes.py",
    "tools/guide_routes/_engine/compiler-mecanismes-atlas.py",
    "tools/guide_routes/_engine/compiler-modes-donjon.py",
    "tools/guide_routes/_engine/compiler-passages-combats.py",
    "tools/guide_routes/_engine/compiler-passages-pnj.py",
    "tools/guide_routes/_engine/compiler-pauses-du-journal.py",
    "tools/guide_routes/_engine/compiler-preparatifs-passages.py",
    "tools/guide_routes/_engine/compiler-preparatifs-seuil.py",
    "tools/guide_routes/_engine/compiler-prerequis-global.py",
    "tools/guide_routes/_engine/compiler-prises-au-depart.py",
    "tools/guide_routes/_engine/compiler-prises-au-seuil.py",
    "tools/guide_routes/_engine/compiler-prises-en-phase.py",
    "tools/guide_routes/_engine/compiler-progressions-dofus.py",
    "tools/guide_routes/_engine/compiler-raccourcis-atlas.py",
    "tools/guide_routes/_engine/compiler-recettes-atlas.py",
    "tools/guide_routes/_engine/compiler-recherches-sur-place.py",
    "tools/guide_routes/_engine/compiler-recompenses-dofus.py",
    "tools/guide_routes/_engine/compiler-recompenses-pour-trajet.py",
    "tools/guide_routes/_engine/compiler-referentiels-natifs.py",
    "tools/guide_routes/_engine/compiler-relais-apres-rendu.py",
    "tools/guide_routes/_engine/compiler-relais-de-classe.py",
    "tools/guide_routes/_engine/compiler-remises-intermediaires.py",
    "tools/guide_routes/_engine/compiler-rendus-pnj.py",
    "tools/guide_routes/_engine/compiler-reperes-de-passage.py",
    "tools/guide_routes/_engine/compiler-reperes-donjons.py",
    "tools/guide_routes/_engine/compiler-revisites-donjon.py",
    "tools/guide_routes/_engine/compiler-stocks-sur-trajet.py",
    "tools/guide_routes/_engine/compiler-variantes-classe.py",
    "tools/guide_routes/_engine/compiler-visites-deux-pnj.py",
    "tools/guide_routes/_engine/compiler-zones-farm.py",
    "tools/guide_routes/_engine/completer-objectifs-succes.py",
    "tools/guide_routes/_engine/etendre-succes.py",
    "tools/guide_routes/_engine/extraire-catalogue-parcours.py",
    "tools/guide_routes/_engine/extraire-familles-quetes.py",
    "tools/guide_routes/_engine/extraire-manifeste-conditions.py",
    "tools/guide_routes/_engine/extraire-phases-parcours.py",
    "tools/guide_routes/_engine/extraire-recompenses-parcours.py",
    "tools/guide_routes/_engine/extraire-reperes-quetes.py",
    "tools/guide_routes/_engine/filtrer-succes-statiques.py",
    "tools/guide_routes/_engine/finaliser-parcours.py",
    "tools/guide_routes/_engine/generer-checklist-zones.py",
    "tools/guide_routes/_engine/generer-guides-atlas.py",
    "tools/guide_routes/_engine/indexer-connaissance-atlas.py",
    "tools/guide_routes/_engine/indexer-sorties-cartes.py",
    "tools/guide_routes/_engine/integrer-source-aventure.py",
    "tools/guide_routes/_engine/lier-idoles-combats.py",
    "tools/guide_routes/_engine/mesurer-detours-relais.py",
    "tools/guide_routes/_engine/optimiser-actions-quetes.py",
    "tools/guide_routes/_engine/optimiser-ordre-quetes.py",
    "tools/guide_routes/_engine/optimiser-segments-cartes.py",
    "tools/guide_routes/_engine/optimiser.py",
    "tools/guide_routes/_engine/ordonner-actions.py",
    "tools/guide_routes/_engine/ordonner-conditions.py",
    "tools/guide_routes/_engine/ordonner-quatre-volontes.py",
    "tools/guide_routes/_engine/preparer-apercu.py",
    "tools/guide_routes/_engine/rattacher-succes-donjons.py",
    "tools/guide_routes/_engine/recouper-adresses-pnj.py",
    "tools/guide_routes/_engine/recouper-dialogues-en-serie.py",
    "tools/guide_routes/_engine/recouper-dialogues-sans-carte.py",
    "tools/guide_routes/_engine/recouper-fins-scriptes.py",
    "tools/guide_routes/_engine/recouper-premiere-phase.py",
    "tools/guide_routes/_engine/recouper-premiere-visite.py",
    "tools/guide_routes/_engine/recouper-relais-interieurs.py",
    "tools/guide_routes/_engine/recouper-remises-sans-carte.py",
    "tools/guide_routes/_engine/recouper-reperes-fenetres.py",
    "tools/guide_routes/_engine/recouper-reperes-pnj.py",
    "tools/guide_routes/_engine/rush-rentable.py",
    "tools/guide_routes/_engine/sequencer-parents-sylvestre.py",
    "tools/guide_routes/_engine/test_adresses_pnj.py",
    "tools/guide_routes/_engine/test_bilan_parcours.py",
    "tools/guide_routes/_engine/test_compiler_connaissance_parcours.py",
    "tools/guide_routes/_engine/test_compiler_prises_au_depart.py",
    "tools/guide_routes/_engine/test_compiler_relais_de_classe.py",
    "tools/guide_routes/_engine/test_dialogues_en_serie.py",
    "tools/guide_routes/_engine/test_dialogues_sans_carte.py",
    "tools/guide_routes/_engine/test_mesurer_detours_relais.py",
    "tools/guide_routes/_engine/test_premiers_arrets_relais.py",
    "tools/guide_routes/_engine/test_prises_au_seuil.py",
    "tools/guide_routes/_engine/test_relais_interieurs.py",
    "tools/guide_routes/_engine/test_remises_sans_carte.py",
    "tools/guide_routes/_engine/test_reperes_donjons.py",
    "tools/guide_routes/_engine/verifier-bilan-parcours.py",
    "tools/guide_routes/_engine/verifier-detours-relais.py",
    "tools/guide_routes/_engine/verifier-etat-combat.py",
    "tools/guide_routes/_engine/verifier-lancement-personnage.py",
    "tools/guide_routes/_engine/verifier-passages-atlas-ensembles.py",
    "tools/guide_routes/_engine/verifier-pnj-sans-generation.py",
    "tools/guide_routes/_engine/verifier-prises-au-depart.py",
    "tools/guide_routes/_engine/verifier-relais-de-classe.py",
    "tests/test_guide_routes_dev.py",
})


def owners_for(path: str) -> frozenset[str]:
    """Static, independently checked closed-world owners (not PR title hints)."""
    if (not isinstance(path, str) or not path or path.startswith("/")
            or "\\" in path or ".." in path.split("/")):
        raise ValueError("Unsafe changed path")
    if path in GUIDE_ROUTE_DEV_PATHS:
        return frozenset({"guides", "data"})
    if path in PR365_REVIEWED_DOMAIN_OWNERS:
        return PR365_REVIEWED_DOMAIN_OWNERS[path]
    if path in REVIEWED_CI_INSTRUCTION_PATHS:
        return frozenset({"ci"})
    if path == "tests/test_doctor_ui_qt.py":
        # Exact contract suite for the real Qt Doctor evidence collector.
        # Future Qt tests must acquire ownership independently.
        return frozenset({"ci", "ui"})
    # Only the reviewed Organizer feature contracts are owned documentation.
    # Generic docs remain excluded rather than inheriting a broad wildcard.
    if path in {
        "docs/organizer/radial-selector.md",
        "docs/organizer/mirror-feasibility.md",
    }:
        return frozenset({"organizer", "ui", "identity"})
    if path in INFRA_PATHS or (path.startswith("docs/") and path.endswith(".md")):
        return frozenset()
    if (path.startswith(".github/workflows/") or path.startswith(".github/rulesets/")
            or path in {".github/pull_request_template.md", "AGENTS.md"}):
        return frozenset({"ci"})
    if (path in DOCTOR_PERF_TOOLS or path in DOCTOR_OSS_INSTALL_PATHS
            or path in DOCTOR_OSS_CONTEXT_PATHS):
        return frozenset({"ci"})
    if path in CI_FILES or path in PR303_AUDIT_JSON_PATHS or path.startswith("tools/atlas_doctor_lib/"):
        return frozenset({"ci"})
    if path == "tools/setup_doctor_oss.ps1":
        # Explicitly reviewed, opt-in developer-only Ruff/zizmor bootstrap.
        # No tools/*.ps1 wildcard: future installers remain unknown until audited.
        return frozenset({"ci"})
    if path in {"tools/install_rtk.ps1", "tests/test_install_rtk.py"}:
        # Manual developer/Codex bootstrap tooling. Keep the pair exact so an
        # unrelated installer or PowerShell script cannot inherit CI ownership.
        return frozenset({"ci"})
    # Shared data APIs are consumed by Craft and Quest/Guide loaders; a file
    # label alone cannot prove the change is Craft-only. Until a separately
    # authenticated symbol/call-graph closure exists, retain all consumers.
    # The standalone updater and Qt preload are shared startup/UI contracts.
    # Keep this exact-path allowlist: unknown distribution modules stay blocked.
    # Reviewed smart-update surface: explicit paths only. Files are shared by
    # launcher, release/asset integrity and runtime data. Never add a wildcard:
    # any future distribution helper must acquire its own ownership review.
    if path in {
        "app/distribution/install.py",
        "app/distribution/release_client.py",
        "app/distribution/disk_space.py",
        "app/distribution/file_clone.py",
        "app/distribution/cleanup.py",
        "app/distribution/install_location.py",
        "app/distribution/manifest.py",
        "scripts/windows/build_repo_update_pointer.py",
        "tests/test_distribution_repo_update_pointer.py",
        "app/distribution/setup.py",
        "app/distribution/archive_parts.py",
        "tests/test_distribution_multipart.py",
        "tests/test_distribution_install_location.py",
        "tests/test_distribution_setup.py",
        "tests/test_distribution_disk_space.py",
        "tests/test_distribution_smart_update.py",
        "tests/test_distribution_first_boot.py",
        "tests/test_distribution_packaging.py",
    }:
        return frozenset({"ci", "startup", "data"})
    if path in {
        "app/distribution/launcher.py", "app/distribution/launcher_ui.py",
        "app/distribution/health.py", "tests/test_distribution_health.py",
    }:
        return frozenset({"startup", "ui"})
    if path == "app/distribution/startup_trace.py":
        return frozenset({"startup", "ui"})
    if path in {"app/dev_runtime.py", "tests/test_dev_runtime.py"}:
        # Source-only V4-06 developer entry: opens real AtlasWindow pages in an
        # isolated profile. Not packaged; other app/* modules stay unknown.
        return frozenset({"startup", "ui"})
    if path == "app/background_work.py":
        # Preload worker priority shared by AtlasWindow startup/Craft/Quest
        # preloads, the preload popup and the Encyclopedia prewarm (V4-09).
        return frozenset({"startup", "ui", "craft", "quests", "guides"})
    if path == "tests/test_shell_reliability.py":
        # Shell preload/navigation reliability over real AtlasWindow methods.
        return frozenset({"startup", "ui", "craft"})
    if path in {"tools/startup_trace_report.py", "tools/analyze_startup.py"}:
        return frozenset({"ci", "startup"})
    if path in {"scripts/windows/quest_assets.py", "tests/test_distribution_quest_assets.py"}:
        # Shared pinned Quest/Guide/Success input materialization: CI packaging,
        # startup/preload, catalog data and real Qt journeys consume this input.
        return frozenset({"ci", "quests", "guides", "ui", "startup", "data"})
    if path in {
        "scripts/windows/release_lfs_assets.py",
        "scripts/windows/release_lfs_assets_lock.json",
        "scripts/windows/runtime_visual_assets.py",
        "scripts/windows/runtime_visual_assets_lock.json",
        "tests/test_distribution_runtime_assets.py",
    }:
        # Candidate-verified release hydration supplies the complete packaged
        # data and visual tree.  Enumerate every consumer explicitly; future
        # Windows helpers and lock files must still acquire their own review.
        return frozenset({"ci", "craft", "quests", "guides", "ui", "startup", "data"})
    if path in {
        "app/cartography/map_asset_loader.py",
        "tests/test_cartography_asset_readonly_fallback.py",
    }:
        # The map loader renders bundled cartography data through Qt.
        return frozenset({"ui", "data"})
    if path in {"app/ui/preload_popup.py", "tests/test_splash_image.py"}:
        return frozenset({"startup", "ui"})
    if path == "app/local_data_cache.py":
        return frozenset({"craft", "quests", "guides", "data"})
    # Exact reviewed shared-cache ownership. These two implementations change
    # startup and the Quest/Success/Guide cache seen by application consumers.
    # Do not generalize to all app/* or encyclopedia services: unknown code
    # must still BLOCK modular certification until separately reviewed.
    if path in {"app/startup_cache_warmup.py", "app/startup_cache_domain_worker.py"}:
        return frozenset({"startup", "quests", "guides", "data"})
    if path == "app/modules/encyclopedia/services/achievement_index_warmup.py":
        return frozenset({"startup", "quests", "guides"})
    if path == "app/core/cache_write_lock.py":
        # Shared by compact Success and name-index writers across processes.
        # The same persisted cache is consumed by startup, Quests and Guides.
        # Exact path only: new app/core helpers must still fail closed.
        return frozenset({"startup", "quests", "guides", "data"})
    # Root constants are imported across every product domain. Keep full
    # cross-domain regression coverage rather than treating a shared module
    # as Organizer-only because this candidate adds radial shortcut keys.
    if path == "app/constants.py":
        return frozenset({"craft", "quests", "guides", "ui", "startup",
                          "identity", "data", "organizer"})
    # Canonical text normalization is shared across product domains. Keep
    # their complete baseline coverage; never infer an Organizer-only scope.
    if path in {"app/core/text.py", "tests/test_core_text.py"}:
        return frozenset({"craft", "quests", "guides", "ui", "startup",
                          "identity", "data", "organizer"})
    if path == "tests/_pyside_shell_base.py":
        # This inherited Qt fixture is executed via tests.test_pyside_shell.
        # It covers Craft, Quest, the shell/startup lifecycle, Organizer,
        # per-character identity and data persistence. Keep its exact path
        # reviewed; unrelated private test helpers must remain unowned.
        return frozenset({"craft", "quests", "guides", "ui", "startup",
                          "identity", "data", "organizer"})
    # Organizer profile defaults are read by Qt/session startup and persisted
    # for character-bound input. Unknown app/core files still fail closed.
    if path == "app/core/profile_settings.py":
        return frozenset({"organizer", "ui", "startup", "identity", "data"})
    # Organizer reads the persisted UI/session registry from runtime settings.
    if path == "app/core/settings.py":
        return frozenset({"organizer", "ui", "startup", "identity", "data"})
    if path in {"app/windows/focus.py", "app/windows/unity_windows.py"}:
        # These canonical Win32 helpers route focus/Unity identity for the
        # Organizer workers AND the initial session scan. Do not classify
        # every app/windows module by name: unreviewed injection stays blocked.
        return frozenset({"organizer", "ui", "startup", "identity"})
    if path == "app/storage.py":
        # Shared Qt, profile, craft, quest, persistence and launcher service.
        # Its Graphify consumer graph reaches those domains; never treat
        # the central storage facade as an Organizer-only change.
        return frozenset({"craft", "quests", "guides", "ui", "startup",
                          "identity", "data", "organizer"})
    if path in ORGANIZER_RUNTIME_PATHS or path == "app/pages/organizer_page.py":
        # OrganizerPage creates the native watcher, Qt timers and startup scan.
        return frozenset({"organizer", "startup", "ui", "identity"})
    if path == "app/pages/organizer/character_sessions.py":
        # Session refresh is also a persistent JSON/INI and identity writer.
        return frozenset({"organizer", "ui", "identity", "data"})
    if path in ORGANIZER_MACRO_PATHS or path in ORGANIZER_UI_PATHS:
        return frozenset({"organizer", "ui", "identity"})
    if path in ORGANIZER_TEST_PATHS:
        return frozenset({"organizer", "ui", "identity"})
    if path in {
        "tests/test_hotkeys.py",
        "tests/test_managed_hooks_lazy.py",
        "tests/test_runtime_state.py",
    }:
        # Shared Win32 hooks and runtime lifecycle also affect startup.
        return frozenset({"organizer", "startup", "ui", "identity"})
    if path in {
        "tools/benchmark_organizer_mirror_windows.py",
        "tests/test_organizer_mirror_windows_benchmark.py",
        "tools/organizer_mirror_log_report.py",
        "tests/test_organizer_mirror_log_report.py",
    }:
        # Development-only synthetic benchmark and offline log analysis.
        return frozenset({"ci", "organizer"})
    if path in CRAFT_PATHS or path.startswith("app/pages/craft_"):
        return frozenset({"craft"})
    # The independent offline source/Atlas comparator is a Guide tool, not
    # general CI infrastructure. Exact ownership only: unrelated tools stay
    # closed-world UNKNOWN until independently reviewed.
    if path in {
        "tools/atlas_guide_conformity.py",
        "tools/atlas_guide_importer.py",
        "tools/atlas_guide_html_capture.py",
        "tools/atlas_guide_candidate_store.py",
        "tools/atlas_guide_sequence_gate.py",
        "tools/atlas_guide_pipeline.py",
        "tools/atlas_guide_package_publisher.py",
        "docs/guide_source_runtime_contract.md",
        "docs/guides/ATLAS_GUIDE_CONFORMITY.md",
    }:
        return frozenset({"guides"})
    if path == "app/modules/encyclopedia/models/guide.py":
        # Shared Guide metadata is consumed by providers, the lazy Home
        # catalogue and the Qt reader. Retain their independent coverage.
        return frozenset({"guides", "ui", "startup", "data"})
    if path.startswith("app/modules/encyclopedia/services/guide_"):
        return frozenset({"guides"})
    if path == "tools/build_guide_ultime_gps_route.py":
        return frozenset({"guides", "data"})
    if path == "app/modules/encyclopedia/views/memory_bound_encyclopedia_page.py":
        # Shared Home/lazy tab lifetime: Quest, Success, Guide and Qt startup.
        # Keep a reviewed exact path, not a broad Encyclopedia view wildcard.
        return frozenset({"quests", "guides", "ui", "startup"})
    if path == "app/modules/encyclopedia/views/achievements_view.py":
        # The Success catalogue is a Qt view whose detail links and completion
        # interact with Quest and Guide providers; fail closed for siblings.
        return frozenset({"quests", "guides", "ui"})
    if path in {
        "app/modules/encyclopedia/widgets/achievement_entity_section.py",
        "tests/test_entity_link_roles.py",
    }:
        # Reviewed semantic entity links: Success/Quest detail and Guides all
        # reuse the shared Qt-free color roles. Keep both paths explicit.
        return frozenset({"quests", "guides", "ui"})
    if path in {"app/core/network_presentation.py", "tests/test_network_home_status.py", "tests/test_home_page.py"}:
        # The reviewed Home network presentation and tests own startup/UI/identity:
        # state reduction and actual mini-indicator transition. This does
        # not certify the native network/capture runtime.
        return frozenset({"startup", "ui", "identity"})
    if path == "app/modules/encyclopedia/widgets/filter_panel.py":
        # Exact-SHA Graphify confirms the Success filter uses the shared Qt
        # components and is exercised by the Dev UI contract. Keep the same
        # cross-domain coverage as the Success catalogue; no widget wildcard.
        return frozenset({"quests", "guides", "ui"})
    if path in {
        "app/modules/encyclopedia/widgets/quest_detail_view.py",
        "tests/test_quest_detail_view.py",
    }:
        # Graphify exact-SHA: the shared Quest sheet is consumed by Quêtes,
        # Guides and the common Qt presentation. Keep this exact and closed.
        return frozenset({"quests", "guides", "ui"})
    if path in {
        "app/modules/encyclopedia/views/shared_manual_guide_view.py",
        "app/modules/encyclopedia/views/shared_manual_card.py",
        "app/modules/encyclopedia/views/shared_manual_card_combat.py",
        "app/modules/encyclopedia/views/shared_manual_card_text.py",
        "app/modules/encyclopedia/views/shared_manual_objectives.py",
        "app/modules/encyclopedia/views/shared_manual_participants.py",
        "app/modules/encyclopedia/views/shared_manual_preparation.py",
        "app/modules/encyclopedia/views/shared_manual_source_page.py",
        "app/modules/encyclopedia/views/shared_manual_source_view.py",
        "app/modules/encyclopedia/services/guide_ultime_manual_runtime_core.py",
        "tests/test_guide_manual_route_cache.py",
        "app/modules/encyclopedia/views/manual_route_guides_view.py",
        "tests/test_shared_manual_guide_view.py",
        "tests/imported_source_reader_case.py",
        "tests/test_guides_home_render_cache.py",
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
        "app/modules/encyclopedia/views/guide_image_runtime_policy.py",
        "app/modules/encyclopedia/views/guide_ultime_universal_view.py",
        "app/modules/encyclopedia/views/guide_ultime_walkthrough_card.py",
        "app/modules/encyclopedia/views/guide_continuous_route_panel.py",
        "app/modules/encyclopedia/views/ganymede_guide_shell.py",
        "tests/test_guide_continuous_route_panel.py",
    }:
        # Concrete guide readers and the continuous route panel have both
        # Guide logic and Qt clients.
        # Unknown view modules remain BLOCKED; no wildcard or coverage reduction.
        return frozenset({"guides", "ui"})
    if path == "tests/helpers.py":
        # make_config feeds data import and Craft tests. The Qt teardown
        # helper is shared by the Guide reader's native Qt tests.
        return frozenset({"craft", "data", "guides", "ui"})
    if path == "app/modules/encyclopedia/views/guide_ultime_generated_view.py":
        # Concrete generated Guide Qt reader: the Guide runtime and shared
        # Unity widgets are both direct consumers. No sibling wildcard.
        return frozenset({"guides", "ui"})
    if path in {
        "app/modules/encyclopedia/views/__init__.py",
        "app/modules/encyclopedia/views/encyclopedia_page.py",
        "tests/test_encyclopedia_page.py",
        "app/modules/encyclopedia/views/guide_catalog_view.py",
        "app/modules/encyclopedia/views/guide_featured_home.py",
        "app/modules/encyclopedia/views/guide_library_sources.py",
        "app/modules/encyclopedia/widgets/guide_card.py",
    }:
        # Catalog widgets and the Encyclopedia shell have Guide and UI consumers.
        return frozenset({"guides", "ui"})
    if path in {
        "app/assets/themes/dofus_unity/sprites/atlas-control-check.svg",
        "app/assets/themes/dofus_unity/sprites/atlas-control-down.svg",
        "app/assets/themes/dofus_unity/sprites/atlas-control-mixed.svg",
        "app/assets/themes/dofus_unity/sprites/atlas-control-up.svg",
    }:
        # These four reviewed passive 14x14 Atlas SVG glyphs have no links,
        # scripts or game-extracted data. Every OTHER SVG stays unowned.
        return frozenset({"ui", "data"})
    if path.startswith("app/assets/themes/dofus_unity/"):
        # Owned *only* as UI/data inputs, not approved for redistribution.
        if Path(path).suffix.lower() in {".png", ".ttf", ".md"}:
            return frozenset({"ui", "data"})
        return frozenset()
    if path.startswith("docs/design/dofus-unity/"):
        # Narrow source-asset inventory; unknown executable formats stay blocked.
        if Path(path).suffix.lower() in {".zip", ".md", ".json"}:
            return frozenset({"ui", "data"})
        return frozenset()
    if path == "docs/plans/guides-2026-10-24/06b-dofus-unity-asset-manifest.csv":
        return frozenset({"ui", "data"})
    if path == "tools/assets/import_dofus_unity_ui.ps1":
        return frozenset({"ci", "ui"})
    # PR #254's local proof tools cross these real consumers. Enumerate
    # exact paths rather than permitting an unreviewed tools/assets wildcard.
    if path in {
        "tools/assets/clean_unity_wallpaper.py",
        "tools/assets/inspect_unity_assets.py",
    }:
        return frozenset({"ci", "ui", "data"})
    if path == "tools/assets/unity_local_cycle_probe.py":
        return frozenset({"ci", "guides", "ui"})
    if path == "tools/assets/unity_pre_ci.py":
        return frozenset({"ci", "guides", "ui", "startup", "data"})
    if path == "scripts/windows/package_release.py":
        return frozenset({"ci", "ui", "startup", "data"})
    # Exact CI ownership for bundled prebuilt Guide/Quest projections.
    # These builders affect release startup and canonical data consumers.
    if path in {
        "scripts/windows/build_guide_rewards.py",
        "scripts/windows/build_guide_routes.py",
    }:
        return frozenset({"ci", "startup", "guides", "data"})
    if path == "scripts/windows/build_quest_index.py":
        return frozenset({"ci", "startup", "quests", "data"})
    if path == "docs/performance/atlas-ram-inventory-v1.json":
        # Doctor's audit registry, not the live application data catalogue.
        return frozenset({"ci"})
    if path == "scripts/windows/craft_seed.py":
        # The frozen first-install database is a Craft data artifact prepared
        # by CI and copied into user state during startup. Keep this exact so
        # future Windows build helpers remain fail-closed until reviewed.
        return frozenset({"ci", "craft", "data", "startup"})
    if path == "tools/benchmark_phase8_preload.py":
        # Windows Qt preload measurement executes the shell and all three
        # Encyclopedia catalogues; this is not merely an isolated CI script.
        return frozenset({"ci", "startup", "quests", "guides", "ui"})
    if path == "tests/test_encyclopedia_success_detail_prewarm.py":
        return frozenset({"startup", "quests", "guides", "ui"})
    if path == "tests/test_success_async_detail_runtime.py":
        return frozenset({"quests", "guides", "ui"})
    if path == "tests/test_ganymede_live_cutover_inventory.py":
        return frozenset({"guides", "data"})
    if path == "tests/test_organizer_layout.py":
        return frozenset({"ui", "identity"})
    if path == "tests/test_organizer_ui.py":
        # Reviewed direct Qt owner for Organizer's transparent host material.
        # No test_organizer* wildcard and no game-input privilege.
        return frozenset({"organizer", "ui", "identity"})
    if path == "tools/dev_ui_snapshot.py":
        # Developer Qt screenshot producer; not an application runtime.
        return frozenset({"ci", "ui"})
    if path == "tests/capture_app_shell_ui.py":
        # Exact real-shell screenshot scenario: Home, Craft, Quest/Guide shell,
        # character view and the startup navigation lifecycle. No tests/* rule.
        return frozenset({"ci", "ui", "startup", "craft", "quests", "guides", "identity"})
    if path == "tests/capture_app_popups_ui.py":
        # Exact Qt popup/dialog inventory. It paints shared UI, Craft, Guide,
        # Zaap and startup surfaces but performs no native game input.
        return frozenset({"ci", "ui", "startup", "craft", "guides", "organizer"})
    if path == "tests/test_popup_interaction_inventory.py":
        # Real mouse/key lifecycle checks for all concrete popup families.
        return frozenset({"ci", "ui", "startup", "craft", "guides", "organizer"})
    if path == "tests/test_equipment_deferred_start.py":
        # Real Qt Equipment lifecycle + shared component presentation.
        return frozenset({"startup", "ui"})
    if path == "tests/test_world_scan_async_loading.py":
        return frozenset({"ui"})
    if path == "tests/test_startup_preload_window_visibility.py":
        # The modal handoff and background service ordering are startup/UI,
        # not Craft-only despite the historical generic 'preload' classifier.
        return frozenset({"startup", "ui"})
    if path in {"tests/test_distribution_package.py", "tests/test_unity_pre_ci_runner.py"}:
        return frozenset({"ci", "startup"})
    if path == "tests/test_unity_assets_inventory.py":
        return frozenset({"ui", "data"})
    if path == "tests/test_unity_cycle_metrics.py":
        return frozenset({"guides", "ui"})
    if path == "tests/test_unity_wallpaper_cleaner.py":
        return frozenset({"ui", "data"})
    if path in {
        "tests/test_theme.py",
        "tests/test_components.py",
        "tests/test_unity_skin.py",
        "tests/test_theme_runtime_cache.py",
        "tests/test_unity_palette.py",
    }:
        # Exact reviewed Unity Qt and stdlib-only palette contracts.
        # New/unreviewed test names still fail closed.
        return frozenset({"ui"})
    if path == "tests/test_runtime_regression_contracts.py":
        # Existing contracts cover Zaap/Guide routing, identity, persistence,
        # Qt callbacks and shutdown. A generic runtime wildcard is unsafe.
        return frozenset({"organizer", "guides", "identity", "data", "ui", "startup"})
    if path in {
        "tests/test_memory_policy_contract.py",
        "tests/test_performance_guardrails.py",
    }:
        return frozenset({"quests", "guides", "ui", "startup"})
    if path in {"scripts/windows/export_app_repository.py", "tests/test_distribution_export.py"}:
        # Runtime export policy is both CI packaging integrity and startup.
        return frozenset({"ci", "startup"})
    if path in {
        "app/modules/encyclopedia/providers/quest_provider.py",
        "app/modules/encyclopedia/providers/memory_bound_achievement_provider.py",
        "tests/test_achievement_compact_subprocess_lifecycle.py",
        "app/quest_catalog_details.py",
    }:
        # Compact Quest evidence is shared by the Guide renderer and its
        # startup prebuild; keep exact ownership instead of the Quest wildcard.
        return frozenset({"quests", "guides", "startup"})
    if path.startswith("app/modules/encyclopedia/providers/") or path.startswith("app/quest_"):
        return frozenset({"quests"})
    if path == "app/pages/_quests_page_impl.py":
        # Shared Quest HTML templates and their QWidget consumers.
        return frozenset({"quests", "ui"})
    if path.startswith("app/pages/quest_"):
        return frozenset({"ui", "quests"})
    if path.startswith("app/pages/guide_") or path.startswith("app/pages/achievement_"):
        return frozenset({"ui", "guides"})
    if path.startswith("app/ui/") or path.startswith("app/pages/"):
        return frozenset({"ui"})
    if path.startswith("local_dofus_data/") or path.startswith("data/"):
        return frozenset({"data", "craft", "quests", "guides"})
    if path.startswith("app/core/") and any(
        token in path for token in ("identity", "character", "json_store", "progress")
    ):
        return frozenset({"identity", "guides"})
    if path in {"main.py", "launch.py", "sitecustomize.py", "requirements-pyside.txt"}:
        return frozenset({"startup", "ui", "craft", "quests", "guides", "identity", "data"})
    if path.startswith("tests/test_") and path.endswith(".py"):
        leaf = path[11:-3]
        if leaf == "atlas_doctor_agent_protocol":
            # Exact reviewed Doctor named test suite merged from #290.
            return frozenset({"ci"})
        if leaf == "truthful_module_availability":
            # Existing cross-domain regression contract: truthful Craft
            # preload/startup state plus the concrete Qt availability views.
            # Keep the exact path so a future generic "availability" test does
            # not inherit these owners without review.
            return frozenset({"craft", "ui", "startup"})
        if leaf == "encyclopedia_corrective":
            # This historical corrective suite exercises Guide, Quest and Qt
            # consumers with structured provider data.  The old substring
            # fallback ("achievement" -> Guides only) under-reported its
            # closed-world owners.
            return frozenset({"quests", "guides", "ui", "data"})
        if leaf == "encyclopedia_final_mission":
            # Exact real-provider Qt contract for Quest detail, Guide routes,
            # retained Successes and their local catalogue inputs.
            return frozenset({"quests", "guides", "ui", "data"})
        if leaf == "release_certification_fixes":
            # Exact reviewed test: Guide identity and CI/RAM thresholds.
            return frozenset({"ci", "craft", "guides"})
        if leaf == "phase8_lifecycle_extended_contract":
            # Exact reviewed CI and extended Windows memory evidence test.
            return frozenset({"ci", "craft"})
        if leaf == "lanyel_shared_manual_ui":
            return frozenset({"guides", "ui"})
        if leaf.startswith(("ci_", "doctor_", "phase_", "atlas_integrity", "atlas_meta",
                            "meta_integrity", "main_phase_evidence", "public_pr_",
                            "security_hardening", "repository_git", "generated_file")):
            return frozenset({"ci"})
        if any(token in leaf for token in ("craft", "memory", "preload")):
            return frozenset({"craft"})
        if any(token in leaf for token in ("guide", "progress", "achievement")):
            return frozenset({"guides"})
        if any(token in leaf for token in ("quest", "catalog")):
            return frozenset({"quests"})
        if any(token in leaf for token in ("startup", "launcher")):
            return frozenset({"startup"})
        if any(token in leaf for token in ("character", "identity")):
            return frozenset({"identity"})
        if any(token in leaf for token in ("qt_", "ui_", "pyside", "window")):
            return frozenset({"ui"})
        # A new test must not be silently considered irrelevant.
        return frozenset()
    return frozenset()


def _normal_path(path: str) -> bool:
    return (isinstance(path, str) and bool(path) and not path.startswith("/")
            and "\\" not in path and ".." not in path.split("/"))


def scope_owners_at(sha: str, paths: Iterable[str]) -> dict[str, str]:
    """Primary `.ai` scope of each path, read from that exact commit's tree."""
    if not SHA.fullmatch(sha):
        raise ValueError("Exact SHA required")
    archive = subprocess.run(["git", "archive", sha, ".ai"], capture_output=True,
                             check=True, timeout=45).stdout
    from tools import agent

    with tempfile.TemporaryDirectory(prefix="atlas-scopes-") as directory:
        with tarfile.open(fileobj=io.BytesIO(archive)) as bundle:
            bundle.extractall(directory, filter="data")
        details = agent.ownership_payload(Path(directory), list(paths))["paths"]
    return {path: str(detail["primary_scope"]) for path, detail in details.items()
            if detail.get("status") == "OWNED" and detail.get("primary_scope")}


def scope_domains(path: str, scope_owners: Iterable[Mapping[str, str]]) -> frozenset[str]:
    """Union of the reviewed domains of every recorded scope owner of `path`."""
    owners: set[str] = set()
    for mapping in scope_owners:
        owners |= SCOPE_DOMAINS.get(mapping.get(path, ""), frozenset())
    return frozenset(owners)


def plan_domains(*, base_sha: str, candidate_sha: str, paths: list[str],
                 deleted: list[str] | tuple[str, ...] = (),
                 scope_owners: Iterable[Mapping[str, str]] = ()) -> dict[str, Any]:
    if not SHA.fullmatch(base_sha) or not SHA.fullmatch(candidate_sha):
        raise ValueError("Exact base/head SHAs required")
    if (not isinstance(paths, list) or not paths or len(paths) != len(set(paths))
            or any(not _normal_path(p) for p in paths)):
        raise ValueError("Incomplete or unsafe exact PR diff")
    if (not isinstance(deleted, (tuple, list)) or any(not _normal_path(p) for p in deleted)
            or any(p not in paths for p in deleted)):
        raise ValueError("Deleted paths must be an exact diff subset")
    domain_paths = {d: [] for d in DOMAINS}
    unknown = []
    scope_owners = tuple(scope_owners)
    scope_routed = []
    for path in paths:
        owners = owners_for(path)
        if not owners:
            owners = scope_domains(path, scope_owners)
            if owners:
                scope_routed.append(path)
        for d in owners:
            domain_paths[d].append(path)
        if not owners and path not in INFRA_PATHS and not (
            path.startswith("docs/") and path.endswith(".md")
        ):
            unknown.append(path)
    groups = [d for d in DOMAINS if domain_paths[d]]
    # Removal/type-change provenance cannot be guessed from the candidate.
    # A removed policy, source or test blocks, never downgrades to a subset.
    problems = []
    if deleted:
        problems.append("REMOVAL_OR_RENAME_REQUIRES_REVIEW")
    if unknown:
        problems.append("UNKNOWN_OWNER_BLOCKS_MODULAR_CERTIFICATE")
    if not groups and not problems:
        groups.append("metadata")
    return {
        "schema_version": 1, "kind": "atlas_independent_domain_plan",
        "base_sha": base_sha, "candidate_sha": candidate_sha,
        "changed_paths": paths,
        "status": "BLOCKED" if problems else "READY_TO_EXECUTE",
        "domains": groups, "domain_paths": domain_paths,
        "unknown_paths": sorted(unknown), "deleted_paths": sorted(set(deleted)),
        "scope_routed_paths": sorted(scope_routed),
        "reasons": problems, "tests_executed": False,
        "phase_certified": False, "merge_authorized": False,
        "full_suite_executed": False,
        "note": "All selected domain contracts and independent specialist jobs must PASS on exact SHA. This plan is not a certificate.",
    }


def _git(*args: str) -> str:
    done = subprocess.run(["git", *args], capture_output=True,
                          text=True, encoding="utf-8", check=True, timeout=45)
    return done.stdout


def exact_git_diff(base_sha: str, candidate_sha: str) -> tuple[list[str], list[str]]:
    """Compare the PR merge-base, never unrelated post-divergence main commits."""
    result = _git("diff", "--name-status", "-z", "--no-renames",
                  f"{base_sha}...{candidate_sha}")
    fields = result.split("\0")
    if not fields or fields[-1] != "" or (len(fields) - 1) % 2:
        raise ValueError("Malformed Git status diff")
    changed, deleted = [], []
    for i in range(0, len(fields) - 1, 2):
        flag, path = fields[i:i + 2]
        if flag not in {"M", "A", "D", "T"} or not _normal_path(path):
            raise ValueError("Unexpected file status or path")
        changed.append(path)
        if flag in {"D", "T"}:
            deleted.append(path)
    return changed, deleted


def select_domain_tests(plan: dict[str, Any], *, root: Path, base_sha: str, head: str,
                        proof: dict[str, Any] | None = None) -> dict[str, Any]:
    """The exact modules this certificate runs. `agent check` calls it as well."""
    if plan.get("status") != "READY_TO_EXECUTE" or plan.get("candidate_sha") != head:
        raise ValueError("No valid exact-SHA domain plan")
    if plan.get("base_sha") != base_sha or plan.get("deleted_paths") or plan.get("unknown_paths"):
        raise ValueError("Domain coverage incomplete or stale")
    domains = plan.get("domains")
    if not isinstance(domains, list) or not domains or len(domains) != len(set(domains)):
        raise ValueError("No closed-world domain inventory")
    module_names, previous_tests = baseline_obligations(
        _git, base_sha=base_sha, domains=domains, groups=BASELINE_GROUPS)
    domain_names: set[str] = set()
    critical = frozenset(module_names)  # Never reused from an earlier commit.
    if "ci" in domains:
        for name in previous_tests:
            path = root / "tests" / ("test_" + name + ".py")
            if not path.is_file() or path.is_symlink():
                raise ValueError("Missing baseline CI module: " + name)
            module_names.add("tests.test_" + name)
    for domain in domains:
        if domain == "metadata":
            continue
        # The CI registry is a mandatory contract; other domain lists are broad
        # name patterns that the impact engine may narrow below.
        (module_names if domain == "ci" else domain_names).update(_module_sources(root, domain))
    # Add the exact source's contracts without reducing any baseline obligations.
    for relative in sorted(_changed_domain_test_paths(plan["changed_paths"])):
        test = root / relative
        if not test.is_file() or test.is_symlink():
            raise ValueError("Removed/unsafe required test: " + relative)
        module_names.add("tests." + test.stem)
    # Analysing costs more than a CI-only selection could save.
    refs = [base_sha]
    if proof and proof.get("status") == "FOUND" and not proof.get("identical_tree"):
        refs.append(proof["proven_sha"])
    candidates = registry_candidates(root, plan["changed_paths"], module_names | domain_names)
    views = (tests_views(root, base_refs=refs, candidate=head)
             if domain_names - module_names or candidates["costs"] else [])
    impact = views[0] if views else None
    selection = select_test_modules(mandatory=module_names, domain=domain_names,
                                    impact=impact, candidate_sha=head)
    print(f"Test selection: {selection['mode']}, {len(selection['modules'])} modules,",
          f"{len(selection['left_out'])} left out:", "; ".join(selection["reasons"]), flush=True)
    extra = registry_additions(candidates, impact, candidate_sha=head)
    selection["modules"] = sorted({*selection["modules"], *extra["added"]})
    print(f"Test registry: {extra['status']} {extra['reason']}, {len(extra['added'])} modules added,",
          f"{len(extra['over_budget'])} over the {extra['budget_seconds']:.0f} s budget:",
          ", ".join(extra["over_budget"]) or "none", flush=True)
    reuse = reusable_modules(proof, wanted=selection["modules"], always=critical,
                             since=views[1] if len(views) > 1 else None, candidate_sha=head)
    print(f"Proof reuse: {len(reuse['modules'])} modules from {reuse['proven_sha']}:",
          reuse["reason"], flush=True)
    mandatory = [name for name in selection["modules"] if name not in reuse["modules"]]
    return {"domains": domains, "selection": selection, "extra": extra,
            "reuse": reuse, "mandatory": mandatory}


def execute_domain_tests(plan: dict[str, Any], *, root: Path, base_sha: str,
                         proof: dict[str, Any] | None = None) -> dict[str, Any]:
    """Run every mapped test, all touched tests, and base-anchored CI contracts."""
    import hashlib
    import time
    import unittest
    from tools.atlas_full_suite_proof import ProofResult, ids
    from tools.atlas_integrity import _critical_inventory_test_ids
    from tools.test_audit import stability

    head = _git("rev-parse", "HEAD").strip()
    chosen = select_domain_tests(plan, root=root, base_sha=base_sha, head=head, proof=proof)
    domains, selection = chosen["domains"], chosen["selection"]
    extra, reuse, mandatory = chosen["extra"], chosen["reuse"], chosen["mandatory"]
    listed = _git("ls-tree", "--name-only", base_sha, "--", stability.QUARANTINE).strip()
    known = stability.load(root, base=_git("show", f"{base_sha}:{stability.QUARANTINE}") if listed else None,
                           critical=_critical_inventory_test_ids(root))
    added, probe = ci_added_code.prepare(_git, root, base_sha, head)
    loader = unittest.TestLoader()
    suites = {name: loader.loadTestsFromName(name) for name in mandatory}
    if loader.errors:
        raise ValueError("Unimportable mandatory domain test: " + "; ".join(loader.errors)[:1000])
    expected = ids(unittest.TestSuite(suites.values())) if mandatory else []
    if mandatory and (not expected or len(set(expected)) != len(expected)):
        raise ValueError("Empty or duplicated exact test identities")
    first = at_risk(root, mandatory, plan["changed_paths"])
    started = time.perf_counter()
    with probe:
        result, stopped = run_ordered(suites, first, known, ProofResult)
    seconds = round(time.perf_counter() - started, 3)
    # A rerun only diagnoses. Any failure outside the quarantine still blocks.
    unstable = stability.review(stability.unsuccessful(result), known)
    tolerated = set() if unstable["blocking"] else set(unstable["tests"])
    completed = result.completed
    passed = [name for name, status in completed if status == "ok"]
    # The FULL skips a few tests; the registry may bring one. Never counted as passed.
    skipped = {name for name, status in completed
               if status == "skip" and name.rsplit(".", 2)[0] in extra["added"]}
    complete = (not stopped and not unstable["blocking"] and result.testsRun == len(expected)
                and len(set(passed)) == len(passed) and tolerated.isdisjoint(passed)
                and tolerated.union(passed, skipped) == set(expected))
    return {
        "schema_version": 1, "kind": "atlas_domain_tests_exact_sha",
        "candidate_sha": head, "base_sha": base_sha,
        "baseline_policy_sha256": hashlib.sha256(
            _git("show", f"{base_sha}:tools/atlas_integrity_policy.json").encode()
        ).hexdigest(),
        "domains": domains, "required_modules": mandatory,
        "selection": {key: value for key, value in selection.items() if key != "modules"},
        "at_risk_first": first, "stopped_after_at_risk": stopped,
        "test_registry": extra, "skipped_registry_tests": sorted(skipped),
        # Green on an earlier commit of this PR; not executed on this SHA.
        "reused_modules": reuse["modules"], "reuse_reason": reuse["reason"],
        "added_code": ci_added_code.review(root, added, probe, complete=complete, reused=len(reuse["modules"])),
        "environment": environment(),
        "expected_test_ids": sorted(expected), "successful_test_ids": sorted(passed),
        "unstable_tests": unstable["tests"], "quarantined_tests": known,
        "tests_run": result.testsRun,
        "duration_seconds": seconds,
        "status": "PASS_DOMAIN_TESTS_NOT_PHASE_CERTIFIED" if complete else "BLOCKED",
        "tests_executed": True, "full_suite_executed": False,
        "phase_certified": False, "merge_authorized": False,
        "note": "Only domain tests. Independent required specialists and host CI verdict must also PASS.",
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-sha", required=True)
    parser.add_argument("--candidate-sha", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--execute", action="store_true",
                        help="Run exact-SHA selected module tests on this Windows runner")
    parser.add_argument("--proof", type=Path,
                        help="Previous green certificate found by tools.ci_pr_proof")
    args = parser.parse_args()
    head = _git("rev-parse", "HEAD").strip()
    if head != args.candidate_sha:
        raise SystemExit("Candidate SHA does not match exact checkout")
    paths, deleted = exact_git_diff(args.base_sha, head)
    owners = tuple(scope_owners_at(sha, paths) for sha in (args.base_sha, head))
    outcome = plan_domains(base_sha=args.base_sha, candidate_sha=head,
                           paths=paths, deleted=deleted, scope_owners=owners)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(outcome, indent=2, ensure_ascii=False) + "\n",
                           encoding="utf-8")
    if outcome["status"] != "READY_TO_EXECUTE":
        print("Modular domain selection BLOCKED:", outcome["reasons"])
        return 1
    if args.execute:
        evidence = execute_domain_tests(outcome, root=Path.cwd(), base_sha=args.base_sha,
                                        proof=load_proof(args.proof))
        proof = args.output.with_name("domain_test_evidence.json")
        proof.write_text(json.dumps(evidence, indent=2, ensure_ascii=False) + "\n",
                         encoding="utf-8")
        from tools.test_audit.stability import announce
        announce({"tests": evidence["unstable_tests"]}, evidence["quarantined_tests"])
        ci_added_code.announce(evidence["added_code"])
        if evidence["status"] != "PASS_DOMAIN_TESTS_NOT_PHASE_CERTIFIED":
            print("Modular tests BLOCKED; see", proof)
            return 1
    print("Independent domains:", ", ".join(outcome["domains"]), "status:", outcome["status"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

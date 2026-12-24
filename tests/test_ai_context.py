from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from typing import Iterable
from unittest.mock import patch

from tools import agent, ai_context
from tools.check_generated_files import find_forbidden


ROOT = Path(__file__).resolve().parents[1]


def _git(root: Path, *arguments: str) -> str:
    completed = subprocess.run(
        ["git", *arguments],
        cwd=root,
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        check=True,
    )
    return completed.stdout.strip()


def _git_path_exists(root: Path, path: str) -> bool:
    normalized = path.rstrip("/")
    completed = subprocess.run(
        ["git", "ls-tree", "--name-only", "HEAD", "--", normalized],
        cwd=root,
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        check=False,
    )
    return completed.returncode == 0 and bool(completed.stdout.strip())


def _commit_all(root: Path, message: str) -> None:
    _git(root, "add", "-A")
    _git(root, "commit", "-m", message)


def _anchor_root(directory: str, tracked: Iterable[str]) -> Path:
    """Real routing metadata plus tracked anchors, independent of sparse CI checkouts."""
    root = Path(directory)
    shutil.copytree(ROOT / ".ai", root / ".ai")
    for path in tracked:
        if not _git_path_exists(ROOT, path):
            raise AssertionError(f"Anchor is not tracked at HEAD: {path}")
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        (root / path).touch()
    return root


def _context_map_lists(path: Path) -> tuple[list[str], dict[str, dict[str, list[str]]]]:
    defaults: list[str] = []
    scopes: dict[str, dict[str, list[str]]] = {}
    section = ""
    current_scope = ""
    current_list = ""

    for raw_line in path.read_text(encoding="utf-8").splitlines():
        if raw_line == "rule_defaults:":
            section = "rule_defaults"
            current_scope = ""
            current_list = ""
            continue
        if raw_line == "scopes:":
            section = "scopes"
            current_scope = ""
            current_list = ""
            continue

        if section == "rule_defaults" and raw_line.startswith("  - "):
            defaults.append(raw_line[4:])
            continue

        if section != "scopes":
            continue

        if raw_line.startswith("  ") and not raw_line.startswith("    ") and raw_line.endswith(":"):
            current_scope = raw_line.strip()[:-1]
            scopes[current_scope] = {}
            current_list = ""
            continue

        if not current_scope or not raw_line.startswith("    ") or raw_line.startswith("      "):
            if current_scope and current_list and raw_line.startswith("      - "):
                scopes[current_scope][current_list].append(raw_line[8:])
            continue

        field = raw_line.strip()
        if field.endswith(": []"):
            key = field.removesuffix(": []")
            scopes[current_scope][key] = []
            current_list = ""
        elif field.endswith(":"):
            current_list = field[:-1]
            scopes[current_scope][current_list] = []
        else:
            current_list = ""

    return defaults, scopes


class AiContextTests(unittest.TestCase):
    def test_dependency_rules_do_not_expand_edit_ownership(self) -> None:
        path = "app/services/maps/example.py"
        result = agent.impact_payload(ROOT, [path])
        self.assertIn("PERFORMANCE_GUARDRAILS.md", result["rules"])
        self.assertEqual(result["scopes"], ["cartography"])
        self.assertIn("shared_ui", result["rule_scopes"])
        self.assertEqual(result["ownership"][path]["primary_scope"], "cartography")
        self.assertNotIn("app/ui/components.py", result["working_set"])

    def test_reading_contract_files_have_one_quality_owner(self) -> None:
        paths = ["AI_ENTRYPOINT.md", "AI_CONTEXT.md", "docs/AI_AGENT_RULES.md",
                 "docs/outils.md",
                 "tools/doctor_pr_on_demand.py", "tests/test_doctor_pr_on_demand.py",
                 "tools/skills/dofus-atlas-tools/SKILL.md"]
        ownership = agent.ownership_payload(ROOT, paths)
        self.assertEqual(ownership["status"], "PASS")
        for path in paths:
            with self.subTest(path=path):
                self.assertEqual(ownership["paths"][path]["primary_scope"], "quality_ci")
        for path in paths[:4]:
            self.assertEqual(ai_context.classify_path(path), "quality")
        impact = agent.impact_payload(ROOT, ["tools/doctor_pr_on_demand.py"])
        self.assertIn("tests.test_doctor_pr_on_demand", impact["recommended_tests"])

    def test_route_classifies_major_project_areas(self) -> None:
        cases = {
            "app/core/character_identity.py": "core",
            "app/modules/encyclopedia/views/guides_view.py": "guide",
            "app/modules/encyclopedia/providers/achievement_provider.py": "encyclopedia",
            "app/ui/theme.py": "ui",
            "app/preload.py": "runtime",
            "local_dofus_data/catalog.py": "runtime",
            "data/local/example.json": "data",
            "config/example.json": "data",
            "tests/test_repository_git_hooks.py": "tests",
            "tools/atlas_integrity.py": "quality",
            "ROAD_IA.md": "quality",
            ".github/workflows/app-ci.yml": "quality",
            ".githooks/pre-commit": "quality",
            ".agents/skills/find-docs/SKILL.md": "quality",
            ".codex/config.toml": "quality",
        }
        for path, expected in cases.items():
            with self.subTest(path=path):
                self.assertEqual(ai_context.classify_path(path), expected)

    def test_context_recommendations_are_scoped(self) -> None:
        guide_docs = ai_context.recommended_context(
            ["app/modules/encyclopedia/views/guides_view.py"]
        )
        self.assertIn("GUIDE_ULTIME_STATUS.md", guide_docs)
        self.assertIn("PERFORMANCE_GUARDRAILS.md", guide_docs)
        self.assertNotIn("ZERO_TRUST_RULES.md", guide_docs)

        quality_docs = ai_context.recommended_context(["tools/atlas_integrity.py"])
        self.assertIn("ROAD_IA.md", quality_docs)
        self.assertIn("ZERO_TRUST_RULES.md", quality_docs)
        self.assertIn("PHASE_CERTIFICATION.md", quality_docs)

    def test_road_ia_is_compact_and_has_one_actionable_next_lot(self) -> None:
        roadmap = (ROOT / "ROAD_IA.md").read_text(encoding="utf-8")
        self.assertLessEqual(len(roadmap.splitlines()), 160)
        self.assertEqual(roadmap.count(" — NEXT — "), 1)
        self.assertRegex(roadmap, r"(?m)^### IA-[A-Z0-9]+ — NEXT — \S")
        self.assertIn("Maximum 160 lignes", roadmap)
        workflow = (ROOT / ".github/workflows/contracts.yml").read_text(encoding="utf-8")
        routes = json.loads((ROOT / "tools/atlas_doctor_lib/ci_routes.json").read_text(encoding="utf-8"))
        self.assertIn("workflow_call:", workflow)
        self.assertIn("ROAD_IA.md", routes["ai-context-ci"])
        self.assertIn("**", routes["ai-context-ci"])  # all PR diffs guard index freshness

    def test_v2_scope_rule_routes_reference_existing_contracts(self) -> None:
        defaults, scopes = _context_map_lists(ROOT / ".ai/context-map.yaml")
        self.assertEqual(
            defaults,
            [
                "AGENTS.md", "AI_ENTRYPOINT.md", "docs/AI_AGENT_RULES.md",
                "DEVELOPMENT_GUARDRAILS.md", "ZERO_TRUST_RULES.md",
            ],
        )

        expected_scopes = {
            "home",
            "character",
            "organizer",
            "equipment",
            "craft",
            "zaap",
            "travel",
            "world_scan",
            "encyclopedia_shell",
            "encyclopedia_quests",
            "encyclopedia_achievements",
            "encyclopedia_guide",
            "encyclopedia_bestiary",
            "cartography",
            "persistence_identity",
            "startup_lifecycle",
            "distribution_launcher",
            "network_capture",
            "dofus_data",
            "shared_ui",
            "windows_qt_runtime",
            "input_hotkeys",
            "macro_runtime",
            "project_docs",
            "quality_ci",
        }
        self.assertEqual(set(scopes), expected_scopes)

        for entry in defaults:
            self.assertTrue(_git_path_exists(ROOT, entry), entry)

        for scope, payload in scopes.items():
            self.assertIn("rule_entries", payload, scope)
            self.assertIn("canonical_entries", payload, scope)
            for key in ("rule_entries", "canonical_entries"):
                for entry in payload[key]:
                    self.assertTrue(
                        _git_path_exists(ROOT, entry),
                        f"{scope}: missing {entry}",
                    )

        self.assertIn("data/AGENTS.md", scopes["encyclopedia_guide"]["rule_entries"])
        self.assertIn("PHASE_CERTIFICATION.md", scopes["encyclopedia_guide"]["rule_entries"])
        self.assertIn("PERFORMANCE_GUARDRAILS.md", scopes["shared_ui"]["rule_entries"])
        self.assertIn("tools/AGENTS.md", scopes["quality_ci"]["rule_entries"])
        self.assertIn("tests/AGENTS.md", scopes["quality_ci"]["rule_entries"])
        self.assertEqual(scopes["encyclopedia_bestiary"]["canonical_entries"], [])

    def test_impact_recommendations_use_existing_tests_and_canonical_anchors(self) -> None:
        guide_path = "app/modules/encyclopedia/views/guides_view.py"
        guide_tests = ai_context.recommended_tests(ROOT, [guide_path])
        guide_anchors = ai_context.recommended_canonical_paths(ROOT, [guide_path])
        self.assertIn("tests.test_guide_ultime_manual_prerequisites", guide_tests)
        self.assertIn("data/routes/guide_ultime_manual/manifest_v1.json", guide_anchors)

        quality_tests = ai_context.recommended_tests(ROOT, ["tools/ai_context.py"])
        self.assertIn("tests.test_ai_context", quality_tests)
        self.assertIn("tests.test_repository_git_hooks", quality_tests)

    def test_canonical_anchors_follow_the_quest_and_launcher_owners(self) -> None:
        quests = ["app/pages/lazy_quests_page.py", "tests/test_lazy_quests_detail_cache.py"]
        launcher = ["app/distribution/disk_space.py", "tests/test_distribution_disk_space.py"]
        for paths, scope, canonical in (
            (quests, "encyclopedia_quests", "app/quest_catalog.py"),
            (launcher, "distribution_launcher", "app/distribution/launcher.py"),
        ):
            with self.subTest(scope=scope):
                owners = agent.ownership_payload(ROOT, paths)
                self.assertEqual(owners["status"], "PASS")
                self.assertTrue(all(d["primary_scope"] == scope for d in owners["paths"].values()))
                generic = ("app/ui/theme.py", "app/ui/components.py", "main.py")
                with tempfile.TemporaryDirectory(prefix="atlas-anchors-") as directory:
                    root = _anchor_root(directory, (canonical, *generic))
                    anchors = ai_context.recommended_canonical_paths(root, iter(paths))
                self.assertIn(canonical, anchors)
                self.assertNotIn("app/ui/theme.py", anchors)
                self.assertNotIn("main.py", anchors)

    def test_canonical_anchor_fallback_is_bounded_for_unowned_paths(self) -> None:
        unknown = "app/pages/unmapped_future_page.py"
        self.assertIn(unknown, agent.ownership_payload(ROOT, [unknown])["unowned_paths"])
        with tempfile.TemporaryDirectory(prefix="atlas-anchors-") as directory:
            root = _anchor_root(directory, ("app/ui/theme.py", "app/ui/components.py", "main.py"))
            self.assertEqual(ai_context.recommended_canonical_paths(root, [unknown]), [
                "app/ui/theme.py", "app/ui/components.py",
            ])
            self.assertEqual(ai_context.recommended_canonical_paths(root, ["unmapped/unit.txt"]), [])

    def test_oss_code_routes_to_real_owner_tests(self) -> None:
        router = ai_context.recommended_tests(
            ROOT, ["tools/atlas_doctor_lib/oss_router.py"])
        self.assertIn("tests.test_doctor_oss_routing", router)
        self.assertIn("tests.test_doctor_oss_live", router)
        self.assertIn("tests.test_doctor_auto_oss", router)
        intelligent = ai_context.recommended_tests(
            ROOT, ["tools/atlas_doctor_lib/oss_intelligence.py"])
        self.assertIn("tests.test_doctor_oss_intelligence", intelligent)
        self.assertIn("tests.test_doctor_auto_oss", intelligent)

    def test_hypothesis_uses_existing_test_runner_only_when_installed(self) -> None:
        source = ["tools/atlas_doctor_lib/oss_router.py"]
        with patch("tools.ai_context.metadata.version", return_value="6.170.14"):
            with_plugin = ai_context.recommended_tests(ROOT, source)
        self.assertIn("tests.test_doctor_oss_hypothesis", with_plugin)
        with patch("tools.ai_context.metadata.version",
                   side_effect=ai_context.metadata.PackageNotFoundError()):
            without_plugin = ai_context.recommended_tests(ROOT, source)
        self.assertNotIn("tests.test_doctor_oss_hypothesis", without_plugin)

    def test_launcher_hypothesis_uses_owner_test_selection_only_if_installed(self):
        changed = ["app/distribution/disk_space.py",
                   "app/distribution/install_location.py"]
        with patch("tools.ai_context.metadata.version", return_value="6.0"):
            checks = ai_context.recommended_tests(ROOT, changed)
        self.assertIn("tests.test_doctor_oss_hypothesis", checks)
        with patch("tools.ai_context.metadata.version",
                   side_effect=ai_context.metadata.PackageNotFoundError()):
            checks = ai_context.recommended_tests(ROOT, changed)
        self.assertNotIn("tests.test_doctor_oss_hypothesis", checks)

    def test_context_index_is_computed_and_never_stored(self) -> None:
        self.assertTrue(ai_context.check_index(ROOT))
        self.assertFalse((ROOT / ai_context.INDEX_PATH).exists())
        self.assertTrue(find_forbidden([ai_context.INDEX_PATH.as_posix()]))
        computed = ai_context.build_index(ROOT, ai_context.committed_tree_sha(ROOT))
        self.assertEqual(computed["schema_version"], 2)
        self.assertNotIn(".ai", computed["entries"])
        self.assertIn("app", computed["entries"])
        self.assertIn("local_dofus_data", computed["entries"])

    def test_sync_settles_the_last_conflict_of_a_branch_that_stores_the_index(self) -> None:
        with tempfile.TemporaryDirectory(prefix="atlas-ai-context-") as directory:
            root = Path(directory)
            _git(root, "init", "-b", "main")
            _git(root, "config", "user.email", "atlas-tests@example.invalid")
            _git(root, "config", "user.name", "Dofus Atlas Tests")
            index = root / ai_context.INDEX_PATH
            index.parent.mkdir()
            index.write_text("base\n", encoding="utf-8")
            _commit_all(root, "base")
            _git(root, "checkout", "-b", "work")
            index.write_text("branch\n", encoding="utf-8")
            (root / "work.txt").write_text("kept\n", encoding="utf-8")
            _commit_all(root, "work")
            self.assertFalse(ai_context.check_index(root))
            _git(root, "checkout", "main")
            self.assertTrue(ai_context.sync_index(root))
            _git(root, "commit", "-m", "drop")
            _git(root, "checkout", "work")
            merge = subprocess.run(["git", "merge", "main"], cwd=root, capture_output=True, check=False)
            self.assertEqual(merge.returncode, 1)
            self.assertTrue(ai_context.sync_index(root))
            _git(root, "commit", "--no-edit")
            self.assertTrue(ai_context.check_index(root))
            self.assertFalse(index.exists())
            self.assertTrue((root / "work.txt").is_file())
            self.assertFalse(ai_context.sync_index(root))

    def test_git_fingerprint_tracks_create_modify_rename_and_delete(self) -> None:
        with tempfile.TemporaryDirectory(prefix="atlas-ai-context-") as directory:
            root = Path(directory)
            _git(root, "init")
            _git(root, "config", "user.email", "atlas-tests@example.invalid")
            _git(root, "config", "user.name", "Dofus Atlas Tests")

            app = root / "app"
            app.mkdir()
            tracked = app / "example.txt"
            tracked.write_text("v1\n", encoding="utf-8")
            _commit_all(root, "baseline")
            baseline = ai_context.build_index(root, ai_context.committed_tree_sha(root))
            baseline_sha = baseline["entries"]["app"]["sha"]

            tracked.write_text("v2\n", encoding="utf-8")
            _commit_all(root, "modify")
            modified = ai_context.build_index(root, ai_context.committed_tree_sha(root))
            modified_sha = modified["entries"]["app"]["sha"]
            self.assertNotEqual(baseline_sha, modified_sha)

            created = app / "created.txt"
            created.write_text("new\n", encoding="utf-8")
            _commit_all(root, "create")
            created_index = ai_context.build_index(root, ai_context.committed_tree_sha(root))
            created_sha = created_index["entries"]["app"]["sha"]
            self.assertNotEqual(modified_sha, created_sha)

            renamed = app / "renamed.txt"
            created.rename(renamed)
            _commit_all(root, "rename")
            renamed_index = ai_context.build_index(root, ai_context.committed_tree_sha(root))
            renamed_sha = renamed_index["entries"]["app"]["sha"]
            self.assertNotEqual(created_sha, renamed_sha)

            renamed.unlink()
            _commit_all(root, "delete")
            deleted_index = ai_context.build_index(root, ai_context.committed_tree_sha(root))
            deleted_sha = deleted_index["entries"]["app"]["sha"]
            self.assertNotEqual(renamed_sha, deleted_sha)

    def test_ai_directory_is_excluded_from_fingerprint(self) -> None:
        with tempfile.TemporaryDirectory(prefix="atlas-ai-context-") as directory:
            root = Path(directory)
            _git(root, "init")
            _git(root, "config", "user.email", "atlas-tests@example.invalid")
            _git(root, "config", "user.name", "Dofus Atlas Tests")

            app = root / "app"
            app.mkdir()
            tracked = app / "example.txt"
            tracked.write_text("v1\n", encoding="utf-8")
            _commit_all(root, "baseline")

            baseline = ai_context.build_index(root, ai_context.committed_tree_sha(root))
            self.assertNotIn(".ai", baseline["entries"])

            ai_dir = root / ".ai"
            ai_dir.mkdir()
            (ai_dir / "note.txt").write_text("ignored fingerprint source\n", encoding="utf-8")
            _commit_all(root, "ai-only")
            after_ai_only = ai_context.build_index(root, ai_context.committed_tree_sha(root))
            self.assertEqual(baseline, after_ai_only)

    def test_drift_warns_without_blocking_unknown_routes(self) -> None:
        report = ai_context.drift_report(ROOT, ["future_area/new_service.py"])
        self.assertTrue(report["index_current"])
        self.assertEqual(report["status"], "WARN")
        self.assertEqual(report["unclassified_changes"], ["future_area/new_service.py"])

    def test_handoff_render_is_compact_and_explicit(self) -> None:
        payload = {
            "branch": "feature/example",
            "sha": "abc123",
            "base_ref": "main",
            "objective": "Fix example",
            "changed_files": ["app/example.py"],
            "working_tree": [],
            "verified": ["root cause confirmed"],
            "tests_run": ["tests.test_example"],
            "blockers": [],
            "next_action": "Run full validation.",
            "suggested_tests": ["tests.test_example"],
        }
        rendered = ai_context.render_handoff(payload)
        self.assertIn("Branch: `feature/example`", rendered)
        self.assertIn("SHA: `abc123`", rendered)
        self.assertIn("root cause confirmed", rendered)
        self.assertIn("Run full validation.", rendered)
        self.assertNotIn("full logs", rendered.casefold())

    def test_handoff_suggests_tests_for_interrupted_work_without_reusing_evidence(self) -> None:
        with tempfile.TemporaryDirectory(prefix="atlas-handoff-") as directory:
            root = Path(directory)
            _git(root, "init")
            _git(root, "config", "user.email", "atlas-tests@example.invalid")
            _git(root, "config", "user.name", "Dofus Atlas Tests")
            (root / "tests").mkdir()
            staged = root / "tests/test_staged_contract.py"
            unstaged = root / "tests/test_unstaged_contract.py"
            for path in (staged, unstaged):
                path.write_text("# baseline\n", encoding="utf-8")
            _commit_all(root, "baseline")
            before = ai_context.handoff_payload(root, base_ref="HEAD", objective="resume")
            self.assertEqual(before["suggested_tests"], [])
            for path in (staged, unstaged, root / "tests/test_untracked_contract.py"):
                path.write_text("# interrupted work\n", encoding="utf-8")
            _git(root, "add", "tests/test_staged_contract.py")
            after = ai_context.handoff_payload(root, base_ref="HEAD", objective="resume")
            self.assertEqual(after["changed_files"], [])
            self.assertEqual(after["suggested_tests"], [
                "tests.test_staged_contract", "tests.test_unstaged_contract",
                "tests.test_untracked_contract",
            ])
            self.assertEqual(after["tests_run"], [])
            resume = ai_context.compare_handoff(after, before)
            self.assertIn("CLEAN_WORKTREE_REQUIRED", resume["reasons"])
            self.assertFalse(resume["previous_evidence_reused"])

    def test_handoff_comparison_requires_same_clean_git_context(self) -> None:
        current = {
            "branch": "feature/example", "sha": "a" * 40, "base_sha": "b" * 40,
            "objective": "Fix example", "changed_files": ["app/example.py"],
            "working_tree": [], "context_index_current": True,
        }
        same = ai_context.compare_handoff(current, {**current, "verified": ["old proof"]})
        self.assertEqual(same["status"], "SAME_CLEAN_GIT_CONTEXT")
        self.assertFalse(same["previous_evidence_reused"])
        for field, value in (
            ("sha", "c" * 40), ("base_sha", "c" * 40), ("objective", "New scope"),
            ("working_tree", [" M AGENTS.md"]), ("context_index_current", False),
        ):
            with self.subTest(field=field):
                drift = ai_context.compare_handoff(current, {**current, field: value})
                self.assertEqual(drift["status"], "REPLAN_REQUIRED")
                self.assertFalse(drift["previous_evidence_reused"])

    def test_reading_budget_counts_repeats_and_only_before_patch(self) -> None:
        trace = {
            "schema_version": 1, "candidate_sha": "a" * 40,
            "scenario": "bug", "variant": "B", "environment": "GPT High/GitHub",
            "events": [
                {"kind": "bootstrap", "text": "é" * 5001, "elapsed_ms": 0},
                {"kind": "document", "text": "abc", "elapsed_ms": 2},
                {"kind": "document", "text": "abc", "elapsed_ms": 3},
                {"kind": "tool_call", "text": "{}", "elapsed_ms": 4},
                {"kind": "tool_result", "text": "secret-ish", "elapsed_ms": 6},
                {"kind": "first_patch", "elapsed_ms": 10},
                {"kind": "document", "text": "ignored", "elapsed_ms": 11},
            ],
        }
        report = ai_context.measure_reading_trace(trace)
        self.assertEqual(report["status"], "OBSERVED_TO_FIRST_PATCH")
        self.assertEqual(report["first_patch_elapsed_ms"], 10)
        self.assertEqual(report["payloads"], 5)
        self.assertEqual(report["characters"], 5019)
        self.assertEqual(report["utf8_bytes"], 10020)
        self.assertEqual(report["tool_calls"], 1)
        self.assertEqual(report["by_kind"]["document"]["count"], 2)
        self.assertTrue(report["bootstrap_budget"]["alert"])
        self.assertEqual(report["provider_tokens"], "NOT_MEASURED")
        self.assertNotIn("secret-ish", json.dumps(report))

    def test_reading_budget_partial_and_invalid_trace(self) -> None:
        base = {"schema_version": 1, "candidate_sha": "a" * 40,
                "scenario": "feature", "variant": "A", "environment": "local"}
        events = [{"kind": "document", "text": "texte", "elapsed_ms": 7}]
        report = ai_context.measure_reading_trace({**base, "events": events})
        self.assertEqual(report["status"], "PARTIAL_NO_PATCH")
        self.assertIsNone(report["first_patch_elapsed_ms"])
        self.assertIsNone(report["bootstrap_budget"]["alert"])
        for changes in ({"candidate_sha": "HEAD"}, {"events": []},
                        {"events": [{"kind": "document", "elapsed_ms": 1}]},
                        {"events": [{"kind": "unknown", "text": "", "elapsed_ms": 1}]},
                        {"events": events + [{"kind": "first_patch", "elapsed_ms": 6}]}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                ai_context.measure_reading_trace({**base, "events": events, **changes})

    def test_reading_budget_comparison(self) -> None:
        def trace(variant, number, length, *, patch=True):
            return {
                "schema_version": 1, "candidate_sha": ("a" if variant == "A" else "b") * 40,
                "scenario": "bug", "environment": "GPT High/GitHub", "task_key": "same-task",
                "variant": variant, "capture_id": f"{variant}-{number}",
                "events": [{"kind": "document", "text": "é" * length, "elapsed_ms": 0}]
                          + ([{"kind": "first_patch", "elapsed_ms": length}] if patch else []),
            }
        traces = [trace("A", i, n) for i, n in enumerate((90, 100, 110))]
        traces += [trace("B", i, n) for i, n in enumerate((30, 40, 50))]
        result = ai_context.compare_reading_traces(traces)
        row = result["comparisons"][0]
        self.assertEqual(row["status"], "DESCRIPTIVE_COMPARISON")
        self.assertEqual(row["A"]["metrics"]["characters"], {"median": 100, "min": 90, "max": 110})
        self.assertEqual(row["median_difference_B_minus_A"]["characters"],
                         {"absolute": -60, "percent": -60.0})
        self.assertIsNone(row["median_difference_B_minus_A"]["tool_calls"]["percent"])
        self.assertEqual(result["qualification"], "NOT_VERIFIED")
        self.assertNotIn("ééé", json.dumps(result, ensure_ascii=False))
        fewer = ai_context.compare_reading_traces(traces[:-1])["comparisons"][0]
        self.assertEqual(fewer["status"], "INSUFFICIENT_COMPLETE_SAMPLES")
        self.assertEqual(fewer["median_difference_B_minus_A"], {})
        partial = ai_context.compare_reading_traces(
            traces[:-1] + [trace("B", 2, 50, patch=False)])["comparisons"][0]
        self.assertEqual(partial["status"], "INSUFFICIENT_COMPLETE_SAMPLES")
        self.assertEqual(partial["B"]["partial_samples"], 1)
        for extra in (traces[0], {**trace("B", 4, 50), "candidate_sha": "c" * 40}):
            with self.assertRaises(ValueError):
                ai_context.compare_reading_traces([*traces, extra])
        split = ai_context.compare_reading_traces(
            traces[:3] + [{**item, "task_key": "different-task"} for item in traces[3:]])
        self.assertTrue(all(item["status"] == "UNMATCHED_VARIANTS" for item in split["comparisons"]))

    def test_documentation_budget_refuses_piles_dates_length_and_dead_links(self) -> None:
        self.assertEqual(ai_context.docs_problems(ROOT), [])
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            _git(root, "init")
            (root / "docs").mkdir()
            (root / "docs/ok.md").write_text("[ici](ok.md) [web](https://a.b)\n", encoding="utf-8")
            _git(root, "add", "-A")
            self.assertEqual(ai_context.docs_problems(root), [])
            (root / "docs/AUDIT_2027-01-05.md").write_text("[x](absent.md)", encoding="utf-8")
            (root / "docs/long.md").write_text("mot " * (ai_context.DOCS_MAX_WORDS + 1), encoding="utf-8")
            _git(root, "add", "-A")
            with patch.object(ai_context, "DOCS_MAX_FILES", 2):
                found = "\n".join(ai_context.docs_problems(root))
            for expected in ("3 .md files, limit 2", "dated document", "broken link absent.md", "long.md: 1501 words"):
                self.assertIn(expected, found)

    def test_agent_contract_routes_through_compact_context(self) -> None:
        agents = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
        self.assertIn("tools.ai_context status", agents)
        self.assertIn("AI_CONTEXT.md", agents)
        contract = "docs/AI_AGENT_RULES.md"
        self.assertIn(contract, agents)
        self.assertIn(contract, ai_context.recommended_context([]))
        self.assertTrue((ROOT / contract).is_file())
        hook = (ROOT / "tools/git_hook.py").read_text(encoding="utf-8")
        self.assertIn("sync_index", hook)


if __name__ == "__main__":
    unittest.main()

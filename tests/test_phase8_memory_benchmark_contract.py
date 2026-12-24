from __future__ import annotations

import ast
import math
import unittest
from collections import namedtuple
from pathlib import Path
from types import SimpleNamespace
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
BENCHMARK = ROOT / "tools" / "benchmark_phase8_memory.py"
WORKFLOW = ROOT / ".github" / "workflows" / "phase8-memory-benchmark.yml"


def test_reusable_ram_workflow_does_not_cancel_independent_callers() -> None:
    source = WORKFLOW.read_text(encoding="utf-8")
    assert (
        "group: dof-atlas-phase8-memory-"
        "${{ github.workflow }}-${{ github.event.pull_request.number || github.ref }}"
    ) in source
    assert "cancel-in-progress: true" in source


def test_memory_benchmark_keeps_required_stage_labels() -> None:
    source = BENCHMARK.read_text(encoding="utf-8")
    tree = ast.parse(source)
    strings = {
        node.value
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant) and isinstance(node.value, str)
    }
    expected = {
        "startup_stabilized",
        "after_preload",
        "quests_active",
        "after_quests_home",
        "achievements_active",
        "after_achievements_home",
        "guide_active",
        "after_guide_home",
        "after_guide_home_stabilized",
        "craft_active",
        "after_craft_home",
        "before_equipment_home",
        "equipment_active",
        "after_equipment_home",
        "after_equipment_home_stabilized",
    }
    assert expected <= strings


def test_equipment_start_and_end_settle_for_the_same_time() -> None:
    settles = {
        node.args[2].value: node.args[3].value
        for node in ast.walk(ast.parse(BENCHMARK.read_text(encoding="utf-8")))
        if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "_capture"
        and len(node.args) == 4 and isinstance(node.args[2], ast.Constant)
    }
    assert settles["before_equipment_home"] == settles["after_equipment_home_stabilized"]


def test_memory_benchmark_measures_process_tree_and_equipment_delta() -> None:
    source = BENCHMARK.read_text(encoding="utf-8")
    assert "_descendant_rows" in source
    assert "tree_rss_mb" in source
    assert "child_rss_mb" in source
    assert "peak_tree_rss_mb" in source
    assert '"python_threads_alive"' in source
    assert '"qt_widgets_alive"' in source
    assert '"qt_widget_classes"' in source
    assert '"warmup_processes"' in source
    assert "QApplication.allWidgets()" in source
    assert "achievements_retained_tree_delta_mb" in source
    assert "guide_retained_tree_delta_mb" in source
    assert "craft_retained_tree_delta_mb" in source
    assert '"craft_adapter_module_loaded_before"' in source
    assert '"craft_adapter_module_loaded_after"' in source
    assert 'craft_adapter_loaded_after = "local_dofus_data.compatibility_adapter" in sys.modules' in source
    assert source.index('after_craft_home = _capture(') < source.index("craft_adapter_loaded_after =")
    assert "equipment_tree_delta_active_mb" in source
    assert "equipment_tree_delta_stabilized_mb" in source


class GuideHomeStabilizationContractTests(unittest.TestCase):
    def test_stage_introspection_does_not_contaminate_rss_sample(self) -> None:
        source = BENCHMARK.read_text(encoding="utf-8")
        stage_capture = source[
            source.index("def _capture("):source.index("def _open_guide_with_probe(")
        ]
        flush = stage_capture.index("QApplication.sendPostedEvents(None, QEvent.DeferredDelete)")
        rss = stage_capture.index("sample = memory_snapshot(label)")
        self.assertLess(flush, rss)
        threads = stage_capture.index('sample["python_threads_alive"]')
        widgets = stage_capture.index('sample["qt_widgets_alive"]')
        self.assertLess(rss, threads)
        self.assertLess(rss, widgets)
        self.assertIn("QApplication.allWidgets()", stage_capture)
        self.assertIn('"qt_widget_classes"', stage_capture)

    def test_repeated_real_navigation_retention_is_measured(self) -> None:
        source = BENCHMARK.read_text(encoding="utf-8")
        flow = source[source.index('after_equipment_stable = _capture('):]
        for evidence in (
            "round_trip_home_samples",
            "for cycle in range(1, 3)",
            '("quests", QUESTS_TAB)',
            '("achievements", ACHIEVEMENTS_TAB)',
            "_open_rich_guide_with_probe(app, window, stages)",
            'f"repeat_{cycle}_guide_home"',
            '"round_trip_guide_tree_drift_mb"',
        ):
            self.assertIn(evidence, flow)
        self.assertLess(
            flow.index("for cycle in range(1, 3)"),
            flow.index("sampler.stop()"),
        )

    def test_memory_measures_repeated_home_cycles_without_blocking_at_100mb(self) -> None:
        source = WORKFLOW.read_text(encoding="utf-8")
        self.assertIn("advisory_home_budgets_mb = {", source)
        for label in (
            "after_guide_home_stabilized",
            "repeat_1_quests_home",
            "repeat_1_achievements_home",
            "repeat_1_guide_home",
            "repeat_2_quests_home",
            "repeat_2_achievements_home",
            "repeat_2_guide_home",
        ):
            self.assertIn(f'"{label}": 100.0', source)
        self.assertIn('HOME_TARGET_ADVISORY:', source)
        self.assertIn("::warning title=Memory Home target (advisory)", source)
        self.assertIn("peak_hard_limit_mb = hard_limit(peak_target_mb)", source)
        self.assertIn('classify(peak_tree, peak_target_mb) == "FAIL"', source)
        self.assertIn("::warning title=Peak RAM above target (5% tolerance)", source)

    def test_stabilized_guide_home_has_observable_evidence(self) -> None:
        source = BENCHMARK.read_text(encoding="utf-8")
        flow = source[source.index('sampler.set_phase("guide_catalogue_open")'):]
        first_home = flow.index('after_guide_home = _capture(')
        stable = flow.index('"after_guide_home_stabilized"')
        next_module = flow.index('sampler.set_phase("craft_open")')
        self.assertLess(first_home, stable)
        self.assertLess(stable, next_module)
        self.assertIn('sampler.set_phase("guide_home_stabilized")', flow)
        for metric in (
            "guide_retained_tree_delta_stabilized_mb",
            "guide_incremental_retained_tree_delta_mb",
            "guide_home_stabilization_delta_mb",
        ):
            self.assertIn(f'"{metric}"', flow)


def test_memory_benchmark_avoids_sampler_observer_effect_during_external_warmup() -> None:
    source = BENCHMARK.read_text(encoding="utf-8")
    assert 'os.environ.get("DOFUS_ATLAS_CACHE_WARMUP_TOKEN", "").strip()' in source
    assert "defer_tree_sampler" in source
    assert 'if task == "quests" and defer_tree_sampler:' in source
    assert "sampler.start()" in source
    assert "time.sleep(0.02)" in source


def test_memory_benchmark_counts_external_warmup_process_tree() -> None:
    benchmark = BENCHMARK.read_text(encoding="utf-8")
    workflow = WORKFLOW.read_text(encoding="utf-8")
    assert 'DOFUS_ATLAS_WARMUP_PID' in benchmark
    assert 'DOFUS_ATLAS_WARMUP_PID' in workflow
    assert '_descendant_rows(warmup_pid, rows)' in benchmark
    assert 'counted_pids.add(row.pid)' in benchmark
    assert 'child_mb + warmup_mb' in benchmark
    assert 'and not bool(os.environ.get("DOFUS_ATLAS_WARMUP_PID", "").strip())' in benchmark



def test_memory_benchmark_opens_real_guide_detail_before_home() -> None:
    source = BENCHMARK.read_text(encoding="utf-8")
    assert 'GUIDE_DETAIL_BENCHMARK_ID = "guide_complet"' in source
    helper = source[
        source.index("def _open_rich_guide_with_probe"):
        source.index("def measure")
    ]
    assert "navigate_to_guide" in helper
    assert '"guide_detail_ready"' in helper
    assert 'bool(getattr(view, "_runtime_ready", False))' in helper

    flow = source[source.index('sampler.set_phase("guide_catalogue_open")'):]
    detail = flow.index("_open_rich_guide_with_probe(")
    home = flow.index('window.show_page("Home")')
    assert detail < home


def test_memory_workflow_publishes_and_uploads_evidence() -> None:
    source = WORKFLOW.read_text(encoding="utf-8")
    assert "tools/benchmark_phase8_memory.py" in source
    assert "Publish memory summary" in source
    assert "Upload memory evidence" in source
    assert "phase8-memory-" in source


def test_memory_workflow_keeps_critical_budgets_hard_and_home_advisory() -> None:
    source = WORKFLOW.read_text(encoding="utf-8")
    for label in (
        "after_quests_home",
        "after_achievements_home",
        "after_guide_home",
        "after_craft_home",
        "after_equipment_home_stabilized",
    ):
        assert f'"{label}": 100.0' in source
    assert 'advisory_home_budgets_mb = {' in source
    assert 'preload_status = classify(preload_mb, preload_target_mb)' in source
    assert 'preload memory tolerance exceeded' in source
    assert 'classify(peak_tree, peak_target_mb) == "FAIL"' in source
    assert 'state = classify(measured, budget, allow_negative=True)' in source
    assert 'if state == "FAIL":' in source
    assert 'if state == "WARNING":' in source
    assert 'measured = require_memory_observation(metrics.get(metric), label=metric, allow_negative=True)' in source
    assert 'require_memory_observation(row.get(kind)' in source
    assert '"achievements_retained_tree_delta_mb": 15.0' in source
    assert '"guide_retained_tree_delta_mb": 20.0' in source
    assert '"craft_retained_tree_delta_mb": 2.0' in source
    assert '"equipment_tree_delta_stabilized_mb": 1.0' in source


def test_windows_rss_sampler_reuses_native_bindings() -> None:
    source = BENCHMARK.read_text(encoding="utf-8")
    assert "@lru_cache(maxsize=1)" in source
    assert "def _windows_api_dlls():" in source
    assert "class _ProcessEntry32W(ctypes.Structure):" in source
    assert "class _ProcessMemoryCounters(ctypes.Structure):" in source
    assert "kernel32, psapi = _windows_api_dlls()" in source


def test_memory_benchmark_cannot_skip_a_fast_external_warmup() -> None:
    benchmark = BENCHMARK.read_text(encoding="utf-8")
    workflow = WORKFLOW.read_text(encoding="utf-8")
    warmup = (ROOT / "app" / "startup_cache_warmup.py").read_text(encoding="utf-8")
    assert "DOFUS_ATLAS_WARMUP_GO_FILE" in benchmark
    assert "DOFUS_ATLAS_WARMUP_GO_FILE" in warmup
    assert "DOFUS_ATLAS_WARMUP_GO_FILE" in workflow
    assert "_wait_for_memory_sampler(go_file)" in warmup
    assert "sampler.warmup_worker_seen" in benchmark
    assert "Invalid RAM evidence: external warmup child was never sampled" in benchmark
    assert "Path(go_file).touch(exist_ok=False)" in benchmark
    assert "Remove-Item Env:DOFUS_ATLAS_WARMUP_GO_FILE" in workflow


class WindowsProcessLineageTests(unittest.TestCase):
    """Reused Windows parent PIDs must not inflate an Atlas warmup memory peak."""

    def _descendants(self, creation_times, rows, root=100):
        source = BENCHMARK.read_text(encoding="utf-8")
        module = ast.parse(source)
        method = next(
            node for node in module.body
            if isinstance(node, ast.FunctionDef) and node.name == "_descendant_rows"
        )
        namespace = {
            "os": SimpleNamespace(name="nt", getpid=lambda: 999),
            "ProcessRow": namedtuple("ProcessRow", "pid parent_pid name"),
            "_windows_process_creation_time": creation_times.get,
        }
        exec(
            compile(ast.Module(body=[method], type_ignores=[]), str(BENCHMARK), "exec"),
            namespace,
        )
        Row = namespace["ProcessRow"]
        return namespace["_descendant_rows"](
            root, [Row(*row) for row in rows]
        )

    def test_reused_parent_pid_excludes_old_system_processes_and_descendants(self):
        rows = [
            (200, 100, "python.exe"),      # Real cache-warmup worker
            (300, 200, "python.exe"),      # Real worker descendant
            (400, 100, "dwm.exe"),         # Started before PID 100 was reused
            (500, 400, "winlogon.exe"),    # Must not traverse rejected subtree
            (600, 300, "python.exe"),
        ]
        timestamps = {100: 100, 200: 120, 300: 130, 400: 10, 500: 15, 600: 140}
        found = self._descendants(timestamps, rows)
        self.assertEqual({row.pid for row in found}, {200, 300, 600})

    def test_unverifiable_child_or_root_is_not_counted_as_verified(self):
        rows = [(200, 100, "python.exe"), (300, 200, "python.exe")]
        self.assertEqual(self._descendants({100: 100, 300: 130}, rows), [])
        self.assertEqual(self._descendants({200: 120, 300: 130}, rows), [])

    def test_unverified_atlas_root_fails_closed_instead_of_undercounting_ram(self):
        rows = [(200, 999, "python.exe")]
        with self.assertRaisesRegex(RuntimeError, "Atlas process ancestry"):
            self._descendants({200: 120}, rows, root=999)
        # Missing external warmup is not a running Atlas process.
        self.assertEqual(self._descendants({200: 120}, rows, root=100), [])

    def test_benchmark_uses_native_creation_times_without_weakening_limits(self):
        source = BENCHMARK.read_text(encoding="utf-8")
        self.assertIn("kernel32.GetProcessTimes", source)
        self.assertIn("started < start_times[row.parent_pid]", source)
        workflow = WORKFLOW.read_text(encoding="utf-8")
        self.assertIn("peak_target_mb = 220.0", workflow)
        self.assertIn("peak_hard_limit_mb = hard_limit(peak_target_mb)", workflow)


class MemoryPeakConsolidationTests(unittest.TestCase):
    def _consolidate(self, stages, *, parent=100.0, tree=150.0):
        module = ast.parse(BENCHMARK.read_text(encoding="utf-8"))
        names = {"_rss_observation", "_parent_peak_observation", "_consolidate_memory_peaks"}
        methods = [
            node for node in module.body
            if isinstance(node, ast.FunctionDef) and node.name in names
        ]
        namespace = {"math": math, "Any": Any}
        exec(compile(ast.Module(body=methods, type_ignores=[]), str(BENCHMARK), "exec"), namespace)
        return namespace["_consolidate_memory_peaks"](
            stages,
            sampled_process_mb=parent,
            sampled_process_evidence={"phase": "sampled_parent", "source": "parent_high_water"},
            sampled_tree_mb=tree,
            sampled_tree_evidence={"phase": "sampled_tree", "tree_rss_mb": tree},
        )

    def test_checkpoint_can_raise_published_peak_without_adding_unrelated_peaks(self):
        result = self._consolidate([
            {"label": "warmup", "tree_rss_mb": 240, "process_rss_mb": 100,
             "warmup_rss_mb": 140},
            {"label": "detail", "tree_rss_mb": 190, "process_rss_mb": 180},
        ])
        self.assertEqual(result["peak_tree_rss_mb"], 240)
        self.assertEqual(result["peak_tree_sample"]["phase"], "warmup")
        self.assertEqual(result["peak_tree_sample"]["source"], "checkpoint")
        self.assertEqual(result["checkpoint_tree_peak_rss_mb"], 240)
        self.assertEqual(result["sampler_tree_peak_rss_mb"], 150)
        self.assertTrue(result["checkpoint_exceeds_sampler_tree_peak"])
        self.assertEqual(result["peak_process_rss_mb"], 180)

    def test_sampler_peak_is_not_reduced_by_smaller_checkpoints(self):
        result = self._consolidate([{"label": "home", "tree_rss_mb": 125}], tree=210)
        self.assertEqual(result["peak_tree_rss_mb"], 210)
        self.assertEqual(result["peak_tree_sample"]["source"], "sampler")
        self.assertFalse(result["checkpoint_exceeds_sampler_tree_peak"])

    def test_native_parent_high_water_is_a_lower_bound_not_a_concurrent_tree(self):
        result = self._consolidate([
            {"label": "detail", "tree_rss_mb": 200, "process_rss_mb": 100,
             "process_peak_rss_mb": 260, "child_rss_mb": 100},
        ])
        self.assertEqual(result["peak_tree_rss_mb"], 260)
        self.assertEqual(result["peak_process_rss_mb"], 260)
        self.assertEqual(result["peak_tree_sample"]["source"], "parent_high_water")
        self.assertNotIn("child_rss_mb", result["peak_tree_sample"])
        self.assertEqual(result["checkpoint_tree_peak_rss_mb"], 200)

    def test_invalid_observations_cannot_replace_valid_evidence(self):
        result = self._consolidate([
            {"tree_rss_mb": value, "process_peak_rss_mb": value}
            for value in (True, None, -1, math.nan, math.inf, "900")
        ], parent=170, tree=150)
        self.assertEqual(result["peak_tree_rss_mb"], 170)
        self.assertEqual(result["peak_tree_sample"]["phase"], "sampled_parent")
        self.assertEqual(result["checkpoint_tree_peak_rss_mb"], 0)

    def test_measure_uses_consolidated_peak_for_the_existing_gate(self):
        source = BENCHMARK.read_text(encoding="utf-8")
        measure = source[source.index("def measure("):source.index("def parse_args(")]
        self.assertIn("**_consolidate_memory_peaks(", measure)
        self.assertIn("sampled_process_evidence=sampler.peak_process_sample", measure)
        self.assertNotIn('"peak_tree_rss_mb": round(sampler.peak_tree_rss_mb', measure)

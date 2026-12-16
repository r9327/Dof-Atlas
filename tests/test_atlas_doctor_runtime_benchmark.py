from __future__ import annotations

import subprocess
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from tools.atlas_doctor_lib.runtime_benchmark import (
    aggregate_samples,
    attach_baseline_comparison,
    compare_to_baseline,
)


class AtlasDoctorRuntimeBenchmarkTests(unittest.TestCase):
    def detail_benchmarks(self):
        from tools.atlas_doctor_lib import runtime_benchmark as doctor
        from app.modules.encyclopedia.tools import benchmark_guides_performance as phase

        return (
            (doctor, doctor._first_achievement_detail,
             "_current_encyclopedia_page", "_wait_until_with_ui_block"),
            (phase, phase.first_achievement_detail,
             "current_encyclopedia_page", "wait_until_with_ui_block"),
        )

    def test_first_detail_waits_until_worker_renders_without_eager_catalogue(self):
        view = SimpleNamespace(
            _runtime_ready=True, achievements=[],
            filtered=[SimpleNamespace(id=42)],
            select_achievement=Mock(return_value=True),
            current_achievement_id=42, _detail_open=False,
            _detail_requested=(1, 42), _detail_worker_running=True,
        )
        page = SimpleNamespace(get_achievements_view=lambda: view)

        def simulate_worker_completion(app, predicate, timeout, description):
            self.assertEqual(timeout, 30.0)
            self.assertIn("42", description)
            self.assertFalse(predicate())  # Worker is still running.
            view._detail_worker_running = False
            view._detail_requested = None
            view._detail_open = True
            self.assertTrue(predicate())  # Actual detail now displayed.
            return 7.5  # Qt UI-block measurement, not only click time.

        for module, measure, page_name, wait_name in self.detail_benchmarks():
            with self.subTest(module=module.__name__), patch.object(
                module, page_name, return_value=page
            ), patch.object(
                module, wait_name, side_effect=simulate_worker_completion
            ) as wait:
                view.select_achievement.reset_mock()
                view._detail_open = False
                view._detail_requested = (1, 42)
                view._detail_worker_running = True
                elapsed, ident, block = measure(object(), object())
                self.assertEqual(ident, 42)
                self.assertGreaterEqual(elapsed, 0)
                self.assertGreaterEqual(block, 7.5)
                wait.assert_called_once()
                view.select_achievement.assert_called_once_with(42)
                self.assertEqual(view.achievements, [])

    def test_first_detail_rejects_empty_invalid_or_unselectable_catalogue(self):
        for module, measure, page_name, wait_name in self.detail_benchmarks():
            for refs, selected, error in (
                ([], True, "no selectable achievement"),
                ([SimpleNamespace(id=0)], True, "invalid achievement id"),
                ([SimpleNamespace(id=42)], False, "Unable to select Success"),
            ):
                view = SimpleNamespace(
                    _runtime_ready=True, achievements=[SimpleNamespace(id=99)],
                    filtered=refs, select_achievement=Mock(return_value=selected),
                )
                page = SimpleNamespace(get_achievements_view=lambda: view)
                with self.subTest(module=module.__name__, error=error), patch.object(
                    module, page_name, return_value=page
                ), patch.object(module, wait_name) as wait:
                    with self.assertRaisesRegex(RuntimeError, error):
                        measure(object(), object())
                    wait.assert_not_called()

    def test_first_detail_does_not_report_a_failed_worker_as_loaded(self):
        for module, measure, page_name, wait_name in self.detail_benchmarks():
            view = SimpleNamespace(
                _runtime_ready=True, achievements=[],
                filtered=[SimpleNamespace(id=42)],
                select_achievement=Mock(return_value=True),
                current_achievement_id=42,
                _detail_open=False, _detail_requested=None,
                _detail_worker_running=False,
            )
            page = SimpleNamespace(get_achievements_view=lambda: view)
            def assert_worker_completion(app, predicate, timeout, description):
                return predicate()
            with self.subTest(module=module.__name__), patch.object(
                module, page_name, return_value=page
            ), patch.object(
                module, wait_name, side_effect=assert_worker_completion
            ):
                with self.assertRaisesRegex(RuntimeError, "detail failed to render"):
                    measure(object(), object())

    @staticmethod
    def sample(*, head: str, startup_ms: float, rss_mb: float) -> dict[str, object]:
        return {
            "schema_version": 1,
            "kind": "atlas_doctor_runtime_sample",
            "environment": {
                "platform": "Windows-test",
                "python": "3.13.15",
                "pyside": "6.11.1",
                "qt_qpa_platform": "offscreen",
                "git_head": head,
            },
            "metrics": {
                "startup_stabilized_ms": startup_ms,
                "startup_stabilized_rss_mb": rss_mb,
                "hot_round_trip_guide": {
                    "avg_ms": startup_ms / 10.0,
                    "max_ms": startup_ms / 8.0,
                },
                "startup_preload_state": "DEFERRED_ON_DEMAND",
                "achievement_detail_sources_ready": True,
            },
        }

    def test_idle_cpu_measures_actual_wall_time_and_machine_denominator(self):
        from tools.atlas_doctor_lib import runtime_benchmark as doctor

        app = object()
        with (patch.object(doctor.time, "perf_counter", side_effect=[10.0, 11.25]),
              patch.object(doctor.time, "process_time", side_effect=[2.0, 2.125]),
              patch.object(doctor, "_pump_events") as pump):
            result = doctor._measure_idle_cpu(app, 1.0, logical_cpu_count=8)
        pump.assert_called_once_with(app, 1.0)
        self.assertEqual(result["idle_cpu_sample_seconds"], 1.0)
        self.assertEqual(result["idle_cpu_observed_seconds"], 1.25)
        self.assertEqual(result["idle_cpu_process_seconds"], 0.125)
        self.assertEqual(result["idle_cpu_percent_one_core"], 10.0)
        self.assertEqual(result["idle_parent_cpu_machine_capacity_percent"], 1.25)

    def test_idle_cpu_distinguishes_zero_from_unavailable(self):
        from tools.atlas_doctor_lib import runtime_benchmark as doctor

        for count, wall, cpu, expected_core, expected_capacity in (
            (8, 1.0, 0.0, 0.0, 0.0),
            (None, 1.0, 0.25, 25.0, None),
            (0, 1.0, 0.25, 25.0, None),
            (True, 1.0, 0.25, 25.0, None),
            (8, 0.0, 0.25, None, None),
        ):
            with self.subTest(count=count, wall=wall, cpu=cpu):
                with (patch.object(doctor.time, "perf_counter", side_effect=[0.0, wall]),
                      patch.object(doctor.time, "process_time", side_effect=[0.0, cpu]),
                      patch.object(doctor, "_pump_events")):
                    result = doctor._measure_idle_cpu(object(), 1.0, logical_cpu_count=count)
                self.assertEqual(result["idle_cpu_percent_one_core"], expected_core)
                self.assertEqual(result["idle_parent_cpu_machine_capacity_percent"], expected_capacity)

    def test_cpu_capacity_aggregation_rejects_mixed_or_invalid_denominators(self):
        metric = "idle_parent_cpu_machine_capacity_percent"
        first = self.sample(head="new", startup_ms=100, rss_mb=95)
        second = self.sample(head="new", startup_ms=100, rss_mb=95)
        first["environment"]["logical_cpu_count"] = 8
        first["metrics"][metric] = 0.125
        second["metrics"][metric] = 0.25
        for count in (None, 4, 0, True, 8.0, "8"):
            with self.subTest(count=count):
                second["environment"]["logical_cpu_count"] = count
                with self.assertRaisesRegex(ValueError, "logical_cpu_count"):
                    aggregate_samples([first, second])
        second["environment"]["logical_cpu_count"] = 8
        report = aggregate_samples([first, second])
        distribution = report["distributions"][metric]
        self.assertEqual(distribution["unit"], "% machine capacity (parent)")
        self.assertEqual(distribution["sample_count"], 2)
        self.assertEqual(distribution["p50"], 0.125)
        self.assertEqual(distribution["p95"], 0.25)
        self.assertEqual(distribution["p99_quality"], "DESCRIPTIVE_ONLY")
        first["environment"].pop("logical_cpu_count")
        with self.assertRaisesRegex(ValueError, "denominator"):
            aggregate_samples([first])

    def test_cpu_capacity_comparison_preserves_legacy_shared_costs(self):
        metric = "idle_parent_cpu_machine_capacity_percent"
        new = self.sample(head="new", startup_ms=100, rss_mb=95)
        old = self.sample(head="old", startup_ms=100, rss_mb=95)
        new["environment"]["logical_cpu_count"] = 8
        new["metrics"][metric] = 0.125
        current = aggregate_samples([new])
        legacy = aggregate_samples([old])
        # An imported older report without a denominator cannot support this
        # comparison even if it happens to contain a capacity field.
        legacy["medians"][metric] = 0.25
        comparison = compare_to_baseline(current, legacy)
        metrics = {row["metric"] for row in comparison["metrics"]}
        self.assertIn("startup_stabilized_ms", metrics)
        self.assertNotIn(metric, metrics)
        old["environment"]["logical_cpu_count"] = 8
        old["metrics"][metric] = 0.25
        baseline = aggregate_samples([old])
        comparison = compare_to_baseline(current, baseline)
        self.assertEqual(
            next(row["delta_percent"] for row in comparison["metrics"] if row["metric"] == metric),
            -50.0,
        )
        for count in (4, True, 0):
            with self.subTest(count=count):
                baseline["environment"]["logical_cpu_count"] = count
                comparison = compare_to_baseline(current, baseline)
                self.assertEqual(comparison["status"], "UNAVAILABLE")
                self.assertEqual(comparison["environment_mismatches"], ["logical_cpu_count"])

    def test_aggregate_samples_uses_medians_and_preserves_compatibility_after(self) -> None:
        benchmark = aggregate_samples(
            [
                self.sample(head="abc", startup_ms=120.0, rss_mb=101.0),
                self.sample(head="abc", startup_ms=100.0, rss_mb=99.0),
                self.sample(head="abc", startup_ms=110.0, rss_mb=100.0),
            ]
        )

        self.assertEqual(benchmark["sample_count"], 3)
        self.assertEqual(benchmark["environment"]["git_head"], "abc")
        self.assertEqual(benchmark["environment"]["sample_count"], 3)
        self.assertEqual(benchmark["medians"]["startup_stabilized_ms"], 110.0)
        self.assertEqual(benchmark["medians"]["startup_stabilized_rss_mb"], 100.0)
        self.assertEqual(benchmark["medians"]["hot_round_trip_guide"]["avg_ms"], 11.0)
        self.assertEqual(benchmark["after"], benchmark["medians"])

    def test_success_distributions_report_exact_ranks_and_sample_quality(self) -> None:
        samples = [
            self.sample(head="sha", startup_ms=120, rss_mb=100),
            self.sample(head="sha", startup_ms=140, rss_mb=101),
            self.sample(head="sha", startup_ms=160, rss_mb=102),
        ]
        for value, sample in zip((90.0, 120.0, 210.0), samples):
            sample["metrics"]["first_achievement_detail_ms"] = value
            sample["metrics"]["rss_after_first_achievement_detail_mb"] = 101.0

        benchmark = aggregate_samples(samples)
        timings = benchmark["distributions"]["first_achievement_detail_ms"]
        self.assertEqual(timings["sample_count"], 3)
        self.assertEqual(timings["p50"], 120.0)
        self.assertEqual(timings["p95"], 210.0)
        self.assertEqual(timings["p99"], 210.0)
        self.assertEqual(timings["unit"], "ms")
        self.assertEqual(timings["p99_quality"], "DESCRIPTIVE_ONLY")
        self.assertEqual(benchmark["medians"]["first_achievement_detail_ms"], 120.0)
        rss = benchmark["distributions"]["rss_after_first_achievement_detail_mb"]
        self.assertEqual(rss["unit"], "MB")
        self.assertEqual(rss["p95"], 101.0)
        self.assertNotIn("achievements_open_ms", benchmark["distributions"])
        self.assertEqual(benchmark["after"], benchmark["medians"])

    def test_distributions_cover_all_measured_costs_with_matching_units(self):
        samples = [self.sample(head="sha", startup_ms=i, rss_mb=80 + i)
                   for i in range(1, 101)]
        for i, sample in enumerate(samples, 1):
            sample["metrics"].update(
                quests_open_ms=i * 2,
                guide_open_ms=i * 3,
                idle_cpu_percent_one_core=i / 10,
                example_percent=i / 100,
                first_achievement_id=i,
                hot_round_trip_cycles=5,
            )
        report = aggregate_samples(samples)
        costs = report["distributions"]
        self.assertEqual(costs["startup_stabilized_ms"], {
            "unit": "ms", "sample_count": 100, "planned_samples": 100,
            "min": 1.0, "p50": 50.0, "p95": 95.0, "p99": 99.0, "max": 100.0,
            "p95_quality": "SAMPLED", "p99_quality": "SAMPLED",
        })
        self.assertEqual(costs["startup_stabilized_rss_mb"]["unit"], "MB")
        self.assertEqual(costs["quests_open_ms"]["p95"], 190)
        self.assertEqual(costs["guide_open_ms"]["p99"], 297)
        self.assertEqual(costs["hot_round_trip_guide.avg_ms"]["p50"], 5)
        self.assertEqual(costs["hot_round_trip_guide.max_ms"]["max"], 12.5)
        self.assertEqual(costs["idle_cpu_percent_one_core"]["unit"], "% one core")
        self.assertEqual(costs["idle_cpu_percent_one_core"]["p95"], 9.5)
        self.assertEqual(costs["example_percent"]["unit"], "%")
        self.assertNotIn("first_achievement_id", costs)
        self.assertNotIn("hot_round_trip_cycles", costs)
        self.assertNotIn("achievement_detail_sources_ready", costs)
        self.assertEqual(report["medians"]["startup_stabilized_ms"], 50.5)
        self.assertEqual(report["after"], report["medians"])
        self.assertEqual(report["success_catalogue_strata"]["UNKNOWN"]["distributions"], {})

    def test_distribution_coverage_excludes_invalid_and_missing_costs(self):
        values = (0, 10, None, float("nan"), float("inf"), -1, True, "5")
        samples = [self.sample(head="sha", startup_ms=100, rss_mb=100) for _ in values]
        for sample, value in zip(samples, values):
            if value is not None:
                sample["metrics"]["guide_open_ms"] = value
            sample["metrics"]["rss_after_guide_mb"] = None
        report = aggregate_samples(samples)
        guide = report["distributions"]["guide_open_ms"]
        self.assertEqual(guide["sample_count"], 2)
        self.assertEqual(guide["planned_samples"], len(values))
        self.assertEqual((guide["min"], guide["p50"], guide["p95"], guide["max"]),
                         (0, 0, 10, 10))
        self.assertEqual(guide["p95_quality"], "INCOMPLETE")
        self.assertEqual(guide["p99_quality"], "INCOMPLETE")
        self.assertNotIn("rss_after_guide_mb", report["distributions"])
        self.assertEqual(report["distributions"]["startup_stabilized_ms"]["p95_quality"],
                         "DESCRIPTIVE_ONLY")

    def test_rejects_missing_environment_even_when_all_samples_match(self):
        for key in ("git_head", "platform", "python", "pyside", "qt_qpa_platform"):
            for value in (None, "", "UNKNOWN", False):
                with self.subTest(key=key, value=value):
                    samples = [self.sample(head="sha", startup_ms=100, rss_mb=100)
                               for _ in range(2)]
                    for sample in samples:
                        if value is None:
                            del sample["environment"][key]
                        else:
                            sample["environment"][key] = value
                    with self.assertRaisesRegex(ValueError, key):
                        aggregate_samples(samples)

    def test_success_catalogue_strata_never_infer_cold_cache_from_sample_order(self):
        samples = [self.sample(head="sha", startup_ms=100, rss_mb=100) for _ in range(4)]
        cases = (
            (False, "DISPOSABLE_WORKER", 19000),
            (False, "COMPACT_CACHE", 80),
            (True, "COMPACT_CACHE", 30),
            (None, "UNKNOWN", 120),
        )
        for sample, (loaded, source, timing) in zip(samples, cases):
            sample["metrics"]["achievements_open_ms"] = timing
            if loaded is not None:
                sample["success_catalogue"] = {
                    "before_open": {"loaded": loaded},
                    "after_open": {"loaded": True, "load_source": source},
                }
        strata = aggregate_samples(samples)["success_catalogue_strata"]
        for label, expected in (("DISPOSABLE_WORKER", 19000), ("COMPACT_CACHE", 80),
                                ("ALREADY_LOADED", 30), ("UNKNOWN", 120)):
            self.assertEqual(strata[label]["sample_count"], 1)
            self.assertEqual(strata[label]["distributions"]["achievements_open_ms"]["p95"], expected)

    def test_reject_mixed_sha_or_qt_environment_before_benchmark_aggregation(self) -> None:
        first = self.sample(head="a1", startup_ms=100, rss_mb=95)
        different = self.sample(head="b2", startup_ms=120, rss_mb=96)
        with self.assertRaisesRegex(ValueError, "git_head"):
            aggregate_samples([first, different])

        different["environment"]["git_head"] = "a1"
        different["environment"]["pyside"] = "other-Qt"
        with self.assertRaisesRegex(ValueError, "pyside"):
            aggregate_samples([first, different])

        different["environment"]["pyside"] = first["environment"]["pyside"]
        self.assertEqual(aggregate_samples([first, different])["sample_count"], 2)

    def test_compare_to_legacy_baseline_reports_cost_deltas(self) -> None:
        current = aggregate_samples(
            [self.sample(head="new", startup_ms=120.0, rss_mb=100.0)]
        )
        baseline = {
            "environment": {
                "platform": "Windows-test",
                "python": "3.13.15",
                "pyside": "6.11.1",
                "qt_qpa_platform": "offscreen",
                "git_head": "old",
            },
            "after": {
                "startup_stabilized_ms": 100.0,
                "startup_stabilized_rss_mb": 100.0,
            },
        }

        comparison = compare_to_baseline(current, baseline)

        self.assertEqual(comparison["status"], "WARN")
        self.assertEqual(comparison["baseline_git_head"], "old")
        startup = next(
            row
            for row in comparison["metrics"]
            if row["metric"] == "startup_stabilized_ms"
        )
        self.assertEqual(startup["delta_percent"], 20.0)
        self.assertEqual(len(comparison["regressions_15pct"]), 1)

    def test_baseline_comparison_never_passes_without_valid_common_costs(self) -> None:
        current = aggregate_samples([self.sample(head="new", startup_ms=100, rss_mb=100)])
        environment = {**current["environment"], "git_head": "old"}
        for metrics in ({}, {"other_ms": 20}, {"startup_stabilized_ms": float("nan")},
                        {"startup_stabilized_ms": float("inf")}, {"startup_stabilized_ms": -1}):
            with self.subTest(metrics=metrics):
                baseline = {"environment": environment, "medians": metrics}
                self.assertEqual(compare_to_baseline(current, baseline)["status"], "UNAVAILABLE")
        baseline = {"environment": {**environment, "git_head": "unknown"},
                    "medians": current["medians"]}
        self.assertEqual(compare_to_baseline(current, baseline)["status"], "UNAVAILABLE")

    def test_environment_mismatch_refuses_false_comparison(self) -> None:
        current = aggregate_samples(
            [self.sample(head="new", startup_ms=100.0, rss_mb=100.0)]
        )
        baseline = {
            "environment": {
                "platform": "Linux-test",
                "python": "3.13.15",
                "pyside": "6.11.1",
                "qt_qpa_platform": "offscreen",
                "git_head": "old",
            },
            "medians": {
                "startup_stabilized_ms": 90.0,
                "startup_stabilized_rss_mb": 90.0,
            },
        }

        comparison = compare_to_baseline(current, baseline)

        self.assertEqual(comparison["status"], "UNAVAILABLE")
        self.assertEqual(comparison["environment_mismatches"], ["platform"])

    def test_baseline_worktree_cleanup_retries_transient_windows_lock(self):
        from tools.atlas_doctor_lib import perf
        failure = subprocess.CalledProcessError(
            1, ["git", "worktree", "remove"], stderr="file is being used"
        )
        with patch.object(perf.subprocess, "run", side_effect=[failure, Mock()]) as run, \
                patch.object(perf.time, "sleep") as sleep:
            perf._remove_baseline_worktree(Path("candidate"), Path("base"), {})
        self.assertEqual(run.call_count, 2)
        sleep.assert_called_once_with(0.25)

    def test_baseline_cleanup_failure_retains_git_diagnostic(self):
        from tools.atlas_doctor_lib import perf
        failure = subprocess.CalledProcessError(
            1, ["git", "worktree", "remove"], stderr="file is being used"
        )
        with patch.object(perf.subprocess, "run", side_effect=failure) as run, \
                patch.object(perf.time, "sleep"):
            with self.assertRaisesRegex(ValueError, "file is being used"):
                perf._remove_baseline_worktree(Path("candidate"), Path("base"), {})
        self.assertEqual(run.call_count, 5)

    def test_same_runner_comparison_excludes_changed_detail_probe(self):
        from tools.atlas_doctor_lib.perf import _paired_success_comparison
        env = {"platform": "Windows", "python": "3.13", "pyside": "6.12", "qt_qpa_platform": "offscreen"}
        def report(sha, opening, detail):
            return {"samples": [{"environment": {**env, "git_head": sha},
                "metrics": {"achievements_open_ms": opening,
                            "achievements_open_max_ui_block_ms": 12,
                            "rss_after_achievements_mb": 90,
                            "first_achievement_detail_ms": detail}}]}
        paired = _paired_success_comparison(report("new", 50, 2000), report("old", 100, 10))
        self.assertEqual(paired["scope"], "SUCCESS_FIRST_VIEW_ONLY")
        self.assertEqual(paired["baseline_sha"], "old")
        self.assertEqual(paired["candidate_sha"], "new")
        metrics = {row["metric"]: row for row in paired["comparison"]["metrics"]}
        self.assertEqual(metrics["achievements_open_ms"]["delta_percent"], -50)
        self.assertNotIn("first_achievement_detail_ms", metrics)
        self.assertEqual(paired["comparison"]["status"], "PASS")
        self.assertFalse(paired["catalogue_strata_comparable"])
        self.assertIn("UNKNOWN", paired["baseline_catalogue_strata"])

    def test_same_runner_comparison_rejects_incomplete_or_unbalanced_samples(self):
        from tools.atlas_doctor_lib.perf import _paired_success_comparison

        def sample(sha, value):
            row = self.sample(head=sha, startup_ms=10, rss_mb=10)
            row["metrics"].update(achievements_open_ms=value,
                                  achievements_open_max_ui_block_ms=12,
                                  rss_after_achievements_mb=90)
            return row
        before = {"samples": [sample("old", 100), sample("old", 100)]}
        for invalid in (None, float("nan"), float("inf"), -1, True):
            with self.subTest(invalid=invalid):
                after = {"samples": [sample("new", 50), sample("new", invalid)]}
                paired = _paired_success_comparison(after, before)
                self.assertEqual(paired["comparison"]["status"], "UNAVAILABLE")
                self.assertIn("candidate:2:achievements_open_ms",
                              paired["comparison"]["incomplete_samples"])
        unequal = _paired_success_comparison({"samples": [sample("new", 50)]}, before)
        self.assertEqual(unequal["comparison"]["status"], "UNAVAILABLE")
        paired = _paired_success_comparison({"samples": [sample("new", 50), sample("new", 60)]}, before)
        self.assertEqual(paired["comparison"]["status"], "PASS")
        self.assertEqual(paired["candidate_distributions"]["achievements_open_max_ui_block_ms"]["p95"], 12)

    def test_quest_coverage_evidence_rejects_changed_sha_or_incomplete_inventory(self):
        from tools.atlas_doctor_lib import perf
        root = Path("candidate")
        good = {"quests_considered": 1976, "counts": {},
                "native_start_coverage": {"quests_considered": 1976, "counts": {}}}
        with patch.object(perf, "git_state", return_value={"head": "candidate"}), \
                patch.object(perf, "_local_quest_coverage", return_value=good) as audit:
            report = perf.collect_quest_coverage_evidence(root, "candidate")
            self.assertEqual(report, {"status": "MEASURED", "git_head": "candidate",
                                      "coverage": good})
            audit.assert_called_once_with(root)
        with patch.object(perf, "git_state", return_value={"head": "other"}), \
                patch.object(perf, "_local_quest_coverage") as audit:
            self.assertEqual(perf.collect_quest_coverage_evidence(root, "candidate")["status"],
                             "UNAVAILABLE")
            audit.assert_not_called()
        with patch.object(perf, "git_state", side_effect=[{"head": "candidate"}, {"head": "other"}]), \
                patch.object(perf, "_local_quest_coverage", return_value=good):
            self.assertEqual(perf.collect_quest_coverage_evidence(root, "candidate")["status"],
                             "UNAVAILABLE")
        for bad in ({}, {"quests_considered": 0, "native_start_coverage": {"quests_considered": 0}},
                    {"quests_considered": 1976, "native_start_coverage": {"quests_considered": 1}}):
            with patch.object(perf, "git_state", return_value={"head": "candidate"}), \
                    patch.object(perf, "_local_quest_coverage", return_value=bad):
                self.assertEqual(perf.collect_quest_coverage_evidence(root, "candidate")["status"],
                                 "UNAVAILABLE")

    def test_quest_coverage_evidence_preserves_subprocess_error(self):
        from tools.atlas_doctor_lib import perf
        failure = subprocess.CalledProcessError(1, ["audit"], stderr="Missing native source")
        with patch.object(perf, "git_state", return_value={"head": "candidate"}), \
                patch.object(perf, "_local_quest_coverage", side_effect=failure):
            report = perf.collect_quest_coverage_evidence(Path("candidate"), "candidate")
        self.assertEqual(report["status"], "UNAVAILABLE")
        self.assertIn("Missing native source", report["reason"])

    def test_attach_baseline_keeps_reproducible_baseline_snapshot(self) -> None:
        current = aggregate_samples(
            [self.sample(head="new", startup_ms=100.0, rss_mb=100.0)]
        )
        baseline = aggregate_samples(
            [self.sample(head="old", startup_ms=95.0, rss_mb=99.0)]
        )

        result = attach_baseline_comparison(current, baseline)
        baseline["medians"]["startup_stabilized_ms"] = 1.0

        self.assertEqual(result["baseline"]["environment"]["git_head"], "old")
        self.assertEqual(result["baseline"]["medians"]["startup_stabilized_ms"], 95.0)
        self.assertEqual(result["comparison"]["status"], "PASS")


if __name__ == "__main__":
    unittest.main()

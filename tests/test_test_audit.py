from __future__ import annotations

import contextlib
import io
import json
import subprocess
import tempfile
import textwrap
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from tools.test_audit import history, measure, runner


class RunnerTests(unittest.TestCase):
    def test_child_records_outcome_duration_and_repository_reads(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            runner.campaign([runner.ROOT], ["tests.test_character_identity_contract"], output,
                            with_coverage=False, timeout=120)
            payload = json.loads((output / "tests.test_character_identity_contract.json").read_text(encoding="utf-8"))
        self.assertEqual(sorted(payload["declared"]), sorted(payload["tests"]))
        for row in payload["tests"].values():
            self.assertEqual(row["outcome"], "ok")
            self.assertGreaterEqual(row["seconds"], 0)
            self.assertIsInstance(row["reads"], list)

    def test_every_test_file_belongs_to_the_campaign(self) -> None:
        expected = {f"tests.{path.stem}" for path in (runner.ROOT / "tests").glob("test_*.py")}
        self.assertEqual(set(runner.test_modules(runner.ROOT)), expected)


class HistoryTests(unittest.TestCase):
    TEST = "tests.test_quest.QuestTests.test_done"

    def test_log_ids_are_canonical_for_both_discovery_styles(self) -> None:
        log = textwrap.dedent("""\
            2026-12-01T10:00:00.0Z \x1b[31mFAIL: test_done (tests.test_quest.QuestTests.test_done)\x1b[0m
            2026-12-01T10:00:00.0Z ERROR: test_other (test_quest.QuestTests.test_other)
            2026-12-01T10:00:00.0Z ERROR: test_gone (unittest.loader._FailedTest.test_gone)
            2026-12-01T10:00:00.0Z test_fine (tests.test_quest.QuestTests.test_fine) ... ok
        """)
        self.assertEqual(history.failed_tests(log), {
            self.TEST, "tests.test_quest.QuestTests.test_other", "tests.test_gone.(import)"})

    def _classify(self, green_sha: str | None, paths: list[str], job: str = "unit") -> dict:
        red = {"id": 1, "path": "w.yml", "head_branch": "b", "created_at": "2026-12-01T10:00:00Z", "head_sha": "red"}
        runs = [red]
        if green_sha is not None:
            runs.append({**red, "id": 2, "head_sha": green_sha, "created_at": "2026-12-01T11:00:00Z"})
        return history.classify([{**red, "jobs": {"unit": [self.TEST]}}], runs,
                                lambda run: {job} if run == 2 else set(),
                                lambda _before, _after: paths)[self.TEST]

    def test_fix_is_attributed_from_what_changed(self) -> None:
        self.assertEqual(self._classify("ok", ["app/quest.py"])["code"], 1)
        self.assertEqual(self._classify("ok", ["tests/test_quest.py"])["test"], 1)
        self.assertEqual(self._classify("ok", ["tests/test_quest.py", "app/quest.py"])["mixed"], 1)

    def test_same_commit_red_then_green_is_flaky(self) -> None:
        self.assertEqual(self._classify("red", ["app/quest.py"])["flaky"], 1)

    def test_a_run_whose_sha_is_not_the_tested_commit_is_never_flaky(self) -> None:
        red = {"id": 1, "path": "w.yml", "head_branch": "main", "created_at": "1", "head_sha": "main",
               "event": "issue_comment"}
        found = history.classify([{**red, "jobs": {"unit": [self.TEST]}}], [red, {**red, "id": 2, "created_at": "2"}],
                                 lambda run: {"unit"} if run == 2 else set(), lambda _before, _after: ["app/a.py"])
        self.assertEqual((found[self.TEST]["flaky"], found[self.TEST]["code"], found[self.TEST]["open"]), (0, 0, 1))

    def test_a_job_rerun_to_green_in_the_same_run_is_flaky(self) -> None:
        run = {"id": 1, "path": "w.yml", "head_branch": "b", "created_at": "1", "head_sha": "red",
               "event": "pull_request", "run_attempt": 2}
        for passed, flaky in (({"unit"}, 1), (set(), 0)):
            found = history.classify([{**run, "jobs": {"unit": [self.TEST]}}], [run],
                                     lambda _run, jobs=passed: jobs, lambda _before, _after: [])
            self.assertEqual(found[self.TEST]["flaky"], flaky)

    def test_whole_group_red_then_green_is_an_incident(self) -> None:
        red = {"id": 1, "path": "w.yml", "head_branch": "b", "created_at": "1", "head_sha": "red"}
        tests = [self.TEST, *(f"tests.test_quest.QuestTests.test_{index}" for index in range(history.GROUP))]
        found = history.classify([{**red, "jobs": {"unit": tests}}], [red, {**red, "id": 2, "created_at": "2"}],
                                 lambda run: {"unit"} if run == 2 else set(), lambda _before, _after: [])
        self.assertEqual((found[self.TEST]["incident"], found[self.TEST]["flaky"]), (1, 0))

    def test_green_workflow_with_the_job_skipped_proves_nothing(self) -> None:
        self.assertEqual(self._classify("red", ["app/quest.py"], job="other")["flaky"], 0)
        self.assertEqual(self._classify("ok", ["app/quest.py"], job="other")["open"], 1)

    def test_missing_evidence_stays_open(self) -> None:
        self.assertEqual(self._classify(None, [])["open"], 1)
        self.assertEqual(self._classify("ok", ["docs/a.md"])["open"], 1)


class TrendTests(unittest.TestCase):
    """A small CI served without network: every run has one Windows and one Linux job."""

    REFERENCE = {"thresholds": {"pr_median": {"percent": 25, "minutes": 3}, "pr_max": {"percent": 10, "minutes": 10},
                                "windows_per_pr": {"percent": 50, "minutes": 3},
                                "linux_per_pr": {"percent": 50, "minutes": 3},
                                "job": {"percent": 50, "minutes": 2}, "unstable": 1, "quarantined": 0},
                 "values": {"pr_median": 20.0, "pr_max": 20.0, "windows_per_pr": 10.0, "linux_per_pr": 1.0},
                 "jobs": {"Tests (windows)": 10.0, "Plan (linux)": 1.0}}

    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.path = self.folder / "ci-trend.json"
        self.path.write_text(json.dumps(self.REFERENCE), encoding="utf-8")
        self.calls: list[str] = []
        self.runs, self.minutes, self.windows = 25, 20, 10
        self.unstable: dict[str, dict] | None = {}
        self.refuse = ""

    def api(self, path: str) -> bytes:
        self.calls.append(path)
        if self.refuse and self.refuse in path:
            raise history.NotMeasured("quota GitHub atteint")
        if "/workflows/" in path:
            count = self.runs if "status=success" in path else 0
            return json.dumps({"workflow_runs": [
                {"id": number, "run_attempt": 1, "created_at": f"2026-12-{number % 28 + 1:02}T00:00:00Z",
                 "run_started_at": "2026-12-22T10:00:00Z", "updated_at": f"2026-12-22T10:{self.minutes:02}:00Z"}
                for number in range(1, count + 1)]}).encode()
        run = path.split("/runs/")[-1].split("/")[0]
        if "/jobs" in path:
            def job(name: str, label: str, minutes: int, conclusion: str = "success") -> dict:
                return {"name": name, "labels": [label], "conclusion": conclusion,
                        "started_at": "2026-12-22T10:00:00Z", "completed_at": f"2026-12-22T10:{minutes:02}:00Z"}
            jobs = [job("Tests", "windows-latest", self.windows), job("Plan", "ubuntu-latest", 1),
                    job("EXE", "windows-latest", 50, "skipped")]
            return json.dumps({"total_count": 3, "jobs": jobs}).encode()
        if path.endswith("/zip"):
            packed = io.BytesIO()
            with zipfile.ZipFile(packed, "w") as archive:
                archive.writestr("artifacts/phase_certification/" + history.EVIDENCE,
                                 json.dumps({} if self.unstable is None else {"unstable_tests": self.unstable}))
            return packed.getvalue()
        return json.dumps({"artifacts": [{"id": 7, "name": f"phase-certification-{run}-1", "expired": False}]}).encode()

    def trend(self, quarantine: dict[str, int] | None = None, *, lock: bool = False) -> tuple[int, str]:
        shown = io.StringIO()
        with (patch.object(history, "quarantined", return_value=quarantine or {}),
              patch.dict("os.environ", {"GITHUB_STEP_SUMMARY": ""}), contextlib.redirect_stdout(shown)):
            code = history.trend("owner/repo", self.folder / "cache", lock=lock, api=self.api, path=self.path)
        return code, shown.getvalue()

    def test_unchanged_ci_passes_and_separates_windows_from_linux(self) -> None:
        code, shown = self.trend()
        self.assertEqual(code, 0, shown)
        self.assertIn("| Durée médiane d'une PR | 20 | 20 |", shown)
        self.assertIn("| Tests (windows) | 25 | 10 | 10 | 250 |", shown)
        self.assertIn("| Plan (linux) | 25 | 1 | 1 | 25 |", shown)
        self.assertNotIn("EXE", shown)

    def test_longer_pr_or_job_is_an_alert(self) -> None:
        self.minutes, self.windows = 40, 16
        code, shown = self.trend()
        self.assertEqual(code, 1)
        for name in ("Durée médiane d'une PR : 40.0", "Durée maximale d'une PR : 40.0",
                     "Minutes Windows par PR : 16.0", "Tests (windows) : 16.0"):
            self.assertIn("::error title=La CI regrossit::" + name, shown)

    def test_growth_within_either_margin_is_not_an_alert(self) -> None:
        self.minutes, self.windows = 23, 12
        self.assertEqual(self.trend()[0], 0)

    def test_unstable_tests_and_quarantine_have_their_own_limit(self) -> None:
        self.unstable = {"tests.test_a.A.test_1": {"verdict": "UNSTABLE_KNOWN"},
                         "tests.test_a.A.test_2": {"verdict": "DEFECT"}}
        code, shown = self.trend()
        self.assertEqual(code, 0)
        self.assertIn("Tests relancés : 2, dont instables : 1.", shown)
        self.unstable["tests.test_a.A.test_3"] = {"verdict": "UNSTABLE_NEW"}
        (self.folder / "cache").rename(self.folder / "old")
        self.assertIn("Tests instables vus : 2, 1 au plus", self.trend()[1])
        code, shown = self.trend({"tests.test_a.A.test_1": 5})
        self.assertEqual(code, 1)
        self.assertIn("Tests en quarantaine : 1, 0 au plus", shown)

    def test_missing_evidence_is_never_good_news(self) -> None:
        self.unstable = None
        code, shown = self.trend()
        self.assertEqual(code, 2)
        self.assertIn("dont instables : non mesuré", shown)

    def test_evidence_stopped_halfway_is_not_measured_but_growth_still_alerts(self) -> None:
        self.refuse = "/runs/9/artifacts"
        code, shown = self.trend()
        self.assertEqual(code, 2)
        self.assertIn("Preuves de tests lues : 0, quota GitHub atteint", shown)
        self.minutes = 40
        self.assertEqual(self.trend()[0], 1)

    def test_too_few_runs_or_stopped_jobs_are_not_measured_and_never_locked(self) -> None:
        before = self.path.read_text(encoding="utf-8")
        self.runs = history.MIN_RUNS - 1
        self.assertEqual(self.trend(lock=True)[0], 2)
        self.runs, self.refuse = 25, "/runs/25/jobs"
        code, shown = self.trend(lock=True)
        self.assertEqual(code, 2)
        self.assertIn("NON MESURÉ", shown)
        self.assertEqual(self.path.read_text(encoding="utf-8"), before)

    def test_lock_writes_the_new_reference_and_keeps_the_thresholds(self) -> None:
        self.minutes, self.windows = 40, 16
        self.assertEqual(self.trend(lock=True)[0], 0)
        written = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertEqual(written["thresholds"], self.REFERENCE["thresholds"])
        self.assertEqual((written["values"]["pr_median"], written["jobs"]["Tests (windows)"]), (40, 16))

    def test_a_run_already_read_is_not_asked_again(self) -> None:
        self.trend()
        self.calls.clear()
        self.trend()
        self.assertEqual(len(self.calls), 2)

    def test_calls_are_spaced_capped_and_end_at_the_first_refusal(self) -> None:
        done = subprocess.CompletedProcess([], 0, b"{}", b"")
        with patch.object(history.subprocess, "run", return_value=done) as run, \
                patch.object(history.time, "sleep") as sleep:
            api = history._Spaced(limit=2)
            api("a"), api("b")
            with self.assertRaisesRegex(history.NotMeasured, "plafond"):
                api("c")
            self.assertEqual((run.call_count, sleep.call_args_list), (2, [((history.SPACING,),)] * 2))
            run.return_value = subprocess.CompletedProcess([], 1, b'{"message": "API rate limit exceeded"}', b"")
            api = history._Spaced()
            for _ in range(2):
                with self.assertRaisesRegex(history.NotMeasured, "quota"):
                    api("d")
            self.assertEqual(run.call_count, 3)

    def test_committed_reference_covers_every_measure(self) -> None:
        reference = json.loads(history.TREND.read_text(encoding="utf-8"))
        self.assertEqual(set(reference["thresholds"]), {*history.LABELS, "job"})
        self.assertEqual(set(reference["values"]), set(history.LABELS) - {"unstable", "quarantined"})
        self.assertGreaterEqual(reference["runs"], history.MIN_RUNS)


class MeasureTests(unittest.TestCase):
    def test_never_entered_functions_ignore_definition_lines(self) -> None:
        source = "def used():\n    return 1\n\ndef dead():\n    '''doc'''\n    return 2\n"
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "m.py").write_text(source, encoding="utf-8")
            names = [row["name"] for row in measure.functions(source) if not row["body"] & {1, 2, 4}]
        self.assertEqual(names, ["dead"])

    def test_signature_depends_on_exact_lines(self) -> None:
        self.assertEqual(measure.signature({}), "")
        self.assertEqual(measure.signature({"a": {1, 2}}), measure.signature({"a": {2, 1}}))
        self.assertNotEqual(measure.signature({"a": {1}}), measure.signature({"a": {1, 2}}))

    def test_text_test_reads_sources_without_running_the_product(self) -> None:
        self.assertTrue(measure.is_text_test(["app/pages/quests_page.py"], {}))
        self.assertFalse(measure.is_text_test(["app/pages/quests_page.py"], {"app/storage.py": {3}}))
        self.assertFalse(measure.is_text_test(["data/x.json"], {}))


if __name__ == "__main__":
    unittest.main()

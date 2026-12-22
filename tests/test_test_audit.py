from __future__ import annotations

import json
import tempfile
import textwrap
import unittest
from pathlib import Path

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

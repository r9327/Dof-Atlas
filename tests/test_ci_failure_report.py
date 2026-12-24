"""The red PR comment: real cause first, nothing hidden, nothing trusted (#628)."""
from __future__ import annotations

import json
import re
import unittest
from pathlib import Path

from tools import ci_failure_report as report

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / ".github/workflows"
SHA, OLD = "a" * 40, "b" * 40
CERTIFY = "Phase Certification / Domain or Release Validation"
PHASE = ".github/workflows/phase-certification.yml"
GUARD = ".github/workflows/delivery-guard.yml"

# Real extract of run 50940009603, with the fake failure one CI test prints on purpose.
TEST_LOG = """\ufeff2026-12-20T10:00:00.0000000Z Current runner version: '2.338.2'
2026-12-20T10:00:01.0000000Z \x1b[36;1mthrow "FAIL: test_echo (tests.test_pyside_shell.Echo.test_echo)"\x1b[0m
2026-12-20T10:00:02.0000000Z FAIL: test_domain (tests.test_domain_mock_case.Fixture.test_domain)
2026-12-20T10:00:02.0000000Z Traceback (most recent call last):
2026-12-20T10:00:02.0000000Z   File "D:\\a\\Dof-Atlas\\Dof-Atlas\\tests\\test_ci_domain_certification.py", line 9, in test_domain
2026-12-20T10:00:02.0000000Z AssertionError: Intentional mandatory test failure
2026-12-20T10:00:03.0000000Z ======================================================================
2026-12-20T10:00:03.0000000Z FAIL: test_general_timings (tests.test_pyside_shell.PySideShellTests.test_general_timings) (kind='slow')
2026-12-20T10:00:03.0000000Z Its docstring
2026-12-20T10:00:03.0000000Z ----------------------------------------------------------------------
2026-12-20T10:00:03.0000000Z Traceback (most recent call last):
2026-12-20T10:00:03.0000000Z   File "D:\\a\\Dof-Atlas\\Dof-Atlas\\tests\\test_pyside_shell.py", line 43, in test_general_timings
2026-12-20T10:00:03.0000000Z     self.assertGreaterEqual(value, 8)
2026-12-20T10:00:03.0000000Z     ~~~~~~~~~~~~~~~~~~~~~~~^^^^^^^^^^
2026-12-20T10:00:03.0000000Z   File "C:\\hostedtoolcache\\Python\\Lib\\unittest\\case.py", line 1200, in assertGreaterEqual
2026-12-20T10:00:03.0000000Z AssertionError: 0 not greater than or equal to 8
2026-12-20T10:00:03.0000000Z ----------------------------------------------------------------------
2026-12-20T10:00:04.0000000Z Ran 2 tests in 1.0s
2026-12-20T10:00:05.0000000Z Modular tests BLOCKED; see artifacts\\phase_certification\\domain_test_evidence.json
2026-12-20T10:00:05.0000000Z ##[error]Process completed with exit code 1.
"""
EXIT = "2026-12-20T10:00:05.0Z {}\n2026-12-20T10:00:05.0Z ##[error]Process completed with exit code 1.\n"


def job(number, name, conclusion="failure", step="Run it"):
    return {"id": number, "name": name, "conclusion": conclusion,
            "html_url": f"https://github.com/r9327/Dof-Atlas/actions/runs/1/job/{number}",
            "steps": [{"name": "Set up job", "conclusion": "success"}, {"name": step, "conclusion": conclusion}]}


def run(number, path, conclusion="failure", status="completed", name="Phase Certification"):
    return {"id": number, "path": path, "conclusion": conclusion, "status": status, "name": name,
            "html_url": f"https://github.com/r9327/Dof-Atlas/actions/runs/{number}"}


class LogTests(unittest.TestCase):
    def test_a_failed_test_gives_its_file_line_and_message_but_not_a_fake_one(self):
        found = report.failed_tests(TEST_LOG, lambda path: path == "tests/test_pyside_shell.py")
        self.assertEqual(found, [{
            "test": "tests.test_pyside_shell.PySideShellTests.test_general_timings",
            "file": "tests/test_pyside_shell.py", "line": 43,
            "message": "AssertionError: 0 not greater than or equal to 8"}])

    def test_an_unimportable_module_is_a_failed_test(self):
        log = "ERROR: test_gone (unittest.loader._FailedTest.test_gone)\nImportError: Failed to import test module\n"
        self.assertEqual([row["test"] for row in report.failed_tests(log, lambda _path: True)], ["tests.test_gone"])

    def test_the_first_error_is_kept_not_its_consequences(self):
        log = EXIT.format("AI context index: STALE/MISSING") + "2026-12-20T10:00:09.0Z ##[error]No files were found\n"
        self.assertEqual(report.last_error(log), "AI context index: STALE/MISSING")
        self.assertEqual(report.last_error("##[error]No space left\n" + log), "No space left")
        powershell = "Exception: D:\\a\\x.ps1:5\nLine |\n   5 |  throw $x\n     |  ~~~~\n     | Lock mismatch\n"
        self.assertEqual(report.last_error(powershell + EXIT.format("")), "Lock mismatch")
        self.assertEqual(report.last_error("all fine\n"), "")


class CascadeTests(unittest.TestCase):
    NEEDS = report.workflow_jobs((WORKFLOWS / "phase-certification.yml").read_text(encoding="utf-8"))

    def split(self, *jobs, tests=()):
        out = report.sort_failures(list(jobs), self.NEEDS, lambda row: row["id"] in tests)
        return {key: [row["id"] for row in rows] for key, rows in out.items() if rows}

    def test_the_verdicts_repeat_the_failure_of_the_certificate(self):
        verdicts = [job(2, "Public PR / Safe Validation"), job(3, "Certification Policy / Merge Gate"),
                    job(4, "Doctor / CI Verdict")]
        self.assertEqual(self.split(job(1, CERTIFY), *verdicts), {"causes": [1], "cascade": [2, 3, 4]})
        self.assertEqual(self.split(job(1, "doctor_ui / Doctor UI / Selected real Qt scenarios"), verdicts[0]),
                         {"causes": [1], "cascade": [2]})

    def test_any_doubt_is_shown_as_a_cause(self):
        self.assertEqual(self.split(job(1, CERTIFY), job(2, "A job nobody knows")), {"causes": [1, 2]})
        self.assertEqual(self.split(job(4, "Doctor / CI Verdict")), {"causes": [4]})
        # Red after a red dependency, but with a failed test of its own.
        self.assertEqual(self.split(job(1, "Doctor / CI Plan"), job(2, "Doctor / PR FAST"), tests=(2,)),
                         {"causes": [1, 2]})

    def test_a_cancelled_dependency_is_not_a_cause(self):
        self.assertEqual(self.split(job(1, CERTIFY, "cancelled"), job(2, "Public PR / Safe Validation")),
                         {"interrupted": [2]})

    def test_every_form_of_needs_is_read(self):
        jobs = report.workflow_jobs("on:\n  push:\njobs:\n  a:\n    runs-on: x\n  b:\n    name: \"B ${{ matrix.x }} end\"\n"
                                    "    needs: a\n  c:\n    needs:\n      - a\n      - b\n    if: always()\n")
        self.assertEqual({key: row["needs"] for key, row in jobs.items()}, {"a": [], "b": ["a"], "c": ["a", "b"]})
        self.assertEqual(report.upstream("c", jobs), {"a", "b"})
        self.assertEqual(report._job_id("B 3 end", jobs), "b")
        self.assertEqual(report._job_id("Public PR / Safe Validation", self.NEEDS), "safe-validation")


class UntrustedTextTests(unittest.TestCase):
    def test_text_of_the_pr_can_neither_mention_link_format_nor_grow(self):
        hostile = "@r9327 `<!-- x -->` [a](https://evil.test) \u202e\u200b\x1b[31m<img src=x>\n# title\n" + "z" * 900
        text = report.clean(hostile)
        self.assertEqual((text[0], text[-1], text.count("`")), ("`", "`", 2))
        self.assertNotIn("@", text)
        self.assertFalse(re.search(r"[\n\u202e\u200b\x1b]", text))
        self.assertLessEqual(len(text), report.MAX_TEXT + 2)

    def test_every_untrusted_field_is_escaped_in_the_comment(self):
        bad = "@all `](https://evil.test)<b>\n**x**"
        cause = {"job": bad, "url": "https://evil.test/x", "step": bad, "message": bad, "log": True,
                 "tests": [{"test": bad, "file": bad, "line": 3, "message": bad}] * 9}
        body = report.render(SHA, [{"causes": [cause] * 12, "cascade": [bad], "interrupted": [bad],
                                    "cancelled": [bad]}], [PHASE], [bad])
        self.assertNotIn("@", body)
        self.assertNotIn("](https://evil", re.sub(r"`[^`\n]*`", "", body))
        self.assertNotIn("<b>", re.sub(r"`[^`\n]*`", "", body))
        self.assertLessEqual(len(body), report.MAX_BODY)
        self.assertIn("Autres causes</summary>".replace("</summary>", " (4)</summary>"), body)
        self.assertIn("et 4 autres tests", body)

    def test_a_workflow_file_name_cannot_leave_the_hidden_state(self):
        bad = ".github/workflows/x--> @all <b>.yml"
        body = report.render(SHA, [], [bad], [])
        self.assertEqual(body.splitlines()[0].count("-->"), 1)
        self.assertTrue(body.splitlines()[0].endswith(" -->"))
        self.assertNotIn("@", body)
        self.assertNotIn("<b>", body)
        comment = {"user": {"login": report.AUTHOR}, "body": body}
        self.assertEqual(report._previous([comment]), (comment, [bad]))


class PlanTests(unittest.TestCase):
    """The whole decision, on a fake GitHub."""

    def decide(self, *runs, comments=(), jobs=None, logs=None, head=SHA, draft=False):
        answers = {f"commits/{SHA}/pulls": [{"state": "open", "number": 7, "draft": draft, "head": {"sha": head}}]}
        jobs = jobs or [job(1, CERTIFY), job(2, "Public PR / Safe Validation"), job(3, "Doctor / PR FAST", "success")]

        def fetch(path):
            if path.startswith("issues/7/comments"):
                return list(comments)
            if path.startswith("actions/runs?"):
                self.assertIn(f"head_sha={SHA}&event=pull_request", path)
                return {"workflow_runs": list(runs)}
            if found := re.match(r"actions/runs/(\d+)/jobs", path):
                return {"jobs": jobs if int(found[1]) < 50 else [job(9, "Atlas Delivery Guard / Delivery Contract")]}
            return answers[path]

        def text(path, sha):
            self.assertEqual(sha, SHA)
            file = ROOT / path
            return file.read_text(encoding="utf-8") if file.is_file() else None

        return report.plan(SHA, fetch=fetch, text=text, log=lambda number: (logs or {1: TEST_LOG}).get(number, ""))

    def comment(self, *red, author=report.AUTHOR, sha=OLD):
        return {"id": 5, "user": {"login": author},
                "body": report.MARK + json.dumps({"sha": sha, "red": list(red)}) + " -->\nold"}

    def test_a_green_pr_that_was_never_red_gets_nothing(self):
        self.assertEqual(self.decide(run(1, PHASE, "success"))["action"], "none")

    def test_the_first_line_is_the_cause_and_no_red_job_is_missing(self):
        plan = self.decide(run(1, PHASE), run(60, GUARD, name="Atlas Delivery Guard"))
        self.assertEqual((plan["action"], plan["pr"], plan["comment_id"]), ("create", 7, None))
        first = plan["body"].splitlines()[1]
        for expected in ("**Cause :**", CERTIFY, "test_general_timings", "tests/test_pyside_shell.py:43"):
            self.assertIn(expected, first)
        for name in (CERTIFY, "Public PR / Safe Validation", "Atlas Delivery Guard / Delivery Contract"):
            self.assertIn(name, plan["body"])
        self.assertIn("Rouges en cascade (1)", plan["body"])
        self.assertIn("Autre cause, non certaine", plan["body"])
        self.assertIn("Journal indisponible", plan["body"])

    def test_an_unexplained_cause_is_announced_as_uncertain(self):
        blocked = EXIT.format("Modular tests BLOCKED; see artifacts\\phase_certification\\x.json")
        self.assertIn("**Cause non certaine :**", self.decide(run(1, PHASE), logs={1: blocked})["body"])

    def test_the_same_comment_is_updated_and_a_forged_one_ignored(self):
        plan = self.decide(run(1, PHASE), comments=[self.comment(PHASE, author="someone"), self.comment(PHASE)])
        self.assertEqual((plan["action"], plan["comment_id"]), ("update", 5))
        self.assertEqual(self.decide(run(1, PHASE), comments=[self.comment(PHASE, author="x")])["action"], "create")
        same = {**self.comment(), "body": plan["body"]}
        self.assertEqual(self.decide(run(1, PHASE), comments=[same])["action"], "none")

    def test_resolved_only_when_every_red_workflow_succeeded_on_the_last_commit(self):
        before = [self.comment(PHASE, GUARD)]
        green = run(1, PHASE, "success")
        for guard, draft in ((None, True), (run(2, GUARD, "skipped"), True), (run(2, GUARD, "cancelled"), False),
                             (run(2, GUARD, None, "in_progress"), False)):
            with self.subTest(guard=guard and (guard["status"], guard["conclusion"])):
                body = self.decide(*filter(None, (green, guard)), comments=before, draft=draft)["body"]
                self.assertIn("**En attente :**", body)
                self.assertNotIn("Résolu", body)
                self.assertIn(json.dumps({"sha": SHA, "red": [GUARD]}), body)
        self.assertIn("**Résolu :**", self.decide(green, run(2, GUARD, "success"), comments=before)["body"])

    def test_a_check_made_for_drafts_is_answered_by_the_certification_alone(self):
        before = [self.comment(GUARD)]
        for rows in ((run(1, PHASE, "success"),), (run(1, PHASE, "success"), run(2, GUARD, "skipped"))):
            self.assertIn("**Résolu :**", self.decide(*rows, comments=before)["body"])
        for phase in (run(1, PHASE, None, "in_progress"), run(1, PHASE, "skipped"), run(1, PHASE, "cancelled")):
            self.assertIn("**En attente :**", self.decide(phase, run(2, GUARD, "skipped"), comments=before)["body"])

    def test_a_workflow_still_unproven_stays_remembered_under_a_new_failure(self):
        body = self.decide(run(1, PHASE), comments=[self.comment(GUARD)])["body"]
        self.assertIn(json.dumps({"sha": SHA, "red": sorted([PHASE, GUARD])}), body)

    def test_only_the_latest_run_of_a_workflow_counts(self):
        self.assertEqual(self.decide(run(1, PHASE), run(2, PHASE, "success"))["action"], "none")

    def test_nothing_is_written_for_an_old_commit(self):
        self.assertEqual(self.decide(run(1, PHASE), head=OLD)["action"], "none")

    def test_a_tool_failure_writes_no_report(self):
        def broken(_path):
            raise OSError("GitHub down")

        with self.assertRaises(OSError):
            report.plan(SHA, fetch=broken, log=lambda _job: "", text=lambda _path, _sha: None)


class WiringTests(unittest.TestCase):
    SOURCE = (WORKFLOWS / "pr-failure-report.yml").read_text(encoding="utf-8")

    def test_every_workflow_started_by_a_pr_is_watched(self):
        watched = re.findall(r"(?m)^      - (.+)$", self.SOURCE.partition("types: [completed]")[0])
        expected = set()
        for path in WORKFLOWS.glob("*.yml"):
            source = path.read_text(encoding="utf-8")
            if re.search(r"(?m)^  pull_request:", source.partition("\non:")[2].partition("\njobs:")[0]):
                expected.add(re.search(r"(?m)^name: (.+)$", source)[1].strip("\"'"))
        self.assertEqual(sorted(watched), sorted(expected))

    def test_publishing_rechecks_the_last_commit_before_writing(self):
        script = self.SOURCE.partition("\n  publish:")[2]
        self.assertLess(script.index("--jq .head.sha"), script.index("-X PATCH"))
        self.assertLess(script.index("exit 0"), script.index("-X PATCH"))
        self.assertIn("--input body.json", script)


if __name__ == "__main__":
    unittest.main()

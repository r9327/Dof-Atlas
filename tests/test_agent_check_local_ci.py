from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

from tools import ci_domain_certification as ci
from tools.atlas_doctor_lib import local_ci
from tools.atlas_doctor_lib.impact_tests import _Doubt, _diff

ROOT = Path(__file__).resolve().parents[1]
FIRST = {"changed": [], "failed_before": [], "seconds": 0.0, "history": "READ", "reason": ""}


def git(root: Path, *args: str) -> str:
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@invalid", *args], cwd=root,
                          capture_output=True, text=True, check=True).stdout.strip()


class Repository(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        git(self.root, "init", "-q")
        self.write("app/a.py", "A = 1\n")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "base")

    def write(self, name: str, text: str) -> None:
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")


class SnapshotTests(Repository):
    def test_a_clean_tree_is_its_own_commit(self):
        self.assertEqual(local_ci.snapshot(self.root), git(self.root, "rev-parse", "HEAD"))

    def test_snapshot_holds_edits_and_new_files_and_changes_nothing(self):
        self.write("app/a.py", "A = 2\n")
        self.write("app/new.py", "B = 1\n")
        before = git(self.root, "status", "--porcelain"), git(self.root, "rev-parse", "HEAD")
        commit = local_ci.snapshot(self.root)
        self.assertEqual((git(self.root, "status", "--porcelain"), git(self.root, "rev-parse", "HEAD")), before)
        self.assertEqual(git(self.root, "show", commit + ":app/a.py"), "A = 2")
        self.assertEqual(git(self.root, "show", commit + ":app/new.py"), "B = 1")
        self.assertNotIn(commit, git(self.root, "for-each-ref"))

    def test_the_impact_engine_accepts_the_snapshot_then_refuses_a_later_edit(self):
        base = git(self.root, "rev-parse", "HEAD")
        self.write("app/new.py", "B = 1\n")
        commit = local_ci.snapshot(self.root)
        self.assertEqual(_diff(self.root, base, commit)[2], [("A", "app/new.py")])
        self.write("app/new.py", "B = 2\n")
        with self.assertRaisesRegex(_Doubt, "UNCOMMITTED_TRACKED_CHANGES"):
            _diff(self.root, base, commit)
        with self.assertRaisesRegex(_Doubt, "EMPTY_DIFF"):
            _diff(self.root, base, "HEAD")


class SelectionTests(unittest.TestCase):
    PLAN = {"status": "READY_TO_EXECUTE", "domains": ["ci"], "unknown_paths": [], "deleted_paths": [], "reasons": []}

    def select(self, plan: dict, chosen: mock.Mock) -> dict:
        with mock.patch.object(local_ci, "snapshot", return_value="b" * 40), \
                mock.patch.object(local_ci, "_git", return_value="a" * 40), \
                mock.patch.object(ci, "exact_git_diff", return_value=(["tools/x.py"], [])), \
                mock.patch.object(ci, "scope_owners_at", return_value={}), \
                mock.patch.object(ci, "plan_domains", return_value=plan), \
                mock.patch.object(ci, "select_domain_tests", chosen):
            return local_ci.select(ROOT, "main")

    def test_modules_are_those_of_the_certificate(self):
        chosen = mock.Mock(return_value={"mandatory": ["tests.test_x", "tests.test_y"],
                                         "selection": {"mode": "IMPACT", "reasons": []}})
        result = self.select(self.PLAN, chosen)
        self.assertEqual(result["modules"], ["tests.test_x", "tests.test_y"])
        chosen.assert_called_once_with(self.PLAN, root=ROOT, base_sha="a" * 40, head="b" * 40)

    def test_the_certificate_runs_the_selection_that_the_check_calls(self):
        source = (ROOT / "tools/ci_domain_certification.py").read_text(encoding="utf-8")
        execution = source[source.index("def execute_domain_tests("):]
        self.assertIn("select_domain_tests(plan, root=root, base_sha=base_sha, head=head, proof=proof)", execution)

    def test_an_unowned_file_blocks_the_selection_as_in_ci(self):
        chosen = mock.Mock()
        result = self.select({**self.PLAN, "status": "BLOCKED", "reasons": ["UNKNOWN_OWNER"],
                              "unknown_paths": ["odd.bin"]}, chosen)
        self.assertEqual((result["status"], result["modules"]), ("BLOCKED", []))
        chosen.assert_not_called()


class ExecutionTests(Repository):
    """Real child processes, on small modules."""

    def run_modules(self, limit: int = 60, **sources: str) -> dict:
        folder = Path(self.enterContext(tempfile.TemporaryDirectory(ignore_cleanup_errors=True)))
        (folder / "tests").mkdir()
        (folder / "tests/__init__.py").touch()
        for name, body in sources.items():
            (folder / "tests" / f"{name}.py").write_text(
                "import unittest, os, subprocess, sys, time\nclass Case(unittest.TestCase):\n" + body, encoding="utf-8")
        with mock.patch.dict("os.environ", {"PYTHONPATH": str(ROOT)}):
            return local_ci.run(folder, {"modules": ["tests." + name for name in sources], "first": FIRST}, limit)

    def test_success(self):
        result = self.run_modules(test_a="    def test_ok(self): pass\n", test_b="    def test_ok(self): pass\n")
        self.assertEqual((result["status"], result["tests_run"], result["not_run_modules"]), ("PASS", 2, []))

    def test_failure_names_the_test(self):
        result = self.run_modules(test_a="    def test_ko(self): self.fail('expected')\n")
        self.assertEqual((result["status"], result["failed_tests"]), ("FAIL", ["tests.test_a.Case.test_ko"]))

    def test_the_limit_stops_the_whole_tree_and_lists_what_did_not_run(self):
        # The grandchild keeps the output open: waiting for it would ignore the limit.
        started = time.monotonic()
        result = self.run_modules(
            limit=6, test_a="    def test_ok(self): pass\n",
            test_b="    def test_slow(self): subprocess.run([sys.executable, '-c', 'import time; time.sleep(90)'])\n",
            test_c="    def test_ok(self): pass\n")
        self.assertLess(time.monotonic() - started, 40)
        self.assertEqual(result["status"], "TIMEOUT")
        self.assertLessEqual({"tests.test_b", "tests.test_c"}, set(result["not_run_modules"]))

    def test_a_dead_process_is_a_failure(self):
        result = self.run_modules(test_a="    def test_dies(self): os._exit(0)\n")
        self.assertEqual((result["status"], result["not_run_modules"]), ("FAIL", ["tests.test_a"]))


class ReportTests(unittest.TestCase):
    def test_a_missing_analyser_is_not_run_and_a_verdict_is_a_failure(self):
        def answer(command, **_kwargs):
            tool = command[command.index("--tools") + 1] if "--tools" in command else ""
            code, out = {"pyright": (1, ""), "ruff": (1, "Static debt: FAIL\n"), "vulture": (2, "Static debt: ERROR")
                         }.get(tool, (0, "ok"))
            return subprocess.CompletedProcess(command, code, out, "")
        with mock.patch.object(local_ci.subprocess, "run", side_effect=answer):
            rows = {row["check"]: row["status"] for row in local_ci.quick_checks(ROOT, "main")}
        self.assertEqual([rows[local_ci.DEBT_LABEL + tool] for tool in ("atlas", "ruff", "vulture", "pyright")],
                         ["PASS", "FAIL", "NOT_RUN", "NOT_RUN"])

    def test_everything_that_did_not_run_is_said(self):
        text = "\n".join(local_ci.not_covered({
            "selection": {"status": "READY", "reasons": []},
            "execution": {"status": "TIMEOUT", "not_run_modules": ["tests.test_z"], "limit_seconds": 90,
                          "skipped_tests": 2},
            "missing_fixtures": {"images LFS": "git lfs pull"},
            "quick_checks": [{"check": "dette statique : pyright", "status": "NOT_RUN"}]}))
        for expected in ("1 modules non lancés", "tests.test_z", "2 tests sautés", "git lfs pull", "pyright", "Windows"):
            self.assertIn(expected, text)

    def test_an_lfs_pointer_counts_as_missing(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / local_ci.FIXTURES["images LFS"][0]
            path.parent.mkdir(parents=True)
            path.write_bytes(local_ci.LFS_POINTER + b"\noid sha256:0\n")
            self.assertIn("images LFS", local_ci.missing_fixtures(Path(folder)))
            path.write_bytes(b"\x89PNG")
            self.assertNotIn("images LFS", local_ci.missing_fixtures(Path(folder)))


class AgentCheckTests(unittest.TestCase):
    """`agent check --run-tests` as a whole, without a local Graphify graph."""

    def check(self, status: str, **options) -> dict:
        from tools.atlas_doctor_lib import agent_protocol

        execution = {"status": status, "modules": ["tests.test_x"], "exit_code": 0 if status == "PASS" else None,
                     "tests_executed": True, "limit_seconds": 90, "skipped_tests": 0,
                     "not_run_modules": [] if status == "PASS" else ["tests.test_x"], "duration_seconds": 1.0}
        report = {"selection": {"status": "READY", "reasons": [], "modules": ["tests.test_x"]},
                  "execution": execution, "quick_checks": [], "missing_fixtures": {}}
        plan = {"status": "READY", "automation_safe": True, "paths": ["tools/ci_scope_gate.py"], "level": "HARD",
                "minimum_integrity_mode": "FAST", "execution_tests": [], "rules": ["AGENTS.md"],
                "risk": {"risk": "LOW"}, "architecture_preflight": {"required": True, "status": "MISSING"}}
        with mock.patch.object(local_ci, "check", return_value=report) as called, \
                mock.patch("tools.agent.plan_payload", return_value=plan), \
                mock.patch("tools.atlas_integrity.changed_files", return_value=["tools/ci_scope_gate.py"]), \
                mock.patch("tools.atlas_doctor_lib.development_preflight._run_focused_tests",
                           return_value={"status": "PASS", "exit_code": 0, "modules": ["tests.test_short"],
                                         "tests_executed": True}):
            result = agent_protocol.run_agent_action(
                ROOT, action="check", paths=["tools/ci_scope_gate.py"], run_tests=True, structural=True, **options)
        result["called"] = called.called
        return result

    def test_without_graph_the_tests_run_and_the_gap_is_said(self):
        result = self.check("PASS")
        self.assertTrue(result["called"])
        self.assertEqual(result["execution"]["tests_executed"], ["tests.test_x"])
        self.assertIn("Graphify", result["not_covered"][0])
        self.assertEqual(result["certification"]["status"], "NOT_RUN")

    def test_a_cut_run_is_never_a_success(self):
        result = self.check("TIMEOUT")
        self.assertNotEqual(result["status"], "PASS")
        self.assertEqual(result["execution"]["tests_executed"], [])

    def test_max_tests_keeps_the_short_list(self):
        result = self.check("PASS", max_tests=4)
        self.assertFalse(result["called"])
        self.assertNotIn("ci_selection", result)

    def test_the_json_report_stays_alone_on_stdout(self):
        code = ("import json, pathlib\nfrom unittest import mock\nfrom tools.atlas_doctor_lib import local_ci\n"
                "def noisy(*_a):\n    print('noise')\n    return {'status': 'NO_CHANGES', 'modules': [], 'reasons': []}\n"
                "with mock.patch.object(local_ci, 'select', noisy), mock.patch.object(local_ci, 'quick_checks', lambda *_a: []):\n"
                "    print(json.dumps(local_ci.check(pathlib.Path('.'), 'HEAD')))\n")
        done = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(done.stdout)["selection"]["status"], "NO_CHANGES")


if __name__ == "__main__":
    unittest.main()

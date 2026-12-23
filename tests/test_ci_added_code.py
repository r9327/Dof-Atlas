from __future__ import annotations

import contextlib
import importlib.util
import io
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest import mock

from tools.atlas_doctor_lib import ci_added_code as added_code
from tools.test_audit import nightly

SOURCE = '''"""Doc."""
LIMIT = 3


def covered(value):
    """Doc."""
    if value > LIMIT:
        return "big"
    return "small"


class Box:
    kind = "box"

    def forgotten(self):
        total = 1
        return total
'''


class Repository(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.git("init", "-q")
        self.write("app/old.py", "def old():\n    return 1\n")
        self.base = self.commit()

    def git(self, *args: str) -> str:
        return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@invalid", *args], cwd=self.root,
                              capture_output=True, text=True, check=True).stdout

    def write(self, name: str, text: str) -> None:
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")

    def commit(self) -> str:
        self.git("add", "-A")
        self.git("commit", "-qm", "x")
        return self.git("rev-parse", "HEAD").strip()

    def measure(self, call, *, complete: bool = True, reused: int = 0) -> dict:
        added, probe = added_code.prepare(self.git, self.root, self.base, self.commit())
        spec = importlib.util.spec_from_file_location("atlas_probe_sample", self.root / "app/new.py")
        module = importlib.util.module_from_spec(spec)
        with probe:
            spec.loader.exec_module(module)
            call(module)
        return added_code.review(self.root, added, probe, complete=complete, reused=reused)


class AddedCodeTests(Repository):
    def test_a_function_that_no_test_runs_is_named_with_its_lines(self):
        self.write("app/new.py", SOURCE)
        report = self.measure(lambda module: module.covered(5))
        self.assertEqual((report["status"], report["added_lines"]), ("MEASURED", 5))
        self.assertEqual(report["functions"], [
            {"path": "app/new.py", "function": "Box.forgotten", "lines": [16, 17]},
            {"path": "app/new.py", "function": "covered", "lines": [9]}])

    def test_fully_executed_code_is_not_reported_even_from_a_thread(self):
        self.write("app/new.py", SOURCE)

        def use(module):
            thread = threading.Thread(target=module.Box().forgotten)
            thread.start()
            thread.join()
            module.covered(1)
            module.covered(5)
        report = self.measure(use)
        self.assertEqual((report["unexecuted_lines"], report["functions"]), (0, []))

    def test_only_added_lines_of_product_code_count(self):
        self.write("app/old.py", "def old():\n    return 1\n\n\ndef new():\n    return 2\n")
        self.write("tests/test_x.py", "def helper():\n    return 1\n")
        self.write("app/tricky.py", "def f():\n    return '''\n++ b/app/fake.py\n'''\n")
        self.assertEqual(added_code.added_lines(self.git, self.base, self.commit()),
                         {"app/old.py": {3, 4, 5, 6}, "app/tricky.py": {1, 2, 3, 4}})

    def test_a_red_or_unmeasured_run_never_claims_a_result(self):
        self.write("app/new.py", SOURCE)
        report = self.measure(lambda module: None, complete=False)
        self.assertEqual((report["status"], report["functions"]), ("NOT_MEASURED", []))

        def broken(*_args):
            raise subprocess.CalledProcessError(1, "git")
        added, probe = added_code.prepare(broken, self.root, "a", "b")
        with probe:
            pass
        self.assertEqual(added_code.review(self.root, added, probe, complete=True)["status"], "NOT_MEASURED")

    def test_an_unreadable_file_never_breaks_the_certificate(self):
        self.write("app/new.py", SOURCE)
        self.write("scripts/broken.py", "def broken(:\n")
        report = self.measure(lambda module: None)
        self.assertEqual((report["status"], report["reason"]), ("NOT_MEASURED", "SyntaxError"))

    def test_the_probe_gives_its_place_back(self):
        # The certificate may be measuring this very test: only the free places are taken.
        def taken() -> list[str | None]:
            return [sys.monitoring.get_tool(tool) for tool in added_code.TOOL_IDS]
        before = taken()
        with contextlib.ExitStack() as stack:
            for _place in range(before.count(None)):
                self.assertTrue(stack.enter_context(added_code.LineProbe(self.root, ["app/old.py"])).active)
            self.assertEqual(taken(), [added_code.TOOL_NAME] * len(before))
            self.assertFalse(stack.enter_context(added_code.LineProbe(self.root, ["app/old.py"])).active)
        self.assertEqual(taken(), before)

    def test_a_measured_certificate_can_test_the_probe_itself(self):
        # What the CI does: these tests run while the certificate measures them.
        script = ("import sys, unittest\nfrom pathlib import Path\nsys.path.insert(0, 'tests')\n"
                  "from tools.atlas_doctor_lib.ci_added_code import LineProbe\nimport test_ci_added_code as tests\n"
                  "name = 'test_a_function_that_no_test_runs_is_named_with_its_lines'\n"
                  "with LineProbe(Path.cwd(), ['tools/atlas_doctor_lib/ci_added_code.py']) as outer:\n"
                  "    result = unittest.TextTestRunner().run(tests.AddedCodeTests(name))\n"
                  "sys.exit(0 if result.wasSuccessful() and outer.active and all(outer.seen.values()) else 1)\n")
        done = subprocess.run([sys.executable, "-c", script], cwd=Path(__file__).resolve().parents[1],
                              capture_output=True, text=True, check=False)
        self.assertEqual(done.returncode, 0, done.stderr)


class AnnounceTests(unittest.TestCase):
    REPORT = {"status": "MEASURED", "added_lines": 3, "unexecuted_lines": 2, "functions": [
        {"path": "app/a,b\n::error::x.py", "function": "f|`@team`", "lines": [4, 5]}]}

    def announce(self, report: dict) -> tuple[str, str]:
        with tempfile.TemporaryDirectory() as folder:
            summary, output = Path(folder) / "summary.md", io.StringIO()
            with mock.patch.dict("os.environ", {"GITHUB_STEP_SUMMARY": str(summary)}), \
                    contextlib.redirect_stdout(output):
                added_code.announce(report)
            return output.getvalue(), summary.read_text(encoding="utf-8") if summary.exists() else ""

    def test_names_from_the_pr_cannot_start_a_command_or_break_the_table(self):
        output, summary = self.announce(self.REPORT)
        self.assertEqual([line for line in output.splitlines() if line.startswith("::")],
                         [line for line in output.splitlines() if line.startswith("::warning file=app/a%2Cb%0A")])
        self.assertIn("| `app/a,b?::error::x.py` | `f??@team?` | 4 (2) |", summary)

    def test_reused_modules_silence_the_annotations(self):
        output, summary = self.announce({**self.REPORT, "status": "PARTIAL"})
        self.assertNotIn("::warning", output)
        self.assertEqual(summary, "")


class NightlyTests(unittest.TestCase):
    def test_only_the_lines_changed_since_then_are_mutated(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "app").mkdir()
            (root / "app/x.py").write_text("def f(a):\n    if a > 1:\n        return a + 1\n    return a - 1\n",
                                           encoding="utf-8")
            row = {"tests.test_x.T.test_f": {"app/x.py": {2, 3, 4}}}
            modules = {"tests.test_x": {"tests": {"tests.test_x.T.test_f": {"outcome": "ok"}}, "coverage": row}}
            with mock.patch.object(nightly.mutation, "ROOT", root), \
                    mock.patch.object(nightly.mutation.measure, "load", return_value=modules):
                plan = nightly.mutation.build_plan(root, [root], per_function=6, minimum=0, only={"app/x.py": {3}})
        self.assertTrue(plan["mutants"])
        self.assertEqual({(row["line"], row["domain"]) for row in plan["mutants"]}, {(3, "autre")})

    def test_nothing_runs_without_an_application_change(self):
        with tempfile.TemporaryDirectory() as folder, \
                mock.patch.object(nightly, "changed_lines", return_value=("a" * 40, {})), \
                mock.patch.object(nightly.runner, "campaign") as campaign, contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(nightly.main(["--output", folder]), 0)
        campaign.assert_not_called()
        self.assertIn("NO_APPLICATION_CHANGE", out.getvalue())

    def test_the_rate_ignores_undecided_mutants(self):
        rows = {name: {"id": name, "file": "app/x.py", "line": 1, "function": "f", "operator": "o"} for name in "abc"}
        report = {"never_executed": 4, "mutants": {"a": {"status": "detected"}, "b": {"status": "survived"},
                                                   "c": {"status": "undecided"}}}
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "plan.json").write_text(nightly.json.dumps({"mutants": list(rows.values())}), encoding="utf-8")
            with mock.patch.object(nightly.mutation_report, "summarize", return_value=report):
                result = nightly.summarize(Path(folder))
        self.assertEqual((result["rate"], result["undecided"], [row["line"] for row in result["survivors"]]),
                         (0.5, 1, [1]))


if __name__ == "__main__":
    unittest.main()

from __future__ import annotations

from pathlib import Path
import subprocess
import tempfile
import unittest

from tools import ci_workflows

ROOT = Path(__file__).resolve().parents[1]
TEST_SOURCE = '''import unittest
class DirectTests(unittest.TestCase):
    def test_here(self): pass
class InheritedTests(DirectTests):
    pass
'''


class WorkflowReferenceTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        subprocess.run(["git", "init", "-q", str(self.root)], check=True)
        self.write("tests/test_alive.py", TEST_SOURCE)
        self.write("tools/package/runner.py", "")
        self.write("tools/run.ps1", "")
        self.write("app/pages/home.py", "")

    def write(self, name: str, text: str) -> None:
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        subprocess.run(["git", "add", "-f", name], cwd=self.root, check=True)

    def dead(self, text: str) -> list[tuple[int, str, str]]:
        return ci_workflows.dead_references(text, ci_workflows.tracked_files(self.root), self.root)

    def test_existing_references_pass(self):
        self.assertEqual(self.dead("\n".join((
            "on:", "  pull_request:", "    paths:", "      - 'app/**'", "      - 'tests/test_ali*.py'",
            "      - '!app/pages/*.py'", "jobs:",
            "  run: python -m unittest tests.test_alive.DirectTests.test_here tests/test_alive.py",
            "  run: python -m unittest tests.test_alive.InheritedTests.test_here",
            '  run: python -m unittest discover -s tests -p "test_alive.py"',
            "  run: python -m tools.package.runner && python -m tools.package",
            "  run: '& .\\tools\\run.ps1'",
            "  from app.pages.home import Home",
        ))), [])

    def test_each_kind_of_dead_reference_is_reported_with_its_line(self):
        cases = {
            "python -m unittest tests.test_gone": ("tests.test_gone", "module not found"),
            "tests.test_alive.GoneTests": ("tests.test_alive.GoneTests", "test class not found"),
            "tests.test_alive.DirectTests.test_gone": (
                "tests.test_alive.DirectTests.test_gone", "test method not found"),
            "discover -s tests -p test_gone.py -v": ("test_gone.py", "test pattern matches no file"),
            '"test_gone.py",': ("test_gone.py", "test pattern matches no file"),
            "python tools/gone.py --json": ("tools/gone.py", "file not found"),
            "& .\\tools\\gone.ps1": ("tools/gone.ps1", "file not found"),
            "python -m tools.package.gone": ("tools.package.gone", "module not found"),
            "from app.pages.gone import Gone": ("app.pages.gone", "module not found"),
            "uses: ./.github/workflows/gone.yml": (".github/workflows/gone.yml", "file not found"),
            "pip install -r requirements-gone.txt": ("requirements-gone.txt", "file not found"),
        }
        for line, (reference, reason) in cases.items():
            with self.subTest(line=line):
                self.assertEqual(self.dead(f"jobs:\n{line}"), [(2, reference, reason)])

    def test_dead_path_filter_is_reported_and_the_block_end_is_respected(self):
        text = "    paths:\n    - 'app/gone/**'\n    - 'app/**'\n  steps:\n    - 'not/a/filter'\n"
        self.assertEqual(self.dead(text), [(2, "app/gone/**", "path filter matches no file")])

    def test_comments_are_ignored(self):
        self.assertEqual(self.dead("# once ran tests.test_gone"), [])

    def test_untracked_file_does_not_count_as_existing(self):
        (self.root / "tools/local.py").write_text("", encoding="utf-8")
        self.assertEqual(self.dead("python tools/local.py"), [(1, "tools/local.py", "file not found")])

    def test_map_must_match_the_workflows(self):
        self.write(".github/workflows/kept.yml", "jobs:\n")
        self.write(".github/workflows/new.yml", "jobs:\n")
        self.write(ci_workflows.MAP, "| `kept.yml` | x |\n| `removed.yml` | x |\n")
        self.assertEqual(
            [(row["reference"], row["line"], row["reason"]) for row in ci_workflows.check(self.root)],
            [("new.yml", 1, "workflow missing from the map"),
             ("removed.yml", 2, "mapped workflow does not exist")])

    def test_missing_map_fails(self):
        self.write(".github/workflows/kept.yml", "jobs:\n")
        self.assertEqual(len(ci_workflows.check(self.root)), 1)


class RepositoryWorkflowTests(unittest.TestCase):
    def test_repository_has_no_dead_reference(self):
        self.assertEqual(ci_workflows.check(ROOT), [])

    def test_check_runs_before_the_long_jobs_in_draft_and_ready(self):
        ready = (ROOT / ".github/workflows/phase-certification.yml").read_text(encoding="utf-8")
        draft = (ROOT / ".github/workflows/scoped-pr-ci.yml").read_text(encoding="utf-8")
        command = "python -m tools.ci_workflows check"
        self.assertIn(command, ready[ready.index("\n  doctor-plan:"):ready.index("- name: Test routing failure")])
        self.assertIn(command, draft[draft.index("\n  plan:"):draft.index("- name: Doctor full-scope")])


if __name__ == "__main__":
    unittest.main()

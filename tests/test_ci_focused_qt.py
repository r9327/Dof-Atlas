"""focused-qt.yml: seven suites in one file, each still started by its own paths (#590)."""
from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tools import ci_focused_qt
from tools.ci_failure_report import workflow_jobs

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ".github/workflows/focused-qt.yml"
TEXT = (ROOT / WORKFLOW).read_text(encoding="utf-8")
ROUTES = json.loads(ci_focused_qt.ROUTES.read_text(encoding="utf-8"))


class FocusedQtTests(unittest.TestCase):
    def test_the_workflow_starts_for_every_path_of_every_suite(self):
        filters = re.search(r"(?m)^    paths:\n((?:      - .*\n)+)", TEXT)
        listed = set(re.findall(r"- '(.+)'", filters[1] if filters else ""))
        self.assertEqual(listed, {path for paths in ROUTES.values() for path in paths})
        self.assertIn("types: [opened, synchronize, reopened, ready_for_review]", TEXT)

    def test_every_suite_has_a_job_and_every_job_a_known_suite(self):
        started = re.findall(r"if: contains\(fromJSON\(needs\.plan\.outputs\.suites\), '([\w-]+)'\)", TEXT)
        self.assertEqual(set(started), set(ROUTES))
        jobs = workflow_jobs(TEXT)
        self.assertEqual(len(started), len(jobs) - 1)
        for name, row in jobs.items():
            if name != "plan":
                self.assertEqual(set(row["needs"]), {"plan"}, name)

    def test_a_change_starts_the_suites_that_own_it_only(self):
        for path, suites in {
            "app/pages/craft_page.py": ["guides", "craft"],
            "app/macros/zaap.py": ["organizer", "organizer-mirror"],
            "app/pages/organizer/deep/part.py": ["organizer"],
            "app/distribution/launcher.py": ["launcher"],
            "tools/atlas_guide_new.py": ["guides-phase0"],
            "app/modules/encyclopedia/views/shared_manual_guide_view.py": ["guides-phase0", "guides", "ganymede"],
            WORKFLOW: list(ROUTES),
            "docs/CONTRIBUTING.md": [],
        }.items():
            with self.subTest(path=path):
                self.assertEqual(ci_focused_qt.touched([path], ROUTES), suites)

    def test_the_exact_pull_request_diff_is_read_and_an_unknown_base_fails(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)

            def git(*args: str) -> str:
                return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=root,
                                      check=True, capture_output=True, text=True).stdout.strip()

            git("init", "-q", "-b", "main")
            (root / "old.py").write_text("VALUE = 1\n" * 9, encoding="utf-8")
            git("add", ".")
            git("commit", "-qm", "base")
            git("checkout", "-qb", "feature")
            git("mv", "old.py", "new.py")
            git("commit", "-qm", "rename")
            git("checkout", "-q", "main")
            (root / "later.py").write_text("", encoding="utf-8")
            git("add", ".")
            git("commit", "-qm", "main moves")
            base = git("rev-parse", "HEAD")
            git("checkout", "-q", "feature")
            self.assertEqual(sorted(ci_focused_qt.changed(base, root)), ["new.py", "old.py"])
            with self.assertRaises(subprocess.CalledProcessError):
                ci_focused_qt.changed("0" * 40, root)
        with self.assertRaises(ValueError):
            ci_focused_qt.changed("main")

    def test_the_output_names_the_suites(self):
        with tempfile.TemporaryDirectory() as folder:
            out = Path(folder) / "out"
            with patch.dict(os.environ, {"GITHUB_OUTPUT": str(out)}), patch("builtins.print"), \
                    patch.object(ci_focused_qt, "changed", return_value=["app/craft_preload.py"]):
                self.assertEqual(ci_focused_qt.main(["--base", "a" * 40]), 0)
                self.assertEqual(ci_focused_qt.main(["--base", ""]), 0)
            self.assertEqual(out.read_text(encoding="utf-8").splitlines(),
                             ['suites=["craft"]', 'suites=["ganymede"]'])


if __name__ == "__main__":
    unittest.main()

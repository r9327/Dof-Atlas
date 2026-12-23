"""Doctor's tests view: which test modules can a Git diff really reach?

Every case uses a small real Git repository; nothing is imported or executed.
A wrong NOT_REACHED would hide a regression, so doubt must always win.
"""
from __future__ import annotations

import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tools.atlas_doctor_lib import impact_engine, impact_tests
from tools.atlas_doctor_lib.impact_tests import tests_view as view_tests

BASE = {
    "app/__init__.py": "",
    "app/core.py": (
        "LIMIT = 3\n"
        "OTHER = 4\n"
        "def used():\n"
        "    return helper()\n"
        "def helper():\n"
        "    return LIMIT\n"
        "def lonely():\n"
        "    return 1\n"
    ),
    "app/panel.py": (
        "from PySide6.QtWidgets import QWidget\n"
        "class Panel(QWidget):\n"
        "    def paintEvent(self, event):\n"
        "        return 1\n"
        "    def refresh_rows(self):\n"
        "        return 2\n"
    ),
    "app/catalog.py": (
        "from pathlib import Path\n"
        "def load():\n"
        "    return (Path('data') / 'quests' / 'index.json').read_text()\n"
    ),
    "app/lazy/__init__.py": (
        "_EXPORTS = {'Alpha': '.alpha', 'Beta': '.beta'}\n"
        "def __getattr__(name):\n"
        "    from importlib import import_module\n"
        "    return getattr(import_module(_EXPORTS[name], __name__), name)\n"
    ),
    "app/lazy/alpha.py": "class Alpha:\n    size = 1\n",
    "app/lazy/beta.py": "class Beta:\n    size = 1\n",
    "data/quests/index.json": "{}\n",
    "data/items/index.json": "{}\n",
    "docs/note.md": "note\n",
    "tests/__init__.py": "",
    "tests/test_used.py": (
        "from app.core import used\n"
        "def test_it():\n    assert used()\n"
    ),
    "tests/test_lonely.py": (
        "from app import core\n"
        "def test_it():\n    assert core.lonely()\n"
    ),
    "tests/test_reads_source.py": (
        "from pathlib import Path\n"
        "def test_it():\n    assert Path('app/core.py').read_text()\n"
    ),
    "tests/test_panel.py": (
        "from app.panel import Panel\n"
        "def test_it():\n    assert Panel()\n"
    ),
    "tests/test_catalog.py": (
        "from app.catalog import load\n"
        "def test_it():\n    assert load()\n"
    ),
    "tests/test_scanner.py": (
        "from pathlib import Path\n"
        "def test_it():\n    assert list(Path('app').rglob('*.py'))\n"
    ),
    "tests/test_dynamic.py": (
        "import importlib\n"
        "def test_it():\n"
        "    for name in ('core',):\n"
        "        importlib.import_module(f'app.{name}')\n"
    ),
    "tests/test_child.py": (
        "import subprocess, sys\n"
        "CODE = 'import app.core as c\\nc.lonely()'\n"
        "def test_it():\n    subprocess.run([sys.executable, '-c', CODE])\n"
    ),
    "tests/test_alpha.py": (
        "from app.lazy import Alpha\n"
        "def test_it():\n    assert Alpha\n"
    ),
    "tests/test_alone.py": "def test_it():\n    assert True\n",
}


class TestsViewTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="doctor-tests-view-")
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.git("init", "-q")
        self.commit(BASE)
        self.base = self.git("rev-parse", "HEAD")

    def git(self, *args):
        done = subprocess.run(
            ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid",
             "-c", "commit.gpgsign=false", *args],
            cwd=self.root, capture_output=True, text=True, check=True, timeout=30)
        return done.stdout.strip()

    def commit(self, files, removed=()):
        for relative, body in files.items():
            target = self.root / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(body, encoding="utf-8")
        for relative in removed:
            (self.root / relative).unlink()
        self.git("add", "-A")
        self.git("commit", "-qm", "change")

    def edit(self, relative, old, new):
        source = (self.root / relative).read_text(encoding="utf-8")
        self.assertIn(old, source)
        self.commit({relative: source.replace(old, new)})

    def view(self, **kwargs):
        return view_tests(self.root, base_ref=self.base, **kwargs)

    def verdicts(self):
        report = self.view()
        self.assertEqual(report["status"], "CONFIRMED", report["reasons"])
        return {name.removeprefix("tests.test_"): row["verdict"]
                for name, row in report["tests"].items()}

    def assert_only(self, *impacted):
        found = {n for n, verdict in self.verdicts().items() if verdict == "IMPACTED"}
        self.assertEqual(found, set(impacted))

    def test_only_tests_reaching_the_changed_function_are_impacted(self):
        self.edit("app/core.py", "return LIMIT", "return LIMIT + 1")
        self.assert_only("used", "reads_source")

    def test_function_used_only_inside_child_process_code_is_reached(self):
        self.edit("app/core.py", "return 1", "return 2")
        self.assert_only("lonely", "child", "reads_source")

    def test_a_constant_impacts_only_the_code_that_uses_it(self):
        self.edit("app/core.py", "LIMIT = 3", "LIMIT = 5")
        self.assert_only("used", "reads_source")

    def test_a_comment_impacts_only_the_tests_reading_the_text(self):
        self.edit("app/core.py", "OTHER = 4", "OTHER = 4  # four")
        self.assert_only("reads_source")

    def test_a_new_import_or_top_level_effect_impacts_every_loader(self):
        for line in ("import app.catalog", "print('loaded')"):
            with self.subTest(line):
                self.edit("app/core.py", "LIMIT = 3\n", f"LIMIT = 3\n{line}\n")
                self.assert_only("used", "lonely", "child", "reads_source")
                self.git("reset", "-q", "--hard", self.base)

    def test_a_removed_name_impacts_every_module_still_importing_it(self):
        self.commit({"app/core.py": BASE["app/core.py"].replace("def used", "def renamed")})
        self.assertEqual(self.verdicts()["used"], "IMPACTED")

    def test_framework_callbacks_are_reached_without_any_caller(self):
        self.edit("app/panel.py", "return 1", "return 7")
        self.assert_only("panel")

    def test_a_method_nobody_names_is_never_assumed_dead(self):
        self.edit("app/panel.py", "return 2", "return 7")
        self.assert_only("panel")

    def test_lazy_package_exports_reach_only_the_requested_module(self):
        self.edit("app/lazy/beta.py", "size = 1", "size = 2")
        self.assert_only()
        self.edit("app/lazy/alpha.py", "size = 1", "size = 2")
        self.assert_only("alpha")

    def test_data_files_impact_the_code_naming_their_folder(self):
        self.commit({"data/quests/index.json": "{\"a\": 1}\n"})
        self.assert_only("catalog")

    def test_documentation_nobody_names_impacts_nothing(self):
        self.commit({"docs/note.md": "changed\n"})
        self.assert_only()

    def test_scanners_and_dynamic_loaders_stay_undecidable(self):
        self.commit({"docs/note.md": "changed\n"})
        verdicts = self.verdicts()
        self.assertEqual({n for n, v in verdicts.items() if v == "UNDECIDABLE"},
                         {"scanner", "dynamic"})

    def test_entrypoints_can_be_judged_without_the_test_modules(self):
        self.edit("app/core.py", "return LIMIT", "return LIMIT + 1")
        report = view_tests(self.root, base_ref=self.base, tests=False,
                            entrypoints=["tests/test_used.py", "tests/test_lonely.py"])
        self.assertEqual(report["tests"], {})
        self.assertEqual(report["entrypoints"], {
            "tests/test_used.py": "IMPACTED", "tests/test_lonely.py": "NOT_REACHED"})

    def test_walking_a_syntax_tree_is_not_scanning_the_repository(self):
        self.commit({"tests/test_tree.py": (
            "import ast\ndef test_it():\n    assert list(ast.walk(ast.parse('x')))\n"),
            "tests/test_os_walk.py": (
            "import os\ndef test_it():\n    assert list(os.walk('app'))\n")})
        self.base = self.git("rev-parse", "HEAD")
        self.commit({"docs/note.md": "changed\n"})
        verdicts = self.verdicts()
        self.assertEqual(verdicts["tree"], "NOT_REACHED")
        self.assertEqual(verdicts["os_walk"], "UNDECIDABLE")

    def test_source_paths_listed_by_the_application_are_read_too(self):
        self.commit({"app/inventory.py": "PATHS = ('app/core.py',)\n",
                     "tests/test_inventory.py": (
                         "from pathlib import Path\nfrom app.inventory import PATHS\n"
                         "def test_it():\n    assert Path(PATHS[0]).read_text()\n"),
                     "app/shell.py": "import app.inventory\nTITLE = 'x'\n",
                     "tests/test_bystander.py": (
                         "from pathlib import Path\nfrom app.shell import TITLE\n"
                         "def test_it():\n    assert TITLE and Path('x.txt').read_text\n"),
                     "tests/test_facade.py": (
                         "from pathlib import Path\n"
                         "FACADE = Path('app') / 'lazy' / '__init__.py'\n"
                         "def test_it():\n    assert FACADE.read_text()\n")})
        self.base = self.git("rev-parse", "HEAD")
        self.edit("app/core.py", "OTHER = 4", "OTHER = 4  # four")
        self.assert_only("inventory", "reads_source")
        self.git("reset", "-q", "--hard", self.base)
        self.edit("app/lazy/__init__.py", "_EXPORTS =", "# exports\n_EXPORTS =")
        self.assertEqual(self.verdicts()["facade"], "IMPACTED")

    def test_changed_and_new_tests_are_impacted_and_direct(self):
        self.commit({"tests/test_alone.py": "def test_it():\n    assert 1\n",
                     "tests/test_new.py": "def test_it():\n    assert 1\n"})
        self.assert_only("alone", "new")
        self.assertTrue(self.view()["tests"]["tests.test_new"]["direct"])

    def test_direct_marks_tests_that_import_the_changed_file_themselves(self):
        self.commit({"app/top.py": "from app.core import used\ndef go():\n    return used()\n",
                     "tests/test_top.py": "from app.top import go\ndef test_it():\n    go()\n"})
        self.base = self.git("rev-parse", "HEAD")
        self.edit("app/core.py", "return LIMIT", "return LIMIT + 1")
        rows = self.view()["tests"]
        self.assertEqual(rows["tests.test_top"]["verdict"], "IMPACTED")
        self.assertFalse(rows["tests.test_top"]["direct"])
        self.assertTrue(rows["tests.test_used"]["direct"])

    def test_every_doubt_makes_the_whole_view_uncertain(self):
        cases = {
            "REMOVED_OR_RETYPED": ({}, ("app/lazy/beta.py",)),
            "UNREADABLE_PYTHON": ({"app/core.py": "def broken(:\n"}, ()),
            "UNMAPPED_FILE": ({"requirements.txt": "x\n"}, ()),
            "GLOBAL_TEST_ENVIRONMENT": ({"tests/__init__.py": "X = 1\n"}, ()),
            "SELECTION_ENGINE_CHANGED": (
                {"tools/atlas_doctor_lib/impact_tests.py": "X = 1\n"}, ()),
        }
        for reason, (files, removed) in cases.items():
            with self.subTest(reason):
                self.commit(files, removed)
                report = self.view()
                self.assertEqual(report["status"], "UNCERTAIN")
                self.assertTrue(any(r.startswith(reason) for r in report["reasons"]),
                                report["reasons"])
                self.assertEqual(report["tests"], {})
                self.git("reset", "-q", "--hard", self.base)

    def test_a_removed_data_file_reaches_only_those_who_name_it(self):
        self.commit({"app/other.py": "X = 1\n"}, ("data/quests/index.json",))
        verdicts = self.verdicts()
        self.assertEqual(verdicts["catalog"], "IMPACTED")
        self.assertEqual(verdicts["alone"], "NOT_REACHED")

    def test_agent_skill_documents_are_mapped(self):
        self.commit({".agents/skills/x/SKILL.md": "text\n"})
        self.assertEqual(self.verdicts()["alone"], "NOT_REACHED")

    def test_two_bases_share_one_index_and_keep_their_own_verdicts(self):
        self.edit("app/core.py", "return LIMIT", "return LIMIT + 1")
        middle = self.git("rev-parse", "HEAD")
        self.edit("app/catalog.py", "index.json", "list.json")
        with patch.object(impact_tests, "SourceIndex", wraps=impact_tests.SourceIndex) as index:
            first, second, unknown = impact_tests.tests_views(
                self.root, base_refs=(self.base, middle, "absent"))
        self.assertEqual(index.call_count, 1)
        self.assertEqual((first["base_sha"], second["base_sha"]), (self.base, middle))
        self.assertEqual(first["tests"]["tests.test_used"]["verdict"], "IMPACTED")
        self.assertEqual(second["tests"]["tests.test_used"]["verdict"], "NOT_REACHED")
        self.assertEqual(second["tests"]["tests.test_catalog"]["verdict"], "IMPACTED")
        self.assertEqual((unknown["status"], unknown["tests"]), ("UNCERTAIN", {}))

    def test_uncommitted_work_and_empty_diffs_are_uncertain(self):
        self.assertEqual(self.view()["reasons"], ["EMPTY_DIFF"])
        (self.root / "app/core.py").write_text("X = 1\n", encoding="utf-8")
        self.assertEqual(self.view()["reasons"], ["UNCOMMITTED_TRACKED_CHANGES"])

    def test_entrypoints_get_the_same_verdict_as_tests(self):
        self.edit("app/core.py", "return LIMIT", "return LIMIT + 1")
        report = self.view(entrypoints=["app/core.py", "app/catalog.py", "app/absent.py"])
        self.assertEqual(report["entrypoints"], {
            "app/core.py": "IMPACTED", "app/catalog.py": "NOT_REACHED",
            "app/absent.py": "UNDECIDABLE"})

    def test_the_engine_exposes_the_view_and_grants_no_certificate(self):
        self.edit("app/core.py", "return LIMIT", "return LIMIT + 1")
        report = impact_engine.analyze(self.root, [], view="tests", base_ref=self.base)
        self.assertEqual(report["kind"], "doctor_test_impact")
        self.assertFalse(report["tests_executed"])
        self.assertFalse(report["safe_to_delete"])


if __name__ == "__main__":
    unittest.main()

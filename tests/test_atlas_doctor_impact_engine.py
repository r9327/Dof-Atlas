from __future__ import annotations

import subprocess
import tempfile
import unittest
from pathlib import Path

import ast
from unittest import mock

from tools import agent
from tools.atlas_doctor_lib import impact_engine
from tools.atlas_doctor_lib.impact_engine import source_view as source_reverse_impact


class ImpactEngineTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory(prefix="doctor-source-impact-")
        self.addCleanup(self.folder.cleanup)
        self.root = Path(self.folder.name)
        sources = {
            "app/__init__.py": "",
            "app/core/__init__.py": "",
            "app/core/catalog.py": "def entry():\n    return 7\n",
            "app/pages/__init__.py": "",
            "app/pages/guide.py": "from ..core import catalog\n\nvalue = catalog.entry()\n",
            "app/pages/dynamic.py": (
                "from importlib import import_module\n"
                "def find():\n"
                "    return import_module('app.core.catalog')\n"
            ),
            "app/pages/read_source.py": (
                "from pathlib import Path\n"
                "def read():\n"
                "    return Path('app/core/catalog.py').read_text()\n"
            ),
        }
        for relative, body in sources.items():
            target = self.root / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(body, encoding="utf-8")
        subprocess.run(["git", "init", "-q"], cwd=self.root,
                       capture_output=True, check=True, timeout=10)
        subprocess.run(["git", "add", "--", "app"], cwd=self.root,
                       capture_output=True, check=True, timeout=10)

    def test_static_relative_import_and_literal_dynamic_lead_are_separate(self):
        result = source_reverse_impact(self.root, ["app/core/catalog.py"])
        self.assertEqual(result["status"], "SOURCE_CONFIRMED")
        consumers = {row["path"] for row in result["consumer_files"]}
        self.assertIn("app/pages/guide.py", consumers)
        self.assertNotIn("app/pages/dynamic.py", consumers)
        self.assertNotIn("app/pages/read_source.py", consumers)
        candidates = {row["importer"] for row in
                      result["literal_dynamic_import_candidates"]}
        self.assertIn("app/pages/dynamic.py", candidates)
        self.assertFalse(result["safe_to_delete"])
        self.assertFalse(result["tests_executed"])
        self.assertFalse(result["graph_rebuilt"])

    def test_invalid_paths_fail_closed_and_cannot_be_deleted(self):
        result = source_reverse_impact(self.root, ["../outside.py"])
        self.assertEqual(result["status"], "BLOCKED")
        self.assertFalse(result["safe_to_delete"])
        with self.assertRaises(ValueError):
            source_reverse_impact(self.root, ["app/core/catalog.py"], depth=4)


    def write(self, relative, body):
        target = self.root / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(body, encoding="utf-8")

    def test_single_verifier_splits_child_modules_from_package_names(self):
        self.write("app/pages/constants_user.py", "from . import guide, LIMIT\n")
        static, _unresolved, _dynamic = impact_engine.static_imports(
            "app/pages/constants_user.py",
            ast.parse((self.root / "app/pages/constants_user.py").read_text()),
            impact_engine._ExistingFiles(self.root))
        self.assertEqual({target for target, _line in static},
                         {"app/pages/guide.py", "app/pages/__init__.py"})
        self.write("app/pages/child_user.py", "from . import guide\n")
        self.assertEqual(agent._internal_imports(self.root, "app/pages/child_user.py"),
                         ["app/pages/guide.py"])

    def test_agent_import_resolver_is_the_engine_verifier(self):
        tree = ast.parse((self.root / "app/pages/guide.py").read_text())
        self.assertEqual(agent._internal_imports(self.root, "app/pages/guide.py"),
                         impact_engine.file_imports(self.root, "app/pages/guide.py", tree))

    def test_auto_view_ignores_a_stale_graph(self):
        with mock.patch.object(impact_engine, "graph_view",
                               side_effect=AssertionError("stale graph must not be read")):
            result = impact_engine.analyze(self.root, ["app/core/catalog.py"],
                                           graph_status=lambda root: {"status": "STALE"})
        self.assertEqual(result["status"], "CONFIRMED")
        self.assertEqual(result["graph"]["status"], "STALE")
        self.assertFalse(result["safe_to_delete"])

    def test_auto_view_needs_graph_confirmation_when_graph_is_current(self):
        with mock.patch.object(impact_engine, "graph_view", return_value={"status": "REVIEW"}) as graph:
            result = impact_engine.analyze(self.root, ["app/core/catalog.py"],
                                           graph_status=lambda root: {"status": "PASS"})
        graph.assert_called_once()
        self.assertEqual(result["status"], "REVIEW")

    def test_views_are_closed_and_non_python_paths_need_no_impact(self):
        with self.assertRaises(ValueError):
            impact_engine.analyze(self.root, ["app/core/catalog.py"], view="everything")
        with self.assertRaises(ValueError):
            impact_engine.analyze(self.root, ["a.py", "b.py"], view="consumers")
        result = impact_engine.analyze(self.root, ["README.md"])
        self.assertEqual(result["status"], "NOT_REQUIRED")


if __name__ == "__main__":
    unittest.main()

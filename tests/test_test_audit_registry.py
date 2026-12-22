"""The registry stays readable by Doctor, bounded, and never invents a verdict (#589, step 3)."""
from __future__ import annotations

import json
import tempfile
import unittest
from collections import Counter
from pathlib import Path

from tools.test_audit import registry, verdicts


def _row(**changes: object) -> dict:
    return {"history": {}, "outcome": "ok", "text": False, "reads": [], **changes}


def _registry(tests: int = 1, files: int = 1) -> dict:
    names = [f"tests.test_f{number:03}" for number in range(files)]
    return {
        "tests": {f"{name}.T.test_{i}": {"verdict": "garder", "reason": "r", "seconds": 0.1}
                  for name in names for i in range(tests)},
        "test_files": {name: {"module": "craft", "seconds": 1.5, "executes": ["app/a.py"]} for name in names},
    }


class VersionedRegistryTests(unittest.TestCase):
    def test_every_part_is_bounded_and_every_verdict_is_written_and_known(self) -> None:
        for path in registry.REGISTRY.glob("*.json"):
            self.assertLess(len(path.read_text(encoding="utf-8").splitlines()), 1000, path.name)
        loaded = registry.load()
        self.assertGreater(len(loaded["tests"]), 7000)
        for name, row in loaded["tests"].items():
            self.assertIn(row["verdict"], registry.VERDICTS, name)
            self.assertTrue(row["reason"], name)
            self.assertIn(".".join(name.split(".")[:2]), loaded["test_files"])

    def test_every_written_decision_is_the_registered_verdict(self) -> None:
        decisions = json.loads((verdicts.AUDITS / "decisions.json").read_text(encoding="utf-8"))["tests"]
        loaded = registry.load()["tests"]
        for name, (verdict, reason) in decisions.items():
            if name in loaded:
                self.assertEqual((loaded[name]["verdict"], loaded[name]["reason"]), (verdict, reason), name)


class RegistryFileTests(unittest.TestCase):
    def test_write_splits_a_large_module_between_test_files_and_loads_back(self) -> None:
        source = _registry(tests=100, files=20)
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "gone.json").write_text("{}", encoding="utf-8")
            written = registry.write(source, Path(folder))
            self.assertEqual([path.name for path in written], ["craft.1.json", "craft.2.json", "craft.3.json"])
            self.assertFalse((Path(folder) / "gone.json").exists())
            self.assertLess(max(len(path.read_text().splitlines()) for path in written), 1000)
            loaded = registry.load(Path(folder))
        self.assertEqual(loaded["test_files"], source["test_files"])
        self.assertEqual(loaded["tests"].keys(), source["tests"].keys())

    def test_load_refuses_an_unknown_format_and_a_double_entry(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            self.assertEqual(registry.load(Path(folder)), {"tests": {}, "test_files": {}})
            registry.write(_registry(), Path(folder))
            text = (Path(folder) / "craft.json").read_text(encoding="utf-8")
            (Path(folder) / "copy.json").write_text(text, encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "registered twice"):
                registry.load(Path(folder))
            (Path(folder) / "copy.json").write_text(text.replace('"schema_version": 1', '"schema_version": 2'),
                                                    encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Unknown registry format"):
                registry.load(Path(folder))

    def test_doctor_gets_the_test_modules_running_a_file_with_their_cost(self) -> None:
        source = _registry(files=2)
        source["test_files"]["tests.test_f001"]["executes"] = ["app/b.py"]
        self.assertEqual(registry.tests_executing(source, ["app/b.py", "app/new.py"]), {"tests.test_f001": 1.5})

    def test_sync_adds_new_tests_unjudged_and_keeps_measured_rows(self) -> None:
        source = _registry(tests=2)
        source["tests"]["tests.test_f000.T.test_mixin"] = {"verdict": "garder", "reason": "r", "inherited": True}
        kept = dict(source["tests"]["tests.test_f000.T.test_0"])
        current = {"tests.test_f000": {"tests.test_f000.T.test_0", "tests.test_f000.T.test_new"}}
        self.assertEqual(registry.sync(source, current), {"added": 1, "removed": 1})
        self.assertEqual(source["tests"]["tests.test_f000.T.test_0"], kept)
        self.assertEqual(source["tests"]["tests.test_f000.T.test_new"]["verdict"], "à mesurer")
        self.assertIn("tests.test_f000.T.test_mixin", source["tests"])
        self.assertNotIn("tests.test_f000.T.test_1", source["tests"])


class VerdictTests(unittest.TestCase):
    def test_text_of_the_application_is_rewritten_unless_nothing_else_can_check_it(self) -> None:
        text, one = _row(text=True), ["app/a.py"]
        self.assertEqual(verdicts.decide(text, None, False, one)[0], "réécrire")
        self.assertEqual(verdicts.decide(text, None, False, one, forbids=True)[0], "garder")
        self.assertEqual(verdicts.decide(text, None, False, one, runs_tool=True)[0], "garder")
        self.assertEqual(verdicts.decide(text, None, False, [f"app/{n}.py" for n in range(10)])[0], "garder")
        self.assertEqual(verdicts.decide(text, None, False, [])[0], "garder")

    def test_proof_is_the_strongest_measure_and_its_absence_is_said(self) -> None:
        detects = {"status": "detects", "detected": 2, "tried": 3}
        undecided = {"status": "undecided", "detected": 0, "tried": 3}
        fixed = _row(history={"code": 1, "flaky": 1})
        self.assertEqual(verdicts.decide(fixed, detects, True, [])[1], "défaut")
        self.assertIn("Instabilité", verdicts.decide(fixed, detects, True, [])[2])
        self.assertEqual(verdicts.decide(_row(), detects, True, [])[1], "mutation")
        self.assertEqual(verdicts.decide(_row(), undecided, True, [])[1], "unique")
        self.assertEqual(verdicts.decide(_row(), undecided, False, [])[1], "aucune")
        self.assertIn("non prouvée", verdicts.decide(_row(), None, False, [])[2])
        self.assertIn("Windows", verdicts.decide(_row(outcome="skip"), None, False, [])[2])

    def test_only_a_test_made_of_absences_is_a_ban(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "test_x.py"
            path.write_text("class T:\n def test_ban(self): self.assertNotIn(1, [])\n"
                            " def test_mixed(self):\n  self.assertNotIn(1, [])\n  self.assertIn(1, [1])\n"
                            " def test_none(self): pass\n", encoding="utf-8")
            self.assertEqual(verdicts.only_forbids(path), {"T.test_ban"})

    def test_protects_names_the_most_specific_functions_first(self) -> None:
        entered = {"app/a.py": {"common", "rare"}, "tools/t.py": {"helper"}}
        spread = Counter({("app/a.py", "common"): 9, ("app/a.py", "rare"): 1, ("tools/t.py", "helper"): 1})
        self.assertEqual(verdicts.protects(entered, spread, []), ["app/a.py:rare", "app/a.py:common"])
        self.assertEqual(verdicts.protects({}, spread, ["README.md"]), ["README.md"])

    def test_missing_tests_are_ranked_by_risk_then_size(self) -> None:
        def source(module: str, *sizes: int) -> dict:
            return {"module": module, "never_entered": [
                {"name": f"f{size}", "line": 1, "statements": size} for size in sizes]}

        facts = {"sources": {
            "app/pages/craft_page.py": source("craft", 90),
            "app/modules/encyclopedia/views/guides_view.py": source("encyclopedia_guide", 5),
            "app/network/windows_tcp.py": source("network_capture", 80),
            "app/network/wire.py": source("network_capture", 7),
            "app/modules/encyclopedia/services/guide_x_service.py": source("encyclopedia_guide", 2, 3)}}
        rows = verdicts.missing(facts, {"mutants": {}}, {"f3"})
        self.assertEqual([(row["risk"], row["size"]) for row in rows],
                         [(1, 3), (1, 2), (2, 7), (3, 5), (4, 90), (5, 80)])
        self.assertEqual([row["kind"] for row in rows[:2]], ["jamais exécutée", "jamais exécutée ni citée"])

    def test_a_definition_is_not_a_use(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "a.py"
            path.write_text("def alone(): pass\ndef called(): pass\ncalled()\nx.method\ngetattr(x, 'dynamic')\n",
                            encoding="utf-8")
            used = verdicts.mentioned([path])
        self.assertTrue({"called", "method", "dynamic"} <= used)
        self.assertNotIn("alone", used)


if __name__ == "__main__":
    unittest.main()

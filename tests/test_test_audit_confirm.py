from __future__ import annotations

import json
import tempfile
import textwrap
import unittest
from pathlib import Path

from tools.test_audit import confirm, mutation_report

SOURCE = "def double(value):\n    return value * 2\n"
TESTS = textwrap.dedent('''\
    import subprocess
    import sys
    import unittest
    from pathlib import Path

    class Case(unittest.TestCase):
        def test_strong(self):
            code = "from product import double; assert double(3) == 6"
            self.assertEqual(subprocess.run([sys.executable, "-c", code]).returncode, 0)

        def test_weak(self):
            from product import double
            double(3)

        def test_text(self):
            self.assertIn("# kept", Path("product.py").read_text(encoding="utf-8"))
''')


class ConfirmTests(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.source = "# kept\n" + SOURCE
        (self.root / "product.py").write_text(self.source, encoding="utf-8")
        (self.root / "checks.py").write_text(TESTS, encoding="utf-8")
        self.mutant = {"id": "m", "file": "product.py", "line": 3, "column": 4, "operator": "return_none"}

    def test_each_test_gets_its_own_verdict_and_the_file_is_restored(self) -> None:
        names = [f"checks.Case.test_{name}" for name in ("strong", "weak", "text")]
        verdicts = confirm.confirm_module({name: [self.mutant] for name in names}, self.root, 60)
        self.assertEqual(verdicts[names[0]], {"survived": 0, "killed": "m", "text_dependent": []})
        self.assertEqual(verdicts[names[1]], {"survived": 1, "killed": None, "text_dependent": []})
        self.assertEqual(verdicts[names[2]], {"survived": 0, "killed": None, "text_dependent": ["product.py"]})
        self.assertEqual((self.root / "product.py").read_text(encoding="utf-8"), self.source)

    def test_mutant_reached_only_in_a_subprocess_is_judged(self) -> None:
        for test, expected in (("strong", True), ("weak", False), ("text", None)):
            row = {**self.mutant, "tests": [f"checks.Case.test_{test}"]}
            self.assertEqual(confirm.confirm_mutants([row], self.root, 60), {"m": expected})

    def test_this_repository_is_never_mutated(self) -> None:
        with self.assertRaises(ValueError):
            confirm.confirm_module({}, confirm.ROOT, 1)
        with self.assertRaises(ValueError):
            confirm.confirm_mutants([], confirm.ROOT, 1)


class ReportTests(unittest.TestCase):
    def test_only_proven_results_are_called_survived_or_silent(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        output = Path(folder.name)

        def save(name: str, payload: object) -> None:
            (output / name).write_text(json.dumps(payload), encoding="utf-8")

        save("plan.json", {"possible": 9, "never_executed": 1, "mutants": [
            {"id": key, "domain": "guides", "file": "a.py", "function": "f"}
            for key in ("caught", "alive", "partial", "remote", "unjudged", "never_run")]})
        save("tests.test_a.json", {"left_out": {"partial": 2}, "mutants": [
            {"id": "caught", "status": "run", "killed_by": ["good"], "survived": ["silent", "few", "elsewhere"]},
            *({"id": key, "status": "run", "killed_by": [], "survived": ["silent", "found_later"]}
              for key in ("alive", "partial", "remote", "unjudged"))]})
        save("confirmed.json", {
            "silent": {"killed": None, "survived": 30, "text_dependent": []},
            "few": {"killed": None, "survived": 1, "text_dependent": []},
            "elsewhere": {"killed": None, "survived": 30, "text_dependent": []},
            "found_later": {"killed": "other", "survived": 2, "text_dependent": []}})
        save("confirmed_mutants.json", {"remote": True, "unjudged": None})
        network = "app/network/wire.py"
        summary = mutation_report.summarize(output, {
            "silent": [network, "tools/test_audit/runner.py"], "few": [network], "elsewhere": [network, "app/ui/a.py"]})
        self.assertEqual({key: row["status"] for key, row in summary["mutants"].items()}, {
            "caught": "detected", "alive": "survived", "partial": "undecided", "remote": "detected",
            "unjudged": "undecided", "never_run": "undecided"})
        self.assertEqual({key: row["status"] for key, row in summary["tests"].items()}, {
            "good": "detects", "silent": "silent", "few": "undecided", "elsewhere": "undecided", "found_later": "detects"})


if __name__ == "__main__":
    unittest.main()

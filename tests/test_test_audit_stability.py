from __future__ import annotations

import io
import json
import os
import tempfile
import textwrap
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from tools.test_audit import stability

A, B = "tests.test_a.Case.test_one", "tests.test_a.Case.test_two"
PROOF = {"runs": 20, "failures": 0, "load": 5}


def entry(test: str = A, **changes) -> dict:
    return {"test": test, "issue": 7, "cause": "délai fixe", **changes}


def payload(quarantined=(), released=()) -> dict:
    return {"schema_version": 1, "quarantined": list(quarantined), "released": list(released)}


class ReviewTests(unittest.TestCase):
    def review(self, failed, known, outcomes):
        self.calls = []
        answers = iter(outcomes)

        def rerun(test):
            self.calls.append(test)
            return next(answers)

        return stability.review(failed, known, rerun)

    def test_a_failure_on_every_rerun_is_a_defect_even_in_quarantine(self) -> None:
        report = self.review([A], {A: 7}, [False, False])
        self.assertEqual((report["tests"][A]["verdict"], report["blocking"]), ("DEFECT", True))
        self.assertEqual(self.calls, [A] * stability.RERUNS)

    def test_a_pass_on_rerun_still_blocks_outside_the_quarantine(self) -> None:
        report = self.review([A], {}, [True])
        self.assertEqual((report["tests"][A]["verdict"], report["blocking"]), ("UNSTABLE_NEW", True))

    def test_only_a_known_unstable_test_does_not_block(self) -> None:
        report = self.review([A], {A: 7}, [False, True])
        self.assertEqual(report["tests"][A], {"verdict": "UNSTABLE_KNOWN", "issue": 7, "reruns": ["fail", "ok"]})
        self.assertFalse(report["blocking"])
        self.assertTrue(self.review([A, B], {A: 7}, [True, True])["blocking"])

    def test_reruns_are_bounded_and_a_mass_failure_is_not_rerun(self) -> None:
        failed = [f"tests.test_a.Case.test_{index}" for index in range(stability.MAX_TESTS + 1)]
        report = self.review(failed, dict.fromkeys(failed, 7), [])
        self.assertEqual({row["verdict"] for row in report["tests"].values()}, {"INCIDENT"})
        self.assertTrue(report["blocking"])
        self.assertEqual(self.calls, [])

    def test_a_broken_fixture_blocks_without_rerun(self) -> None:
        class Broken(unittest.TestCase):
            @classmethod
            def setUpClass(cls) -> None:
                raise RuntimeError("fixture")

            def test_one(self) -> None:
                """Never reached."""

        result = unittest.TestResult()
        unittest.defaultTestLoader.loadTestsFromTestCase(Broken).run(result)
        self.assertTrue(self.review(stability.unsuccessful(result), {}, [])["blocking"])
        self.assertEqual(self.calls, [])

    def test_a_failed_subtest_is_attributed_to_its_test(self) -> None:
        class Case(unittest.TestCase):
            def test_one(self) -> None:
                with self.subTest(1):
                    self.fail("sub")

        case = Case("test_one")
        result = unittest.TestResult()
        case.run(result)
        self.assertEqual(stability.unsuccessful(result),
                         [case.id() if case.id().startswith("tests.") else "tests." + case.id()])


class QuarantineFileTests(unittest.TestCase):
    def load(self, current, **options):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / stability.QUARANTINE
            path.parent.mkdir(parents=True)
            path.write_text(json.dumps(current), encoding="utf-8")
            return stability.load(Path(folder), **options)

    def test_the_repository_quarantine_is_valid_and_names_existing_tests(self) -> None:
        current = stability.validated(json.loads((stability.ROOT / stability.QUARANTINE).read_text(encoding="utf-8")))
        for row in current["quarantined"] + current["released"]:
            _tests, module, _case, name = row["test"].split(".")
            source = (stability.ROOT / "tests" / f"{module}.py").read_text(encoding="utf-8")
            self.assertIn(f"def {name}(", source)

    def test_an_entry_needs_its_issue_cause_and_exact_identity(self) -> None:
        self.assertEqual(self.load(payload([entry()])), {A: 7})
        for row in (entry(issue=0), entry(issue=True), entry(cause=" "), entry(test="tests.test_a"), "x"):
            with self.subTest(row=row), self.assertRaises(ValueError):
                self.load(payload([row]))
        with self.assertRaises(ValueError):
            self.load(payload([entry(), entry()]))

    def test_leaving_requires_a_proof_under_load(self) -> None:
        before = json.dumps(payload([entry()]))
        with self.assertRaisesRegex(ValueError, "left without proof"):
            self.load(payload(), base=before)
        for proof in (None, {**PROOF, "runs": 19}, {**PROOF, "failures": 1}, {**PROOF, "load": 0}):
            with self.subTest(proof=proof), self.assertRaises(ValueError):
                self.load(payload(released=[entry(proof=proof)]), base=before)
        self.assertEqual(self.load(payload(released=[entry(proof=PROOF)]), base=before), {})

    def test_a_critical_test_is_never_quarantined(self) -> None:
        with self.assertRaisesRegex(ValueError, "critical"):
            self.load(payload([entry()]), critical=[A])


class ExecutionTests(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        (self.root / "tests").mkdir()
        (self.root / "tests" / "__init__.py").write_text("", encoding="utf-8")
        (self.root / "tests" / "test_a.py").write_text(textwrap.dedent("""\
            import unittest
            class Case(unittest.TestCase):
                def test_one(self): pass
                def test_two(self): self.fail("x")
                def test_skip(self): self.skipTest("x")
            """), encoding="utf-8")

    def test_a_rerun_is_a_real_execution_and_a_skip_is_not_a_pass(self) -> None:
        self.assertTrue(stability.run_alone(A, self.root))
        for test in (B, "tests.test_a.Case.test_skip", "tests.test_a.Case.test_gone"):
            with self.subTest(test):
                self.assertFalse(stability.run_alone(test, self.root))

    def test_the_proof_counts_real_failures_under_load(self) -> None:
        proof = stability.prove(B, self.root, 2, 2)
        self.assertEqual((proof["runs"], proof["failures"]), (2, 2))
        self.assertGreater(proof["load"], os.cpu_count() or 1)
        self.assertFalse(stability.proven({**proof, "runs": 20}))

    def test_the_summary_shows_failures_and_the_whole_quarantine(self) -> None:
        summary = self.root / "summary.md"
        report = stability.review([A], {A: 7, B: 8}, lambda _test: True)
        with patch.dict(os.environ, {"GITHUB_STEP_SUMMARY": str(summary)}), redirect_stdout(io.StringIO()) as log:
            stability.announce(report, {A: 7, B: 8})
        text = summary.read_text(encoding="utf-8")
        self.assertIn(f"`{A}` : UNSTABLE_KNOWN, #7", text)
        self.assertIn(f"En quarantaine : `{B}` (#8)", text)
        self.assertIn("::warning title=Test UNSTABLE_KNOWN::", log.getvalue())


if __name__ == "__main__":
    unittest.main()

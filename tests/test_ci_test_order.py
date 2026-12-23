"""At-risk tests run first, and a red certificate stops there (#590, 10/n)."""
from __future__ import annotations

import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from tools.atlas_doctor_lib import ci_test_order as order
from tools.atlas_full_suite_proof import ProofResult, ids

ROOT = Path(__file__).resolve().parents[1]


class AtRiskTests(unittest.TestCase):
    MODULES = ("tests.test_cheap", "tests.test_costly", "tests.test_flaky", "tests.test_never", "tests.test_touched")

    def root(self, history=None, seconds=None) -> Path:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        audits = root / "docs/audits/tests"
        (audits / "registry").mkdir(parents=True)
        if history is not None:
            (audits / "ci-history.json").write_text(json.dumps({"tests": history}), encoding="utf-8")
        (audits / "registry/a.json").write_text(json.dumps({
            "schema_version": 1, "kind": "test_registry", "module": "a", "tests": {}, "files": [],
            "test_files": {name: {"seconds": cost, "executes": []} for name, cost in (seconds or {}).items()},
        }), encoding="utf-8")
        return root

    def test_changed_tests_then_the_most_failures_per_second_within_the_budget(self) -> None:
        root = self.root({"tests.test_cheap.A.test_a": {"runs": 2, "code": 2},
                          "tests.test_costly.A.test_a": {"runs": 9, "mixed": 9},
                          "tests.test_flaky.A.test_a": {"runs": 50, "flaky": 40, "incident": 10},
                          "tests.test_not_selected.A.test_a": {"runs": 9, "code": 9}},
                         {"tests.test_cheap": 1, "tests.test_costly": 80, "tests.test_flaky": 1})
        first = order.at_risk(root, self.MODULES, ["app/x.py", "tests/test_touched.py", "tests/test_gone.py"], budget=60)
        self.assertEqual((first["changed"], first["failed_before"], first["history"]),
                         (["tests.test_touched"], ["tests.test_cheap"], "READ"))
        wide = order.at_risk(root, self.MODULES, [], budget=90)
        self.assertEqual(wide["failed_before"], ["tests.test_cheap", "tests.test_costly"])

    def test_without_history_only_changed_tests_move_and_the_report_says_so(self) -> None:
        first = order.at_risk(self.root(), self.MODULES, ["tests/test_touched.py"])
        self.assertEqual((first["changed"], first["failed_before"], first["history"]),
                         (["tests.test_touched"], [], "UNAVAILABLE"))
        self.assertIn("FileNotFoundError", first["reason"])

    def test_a_test_that_depends_on_the_order_keeps_its_place(self) -> None:
        name = next(iter(order.ORDER_SENSITIVE))
        root = self.root({name + ".A.test_a": {"runs": 9, "code": 9}}, {name: 1})
        first = order.at_risk(root, [name], [name.replace(".", "/") + ".py"])
        self.assertEqual((first["changed"], first["failed_before"]), ([], []))
        self.assertTrue(all((ROOT / (name.replace(".", "/") + ".py")).is_file() for name in order.ORDER_SENSITIVE))

    def test_the_real_history_and_costs_are_read_within_the_budget(self) -> None:
        modules = ["tests." + path.stem for path in (ROOT / "tests").glob("test_*.py")]
        first = order.at_risk(ROOT, modules, [])
        self.assertEqual(first["history"], "READ", first["reason"])
        self.assertGreater(len(first["failed_before"]), 10)
        self.assertLessEqual(first["seconds"], order.AT_RISK_SECONDS)


class RunOrderedTests(unittest.TestCase):
    FIRST = {"changed": ["b"], "failed_before": ["c"], "seconds": 1.0, "history": "READ", "reason": ""}

    def execute(self, failing=(), quarantined=(), first=None):
        ran: list[str] = []

        def check(case):
            ran.append(case.label)
            if case.label in failing:
                case.fail("wanted")

        suites = {}
        for label in "abcd":
            case = type("Case" + label, (unittest.TestCase,), {"test_it": check, "label": label})
            suites[label] = unittest.defaultTestLoader.loadTestsFromTestCase(case)
        self.names = {label: ids(suites[label])[0] for label in suites}
        with redirect_stdout(io.StringIO()) as out, redirect_stderr(io.StringIO()):
            result, stopped = order.run_ordered(
                suites, first or self.FIRST, {self.names[label] for label in quarantined}, ProofResult)
        return ran, result, stopped, out.getvalue()

    def test_a_green_run_executes_every_module_once_at_risk_first(self) -> None:
        ran, result, stopped, _ = self.execute()
        self.assertEqual((ran, result.testsRun, stopped), (["b", "c", "a", "d"], 4, False))

    def test_an_at_risk_failure_shows_all_of_them_then_stops(self) -> None:
        ran, result, stopped, out = self.execute(failing="bc")
        self.assertEqual((ran, stopped, len(result.failures)), (["b", "c"], True, 2))
        self.assertIn("2 other modules NOT_RUN", out)

    def test_a_failure_elsewhere_does_not_hide_the_following_ones(self) -> None:
        ran, result, stopped, _ = self.execute(failing="ad")
        self.assertEqual((ran, stopped, len(result.failures)), (["b", "c", "a", "d"], False, 2))

    def test_a_quarantined_test_never_stops_the_run(self) -> None:
        self.assertEqual(self.execute(failing="b", quarantined="b")[0], ["b", "c", "a", "d"])
        self.assertEqual(self.execute(failing="bc", quarantined="b")[0], ["b", "c"])


class CertificateTests(unittest.TestCase):
    def test_a_stopped_certificate_is_blocked_even_if_every_executed_test_is_tolerated(self) -> None:
        from tests.test_ci_domain_certification import B, H  # Same synthetic identities.
        import sys
        import types
        from tools import ci_domain_certification as domain
        from tools.test_audit import stability

        modules, ran = {}, []
        for label in ("one", "two"):
            module = types.ModuleType("tests.test_order_mock_" + label)
            case = type("Fixture", (unittest.TestCase,), {"test_it": lambda self, label=label: ran.append(label)})
            case.__module__ = module.__name__
            module.Fixture = case
            modules[module.__name__] = module
        package = types.ModuleType("tests")
        package.__path__ = []
        for name, module in modules.items():
            setattr(package, name.partition(".")[2], module)
        policy = json.dumps({"schema_version": 1, "groups": {
            "CI_INTEGRITY": {"modules": ["tests.x"]},
            **{name: {"runner": "unittest_modules", "critical": True, "modules": [next(iter(modules))]}
               for names in domain.BASELINE_GROUPS.values() for name in names}}})

        def git(*args):
            if args == ("rev-parse", "HEAD"):
                return H
            if args[0] == "ls-tree":
                return ""
            return 'TESTS = ("doctor_ci_orchestrator",)' if args[1].endswith("ci_tooling_scope.py") else policy

        plan = {"status": "READY_TO_EXECUTE", "candidate_sha": H, "base_sha": B, "domains": ["craft"],
                "deleted_paths": [], "unknown_paths": [], "changed_paths": ["app/pages/craft_page.py"]}
        original = order.run_ordered
        for stop, status in ((False, "PASS_DOMAIN_TESTS_NOT_PHASE_CERTIFIED"), (True, "BLOCKED")):
            with self.subTest(stop=stop), patch.dict(sys.modules, {"tests": package, **modules}), \
                 patch.object(domain, "registry_candidates", return_value={"status": "READ", "reason": "", "costs": {}}), \
                 patch.object(domain, "tests_views", return_value=[]), \
                 patch.object(stability, "load", return_value={}), \
                 patch.object(domain, "_git", side_effect=git), \
                 patch.object(domain, "_module_sources", return_value=list(modules)), \
                 patch.object(domain, "run_ordered", side_effect=lambda *a, _s=stop: (original(*a)[0], _s)), \
                 redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                evidence = domain.execute_domain_tests(plan, root=ROOT, base_sha=B)
            self.assertEqual((evidence["status"], evidence["stopped_after_at_risk"], evidence["tests_run"]),
                             (status, stop, 2))
        self.assertEqual(sorted(ran), ["one", "one", "two", "two"])


if __name__ == "__main__":
    unittest.main()

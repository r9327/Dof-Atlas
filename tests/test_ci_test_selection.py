"""What a PR certificate runs, given Doctor's verdict on every test module."""
from __future__ import annotations

import json
import re
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import patch

from tools import ci_domain_certification as certification
from tools.atlas_doctor_lib import ci_orchestrator

from tools.atlas_doctor_lib.ci_test_selection import (
    JOB_ENTRYPOINTS, select_test_modules, unreached_jobs,
)
from tools.atlas_doctor_lib.ci_orchestrator import select_workflows

ROOT = Path(__file__).resolve().parents[1]
HEAD = "a" * 40


def impact(status="CONFIRMED", head=HEAD, entrypoints=None, **verdicts):
    rows = {f"tests.test_{name}": {"verdict": verdict, "reason": "r", "direct": True}
            for name, verdict in verdicts.items()}
    return {"status": status, "reasons": [], "candidate_sha": head,
            "tests": rows, "entrypoints": entrypoints or {}}


def modules(*names):
    return {f"tests.test_{name}" for name in names}


class TestSelectionTests(unittest.TestCase):
    def select(self, report, *, mandatory=("base",), domain=("hit", "far", "scan")):
        return select_test_modules(
            mandatory=modules(*mandatory), domain=modules(*domain),
            impact=report, candidate_sha=HEAD)

    def test_only_a_proven_unreached_domain_test_is_left_out(self):
        chosen = self.select(impact(
            base="NOT_REACHED", hit="IMPACTED", far="NOT_REACHED", scan="UNDECIDABLE"))
        self.assertEqual(chosen["mode"], "IMPACT")
        self.assertEqual(set(chosen["modules"]), modules("base", "hit", "scan"))
        self.assertEqual(chosen["left_out"], sorted(modules("far")))

    def test_a_module_the_engine_does_not_know_is_kept(self):
        chosen = self.select(impact(hit="NOT_REACHED"))
        self.assertEqual(set(chosen["modules"]), modules("base", "far", "scan"))

    def test_any_doubt_keeps_the_broad_selection(self):
        everything = modules("base", "hit", "far", "scan")
        far = {"far": "NOT_REACHED"}
        for report in (None, {}, impact(status="UNCERTAIN", **far),
                       impact(head="b" * 40, **far), {"status": "CONFIRMED"}):
            with self.subTest(report=report):
                chosen = self.select(report)
                self.assertEqual(chosen["mode"], "BROAD")
                self.assertEqual(set(chosen["modules"]), everything)
                self.assertEqual(chosen["left_out"], [])
                self.assertTrue(chosen["reasons"])

    def test_impacted_tests_of_other_domains_are_reported_not_hidden(self):
        chosen = self.select(impact(elsewhere="IMPACTED", hit="IMPACTED"))
        self.assertEqual(chosen["impacted_outside_domains"], sorted(modules("elsewhere")))
        self.assertNotIn("tests.test_elsewhere", chosen["modules"])


class JobSelectionTests(unittest.TestCase):
    def reached(self, verdict, status="CONFIRMED"):
        entries = {path: "NOT_REACHED" for paths in JOB_ENTRYPOINTS.values() for path in paths}
        entries["tools/atlas_doctor_lib/doctor_ui_qt.py"] = verdict
        return unreached_jobs(impact(status=status, entrypoints=entries), candidate_sha=HEAD)

    def test_a_job_is_unreached_only_when_every_entrypoint_is(self):
        self.assertIn("doctor-ui", self.reached("NOT_REACHED"))
        for verdict in ("IMPACTED", "UNDECIDABLE"):
            self.assertNotIn("doctor-ui", self.reached(verdict))

    def test_uncertain_or_incomplete_reports_free_no_job(self):
        self.assertEqual(self.reached("NOT_REACHED", status="UNCERTAIN"), frozenset())
        self.assertEqual(unreached_jobs(None, candidate_sha=HEAD), frozenset())
        self.assertEqual(unreached_jobs(impact(), candidate_sha=HEAD), frozenset())

    def test_entrypoints_match_what_each_workflow_really_runs(self):
        # The stdlib planning job of Doctor UI tests the planner, not the product.
        planner = {"tests/test_doctor_ui.py", "tests/test_doctor_ui_ci.py"}
        for job, declared in JOB_ENTRYPOINTS.items():
            text = (ROOT / f".github/workflows/{job}.yml").read_text(encoding="utf-8")
            found = {f"tests/{name}.py" for name in re.findall(r"\btest_\w+", text)
                     if (ROOT / f"tests/{name}.py").is_file()}
            found |= {name.replace(".", "/") + ".py" for name in
                      re.findall(r"-m (tools\.atlas_json_\w+)", text)}
            with self.subTest(job=job):
                self.assertEqual(found - planner, set(declared) - {
                    "tools/atlas_doctor_lib/doctor_ui_qt.py"})
                for path in declared:
                    self.assertTrue((ROOT / path).is_file(), path)

    def plan(self, paths, *, ui=(), unreached=frozenset({"doctor-ui", "encyclopedia-provider-import"})):
        domain = certification.plan_domains(
            base_sha="b" * 40, candidate_sha=HEAD, paths=paths)
        return select_workflows(
            paths, event="pull_request", phase_route={"route": "FULL"},
            ui_plan={"status": "UI_REQUIRED" if ui else "NOT_APPLICABLE",
                     "selected_scenarios": list(ui)},
            tooling_scope=False, domain_plan=domain, unreached=unreached)["workflows"]

    def test_the_plan_leaves_out_an_unreached_job_and_says_why(self):
        paths = ["app/pages/craft_page.py", "app/quest_catalog.py"]
        before = self.plan(paths, ui=["guides-success"], unreached=frozenset())
        after = self.plan(paths, ui=["guides-success"])
        for job in ("doctor-ui", "encyclopedia-provider-import"):
            self.assertTrue(before[job]["selected"])
            self.assertFalse(after[job]["selected"])
            self.assertIn("PROVEN_UNREACHED", after[job]["reasons"][0])
        untouched = set(before) - {"doctor-ui", "encyclopedia-provider-import"}
        self.assertEqual({n: before[n] for n in untouched}, {n: after[n] for n in untouched})

    def test_a_change_of_the_job_itself_always_runs_it(self):
        craft = "app/pages/craft_page.py"
        self.assertTrue(self.plan([craft], ui=["validator-smoke"])["doctor-ui"]["selected"])
        workflow = ".github/workflows/encyclopedia-provider-import.yml"
        paths = ["app/quest_catalog.py", workflow]
        self.assertTrue(self.plan(paths)["encyclopedia-provider-import"]["selected"])

    def test_the_plan_only_analyses_jobs_it_could_leave_out(self):
        asked = []

        def engine(root, *, base_ref, entrypoints, tests):
            asked.append((list(entrypoints), tests))
            return impact(entrypoints={path: "NOT_REACHED" for path in entrypoints})

        ready = {"status": "READY_TO_EXECUTE"}
        with patch.object(ci_orchestrator, "tests_view", side_effect=engine):
            for event, domain, workflows in (
                ("pull_request", ready, {"doctor-ui": {"selected": False}}),
                ("push", ready, {"doctor-ui": {"selected": True}}),
                ("pull_request", {"status": "BLOCKED"}, {"doctor-ui": {"selected": True}}),
            ):
                self.assertIsNone(ci_orchestrator.job_impact(
                    ROOT, "b" * 40, event=event, domain_plan=domain, workflows=workflows))
            self.assertEqual(asked, [])
            ci_orchestrator.job_impact(
                ROOT, "b" * 40, event="pull_request", domain_plan=ready,
                workflows={"encyclopedia-provider-import": {"selected": True}})
        self.assertEqual(asked, [(list(JOB_ENTRYPOINTS["encyclopedia-provider-import"]), False)])

    def test_removals_and_unknown_owners_ignore_the_engine(self):
        for paths, deleted in ((["app/a_new_area.py"], []),
                               (["app/quest_catalog.py"], ["app/quest_old.py"])):
            chosen = select_workflows(
                paths, event="pull_request", phase_route={"route": "FULL"}, deleted=deleted,
                ui_plan={"status": "REVIEW_REQUIRED", "selected_scenarios": []},
                tooling_scope=False, unreached=frozenset({"doctor-ui"}),
                domain_plan=certification.plan_domains(
                    base_sha="b" * 40, candidate_sha=HEAD, paths=paths + deleted, deleted=deleted))
            self.assertTrue(chosen["workflows"]["doctor-ui"]["selected"])


class DomainRunnerTests(unittest.TestCase):
    """The certificate really runs the selection, on a synthetic tests package."""

    def run_certificate(self, report):
        ran = []
        package = types.ModuleType("tests")
        package.__path__ = []
        loaded = {"tests": package}
        for name in ("floor", "near", "far"):
            module = types.ModuleType(f"tests.test_{name}")
            case = type("Case", (unittest.TestCase,), {
                "test_it": lambda self, name=name: ran.append(name)})
            case.__module__ = module.__name__
            module.Case = case
            setattr(package, f"test_{name}", module)
            loaded[module.__name__] = module
        group = {"runner": "unittest_modules", "critical": True, "modules": ["tests.test_floor"]}
        policy = json.dumps({"schema_version": 1, "groups": {
            name: group for name in ("CI_INTEGRITY", "ASYNC_LIFECYCLE", "RESOURCE_BUDGETS")}})
        base = "b" * 40
        answers = {
            ("rev-parse", "HEAD"): HEAD,
            ("show", f"{base}:tools/atlas_integrity_policy.json"): policy,
            ("show", f"{base}:tools/atlas_doctor_lib/ci_tooling_scope.py"):
                'TESTS = ("doctor_ci_orchestrator",)',
        }
        plan = certification.plan_domains(
            base_sha=base, candidate_sha=HEAD, paths=["app/craft_preload.py"])
        with patch.dict(sys.modules, loaded), \
                patch.object(certification, "_git", side_effect=lambda *args: answers[args]), \
                patch.object(certification, "tests_view", return_value=report), \
                patch.object(certification, "_module_sources",
                             return_value=["tests.test_near", "tests.test_far"]):
            evidence = certification.execute_domain_tests(plan, root=ROOT, base_sha=base)
        return ran, evidence

    def test_unreached_domain_tests_are_not_run_and_the_evidence_says_so(self):
        ran, evidence = self.run_certificate(impact(
            floor="NOT_REACHED", near="IMPACTED", far="NOT_REACHED"))
        self.assertEqual(sorted(ran), ["floor", "near"])
        self.assertEqual(evidence["selection"]["mode"], "IMPACT")
        self.assertEqual(evidence["selection"]["left_out"], ["tests.test_far"])
        self.assertEqual(evidence["status"], "PASS_DOMAIN_TESTS_NOT_PHASE_CERTIFIED")

    def test_an_uncertain_engine_runs_everything(self):
        ran, evidence = self.run_certificate(impact(status="UNCERTAIN", far="NOT_REACHED"))
        self.assertEqual(sorted(ran), ["far", "floor", "near"])
        self.assertEqual(evidence["selection"]["mode"], "BROAD")


if __name__ == "__main__":
    unittest.main()

"""What a PR certificate runs, given Doctor's verdict on every test module."""
from __future__ import annotations

import json
import re
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

from tools import ci_domain_certification as certification
from tools.atlas_doctor_lib import ci_orchestrator

from tools.atlas_doctor_lib.ci_proof_reuse import environment
from tools.atlas_doctor_lib.ci_test_selection import (
    CONTRACTS, JOB_ENTRYPOINTS, registry_additions, registry_candidates, select_test_modules, unreached_jobs,
)
from tools.atlas_doctor_lib.ci_orchestrator import select_workflows
from tools.test_audit import registry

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


class RegistrySelectionTests(unittest.TestCase):
    """The registry adds measured tests of other domains and can never remove one."""

    def candidates(self, files, selected=frozenset(), changed=("app/a.py",), absent=()):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "tests").mkdir()
            for name in files.keys() - set(absent):
                (root / f"tests/test_{name}.py").touch()
            rows = {f"tests.test_{name}": {"module": "craft", "seconds": cost, "executes": paths}
                    for name, (cost, paths) in files.items()}
            registry.write({"tests": {}, "test_files": rows}, root / "docs/audits/tests/registry")
            return registry_candidates(root, list(changed), modules(*selected))

    def test_only_unselected_existing_modules_that_ran_a_changed_file(self):
        found = self.candidates({
            "ran": (1.5, ["app/a.py", "app/b.py"]), "other": (1.0, ["app/b.py"]),
            "chosen": (1.0, ["app/a.py"]), "gone": (1.0, ["app/a.py"])},
            selected=("chosen",), absent=("gone",))
        self.assertEqual(found, {"status": "READ", "reason": "", "costs": {"tests.test_ran": 1.5}})

    def test_an_absent_or_unreadable_registry_changes_nothing_and_says_so(self):
        for broken in (None, "{", "[]", '{"kind": "test_registry", "schema_version": 2}',
                       '{"kind": "test_registry", "schema_version": 1}',
                       '{"kind": "test_registry", "schema_version": 1, "module": "m", "tests": {},'
                       ' "test_files": {"tests.test_x": {"executes": ["app/a.py"]}}}'):
            with self.subTest(broken=broken), tempfile.TemporaryDirectory() as folder:
                root = Path(folder)
                if broken is not None:
                    path = root / "docs/audits/tests/registry/craft.json"
                    path.parent.mkdir(parents=True)
                    path.write_text(broken, encoding="utf-8")
                found = registry_candidates(root, ["app/a.py"], set())
                self.assertEqual((found["status"], found["costs"]), ("UNAVAILABLE", {}))
                self.assertTrue(found["reason"])

    def add(self, costs, report, **options):
        found = {"status": "READ", "reason": "", "costs": {f"tests.test_{n}": c for n, c in costs.items()}}
        return registry_additions(found, report, candidate_sha=HEAD, **options)

    def test_only_a_proof_of_the_engine_discards_a_candidate(self):
        costs = {"hit": 1.0, "far": 1.0, "scan": 1.0, "unknown": 1.0}
        verdicts = {"hit": "IMPACTED", "far": "NOT_REACHED", "scan": "UNDECIDABLE"}
        extra = self.add(costs, impact(**verdicts))
        self.assertEqual(set(extra["added"]), modules("hit", "scan", "unknown"))
        self.assertEqual(extra["unreached"], ["tests.test_far"])
        for doubt in (None, impact(status="UNCERTAIN", **verdicts), impact(head="d" * 40, **verdicts)):
            with self.subTest(doubt=doubt):
                self.assertEqual(set(self.add(costs, doubt)["added"]), modules(*costs))

    def test_the_cheapest_run_first_and_the_others_are_listed(self):
        extra = self.add({"big": 50.0, "small": 2.0, "mid": 20.0, "exact": 38.0}, None)
        self.assertEqual(extra["added"], {"tests.test_small": 2.0, "tests.test_mid": 20.0,
                                          "tests.test_exact": 38.0})
        self.assertEqual(extra["over_budget"], {"tests.test_big": 50.0})
        self.assertEqual(extra["budget_seconds"], 60.0)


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
            shared = job in CONTRACTS
            text = (ROOT / f".github/workflows/{'contracts' if shared else job}.yml").read_text(encoding="utf-8")
            if shared:  # Only this contract's own job.
                text = re.split(r"(?m)^  [\w-]+:\n", text.split(f"    name: {CONTRACTS[job]}\n", 1)[1])[0]
            found = {f"tests/{name}.py" for name in re.findall(r"\btest_\w+", text)
                     if (ROOT / f"tests/{name}.py").is_file()}
            found |= {name.replace(".", "/") + ".py" for name in
                      re.findall(r"-m (tools\.atlas_json_\w+)", text)}
            with self.subTest(job=job):
                self.assertEqual(found - planner, set(declared) - {
                    "tools/atlas_doctor_lib/doctor_ui_qt.py"})
                for path in declared:
                    self.assertTrue((ROOT / path).is_file(), path)

    def plan(self, paths, *, ui=(), unreached=frozenset({"doctor-ui", "encyclopedia-provider-import"}),
             reused=frozenset()):
        domain = certification.plan_domains(
            base_sha="b" * 40, candidate_sha=HEAD, paths=paths)
        return select_workflows(
            paths, event="pull_request", phase_route={"route": "FULL"},
            ui_plan={"status": "UI_REQUIRED" if ui else "NOT_APPLICABLE",
                     "selected_scenarios": list(ui)},
            tooling_scope=False, domain_plan=domain, unreached=unreached,
            reused=reused)["workflows"]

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

    def test_the_plan_reuses_a_job_already_green_on_this_pr(self):
        chosen = self.plan(["app/quest_catalog.py"], ui=["guides-success"],
                           unreached=frozenset(), reused=frozenset({"doctor-ui"}))
        self.assertFalse(chosen["doctor-ui"]["selected"])
        self.assertIn("PROVEN_REUSED", chosen["doctor-ui"]["reasons"][0])
        self.assertTrue(chosen["encyclopedia-provider-import"]["selected"])

    def test_a_change_of_the_job_itself_always_runs_it(self):
        craft = "app/pages/craft_page.py"
        self.assertTrue(self.plan([craft], ui=["validator-smoke"])["doctor-ui"]["selected"])
        workflow = ".github/workflows/contracts.yml"
        paths = ["app/quest_catalog.py", workflow]
        self.assertTrue(self.plan(paths)["encyclopedia-provider-import"]["selected"])

    def test_the_plan_only_analyses_jobs_it_could_leave_out(self):
        asked = []

        def engine(root, *, base_refs, entrypoints, tests):
            asked.append((list(base_refs), list(entrypoints), tests))
            return [impact(entrypoints={path: "NOT_REACHED" for path in entrypoints})
                    for _ in base_refs]

        ready = {"status": "READY_TO_EXECUTE"}
        with patch.object(ci_orchestrator, "tests_views", side_effect=engine):
            for event, domain, workflows in (
                ("pull_request", ready, {"doctor-ui": {"selected": False}}),
                ("push", ready, {"doctor-ui": {"selected": True}}),
                ("pull_request", {"status": "BLOCKED"}, {"doctor-ui": {"selected": True}}),
            ):
                self.assertEqual(ci_orchestrator.job_impact(
                    ROOT, "b" * 40, event=event, domain_plan=domain, workflows=workflows),
                    (None, None))
            self.assertEqual(asked, [])
            proof = {"status": "FOUND", "identical_tree": False, "proven_sha": "c" * 40}
            for jobs in ([], ["doctor-ui"], ["encyclopedia-provider-import"]):
                ci_orchestrator.job_impact(
                    ROOT, "b" * 40, event="pull_request", domain_plan=ready,
                    workflows={"encyclopedia-provider-import": {"selected": True}},
                    proof={**proof, "jobs": jobs})
        starts = list(JOB_ENTRYPOINTS["encyclopedia-provider-import"])
        self.assertEqual(asked, [(["b" * 40], starts, False), (["b" * 40], starts, False),
                                 (["b" * 40, "c" * 40], starts, False)])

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

    def run_certificate(self, report, proof=None, since=None, measured=None, outcome=None):
        ran, self.asked = [], []

        def engine(root, *, base_refs, candidate):
            self.asked.append(list(base_refs))
            return [report, since][:len(base_refs)]

        package = types.ModuleType("tests")
        package.__path__ = []
        loaded = {"tests": package}
        for name in ("floor", "near", "far", "craft"):
            module = types.ModuleType(f"tests.test_{name}")
            case = type("Case", (unittest.TestCase,), {
                "test_it": lambda self, name=name: (
                    ran.append(name), outcome and name == "craft" and outcome(self))})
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
            ("ls-tree", "--name-only", base, "--", "tools/test_audit/quarantine.json"): "",
        }
        plan = certification.plan_domains(
            base_sha=base, candidate_sha=HEAD, paths=["app/craft_preload.py"])
        with patch.dict(sys.modules, loaded), \
                patch.object(certification, "_git", side_effect=lambda *args: answers[args]), \
                patch.object(certification, "tests_views", side_effect=engine), \
                patch.object(certification, "registry_candidates", return_value={
                    "status": "READ", "reason": "", "costs": measured or {}}), \
                patch.object(certification, "_module_sources",
                             return_value=["tests.test_near", "tests.test_far"]):
            evidence = certification.execute_domain_tests(
                plan, root=ROOT, base_sha=base, proof=proof)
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

    def test_a_measured_test_of_another_domain_really_runs_and_can_block(self):
        report = impact(floor="IMPACTED", near="IMPACTED", far="IMPACTED", craft="IMPACTED")
        measured = {"tests.test_craft": 2.0}
        ran, evidence = self.run_certificate(report, measured=measured)
        self.assertEqual(sorted(ran), ["craft", "far", "floor", "near"])
        self.assertEqual(evidence["test_registry"]["added"], measured)
        self.assertIn("tests.test_craft", evidence["required_modules"])
        self.assertEqual(evidence["status"], "PASS_DOMAIN_TESTS_NOT_PHASE_CERTIFIED")
        with patch("tools.test_audit.stability.review.__defaults__", (lambda _test: False,)):
            _ran, evidence = self.run_certificate(
                report, measured=measured, outcome=lambda case: case.fail("broken"))
        self.assertEqual(evidence["status"], "BLOCKED")

    def test_a_skip_is_tolerated_only_from_the_registry_and_never_counted_as_passed(self):
        def skip(case):
            case.skipTest("Windows only")

        report = impact(floor="IMPACTED", near="IMPACTED", far="IMPACTED", craft="IMPACTED")
        _ran, evidence = self.run_certificate(report, measured={"tests.test_craft": 2.0}, outcome=skip)
        self.assertEqual(evidence["skipped_registry_tests"], ["tests.test_craft.Case.test_it"])
        self.assertNotIn("tests.test_craft.Case.test_it", evidence["successful_test_ids"])
        self.assertEqual(evidence["status"], "PASS_DOMAIN_TESTS_NOT_PHASE_CERTIFIED")

    def test_a_candidate_proven_out_of_reach_is_not_run(self):
        report = impact(floor="IMPACTED", near="IMPACTED", far="IMPACTED", craft="NOT_REACHED")
        ran, evidence = self.run_certificate(report, measured={"tests.test_craft": 2.0})
        self.assertNotIn("craft", ran)
        self.assertEqual(evidence["test_registry"]["unreached"], ["tests.test_craft"])

    def proof(self, **changes):
        origin = {"proven_sha": "c" * 40, "run_id": 7, "proven_at": "2026-12-22T10:00:00Z"}
        return {"status": "FOUND", "candidate_sha": HEAD, "proven_sha": "c" * 40,
                "identical_tree": False, "environment": environment(), "jobs": [],
                "modules": {f"tests.test_{n}": origin for n in ("floor", "near", "far")},
                **changes}

    def test_a_module_green_on_this_pr_and_unreached_since_is_not_run_again(self):
        near = impact(floor="NOT_REACHED", near="IMPACTED", far="IMPACTED")
        since = {**impact(floor="NOT_REACHED", near="NOT_REACHED", far="IMPACTED"),
                 "base_sha": "c" * 40}
        ran, evidence = self.run_certificate(near, self.proof(), since)
        self.assertEqual(self.asked, [["b" * 40, "c" * 40]])
        self.assertEqual(sorted(ran), ["far", "floor"])
        self.assertEqual(evidence["required_modules"], ["tests.test_far", "tests.test_floor"])
        self.assertEqual(evidence["reused_modules"]["tests.test_near"]["proven_sha"], "c" * 40)
        self.assertEqual(evidence["tests_run"], 2)
        self.assertEqual(evidence["environment"], environment())
        self.assertEqual(evidence["status"], "PASS_DOMAIN_TESTS_NOT_PHASE_CERTIFIED")

    def test_an_identical_tree_still_runs_the_critical_groups(self):
        ran, evidence = self.run_certificate(
            impact(floor="IMPACTED", near="IMPACTED", far="IMPACTED"),
            self.proof(identical_tree=True))
        self.assertEqual((ran, self.asked), (["floor"], [["b" * 40]]))
        self.assertEqual(set(evidence["reused_modules"]), {"tests.test_near", "tests.test_far"})

    def test_a_refused_proof_runs_everything_and_says_why(self):
        report = impact(floor="IMPACTED", near="IMPACTED", far="IMPACTED")
        for proof in (None, self.proof(status="NONE", reason="ARTIFACT_MISSING")):
            ran, evidence = self.run_certificate(report, proof)
            self.assertEqual(sorted(ran), ["far", "floor", "near"])
            self.assertEqual(evidence["reused_modules"], {})
            self.assertTrue(evidence["reuse_reason"])


class WorkflowWiringTests(unittest.TestCase):
    TEXT = (ROOT / ".github/workflows/phase-certification.yml").read_text(encoding="utf-8")

    def test_both_deciding_jobs_look_for_the_proof_without_requiring_it(self):
        steps = [part.split("\n      - ")[0] for part in
                 self.TEXT.split("- name: Look for the previous green proof of this PR")[1:]]
        self.assertEqual(len(steps), 2)
        for step in steps:
            self.assertIn("if: github.event_name == 'pull_request'", step)
            self.assertIn("continue-on-error: true", step)
            self.assertIn("python -m tools.ci_pr_proof", step)
            self.assertIn("HEAD_BRANCH: ${{ github.event.pull_request.head.ref }}", step)
            self.assertNotIn("${{ github.event.pull_request.head.ref }}", step.split("run: |")[1])

    def test_the_plan_reads_the_proof_the_first_step_wrote(self):
        for name in ("previous_proof.json", "plan.json"):
            self.assertIn("--output artifacts/doctor_ci/" + name, self.TEXT)
        previous = {"status": "FOUND", "candidate_sha": HEAD}
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder) / "plan.json"
            output.with_name("previous_proof.json").write_text(json.dumps(previous))
            args = types.SimpleNamespace(base_ref="b" * 40, expected_sha=HEAD, json=True,
                                         event="pull_request", output=output, github_output=None)
            plan = {"phase": True, "workflows": {}, "benchmark_first": False, "outputs": {}}
            with patch.object(ci_orchestrator, "plan_ci", return_value=plan) as planned:
                ci_orchestrator.command_ci(ROOT, args)
        self.assertEqual(planned.call_args.kwargs["proof"], previous)

    def test_the_token_is_never_given_to_the_step_running_the_tests(self):
        step = self.TEXT.split("- name: Run independently required domain certification")[1]
        step = step.split("\n      - ")[0]
        self.assertIn("--proof", step)
        self.assertNotIn("TOKEN", step)


if __name__ == "__main__":
    unittest.main()

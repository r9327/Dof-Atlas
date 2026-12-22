"""What a certificate may take from an earlier green commit of the same PR."""
from __future__ import annotations

import unittest

from tools.atlas_doctor_lib.ci_proof_reuse import environment, reusable_jobs, reusable_modules
from tools.atlas_doctor_lib.ci_test_selection import JOB_ENTRYPOINTS

HEAD, PROVEN = "a" * 40, "b" * 40
ORIGIN = {"proven_sha": PROVEN, "run_id": 7, "proven_at": "2026-12-22T10:00:00Z"}


def proof(**changes):
    return {"status": "FOUND", "candidate_sha": HEAD, "proven_sha": PROVEN,
            "identical_tree": False, "environment": environment(),
            "modules": {f"tests.test_{n}": ORIGIN for n in ("near", "far", "critical", "scan")},
            "jobs": ["doctor-ui", "encyclopedia-provider-import"],
            "ui_scenarios": ["guides-lanyel"], **changes}


def since(status="CONFIRMED", base=PROVEN, entrypoint="NOT_REACHED", changed=("app/a.py",)):
    verdicts = {"near": "IMPACTED", "far": "NOT_REACHED", "critical": "NOT_REACHED",
                "scan": "UNDECIDABLE", "fresh": "NOT_REACHED"}
    return {"status": status, "reasons": ["WHY"], "candidate_sha": HEAD, "base_sha": base,
            "changed_paths": list(changed),
            "tests": {f"tests.test_{n}": {"verdict": v} for n, v in verdicts.items()},
            "entrypoints": {p: entrypoint for paths in JOB_ENTRYPOINTS.values() for p in paths}}


class ModuleReuseTests(unittest.TestCase):
    WANTED = {f"tests.test_{n}" for n in ("near", "far", "critical", "scan", "fresh")}

    def reuse(self, previous, view):
        return reusable_modules(previous, wanted=self.WANTED,
                                always={"tests.test_critical"}, since=view, candidate_sha=HEAD)

    def test_only_green_and_unreached_modules_are_reused(self):
        chosen = self.reuse(proof(), since())
        self.assertEqual(chosen["modules"], {"tests.test_far": ORIGIN})
        self.assertEqual(chosen["proven_sha"], PROVEN)

    def test_an_identical_tree_needs_no_analysis_but_keeps_critical_modules(self):
        chosen = self.reuse(proof(identical_tree=True), None)
        self.assertEqual(set(chosen["modules"]),
                         {f"tests.test_{n}" for n in ("near", "far", "scan")})

    def test_any_doubt_reuses_nothing(self):
        cases = {
            "no proof": (None, since()), "refused": (proof(status="NONE"), since()),
            "other candidate": (proof(candidate_sha="c" * 40), since()),
            "other environment": (proof(environment={"python": "2"}), since()),
            "no environment": (proof(environment=None), since()),
            "no analysis": (proof(), None),
            "uncertain": (proof(), since(status="UNCERTAIN")),
            "analysis of another diff": (proof(), since(base="d" * 40)),
        }
        for name, (previous, view) in cases.items():
            with self.subTest(name):
                chosen = self.reuse(previous, view)
                self.assertEqual(chosen["modules"], {})
                self.assertTrue(chosen["reason"])

    def test_the_environment_names_the_interpreter_and_every_package(self):
        self.assertEqual(set(environment()), {"python", "platform", "image", "packages"})


class JobReuseTests(unittest.TestCase):
    def reuse(self, previous=None, view=None, scenarios=("guides-lanyel",)):
        return reusable_jobs(previous or proof(), since=view, scenarios=scenarios,
                             candidate_sha=HEAD)

    def test_a_green_unreached_job_is_reused(self):
        self.assertEqual(self.reuse(view=since()), {"doctor-ui", "encyclopedia-provider-import"})
        self.assertEqual(self.reuse(proof(identical_tree=True)),
                         {"doctor-ui", "encyclopedia-provider-import"})

    def test_a_reached_uncertain_or_unproven_job_runs(self):
        self.assertEqual(self.reuse(view=since(entrypoint="UNDECIDABLE")), set())
        self.assertEqual(self.reuse(view=since(status="UNCERTAIN")), set())
        self.assertEqual(self.reuse(proof(jobs=[]), since()), set())
        self.assertEqual(self.reuse(proof(status="NONE"), since()), set())

    def test_a_new_ui_scenario_runs_doctor_ui(self):
        self.assertNotIn("doctor-ui", self.reuse(view=since(), scenarios=("guides-lanyel", "home")))

    def test_a_job_whose_workflow_changed_since_runs(self):
        view = since(changed=(".github/workflows/doctor-ui.yml",))
        self.assertNotIn("doctor-ui", self.reuse(view=view))


if __name__ == "__main__":
    unittest.main()

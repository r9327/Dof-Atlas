import contextlib
import io
import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tools import ci_release_request as request
from tools.ci_main_phase_evidence import verify_event

ROOT = Path(__file__).resolve().parents[1]
REPO = "r9327/Dof-Atlas"
SHA = "a" * 40


def run(run_id=10, **changes):
    return {
        "id": run_id, "name": "Phase Certification", "event": "push",
        "head_branch": "main", "head_sha": SHA, "status": "completed",
        "conclusion": "success", "path": ".github/workflows/phase-certification.yml",
        "repository": {"full_name": REPO}, "head_repository": {"full_name": REPO},
        **changes,
    }


class ReleaseRequestTests(unittest.TestCase):
    def build(self, *runs, main_sha=SHA):
        return request.build_event(repository=REPO, source_sha=SHA, main_sha=main_sha,
                                   runs_response={"workflow_runs": list(runs)})

    def test_green_main_is_accepted_by_the_existing_phase_verifier(self):
        event = self.build(run(10, conclusion="failure"), run(12))
        self.assertEqual(verify_event(event, repository=REPO, head_sha=SHA), 12)

    def test_uncertified_main_is_refused_with_the_reason(self):
        for runs, reason in (
            ((), "pas encore de certification"),
            ((run(head_sha="b" * 40),), "pas encore de certification"),
            ((run(event="pull_request"),), "pas encore de certification"),
            ((run(10), run(11, status="in_progress", conclusion=None)), "tourne encore"),
            ((run(10), run(11, conclusion="failure")), "n'est pas verte"),
            ((run(conclusion="cancelled"),), "n'est pas verte"),
        ):
            with self.subTest(reason=reason, runs=len(runs)):
                with self.assertRaisesRegex(ValueError, reason):
                    self.build(*runs)

    def test_main_that_moved_since_the_request_is_refused(self):
        with self.assertRaisesRegex(ValueError, "main a avancé"):
            self.build(run(), main_sha="b" * 40)

    def test_a_run_from_another_repository_is_refused_by_the_verifier(self):
        event = self.build(run(head_repository={"full_name": "fork/Dof-Atlas"}))
        with self.assertRaises(ValueError):
            verify_event(event, repository=REPO, head_sha=SHA)

    def test_command_writes_the_event_or_fails_without_leaving_one(self):
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder) / "event.json"
            arguments = ["--repo", REPO, "--source-sha", SHA, "--output", str(output)]
            for runs, code in (([run()], 0), ([], 2)):
                answers = [{"sha": SHA}, {"workflow_runs": runs}]
                printed = io.StringIO()
                with (patch.object(request, "_get", side_effect=answers),
                      contextlib.redirect_stdout(printed)):
                    self.assertEqual(request.main(arguments), code)
                self.assertEqual(output.is_file(), code == 0)
            self.assertIn("::error::Synchro refusée", printed.getvalue())


class ExeOnlyAtAppSyncTests(unittest.TestCase):
    def setUp(self):
        folder = ROOT / ".github/workflows"
        self.distribution = (folder / "atlas-windows-distribution.yml").read_text(encoding="utf-8")
        self.campaign = (folder / "atlas-doctor-complete-benchmark.yml").read_text(encoding="utf-8")

    def job(self, name):
        return re.search(rf"^  {name}:\n(?:(?:    .*)?\n)+", self.distribution, re.M)[0]

    def test_neither_a_merge_nor_a_pull_request_starts_the_exe(self):
        triggers = self.distribution.split("\npermissions:", 1)[0]
        self.assertEqual(re.findall(r"^  (\w+):", triggers, re.M),
                         ["workflow_call", "workflow_dispatch"])
        self.assertNotIn("github.head_ref", self.distribution)
        self.assertIn("full_candidate: ${{ github.event_name == 'workflow_dispatch' }}", self.campaign)
        self.assertNotIn("full_candidate: true", self.campaign)

    def test_release_order_is_certificate_then_pull_request_then_exe(self):
        classify = self.job("classify-release")
        self.assertLess(classify.index("tools.ci_release_request"),
                        classify.index("tools.ci_main_phase_evidence"))
        self.assertIn("ATLAS_DISTRIBUTION_ENABLED", classify)
        self.assertIn("release_verified == 'true'", self.job("app-pull-request"))
        self.assertIn("needs.app-pull-request.result == 'success'", self.job("windows-bundle"))
        self.assertIn("needs: [classify-release, app-pull-request]", self.job("json-only-release"))

    def test_the_outcome_is_reported_even_when_the_exe_fails(self):
        outcome = self.job("app-pull-request-outcome")
        self.assertIn("if: always() && inputs.publish == true", outcome)
        self.assertIn("needs.windows-bundle.result == 'success'", outcome)

    def test_every_publishing_step_requires_the_request(self):
        for step in ("Publish certified stable release", "Synchronize application-only source and data",
                     "Checkout isolated application repository"):
            with self.subTest(step=step):
                self.assertIn(f"- name: {step}\n        if: inputs.publish == true\n", self.distribution)

    def test_a_release_is_never_cancelled_halfway(self):
        self.assertIn("cancel-in-progress: ${{ inputs.publish != true }}", self.distribution)


if __name__ == "__main__":
    unittest.main()

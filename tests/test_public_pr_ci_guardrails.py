from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import textwrap
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github" / "workflows" / "phase-certification.yml"
POLICY = ROOT / "tools" / "atlas_integrity_policy.json"


class PublicPrCiGuardrailsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.source = WORKFLOW.read_text(encoding="utf-8")
        cls.policy = json.loads(POLICY.read_text(encoding="utf-8"))

    def test_public_pr_runner_stays_github_hosted_and_read_only(self) -> None:
        self.assertIn("pull_request:", self.source)
        self.assertNotIn("pull_request_target:", self.source)
        self.assertIn("runs-on: windows-latest", self.source)
        self.assertNotIn("self-hosted", self.source)
        self.assertRegex(
            self.source,
            r"(?ms)^permissions:\s*\n\s+contents:\s+read\s*$",
        )
        self.assertNotRegex(self.source, r"(?m)^\s+[A-Za-z_-]+:\s*write\s*$")

    def test_public_pr_uses_doctor_fast_as_canonical_merge_gate(self) -> None:
        for token in (
            "tools.atlas_doctor verify",
            "--gate fast",
            '--base-ref "$env:BASE_SHA"',
            "doctor-fast.json",
            "payload.integrity.status",
            "payload.audit.severity.CRITICAL",
            "actions/dependency-review-action@",
            "fail-on-severity: low",
            "pip install --require-hashes --no-deps -r requirements-pyside.txt",
            "git diff --check",
        ):
            with self.subTest(token=token):
                self.assertIn(token, self.source)

        fast_groups = set(self.policy["modes"]["FAST"])
        self.assertEqual(
            fast_groups,
            {
                "META_INTEGRITY",
                "SYNTAX",
                "GENERATED_FILES",
                "ARCHITECTURE",
                "IDENTITY",
                "DIFF_TARGETS",
            },
        )

    def test_ordinary_non_low_pr_catalog_and_domain_or_release_policy(self) -> None:
        for token in (
            "name: Classify Doctor risk",
            "from tools.atlas_integrity import changed_files, classify_risk",
            "name: Materialize Doctor quest catalog",
            "steps.doctor_risk.outputs.risk != 'LOW' && !(",
            "needs.doctor-plan.outputs.phase == 'true'",
            'git lfs pull --include="tools/doduda/doduda.exe"',
            "QuestCatalog.load()",
            "count < 1900",
            "name: Materialize CRITICAL Doctor fixtures",
            "steps.doctor_risk.outputs.risk == 'CRITICAL' && !(",
            "github.event.pull_request.head.repo.full_name == github.repository",
            "data/images/misc/dofus_atlas_logo.png",
        ):
            with self.subTest(token=token):
                self.assertIn(token, self.source)

        classify_index = self.source.index("name: Classify Doctor risk")
        catalog_index = self.source.index("name: Materialize Doctor quest catalog")
        heavy_index = self.source.index("name: Materialize CRITICAL Doctor fixtures")
        doctor_index = self.source.index("name: Run canonical Doctor FAST merge gate")
        self.assertLess(classify_index, catalog_index)
        self.assertLess(catalog_index, heavy_index)
        self.assertLess(heavy_index, doctor_index)
        certification = (ROOT / ".github/workflows/phase-certification.yml").read_text(encoding="utf-8")
        self.assertIn("name: Phase Certification / Domain or Release Validation", certification)
        self.assertIn("Materialize selected domain fixtures", certification)
        self.assertIn("Run independently required domain certification", certification)
        self.assertIn("name: Materialize local Dofus catalog", certification)
        self.assertIn("name: Materialize certification LFS fixtures", certification)
        self.assertIn("tools.atlas_integrity full", certification)
        self.assertIn("if: ${{ steps.doctor_risk.outputs.risk", self.source)

    def test_graphify_123_scoped_fast_exception_preserves_independent_safety(self) -> None:
        match = (
            "github.event.pull_request.number == 123 && "
            "github.event.pull_request.head.ref == 'phase8/graphify-staged-cleanup-v1' && "
            "github.event.pull_request.head.repo.full_name == github.repository"
        )
        self.assertIn("if: ${{ !(" + match + ") }}", self.source)
        self.assertIn("if: ${{ " + match + " }}", self.source)
        self.assertIn("name: Run independent architecture contracts for Graphify PR 123",
                      self.source)
        self.assertIn("python -X faulthandler -m unittest -v tests.test_project_guardrails",
                      self.source)
        self.assertIn("name: Run merge-safety contracts outside Doctor FAST policy",
                      self.source)
        self.assertIn("name: Enforce dependency review verdict", self.source)
        self.assertIn("&& !(" + match + ")", self.source)
        self.assertNotIn("pull_request_target:", self.source)

    def test_non_doctor_merge_contracts_remain_explicit(self) -> None:
        for module in (
            "tests.test_atlas_integrity",
            "tests.test_ci_runner_guardrails",
            "tests.test_phase_certification_guardrails",
            "tests.test_repository_git_hooks",
            "tests.test_public_pr_ci_guardrails",
            "tests.test_security_hardening_guardrails",
        ):
            self.assertIn(module, self.source)

        ci_modules = set(self.policy["groups"]["CI_INTEGRITY"]["modules"])
        self.assertIn("tests.test_ci_runner_guardrails", ci_modules)
        self.assertIn("tests.test_phase_certification_guardrails", ci_modules)

    def test_doctor_review_is_advisory_but_hard_failure_blocks(self) -> None:
        self.assertIn("$doctorExit -ge 2", self.source)
        self.assertIn('$integrityStatus -ne "PASS"', self.source)
        self.assertIn("$criticalCount -gt 0", self.source)
        self.assertIn("$doctorExit -eq 1", self.source)
        self.assertIn("Doctor returned REVIEW", self.source)
        self.assertRegex(
            self.source,
            r"(?s)Doctor returned REVIEW.*?\n\s+}\s*\n\s+.*REVIEW has been explicitly accepted.*?\n\s+exit 0",
        )

    def test_phase_preflight_is_bound_to_full_certification_trigger(self) -> None:
        # The independent FULL route is selected from the exact diff, not
        # from a manually editable pull request title.
        route = "needs.doctor-plan.outputs.phase == 'true'"
        self.assertIn(
            "ATLAS_PHASE_PR_PREFLIGHT: ${{ " + route
            + " && github.event.pull_request.head.repo.full_name == github.repository"
            + " && '1' || '0' }}",
            self.source,
        )
        self.assertNotIn("startsWith(github.event.pull_request.title, 'Phase ')", self.source)
        certification = (ROOT / ".github/workflows/phase-certification.yml").read_text(encoding="utf-8")
        # The FULL job may now wait for cheap independent gates, but it
        # must still depend on the canonical exact-diff Doctor plan.
        full_job = certification.split("  certify:", 1)[1].split("    name:", 1)[0]
        self.assertIn(route, full_job)
        self.assertIn("needs.doctor-plan.result == 'success'", full_job)
        self.assertIn("name: Phase Certification / Domain or Release Validation", certification)
        self.assertIn("tools.atlas_integrity full", certification)

    def test_phase_changed_tests_are_never_omitted_from_full_certification(self) -> None:
        cert = (ROOT / ".github/workflows/phase-certification.yml").read_text(encoding="utf-8")
        self.assertIn("tools.atlas_integrity full", cert)
        self.assertIn("name: Phase Certification / Domain or Release Validation", cert)
        self.assertIn("changed-test DIFF_TARGETS are deferred", self.source)

    def test_dependency_review_failure_is_deferred_but_never_swallowed(self) -> None:
        self.assertEqual(self.source.split("  pr-fast-validation:", 1)[1].split("  certification-policy:", 1)[0].count("continue-on-error: true"), 1)
        self.assertIn("id: dependency_review", self.source)
        self.assertIn("name: Enforce dependency review verdict", self.source)
        self.assertIn("if: ${{ always() }}", self.source)
        self.assertIn("steps.dependency_review.outcome", self.source)
        self.assertIn("throw \"Dependency Review must succeed", self.source)

    def test_public_pr_checkout_preserves_history_without_lfs_or_credentials(self) -> None:
        self.assertRegex(
            self.source,
            r"uses: actions/checkout@[0-9a-f]{40}",
        )
        self.assertIn("ref: ${{ env.CANDIDATE_SHA }}", self.source)
        self.assertIn("git rev-parse HEAD", self.source)
        self.assertIn("lfs: false", self.source)
        self.assertIn("fetch-depth: 0", self.source)
        self.assertIn("persist-credentials: false", self.source)


class RequiredCheckTests(unittest.TestCase):
    """GitHub counts a skipped job as green: no required name may ever be skipped."""

    NAMES = {
        "Public PR / Safe Validation": ("phase-certification.yml", "safe-validation"),
        "Certification Policy / Merge Gate": ("phase-certification.yml", "certification-policy"),
        "Doctor / CI Verdict": ("phase-certification.yml", "doctor-verdict"),
        "Atlas Delivery Guard / Delivery Contract": ("delivery-guard.yml", "delivery-contract"),
    }

    @staticmethod
    def job(workflow: str, name: str) -> str:
        source = (WORKFLOW.parent / workflow).read_text(encoding="utf-8")
        return re.search(rf"(?ms)^  {name}:\n(.*?)(?=^  [\w-]+:\n|\Z)", source)[1]

    @staticmethod
    def evaluate(expression: str, *, draft: bool, plan: str = "success") -> object:
        """The few GitHub expressions these four jobs use; anything else is an error."""
        text = expression.strip().removeprefix("${{").removesuffix("}}")
        for github, python in (
            ("github.event.pull_request.draft == false", str(not draft)),
            ("!github.event.pull_request.draft", str(not draft)),
            ("github.event.pull_request.draft", str(draft)),
            ("github.event_name != 'pull_request'", "False"),
            ("github.event_name == 'pull_request'", "True"),
            ("needs.doctor-plan.result == 'success'", str(plan == "success")),
            ("always()", "True"), ("&&", " and "), ("||", " or "),
        ):
            text = text.replace(github, python)
        return eval(text.strip(), {"__builtins__": {}})  # Text of this repository only.

    def shown(self, body: str, **state: object) -> tuple[str, bool]:
        """Displayed name, and whether the job really runs."""
        name = re.search(r"(?m)^    name: (.+)$", body)[1]
        condition = re.search(r"(?m)^    if: (.+)$", body)[1]
        shown = self.evaluate(name, **state) if name.startswith("${{") else name
        return str(shown), bool(self.evaluate(condition, **state))

    def green_for_github(self, body: str, required: str, **state: object) -> bool:
        """GitHub's rule for a job that did not run: present under this name = green."""
        name, runs = self.shown(body, **state)
        return name == required and not runs

    def test_a_ready_pr_runs_every_required_check_under_its_exact_name(self) -> None:
        for required, where in self.NAMES.items():
            for plan in ("success", "failure", "cancelled", "skipped"):
                with self.subTest(required=required, plan=plan):
                    self.assertEqual(self.shown(self.job(*where), draft=False, plan=plan), (required, True))

    def test_a_draft_never_shows_a_required_check(self) -> None:
        for required, where in self.NAMES.items():
            with self.subTest(required=required):
                name, runs = self.shown(self.job(*where), draft=True)
                self.assertFalse(runs)
                self.assertNotIn(name, self.NAMES)
                self.assertFalse(self.green_for_github(self.job(*where), required, draft=True))

    def test_the_former_workflows_are_detected_as_falsely_green(self) -> None:
        for required, where in self.NAMES.items():
            former = re.sub(r"(?m)^    name: .+$", "    name: " + required, self.job(*where))
            with self.subTest(required=required):
                self.assertTrue(self.green_for_github(former, required, draft=True))
        gate = self.job(*self.NAMES["Certification Policy / Merge Gate"])
        former = re.sub(r"(?m)^(    if: .+)$", r"\1 && needs.doctor-plan.result == 'success'", gate)
        self.assertTrue(self.green_for_github(former, "Certification Policy / Merge Gate", draft=False, plan="failure"))

    def test_no_other_job_uses_a_required_name(self) -> None:
        for required in self.NAMES:
            found = [path.name for path in WORKFLOW.parent.glob("*.yml")
                     for line in path.read_text(encoding="utf-8").splitlines()
                     if re.match(r"    name: ", line) and required in line]
            self.assertEqual(found, [self.NAMES[required][0]], required)

    def test_merge_gate_fails_first_when_the_plan_failed(self) -> None:
        gate = self.job(*self.NAMES["Certification Policy / Merge Gate"])
        first = gate.split("    steps:\n", 1)[1].split("      - name:")[1]
        self.assertIn("DOCTOR_PLAN_RESULT: ${{ needs.doctor-plan.result }}", first)
        self.assertIn('run: test "$DOCTOR_PLAN_RESULT" = success', first)

    def test_safe_validation_requires_the_static_debt_ratchet(self) -> None:
        body = self.job(*self.NAMES["Public PR / Safe Validation"])
        self.assertRegex(body, r"needs: \[[^]]*\bstatic_debt\b")
        script = textwrap.dedent(body.split("        run: |\n", 1)[1])
        for result, code in (("success", 0), ("failure", 1), ("cancelled", 1), ("skipped", 1), (None, 1)):
            jobs = {"doctor-plan": {"result": "success"}, "static_debt": {"result": result}}
            if result is None:
                del jobs["static_debt"]
            env = {**os.environ, "DOCTOR_REQUIRED": "[]", "DOCTOR_RESULTS": json.dumps(jobs)}
            with self.subTest(result=result):
                done = subprocess.run([sys.executable, "-c", script], env=env, capture_output=True)
                self.assertEqual(done.returncode, code, done.stderr)

    def test_static_debt_runs_once_on_a_draft_and_once_on_a_ready_pr(self) -> None:
        called = self.job("phase-certification.yml", "static_debt")
        self.assertIn("uses: ./.github/workflows/static-debt.yml", called)
        self.assertIn("      required: true\n", called)
        condition = re.search(r"(?m)^    if: (.+)$", called)[1]
        self.assertEqual([self.evaluate(condition, draft=draft) for draft in (True, False)], [False, True])
        source = (WORKFLOW.parent / "static-debt.yml").read_text(encoding="utf-8")
        self.assertIn("    if: inputs.required || github.event_name == 'workflow_dispatch' || "
                      "github.event.pull_request.draft\n", source)
        # Same PR number: only this suffix keeps one from cancelling the other.
        self.assertRegex(source, r"(?m)^  group: .*-\$\{\{ inputs\.required && 'required' \|\| 'draft' \}\}$")


if __name__ == "__main__":
    unittest.main()

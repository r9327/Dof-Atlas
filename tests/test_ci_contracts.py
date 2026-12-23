"""contracts.yml: one file, yet each selected contract still has to succeed (#590)."""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import textwrap
import types
import unittest
from pathlib import Path
from unittest.mock import patch

from tools.atlas_doctor_lib import ci_orchestrator
from tools.atlas_doctor_lib.ci_test_selection import CONTRACTS, JOB_ENTRYPOINTS
from tools.ci_failure_report import workflow_jobs
from tools.ci_pr_proof import CERTIFY_JOB, TESTS_STEP, _green_jobs

ROOT = Path(__file__).resolve().parents[1]
TEXT = (ROOT / ".github/workflows/contracts.yml").read_text(encoding="utf-8")
CENTRAL = (ROOT / ".github/workflows/phase-certification.yml").read_text(encoding="utf-8")
JOBS = {found[1]: found[2] for found in re.finditer(
    r"(?ms)^  ([\w-]+):\n(.*?)(?=^  [\w-]+:\n|\Z)", TEXT.split("\njobs:\n", 1)[1])}


def job_of(contract: str) -> str:
    owners = [job for job, body in JOBS.items()
              if f"if: contains(fromJSON(inputs.selected), '{contract}')\n" in body]
    if len(owners) != 1:
        raise AssertionError(f"{contract}: {owners}")
    return owners[0]


class ContractsWorkflowTests(unittest.TestCase):
    def verdict(self, selected: object, **results: str) -> int:
        rows = {job_of(name): {"result": "skipped"} for name in CONTRACTS}
        rows |= {job.replace("_", "-"): {"result": result} for job, result in results.items()}
        script = textwrap.dedent(JOBS["verdict"].split("        run: |\n", 1)[1])
        env = {**os.environ, "SELECTED": json.dumps(selected), "RESULTS": json.dumps(rows)}
        return subprocess.run([sys.executable, "-c", script], env=env, capture_output=True, check=False).returncode

    def test_each_contract_has_one_job_under_its_known_check_name(self):
        for contract, check in CONTRACTS.items():
            with self.subTest(contract=contract):
                self.assertIn(f"    name: {check}\n", JOBS[job_of(contract)])
        self.assertEqual(set(workflow_jobs(TEXT)["verdict"]["needs"]), {job_of(name) for name in CONTRACTS})

    def test_a_selected_contract_that_did_not_succeed_blocks(self):
        both = ["ai-context-ci", "json-focused-data-contract"]
        self.assertEqual(self.verdict(both, ai_context="success", json_data="success"), 0)
        for result in ("skipped", "failure", "cancelled"):
            with self.subTest(result=result):
                self.assertNotEqual(self.verdict(both, ai_context="success", json_data=result), 0)

    def test_an_empty_or_unknown_selection_blocks(self):
        for selected in ([], ["unknown"], ["ai-context-ci", "unknown"], "ai-context-ci"):
            with self.subTest(selected=selected):
                self.assertNotEqual(self.verdict(selected, ai_context="success"), 0)

    def test_the_verdict_always_runs_when_contracts_are_selected(self):
        self.assertIn("    if: always()\n", JOBS["verdict"])
        self.assertIn("selected: ${{ needs.doctor-plan.outputs.contracts }}", CENTRAL)
        self.assertIn("contracts: ${{ steps.plan.outputs.contracts }}", CENTRAL)
        for gate in ("pre-full-gate", "safe-validation", "doctor-verdict"):
            self.assertIn("contracts", workflow_jobs(CENTRAL)[gate]["needs"], gate)

    def test_the_plan_selects_the_tools_contracts_and_requires_the_single_call(self):
        plan = {"phase": True, "benchmark_first": False, "outputs": {}, "risk": "LOW", "full": False,
                "workflows": {name: {"selected": True} for name in ("doctor-ui", "on-demand-tools", "ai-context-ci")}}
        with tempfile.TemporaryDirectory() as folder, patch.object(ci_orchestrator, "plan_ci", return_value=plan):
            out = Path(folder) / "outputs"
            ci_orchestrator.command_ci(ROOT, types.SimpleNamespace(
                base_ref="b" * 40, expected_sha="a" * 40, json=True, event="pull_request",
                output=Path(folder) / "plan.json", github_output=out))
            written = dict(line.split("=", 1) for line in out.read_text(encoding="utf-8").splitlines())
        self.assertEqual(json.loads(written["contracts"]), ["on-demand-tools", "ai-context-ci"])
        self.assertEqual(json.loads(written["required_jobs"]),
                         ["certify", "doctor_ui", "contracts", "pr-fast-validation"])
        routes = json.loads((ROOT / "tools/atlas_doctor_lib/ci_routes.json").read_text(encoding="utf-8"))
        self.assertLessEqual(set(CONTRACTS), set(routes))
        self.assertIn("tools/doctor_pr_on_demand.py", routes["on-demand-tools-windows"])

    def test_proof_reuse_still_names_each_green_contract(self):
        contract = "json-focused-data-contract"
        self.assertIn(contract, JOB_ENTRYPOINTS)
        rows = [{"name": CERTIFY_JOB, "conclusion": "success", "head_sha": "a" * 40,
                 "steps": [{"name": TESTS_STEP, "conclusion": "success"}]}]
        rows += [{"name": f"contracts / {check}", "conclusion": "success" if name == contract else "skipped"}
                 for name, check in CONTRACTS.items()]
        rows.append({"name": "contracts / Contracts / Verdict", "conclusion": "success"})
        self.assertEqual(_green_jobs({"jobs": rows, "total_count": len(rows)}, "a" * 40), [contract])


if __name__ == "__main__":
    unittest.main()

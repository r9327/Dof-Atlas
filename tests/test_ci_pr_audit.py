from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from tools.ci_pr_audit import audit_plan, render


ROOT = Path(__file__).resolve().parents[1]
HEAD, BASE = "a" * 40, "b" * 40


def sample_plan():
    return {
        "candidate_sha": HEAD, "base_sha": BASE, "risk": "CRITICAL",
        "changed_paths": [".github/workflows/phase-certification.yml",
                          "app/pages/craft_page.py", "tests/test_craft_page.py"],
        "deleted_paths": [], "required_jobs": ["certify", "pr-fast-validation"],
        "phase_route": {"route": "FULL_REQUIRED", "reasons": ["RISK_CRITICAL"],
                        "uncovered_paths": ["app/pages/craft_page.py"]},
        "ui_plan": {"status": "UI_REQUIRED"},
        "workflows": {"doctor-ui": {"selected": True},
                      "graphify-map": {"selected": False}},
        "specialist_fallback": True,
    }


class MiniAuditTests(unittest.TestCase):
    def test_real_risk_and_test_coverage_flags_without_false_certificate(self):
        p = sample_plan()
        p["deleted_paths"] = ["app/pages/craft_page.py"]
        report = audit_plan(p)
        self.assertEqual(report["status"], "REVIEW_REQUIRED")
        self.assertEqual(set(x["code"] for x in report["findings"]),
                         {"REMOVED_OR_RENAMED", "CI_TRUST_SURFACE",
                          "UNMAPPED_TESTS", "BROAD_SPECIALISTS"})
        self.assertFalse(report["phase_certified"])
        self.assertFalse(report["merge_authorized"])
        self.assertFalse(report["full_suite_waived"])
        self.assertFalse(report["tests_executed"])
        self.assertIn("test mapping unproven", render(report))

    def test_real_doctor_ui_uncertainty_and_root_of_trust_are_not_hidden(self):
        p = sample_plan()
        p["phase_route"]["root_of_trust_changes"] = [
            "tools/atlas_doctor_lib/certification_engine.py",
        ]
        p["ui_plan"]["status"] = "REVIEW_REQUIRED"
        p["ui_plan"]["uncertainty"] = [
            "UNMAPPED_DEPENDENCY: tools/atlas_doctor_lib/certification_engine.py"
        ]
        p["ui_plan"]["recommended_tests"] = ["tests.test_doctor_ci_orchestrator"]
        p["ui_plan"]["selected_scenarios"] = ["validator-smoke"]
        report = audit_plan(p)
        self.assertEqual(report["status"], "REVIEW_REQUIRED")
        codes = {row["code"] for row in report["findings"]}
        self.assertIn("UI_IMPACT_UNPROVEN", codes)
        self.assertIn("ROOT_OF_TRUST_CHANGED", codes)
        self.assertIn("tools/atlas_doctor_lib/certification_engine.py",
                      report["sensitive_paths"])
        rendered = render(report)
        self.assertIn("UNMAPPED_DEPENDENCY", rendered)
        self.assertIn("tests.test_doctor_ci_orchestrator", rendered)
        self.assertIn("validator-smoke", rendered)
        self.assertFalse(report["merge_authorized"])

    def test_unknown_route_fails_observation_closed(self):
        p = sample_plan()
        p["phase_route"] = {}
        self.assertEqual(audit_plan(p)["status"], "REVIEW_REQUIRED")
        self.assertIn("UNKNOWN_ROUTE", [x["code"] for x in audit_plan(p)["findings"]])

    def test_rejects_missing_head_base_and_inventory(self):
        for key, value in (("candidate_sha", "bad"),
                           ("base_sha", None),
                           ("changed_paths", []),
                           ("required_jobs", None),
                           ("workflows", [])):
            p = sample_plan()
            p[key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                audit_plan(p)

    def test_escapes_untrusted_path_text_in_summary(self):
        p = sample_plan()
        p["changed_paths"].append("docs/line\nbreak|pipe.md")
        report = audit_plan(p)
        text = render(report)
        self.assertIn("docs/line break/pipe.md", text)
        self.assertNotIn("line\nbreak", text)

    def test_cli_creates_machine_readable_artifact_and_summary(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            plan = root / "plan.json"
            report = root / "report.json"
            summary = root / "summary.md"
            plan.write_text(json.dumps(sample_plan()), encoding="utf-8")
            result = subprocess.run(
                [sys.executable, "-m", "tools.ci_pr_audit",
                 "--plan", str(plan), "--report", str(report),
                 "--summary", str(summary)],
                cwd=ROOT, capture_output=True, text=True, check=False,
                env=os.environ.copy(),
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            saved = json.loads(report.read_text(encoding="utf-8"))
            self.assertEqual(saved["candidate_sha"], HEAD)
            self.assertEqual(saved["status"], "REVIEW_REQUIRED")
            self.assertIn("PR mini-audit", summary.read_text(encoding="utf-8"))



class BranchDriftTests(unittest.TestCase):
    def observe(self, *, behind=5, mergeable=True, shared=False,
                incomplete=False, moved=False, unavailable=False):
        from tools.ci_pr_audit import inspect_drift
        ancestor = "c" * 40
        pr = {"state": "open", "head": {"sha": HEAD},
              "base": {"sha": BASE, "ref": "main"}, "mergeable": mergeable}
        main_files = [{"filename": "common.py" if shared else "main.py"}]
        if incomplete:
            main_files = [{"filename": f"main-{i}.py"} for i in range(300)]
        pr_files = [{"filename": "common.py" if shared else "pr.py"}]
        main = {"ahead_by": behind, "behind_by": 2,
                "merge_base_commit": {"sha": ancestor if behind else BASE},
                "files": main_files}
        candidate = {"ahead_by": 2, "behind_by": behind,
                     "merge_base_commit": main["merge_base_commit"], "files": pr_files}
        calls = []
        def api(endpoint):
            calls.append(endpoint)
            if unavailable and len(calls) == 2:
                raise OSError("test failure")
            if len(calls) == 1:
                return pr
            if len(calls) == 2:
                self.assertTrue(endpoint.endswith(f"{HEAD}...{BASE}"))
                return main
            if len(calls) == 3:
                self.assertTrue(endpoint.endswith(f"{BASE}...{HEAD}"))
                return candidate
            return dict(pr, head={"sha": "d" * 40}) if moved else pr
        return inspect_drift("r9327/Dof-Atlas", 363, api=api)

    def test_current_and_divergent_without_overlap(self):
        self.assertEqual(self.observe(behind=0)["status"], "UP_TO_DATE")
        row = self.observe()
        self.assertEqual(row["status"], "SYNC_RECOMMENDED")
        self.assertEqual((row["behind"], row["ahead"]), (5, 2))
        self.assertEqual(row["head_sha"], HEAD)
        self.assertEqual(row["base_sha"], BASE)

    def test_overlap_and_incomplete_are_never_clean(self):
        row = self.observe(shared=True)
        self.assertEqual(row["status"], "REVIEW_REQUIRED")
        self.assertEqual(row["shared_paths"], ["common.py"])
        row = self.observe(incomplete=True)
        self.assertEqual(row["status"], "REVIEW_REQUIRED")
        self.assertFalse(row["path_inventory_complete"])

    def test_conflict_unknown_stale_and_unavailable(self):
        self.assertEqual(self.observe(mergeable=False)["status"], "CONFLICT")
        self.assertEqual(self.observe(mergeable=None)["status"], "UNKNOWN")
        self.assertEqual(self.observe(moved=True)["status"], "STALE")
        self.assertEqual(self.observe(unavailable=True)["status"], "UNKNOWN")

    def test_paginated_listing_and_invalid_inventory(self):
        from tools.ci_pr_audit import drift_report
        from unittest.mock import patch
        with patch("tools.ci_pr_audit.inspect_drift", side_effect=lambda r, n, **kw: {"pr": n}):
            def api(endpoint, *, paginate=False):
                self.assertTrue(paginate)
                self.assertIn("base=main", endpoint)
                return [[{"number": 3}], [{"number": 1}, {"number": 3}]]
            report = drift_report("r9327/Dof-Atlas", api=api)
            self.assertEqual(report["pull_requests"], [{"pr": 1}, {"pr": 3}])
            self.assertFalse(report["merge_authorized"])
            self.assertFalse(report["phase_certified"])
        with self.assertRaises(ValueError):
            drift_report("r9327/Dof-Atlas", api=lambda *a, **kw: {"bad": True})

    def exit_code(self, *rows, number=None, inventory=True):
        """Exit code of the real command, over fixed observations."""
        from tools import ci_pr_audit
        report = {"pull_requests": [
            {"pr": 1, "status": status, "reason": reason, "head_sha": HEAD, "base_sha": BASE,
             "behind": 1, "ahead": 1, "shared_paths": [], "path_inventory_complete": True}
            for status, reason in rows]}
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(
                ci_pr_audit, "drift_report", return_value=report,
                side_effect=None if inventory else OSError("no answer")), mock.patch("builtins.print"):
            summary = Path(folder) / "summary.md"
            code = ci_pr_audit.run_drift(argparse.Namespace(
                drift_repo="r9327/Dof-Atlas", pr_number=number,
                report=Path(folder) / "report.json", summary=summary))
            return code, summary.read_text(encoding="utf-8")

    def test_main_is_not_red_because_open_prs_drifted(self):
        rows = [("CONFLICT", "GitHub reports non-mergeable"), ("REVIEW_REQUIRED", "Overlap"),
                ("UNKNOWN", "GitHub has not established mergeability"), ("STALE", "HEAD moved")]
        code, summary = self.exit_code(*rows)
        self.assertEqual(code, 0)
        for status, _reason in rows:
            self.assertIn(status, summary)

    def test_a_pr_is_still_warned_in_red_about_its_own_drift(self):
        for status in ("CONFLICT", "REVIEW_REQUIRED", "UNKNOWN", "STALE"):
            with self.subTest(status):
                self.assertEqual(self.exit_code((status, "x"), number=1)[0], 1)
        self.assertEqual(self.exit_code(("UP_TO_DATE", "x"), number=1)[0], 0)

    def test_main_is_red_when_the_observation_itself_failed(self):
        unavailable = self.observe(unavailable=True)
        self.assertEqual(self.exit_code((unavailable["status"], unavailable["reason"]))[0], 1)
        self.assertEqual(self.exit_code(inventory=False)[0], 1)


if __name__ == "__main__":
    unittest.main()

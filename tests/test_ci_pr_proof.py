"""Finding, and refusing, the previous green certificate of a pull request."""
from __future__ import annotations

import datetime as dt
import hashlib
import http.server
import io
import json
import os
import subprocess
import tempfile
import threading
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from tools import ci_pr_proof
from tools.ci_pr_proof import WORKFLOW, find_proof

REPO, BRANCH = "r9327/Dof-Atlas", "feature/x"
NOW = dt.datetime(2026, 12, 22, 12, tzinfo=dt.UTC)
CERTIFY = "Phase Certification / Domain or Release Validation"


def zipped(name, payload):
    raw = io.BytesIO()
    with zipfile.ZipFile(raw, "w") as archive:
        archive.writestr(name, json.dumps(payload))
    return raw.getvalue()


class GitCase(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.git("init", "-q", "-b", "main")
        self.base = self.commit({"app/a.py": "A = 1\n", WORKFLOW: "name: x\n"})
        self.proven = self.commit({"app/b.py": "B = 1\n"})
        self.head = self.commit({"app/c.py": "C = 1\n"})

    def git(self, *args):
        return subprocess.run(
            ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args],
            cwd=self.root, check=True, capture_output=True, text=True).stdout.strip()

    def commit(self, files):
        for name, text in files.items():
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        self.git("add", "-A")
        self.git("commit", "-q", "--allow-empty", "-m", "c")
        return self.git("rev-parse", "HEAD")


class FindProofTests(GitCase):
    def setUp(self):
        super().setUp()
        self.evidence = {
            "kind": "atlas_domain_tests_exact_sha", "candidate_sha": self.proven,
            "status": "PASS_DOMAIN_TESTS_NOT_PHASE_CERTIFIED",
            "required_modules": ["tests.test_a"], "environment": {"python": "3.13"},
            "reused_modules": {
                "tests.test_old": {"proven_sha": "e" * 40, "run_id": 5,
                                   "proven_at": "2026-12-21T12:00:00Z"},
                "tests.test_expired": {"proven_sha": "e" * 40, "run_id": 4,
                                       "proven_at": "2026-12-01T12:00:00Z"}}}
        self.plan = {"candidate_sha": self.proven,
                     "ui_plan": {"selected_scenarios": ["guides-lanyel"]}}
        self.run = {
            "id": 7, "run_attempt": 1, "name": "Phase Certification", "path": WORKFLOW,
            "event": "pull_request", "head_branch": BRANCH, "head_sha": self.proven,
            "head_commit": {"id": self.proven,
                            "tree_id": self.git("rev-parse", self.proven + "^{tree}")},
            "status": "completed", "conclusion": "success",
            "updated_at": "2026-12-22T10:00:00Z", "repository": {"full_name": REPO},
            "head_repository": {"full_name": REPO}}
        self.jobs = [
            {"name": CERTIFY, "head_sha": self.proven, "status": "completed",
             "conclusion": "success", "steps": [
                 {"name": "Run independently required domain certification",
                  "conclusion": "success"}]},
            {"name": "doctor_ui / Doctor UI / Verdict", "conclusion": "success"},
            {"name": "doctor_ui / Doctor UI / Selected real Qt scenarios",
             "conclusion": "success"},
            {"name": "json_focused_data_contract", "conclusion": "skipped"}]
        self.digest = None

    def find(self, **changes):
        archives = {1: zipped("phase_certification/domain_test_evidence.json", self.evidence),
                    2: zipped("plan.json", self.plan)}
        names = {1: "phase-certification-7-1", 2: "doctor-ci-plan-7-1"}

        def fetch(path):
            if path.startswith("actions/workflows/"):
                return {"total_count": 1, "workflow_runs": [self.run]}
            if path.startswith("actions/runs/7/jobs"):
                return {"total_count": len(self.jobs), "jobs": self.jobs}
            self.assertTrue(path.startswith("actions/runs/7/artifacts"), path)
            return {"total_count": 2, "artifacts": [
                {"id": key, "name": names[key], "expired": False,
                 "size_in_bytes": len(archives[key]),
                 "digest": self.digest or "sha256:" + hashlib.sha256(archives[key]).hexdigest()}
                for key in archives]}

        options = dict(root=self.root, repo=REPO, branch=BRANCH, base=self.base,
                       candidate=self.head, fetch=fetch, download=archives.__getitem__, now=NOW)
        return find_proof(**{**options, **changes})

    def refused(self, reason, **changes):
        proof = self.find(**changes)
        self.assertEqual(proof["status"], "NONE", proof)
        self.assertEqual((proof["modules"], proof["jobs"]), ({}, []))
        self.assertIn(reason, proof["reason"])

    def test_a_green_ancestor_of_the_same_pr_is_a_proof(self):
        proof = self.find()
        self.assertEqual(proof["status"], "FOUND", proof["reason"])
        self.assertEqual((proof["candidate_sha"], proof["proven_sha"], proof["identical_tree"]),
                         (self.head, self.proven, False))
        self.assertEqual(proof["modules"]["tests.test_a"], {
            "proven_sha": self.proven, "run_id": 7, "proven_at": "2026-12-22T10:00:00Z"})
        self.assertEqual(proof["modules"]["tests.test_old"]["run_id"], 5)
        self.assertNotIn("tests.test_expired", proof["modules"])
        self.assertEqual(proof["jobs"], ["doctor-ui"])
        self.assertEqual(proof["ui_scenarios"], ["guides-lanyel"])
        self.assertEqual(proof["environment"], {"python": "3.13"})

    def test_a_module_with_an_unstable_or_skipped_test_is_never_reused(self):
        for key, value in (("unstable_tests", {"tests.test_a.Case.test_x": {"verdict": "UNSTABLE_KNOWN"}}),
                           ("skipped_registry_tests", ["tests.test_a.Case.test_x"])):
            with self.subTest(key), patch.dict(self.evidence, {key: value}):
                proof = self.find()
                self.assertEqual(proof["status"], "FOUND", proof["reason"])
                self.assertNotIn("tests.test_a", proof["modules"])
                self.assertIn("tests.test_old", proof["modules"])

    def test_a_rewritten_commit_counts_only_with_the_same_tree(self):
        self.git("checkout", "-q", "--detach", self.proven)
        self.git("commit", "-q", "--amend", "-m", "reworded")
        proof = self.find(candidate=self.git("rev-parse", "HEAD"))
        self.assertTrue(proof["identical_tree"], proof["reason"])
        self.commit({"app/d.py": "D = 1\n"})
        self.refused("NOT_AN_ANCESTOR", candidate=self.git("rev-parse", "HEAD"))

    def test_an_unauthenticated_run_is_refused(self):
        for key, value in {
            "event": "push", "path": "other.yml", "head_branch": "other",
            "conclusion": "failure", "status": "in_progress",
            "head_repository": {"full_name": "someone/fork"},
            "updated_at": "2026-12-10T10:00:00Z",
        }.items():
            with self.subTest(key):
                before, self.run[key] = self.run[key], value
                self.refused("INELIGIBLE_RUN")
                self.run[key] = before

    def test_the_certification_job_and_its_test_step_must_be_green(self):
        self.jobs[0]["steps"][0]["conclusion"] = "skipped"
        self.refused("NO_GREEN_CERTIFICATE")
        self.jobs[0]["conclusion"] = "failure"
        self.refused("NO_GREEN_CERTIFICATE")

    def test_altered_or_foreign_evidence_is_refused(self):
        self.digest = "sha256:" + "0" * 64
        self.refused("ARTIFACT")
        self.digest = None
        for key, value in {"candidate_sha": "f" * 40, "status": "BLOCKED",
                           "environment": None}.items():
            with self.subTest(key):
                before, self.evidence[key] = self.evidence[key], value
                self.refused("INVALID_EVIDENCE")
                self.evidence[key] = before

    def test_changed_trust_sources_refuse_any_reuse(self):
        self.refused("TRUST_SOURCE_CHANGED", candidate=self.commit({WORKFLOW: "name: y\n"}))
        self.commit({WORKFLOW: "name: x\n"})  # The PR no longer differs, the proof does not know.
        engine = self.commit({"tools/ci_pr_proof.py": "X = 1\n"})
        self.refused("TRUST_SOURCE_CHANGED", candidate=engine)

    def test_a_partly_red_job_is_not_a_job_proof(self):
        self.jobs[1]["conclusion"] = "cancelled"
        self.assertEqual(self.find()["jobs"], [])

    def test_any_unexpected_answer_is_a_refusal_not_a_crash(self):
        def broken(_path):
            raise OSError("network")
        self.refused("OSError", fetch=broken)
        self.refused("NO_PREVIOUS_RUN", fetch=lambda _path: {"workflow_runs": []})


class DownloadTests(unittest.TestCase):
    def test_the_token_stays_with_github_when_the_artifact_is_elsewhere(self):
        seen = []

        class Api(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                seen.append((self.path, self.headers["Authorization"]))
                self.send_response(302)
                self.send_header("Location", "https://storage.invalid/file")
                self.end_headers()

            def log_message(self, *_args):
                pass

        server = http.server.HTTPServer(("127.0.0.1", 0), Api)
        self.addCleanup(server.server_close)
        threading.Thread(target=server.handle_request, daemon=True).start()
        api = ci_pr_proof.GitHub(REPO, "secret")
        api.url = f"http://127.0.0.1:{server.server_port}/"
        with patch.dict(os.environ, {"no_proxy": "*"}), \
                patch.object(ci_pr_proof.urllib.request, "urlopen",
                             return_value=io.BytesIO(b"zip")) as storage:
            self.assertEqual(api.download(5), b"zip")
        self.assertEqual(seen, [("/actions/artifacts/5/zip", "Bearer secret")])
        storage.assert_called_once_with("https://storage.invalid/file", timeout=60)


if __name__ == "__main__":
    unittest.main()

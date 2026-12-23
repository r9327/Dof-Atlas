from __future__ import annotations

import json
import re
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / ".github" / "workflows"


class SecurityHardeningGuardrailsTests(unittest.TestCase):
    def _workflow(self, name: str) -> str:
        return (WORKFLOWS / name).read_text(encoding="utf-8")

    def test_every_external_github_action_is_pinned_to_full_commit_sha(self) -> None:
        violations: list[str] = []
        for path in sorted(WORKFLOWS.glob("*.yml")):
            source = path.read_text(encoding="utf-8")
            for line_number, line in enumerate(source.splitlines(), start=1):
                match = re.match(r"^\s*uses:\s*([^\s#]+)", line)
                if not match:
                    continue
                value = match.group(1)
                if value.startswith("./"):
                    continue
                action, separator, ref = value.partition("@")
                if not separator or not action or not re.fullmatch(r"[0-9a-f]{40}", ref):
                    violations.append(f"{path.name}:{line_number}:{value}")
        self.assertEqual([], violations, f"Mutable/unpinned GitHub Actions refs: {violations}")

    def test_checkout_never_persists_github_credentials(self) -> None:
        for path in sorted(WORKFLOWS.glob("*.yml")):
            source = path.read_text(encoding="utf-8")
            checkout_count = source.count("uses: actions/checkout@")
            with self.subTest(path=path.name):
                self.assertEqual(checkout_count, source.count("persist-credentials: false"))

    def _failure_report_errors(self, source: str) -> list[str]:
        """The second named exception (#628): one right, in the publishing job alone."""
        jobs = dict(re.findall(r"(?ms)^  ([\w-]+):\n(.*?)(?=^  [\w-]+:\n|\Z)", source.partition("\njobs:\n")[2]))
        analyse, publish = jobs.get("analyse", ""), jobs.get("publish", "")
        rights = re.findall(r"(?m)^    permissions:\n((?:      .*\n)+)", publish)
        checks = {
            "two jobs": set(jobs) == {"analyse", "publish"},
            "one write right": re.findall(r"([\w-]+):\s*[\"']?write", source) == ["pull-requests"],
            "only that right": rights == ["      pull-requests: write\n"],
            "no broad right": "write-all" not in source and not re.search(r"permissions:\s*\{", source),
            "nothing but the artifact": re.findall(r"uses: ([^@\s]+)", publish) == ["actions/download-artifact"],
            "no code run": not re.search(r"\b(?:python|node|pwsh|bash|sh|source|eval)\b(?! -euo)", publish.partition("run: |")[2]),
            "no PR text in a script": "${{" not in publish.partition("run: |")[2] + analyse.partition("run: |")[2].partition("- name:")[0],
            "started by main": re.search(r"(?m)^on:\n  workflow_run:\n", source) and not re.search(
                r"(?m)^  (?!workflow_run:)[a-z_]+:\s*$", source.partition("\non:\n")[2].partition("\npermissions:")[0]),
            "code of main": "ref: ${{ github.event.repository.default_branch }}" in analyse
                            and analyse.count("actions/checkout@") == 1,
        }
        return [name for name, passed in checks.items() if not passed]

    def test_failure_report_exception_refuses_any_other_right_job_or_code(self) -> None:
        source = self._workflow("pr-failure-report.yml")
        self.assertEqual(self._failure_report_errors(source), [])
        right = "    permissions:\n      pull-requests: write\n"
        self.assertEqual(source.count(right), 1)
        checkout = "      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1\n"
        for name, forged in {
            "second right": source.replace(right, right + "      issues: write\n"),
            "contents": source.replace(right, right + "      contents: write\n"),
            "read right": source.replace(right, right + "      contents: read\n"),
            "analysis writes": source.replace("      pull-requests: read", "      pull-requests: write"),
            "whole workflow": source.replace("\npermissions:\n  contents: read", "\npermissions: write-all"),
            "third job": source + "\n  other:\n    runs-on: ubuntu-latest\n",
            "checkout": source.replace("      - name: Receive the text\n", checkout + "      - name: Receive the text\n"),
            "runs code": source.replace("          set -euo pipefail\n", "          python report/x.py\n"),
            "PR text": source.replace("          set -euo pipefail\n", "          echo ${{ github.event.workflow_run.head_branch }}\n"),
            "PR trigger": source.replace("\non:\n", "\non:\n  pull_request:\n"),
            "PR code": source.replace("github.event.repository.default_branch", "github.event.workflow_run.head_sha"),
        }.items():
            with self.subTest(name):
                self.assertNotEqual(forged, source)
                self.assertTrue(self._failure_report_errors(forged))

    def test_workflow_tokens_remain_read_only_and_pr_target_is_forbidden(self) -> None:
        write_pattern = r"(?m)^\s+([A-Za-z_-]+):\s*write\s*$"
        for path in sorted(WORKFLOWS.glob("*.yml")):
            source = path.read_text(encoding="utf-8")
            with self.subTest(path=path.name):
                self.assertNotIn("pull_request_target:", source)
                writes = re.findall(write_pattern, source)
                if path.name == "atlas-tools-on-demand.yml":
                    # Exactly one trusted job can write PR run receipts. The PR
                    # execution jobs, including Windows benchmarks, stay read-only.
                    before, marker, freshness = source.partition("\n  freshness:\n")
                    self.assertTrue(marker, "Missing isolated trusted freshness job")
                    self.assertEqual(writes, ["pull-requests"])
                    self.assertEqual(re.findall(write_pattern, freshness), ["pull-requests"])
                    self.assertNotRegex(before, write_pattern)
                    self.assertIn("    permissions:\n      contents: read\n      pull-requests: write", freshness)
                    self.assertNotIn("issues: write", freshness)
                    self.assertIn("needs: [resolve, light, windows_bench]", freshness)
                    self.assertIn("needs.resolve.result == 'success'", freshness)
                    self.assertIn('gh api --include "repos/$GITHUB_REPOSITORY/issues/$PR_NUMBER/comments"', freshness)
                    self.assertIn("This receipt is NOT a PASS or certification", freshness)
                    self.assertIn("delivery=COMMENT_UNAVAILABLE", freshness)
                    self.assertIn("atlas-tools-receipt-${{ github.run_id }}", freshness)
                    self.assertIn("if gh api --include", freshness)
                    self.assertIn("receipt_http_status", freshness)
                    self.assertIn("receipt_request_id", freshness)
                    self.assertNotIn("continue-on-error: true", freshness)
                    self.assertNotIn("uses: actions/checkout@", freshness)
                elif path.name == "pr-failure-report.yml":
                    self.assertEqual(self._failure_report_errors(source), [])
                else:
                    self.assertEqual(writes, [], "Unexpected GitHub write permission")
                if "permissions:" in source:
                    self.assertIn("contents: read", source)

    def test_public_pr_blocks_vulnerable_dependency_changes_fail_closed(self) -> None:
        source = self._workflow("phase-certification.yml")
        self.assertIn("actions/dependency-review-action@", source)
        self.assertIn("fail-on-severity: low", source)
        self.assertIn("fail-on-scopes: development, runtime, unknown", source)
        self.assertIn("id: dependency_review", source)
        self.assertEqual(source.split("  pr-fast-validation:", 1)[1].split("  certification-policy:", 1)[0].count("continue-on-error: true"), 1)
        self.assertIn("steps.dependency_review.outcome", source)
        self.assertIn("throw \"Dependency Review must succeed", source)
        self.assertIn("tests.test_security_hardening_guardrails", source)

    def test_dependabot_covers_actions_and_python_dependencies(self) -> None:
        source = (ROOT / ".github" / "dependabot.yml").read_text(encoding="utf-8")
        self.assertIn('package-ecosystem: "github-actions"', source)
        self.assertIn('package-ecosystem: "pip"', source)
        self.assertGreaterEqual(source.count('interval: "weekly"'), 2)

    def test_python_runtime_lock_pins_every_package_and_artifact_hash(self) -> None:
        source = (ROOT / "requirements-pyside.txt").read_text(encoding="utf-8")
        entries: list[str] = []
        hashes: list[str] = []
        for raw_line in source.splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#"):
                continue
            if line.startswith("--hash="):
                hashes.append(line)
            else:
                entries.append(line)

        expected_packages = {
            "pyside6",
            "pyside6_addons",
            "pyside6_essentials",
            "pyside6_webengine",
            "pyside6_pdf",
            "shiboken6",
            "pillow",
            "pywin32",
            "pyautogui",
            "pymsgbox",
            "pytweening",
            "pyscreeze",
            "pygetwindow",
            "mouseinfo",
            "pyrect",
            "pyperclip",
        }
        names = {entry.split("==", 1)[0].strip().casefold() for entry in entries}
        self.assertEqual(expected_packages, names)
        self.assertEqual(len(entries), len(hashes))
        self.assertTrue(all("==" in entry for entry in entries))
        self.assertTrue(all(entry.endswith("\\") for entry in entries))
        self.assertTrue(all(re.fullmatch(r"--hash=sha256:[0-9a-f]{64}", value) for value in hashes))

    def test_ci_installs_authenticated_lock_without_dependency_resolution(self) -> None:
        command = "pip install --require-hashes --no-deps -r requirements-pyside.txt"
        for name in ("app-ci.yml", "phase-certification.yml"):
            source = self._workflow(name)
            with self.subTest(name=name):
                self.assertIn(command, source)

    def test_bootstrap_installs_and_validates_the_authenticated_runtime(self) -> None:
        source = (ROOT / "scripts" / "windows" / "bootstrap_dofus_atlas.ps1").read_text(encoding="utf-8-sig")
        self.assertIn('$PythonPackageVersion = "3.13.15"', source)
        self.assertIn('python-3.13.15-amd64.exe', source)
        self.assertIn('edec09c4853aeae9ac36efb8c9f95b6b8e2fee65eee56d9767a8b7c69c574403', source)
        self.assertIn('"--version", $Version', source)
        self.assertIn("-Version $PythonPackageVersion", source)
        self.assertIn("--require-hashes --no-deps -r $RequirementsFile", source)
        self.assertIn("import PIL.Image", source)
        self.assertIn("import pyautogui", source)
        self.assertIn("Get-FileHash -Path $installer -Algorithm SHA256", source)
        self.assertIn("$PythonInstallerSha256", source)

    def test_equipment_surface_is_external_and_has_no_embedded_web_runtime(self) -> None:
        source = (ROOT / "app" / "pages" / "equipment_page.py").read_text(encoding="utf-8")
        self.assertIn("QDesktopServices.openUrl", source)
        self.assertIn("QUrl(HUZOUNET_URL)", source)
        self.assertNotIn("QWebEngineView", source)
        self.assertNotIn("QWebEnginePage", source)
        self.assertNotIn("QtWebEngine", source)
        self.assertNotIn("NavigationTypeLinkClicked", source)

    def test_runtime_does_not_disable_qtwebengine_sandbox(self) -> None:
        candidates = [ROOT / "main.py", ROOT / "launch.py", ROOT / "DOFUS.bat", ROOT / "scripts" / "windows" / "bootstrap_dofus_atlas.ps1"]
        for path in candidates:
            if not path.is_file():
                continue
            source = path.read_text(encoding="utf-8-sig", errors="ignore")
            with self.subTest(path=path.name):
                self.assertNotIn("QTWEBENGINE_DISABLE_SANDBOX", source)
                self.assertNotIn("--no-sandbox", source)

    def test_security_sensitive_surfaces_are_code_owned(self) -> None:
        source = (ROOT / ".github" / "CODEOWNERS").read_text(encoding="utf-8")
        for path in (
            ".github/workflows/**",
            ".github/dependabot.yml",
            ".github/SECURITY.md",
            ".github/rulesets/**",
            "requirements-pyside.txt",
            "scripts/windows/bootstrap_dofus_atlas.ps1",
            "app/pages/equipment_page.py",
            "app/services/maps/cartography_asset_recovery.py",
            "local_dofus_data/data_store.py",
            "local_dofus_data/migrations.py",
        ):
            with self.subTest(path=path):
                self.assertIn(f"{path} @r9327", source)

    def test_security_policy_requires_private_sensitive_disclosure(self) -> None:
        source = (ROOT / ".github" / "SECURITY.md").read_text(encoding="utf-8")
        self.assertIn("Report a vulnerability", source)
        self.assertIn("Do **not** publish exploit details", source)
        self.assertIn("must not be skipped, swallowed, downgraded", source)

    def test_main_ruleset_template_has_no_bypass_and_forces_checked_squash_prs(self) -> None:
        payload = json.loads(
            (ROOT / ".github" / "rulesets" / "integration-branch.json").read_text(encoding="utf-8")
        )
        self.assertEqual(payload["enforcement"], "active")
        self.assertEqual(payload.get("bypass_actors"), [])
        self.assertIn("refs/heads/main", payload["conditions"]["ref_name"]["include"])

        rules = {rule["type"]: rule for rule in payload["rules"]}
        self.assertIn("deletion", rules)
        self.assertIn("non_fast_forward", rules)
        self.assertIn("required_linear_history", rules)

        pull_request = rules["pull_request"]["parameters"]
        self.assertEqual(pull_request["required_approving_review_count"], 0)
        self.assertFalse(pull_request["require_code_owner_review"])
        self.assertTrue(pull_request["required_review_thread_resolution"])
        self.assertEqual(pull_request["allowed_merge_methods"], ["squash"])

        status = rules["required_status_checks"]["parameters"]
        self.assertTrue(status["strict_required_status_checks_policy"])
        self.assertFalse(status["do_not_enforce_on_create"])
        contexts = {item["context"] for item in status["required_status_checks"]}
        self.assertEqual(contexts, {"Public PR / Safe Validation"})


if __name__ == "__main__":
    unittest.main()

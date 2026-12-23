"""Contract of the static-debt ratchet (tools/static_debt.py)."""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
import tempfile
import tomllib
import unittest
from unittest import mock

from tools import static_debt

ROOT = Path(__file__).resolve().parents[1]


class ParserTests(unittest.TestCase):
    def test_ruff_json_groups_by_rule_and_relative_path(self) -> None:
        text = json.dumps([
            {"code": "F401", "filename": str(ROOT / "app" / "a.py")},
            {"code": "F401", "filename": str(ROOT / "app" / "a.py")},
            {"code": None, "filename": str(ROOT / "tools" / "b.py")},
        ])
        self.assertEqual(static_debt.parse_ruff(text, ROOT),
                         {"F401": {"app/a.py": 2}, "syntax-error": {"tools/b.py": 1}})

    def test_vulture_text_maps_messages_to_rules(self) -> None:
        text = ("app/a.py:3: unused import 'os' (90% confidence)\n"
                "app/a.py:9: unused variable 'x' (100% confidence, 1 line)\n"
                "tools/b.py:4: unsatisfiable 'if' condition (100% confidence)\n"
                "noise line\n")
        self.assertEqual(static_debt.parse_vulture(text, ROOT), {
            "unsatisfiable-condition": {"tools/b.py": 1},
            "unused-import": {"app/a.py": 1},
            "unused-variable": {"app/a.py": 1},
        })

    def test_pyright_counts_errors_and_warnings_only(self) -> None:
        text = json.dumps({"generalDiagnostics": [
            {"file": str(ROOT / "app" / "a.py"), "severity": "error", "rule": "reportCallIssue"},
            {"file": str(ROOT / "app" / "a.py"), "severity": "warning"},
            {"file": str(ROOT / "app" / "a.py"), "severity": "information", "rule": "x"},
        ]})
        self.assertEqual(static_debt.parse_pyright(text, ROOT),
                         {"reportCallIssue": {"app/a.py": 1}, "unclassified": {"app/a.py": 1}})


class RatchetTests(unittest.TestCase):
    BASE = {"ruff": {"F401": {"app/a.py": 2, "app/b.py": 1}}}

    def test_growth_of_a_rule_total_is_a_regression_with_grown_files(self) -> None:
        current = {"ruff": {"F401": {"app/a.py": 2, "app/b.py": 2}}}
        report = static_debt.compare(self.BASE, current, ["ruff"])
        self.assertEqual(report["status"], "FAIL")
        self.assertEqual(report["regressions"][0]["grown_files"],
                         [{"path": "app/b.py", "baseline": 1, "current": 2}])

    def test_new_rule_absent_from_baseline_is_a_regression(self) -> None:
        current = {"ruff": {"F401": {"app/a.py": 2, "app/b.py": 1}, "E702": {"app/c.py": 1}}}
        report = static_debt.compare(self.BASE, current, ["ruff"])
        self.assertEqual([row["rule"] for row in report["regressions"]], ["E702"])

    def test_moving_debt_between_files_keeps_the_total_and_passes(self) -> None:
        current = {"ruff": {"F401": {"app/a.py": 1, "app/c.py": 2}}}
        self.assertEqual(static_debt.compare(self.BASE, current, ["ruff"])["status"], "PASS")

    def test_tighten_lowers_baseline_and_drops_fixed_rules(self) -> None:
        current = {"ruff": {"F401": {"app/a.py": 1}}}
        report = static_debt.compare(self.BASE, current, ["ruff"])
        self.assertEqual(report["improvements"][0]["current"], 1)
        self.assertEqual(static_debt.tighten(self.BASE, current, ["ruff"]),
                         {"ruff": {"F401": {"app/a.py": 1}}})
        self.assertEqual(static_debt.tighten(self.BASE, {"ruff": {}}, ["ruff"]), {"ruff": {}})

    def test_tighten_never_raises_the_baseline(self) -> None:
        current = {"ruff": {"F401": {"app/a.py": 5}}}
        with self.assertRaises(ValueError):
            static_debt.tighten(self.BASE, current, ["ruff"])

    def test_tighten_leaves_unselected_tools_untouched(self) -> None:
        base = {**self.BASE, "vulture": {"unused-import": {"app/a.py": 3}}}
        updated = static_debt.tighten(base, {"ruff": {}}, ["ruff"])
        self.assertEqual(updated["vulture"], base["vulture"])

    def test_per_file_rule_fails_when_one_file_grows_even_if_total_drops(self) -> None:
        rule = static_debt.architecture_rules.SIZE_RULE
        base = {"atlas": {rule: {"app/a.py": 1500, "app/b.py": 1200}}}
        current = {"atlas": {rule: {"app/a.py": 1100, "app/b.py": 1201}}}
        report = static_debt.compare(base, current, ["atlas"])
        self.assertEqual(report["status"], "FAIL")
        self.assertEqual(report["regressions"][0]["grown_files"],
                         [{"path": "app/b.py", "baseline": 1200, "current": 1201}])
        self.assertTrue(report["regressions"][0]["help"])
        shrunk = {"atlas": {rule: {"app/a.py": 1100}}}
        self.assertEqual(static_debt.compare(base, shrunk, ["atlas"])["status"], "PASS")

    def test_write_baseline_only_adds_absent_tools(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            baseline = Path(directory) / "baseline.json"
            static_debt.dump_baseline(self.BASE, baseline)
            with (mock.patch.object(static_debt, "BASELINE", baseline),
                  mock.patch.object(static_debt, "collect", return_value={"F401": {"app/z.py": 1}}),
                  mock.patch("builtins.print")):
                with self.assertRaises(SystemExit):
                    static_debt.main(["--tools", "ruff", "--write-baseline"])
                with mock.patch.object(static_debt, "collect", return_value={"layer-x": {}}):
                    self.assertEqual(static_debt.main(["--tools", "atlas", "--write-baseline"]), 0)
            stored = static_debt.load_baseline(baseline)["findings"]
            self.assertEqual(stored["ruff"], self.BASE["ruff"])
            self.assertIn("atlas", stored)

    def test_cli_regression_exits_one_and_tool_version_mismatch_exits_two(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            baseline = Path(directory) / "baseline.json"
            static_debt.dump_baseline(self.BASE, baseline)
            grown = {"F401": {"app/a.py": 9}}
            with (mock.patch.object(static_debt, "BASELINE", baseline),
                  mock.patch.object(static_debt, "tool_version", return_value="0.17.3"),
                  mock.patch.object(static_debt, "collect", return_value=grown),
                  mock.patch("builtins.print")):
                self.assertEqual(static_debt.main(["--tools", "ruff", "--json"]), 1)
                self.assertEqual(static_debt.main(["--tools", "ruff", "--tighten"]), 1)
            self.assertEqual(static_debt.load_baseline(baseline)["findings"], self.BASE)
            with (mock.patch.object(static_debt, "tool_version", return_value="0.1"),
                  mock.patch("builtins.print")):
                self.assertEqual(static_debt.main(["--tools", "ruff"]), 2)


class BaselineGuardTests(unittest.TestCase):
    SIZE = static_debt.architecture_rules.SIZE_RULE

    @staticmethod
    def payload(findings, **versions):
        return {"schema_version": 1, "versions": {"ruff": "1", "atlas": "1", **versions}, "findings": findings}

    def raised(self, base, head, **versions):
        return [row["rule"] for row in static_debt.loosened(self.payload(base), self.payload(head, **versions))]

    def test_only_a_higher_allowance_is_refused(self) -> None:
        base = {"ruff": {"F401": {"app/a.py": 2, "app/b.py": 1}}}
        for head, expected in (
            ({"F401": {"app/a.py": 2, "app/b.py": 1}}, []),
            ({"F401": {"app/a.py": 1}}, []),
            ({"F401": {"app/c.py": 3}}, []),
            ({"F401": {"app/a.py": 3, "app/b.py": 1}}, ["F401"]),
            ({"F401": {"app/a.py": 2}, "E702": {"app/a.py": 1}}, ["E702"]),
        ):
            with self.subTest(head=head):
                self.assertEqual(self.raised(base, {"ruff": head}), expected)

    def test_per_file_allowance_may_follow_a_rename_but_not_move_between_files(self) -> None:
        base = {"atlas": {self.SIZE: {"app/a.py": 1500, "app/b.py": 1200}}}
        self.assertEqual(self.raised(base, {"atlas": {self.SIZE: {"app/a.py": 1500, "app/new.py": 1200}}}), [])
        self.assertEqual(self.raised(base, {"atlas": {self.SIZE: {"app/a.py": 1400, "app/b.py": 1300}}}), [self.SIZE])

    def test_a_changed_analyser_is_measured_again(self) -> None:
        base, head = {"ruff": {"F401": {"a.py": 1}}}, {"ruff": {"F401": {"a.py": 2}}}
        self.assertEqual(self.raised(base, head), ["F401"])
        self.assertEqual(self.raised(base, head, ruff="2"), [])

    def test_cli_compares_with_the_git_base_and_fails_closed(self) -> None:
        def git(*arguments):
            subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *arguments],
                           cwd=root, check=True, capture_output=True)

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            baseline = root / "tools/static_debt_baseline.json"
            baseline.parent.mkdir()
            # Baselines written before #613 still carry their totals.
            baseline.write_text(json.dumps({**self.payload({"ruff": {"F401": {"a.py": 1}}}),
                                            "versions": static_debt.VERSIONS, "totals": {"ruff": 1}}), encoding="utf-8")
            git("init", "-q")
            git("add", "-A")
            git("commit", "-qm", "base")
            with (mock.patch.object(static_debt, "ROOT", root), mock.patch.object(static_debt, "BASELINE", baseline),
                  mock.patch.object(static_debt, "tool_version", return_value=static_debt.VERSIONS["ruff"]),
                  mock.patch.object(static_debt, "collect", return_value={"F401": {"a.py": 2}}),
                  mock.patch("builtins.print")):
                command = ["--tools", "ruff", "--json", "--base-ref"]
                static_debt.dump_baseline({"ruff": {"F401": {"a.py": 2}}}, baseline)
                self.assertEqual(static_debt.main(command[:3]), 0)
                self.assertEqual(static_debt.main([*command, "HEAD"]), 1)
                self.assertEqual(static_debt.main([*command, "missing"]), 2)

    def test_the_pull_request_workflow_checks_against_its_base(self) -> None:
        workflow = (ROOT / ".github/workflows/static-debt.yml").read_text(encoding="utf-8")
        self.assertIn("fetch-depth: 2", workflow)
        self.assertIn("github.event_name == 'pull_request' && 'HEAD^1'", workflow)
        self.assertIn('--base-ref "$BASE_REF"', workflow)

    def test_two_branches_tightening_different_files_merge_cleanly(self) -> None:
        base = {"ruff": {"E402": {f"app/{name}.py": 5 for name in "abcdefgh"}}}
        with tempfile.TemporaryDirectory() as directory:
            files = {name: Path(directory) / name for name in ("ours", "base", "theirs")}
            for name, path in files.items():
                findings = json.loads(json.dumps(base))
                if name != "base":
                    findings["ruff"]["E402"][f"app/{'a' if name == 'ours' else 'h'}.py"] = 1
                static_debt.dump_baseline(findings, path)
            merged = subprocess.run(["git", "merge-file", "-p", *map(str, files.values())], capture_output=True, text=True)
        self.assertEqual(merged.returncode, 0, merged.stdout)
        self.assertEqual(static_debt.summary(json.loads(merged.stdout)["findings"]), {"ruff": 32})


class ConfigurationContractTests(unittest.TestCase):
    def test_baseline_matches_pinned_versions_and_stores_no_totals(self) -> None:
        stored = static_debt.load_baseline()
        self.assertEqual(stored["versions"], static_debt.VERSIONS)
        self.assertEqual(set(stored["findings"]), set(static_debt.TOOLS))
        self.assertNotIn("totals", stored, "totals are computed: a stored copy conflicts on every merge")

    def test_locks_pin_the_same_analyser_versions(self) -> None:
        requirements = (ROOT / "requirements-static.txt").read_text(encoding="utf-8")
        self.assertIn(f"ruff=={static_debt.VERSIONS['ruff']} \\", requirements)
        self.assertIn(f"vulture=={static_debt.VERSIONS['vulture']} \\", requirements)
        for line in requirements.splitlines():
            if "==" in line and not line.startswith("#"):
                self.assertTrue(line.endswith("\\"), line)
        lock = json.loads((ROOT / "tools/static_debt_node/package-lock.json").read_text(encoding="utf-8"))
        pyright = lock["packages"]["node_modules/pyright"]
        self.assertEqual(pyright["version"], static_debt.VERSIONS["pyright"])
        self.assertTrue(pyright["integrity"].startswith("sha512-"))

    def test_pyproject_holds_tool_config_only(self) -> None:
        config = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
        self.assertEqual(set(config), {"tool"})
        self.assertEqual(set(config["tool"]), {"ruff", "vulture", "pyright"})
        self.assertEqual(config["tool"]["pyright"]["pythonPlatform"], "Linux")


if __name__ == "__main__":
    unittest.main()

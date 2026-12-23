from __future__ import annotations

import argparse
import contextlib
import io
import unittest
from pathlib import Path
from unittest import mock

from tools import atlas_doctor
from tools.atlas_doctor_lib import public_cli

ROOT = Path(__file__).resolve().parents[1]
# Ratchet: internal subcommands may only go down. A new one must replace one.
MAX_INTERNAL_COMMANDS = 34


def _subcommands() -> argparse._SubParsersAction:
    parser = atlas_doctor.build_parser()
    return next(action for action in parser._actions
                if isinstance(action, argparse._SubParsersAction))


class DoctorCliSurfaceTests(unittest.TestCase):
    def test_help_lists_exactly_the_four_public_commands(self):
        listed = [action.dest for action in _subcommands()._choices_actions]
        self.assertEqual(listed, list(public_cli.PUBLIC_COMMANDS))
        with contextlib.redirect_stdout(io.StringIO()) as output, self.assertRaises(SystemExit):
            atlas_doctor.main(["--help"])
        self.assertIn("{plan,check,validate,explain}", output.getvalue())
        self.assertNotIn("graph-audit", output.getvalue())

    def test_internal_command_count_only_goes_down(self):
        internal = set(_subcommands().choices) - set(public_cli.PUBLIC_COMMANDS)
        self.assertLessEqual(len(internal), MAX_INTERNAL_COMMANDS, sorted(internal))

    def test_parallel_impact_and_graph_commands_are_gone(self):
        choices = set(_subcommands().choices)
        for removed in ("source-impact", "consumer-sites", "change-plan",
                        "graph-live", "graph-ui", "graph-compare", "file-audit"):
            self.assertNotIn(removed, choices)

    def test_public_commands_route_to_the_agent_protocol(self):
        parser = atlas_doctor.build_parser()
        for name in ("plan", "check", "validate"):
            args = parser.parse_args([name, "tools/agent.py", "--base-ref", "HEAD"])
            public_cli.normalize_command(args)
            self.assertEqual((args.command, args.agent_action), ("agent", name))

    def test_graph_modes_route_to_their_existing_handlers(self):
        parser = atlas_doctor.build_parser()
        cases = {("graph", "live", "--once"): "graph-live",
                 ("graph", "ui"): "graph-ui",
                 ("graph", "compare", "--baseline", "old.json"): "graph-compare",
                 ("graph", "file", "tools/agent.py"): "file-audit"}
        for argv, command in cases.items():
            args = parser.parse_args(list(argv))
            public_cli.normalize_command(args)
            self.assertEqual(args.command, command)
        args = parser.parse_args(["graph", "--rebuild"])
        public_cli.normalize_command(args)
        self.assertEqual(args.command, "graph")

    def test_explain_rule_reports_ratchet_help_and_baseline(self):
        payload = public_cli.explain_rule(ROOT, "file-over-1000-lines")
        self.assertEqual((payload["status"], payload["tool"], payload["exit_code"]), ("KNOWN", "atlas", 0))
        self.assertIn("split", payload["why"])
        self.assertGreater(payload["baseline_total"], 0)
        unknown = public_cli.explain_rule(ROOT, "no-such-rule")
        self.assertEqual((unknown["status"], unknown["exit_code"]), ("UNKNOWN", 2))

    def test_explain_without_target_is_blocked(self):
        args = argparse.Namespace(rule=None, paths=[], view="auto", json=True)
        self.assertEqual(public_cli.command_explain(ROOT, args)["exit_code"], 2)

    def test_whole_diff_views_need_no_path(self):
        for view, status, code in (("change", "PASS", 0), ("tests", "CONFIRMED", 0),
                                   ("tests", "UNCERTAIN", 1)):
            args = argparse.Namespace(rule=None, paths=[], view=view, depth=2, symbol=None,
                                      base_ref="HEAD", json=True)
            with mock.patch.object(public_cli, "analyze", return_value={"status": status}):
                self.assertEqual(public_cli.command_explain(ROOT, args)["exit_code"], code)

    def test_explain_views_map_status_to_exit_codes(self):
        base = dict(rule=None, paths=["tools/agent.py"], depth=2, symbol=None,
                    base_ref="HEAD", json=True)
        cases = (("source", "SOURCE_CONFIRMED", 0), ("source", "BLOCKED", 2),
                 ("graph", "PASS", 0), ("graph", "REVIEW", 1),
                 ("change", "REVIEW", 1), ("consumers", "REVIEW", 0))
        for view, status, code in cases:
            with mock.patch.object(public_cli, "analyze", return_value={"status": status}):
                payload = public_cli.command_explain(ROOT, argparse.Namespace(view=view, **base))
            self.assertEqual(payload["exit_code"], code, (view, status))


if __name__ == "__main__":
    unittest.main()

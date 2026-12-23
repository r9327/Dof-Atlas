import unittest

from tools.atlas_doctor import build_parser


class DoctorLocalIntegrationTests(unittest.TestCase):
    def test_original_agent_commands_keep_parser_contract(self):
        parser = build_parser()
        for action in ("plan", "check", "validate", "explain"):
            parsed = parser.parse_args(["agent", action, "app/example.py"])
            self.assertEqual(parsed.command, "agent")
            self.assertEqual(parsed.agent_action, action)

    def test_retired_local_ai_commands_are_not_exposed(self):
        parser = build_parser()
        for command in ("local-ai", "local-ai-ui-evidence"):
            with self.subTest(command=command), self.assertRaises(SystemExit):
                parser.parse_args([command])


if __name__ == "__main__":
    unittest.main()

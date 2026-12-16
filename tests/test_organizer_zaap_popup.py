"""Regression for the remaining internal Zaap runtime contract."""
from __future__ import annotations

import unittest
from unittest.mock import Mock, patch


class OrganizerZaapRuntimeTests(unittest.TestCase):
    def test_runtime_zaap_preserves_async_spawn_boolean(self) -> None:
        from app.core.runtime_state import AtlasRuntime

        runtime = Mock()
        runtime.macro_lock.active_label = ""
        for accepted in (False, True):
            with self.subTest(accepted=accepted):
                runtime.zaap.run_async.return_value = accepted
                with patch("app.core.runtime_state.load_settings",
                           return_value=runtime.settings):
                    self.assertIs(
                        AtlasRuntime.launch_zaap(runtime, "/zaap 1,2"),
                        accepted,
                    )
                runtime.zaap.run_async.assert_called_with(
                    "/zaap 1,2", click_position=None, click_ratios=None,
                )


if __name__ == "__main__":
    unittest.main()

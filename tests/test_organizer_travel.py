from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from app.core.map_coordinates import normalize_travel_command
from app.core.settings import timings_for_speed
from app.macros.travel import TravelMacro


def _runtime(count=2):
    runtime = Mock()
    clients = tuple(SimpleNamespace(handle=101 + i, character_key=f"character:{i+1}")
                    for i in range(count))
    runtime.settings = SimpleNamespace(
        clients=clients, macro_mode="macro", primary_handle=101,
        script_speed="instantane", timings=timings_for_speed("instantane"),
    )
    runtime.macro_lock.should_stop.return_value = False
    runtime.switch_character.ordered_clients_from_source.return_value = list(clients)
    runtime._spawn_macro.return_value = True
    return runtime


class OrganizerTravelTests(unittest.TestCase):
    def test_only_one_explicit_direct_command_is_accepted(self):
        for command in ("/zaap 1,2", "/zaap 1,2 ; /travel 3,4",
                        "/travel 1,2 ; /travel 3,4", "/travel -2147483648,1",
                        "/travel 2147483648,1", "/travel " + "9" * 100 + ",1",
                        "/travel 1.5,2", "/travel 1,2\n/invite A"):
            with self.subTest(command=command):
                self.assertIsNone(normalize_travel_command(command))
                runtime = _runtime()
                self.assertFalse(TravelMacro(runtime).run_async(command))
                runtime._spawn_macro.assert_not_called()
        self.assertEqual(normalize_travel_command(" /TRAVEL -01, 2 "), "/travel -1,2")

    def test_no_profile_refuses_without_admitting_worker(self):
        runtime = _runtime()
        runtime.settings = None
        self.assertFalse(TravelMacro(runtime).run_async("/travel 1,2"))
        runtime._spawn_macro.assert_not_called()

    def test_profile_replacement_before_worker_never_probes_focus(self):
        runtime = _runtime()
        self.assertTrue(TravelMacro(runtime).run_async("/travel 1,2"))
        worker = runtime._spawn_macro.call_args.args[1]
        runtime.settings = _runtime().settings
        with patch("app.macros.travel.activate_window") as activate:
            worker()
        activate.assert_not_called()
        runtime.switch_character.ordered_clients_from_source.assert_not_called()

    def test_direct_travel_visits_each_client_once_and_preserves_focus_guards(self):
        for count in (1, 2, 4, 6, 8):
            for interrupt in (False, True):
                with self.subTest(clients=count, interrupt=interrupt):
                    runtime = _runtime(count)
                    foreground = [101]
                    commands = []

                    def activate(hwnd, *_args, **_kwargs):
                        foreground[0] = hwnd
                        return True

                    def send(command, *_args, **kwargs):
                        self.assertFalse(kwargs["should_stop"]())
                        commands.append(command)
                        if interrupt:
                            foreground[0] = 999
                        return True

                    with (
                        patch("app.macros.travel.is_unity_window", return_value=True),
                        patch("app.macros.travel.is_dofus_unity_process", return_value=True),
                        patch("app.macros.travel.activate_window", side_effect=activate) as focus,
                        patch("app.macros.travel.foreground_window", side_effect=lambda: foreground[0]),
                        patch("app.macros.travel.send_chat_command", side_effect=send),
                    ):
                        TravelMacro(runtime)._run("/travel -1,2")
                    expected = 1 if interrupt else count
                    self.assertEqual(commands, ["/travel -1,2"] * expected)
                    self.assertEqual(focus.call_count, expected)
                    self.assertTrue(all(call.kwargs["prefer_direct"] for call in focus.call_args_list))
                    self.assertTrue(all(call.kwargs["skip_settle_if_active"] for call in focus.call_args_list))
                    if interrupt:
                        runtime.switch_character.restore_preferred_client.assert_not_called()
                    else:
                        runtime.switch_character.restore_preferred_client.assert_called_once_with("Travel")

    def test_profile_mutated_during_native_identity_check_never_activates(self):
        runtime = _runtime()
        def identity(_hwnd):
            runtime.settings.primary_handle = 102
            return True
        with (
            patch("app.macros.travel.is_unity_window", return_value=True),
            patch("app.macros.travel.is_dofus_unity_process", side_effect=identity),
            patch("app.macros.travel.activate_window") as activate,
            patch("app.macros.travel.send_chat_command") as send,
        ):
            TravelMacro(runtime)._run("/travel 1,2")
        activate.assert_not_called()
        send.assert_not_called()
        runtime.switch_character.restore_preferred_client.assert_not_called()

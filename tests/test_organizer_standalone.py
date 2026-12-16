from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import MethodType, SimpleNamespace
from unittest.mock import Mock, patch

from launch import OrganizerWindow, _prepare_user_files


class OrganizerStandaloneTests(unittest.TestCase):
    def controller(self):
        window = SimpleNamespace(
            closing=False, refreshing=False, roster=(),
            runtime=Mock(), page=Mock(), set_status=Mock(),
        )
        window.page.session_identity_signature.return_value = ()
        window.runtime._running = True
        window.runtime._admin_ok = True
        window.runtime.macro_lock.active_label = ""
        window.runtime.macro_lock.emergency_latched = False
        window.runtime.macro_lock.should_stop.return_value = False
        window.runtime.settings.switch_character_enabled = True
        window.runtime.mirror_armed = False
        for name in (
            "sessions_changed", "reload_runtime", "stop_runtime", "update_runtime_badge",
            "_switch_character", "next_character", "previous_character", "_launch",
            "launch_auto_group", "launch_zaap", "launch_travel", "toggle_mirror", "shutdown",
            "activate_radial_client",
        ):
            setattr(window, name, MethodType(getattr(OrganizerWindow, name), window))
        return window

    def test_idle_actions_route_to_the_live_switch_worker(self):
        for direction in ("next", "previous"):
            method = f"{direction}_character"
            for accepted in (False, True):
                with self.subTest(direction=direction, accepted=accepted):
                    window = self.controller()
                    activate = getattr(window.runtime.switch_character, f"activate_{direction}")
                    activate.return_value = accepted
                    getattr(window, method)()
                    activate.assert_called_once_with(expected_profile=window.runtime.settings)
                    self.assertEqual(window.set_status.called, not accepted)
                    window.page.refresh_sessions_and_export.assert_not_called()

    def test_radial_game_selection_uses_canonical_worker_and_exact_source(self):
        window = self.controller()
        profile = window.runtime.settings
        profile.clients = [SimpleNamespace(index=1, handle=101),
                           SimpleNamespace(index=2, handle=202)]
        activate = window.runtime.switch_character.activate_by_index
        activate.return_value = True
        self.assertTrue(window.activate_radial_client(202, 999))
        activate.assert_called_once_with(
            2, expected_profile=profile, expected_handle=202, expected_source_hwnd=999,
        )
        activate.reset_mock()
        self.assertFalse(window.activate_radial_client(303, 999))
        window.runtime.mirror_armed = True
        self.assertFalse(window.activate_radial_client(202, 999))
        window.runtime.mirror_armed = False
        window.runtime.macro_lock.emergency_latched = True
        self.assertFalse(window.activate_radial_client(202, 999))
        activate.assert_not_called()

    def test_ui_navigation_refuses_stopped_unauthorized_or_disabled_runtime(self):
        for reason in ("running", "admin", "emergency", "reconfiguration", "disabled"):
            with self.subTest(reason=reason):
                window = self.controller()
                if reason == "running":
                    window.runtime._running = False
                elif reason == "admin":
                    window.runtime._admin_ok = False
                elif reason == "emergency":
                    window.runtime.macro_lock.emergency_latched = True
                elif reason == "reconfiguration":
                    window.runtime.macro_lock.should_stop.return_value = True
                else:
                    window.runtime.settings.switch_character_enabled = False
                window.next_character()
                window.previous_character()
                window.runtime.switch_character.activate_next.assert_not_called()
                window.runtime.switch_character.activate_previous.assert_not_called()
                self.assertEqual(window.set_status.call_count, 2)

    def test_roster_change_cancels_worker_before_reloading_destinations(self):
        for refresh in (False, True):
            with self.subTest(refresh=refresh):
                window = self.controller()
                window.roster = ((1, "Old", 101, 1),)
                window.page.session_identity_signature.return_value = ((1, "New", 202, 2),)
                order = []
                window.runtime.macro_lock.pause_for_reconfiguration.side_effect = (
                    lambda: order.append("pause")
                )
                window.runtime.emergency_stop.side_effect = lambda *_a, **_kw: order.append("stop")
                window.runtime.reload_hotkeys.side_effect = lambda *_a: order.append("reload")
                window.runtime.macro_lock.resume_after_reconfiguration.side_effect = (
                    lambda: order.append("resume")
                )
                if refresh:
                    self.assertTrue(window.reload_runtime())
                else:
                    window.sessions_changed()
                self.assertEqual(order, ["pause", "stop", "reload", "resume"])
                self.assertEqual(window.roster, ((1, "New", 202, 2),))
                window.runtime.emergency_stop.assert_called_once_with(
                    "reconfiguration Organizer", latch=False,
                )
                self.assertFalse(window._reconfiguring)

    def test_quick_actions_refuse_temporary_stop_before_scan(self):
        window = self.controller()
        window.runtime.macro_lock.should_stop.return_value = True
        self.assertFalse(window.launch_travel("/travel 1,2"))
        self.assertFalse(window.launch_auto_group([{"name": "Friend"}]))
        window.page.refresh_sessions_and_export.assert_not_called()
        window.runtime.launch_travel.assert_not_called()
        window.runtime.launch_auto_group.assert_not_called()

    def test_quick_actions_refuse_emergency_without_refresh(self):
        window = self.controller()
        window.runtime.macro_lock.emergency_latched = True
        self.assertFalse(window.launch_travel("/travel 1,2"))
        self.assertFalse(window.launch_auto_group([{"name": "Friend"}]))
        window.page.refresh_sessions_and_export.assert_not_called()
        window.runtime.launch_travel.assert_not_called()
        window.runtime.launch_auto_group.assert_not_called()

    def test_mirror_and_busy_worker_reject_order_changes_before_scanning(self):
        for count in (2, 4, 6, 8):
            for mirror in (True, False):
                with self.subTest(clients=count, mirror=mirror):
                    window = self.controller()
                    window.runtime.settings.clients = [Mock() for _ in range(count)]
                    window.runtime.mirror_armed = mirror
                    if not mirror:
                        window.runtime.macro_lock.active_label = "Auto groupe"
                    window.next_character()
                    window.previous_character()
                    window.runtime.switch_character.activate_next.assert_not_called()
                    window.runtime.switch_character.activate_previous.assert_not_called()
                    window.page.refresh_sessions_and_export.assert_not_called()
                    self.assertEqual(window.set_status.call_count, 2)

    def test_quick_actions_refuse_while_busy_before_refresh(self):
        for count in (2, 4, 6, 8):
            for label in ("Auto groupe", "Auto zaap", "Miroir", "Switch clique"):
                with self.subTest(clients=count, label=label):
                    window = self.controller()
                    window.runtime.settings.clients = [Mock() for _ in range(count)]
                    window.runtime.macro_lock.active_label = label
                    self.assertFalse(window.launch_zaap("/zaap 1,2"))
                    self.assertFalse(window.launch_auto_group([{"name": "Friend"}]))
                    window.page.refresh_sessions_and_export.assert_not_called()
                    window.runtime.launch_zaap.assert_not_called()
                    window.runtime.launch_auto_group.assert_not_called()

    def test_shutdown_refuses_new_work_even_during_refresh(self):
        for closing_at_start in (False, True):
            with self.subTest(closing_at_start=closing_at_start):
                window = self.controller()
                window.closing = closing_at_start
                window.page.refresh_sessions_and_export.side_effect = lambda **_: window.shutdown()
                self.assertFalse(window.launch_zaap("/zaap 1,2"))
                self.assertFalse(window.launch_auto_group([{"name": "Friend"}]))
                window.next_character()
                window.previous_character()
                window.runtime.launch_zaap.assert_not_called()
                window.runtime.launch_auto_group.assert_not_called()
                window.runtime.switch_character.activate_next.assert_not_called()
                window.runtime.switch_character.activate_previous.assert_not_called()
                if closing_at_start:
                    window.page.refresh_sessions_and_export.assert_not_called()
                else:
                    window.runtime.stop.assert_called_once_with()
                    window.page.startup_scan_timer.stop.assert_called_once_with()
                    window.page.stop_session_event_watcher.assert_called_once_with()
                    window.page._radial_controller.cancel.assert_called_once_with()

    def test_quick_actions_return_actual_runtime_admission(self):
        for accepted in (True, False):
            with self.subTest(accepted=accepted):
                window = self.controller()
                window.runtime.launch_zaap.return_value = accepted
                window.runtime.launch_auto_group.return_value = accepted
                self.assertIs(window.launch_zaap("/zaap 1,2"), accepted)
                self.assertIs(window.launch_auto_group([{"name": "Friend"}]), accepted)
                window.runtime.launch_zaap.assert_called_once_with(
                    "/zaap 1,2", click_position=None, click_ratios=None, refresh_settings=False,
                )
                window.runtime.launch_auto_group.assert_called_once_with([{"name": "Friend"}], refresh_settings=False)

    def test_runtime_stays_cold_without_first_detected_client(self):
        window = self.controller()
        window.runtime = None
        window.page.session_identity_signature.return_value = ()
        with patch("app.core.runtime_state.AtlasRuntime") as runtime:
            window.sessions_changed()
            runtime.assert_not_called()
            runtime.return_value._running = False
            window.page.session_identity_signature.return_value = ((1, "Example", 123, 456),)
            window.sessions_changed()
            window.sessions_changed()
            runtime.assert_called_once_with(window.set_status, window.update_runtime_badge)
            runtime.return_value.start.assert_called_once_with()
            runtime.return_value.reload_hotkeys.assert_not_called()

    def test_emergency_stop_latches_and_refused_mirror_never_lights_badge(self):
        window = self.controller()
        window.stop_runtime()
        window.stop_runtime(True)
        self.assertEqual(
            [call.kwargs["latch"] for call in window.runtime.emergency_stop.call_args_list],
            [True, False],
        )
        window.runtime.macro_lock.emergency_latched = True
        window.runtime.toggle_mirror.return_value = False
        self.assertFalse(window.toggle_mirror())
        window.page.set_runtime_active.assert_called_once_with(False)
        window.page.set_mirror_arm_active.assert_called_once_with(False)
        window.runtime.macro_lock.emergency_latched = False
        window.update_runtime_badge(True)
        window.page.set_runtime_active.assert_called_with(True)

    def test_relancer_requires_previous_worker_to_release_the_emergency_lock(self):
        for allowed in (False, True):
            with self.subTest(allowed=allowed):
                window = self.controller()
                window.runtime.macro_lock.resume_after_stop.return_value = allowed
                self.assertIs(window.reload_runtime(True), allowed)
                window.runtime.macro_lock.resume_after_stop.assert_called_once_with()
                if allowed:
                    window.runtime.reload_hotkeys.assert_called_once_with(True)
                else:
                    window.runtime.reload_hotkeys.assert_not_called()
                    window.page.set_runtime_active.assert_called_once_with(False)
                window.runtime.macro_lock.resume_after_stop.reset_mock()
                self.assertTrue(window.reload_runtime())
                window.runtime.macro_lock.resume_after_stop.assert_not_called()
                window.runtime.reload_hotkeys.assert_called_with(False)

    def test_travel_dispatch_requires_explicit_valid_coordinates(self):
        from app.pages.organizer_page import OrganizerPage

        window = self.controller()
        window.runtime.launch_travel.return_value = True
        page = SimpleNamespace(launch_travel_callback=window.launch_travel, status_callback=Mock())
        scenarios = [("1,2", False), ("1,2 ; /zaap 3,4", True), ("-01, +2", True)]
        for result in scenarios:
            with patch("app.pages.organizer_page.QInputDialog.getText", return_value=result):
                OrganizerPage.prompt_travel(page)
        window.runtime.launch_travel.assert_not_called()
        with patch("app.pages.organizer_page.QInputDialog.getText", return_value=(" -1, 2 ", True)):
            OrganizerPage.prompt_travel(page)
        window.runtime.launch_travel.assert_called_once_with("/travel -1,2", refresh_settings=False)

    def test_import_preserves_organizer_writes_and_leaves_atlas_source_intact(self):
        with tempfile.TemporaryDirectory() as temporary:
            local = Path(temporary)
            legacy, target = local / "Atlas/user", local / "Organizer/user"
            data = {
                "data/client_profiles.json": {"__vitesse_script__": "rapide"},
                "config/zaap_shortcuts.json": {"zaap_favorites": ["Astrub"]},
                "data/local/zaaps.json": {"zaaps": [{"label": "Astrub"}]},
                "data/local/network_character_bindings.json": {"characters": {"42": {"class_key": "cra"}}},
                "data/client_index.json": {"clients": [{"handle": 123}]},
                "data/local/quest_progress.json": {"character:42": [100]},
            }
            for relative, value in data.items():
                source = legacy / relative
                source.parent.mkdir(parents=True, exist_ok=True)
                source.write_text(json.dumps(value), encoding="utf-8")
            seed = local / "seed.json"
            seed.write_text('{"zaaps":[]}', encoding="utf-8")
            _prepare_user_files(target, legacy, seed)
            for relative, value in data.items():
                destination = target / relative
                if relative.endswith(("client_index.json", "quest_progress.json")):
                    self.assertFalse(destination.exists())
                else:
                    self.assertEqual(json.loads(destination.read_text(encoding="utf-8")), value)
            profile = target / "data/client_profiles.json"
            profile.write_text('{"setting":"organizer"}', encoding="utf-8")
            _prepare_user_files(target, legacy, seed)
            self.assertEqual(json.loads(profile.read_text(encoding="utf-8")), {"setting": "organizer"})
            for relative, value in data.items():
                self.assertEqual(json.loads((legacy / relative).read_text(encoding="utf-8")), value)

    def test_source_application_boots_from_an_unrelated_directory(self):
        entry = Path(__file__).resolve().parents[1] / "launch.py"
        with tempfile.TemporaryDirectory() as temporary:
            result = subprocess.run(
                [sys.executable, str(entry), "--smoke-test"],
                cwd=temporary, text=True, capture_output=True, timeout=30,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(list(Path(temporary).iterdir()), [])


if __name__ == "__main__":
    unittest.main()

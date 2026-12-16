from __future__ import annotations

import json
import os
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QLabel, QPushButton

from app.constants import KEY_DEBUG_MODE, KEY_PRIMARY_WINDOW, KEY_SESSION_ORDER
import app.pages.organizer_page as organizer
from app.services.character_order_service import CharacterOrderService


class OrganizerCharacterOrderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    @contextmanager
    def organizer_page(
        self,
        root: Path,
        payload: dict[str, object] | None = None,
        *,
        sessions_changed_callback=None,
    ):
        profile = root / "client_profiles.json"
        client_index = root / "client_index.json"
        client_ini = root / "client_index.ini"
        profile.write_text(json.dumps(payload or {}), encoding="utf-8")
        client_index.write_text(json.dumps({"clients": []}), encoding="utf-8")

        with (
            patch.object(organizer, "PROFILE_FILE", profile),
            patch.object(organizer, "CLIENT_INDEX_JSON", client_index),
            patch.object(organizer, "CLIENT_INDEX_INI", client_ini),
            patch.object(organizer, "scan_unity_sessions", return_value=[]),
            patch.object(organizer.UnityWindowEventWatcher, "start", return_value=None),
            patch.object(organizer.UnityWindowEventWatcher, "stop", return_value=None),
        ):
            page = organizer.OrganizerPage(
                lambda _text: None,
                lambda *_args: None,
                sessions_changed_callback=sessions_changed_callback,
            )
            try:
                yield page, profile, client_index
            finally:
                page.deleteLater()
                self.app.processEvents()

    def test_identical_index_export_skips_writes_and_repairs_external_changes(self):
        from app.pages.organizer import character_sessions

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            with self.organizer_page(root) as (page, _profile, index):
                page.sessions = page.build_session_slots([
                    {"nom": "Alpha - Iop", "hwnd": 101, "pid": 42},
                ])
                page.export_client_index()
                ini = root / "client_index.ini"
                initial = index.read_bytes()
                with (
                    patch.object(character_sessions, "write_json",
                                 wraps=character_sessions.write_json) as write_json,
                    patch.object(character_sessions, "write_text_atomic",
                                 wraps=character_sessions.write_text_atomic) as write_ini,
                ):
                    page.export_client_index()
                    write_json.assert_not_called()
                    write_ini.assert_not_called()
                    self.assertEqual(index.read_bytes(), initial)

                    ini.unlink()
                    page.export_client_index()
                    write_json.assert_called_once()
                    write_ini.assert_called_once()
                    self.assertTrue(ini.is_file())
                    write_json.reset_mock()
                    write_ini.reset_mock()

                    index.write_text("{}", encoding="utf-8")
                    page.export_client_index()
                    write_json.assert_called_once()
                    write_ini.assert_called_once()
                    self.assertEqual(json.loads(index.read_text(encoding="utf-8"))["count"], 1)
                    write_json.reset_mock()
                    write_ini.reset_mock()

                    page.profiles[KEY_DEBUG_MODE] = True
                    page.export_client_index()
                    write_json.assert_called_once()
                    write_ini.assert_called_once()
                    self.assertTrue(json.loads(index.read_text(encoding="utf-8"))["global_hotkeys"]["debug_enabled"])
                    write_json.reset_mock()
                    write_ini.reset_mock()

                    page.sessions = page.build_session_slots([])
                    page.export_client_index()
                    write_json.assert_called_once()
                    write_ini.assert_called_once()
                    self.assertEqual(json.loads(index.read_text(encoding="utf-8"))["clients"], [])

    def test_unchanged_quick_action_preflight_keeps_session_widgets(self):
        from app.pages.organizer import character_sessions

        with tempfile.TemporaryDirectory() as temporary:
            with self.organizer_page(Path(temporary)) as (page, _profile, _index):
                rows = [{"nom": "Alpha - Iop", "hwnd": 101, "pid": 42}]
                page.sessions = page.build_session_slots(rows)
                page.export_client_index()
                page.render_sessions()
                with (
                    patch.object(character_sessions.os, "name", "nt"),
                    patch.object(page, "_scan_unity_sessions", return_value=rows) as scan,
                    patch.object(page, "request_sessions_render") as render,
                ):
                    self.assertTrue(page.refresh_sessions_and_export(render=True))
                    scan.assert_called_once()
                    render.assert_not_called()
                    rows[0] = {"nom": "Alpha - Iop", "hwnd": 202, "pid": 43}
                    self.assertTrue(page.refresh_sessions_and_export(render=True))
                    render.assert_called_once()

    def test_build_slots_uses_canonical_order_before_previous_visual_slots(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            payload = {KEY_SESSION_ORDER: ["alpha", "beta", "gamma"]}
            with self.organizer_page(root, payload) as (page, _profile, _client_index):
                page.sessions = [
                    {"nom": "Gamma - Cra", "hwnd": 30},
                    {"nom": "Alpha - Iop", "hwnd": 10},
                ]

                ordered = page.build_session_slots(
                    [
                        {"nom": "Gamma - Cra", "hwnd": 300},
                        {"nom": "Alpha - Iop", "hwnd": 100},
                    ]
                )

                self.assertEqual(
                    [organizer.session_name(row) for row in ordered[:2]],
                    ["Alpha - Iop", "Gamma - Cra"],
                )
                self.assertEqual(len(ordered), organizer.SESSION_SLOT_COUNT)
                self.assertEqual(
                    page.character_order_service.load_order(),
                    ("alpha", "beta", "gamma"),
                )

    def test_sparse_slot_seven_survives_rescan_without_changing_slot_hotkeys(self):
        with tempfile.TemporaryDirectory() as temporary:
            with self.organizer_page(Path(temporary)) as (page, profile, index):
                page.sessions = page.build_session_slots([
                    {"nom": "Alpha - Iop", "hwnd": 101},
                    {"nom": "Beta - Cra", "hwnd": 202},
                ])
                page.render_sessions()
                # All eight slots are permanently visible; no expand/collapse.
                self.assertEqual(len(page.session_slot_widgets), 8)
                self.assertFalse(hasattr(page.sessions_panel, "expand_button"))
                page.reorder_session(0, 7)
                self.assertEqual(organizer.session_name(page.sessions[7]), "Alpha - Iop")
                self.assertEqual(len(page.session_slot_widgets), 8)
                self.assertEqual(
                    json.loads(index.read_text(encoding="utf-8"))["clients"][-1]["slot"], 8
                )
                page.profiles = page.load_profiles()
                page.sessions = page.build_session_slots([
                    {"nom": "Beta - Cra", "hwnd": 303},
                    {"nom": "Alpha - Iop", "hwnd": 404},
                ])
                self.assertEqual(organizer.session_name(page.sessions[7]), "Alpha - Iop")
                self.assertEqual(organizer.session_name(page.sessions[1]), "Beta - Cra")
                self.assertEqual(
                    json.loads(profile.read_text(encoding="utf-8"))
                    ["__organizer_slot_assignments__"][7], "alpha",
                )

    def test_apply_saved_order_uses_canonical_order_without_clearing_current_sessions(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            payload = {KEY_SESSION_ORDER: ["alpha", "beta"]}
            with self.organizer_page(root, payload) as (page, profile, client_index):
                page.sessions = page.build_session_slots(
                    [
                        {"nom": "Alpha - Iop", "hwnd": 101, "pid": 11},
                        {"nom": "Beta - Cra", "hwnd": 202, "pid": 22},
                    ]
                )
                current_sessions = list(page.sessions)

                other_instance = CharacterOrderService(profile)
                self.assertTrue(other_instance.save_labels(["Beta", "Alpha"]))
                page.profiles = page.load_profiles()

                reordered = page.apply_saved_session_order(current_sessions)

                self.assertEqual(
                    [organizer.clean_auto_group_name(organizer.session_name(row)) for row in page.sessions[:2]],
                    ["Alpha", "Beta"],
                )
                self.assertEqual(
                    [organizer.clean_auto_group_name(organizer.session_name(row)) for row in reordered[:2]],
                    ["Beta", "Alpha"],
                )

                page.sessions = reordered
                page.export_client_index()

                self.assertEqual(
                    page.character_order_service.load_order(),
                    ("beta", "alpha"),
                )
                exported = json.loads(client_index.read_text(encoding="utf-8"))
                self.assertEqual(
                    [row["character_name"] for row in exported["clients"]],
                    ["Beta", "Alpha"],
                )

    def test_offline_character_keeps_anchor_and_new_character_is_appended(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            payload = {KEY_SESSION_ORDER: ["alpha", "beta", "gamma"]}
            with self.organizer_page(root, payload) as (page, profile, _client_index):
                page.sessions = page.build_session_slots(
                    [
                        {"nom": "Delta - Cra", "hwnd": 40},
                        {"nom": "Gamma - Sadida", "hwnd": 30},
                        {"nom": "Alpha - Iop", "hwnd": 10},
                    ]
                )

                self.assertEqual(
                    [organizer.clean_auto_group_name(organizer.session_name(row)) for row in page.sessions[:3]],
                    ["Alpha", "Gamma", "Delta"],
                )

                page.export_client_index()

                self.assertEqual(
                    page.character_order_service.load_order(),
                    ("alpha", "beta", "gamma", "delta"),
                )
                persisted = json.loads(profile.read_text(encoding="utf-8"))
                self.assertEqual(
                    persisted[KEY_SESSION_ORDER],
                    ["alpha", "beta", "gamma", "delta"],
                )

    def test_organizer_reorder_updates_canonical_order_and_notifies_shell(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            notifications: list[bool] = []
            payload = {KEY_SESSION_ORDER: ["alpha", "beta", "gamma"]}
            with self.organizer_page(
                root,
                payload,
                sessions_changed_callback=lambda: notifications.append(True),
            ) as (page, _profile, _client_index):
                page.sessions = page.build_session_slots(
                    [
                        {"nom": "Gamma - Cra", "hwnd": 30},
                        {"nom": "Alpha - Iop", "hwnd": 10},
                    ]
                )
                page._last_notified_session_signature = page.session_identity_signature()

                page.reorder_session(0, 1)

                self.assertEqual(
                    [organizer.clean_auto_group_name(organizer.session_name(row)) for row in page.sessions[:2]],
                    ["Gamma", "Alpha"],
                )
                self.assertEqual(
                    page.character_order_service.load_order(),
                    ("gamma", "beta", "alpha"),
                )
                self.assertEqual(notifications, [True])

    def test_sparse_legacy_order_keeps_slot_hotkey_migration_without_becoming_canonical_slots(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            legacy_order = ["Alpha", "", "Beta", "", "", "", "", ""]
            payload = {
                KEY_SESSION_ORDER: legacy_order,
                "Alpha": "F5",
                "Beta": "F7",
            }
            with self.organizer_page(root, payload) as (page, profile, _client_index):
                self.assertEqual(page.slot_hotkey_label(0), "F5")
                self.assertEqual(page.slot_hotkey_label(2), "F7")
                self.assertEqual(
                    page.character_order_service.load_order(),
                    ("alpha", "beta"),
                )
                self.assertEqual(page.profiles[KEY_SESSION_ORDER], ["alpha", "beta"])

                persisted = json.loads(profile.read_text(encoding="utf-8"))
                self.assertEqual(persisted[KEY_SESSION_ORDER], legacy_order)

    def test_saving_other_organizer_settings_does_not_overwrite_newer_canonical_order(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            payload = {KEY_SESSION_ORDER: ["alpha", "beta", "gamma"]}
            with self.organizer_page(root, payload) as (page, profile, _client_index):
                other_instance = CharacterOrderService(profile)
                self.assertTrue(other_instance.save_labels(["Gamma", "Alpha", "Beta"]))
                self.assertEqual(
                    other_instance.load_order(),
                    ("gamma", "alpha", "beta"),
                )

                page.profiles[KEY_DEBUG_MODE] = True
                page.save_profiles(page.profiles)

                persisted = json.loads(profile.read_text(encoding="utf-8"))
                self.assertEqual(
                    persisted[KEY_SESSION_ORDER],
                    ["gamma", "alpha", "beta"],
                )
                self.assertTrue(persisted[KEY_DEBUG_MODE])

    def test_primary_character_rebinds_to_new_hwnd_by_verified_identity(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            bindings = root / "network_character_bindings.json"
            bindings.write_text(
                json.dumps(
                    {
                        "characters": {
                            "77": {
                                "name": "Alpha",
                                "class_key": "iop",
                                "pid": 111,
                                "source": "verified_network_identity",
                            }
                        }
                    }
                ),
                encoding="utf-8",
            )
            with self.organizer_page(root) as (page, profile, client_index):
                page.network_character_bindings_file = bindings
                page.sessions = page.build_session_slots(
                    [{"nom": "Alpha - Iop", "hwnd": 101, "pid": 111}]
                )
                page.set_primary_window(page.sessions[0])

                self.assertEqual(page.profiles[KEY_PRIMARY_WINDOW], "character:77")

                bindings.write_text(
                    json.dumps(
                        {
                            "characters": {
                                "77": {
                                    "name": "Alpha",
                                    "class_key": "iop",
                                    "pid": 222,
                                    "source": "verified_network_identity",
                                }
                            }
                        }
                    ),
                    encoding="utf-8",
                )
                page.profiles = page.load_profiles()
                page.sessions = page.build_session_slots(
                    [{"nom": "Alpha - Iop", "hwnd": 909, "pid": 222}]
                )
                page.export_client_index()

                exported = json.loads(client_index.read_text(encoding="utf-8"))
                self.assertEqual(exported["global_hotkeys"]["primary_handle"], 909)
                self.assertTrue(exported["clients"][0]["primary"])
                self.assertEqual(exported["clients"][0]["character_key"], "character:77")
                self.assertEqual(
                    json.loads(profile.read_text(encoding="utf-8"))[KEY_PRIMARY_WINDOW],
                    "character:77",
                )

    def test_reused_pid_cannot_bind_primary_to_another_character(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            bindings = root / "network_character_bindings.json"
            bindings.write_text(
                json.dumps({
                    "characters": {
                        "77": {
                            "name": "Beta", "class_key": "cra", "pid": 111,
                            "source": "verified_network_identity",
                        },
                    },
                }),
                encoding="utf-8",
            )
            with self.organizer_page(root) as (page, _profile, _client_index):
                page.network_character_bindings_file = bindings
                page.sessions = page.build_session_slots(
                    [{"nom": "Alpha - Iop", "hwnd": 909, "pid": 111}]
                )
                # Stale Beta PID must not silently select Beta for Alpha.
                self.assertEqual(
                    page.verified_character_token_for_session(page.sessions[0]), ""
                )
                page.set_primary_window(page.sessions[0])
                self.assertEqual(
                    page.profiles[KEY_PRIMARY_WINDOW], "name-class:alpha:iop"
                )

    def test_primary_character_fails_closed_for_ambiguous_name_and_class(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            statuses: list[str] = []
            with self.organizer_page(root) as (page, _profile, _client_index):
                page.status_callback = statuses.append
                page.network_character_bindings_file = root / "missing-bindings.json"
                page.sessions = page.build_session_slots(
                    [
                        {"nom": "Same - Cra", "hwnd": 101, "pid": 111},
                        {"nom": "Same - Cra", "hwnd": 202, "pid": 222},
                    ]
                )

                page.set_primary_window(page.sessions[0])

                self.assertEqual(page.profiles[KEY_PRIMARY_WINDOW], "")
                self.assertIn("identité ambiguë", statuses[-1])


    def test_organizer_portrait_hint_does_not_claim_verified_character(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            bindings = root / "network_character_bindings.json"
            with self.organizer_page(root) as (page, _profile, _client_index):
                page.network_character_bindings_file = bindings
                page.sessions = page.build_session_slots(
                    [{"nom": "Alice - Feca", "hwnd": 101, "pid": 202}]
                )
                page.render_sessions()
                labels = page.sessions_panel.findChildren(QLabel)
                self.assertIn(
                    "Feca (titre Unity, non vérifié)",
                    [label.toolTip() for label in labels],
                )
                self.assertEqual(
                    page.verified_character_token_for_session(page.sessions[0]), ""
                )

                bindings.write_text(
                    json.dumps({"characters": {"7": {
                        "name": "Alice", "class_key": "feca", "pid": 202,
                        "source": "verified_network_identity",
                    }}}),
                    encoding="utf-8",
                )
                page.render_sessions()
                labels = page.sessions_panel.findChildren(QLabel)
                self.assertIn("Feca", [label.toolTip() for label in labels])



    def test_client_index_retains_raw_window_title_without_using_it_as_identity(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            with self.organizer_page(root) as (page, _profile, index):
                page.sessions = page.build_session_slots([{
                    "nom": "Alice - Feca 1",
                    "detected_title": "Alice - Feca",
                    "raw_title": "Alice - Feca - Release 77",
                    "hwnd": 501, "pid": 502,
                }])
                page.export_client_index()
                client = json.loads(index.read_text(encoding="utf-8"))["clients"][0]
                self.assertEqual(client["raw_title"], "Alice - Feca - Release 77")
                self.assertEqual(client["pid"], 502)
                self.assertEqual(client["handle"], 501)
                self.assertEqual(client["character_key"], "")



    def test_duplicate_live_names_cannot_share_one_network_identity(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            bindings = root / "network_character_bindings.json"
            bindings.write_text(
                json.dumps({"characters": {"77": {
                    "name": "Alpha", "class_key": "iop", "pid": 101,
                    "source": "verified_network_identity",
                }}}),
                encoding="utf-8",
            )
            with self.organizer_page(root) as (page, _profile, client_index):
                page.network_character_bindings_file = bindings
                page.sessions = page.build_session_slots([
                    {"nom": "Alpha - Iop 1", "hwnd": 11, "pid": 101},
                    {"nom": "Alpha - Iop 2", "hwnd": 22, "pid": 102},
                ])
                self.assertEqual(
                    [page.verified_character_token_for_session(row)
                     for row in page.sessions[:2]],
                    ["", ""],
                )
                page.export_client_index()
                exported = json.loads(client_index.read_text(encoding="utf-8"))
                self.assertEqual(
                    [row["character_key"] for row in exported["clients"]],
                    ["", ""],
                )
                page.sessions = page.build_session_slots([
                    {"nom": "Alpha - Iop", "hwnd": 33, "pid": 105}
                ])
                self.assertEqual(
                    page.verified_character_token_for_session(page.sessions[0]),
                    "character:77",
                )



    def test_first_slot_master_persists_after_reorder_and_window_reconnect(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            bindings = root / "network_character_bindings.json"
            bindings.write_text(
                json.dumps({"characters": {
                    "77": {
                        "name": "Alpha", "class_key": "iop",
                        "pid": 101, "source": "verified_network_identity",
                    },
                    "88": {
                        "name": "Beta", "class_key": "cra",
                        "pid": 202, "source": "verified_network_identity",
                    },
                }}), encoding="utf-8",
            )
            with self.organizer_page(root) as (page, profile, client_index):
                page.network_character_bindings_file = bindings
                page.sessions = page.build_session_slots([
                    {"nom": "Alpha - Iop", "hwnd": 10, "pid": 101},
                    {"nom": "Beta - Cra", "hwnd": 20, "pid": 202},
                ])
                page.export_client_index()
                page.render_sessions()
                # The removed favorite buttons must not retain an invisible
                # clickable widget or a reserved column in any slot.
                self.assertFalse(any(
                    b.objectName() in ("FavoriteButton", "FavoriteButtonActive")
                    for b in page.sessions_panel.findChildren(QPushButton)
                ))
                self.assertIsNotNone(
                    page.session_slot_widgets[0][0].findChild(QLabel, "PrimarySlotIndicator")
                )
                self.assertIsNone(
                    page.session_slot_widgets[1][0].findChild(QLabel, "PrimarySlotIndicator")
                )
                self.assertEqual(
                    json.loads(profile.read_text(encoding="utf-8"))[KEY_PRIMARY_WINDOW],
                    "character:77",
                )
                # Reorder must change the canonical master automatically;
                # there is no second editable/hidden favorite to retain.
                page.reorder_session(0, 1)
                self.assertEqual(
                    json.loads(profile.read_text(encoding="utf-8"))[KEY_PRIMARY_WINDOW],
                    "character:88",
                )
                bindings.write_text(
                    json.dumps({"characters": {
                        "77": {
                            "name": "Alpha", "class_key": "iop", "pid": 303,
                            "source": "verified_network_identity",
                        },
                        "88": {
                            "name": "Beta", "class_key": "cra", "pid": 202,
                            "source": "verified_network_identity",
                        },
                    }}), encoding="utf-8",
                )
                page.profiles = page.load_profiles()
                page.sessions = page.build_session_slots([
                    {"nom": "Beta - Cra", "hwnd": 20, "pid": 202},
                    {"nom": "Alpha - Iop", "hwnd": 30, "pid": 303},
                ])
                page.export_client_index()
                page.render_sessions()
                clients = json.loads(client_index.read_text(encoding="utf-8"))["clients"]
                self.assertEqual(
                    [client["character_key"] for client in clients],
                    ["character:88", "character:77"],
                )
                self.assertEqual([client["primary"] for client in clients], [True, False])
                self.assertEqual(
                    json.loads(profile.read_text(encoding="utf-8"))[KEY_PRIMARY_WINDOW],
                    "character:88",
                )
                self.assertIsNotNone(
                    page.session_slot_widgets[0][0].findChild(QLabel, "PrimarySlotIndicator")
                )
                self.assertIsNone(
                    page.session_slot_widgets[1][0].findChild(QLabel, "PrimarySlotIndicator")
                )


if __name__ == "__main__":
    unittest.main()

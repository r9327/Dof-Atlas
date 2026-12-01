"""Regression proof: Home redraw does not regenerate identical Qt icons."""
from __future__ import annotations

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock, patch

from PySide6.QtCore import QEvent, QCoreApplication
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QApplication, QComboBox, QStackedWidget, QWidget
from main import AtlasWindow


class HomeCharacterComboCacheTests(unittest.TestCase):
    def test_unknown_profile_class_uses_only_an_unambiguous_live_title_for_portrait(self):
        shell = SimpleNamespace(home_page=SimpleNamespace(
            _local_dofus_sessions=("Panda - Pandawa", "Enu - Enutrof"),
        ))
        with patch("main.local_character_preview", return_value=("Panda", "pandawa.png")) as preview:
            self.assertEqual(AtlasWindow.character_icon_path(shell, "PANDA"), "pandawa.png")
            preview.assert_called_once_with("Panda - Pandawa")
            preview.reset_mock()
            shell.home_page._local_dofus_sessions += ("Panda - Sacrieur",)
            self.assertNotEqual(AtlasWindow.character_icon_path(shell, "Panda"), "pandawa.png")
            preview.assert_not_called()

    def test_local_window_updates_stop_with_background_services(self):
        shell = SimpleNamespace(
            _background_services_stopped=False, page_factories={}, refresh_global_characters=Mock(),
        )
        AtlasWindow.on_local_dofus_sessions_changed(shell, ("Panda - Pandawa",))
        shell._background_services_stopped = True
        AtlasWindow.on_local_dofus_sessions_changed(shell, ())
        shell.refresh_global_characters.assert_called_once_with(
            allow_default_selection=False, network_refresh=True,
        )

    def test_discovered_clients_enable_configured_global_wheel_from_home(self):
        from app.constants import KEY_RADIAL_ENABLED, KEY_RADIAL_HOTKEY

        shell = SimpleNamespace(
            _background_services_stopped=False, page_factories={"Organizer": Mock()},
            refresh_global_characters=Mock(), ensure_page_loaded=Mock(),
        )
        with patch("main.read_json", return_value={KEY_RADIAL_HOTKEY: "F2", KEY_RADIAL_ENABLED: False}):
            AtlasWindow.on_local_dofus_sessions_changed(shell, ("Panda - Pandawa",))
        shell.ensure_page_loaded.assert_not_called()
        with patch("main.read_json", return_value={KEY_RADIAL_HOTKEY: "F2"}):
            AtlasWindow.on_local_dofus_sessions_changed(shell, ())
            AtlasWindow.on_local_dofus_sessions_changed(shell, ("Panda - Pandawa",))
        shell.ensure_page_loaded.assert_called_once_with("Organizer")

    def test_selecting_an_offline_profile_updates_home_and_survives_refresh(self):
        QApplication.instance() or QApplication([])
        active = SimpleNamespace(key="character:1", label="Panda", class_key="pandawa")
        offline = SimpleNamespace(key="character:2", label="Enu", class_key="enutrof")
        combo = QComboBox()
        shell = SimpleNamespace(
            current_character_key=active.key,
            current_character_label=active.label,
            character_combo=combo,
            _known_characters=lambda: [active, offline],
            _connected_characters=lambda rows: [active],
            home_page=SimpleNamespace(set_character=Mock()),
            character_icon_path=lambda label, class_key="": "",
            persist_selected_character=Mock(),
            sync_selected_character_to_pages=Mock(),
            _refresh_visible_guide_connections=Mock(),
            _refresh_runtime_hotkeys_for_client_mapping=Mock(),
        )
        combo.currentIndexChanged.connect(lambda _: AtlasWindow.on_global_character_changed(shell))

        AtlasWindow.refresh_global_characters(shell)
        combo.setCurrentIndex(1)
        shell.home_page.set_character.assert_called_with("character:2", "Enu", "")
        AtlasWindow.refresh_global_characters(shell, network_refresh=True)

        self.assertEqual(combo.currentText(), "Enu")
        self.assertEqual(shell.current_character_key, "character:2")
        self.assertEqual(shell.characters, [active])

    def test_windows_are_selectable_as_previews_before_profile_verification(self):
        QApplication.instance() or QApplication([])
        combo = QComboBox()
        shell = SimpleNamespace(
            current_character_key="",
            current_character_label="",
            character_combo=combo,
            _known_characters=lambda: [],
            _connected_characters=lambda rows: [],
            home_page=SimpleNamespace(
                _local_dofus_sessions=("Panda - Pandawa", "Enu - Enutrof"),
                set_character=Mock(),
            ),
            character_icon_path=lambda label, class_key="": "",
            persist_selected_character=Mock(),
            sync_selected_character_to_pages=Mock(),
            _refresh_visible_guide_connections=Mock(),
            _refresh_runtime_hotkeys_for_client_mapping=Mock(),
        )
        combo.currentIndexChanged.connect(lambda _: AtlasWindow.on_global_character_changed(shell))
        with patch("app.pages.organizer_icon_cache.cached_class_icon_path_for_window_name", return_value=None):
            AtlasWindow.refresh_global_characters(shell, network_refresh=True)
            self.assertEqual(combo.count(), 2)
            combo.setCurrentIndex(1)
            shell.home_page.set_character.assert_called_with("", "Enu", "")
            AtlasWindow.refresh_global_characters(shell, network_refresh=True)

        self.assertEqual(combo.currentText(), "Enu")
        self.assertEqual(shell.current_character_key, "")
        shell.persist_selected_character.assert_not_called()

        verified = SimpleNamespace(key="character:1", label="Panda", class_key="pandawa")
        shell._known_characters = lambda: [verified]
        shell._connected_characters = lambda rows: rows
        AtlasWindow.refresh_global_characters(shell, network_refresh=True)
        self.assertEqual(combo.count(), 2)
        self.assertEqual(combo.currentText(), "Enu")
        self.assertEqual(shell.current_character_key, "")

        combo.setCurrentIndex(0)
        self.assertEqual(shell.current_character_key, "character:1")
        # This suite also runs on the lean CI checkout without class image LFS.
        with TemporaryDirectory() as directory:
            portrait = Path(directory) / "enutrof.png"
            pixels = QPixmap(8, 8)
            pixels.fill()
            self.assertTrue(pixels.save(str(portrait)))
            with patch("app.pages.organizer_icon_cache.cached_class_icon_path_for_window_name",
                       return_value=portrait):
                combo.setCurrentIndex(1)
                AtlasWindow.refresh_global_characters(shell, network_refresh=True)
                self.assertEqual(combo.currentText(), "Enu")
                shell.home_page.set_character.assert_called_with("", "Enu", str(portrait))
                self.assertFalse(combo.itemIcon(1).isNull())

    def test_same_character_rows_reuse_combo_but_selection_and_runtime_stay_live(self):
        QApplication.instance() or QApplication([])
        one = SimpleNamespace(key="character:1", label="Panda", class_key="pandawa")
        two = SimpleNamespace(key="character:2", label="Enu", class_key="enutrof")
        combo = Mock()
        combo.blockSignals.return_value = False
        combo.count.return_value = 1
        fake = SimpleNamespace(
            current_character_key="character:1",
            current_character_label="Panda",
            character_combo=combo,
            _known_characters=lambda: [one, two],
            _connected_characters=lambda rows: rows,
            character_icon_path=lambda label, class_key="": f"/fake/{class_key}.png",
            persist_selected_character=Mock(),
            home_page=SimpleNamespace(set_character=Mock()),
            sync_selected_character_to_pages=Mock(),
            _refresh_runtime_hotkeys_for_client_mapping=Mock(),
        )
        with patch("main.record_validation"):
            AtlasWindow.refresh_global_characters(fake)
            self.assertEqual(combo.addItem.call_count, 2)
            self.assertEqual(combo.clear.call_count, 1)

            # A second Home visit must not regenerate or drop the same icons.
            AtlasWindow.refresh_global_characters(fake)
            self.assertEqual(combo.addItem.call_count, 2)
            self.assertEqual(combo.clear.call_count, 1)
            self.assertEqual(fake._refresh_runtime_hotkeys_for_client_mapping.call_count, 2)

            # Selection may change without forcing icon/item reconstruction.
            fake.current_character_key = "character:2"
            AtlasWindow.refresh_global_characters(fake)
            combo.setCurrentIndex.assert_called_with(1)
            self.assertEqual(combo.clear.call_count, 1)

            # A verified class/icon change must still rebuild the items.
            two.class_key = "ecaflip"
            AtlasWindow.refresh_global_characters(fake)
            self.assertEqual(combo.clear.call_count, 2)
            self.assertEqual(combo.addItem.call_count, 4)
            self.assertEqual(fake.current_character_key, "character:2")


class ShellWorldScanHibernationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        # Qt widgets require a living QApplication even when a single test is
        # selected directly by the targeted Windows workflow.
        cls.app = QApplication.instance() or QApplication([])

    def test_home_eviction_preserves_world_state_only_when_idle(self):
        state = {
            "view_key": "world-a", "world_name": "Astrub",
            "history": ("world-b",), "select_coord": (1, -2),
        }
        scan = SimpleNamespace(export_lightweight_navigation_state=Mock(return_value=state))
        home = QWidget()
        stack = QStackedWidget()
        stack.addWidget(home)
        stack.setCurrentWidget(home)
        factory = Mock()
        release = Mock()
        fake = SimpleNamespace(
            stack=stack,
            pending_page_name="",
            page_widgets={"Scan Monde": scan, "Home": home},
            page_factories={},
            _world_scan_return_state=None,
            create_world_scan_page=factory,
            release_reconstructible_page=release,
        )
        AtlasWindow._hibernate_world_scan_on_home(fake)
        self.assertEqual(fake._world_scan_return_state, state)
        release.assert_called_once_with("Scan Monde", factory)

        release.reset_mock()
        scan.export_lightweight_navigation_state.return_value = None
        AtlasWindow._hibernate_world_scan_on_home(fake)
        release.assert_not_called()

        fake.page_factories["Scan Monde"] = factory
        AtlasWindow._hibernate_world_scan_on_home(fake)
        release.assert_not_called()

        # A late worker completion must not evict a page the player reopened.
        fake.page_factories.clear()
        scan.export_lightweight_navigation_state.return_value = state
        new_active = QWidget()
        stack.addWidget(new_active)
        stack.setCurrentWidget(new_active)
        AtlasWindow._hibernate_world_scan_on_home(fake)
        release.assert_not_called()
        stack.deleteLater()

    def test_finished_worker_eviction_only_when_home_is_current(self):
        home, other = QWidget(), QWidget()
        stack = QStackedWidget()
        stack.addWidget(home)
        stack.addWidget(other)
        scheduler = Mock()
        fake = SimpleNamespace(
            stack=stack,
            page_widgets={"Home": home},
            _schedule_owned_callback=scheduler,
            _hibernate_world_scan_on_home=Mock(),
        )
        try:
            stack.setCurrentWidget(other)
            AtlasWindow._on_world_scan_load_finished(fake, 1, {})
            scheduler.assert_not_called()
            stack.setCurrentWidget(home)
            AtlasWindow._on_world_scan_load_finished(fake, 2, {})
            scheduler.assert_called_once_with(0, fake._hibernate_world_scan_on_home)
        finally:
            stack.deleteLater()

    def test_page_factory_rehydrates_only_the_saved_map_navigation(self):
        saved = {"view_key": "world-a", "history": (), "select_coord": (1, -2)}
        panel = Mock(spec=["restore_navigation_state", "cartographyLoadFinished"])
        fake = SimpleNamespace(
            _world_scan_return_state=saved,
            set_status=Mock(),
            _on_world_scan_load_finished=Mock(),
        )
        with patch("app.ui.world_scan_panel.WorldScanPanel", return_value=panel) as ctor:
            self.assertIs(AtlasWindow.create_world_scan_page(fake), panel)
        ctor.assert_called_once_with(fake.set_status)
        panel.cartographyLoadFinished.connect.assert_called_once_with(fake._on_world_scan_load_finished)
        panel.restore_navigation_state.assert_called_once_with(saved)
        self.assertIsNone(fake._world_scan_return_state)


class ShellTransientPlaceholderReleaseTests(unittest.TestCase):
    def test_home_releases_only_dynamic_placeholders_not_almanax_or_real_pages(self):
        QApplication.instance() or QApplication([])
        stack = QStackedWidget()
        home, almanax, real = QWidget(), QWidget(), QWidget()
        stubs = [QWidget(), QWidget()]
        names = ["Home", "Almanax", "Craft", "Placeholder::Ocre", "Placeholder::Chasse"]
        widgets = [home, almanax, real, *stubs]
        for widget in widgets:
            stack.addWidget(widget)
        stack.setCurrentWidget(home)
        page_widgets = dict(zip(names, widgets))
        fake = SimpleNamespace(
            stack=stack,
            page_widgets=page_widgets,
            page_nav_group={name: "Outils" for name in names},
            page_indexes={name: stack.indexOf(widget) for name, widget in page_widgets.items()},
            page_factories={},
            pages=list(zip(names, widgets)),
        )
        fake.rebuild_page_indexes = lambda: setattr(
            fake, "page_indexes",
            {name: stack.indexOf(widget) for name, widget in fake.page_widgets.items()}
        )
        try:
            AtlasWindow.release_transient_placeholders(fake)
            QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
            self.assertEqual(stack.count(), 3)
            self.assertEqual(set(fake.page_widgets), {"Home", "Almanax", "Craft"})
            self.assertEqual(fake.page_indexes["Craft"], stack.indexOf(real))
            self.assertNotIn("Placeholder::Ocre", fake.page_nav_group)
            # Re-entry creates only the single chosen placeholder anew.
            self.assertIs(stack.currentWidget(), home)
        finally:
            stack.deleteLater()
            QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)


class EncyclopediaThreadLifecycleTests(unittest.TestCase):
    def test_home_prunes_completed_workers_even_without_another_warmup(self):
        from threading import Event, Thread
        from app.modules.encyclopedia.views.memory_bound_encyclopedia_page import (
            EncyclopediaPage,
        )

        finished = Thread(target=lambda: None, name="finished-at-Home")
        finished.start()
        finished.join(timeout=2)
        self.assertFalse(finished.is_alive())
        live_exit = Event()
        live_entered = Event()

        def ongoing():
            live_entered.set()
            live_exit.wait(2)

        live = Thread(target=ongoing, name="still-running-at-Home")
        live.start()
        self.assertTrue(live_entered.wait(2))
        owner = SimpleNamespace(_runtime_threads=[finished, live])
        try:
            EncyclopediaPage._prune_finished_runtime_threads(owner)
            self.assertEqual(owner._runtime_threads, [live])
        finally:
            live_exit.set()
            live.join(timeout=2)

    def test_repeated_warmups_prune_finished_thread_handles(self):
        from threading import Event
        from app.modules.encyclopedia.views.encyclopedia_page import (
            _join_runtime_threads, _start_runtime_thread,
        )

        owner = SimpleNamespace(_runtime_threads=[])
        first_done = Event()
        _start_runtime_thread(owner, first_done.set, "finished-worker")
        self.assertTrue(first_done.wait(2))
        _join_runtime_threads(owner._runtime_threads)
        self.assertEqual(len(owner._runtime_threads), 1)
        self.assertFalse(owner._runtime_threads[0].is_alive())

        running_release = Event()
        running_entered = Event()
        running_completed = Event()

        def running_worker():
            running_entered.set()
            if running_release.wait(2):
                running_completed.set()

        _start_runtime_thread(owner, running_worker, "running-worker")
        self.assertTrue(running_entered.wait(2))
        # A completed predecessor was removed while this active worker remains.
        self.assertEqual(len(owner._runtime_threads), 1)
        self.assertTrue(owner._runtime_threads[0].is_alive())
        second_done = Event()
        _start_runtime_thread(owner, second_done.set, "second-worker")
        self.assertEqual(len(owner._runtime_threads), 2)
        self.assertTrue(second_done.wait(2))
        running_release.set()
        _join_runtime_threads(owner._runtime_threads)
        self.assertTrue(running_completed.is_set())
        # All old workers ended, but closeEvent can still join a new active one.
        final_done = Event()
        _start_runtime_thread(owner, final_done.set, "next-worker")
        self.assertEqual(len(owner._runtime_threads), 1)
        self.assertTrue(final_done.wait(2))
        _join_runtime_threads(owner._runtime_threads)


if __name__ == "__main__":
    unittest.main()

from __future__ import annotations

import os
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

import main
from app.pages.craft_page import CraftPage


class CraftMinimalLazyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def test_deferred_constructor_builds_shell_without_loading_data(self) -> None:
        with (
            patch.object(CraftPage, "load_items") as load_items,
            patch.object(CraftPage, "load_leveling_guides") as load_guides,
            patch.object(CraftPage, "load_jobs") as load_jobs,
            patch.object(CraftPage, "load_selection") as load_selection,
        ):
            page = CraftPage(Mock(), defer_runtime=True)

        load_items.assert_not_called()
        load_guides.assert_not_called()
        load_jobs.assert_not_called()
        load_selection.assert_not_called()
        self.assertFalse(page._runtime_ready)
        self.assertEqual(page.results.count(), 1)
        from app.ui.unity_palette import UNITY_SPACING_PX
        self.assertEqual(page.craft_body.spacing(), UNITY_SPACING_PX["sm"])
        self.assertEqual(page.global_scroll.widget().layout().spacing(), UNITY_SPACING_PX["sm"])
        for panel in (page.craft_left_panel, page.craft_right_panel, page.jobs_panel):
            layout = panel.layout()
            self.assertEqual(layout.spacing(), UNITY_SPACING_PX["sm"])
            margins = layout.contentsMargins()
            self.assertEqual(
                (margins.left(), margins.top(), margins.right(), margins.bottom()),
                (UNITY_SPACING_PX["md"],) * 4,
            )
        self.assertEqual(page.job_grid.spacing(), UNITY_SPACING_PX["xs"])
        page.deleteLater()

    def test_shell_and_page_share_one_preload_readiness_rule(self) -> None:
        from app.craft_preload import craft_preload_ready

        cases = {
            "eager items": ({"items": [{"id": 1}]}, True),
            "lazy prepared": ({"items": [], "_lazy_items": True, "_prepared": True}, True),
            "lazy unprepared": ({"items": [], "_lazy_items": True, "_prepared": False}, False),
            "empty eager": ({"items": []}, False),
            "errors": ({"items": [{"id": 1}], "errors": ["boom"]}, False),
            "skipped": ({"items": [{"id": 1}], "_skipped_reason": "absent"}, False),
            "no items list": ({"items": None}, False),
            "not a dict": (None, False),
        }
        for label, (payload, expected) in cases.items():
            with self.subTest(label):
                self.assertIs(craft_preload_ready(payload), expected)
                captured = {}

                class Page:
                    def __init__(self, _status_callback, **kwargs) -> None:
                        captured.update(kwargs)

                shell = SimpleNamespace(
                    preload_results={"craft": payload},
                    start_preload=Mock(),
                    set_status=Mock(),
                )
                with patch.object(main, "CraftPage", Page):
                    main.AtlasWindow.create_craft_page(shell)
                self.assertIs(captured["defer_runtime"], not expected)
                self.assertEqual("craft" in shell.preload_results, not expected)
                with patch.object(CraftPage, "load_items"), patch.object(
                    CraftPage, "load_leveling_guides"
                ), patch.object(CraftPage, "load_jobs"), patch.object(
                    CraftPage, "load_selection"
                ), patch.object(CraftPage, "refresh_results"), patch.object(
                    CraftPage, "refresh_selection"
                ), patch.object(CraftPage, "refresh_jobs"):
                    page = CraftPage(Mock(), defer_runtime=True)
                    self.assertIs(page.hydrate_runtime(payload), expected)
                page.deleteLater()

    def test_factory_returns_stable_craft_page_before_preload_finishes(self) -> None:
        captured = {}

        class Page:
            def __init__(self, _status_callback, **kwargs) -> None:
                captured.update(kwargs)

        shell = SimpleNamespace(
            preload_results={},
            start_preload=Mock(),
            set_status=Mock(),
        )
        with patch.object(main, "CraftPage", Page):
            page = main.AtlasWindow.create_craft_page(shell)

        self.assertIsInstance(page, Page)
        self.assertTrue(captured["defer_runtime"])
        shell.start_preload.assert_called_once_with("craft", user_requested=True)

    def test_search_icons_are_materialized_in_small_batches(self) -> None:
        page = CraftPage(Mock(), defer_runtime=True)
        page._runtime_ready = True
        page.items = [
            {
                "name": f"Test {index}",
                "level": index,
                "type": "Ressource",
                "_search_name": f"test_{index}",
                "_craft_category": "equipment",
            }
            for index in range(20)
        ]
        page.search.setText("test")
        page.result_batch_timer.stop()

        page.refresh_results()
        page.result_batch_timer.stop()
        self.assertEqual(page.results.count(), 0)
        self.assertEqual(len(page._pending_result_items), 20)

        page._render_next_result_batch()
        page.result_batch_timer.stop()
        self.assertEqual(page.results.count(), 8)
        self.assertEqual(len(page._pending_result_items), 12)
        page.deleteLater()

    def test_release_runtime_drops_reconstructible_craft_state(self) -> None:
        from PySide6.QtWidgets import QListWidgetItem, QPushButton

        page = CraftPage(Mock(), defer_runtime=True)
        page._runtime_ready = True
        page.guides = {"guides": {"Test": [{"resource": "Blé"}]}}
        page.items = [{"name": "Item"}]
        page.jobs = [{"name": "Job"}]
        page.results.addItem(QListWidgetItem("Old item"))
        page.selection_list.addItem(QListWidgetItem("Old selection"))
        page.job_grid.addWidget(QPushButton("Unused"), 0, 0)

        with patch("app.pages.craft_page.local_data_cache.release_adapter"):
            page.release_runtime()

        self.assertEqual(page.guides, {})
        self.assertFalse(page.items)
        self.assertFalse(page.jobs)
        self.assertFalse(page._runtime_ready)
        self.assertEqual(page.results.count(), 0)
        self.assertEqual(page.selection_list.count(), 0)
        self.assertEqual(page.job_grid.count(), 0)
        page.deleteLater()
        QApplication.processEvents()

    def test_recipe_read_error_is_visible_in_craft_status(self) -> None:
        status = Mock()
        page = CraftPage(status, defer_runtime=True)
        page.selection = {
            999: {"item": {"ankama_id": 999, "name": "Objet Test"}, "quantity": 2},
        }
        with (
            patch("app.pages.craft_page.local_data_cache.get_recipe_for_item", side_effect=OSError("db unavailable")),
            patch("app.pages.craft_page.CraftResourceDialog") as dialog,
            patch("app.pages.craft_page.LOGGER.exception") as log_error,
        ):
            page.show_resources()
        log_error.assert_called_once()
        dialog.assert_called_once_with({}, ["Objet Test"])
        self.assertIn("erreur de lecture", status.call_args.args[0])
        page.deleteLater()


if __name__ == "__main__":
    unittest.main()

from __future__ import annotations

import inspect
import os
import unittest
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QLabel

from app.modules.encyclopedia.services.guide_ultime_generated_service import GuideUltimeGeneratedService
from app.modules.encyclopedia.views.guide_ultime_manual_view import GuideUltimeManualView
from app.modules.encyclopedia.views.shared_manual_guide_view import SharedGuideManualView


class _MissingRouteService:
    """A Guide whose route file is absent: available is False, no card."""

    available = False
    cards: list[dict] = []
    route: dict = {}
    route_path = "guide_absent.json"

    def __init__(self) -> None:
        self.reload_calls = 0

    def reload_progress(self) -> None:
        self.reload_calls += 1


class GuideUltimeRefreshPerformanceTests(unittest.TestCase):
    def _missing_route_view(self) -> SharedGuideManualView:
        self.app = QApplication.instance() or QApplication([])
        view = SharedGuideManualView(
            _MissingRouteService(),
            character_key="character:1",
            participant_service=SimpleNamespace(
                selected_keys=lambda: (), available_characters=lambda: (),
            ),
        )
        self.addCleanup(view.deleteLater)
        return view

    def test_external_progress_refresh_uses_single_reload_owner(self):
        view = self._missing_route_view()
        before = view.service.reload_calls

        view.refresh_external_progress()

        self.assertEqual(view.service.reload_calls, before + 1)

    def test_missing_route_shows_its_message_instead_of_failing(self):
        view = self._missing_route_view()

        texts = [label.text() for label in view.content.findChildren(QLabel)]

        self.assertIn("Guide Ultime V5 indisponible", texts)
        self.assertTrue(any("guide_absent.json" in text for text in texts))
        self.assertEqual(view.rendered_card_count, 0)

    def test_manual_render_does_not_force_global_qt_event_drain(self):
        for owner in (GuideUltimeManualView, SharedGuideManualView):
            self.assertNotIn("processEvents", inspect.getsource(owner))

    def test_page_override_is_separate_from_quest_progress(self):
        state_source = inspect.getsource(GuideUltimeGeneratedService.card_state)
        page_source = inspect.getsource(GuideUltimeGeneratedService.set_page_checked)
        self.assertIn("automatic_ok or page_done", state_source)
        self.assertNotIn("set_quest_completed", page_source)
        self.assertNotIn("set_objective_completed", page_source)


if __name__ == "__main__":
    unittest.main()

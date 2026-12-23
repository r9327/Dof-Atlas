from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from app.modules.encyclopedia.providers import (
    AchievementProvider, GuideProvider, QuestProvider,
)
from app.modules.encyclopedia.services.guide_progress_service import (
    GuideProgressService,
)
from app.modules.encyclopedia.services.serialized_achievement_progress_service import (
    AchievementProgressService,
)
from app.modules.encyclopedia.services.guide_imported_manual_runtime_service import (
    ImportedSourceManualRuntimeService,
)
from app.modules.encyclopedia.views.manual_route_guides_view import (
    ManualRouteGuidesView,
)
from tests.helpers import drain_qt_deferred_deletes
from tests.test_guide_imported_manual_runtime_service import _source_route
from tests.test_guide_ultime_manual_ui_navigation import _FakeParticipantService


class ImportedSourceReaderCase(unittest.TestCase):
    """One authorized fictional source guide opened in the shared reader."""

    """Existing Guide router and shared Qt reader; never a live guide export."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])
        cls.quests = QuestProvider()
        cls.achievements = AchievementProvider(quest_provider=cls.quests)
        cls.provider = GuideProvider(
            quest_provider=cls.quests, achievement_provider=cls.achievements,
        )

    def setUp(self) -> None:
        self.addCleanup(drain_qt_deferred_deletes)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.progress_path = root / "guide_progress.json"
        self.progress = GuideProgressService(self.progress_path)
        self.achievement_progress = AchievementProgressService(
            root / "achievement_progress.json"
        )
        from app.modules.encyclopedia.services.quest_progress_service import (
            QuestProgressService,
        )
        self.quest_progress = QuestProgressService(root / "quest_progress.json")
        self.service = ImportedSourceManualRuntimeService(
            self.quest_progress,
            self.achievement_progress,
            self.progress,
            route=_source_route(),
        )
        self.approved = False
        self.authorization_calls: list[str] = []
        self.messages: list[str] = []

        def approve(guide_id: str, route: dict) -> bool:
            self.authorization_calls.append(guide_id)
            self.assertEqual(route["id"], guide_id)
            return self.approved

        self.view = ManualRouteGuidesView(
            self.messages.append,
            provider=self.provider,
            quest_provider=self.quests,
            achievement_provider=self.achievements,
            achievement_progress_service=self.achievement_progress,
            guide_progress_service=self.progress,
            quest_progress_path=root / "quest_progress.json",
            profile_path=root / "profiles.json",
            client_index_path=root / "clients.json",
            character_key="character:1",
            defer_runtime=True,
            imported_source_services={self.service.guide_id: self.service},
            imported_source_authorizer=approve,
        )
        self.view.guide_participant_service = _FakeParticipantService()
        self.addCleanup(self._close_view)

    def _close_view(self) -> None:
        self.view.close()
        self.view.deleteLater()
        from PySide6.QtCore import QCoreApplication, QEvent
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        QApplication.processEvents()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)

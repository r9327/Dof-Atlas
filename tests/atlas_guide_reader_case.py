"""The real Guides page with the shipped Atlas guides and a throwaway profile."""
from __future__ import annotations

import os
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from app.modules.encyclopedia.services.guide_atlas_edits import GuideEdits
from app.modules.encyclopedia.services.guide_atlas_library import AtlasGuideLibrary
from app.modules.encyclopedia.services.guide_progress_service import GuideProgressService
from app.modules.encyclopedia.services.quest_progress_service import QuestProgressService
from app.modules.encyclopedia.services.serialized_achievement_progress_service import AchievementProgressService
from app.modules.encyclopedia.views.manual_route_guides_view import ManualRouteGuidesView
from tests.test_guide_ultime_manual_ui_navigation import _FakeParticipantService


class AtlasReader:
    """One application run on ``root``: opening it again is a restart."""

    def __init__(self, root: Path, provider, quests, achievements) -> None:
        self.library = AtlasGuideLibrary(edits=GuideEdits(root / "edits"))
        self.quest_progress = QuestProgressService(root / "quest_progress.json")
        self.achievement_progress = AchievementProgressService(root / "achievement_progress.json")
        self.progress = GuideProgressService(root / "guide_progress.json")
        self.messages: list[str] = []
        self.view = ManualRouteGuidesView(
            self.messages.append, provider=provider, quest_provider=quests, achievement_provider=achievements,
            achievement_progress_service=self.achievement_progress, guide_progress_service=self.progress,
            quest_progress_path=root / "quest_progress.json", profile_path=root / "profiles.json",
            client_index_path=root / "clients.json", character_key="character:1", defer_runtime=True,
            **self.library.page_arguments(
                lambda: (self.quest_progress, self.achievement_progress, self.progress)),
        )
        self.view.guide_participant_service = _FakeParticipantService()

    def open(self, number: int):
        assert self.view.select_guide(f"source_guide:{number}"), self.messages
        return self.view.stack.currentWidget()

    def close(self) -> None:
        self.view.close()
        self.view.deleteLater()


def temporary_root(case) -> Path:
    folder = tempfile.TemporaryDirectory()
    case.addCleanup(folder.cleanup)
    return Path(folder.name)

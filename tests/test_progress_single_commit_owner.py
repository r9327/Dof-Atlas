"""V4-20: one commit owner for Quest, Guide and Achievement progress.

Every typed mutation of the three progress services must commit through
``CoordinatedProgressReader._commit_progress_locked``: one call per changed
mutation, exactly one published generation, none on a failed write or no-op.
"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app.core.progress_coordinator import CoordinatedProgressReader
from app.modules.encyclopedia.services.guide_progress_service import GuideProgressService
from app.modules.encyclopedia.services.quest_progress_service import QuestProgressService
from app.modules.encyclopedia.services.serialized_achievement_progress_service import (
    AchievementProgressService,
)

CHARACTER = "character:1"

MUTATIONS = (
    ("quest", QuestProgressService, lambda s: s.set_quest_completed(CHARACTER, 101, True)),
    ("quest_batch", QuestProgressService, lambda s: s.set_quests_completed(CHARACTER, (101, 102))),
    ("quest_objective", QuestProgressService, lambda s: s.set_objective_completed(CHARACTER, 101, 7, True)),
    ("quest_item", QuestProgressService, lambda s: s.set_item_completed(CHARACTER, 101, 9, True)),
    ("guide_manual_step", GuideProgressService,
     lambda s: s.set_manual_step_completed(CHARACTER, "guide_a", "step_1", True)),
    ("achievement", AchievementProgressService, lambda s: s.set_achievement_completed(CHARACTER, 55, True)),
    ("achievement_objective", AchievementProgressService,
     lambda s: s.set_objective_completed(CHARACTER, 55, 3, True)),
)


class ProgressSingleCommitOwnerTests(unittest.TestCase):
    def _service(self, tmp: str, factory):
        return factory(Path(tmp) / "progress.json")

    def test_each_changed_mutation_commits_once_and_publishes_one_generation(self) -> None:
        for name, factory, mutate in MUTATIONS:
            with self.subTest(name), tempfile.TemporaryDirectory() as tmp:
                service = self._service(tmp, factory)
                before = service._coordinator.generation
                with patch.object(
                    service, "_commit_progress_locked", wraps=service._commit_progress_locked,
                ) as commit:
                    self.assertTrue(mutate(service))
                self.assertEqual(commit.call_count, 1)
                self.assertEqual(service._coordinator.generation, before + 1)
                self.assertTrue((Path(tmp) / "progress.json").exists())

    def test_noop_mutation_neither_commits_nor_publishes(self) -> None:
        for name, factory, mutate in MUTATIONS:
            with self.subTest(name), tempfile.TemporaryDirectory() as tmp:
                service = self._service(tmp, factory)
                self.assertTrue(mutate(service))
                generation = service._coordinator.generation
                with patch.object(service, "_commit_progress_locked") as commit:
                    self.assertFalse(mutate(service))
                commit.assert_not_called()
                self.assertEqual(service._coordinator.generation, generation)

    def test_failed_write_publishes_nothing_and_keeps_disk_state(self) -> None:
        for name, factory, mutate in MUTATIONS:
            with self.subTest(name), tempfile.TemporaryDirectory() as tmp:
                service = self._service(tmp, factory)
                path = Path(tmp) / "progress.json"
                before = service._coordinator.generation

                def failing_writer(self_, writer) -> None:
                    def boom() -> None:
                        raise OSError("disk full")
                    CoordinatedProgressReader._commit_progress_locked(self_, boom)

                with patch.object(
                    type(service), "_commit_progress_locked", failing_writer,
                ):
                    with self.assertRaisesRegex(OSError, "disk full"):
                        mutate(service)
                self.assertEqual(service._coordinator.generation, before)
                self.assertFalse(path.exists() and json.loads(path.read_text("utf-8")).get("characters"))
                reopened = factory(path)
                self.assertTrue(mutate(reopened))


if __name__ == "__main__":
    unittest.main()

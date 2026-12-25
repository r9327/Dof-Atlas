"""Steps ticked by the game: only on a confirmed end of quest, once, and never against the player's hand."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QApplication

from app.core.live_network import follow_confirmed_quests, live_network, publish_network, quests_confirmed
from app.core.network_presentation import automatic_validation_inactive
from app.modules.encyclopedia.services.guide_auto_steps import MARKS_NAME, GuideAutoSteps, step_quests
from app.modules.encyclopedia.services.guide_progress_service import GuideProgressService
from app.modules.encyclopedia.services.quest_progress_service import QuestProgressService
from app.network.application_coordinator import NetworkApplicationStatus
from app.network.character_resolver import CharacterResolution
from app.network.events import CharacterIdentifiedEvent, QuestCompletedEvent, QuestJournalSnapshotEvent, QuestStartedEvent
from app.network.progress_bridge import NetworkProgressBridge
from app.modules.encyclopedia.views.shared_manual_atlas_auto import INACTIVE, AutoValidationNotice, CalibrationDialog

ALICE, BOB = "character:55", "character:66"
ONE, TWO = "source_guide:1", "source_guide:2"


def _step(name: str, *quests: int, lines: tuple = ()) -> dict:
    return {"id": name, "quests": list(quests), "lines": [{"id": "a1", "t": list(line)} for line in lines]}


class _Library:
    """Quest 10 in three steps and two guides; quest 20 beside it in one; a step without quest."""

    guides = {
        "1": [_step("s1", 10), _step("s2"), _step("s3", 10, 20), _step("s4", 30)],
        "2": [_step("t1", 10), _step("t2", lines=([["Il faut avoir terminé la quête "], ["Dix", "quest", 10]],))],
    }

    def rows(self) -> dict:
        return dict.fromkeys(self.guides)

    def load(self, name: str) -> dict:
        return {"steps": self.guides[name]}


class _Resolver:
    def resolve(self, name: str) -> CharacterResolution:
        return CharacterResolution(character_key={"Alice": ALICE, "Bob": BOB}[name], label=name, slot=1)


class AutoStepsCase(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.start()

    def start(self) -> None:
        """One run of the application on the same files: calling it again is a restart."""
        self.progress = GuideProgressService(self.root / "guide_progress.json")
        self.quests = QuestProgressService(self.root / "quests.json")
        self.bridge = NetworkProgressBridge(
            quest_catalog=SimpleNamespace(by_id=dict.fromkeys((10, 20, 30))), quest_progress_service=self.quests,
            achievement_progress_service=SimpleNamespace(sync_from_quest_progress=lambda *_: False),
            achievement_provider=None, character_resolver=_Resolver())
        follow_confirmed_quests(GuideAutoSteps(GuideProgressService(self.root / "guide_progress.json"), _Library()).confirm)
        self.addCleanup(follow_confirmed_quests, None)
        for session, name, number in (("a", "Alice", 55), ("b", "Bob", 66)):
            self.bridge.handle(CharacterIdentifiedEvent(session_id=session, reliable=True, character_name=name, character_id=number))

    def ends(self, quest: int, session: str = "a", **event):
        return self.bridge.handle(QuestCompletedEvent(**{"session_id": session, "reliable": True, "quest_id": quest, **event}))

    def journal(self, *finished: int, session: str = "a", active: tuple[int, ...] = ()):
        return self.bridge.handle(QuestJournalSnapshotEvent(
            session_id=session, reliable=True, finished_quest_ids=finished, active_quest_ids=active))

    def steps(self, guide: str = ONE, character: str = ALICE) -> set[str]:
        return self.progress.manual_steps(character, guide)


class AutoStepsTests(AutoStepsCase):
    def test_a_step_waits_for_all_its_quests(self) -> None:
        self.assertTrue(self.ends(10).changed)
        self.assertEqual(self.steps(), {"source:1:s1"})
        self.assertTrue(self.ends(20).changed)
        self.assertEqual(self.steps(), {"source:1:s1", "source:1:s3"})

    def test_a_quest_shared_by_several_steps_and_guides_ticks_them_all(self) -> None:
        self.ends(20)
        self.assertEqual(self.steps(), set())
        self.ends(10)
        self.assertEqual((self.steps(ONE), self.steps(TWO)), ({"source:1:s1", "source:1:s3"}, {"source:2:t1"}))

    def test_a_step_without_a_quest_of_its_own_stays_manual(self) -> None:
        self.journal(10, 20, 30)
        self.assertNotIn("source:1:s2", self.steps(ONE))
        self.assertNotIn("source:2:t2", self.steps(TWO))  # a quest needed before is not the quest of the step

    def test_two_characters_never_share_a_tick(self) -> None:
        self.ends(10, "a")
        self.ends(30, "b")
        self.assertEqual((self.steps(character=ALICE), self.steps(character=BOB)), ({"source:1:s1"}, {"source:1:s4"}))
        self.ends(20, "b")  # Alice finished 10, Bob did not
        self.assertEqual((self.steps(character=ALICE), self.steps(character=BOB)), ({"source:1:s1"}, {"source:1:s4"}))

    def test_a_step_unticked_by_hand_never_comes_back_alone(self) -> None:
        self.ends(10)
        self.progress.set_manual_step_completed(ALICE, ONE, "source:1:s1", False)
        self.ends(10)
        self.journal(10)
        self.assertEqual(self.steps(), set())
        self.start()
        self.journal(10, 20)
        self.assertEqual(self.steps(), {"source:1:s3"})
        self.progress.set_manual_step_completed(ALICE, ONE, "source:1:s1", True)  # by hand it can
        self.assertEqual(self.steps(), {"source:1:s1", "source:1:s3"})
        self.assertEqual(self.progress.auto_steps(ALICE, ONE), {"source:1:s3"})

    def test_unticking_for_one_character_says_nothing_of_the_other(self) -> None:
        self.ends(10, "a")
        self.progress.set_manual_step_completed(ALICE, ONE, "source:1:s1", False)
        self.ends(10, "b")
        self.assertEqual((self.steps(character=ALICE), self.steps(character=BOB)), (set(), {"source:1:s1"}))

    def test_taking_back_the_tick_just_given_does_not_refuse_the_step(self) -> None:
        self.progress.set_manual_step_completed(ALICE, ONE, "source:1:s1", True)
        self.progress.set_manual_steps_for_characters((ALICE,), ONE, "source:1:s1", False, undo=True)
        self.ends(10)
        self.assertEqual(self.steps(), {"source:1:s1"})

    def test_a_restart_keeps_the_ticks_and_what_was_automatic(self) -> None:
        self.progress.set_manual_step_completed(ALICE, ONE, "source:1:s2", True)
        self.ends(10)
        self.start()
        self.assertEqual(self.steps(), {"source:1:s1", "source:1:s2"})
        self.assertEqual(self.progress.auto_steps(ALICE, ONE), {"source:1:s1"})
        self.assertFalse(self.journal(10).changed)

    def test_the_journal_catches_up_and_a_quest_only_started_ticks_nothing(self) -> None:
        self.bridge.handle(QuestStartedEvent(session_id="a", reliable=True, quest_id=30))
        self.journal(10, active=(20, 30))
        self.assertEqual(self.steps(), {"source:1:s1"})

    def test_nothing_is_guessed(self) -> None:
        self.ends(10, reliable=False)
        self.ends(10, "unknown session")
        self.quests.set_quest_completed(ALICE, 10, True)  # said by hand: the game confirmed nothing
        self.assertEqual(self.steps(), set())

    def test_nothing_is_ticked_when_no_guide_follows_the_network(self) -> None:
        follow_confirmed_quests(None)
        self.assertTrue(self.ends(10).accepted)
        self.assertEqual(self.steps(), set())

    def test_the_progress_file_keeps_its_format(self) -> None:
        self.ends(10)
        automatic = json.loads((self.root / "guide_progress.json").read_text(encoding="utf-8"))
        other = GuideProgressService(self.root / "hand" / "guide_progress.json")
        for guide, step in ((ONE, "source:1:s1"), (TWO, "source:2:t1")):
            other.set_manual_step_completed(ALICE, guide, step, True)
        self.assertEqual(automatic, json.loads(other.path.read_text(encoding="utf-8")))

    def test_damaged_marks_stop_the_automatic_ticks_and_nothing_else(self) -> None:
        (self.root / MARKS_NAME).write_text("{", encoding="utf-8")
        with self.assertLogs(level="ERROR"):
            result = self.ends(10)
        self.assertTrue(result.accepted)
        self.assertTrue(self.quests.is_quest_completed(ALICE, 10))
        self.assertEqual((self.steps(), self.progress.auto_steps(ALICE, ONE)), (set(), frozenset()))
        self.progress.set_manual_step_completed(ALICE, ONE, "source:1:s1", True)
        with self.assertLogs(level="ERROR"):
            self.progress.set_manual_step_completed(ALICE, ONE, "source:1:s1", False)
        self.assertEqual(self.steps(), set())

    def test_startup_joins_the_network_and_the_guides(self) -> None:
        from main import AtlasWindow

        follow_confirmed_quests(None)
        started: list[bool] = []
        bridge = SimpleNamespace(configure_compact_context=lambda: started.append(True))
        with patch.object(GuideAutoSteps, "confirm", return_value=True) as confirm:
            AtlasWindow.start_network_tracking(SimpleNamespace(home_page=SimpleNamespace(network_bridge=bridge)))
            self.assertTrue(quests_confirmed(ALICE, {10}, self.quests))
        confirm.assert_called_once_with(ALICE, {10}, self.quests)
        self.assertEqual(started, [True])

    def test_the_quests_of_a_step_are_those_that_live_there(self) -> None:
        ends = [["Parler à X pour terminer la quête "], ["Dix", "quest", 10]]
        needs = [["Il faut avoir terminé la quête "], ["Vingt", "quest", 20]]
        advice = [["Conseil à écrire : commencer la quête "], ["Dix", "quest", 10]]
        self.assertEqual(step_quests(_step("x", lines=(ends,))), {10})
        self.assertEqual(step_quests(_step("x", lines=(ends, needs))), {10, 20})  # waits for more, never for less
        self.assertEqual(step_quests(_step("x", lines=(needs,))), frozenset())
        self.assertEqual(step_quests(_step("x", lines=(advice,))), frozenset())


class _Bridge(QObject):
    statusChanged = Signal(object)

    def __init__(self, reason: str, *, running: bool = False, calibrating: bool = False) -> None:
        super().__init__()
        self.asked = 0
        self.last_status = NetworkApplicationStatus(running, calibrating, reason)

    def say(self, status: NetworkApplicationStatus) -> None:
        self.last_status = status
        self.statusChanged.emit(status)

    def request_verified_runtime(self) -> bool:
        self.asked += 1
        return True


class UnknownVersionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def _use(self, bridge: _Bridge | None) -> None:
        self.addCleanup(publish_network, live_network())
        publish_network(bridge)

    def test_only_an_unknown_version_makes_it_inactive(self) -> None:
        def inactive(reason: str, **state: bool) -> bool:
            return automatic_validation_inactive(NetworkApplicationStatus(state.get("running", False), state.get("calibrating", False), reason))

        for reason in ("mapping_no_exact_match", "mapping_invalid", "mapping_ambiguous_exact_match"):
            self.assertTrue(inactive(reason), reason)
        self.assertTrue(inactive("awaiting_quest_journal", calibrating=True))
        self.assertFalse(inactive("started", running=True))
        self.assertFalse(inactive("mapping_already_ready"))
        self.assertFalse(inactive("no_window_handles"))  # Dofus is closed: nothing to say

    def test_the_guide_says_it_and_opens_the_calibration(self) -> None:
        bridge = _Bridge("mapping_invalid")
        self._use(bridge)
        notice = AutoValidationNotice()
        self.assertEqual((notice.text(), notice.isHidden()), (INACTIVE, False))
        dialog = CalibrationDialog(bridge)
        dialog.start_button.click()
        self.assertEqual(bridge.asked, 1)
        bridge.say(NetworkApplicationStatus(False, True, "awaiting_distinct_quest_completions", distinct_completion_count=1))
        self.assertIn("(1 sur 2)", dialog.state.text())
        self.assertTrue(dialog.start_button.isHidden())
        bridge.say(NetworkApplicationStatus(True, False, "started"))
        self.assertTrue(notice.isHidden())
        self.assertIn("de nouveau active", dialog.state.text())

    def test_a_reader_never_starts_the_network(self) -> None:
        self._use(None)
        self.assertTrue(AutoValidationNotice().isHidden())
        self.assertIsNone(live_network())


if __name__ == "__main__":
    unittest.main()

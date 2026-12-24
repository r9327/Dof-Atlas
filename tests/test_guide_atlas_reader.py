"""The 95 Atlas guides: same steps as the source, real reader, progress, edits."""
from __future__ import annotations

import json
import unittest

from PySide6.QtCore import QCoreApplication, QEvent
from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import QApplication, QCheckBox

from app.modules.encyclopedia.providers import QuestProvider
from app.modules.encyclopedia.services.encyclopedia_service import EncyclopediaService
from app.modules.encyclopedia.services.guide_atlas_edits import GuideEdits
from app.modules.encyclopedia.services.guide_atlas_library import ATLAS_GUIDES_DIR, AtlasGuideLibrary
from app.modules.encyclopedia.services.guide_atlas_route import ACTION, step_views, to_review
from app.modules.encyclopedia.views.shared_manual_atlas_edit import capture_bytes
from app.modules.encyclopedia.widgets.guide_card import GuideListModel
from tests.atlas_guide_reader_case import AtlasReader, temporary_root

SOURCE = ATLAS_GUIDES_DIR.parent / "ganymede_extracted"
NUMBERS = sorted(int(path.stem) for path in ATLAS_GUIDES_DIR.glob("[0-9]*.json"))
FIRST, SECOND = "character:1", "character:2"


def _picture() -> QImage:
    image = QImage(2400, 900, QImage.Format_RGB32)
    image.fill(QColor("#336699"))
    return image


class AtlasGuideReaderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])
        cls.quests = QuestProvider()
        service = EncyclopediaService(quest_provider=cls.quests)  # the providers the application uses
        cls.achievements, cls.provider = service.achievement_provider, service.guide_provider

    def setUp(self) -> None:
        self.root = temporary_root(self)

    def start(self) -> AtlasReader:
        reader = AtlasReader(self.root, self.provider, self.quests, self.achievements)
        self.addCleanup(QCoreApplication.sendPostedEvents, None, QEvent.Type.DeferredDelete)
        self.addCleanup(reader.close)
        return reader

    def test_every_guide_opens_and_keeps_each_character_progress_after_a_restart(self) -> None:
        self.assertEqual(len(NUMBERS), 95)
        reader = self.start()
        ticked: dict[int, tuple[str, str | None]] = {}
        for number in NUMBERS:
            with self.subTest(guide=number):
                view = reader.open(number)
                source = json.loads((SOURCE / f"{number}.json").read_text(encoding="utf-8"))
                service = view.service
                self.assertEqual([card["source_step_id"] for card in service.cards],
                                 [step["stable_id"] for step in source["steps"]])
                self.assertEqual([step["n"] for step in service.atlas_guide["steps"]],
                                 [step["step"] for step in source["steps"]])
                stage = service.cards[-1]["manual_stage_id"]
                service.set_manual_checked(FIRST, stage, True)
                box = next(((card["manual_stage_id"], line["id"])
                            for card, step in zip(service.cards, service.atlas_guide["steps"], strict=True)
                            for line in step["lines"] if line.get("check")), None)
                if box:
                    self.assertTrue(service.set_source_checklist_checked(
                        FIRST, box[0], ACTION, box[1], True, expected=False))
                ticked[number] = (stage, box)
        restarted = self.start()
        for number, (stage, box) in ticked.items():
            with self.subTest(restarted=number):
                service = restarted.open(number).service
                self.assertTrue(service.manual_checked(FIRST, stage))
                self.assertFalse(service.manual_checked(SECOND, stage))
                if box:
                    self.assertTrue(service.source_checklist_checked(FIRST, box[0], ACTION, box[1]))
                    self.assertFalse(service.source_checklist_checked(SECOND, box[0], ACTION, box[1]))

    def test_the_catalogue_lists_them_with_their_review_count(self) -> None:
        library = AtlasGuideLibrary(edits=GuideEdits(self.root / "edits"))
        entries = {guide.id: guide for guide in library.catalog()}
        self.assertEqual(len(entries), 95)
        count = library.rows()["2212"]["counts"]["to_review"]
        domakuro = entries["source_guide:2212"]
        self.assertIn(f"{count} à modifier", domakuro.description)
        self.assertEqual(GuideListModel._level_text(domakuro), "niveau 140")
        self.assertEqual(GuideListModel._progress_word(domakuro, 120), "étapes")

    def test_prerequisites_are_ticked_per_character_in_the_shared_progress(self) -> None:
        reader = self.start()
        view = reader.open(2212)
        view.selected_participant_keys = lambda: (FIRST, SECOND)
        view._preparation_tab = "Prérequis"
        view._render_preparation("Tout")
        quest = view.service.header["prerequisites"]["quests"][0]["id"]
        boxes = view.preparation_content.findChildren(QCheckBox)
        self.assertEqual([box.text() for box in boxes[-2:]], ["Alpha", "Beta"])
        boxes[-1].setChecked(True)
        boxes[0].setChecked(True)  # the level: only the owner knows it
        self.assertTrue(reader.quest_progress.is_quest_completed(SECOND, quest))
        self.assertFalse(reader.quest_progress.is_quest_completed(FIRST, quest))
        again = self.start().open(2212)
        level = f"__ui:preparation_ready:{again.service.guide_id}:prerequis:niveau"
        self.assertTrue(again.service.manual_checked(FIRST, level))
        self.assertFalse(again.service.manual_checked(SECOND, level))

    def test_own_text_tip_and_capture_remove_the_mark_and_survive_a_restart(self) -> None:
        reader = self.start()
        view = reader.open(2212)
        service = view.service
        before = service.lines_to_review()
        view.atlas_tools.show_next_to_review()
        index = view.view_index
        view.atlas_tools.edit_button.setChecked(True)
        editor = next(line for line in view.atlas_tools.step_editor.lines if line.view.reasons)
        key = editor.view.key
        self.assertTrue(editor.add_capture(_picture()))
        editor = next(line for line in view.atlas_tools.step_editor.lines if line.view.key == key)
        editor.text.setText("Parler à Hintikou près du vase bleu")
        editor.validate()
        view.atlas_tools.step_editor.tip.setText("Prendre la potion avant")
        view.atlas_tools.step_editor.tip_button.click()
        self.assertEqual(service.lines_to_review(), before - 1)
        self.assertIn(f"* {before - 1} à modifier", view.atlas_tools.review_button.text())

        restarted = self.start()
        again = restarted.open(2212).service
        line = next(item for item in again.step_lines(index) if item.key == key)
        self.assertEqual("".join(run[0] for run in line.runs), "Parler à Hintikou près du vase bleu")
        self.assertIn(["Hintikou", "npc"], [run[:2] for run in line.runs])
        self.assertEqual(again.own_tip(index), "Prendre la potion avant")
        self.assertEqual(again.lines_to_review(), before - 1)
        blocks = again.cards[index]["manual_runtime_metadata"]["source_step"]["actions"][0]["rich_blocks"]
        self.assertEqual([block["type"] for block in blocks].count("image"), 1)
        self.assertIn(f"{before - 1} à modifier", next(
            guide.description for guide in restarted.library.catalog() if guide.id.endswith(":2212")))

    def test_a_new_generation_keeps_the_own_text_and_marks_a_changed_line(self) -> None:
        reader = self.start()
        service = reader.open(2212).service
        index = service.steps_to_review()[0]
        view = next(item for item in service.step_lines(index) if item.reasons)
        service.save_line(index, view, text="Mon texte", capture=None, done=True)
        guide = json.loads((ATLAS_GUIDES_DIR / "2212.json").read_text(encoding="utf-8"))
        edits = GuideEdits(self.root / "edits").lines("2212")
        same = next(item for item in step_views(guide["steps"][index], edits) if item.key == view.key)
        self.assertEqual((same.runs, same.reasons), ([["Mon texte"]], []))
        left = to_review(guide, edits)
        next(line for line in guide["steps"][index]["lines"] if line["id"] == view.line["id"])["t"] = [["Autre ligne"]]
        changed = next(item for item in step_views(guide["steps"][index], edits) if item.key == view.key)
        self.assertEqual((changed.runs, changed.reasons), ([["Mon texte"]], ["source"]))
        self.assertEqual(to_review(guide, edits), left + 1)

    def test_captures_to_do_give_step_position_and_what_to_show(self) -> None:
        view = self.start().open(2212)
        todo = view.service.captures_to_do()
        self.assertTrue(todo)
        view.atlas_tools.captures_button.setChecked(True)
        self.assertIn(f"Captures à faire · {len(todo)}", view.atlas_tools.captures_button.text())
        view.atlas_tools._open_capture_step(todo[-1][0])
        self.assertEqual(view.view_index, todo[-1][0])
        self.assertTrue(view.atlas_tools.edit_button.isChecked())

    def test_an_unreadable_picture_is_refused_and_a_large_one_is_reduced(self) -> None:
        self.assertEqual(capture_bytes(QImage()), b"")
        self.assertEqual(QImage.fromData(capture_bytes(_picture())).width(), 1600)

    def test_a_guide_that_does_not_match_the_index_is_not_opened(self) -> None:
        folder = self.root / "guides"
        folder.mkdir()
        (folder / "index.json").write_bytes((ATLAS_GUIDES_DIR / "index.json").read_bytes())
        (folder / "2212.json").write_text("{}", encoding="utf-8")
        with self.assertRaises(ValueError):
            AtlasGuideLibrary(folder, GuideEdits(self.root / "edits")).load("2212")


if __name__ == "__main__":
    unittest.main()

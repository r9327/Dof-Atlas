"""The 95 Atlas guides: same steps as the source, real reader, progress, edits."""
from __future__ import annotations

import html
import json
import unittest
from types import SimpleNamespace

from PySide6.QtCore import QCoreApplication, QEvent
from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import QApplication, QCheckBox, QLabel

from app.modules.encyclopedia.providers import QuestProvider
from app.modules.encyclopedia.services.encyclopedia_service import EncyclopediaService
from app.modules.encyclopedia.services.guide_atlas_edits import GuideEdits
from app.modules.encyclopedia.services.guide_atlas_library import ATLAS_GUIDES_DIR, AtlasGuideLibrary
from app.modules.encyclopedia.services.guide_atlas_route import (
    ACTION, REVIEW_LABELS, step_card_source, step_views, to_review,
)
from app.modules.encyclopedia.services.guide_source_reading_pages import paginate_whole_steps, step_line_cost
from app.modules.encyclopedia.views.shared_manual_atlas_edit import capture_bytes
from app.modules.encyclopedia.widgets.guide_card import GuideListModel
from app.ui.guide_fields import AtlasGuideRichLine
from tests.atlas_guide_reader_case import AtlasReader, temporary_root
from tests.test_guide_ultime_manual_ui_navigation import _FakeParticipantService

SOURCE = ATLAS_GUIDES_DIR.parent / "ganymede_extracted"
NUMBERS = sorted(int(path.stem) for path in ATLAS_GUIDES_DIR.glob("[0-9]*.json"))
FIRST, SECOND = "character:1", "character:2"


def _picture() -> QImage:
    image = QImage(2400, 900, QImage.Format_RGB32)
    image.fill(QColor("#336699"))
    return image


class _RememberingParticipants(_FakeParticipantService):
    def __init__(self) -> None:
        super().__init__()
        self.choice: dict[str, bool] = {}

    def header_open(self) -> dict[str, bool]:
        return dict(self.choice)

    def save_header_open(self, place: str, opened: bool) -> None:
        self.choice[place] = opened


class _LivePeople(_FakeParticipantService):
    def __init__(self) -> None:
        self.selected, self.online = [FIRST, SECOND], {FIRST, SECOND}

    def available_characters(self):
        return tuple(SimpleNamespace(key=key, label=label, connected=key in self.online, class_key="cra")
                     for key, label in ((FIRST, "Alpha"), (SECOND, "Beta")))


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
        row = next(row for row, tick in enumerate(view.atlas_tools.header.to_do_ticks()) if tick.quests == (quest,))
        self.assertEqual([box.text() for box in boxes[2 * row:2 * row + 2]], ["Alpha", "Beta"])
        boxes[2 * row + 1].setChecked(True)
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
        marked = next((index, item) for index in service.steps_to_review() for item in service.step_lines(index)
                      if item.reasons and any(run[1:2] == ["npc"] for run in item.runs))
        index, name = marked[0], next(run[0] for run in marked[1].runs if run[1:2] == ["npc"])
        view._show_index(index)
        view.atlas_tools.edit_button.setChecked(True)
        editor = next(line for line in view.atlas_tools.step_editor.lines if line.view.key == marked[1].key)
        key = editor.view.key
        self.assertTrue(editor.add_capture(_picture()))
        editor = next(line for line in view.atlas_tools.step_editor.lines if line.view.key == key)
        editor.text.setText(f"Parler à {name} près du vase bleu")
        editor.validate()
        view.atlas_tools.step_editor.tip.setText("Prendre la potion avant")
        view.atlas_tools.step_editor.tip_button.click()
        self.assertEqual(service.lines_to_review(), before - 1)
        self.assertIn(f"* {before - 1} à modifier", view.atlas_tools.review_button.text())

        restarted = self.start()
        again = restarted.open(2212).service
        line = next(item for item in again.step_lines(index) if item.key == key)
        self.assertEqual("".join(run[0] for run in line.runs), f"Parler à {name} près du vase bleu")
        self.assertIn([name, "npc"], [run[:2] for run in line.runs])
        self.assertEqual(again.own_tip(index), "Prendre la potion avant")
        self.assertEqual(again.lines_to_review(), before - 1)
        blocks = again.cards[index]["manual_runtime_metadata"]["source_step"]["actions"][0]["rich_blocks"]
        self.assertEqual([block["type"] for block in blocks].count("image"), 1)
        self.assertIn(f"{before - 1} à modifier", next(
            guide.description for guide in restarted.library.catalog() if guide.id.endswith(":2212")))

    # -- several steps at a time -------------------------------------------------
    def test_pages_group_whole_steps_from_eight_to_sixteen_lines(self) -> None:
        self.assertEqual(paginate_whole_steps([3, 6, 9, 9, 20, 2]),
                         (range(0, 2), range(2, 3), range(3, 4), range(4, 5), range(5, 6)))
        self.assertEqual(paginate_whole_steps([]), ())
        for path in ATLAS_GUIDES_DIR.glob("[0-9]*.json"):
            steps = json.loads(path.read_text(encoding="utf-8"))["steps"]
            costs = [step_line_cost(step_card_source(step, {}, None)["actions"][0]["rich_blocks"], 120)
                     for step in steps]
            pages = paginate_whole_steps(costs)
            self.assertEqual([index for page in pages for index in page], list(range(len(steps))))
            for page in pages[:-1]:
                lines, alone = sum(costs[page.start:page.stop]), len(page) == 1
                around = costs[max(0, page.start - 1):page.stop + 1]
                with self.subTest(guide=path.stem, page=page):
                    # Outside 8 to 16 only for a long step, or when a neighbour does not fit either.
                    self.assertTrue(8 <= lines <= 16 or (alone and lines > 16) or sum(around) > 16)

    def test_each_step_keeps_its_tick_and_valider_can_be_undone(self) -> None:
        reader = self.start()
        view = reader.open(2211)
        pages = view.step_pages
        self.assertEqual(list(pages.ticks), list(pages.rendered))
        self.assertGreater(len(pages.rendered), 1)
        self.assertFalse(view.sheet_header.title_label.isVisibleTo(view))
        self.assertFalse(view.reading_header.summary_column.isVisibleTo(view.reading_header))
        first, last, total = pages.rendered.start, pages.rendered.stop, len(view.service.cards)
        self.assertEqual(view.page_jump.text(), f"{first + 1} à {last} / {total}")

        def done(index: int, key: str = FIRST) -> bool:
            return view.service.page_checked(key, view.service.cards[index], index)

        pages.ticks[first].setChecked(True)  # one step, by itself
        self.assertEqual([done(index) for index in range(first, last)], [True] + [False] * (last - first - 1))
        view.validation_layout.itemAt(0).widget().setChecked(True)  # every step shown
        self.assertTrue(all(done(index) for index in range(first, last)))
        self.assertFalse(any(done(index, SECOND) for index in range(first, last)))
        self.assertEqual(pages.rendered.start, last)  # and the next page is open
        again = self.start().open(2211)
        self.assertEqual(again.view_index, last)  # reopening shows the first step not done
        self.assertIn(last, again.step_pages.rendered)
        view.validation_layout.itemAt(1).widget().click()  # "Annuler": only what "Valider" had ticked
        self.assertEqual([done(index) for index in range(first, last)], [True] + [False] * (last - first - 1))
        self.assertEqual(pages.rendered.start, first)

    def test_arrows_change_page_and_a_typed_number_opens_its_step(self) -> None:
        view = self.start().open(2212)
        pages = view.step_pages
        for _ in range(3):
            before = pages.rendered
            view.page_jump.stepUp()
            self.assertEqual(pages.rendered.start, before.stop)
            view.page_jump.stepDown()
            self.assertEqual(pages.rendered, before)
            view.next_button.click()
        view.page_jump.setValue(60)
        self.assertEqual(view.view_index, 59)
        self.assertIn(59, pages.rendered)

    # -- header ------------------------------------------------------------------
    def test_the_header_folds_after_the_first_page_and_keeps_the_choice(self) -> None:
        reader = self.start()
        reader.view.guide_participant_service = _RememberingParticipants()
        view = reader.open(2212)
        button = view.global_details_button
        self.assertTrue(button.isChecked())
        view.next_button.click()
        self.assertFalse(button.isChecked())
        view.next_button.click()
        button.click()  # reopened in one click
        self.assertTrue(view.preparation_panel.isVisibleTo(view))
        view.next_button.click()
        self.assertTrue(button.isChecked())
        self.assertEqual(reader.view.guide_participant_service.choice, {"after": True})

    def test_the_two_tabs_count_what_is_ready(self) -> None:
        view = self.start().open(2211)
        header, tabs = view.atlas_tools.header, view.atlas_tools.header._tabs
        self.assertEqual(view._preparation_tab, "Prérequis")  # something is left to do first
        done, total = header._count("À préparer")
        self.assertEqual((done, tabs["À préparer"].text()), (0, f"Ressources 0/{total}"))
        rows = view.service.material_rows()
        self.assertEqual(total, len(rows) + len(header.resource_ticks()))
        view._set_source_global_material_total(rows[0], rows[0]["quantity"])
        self.assertEqual(tabs["À préparer"].text(), f"Ressources 1/{total}")
        header._set(FIRST, header.resource_ticks()[0], True)
        self.assertEqual(tabs["À préparer"].text(), f"Ressources 2/{total}")
        text = header.level_note()
        self.assertIn("Niveau conseillé : 120", text)
        self.assertIn("niveau requis par le jeu : 80", text)

    # -- characters --------------------------------------------------------------
    def test_only_connected_characters_take_part_and_follow_live(self) -> None:
        reader = self.start()
        people = reader.view.guide_participant_service = _LivePeople()
        view = reader.open(2212)
        self.assertEqual(set(view._participant_buttons), {FIRST, SECOND})
        self.assertEqual(view.selected_participant_keys(), (FIRST, SECOND))
        shown = view.step_pages.rendered
        people.online.discard(SECOND)
        view._check_connections()
        self.assertEqual(set(view._participant_buttons), {FIRST})
        self.assertEqual(view.step_pages.rendered, shown)  # the guide did not move
        view.validation_layout.itemAt(0).widget().setChecked(True)
        card = view.service.cards[shown.start]
        self.assertTrue(view.service.page_checked(FIRST, card, shown.start))
        self.assertFalse(view.service.page_checked(SECOND, card, shown.start))  # gone: nothing ticked for them
        self.assertEqual(people.selected, [FIRST, SECOND])  # the choice itself is kept
        people.online.add(SECOND)
        view._check_connections()
        self.assertEqual(view.selected_participant_keys(), (FIRST, SECOND))

    def test_nobody_connected_leaves_the_guide_readable(self) -> None:
        reader = self.start()
        people = reader.view.guide_participant_service = _LivePeople()
        people.online.clear()
        view = reader.open(2212)

        self.assertTrue(view._connection_notice.isVisibleTo(view))
        self.assertEqual(view.connection_label.text(), "Aucun personnage connecté")
        self.assertEqual(view.show_all_button.text(), "Voir tous mes personnages")
        self.assertTrue(view.step_pages.ticks)
        view.show_all_button.click()
        self.assertEqual(set(view._participant_buttons), {FIRST, SECOND})
        self.assertEqual(view.selected_participant_keys(), ())  # shown, still not taking part
        names = [label.text() for label in view.participants_panel.findChildren(QLabel)]
        self.assertIn("Alph", names)  # same class twice: the start of the name
        view._participant_buttons[FIRST].setChecked(True)
        self.assertEqual(view.selected_participant_keys(), (FIRST,))  # picked by hand

    # -- marks -------------------------------------------------------------------
    def test_the_mark_is_a_lone_star_with_its_reason_in_the_list(self) -> None:
        view = self.start().open(2211)
        for card in view.service.cards:
            for block in card["manual_runtime_metadata"]["source_step"]["actions"][0]["rich_blocks"]:
                for run in block.get("runs", ()):
                    self.assertNotIn("à modifier", run["text"])
                    self.assertEqual("*" in run["text"], run.get("role") == "review")
        view.atlas_tools.review_button.setChecked(True)
        listed = [html.unescape(label.text()) for label in view.content.findChildren(AtlasGuideRichLine)]
        self.assertGreater(len(listed), 10)
        self.assertTrue(all(any(reason in text for reason in REVIEW_LABELS.values()) for text in listed[:10]))
        used = {reason for path in ATLAS_GUIDES_DIR.glob("[0-9]*.json")
                for step in json.loads(path.read_text(encoding="utf-8"))["steps"]
                for line in step["lines"] for reason in line.get("r", ())}
        self.assertLessEqual(used, set(REVIEW_LABELS))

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

"""The 95 Atlas guides: same steps as the source, real reader, progress, edits."""
from __future__ import annotations

import json
import re
import unittest
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import patch

from PySide6.QtCore import QCoreApplication, QEvent, Qt
from PySide6.QtGui import QColor, QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QCheckBox, QFrame, QLabel, QPushButton

from app.modules.encyclopedia.providers import QuestProvider
from app.modules.encyclopedia.services.encyclopedia_service import EncyclopediaService
from app.modules.encyclopedia.services.guide_atlas_edits import GuideEdits, line_fingerprint
from app.modules.encyclopedia.services.guide_atlas_library import ATLAS_GUIDES_DIR, AtlasGuideLibrary
from app.modules.encyclopedia.services.guide_auto_steps import GuideAutoSteps, step_quests
from app.modules.encyclopedia.services.guide_progress_service import GuideProgressService
from app.modules.encyclopedia.services.guide_atlas_route import (
    ACTION, ADVICE, INFO, PHOTO, TO_DO, shown_rows, step_card_source, step_views,
)
from app.modules.encyclopedia.services.guide_atlas_worlds import TWELVE, WORLDS
from app.modules.encyclopedia.services.guide_source_reading_pages import (
    page_lines, paginate_whole_steps, source_monster_target, step_line_cost,
)
from app.modules.encyclopedia.views.shared_manual_atlas_edit import LineEditor, capture_bytes
from app.modules.encyclopedia.views.shared_manual_atlas_pages import UNDO_MS
from app.modules.encyclopedia.views.shared_manual_card_text import SourceTextCard
from app.modules.encyclopedia.widgets.guide_card import GuideListModel
from tests.atlas_guide_reader_case import AtlasReader, temporary_root
from app.ui.guide_fields import AtlasGuideAutoMark
from app.ui.theme import atlas_stylesheet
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

    def test_a_step_the_game_confirmed_says_it_and_can_be_taken_back(self) -> None:
        reader = self.start()
        view = reader.open(2203)
        steps = view.service.atlas_guide["steps"]
        index = next(index for index, step in enumerate(steps) if step_quests(step))
        view._show_index(index)
        network = GuideAutoSteps(GuideProgressService(reader.progress.path), reader.library)
        quests = step_quests(steps[index])
        reader.quest_progress.set_quests_completed("character:1", quests, True)
        self.assertTrue(network.confirm("character:1", quests, reader.quest_progress))
        reader.view.refresh_external_progress()

        def automatic() -> bool:
            row = view.step_pages.rows.get(index)
            return row is not None and bool(row.findChildren(AtlasGuideAutoMark))

        view._show_index(index)
        self.assertTrue(view.step_pages.ticks[index].isChecked())
        self.assertTrue(automatic())
        view.step_pages.ticks[index].click()
        view._show_index(index)
        self.assertFalse(view.step_pages.ticks[index].isChecked())
        self.assertFalse(automatic())
        self.assertFalse(network.confirm("character:1", quests, reader.quest_progress))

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
                            for line in step["lines"] if line.get("check") and not self._is_counted(card, line["id"])), None)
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

    @staticmethod
    def _is_counted(card: dict, line: str) -> bool:
        """"5 × this monster": the shared reader counts them instead of a plain tick."""
        blocks = card["manual_runtime_metadata"]["source_step"]["actions"][0]["rich_blocks"]
        return any(item["id"] == line and source_monster_target(item)
                   for block in blocks if block["type"] == "checklist" for item in block["items"])

    def test_the_catalogue_lists_them_with_their_steps_only(self) -> None:
        library = AtlasGuideLibrary(edits=GuideEdits(self.root / "edits"))
        entries = {guide.id: guide for guide in library.catalog()}
        self.assertEqual(len(entries), 95)
        domakuro = entries["source_guide:2212"]
        self.assertEqual(domakuro.description, f"{domakuro.total_steps} étapes")
        self.assertEqual(GuideListModel._level_text(domakuro), "niveau 140")
        self.assertEqual(GuideListModel._progress_word(domakuro, 120), "étapes")

    def test_to_do_is_a_list_to_read_where_what_is_done_turns_gray(self) -> None:
        reader = self.start()
        view = reader.open(2212)
        view.selected_participant_keys = lambda: (FIRST, SECOND)
        view._preparation_tab = "Prérequis"
        quest = view.service.header["prerequisites"]["quests"][0]

        def gray() -> list[str]:
            view._render_preparation("Tout")
            labels = view.preparation_content.findChildren(QLabel, "GuidePreparationEmpty")
            return [label.text() for label in labels if label.isVisibleTo(view.preparation_content) and quest["name"] in label.text()]

        self.assertEqual(gray(), [])
        self.assertEqual([box for box in view.preparation_content.findChildren(QCheckBox) if box.isVisibleTo(view.preparation_content)], [])
        shown = " ".join(label.text() for label in view.preparation_content.findChildren(QLabel))
        self.assertNotRegex(shown, "Alpha|Beta")
        self.assertEqual(shown.count("niveau requis"), 1)
        reader.quest_progress.set_quest_completed(FIRST, quest["id"], True)
        self.assertEqual(gray(), [])  # Beta still has to do it
        reader.quest_progress.set_quest_completed(SECOND, quest["id"], True)
        self.assertEqual(gray(), [f"Quête {quest['name']}"])

    def test_another_guide_is_known_done_when_all_its_steps_are(self) -> None:
        reader = self.start()
        service = reader.open(2214).service
        name = "2217"
        guide = next(guide for guide in service.library.catalog() if guide.id == f"source_guide:{name}")
        ids = [f"source:{name}:{step}" for step in guide.source_step_ids]
        for step in ids[:-1]:
            service.guide_progress.set_manual_step_completed(FIRST, guide.id, step, True)
        self.assertFalse(service.guide_done(FIRST, name))
        service.guide_progress.set_manual_step_completed(FIRST, guide.id, ids[-1], True)
        self.assertTrue(service.guide_done(FIRST, name))
        self.assertFalse(service.guide_done(SECOND, name))

    def test_own_text_tip_and_capture_leave_the_list_and_survive_a_restart(self) -> None:
        reader = self.start()
        view = reader.open(2211)
        service = view.service
        before = len(service.lines_to_do(PHOTO))
        marked = next((index, item) for index, item in service.lines_to_do(PHOTO)
                      if any(len(run) > 2 and run[1] != "place" for run in item.runs))
        index, name = marked[0], next(run[0] for run in marked[1].runs if len(run) > 2 and run[1] != "place")
        role = next(run[1] for run in marked[1].runs if run[0] == name)
        view._show_index(index)
        view.atlas_tools.edit_button.setChecked(True)
        key = marked[1].key
        self._click(view, index, key)
        editor = view.atlas_tools.editor
        self.assertTrue(editor.add_capture(_picture()))
        editor.text.setText(f"Parler à {name} près du vase bleu")
        editor.save_button.click()
        view.atlas_tools.steps[index].tip_button.click()
        view.atlas_tools.editor.text.setText("Prendre la potion avant")
        view.atlas_tools.editor.save_button.click()
        self.assertEqual(len(service.lines_to_do(PHOTO)), before - 1)
        self.assertEqual(view.atlas_tools.list_buttons[INFO].text(), f"Infos à compléter · {len(service.lines_to_do(INFO))}")
        self.assertEqual(view.atlas_tools.list_buttons[PHOTO].text(), f"Photos à faire · {len(service.lines_to_do(PHOTO))}")

        again = self.start().open(2211).service
        line = next(item for item in again.step_lines(index) if item.key == key)
        self.assertEqual("".join(run[0] for run in line.runs), f"Parler à {name} près du vase bleu")
        self.assertIn([name, role], [run[:2] for run in line.runs])
        self.assertEqual(again.own_tip(index), "Prendre la potion avant")
        self.assertEqual(len(again.lines_to_do(PHOTO)), before - 1)
        blocks = again.cards[index]["manual_runtime_metadata"]["source_step"]["actions"][0]["rich_blocks"]
        self.assertEqual([block["type"] for block in blocks].count("image"), 1)

    # -- several steps at a time -------------------------------------------------
    def test_pages_group_whole_steps_from_twelve_to_twenty_lines(self) -> None:
        self.assertEqual(paginate_whole_steps([3, 9, 13, 14, 25, 2]),
                         (range(0, 2), range(2, 3), range(3, 4), range(4, 5), range(5, 6)))
        self.assertEqual([page_lines(visible) for visible in (4, 12, 17, 20, 60)], [12, 12, 17, 20, 20])
        self.assertEqual(paginate_whole_steps([]), ())
        for path in ATLAS_GUIDES_DIR.glob("[0-9]*.json"):
            steps = json.loads(path.read_text(encoding="utf-8"))["steps"]
            costs = [step_line_cost(step_card_source(step, {}, None)["actions"][0]["rich_blocks"], 120)
                     for step in steps]
            most = 20 if int(path.stem) % 2 else 14  # a tall window, a small one
            pages = paginate_whole_steps(costs, most=most)
            self.assertEqual([index for page in pages for index in page], list(range(len(steps))))
            for page, following in zip(pages, pages[1:]):
                lines, alone = sum(costs[page.start:page.stop]), len(page) == 1
                around = costs[max(0, page.start - 1):page.stop + 1]
                with self.subTest(guide=path.stem, page=page):
                    # Outside 12 to the window's height only for a long step, when a neighbour does not
                    # fit either, or when taking the next step would leave its own page short.
                    robbed = sum(costs[following.start + 1:following.stop]) < 12
                    self.assertTrue(12 <= lines <= most or (alone and lines > most) or sum(around) > most or lines < 12 and robbed)

    def test_the_centre_has_no_step_title_and_the_quest_is_said_once_in_the_bar(self) -> None:
        view = self.start().open(2211)
        view._show_index(5)
        for index in view.step_pages.rendered:
            text = " ".join(label.text() for label in view.step_pages.sheets[index].findChildren(QLabel) if label.isVisibleTo(view))
            self.assertNotRegex(text, r"Étape \d|position inconnue")
        dividers = [frame for frame in view.content.findChildren(QFrame, "Divider") if frame.isVisibleTo(view)]
        self.assertEqual(len(dividers), len(view.step_pages.rendered) - 1)
        bar = view.atlas_tools.quest
        for index in view.step_pages.rendered:
            view.step_pages.ticks[index].setChecked(index < 5)
        self.assertIn("Retourner voir le Dark Vlad", bar.text())  # the first step shown that is not done
        self.assertEqual(bar.text().count("↗"), 1)
        self.assertIn("1463", bar.text())

    def test_one_goes_there_before_reading_the_tips(self) -> None:
        step = {"id": "s1", "n": 1, "at": [2, 2], "quests": [], "tips": [{"id": "t1", "t": [["Combat : en solo."]]}],
                "lines": [{"id": "at", "t": [["Aller en "], ["[2,2]", "position"]]}, {"id": "a1", "t": [["Entrer"]]}]}
        blocks = step_card_source(step, {}, None)["actions"][0]["rich_blocks"]
        self.assertEqual(["".join(run["text"] for run in block["runs"]) for block in blocks], ["Aller en [2,2]", "Combat : en solo.", "Entrer"])
        self.assertEqual(shown_rows(step, {}), ["s1/at", "", "s1/a1"])

    def test_each_step_keeps_its_tick_and_valider_can_be_undone(self) -> None:
        reader = self.start()
        view = reader.open(2220)
        pages = view.step_pages
        self.assertEqual(list(pages.ticks), list(pages.rendered))
        self.assertGreater(len(pages.rendered), 1)
        self.assertFalse(view.sheet_header.title_label.isVisibleTo(view))
        self.assertFalse(view.reading_header.summary_column.isVisibleTo(view.reading_header))
        first, last = pages.rendered.start, pages.rendered.stop
        self.assertEqual(view.page_jump.text(), f"Page {pages.pages().index(pages.rendered) + 1} / {len(pages.pages())}")
        self.assertEqual([tick.toolTip() for tick in pages.ticks.values()], [f"Étape {number}" for number in range(first + 1, last + 1)])

        def done(index: int, key: str = FIRST) -> bool:
            return view.service.page_checked(key, view.service.cards[index], index)

        pages.ticks[first].setChecked(True)  # one step, by itself
        self.assertEqual([done(index) for index in range(first, last)], [True] + [False] * (last - first - 1))
        self.assertEqual((view.prev_button.text(), view.validation_layout.itemAt(0).widget().text(), view.next_button.text()),
                         ("Précédent", "Valider et continuer", "Suivant"))
        view.validation_layout.itemAt(0).widget().click()  # every step shown
        self.assertTrue(all(done(index) for index in range(first, last)))
        self.assertFalse(any(done(index, SECOND) for index in range(first, last)))
        self.assertEqual(pages.rendered.start, last)  # and the next page is open
        again = self.start().open(2220)
        self.assertEqual(again.view_index, last)  # reopening shows the first step not done
        self.assertIn(last, again.step_pages.rendered)
        view.validation_layout.itemAt(1).widget().click()  # "Annuler": only what it had ticked
        self.assertEqual([done(index) for index in range(first, last)], [True] + [False] * (last - first - 1))
        self.assertEqual(pages.rendered.start, first)

    def test_annuler_is_offered_for_a_few_seconds_only(self) -> None:
        view = self.start().open(2220)
        pages = view.step_pages
        view.validation_layout.itemAt(0).widget().click()
        self.assertEqual(view.validation_layout.itemAt(1).widget().text(), "Annuler")
        self.assertEqual((pages._undo_timer.isActive(), pages._undo_timer.interval()), (True, UNDO_MS))
        pages._undo_timer.timeout.emit()
        self.assertEqual(view.validation_layout.count(), 1)
        self.assertTrue(view.service.page_checked(FIRST, view.service.cards[0], 0))  # what was ticked stays
        view.validation_layout.itemAt(0).widget().click()
        view.step_pages.turn(1)  # reading on does not lose the offer before its time
        self.assertEqual(view.validation_layout.count(), 2)

    def test_the_last_page_has_nothing_to_continue_to(self) -> None:
        view = self.start().open(2220)
        view._show_index(len(view.service.cards) - 1)
        button = view.validation_layout.itemAt(0).widget()
        self.assertEqual((button.text(), button.isEnabled()), ("Valider", True))
        button.click()
        self.assertFalse(view.validation_layout.itemAt(0).widget().isEnabled())

    def test_opening_the_header_never_regroups_the_pages(self) -> None:
        reader = self.start()
        view = reader.open(2212)
        for height in (700, 820, 1100):
            reader.view.resize(1180, height)
            reader.view.show()
            QTest.qWait(1)
            view._show_index(8)
            pages = view.step_pages.pages()
            for opened in (True, False):
                view.global_details_button.setChecked(opened)
                QTest.qWait(1)
                self.assertEqual(view.step_pages.pages(), pages, (height, opened))

    def test_arrows_change_page_and_a_typed_number_opens_that_page(self) -> None:
        view = self.start().open(2212)
        pages = view.step_pages
        for _ in range(3):
            before = pages.rendered
            view.page_jump.stepUp()
            self.assertEqual(pages.rendered.start, before.stop)
            view.page_jump.stepDown()
            self.assertEqual(pages.rendered, before)
            view.next_button.click()
            self.assertEqual(view.page_jump.value(), pages.pages().index(pages.rendered) + 1)
        view.page_jump.setValue(20)
        self.assertEqual(pages.rendered, pages.pages()[19])
        self.assertEqual((view.page_jump.minimum(), view.page_jump.maximum()), (1, len(pages.pages())))

    def test_another_size_regroups_the_pages_but_keeps_the_step(self) -> None:
        reader = self.start()
        view = reader.open(2212)
        counts = set()
        view._show_index(60)
        for height in (420, 700, 1100, 1700):
            reader.view.resize(1180, height)
            reader.view.show()
            QTest.qWait(30)
            view.step_pages.reflow()
            pages = view.step_pages.pages()
            counts.add(len(pages))
            self.assertEqual(view.view_index, 60)
            self.assertIn(60, view.step_pages.rendered)
            self.assertEqual(view.page_jump.text(), f"Page {pages.index(view.step_pages.rendered) + 1} / {len(pages)}")
        self.assertGreater(len(counts), 1)

    def test_the_arrows_never_cover_the_number(self) -> None:
        self.addCleanup(self.app.setStyleSheet, self.app.styleSheet())
        self.app.setStyleSheet(atlas_stylesheet())  # as in the app: before the guide opens
        view = self.start().open(2211)
        view.show()
        jump = view.page_jump
        for number in range(jump.minimum(), jump.maximum() + 1):
            jump.setValue(number)
            QTest.qWait(0)
            field, needed = jump.lineEdit(), jump.fontMetrics().horizontalAdvance(jump.text())
            self.assertGreaterEqual(field.contentsRect().width() - 4, needed, jump.text())  # 2 px of Qt on each side
            field.home(False)
            self.assertLess(field.cursorPositionAt(field.rect().topLeft()), 1)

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

    def test_only_resources_are_counted_with_one_tick_for_everyone(self) -> None:
        view = self.start().open(2211)
        view.selected_participant_keys = lambda: (FIRST, SECOND)
        header, tabs = view.atlas_tools.header, view.atlas_tools.header._tabs
        self.assertEqual((view._preparation_tab, tabs["Prérequis"].text()), ("Prérequis", "À faire"))  # something is left to do first
        header.refresh_counts()
        rows, others = view.service.material_rows(), header.others()
        total = len(rows) + len(others)
        self.assertEqual(tabs["À préparer"].text(), f"Ressources 0/{total}")
        self.assertEqual(view.preparation_progress_label.text(), f"0/{total}")
        tabs["À préparer"].click()
        view._render_preparation("Tout")
        ticks = [box for box in view.preparation_content.findChildren(QCheckBox, "GuidePreparationReady") if box.isVisibleTo(view.preparation_content)]
        self.assertEqual(len(ticks), total)  # one per object, whoever takes part
        soul = next(row for row in others if row.manual.startswith("ame-"))
        amounts = [label.text() for label in view.preparation_content.findChildren(QLabel, "GuidePreparationQuantityPlaceholder")
                   if label.isVisibleTo(view.preparation_content)]
        self.assertEqual(amounts[others.index(soul)], str(2 * soul.quantity))
        ticks[len(rows) + others.index(soul)].setChecked(True)
        self.assertTrue(all(view.service.manual_checked(key, header._manual_id(soul)) for key in (FIRST, SECOND)))
        self.assertEqual(tabs["À préparer"].text(), f"Ressources 1/{total}")
        view._set_source_global_material_total(rows[0], 2 * rows[0]["quantity"])
        self.assertEqual(tabs["À préparer"].text(), f"Ressources 2/{total}")
        self.assertIn("Niveau conseillé : 120 · niveau requis par le jeu : 80", header.level_note())

    def test_the_characters_progress_is_only_on_their_portraits(self) -> None:
        view = self.start().open(2212)
        view.global_details_button.setChecked(True)
        self.assertFalse(view.global_details_rows.isVisibleTo(view))
        self.assertRegex(view._participant_buttons[FIRST].toolTip(), r"Alpha · .+ · \d+ %")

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
        view.validation_layout.itemAt(0).widget().click()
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

    # -- what is left to the owner ------------------------------------------------
    def test_no_mark_is_shown_in_any_of_the_95_guides(self) -> None:
        store = GuideEdits(self.root / "edits")
        for number in NUMBERS:
            guide = json.loads((ATLAS_GUIDES_DIR / f"{number}.json").read_text(encoding="utf-8"))
            shown = ["".join(run["text"] for run in runs)
                     for step in guide["steps"]
                     for block in step_card_source(step, {}, store)["actions"][0]["rich_blocks"]
                     for runs in ([item["runs"] for item in block["items"]] if "items" in block else [block["runs"]])]
            # A star alone or at the end was the mark; the game itself writes "*fredonner*" inside an answer.
            self.assertEqual([text for text in shown if re.search(r"(?<!\S)\*(?!\S)|\*\s*$|à modifier", text)], [], number)
            self.assertLessEqual({reason for step in guide["steps"] for line in step["lines"] for reason in line.get("r", ())},
                                 set(TO_DO))

    def test_a_new_generation_keeps_the_own_text_and_lists_a_changed_line(self) -> None:
        reader = self.start()
        service = reader.open(2212).service
        index, view = service.lines_to_do(PHOTO)[0]
        service.save_line(index, view, text="Mon texte", capture="0" * 64 + ".jpg", done=True)
        guide = json.loads((ATLAS_GUIDES_DIR / "2212.json").read_text(encoding="utf-8"))
        edits = GuideEdits(self.root / "edits").lines("2212")
        same = next(item for item in step_views(guide["steps"][index], edits) if item.key == view.key)
        self.assertEqual((same.runs, same.to_do), ([["Mon texte"]], []))
        next(line for line in guide["steps"][index]["lines"] if line["id"] == view.line["id"])["t"] = [["Autre ligne"]]
        changed = next(item for item in step_views(guide["steps"][index], edits) if item.key == view.key)
        self.assertEqual((changed.runs, changed.to_do), ([["Mon texte"]], [INFO]))

    def test_the_own_text_follows_its_line_when_another_comes_before(self) -> None:
        def step(*texts: str) -> list[dict]:
            return [{"id": "s1", "lines": [{"id": f"a1.{index}" if index else "a1", "t": [[text]]} for index, text in enumerate(texts)]}]

        def texts(edits: dict) -> dict:
            return {key: edit["text"] for key, edit in edits.items()}

        store = GuideEdits(self.root / "edits")
        store.save("2212", "s1/a1.1", line_fingerprint([["Cliquer"]]), text="Mon clic")
        store.save("2212", "s1/astuce", line_fingerprint([]), text="Mon astuce")
        self.assertEqual(texts(store.follow("2212", step("Entrer", "Cliquer"))), {"s1/a1.1": "Mon clic", "s1/astuce": "Mon astuce"})
        moved = {"s1/astuce": "Mon astuce", "s1/a1.2": "Mon clic"}
        self.assertEqual(texts(store.follow("2212", step("Entrer", "Monter", "Cliquer"))), moved)
        self.assertEqual(texts(store.lines("2212")), moved)
        for lines in (("Entrer", "Cliquer", "Cliquer", "Sortir"), ("Entrer", "Monter", "Sortir")):
            self.assertEqual(texts(store.follow("2212", step(*lines))), moved)  # unsure or gone: nothing moves, nothing is lost

    def test_an_information_nobody_found_is_listed_while_editing(self) -> None:
        guide = json.loads((ATLAS_GUIDES_DIR / "2211.json").read_text(encoding="utf-8"))
        step = guide["steps"][0]
        step["lines"] = [{"id": "a1", "t": [["Le guide ne dit pas à quel PNJ parler."]], "r": ["info"]},
                         {"id": "a2", "t": [["Cliquer sur le levier"]], "r": ["capture"]}]
        lost, photo = step_views(step, {})
        self.assertEqual((lost.to_do, photo.to_do), ([INFO], [PHOTO]))
        blocks = step_card_source(step, {}, None)["actions"][0]["rich_blocks"][-2:]
        self.assertEqual([[run["role"] for run in block["runs"]] for block in blocks], [["plain"], ["plain"]])

    # -- worlds ------------------------------------------------------------------
    def _links(self, world: str | None, line: list, edits: dict | None = None) -> tuple[str, str]:
        place = [["[2,2]", "position"]] if world is None else [["[2,2]" + (f" · {world}" if world else ""), "place", world]]
        step = {"id": "s1", "n": 1, "at": [2, 2], "quests": [], "tips": [],
                "lines": [{"id": "at", "t": [["Aller en "], *place]}, {"id": "a1", "t": line}]}
        blocks = step_card_source(step, edits or {}, None)["actions"][0]["rich_blocks"]
        start, text = (SourceTextCard._source_rich_markup(block["runs"]) for block in blocks)
        return start, text

    def test_travel_is_copied_only_in_the_normal_world(self) -> None:
        start, line = self._links(None, [["Aller en "], ["[2,2]", "position"]])
        self.assertIn("travel-copy:2,2", start)
        self.assertIn("travel-copy:2,2", line)
        start, line = self._links("Srambad", [["Aller en "], ["[2,2] · Srambad", "place", "Srambad"]])
        self.assertIn("[2,2] · Srambad", start)
        self.assertNotIn("travel-copy", start + line)
        start, line = self._links("Srambad", [["Aller en "], ["[2,1]", "position"]])  # leaving the dimension
        self.assertNotIn("travel-copy", start)
        self.assertIn("travel-copy:2,1", line)
        start, line = self._links("", [["Aller en "], ["[2,2]", "place", ""]])
        self.assertNotIn("travel-copy", start + line)

    def test_a_position_typed_by_the_owner_is_offered_only_if_the_line_knew_its_world(self) -> None:
        own = [["Aller en "], ["[2,1]", "position"]]
        edits = {"s1/a1": {"text": "Aller en [2,1], pas en [2,3]", "source": line_fingerprint(own)}}
        line = self._links("Srambad", own, edits)[1]
        self.assertIn("travel-copy:2,1", line)
        self.assertNotIn("travel-copy:2,3", line)

    def test_one_setting_opens_travel_in_one_dimension(self) -> None:
        self.assertEqual([key for key, world in WORLDS.items() if world.travel], [TWELVE])
        with patch.dict(WORLDS, {"Srambad": replace(WORLDS["Srambad"], travel=True)}):
            for text in self._links("Srambad", [["Aller en "], ["[2,2] · Srambad", "place", "Srambad"]]):
                self.assertIn("travel-copy:2,2", text)
                self.assertIn("· Srambad", text)
            self.assertNotIn("travel-copy", "".join(self._links("Xelorium", [["Ici"]])))

    # -- editing in place --------------------------------------------------------
    def _row(self, view, index: int, key: str):
        if index in view.atlas_tools.steps:
            return view.atlas_tools.steps[index].rows[key]
        layout, place = view.step_pages.sheets[index].source_rows[view.service.shown_rows(index).index(key)]
        return layout.itemAt(place).widget()

    def _click(self, view, index: int, key: str) -> None:
        QTest.mouseClick(self._row(view, index, key), Qt.LeftButton)
        QTest.qWait(1)

    def test_reading_shows_the_edit_button_and_nothing_else_of_it(self) -> None:
        view = self.start().open(2211)
        tools = view.atlas_tools
        for index in range(len(view.service.cards)):
            view._show_index(index)
            words = [button.text() for button in view.content.findChildren(QPushButton) if button.isVisibleTo(view)]
            self.assertFalse({"Enregistrer", "Coller une capture", "Annuler", "+ Astuce"} & set(words))
            shown = " ".join(label.text() for label in view.content.findChildren(QLabel))
            self.assertNotIn("Conseil à écrire", shown)  # listed for the owner, never read by the player
            self.assertNotIn("Emplacement de capture", shown)
        self.assertTrue(tools.edit_button.isVisibleTo(view))
        self.assertFalse(any(button.isVisibleTo(view) for button in tools.list_buttons.values()))
        self.assertIsNone(tools.editor)

    def test_a_click_opens_only_that_line_and_cancel_changes_nothing(self) -> None:
        view = self.start().open(2211)
        view._show_index(5)
        first, second = view.service.step_lines(5)[0].key, view.service.step_lines(5)[2].key
        self._click(view, 5, first)
        self.assertIsNone(view.atlas_tools.editor)  # reading: a click edits nothing
        view.atlas_tools.edit_button.setChecked(True)
        self.assertEqual(view.content.findChildren(LineEditor), [])
        self._click(view, 5, first)
        self._click(view, 5, second)
        editor = view.atlas_tools.editor
        self.assertEqual((editor.view.key, editor.text.text()), (second, "Sortir"))
        self.assertFalse(self._row(view, 5, first).isHidden())
        editor.text.setText("Autre texte")
        editor.add_capture(_picture())
        editor.cancel_button.click()
        QTest.qWait(1)
        self.assertIsNone(view.atlas_tools.editor)
        self.assertEqual(view.service.edits, {})
        view.atlas_tools.edit_button.setChecked(False)
        self.assertEqual(view.atlas_tools.steps, {})

    def test_photos_to_do_goes_to_each_missing_picture_in_turn(self) -> None:
        view = self.start().open(2212)
        tools, service = view.atlas_tools, view.service
        todo = [(index, item.key) for index, item in service.lines_to_do(PHOTO)]
        self.assertGreater(len(todo), 2)
        tools.edit_button.setChecked(True)
        self.assertEqual(tools.list_buttons[PHOTO].text(), f"Photos à faire · {len(todo)}")
        for index, key in todo[:2]:
            tools.list_buttons[PHOTO].click()
            self.assertIn(index, view.step_pages.rendered)
            self.assertEqual(tools.editor.view.key, key)
        editor = tools.editor
        editor.text.setText("Cliquer ici")
        editor.save_button.click()  # new words alone do not replace the picture
        self.assertEqual(len(service.lines_to_do(PHOTO)), len(todo))
        QTest.qWait(1)
        view.atlas_tools.open_line(*todo[1])
        tools.editor.add_capture(_picture())
        tools.editor.save_button.click()
        QTest.qWait(1)
        self.assertEqual(tools.list_buttons[PHOTO].text(), f"Photos à faire · {len(todo) - 1}")
        tools.list_buttons[PHOTO].click()
        self.assertEqual(tools.editor.view.key, todo[2][1])

    def test_an_advice_is_written_from_the_list_then_read_in_its_place(self) -> None:
        view = self.start().open(2211)
        tools, service = view.atlas_tools, view.service
        index, advice = service.lines_to_do(ADVICE)[0]
        self.assertNotIn(advice.key, service.shown_rows(index))
        tools.edit_button.setChecked(True)
        tools.list_buttons[ADVICE].click()  # the next one in the guide
        tools.editor.text.setText("Garder la potion pour la fin")
        tools.editor.save_button.click()
        QTest.qWait(1)
        self.assertIn(advice.key, service.shown_rows(index))
        self.assertIn("Garder la potion pour la fin", self._row(view, index, advice.key).text())

    def test_every_step_tick_is_in_one_column_beside_its_first_line(self) -> None:
        view = self.start().open(2211)
        window = view.window()
        window.resize(1180, 900)
        window.show()
        self.addCleanup(window.hide)
        view._show_index(5)
        QTest.qWait(20)
        pages = view.step_pages
        self.assertGreater(len(pages.rendered), 1)
        self.assertEqual(len({tick.mapTo(view.content, tick.rect().topLeft()).x() for tick in pages.ticks.values()}), 1)
        for index, tick in pages.ticks.items():
            layout, place = pages.sheets[index].source_rows[0]
            line = layout.itemAt(place).widget()
            middle = tick.mapTo(view.content, tick.rect().center()).y()
            self.assertLessEqual(abs(line.mapTo(view.content, line.rect().center()).y() - middle), 4)
        view = self.start().open(2230)
        view.window().show()
        self.addCleanup(view.window().hide)
        pages = view.step_pages
        view._show_index(9)  # a list of objects: its own boxes share a second column
        QTest.qWait(20)
        boxes = [box for box in pages.sheets[9].findChildren(QCheckBox, "GuideManualSourceChecklist")]
        self.assertGreater(len(boxes), 5)
        self.assertEqual(len({box.mapTo(view.content, box.rect().topLeft()).x() for box in boxes}), 1)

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

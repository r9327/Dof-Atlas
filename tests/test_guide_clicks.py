"""Playing with a guide: a click copies, one arrow opens, "Retour au guide" comes back."""
from __future__ import annotations

import json
import re
import shutil
import tempfile
import threading
import time
import unittest
from functools import partial
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from tests.atlas_guide_reader_case import AtlasReader, temporary_root  # first: it picks the offscreen screen

from PySide6.QtCore import QCoreApplication, QEvent, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel, QPushButton, QToolTip

from app import quest_catalog_details
from app.constants import RAW_QUEST_DATA_DIR, KEY_COPY_POSITION_HOTKEY, KEY_NEXT_CHARACTER_HOTKEY, KEY_STOP_SCRIPT_HOTKEY, KEY_SWITCH_MOVEMENT
from app.core import runtime_state
from app.core.hotkey_owners import COPY_POSITION, COPY_POSITION_LABEL, client_slot_hotkey_key
from app.core.settings import load_settings
from app.input.hotkeys import COMMAND_ACTIONS, build_hotkey_actions
from app.modules.encyclopedia.constants import GUIDES_TAB, QUESTS_TAB
from app.modules.encyclopedia.providers import QuestProvider, quest_provider
from app.modules.encyclopedia.services import guide_next_position
from app.modules.encyclopedia.services.encyclopedia_service import EncyclopediaService
from app.modules.encyclopedia.services.guide_atlas_library import ATLAS_GUIDES_DIR, PREFIX, AtlasGuideLibrary
from app.modules.encyclopedia.services.guide_atlas_route import source_runs
from app.modules.encyclopedia.services.guide_next_position import NextPositions, Position, guide_positions
from app.modules.encyclopedia.services.guide_step_links import GuideSteps, step_links, step_of_href
from app.modules.encyclopedia.views import shared_manual_atlas_links as links_module
from app.modules.encyclopedia.views.memory_bound_encyclopedia_page import EncyclopediaPage
from app.modules.encyclopedia.views.shared_manual_atlas_links import StepLinks, copy_next_position
from app.modules.encyclopedia.views.shared_manual_card_text import SourceTextCard
from app.pages.settings_page import HotkeyButton, SettingsPage
from app.services.copy_options import CopyOptions
from app.services.profile_settings_service import ProfileSettingsService
from tests.test_guide_ultime_manual_ui_navigation import _FakeParticipantService

DOMAKURO, BAMBOO_STEP = 2212, 38  # "Sous le bois de sa colère", then "Au nom de l'Art" in the next step
EMERALD, STARTS_A_QUEST = 2211, 5  # "commencer la quête Retourner voir le Dark Vlad", the one of the top bar
LONG_GUIDE, LONG_STEP = 2239, 56  # 28 lines: taller than a low window whatever the size of the letters
ARROW = re.compile(r'<a href="atlas-entity:(\w+):(\d+)"')


def _links(label: QLabel) -> list[str]:
    return re.findall(r'<a href="([^"]+)"', label.text())


class _People(_FakeParticipantService):
    copies = True

    def copies_next_position(self) -> bool:
        return self.copies


class NextPositionTests(unittest.TestCase):
    ROWS = (Position(0, "[1,1]", "1,1"), Position(0, "[2,2]", "2,2"), Position(1, "[2,2]", "2,2"),
            Position(2, "[3,3] · Srambad", ""), Position(3, "[4,4]", "4,4"))

    def test_each_one_in_order_and_a_new_step_starts_from_its_own_first(self) -> None:
        ahead = NextPositions()
        self.assertFalse(ahead.reading)
        ahead.follow("a", self.ROWS, 0)
        self.assertEqual(ahead.take().text, "[1,1]")
        ahead.follow("a", self.ROWS, 0)  # the page is drawn again: nothing starts over
        self.assertEqual(ahead.take(after_last=True).text, "[2,2]")
        ahead.follow("a", self.ROWS, 1)
        self.assertEqual(ahead.take(after_last=True).text, "[3,3] · Srambad")  # already in [2,2]
        self.assertEqual(ahead.take().step, 3)
        self.assertIsNone(ahead.take())
        ahead.follow("b", self.ROWS, 1)
        self.assertEqual(ahead.take(after_last=True).text, "[2,2]")

    def test_tips_are_left_out_and_an_unsure_world_is_never_offered(self) -> None:
        for path in sorted(ATLAS_GUIDES_DIR.glob("[0-9]*.json")):
            steps = json.loads(path.read_text(encoding="utf-8"))["steps"]
            found = guide_positions([SimpleNamespace(runs=line["t"]) for line in step["lines"]] for step in steps)
            offered = [row.text for row in found if row.pair]
            copied = [run["text"] for step in steps for line in step["lines"] for run in source_runs(line["t"])
                      if run["role"] == "position"]
            with self.subTest(guide=path.stem):
                self.assertEqual(offered, copied)


class ArrowTests(unittest.TestCase):
    def test_one_arrow_per_quest_and_step_in_the_95_guides(self) -> None:
        quests = QuestProvider()
        arrows = 0
        for path in sorted(ATLAS_GUIDES_DIR.glob("[0-9]*.json")):
            for step in json.loads(path.read_text(encoding="utf-8"))["steps"]:
                links = StepLinks(lambda kind, number: kind == "quest" and quests.get_quest(number) is not None)
                page = "".join(links.markup(source_runs(line["t"])) for line in step["tips"] + step["lines"])
                opened = ARROW.findall(page)
                named = {str(run[2]) for line in step["tips"] + step["lines"] for run in line["t"]
                         if len(run) > 2 and run[1] == "quest" and quests.get_quest(run[2]) is not None}
                self.assertEqual(len(opened), len(set(opened)), step["id"])
                self.assertEqual({number for _, number in opened}, named, step["id"])
                self.assertEqual(page.count("↗"), len(opened))
                arrows += len(opened)
        self.assertGreater(arrows, 1000)

    def test_a_name_copies_itself_and_without_a_sheet_there_is_no_arrow(self) -> None:
        for role in ("quest", "achievement", "monster", "boss"):
            run = {"text": "L'épée & moi", "role": role, "entity_id": 12}
            with self.subTest(role=role):
                without = StepLinks(lambda _kind, _number: False).markup([run])
                self.assertEqual(re.findall(r'href="([^"]+)"', without), ["item-copy:L%27%C3%A9p%C3%A9e%20%26%20moi"])
                self.assertNotIn("↗", without)
                links = StepLinks(lambda _kind, _number: True)
                self.assertEqual(ARROW.findall(links.markup([run])), [(role, "12")])  # at its first mention
                self.assertEqual(ARROW.findall(links.markup([run])), [])
                above = StepLinks(lambda _kind, _number: True, [(role, 12)])
                self.assertNotIn("↗", above.markup([run]))

    def test_guide_complet_and_sylvestre_keep_their_links(self) -> None:
        run = {"text": "Bouftou", "role": "quest", "entity_id": 12}
        card = SimpleNamespace(links=None, _source_rich_markup=SourceTextCard._source_rich_markup)
        self.assertEqual(ARROW.findall(SourceTextCard._line_markup(card, [run])), [("quest", "12")])


class GuideClickTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])
        cls.quests = QuestProvider()
        service = EncyclopediaService(quest_provider=cls.quests)
        cls.achievements, cls.provider = service.achievement_provider, service.guide_provider

    def setUp(self) -> None:
        self.root = temporary_root(self)
        ahead = patch.object(links_module, "NEXT_POSITIONS", NextPositions())
        ahead.start()
        self.addCleanup(ahead.stop)
        tools = patch("app.modules.encyclopedia.views.shared_manual_atlas_view.NEXT_POSITIONS", links_module.NEXT_POSITIONS)
        tools.start()
        self.addCleanup(tools.stop)
        self.clipboard = QApplication.clipboard()
        self.clipboard.setText("rien")

    def open(self, number: int, step: int = 0):
        reader = AtlasReader(self.root, self.provider, self.quests, self.achievements)
        self.addCleanup(QCoreApplication.sendPostedEvents, None, QEvent.Type.DeferredDelete)
        self.addCleanup(reader.close)
        reader.view.guide_participant_service = self.people = _People()
        reader.view.resize(1180, 820)
        view = reader.open(number)
        view.navigate_entity = Mock(return_value=True)
        reader.view.show()  # the size of the window decides how many steps share a page
        QTest.qWait(30)
        view._show_index(step)
        QTest.qWait(30)
        return view

    def test_a_click_copies_without_leaving_the_guide_and_says_so(self) -> None:
        view = self.open(DOMAKURO, BAMBOO_STEP)
        labels = [label for sheet in view.step_pages.sheets.values() for label in sheet.findChildren(QLabel)]
        clicked = {}
        with patch.object(QToolTip, "showText") as said:
            for label in [*labels, view.atlas_tools.quest]:
                for href in _links(label):
                    if href.startswith("atlas-entity:"):
                        continue
                    label.linkActivated.emit(href)
                    clicked[href.split(":")[0]] = self.clipboard.text()
                    self.assertEqual(said.call_args.args[1], "Copié")
        self.assertRegex(clicked["travel-copy"], r"^/travel -?\d+,-?\d+$")
        self.assertEqual(clicked["item-copy"], "Sous le bois de sa colère")
        view.navigate_entity.assert_not_called()

    def test_the_arrow_of_a_quest_said_above_is_only_above(self) -> None:
        view = self.open(DOMAKURO, BAMBOO_STEP)
        above = view.service.atlas_guide["steps"][BAMBOO_STEP]["quests"]
        self.assertEqual(ARROW.findall(view.atlas_tools.quest.text()), [("quest", str(number)) for number in above])
        sheets = "".join(label.text() for sheet in view.step_pages.sheets.values() for label in sheet.findChildren(QLabel))
        self.assertNotIn("Sous le bois de sa colère", sheets)  # it ends here: the top bar says it
        self.assertFalse({int(number) for _, number in ARROW.findall(sheets)} & set(above))
        self.assertIn("Au nom de l'Art", re.sub("&#x27;", "'", sheets))
        self.assertEqual(sheets.count("↗"), 1)
        view.atlas_tools.quest.linkActivated.emit(f"atlas-entity:quest:{above[0]}")
        self.assertEqual(view.navigate_entity.call_args.args, ("quest", above[0]))
        view = self.open(EMERALD, STARTS_A_QUEST)
        above = view.service.atlas_guide["steps"][STARTS_A_QUEST]["quests"]
        sheet = "".join(label.text() for label in view.step_pages.sheets[STARTS_A_QUEST].findChildren(QLabel))
        self.assertIn("Retourner voir le Dark Vlad", sheet)
        self.assertFalse({int(number) for _, number in ARROW.findall(sheet)} & set(above))

    def test_no_button_is_added_to_the_lines(self) -> None:
        view = self.open(DOMAKURO, BAMBOO_STEP)
        for sheet in view.step_pages.sheets.values():
            self.assertEqual([button for button in sheet.findChildren(QPushButton) if not button.isHidden()], [])

    def test_to_do_has_one_arrow_per_sheet_and_copies_too(self) -> None:
        seen = 0
        for path in sorted(ATLAS_GUIDES_DIR.glob("[0-9]*.json")):
            needs = json.loads(path.read_text(encoding="utf-8"))["header"]["prerequisites"]
            if not needs["achievements"]:
                continue
            view = self.open(int(path.stem))
            view.atlas_tools.header._tabs["Prérequis"].click()
            rows = view.preparation_rows_layout
            text = "".join(rows.itemAt(at).widget().text() for at in range(rows.count())
                           if isinstance(rows.itemAt(at).widget(), QLabel))
            opened = ARROW.findall(text)
            self.assertEqual(len(opened), len(set(opened)))
            for row in needs["achievements"]:
                self.assertEqual(("achievement", str(row["id"])) in opened, self.achievements.is_retained(row["id"]))
            self.assertIn("item-copy:", text)
            seen += 1
            if seen == 2:
                break
        self.assertEqual(seen, 2)

    def test_the_resources_say_copied(self) -> None:
        from app.ui.components import atlas_preparation_copy_button

        button = atlas_preparation_copy_button("Bois de Frêne")
        self.addCleanup(button.deleteLater)
        with patch.object(QToolTip, "showText") as said:
            button.click()
        self.assertEqual((self.clipboard.text(), said.call_args.args[1]), ("Bois de Frêne", "Copié"))

    # -- the next position -------------------------------------------------------------
    def validate(self, view) -> str:
        with patch.object(QToolTip, "showText") as said:
            view.validation_layout.itemAt(0).widget().click()
        return said.call_args.args[1] if said.called else ""

    def test_validating_copies_the_next_position_then_the_shortcut_goes_on(self) -> None:
        view = self.open(DOMAKURO, BAMBOO_STEP)
        said = self.validate(view)
        ahead = [row for row in view.service.positions() if row.step >= view.view_index]
        self.assertTrue(ahead[0].pair)
        self.assertEqual(self.clipboard.text(), f"/travel {ahead[0].pair}")
        self.assertEqual(said, f"Copié : /travel {ahead[0].pair}")
        following = next(row for row in ahead[1:] if row.pair != ahead[0].pair)
        with patch.object(QToolTip, "showText"):
            copy_next_position()
        self.assertEqual(self.clipboard.text(), f"/travel {following.pair}" if following.pair else f"/travel {ahead[0].pair}")

    def test_the_option_turns_it_off(self) -> None:
        view = self.open(DOMAKURO, BAMBOO_STEP)
        self.people.copies = False
        self.assertEqual(self.validate(view), "")
        self.assertEqual(self.clipboard.text(), "rien")

    def test_a_place_travel_cannot_reach_is_said_and_never_copied(self) -> None:
        links_module.NEXT_POSITIONS.follow("guide", (Position(0, "[2,2] · Srambad", ""), Position(1, "[4,4]", "4,4")), 0)
        with patch.object(QToolTip, "showText") as said:
            copy_next_position()
        self.assertEqual(self.clipboard.text(), "rien")
        self.assertIn("Pas copié : [2,2] · Srambad", said.call_args.args[1])

    def test_without_a_guide_the_shortcut_only_says_so(self) -> None:
        with patch.object(QToolTip, "showText") as said:
            copy_next_position()
        self.assertEqual((self.clipboard.text(), said.call_args.args[1]), ("rien", "Ouvre d'abord un guide"))

    def test_the_reader_has_no_second_list_of_positions(self) -> None:
        self.assertIs(type(guide_next_position.NEXT_POSITIONS), NextPositions)
        view = self.open(DOMAKURO)
        self.assertIs(view.service.positions(), view.service.positions())
        view.service.save_tip(0, "Mon astuce")
        self.assertTrue(view.service.positions())


class StepLinkTests(unittest.TestCase):
    """« Étape 33 » in a line: the right step of the right guide, or no link."""

    GUIDES = {"Ici": ("here", 90), "Là": ("there", 40), "Ailleurs": ("else", 12)}

    def said(self, line: str, *, other_above: bool = False) -> list[tuple[str, str, int]]:
        return [(line[link.start:link.end], link.guide, link.step)
                for link in step_links(line, "here", self.GUIDES, 90, other_above=other_above) if link.step]

    def test_a_step_belongs_to_the_guide_its_sentence_attaches_it_to(self) -> None:
        for line, found in {
            "Refaire l'étape 33": [("étape 33", "here", 33)],
            "Voir les étapes 3 à 5 et l'étape 7": [("3", "here", 3), ("5", "here", 5), ("étape 7", "here", 7)],
            "Prévoir l'étape 4, 2 × Blé": [("étape 4", "here", 4)],
            "À l'étape 6 du guide « Là » commence la quête": [("étape 6", "there", 6)],
            "Suivre le guide « Là » de l'étape 9 à l'étape 10": [("étape 9", "there", 9), ("étape 10", "there", 10)],
            "Faire de l'étape 3 à l'étape 6 du guide « Là »": [("étape 3", "there", 3), ("étape 6", "there", 6)],
            "Commencer le guide « Là » jusqu'à l'étape 25, sans aller à l'étape 26": [("étape 25", "there", 25), ("étape 26", "there", 26)],
            "Si vous suivez aussi le guide « Là », lire son étape 24": [("étape 24", "there", 24)],
            "En venant du guide « Là », prendre les ressources à l'étape 2": [("étape 2", "here", 2)],
            "Les monstres de l'étape 8 du guide « Là » et ceux de l'étape 9 du guide « Ailleurs »": [("étape 8", "there", 8), ("étape 9", "else", 9)],
        }.items():
            with self.subTest(line=line):
                self.assertEqual(self.said(line), found)

    def test_when_nothing_says_which_guide_there_is_no_link(self) -> None:
        for line in ("Commencer le guide « Là » jusqu'au bout, sans acheter les ressources des étapes 2 à 4",
                     "Déjà obtenu avec le guide « Là », à refaire plus tard à l'étape 8 de ce guide",
                     "Les étapes 5 et 6 de ces 2 guides ont un combat", "Voir l'étape 13 du guide « Ailleurs »", "Voir l'étape 91", "Voir l'étape 0"):
            with self.subTest(line=line):
                self.assertEqual(self.said(line), [])
        self.assertEqual(self.said("À l'étape 6 de ce guide commence la quête", other_above=True), [])

    def test_every_link_of_the_95_guides_opens_a_real_step(self) -> None:
        library = AtlasGuideLibrary()
        titles = library.by_title()
        self.assertEqual(len(titles), 95)
        size, count = dict(titles.values()), 0
        for title, (guide, total) in titles.items():
            steps = library.load(guide.removeprefix(PREFIX))["steps"]
            self.assertEqual([step["n"] for step in steps], list(range(1, total + 1)))
            texts = [["".join(run[0] for run in line["t"]) for line in (*step["tips"], *step["lines"])] for step in steps]
            named = GuideSteps(guide, total, titles, texts)
            self.assertEqual(named.leads, title == "Guide complet")
            for step in texts:
                above = False
                for line in step:
                    for link in named.of(line, other_above=above):
                        self.assertIn(link.step, range(size[link.guide] + 1), line)
                        self.assertRegex(line[link.start:link.end], r"« .+ »$|\d+$")
                        count += 1
                    above |= named.names_another(line)
        self.assertGreater(count, 1400)

    def test_the_line_keeps_its_words_and_its_other_links(self) -> None:
        opened: list[tuple[str, int]] = []
        steps = GuideSteps("here", 90, self.GUIDES)
        links = StepLinks(lambda _kind, _number: False, steps=steps, open_step=lambda *target: opened.append(target))
        runs = source_runs([["Comme à l'étape 4, parler à "], ["Bob", "npc", 3], [" en "], ["[1,2]", "position"], [" (étape 5)"]])
        page = links.markup(runs)
        self.assertEqual(re.sub("<[^>]+>", "", page).replace("&#x27;", "'"), "Comme à l'étape 4, parler à Bob en [1,2] (étape 5)")
        self.assertEqual(re.findall(r'href="([^"]+)"', page), ["guide-step:here:4", "travel-copy:1,2", "guide-step:here:5"])
        self.assertTrue(links.follow("guide-step:here:4"))
        self.assertFalse(links.follow("travel-copy:1,2"))
        self.assertEqual(opened, [("here", 4)])


class UnreadableGameDataTests(unittest.TestCase):
    """The guide always opens: without the quest data it only loses its arrows, until the data is back."""

    CATEGORIES = "quest_categories.json"
    LOG = "app.modules.encyclopedia.services.guide_sheets"

    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])
        service = EncyclopediaService(quest_provider=QuestProvider())
        cls.achievements, cls.provider = service.achievement_provider, service.guide_provider

    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.data = self.root / "game"
        (self.data / "languages").mkdir(parents=True)
        for name in ("languages/fr.json", "quests.json", "achievements.json", "achievement_objectives.json", "achievement_categories.json"):
            shutil.copyfile(RAW_QUEST_DATA_DIR / name, self.data / name)
        load = partial(quest_catalog_details.load_lazy_catalog, cache_root=self.root / "cache")
        for change in (patch.object(quest_catalog_details, "_CACHE_ROOT", self.root / "cache"),
                       patch.object(quest_catalog_details, "load_lazy_catalog", load),
                       patch.multiple(quest_provider, RAW_QUEST_DATA_DIR=self.data, _DEFAULT_DATA_DIR=self.data.resolve(),
                                      _SHARED_DEFAULT_CATALOG=None)):
            change.start()
            self.addCleanup(change.stop)

    def _shown_links(self, view) -> list[str]:
        labels = [label for sheet in view.step_pages.sheets.values() for label in sheet.findChildren(QLabel)]
        return [link for label in (*labels, view.atlas_tools.quest) for link in _links(label)]

    def _arrows(self, view) -> int:
        return sum(link.startswith("atlas-entity:") for link in self._shown_links(view))

    def _reads_without_arrows(self) -> None:
        quests = QuestProvider(data_dir=self.data)
        with self.assertRaises(RuntimeError):
            quests.get_quest(1)
        reader = AtlasReader(self.root, self.provider, quests, self.achievements)
        self.addCleanup(QCoreApplication.sendPostedEvents, None, QEvent.Type.DeferredDelete)
        self.addCleanup(reader.close)
        with self.assertLogs(self.LOG, "WARNING") as log:
            view = reader.open(DOMAKURO)
            view._show_index(BAMBOO_STEP)
        self.assertEqual(len(log.records), 1)  # said once, not at each name
        self.assertIsNotNone(log.records[0].exc_info)
        self.assertEqual(self._arrows(view), 0)
        # Names still copy, pages turn, and a step still ticks for its character.
        links = self._shown_links(view)
        for copied in ("item-copy:", "travel-copy:"):
            self.assertTrue(any(link.startswith(copied) for link in links), links)
        before = view.step_pages.rendered
        view.step_pages.turn(1)
        self.assertEqual(view.step_pages.rendered.start, before.stop)
        index = view.step_pages.rendered.start
        view.step_pages.ticks[index].click()
        self.assertTrue(view._card_complete("character:1", view.service.cards[index], index))
        # The data comes back: the same reader draws its arrows again.
        shutil.copyfile(RAW_QUEST_DATA_DIR / self.CATEGORIES, self.data / self.CATEGORIES)
        with self.assertNoLogs(self.LOG, "WARNING"):
            view._show_index(BAMBOO_STEP)
        self.assertGreater(self._arrows(view), 0)

    def test_file_missing(self) -> None:
        self._reads_without_arrows()

    def test_file_damaged(self) -> None:
        (self.data / self.CATEGORIES).write_text('{"references": [', encoding="utf-8")
        self._reads_without_arrows()


class ReturnToGuideTests(unittest.TestCase):
    """The real Encyclopedia page: its tabs release the guide while the sheet is open."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def wait(self, ready) -> None:
        limit = time.monotonic() + 40
        while not ready() and time.monotonic() < limit:
            self.app.processEvents()
            time.sleep(0.005)
        self.assertTrue(ready())

    def setUp(self) -> None:
        root = temporary_root(self)
        self.page = EncyclopediaPage(
            lambda _text: None, quest_provider=QuestProvider(), progress_path=root / "quests.json",
            achievement_progress_path=root / "achievements.json", guide_progress_path=root / "guides.json",
            profile_path=root / "profiles.json", client_index_path=root / "clients.json", initial_tab=GUIDES_TAB)
        self.addCleanup(QCoreApplication.sendPostedEvents, None, QEvent.Type.DeferredDelete)
        self.addCleanup(self.page.deleteLater)
        self.addCleanup(self.page.close)
        self.page.resize(900, 330)  # low enough for a page of the guide to scroll
        self.page.show()
        self.wait(lambda: self.page._guide_runtime_ready)

    @property
    def reader(self):
        return self.page.guides_view.stack.currentWidget()

    @property
    def way_back(self):
        return self.page._guide_return

    def leave(self) -> tuple[int, int]:
        self.page.navigate_to_guide(f"source_guide:{LONG_GUIDE}")
        self.wait(lambda: self.reader.step_pages is not None and self.reader.scroll.verticalScrollBar().maximum() > 0)
        QTest.qWait(80)
        self.reader._show_index(LONG_STEP)
        QTest.qWait(80)
        bar = self.reader.scroll.verticalScrollBar()
        self.assertGreater(bar.maximum(), 40)
        bar.setValue(bar.maximum() - 20)
        place = (self.reader.view_index, bar.value())
        quest = self.reader.service.atlas_guide["steps"][LONG_STEP]["quests"][0]
        self.reader.atlas_tools.quest.linkActivated.emit(f"atlas-entity:quest:{quest}")
        self.assertEqual(self.page.quest_page.selected_quest_id, quest)
        return place

    def test_same_guide_same_step_same_height_same_people(self) -> None:
        self.assertTrue(self.way_back.button.isHidden())
        place = self.leave()
        self.assertEqual(self.page.current_tab_label(), QUESTS_TAB)
        self.assertFalse(self.way_back.button.isHidden())
        self.assertEqual(self.way_back.button.text(), "← Retour au guide")
        self.way_back.places[-1] = self.way_back.places[-1]._replace(people=(True, frozenset({"character:7"})))
        self.way_back.button.click()
        self.assertEqual(self.page.current_tab_label(), GUIDES_TAB)
        QTest.qWait(500)
        self.assertEqual(self.page.guides_view.current_guide_id, f"source_guide:{LONG_GUIDE}")
        self.assertEqual((self.reader.view_index, self.reader.scroll.verticalScrollBar().value()), place)
        self.assertEqual(self.reader.shown_people(), (True, frozenset({"character:7"})))
        self.assertTrue(self.way_back.button.isHidden())

    def _open(self, guide: int, step: int):
        self.page.navigate_to_guide(f"source_guide:{guide}")
        self.wait(lambda: self.reader.step_pages is not None)
        QTest.qWait(30)
        self.reader._show_index(step - 1)
        QTest.qWait(30)
        return self.reader

    def test_a_step_named_opens_marked_and_the_way_back_is_exact(self) -> None:
        reader = self._open(2211, 27)  # "la même qu'à l'étape 24"
        bar = reader.scroll.verticalScrollBar()
        bar.setValue(bar.maximum())
        place = (26, bar.value())
        sheet = reader.step_pages.sheets[26]
        href = next(link for label in sheet.findChildren(QLabel) for link in _links(label) if link.startswith("guide-step:"))
        self.assertEqual(step_of_href(href), ("source_guide:2211", 24))
        sheet._copy_link_target(href)
        self.assertIs(self.reader, reader)  # same guide: nothing is built again
        self.assertEqual(reader.view_index, 23)
        row = reader.step_pages.rows[23]
        self.assertEqual(row.mark_strength, 1.0)
        line = row._mark.geometry()
        self.assertEqual((line.width(), line.top(), line.height()), (2, row.y(), row.height()))
        self.assertLess(line.right(), row.x())  # in the margin: nothing under the text, nothing moves
        self.assertEqual((self.way_back.button.text(), self.way_back.button.isHidden()), ("← Retour", False))
        reader.step_pages._mark_timer.timeout.emit()
        self.wait(lambda: 0 < row.mark_strength < 1)  # it fades, it does not vanish
        self.wait(lambda: row.mark_strength == 0)
        self.way_back.button.click()
        QTest.qWait(450)
        self.assertEqual((reader.view_index, bar.value()), place)
        self.assertTrue(self.way_back.button.isHidden())

    def test_a_step_of_another_guide_then_a_sheet_come_back_one_by_one(self) -> None:
        self._open(2214, 22)  # "à l'étape 27 du guide « Forêt maléfique »"
        links = [link for label in self.reader.step_pages.sheets[21].findChildren(QLabel) for link in _links(label)]
        guide, step = next(target for target in map(step_of_href, links) if target and target[1] == 27)
        self.reader.step_pages.sheets[21]._copy_link_target(f"guide-step:{guide.replace(':', '%3A')}:27")
        QTest.qWait(50)
        self.assertEqual((self.page.guides_view.current_guide_id, self.reader.view_index), (guide, step - 1))
        self.assertEqual({n: row.mark_strength for n, row in self.reader.step_pages.rows.items() if row.mark_strength}, {26: 1.0})
        quest = next(quest for row in self.reader.service.atlas_guide["steps"] for quest in row["quests"])
        self.reader._open_quest_from_card(quest, "", self.reader.view_index)
        self.assertEqual(self.way_back.button.text(), "← Retour au guide")
        self.way_back.button.click()
        QTest.qWait(50)
        self.assertEqual((self.page.guides_view.current_guide_id, self.reader.view_index), (guide, 26))
        self.assertEqual((self.way_back.button.text(), self.way_back.button.isHidden()), ("← Retour", False))
        self.way_back.button.click()
        QTest.qWait(50)
        self.assertEqual((self.page.guides_view.current_guide_id, self.reader.view_index), ("source_guide:2214", 21))
        self.assertTrue(self.way_back.button.isHidden())

    def test_leaving_by_hand_forgets_the_way_back(self) -> None:
        reader = self._open(2211, 27)
        reader.navigate_entity("guide", "source_guide:2211", source="guide_step", step=24)
        self.assertFalse(self.way_back.button.isHidden())
        self.page._restore_guides_catalog_home()
        self.assertTrue(self.way_back.button.isHidden())
        self.assertFalse(self.page.navigate_to_entity("guide", "source_guide:2211", source="guide_step", step=24))

    def test_a_sheet_opened_otherwise_offers_no_way_back(self) -> None:
        self.leave()
        self.page.prepare_external_tab_navigation(QUESTS_TAB)  # the Atlas menu
        self.assertTrue(self.way_back.button.isHidden())
        quest = self.page.quest_page.selected_quest_id
        self.assertTrue(self.page.navigate_to_entity("quest", quest, source="quests"))
        self.assertTrue(self.way_back.button.isHidden())


class CopyShortcutTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self.settings = ProfileSettingsService(temporary_root(self) / "profiles.json")
        self.options = CopyOptions(self.settings)

    def test_none_by_default_and_refused_when_organizer_has_it(self) -> None:
        self.assertEqual(self.options.hotkey, "")
        self.settings.update_values({KEY_STOP_SCRIPT_HOTKEY: "F9", client_slot_hotkey_key(1): "F2", KEY_SWITCH_MOVEMENT: True})
        for taken, owner in (("F9", "Stop script"), ("F2", "Personnage 2"), ("END", "Switch Déplacement")):
            with self.subTest(key=taken):
                self.assertEqual(self.options.save_hotkey(taken), f"Déjà utilisé par {owner}.")
                self.assertEqual(self.options.hotkey, "")
        self.assertIn("Ajoute Ctrl", self.options.save_hotkey("A"))
        self.assertEqual(self.options.save_hotkey("ctrl+f8"), "")
        self.assertEqual(self.options.save_hotkey("CTRL+F8"), "")  # its own key again
        self.assertEqual(CopyOptions(self.settings).hotkey, "CTRL+F8")
        self.assertEqual(self.options.save_hotkey(""), "")
        self.assertEqual(self.options.hotkey, "")

    def test_organizer_refuses_the_key_of_the_guides(self) -> None:
        from app.pages.organizer.organizer_hotkeys import OrganizerHotkeysMixin

        organizer = SimpleNamespace(profiles={KEY_COPY_POSITION_HOTKEY: "F8"})
        self.assertEqual(OrganizerHotkeysMixin.global_hotkey_owner(organizer, "f8"), COPY_POSITION_LABEL)

    def test_the_action_comes_after_organizer_in_both_modes(self) -> None:
        self.settings.update_values({KEY_COPY_POSITION_HOTKEY: "F8", KEY_NEXT_CHARACTER_HOTKEY: "F7", KEY_STOP_SCRIPT_HOTKEY: "F9"})
        from dataclasses import replace

        with patch("app.core.settings.PROFILE_FILE", self.settings.profile_path):
            settings = load_settings()
        self.assertEqual(settings.copy_position_hotkey, "F8")
        for mode in ("macro", "mirror"):
            actions = build_hotkey_actions(replace(settings, macro_mode=mode))
            self.assertEqual((actions[-1].action_id, actions[-1].hotkey_text), (COPY_POSITION, "F8"))
            self.assertEqual([row.action_id for row in actions].count(COPY_POSITION), 1)
        self.assertNotIn(COPY_POSITION, [row.action_id for row in build_hotkey_actions(replace(settings, copy_position_hotkey=""))])
        self.assertIn(COPY_POSITION, COMMAND_ACTIONS)  # the key itself never reaches the game

    def test_the_runtime_only_calls_the_application_on_its_own_thread(self) -> None:
        called: list[int] = []
        runtime = runtime_state.AtlasRuntime(copy_position_callback=lambda: called.append(threading.get_ident()))
        runtime._settings = SimpleNamespace(macro_mode="mirror")
        runtime._running = runtime._admin_ok = True
        worker = threading.Thread(target=runtime._handle_hotkey, args=(COPY_POSITION, {}))
        worker.start()
        worker.join()
        self.assertEqual(called, [])
        self.app.processEvents()
        self.assertEqual(called, [threading.get_ident()])
        self.assertFalse(runtime.macro_lock.active_label)

    def test_the_settings_page_saves_both_choices(self) -> None:
        saved = Mock()
        page = SettingsPage(topmost=False, set_topmost=Mock(), shortcut_saved=saved, open_dev_ui=Mock(), options=self.options)
        self.addCleanup(page.deleteLater)
        self.assertTrue(page.copy_check.isChecked())
        page.copy_check.click()
        self.assertFalse(self.options.on_validate)
        button = page.hotkey_button
        self.assertEqual(button.text(), HotkeyButton.NONE)
        button.click()
        self.assertEqual(button.text(), HotkeyButton.WAITING)
        QTest.keyClick(button, Qt.Key_Control, Qt.ControlModifier)  # still waiting for the key itself
        QTest.keyClick(button, Qt.Key_F8, Qt.ControlModifier)
        self.assertEqual((button.text(), self.options.hotkey), ("CTRL+F8", "CTRL+F8"))
        saved.assert_called_once_with()
        self.settings.update_values({KEY_STOP_SCRIPT_HOTKEY: "F9"})
        button.click()
        QTest.keyClick(button, Qt.Key_F9)
        self.assertIn("Stop script", page.hotkey_note.text())
        button.click()
        QTest.keyClick(button, Qt.Key_Escape)
        self.assertEqual((button.text(), saved.call_count), ("CTRL+F8", 1))


if __name__ == "__main__":
    unittest.main()

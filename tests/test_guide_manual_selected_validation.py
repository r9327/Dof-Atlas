from __future__ import annotations

import os
import re
import tempfile
import unittest
from html import unescape
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QFrame, QLabel, QPushButton

from app.modules.encyclopedia.services.guide_progress_service import GuideProgressService
from app.modules.encyclopedia.services.guide_shared_route_contract import project_authorized_guide
from PySide6.QtWidgets import QLabel, QFrame
from app.modules.encyclopedia.views.shared_manual_guide_view import SharedGuideManualView
from tests.helpers import drain_qt_deferred_deletes
from tests.test_guide_ultime_manual_ui_navigation import (
    _FakeManualUiService,
    _FakeParticipantService,
)


class _SavedGuideService(_FakeManualUiService):
    """A real atomic GuideProgressService behind the actual Qt view."""

    def __init__(self, path: Path):
        super().__init__()
        self.guide_progress = GuideProgressService(path)
        self.progress_id = "catalog_manual:test_selection"
        self.automatic: set[tuple[str, int]] = set()
        self.blocked: set[tuple[str, int]] = set()

    def reload_progress(self) -> None:
        self.guide_progress.reload()

    def page_key(self, _card: dict, index: int = 0) -> str:
        return f"page:stable:test_selection:{index}"

    def page_checked(self, character_key: str, card: dict, index: int) -> bool:
        return self.guide_progress.is_manual_step_completed(
            character_key, self.progress_id, self.page_key(card, index)
        )

    def card_auto_complete(self, character_key: str, card: dict) -> bool:
        return (character_key, self.cards.index(card)) in self.automatic

    def manual_order_choice_blocking(self, character_key: str, card: dict) -> bool:
        return (character_key, self.cards.index(card)) in self.blocked

    def route_sheet_progress(self, character_key: str) -> tuple[int, int]:
        done = sum(
            self.card_auto_complete(character_key, card)
            or self.page_checked(character_key, card, index)
            for index, card in enumerate(self.cards)
        )
        return int(done), len(self.cards)

    def first_incomplete_index(self, character_key: str) -> int:
        for index, card in enumerate(self.cards):
            if not (
                self.card_auto_complete(character_key, card)
                or self.page_checked(character_key, card, index)
            ):
                return index
        return max(0, len(self.cards) - 1)


class _ThreeParticipants(_FakeParticipantService):
    def available_characters(self):
        return super().available_characters() + (
            SimpleNamespace(key="character:3", label="Gamma", connected=False),
        )


class GuideManualSelectedValidationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "guide_progress.json"
        self.service = _SavedGuideService(self.path)
        self.participants = _ThreeParticipants()
        self.view = SharedGuideManualView(
            self.service,
            character_key="character:1",
            participant_service=self.participants,
        )
        self.view.show()
        QApplication.processEvents()

    def tearDown(self) -> None:
        self.view.close()
        self.view.deleteLater()
        drain_qt_deferred_deletes()
        self.temp.cleanup()

    def _check(self, character_key: str, sheet_index: int = 0) -> bool:
        return self.service.page_checked(
            character_key,
            self.service.cards[sheet_index],
            sheet_index,
        )

    def _show_sheet(self, index: int = 0) -> None:
        self.view._show_index(index)
        QApplication.processEvents()

    def test_bonta_order_button_targets_selected_not_browsing_character(self) -> None:
        from unittest.mock import Mock

        self.participants.save_selected_keys(("character:2",))
        self.service.manual_order_choice_required = (
            lambda character_key, _card: character_key == "character:2"
        )
        self.service.manual_order_options_for_card = (
            lambda _card: ("Œil Attentif",)
        )
        self.service.set_bonta_order = Mock()

        self.view.refresh()
        button = self.view.findChild(QPushButton, "GuideManualOrderButton")
        self.assertIsNotNone(button)
        self.assertEqual(button.text(), "Œil Attentif")
        button.click()
        self.service.set_bonta_order.assert_called_once_with(
            "character:2", "Œil Attentif",
        )

    def test_multiple_selected_characters_show_order_prompt_not_write_button(self) -> None:
        from unittest.mock import Mock

        self.participants.save_selected_keys(("character:1", "character:2"))
        self.service.manual_order_choice_required = (
            lambda character_key, _card: character_key == "character:2"
        )
        self.service.manual_order_options_for_card = (
            lambda _card: ("Œil Attentif",)
        )
        self.service.set_bonta_order = Mock()

        self.view.refresh()
        notice = self.view.findChild(QFrame, "GuideManualOrderChoice")
        self.assertIsNotNone(notice)
        self.assertTrue(any(
            "un seul personnage" in label.text()
            for label in notice.findChildren(QLabel)
        ))
        self.assertIsNone(self.view.findChild(QPushButton, "GuideManualOrderButton"))
        self.service.set_bonta_order.assert_not_called()

    def test_order_control_never_writes_browsing_profile_without_selection(self) -> None:
        from unittest.mock import Mock

        self.participants.save_selected_keys(())
        self.service.manual_order_choice_required = lambda *_args: True
        self.service.manual_order_options_for_card = (
            lambda _card: ("Œil Attentif",)
        )
        self.service.set_bonta_order = Mock()
        self.view.refresh()
        self.assertIsNone(self.view.findChild(QPushButton, "GuideManualOrderButton"))
        self.service.set_bonta_order.assert_not_called()

    def test_legend_exists_only_on_first_rendered_guide_sheet(self) -> None:
        self._show_sheet(0)
        first = self.view.cards_layout.itemAt(0).widget()
        self.assertIsNotNone(first.findChild(QFrame, "GuideManualLegendCard"))
        self._show_sheet(1)
        second = self.view.cards_layout.itemAt(0).widget()
        self.assertIsNone(second.findChild(QFrame, "GuideManualLegendCard"))
        self.assertEqual(self.view.rendered_card_count, 1)

    def test_validation_stays_plain_text_with_indexed_checked_outline(self) -> None:
        from app.ui.theme import PALETTE, atlas_stylesheet

        style = atlas_stylesheet()
        checked_selector = "#GuideManualPageCheck:checked,\n#GuideManualPageCheck:checked:disabled {"
        self.assertIn(checked_selector, style)
        rules = style.split(checked_selector, 1)[1].split("}", 1)[0]
        self.assertIn(f"color: {PALETTE['GREEN']}", rules)
        self.assertIn(f"border-color: {PALETTE['GREEN_BORDER']}", rules)
        self.assertNotIn("background:", rules)
        self.participants.save_selected_keys(("character:1",))
        self._show_sheet()
        button = self.view.validation_layout.itemAt(0).widget()
        self.assertEqual(button.text(), "Valider")
        self.assertFalse(button.isChecked())
        button.click()
        self._show_sheet(0)
        validated = self.view.validation_layout.itemAt(0).widget()
        self.assertEqual(validated.text(), "Valider")
        self.assertTrue(validated.isChecked())

    def test_empty_selection_never_writes_global_character(self) -> None:
        self.participants.save_selected_keys(())
        self._show_sheet()
        button = self.view.validation_layout.itemAt(0).widget()
        self.assertTrue(button.isEnabled())
        self.assertEqual(button.text(), "Valider")
        button.click()
        QApplication.processEvents()
        self.assertTrue(self.view.participants_button.isChecked())
        # Opening the explicit picker never writes the browsing identity.
        self.assertFalse(self._check("character:1"))
        self.assertFalse(self.path.exists())

    def test_select_then_validate_and_undo_affects_only_selected_identities(self) -> None:
        self.participants.save_selected_keys(("character:1",))
        self._show_sheet()
        self.view.validation_layout.itemAt(0).widget().click()
        self.assertTrue(self._check("character:1"))
        self.assertFalse(self._check("character:2"))
        self.assertFalse(self._check("character:3"))

        # Change selection through a real portrait click, without reopening Guide.
        self.view._participant_buttons["character:2"].click()
        QApplication.processEvents()
        # The first Valider legitimately advanced to the next incomplete
        # sheet. Navigate back to the source sheet before testing mixed-team
        # completion; never assert a click on the next page changed page zero.
        self._show_sheet(0)
        control = self.view.validation_layout.itemAt(0).widget()
        self.assertEqual(control.text(), "Valider")
        control.click()
        self.assertTrue(self._check("character:1"))
        self.assertTrue(self._check("character:2"))
        self.assertFalse(self._check("character:3"))

        self.view._participant_buttons["character:1"].click()
        QApplication.processEvents()
        self._show_sheet(0)
        control = self.view.validation_layout.itemAt(0).widget()
        self.assertEqual(control.text(), "Valider")
        control.click()
        self.assertTrue(self._check("character:1"))
        self.assertFalse(self._check("character:2"))
        self.assertFalse(self._check("character:3"))
        self.assertTrue(
            GuideProgressService(self.path).is_manual_step_completed(
                "character:1", self.service.progress_id, self.service.page_key(self.service.cards[0], 0)
            )
        )

    def test_automatic_evidence_survives_manual_undo(self) -> None:
        self.participants.save_selected_keys(("character:1", "character:2"))
        self.service.automatic.add(("character:1", 0))
        self._show_sheet()
        self.view.validation_layout.itemAt(0).widget().click()
        self.assertFalse(self._check("character:1"))
        self.assertTrue(self._check("character:2"))

        self.service.automatic.add(("character:2", 0))
        self._show_sheet()
        self.assertEqual(self.view.validation_layout.itemAt(0).widget().text(), "Valider")
        self.view.validation_layout.itemAt(0).widget().click()
        self.assertFalse(self._check("character:2"))
        self.assertTrue(self.service.card_auto_complete("character:2", self.service.cards[0]))

    def test_blocked_participant_prevents_partial_team_write(self) -> None:
        self.participants.save_selected_keys(("character:1", "character:2"))
        self.service.blocked.add(("character:2", 0))
        self._show_sheet()
        control = self.view.validation_layout.itemAt(0).widget()
        self.assertFalse(control.isEnabled())
        self.assertIn("ordre", control.text())
        self.assertFalse(self._check("character:1"))
        self.assertFalse(self._check("character:2"))
        self.assertFalse(self.path.exists())

    def test_unregistered_selected_identity_is_never_written(self) -> None:
        self.participants.save_selected_keys(("character:1", "character:999"))
        self._show_sheet()
        self.view.validation_layout.itemAt(0).widget().click()
        self.assertTrue(self._check("character:1"))
        self.assertFalse(
            GuideProgressService(self.path).manual_steps(
                "character:999", self.service.progress_id
            )
        )

    def test_unknown_participant_progress_is_not_reported_as_zero(self) -> None:
        self.participants.save_selected_keys(("character:1",))
        self.service.route_sheet_progress = lambda key: (
            (0, 0) if key == "character:1" else (0, len(self.service.cards))
        )
        self.view._refresh_participants_panel()
        self.view._refresh_header()

        unknown = self.view._participant_buttons["character:1"]
        known_zero = self.view._participant_buttons["character:2"]
        self.assertIsNone(unknown.progress)
        self.assertIn("progression inconnue", unknown.toolTip())
        self.assertEqual(known_zero.progress, 0)
        self.assertIn("0 %", known_zero.toolTip())
        self.assertEqual(self.view.global_progress_label.text(), "—")
        self.assertIsNone(self.view.progress_donut._percent)
        self.assertEqual(self.view.global_progress_label.text(), "—")
        self.assertEqual(self.view.global_progress_bar.value(), 0)
        self.assertFalse(hasattr(self.view, "current_button"))

    def test_known_zero_progress_still_displays_zero(self) -> None:
        self.participants.save_selected_keys(("character:1",))
        self.view._refresh_participants_panel()
        self.view._refresh_header()
        self.assertEqual(self.view._participant_buttons["character:1"].progress, 0)
        self.assertEqual(self.view.global_progress_label.text(), "0 %")
        self.assertEqual((self.view.global_progress_bar.value(), self.view.global_progress_bar.maximum()), (0, 2))
        self.assertEqual(self.view.progress_donut._percent, 0)

    def test_external_progress_refresh_updates_existing_portrait(self) -> None:
        self.participants.save_selected_keys(("character:1",))
        self.view._refresh_participants_panel()
        portrait = self.view._participant_buttons["character:1"]
        self.assertEqual(portrait.progress, 0)

        first = self.service.cards[0]
        self.service.guide_progress.set_manual_step_completed(
            "character:1", self.service.progress_id, self.service.page_key(first, 0), True,
        )
        self.view.refresh()
        self.assertIs(self.view._participant_buttons["character:1"], portrait)
        self.assertEqual(portrait.progress, 50)
        self.assertIn("50 %", portrait.toolTip())

    def test_live_validation_and_external_selection_reuse_existing_portraits(self) -> None:
        self.participants.save_selected_keys(("character:1",))
        self.view.refresh()
        portrait = self.view._participant_buttons["character:1"]
        other = self.view._participant_buttons["character:2"]
        self.view._page_toggled_for_participants(self.service.cards[0], 0, True)
        QApplication.processEvents()
        self.assertIs(self.view._participant_buttons["character:1"], portrait)
        self.assertEqual(portrait.progress, 50)
        self.participants.save_selected_keys(("character:2",))
        self.view.refresh()
        self.assertIs(self.view._participant_buttons["character:1"], portrait)
        self.assertIs(self.view._participant_buttons["character:2"], other)
        self.assertFalse(portrait.isChecked())
        self.assertTrue(other.isChecked())
        self.assertTrue(self._check("character:1"))
        self.assertFalse(self._check("character:2"))

    def test_team_progress_reuses_same_sheet_flags_for_preparation(self):
        from unittest.mock import Mock
        self.participants.save_selected_keys(("character:1", "character:2"))
        self.service.route_completion_flags = Mock(side_effect=lambda key:
            b"\x01\x00" if key == "character:1" else b"\x00\x01")
        self.service.route_sheet_progress = lambda key: (1, 2)
        self.service.cards[0]["a_preparer"] = [
            {"item_id": 1, "name": "Potion", "quantity": 2},
        ]
        self.view.refresh()
        self.assertEqual(self.view.global_progress_bar.value(), 0)
        self.view.global_details_button.setChecked(True)
        self.view.preparation_button.setChecked(True)
        self.assertEqual(len(self.view._preparation_needs), 1)
        self.assertEqual(dict(self.view._preparation_needs[0].required_by_character),
                         {"character:2": 2})

    def test_team_progress_counts_shared_sheet_intersection(self) -> None:
        self.participants.save_selected_keys(("character:1", "character:2"))
        first, second = self.service.cards
        self.service.guide_progress.set_manual_step_completed(
            "character:1", self.service.progress_id, self.service.page_key(first, 0), True,
        )
        self.service.guide_progress.set_manual_step_completed(
            "character:2", self.service.progress_id, self.service.page_key(second, 1), True,
        )
        self.view.refresh()
        self.assertEqual(self.view.global_progress_label.text(), "0 %")
        self.assertEqual((self.view.global_progress_bar.value(), self.view.global_progress_bar.maximum()), (0, 2))
        self.assertEqual(self.view.progress_donut._percent, 0)

    def test_last_click_refreshes_completed_state_without_reopening_guide(self) -> None:
        self.participants.save_selected_keys(("character:1", "character:2"))
        first = self.service.cards[0]
        self.service.guide_progress.set_manual_steps_for_characters(
            ("character:1", "character:2"),
            self.service.progress_id,
            self.service.page_key(first, 0),
            True,
        )
        self._show_sheet(1)
        self.view.validation_layout.itemAt(0).widget().click()
        QApplication.processEvents()
        self.assertEqual(self.view.global_progress_label.text(), "100 %")
        self.assertEqual((self.view.global_progress_bar.value(), self.view.global_progress_bar.maximum()), (2, 2))
        # Completion lives in the global bar; the duplicate "Actuelle" action is gone.
        self.assertFalse(hasattr(self.view, "current_button"))
        self.assertEqual(self.view.global_progress_label.text(), "100 %")
        self.assertEqual(self.view.global_progress_bar.value(), 2)
        self.assertEqual(self.view.page_jump.suffix(), "/2")
        self.assertEqual(
            self.view.validation_layout.itemAt(0).widget().text(), "Valider"
        )

    def test_completed_team_has_no_phantom_current_sheet(self) -> None:
        self.participants.save_selected_keys(("character:1", "character:2"))
        for index, card in enumerate(self.service.cards):
            self.service.guide_progress.set_manual_steps_for_characters(
                ("character:1", "character:2"),
                self.service.progress_id,
                self.service.page_key(card, index),
                True,
            )
        self.view.refresh()
        self.assertEqual(self.view.global_progress_label.text(), "100 %")
        self.assertEqual((self.view.global_progress_bar.value(), self.view.global_progress_bar.maximum()), (2, 2))
        self.assertFalse(hasattr(self.view, "current_button"))
        self.assertEqual(self.view.global_progress_label.text(), "100 %")
        self.assertEqual(self.view.global_progress_bar.value(), 2)


class ImportedSourceSharedManualUiTests(unittest.TestCase):
    """Synthetic preview cards pass through the EXISTING shared Qt renderer."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self.addCleanup(drain_qt_deferred_deletes)

    @staticmethod
    def _source(guide_id: str = "fictional-cawotte") -> dict:
        return {
            "guide_id": guide_id, "title": "Fictitious guide",
            "steps": [
                {
                    "source_step_id": "starting-step", "title": "Start",
                    "coordinates": [-5, 2],
                    "actions": [
                        {
                            "action_id": "prepare", "kind": "prepare",
                            "text": "Préparer 2 Ressource fictive",
                            "items": [{"name": "Ressource fictive", "quantity": 2}],
                        },
                        {
                            "action_id": "travel", "kind": "travel",
                            "text": "Aller en [-5,2]", "coordinates": [-5, 2],
                        },
                        {
                            "action_id": "npc", "kind": "talk",
                            "text": "Parler au PNJ fictif", "npc": "PNJ fictif",
                            "dialogue_choice": "Réponse B fictive",
                        },
                        {
                            "action_id": "item", "kind": "item",
                            "text": "Acheter Ressource fictive",
                            "items": [{"name": "Ressource fictive", "quantity": 3}],
                        },
                        {
                            "action_id": "fight", "kind": "combat",
                            "text": "Vaincre le Monstre fictif",
                            "monsters": [{"name": "Monstre fictif", "quantity": 2}],
                        },
                        {
                            "action_id": "save", "kind": "keep",
                            "text": "Conserver Ressource fictive",
                            "items": [{"name": "Ressource fictive", "quantity": 1}],
                        },
                        {
                            "action_id": "warn", "kind": "warning",
                            "text": "Avant de partir : vérifier le PNJ fictif",
                        },
                    ],
                },
                {
                    "source_step_id": "ending-step", "title": "Next",
                    "actions": [{
                        "action_id": "next", "kind": "talk",
                        "text": "Parler au second PNJ fictif",
                    }],
                },
            ],
        }

    @staticmethod
    def _service(progress_path: Path, route: dict) -> _SavedGuideService:
        service = _SavedGuideService(progress_path)
        service.cards = route["steps"]
        service.progress_id = route["id"]
        service.guide_id = route["id"]
        service.guide_title = route["source_guide_metadata"]["title"]
        # Preserve identities by source guide + source step, never page index.
        service.page_key = lambda card, index=0: card["manual_stage_id"]
        return service

    def test_staged_candidate_previews_through_existing_shared_reader(self) -> None:
        """The immutable candidate store feeds the real Qt reader, not a fork."""
        from tools.atlas_guide_candidate_store import (
            publish_candidate, read_selected_route, selected_candidate,
        )
        from tools.atlas_guide_importer import prepare_preview

        source = {
            "schema_version": 1, "rights_verified": True,
            "reference_verified": True, "complete": True,
            "guides": [self._source()],
        }
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            store = base / "staged"
            progress = base / "not_created_progress.json"
            prepared = prepare_preview(
                source, expected_guides=1, expected_steps=2,
            )
            published = publish_candidate(prepared, root=store)
            sha = published["candidate_sha256"]
            self.assertEqual(selected_candidate(store), sha)
            route = read_selected_route(
                root=store, expected_selected=sha,
                route_id="source_guide:fictional-cawotte",
            )
            service = self._service(progress, route)
            service.manual_sections_for_card = (
                lambda *_args: self.fail("preview must not call legacy provider")
            )
            view = SharedGuideManualView(
                service, character_key="character:1",
                participant_service=_ThreeParticipants(),
            )
            try:
                view._show_index(0)
                QApplication.processEvents()
                sheet = view.findChild(QFrame, "GuideManualSheet")
                self.assertIsNotNone(sheet)
                rich = "\\n".join(label.text() for label in sheet.findChildren(QLabel))
                visible = unescape(re.sub(r"<[^>]+>", "", rich))
                for label in (
                    "PNJ fictif", "Réponse B fictive", "Monstre fictif",
                    "Avant de partir", "Conserver Ressource fictive",
                ):
                    self.assertIn(label, visible)
                self.assertIn("travel-copy:-5,2", rich)
                self.assertIn("item-copy:Ressource%20fictive", rich)
                self.assertEqual(route["source_compliance"], "NOT_CERTIFIED")
                self.assertFalse(progress.exists())
                self.assertEqual(selected_candidate(store), sha)
            finally:
                view.close()
                view.deleteLater()
                QApplication.processEvents()

    def test_reordered_staged_route_keeps_per_character_progress_identity(self) -> None:
        from tools.atlas_guide_candidate_store import (
            publish_candidate, read_selected_route,
        )
        from tools.atlas_guide_importer import prepare_preview

        source_guide = self._source()
        def wrap(guide):
            return {
                "schema_version": 1, "rights_verified": True,
                "reference_verified": True, "complete": True,
                "guides": [guide],
            }

        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            store = base / "staged"
            progress = base / "character_progress.json"
            first = prepare_preview(
                wrap(source_guide), expected_guides=1, expected_steps=2,
            )
            old = publish_candidate(first, root=store)["candidate_sha256"]
            old_route = read_selected_route(
                root=store, expected_selected=old,
                route_id="source_guide:fictional-cawotte",
            )
            old_service = self._service(progress, old_route)
            stable_id = old_service.cards[1]["manual_stage_id"]
            self.assertEqual(stable_id, "source:fictional-cawotte:ending-step")
            old_service.guide_progress.set_manual_step_completed(
                "character:1", old_service.progress_id, stable_id, True,
            )
            changed = self._source()
            changed["steps"].insert(0, {
                "source_step_id": "new-first", "title": "New before",
                "actions": [{
                    "action_id": "talk", "kind": "talk",
                    "text": "Parler au PNJ supplémentaire fictif",
                }],
            })
            new_preview = prepare_preview(
                wrap(changed), expected_guides=1, expected_steps=3,
            )
            new = publish_candidate(
                new_preview, root=store, expected_selected=old,
            )["candidate_sha256"]
            new_route = read_selected_route(
                root=store, expected_selected=new,
                route_id="source_guide:fictional-cawotte",
            )
            service = self._service(progress, new_route)
            self.assertEqual(service.cards[2]["manual_stage_id"], stable_id)
            self.assertTrue(service.page_checked("character:1", service.cards[2], 2))
            self.assertFalse(service.page_checked("character:2", service.cards[2], 2))
            self.assertFalse(service.page_checked("character:1", service.cards[0], 0))
            self.assertFalse(service.page_checked("character:1", service.cards[1], 1))
            self.assertEqual(service.route_sheet_progress("character:1"), (1, 3))
            self.assertEqual(service.route_sheet_progress("character:2"), (0, 3))
            self.assertEqual(new_route["source_compliance"], "NOT_CERTIFIED")

    def test_classic_coordinate_copies_even_with_macro_callback(self) -> None:
        from PySide6.QtWidgets import QToolButton

        with tempfile.TemporaryDirectory() as temp:
            route = project_authorized_guide(self._source())
            service = self._service(Path(temp) / "progress.json", route)
            launches = []
            view = SharedGuideManualView(
                service, character_key="character:1",
                participant_service=_ThreeParticipants(),
                travel_callback=lambda command, keys: launches.append((command, keys)),
            )
            try:
                view._show_index(0)
                QApplication.processEvents()
                sheet = view.findChild(QFrame, "GuideManualSheet")
                self.assertIsNotNone(sheet)
                coordinate = sheet.findChild(QLabel, "GuideManualPositionCopy")
                zaap = sheet.findChild(QToolButton, "GuideManualZaapShortcut")
                self.assertIsNotNone(coordinate)
                self.assertIsNotNone(zaap)
                self.assertIn("travel-copy:-5,2", coordinate.text())
                self.assertEqual(zaap.toolTip(), "Trajet optimisé via Zaap")
                QApplication.clipboard().setText("before")
                coordinate.linkActivated.emit("travel-copy:-5,2")
                self.assertEqual(QApplication.clipboard().text(), "/travel -5,2")
                self.assertEqual(launches, [])
                QApplication.clipboard().setText("before")
                zaap.click()
                self.assertEqual(QApplication.clipboard().text(), "/travel -5,2")
                self.assertEqual(launches, [])

                # A broken or non-boolean planner is never permission to
                # launch a macro; preserve the classic copy action instead.
                def broken_planner(_destination):
                    raise RuntimeError("offline planner unavailable")

                sheet.zaap_travel_callback = broken_planner
                QApplication.clipboard().setText("before")
                zaap.click()
                self.assertEqual(QApplication.clipboard().text(), "/travel -5,2")
                self.assertEqual(launches, [])
                sheet.zaap_travel_callback = lambda _destination: 1
                QApplication.clipboard().setText("before")
                zaap.click()
                self.assertEqual(QApplication.clipboard().text(), "/travel -5,2")
                self.assertEqual(launches, [])
                self.assertTrue(view._launch_travel_command("/travel -5,2"))
                self.assertEqual(launches, [("/travel -5,2", ("character:1",))])
            finally:
                view.close()
                view.deleteLater()
                QApplication.processEvents()

    def test_zaap_shortcut_uses_only_verified_matching_plan_when_clicked(self) -> None:
        from PySide6.QtWidgets import QToolButton
        from app.modules.encyclopedia.services.adventure_route_engine import RouteLocation
        from app.modules.encyclopedia.services.guide_route_planner import (
            GuideTravelPlan, TravelMode,
        )

        with tempfile.TemporaryDirectory() as temp:
            route = project_authorized_guide(self._source())
            service = self._service(Path(temp) / "progress.json", route)
            participants = _ThreeParticipants()
            participants.save_selected_keys(("character:1",))
            planned, launched = [], []

            def verified_plan(destination, keys):
                planned.append((destination, keys))
                return GuideTravelPlan(
                    mode=TravelMode.ZAAP_THEN_TRAVEL,
                    destination=RouteLocation(x=-5, y=2),
                    participant_keys=keys,
                    world="fictional-world",
                    zaap=RouteLocation(x=1, y=1),
                    evidence="fictional-independent-zaap-proof",
                )

            service.plan_verified_zaap_travel = verified_plan
            view = SharedGuideManualView(
                service, character_key="character:1",
                participant_service=participants,
                travel_callback=lambda command, keys: launched.append(
                    (command, keys)
                ),
            )
            try:
                view._show_index(0)
                QApplication.processEvents()
                self.assertEqual(planned, [])  # Zero route work during rendering.
                button = view.findChild(QToolButton, "GuideManualZaapShortcut")
                self.assertIsNotNone(button)
                button.click()
                self.assertEqual(planned, [((-5, 2), ("character:1",))])
                self.assertEqual(launched, [(
                    "/zaap 1,1 ; /travel -5,2", ("character:1",),
                )])

                # Wrong destination, even if returned as a typed travel plan,
                # cannot be sent to the selected character.
                service.plan_verified_zaap_travel = lambda _xy, keys: GuideTravelPlan(
                    mode=TravelMode.ZAAP_THEN_TRAVEL,
                    destination=RouteLocation(x=-4, y=2),
                    participant_keys=keys, world="fictional-world",
                    zaap=RouteLocation(x=1, y=1), evidence="fictional",
                )
                QApplication.clipboard().setText("before")
                button.click()
                self.assertEqual(QApplication.clipboard().text(), "/travel -5,2")
                self.assertEqual(len(launched), 1)

                # A typed plan for exactly the same selected identities is
                # still unsafe if it reverses the Organizer recipient order.
                participants.save_selected_keys(("character:1", "character:2"))
                self.assertEqual(
                    view.selected_participant_keys(),
                    ("character:1", "character:2"),
                )
                service.plan_verified_zaap_travel = verified_plan
                button.click()
                self.assertEqual(len(launched), 1)  # Character 2 is offline.

                # Bring only the two selected test accounts online. The
                # production guard must keep refusing character 3.
                participants.available_characters = lambda: (
                    SimpleNamespace(key="character:1", label="Alpha", connected=True),
                    SimpleNamespace(key="character:2", label="Beta", connected=True),
                    SimpleNamespace(key="character:3", label="Gamma", connected=False),
                )
                button.click()
                self.assertEqual(launched[-1], (
                    "/zaap 1,1 ; /travel -5,2",
                    ("character:1", "character:2"),
                ))
                self.assertEqual(len(launched), 2)

                service.plan_verified_zaap_travel = lambda _xy, keys: GuideTravelPlan(
                    mode=TravelMode.ZAAP_THEN_TRAVEL,
                    destination=RouteLocation(x=-5, y=2),
                    participant_keys=tuple(reversed(keys)),
                    world="fictional-world",
                    zaap=RouteLocation(x=1, y=1),
                    evidence="fictional-independent-zaap-proof",
                )
                QApplication.clipboard().setText("before")
                button.click()
                self.assertEqual(QApplication.clipboard().text(), "/travel -5,2")
                self.assertEqual(len(launched), 2)
            finally:
                view.close()
                view.deleteLater()
                QApplication.processEvents()

    def test_zaap_checks_connections_and_selection_again_after_planning(self) -> None:
        from PySide6.QtWidgets import QToolButton
        from app.modules.encyclopedia.services.adventure_route_engine import RouteLocation
        from app.modules.encyclopedia.services.guide_route_planner import (
            GuideTravelPlan, TravelMode,
        )

        with tempfile.TemporaryDirectory() as temp:
            route = project_authorized_guide(self._source())
            service = self._service(Path(temp) / "progress.json", route)
            participants = _ThreeParticipants()
            participants.save_selected_keys(("character:1",))
            launched = []
            def verified_plan(_destination, keys):
                return GuideTravelPlan(
                    mode=TravelMode.ZAAP_THEN_TRAVEL,
                    destination=RouteLocation(x=-5, y=2),
                    participant_keys=keys, world="fictional-world",
                    zaap=RouteLocation(x=1, y=1),
                    evidence="fictional-independent-zaap-proof",
                )
            service.plan_verified_zaap_travel = verified_plan
            view = SharedGuideManualView(
                service, character_key="character:1",
                participant_service=participants,
                travel_callback=lambda command, keys: launched.append((command, keys)),
            )
            try:
                view._show_index(0)
                QApplication.processEvents()
                button = view.findChild(QToolButton, "GuideManualZaapShortcut")
                self.assertIsNotNone(button)

                # The participant disconnects while the provider is computing.
                calls = []
                def changing_inventory():
                    calls.append(True)
                    return (SimpleNamespace(
                        key="character:1", label="Alpha", connected=len(calls) == 1,
                    ),)
                participants.available_characters = changing_inventory
                QApplication.clipboard().setText("before")
                button.click()
                self.assertEqual(len(calls), 2)
                self.assertEqual(launched, [])
                self.assertEqual(QApplication.clipboard().text(), "/travel -5,2")

                # A provider-side selection change is also a hard stop.
                participants.available_characters = lambda: (
                    SimpleNamespace(key="character:1", label="Alpha", connected=True),
                )
                def mutated_selection(destination, keys):
                    participants.save_selected_keys(("character:1", "character:2"))
                    return verified_plan(destination, keys)
                service.plan_verified_zaap_travel = mutated_selection
                QApplication.clipboard().setText("before")
                button.click()
                self.assertEqual(launched, [])
                self.assertEqual(QApplication.clipboard().text(), "/travel -5,2")
            finally:
                view.close()
                view.deleteLater()
                QApplication.processEvents()

    def test_zaap_rejects_missing_live_transport_and_ambiguous_recipient(self) -> None:
        from unittest.mock import Mock

        with tempfile.TemporaryDirectory() as temp:
            service = self._service(
                Path(temp) / "progress.json", project_authorized_guide(self._source()),
            )
            participants = _ThreeParticipants()
            participants.save_selected_keys(("character:1",))
            service.plan_verified_zaap_travel = Mock()
            launch = Mock()
            view = SharedGuideManualView(
                service, character_key="character:1",
                participant_service=participants, travel_callback=launch,
            )
            try:
                self.assertTrue(participants.available_characters()[0].connected)
                # The local window is still present, but live transport is not.
                participants.available_travel_characters = lambda: (
                    SimpleNamespace(key="character:1", connected=False),
                )
                self.assertFalse(view._launch_zaap_travel_plan("-5,2"))
                # An ambiguous binding must not collapse into one set entry.
                participants.available_travel_characters = lambda: (
                    SimpleNamespace(key="character:1", connected=True),
                    SimpleNamespace(key="character:1", connected=True),
                )
                self.assertFalse(view._launch_zaap_travel_plan("-5,2"))
                service.plan_verified_zaap_travel.assert_not_called()
                launch.assert_not_called()
            finally:
                view.close()
                view.deleteLater()
                drain_qt_deferred_deletes()

    def test_zaap_external_failures_and_ambiguous_callback_fail_closed(self) -> None:
        from PySide6.QtWidgets import QToolButton
        from app.modules.encyclopedia.services.adventure_route_engine import RouteLocation
        from app.modules.encyclopedia.services.guide_route_planner import (
            GuideTravelPlan, TravelMode,
        )

        with tempfile.TemporaryDirectory() as temp:
            route = project_authorized_guide(self._source())
            service = self._service(Path(temp) / "progress.json", route)
            participants = _ThreeParticipants()
            participants.save_selected_keys(("character:1",))
            launched = []
            def verified_plan(_destination, keys):
                return GuideTravelPlan(
                    mode=TravelMode.ZAAP_THEN_TRAVEL,
                    destination=RouteLocation(x=-5, y=2),
                    participant_keys=keys, world="fictional-world",
                    zaap=RouteLocation(x=1, y=1),
                    evidence="fictional-independent-zaap-proof",
                )
            service.plan_verified_zaap_travel = verified_plan
            view = SharedGuideManualView(
                service, character_key="character:1",
                participant_service=participants,
                travel_callback=lambda command, keys: launched.append((command, keys)),
            )
            try:
                view._show_index(0)
                QApplication.processEvents()
                button = view.findChild(QToolButton, "GuideManualZaapShortcut")
                self.assertIsNotNone(button)

                def fail(*_args):
                    raise RuntimeError("synthetic unavailable service")

                service.plan_verified_zaap_travel = fail
                QApplication.clipboard().setText("before")
                button.click()
                self.assertEqual(QApplication.clipboard().text(), "/travel -5,2")
                self.assertEqual(launched, [])

                # Callback errors and an integer response are not success.
                service.plan_verified_zaap_travel = verified_plan
                view.travel_callback = fail
                QApplication.clipboard().setText("before")
                button.click()
                self.assertEqual(QApplication.clipboard().text(), "/travel -5,2")
                view.travel_callback = lambda command, keys: 0
                QApplication.clipboard().setText("before")
                button.click()
                self.assertEqual(QApplication.clipboard().text(), "/travel -5,2")

                # No live inventory means no plan and no macro invocation.
                participants.available_characters = fail
                QApplication.clipboard().setText("before")
                button.click()
                self.assertEqual(QApplication.clipboard().text(), "/travel -5,2")
                self.assertEqual(launched, [])
            finally:
                view.close()
                view.deleteLater()
                QApplication.processEvents()

    def test_preview_preserves_source_sections_and_clickable_roles(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            route = project_authorized_guide(self._source())
            service = self._service(Path(temp) / "progress.json", route)
            def forbidden_provider(*_args):
                raise AssertionError("source sections must not be rebuilt by a legacy provider")
            service.manual_sections_for_card = forbidden_provider
            service.manual_lines_for_card = forbidden_provider
            sheet = None
            try:
                from app.modules.encyclopedia.views.shared_manual_guide_view import SharedGuideManualCard
                sheet = SharedGuideManualCard(service, "character:1", service.cards[0], 0)
                QApplication.processEvents()
                rich = "\n".join(label.text() for label in sheet.findChildren(QLabel))
                visible = unescape(re.sub(r"<[^>]+>", "", rich))
                for expected in (
                    "Aller en [-5,2]", "PNJ fictif", "Monstre fictif",
                    "Conserver Ressource fictive", "Avant de partir",
                    "Réponse B fictive", "×3 Ressource fictive",
                    "×2 Monstre fictif",
                ):
                    self.assertIn(expected, visible)
                self.assertIn("travel-copy:-5,2", rich)
                self.assertIn("item-copy:Ressource%20fictive", rich)
                # Source preparation must remain on its original sheet.
                self.assertIn("Préparer 2 Ressource fictive", visible)
                # The fixture has a warning and keep-resource action.
                # Both must remain readable in source order, but must NOT
                # create subordinate Atlas cards inside this one source sheet.
                self.assertIsNone(sheet.findChild(QFrame, "GuideManualWarningSection"))
                self.assertIsNone(sheet.findChild(QFrame, "GuideManualResourceSection"))
                self.assertFalse(sheet.findChildren(QLabel, "GuideManualSectionTitle"))
                self.assertEqual(
                    [row.property("sourceActionId") for row in sheet.findChildren(
                        QFrame, "GuideManualLineRow",
                    )],
                    [action["action_id"] for action in
                     self._source()["steps"][0]["actions"]],
                )
                self.assertTrue(sheet.findChildren(QLabel, "GuideManualSourceActionDetail"))
                # Check source evidence is retained alongside visible values.
                self.assertEqual(
                    sheet.card["manual_sections"]["now"][2]["source_action"]["items"][0]["quantity"],
                    3,
                )
            finally:
                if sheet is not None:
                    sheet.close()
                    sheet.deleteLater()
                    QApplication.processEvents()

    def test_source_action_quest_shortcut_is_exact_not_guessed(self) -> None:
        from PySide6.QtTest import QSignalSpy
        from PySide6.QtWidgets import QToolButton
        from app.modules.encyclopedia.views.shared_manual_guide_view import SharedGuideManualCard

        source = self._source()
        source["steps"][0]["quest_ids"] = [321, 654]
        for action in source["steps"][0]["actions"]:
            # An explicit empty list must suppress the legacy page-wide
            # single-quest heuristic, including for a linked travel action.
            action["quest_ids"] = []
        # A previous untagged row names the same Quest; it must NOT
        # consume the explicit shortcut owned by the later NPC action.
        source["steps"][0]["actions"][1].pop("quest_ids")
        source["steps"][0]["actions"][1]["text"] = "Aller en [-5,2] pour Quête #654"
        source["steps"][0]["actions"][2]["quest_ids"] = [654]
        with tempfile.TemporaryDirectory() as temp:
            route = project_authorized_guide(source)
            service = self._service(Path(temp) / "progress.json", route)
            service.quest_provider = SimpleNamespace(get_quest=lambda _qid: None)
            sheet = SharedGuideManualCard(
                service, "character:1", service.cards[0], 0
            )
            try:
                buttons = sheet.findChildren(
                    QToolButton, "GuideManualQuestInlineButton"
                )
                self.assertEqual(len(buttons), 1)
                self.assertEqual(buttons[0].toolTip(), "Quête #654")
                # Verify the button is attached to the exact action row,
                # not merely present somewhere earlier on the sheet.
                row_labels = buttons[0].parentWidget().findChildren(QLabel)
                # The real Guide renderer inserts colored HTML spans around
                # PNJ names; compare visible text, not raw QLabel rich text.
                rendered = unescape(re.sub(
                    r"<[^>]+>", "",
                    " ".join(label.text() for label in row_labels),
                ))
                self.assertIn("Parler au PNJ fictif", rendered)
                spy = QSignalSpy(sheet.questRequested)
                buttons[0].click()
                self.assertEqual(spy.count(), 1)
                self.assertEqual(int(spy.at(0)[0]), 654)
                self.assertEqual(sheet._shown_quest_ids, {654})
            finally:
                sheet.close()
                sheet.deleteLater()
                QApplication.processEvents()

    def test_imported_quest_shortcuts_follow_actions_across_sections(self) -> None:
        from PySide6.QtTest import QSignalSpy
        from PySide6.QtWidgets import QToolButton
        from app.modules.encyclopedia.views.shared_manual_guide_view import SharedGuideManualCard

        source = self._source()
        step = source["steps"][0]
        step["quest_ids"] = [654]
        # All three authored actions remain visible, but the universal UI
        # provides one Quest shortcut per Quest per sheet (no icon pollution).
        for action_index in (2, 5, 6):
            step["actions"][action_index]["quest_ids"] = [654]
        with tempfile.TemporaryDirectory() as temp:
            route = project_authorized_guide(source)
            service = self._service(Path(temp) / "progress.json", route)
            service.quest_provider = SimpleNamespace(get_quest=lambda _qid: None)
            sheet = SharedGuideManualCard(
                service, "character:1", service.cards[0], 0
            )
            try:
                buttons = sheet.findChildren(
                    QToolButton, "GuideManualQuestInlineButton"
                )
                self.assertEqual(len(buttons), 1)
                self.assertEqual(buttons[0].toolTip(), "Quête #654")
                self.assertEqual(sheet._shown_quest_ids, {654})
                rendered = unescape(re.sub(
                    r"<[^>]+>", "",
                    " ".join(label.text() for label in sheet.findChildren(QLabel)),
                ))
                for expected in (
                    "Parler au PNJ fictif",
                    "Conserver Ressource fictive",
                    "Avant de partir",
                ):
                    self.assertIn(expected, rendered)
                # The original three action-level Quest IDs are still kept.
                actions = sheet.card["manual_runtime_metadata"]["source_step"]["actions"]
                self.assertEqual(sum(654 in action.get("quest_ids", ())
                                     for action in actions), 3)
                spy = QSignalSpy(sheet.questRequested)
                buttons[0].click()
                self.assertEqual(spy.count(), 1)
                self.assertEqual(int(spy.at(0)[0]), 654)
            finally:
                sheet.close()
                sheet.deleteLater()
                QApplication.processEvents()

    def test_legacy_quest_shortcuts_still_appear_once_per_sheet(self) -> None:
        from PySide6.QtWidgets import QToolButton
        from app.modules.encyclopedia.views.shared_manual_guide_view import SharedGuideManualCard

        with tempfile.TemporaryDirectory() as temp:
            route = project_authorized_guide(self._source())
            service = self._service(Path(temp) / "progress.json", route)
            legacy = dict(service.cards[0])
            legacy.pop("source_step_id")
            legacy["manual_quest_ids"] = [654]
            # The fake service resolves automatic progress by card membership.
            # Keep the modified legacy card in that service's card inventory.
            service.cards[0] = legacy
            service.quest_provider = SimpleNamespace(
                get_quest=lambda qid: SimpleNamespace(name=f"Quest {qid}")
            )
            service.manual_sections_for_card = lambda *_args: {
                "now": [
                    {"kind": "action", "text": "Parler au PNJ A", "position": ""},
                    {"kind": "action", "text": "Parler au PNJ B", "position": ""},
                ]
            }
            sheet = SharedGuideManualCard(service, "character:1", legacy, 0)
            try:
                buttons = sheet.findChildren(
                    QToolButton, "GuideManualQuestInlineButton"
                )
                self.assertEqual(len(buttons), 1)
                self.assertEqual(buttons[0].toolTip(), "Quest 654")
            finally:
                sheet.close()
                sheet.deleteLater()
                QApplication.processEvents()

    def test_historical_guide_card_accepts_null_runtime_metadata(self) -> None:
        from app.modules.encyclopedia.views.shared_manual_guide_view import SharedGuideManualCard

        with tempfile.TemporaryDirectory() as temp:
            route = project_authorized_guide(self._source())
            service = self._service(Path(temp) / "progress.json", route)
            historical = dict(service.cards[0])
            historical.pop("source_step_id")
            historical["manual_runtime_metadata"] = None
            service.cards[0] = historical
            service.manual_sections_for_card = lambda *_args: {
                "now": [{
                    "kind": "action", "text": "Action historique fictive",
                    "position": "",
                }],
            }
            sheet = SharedGuideManualCard(service, "character:1", historical, 0)
            try:
                text = "\\n".join(label.text() for label in sheet.findChildren(QLabel))
                self.assertIn("Action historique fictive", text)
                self.assertNotIn("Vaincre le Monstre fictif", text)
            finally:
                sheet.close()
                sheet.deleteLater()
                QApplication.processEvents()

    def test_source_choice_and_dungeon_keep_shared_semantic_styles(self) -> None:
        from app.modules.encyclopedia.views.shared_manual_guide_view import SharedGuideManualCard

        source = self._source()
        actions = source["steps"][0]["actions"]
        actions.insert(5, {
            "action_id": "authored-choice", "kind": "choice",
            "text": "Sélectionner l'option B fictive",
        })
        actions.insert(6, {
            "action_id": "authored-dungeon", "kind": "dungeon",
            "text": "Entrer dans le sanctuaire fictif",
        })
        with tempfile.TemporaryDirectory() as temp:
            route = project_authorized_guide(source)
            service = self._service(Path(temp) / "progress.json", route)
            sheet = SharedGuideManualCard(service, "character:1", service.cards[0], 0)
            try:
                special = sheet.findChildren(QLabel, "GuideManualSpecial")
                dungeon = sheet.findChildren(QLabel, "GuideManualCombat")
                self.assertTrue(any(
                    "Sélectionner l'option B fictive" in unescape(label.text())
                    for label in special
                ))
                self.assertTrue(any(
                    "Entrer dans le sanctuaire fictif" in label.text()
                    for label in dungeon
                ))
            finally:
                sheet.close()
                sheet.deleteLater()
                QApplication.processEvents()

    def test_source_without_preparation_never_calls_legacy_provider(self) -> None:
        # A source step with no prepare actions is a valid empty inventory.
        # Opening the shared preparation panel must not ask a legacy service
        # to invent rows or hydrate all Quest content.
        with tempfile.TemporaryDirectory() as temp:
            route = project_authorized_guide(self._source())
            service = self._service(Path(temp) / "progress.json", route)
            source_card = service.cards[1]
            self.assertEqual(source_card["a_preparer"], [])

            def forbidden_provider(*_args):
                raise AssertionError("source preparation must not fall back to legacy")

            service.manual_sections_for_card = forbidden_provider
            from app.modules.encyclopedia.services.guide_preparation_model import aggregate_route_team_remaining

            participants = (("character:1", b"\x00"),)
            requirements = aggregate_route_team_remaining(
                (source_card,), participants,
                sections_for_character_card=service.manual_sections_for_card,
            )
            self.assertEqual(requirements, ())

            # Existing optimized routes still have their historical fallback.
            legacy_card = dict(source_card)
            legacy_card.pop("source_step_id")
            self.assertIs(legacy_card["manual_source"], True)
            service.manual_sections_for_card = lambda *_args: {
                "prepare": [{"text": "Prépare 2 x Composant fictif"}]
            }
            legacy_requirements = aggregate_route_team_remaining(
                (legacy_card,), participants,
                sections_for_character_card=service.manual_sections_for_card,
            )
            self.assertEqual(len(legacy_requirements), 1)
            legacy = legacy_requirements[0]
            self.assertEqual((legacy.item_id, legacy.name, legacy.required_total),
                             (None, "Composant fictif", 2))

    def test_imported_source_preparation_uses_own_sections_with_selected_character(self) -> None:
        # The real global panel must never hydrate a legacy catalog when
        # one or more characters are explicitly selected for a source route.
        with tempfile.TemporaryDirectory() as temp:
            route = project_authorized_guide(self._source())
            service = self._service(Path(temp) / "progress.json", route)
            participants = _ThreeParticipants()
            participants.save_selected_keys(("character:1", "character:2"))

            def forbidden_provider(*_args):
                raise AssertionError("source preparation must not query legacy guides")

            service.manual_sections_for_card = forbidden_provider
            view = SharedGuideManualView(
                service, character_key="character:1",
                participant_service=participants,
            )
            try:
                view._load_preparation_needs()
                self.assertTrue(view._preparation_loaded)
                items = {need.name: need for need in view._preparation_needs}
                self.assertIn("Ressource fictive", items)
                self.assertEqual(
                    {key for key, _quantity in
                     items["Ressource fictive"].required_by_character},
                    {"character:1", "character:2"},
                )
                self.assertEqual(items["Ressource fictive"].required_total, 4)
            finally:
                view.close()
                view.deleteLater()
                QApplication.processEvents()

    def test_source_resources_skip_legacy_quest_evidence(self) -> None:
        from app.modules.encyclopedia.views.guide_ultime_manual_view import GuideUltimeManualCard

        source = self._source()
        source["steps"][0]["quest_ids"] = [123]
        card = project_authorized_guide(source)["steps"][0]

        def forbidden_evidence(_quest_id):
            raise AssertionError("source card must not hydrate legacy Quest evidence")

        service = SimpleNamespace(
            quest_provider=SimpleNamespace(guide_evidence=forbidden_evidence)
        )
        names = GuideUltimeManualCard._clickable_resource_names(service, card)
        self.assertIn("Ressource fictive", names)

        # Non-source guides still enrich their names from Quest evidence.
        legacy = dict(card)
        legacy.pop("source_step_id")
        self.assertIs(legacy["manual_source"], True)
        service.quest_provider.guide_evidence = lambda _quest_id: {
            "items": [{"name": "Objet historique fictif"}]
        }
        names = GuideUltimeManualCard._clickable_resource_names(service, legacy)
        self.assertIn("Objet historique fictif", names)

    def test_source_npc_uses_explicit_name_color_in_action_and_details(self) -> None:
        from app.ui.theme import PALETTE
        NPC_COLOR = PALETTE["YELLOW"]
        from app.modules.encyclopedia.views.shared_manual_guide_view import SharedGuideManualCard

        source = self._source()
        actions = source["steps"][0]["actions"]
        actions[2]["text"] = "Interagir avec le veilleur fictif"
        actions[2]["npc"] = "le veilleur fictif"
        actions.insert(3, {
            "action_id": "other-npc", "kind": "talk",
            "text": "Choisir une option au dialogue",
            "npc": "guide fictif", "dialogue_choice": "Option B fictive",
        })
        with tempfile.TemporaryDirectory() as temp:
            route = project_authorized_guide(source)
            service = self._service(Path(temp) / "progress.json", route)
            sheet = SharedGuideManualCard(
                service, "character:1", service.cards[0], 0
            )
            try:
                rich = "\\n".join(label.text() for label in sheet.findChildren(QLabel))
                for npc in ("le veilleur fictif", "guide fictif"):
                    self.assertIn(
                        f'<span style="color:{NPC_COLOR};"><b>{npc}</b></span>',
                        rich,
                    )
                self.assertIn("Option B fictive", rich)
            finally:
                sheet.close()
                sheet.deleteLater()
                QApplication.processEvents()

    def test_empty_source_sections_never_fall_back_to_legacy_lines(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            route = project_authorized_guide(self._source())
            service = self._service(Path(temp) / "progress.json", route)
            source = dict(service.cards[0])
            source["manual_sections"] = {}
            service.cards[0] = source
            def forbidden_provider(*_args):
                raise AssertionError("missing source sections cannot be replaced by legacy data")
            service.manual_sections_for_card = forbidden_provider
            service.manual_lines_for_card = forbidden_provider
            from app.modules.encyclopedia.views.shared_manual_guide_view import SharedGuideManualCard
            # Exact-source mode must fail closed, never paint an apparently
            # valid but empty fiche when the authored sections are missing.
            with self.assertRaisesRegex(
                ValueError, "source-action order is incomplete",
            ):
                SharedGuideManualCard(service, "character:1", source, 0)

    def test_existing_guides_still_use_their_original_section_provider(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            route = project_authorized_guide(self._source())
            service = self._service(Path(temp) / "progress.json", route)
            ordinary = dict(service.cards[0])
            # Real Guide Succès / Sylvestre cards also have manual_source=True,
            # but are not authorized imports and may have no manual_sections.
            ordinary.pop("source_step_id")
            ordinary.pop("manual_sections")
            service.cards[0] = ordinary
            self.assertIs(ordinary["manual_source"], True)
            called = []
            def original_provider(_key, _card):
                called.append(True)
                return {"now": [{"kind": "action", "text": "Existing guide route line"}]}
            service.manual_sections_for_card = original_provider
            from app.modules.encyclopedia.views.shared_manual_guide_view import SharedGuideManualCard
            sheet = SharedGuideManualCard(service, "character:1", ordinary, 0)
            try:
                self.assertEqual(called, [True])
                texts = "\n".join(label.text() for label in sheet.findChildren(QLabel))
                self.assertIn("Existing guide route line", texts)
                self.assertNotIn("Vaincre le Monstre fictif", texts)
            finally:
                sheet.close()
                sheet.deleteLater()
                QApplication.processEvents()

    def test_source_validation_fills_selected_characters_and_reverses_manual_only(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "progress.json"
            route = project_authorized_guide(self._source())
            service = self._service(path, route)
            participants = _ThreeParticipants()
            participants.save_selected_keys(("character:1", "character:2"))
            # Automatic evidence for one character cannot be overwritten by
            # a manual batch on the same source step.
            service.automatic.add(("character:1", 0))
            view = SharedGuideManualView(
                service, character_key="character:1",
                participant_service=participants,
            )
            try:
                view.show()
                view._show_index(0)
                QApplication.processEvents()
                view.validation_layout.itemAt(0).widget().click()
                QApplication.processEvents()
                stage_id = route["steps"][0]["manual_stage_id"]
                self.assertFalse(service.guide_progress.is_manual_step_completed(
                    "character:1", route["id"], stage_id,
                ))
                self.assertTrue(service.guide_progress.is_manual_step_completed(
                    "character:2", route["id"], stage_id,
                ))
                self.assertFalse(service.guide_progress.is_manual_step_completed(
                    "character:3", route["id"], stage_id,
                ))
                view._show_index(0)
                QApplication.processEvents()
                view.validation_layout.itemAt(0).widget().click()
                QApplication.processEvents()
                self.assertFalse(service.guide_progress.is_manual_step_completed(
                    "character:2", route["id"], stage_id,
                ))
                self.assertTrue(service.card_auto_complete(
                    "character:1", service.cards[0],
                ))
            finally:
                view.close()
                view.deleteLater()
                QApplication.processEvents()

    def test_source_without_selected_identity_never_writes_progress(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "progress.json"
            route = project_authorized_guide(self._source())
            service = self._service(path, route)
            participants = _ThreeParticipants()
            participants.save_selected_keys(())
            view = SharedGuideManualView(
                service, character_key="character:1",
                participant_service=participants,
            )
            try:
                view.show()
                view._show_index(0)
                QApplication.processEvents()
                view.validation_layout.itemAt(0).widget().click()
                QApplication.processEvents()
                self.assertFalse(path.exists())
                self.assertTrue(view.participants_button.isChecked())
            finally:
                view.close()
                view.deleteLater()
                QApplication.processEvents()

    def test_view_validation_uses_per_character_stable_source_step_identity(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "progress.json"
            route = project_authorized_guide(self._source())
            service = self._service(path, route)
            participants = _ThreeParticipants()
            participants.save_selected_keys(("character:1",))
            view = SharedGuideManualView(
                service, character_key="character:1",
                participant_service=participants,
            )
            try:
                view.show()
                view._show_index(0)
                QApplication.processEvents()
                view.validation_layout.itemAt(0).widget().click()
                QApplication.processEvents()
                original_id = service.cards[0]["manual_stage_id"]
                self.assertTrue(service.guide_progress.is_manual_step_completed(
                    "character:1", route["id"], original_id,
                ))
                self.assertFalse(service.guide_progress.is_manual_step_completed(
                    "character:2", route["id"], original_id,
                ))
                different_guide = project_authorized_guide(self._source("fictional-other"))
                self.assertFalse(service.guide_progress.is_manual_step_completed(
                    "character:1", different_guide["id"],
                    different_guide["steps"][0]["manual_stage_id"],
                ))
                changed = self._source()
                changed["steps"].insert(0, {
                    "source_step_id": "inserted", "title": "Inserted",
                    "actions": [{
                        "action_id": "injected", "kind": "talk",
                        "text": "Fictional inserted step",
                    }],
                })
                changed_route = project_authorized_guide(changed)
                self.assertEqual(changed_route["steps"][1]["manual_stage_id"], original_id)
                self.assertTrue(service.guide_progress.is_manual_step_completed(
                    "character:1", route["id"], changed_route["steps"][1]["manual_stage_id"],
                ))
            finally:
                view.close()
                view.deleteLater()
                QApplication.processEvents()


if __name__ == "__main__":
    unittest.main()

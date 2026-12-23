from __future__ import annotations

import os
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QCheckBox

from app.modules.encyclopedia.views.shared_manual_preparation import _PreparationNeed
from app.modules.encyclopedia.services.guide_shared_route_contract import (
    project_authorized_guide,
)
from tests.imported_source_reader_case import ImportedSourceReaderCase


class SourceTeamProgressQtTests(ImportedSourceReaderCase):
    def test_shared_validation_uses_source_id_and_does_not_touch_other_guides(self):
        self.approved = True
        self.assertTrue(self.view.select_guide(self.service.guide_id))
        reader = self.view.stack.currentWidget()
        reader._show_index(0)
        QApplication.processEvents()
        reader.validation_layout.itemAt(0).widget().click()
        QApplication.processEvents()
        self.assertTrue(self.service.page_checked("character:1", self.service.cards[0]))
        self.assertFalse(self.service.page_checked("character:2", self.service.cards[0]))
        self.assertEqual(self.service.route_sheet_progress("character:1"), (1, 2))
        self.assertFalse(self.progress.manual_steps("character:1", "guide_ultime_v5"))
        self.assertFalse(self.progress.manual_steps(
            "character:1", "catalog_manual:dofus_sylvestre"
        ))
        self.view.set_character_key("character:2")
        reader._show_index(0)
        # The header intentionally describes the selected participant team,
        # not the character merely browsing the guide.
        self.assertEqual(reader.global_progress_label.text(), "50 %")
        self.view.guide_participant_service.save_selected_keys(("character:2",))
        reader.refresh(reset_to_active=True)
        reader._show_index(0)
        self.assertEqual(reader.global_progress_label.text(), "0 %")
        self.assertFalse(self.service.page_checked("character:2", self.service.cards[0]))
        self.assertTrue(reader._participant_buttons["character:1"].step_completed)
        self.assertFalse(reader._participant_buttons["character:2"].step_completed)

    def test_source_portrait_hides_saved_completion_on_preview_or_revocation(self):
        self.approved = True
        self.service.set_page_checked("character:1", self.service.cards[0], 0, True)
        self.assertTrue(self.view.select_guide(self.service.guide_id))
        reader = self.view.stack.currentWidget()
        reader._show_index(0)
        portrait = reader._participant_buttons["character:1"]
        self.assertTrue(portrait.step_completed)

        self.approved = False
        reader._show_index(0)
        self.assertFalse(portrait.step_completed)
        self.assertTrue(self.service.page_checked("character:1", self.service.cards[0]))

        self.approved = True
        reader._show_index(0)
        self.assertTrue(portrait.step_completed)
        self.service.cards[0]["manual_review_only"] = True
        reader.refresh()
        self.assertFalse(portrait.step_completed)

    def test_authorized_source_uses_atomic_shared_team_progress_and_undo(self):
        self.approved = True
        self.assertTrue(self.view.select_guide(self.service.guide_id))
        self.view.guide_participant_service.save_selected_keys(
            ("character:1", "character:2")
        )
        reader = self.view.stack.currentWidget()
        reader.refresh(reset_to_active=True)
        reader._show_index(0)
        QApplication.processEvents()
        reader.validation_layout.itemAt(0).widget().click()
        QApplication.processEvents()
        self.assertTrue(self.service.page_checked("character:1", self.service.cards[0]))
        self.assertTrue(self.service.page_checked("character:2", self.service.cards[0]))
        self.assertEqual(self.service.route_sheet_progress("character:1"), (1, 2))
        self.assertEqual(self.service.route_sheet_progress("character:2"), (1, 2))
        self.assertFalse(self.progress.manual_steps("character:1", "guide_ultime_v5"))
        # Undo only the selected second participant, preserving first.
        self.view.guide_participant_service.save_selected_keys(("character:2",))
        reader.refresh(reset_to_active=True)
        reader._show_index(0)
        QApplication.processEvents()
        undo = reader.validation_layout.itemAt(0).widget()
        self.assertEqual(undo.text(), "Valider")
        undo.click()
        QApplication.processEvents()
        self.assertTrue(self.service.page_checked("character:1", self.service.cards[0]))
        self.assertFalse(self.service.page_checked("character:2", self.service.cards[0]))

    def test_guide_specific_prerequisite_disables_validation_without_order_prompt(self):
        self.service.cards[0]["hard_runtime_gates"] = [
            {"kind": "alignment", "expected": "Bonta"}
        ]
        self.approved = True
        self.assertTrue(self.view.select_guide(self.service.guide_id))
        reader = self.view.stack.currentWidget()
        reader._show_index(0)
        QApplication.processEvents()
        button = reader.validation_layout.itemAt(0).widget()
        self.assertFalse(button.isEnabled())
        self.assertEqual(button.text(), "Prérequis à vérifier")
        self.assertIn("prérequis", button.toolTip())
        self.assertFalse(self.progress_path.exists())
        self.assertFalse(self.service.manual_order_choice_blocking(
            "character:1", self.service.cards[1],
        ))

    def test_revocation_between_render_and_click_blocks_atomic_team_write(self):
        self.approved = True
        self.assertTrue(self.view.select_guide(self.service.guide_id))
        reader = self.view.stack.currentWidget()
        reader._show_index(0)
        QApplication.processEvents()
        button = reader.validation_layout.itemAt(0).widget()
        self.assertTrue(button.isEnabled())
        # A trusted release can be revoked after this button was rendered.
        self.approved = False
        button.click()
        QApplication.processEvents()
        self.assertFalse(self.progress_path.exists())
        self.assertFalse(self.service.page_checked("character:1", self.service.cards[0]))
        refreshed = reader.validation_layout.itemAt(0).widget()
        self.assertFalse(refreshed.isEnabled())
        self.assertIn("non autorisé", refreshed.toolTip())
        self.service.set_page_checked("character:1", self.service.cards[0], 0, True)
        self.assertFalse(self.progress_path.exists())

    def test_source_validation_rechecks_approval_after_status_evaluation(self):
        self.approved = True
        self.assertTrue(self.view.select_guide(self.service.guide_id))
        self.view.guide_participant_service.save_selected_keys(("character:1",))
        reader = self.view.stack.currentWidget()
        reader.refresh(reset_to_active=True)
        reader._show_index(0)
        card = self.service.cards[0]
        real_status = reader._validation_status

        def revoke_during_status(*args):
            result = real_status(*args)
            self.approved = False
            return result

        with patch.object(reader, "_validation_status", side_effect=revoke_during_status):
            reader._page_toggled_for_participants(card, 0, True)
        self.assertFalse(self.service.page_checked("character:1", card))
        self.assertFalse(self.progress_path.exists())

    def test_source_validation_ignores_a_queued_click_for_previous_team(self):
        self.approved = True
        self.assertTrue(self.view.select_guide(self.service.guide_id))
        reader = self.view.stack.currentWidget()
        self.view.guide_participant_service.save_selected_keys(("character:2",))
        reader.refresh(reset_to_active=True)
        reader._show_index(0)
        card = self.service.cards[0]
        reader._page_toggled_for_participants(card, 0, True, expected_keys=("character:1",))
        for key in ("character:1", "character:2"):
            self.assertFalse(self.service.page_checked(key, card))

    def test_source_validation_rejects_team_changed_inside_final_authorizer(self):
        self.approved = True
        self.assertTrue(self.view.select_guide(self.service.guide_id))
        self.view.guide_participant_service.save_selected_keys(("character:1",))
        reader = self.view.stack.currentWidget()
        reader.refresh(reset_to_active=True)
        reader._show_index(0)
        card = self.service.cards[0]
        real_status = reader._validation_status
        selected = ["character:1"]
        evaluated = False

        def status(*args):
            nonlocal evaluated
            result = real_status(*args)
            evaluated = True
            return result

        def authorize():
            if evaluated:
                selected[:] = ["character:2"]
            return True

        with patch.object(reader, "_progress_participant_keys",
                          side_effect=lambda: tuple(selected)), patch.object(
            reader, "_validation_status", side_effect=status,
        ), patch.object(self.service, "can_write_progress",
                        side_effect=authorize), patch.object(
            self.progress, "set_manual_steps_for_characters",
        ) as writer:
            reader._page_toggled_for_participants(
                card, 0, True, expected_keys=("character:1",),
            )
            writer.assert_not_called()
        self.assertTrue(evaluated)
        self.assertEqual(selected, ["character:2"])
        self.assertFalse(self.progress_path.exists())

    def test_queued_source_validation_cannot_write_a_review_only_card(self):
        self.approved = True
        self.assertTrue(self.view.select_guide(self.service.guide_id))
        self.view.guide_participant_service.save_selected_keys(("character:1",))
        reader = self.view.stack.currentWidget()
        reader.refresh(reset_to_active=True)
        reader._show_index(0)
        card = self.service.cards[0]
        self.assertTrue(reader.validation_layout.itemAt(0).widget().isEnabled())
        card["manual_review_only"] = True
        with patch.object(self.progress, "set_manual_steps_for_characters") as writer:
            reader._page_toggled_for_participants(
                card, 0, True, expected_keys=("character:1",),
            )
            writer.assert_not_called()
        self.assertFalse(self.progress_path.exists())

    def test_source_validation_rejects_review_only_transition_inside_authorizer(self):
        self.approved = True
        self.assertTrue(self.view.select_guide(self.service.guide_id))
        self.view.guide_participant_service.save_selected_keys(("character:1",))
        reader = self.view.stack.currentWidget()
        reader.refresh(reset_to_active=True)
        reader._show_index(0)
        card = self.service.cards[0]
        real_status = reader._validation_status
        evaluated = False

        def status(*args):
            nonlocal evaluated
            result = real_status(*args)
            evaluated = True
            return result

        def authorize():
            if evaluated:
                card["manual_review_only"] = True
            return True

        with patch.object(reader, "_validation_status", side_effect=status), patch.object(
            self.service, "can_write_progress", side_effect=authorize,
        ), patch.object(self.progress, "set_manual_steps_for_characters") as writer:
            reader._page_toggled_for_participants(
                card, 0, True, expected_keys=("character:1",),
            )
            writer.assert_not_called()
        self.assertTrue(evaluated)
        self.assertTrue(card["manual_review_only"])
        self.assertFalse(self.progress_path.exists())

    def test_team_validation_rejects_gate_changes_during_evaluation_or_authorization(self):
        self.approved = True
        self.assertTrue(self.view.select_guide(self.service.guide_id))
        self.view.guide_participant_service.save_selected_keys(("character:1", "character:2"))
        reader = self.view.stack.currentWidget()
        reader.refresh(reset_to_active=True)
        reader._show_index(0)
        card = self.service.cards[0]
        real_status = reader._validation_status
        for change in ("added", "modified", "evaluator", "status"):
            with self.subTest(change=change):
                card["hard_runtime_gates"] = [] if change == "added" else [{"quest_id": 123}]
                self.service._gate_evaluator = lambda *_: True
                evaluated = False

                def status(*args):
                    nonlocal evaluated
                    result = real_status(*args)
                    evaluated = True
                    if change == "status":
                        card["hard_runtime_gates"][0]["quest_id"] = 456
                    return result

                def authorize():
                    if evaluated:
                        if change == "added":
                            card["hard_runtime_gates"] = [{"quest_id": 456}]
                        elif change == "modified":
                            card["hard_runtime_gates"][0]["quest_id"] = 456
                        elif change == "evaluator":
                            self.service._gate_evaluator = lambda *_: False
                    return True

                with patch.object(reader, "_validation_status", side_effect=status), patch.object(
                    self.service, "can_write_progress", side_effect=authorize,
                ), patch.object(self.progress, "set_manual_steps_for_characters") as writer:
                    reader._page_toggled_for_participants(
                        card, 0, True, expected_keys=("character:1", "character:2"),
                    )
                    writer.assert_not_called()
                self.assertTrue(evaluated)
                self.assertFalse(self.progress_path.exists())

    def test_source_preparation_ready_respects_revocation_and_atomic_team_progress(self):
        self.approved = True
        self.assertTrue(self.view.select_guide(self.service.guide_id))
        self.view.guide_participant_service.save_selected_keys(
            ("character:1", "character:2")
        )
        reader = self.view.stack.currentWidget()
        reader.refresh(reset_to_active=True)
        need = _PreparationNeed(
            item_key="fictional-preparation-item",
            item_id=None,
            name="Ressource fictive",
            category="Ressources",
            required_by_character=(("character:1", 1), ("character:2", 1)),
        )
        reader._preparation_needs = (need,)
        reader._preparation_team = frozenset(reader.selected_participant_keys())
        # Hold the Python owner: Qt destroys child widgets if the temporary
        # parent frame goes out of scope before the assertions.
        row = reader._preparation_row(need)
        ready = row.findChild(QCheckBox, "GuidePreparationReady")
        self.assertIsNotNone(ready)
        self.assertTrue(ready.isEnabled())
        # Approval can disappear AFTER this checkbox was rendered.
        self.approved = False
        ready.click()
        QApplication.processEvents()
        self.assertFalse(self.progress_path.exists())
        denied_row = reader._preparation_row(need)
        disabled = denied_row.findChild(QCheckBox, "GuidePreparationReady")
        self.assertIsNotNone(disabled)
        self.assertFalse(disabled.isEnabled())
        self.assertIn("non autorisé", disabled.toolTip())

        self.approved = True
        reader._set_need_ready(need, True)
        key = reader._ready_progress_key(need)
        for character in ("character:1", "character:2"):
            self.assertTrue(self.progress.is_manual_step_completed(
                character, self.service.progress_id, key,
            ))
        self.assertFalse(self.progress.manual_steps(
            "character:1", "guide_ultime_v5"
        ))

        # Revocation must also block the undo path, preserving both entries.
        self.approved = False
        reader._set_need_ready(need, False)
        for character in ("character:1", "character:2"):
            self.assertTrue(self.progress.is_manual_step_completed(
                character, self.service.progress_id, key,
            ))

    def test_global_source_items_have_unique_id_counter_and_atomic_manual_state(self):
        """A genuine authorized source writes X/X once per game item ID."""
        from PySide6.QtWidgets import QPushButton, QSpinBox
        from app.modules.encyclopedia.services.guide_source_preparation_rows import (
            global_source_material_rows,
        )

        def authored_step(suffix: str, quantity: int) -> dict:
            intro = "Prévoyez les ressources suivantes :"
            return {
                "source_step_id": suffix, "title": f"Step {suffix}",
                "preparation_block_indexes": [1],
                "actions": [{
                    "action_id": "a_" + suffix, "kind": "talk",
                    "text": intro,
                    "rich_blocks": [
                        {"type": "paragraph", "runs": [{"text": intro}]},
                        {"type": "paragraph", "runs": [
                            {"text": (f"Prévoyez {quantity} " if suffix == "second"
                                      else f"{quantity} "), "role": "plain"},
                            {"text": "Cawotte", "role": "item", "entity_id": 44},
                        ]},
                    ],
                }],
            }

        source = project_authorized_guide({
            "guide_id": "source_fixture", "title": "Fixture",
            "steps": [authored_step("first", 3), authored_step("second", 5)],
        })
        self.approved = True
        self.assertTrue(self.view.select_guide(self.service.guide_id))
        reader = self.view.stack.currentWidget()
        self.view.guide_participant_service.save_selected_keys(
            ("character:1", "character:2")
        )
        reader.service.cards = tuple(source["steps"])
        with patch.object(self.progress, "preparation_quantities_for_characters",
                          wraps=self.progress.preparation_quantities_for_characters) as bulk, patch.object(
            self.progress, "preparation_quantity",
            side_effect=AssertionError("render must use the bulk snapshot"),
        ), patch(
            "app.modules.encyclopedia.services.guide_source_preparation_rows.global_source_material_rows",
            wraps=global_source_material_rows,
        ) as project_rows:
            reader._render_preparation("Tout")
            self.assertEqual(bulk.call_count, 1)
            self.assertEqual(project_rows.call_count, 1)
        rows = global_source_material_rows(reader.service.cards)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["item_id"], 44)
        self.assertEqual(rows[0]["quantity"], 8)
        self.assertTrue(reader.reading_header.summary_button.isEnabled())

        buttons = reader.preparation_panel.findChildren(
            QPushButton, "GuidePreparationItemCopy"
        )
        self.assertEqual(len(buttons), 1)
        self.assertEqual(buttons[0].text(), "Cawotte")
        button = buttons[0]
        button.click()
        self.assertEqual(QApplication.clipboard().text(), "Cawotte")

        editors = reader.preparation_panel.findChildren(
            QSpinBox, "GuidePreparationQuantity"
        )
        self.assertEqual(len(editors), 1)
        self.assertTrue(editors[0].isEnabled())
        self.assertEqual(editors[0].value(), 0)
        # Verified requirement 8 per character, 2 selected: group target 16.
        self.assertEqual(editors[0].suffix(), "/16")
        from app.ui.components import AtlasGuidePreparationRow, fit_unity_number_spinbox
        self.assertEqual(len(reader.preparation_panel.findChildren(AtlasGuidePreparationRow)), 1)
        self.assertEqual(editors[0].width(), fit_unity_number_spinbox(editors[0]))
        self.assertEqual(editors[0].maximum(), 16)
        # A render rebuild deletes the old Qt widgets via deleteLater.
        # Do not keep Python wrappers to those retired C++ children alive.
        del button, buttons, editors

        reader._set_source_global_material_total(
            rows[0], 3, expected_keys=("character:1",),
        )
        self.assertEqual(reader._source_global_material_total(rows[0]), 0)
        selected = ["character:1", "character:2"]
        checks = 0

        def change_team_on_final_authorization():
            nonlocal checks
            checks += 1
            if checks == 2:
                selected[:] = ["character:2"]
            return True

        with patch.object(reader, "selected_participant_keys",
                          side_effect=lambda: tuple(selected)), patch.object(
            self.service, "can_write_progress", side_effect=change_team_on_final_authorization,
        ), patch.object(self.progress, "set_preparation_quantities_for_characters") as writer:
            reader._set_source_global_material_total(
                rows[0], 3, expected_keys=("character:1", "character:2"),
                expected_service=self.service,
            )
            self.assertEqual(checks, 2)
            writer.assert_not_called()
            reader._set_source_global_material_total(
                rows[0], 3, expected_service=object(),
            )
            writer.assert_not_called()
        self.assertEqual(reader._source_global_material_total(rows[0]), 0)
        reader._set_source_global_material_total(rows[0], 3)
        saved = sum(self.progress.preparation_quantity(
            char, self.service.progress_id, "item:44",
        ) for char in ("character:1", "character:2"))
        self.assertEqual(saved, 3)
        self.assertFalse(self.progress.preparation_quantity(
            "character:1", "guide_ultime_v5", "item:44"
        ))
        reader._set_source_global_material_total(rows[0], 16)
        self.assertEqual(reader._source_global_material_total(rows[0]), 16)
        self.assertEqual(self.progress.preparation_quantity(
            "character:1", self.service.progress_id, "item:44",
        ), 8)
        self.assertEqual(self.progress.preparation_quantity(
            "character:2", self.service.progress_id, "item:44",
        ), 8)
        reader._set_source_global_material_total(rows[0], 0)
        self.assertEqual(reader._source_global_material_total(rows[0]), 0)

        self.approved = False
        reader._set_source_global_material_total(rows[0], 8)
        self.assertEqual(reader._source_global_material_total(rows[0]), 0)
        reader._render_preparation("Tout")
        self.assertFalse(reader.preparation_panel.findChild(
            QSpinBox, "GuidePreparationQuantity"
        ).isEnabled())
        # Drain deferred row destruction before the class-wide QApplication
        # teardown on Windows; avoid a stale Qt pointer at interpreter exit.
        reader._clear_preparation_rows()
        QApplication.processEvents()


if __name__ == "__main__":
    unittest.main()

"""Qt proof of manual Ganymède source navigation, not a mock button shell."""
from __future__ import annotations

import os
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QProgressBar
from app.ui.components import AtlasGuideDisclosure, AtlasGuideParticipantButton, AtlasGuideReadingHeader

from app.modules.encyclopedia.services.guide_progress_service import (
    GuideProgressService,
)
from app.modules.encyclopedia.views.guide_continuous_route_panel import (
    ContinuousGuideRoutePanel,
)
from tests.helpers import drain_qt_deferred_deletes
from tests.test_guide_continuous_navigation import _source_route


class ContinuousGuideRoutePanelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.addCleanup(drain_qt_deferred_deletes)
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.store = GuideProgressService(Path(temp.name) / "guide_progress.json")
        self.panel = ContinuousGuideRoutePanel(
            _source_route(), self.store, ("character:1", "character:2"),
        )
        self.addCleanup(self.panel.deleteLater)

    def test_shared_progress_bars_keep_distinct_guide_ranges(self):
        primary = self.panel.global_progress_bar
        preparation = self.panel.preparation_bar
        self.assertEqual(primary.objectName(), "GuideGlobalProgress")
        self.assertEqual((primary.minimum(), primary.maximum()), (0, 100))
        self.assertEqual(preparation.objectName(), "GuideCompactPreparationProgress")
        self.assertEqual((preparation.minimum(), preparation.maximum()), (0, 1))
        self.assertEqual(preparation.value(), 0)
        self.assertFalse(primary.isTextVisible())
        self.assertFalse(preparation.isTextVisible())

    def test_preparation_scroll_reuses_global_policy_and_retains_height_cap(self):
        from app.ui.unity_palette import UNITY_MODULE_GEOMETRY_PX

        scroll = self.panel.preparation_scroll
        self.assertTrue(scroll.widgetResizable())
        self.assertEqual(scroll.horizontalScrollBarPolicy(), Qt.ScrollBarAlwaysOff)
        self.assertEqual(scroll.objectName(), "GuideContinuousPreparationScroll")
        self.assertEqual(
            scroll.maximumHeight(), UNITY_MODULE_GEOMETRY_PX["guide_route"]["detail_max_height"],
        )

    def test_route_header_geometry_uses_dev_ui_tokens_at_four_sizes(self):
        from app.ui.unity_palette import (
            UNITY_CONTROL_SIZES_PX, UNITY_MODULE_GEOMETRY_PX,
            UNITY_WINDOW_PRESETS_PX,
        )
        geometry = UNITY_MODULE_GEOMETRY_PX["guide_route"]
        controls = UNITY_CONTROL_SIZES_PX
        self.assertEqual(self.panel.preparation_scroll.maximumHeight(),
                         geometry["detail_max_height"])
        self.assertEqual(self.panel.global_progress_bar.height(), controls["progress_primary"])
        self.assertEqual(self.panel.preparation_bar.height(), controls["progress_secondary"])
        self.assertFalse(hasattr(self.panel, "summary"))
        self.assertFalse(hasattr(self.panel, "summary_toggle"))
        self.assertFalse(hasattr(self.panel, "route_progress"))
        for preset, dimensions in UNITY_WINDOW_PRESETS_PX.items():
            with self.subTest(preset=preset):
                self.panel.resize(*dimensions)
                self.app.processEvents()
                self.assertEqual(self.panel.preparation_toggle.width(),
                                 controls["progress_toggle_width"])
                self.assertEqual(self.panel.preparation_toggle.height(),
                                 controls["progress_toggle_height"])
                self.assertEqual(self.panel.participants_button.width(),
                                 controls["guide_character_button"])


    def test_global_progress_tracks_both_lower_bars_across_all_four_presets(self):
        from app.ui.unity_palette import UNITY_WINDOW_PRESETS_PX
        from unittest.mock import patch
        reference = SimpleNamespace(label="Objet", optional_or_conditional=False,
                                    obtainable_on_route=False, needed_at_step=1)
        with patch(
            "app.modules.encyclopedia.views.guide_continuous_route_panel.visible_object_references",
            return_value=(reference,),
        ):
            self.panel.refresh()
        self.panel.show()
        self.panel.compact_header.global_details_button.click()
        try:
            for preset, dimensions in UNITY_WINDOW_PRESETS_PX.items():
                with self.subTest(preset=preset):
                    self.panel.resize(*dimensions)
                    self.app.processEvents()
                    def edges(widget):
                        left = widget.mapTo(self.panel, widget.rect().topLeft()).x()
                        return left, left + widget.width()
                    global_span = edges(self.panel.global_progress_bar)
                    prep_span = edges(self.panel.preparation_bar)
                    self.assertLessEqual(global_span[0], prep_span[0])
                    self.assertGreaterEqual(global_span[1], prep_span[1])
                    self.assertGreater(global_span[1] - global_span[0], 0)
                    self.assertGreater(prep_span[1] - prep_span[0], 0)
                    summary_span = edges(self.panel.compact_header.summary_bar)
                    self.assertEqual(prep_span[0], global_span[0])
                    self.assertEqual(summary_span[1], global_span[1])
                    self.assertLess(prep_span[1], summary_span[0])
        finally:
            self.panel.hide()


    def test_disclosure_controls_keep_shared_unity_direction_and_panel_state(self):
        preparation = self.panel.preparation_toggle
        self.assertIsInstance(preparation, AtlasGuideDisclosure)
        self.assertEqual(preparation.objectName(), "GuideMetricDropdown")
        self.assertFalse(preparation.isChecked())
        self.assertFalse(hasattr(self.panel, "summary_toggle"))
        # This fixture has no certified preparation references.
        self.assertFalse(preparation.isEnabled())
        self.assertFalse(self.panel._preparation_open)
        self.assertEqual(preparation.accessibleName(), "Afficher Préparation")


    def test_global_disclosure_owns_both_drawers_and_hides_empty_preparation(self):
        from unittest.mock import patch
        header = self.panel.compact_header
        self.panel.show()
        self.addCleanup(self.panel.hide)
        self.app.processEvents()
        self.assertTrue(header.global_details_button.isVisible())
        self.assertFalse(header.global_details_panel.isVisible())
        self.assertTrue(header.global_progress_bar.isVisible())
        header.global_details_button.click()
        self.assertTrue(header.global_details_panel.isVisible())
        self.assertTrue(header.summary_column.isVisible())
        self.assertTrue(header.preparation_column.isHidden())
        reference = SimpleNamespace(label="Objet", optional_or_conditional=False,
                                    obtainable_on_route=False, needed_at_step=1)
        with patch(
            "app.modules.encyclopedia.views.guide_continuous_route_panel.visible_object_references",
            return_value=(reference,),
        ):
            self.panel.refresh()
            self.assertTrue(header.preparation_column.isVisible())
            self.panel.preparation_toggle.click()
            header.summary_button.click()
            self.assertTrue(self.panel.preparation_scroll.isVisible())
            self.assertTrue(header.summary_panel.isVisible())
            header.global_details_button.click()
            self.assertFalse(self.panel.preparation_scroll.isVisible())
            self.assertFalse(header.summary_panel.isVisible())
            header.global_details_button.click()
            self.assertTrue(self.panel.preparation_scroll.isVisible())
            self.assertTrue(header.summary_panel.isVisible())
        self.panel.refresh()
        self.assertTrue(header.preparation_column.isHidden())
        self.assertFalse(self.panel.preparation_toggle.isChecked())
        self.assertTrue(header.summary_button.isChecked())

    def test_preparation_references_are_plain_lines_without_added_bullets(self):
        from unittest.mock import patch

        reference = SimpleNamespace(
            label="Potion de rappel",
            optional_or_conditional=False,
            obtainable_on_route=False,
            needed_at_step=1,
        )
        with patch(
            "app.modules.encyclopedia.views.guide_continuous_route_panel.visible_object_references",
            return_value=(reference,),
        ):
            self.panel.refresh()
        self.assertIn("Potion de rappel", self.panel.preparation_label.text())
        self.assertNotIn("\n• ", self.panel.preparation_label.text())

    def test_actual_and_navigation_work_without_obsolete_summary(self):
        self.assertEqual(self.panel.navigation.position().viewed_step_id,
                         "ganymede_2205_step_0001")
        self.assertEqual(self.panel.title_label.text(), "Fiche 1")
        self.assertFalse(hasattr(self.panel, "summary"))
        self.panel.compact_header.global_details_button.click()
        self.panel.compact_header.summary_button.click()
        self.assertEqual(self.panel.compact_header.summary_panel.item(0).text(),
                         f"1. {self.panel.title_label.text()}")
        self.assertIn("non certifiés", self.panel.preparation_toggle.toolTip())
        self.panel.compact_header.summary_panel.setCurrentRow(1)
        self.assertEqual(self.panel.compact_header.summary_panel.item(1).text(),
                         f"2. {self.panel.title_label.text()}")
        self.assertEqual(self.panel.navigation.position().viewed_step_id,
                         "ganymede_2205_step_0002")
        self.assertTrue(self.panel.compact_header.summary_button.isChecked())
        self.panel.actual_button.click()
        self.assertEqual(self.panel.navigation.position().viewed_step_id,
                         "ganymede_2205_step_0001")
        self.panel.previous_button.click()
        self.assertEqual(self.panel.navigation.position().viewed_step_id,
                         "ganymede_2205_step_0001")
        self.assertFalse(self.panel.preparation_toggle.isChecked())


    def test_all_trusted_continuous_routes_use_aligned_unity_shared_header(self):
        card = self.panel.title_label.parentWidget()
        self.assertEqual(card.objectName(), "GuideContinuousCard")
        header = self.panel.compact_header
        self.assertIsInstance(header, AtlasGuideReadingHeader)
        self.assertEqual(header.objectName(), "GuideCompactHeader")
        self.assertIs(self.panel.position_label.parentWidget(), header)
        self.assertIs(self.panel.participants_button.parentWidget(), header)
        self.assertIs(self.panel.preparation_toggle.parentWidget(), header.preparation_column)
        self.assertEqual(self.panel.global_progress_bar.objectName(), "GuideGlobalProgress")
        self.assertEqual(self.panel.preparation_bar.objectName(), "GuideCompactPreparationProgress")
        self.assertIsInstance(self.panel.global_progress_bar, QProgressBar)
        self.assertIs(self.panel.global_progress_bar, header.global_progress_bar)
        self.assertIsInstance(self.panel.participants_button, AtlasGuideParticipantButton)
        self.assertIsNone(header.findChild(QProgressBar, "GuideContinuousRouteProgress"))
        self.assertFalse(hasattr(self.panel, "summary"))
        self.assertIs(header.preparation_drawer.itemAt(0).widget(), self.panel.preparation_scroll)
        self.assertIs(self.panel.preparation_bar.parentWidget(), header.preparation_column)
        self.assertEqual((self.panel.preparation_bar.value(), self.panel.preparation_bar.maximum()), (0, 1))
        self.assertEqual(self.panel.position_label.text(), "FICHE 1")
        self.assertFalse(self.panel._characters_menu.isVisible())
        self.addCleanup(self.panel.hide)
        self.panel.show()
        for width in (900, 1200):
            with self.subTest(width=width):
                self.panel.resize(width, 600)
                self.app.processEvents()
                self.assertIs(self.panel.participants_button.parentWidget(), header)
                self.assertGreater(self.panel.global_progress_bar.width(), 0)


    def test_validation_checked_style_uses_only_unity_green_text_and_outline(self):
        from app.ui.theme import PALETTE, atlas_stylesheet

        style = atlas_stylesheet()
        checked_selector = "QToolButton#GuideContinuousValidate:checked {"
        self.assertIn(checked_selector, style)
        checked_rules = style.split(checked_selector, 1)[1].split("}", 1)[0]
        self.assertIn(f"color: {PALETTE['GREEN']}", checked_rules)
        self.assertIn(f"border-color: {PALETTE['GREEN_BORDER']}", checked_rules)
        self.assertNotIn("background:", checked_rules)

    def test_validation_is_real_and_per_character_only(self):
        self.assertEqual(self.panel.validate_button.text(), "Valider")
        self.assertTrue(self.panel.validate_button.isCheckable())
        self.assertFalse(self.panel.validate_button.isChecked())
        self.panel.validate_button.click()
        step = "ganymede_2205_step_0001"
        self.assertTrue(self.store.is_manual_step_completed("character:1", "dofus_cawotte", step))
        self.assertTrue(self.store.is_manual_step_completed("character:2", "dofus_cawotte", step))
        self.assertEqual(self.panel.navigation.position().actual_step_id,
                         "ganymede_2205_step_0002")
        self.panel.actual_button.click()
        self.assertEqual(self.panel.navigation.position().viewed_step_id,
                         "ganymede_2205_step_0002")
        self.panel.set_characters(["character:1"])
        self.panel.show_step(step)
        self.assertEqual(self.panel.validate_button.text(), "Valider")
        self.assertTrue(self.panel.validate_button.isChecked())
        self.panel.validate_button.click()
        self.assertEqual(self.panel.validate_button.text(), "Valider")
        self.assertFalse(self.panel.validate_button.isChecked())
        self.assertFalse(self.store.is_manual_step_completed("character:1", "dofus_cawotte", step))
        self.assertTrue(self.store.is_manual_step_completed("character:2", "dofus_cawotte", step))
        self.assertEqual(self.panel.navigation.position().actual_step_id, step)

    def test_character_picker_switches_real_keys_without_changing_manual_progress(self):
        characters = [
            SimpleNamespace(key="character:1", label="Alpha - Féca", connected=True),
            SimpleNamespace(key="character:2", label="Beta - Pandawa", connected=False),
            SimpleNamespace(key="slot:3", label="Unsafe slot", connected=True),
        ]
        extra = ContinuousGuideRoutePanel(
            _source_route(), self.store, ("character:1",),
            available_characters=characters,
        )
        self.addCleanup(extra.deleteLater)
        self.assertEqual(set(extra._character_actions), {"character:1", "character:2"})
        self.assertIn("hors ligne", extra._character_actions["character:2"].text())
        updates = []
        extra.selectedCharactersChanged.connect(updates.append)
        extra._character_actions["character:2"].trigger()
        self.assertEqual(
            extra.navigation.selected_character_keys,
            ("character:1", "character:2"),
        )
        self.assertEqual(updates[-1], ("character:1", "character:2"))
        self.assertEqual(extra.participants_button.text(), "Mes personnages (2)")
        self.assertEqual(extra.navigation.position().completed_by_character,
                         {"character:1": 0, "character:2": 0})
        extra._character_actions["character:1"].trigger()
        self.assertEqual(extra.navigation.selected_character_keys, ("character:2",))
        self.assertEqual(self.store.manual_steps("character:1", "dofus_cawotte"), set())

    def test_participant_projection_preserves_outer_signal_block(self):
        characters = [SimpleNamespace(key="character:1", label="Alpha", connected=True, class_key="feca")]
        panel = ContinuousGuideRoutePanel(
            _source_route(), self.store, ("character:1",), available_characters=characters,
        )
        self.addCleanup(panel.deleteLater)
        action = panel._character_actions["character:1"]
        button = panel.character_icon_buttons["character:1"]
        action.blockSignals(True)
        button.blockSignals(True)
        panel.refresh()
        self.assertTrue(action.signalsBlocked())
        self.assertTrue(button.signalsBlocked())
        self.assertTrue(action.isChecked())
        self.assertTrue(button.isChecked())

    def test_class_portraits_are_clickable_and_follow_stable_character_keys(self):
        characters = [
            SimpleNamespace(key="character:1", label="Alpha", connected=True, class_key="feca"),
            SimpleNamespace(key="character:2", label="Beta", connected=False, class_key=""),
        ]
        extra = ContinuousGuideRoutePanel(
            _source_route(), self.store, ("character:1",),
            available_characters=characters,
        )
        self.addCleanup(extra.deleteLater)
        self.assertEqual(len(extra.character_icon_buttons), 2)
        from app.ui.components import AtlasGuideParticipantPortrait
        self.assertTrue(all(isinstance(button, AtlasGuideParticipantPortrait)
                            for button in extra.character_icon_buttons.values()))
        self.assertTrue(extra.character_icon_buttons["character:1"].isChecked())
        self.assertEqual(extra.character_icon_buttons["character:2"].toolTip(), "Beta")
        received = []
        extra.selectedCharactersChanged.connect(received.append)
        extra.character_icon_buttons["character:2"].click()
        self.assertEqual(received[-1], ("character:1", "character:2"))
        self.assertTrue(extra._character_actions["character:2"].isChecked())
        extra._character_actions["character:1"].trigger()
        self.assertFalse(extra.character_icon_buttons["character:1"].isChecked())
        self.assertEqual(extra.navigation.selected_character_keys, ("character:2",))

    def test_portrait_ring_tracks_manual_progress_even_when_deselected(self):
        characters = [
            SimpleNamespace(key="character:1", label="Alpha", connected=True, class_key=""),
            SimpleNamespace(key="character:2", label="Beta", connected=False, class_key=""),
        ]
        other_step = "ganymede_2205_step_0001"
        self.store.set_manual_step_completed(
            "character:2", "dofus_cawotte", other_step, True,
        )
        extra = ContinuousGuideRoutePanel(
            _source_route(), self.store, ("character:1",),
            available_characters=characters,
        )
        self.addCleanup(extra.deleteLater)
        one = extra.character_icon_buttons["character:1"]
        two = extra.character_icon_buttons["character:2"]
        self.assertEqual((one.progress_checked, one.progress_total), (0, 3))
        self.assertEqual((two.progress_checked, two.progress_total), (1, 3))
        extra.validate_button.click()
        self.assertEqual((one.progress_checked, one.progress_total), (1, 3))
        extra.set_characters(())
        self.assertEqual((one.progress_checked, one.progress_total), (1, 3))
        self.assertEqual((two.progress_checked, two.progress_total), (1, 3))
        self.assertIsNone(extra.navigation.position().actual_step_id)
        self.assertEqual(extra.global_progress_bar.value(), 0)

    def test_picker_selection_survives_reopening_through_organizer_store(self):
        from app.services.guide_participant_service import GuideParticipantService

        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            profile = root / "profiles.json"
            clients = root / "clients.json"
            bindings = root / "bindings.json"
            profile.write_text("{}", encoding="utf-8")
            clients.write_text('{"clients":[]}', encoding="utf-8")
            bindings.write_text(json.dumps({"characters": {
                "1": {"name": "Alpha", "source": "verified_network_identity"},
                "2": {"name": "Beta", "source": "verified_network_identity"},
            }}), encoding="utf-8")
            service = GuideParticipantService(profile, clients, bindings)
            panel = ContinuousGuideRoutePanel(
                _source_route(), self.store, (),
                available_characters=service.available_characters(),
            )
            self.addCleanup(panel.deleteLater)
            panel.selectedCharactersChanged.connect(service.save_selected_keys)
            panel._character_actions["character:2"].trigger()
            fresh = GuideParticipantService(profile, clients, bindings)
            self.assertEqual(fresh.selected_keys(), ("character:2",))
            reopened = ContinuousGuideRoutePanel(
                _source_route(), self.store, fresh.selected_keys(),
                available_characters=fresh.available_characters(),
            )
            self.addCleanup(reopened.deleteLater)
            self.assertTrue(reopened._character_actions["character:2"].isChecked())
            self.assertEqual(reopened.navigation.position().completed_by_character,
                             {"character:2": 0})

    def test_external_selection_updates_picker_without_false_signal(self):
        characters = [
            SimpleNamespace(key="character:1", label="Alpha", connected=True),
            SimpleNamespace(key="character:2", label="Beta", connected=True),
        ]
        extra = ContinuousGuideRoutePanel(
            _source_route(), self.store, (), available_characters=characters,
        )
        self.addCleanup(extra.deleteLater)
        received = []
        extra.selectedCharactersChanged.connect(received.append)
        extra.set_characters(("character:2",))
        self.assertTrue(extra._character_actions["character:2"].isChecked())
        self.assertFalse(extra._character_actions["character:1"].isChecked())
        self.assertEqual(received, [])
        self.assertEqual(extra.navigation.position().actual_step_id, "ganymede_2205_step_0001")

    def test_no_character_can_browse_source_without_checking_steps(self):
        self.panel.set_characters(())
        self.assertTrue(self.panel.next_button.isEnabled())
        self.panel.next_button.click()
        self.assertEqual(
            self.panel.navigation.position().viewed_step_id,
            "ganymede_2205_step_0002",
        )
        self.assertIsNone(self.panel.navigation.position().actual_step_id)
        self.assertFalse(self.panel.validate_button.isEnabled())
        self.assertEqual(self.store.manual_steps("character:1", "dofus_cawotte"), set())

    def test_preparation_is_compact_read_only_and_due_step_scoped(self):
        from copy import deepcopy

        route = deepcopy(_source_route())
        route["sections"][0]["steps"][0]["source_action_candidates"] = [
            {"kind": "optional_preparation", "object_id": 361,
             "label": "Cawottes facultatives", "needed_at_source_step": 3},
            {"kind": "prepare_object", "object_id": 969,
             "label": "Couronne du Wa"},
            {"kind": "quest_start", "quest_id": 123, "label": "Une quête"},
        ]
        panel = ContinuousGuideRoutePanel(
            route, self.store, ("character:1",),
        )
        self.addCleanup(panel.deleteLater)
        self.assertEqual(panel.preparation_toggle.text(), "À préparer (2)")
        self.assertFalse(panel.preparation_scroll.isVisible())
        panel.compact_header.global_details_button.click()
        panel.preparation_toggle.click()
        self.assertTrue(panel.preparation_toggle.isChecked())
        self.assertTrue(panel._preparation_open)
        self.assertEqual(panel.preparation_toggle.accessibleName(), "Masquer Préparation")
        self.assertIn("Cawottes facultatives", panel.preparation_label.text())
        self.assertIn("étape 3", panel.preparation_label.text())
        self.assertIn("aucun achat présumé", panel.preparation_label.text())
        self.assertNotIn("Une quête", panel.preparation_label.text())
        self.assertEqual(self.store.manual_steps("character:1", "dofus_cawotte"), set())
        panel.next_step()
        self.assertEqual(panel.preparation_toggle.text(), "À préparer (1)")
        self.assertIn("Cawottes facultatives", panel.preparation_label.text())
        panel.next_step()
        self.assertEqual(panel.preparation_toggle.text(), "À préparer (1)")

    def test_global_progress_reports_only_manual_selected_checks(self):
        self.assertEqual(self.panel.global_progress_bar.value(), 0)
        self.panel.validate_button.click()
        self.assertEqual(self.panel.global_progress_bar.value(), 33)
        self.assertIn("1/3", self.panel.progress_label.text())
        self.panel.set_characters(("character:1",))
        self.assertEqual(self.panel.global_progress_bar.value(), 33)
        self.panel.set_characters(())
        self.assertEqual(self.panel.global_progress_bar.value(), 0)
        self.assertEqual(self.panel.global_progress_value.text(), "—")


    def test_source_coordinates_copy_exactly_without_a_travel_button(self):
        route = _source_route()
        step = route["sections"][0]["steps"][0]
        step["content"] = "Départ [ 005, -18 ]\nArrivée [-2,0] puis [2147483648,1]"
        panel = ContinuousGuideRoutePanel(route, self.store, ("character:1",))
        self.addCleanup(panel.deleteLater)
        self.assertIn('href="atlas-travel:5,-18"', panel.body_label.text())
        self.assertIn('href="atlas-travel:-2,0"', panel.body_label.text())
        self.assertNotIn("atlas-travel:2147483648,1", panel.body_label.text())
        self.assertFalse(hasattr(panel, "travelRequested"))
        for href, expected in (("atlas-travel:5,-18", "/travel 5,-18"),
                               ("atlas-travel:-2,0", "/travel -2,0"),
                               ("atlas-travel:2147483648,1", "/travel -2,0")):
            panel.body_label.linkActivated.emit(href)
            self.assertEqual(QApplication.clipboard().text(), expected)

    def test_no_characters_block_manual_completion(self):
        self.panel.set_characters(())
        self.assertFalse(self.panel.actual_button.isEnabled())
        self.assertFalse(self.panel.validate_button.isEnabled())
        before = self.store.manual_steps("character:1", "dofus_cawotte")
        self.panel.validate_button.click()
        self.assertEqual(before, self.store.manual_steps("character:1", "dofus_cawotte"))


if __name__ == "__main__":
    unittest.main()

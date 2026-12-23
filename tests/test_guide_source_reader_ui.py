from __future__ import annotations

import os
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QCheckBox, QLabel

from app.modules.encyclopedia.services.guide_imported_manual_runtime_service import (
    ImportedSourceManualRuntimeService,
)
from app.modules.encyclopedia.views.shared_manual_guide_view import SharedGuideManualCard, SharedGuideManualView
from app.modules.encyclopedia.views.shared_manual_source_page import _GuideContinuousSourcePage
from app.modules.encyclopedia.services.guide_shared_route_contract import (
    project_authorized_guide,
)
from tests.test_guide_ultime_manual_ui_navigation import _FakeParticipantService
from tests.imported_source_reader_case import ImportedSourceReaderCase


class SourceReaderQtTests(ImportedSourceReaderCase):
    def test_shared_qt_reader_displays_exact_rich_source_blocks(self):
        """No second renderer or source-text summary for original rich actions."""
        import base64
        import hashlib
        import struct
        import zlib
        from PySide6.QtCore import QPoint, Qt
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QCheckBox

        def chunk(tag, data):
            return (
                struct.pack(">I", len(data)) + tag + data
                + struct.pack(">I", zlib.crc32(tag + data))
            )
        png = (
            b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(bytes((0, 255, 0, 0, 255))))
            + chunk(b"IEND", b"")
        )
        action = {
            "action_id": "source-rich", "kind": "talk",
            "text": "Parler au PNJ fictif",
            "rich_blocks": [
                {"type": "paragraph", "runs": [
                    {"text": "Parler au "},
                    {"text": "PNJ fictif", "role": "npc"},
                ]},
                {"type": "checklist", "items": [{
                    "id": "source-check",
                    "text": "[ -5, 2 ] Objectif de l'auteur [-2147483648,0]",
                    "checked": False,
                }]},
                {"type": "image", "alt": "Image source",
                 "mime": "image/png", "sha256": hashlib.sha256(png).hexdigest(),
                 "data_base64": base64.b64encode(png).decode("ascii")},
            ],
        }
        route = project_authorized_guide({
            "guide_id": "fictional-rich", "title": "Authorized fixture",
            "steps": [{
                "source_step_id": "step-1", "title": "Étape originale",
                "actions": [action],
            }],
        })
        service = ImportedSourceManualRuntimeService(
            self.quest_progress, self.achievement_progress, self.progress,
            route=route,
        )
        widget = SharedGuideManualCard(
            service, "character:1", service.cards[0], 0,
        )
        self.addCleanup(widget.deleteLater)
        # Without authorization, the original source checklist remains text
        # rather than gaining a player-progress control.
        self.assertIsNone(widget.findChild(QCheckBox, "GuideManualSourceChecklist"))
        source_lines = widget.findChildren(QLabel, "GuideManualSourceChecklistText")
        self.assertEqual(len(source_lines), 1)
        from html import unescape
        self.assertIn("Objectif de l'auteur", unescape(source_lines[0].text()))
        line = source_lines[0]
        self.assertIn('href="travel-copy:-5,2"', line.text())
        self.assertNotIn('href="travel-copy:-2147483648,0"', line.text())
        widget.resize(600, 400)
        widget.show()
        self.app.processEvents()
        with patch.object(QApplication, "clipboard") as clipboard:
            QTest.mouseClick(line, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                             QPoint(10, line.height() // 2))
            clipboard.return_value.setText.assert_called_once_with("/travel -5,2")
        picture = widget.findChild(QLabel, "GuideManualSourceImage")
        self.assertIsNotNone(picture)
        self.assertIsNotNone(picture.pixmap())
        self.assertFalse(picture.pixmap().isNull())
        self.assertTrue(any(
            "PNJ fictif" in label.text() and "<span" in label.text()
            for label in widget.findChildren(QLabel, "GuideManualLine")
        ))
        self.assertEqual(
            widget.card["manual_runtime_metadata"]["source_step"]["actions"][0],
            action,
        )

    def test_rich_text_retains_authored_line_breaks_and_link_labels(self):
        from PySide6.QtGui import QTextDocument
        from copy import deepcopy

        runs = [
            {"text": "Première ligne & <test>\nDeuxième ligne\n"},
            {"text": "PNJ fictif\nSuite", "role": "npc"},
            {"text": "\nQuête fictive", "role": "quest", "entity_id": 44},
        ]
        before = deepcopy(runs)
        markup = SharedGuideManualCard._source_rich_markup(runs)
        self.assertIn('href="atlas-entity:quest:44"', markup)
        self.assertEqual(markup.count("<br/>"), 4)
        document = QTextDocument()
        document.setHtml(markup)
        self.assertEqual(document.toPlainText(), "".join(run["text"] for run in runs))
        self.assertEqual(runs, before)

    def test_rich_typed_links_use_local_entities_and_classic_copy(self):
        from app.ui.entity_link_roles import GUIDE_SOURCE_HIGHLIGHT_COLOR_ROLES
        from app.ui.theme import PALETTE

        runs = [
            {"text": "Aller en [ -5, 2 ] puis "},
            {"text": "[ 6, -7 ] [-2147483648,0] puis ", "role": "source-blue"},
            {"text": "[2,3]", "role": "source-blue", "href": "https://example.org/map"},
            {"text": "Attention en [ 7,-8 ] et [2147483648,0].", "role": "warning"},
            {"text": "Objet fictif", "role": "item", "entity_id": 44,
             "href": "https://example.org/item/44"},
            {"text": "Monstre fictif", "role": "monster", "entity_id": 44},
            {"text": "Boss fictif", "role": "boss", "entity_id": 45},
            {"text": "Donjon fictif", "role": "dungeon", "entity_id": 44},
            {"text": "Quête fictive", "role": "quest", "entity_id": 44},
            {"text": "Succès fictif", "role": "achievement", "entity_id": 44},
            {"text": "Référence non identifiée", "role": "quest",
             "href": "https://example.org/quest"},
            {"text": "Guide prérequis fictif", "role": "plain",
             "href": "https://ganymede-app.com/guides/3?page=1&stepsPerPage=1"},
        ]
        from copy import deepcopy
        before = deepcopy(runs)
        markup = SharedGuideManualCard._source_rich_markup(runs)
        for href in ("travel-copy:-5,2", "item-copy:Objet%20fictif",
                     "atlas-entity:monster:44", "atlas-entity:boss:45",
                     "atlas-entity:quest:44", "atlas-entity:achievement:44",
                     "travel-copy:2,3"):
            self.assertIn(f'href="{href}"', markup)
        color = PALETTE[GUIDE_SOURCE_HIGHLIGHT_COLOR_ROLES["source-blue"]]
        self.assertIn(f'href="travel-copy:6,-7" style="color:{color};', markup)
        self.assertIn("[ 6, -7 ]", markup)
        warning_color = PALETTE["DANGER_TEXT"]
        self.assertIn(f'<span style="color:{warning_color};">Attention en ', markup)
        self.assertIn(f'href="travel-copy:7,-8" style="color:{warning_color};', markup)
        self.assertNotIn("travel-copy:2147483648,0", markup)
        self.assertIn(f'href="travel-copy:2,3" style="color:{color};', markup)
        self.assertIn("Guide prérequis fictif", markup)
        self.assertIn("Référence non identifiée", markup)
        self.assertNotIn('href="https://', markup)
        self.assertNotIn("travel-copy:-2147483648,0", markup)
        self.assertIn("<b>Donjon fictif</b>", markup)
        self.assertNotIn("atlas-entity:dungeon:", markup)
        self.assertEqual(runs, before)

        source = project_authorized_guide({
            "guide_id": "typed-link-fixture", "title": "Fixture",
            "steps": [{"source_step_id": "first", "title": "Fixture",
                       "actions": [{"action_id": "a", "kind": "quest",
                                    "text": "".join(run["text"] for run in runs),
                                    "rich_blocks": [{"type": "paragraph", "runs": runs}]}]}],
        })
        service = ImportedSourceManualRuntimeService(
            self.quest_progress, self.achievement_progress, self.progress, route=source,
        )
        card = SharedGuideManualCard(service, "character:1", service.cards[0], 0)
        self.addCleanup(card.deleteLater)
        entities, quests = [], []
        card.entityRequested.connect(lambda *args: entities.append(args))
        card.questRequested.connect(lambda *args: quests.append(args))
        with patch("app.modules.encyclopedia.views.shared_manual_card_text.QDesktopServices") as desktop:
            for href in ("https://ganymede-app.com/guides/3", "https://example.org/quest"):
                card._copy_link_target(href)
                _GuideContinuousSourcePage._open_source_link(href)
            desktop.openUrl.assert_not_called()
        card._copy_link_target("atlas-entity:monster:44")
        card._copy_link_target("atlas-entity:boss:45")
        card._copy_link_target("atlas-entity:quest:44")
        card._copy_link_target("atlas-entity:achievement:44")
        self.assertEqual(entities, [("monster", 44), ("boss", 45), ("achievement", 44)])
        self.assertEqual(quests, [(44, service.cards[0]["manual_stage_id"], 0)])
        card._copy_link_target("travel-copy:-5,2")
        self.assertEqual(QApplication.clipboard().text(), "/travel -5,2")
        card._copy_link_target("travel-copy:6,-7")
        self.assertEqual(QApplication.clipboard().text(), "/travel 6,-7")
        card._copy_link_target("travel-copy:-2147483648,0")
        self.assertEqual(QApplication.clipboard().text(), "/travel 6,-7")
        card._copy_link_target("travel-copy:7,-8")
        self.assertEqual(QApplication.clipboard().text(), "/travel 7,-8")
        card._copy_link_target("item-copy:Objet%20fictif")
        self.assertEqual(QApplication.clipboard().text(), "Objet fictif")

    def test_generated_profiles_render_in_the_real_read_only_source_page(self):
        from app.modules.encyclopedia.services.guide_generated_route_reading import (
            generated_route_review_cards, native_action_review_cards,
        )
        from app.modules.encyclopedia.services.guide_source_reading_pages import review_candidate_reading_blocks
        from app.ui.theme import PALETTE
        from tests.test_guide_generated_route_reading import GeneratedRouteReadingTests

        for profile in ("succes", "dofus"):
            with self.subTest(profile=profile):
                plan = GeneratedRouteReadingTests._generated_fixture(profile)
                block = plan["blocs_actions_ordonnes"][0]
                actions = block["actions"]
                actions["stock_à_préparer"] = True
                actions["inventaire"] = {"stock_initial": {"50": 6}}
                actions["actions_detail"]["101:prise"].update(
                    objet=50, nom_objet="Ressource",
                    contexte_source=["Contexte témoin"], préalables_affichables=["Prérequis témoin"],
                )
                actions["actions_detail"]["101:objectif:301"]["contexte_source"] = ["Contexte combat A"]
                actions["actions_detail"]["102:objectif:302"]["contexte_source"] = ["Contexte combat B"]
                actions["raccord_sortie"] = {"carte": 3, "position": [3, 0], "nécessaire": True}
                block["lecture"] = list(native_action_review_cards(actions))
                blocks = review_candidate_reading_blocks(generated_route_review_cards(plan))
                widget = _GuideContinuousSourcePage(blocks)
                self.addCleanup(widget.deleteLater)
                labels = widget.findChildren(QLabel, "GuideManualLine")
                markup = "\n".join(label.text() for label in labels)
                self.assertIn(f'<span style="color:{PALETTE["DANGER_TEXT"]};">Bloc conditionnel', markup)
                self.assertIn("Carte 1", markup)
                self.assertIn("Carte 2", markup)
                self.assertIn("Combat partagé", markup)
                self.assertIn("au moins 2", markup)
                self.assertLess(markup.index("Contexte combat A"), markup.index("Contexte combat B"))
                self.assertLess(markup.index("Contexte combat B"), markup.index("Combat commun possible"))
                self.assertIn("6 × Ressource", markup)
                self.assertIn("Contexte témoin", markup)
                self.assertIn(f'<span style="color:{PALETTE["DANGER_TEXT"]};">Prérequis · Prérequis témoin', markup)
                self.assertIn("Raccord au parcours de référence", markup)
                self.assertIn("[3, 0]", markup)
                self.assertNotIn("Original 101", markup)
                self.assertFalse(widget.findChildren(QCheckBox))
                self.assertTrue(all(not label.openExternalLinks() for label in labels))
                target = next(label for label in labels if 'href="travel-copy:2,0"' in label.text())
                with patch("app.modules.encyclopedia.views.shared_manual_card_text.QDesktopServices") as desktop:
                    target.linkActivated.emit("travel-copy:2,0")
                    self.assertEqual(QApplication.clipboard().text(), "/travel 2,0")
                    target.linkActivated.emit("https://example.org/quest")
                    desktop.openUrl.assert_not_called()
                # A changed archived quantity must never reach the optimized page.
                block["lecture"][0]["manual_sections"]["now"][1]["text"] = "1 × Ressource"
                with self.assertRaises(ValueError):
                    generated_route_review_cards(plan)
                fallback_blocks = review_candidate_reading_blocks(generated_route_review_cards(
                    plan, reference_block_starts=(101,),
                ))
                fallback_widget = _GuideContinuousSourcePage(fallback_blocks)
                self.addCleanup(fallback_widget.deleteLater)
                fallback_markup = "\n".join(label.text() for label in
                                            fallback_widget.findChildren(QLabel, "GuideManualLine"))
                self.assertIn("Original 101", fallback_markup)
                self.assertIn("Original 102", fallback_markup)
                self.assertNotIn("1 × Ressource", fallback_markup)
                self.assertFalse(fallback_widget.findChildren(QCheckBox))
                self.assertFalse(self.progress_path.exists())

    def test_source_rewards_use_existing_header_and_leave_route_in_place(self):
        from tools.atlas_guide_html_capture import extract_saved_html
        page = """<article id="step-1"><h2>Step 1 [1,1]</h2>
        <div class="guide-content">
        <p>Instruction de route.</p>
        <p>Récompenses : 2 <span data-type="custom-tag" type="item"
        dofusdbid="44">Objet récompense</span>.</p>
        <p>Continuez.</p></div></article>"""
        step = extract_saved_html(page)[0]["step"]
        route = project_authorized_guide({
            "guide_id": "reward-fixture", "title": "Fixture", "steps": [step],
        })
        service = ImportedSourceManualRuntimeService(
            self.quest_progress, self.achievement_progress, self.progress, route=route,
        )
        service.set_authorization_guard(lambda *_: True)
        reader = SharedGuideManualView(
            service, character_key="character:1",
            participant_service=_FakeParticipantService(),
        )
        self.addCleanup(reader.deleteLater)
        reader.show()
        reader._show_index(0)
        self.app.processEvents()
        button = reader.reading_header.optional_section_buttons["Récompenses"]
        self.assertFalse(button.isChecked())
        self.assertFalse(any("Objet récompense" in label.text()
                             for label in reader.reading_header.findChildren(QLabel)))
        button.click()
        self.app.processEvents()
        self.assertTrue(button.isChecked())
        reward_labels = [label for label in reader.reading_header.findChildren(QLabel)
                         if "Objet récompense" in label.text()]
        self.assertEqual(len(reward_labels), 1)
        button.click()
        button.click()
        self.app.processEvents()
        self.assertEqual([label for label in reader.reading_header.findChildren(QLabel)
                          if "Objet récompense" in label.text()], reward_labels)
        card = reader.cards_layout.itemAt(0).widget()
        route_text = " ".join(label.text() for label in card.findChildren(QLabel))
        self.assertIn("Instruction de route.", route_text)
        self.assertNotIn("Objet récompense", route_text)
        reader.close()

    def test_source_header_uses_one_completion_snapshot_per_selected_character(self):
        route = project_authorized_guide({
            "guide_id": "fixture-progress-bulk", "title": "Fixture",
            "steps": [
                {"source_step_id": f"step-{i}", "title": f"Fiche {i}",
                 "actions": [{"action_id": "a", "kind": "quest",
                              "text": f"Instruction {i}",
                              "rich_blocks": [{"type": "paragraph",
                                               "runs": [{"text": f"Instruction {i}"}]}]}]}
                for i in (1, 2)
            ],
        })
        service = ImportedSourceManualRuntimeService(
            self.quest_progress, self.achievement_progress, self.progress, route=route,
        )
        service.set_authorization_guard(lambda *_: True)
        service.set_page_checked("character:1", service.cards[0], 0, True)
        service.set_page_checked("character:2", service.cards[1], 1, True)
        participants = _FakeParticipantService()
        participants.save_selected_keys(("character:1", "character:2"))
        reader = SharedGuideManualView(
            service, character_key="character:1", participant_service=participants,
        )
        self.addCleanup(reader.deleteLater)
        self.addCleanup(reader.close)
        self.assertTrue(reader._is_imported_source_guide())
        reader.global_details_button.setChecked(False)
        with patch.object(service, "route_completion_flags",
                          wraps=service.route_completion_flags) as flags, patch.object(
            service, "route_sheet_progress",
            side_effect=AssertionError("bulk header must not reread progression"),
        ):
            reader._refresh_header()
            self.assertEqual(flags.call_count, 2)
        self.assertEqual(reader.global_progress_bar.value(), 0)
        self.assertEqual(reader.global_progress_bar.maximum(), 2)
        self.assertEqual(reader.preparation_progress_label.text(), "—")

    def test_source_summary_uses_one_number_and_authored_labels(self):
        title = SharedGuideManualView._summary_card_title
        source = {"manual_source": True, "source_step_id": "step-1"}
        self.assertEqual(title(dict(source, manual_title="Step 1 : PNJ fictif")), "PNJ fictif")
        self.assertEqual(title(dict(source, manual_title="Étape 2", manual_sections={
            "now": [{"text": "Parler au PNJ fictif"}],
        })), "Parler au PNJ fictif")
        self.assertEqual(title(dict(source, manual_title="Étape 3",
                                    manual_review_position="[1, 2]")), "[1, 2]")
        self.assertEqual(title(dict(source, manual_title="Une étape 4")), "Une étape 4")
        self.assertEqual(title({"manual_title": "Étape 5 : guide optimisé"}), "Étape 5 : guide optimisé")

    def test_authorized_rich_steps_use_one_source_identity_per_validation(self):
        route = project_authorized_guide({
            "guide_id": "fictional-rich-validation", "title": "Fixture",
            "steps": [
                {"source_step_id": f"step-{i}", "title": f"Step {i}",
                 "actions": [{"action_id": "a", "kind": "quest",
                              "text": f"Instruction {i}",
                              "rich_blocks": [{"type": "paragraph",
                                               "runs": [{"text": f"Instruction {i}"}]}]}]}
                for i in (1, 2)
            ],
        })
        service = ImportedSourceManualRuntimeService(
            self.quest_progress, self.achievement_progress, self.progress,
            route=route,
        )
        service.set_authorization_guard(lambda *_: self.approved)
        self.approved = True
        participants = _FakeParticipantService()
        participants.save_selected_keys(("character:1",))
        reader = SharedGuideManualView(
            service, character_key="character:1",
            participant_service=participants,
        )
        self.addCleanup(reader.deleteLater)
        reader.show()
        reader._show_index(0)
        self.app.processEvents()
        self.assertFalse(reader._is_continuous_source_reading())
        self.assertEqual(reader.rendered_card_count, 1)
        self.assertEqual(reader.page_jump.maximum(), 2)
        self.assertEqual(reader.cards_layout.itemAt(0).widget().card["source_step_id"], "step-1")
        self.assertEqual(reader.validation_layout.count(), 1)
        self.assertTrue(reader.validation_host.isVisibleTo(reader))
        button = reader.validation_layout.itemAt(0).widget()
        self.assertTrue(button.isEnabled())
        button.click()
        self.app.processEvents()
        self.assertTrue(service.page_checked("character:1", service.cards[0]))
        self.assertFalse(service.page_checked("character:1", service.cards[1]))
        self.assertFalse(service.page_checked("character:2", service.cards[0]))
        reader._show_index(1)
        self.assertEqual(reader.cards_layout.itemAt(0).widget().card["source_step_id"], "step-2")
        self.assertEqual(reader.validation_layout.count(), 1)
        self.assertEqual(reader.page_jump.value(), 2)
        second = reader.validation_layout.itemAt(0).widget()
        self.assertTrue(second.isEnabled())
        self.approved = False
        second.click()
        self.app.processEvents()
        self.assertFalse(service.page_checked("character:1", service.cards[1]))

    def test_authorized_rich_later_paragraph_refits_without_replacing_validation(self):
        long_text = "Instruction fictive détaillée. " * 120
        route = project_authorized_guide({
            "guide_id": "fictional-rich-resize", "title": "Fixture",
            "steps": [{"source_step_id": "one", "title": "Fiche",
                       "actions": [{"action_id": "a", "kind": "quest",
                                    "text": "Introduction.",
                                    "rich_blocks": [
                                        {"type": "paragraph", "runs": [{"text": "Introduction."}]},
                                        {"type": "paragraph", "runs": [{"text": long_text}]},
                                    ]}]}],
        })
        service = ImportedSourceManualRuntimeService(
            self.quest_progress, self.achievement_progress, self.progress, route=route,
        )
        self.approved = True
        service.set_authorization_guard(lambda *_: self.approved)
        participants = _FakeParticipantService()
        participants.save_selected_keys(("character:1",))
        reader = SharedGuideManualView(
            service, character_key="character:1", participant_service=participants,
        )
        self.addCleanup(reader.deleteLater)
        self.addCleanup(reader.close)
        reader.resize(1200, 800)
        reader.show()
        reader._show_index(0)
        self.app.processEvents()
        reader._source_resize_reflow()
        sheet = reader.cards_layout.itemAt(0).widget()
        validation = reader.validation_layout.itemAt(0).widget()
        wide_height = sheet.minimumHeight()
        self.assertGreater(wide_height, 0)
        reader.resize(640, 500)
        self.app.processEvents()
        reader._source_resize_reflow()
        self.assertIs(reader.cards_layout.itemAt(0).widget(), sheet)
        self.assertIs(reader.validation_layout.itemAt(0).widget(), validation)
        self.assertGreaterEqual(sheet.minimumHeight(), wide_height)
        self.assertEqual(reader.view_index, 0)
        self.assertEqual(reader.rendered_card_count, 1)
        self.assertFalse(service.page_checked("character:1", service.cards[0]))
        self.assertTrue(any(long_text.strip() in label.text()
                            for label in sheet.findChildren(QLabel)))

    def test_source_highlights_and_checklist_links_use_unity_tokens(self):
        """Author color spans + linked checks use ONE indexed shared renderer."""
        from PySide6.QtWidgets import QCheckBox
        from app.ui.theme import PALETTE
        from app.ui.entity_link_roles import GUIDE_SOURCE_HIGHLIGHT_COLOR_ROLES

        colored = [
            {"text": f"Rôle {role}", "role": role}
            for role in GUIDE_SOURCE_HIGHLIGHT_COLOR_ROLES
        ]
        action = {
            "action_id": "rich-colors", "kind": "quest", "text": "Début fictif.",
            "rich_blocks": [
                {"type": "paragraph", "runs": [{"text": "Début fictif."}]},
                {"type": "paragraph", "runs": colored},
                {"type": "checklist", "items": [{
                    "id": "link-check", "text": "Objet lié fictif",
                    "checked": False,
                    "runs": [{
                        "text": "Objet lié fictif", "role": "item",
                        "href": "https://example.org/object/2",
                    }],
                }]},
            ],
        }
        route = project_authorized_guide({
            "guide_id": "fictional-colors", "title": "Test coloré",
            "steps": [{"source_step_id": "one", "title": "Test",
                       "actions": [action]}],
        })
        service = ImportedSourceManualRuntimeService(
            self.quest_progress, self.achievement_progress, self.progress,
            route=route,
        )
        widget = SharedGuideManualCard(
            service, "character:1", service.cards[0], 0,
        )
        self.addCleanup(widget.deleteLater)
        # Checklists now own a distinct transparent Dev UI selector.
        # The source label remains visible, but does not open a website.
        text = "\\n".join(
            child.text() for child in widget.findChildren(QLabel)
            if child.objectName() in {
                "GuideManualLine", "GuideManualSourceChecklistText",
            }
        )
        for role, palette_key in GUIDE_SOURCE_HIGHLIGHT_COLOR_ROLES.items():
            self.assertIn(
                f'<span style="color:{PALETTE[palette_key]};">Rôle {role}</span>',
                text,
            )
        self.assertIn("Objet lié fictif", text)
        self.assertNotIn('href="https://example.org/object/2"', text)
        self.assertIn(f'color:{PALETTE["GREEN"]}', text)
        checks = widget.findChildren(QCheckBox, "GuideManualSourceChecklist")
        self.assertFalse(checks)
        self.assertEqual(len(
            widget.findChildren(QLabel, "GuideManualSourceChecklistText")
        ), 1)
        self.assertEqual(
            widget.card["manual_runtime_metadata"]["source_step"]["actions"][0],
            action,
        )

    def test_source_preparation_stays_in_original_sheet_beside_atlas_overlay(self):
        """The source's own instruction must not vanish into global inventory."""
        route = project_authorized_guide({
            "guide_id": "fictional-preparation",
            "title": "Fictional source",
            "steps": [{
                "source_step_id": "one",
                "title": "Original sheet",
                "actions": [
                    {
                        "action_id": "prepare-first", "kind": "prepare",
                        "text": "Préparer exactement deux objets fictifs",
                        "items": [{"name": "Objet fictif", "quantity": 2}],
                    },
                    {
                        "action_id": "talk-next", "kind": "talk",
                        "text": "Parler au PNJ fictif sans résumer",
                    },
                ],
            }],
        })
        card = route["steps"][0]
        # The shared runtime checks the active route's stable identities.
        # Never test a foreign source card with another guide's service.
        source_service = ImportedSourceManualRuntimeService(
            self.quest_progress, self.achievement_progress, self.progress,
            route=route,
        )
        widget = SharedGuideManualCard(source_service, "character:1", card, 0)
        self.addCleanup(widget.deleteLater)
        self.assertEqual(card["a_preparer"][0]["quantity"], 2)
        headings = [
            label.text() for label in widget.findChildren(QLabel, "GuideManualSectionTitle")
        ]
        # Source content stays in one authored sheet, with newline-separated
        # actions and no fabricated UI subsections/headings.
        self.assertEqual(headings, [])
        from PySide6.QtWidgets import QFrame
        rows = widget.findChildren(QFrame, "GuideManualLineRow")
        self.assertEqual(
            [str(row.property("sourceActionId")) for row in rows],
            ["prepare-first", "talk-next"],
        )
        self.assertEqual(
            widget.findChildren(QFrame, "GuideManualSourceReadingSection"), [],
        )
        self.assertEqual(
            widget.findChildren(QFrame, "GuideManualActionSection"), [],
        )
        self.assertTrue(widget.property("continuousGuideReading"))
        # Qt labels contain inline Unity markup: compare the user-visible
        # text after removing tags, not the raw rich-text fragments.
        import re
        from html import unescape
        visible = unescape(re.sub(
            r"<[^>]+>", "",
            " ".join(label.text() for label in widget.findChildren(QLabel)),
        ))
        self.assertIn("Préparer exactement deux objets fictifs", visible)
        self.assertIn("Parler au PNJ fictif sans résumer", visible)

    def test_authorized_source_one_ganymede_sheet_is_one_atlas_page(self):
        """Do not mount the next source page inside the current Atlas page."""
        from PySide6.QtWidgets import QFrame

        self.approved = True
        self.assertTrue(self.view.select_guide(self.service.guide_id))
        reader = self.view.stack.currentWidget()
        self.assertIsInstance(reader, SharedGuideManualView)
        self.assertEqual(len(reader.service.cards), 2)
        self.assertEqual(reader.rendered_card_count, 1)
        self.assertEqual(list(reader._reading_step_range(0)), [0])
        first = reader.cards_layout.itemAt(0).widget()
        self.assertEqual(first.card["source_step_id"], "first")
        self.assertTrue(first.property("continuousGuideReading"))
        self.assertFalse(first.findChildren(QLabel, "GuideManualSectionTitle"))
        self.assertEqual(
            [row.property("sourceActionId") for row in first.findChildren(
                QFrame, "GuideManualLineRow",
            )], ["talk"],
        )
        reader.next_button.click()
        QApplication.processEvents()
        self.assertEqual(reader.view_index, 1)
        self.assertEqual(reader.rendered_card_count, 1)
        second = reader.cards_layout.itemAt(0).widget()
        self.assertEqual(second.card["source_step_id"], "second")
        self.assertEqual(
            [row.property("sourceActionId") for row in second.findChildren(
                QFrame, "GuideManualLineRow",
            )], ["travel"],
        )
        self.assertFalse(second.findChildren(QLabel, "GuideManualStageTitle"))
        self.assertFalse(self.progress_path.exists())


if __name__ == "__main__":
    unittest.main()

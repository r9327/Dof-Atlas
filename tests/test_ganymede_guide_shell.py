"""Qt smoke checks for the 95 metadata-only Ganymède UI containers.

Source metadata can be inspected; no source route can be played, validated,
certified, or silently manufactured by a catalogue preview.
"""
from __future__ import annotations

import os
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QCoreApplication, QEvent, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFrame, QLabel, QProgressBar, QPushButton, QSpinBox, QToolButton

from app.modules.encyclopedia.views.guide_catalog_view import GuideCatalogView
from app.modules.encyclopedia.views.ganymede_guide_shell import GanymedeGuideShell
from app.modules.encyclopedia.views.shared_manual_guide_view import SharedGuideManualView
from app.modules.encyclopedia.views.guide_library_sources import load_ganymede_listings
from app.ui.theme import atlas_stylesheet
from app.ui.components import AtlasGuideCharacterButton
from tests.test_atlas_guide_cawotte_pilot_preview import fictional_review_cards


_REVIEW_LOADER = (
    "app.modules.encyclopedia.services.guide_cawotte_pilot_preview.cawotte_review_cards"
)


class GanymedeGuideShellTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        # unittest runs cleanups in reverse order: flush after widget cleanup.
        self.addCleanup(self._drain_deferred_deletes)

    @staticmethod
    def _drain_deferred_deletes() -> None:
        # processEvents alone does not drain DeferredDelete without exec().
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        QCoreApplication.processEvents()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)

    def test_index_has_95_distinct_metadata_only_guides(self) -> None:
        listings = load_ganymede_listings()
        self.assertEqual(len(listings), 95)
        self.assertEqual(len({item.source_id for item in listings}), 95)
        self.assertEqual(sum(item.step_count or 0 for item in listings), 7705)
        self.assertTrue(all(not item.playable for item in listings))

    def test_one_indexed_shell_supports_all_entries_without_loading_routes(self) -> None:
        listings = load_ganymede_listings()
        shell = GanymedeGuideShell(lambda: None)
        self.addCleanup(shell.deleteLater)
        self.assertIsInstance(shell, SharedGuideManualView)
        self.assertIsNotNone(shell.findChild(QFrame, "GuideCompactHeader"))
        self.assertIsNotNone(shell.findChild(QFrame, "GuideSheetHeader"))
        self.assertIsNotNone(shell.findChild(QFrame, "GuideManualNav"))
        self.assertEqual(shell.sheet_meta_label.text(), "")
        self.assertTrue(shell.sheet_meta_label.isHidden())
        self.assertEqual(shell.guide_icon_label.size().width(), 32)
        self.assertEqual(shell.guide_icon_label.size().height(), 32)
        self.assertIsNotNone(shell.findChild(QSpinBox, "GuideCompactPageJump"))
        self.assertFalse(shell.page_jump.isEnabled())
        self.assertEqual(shell.page_jump.text(), "—")
        stylesheet = atlas_stylesheet()
        self.assertIn("QSpinBox#GuideCompactPageJump::up-button", stylesheet)
        self.assertIn("QSpinBox#GuideCompactPageJump::down-button", stylesheet)
        self.assertEqual(shell.global_details_rows.objectName(), "GuideGlobalCharacterProgress")
        self.assertIn("QWidget#GuideGlobalCharacterProgress", stylesheet)
        self.assertEqual(shell.preparation_button.arrowType(), Qt.NoArrow)
        self.assertFalse(shell.preparation_button.icon().isNull())
        self.assertFalse(shell.prev_button.icon().isNull())
        self.assertFalse(shell.next_button.icon().isNull())
        self.assertFalse(shell.preparation_button.isEnabled())
        self.assertFalse(shell.participants_button.isEnabled())
        self.assertIsInstance(shell.participants_button, AtlasGuideCharacterButton)
        self.assertFalse(shell.participants_button.icon().isNull())
        self.assertEqual(shell.participants_button.width(), 24)
        # Personnages is on the compact title row, above global progress.
        from PySide6.QtWidgets import QGridLayout
        self.assertIs(
            shell._compact_title_row.itemAt(
                shell._compact_title_row.count() - 1
            ).widget(), shell.participants_button,
        )
        self.assertIs(
            shell._header_content_layout.itemAt(1).widget(),
            shell.participants_panel,
        )
        self.assertIsNotNone(shell.global_details_panel.findChild(
            QProgressBar, "GuideCompactPreparationProgress"
        ))
        self.assertEqual(shell.rendered_card_count, 0)
        self.assertEqual(shell.cards_layout.count(), 0)
        before = len(shell.findChildren(QProgressBar))
        self.assertEqual(before, 3)
        self.assertFalse(shell.summary_button.isEnabled())
        self.assertFalse(shell.reading_header.summary_bar.isEnabled())
        self.assertEqual(shell.reading_header.summary_panel.count(), 0)
        for entry in listings:
            shell.set_listing(entry)
            self.assertEqual(shell.guide_title_label.text(), entry.title)
            self.assertEqual(shell.sheet_title_label.text(), "Aucune fiche chargée")
            self.assertEqual(shell.sheet_meta_label.text(), "")
            self.assertTrue(shell.sheet_meta_label.isHidden())
            self.assertTrue(all(
                not progress.isEnabled()
                for progress in shell.findChildren(QProgressBar)
            ))
            self.assertEqual(len(shell.findChildren(QProgressBar)), before)
            self.assertEqual(shell.cards_layout.count(), 0)
            self.assertEqual(shell.rendered_card_count, 0)
            self.assertEqual(shell.service.cards, ())
        self.assertFalse(shell.findChildren(QProgressBar)[0].isEnabled())

    def test_cover_uses_shared_geometry_and_generic_fallback(self) -> None:
        from PySide6.QtGui import QPixmap
        from app.ui.components import AtlasGuideCover

        shell = GanymedeGuideShell(lambda: None)
        self.addCleanup(shell.deleteLater)
        cover = shell.guide_icon_label
        self.assertIsInstance(cover, AtlasGuideCover)
        cover.setFixedSize(48, 48)
        listing = load_ganymede_listings()[0]
        artwork = QPixmap(96, 48)
        artwork.fill(Qt.GlobalColor.red)
        shell.set_listing(listing, artwork=artwork)
        self.assertEqual(cover.pixmap().size().width(), 48)
        self.assertEqual(cover.pixmap().size().height(), 24)
        self.assertEqual(cover.toolTip(), listing.title)

        reference = AtlasGuideCover()
        self.addCleanup(reference.deleteLater)
        reference.setFixedSize(48, 48)
        visible = reference.set_artwork(category="guide")
        shell.set_listing(listing)
        self.assertEqual(cover.isHidden(), not visible)
        self.assertEqual(cover.pixmap().toImage(), reference.pixmap().toImage())
        self.assertEqual(cover.toolTip(), listing.title if visible else "")

    def test_first_cawotte_ui_pilot_opens_from_catalog_and_preserves_real_guide(self) -> None:
        from app.modules.encyclopedia.models.guide import Guide
        from app.modules.encyclopedia.services.guide_source_reading_pages import (
            review_candidate_reading_blocks,
        )
        catalog = GuideCatalogView(
            lambda _message: None, provider=object(),
            quest_progress_path=Path("unused_cawotte_pilot.json"),
            defer_runtime=True,
        )
        self.addCleanup(catalog.deleteLater)
        self.addCleanup(catalog.close)
        catalog.guides = [Guide(id="dofus_cawotte", title="Dofus Cawotte", category="dofus")]
        catalog.ganymede_listings = load_ganymede_listings()
        catalog._ganymede_by_id = {
            row.source_id: row for row in catalog.ganymede_listings
        }
        catalog._populate_library_tree()
        pilot = catalog._cawotte_pilot_item
        self.assertEqual(pilot.data(0, Qt.UserRole + 2), 2205)
        requested = []
        catalog.guideRequested.connect(requested.append)
        catalog.resize(1180, 720)
        catalog.show()
        self.app.processEvents()
        tree = catalog.library_categories
        tree.scrollToItem(pilot)
        self.app.processEvents()
        rect = tree.visualItemRect(pilot)
        self.assertTrue(rect.isValid())
        with patch(_REVIEW_LOADER, return_value=fictional_review_cards()) as load_review:
            QTest.mouseClick(tree.viewport(), Qt.LeftButton, pos=rect.center())
            self.app.processEvents()
            shell = catalog._ganymede_shell
            self.assertIsInstance(shell, GanymedeGuideShell)
            self.assertIs(catalog.pages.currentWidget(), shell)
            self.assertEqual(shell.service.cards, ())
            self.assertFalse(shell.page_jump.isEnabled())
            load_review.assert_not_called()
            self.assertTrue(shell.show_cawotte_review())
            load_review.assert_called_once_with()
        self.assertEqual(len(shell.service.cards), 64)
        self.assertEqual(len({card["source_step_id"] for card in shell.service.cards}), 64)
        self.assertGreater(len(review_candidate_reading_blocks(shell.service.cards)), 64)
        self.assertEqual(shell.rendered_card_count, 1)
        self.assertEqual(len(shell.findChildren(QFrame, "GuideManualSheet")), 1)
        self.assertTrue(shell.cards_layout.itemAt(0).widget().property(
            "sourceContinuousReading"
        ))
        self.assertEqual(shell.sheet_title_label.text(), "")
        self.assertTrue(shell.sheet_title_label.isHidden())
        shell.global_details_button.setChecked(True)
        shell.summary_button.setChecked(True)
        summary = shell.reading_header.summary_panel
        self.assertEqual(summary.count(), 64)
        self.assertTrue(summary.item(0).text().startswith("1. "))
        self.assertNotIn("1. Étape 1", summary.item(0).text())
        shell.summary_button.setChecked(False)
        shell.global_details_button.setChecked(False)
        self.assertEqual(shell.sheet_meta_label.text(), "")
        self.assertTrue(shell.sheet_meta_label.isHidden())
        self.assertEqual(len(shell.findChildren(QProgressBar)), 3)
        pages = shell._source_reading_pages()
        self.assertLess(len(pages), 64)
        self.assertGreater(len(pages), 1)
        self.assertEqual(shell.page_jump.text(), f"1/{len(pages)}")
        first = pages[0]
        self.assertGreater(len(first), 1)
        self.assertFalse(shell.validation_host.isVisibleTo(shell))
        self.assertEqual(shell.validation_layout.count(), 0)

        # Tabs and a temporary checklist work without saving uncertified data.
        shell.global_details_button.click()
        shell.preparation_button.click()
        self.app.processEvents()
        self.assertTrue(shell.preparation_panel.isVisibleTo(shell))
        self.assertEqual(shell._preparation_tab, "Prérequis")
        self.assertEqual(len(shell._preparation_preview), 10)
        material_tab = next(
            tab for tab in shell.preparation_tab_group.buttons()
            if tab.property("tabKey") == "À préparer"
        )
        material_tab.click()
        self.app.processEvents()
        self.assertEqual(shell._preparation_tab, "À préparer")
        checks = shell.preparation_panel.findChildren(QToolButton, "GuidePreparationReady")
        self.assertEqual(checks, [])
        from PySide6.QtWidgets import QCheckBox
        checks = shell.preparation_panel.findChildren(QCheckBox, "GuidePreparationReady")
        self.assertEqual(len(checks), 7)
        checks[0].click()
        self.assertTrue(checks[0].isChecked())
        self.assertFalse(hasattr(shell.service, "guide_progress"))
        self.assertEqual(len(shell.findChildren(QToolButton, "GuideMetricDropdown")), 3)
        # The second click collapses global details; a third click restores
        # the same nested preparation panel without losing its state.
        shell.global_details_button.click()
        self.app.processEvents()
        self.assertFalse(shell.global_details_panel.isVisibleTo(shell))
        shell.global_details_button.click()
        self.app.processEvents()
        self.assertTrue(shell.global_details_panel.isVisibleTo(shell))
        self.assertTrue(shell.preparation_panel.isVisibleTo(shell))
        self.assertIn(
            "aperçu non certifié",
            " ".join(label.text() for label in shell.global_details_rows.findChildren(QLabel)),
        )

        # X/X moves between adaptive pages while keeping original card IDs.
        shell.page_jump.setValue(2)
        self.assertEqual(shell.page_jump.value(), 2)
        self.assertEqual(shell.rendered_card_count, 1)
        self.assertTrue(shell.preparation_panel.isVisibleTo(shell))
        shell.page_jump.setValue(len(pages))
        self.assertEqual(shell.page_jump.value(), len(pages))
        self.assertEqual(shell.view_index, pages[-1][0]["source_index"])
        self.assertFalse(shell.next_button.isEnabled())
        self.assertEqual(shell.validation_layout.count(), 0)
        shell.guide_button.click()
        self.assertIs(catalog.pages.currentWidget(), catalog.home_scroll)
        self.assertEqual(shell.service.cards, ())
        self.assertEqual(shell._source_pages_cache, ())
        self.assertEqual(shell.preparation_rows_layout.count(), 0)
        other = next(row for row in catalog.ganymede_listings if row.source_id != 2205)
        self.assertTrue(catalog.open_ganymede_container(other.source_id))
        self.assertIs(catalog._ganymede_shell, shell)
        self.assertEqual(shell.service.cards, ())
        self.assertEqual(shell._source_pages_cache, ())
        self.assertIsNone(shell._source_rendered_anchor)
        self.assertEqual(shell.rendered_card_count, 0)
        self.assertFalse(shell.page_jump.isEnabled())
        self.assertFalse(shell.summary_button.isEnabled())
        self.assertEqual(shell.reading_header.summary_panel.count(), 0)
        self.assertEqual(requested, [])
        self.assertTrue(catalog.select_guide("dofus_cawotte"))
        self.assertEqual(requested, ["dofus_cawotte"])

    def test_reused_shell_binds_and_releases_source_rewards(self) -> None:
        from app.modules.encyclopedia.services.guide_shared_route_contract import (
            project_authorized_guide,
        )
        projected = project_authorized_guide({
            "guide_id": "fictional-review", "title": "Fixture",
            "steps": [{
                "source_step_id": "step-one", "title": "Fixture",
                "reward_block_indexes": [1],
                "actions": [{
                    "action_id": "action-one", "kind": "quest", "text": "Continuez.",
                    "rich_blocks": [
                        {"type": "paragraph", "runs": [{"text": "Continuez."}]},
                        {"type": "paragraph", "runs": [{"text": "Vous recevrez 800 kamas."}]},
                    ],
                }],
            }],
        })
        cards = tuple(dict(card, manual_review_only=True) for card in projected["steps"])
        shell = GanymedeGuideShell(lambda: None)
        self.addCleanup(shell.deleteLater)
        self.addCleanup(shell.close)
        listings = load_ganymede_listings()
        pilot = next(row for row in listings if row.source_id == 2205)
        other = next(row for row in listings if row.source_id != 2205)
        shell.set_listing(pilot)
        self.assertFalse(shell.reading_header.optional_section_buttons)
        with patch(_REVIEW_LOADER, return_value=cards):
            self.assertTrue(shell.show_cawotte_review())
        header = shell.reading_header
        self.assertIn("Récompenses", header.optional_section_buttons)
        self.assertFalse(any("800 kamas" in label.text()
                             for label in header.findChildren(QLabel, "GuideManualLine")))
        header.optional_section_buttons["Récompenses"].click()
        self.assertTrue(any("800 kamas" in label.text()
                            for label in header.findChildren(QLabel, "GuideManualLine")))
        shell.set_listing(other)
        self.assertFalse(header.optional_section_buttons)
        self.assertEqual(shell.service.cards, ())
        self.assertFalse(any("800 kamas" in label.text()
                             for label in header.findChildren(QLabel, "GuideManualLine")))

    def test_rich_review_preserves_original_blocks_without_progress(self) -> None:
        from app.modules.encyclopedia.services.guide_source_reading_pages import (
            authored_reading_blocks,
        )
        from app.modules.encyclopedia.services.guide_shared_route_contract import (
            project_authorized_guide,
        )
        import base64
        import hashlib
        from PySide6.QtGui import QImage
        from PySide6.QtCore import QByteArray, QBuffer, QIODevice
        picture = QImage(180, 90, QImage.Format.Format_RGB32)
        picture.fill(Qt.GlobalColor.darkGreen)
        data = QByteArray()
        buffer = QBuffer(data)
        self.assertTrue(buffer.open(QIODevice.OpenModeFlag.WriteOnly))
        self.assertTrue(picture.save(buffer, "PNG"))
        png = bytes(data)
        buffer.close()
        first = [{"text": "Aller en [1,2] puis parler au "},
                 {"text": "PNJ fictif", "role": "npc"}]
        route = project_authorized_guide({
            "guide_id": "fictional-review", "title": "Fixture riche synthétique",
            "steps": [{
                "source_step_id": "step-one", "title": "Fixture",
                "preparation_block_indexes": [3, 4],
                "actions": [{
                    "action_id": "action-one", "kind": "quest",
                    "text": "".join(run["text"] for run in first),
                    "rich_blocks": [
                        {"type": "paragraph", "runs": first},
                        {"type": "paragraph", "runs": [
                            {"text": "Quête fictive", "role": "quest", "entity_id": 827,
                             "href": "https://example.org/quest/827"},
                        ]},
                        {"type": "checklist", "items": [{
                            "id": "check-one", "text": "Action fictive complète",
                            "checked": False,
                        }]},
                        {"type": "paragraph", "runs": [
                            {"text": "Prévoyez les ressources suivantes :"},
                        ]},
                        {"type": "paragraph", "runs": [
                            {"text": "2 "}, {"text": "Objet fictif", "role": "item", "entity_id": 44},
                            {"text": " (à récupérer plus tard)"},
                        ]},
                        {"type": "image", "alt": "Illustration fictive",
                         "mime": "image/png", "sha256": hashlib.sha256(png).hexdigest(),
                         "data_base64": base64.b64encode(png).decode("ascii")},
                    ],
                }],
            }],
        })
        shell = GanymedeGuideShell(lambda: None)
        self.addCleanup(shell.deleteLater)
        self.addCleanup(shell.close)
        shell.set_listing(next(
            row for row in load_ganymede_listings() if row.source_id == 2205
        ))
        cards = tuple(
            dict(card, manual_review_only=True) for card in route["steps"]
        )
        with patch(_REVIEW_LOADER, return_value=cards):
            self.assertTrue(shell.show_cawotte_review())
        shell.service.guide_title = "Fixture riche synthétique"
        shell.reading_header.set_guide_title(shell.service.guide_title)
        shell.resize(1200, 820)
        shell.show()
        self.app.processEvents()
        shell._source_pages_cache_key = None
        shell._show_reading_page(0)
        self.app.processEvents()
        pages = shell._source_reading_pages()
        self.assertEqual(tuple(row for page in pages for row in page),
                         authored_reading_blocks(shell.service.cards))
        self.assertTrue(shell._is_continuous_source_reading())
        self.assertTrue(shell._is_imported_source_guide())
        # Force a different width bucket without rebuilding immutable source
        # blocks. A replaced route still invalidates the projection normally.
        original_key = shell._source_pages_cache_key
        self.assertIsNotNone(original_key)
        shell._source_pages_cache_key = (
            original_key[0], original_key[1], original_key[2] + 8,
        )
        with patch(
            "app.modules.encyclopedia.services.guide_source_reading_pages.authored_reading_blocks",
            side_effect=AssertionError("width-only reflow must reuse source blocks"),
        ):
            reflowed = shell._source_reading_pages()
        self.assertEqual(tuple(row for pg in reflowed for row in pg),
                         authored_reading_blocks(shell.service.cards))
        self.assertEqual(shell.rendered_card_count, 1)
        self.assertEqual(shell.validation_layout.count(), 0)
        self.assertTrue(shell.validation_host.isHidden())
        self.assertFalse(hasattr(shell.service, "guide_progress"))
        labels = shell.findChildren(QLabel, "GuideManualLine")
        self.assertTrue(any('href="travel-copy:1,2"' in label.text() for label in labels))
        quest_label = next((label for label in labels if "Quête fictive" in label.text()), None)
        self.assertIsNotNone(quest_label)
        self.assertFalse(quest_label.openExternalLinks())
        self.assertFalse(any('href="https://' in label.text() for label in labels))
        self.assertFalse(any("atlas-entity:quest:827" in label.text() for label in labels))
        source = shell.service.cards[0]["manual_runtime_metadata"]["source_step"]
        self.assertEqual(source["actions"][0]["rich_blocks"][1]["runs"][0]["href"],
                         "https://example.org/quest/827")
        with patch("app.modules.encyclopedia.views.shared_manual_guide_view.QDesktopServices") as desktop:
            quest_label.linkActivated.emit("https://example.org/quest/827")
            desktop.openUrl.assert_not_called()
        self.assertIsNotNone(shell.findChild(QLabel, "GuideManualSourceChecklistText"))
        image = shell.findChild(QLabel, "GuideManualSourceImage")
        self.assertIsNotNone(image)
        self.assertFalse(image.pixmap().isNull())
        capture_dir = os.environ.get("ATLAS_GUIDE_RICH_CAPTURE_DIR")
        if capture_dir:
            from app.ui.unity_skin import UnityBackdrop
            from PySide6.QtWidgets import QVBoxLayout
            previous_style = self.app.styleSheet()
            self.app.setStyleSheet(atlas_stylesheet())
            self.addCleanup(self.app.setStyleSheet, previous_style)
            backdrop = UnityBackdrop()
            self.addCleanup(backdrop.deleteLater)
            self.addCleanup(backdrop.close)
            backdrop.resize(1280, 820)
            QVBoxLayout(backdrop).addWidget(shell)
            backdrop.show()
            self.app.processEvents()
            shell._source_resize_reflow()
            self.app.processEvents()
            target = Path(capture_dir)
            target.mkdir(parents=True, exist_ok=True)
            self.assertTrue(backdrop.grab().save(
                str(target / "fictional-rich-reader-qt.png"), "PNG",
            ))
        shell._active_preparation_filter = "Tout"
        shell._clear_preparation_rows()
        self.assertTrue(shell._render_source_global_materials())
        contexts = shell.findChildren(QLabel, "GuidePreparationSourceContext")
        self.assertTrue(any("Prévoyez les ressources suivantes" in label.text()
                            for label in contexts))
        self.assertTrue(any("à récupérer plus tard" in label.text()
                            for label in contexts))
        from app.ui.components import AtlasGuidePreparationRow
        material_rows = shell.preparation_panel.findChildren(AtlasGuidePreparationRow)
        self.assertEqual(len(material_rows), 1)
        self.assertTrue(material_rows[0].status_label.isHidden())
        self.assertFalse(material_rows[0].quantity_editor.isEnabled())
        self.assertTrue(material_rows[0].ready_button.isEnabled())
        if capture_dir:
            shell._preparation_loaded = False
            shell._preparation_needs = ()
            shell._preparation_preview = ()
            shell.global_details_button.setChecked(True)
            shell.preparation_button.setChecked(True)
            next(button for button in shell.preparation_tab_group.buttons()
                 if button.text() == "À préparer").click()
            self.app.processEvents()
            self.assertTrue(shell.preparation_panel.isVisibleTo(shell))
            self.assertTrue(backdrop.grab().save(
                str(target / "fictional-rich-preparation-qt.png"), "PNG",
            ))

    def test_single_sheet_survives_resize_and_long_text(self) -> None:
        import copy
        from app.modules.encyclopedia.services.guide_source_reading_pages import (
            review_candidate_reading_blocks, paginate_authored_blocks,
        )
        shell = GanymedeGuideShell(lambda: None)
        self.addCleanup(shell.deleteLater)
        self.addCleanup(shell.close)
        source = next(
            row for row in load_ganymede_listings() if row.source_id == 2205
        )
        shell.resize(1220, 1050)
        shell.show()
        self.app.processEvents()
        shell.set_listing(source)
        with patch(_REVIEW_LOADER, return_value=fictional_review_cards()):
            self.assertTrue(shell.show_cawotte_review())
        self.app.processEvents()
        self.assertEqual(shell.rendered_card_count, 1)
        wide_pages = shell._source_reading_pages()
        self.assertGreater(len(wide_pages[0]), 1)
        shell._show_reading_page(1)
        anchor = shell._source_rendered_anchor
        self.assertIsNotNone(anchor)
        shell.resize(760, 560)
        self.app.processEvents()
        self.assertEqual(shell.rendered_card_count, 1)
        pages_after_resize = shell._source_reading_pages()
        self.assertIn(anchor, pages_after_resize[shell._source_current_page_number()])
        self.assertEqual(shell.view_index,
                         pages_after_resize[shell._source_current_page_number()][0]["source_index"])
        self.assertGreaterEqual(len(shell._source_reading_pages()), len(wide_pages))

        extended = copy.deepcopy(shell.service.cards[1])
        huge = "Instruction Cawotte très détaillée. " * 700
        extended["manual_sections"]["now"][0]["text"] = huge
        shell.service.cards = (
            shell.service.cards[:1] + (extended,) + shell.service.cards[2:]
        )
        shell._source_pages_cache_key = None
        shell._show_index(1)
        self.app.processEvents()
        self.assertEqual(shell.rendered_card_count, 1)
        self.assertGreater(shell.scroll.verticalScrollBar().maximum(), 0)
        blocks = review_candidate_reading_blocks(shell.service.cards)
        pages = paginate_authored_blocks(blocks, chars_per_line=35)
        self.assertEqual(
            sum("Instruction Cawotte très détaillée." in
                "".join(run["text"] for run in row["block"]["runs"])
                for page in pages for row in page),
            1,
        )
        self.assertEqual(shell.validation_layout.count(), 0)

    def test_catalogue_release_discards_preview_payload_synchronously(self) -> None:
        catalog = GuideCatalogView(
            lambda _message: None, provider=object(),
            quest_progress_path=Path("unused_release_preview.json"), defer_runtime=True,
        )
        self.addCleanup(catalog.deleteLater)
        listings = load_ganymede_listings()
        catalog.ganymede_listings = listings
        catalog._ganymede_by_id = {row.source_id: row for row in listings}
        self.assertTrue(catalog.open_ganymede_container(2205))
        shell = catalog._ganymede_shell
        with patch(_REVIEW_LOADER, return_value=fictional_review_cards()):
            self.assertTrue(shell.show_cawotte_review())
        self.assertTrue(shell.service.cards)
        catalog.release_source_runtime()
        self.assertEqual(shell.service.cards, ())
        self.assertEqual(shell._source_pages_cache, ())
        self.assertEqual(shell.rendered_card_count, 0)
        catalog.release_source_runtime()
        self.assertFalse(shell.page_jump.isEnabled())

    def test_catalogue_reuses_one_preview_and_does_not_dispatch_guide(self) -> None:
        catalog = GuideCatalogView(
            lambda _message: None,
            provider=object(),
            quest_progress_path=Path("unused_catalogue_progress.json"),
            defer_runtime=True,
        )
        self.addCleanup(catalog.deleteLater)
        catalog.ganymede_listings = load_ganymede_listings()
        catalog._ganymede_by_id = {
            entry.source_id: entry for entry in catalog.ganymede_listings
        }
        requested: list[str] = []
        catalog.guideRequested.connect(requested.append)
        self.assertFalse(catalog.open_ganymede_container(-1))
        self.assertFalse(catalog.open_ganymede_container(True))
        self.assertEqual(catalog.pages.count(), 1)

        shell = None
        for entry in catalog.ganymede_listings:
            self.assertTrue(catalog.open_ganymede_container(entry.source_id))
            if shell is None:
                shell = catalog._ganymede_shell
                self.assertIsNotNone(shell)
            self.assertIs(catalog._ganymede_shell, shell)
            self.assertEqual(shell.guide_title_label.text(), entry.title)
            self.assertEqual(catalog.pages.count(), 2)
        self.assertIsNone(catalog.current_guide_id)
        self.assertEqual(requested, [])
        shell.guide_button.click()
        self.assertIs(catalog.pages.currentWidget(), catalog.home_scroll)
        self.assertEqual(requested, [])

"""Screenshots of the real Ganymede guide shell, on fictional cards, for Windows CI."""
from __future__ import annotations

from pathlib import Path
from unittest.mock import patch
from PySide6.QtWidgets import QApplication, QVBoxLayout, QProgressBar, QLabel, QToolButton, QFrame
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtGui import QFontDatabase
from app.ui.theme import atlas_stylesheet
from app.ui.unity_skin import UnityBackdrop
from app.modules.encyclopedia.views.ganymede_guide_shell import GanymedeGuideShell
from app.modules.encyclopedia.views.guide_catalog_view import GuideCatalogView
from app.modules.encyclopedia.views.guide_library_sources import load_ganymede_listings
from app.modules.encyclopedia.models.guide import Guide
from tests.test_atlas_guide_cawotte_pilot_preview import fictional_review_cards


def main() -> None:
    entries = load_ganymede_listings()
    assert len(entries) == 95
    assert any(entry.source_id == 2205 for entry in entries)
    app = QApplication.instance() or QApplication([])
    print("Windows Qt available fonts:", QFontDatabase.families()[:30])
    app.setStyleSheet(atlas_stylesheet())
    backdrop = UnityBackdrop()
    backdrop.setWindowTitle("Atlas - Guide Ganymede - données fictives")
    backdrop.resize(1280, 720)
    layout = QVBoxLayout(backdrop)
    # Go through the user's actual Guide catalogue, not an isolated
    # synthetic screenshot of a widget that cannot be opened in-app.
    catalog = GuideCatalogView(
        lambda _message: None, provider=object(),
        quest_progress_path=Path("unused_cawotte_screenshot.json"),
        defer_runtime=True,
    )
    catalog.guides = [Guide(id="dofus_cawotte", title="Dofus Cawotte", category="dofus")]
    catalog.ganymede_listings = entries
    catalog._ganymede_by_id = {entry.source_id: entry for entry in entries}
    catalog._populate_library_tree()
    pilot = catalog._cawotte_pilot_item
    assert pilot is not None and pilot.data(0, Qt.UserRole + 2) == 2205
    layout.addWidget(catalog)
    backdrop.show()
    app.processEvents()
    tree = catalog.library_categories
    tree.scrollToItem(pilot)
    app.processEvents()
    rect = tree.visualItemRect(pilot)
    assert rect.isValid()
    before = Path("artifacts/screenshots/ganymede-cawotte-pilot-catalog-qt.png")
    before.parent.mkdir(parents=True, exist_ok=True)
    assert backdrop.grab().save(str(before), "PNG")
    QTest.mouseClick(tree.viewport(), Qt.LeftButton, pos=rect.center())
    app.processEvents()
    shell = catalog._ganymede_shell
    assert isinstance(shell, GanymedeGuideShell)
    assert catalog.pages.currentWidget() is shell
    assert shell._listing.source_id == 2205
    assert shell.service.cards == () and not shell.page_jump.isEnabled()
    empty = Path("artifacts/screenshots/ganymede-cawotte-metadata-qt.png")
    assert backdrop.grab().save(str(empty), "PNG")
    with patch(
        "app.modules.encyclopedia.services.guide_cawotte_pilot_preview.cawotte_review_cards",
        return_value=fictional_review_cards(),
    ):
        assert shell.show_cawotte_review()
    shell.service.guide_title = "Parcours fictif"
    shell.reading_header.set_guide_title(shell.service.guide_title)
    # The shared reader owns global, preparation and summary progress.
    assert len(shell.findChildren(QProgressBar)) == 3
    assert not hasattr(shell, "route_bar")
    assert shell.summary_button is shell.reading_header.summary_button
    assert shell.summary_button.isEnabled()
    assert shell.reading_header.summary_panel.count() == 0
    assert shell.findChild(QFrame, "GuideSummaryPanel") is None
    assert all(not bar.isEnabled() for bar in shell.findChildren(QProgressBar))
    assert shell.sheet_title_label.text() == ""
    assert shell.sheet_title_label.isHidden()
    assert len(shell.service.cards) == 64
    assert shell.rendered_card_count == 1
    initial_pages = shell._source_reading_pages()
    assert max(row["source_index"] for row in initial_pages[0]) + 1 > 1
    page_count = len(initial_pages)
    assert 1 < page_count < 64
    first_card = shell.cards_layout.itemAt(0).widget()
    assert first_card.isVisible() and first_card.height() > 0
    assert shell.page_jump.maximum() == page_count
    assert shell.page_jump.text() == f"1/{page_count}"
    authored_lines = shell.findChildren(QLabel, "GuideManualLine")
    assert len(authored_lines) > 1
    assert any("travel-copy:" in line.text() for line in authored_lines)
    assert not shell.findChildren(QFrame, "GuideManualLineRow")
    assert shell.validation_host.isHidden()
    assert shell.validation_layout.count() == 0
    step_one = Path("artifacts/screenshots/ganymede-fictional-reading-page1-qt.png")
    assert backdrop.grab().save(str(step_one), "PNG")
    # One continuous reading page contains complete authored action
    # rows from multiple stable source steps, never redundant headings.
    shell.page_jump.setValue(2)
    app.processEvents()
    assert shell.sheet_title_label.text() == ""
    assert shell.sheet_title_label.isHidden()
    assert shell.page_jump.value() == 2
    assert shell.rendered_card_count == 1
    assert len(shell.findChildren(QFrame, "GuideManualSheet")) == 1
    assert len(shell.findChildren(QLabel, "GuideManualLine")) > 1
    assert not shell.findChildren(QLabel, "GuideManualPositionCopy")
    assert not shell.findChildren(QToolButton, "GuideManualZaapShortcut")
    assert not shell.findChildren(QFrame, "GuideManualActionGroup")
    assert not shell.findChildren(QLabel, "GuideManualSectionTitle")
    assert not shell.findChildren(QLabel, "GuideManualStageTitle")
    assert all(
        not label.text().lstrip().startswith(("•", "—"))
        for row in shell.findChildren(QFrame, "GuideManualLineRow")
        for label in row.findChildren(QLabel)
    )
    target = Path("artifacts/screenshots/ganymede-fictional-shell-qt.png")
    target.parent.mkdir(parents=True, exist_ok=True)
    shot = backdrop.grab()
    assert not shot.isNull() and shot.width() >= 1000 and shot.height() >= 600
    print(f"Native DPI screenshot: {shot.width()} x {shot.height()}, DPR={shot.devicePixelRatio()}")
    assert shot.save(str(target), "PNG")
    print(f"Real Qt screenshot written: {target} ({target.stat().st_size} bytes)")
    # Capture both genuine Unity tabs on the same real catalogue path.
    # The pilot is deliberately read-only: the tabs cannot save progress.
    assert shell.preparation_button.isEnabled()
    # Preparation is nested in Global progress: open the parent first.
    shell.global_details_button.click()
    app.processEvents()
    assert shell.global_details_panel.isVisibleTo(shell)
    shell.summary_button.click()
    app.processEvents()
    summary = shell.reading_header.summary_panel
    assert summary.isVisibleTo(shell)
    assert summary.count() == len(shell.service.cards)
    assert summary.item(0).text().startswith("1. ")
    assert not summary.item(0).text().startswith("1. Étape 1")
    summary_shot = Path("artifacts/screenshots/ganymede-fictional-summary-qt.png")
    assert backdrop.grab().save(str(summary_shot), "PNG")
    shell.summary_button.click()
    app.processEvents()
    assert not summary.isVisibleTo(shell)
    shell.preparation_button.click()
    app.processEvents()
    assert shell._preparation_tab == "Prérequis"
    assert len(shell._preparation_preview) == 10
    assert shell.preparation_panel.isVisibleTo(shell)
    prereqs = Path("artifacts/screenshots/ganymede-fictional-prerequisites-qt.png")
    assert backdrop.grab().save(str(prereqs), "PNG")
    material_tab = next(
        button for button in shell.preparation_tab_group.buttons()
        if button.text() == "À préparer"
    )
    material_tab.click()
    app.processEvents()
    assert shell._preparation_tab == "À préparer"
    materials = Path("artifacts/screenshots/ganymede-fictional-materials-qt.png")
    assert backdrop.grab().save(str(materials), "PNG")
    shell.preparation_button.click()
    app.processEvents()
    assert shell.preparation_panel.isHidden()
    # A taller viewport still mounts just one adaptive reading page.
    backdrop.resize(1280, 1050)
    app.processEvents()
    shell._source_resize_reflow()
    app.processEvents()
    assert shell.rendered_card_count == 1
    tall = Path("artifacts/screenshots/ganymede-fictional-single-step-large-qt.png")
    assert backdrop.grab().save(str(tall), "PNG")
    backdrop.resize(1280, 720)
    app.processEvents()
    shell._source_resize_reflow()
    app.processEvents()
    pages = shell._source_reading_pages()
    first_page = shell._source_current_page_number(pages)
    first_end = max(row["source_index"] for row in pages[first_page])
    assert first_page + 1 < len(pages)
    shell.next_button.click()
    app.processEvents()
    assert shell.page_jump.value() == first_page + 2
    assert max(row["source_index"] for row in shell._source_reading_pages()[first_page + 1]) > first_end
    page_count = len(shell._source_reading_pages())
    # X/X selects an adaptive reading page independently of the summary.
    chosen = min(10, page_count)
    shell.page_jump.setValue(chosen)
    app.processEvents()
    assert shell.view_index == shell._source_reading_pages()[chosen - 1][0]["source_index"]
    assert shell.rendered_card_count == 1
    assert shell.page_jump.text() == f"{chosen}/{page_count}"
    jump = Path("artifacts/screenshots/ganymede-fictional-direct-page-10-qt.png")
    assert backdrop.grab().save(str(jump), "PNG")
    shell.page_jump.setValue(page_count)
    app.processEvents()
    assert shell.sheet_title_label.text() == ""
    assert shell.sheet_title_label.isHidden()
    assert shell.validation_layout.count() == 0
    final = Path("artifacts/screenshots/ganymede-fictional-last-reading-page-qt.png")
    assert backdrop.grab().save(str(final), "PNG")
    # At a narrower size all controls must stay reachable and page IDs stable.
    anchor = shell._source_rendered_anchor
    assert anchor is not None
    backdrop.resize(900, 600)
    app.processEvents()
    shell._source_resize_reflow()
    app.processEvents()
    narrow_pages = shell._source_reading_pages()
    narrow_page = shell._source_current_page_number(narrow_pages)
    assert anchor in narrow_pages[narrow_page]
    assert shell.page_jump.text() == f"{narrow_page + 1}/{len(narrow_pages)}"
    assert shell.rendered_card_count == 1
    shell.page_jump.setValue(len(narrow_pages))
    app.processEvents()
    assert shell.page_jump.text() == f"{len(narrow_pages)}/{len(narrow_pages)}"
    assert not shell.next_button.isEnabled()
    compact = Path("artifacts/screenshots/ganymede-fictional-narrow-qt.png")
    assert backdrop.grab().save(str(compact), "PNG")
    shell.guide_button.click()
    assert catalog.pages.currentWidget() is catalog.home_scroll
    assert shell.service.cards == ()
    assert shell._source_pages_cache == ()
    assert shell.preparation_rows_layout.count() == 0
    # Every other indexed guide must reuse the SAME Qt shell without
    # loading fictional cards or leaving Cawotte state behind.
    other = next(entry for entry in entries if entry.source_id != 2205)
    assert catalog.open_ganymede_container(other.source_id)
    app.processEvents()
    assert catalog._ganymede_shell is shell
    assert shell.service.cards == ()
    assert not shell.page_jump.isEnabled()
    assert len(shell.findChildren(QProgressBar)) == 3
    assert not shell.summary_button.isEnabled()
    assert not shell.reading_header.summary_bar.isEnabled()
    assert shell.reading_header.summary_panel.count() == 0
    other_shot = Path("artifacts/screenshots/ganymede-shared-empty-container-qt.png")
    assert backdrop.grab().save(str(other_shot), "PNG")
    backdrop.close()


if __name__ == "__main__":
    main()

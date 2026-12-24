"""Metadata-only Ganymede preview using the *real* shared Guide composition.

No new header, navigation, sheet, layout, styling or route implementation.
The 95 indexed guides share one lazily created, non-playable reader.
"""
from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QWidget

from app.modules.encyclopedia.views.guide_library_sources import GanymedeListing
from app.modules.encyclopedia.views.shared_manual_guide_view import (
    SharedGuideManualView,
)


class _MetadataOnlyGuide:
    """Strictly the title and empty card list: never a runtime Guide service."""

    def __init__(self) -> None:
        self.guide_title = ""
        self.cards: tuple[dict, ...] = ()

    @staticmethod
    def can_write_progress() -> bool:
        return False

    @staticmethod
    def card_auto_complete(_character_key: str, _card: dict) -> bool:
        return False

    @staticmethod
    def page_checked(_character_key: str, _card: dict, _index: int) -> bool:
        return False

    @staticmethod
    def card_key(card: dict, _index: int) -> str:
        return str(card.get("source_step_id") or "")


class GanymedeGuideShell(SharedGuideManualView):
    """An empty state of the canonical shared reader, not a parallel UI."""

    def __init__(
        self,
        on_back: Callable[[], None],
        parent: QWidget | None = None,
    ) -> None:
        self._listing: GanymedeListing | None = None
        self._inspection_active = False

        # Initialize the real Qt inheritance chain. The preview overrides
        # refresh and participant loading, so this only constructs the shared
        # widgets; no playable route or progress service is ever created.
        super().__init__(
            _MetadataOnlyGuide(),
            parent=parent,
            participant_service=object(),
        )

        self.summary_button = self.reading_header.summary_button
        self.backToGuidesRequested.connect(on_back)
        self.guide_button.setToolTip("Retour au catalogue des Guides")
        self.guide_button.setAccessibleName("Retour aux Guides")
        self.sheet_meta_label.clear()
        self.sheet_meta_label.hide()
        self.sheet_title_label.setText("Aucune fiche chargée")
        # An empty indexed route has no page 1. Keep the original selector
        # present but disabled, without displaying a fictitious "1 / 0".
        self.page_jump.setSuffix("")
        self.page_jump.setRange(0, 0)
        self.page_jump.setSpecialValueText("—")

        # The shell shows structure only. No invented progression, actions,
        # controls or enabled behavior without an authorized source route.
        for widget in (
            self.global_progress_bar,
            self.preparation_bar,
            self.reading_header.summary_bar,
            self.preparation_button,
            self.global_details_button,
            self.summary_button,
            self.page_jump,
            self.participants_button,
            self.prev_button,
            self.next_button,
        ):
            widget.setEnabled(False)
        for progress in (
            self.global_progress_bar,
            self.preparation_bar,
            self.reading_header.summary_bar,
        ):
            progress.setRange(0, 1)
            progress.setValue(0)
            progress.setAccessibleName("Progression indisponible : aucune route certifiée")
        self.global_progress_label.setText("—")
        self.preparation_progress_label.setText("—")
        self.reading_header.summary_progress_label.setText("—")

    def _refresh_participants_panel(self) -> None:
        """No account/character lookup for a metadata-only container."""

    def selected_participant_keys(self) -> tuple[str, ...]:
        return ()

    def _watch_connections(self, watching: bool) -> None:
        """A review has no characters to follow."""

    def _progress_participant_keys(self) -> tuple[str, ...]:
        # The review has NO participant service and must never resolve one.
        return ()

    def refresh(self, *, reset_to_active: bool = False) -> None:
        """No progress or guide-runtime refresh is permitted in preview."""

    def _guide_button_clicked(self) -> None:
        if self._inspection_active:
            # Returning Home releases the candidate payload, not just its view.
            if self._listing is not None:
                self.set_listing(self._listing, artwork=self.guide_icon_label.pixmap())
            self.backToGuidesRequested.emit()
            return
        super()._guide_button_clicked()

    def show_cawotte_review(self) -> bool:
        """Review 64 local unverified steps; NEVER write player progress."""
        if self._listing is None or self._listing.source_id != 2205:
            return False
        from app.modules.encyclopedia.services.guide_cawotte_pilot_preview import (
            cawotte_review_cards,
        )
        self.service.cards = cawotte_review_cards()
        self._refresh_source_reward_sections()
        self._inspection_active = True
        self.service.guide_title = "Dofus Cawotte"
        self.reading_header.set_guide_title(self.service.guide_title)
        self.view_index = 0
        self.active_index = 0
        self._preview_preparation_checked.clear()
        self._source_page_override = None
        self._source_pages_cache_key = None
        self._source_rendered_pages_key = None
        self._source_rendered_anchor = None
        # The metadata shell uses a special dash for its 0/0 selector;
        # clear that sentinel before the real 1-based draft navigation.
        self.page_jump.setSpecialValueText("")
        self.page_jump.setEnabled(True)
        # A disabled lime validation button still looks actionable in Unity;
        # the review has no completion authority, so show only navigation.
        self.validation_host.hide()
        self.sheet_meta_label.hide()
        # Render one adaptive reading page; source IDs and authority remain
        # unchanged even if that page contains several authored action rows.
        # Review-only metadata contains typed prerequisites/materials. Allow
        # inspecting their own tabs without granting gameplay/progress writes.
        self._preparation_loaded = False
        self._preparation_needs = ()
        self._preparation_preview = ()
        self.preparation_button.setEnabled(True)
        self.summary_button.setEnabled(True)
        self.global_details_button.setEnabled(True)
        for tab in self.preparation_tab_group.buttons():
            if tab.property("tabKey") == "Prérequis":
                tab.setChecked(True)
                break
        self._preparation_tab_changed("Prérequis")
        self._refresh_header()
        self._render_window()
        return True


    def _render_window(self, *, reset_scroll: bool = False) -> None:
        super()._render_window(reset_scroll=reset_scroll)
        if self._inspection_active:
            self.guide_button.setToolTip("Retour au catalogue des Guides")

    def set_listing(self, listing: GanymedeListing, *, artwork: QPixmap | None = None) -> None:
        """Switch metadata and evict draft sheets from the reused renderer."""
        if not isinstance(listing, GanymedeListing):
            raise TypeError("GanymedeListing required")
        if listing.playable:
            raise ValueError("Playable Guides must use the authorized runtime")
        if self._inspection_active:
            self._inspection_active = False
            self._source_reflow_timer.stop()
            self._source_pages_cache = ()
            self._source_pages_cache_key = None
            self._source_page_override = None
            self._source_rendered_pages_key = None
            self._source_rendered_anchor = None
            self._preview_preparation_checked.clear()
            self.preparation_button.setChecked(False)
            self.preparation_button.setEnabled(False)
            self.summary_button.setChecked(False)
            self.summary_button.setEnabled(False)
            self.global_details_button.setChecked(False)
            self.global_details_button.setEnabled(False)
            self.preparation_panel.hide()
            self._preparation_loaded = False
            self._preparation_preview = ()
            self._preparation_needs = ()
            self.service.cards = ()
            self._refresh_source_reward_sections()
            self._clear_preparation_rows()
            for tab in self.preparation_tab_group.buttons():
                if tab.property("tabKey") == "À préparer":
                    tab.setChecked(True)
                    break
            self._preparation_tab_changed("À préparer")
            # Clear previous source titles even when the summary drawer is closed.
            self.reading_header.set_summary_position(-1)
            self.reading_header._refresh_summary_rows()
            self._clear_cards()
            # The validation host owns the temporary read-only check button,
            # so clearing cards alone would leave an orphaned widget visible.
            while self.validation_layout.count():
                item = self.validation_layout.takeAt(0)
                widget = item.widget()
                if widget is not None:
                    widget.hide()
                    widget.setParent(None)
                    widget.deleteLater()
            self.sheet_meta_label.clear()
            self.sheet_meta_label.hide()
            self.page_jump.blockSignals(True)
            self.page_jump.setRange(0, 0)
            self.page_jump.setSuffix("")
            self.page_jump.setSpecialValueText("—")
            self.page_jump.blockSignals(False)
            self.page_jump.setEnabled(False)
            self.prev_button.setEnabled(False)
            self.next_button.setEnabled(False)
        # Switching source must not retain the previous guide's drawer tab.
        self._source_prerequisites_defaulted = False
        self._listing = listing
        self.service.guide_title = listing.title
        self.reading_header.set_guide_title(listing.title)
        # Use the Home card's own artwork, never a mismatched Dofus icon.
        if artwork is not None and not artwork.isNull():
            pixmap = artwork.scaled(
                self.guide_icon_label.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation,
            )
            self.guide_icon_label.setPixmap(pixmap)
            self.guide_icon_label.setVisible(not pixmap.isNull())
            visible = not pixmap.isNull()
        else:
            visible = self.guide_icon_label.set_artwork(category="guide")
        self.guide_icon_label.setToolTip(listing.title if visible else "")

        self.sheet_title_label.setText("Aucune fiche chargée")
        self.sheet_title_label.show()

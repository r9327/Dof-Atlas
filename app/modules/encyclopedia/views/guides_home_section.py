"""Catalogue page of the Guides tab: categories, cards and their progress.

Extracted from ``guides_view.py`` (Atlas V4-26) without any behaviour change.
``GuidesView`` inherits this mixin; every method keeps its name.
"""
from __future__ import annotations

from typing import TYPE_CHECKING, Any
from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QLabel,
    QListView,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)
from app.modules.encyclopedia.models import Guide
from app.modules.encyclopedia.providers import GuideProvider
from app.modules.encyclopedia.widgets.guide_card import (
    GUIDE_ID_ROLE,
    GuideCardDelegate,
    GuideHomeColumns,
    GuideListModel,
)
from app.modules.encyclopedia.views.guide_titles import GUIDE_ULTIME_LEGACY_ID, GUIDE_ULTIME_TITLE


if TYPE_CHECKING:
    from app.modules.encyclopedia.services.guide_ultime_manual_runtime_service import (
        GuideUltimeManualRuntimeService,
    )


class GuidesHomeMixin:
    """Catalogue page of the Guides tab: categories, cards and their progress."""

    if TYPE_CHECKING:
        CATALOG: str
        _catalog_external_owner: bool
        _home_progress_cache: dict[str, tuple[int, int, str]]
        _home_progress_cache_signature: tuple[object, ...] | None
        _home_render_signature: tuple[object, ...] | None
        _initial_progress_by_guide: Any
        _initial_progress_character_key: str
        catalogRequested: Signal
        current_character_key: str
        current_guide_id: str | None
        current_quest_id: int | None
        guide_ultime_service: GuideUltimeManualRuntimeService | None
        home_columns: GuideHomeColumns
        home_content: QWidget
        home_dofus_list: QListView
        home_dofus_model: GuideListModel
        home_empty: QLabel
        home_layout: QVBoxLayout
        home_list: QListView
        home_page: Any
        provider: GuideProvider
        result_model: GuideListModel
        search_text: str
        stack: QStackedWidget
        state: Any
        status_callback: Any
        visible_guides: list[Guide]

        def _current_external_progress_signature(self) -> tuple[object, ...]: ...
        def guide_progress_tuple(self, guide) -> tuple[int, int, str]: ...
        def select_guide(self, guide_id: str) -> bool: ...

    def build_home_page(self) -> QWidget:
        page = QWidget()
        page.setObjectName("GuidesHomePage")
        root = QVBoxLayout(page)
        root.setContentsMargins(8, 8, 8, 8)
        root.setSpacing(8)

        self.home_content = QWidget()
        self.home_content.setObjectName("GuidesHomeContent")
        self.home_content.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.home_layout = QVBoxLayout(self.home_content)
        self.home_layout.setContentsMargins(2, 2, 2, 2)
        self.home_layout.setSpacing(8)

        # One model + delegate keeps the Guide catalogue virtualized. Rich card
        # widgets are detail-only helpers and must never form a Home widget forest.
        self.home_list = QListView()
        self.home_list.setObjectName("GuidesHomeList")
        self.home_list.setModel(self.result_model)
        self.home_list.setItemDelegate(GuideCardDelegate(self.home_list))
        self.home_list.setFrameShape(QFrame.NoFrame)
        self.home_list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.home_list.setMouseTracking(True)
        self.home_list.setSpacing(4)
        self.home_list.clicked.connect(self._on_home_guide_clicked)
        self.home_list.activated.connect(self._on_home_guide_clicked)

        self.home_dofus_list = QListView()
        self.home_dofus_list.setObjectName("GuidesHomeDofusGrid")
        self.home_dofus_list.setModel(self.home_dofus_model)
        self.home_dofus_list.setItemDelegate(GuideCardDelegate(self.home_dofus_list))
        self.home_dofus_list.setFrameShape(QFrame.NoFrame)
        self.home_dofus_list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.home_dofus_list.setMouseTracking(True)
        self.home_dofus_list.setViewMode(QListView.IconMode)
        self.home_dofus_list.setFlow(QListView.LeftToRight)
        self.home_dofus_list.setWrapping(True)
        self.home_dofus_list.setResizeMode(QListView.Adjust)
        self.home_dofus_list.setGridSize(QSize(280, 96))
        self.home_dofus_list.clicked.connect(self._on_home_guide_clicked)
        self.home_dofus_list.activated.connect(self._on_home_guide_clicked)
        self.home_columns = GuideHomeColumns(self.home_list, self.home_dofus_list)
        self.home_layout.addWidget(self.home_columns, 1)

        self.home_empty = QLabel()
        self.home_empty.setObjectName("GuidesHomeEmptyText")
        self.home_empty.setAlignment(Qt.AlignCenter)
        self.home_empty.setWordWrap(True)
        self.home_empty.setVisible(False)
        self.home_layout.addWidget(self.home_empty, 1)

        root.addWidget(self.home_content, 1)
        return page

    def _on_home_guide_clicked(self, index) -> None:
        guide_id = index.data(GUIDE_ID_ROLE)
        if guide_id:
            self.select_guide(str(guide_id))

    def _refresh_home_uncached(self) -> None:
        self.visible_guides = self.provider.search(self.search_text)
        self.result_model.set_home_column(self.visible_guides, "left")
        self.home_dofus_model.set_home_column(self.visible_guides, "right")

        if not self.visible_guides:
            self.home_list.setVisible(False)
            self.home_dofus_list.setVisible(False)
            self.home_empty.setText("Aucun guide ne correspond à la recherche.")
            self.home_empty.setVisible(True)
            return

        progress_by_guide = self.initial_home_progress()
        if progress_by_guide is None:
            progress_by_guide = {
                guide.id: self.guide_progress_tuple(guide)
                for guide in self.visible_guides
            }
        self.result_model.set_progress(progress_by_guide)
        self.home_dofus_model.set_progress(progress_by_guide)
        self.home_empty.setVisible(False)
        self.home_list.setVisible(bool(self.result_model.guides))
        self.home_dofus_list.setVisible(bool(self.home_dofus_model.guides))

    def _initial_home_progress_uncached(self) -> dict[str, tuple[int, int, str]] | None:
        if not self._initial_progress_by_guide:
            return None
        if self._initial_progress_character_key != self.current_character_key:
            return None
        visible_ids = {guide.id for guide in self.visible_guides}
        if not visible_ids.issubset(self._initial_progress_by_guide):
            return None
        progress = {
            guide_id: self._initial_progress_by_guide[guide_id]
            for guide_id in visible_ids
        }
        self._initial_progress_by_guide = {}
        return progress

    def show_home(self) -> None:
        # The hosting Encyclopedia must dispose the rich page and restore the
        # one supported compact catalogue; do not expose the legacy rich home.
        # Standalone GuidesView keeps its historical self-contained behavior.
        if self._catalog_external_owner:
            self.catalogRequested.emit()
            return
        self.current_guide_id = None
        self.current_quest_id = None
        self.state = self.CATALOG

        self.refresh_home()

        self.stack.setCurrentWidget(
            self.home_page
        )

        self.status_callback(
            "Guides : choix du parcours"
        )

    def _current_home_render_signature(self) -> tuple[object, ...]:
        guide_signature = tuple(
            (
                str(getattr(guide, "id", "")),
                str(getattr(guide, "title", "")),
                str(getattr(guide, "category", "")),
                int(getattr(guide, "order", 0) or 0),
            )
            for guide in getattr(self, "guides", ())
        )
        return (
            str(getattr(self, "search_text", "") or ""),
            self._current_external_progress_signature(),
            guide_signature,
        )

    def _ensure_home_progress_cache(self) -> None:
        signature = self._current_external_progress_signature()
        if signature == self._home_progress_cache_signature:
            return
        self._home_progress_cache_signature = signature
        self._home_progress_cache.clear()

    def initial_home_progress(self) -> dict[str, tuple[int, int, str]] | None:
        progress = self._initial_home_progress_uncached()
        if progress is None:
            return None
        self._home_progress_cache_signature = self._current_external_progress_signature()
        self._home_progress_cache.update(progress)
        return progress

    def _refresh_guide_ultime_home_labels(self) -> None:
        self.result_model.set_title_override(
            GUIDE_ULTIME_LEGACY_ID,
            GUIDE_ULTIME_TITLE,
        )
        service = self.guide_ultime_service
        if service is None or not service.available:
            return
        completed, total = service.route_sheet_progress(self.current_character_key)
        self.result_model.set_subtitle_override(
            GUIDE_ULTIME_LEGACY_ID,
            f"{completed} / {total} fiches",
        )

    def refresh_home(self) -> None:
        signature = self._current_home_render_signature()
        if signature == self._home_render_signature:
            self._refresh_guide_ultime_home_labels()
            return
        self._refresh_home_uncached()
        self._home_render_signature = self._current_home_render_signature()
        self._refresh_guide_ultime_home_labels()

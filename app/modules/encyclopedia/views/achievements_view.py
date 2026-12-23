from __future__ import annotations

import logging
import weakref
from threading import Thread
from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QTimer, Qt, Signal, Slot
from PySide6.QtWidgets import (
    QFrame,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.core.character_identity import is_character_key
from app.modules.encyclopedia.models.achievement import Achievement
from app.modules.encyclopedia.providers import AchievementProvider, QuestProvider
from app.modules.encyclopedia.services import AchievementProgressService, QuestGraphService, QuestProgressService
from app.modules.encyclopedia.views.achievement_alignment_panel import (
    AchievementAlignmentMixin,
    _alignment_order_achievement_ranks,
)
from app.modules.encyclopedia.views.achievement_catalogue_panel import (
    AchievementCatalogueMixin,
    AchievementListDelegate,
    _AchievementListRef,
    _INITIAL_RESULT_ROWS,
)
from app.modules.encyclopedia.views.achievement_navigation import (
    AchievementNavigationMixin,
    _positive_entity_id,
)
from app.modules.encyclopedia.widgets.dashboard import FixedColumnSplitter
from app.ui.components import clear_unity_widget_layout, configure_unity_scroll_area
from app.ui.unity_palette import UNITY_MODULE_GEOMETRY_PX, UNITY_SPACING_PX

ACHIEVEMENT_GEOMETRY = UNITY_MODULE_GEOMETRY_PX["achievements"]


_LOGGER = logging.getLogger(__name__)


_SEARCH_DEBOUNCE_MS = 90


def _achievement_detail_widget_type():
    from app.modules.encyclopedia.widgets.achievement_detail_widget import AchievementDetailWidget

    return AchievementDetailWidget


class AchievementsView(
    AchievementCatalogueMixin, AchievementAlignmentMixin, AchievementNavigationMixin, QWidget,
):
    """Lot 7 catalogue: category or zone -> achievement -> detail."""

    # Emitted by the disposable detail worker; Qt queues the decorated slot
    # to the owning QWidget thread. The worker never builds UI elements.
    _detailLoaded = Signal(int, int, object)

    def _initialize_achievements_view(
        self,
        status_callback,
        provider: AchievementProvider,
        progress_service: AchievementProgressService,
        character_key: str = "",
        navigate_callback: Callable[..., bool] | None = None,
        quest_provider: QuestProvider | None = None,
        guide_provider: Any = None,
        quest_graph: QuestGraphService | None = None,
        quest_progress_service: QuestProgressService | None = None,
        parent: QWidget | None = None,
        defer_runtime: bool = False,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("AchievementsView")
        self.status_callback = status_callback
        self.provider = provider
        self.progress_service = progress_service
        self.character_key = character_key or ""
        self.navigate_callback = navigate_callback
        self.quest_provider = quest_provider or provider.quest_provider
        self.guide_provider = guide_provider
        self.quest_graph = (
            quest_graph
            if defer_runtime
            else (quest_graph or QuestGraphService(self.quest_provider, guide_provider, provider))
        )
        self.quest_progress_service = quest_progress_service or QuestProgressService()
        self._runtime_ready = False
        self.achievements = [] if defer_runtime else provider.load_retained()
        if not defer_runtime:
            self.sync_automatic_progress()
        self.filtered: list[_AchievementListRef] = []
        self.current_achievement_id: int | None = None
        self.selected_category_id: int | None = None
        self._tree_items: dict[int, QTreeWidgetItem] = {}
        self._detail_open = False

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(UNITY_SPACING_PX["md"])

        self.search = QLineEdit()
        self.search.setObjectName("EncyclopediaSearch")
        self.search.setPlaceholderText("Rechercher dans les succès conservés...")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self.refresh)
        root.addWidget(self.search)

        self.splitter = FixedColumnSplitter(Qt.Horizontal)
        self.splitter.setObjectName("AchievementCatalogSplitter")
        root.addWidget(self.splitter, 1)

        self.category_panel = self._panel("GuideLeftPanel", "CATÉGORIES ET ZONES")
        self.category_tree = QTreeWidget()
        self.category_tree.setObjectName("AchievementCategoryTree")
        self.category_tree.setHeaderHidden(True)
        self.category_tree.setUniformRowHeights(True)
        self.category_tree.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.category_tree.currentItemChanged.connect(self.on_category_changed)
        self.category_panel.layout().addWidget(self.category_tree, 1)
        self.category_panel.setMinimumWidth(ACHIEVEMENT_GEOMETRY["category_min_width"])
        self.category_panel.setMaximumWidth(ACHIEVEMENT_GEOMETRY["category_max_width"])
        self.splitter.addWidget(self.category_panel)

        self.success_panel = self._panel("GuideCenterPanel", "SUCCÈS")
        self.list_widget = QListWidget()
        self.list_widget.setObjectName("QuestResultList")
        self.list_widget.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list_widget.setItemDelegate(AchievementListDelegate(self.list_widget))
        self.list_widget.itemClicked.connect(self.on_achievement_clicked)
        # Enter/Return (and accessible activation) must open the same detail as a click.
        self.list_widget.itemActivated.connect(self.on_achievement_clicked)
        self.success_panel.layout().addWidget(self.list_widget, 1)
        self.success_panel.setMinimumWidth(ACHIEVEMENT_GEOMETRY["success_list_min_width"])
        self.splitter.addWidget(self.success_panel)

        self.detail_stack = QStackedWidget()
        self.detail_stack.setObjectName("AchievementDetailStack")
        self.detail_stack.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Expanding)
        # Keep the third column present even before the first detail is loaded.
        self.detail_stack.setMinimumWidth(ACHIEVEMENT_GEOMETRY["detail_min_width"])
        self.splitter.addWidget(self.detail_stack)
        self.splitter.setCollapsible(2, False)

        self.detail_scroll = QScrollArea()
        self.detail_scroll.setObjectName("GuideRightPanelScroll")
        configure_unity_scroll_area(self.detail_scroll, borderless=True)
        self.detail_stack.addWidget(self.detail_scroll)

        self.detail_content = QWidget()
        self.detail_content.setObjectName("AchievementDetailContent")
        self.detail_content.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.detail_layout = QVBoxLayout(self.detail_content)
        inset = ACHIEVEMENT_GEOMETRY["detail_padding"]
        self.detail_layout.setContentsMargins(inset, inset, inset, inset)
        self.detail_layout.setSpacing(ACHIEVEMENT_GEOMETRY["detail_gap"])
        self.detail_scroll.setWidget(self.detail_content)

        self.splitter.setStretchFactor(0, 0)
        self.splitter.setStretchFactor(1, 0)
        self.splitter.setStretchFactor(2, 1)
        self.splitter.setSizes(list(ACHIEVEMENT_GEOMETRY["initial_splitter_sizes"]))

        if defer_runtime:
            self.show_runtime_loading()
        else:
            self._runtime_ready = True
            self.populate_categories()
            self.refresh()

    def show_runtime_loading(self) -> None:
        self._discard_pending_catalogue()
        self.category_tree.clear()
        self.list_widget.clear()
        item = QListWidgetItem("Chargement des succès…")
        item.setFlags(Qt.NoItemFlags)
        self.list_widget.addItem(item)
        self.show_empty()

    def show_runtime_error(self, message: str) -> None:
        self._discard_pending_catalogue()
        self.category_tree.clear()
        self.list_widget.clear()
        item = QListWidgetItem(str(message or "Chargement des succès impossible."))
        item.setFlags(Qt.NoItemFlags)
        self.list_widget.addItem(item)
        self.show_empty()

    def hydrate_runtime(
        self,
        quest_graph: QuestGraphService | None = None,
        *,
        progress_synchronized: bool = False,
    ) -> bool:
        if self._runtime_ready:
            return True
        retained_count = getattr(self.provider, "retained_count", None)
        retained_value = retained_count() if callable(retained_count) else None
        if isinstance(retained_value, int):
            if retained_value <= 0:
                raise RuntimeError("Aucun succès conservé chargé")
            self.achievements = []
        else:
            achievements = self.provider.load_retained()
            if not achievements:
                raise RuntimeError("Aucun succès conservé chargé")
            self.achievements = list(achievements)
        if quest_graph is not None:
            self.quest_graph = quest_graph
        elif self.quest_graph is None:
            self.quest_graph = QuestGraphService(
                self.quest_provider,
                self.guide_provider,
                self.provider,
            )
        if not progress_synchronized:
            self.sync_automatic_progress()
        self._runtime_ready = True
        self.populate_categories()
        self.refresh()
        self._catalog_refresh_signature = self._current_catalog_signature()
        return True

    @staticmethod
    def _panel(object_name: str, title: str) -> QFrame:
        panel = QFrame()
        panel.setObjectName(object_name)
        layout = QVBoxLayout(panel)
        inset = UNITY_SPACING_PX["lg"]
        layout.setContentsMargins(inset, inset, inset, inset)
        layout.setSpacing(UNITY_SPACING_PX["md"])
        label = QLabel(title)
        label.setObjectName("GuideSectionTitle")
        layout.addWidget(label)
        return panel

    def sync_automatic_progress(self) -> bool:
        if not is_character_key(self.character_key):
            return False
        return self.progress_service.sync_from_quest_progress(
            self.character_key,
            self.provider,
            self.quest_progress_service,
            self.guide_provider,
        )

    def set_character_key(self, character_key: str) -> None:
        self.character_key = character_key or ""
        if not self._runtime_ready:
            return
        self.quest_progress_service.reload()
        self.sync_automatic_progress()
        self.refresh_completion_styles()
        if self._detail_open and self.current_achievement_id is not None:
            self.show_achievement(self.current_achievement_id)

    def on_achievement_completion_changed(self, achievement_id: int, completed: bool) -> None:
        _ = completed
        self.refresh_completion_styles()

    def show_achievement(self, achievement_id: int) -> None:
        achievement_id = _positive_entity_id(achievement_id)
        if achievement_id is None:
            return
        if self._detail_requested is not None and self._detail_requested[1] == achievement_id:
            return
        # In production the compact provider answers membership directly
        # from its retained-ID set. get_by_id() materializes a compatibility
        # Achievement and may seek/parse the cache on the Qt click path.
        # The detail worker performs the actual rich read only when needed.
        if not self.provider.is_retained(achievement_id):
            self.show_empty()
            return
        # Direct links and manual clicks both change the *current* list
        # selection. Later lazy batches must not reselect the first result.
        self._achievement_pending_selected_id = achievement_id
        self._detail_generation += 1
        generation = self._detail_generation
        self._detail_requested = None
        self.current_achievement_id = achievement_id

        # A cold rich detail may need a subprocess (development) or to build
        # reward-source indexes (installed runtime). Keep both on the bounded
        # worker; warmed and cached details retain the synchronous fast path.
        recent = getattr(self.provider, "_recent_rich_details", None)
        active_id = getattr(self.provider, "_detail_cache_id", None)
        active = getattr(self.provider, "_detail_cache", None)
        hot = active_id == achievement_id and active is not None
        warm = isinstance(recent, dict) and achievement_id in recent
        needs_index = getattr(self.provider, "detail_source_index_required", None)
        cold_sources = (
            getattr(self.provider, "detail_sources_ready", True) is False
            and (not callable(needs_index) or needs_index())
        )
        if hot and self._detail_worker_running:
            # A running worker may currently mutate the provider's LRU.
            # Render the already-read immutable detail without touching
            # provider caches or starting another subprocess.
            self._display_achievement(active)
            return
        if (
            not self._detail_worker_running
            and not cold_sources
            and (not isinstance(recent, dict) or hot or warm)
        ):
            achievement = self.provider.get_detail_by_id(achievement_id)
            if achievement is None:
                self.show_empty()
            else:
                self._display_achievement(achievement)
            return

        # A single background worker is sufficient. Rapid clicks replace the
        # pending request; an old completion cannot overwrite a newer detail.
        self._detail_requested = (generation, achievement_id)
        self._detail_open = False
        self.detail_stack.setCurrentWidget(self.detail_scroll)
        self.clear_detail()
        loading = QLabel("Chargement du succès…")
        loading.setObjectName("MutedLabel")
        self.detail_layout.addWidget(loading)
        if not self._detail_worker_running:
            self._start_next_detail_worker()

    def _start_next_detail_worker(self) -> None:
        requested = self._detail_requested
        if requested is None or self._detail_worker_running:
            return
        generation, achievement_id = requested
        self._detail_worker_running = True
        provider = self.provider
        view_ref = weakref.ref(self)

        def load_detail() -> None:
            try:
                # Catalogue loading no longer prepares heavyweight optional
                # reward indexes. The first actual detail prepares them here,
                # on this bounded worker, not on the Qt click path.
                needs_index = getattr(provider, "detail_source_index_required", None)
                if (
                    getattr(provider, "detail_sources_ready", True) is False
                    and (not callable(needs_index) or needs_index())
                ):
                    prepare = getattr(provider, "prepare_detail_sources", None)
                    if callable(prepare):
                        prepare()
                detail = provider.get_detail_by_id(achievement_id)
            except Exception:
                _LOGGER.exception("Chargement du succès %s impossible", achievement_id)
                detail = None
            view = view_ref()
            if view is not None:
                try:
                    # Emitting a Qt signal is thread-safe; the @Slot body runs
                    # on the view's owner thread, not this Python worker.
                    view._detailLoaded.emit(generation, achievement_id, detail)
                except RuntimeError:
                    # QWidget destroyed while this bounded read was running.
                    _LOGGER.debug("Vue Succès fermée avant la fin du chargement", exc_info=True)

        Thread(
            target=load_detail, name="DofusAtlasAchievementDetail",
            daemon=True,
        ).start()

    @Slot(int, int, object)
    def _on_detail_loaded(self, generation: int, achievement_id: int, detail: object) -> None:
        self._detail_worker_running = False
        latest = self._detail_requested
        if latest != (generation, achievement_id):
            if latest is not None:
                self._start_next_detail_worker()
            return
        self._detail_requested = None
        if self.current_achievement_id != achievement_id:
            return
        if detail is None or not self.provider.is_retained(achievement_id):
            self.show_empty()
            self.status_callback("Détail du succès indisponible")
            return
        self._display_achievement(detail)

    def _display_achievement(self, achievement: Achievement) -> None:
        self.current_achievement_id = achievement.id
        self._detail_open = True
        self.detail_stack.setCurrentWidget(self.detail_scroll)
        self.clear_detail()
        (
            objective_completion_overrides,
            readonly_objective_ids,
            objective_entity_overrides,
            objective_text_overrides,
        ) = self.alignment_tracking_overrides(achievement)
        if achievement.id in _alignment_order_achievement_ranks():
            self.detail_layout.addWidget(self.build_alignment_order_panel())
        self.detail_layout.addWidget(
            _achievement_detail_widget_type()(
                achievement,
                self.progress_service,
                self.character_key,
                navigate_callback=self.open_linked_entity,
                linked_quests=self.effective_quest_refs(achievement),
                linked_monsters=achievement.resolved_linked_monsters,
                linked_dungeons=achievement.resolved_linked_dungeons,
                objective_completion_overrides=objective_completion_overrides,
                readonly_objective_ids=readonly_objective_ids,
                objective_entity_overrides=objective_entity_overrides,
                objective_text_overrides=objective_text_overrides,
                completion_changed_callback=lambda completed, achievement_id=achievement.id: self.on_achievement_completion_changed(
                    achievement_id, completed
                ),
                preparation_callback=(
                    (lambda achievement_id=achievement.id:
                     self.provider.get_quest_preparation(achievement_id))
                    if achievement.resolved_linked_quests or achievement.linked_quests else None
                ),
            )
        )
        self.detail_layout.addStretch(1)
        self.status_callback(f"Succès : {achievement.name}")

    def show_empty(self) -> None:
        self.current_achievement_id = None
        self.close_detail_panel()

    def show_current_achievement(self) -> None:
        if self.current_achievement_id is not None:
            self.show_achievement(self.current_achievement_id)

    def close_detail_panel(self) -> None:
        self._detail_generation += 1
        self._detail_requested = None
        self._detail_open = False
        self.detail_stack.setCurrentWidget(self.detail_scroll)
        self.clear_detail()
        hint = QLabel("Sélectionnez un succès pour afficher ses détails.")
        hint.setObjectName("MutedLabel")
        hint.setWordWrap(True)
        self.detail_layout.addWidget(hint)
        self.detail_layout.addStretch(1)

    def closeEvent(self, event) -> None:  # noqa: N802 - Qt API
        self._detail_generation += 1
        self._detail_requested = None
        super().closeEvent(event)

    def clear_detail(self) -> None:
        clear_unity_widget_layout(self.detail_layout)

    def __init__(self, *args, **kwargs) -> None:
        self._detail_generation = 0
        self._detail_requested: tuple[int, int] | None = None
        self._detail_worker_running = False
        self._catalog_refresh_signature: tuple[object, ...] | None = None
        self._achievement_render_generation = 0
        self._achievement_pending_rows: list[int] = []
        # Newly painted rows only: avoid re-scanning thousands of QListWidget
        # items each time a viewport-sized batch is appended.
        self._achievement_visible_row_by_id: dict[int, int] = {}
        self._achievement_pending_selected_id: int | None = None
        self._achievement_rows_dirty = False
        self._achievement_batch_retry_count = 0
        self._achievement_completed_ids: frozenset[int] = frozenset()
        self._achievement_batch_timer: QTimer | None = None
        self._achievement_rendering_batch = False
        self._achievement_initializing = True
        self._initialize_achievements_view(*args, **kwargs)
        self._detailLoaded.connect(self._on_detail_loaded)
        self._achievement_initializing = False

        # The Success search belongs to the tab content, not to the tab bar.
        # Keep a stable visual gutter so lazy tab swaps never make both rows
        # appear to overlap or touch.
        root = self.layout()
        if root is not None:
            margins = root.contentsMargins()
            root.setContentsMargins(
                margins.left(),
                max(8, margins.top()),
                margins.right(),
                margins.bottom(),
            )

        self._catalog_refresh_signature = self._current_catalog_signature()
        self._search_debounce_timer = QTimer(self)
        self._search_debounce_timer.setSingleShot(True)
        self._search_debounce_timer.setInterval(_SEARCH_DEBOUNCE_MS)
        self._search_debounce_timer.timeout.connect(self.refresh)
        try:
            self.search.textChanged.disconnect()
        except (RuntimeError, TypeError):
            _LOGGER.debug("Success search signal had no previous connection.", exc_info=True)
        self.search.textChanged.connect(lambda _text: self._search_debounce_timer.start())

        batch_timer = QTimer(self)
        batch_timer.setSingleShot(True)
        batch_timer.setInterval(0)
        batch_timer.timeout.connect(self._render_next_achievement_batch)
        self._achievement_batch_timer = batch_timer
        self.list_widget.verticalScrollBar().valueChanged.connect(
            self._maybe_render_more_achievement_rows
        )
        if self.isVisible() and self._achievement_rows_dirty:
            batch_timer.start()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        timer = self._achievement_batch_timer
        bar = self.list_widget.verticalScrollBar()
        needs_more_visible_rows = (
            bar.maximum() == 0
            and self.list_widget.viewport().height() > 0
        )
        if (
            self._achievement_rows_dirty
            and (
                self.list_widget.count() < _INITIAL_RESULT_ROWS
                or needs_more_visible_rows
            )
            and timer is not None
            and not timer.isActive()
        ):
            # Resume the viewport-sized batch after returning to this tab.
            # A hidden widget must not require a scroll it cannot perform.
            timer.start()

    def refresh_external_progress(self) -> None:
        # Tab activation happens before the background Success stage completes.
        # Never let the generic activation refresh wake the cold provider on the
        # Qt thread; the worker already synchronizes progress before hydration.
        if not self._runtime_ready:
            return
        quest_changed = self.quest_progress_service.refresh_if_changed()
        achievement_changed = self.progress_service.refresh_if_changed()
        if not quest_changed and not achievement_changed:
            return
        if quest_changed:
            self.sync_automatic_progress()
        self.refresh_completion_styles()
        if self._detail_open and self.current_achievement_id is not None:
            self.show_achievement(self.current_achievement_id)

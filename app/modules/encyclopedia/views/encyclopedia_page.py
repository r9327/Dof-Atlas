from __future__ import annotations

from dataclasses import dataclass
import logging
import weakref
from pathlib import Path
from queue import Empty, Queue
from threading import Event, Thread, current_thread
from typing import TYPE_CHECKING, Callable, Mapping, Sequence

from PySide6.QtCore import QSignalBlocker, QTimer, Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QTabWidget, QVBoxLayout, QWidget

from app.background_work import background_io_priority
from app.core.character_identity import is_character_key
from app.constants import CLIENT_INDEX_JSON, CRAFT_SELECTION_FILE, PROFILE_FILE, QUEST_PROGRESS_FILE
from app.modules.encyclopedia.constants import (
    ACHIEVEMENTS_TAB, ARCHMONSTERS_TAB, DEFAULT_TAB, DUNGEONS_TAB,
    ENCYCLOPEDIA_TABS, GUIDES_TAB, MONSTERS_TAB, QUESTS_TAB, WANTED_TAB, BESTIARY_TABS,
)
from app.modules.encyclopedia.providers import AchievementProvider, GuideProvider, QuestProvider
from app.modules.encyclopedia.services import (
    EncyclopediaService,
    QuestGraphService,
    QuestProgressService,
    build_related_encyclopedia_data,
)
from app.modules.encyclopedia.services.lazy_progress_service import (
    ACHIEVEMENT_PROGRESS_FILE,
    GUIDE_PROGRESS_FILE,
    lazy_achievement_progress_service,
    lazy_guide_progress_service,
)
from app.modules.encyclopedia.views.encyclopedia_bootstrap_views import EncyclopediaWarmupView
from app.modules.encyclopedia.views.related_preload_state import (
    RelatedPreloadGate,
    RelatedPreloadState,
)
from app.pages.quest_character_cache import (
    quest_character_source_signature, cached_load_quest_characters as load_quest_characters,
)
from app.ui.components import (
    AtlasComboBox, AtlasPageTitle, AtlasUnavailablePage, set_unity_widget_property,
    populate_character_combo, select_character_combo_key,
)
from app.quest_catalog import QuestCharacter

if TYPE_CHECKING:
    from app.modules.encyclopedia.views.achievements_view import AchievementsView
    from app.modules.encyclopedia.views.deferred_achievement_guides_view import (
        DeferredAchievementGuidesView,
    )
    from app.pages.lazy_quests_page import LazyQuestsPage
    from app.pages.quests_page import QuestsPage
    from app.modules.encyclopedia.services.guide_imported_manual_runtime_service import (
        ImportedSourceManualRuntimeService,
    )
    from app.modules.encyclopedia.models.guide import Guide


LOGGER = logging.getLogger(__name__)
GUIDE_SUCCESS_CATALOG_ID = "guide_complet"
_BESTIARY_TABS = frozenset(BESTIARY_TABS)

_ACHIEVEMENTS_VIEW_TYPE: type | None = None
_GUIDE_CATALOG_VIEW_TYPE: type | None = None
_GUIDES_VIEW_TYPE: type | None = None
_PROGRESSIVE_QUESTS_PAGE_TYPE: type | None = None


def _resolve_achievements_view_type() -> type:
    global _ACHIEVEMENTS_VIEW_TYPE
    if _ACHIEVEMENTS_VIEW_TYPE is None:
        from app.modules.encyclopedia.views.achievements_view import AchievementsView

        _ACHIEVEMENTS_VIEW_TYPE = AchievementsView
    return _ACHIEVEMENTS_VIEW_TYPE


def _resolve_guide_catalog_view_type() -> type:
    global _GUIDE_CATALOG_VIEW_TYPE
    if _GUIDE_CATALOG_VIEW_TYPE is None:
        from app.modules.encyclopedia.views.guide_catalog_view import GuideCatalogView

        _GUIDE_CATALOG_VIEW_TYPE = GuideCatalogView
    return _GUIDE_CATALOG_VIEW_TYPE


def _resolve_guides_view_type() -> type:
    global _GUIDES_VIEW_TYPE
    if _GUIDES_VIEW_TYPE is None:
        from app.modules.encyclopedia.views.deferred_achievement_guides_view import (
            DeferredAchievementGuidesView,
        )

        _GUIDES_VIEW_TYPE = DeferredAchievementGuidesView
    return _GUIDES_VIEW_TYPE


def _resolve_progressive_quests_page_type() -> type:
    global _PROGRESSIVE_QUESTS_PAGE_TYPE
    if _PROGRESSIVE_QUESTS_PAGE_TYPE is None:
        from app.pages.lazy_quests_page import LazyQuestsPage

        _PROGRESSIVE_QUESTS_PAGE_TYPE = LazyQuestsPage
    return _PROGRESSIVE_QUESTS_PAGE_TYPE


def _is_achievements_view(widget: object) -> bool:
    return type(widget).__name__ == "AchievementsView"


def _is_guides_view(widget: object) -> bool:
    return type(widget).__name__ in {"GuideCatalogView", "DeferredAchievementGuidesView"}


def _has_embedded_search(widget: object) -> bool:
    return type(widget).__name__ in {
        "AchievementsView",
        "DeferredAchievementGuidesView",
        "LazyQuestsPage",
        "QuestsPage",
    }


@dataclass(slots=True)
class _QuestRuntimePayload:
    graph: QuestGraphService


@dataclass(slots=True)
class _GuideStagePayload:
    guide_provider: object
    graph: QuestGraphService | None
    progress_by_guide: dict[str, tuple[int, int, str]]
    character_key: str


@dataclass(slots=True)
class _AchievementStagePayload:
    achievement_provider: object
    graph: QuestGraphService
    progress_synchronized: bool = False


def _join_runtime_threads(threads: list[Thread]) -> None:
    active = current_thread()
    for thread in tuple(threads):
        if thread is not active and thread.is_alive():
            thread.join()


def _start_runtime_thread(owner: object, target, name: str) -> None:
    thread = Thread(target=target, name=name, daemon=True)
    threads = getattr(owner, "_runtime_threads", None)
    if isinstance(threads, list):
        # The shell may re-enter Encyclopedia many times. Finished Thread
        # objects are no longer joinable work and need not remain retained
        # until the whole Qt page is destroyed. Keep every active worker so
        # closeEvent / destroyed still waits for its completion.
        threads[:] = [existing for existing in threads if existing.is_alive()]
        threads.append(thread)
    thread.start()


class EncyclopediaPage(QWidget):
    guideRuntimeFinished = Signal(object)
    achievementRuntimeFinished = Signal(object)

    def _initialize_encyclopedia_shell(
        self,
        status_callback,
        parent: QWidget | None = None,
        quest_provider: QuestProvider | None = None,
        achievement_provider: AchievementProvider | None = None,
        guide_provider: GuideProvider | None = None,
        progress_path: Path = QUEST_PROGRESS_FILE,
        achievement_progress_path: Path = ACHIEVEMENT_PROGRESS_FILE,
        guide_progress_path: Path = GUIDE_PROGRESS_FILE,
        profile_path: Path = PROFILE_FILE,
        client_index_path: Path = CLIENT_INDEX_JSON,
        owned_items: dict[int, int] | None = None,
        owned_items_path: Path = CRAFT_SELECTION_FILE,
        quest_graph: QuestGraphService | None = None,
        guide_progress_by_guide: dict[str, tuple[int, int, str]] | None = None,
        guide_progress_character_key: str = "",
        launch_travel_callback: Callable[[str, tuple[str, ...]], None] | None = None,
        imported_source_services: Mapping[str, ImportedSourceManualRuntimeService] | None = None,
        imported_source_factories: Mapping[str, Callable[[], ImportedSourceManualRuntimeService]] | None = None,
        imported_source_authorizer: Callable[[str, dict], bool] | None = None,
        imported_source_catalog_provider: Callable[[], Sequence[Guide]] | None = None,
        related_data_ready_callback: Callable[[AchievementProvider, GuideProvider], None] | None = None,
        initial_tab: str = DEFAULT_TAB,
    ) -> None:
        # Reject an unapproved imported Guide before any provider/graph I/O.
        # Constructing the ordinary Encyclopedia must remain safe and lazy.
        if (imported_source_services or imported_source_factories) and not callable(imported_source_authorizer):
            raise ValueError("Imported Guides require an independent authorizer")
        if imported_source_catalog_provider is not None and (
            not callable(imported_source_catalog_provider)
            or not (imported_source_services or imported_source_factories)
        ):
            raise ValueError("Trusted source catalogue requires registered authorized Guides")
        super().__init__(parent)
        self.setObjectName("EncyclopediaPage")
        self.status_callback = status_callback
        self.quest_provider = quest_provider or QuestProvider()
        self.service = EncyclopediaService(
            quest_provider=self.quest_provider,
            achievement_provider=achievement_provider,
            guide_provider=guide_provider,
        )
        self.achievement_progress_service = lazy_achievement_progress_service(
            achievement_progress_path
        )
        self.guide_progress_service = lazy_guide_progress_service(
            guide_progress_path
        )
        self.quest_progress_path = progress_path
        self.profile_path = profile_path
        self.client_index_path = client_index_path
        self.characters: list[QuestCharacter] = []
        self.current_character_key = ""
        self._syncing_character = False
        self._initializing = True
        self._initial_tab = initial_tab if initial_tab in ENCYCLOPEDIA_TABS else DEFAULT_TAB
        self.quest_page: QuestsPage | None = None
        self.guides_view: QWidget | None = None
        self._achievement_provider_supplied = achievement_provider is not None
        self._guide_provider_supplied = guide_provider is not None
        self._owned_items = owned_items
        self._owned_items_path = owned_items_path
        self._quest_graph = quest_graph
        if self._quest_graph is None and achievement_provider is not None and guide_provider is not None:
            self._quest_graph = QuestGraphService(
                self.quest_provider,
                guide_provider=guide_provider,
                achievement_provider=achievement_provider,
                eager=False,
            )
        self._guide_progress_by_guide = guide_progress_by_guide or {}
        self._guide_progress_character_key = guide_progress_character_key or ""
        self._launch_travel_callback = launch_travel_callback
        # No automatic source discovery, network access or Guide preload.
        # A future certified installer must explicitly inject its services
        # together with a separate authorization witness.
        self._imported_source_services = dict(imported_source_services or {})
        self._imported_source_factories = dict(imported_source_factories or {})
        self._imported_source_authorizer = imported_source_authorizer
        self._imported_source_catalog_provider = imported_source_catalog_provider
        self._related_data_ready_callback = related_data_ready_callback
        self._lazy_slots: dict[str, QWidget] = {}
        self._related_ready = all(
            value is not None
            for value in (achievement_provider, guide_provider, self._quest_graph)
        )
        self._related_preload_started = False
        self._pending_lazy_tab = ""
        self._last_ready_tab_index = ENCYCLOPEDIA_TABS.index(DEFAULT_TAB)

        root = QVBoxLayout(self)
        root.setContentsMargins(6, 6, 6, 6)
        root.setSpacing(6)

        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(8)
        self.character_label = QLabel("Personnage :")
        self.character_label.setObjectName("MutedLabel")
        self.character_label.setVisible(False)
        header.addWidget(self.character_label)
        self.character_combo = AtlasComboBox()
        self.character_combo.setObjectName("EncyclopediaCharacterCombo")
        self.character_combo.setMinimumWidth(0)
        self.character_combo.setMaximumWidth(0)
        self.character_combo.setVisible(False)
        self.character_combo.currentIndexChanged.connect(self.on_global_character_changed)
        header.addWidget(self.character_combo)

        header.addStretch(1)
        root.addLayout(header)

        self.tabs = QTabWidget()
        self.tabs.setObjectName("EncyclopediaTabs")
        # Stable per-label tab widths even when the containing page is resized
        # between Bestiary and Encyclopedia navigation.
        self.tabs.tabBar().setExpanding(False)
        self.tabs.tabBar().setProperty("guideActive", False)
        root.addWidget(self.tabs, 1)

        for tab_name in ENCYCLOPEDIA_TABS:
            if tab_name == QUESTS_TAB and self._initial_tab == QUESTS_TAB:
                self.tabs.addTab(self.build_quests_page(), tab_name)
            else:
                slot = QWidget()
                slot.setObjectName("EncyclopediaLazySlot")
                self._lazy_slots[tab_name] = slot
                self.tabs.addTab(slot, tab_name)

        self.tabs.currentChanged.connect(self.on_tab_changed)
        self.refresh_characters()
        self.tabs.setCurrentIndex(ENCYCLOPEDIA_TABS.index(self._initial_tab))
        self.sync_tab_accent()
        self.sync_search_visibility()
        self.sync_character_to_children()
        self._initializing = False
        if self.quest_page is None:
            QTimer.singleShot(0, lambda index=self.tabs.currentIndex(): self.on_tab_changed(index))


    def ensure_tab_loaded(self, label: str) -> QWidget:
        if label in _BESTIARY_TABS:
            index = self.tab_labels().index(label)
            widget = self.tabs.widget(index)
            if self._lazy_slots.get(label) is widget:
                # No Bestiary business view is available yet. Never expose
                # an empty lazy slot or imply the section has loaded.
                page = AtlasUnavailablePage(
                    label.title(),
                    "Module en préparation : ce volet du Bestiaire n'est pas encore "
                    "disponible. Revenez à Quêtes, Succès ou Guides.",
                    badge="En travaux",
                    object_name="EncyclopediaUnavailableBestiary",
                    message_role="EncyclopediaUnavailableMessage",
                )
                self.replace_tab_widget(label, page)
                return page
            return widget
        if label == GUIDES_TAB:
            return self.ensure_guides_view()
        if label == ACHIEVEMENTS_TAB:
            return self.ensure_achievements_view()
        if label == QUESTS_TAB and self.quest_page is None:
            page = self.build_quests_page()
            self.replace_tab_widget(QUESTS_TAB, page)
            return page
        index = self.tab_labels().index(label)
        return self.tabs.widget(index)

    def replace_tab_widget(self, label: str, widget: QWidget) -> None:
        index = self.tab_labels().index(label)
        current_label = self.current_tab_label()
        old_widget = self.tabs.widget(index)
        # Qt removes/reinserts a QTabWidget tab when a lazy page is hydrated.
        # This may make OTHER hidden tabs visible again, particularly when
        # replacing the currently selected Bestiary tab. Preserve the entire
        # per-label visibility map, not merely the tab being replaced.
        tab_bar = self.tabs.tabBar()
        visibility = {
            self.tabs.tabText(tab_index): tab_bar.isTabVisible(tab_index)
            for tab_index in range(self.tabs.count())
        }
        was_blocked = self.tabs.blockSignals(True)
        try:
            self.tabs.removeTab(index)
            self.tabs.insertTab(index, widget, label)
            for tab_index, tab_name in enumerate(self.tab_labels()):
                tab_bar.setTabVisible(
                    tab_index, visibility.get(tab_name, True)
                )
            target_label = label if current_label == label else current_label
            if target_label in self.tab_labels():
                self.tabs.setCurrentIndex(self.tab_labels().index(target_label))
        finally:
            self.tabs.blockSignals(was_blocked)
        self._lazy_slots.pop(label, None)
        if old_widget is not widget:
            old_widget.deleteLater()

    def apply_preloaded_related_data(
        self,
        achievement_provider: AchievementProvider | None = None,
        guide_provider: GuideProvider | None = None,
        quest_graph: QuestGraphService | None = None,
        guide_progress_by_guide: dict[str, tuple[int, int, str]] | None = None,
        guide_progress_character_key: str = "",
    ) -> None:
        if achievement_provider is not None:
            self.service.achievement_provider = achievement_provider
            self._achievement_provider_supplied = True
        if guide_provider is not None:
            self.service.guide_provider = guide_provider
            self._guide_provider_supplied = True
        if quest_graph is not None:
            self._quest_graph = quest_graph
        if guide_progress_by_guide is not None:
            self._guide_progress_by_guide = dict(guide_progress_by_guide)
            self._guide_progress_character_key = guide_progress_character_key or ""
        if self.quest_page is not None:
            self.quest_page.update_related_context(
                guide_provider=guide_provider,
                achievement_provider=achievement_provider,
                graph=quest_graph,
            )
        if achievement_provider is not None and guide_provider is not None and quest_graph is not None:
            self._achievement_ready = bool(getattr(achievement_provider, "_loaded", False))
            view = self.guides_view
            if view is not None:
                view.provider = guide_provider
                view.achievement_provider = achievement_provider
                view.graph = quest_graph
                if (
                    not getattr(view, "_runtime_ready", False)
                    and bool(getattr(guide_provider, "_loaded", False))
                ):
                    try:
                        view.hydrate_runtime(
                            graph=quest_graph,
                            initial_progress_by_guide=self._guide_progress_by_guide,
                            initial_progress_character_key=self._guide_progress_character_key,
                        )
                    except Exception as exc:
                        LOGGER.exception("Hydratation du Guide préchargé impossible")
                        view.show_runtime_error(str(exc))
                        self.status_callback(f"Chargement Guide impossible : {exc}")
            # Provider availability is not UI readiness. A cold Guide widget must
            # still run its hydration path when the player opens the tab.
            self._guide_runtime_ready = bool(
                view is not None and getattr(view, "_runtime_ready", False)
            )
            self._related_ready = self._guide_runtime_ready
            if self._guide_runtime_ready:
                self._related_preload_gate.mark_ready()
            if callable(self._related_data_ready_callback):
                self._related_data_ready_callback(achievement_provider, guide_provider)
            if self._guide_runtime_ready:
                self.open_pending_lazy_tab()

    def _refresh_characters_base(self) -> None:
        previous_key = self.current_character_key
        self.characters = load_quest_characters(
            self.profile_path,
            self.client_index_path,
            connected_only=True,
        )
        self.current_character_key = populate_character_combo(
            self.character_combo, self.characters, previous_key,
        )

    def set_character_key(self, character_key: str) -> None:
        """Synchronise le personnage global piloté par AtlasWindow."""
        target = str(character_key or "")
        if not select_character_combo_key(self.character_combo, target):
            self.refresh_characters()
            select_character_combo_key(self.character_combo, target)
        self.current_character_key = target
        self.sync_character_to_children()

    def on_global_character_changed(self) -> None:
        if self._syncing_character:
            return
        character = self.character_combo.currentData()
        self.current_character_key = character.key if isinstance(character, QuestCharacter) else ""
        self.character_combo.setToolTip(character.label if isinstance(character, QuestCharacter) else "")
        self.sync_character_to_children()

    def sync_character_to_children(self) -> None:
        if self._syncing_character:
            return
        self._syncing_character = True
        try:
            if self.guides_view is not None:
                if getattr(self.guides_view, "current_character_key", None) != self.current_character_key:
                    self.guides_view.set_character_key(self.current_character_key)
                # A network membership change need not change the active
                # character or write quest progress. Refresh visible Guide
                # actions independently of those two triggers.
                refresh_connections = getattr(self.guides_view, "refresh_connection_state", None)
                if callable(refresh_connections):
                    refresh_connections()
            if self.quest_page is not None:
                self.sync_quest_page_character()
            achievements_view = self.get_achievements_view()
            if achievements_view is not None and getattr(achievements_view, "character_key", None) != self.current_character_key:
                achievements_view.set_character_key(self.current_character_key)
        finally:
            self._syncing_character = False

    def sync_quest_page_character(self) -> None:
        if self.quest_page is None:
            return
        self.quest_page.set_character_key(self.current_character_key)

    def on_search_changed(self, text: str) -> None:
        widget = self.tabs.currentWidget()
        if _is_guides_view(widget):
            widget.set_search_text(text)

    def _on_tab_changed_base(self, index: int) -> None:
        if index < 0:
            return
        label = self.tabs.tabText(index)
        if self._initializing:
            self._last_ready_tab_index = index
            self.sync_tab_accent(label)
            self.sync_search_visibility()
            return
        was_lazy_slot = self._lazy_slots.get(label) is self.tabs.widget(index)
        if was_lazy_slot and label in {GUIDES_TAB, ACHIEVEMENTS_TAB} and not self._related_ready:
            fallback = self._last_ready_tab_index
            with QSignalBlocker(self.tabs):
                self.tabs.setCurrentIndex(fallback)
            self.request_related_preload(label)
            self.status_callback(f"Préparation de {label} en arrière-plan...")
            return
        widget = self.ensure_tab_loaded(label)
        self._last_ready_tab_index = index
        self.sync_tab_accent(label)
        self.sync_search_visibility()
        if not was_lazy_slot:
            refresh = getattr(widget, "refresh_external_progress", None)
            if callable(refresh):
                refresh()
            self.sync_character_to_children()
        self.status_callback(
            f"Encyclopédie : {label} · module en préparation"
            if label in _BESTIARY_TABS else f"Encyclopédie : {label}"
        )

    def sync_tab_accent(self, label: str | None = None) -> None:
        active = (label if label is not None else self.current_tab_label()) == GUIDES_TAB
        tab_bar = self.tabs.tabBar()
        set_unity_widget_property(tab_bar, "guideActive", active)

    def _sync_search_visibility_base(self) -> None:
        """Compatibility hook: the Encyclopedia no longer has global search."""
        return

    def navigate_to_entity(self, entity_type: str, entity_id: int | str, **context: object) -> bool:
        entity_type = str(entity_type)
        source = str(context.get("source") or "")
        if entity_type == "guide":
            return self.navigate_to_guide(str(entity_id))
        if entity_type == "achievement":
            if source in {"guide", "relation", "quests", "achievement"}:
                return self.navigate_to_achievement_tab(int(entity_id))
            return self.navigate_to_achievement_context(int(entity_id))
        if entity_type != "quest":
            return False
        quest_id = int(entity_id)
        if self.quest_provider.get_quest(quest_id) is None:
            return False
        if source == "guide":
            ensure_full = getattr(self, "ensure_full_guides_view", None)
            guides_view = ensure_full() if callable(ensure_full) else self.ensure_guides_view()
            guide_id = str(context.get("guide_id") or "")
            if guide_id and guides_view.current_guide_id != guide_id and not guides_view.select_guide(guide_id):
                return False
            return guides_view.show_quest_detail(quest_id)
        if source == "achievement":
            achievements_view = self.ensure_achievements_view()
            return achievements_view.show_quest(quest_id)
        if self.quest_page is None:
            self.ensure_tab_loaded(QUESTS_TAB)
        if self.quest_page is None:
            return False
        if self.quest_page.search.text():
            self.quest_page.search.clear()
        self.tabs.setCurrentIndex(ENCYCLOPEDIA_TABS.index(QUESTS_TAB))
        self.quest_page.select_quest(quest_id)
        return self.quest_page.selected_quest_id == quest_id




    def get_achievements_view(self) -> AchievementsView | None:
        for index in range(self.tabs.count()):
            widget = self.tabs.widget(index)
            if _is_achievements_view(widget):
                return widget
        return None

    def tab_labels(self) -> list[str]:
        return [self.tabs.tabText(index) for index in range(self.tabs.count())]

    def current_tab_label(self) -> str:
        return self.tabs.tabText(self.tabs.currentIndex())

    def __init__(self, *args, **kwargs) -> None:
        self._runtime_threads: list[Thread] = []
        self._runtime_released = Event()
        self._guide_runtime_ready = False
        self._success_runtime_requested = False
        self._full_guide_tab_requested = False
        self._pending_guide_id = ""
        self._pending_achievement_id: int | None = None
        self._pending_achievement_context_id: int | None = None
        self._warmup_views: dict[str, EncyclopediaWarmupView] = {}

        self._quest_load_queue: Queue[object] = Queue(maxsize=1)
        self._quest_load_started = False
        self._quest_load_abandoned = False
        self._achievement_load_started = False
        self._achievement_ready = False
        self._catalog_context_published = False
        self._character_sources_signature: tuple[object, ...] | None = None
        self._initialize_encyclopedia_shell(*args, **kwargs)
        self.destroyed.connect(
            lambda _obj=None, threads=self._runtime_threads, released=self._runtime_released:
                None if released.is_set() else _join_runtime_threads(threads)
        )
        # Loaded providers are not equivalent to a hydrated Guide widget.
        # Keep the gate idle until the actual Guide view is ready.
        self._related_preload_gate = RelatedPreloadGate()
        self.guideRuntimeFinished.connect(self.collect_related_preload)
        self.achievementRuntimeFinished.connect(self._collect_achievement_runtime)

        self._quest_load_timer = QTimer(self)
        self._quest_load_timer.setInterval(30)
        self._quest_load_timer.timeout.connect(self._collect_quest_runtime)
        self._achievement_ready = bool(
            self._achievement_provider_supplied
            and getattr(self.service.achievement_provider, "_loaded", False)
            and self._quest_graph is not None
        )

        self._guide_runtime_ready = bool(
            self.guides_view is not None
            and getattr(self.guides_view, "_runtime_ready", False)
        )
        self._related_ready = self._guide_runtime_ready
        if self._guide_runtime_ready:
            self._related_preload_gate.mark_ready()
        self._stabilize_header_geometry()

    def release_runtime(self) -> None:
        """Retire a reconstructible page without joining I/O on the Qt thread."""
        if self._runtime_released.is_set():
            return
        self._runtime_released.set()
        self._quest_load_timer.stop()
        self._quest_load_abandoned = True
        self._pending_lazy_tab = ""
        self._pending_guide_id = ""
        self._pending_achievement_id = None
        self._pending_achievement_context_id = None
        if self.quest_page is not None:
            release = getattr(self.quest_page, "release_runtime", None)
            if callable(release):
                release()
        release_source = getattr(self.guides_view, "release_source_runtime", None)
        if callable(release_source):
            release_source()
        # Workers hold only data and their captured cancellation event.
        # Any already queued result is discarded by the retired receiver.
        self._quest_load_queue = Queue(maxsize=1)

    def closeEvent(self, event) -> None:  # noqa: N802 - Qt API
        if hasattr(self, "_quest_load_timer"):
            self._quest_load_timer.stop()
        if not self._runtime_released.is_set():
            _join_runtime_threads(self._runtime_threads)
        super().closeEvent(event)

    @property
    def related_preload_state(self) -> RelatedPreloadState:
        return self._related_preload_gate.state

    def _current_character_sources_signature(self) -> tuple[object, ...]:
        return quest_character_source_signature(
            self.profile_path,
            self.client_index_path,
            connected_only=True,
        )

    def refresh_characters(self) -> None:
        signature = self._current_character_sources_signature()
        if signature == self._character_sources_signature and getattr(self, "characters", None):
            return
        EncyclopediaPage._refresh_characters_base(self)
        self._character_sources_signature = self._current_character_sources_signature()

    @staticmethod
    def _guide_progress_state(completed: int, total: int) -> str:
        if total and completed >= total:
            return "Terminé"
        if completed > 0:
            return "En cours"
        return "Non commencé"

    @classmethod
    def _build_guide_progress_snapshot(
        cls,
        guide_provider,
        character_key: str,
        quest_progress_path,
    ) -> dict[str, tuple[int, int, str]]:
        """Build Guide-home progress without materializing the Quest catalogue."""

        completed_quest_ids = QuestProgressService(
            quest_progress_path
        ).completed_quest_ids(character_key)
        result: dict[str, tuple[int, int, str]] = {}
        compact_quest_ids = getattr(guide_provider, "progress_quest_ids_for", None)

        for guide in guide_provider.load_all():
            if guide.id == GUIDE_SUCCESS_CATALOG_ID:
                # Building the manual route costs more than the Guide catalogue.
                # Its exact sheet progress is filled on the first explicit open,
                # never while the player is only waiting for the Guide home.
                result[guide.id] = (0, 0, "")
                continue

            raw_ids = (
                compact_quest_ids(guide.id)
                if callable(compact_quest_ids)
                else getattr(guide, "quest_ids", ())
            )
            quest_ids: list[int] = []
            seen: set[int] = set()
            for raw_id in raw_ids or ():
                try:
                    quest_id = int(raw_id)
                except (TypeError, ValueError):
                    continue
                if quest_id in seen:
                    continue
                seen.add(quest_id)
                quest_ids.append(quest_id)

            completed = sum(
                1 for quest_id in quest_ids if quest_id in completed_quest_ids
            )
            total = len(quest_ids)
            result[guide.id] = (
                completed,
                total,
                cls._guide_progress_state(completed, total),
            )
        return result

    def _build_quests_page_progressive(self) -> LazyQuestsPage:
        progressive_quests_page_type = _resolve_progressive_quests_page_type()
        lightweight_graph = self._quest_graph or QuestGraphService(
            self.quest_provider,
            eager=False,
        )
        page = progressive_quests_page_type(
            self.status_callback,
            catalog=self.quest_provider.get_catalog(),
            quest_provider=self.quest_provider,
            progress_path=self.quest_progress_path,
            profile_path=self.profile_path,
            client_index_path=self.client_index_path,
            owned_items=self._owned_items,
            owned_items_path=self._owned_items_path,
            guide_provider=self.service.guide_provider if self._guide_provider_supplied else None,
            achievement_provider=self.service.achievement_provider if self._achievement_provider_supplied else None,
            achievement_progress_service=self.achievement_progress_service,
            graph=lightweight_graph,
            navigate_callback=self.navigate_to_entity,
        )
        page.character_combo.setVisible(False)
        page.character_combo.setFixedWidth(0)
        self.quest_page = page
        return page

    def build_quests_page(self):
        # The public Encyclopedia shell may be created before any Doduda catalogue
        # exists. Never make the Qt constructor parse it synchronously.
        if getattr(self.quest_provider, "_catalog", None) is None:
            return EncyclopediaWarmupView(QUESTS_TAB)
        return self._build_quests_page_progressive()




    def _show_warmup(self, label: str) -> EncyclopediaWarmupView:
        index = self.tab_labels().index(label)
        current = self.tabs.widget(index)
        if isinstance(current, EncyclopediaWarmupView):
            self._warmup_views[label] = current
            return current
        view = EncyclopediaWarmupView(label)
        self._warmup_views[label] = view
        self.replace_tab_widget(label, view)
        return view

    def _publish_catalog_context(self, achievement_provider=None, guide_provider=None) -> None:
        callback = self._related_data_ready_callback
        if not callable(callback):
            return
        if achievement_provider is None:
            peek = getattr(self.service, "peek_achievement_provider", None)
            achievement_provider = peek() if callable(peek) else None
        if guide_provider is None:
            peek = getattr(self.service, "peek_guide_provider", None)
            guide_provider = peek() if callable(peek) else None
        callback(achievement_provider, guide_provider)
        self._catalog_context_published = True

    def request_quest_runtime(self) -> None:
        if self._runtime_released.is_set() or self.quest_page is not None:
            return
        if self._quest_load_started:
            # A user who returned before the worker finished still wants it.
            self._quest_load_abandoned = False
            return
        self._quest_load_abandoned = False
        self._quest_load_started = True
        provider = self.quest_provider
        results = self._quest_load_queue
        released = self._runtime_released

        def worker() -> None:
            with background_io_priority():
                try:
                    provider.get_catalog()
                    graph = QuestGraphService(provider, eager=False)
                    result: object = _QuestRuntimePayload(graph)
                except Exception as exc:
                    result = exc
                if not released.is_set():
                    results.put(result)

        try:
            _start_runtime_thread(self, worker, "DofusAtlasQuestIndex")
        except RuntimeError as exc:
            self._quest_load_started = False
            self.status_callback(f"Chargement Quêtes impossible : {exc}")
            return
        self._quest_load_timer.start()

    def _collect_quest_runtime(self) -> None:
        if self._runtime_released.is_set():
            return
        try:
            result = self._quest_load_queue.get_nowait()
        except Empty:
            return
        self._quest_load_timer.stop()
        self._quest_load_started = False
        if self._quest_load_abandoned:
            # Worker cannot be forcibly interrupted; discard only the stale
            # result, without mounting a heavy Quest widget off-screen.
            self._quest_load_abandoned = False
            return
        if isinstance(result, Exception):
            self.status_callback(f"Chargement Quêtes impossible : {result}")
            return
        if not isinstance(result, _QuestRuntimePayload):
            return

        self._quest_graph = result.graph
        if self.quest_page is None:
            page = self._build_quests_page_progressive()
            self.replace_tab_widget(QUESTS_TAB, page)
        if not self._catalog_context_published:
            self._publish_catalog_context(None, None)
        if self.current_tab_label() == QUESTS_TAB:
            self._activate_loaded_tab(QUESTS_TAB)

    def ensure_achievements_view(self) -> AchievementsView:
        achievements_view_type = _resolve_achievements_view_type()
        view = self.get_achievements_view()
        if isinstance(view, achievements_view_type):
            return view
        guide_provider = self.service.guide_provider if self._guide_provider_supplied else None
        view = achievements_view_type(
            self.status_callback,
            provider=self.service.achievement_provider,
            progress_service=self.achievement_progress_service,
            character_key=self.current_character_key,
            navigate_callback=self.navigate_to_entity,
            quest_provider=self.quest_provider,
            guide_provider=guide_provider,
            quest_graph=self._quest_graph,
            quest_progress_service=QuestProgressService(self.quest_progress_path),
            defer_runtime=not self._achievement_ready,
        )
        self.replace_tab_widget(ACHIEVEMENTS_TAB, view)
        return view




    def _activate_loaded_tab(self, label: str) -> None:
        widget = self.tabs.widget(self.tab_labels().index(label))
        if label == QUESTS_TAB and self.quest_page is not None:
            widget = self.quest_page
        elif label == GUIDES_TAB and self.guides_view is not None:
            widget = self.guides_view
        elif label == ACHIEVEMENTS_TAB:
            achievements_view = self.get_achievements_view()
            if achievements_view is not None:
                widget = achievements_view
        self._last_ready_tab_index = self.tab_labels().index(label)
        self.sync_tab_accent(label)
        self.sync_search_visibility()
        refresh = getattr(widget, "refresh_external_progress", None)
        if callable(refresh):
            refresh()
        self.sync_character_to_children()
        self.status_callback(f"Encyclopédie : {label}")

    def _on_tab_changed_indexed(self, index: int) -> None:
        if index < 0:
            return
        label = self.tabs.tabText(index)
        if self._initializing:
            self._last_ready_tab_index = index
            self.sync_tab_accent(label)
            self.sync_search_visibility()
            return

        if label == QUESTS_TAB:
            if self.quest_page is not None:
                self._activate_loaded_tab(QUESTS_TAB)
                return
            self._show_warmup(QUESTS_TAB)
            self._last_ready_tab_index = self.tab_labels().index(QUESTS_TAB)
            self.sync_tab_accent(QUESTS_TAB)
            self.sync_search_visibility()
            self.status_callback(f"Encyclopédie : {QUESTS_TAB}")
            self.request_quest_runtime()
            return

        self._on_tab_changed_base(index)

    def _sync_search_visibility_indexed(self) -> None:
        # Individual Quêtes, Succès and Sommaire searches remain untouched.
        self._sync_search_visibility_base()

    def _on_tab_changed_indexed_runtime(self, index: int) -> None:
        if index < 0:
            return
        label = self.tabs.tabText(index)
        if self._initializing:
            self._on_tab_changed_indexed(index)
            return

        if getattr(self, "_quest_load_started", False):
            # Let the worker finish safely, but never hydrate Quests after
            # its tab was abandoned. Returning before completion reuses it.
            self._quest_load_abandoned = label != QUESTS_TAB

        # A background Success/Guide load must never steal focus back after the
        # player explicitly switches to another Encyclopedia tab.
        if label != ACHIEVEMENTS_TAB and self._pending_lazy_tab == ACHIEVEMENTS_TAB:
            self._pending_lazy_tab = ""
            self._success_runtime_requested = False
        if (
            label != GUIDES_TAB
            and self._pending_lazy_tab == GUIDES_TAB
            and not self._pending_guide_id
            and self._pending_achievement_context_id is None
        ):
            self._pending_lazy_tab = ""
            self._full_guide_tab_requested = False

        if label == GUIDES_TAB:
            if self.guides_view is not None:
                self._activate_loaded_tab(GUIDES_TAB)
                return
            if self._related_ready:
                self._pending_lazy_tab = GUIDES_TAB
                self.open_pending_lazy_tab()
                return
            self._start_full_guide_runtime()
            return
        if label == ACHIEVEMENTS_TAB:
            if self._achievement_ready:
                self._pending_lazy_tab = ACHIEVEMENTS_TAB
                self.open_pending_lazy_tab()
                return
            self._start_full_achievement_runtime()
            return
        self._on_tab_changed_indexed(index)

    def _stabilize_header_geometry(self) -> None:
        root = self.layout()
        if root is None:
            return
        root.setSpacing(max(9, root.spacing()))
        first = root.itemAt(0)
        header = first.layout() if first is not None else None
        if header is not None:
            header.setContentsMargins(0, 0, 0, 3)

    def sync_search_visibility(self) -> None:
        """Kept for lazy-tab callers; no global Encyclopedia field exists."""
        return

    def _start_full_guide_runtime(self) -> None:
        """Keep one stable Guide widget while its data loads off the UI thread."""

        self._full_guide_tab_requested = True
        self._pending_lazy_tab = GUIDES_TAB
        self.ensure_guides_view()
        self._activate_loaded_tab(GUIDES_TAB)
        self.status_callback("Guide disponible · données en arrière-plan...")
        self.request_related_preload(GUIDES_TAB)

    def _start_full_achievement_runtime(self) -> None:
        """Keep one stable Successes widget while data loads off the UI thread."""

        self._pending_lazy_tab = ACHIEVEMENTS_TAB
        self.ensure_achievements_view()
        self._activate_loaded_tab(ACHIEVEMENTS_TAB)
        self.status_callback("Succès disponibles · données en arrière-plan...")
        self.request_achievement_runtime()

    def request_related_preload(self, target_tab: str = "") -> None:
        if self._runtime_released.is_set():
            return
        if target_tab:
            self._pending_lazy_tab = str(target_tab)
        if self._guide_runtime_ready:
            self.open_pending_lazy_tab()
            return
        if self._related_preload_started:
            return
        # If Successes are already reading the shared achievement source, let
        # that single reader finish first rather than competing on the same JSONs.
        if self._achievement_load_started and not self._achievement_ready:
            return
        retrying_after_failure = self._related_preload_gate.allow_retry()
        if not self._related_preload_gate.begin():
            return

        self._related_preload_started = True
        quest_provider = self.quest_provider
        guide_provider = self.service.guide_provider
        achievement_provider = self.service.achievement_provider
        character_key = str(self.current_character_key or "")
        quest_progress_path = self.quest_progress_path
        existing_graph = getattr(self, "_quest_graph", None)
        released = self._runtime_released
        page_ref = weakref.ref(self)
        build_progress = type(self)._build_guide_progress_snapshot

        def worker() -> None:
            with background_io_priority():
                try:
                    active_guide_provider = guide_provider
                    # IndexedGuideProvider resolves achievement link labels without
                    # forcing the rich AchievementProvider to materialize here.
                    guides = (
                        active_guide_provider.reload()
                        if retrying_after_failure
                        else active_guide_provider.load_all()
                    )
                    if not guides:
                        # A provider created while local data was absent may remain
                        # poisoned even after Git restores the catalogue. Retry from
                        # the canonical directory with a completely fresh instance.
                        recovered_provider = GuideProvider(
                            quest_provider=quest_provider,
                            achievement_provider=achievement_provider,
                            dofus_item_provider=getattr(
                                active_guide_provider,
                                "dofus_item_provider",
                                None,
                            ),
                            include_drafts=bool(
                                getattr(active_guide_provider, "include_drafts", False)
                            ),
                        )
                        recovered_guides = recovered_provider.reload()
                        if recovered_guides:
                            active_guide_provider = recovered_provider
                            guides = recovered_guides
                    if not guides:
                        catalog_path = Path(active_guide_provider.guides_dir) / "catalog.json"
                        errors = list(
                            getattr(active_guide_provider, "validation_errors", ()) or ()
                        )
                        detail = f" · {'; '.join(errors[:3])}" if errors else ""
                        raise RuntimeError(
                            f"Aucun guide chargé depuis {catalog_path}{detail}"
                        )
                    if released.is_set():
                        return
                    try:
                        progress = build_progress(
                            active_guide_provider,
                            character_key,
                            quest_progress_path,
                        )
                    except Exception:
                        LOGGER.exception("Guide progress snapshot failed; using empty fallback.")
                        progress = {}
                    result: object = _GuideStagePayload(
                        active_guide_provider,
                        existing_graph,
                        progress,
                        character_key,
                    )
                except Exception as exc:
                    LOGGER.exception("Chargement du runtime Guide impossible")
                    result = exc
                page = page_ref() if not released.is_set() else None
                if page is not None:
                    try:
                        page.guideRuntimeFinished.emit(result)
                    except RuntimeError:
                        LOGGER.debug(
                            "Guide runtime receiver deleted before worker completion.",
                            exc_info=True,
                        )

        try:
            _start_runtime_thread(self, worker, "DofusAtlasGuideStage")
        except Exception as exc:  # pragma: no cover - defensive runtime guard
            LOGGER.exception("Démarrage du worker Guide impossible")
            self._related_preload_started = False
            self._related_preload_gate.mark_failed()
            self.status_callback(f"Chargement Guide impossible : {exc}")

    def collect_related_preload(self, result: object) -> None:
        if self._runtime_released.is_set():
            return
        self._related_preload_started = False

        if isinstance(result, Exception):
            self._related_preload_gate.mark_failed()
            self.ensure_guides_view().show_runtime_error(str(result))
            self.status_callback(f"Chargement Guide impossible : {result}")
            self.sync_search_visibility()
            return
        if not isinstance(result, _GuideStagePayload):
            return

        self.service.guide_provider = result.guide_provider
        self._guide_provider_supplied = True
        self._quest_graph = result.graph
        self._guide_progress_by_guide = dict(result.progress_by_guide)
        self._guide_progress_character_key = result.character_key

        view = self.ensure_guides_view()
        try:
            # The worker may have replaced a provider whose catalogue was
            # unavailable. A pre-existing loading view must use that exact
            # recovered provider, not try the failed instance a second time.
            view.provider = result.guide_provider
            view.hydrate_runtime(
                graph=result.graph,
                initial_progress_by_guide=result.progress_by_guide,
                initial_progress_character_key=result.character_key,
            )
        except Exception as exc:
            LOGGER.exception("Hydratation de la vue Guide impossible")
            self._related_preload_gate.mark_failed()
            view.show_runtime_error(str(exc))
            self.status_callback(f"Chargement Guide impossible : {exc}")
            return
        self._guide_runtime_ready = True

        # AtlasWindow historically uses _related_ready as the Guide navigation
        # readiness flag. Keep that compatibility contract while _achievement_ready
        # remains the authoritative signal for the richer Success runtime.
        self._related_ready = True
        self._related_preload_gate.mark_ready()

        if self.quest_page is not None:
            self.quest_page.update_related_context(
                guide_provider=result.guide_provider,
                graph=result.graph,
            )

        achievements_view = self.get_achievements_view()
        if achievements_view is not None:
            achievements_view.guide_provider = result.guide_provider
            achievements_view.quest_graph = result.graph

        if self._achievement_ready:
            self._complete_related_context()

        # Guide catalogue is now fully usable. Rich Success data remains cold
        # until the user opens Successes, a guide detail, or an achievement link.
        self.open_pending_lazy_tab()

    def request_achievement_runtime(self) -> None:
        self._start_achievement_stage(open_success=True)

    def request_achievement_warmup(self) -> None:
        self._start_achievement_stage(open_success=False)

    def _start_achievement_stage(self, *, open_success: bool) -> None:
        if self._runtime_released.is_set():
            return
        if open_success:
            self._success_runtime_requested = True
            self._pending_lazy_tab = ACHIEVEMENTS_TAB
        if self._achievement_ready:
            self._complete_related_context()
            if open_success:
                self.open_pending_lazy_tab()
            return
        if self._achievement_load_started:
            return

        self._achievement_load_started = True
        quest_provider = self.quest_provider
        achievement_provider = self.service.achievement_provider
        existing_graph = getattr(self, "_quest_graph", None)
        character_key = str(self.current_character_key or "")
        achievement_progress_service = self.achievement_progress_service
        quest_progress_path = self.quest_progress_path
        # A direct Success deep link identifies the first detail before the
        # canonical stage worker starts. Prepare that one detail inside this
        # existing worker, avoiding a synchronous subprocess on the Qt click.
        pending_detail_id = (
            self._pending_achievement_id
            if open_success and isinstance(self._pending_achievement_id, int)
            and self._pending_achievement_id > 0 else None
        )
        guide_provider = (
            self.service.guide_provider if self._guide_runtime_ready else None
        )
        page_ref = weakref.ref(self)
        released = self._runtime_released

        def worker() -> None:
            with background_io_priority():
                try:
                    quest_provider.get_catalog()
                    load_runtime = getattr(achievement_provider, "load_runtime", None)
                    if callable(load_runtime):
                        load_runtime()
                    else:
                        catalogue_only = getattr(
                            achievement_provider, "load_catalogue_only", None,
                        )
                        if callable(catalogue_only):
                            catalogue_only()
                        else:
                            achievement_provider.load_all()
                    if released.is_set():
                        return
                    if pending_detail_id is not None:
                        try:
                            # Refuse an unrelated/non-retained link before an
                            # expensive cold source read. The provider is
                            # already loaded in this same canonical stage.
                            retained = getattr(achievement_provider, "is_retained", None)
                            if not callable(retained) or retained(pending_detail_id):
                                # A direct deep link explicitly needs the rich
                                # reward sources. Prepare them on this existing
                                # background stage, never on the Qt thread.
                                prepare = getattr(
                                    achievement_provider, "prepare_detail_sources", None
                                )
                                needs_index = getattr(
                                    achievement_provider, "detail_source_index_required", None
                                )
                                if (
                                    getattr(achievement_provider, "detail_sources_ready", True)
                                    is False and callable(prepare)
                                    and (not callable(needs_index) or needs_index())
                                ):
                                    prepare()
                                achievement_provider.get_detail_by_id(pending_detail_id)
                        except Exception:
                            # A missing/corrupt individual detail must not
                            # prevent the entire Success catalogue from opening.
                            LOGGER.exception(
                                "Préparation du détail Succès %s impossible",
                                pending_detail_id,
                            )
                    if released.is_set():
                        return
                    progress_synchronized = False
                    if is_character_key(character_key):
                        achievement_progress_service.sync_from_quest_progress(
                            character_key,
                            achievement_provider,
                            QuestProgressService(quest_progress_path),
                            guide_provider,
                        )
                        progress_synchronized = True
                    graph = existing_graph or QuestGraphService(
                        quest_provider,
                        achievement_provider=achievement_provider,
                        eager=False,
                    )
                    result: object = _AchievementStagePayload(
                        achievement_provider,
                        graph,
                        progress_synchronized,
                    )
                except Exception as exc:
                    LOGGER.exception("Chargement du runtime Succès impossible")
                    result = exc
                page = page_ref() if not released.is_set() else None
                if page is not None:
                    try:
                        page.achievementRuntimeFinished.emit(result)
                    except RuntimeError:
                        LOGGER.debug(
                            "Success runtime receiver deleted before worker completion.",
                            exc_info=True,
                        )

        try:
            _start_runtime_thread(self, worker, "DofusAtlasAchievementStage")
        except Exception as exc:  # pragma: no cover - defensive runtime guard
            self._achievement_load_started = False
            self.status_callback(f"Chargement Succès impossible : {exc}")
            return

    def _collect_achievement_runtime(self, result: object) -> None:
        if self._runtime_released.is_set():
            return
        self._achievement_load_started = False

        if isinstance(result, Exception):
            requested = self._success_runtime_requested
            self._success_runtime_requested = False
            if requested:
                self.ensure_achievements_view().show_runtime_error(str(result))
                self.status_callback(f"Chargement Succès impossible : {result}")
                self.sync_search_visibility()
            if self._full_guide_tab_requested and not self._guide_runtime_ready:
                self.request_related_preload("")
            return
        if not isinstance(result, _AchievementStagePayload):
            return

        self.service.achievement_provider = result.achievement_provider
        self._achievement_provider_supplied = True
        self._quest_graph = result.graph
        view = self.ensure_achievements_view()
        try:
            view.hydrate_runtime(
                result.graph,
                progress_synchronized=result.progress_synchronized,
            )
        except Exception as exc:
            LOGGER.exception("Hydratation de la vue Succès impossible")
            view.show_runtime_error(str(exc))
            self.status_callback(f"Chargement Succès impossible : {exc}")
            self._success_runtime_requested = False
            return
        self._achievement_ready = True
        # A quest-only graph may have been reused; promote the now-hot provider.
        self._quest_graph.achievement_provider = result.achievement_provider

        if self.quest_page is not None:
            self.quest_page.update_related_context(
                achievement_provider=result.achievement_provider,
                graph=result.graph,
            )

        if self._guide_runtime_ready:
            self._complete_related_context()
            view = self.guides_view
            apply_runtime = getattr(view, "apply_achievement_runtime", None)
            if callable(apply_runtime):
                apply_runtime()
        else:
            self._publish_catalog_context(result.achievement_provider, None)

        if self._full_guide_tab_requested and not self._guide_runtime_ready:
            # Build Guides after the already-running Success reader, but do not
            # overwrite whichever tab the user most recently requested.
            self.request_related_preload("")

        if self._pending_achievement_context_id is not None and self._guide_runtime_ready:
            self._pending_lazy_tab = GUIDES_TAB
            self.open_pending_lazy_tab()

        if self._success_runtime_requested:
            self._success_runtime_requested = False
            self._pending_lazy_tab = ACHIEVEMENTS_TAB
            self.open_pending_lazy_tab()

    def _complete_related_context(self) -> None:
        if not (self._guide_runtime_ready and self._achievement_ready):
            return
        self._related_ready = True
        self._related_preload_gate.mark_ready()
        graph = self._quest_graph
        if graph is None:
            return
        graph.guide_provider = self.service.guide_provider
        graph.achievement_provider = self.service.achievement_provider

        if self.quest_page is not None:
            self.quest_page.update_related_context(
                guide_provider=self.service.guide_provider,
                achievement_provider=self.service.achievement_provider,
                graph=graph,
            )
        achievements_view = self.get_achievements_view()
        if achievements_view is not None:
            achievements_view.guide_provider = self.service.guide_provider
            achievements_view.quest_graph = graph
            detail = getattr(achievements_view, "quest_detail_view", None)
            update = getattr(detail, "update_related_context", None)
            if callable(update):
                update(
                    guide_provider=self.service.guide_provider,
                    achievement_provider=self.service.achievement_provider,
                    graph=graph,
                )
        self._publish_catalog_context(
            self.service.achievement_provider,
            self.service.guide_provider,
        )

    def ensure_guides_view(self):
        guide_catalog_type = _resolve_guide_catalog_view_type()
        if self.guides_view is None:
            self.guides_view = guide_catalog_type(
                self.status_callback,
                provider=self.service.guide_provider,
                achievement_provider=self.service.achievement_provider,
                quest_provider=self.quest_provider,
                quest_progress_path=self.quest_progress_path,
                character_key=self.current_character_key,
                graph=self._quest_graph,
                initial_progress_by_guide=self._guide_progress_by_guide,
                initial_progress_character_key=self._guide_progress_character_key,
                imported_source_catalog_provider=self._imported_source_catalog_provider,
                imported_source_ids=self._imported_source_services.keys() | self._imported_source_factories.keys(),
                guide_progress_service=self.guide_progress_service,
                defer_runtime=True,
            )
            self.guides_view.guideRequested.connect(self.navigate_to_guide)
            self.replace_tab_widget(GUIDES_TAB, self.guides_view)
        return self.guides_view

    def ensure_full_guides_view(self):
        guides_view_type = _resolve_guides_view_type()
        current = self.guides_view
        if isinstance(current, guides_view_type):
            return current

        search_text = str(getattr(current, "search_text", "") or "")
        release_source = getattr(current, "release_source_runtime", None)
        if callable(release_source):
            release_source()
        view = guides_view_type(
            self.status_callback,
            provider=self.service.guide_provider,
            quest_provider=self.service.quest_provider,
            achievement_provider=self.service.achievement_provider,
            achievement_progress_service=self.achievement_progress_service,
            guide_progress_service=self.guide_progress_service,
            quest_progress_path=self.quest_progress_path,
            navigate_callback=self.navigate_to_entity,
            launch_travel_callback=self._launch_travel_callback,
            imported_source_services=self._imported_source_services,
            imported_source_factories=self._imported_source_factories,
            imported_source_authorizer=self._imported_source_authorizer,
            imported_source_catalog_provider=self._imported_source_catalog_provider,
            character_key=self.current_character_key,
            graph=self._quest_graph,
            initial_progress_by_guide=self._guide_progress_by_guide,
            initial_progress_character_key=self._guide_progress_character_key,
            defer_runtime=not self._guide_runtime_ready,
        )
        view.achievementRuntimeRequested.connect(self.request_achievement_warmup)
        view.catalogRequested.connect(self._restore_guides_catalog_home)
        view._catalog_external_owner = True
        self.guides_view = view
        self.replace_tab_widget(GUIDES_TAB, view)

        if self._guide_runtime_ready and not bool(getattr(view, "_runtime_ready", False)):
            view.hydrate_runtime(
                graph=self._quest_graph,
                initial_progress_by_guide=self._guide_progress_by_guide,
                initial_progress_character_key=self._guide_progress_character_key,
            )
        if search_text:
            view.set_search_text(search_text)
        if self._achievement_ready:
            apply_runtime = getattr(view, "apply_achievement_runtime", None)
            if callable(apply_runtime):
                apply_runtime()
        return view

    def _restore_guides_catalog_home(self) -> None:
        """Show the single approved catalogue even after opening a rich guide.

        The rich detail widget is disposable: rebuilding it only on another
        explicit guide selection keeps the home path memory-bounded.
        """
        previous = self.guides_view
        if previous is None or isinstance(previous, _resolve_guide_catalog_view_type()):
            return
        search_text = str(getattr(previous, "search_text", "") or "")
        release_source = getattr(previous, "release_source_runtime", None)
        if callable(release_source):
            release_source()
        self.guides_view = None
        catalog = self.ensure_guides_view()
        # Returning from an already-hydrated rich Guide must not expose a
        # perpetual "Chargement des guides…" catalog while the separate
        # background-ready flag is still false in an isolated/runtime scene.
        if (self._guide_runtime_ready or getattr(previous, "_runtime_ready", False)) and not getattr(catalog, "_runtime_ready", False):
            catalog.hydrate_runtime(
                graph=self._quest_graph,
                initial_progress_by_guide=self._guide_progress_by_guide,
                initial_progress_character_key=self._guide_progress_character_key,
            )
        if search_text:
            catalog.set_search_text(search_text)
        self.sync_search_visibility()
        self.status_callback("Guides : bibliothèque des parcours")

    def open_pending_lazy_tab(self) -> None:
        label = str(self._pending_lazy_tab or "")
        if not label or label not in self.tab_labels():
            return
        if label == GUIDES_TAB and not self._guide_runtime_ready:
            return
        if label == ACHIEVEMENTS_TAB and not self._achievement_ready:
            return
        if label == QUESTS_TAB and self.quest_page is None:
            return

        self._pending_lazy_tab = ""
        if label == GUIDES_TAB:
            from app.modules.encyclopedia.views.guide_catalog_view import OPTIMIZED_GUIDE_IDS

            guide_id = self._pending_guide_id
            source_requested = guide_id.startswith("source_guide:")
            needs_detail = guide_id in OPTIMIZED_GUIDE_IDS or source_requested or (
                self._pending_achievement_context_id is not None
                and self._achievement_ready
            )
            view = (
                self.ensure_full_guides_view()
                if needs_detail
                else self.ensure_guides_view()
            )
            if guide_id:
                self._pending_guide_id = ""
                if guide_id in OPTIMIZED_GUIDE_IDS or source_requested:
                    if not view.select_guide(guide_id) and source_requested:
                        self._restore_guides_catalog_home()
                        view = self.ensure_guides_view()
                else:
                    if not isinstance(view, _resolve_guide_catalog_view_type()):
                        self._restore_guides_catalog_home()
                        view = self.ensure_guides_view()
                    view.show_pending_guide(guide_id)
            if (
                self._pending_achievement_context_id is not None
                and self._achievement_ready
            ):
                achievement_id = self._pending_achievement_context_id
                self._pending_achievement_context_id = None
                view.open_achievement_context(achievement_id)
        elif label == ACHIEVEMENTS_TAB:
            view = self.ensure_achievements_view()
            if self._pending_achievement_id is not None:
                achievement_id = self._pending_achievement_id
                self._pending_achievement_id = None
                view.show_achievement(achievement_id)
        elif label != QUESTS_TAB:
            self.ensure_tab_loaded(label)

        self.tabs.setCurrentIndex(self.tab_labels().index(label))
        self._last_ready_tab_index = self.tabs.currentIndex()
        self.sync_tab_accent(label)
        self.sync_search_visibility()
        self.sync_character_to_children()
        self.status_callback(f"Encyclopédie : {label}")

    def on_tab_changed(self, index: int) -> None:
        self._on_tab_changed_indexed_runtime(index)

    def navigate_to_guide(self, guide_id: str) -> bool:
        guide_id = str(guide_id or "").strip()
        if not guide_id:
            return False
        if guide_id.startswith("source_guide:") and (
            guide_id not in self._imported_source_services
            and guide_id not in self._imported_source_factories
        ):
            return False
        self._pending_guide_id = guide_id
        self._pending_lazy_tab = GUIDES_TAB
        self.tabs.setCurrentIndex(self.tab_labels().index(GUIDES_TAB))
        if self._guide_runtime_ready:
            self.open_pending_lazy_tab()
        else:
            self._start_full_guide_runtime()
        return True

    def navigate_to_achievement_tab(self, achievement_id: int) -> bool:
        self._pending_achievement_id = int(achievement_id)
        self._pending_lazy_tab = ACHIEVEMENTS_TAB
        self.tabs.setCurrentIndex(self.tab_labels().index(ACHIEVEMENTS_TAB))
        if self._achievement_ready:
            self.open_pending_lazy_tab()
        else:
            self._start_full_achievement_runtime()
        return True

    def navigate_to_achievement_context(self, achievement_id: int) -> bool:
        self._pending_achievement_context_id = int(achievement_id)
        self._pending_lazy_tab = GUIDES_TAB
        self.tabs.setCurrentIndex(self.tab_labels().index(GUIDES_TAB))
        if not self._guide_runtime_ready:
            self._start_full_guide_runtime()
        else:
            self.open_pending_lazy_tab()
        if not self._achievement_ready:
            self.request_achievement_warmup()
        return True

"""Guides tab: catalogue, guide overview and quest detail."""
from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING, ClassVar
from pathlib import Path
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QScrollArea,
    QStackedWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)
from app.constants import CLIENT_INDEX_JSON, PROFILE_FILE, QUEST_PROGRESS_FILE
from app.ui.guide_glyphs import atlas_icon
from app.modules.encyclopedia.models import Guide
from app.modules.encyclopedia.providers import AchievementProvider, GuideProvider, QuestProvider
from app.modules.encyclopedia.services import (
    ACHIEVEMENT_PROGRESS_FILE,
    GUIDE_PROGRESS_FILE,
    AchievementProgressService,
    GuideProgressCalculator,
    GuideProgressService,
    LinkService,
    QuestGraphService,
    QuestProgressService,
)
from app.modules.encyclopedia.widgets.dashboard import FixedColumnSplitter
from app.modules.encyclopedia.widgets.guide_card import (
    GuideListModel,
)
from app.core.text import normalize_key as normalize_text
from app.ui.components import (
    AtlasBreadcrumb, AtlasButton, AtlasPanelToggle, AtlasGuideReadingHeader, configure_unity_tool_button,
    configure_unity_scroll_area,
    set_unity_widget_property,
)
from app.ui.unity_palette import (
    UNITY_MODULE_GEOMETRY_PX,
)
from app.modules.encyclopedia.views.guide_detail_widgets import (
    clear_layout,
)
from app.modules.encyclopedia.views.guide_image_widgets import (
    _guide_pixmap,
    _single_shot,
)
from app.modules.encyclopedia.views.guide_titles import (
    GUIDE_ULTIME_LEGACY_ID,
    _display_guide_level_text,
)


if TYPE_CHECKING:
    from app.modules.encyclopedia.services.guide_ultime_manual_runtime_service import (
        GuideUltimeManualRuntimeService,
    )
    from app.modules.encyclopedia.views.shared_manual_guide_view import SharedGuideManualView
from app.modules.encyclopedia.views.guides_home_section import GuidesHomeMixin
from app.modules.encyclopedia.views.guides_steps_section import GuidesStepsMixin
from app.modules.encyclopedia.views.guides_info_section import GuidesInfoMixin
from app.modules.encyclopedia.views.guides_progress_section import GuidesProgressMixin

Navigator = Callable[..., bool]
GUIDE_STEPS_OPEN_WIDTH = UNITY_MODULE_GEOMETRY_PX["guide_cards"]["guide_steps_open_width"]
GUIDE_STEPS_COLLAPSED_WIDTH = 44


class GuidesView(
    GuidesHomeMixin,
    GuidesStepsMixin,
    GuidesInfoMixin,
    GuidesProgressMixin,
    QWidget,
):
    """Catalogue Guides, vue guide et vue quête dans l'onglet Guides."""

    # EncyclopediaPage owns the lightweight catalogue. Its navigation binds
    # both signals before the rich view is shown; missing signals previously
    # crashed the first optimized-card click on the full Guide transition.
    catalogRequested = Signal()
    achievementRuntimeRequested = Signal()

    CATALOG = "CATALOG"
    GUIDE_OVERVIEW: ClassVar[str] = "GUIDE_OVERVIEW"
    QUEST_DETAIL: ClassVar[str] = "QUEST_DETAIL"
    _compact_guide_ultime_runtime = False

    def __init__(
        self,
        status_callback,
        parent: QWidget | None = None,
        provider: GuideProvider | None = None,
        quest_provider: QuestProvider | None = None,
        achievement_provider: AchievementProvider | None = None,
        achievement_progress_service: AchievementProgressService | None = None,
        guide_progress_service: GuideProgressService | None = None,
        quest_progress_path: Path = QUEST_PROGRESS_FILE,
        achievement_progress_path: Path = ACHIEVEMENT_PROGRESS_FILE,
        guide_progress_path: Path = GUIDE_PROGRESS_FILE,
        profile_path: Path | None = None,
        client_index_path: Path | None = None,
        navigate_callback: Navigator | None = None,
        character_key: str = "",
        graph: QuestGraphService | None = None,
        initial_progress_by_guide: dict[str, tuple[int, int, str]] | None = None,
        initial_progress_character_key: str = "",
        defer_runtime: bool = False,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("GuidesView")
        self._catalog_external_owner = False

        self.guide_ultime_service: GuideUltimeManualRuntimeService | None = None
        self.guide_ultime_view: SharedGuideManualView | None = None
        self._external_progress_signature: tuple[object, ...] | None = None
        self._home_render_signature: tuple[object, ...] | None = None
        self._home_progress_cache_signature: tuple[object, ...] | None = None
        self._home_progress_cache: dict[str, tuple[int, int, str]] = {}

        self.status_callback = status_callback
        self.quest_provider = quest_provider or QuestProvider()
        self.achievement_provider = achievement_provider or AchievementProvider(quest_provider=self.quest_provider)
        self.provider = provider or GuideProvider(
            quest_provider=self.quest_provider,
            achievement_provider=self.achievement_provider,
        )
        self.quest_progress_path = quest_progress_path
        self.achievement_progress_service = achievement_progress_service or AchievementProgressService(achievement_progress_path)
        self.guide_progress_service = guide_progress_service or GuideProgressService(guide_progress_path)
        self.quest_progress_service = QuestProgressService(quest_progress_path)
        self.link_service = LinkService(navigate_callback)
        from app.services.guide_participant_service import GuideParticipantService

        self.guide_participant_service = GuideParticipantService(
            profile_path=profile_path or PROFILE_FILE,
            client_index_path=client_index_path or CLIENT_INDEX_JSON,
        )
        self.current_character_key = character_key or ""
        self._continuous_route_panel = None
        self._continuous_selected_character_keys: tuple[str, ...] | None = None
        self._continuous_profile_path = profile_path
        self._continuous_client_index_path = client_index_path
        self.quest_progress = self.quest_progress_service.progress
        self.quest_catalog = None
        self.progress_calculator = None
        self.graph = graph
        self._runtime_ready = False

        self.search_text = ""
        self.guides: list[Guide] = []
        self.visible_guides: list[Guide] = []
        self.result_model = GuideListModel(self)
        self.home_dofus_model = GuideListModel(self)
        self.current_guide_id: str | None = None
        self.current_quest_id: int | None = None
        self.state = self.CATALOG
        self.expanded_chapters: dict[str, set[str]] = {}
        self.guide_scroll_positions: dict[str, int] = {}
        self.right_panel_scroll_positions: dict[str, int] = {}
        self._right_panel_rendered_guide_id = ""
        self.quest_nav_scroll_positions: dict[str, int] = {}
        self.current_series_by_guide: dict[str, str] = {}
        self.guide_prerequisites_expanded: dict[str, bool] = {}
        self.series_step_limits: dict[tuple[str, str], int] = {}
        self._selected_series_rewards_truncated = False
        self.steps_collapsed = False
        self._initial_progress_by_guide = dict(initial_progress_by_guide or {})
        self._initial_progress_character_key = initial_progress_character_key or ""

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self.stack = QStackedWidget()
        self.stack.setObjectName("GuidesStack")
        root.addWidget(self.stack, 1)

        self.home_page = self.build_home_page()
        self.detail_page = None
        self.stack.addWidget(self.home_page)
        self.stack.setCurrentWidget(self.home_page)

        if defer_runtime:
            self._show_runtime_loading()
            self.status_callback("Guides : chargement des données en arrière-plan...")
        else:
            self.hydrate_runtime(
                graph=graph,
                initial_progress_by_guide=initial_progress_by_guide,
                initial_progress_character_key=initial_progress_character_key,
            )

    def _show_runtime_loading(self) -> None:
        self.home_list.setVisible(False)
        self.home_dofus_list.setVisible(False)
        self.home_empty.setText("Chargement des guides…")
        self.home_empty.setVisible(True)

    def show_runtime_error(self, message: str) -> None:
        self.home_list.setVisible(False)
        self.home_dofus_list.setVisible(False)
        self.home_empty.setText(str(message or "Chargement des guides impossible."))
        self.home_empty.setVisible(True)

    def hydrate_runtime(
        self,
        *,
        graph: QuestGraphService | None = None,
        initial_progress_by_guide: dict[str, tuple[int, int, str]] | None = None,
        initial_progress_character_key: str = "",
    ) -> bool:
        """Attach preloaded Guide data to this existing widget exactly once."""

        if self._runtime_ready:
            return True
        guides = self.provider.load_all()
        if not guides:
            raise RuntimeError("Aucun guide chargé depuis catalog.json")
        if graph is not None:
            self.graph = graph
        self.guides = list(guides)
        self.visible_guides = list(guides)
        if initial_progress_by_guide is not None:
            self._initial_progress_by_guide = dict(initial_progress_by_guide)
        if initial_progress_character_key:
            self._initial_progress_character_key = str(initial_progress_character_key)
        self._sync_achievement_progress()
        self._runtime_ready = True
        self.refresh_home()
        self._external_progress_signature = self._current_external_progress_signature()
        self.status_callback(f"{len(self.guides)} guide(s) chargés.")
        return True

    def _ensure_progress_runtime(self) -> None:
        """Materialize Quest data only when Guide progress really needs it."""

        if self.quest_catalog is None:
            self.quest_catalog = self.quest_provider.get_catalog()
        if self.progress_calculator is None:
            self.progress_calculator = GuideProgressCalculator(
                self.quest_progress_service,
                self.guide_progress_service,
                self.achievement_progress_service,
                self.quest_catalog.by_id,
            )

    def _ensure_detail_runtime(self) -> None:
        """Keep the Guide catalogue light; hydrate detail dependencies on demand."""

        self._ensure_progress_runtime()
        if self.graph is None:
            self.graph = QuestGraphService(
                self.quest_provider,
                self.provider,
                self.achievement_provider,
                eager=False,
            )

    def _ensure_detail_page(self) -> QWidget:
        """Build the rich three-column Guide detail only on first navigation."""

        if self.detail_page is None:
            self._ensure_detail_runtime()
            self.detail_page = self.build_detail_page()
            self.stack.addWidget(self.detail_page)
        return self.detail_page

    def build_detail_page(self) -> QWidget:
        from app.modules.encyclopedia.widgets.quest_detail_view import QuestDetailView

        page = QWidget()
        page.setObjectName("GuidesDetailPage")
        root = QVBoxLayout(page)
        root.setContentsMargins(8, 8, 8, 8)
        root.setSpacing(6)

        self.detail_header = AtlasGuideReadingHeader("", overview=True)
        header_layout = self.detail_header.title_row
        self.detail_header_image = self.detail_header.guide_icon_label
        self.detail_header_title = self.detail_header.guide_title_label
        self.detail_header_meta = self.detail_header.meta_label
        self.detail_header_progress = self.detail_header.global_progress_label
        self.detail_header_done_button = configure_unity_tool_button(
            QToolButton(), object_name="GuideHeaderDoneButton",
            pointing=True, focus_policy=Qt.NoFocus,
        )
        self.detail_header_done_button.clicked.connect(self.toggle_current_quest_completed)
        header_layout.addWidget(self.detail_header_done_button, 0, Qt.AlignRight | Qt.AlignVCenter)
        # The classical detail's right column can be collapsed without
        # touching the locked left-column splitter handle.
        self._right_panel_collapsed = False
        self._right_panel_saved_width = 230
        self._right_panel_scroll_position = 0
        self.right_panel_toggle = AtlasPanelToggle()
        self.right_panel_toggle.clicked.connect(self._toggle_right_panel)
        header_layout.addWidget(self.right_panel_toggle, 0, Qt.AlignRight | Qt.AlignVCenter)
        self.breadcrumb = AtlasBreadcrumb()
        self.breadcrumb_layout = self.breadcrumb.row
        root.addWidget(self.breadcrumb)
        root.addWidget(self.detail_header)

        self.splitter = FixedColumnSplitter(Qt.Horizontal)
        self.splitter.setObjectName("GuideDetailSplitter")
        self.detail_stack = QStackedWidget()
        self.detail_stack.setObjectName("GuideDetailContentStack")
        self.detail_stack.addWidget(self.splitter)
        root.addWidget(self.detail_stack, 1)

        self.left_panel, self.left_scroll, self.left_layout = self._build_column("GuideLeftPanel")
        self.center_panel, self.center_scroll, self.center_layout = self._build_column("GuideCenterPanel")
        self.right_panel, self.right_scroll, self.right_layout = self._build_column("GuideRightPanel")

        self.left_panel.setMinimumWidth(GUIDE_STEPS_OPEN_WIDTH)
        self.left_panel.setMaximumWidth(GUIDE_STEPS_OPEN_WIDTH)
        self.right_panel.setMinimumWidth(0 if self._right_panel_collapsed else 220)
        self.center_panel.setMinimumWidth(260)

        self.splitter.addWidget(self.left_panel)
        self.splitter.addWidget(self.center_panel)
        self.splitter.addWidget(self.right_panel)
        self.quest_detail_view = QuestDetailView(
            self.quest_provider,
            self.graph,
            self.quest_progress_service,
            achievement_provider=self.achievement_provider,
            guide_provider=self.provider,
            character_key=self.current_character_key,
            open_quest=self.open_quest_from_guide,
            open_prerequisite=self.open_prerequisite_from_guide,
            navigate_entity=self.link_service.navigate_to_entity,
        )
        self.quest_detail_view.questProgressChanged.connect(self.on_shared_quest_progress_changed)
        self.detail_stack.addWidget(self.quest_detail_view)
        self.splitter.setStretchFactor(0, 0)
        self.splitter.setStretchFactor(1, 50)
        self.splitter.setStretchFactor(2, 30)
        self.splitter.setSizes([GUIDE_STEPS_OPEN_WIDTH, 350, 230])
        _single_shot(self, 0, self._lock_steps_splitter_handle)
        return page

    def _lock_steps_splitter_handle(self) -> None:
        handle_getter = getattr(
            self.splitter,
            "handle",
            None,
        )

        if not callable(handle_getter):
            return

        handle = handle_getter(1)

        if handle is None:
            return

        handle.setEnabled(False)
        handle.setCursor(Qt.ArrowCursor)

    def _build_column(self, object_name: str) -> tuple[QFrame, QScrollArea, QVBoxLayout]:
        panel = QFrame()
        panel.setObjectName(object_name)
        root = QVBoxLayout(panel)
        root.setContentsMargins(8, 8, 8, 8)
        root.setSpacing(6)

        scroll = configure_unity_scroll_area(
            QScrollArea(), borderless=True, vertical_policy=Qt.ScrollBarAsNeeded,
        )
        scroll.setObjectName(f"{object_name}Scroll")

        content = QWidget()
        content.setObjectName(f"{object_name}Content")
        layout = QVBoxLayout(content)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        scroll.setWidget(content)
        root.addWidget(scroll, 1)
        return panel, scroll, layout

    def set_search_text(self, text: str) -> None:
        text = text or ""
        if text == self.search_text:
            return
        self.search_text = text
        if not self._runtime_ready:
            return
        self.refresh_home()
        if self.state != self.CATALOG:
            self.show_home()

    def _set_character_key_standard(self, character_key: str) -> None:
        character_key = character_key or ""
        if character_key == self.current_character_key:
            return
        self.current_character_key = character_key
        if not self._runtime_ready:
            return
        self.quest_progress = self.quest_progress_service.reload()
        self._sync_achievement_progress()
        self.refresh_home()
        if self.current_guide_id and self.current_quest_id is not None:
            self.show_quest_detail(self.current_quest_id, preserve_scroll=True)
        elif self.current_guide_id:
            self.show_guide_overview(self.current_guide_id, preserve_scroll=True)

    def _select_guide_standard(self, guide_id: str) -> bool:
        guide = self.provider.get_by_id(str(guide_id))
        if guide is None:
            self.status_callback("Guide introuvable.")
            return False
        self._remember_right_panel_scroll()
        self.current_guide_id = guide.id
        self.current_quest_id = None
        self._ensure_chapters_initialized(guide)
        self.show_guide_overview(guide.id, preserve_scroll=True)
        self.status_callback(f"Guide : {guide.title}")
        return True

    def _show_guide_overview_standard(self, guide_id: str, preserve_scroll: bool = False) -> None:
        guide = self.provider.get_by_id(str(guide_id))
        if guide is None:
            return
        self._remember_right_panel_scroll()
        self._ensure_detail_page()
        previous_position = self.guide_scroll_positions.get(guide.id, 0) if preserve_scroll else 0
        right_position = self.right_panel_scroll_positions.get(guide.id, 0)
        self.current_guide_id = guide.id
        self.current_quest_id = None
        self.state = self.GUIDE_OVERVIEW
        self._ensure_selected_series(guide)
        self._ensure_chapters_initialized(guide)
        self._configure_detail_layout(guide, False)
        self._right_panel_rendered_guide_id = (
            "" if guide.raw.get("replacement_status") == "TRUSTED_SOURCE_STEPS" else guide.id
        )
        self._render_breadcrumb(guide)
        if guide.raw.get("replacement_status") == "TRUSTED_SOURCE_STEPS":
            self._render_continuous_source_guide(guide)
            self.stack.setCurrentWidget(self.detail_page)
            return
        self.detail_header.setVisible(True)
        self._render_header(guide)
        self._continuous_route_panel = None
        if self._guide_uses_steps_column(guide):
            self._populate_guide_left(guide)
        else:
            clear_layout(self.left_layout)
        self._populate_series_quests(guide)
        self._populate_guide_info(guide)
        self.stack.setCurrentWidget(self.detail_page)
        _single_shot(
            self,
            0,
            lambda value=previous_position: self.center_scroll.verticalScrollBar().setValue(value),
        )
        for delay in (0, 50):
            _single_shot(
                self, delay,
                lambda value=right_position: self.right_scroll.verticalScrollBar().setValue(value),
            )

    def _render_continuous_source_guide(self, guide: Guide) -> None:
        """Render verified source steps without mixing in legacy quest series."""
        from app.modules.encyclopedia.views.guide_continuous_route_panel import (
            ContinuousGuideRoutePanel,
        )
        from app.modules.encyclopedia.services.guide_continuous_navigation import (
            known_guide_participants,
        )

        clear_layout(self.left_layout)
        clear_layout(self.center_layout)
        clear_layout(self.right_layout)
        self.left_panel.setVisible(False)
        self.right_panel.setVisible(False)
        self.right_panel_toggle.setVisible(False)
        self.center_panel.setVisible(True)
        self.center_panel.setMinimumWidth(340)
        self.splitter.setStretchFactor(1, 1)
        self.splitter.setSizes([0, 700, 0])
        keys = self._continuous_selected_character_keys
        if keys is None:
            keys = self.guide_participant_service.selected_keys()
        characters = self.guide_participant_service.available_characters()
        keys = known_guide_participants(keys, characters)
        panel = ContinuousGuideRoutePanel(
            guide.raw,
            self.guide_progress_service,
            keys,
            available_characters=characters,
            guide_title=guide.title, image_path=guide.image_path,
        )
        panel.selectedCharactersChanged.connect(self._remember_continuous_characters)
        self.center_layout.addWidget(panel)
        self._continuous_route_panel = panel
        # The source reader now owns the real shared title and progress header.
        # Keep the breadcrumb, not a second copy of the guide title above it.
        self.detail_header.hide()
        self.detail_header_progress.setVisible(False)
        self.detail_header_done_button.setVisible(False)

    def _remember_continuous_characters(
        self, character_keys: tuple[str, ...],
    ) -> None:
        selected = self.guide_participant_service.save_selected_keys(character_keys)
        self._continuous_selected_character_keys = tuple(selected)

    def show_quest_detail(self, quest_id: int, preserve_scroll: bool = False) -> bool:
        guide = self.current_guide()
        if guide is None:
            return False
        quest = self.quest_catalog.by_id.get(int(quest_id))
        step = self.step_for_quest(guide, int(quest_id))
        if quest is None or step is None:
            self.status_callback("Quête introuvable dans ce guide.")
            return False
        # A playable route opens its own reader: the three-column page may not
        # exist yet when a link asks for one of its quests.
        self._ensure_detail_page()
        if self.state == self.GUIDE_OVERVIEW:
            self.guide_scroll_positions[guide.id] = self.center_scroll.verticalScrollBar().value()
            self._remember_right_panel_scroll()
        elif self.state == self.QUEST_DETAIL:
            self.quest_nav_scroll_positions[guide.id] = self.left_scroll.verticalScrollBar().value()
        previous_left = self.quest_nav_scroll_positions.get(guide.id, 0) if preserve_scroll else self.left_scroll.verticalScrollBar().value()
        self.current_quest_id = quest.id
        self.state = self.QUEST_DETAIL
        series_ref = self._series_ref_for_quest(guide, quest.id)
        if series_ref is not None:
            self.current_series_by_guide[guide.id] = series_ref[2].id
            self.expanded_chapters[guide.id] = {series_ref[1].id}
        else:
            self._ensure_chapters_initialized(guide)
        self._configure_detail_layout(guide, True)
        self._render_header(guide)
        self.detail_header.setVisible(True)
        self._render_breadcrumb(guide, quest.name)
        from app.modules.encyclopedia.widgets.quest_detail_view import QuestViewContext

        self.quest_detail_view.set_character_key(self.current_character_key)
        self.quest_detail_view.show_quest(
            int(quest.id),
            QuestViewContext(
                host="guide",
                guide_id=guide.id,
                guide_title=guide.title,
            ),
        )
        self.stack.setCurrentWidget(self.detail_page)
        _single_shot(
            self,
            0,
            lambda value=previous_left: self.left_scroll.verticalScrollBar().setValue(value),
        )
        self.status_callback(f"Quête : {quest.name}")
        return True

    def open_quest_from_guide(
        self,
        quest_id: int,
    ) -> bool:
        return self.show_quest_detail(
            int(quest_id)
        )

    def open_prerequisite_from_guide(self, quest_id: int) -> bool:
        guide = self.current_guide()
        if guide is not None and self.link_service.navigate_to_entity(
            "quest",
            int(quest_id),
            source="guide_prerequisite",
            guide_id=guide.id,
            guide_title=guide.title,
            from_quest_id=self.current_quest_id,
        ):
            return True
        return self.show_quest_detail(int(quest_id))

    def current_guide(self) -> Guide | None:
        return self.provider.get_by_id(self.current_guide_id) if self.current_guide_id else None

    def open_achievement_context(self, achievement_id: int) -> bool:
        guides = self.provider.get_guides_for_entity("achievement", int(achievement_id))
        if not guides:
            return False
        guide = sorted(
            guides,
            key=lambda item: (
                0 if item.category == "dofus" else 1 if item.category == "alignements" else 2,
                item.order,
                normalize_text(item.title),
            ),
        )[0]
        return self.select_guide(guide.id)

    def _set_classic_splitter_sizes(self, left_width: int, center_min_width: int) -> None:
        """Keep the saved right width in pixels, including after guide navigation."""
        right_width = 0 if self._right_panel_collapsed else max(
            220, self._right_panel_saved_width
        )
        total_width = max(
            self.splitter.width(),
            sum(self.splitter.sizes()),
            left_width + center_min_width + right_width,
        )
        self.splitter.setSizes([
            left_width,
            max(center_min_width, total_width - left_width - right_width),
            right_width,
        ])

    def _configure_detail_layout(self, guide: Guide, quest_detail: bool) -> None:
        if quest_detail:
            # This toggle controls the classical splitter, not the Quest widget.
            self.right_panel_toggle.setVisible(False)
            self.detail_stack.setCurrentWidget(self.quest_detail_view)
            return
        self.detail_stack.setCurrentWidget(self.splitter)
        self.center_panel.setVisible(True)
        self.right_panel_toggle.setVisible(True)
        self.right_panel.setVisible(not self._right_panel_collapsed)
        show_steps = self._guide_uses_steps_column(guide) and not quest_detail
        self.left_panel.setVisible(show_steps)
        if not show_steps:
            self.splitter.setStretchFactor(0, 0)
            self.splitter.setStretchFactor(1, 70)
            self.splitter.setStretchFactor(2, 0)
            self.left_panel.setMinimumWidth(0)
            self.left_panel.setMaximumWidth(0)
            self.center_panel.setMinimumWidth(340)
            self.right_panel.setMinimumWidth(0 if self._right_panel_collapsed else 220)
            self._set_classic_splitter_sizes(0, 340)
            return
        self.left_panel.setVisible(True)
        self.center_panel.setMinimumWidth(260)
        self.right_panel.setMinimumWidth(0 if self._right_panel_collapsed else 220)
        if self.steps_collapsed:
            self.left_panel.setMinimumWidth(GUIDE_STEPS_COLLAPSED_WIDTH)
            self.left_panel.setMaximumWidth(GUIDE_STEPS_COLLAPSED_WIDTH)
            self.splitter.setStretchFactor(0, 0)
            self.splitter.setStretchFactor(1, 62)
            self.splitter.setStretchFactor(2, 0)
            self._set_classic_splitter_sizes(GUIDE_STEPS_COLLAPSED_WIDTH, 260)
            return
        self.left_panel.setMinimumWidth(GUIDE_STEPS_OPEN_WIDTH)
        self.left_panel.setMaximumWidth(GUIDE_STEPS_OPEN_WIDTH)
        self.splitter.setStretchFactor(0, 0)
        self.splitter.setStretchFactor(1, 50)
        self.splitter.setStretchFactor(2, 0)
        self._set_classic_splitter_sizes(GUIDE_STEPS_OPEN_WIDTH, 260)

    @staticmethod
    def _guide_uses_steps_column(guide: Guide) -> bool:
        return guide.category != "dofus"

    def _render_header(self, guide: Guide, quest=None) -> None:
        title = quest.name if quest is not None else guide.title
        level = (
            ""
            if (
                quest is not None
                or guide.category == "aventure"
            )
            else _display_guide_level_text(guide)
        )
        self.detail_header.set_guide_title(title)
        self.detail_header_meta.setText(level)
        self.detail_header_meta.setVisible(bool(level))
        progress = self.progress_calculator.guide_progress(
            guide,
            self.current_character_key,
        )
        self.detail_header.set_overview_progress(
            progress.completed, progress.total, visible=quest is None,
        )
        self.detail_header_progress.setToolTip("Quêtes terminées / quêtes du guide")
        self.detail_header_done_button.setVisible(quest is not None)
        if quest is not None:
            done = self.quest_progress_service.is_quest_completed(self.current_character_key, int(quest.id)) or self.progress_calculator.quest_progress(quest, self.current_character_key).is_complete
            self.detail_header_done_button.setText("✓ Quête terminée" if done else "○ Marquer terminée")
            set_unity_widget_property(self.detail_header_done_button, "state", "done" if done else "todo")
        pixmap = None if quest is not None else _guide_pixmap(guide)
        if pixmap is not None and not pixmap.isNull():
            self.detail_header_image.setText("")
            extent = UNITY_MODULE_GEOMETRY_PX["guide_reading_header"]["overview_cover_artwork"]
            self.detail_header_image.setPixmap(pixmap.scaled(extent, extent, Qt.KeepAspectRatio, Qt.SmoothTransformation))
            self.detail_header_image.setVisible(True)
        else:
            self.detail_header_image.clear()
            self.detail_header_image.setVisible(quest is None)
            if quest is None:
                self.detail_header_image.setPixmap(atlas_icon("item").pixmap(30, 30))

    def toggle_current_quest_completed(self) -> None:
        if self.current_quest_id is None:
            return
        completed = self.quest_progress_service.is_quest_completed(self.current_character_key, int(self.current_quest_id))
        self.set_quest_completed(int(self.current_quest_id), not completed)

    def _render_breadcrumb(self, guide: Guide, quest_name: str = "") -> None:
        clear_layout(self.breadcrumb_layout)
        guide_home = AtlasButton("Guides", variant="guide_breadcrumb")
        guide_home.clicked.connect(self.show_home)
        self.breadcrumb_layout.addWidget(guide_home)
        self.breadcrumb.add_separator()

        if quest_name:
            guide_button = AtlasButton(guide.title, variant="guide_breadcrumb")
            guide_button.clicked.connect(lambda _checked=False, gid=guide.id: self.show_guide_overview(gid, preserve_scroll=True))
            self.breadcrumb_layout.addWidget(guide_button)
            self.breadcrumb.add_separator()
            self.breadcrumb.add_current(quest_name)
        else:
            self.breadcrumb.add_current(guide.title, emphasized=True)

    def _build_manual_route_reader(self, service) -> SharedGuideManualView:
        from app.modules.encyclopedia.views.shared_manual_guide_view import (
            SharedGuideManualView,
        )

        view = SharedGuideManualView(
            service,
            character_key=self.current_character_key,
            quest_provider=self.quest_provider,
            participant_service=self.guide_participant_service,
            has_sheet=self._has_sheet,
        )
        view.navigate_entity = self.link_service.navigate_to_entity
        return view

    def _has_sheet(self, kind: str, number: int) -> bool:
        """Whether Atlas can open it: a monster has no sheet yet."""
        if kind == "quest":
            return self.quest_provider.get_quest(number) is not None
        return kind == "achievement" and self.achievement_provider.is_retained(number)

    def ensure_guide_ultime_view(self) -> SharedGuideManualView | None:
        if self.guide_ultime_view is not None:
            return self.guide_ultime_view

        service = self.guide_ultime_service
        if service is None:
            from app.modules.encyclopedia.services.guide_ultime_manual_runtime_service import (
                GuideUltimeManualRuntimeService,
            )

            compact = self._compact_guide_ultime_runtime
            service = GuideUltimeManualRuntimeService(
                self.quest_progress_service,
                self.achievement_progress_service,
                self.guide_progress_service,
                quest_provider=self.quest_provider,
                autoload=False,
                cache_manual_bundle=not compact,
                compact_runtime=compact,
            )
            if not service.available:
                service.load()
            service.achievement_provider = self.achievement_provider
            # Compact readers resolve validation per sheet to keep the initial
            # opening from allocating a second copy of the whole route.
            service.auto_validation_contract = None
            if not compact:
                from app.modules.encyclopedia.services.guide_auto_validation_contract import (
                    build_route_auto_validation_contract,
                )

                service.auto_validation_contract = build_route_auto_validation_contract(
                    service.cards,
                    achievement_provider=self.achievement_provider,
                )
            self.guide_ultime_service = service

        if not service.available:
            return None

        view = self._build_manual_route_reader(service)
        view.questProgressChanged.connect(self._on_guide_ultime_quest_progress_changed)
        self.stack.addWidget(view)
        self.guide_ultime_view = view
        # Only the route counter changes while the catalogue is hidden.
        self._refresh_guide_ultime_home_labels()
        return view

    def select_guide(self, guide_id: str) -> bool:
        if str(guide_id) == GUIDE_ULTIME_LEGACY_ID:
            # guide_complet is only the legacy catalogue/navigation alias. The
            # manual service is authoritative and is built only when requested.
            view = self.ensure_guide_ultime_view()
            service = self.guide_ultime_service
            if view is None or service is None or not service.available:
                self.status_callback("Guide Ultime indisponible : route manuelle et fallback introuvables.")
                return False
            self.current_guide_id = GUIDE_ULTIME_LEGACY_ID
            self.current_quest_id = None
            self.state = self.GUIDE_OVERVIEW
            view.set_character_key(self.current_character_key)
            self.stack.setCurrentWidget(view)
            if getattr(service, "manual_manifest_active", False):
                count = len(getattr(service, "manual_chapters", ()) or ())
                self.status_callback(f"Guide Ultime — route manuelle canonique ({count} chapitres)")
            else:
                self.status_callback("Guide Ultime — fallback V5 généré")
            return True
        return self._select_guide_standard(guide_id)

    def show_guide_overview(self, guide_id: str, preserve_scroll: bool = False) -> None:
        if str(guide_id) == GUIDE_ULTIME_LEGACY_ID:
            self.select_guide(GUIDE_ULTIME_LEGACY_ID)
            return
        self._show_guide_overview_standard(guide_id, preserve_scroll=preserve_scroll)

    def set_character_key(self, character_key: str) -> None:
        previous = self.current_character_key
        self._set_character_key_standard(character_key)
        if self.guide_ultime_view is not None and self.current_character_key != previous:
            self.guide_ultime_view.set_character_key(self.current_character_key)
        self._mark_external_progress_refreshed()

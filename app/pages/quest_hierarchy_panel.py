"""Quest hierarchy navigation: category/series tree, collapse rail, breadcrumb.

Extracted from ``app/pages/_quests_page_impl.py`` (Atlas V4-21) without any
behaviour change. ``QuestsPage`` inherits this mixin; every method keeps its
name, so subclasses and callers are unaffected.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QSizePolicy,
    QToolButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.modules.encyclopedia.services import QuestHierarchyPath
from app.modules.encyclopedia.widgets.dashboard import (
    CollapsedColumnRail,
    EncyclopediaPanel,
    FixedColumnSplitter,
)
from app.quest_catalog import QuestRecord
from app.ui.components import AtlasButton, clear_unity_widget_layout, configure_unity_tool_button
from app.ui.unity_palette import UNITY_MODULE_GEOMETRY_PX, UNITY_SPACING_PX

if TYPE_CHECKING:
    from app.modules.encyclopedia.services import QuestProgressService
    from app.modules.encyclopedia.widgets.quest_detail_view import QuestDetailView
    from app.quest_catalog import QuestCatalog
    from app.ui.components import AtlasBreadcrumb


QUEST_GEOMETRY = UNITY_MODULE_GEOMETRY_PX["quests"]
QUEST_HIERARCHY_OPEN_WIDTH = QUEST_GEOMETRY["hierarchy_open_width"]
QUEST_HIERARCHY_COLLAPSED_WIDTH = QUEST_GEOMETRY["hierarchy_collapsed_width"]
HIERARCHY_KIND_ROLE = Qt.UserRole + 101
HIERARCHY_ID_ROLE = Qt.UserRole + 102


class QuestHierarchyMixin:
    """Hierarchy tree and breadcrumb of the Quests page (host: ``QuestsPage``)."""

    if TYPE_CHECKING:
        # State and services owned by the host page (typing only, no runtime effect).
        catalog: QuestCatalog
        hierarchy: Any
        quest_progress_service: QuestProgressService
        quest_detail_view: QuestDetailView | None
        current_character_key: str
        selected_quest_id: int | None
        breadcrumb: AtlasBreadcrumb
        breadcrumb_layout: QHBoxLayout
        category_items: dict[str, QTreeWidgetItem]
        series_items: dict[str, QTreeWidgetItem]
        quest_tree_items: dict[int, list[QTreeWidgetItem]]
        _loaded_category_names: set[str]
        _loaded_series_ids: set[str]

        def _bind_detail_view_aliases(self) -> None: ...

        def is_quest_done(self, quest_id: int) -> bool: ...

        def select_quest(self, quest_id: int, persist: bool = True, series_id: str = "") -> None: ...

    def _build_hierarchy_ui(self, root: QVBoxLayout) -> None:
        self.body_splitter = FixedColumnSplitter(Qt.Horizontal)
        self.body_splitter.setObjectName("QuestHierarchySplitter")
        self.hierarchy_panel = EncyclopediaPanel()
        self.hierarchy_panel.setObjectName("GuideLeftPanel")
        self.hierarchy_panel.setMinimumWidth(QUEST_HIERARCHY_OPEN_WIDTH)
        self.hierarchy_panel.setMaximumWidth(QUEST_HIERARCHY_OPEN_WIDTH)

        self.hierarchy_content = QWidget()
        self.hierarchy_content.setObjectName("GuideLeftPanelContent")
        hierarchy_content_layout = QVBoxLayout(self.hierarchy_content)
        hierarchy_content_layout.setContentsMargins(0, 0, 0, 0)
        hierarchy_content_layout.setSpacing(UNITY_SPACING_PX["sm"])
        hierarchy_header = QFrame()
        hierarchy_header.setObjectName("GuideStepsHeader")
        hierarchy_header_layout = QHBoxLayout(hierarchy_header)
        hierarchy_header_layout.setContentsMargins(0, 0, 0, UNITY_SPACING_PX["xxs"])
        hierarchy_header_layout.setSpacing(UNITY_SPACING_PX["sm"])
        hierarchy_title = QLabel("CATÉGORIES ET SUITES")
        hierarchy_title.setObjectName("GuideSectionTitle")
        hierarchy_header_layout.addWidget(hierarchy_title, 1)
        collapse_box = QUEST_GEOMETRY["collapse_button_box"]
        self.hierarchy_collapse_button = configure_unity_tool_button(
            QToolButton(), object_name="GuideStepsCollapseButton",
            text="\u2039", box=(collapse_box, collapse_box), focus_policy=Qt.NoFocus,
        )
        self.hierarchy_collapse_button.setToolTip("Réduire la colonne")
        self.hierarchy_collapse_button.clicked.connect(lambda: self.set_hierarchy_collapsed(True))
        hierarchy_header_layout.addWidget(self.hierarchy_collapse_button)
        hierarchy_content_layout.addWidget(hierarchy_header)

        self.hierarchy_tree = QTreeWidget()
        self.hierarchy_tree.setObjectName("QuestHierarchyTree")
        self.hierarchy_tree.setHeaderHidden(True)
        self.hierarchy_tree.setUniformRowHeights(True)
        self.hierarchy_tree.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.hierarchy_tree.itemClicked.connect(self.on_hierarchy_item_clicked)
        self.hierarchy_tree.itemExpanded.connect(self.on_hierarchy_item_expanded)
        hierarchy_content_layout.addWidget(self.hierarchy_tree, 1)
        self.hierarchy_panel.root.addWidget(self.hierarchy_content, 1)
        self.hierarchy_collapsed_rail = CollapsedColumnRail("Afficher les catégories et suites")
        self.hierarchy_collapsed_rail.expandedRequested.connect(lambda: self.set_hierarchy_collapsed(False))
        self.hierarchy_collapsed_rail.setVisible(False)
        self.hierarchy_panel.root.addWidget(self.hierarchy_collapsed_rail, 1)
        self.body_splitter.addWidget(self.hierarchy_panel)
        if self.quest_detail_view is not None:
            self.body_splitter.addWidget(self.quest_detail_view)
        else:
            placeholder = QFrame()
            placeholder.setObjectName("QuestDetailDeferred")
            placeholder.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
            placeholder_layout = QVBoxLayout(placeholder)
            inset = QUEST_GEOMETRY["deferred_detail_padding"]
            placeholder_layout.setContentsMargins(inset, inset, inset, inset)
            hint = QLabel("Sélectionnez une quête pour afficher sa fiche.")
            hint.setObjectName("MutedLabel")
            hint.setAlignment(Qt.AlignCenter)
            placeholder_layout.addStretch(1)
            placeholder_layout.addWidget(hint)
            placeholder_layout.addStretch(1)
            self._quest_detail_placeholder = placeholder
            self.body_splitter.addWidget(placeholder)
        self.body_splitter.setStretchFactor(0, 0)
        self.body_splitter.setStretchFactor(1, 1)
        self.body_splitter.setSizes([QUEST_HIERARCHY_OPEN_WIDTH, QUEST_GEOMETRY["detail_initial_width"]])
        root.addWidget(self.body_splitter, 1)
        self._bind_detail_view_aliases()

    def set_hierarchy_collapsed(self, collapsed: bool) -> None:
        collapsed = bool(collapsed)
        if self.hierarchy_collapsed == collapsed:
            return
        self.hierarchy_collapsed = collapsed
        self.hierarchy_content.setVisible(not collapsed)
        self.hierarchy_collapsed_rail.setVisible(collapsed)
        width = QUEST_HIERARCHY_COLLAPSED_WIDTH if collapsed else QUEST_HIERARCHY_OPEN_WIDTH
        self.hierarchy_panel.setMinimumWidth(width)
        self.hierarchy_panel.setMaximumWidth(width)
        available = max(1, sum(self.body_splitter.sizes()) - width)
        self.body_splitter.setSizes([width, available])

    @staticmethod
    def _hierarchy_placeholder() -> QTreeWidgetItem:
        item = QTreeWidgetItem([""])
        item.setData(0, HIERARCHY_KIND_ROLE, "placeholder")
        item.setFlags(Qt.NoItemFlags)
        return item

    def _hierarchy_category(self, name: str):
        return next(
            (category for category in self.hierarchy.categories if category.name == name),
            None,
        )

    def ensure_category_series_loaded(self, category_name: str) -> QTreeWidgetItem | None:
        item = self.category_items.get(str(category_name))
        if item is not None:
            self._materialize_hierarchy_category(item)
        return item

    def ensure_series_quests_loaded(self, series_id: str) -> QTreeWidgetItem | None:
        series_id = str(series_id)
        item = self.series_items.get(series_id)
        if item is None:
            category = next((category for category in self.hierarchy.categories
                             if any(series.id == series_id for series in category.series)), None)
            if category is not None:
                self.ensure_category_series_loaded(category.name)
                item = self.series_items.get(series_id)
        if item is not None:
            self._materialize_hierarchy_series(item)
        return item

    def _materialize_hierarchy_category(self, item: QTreeWidgetItem) -> None:
        name = str(item.data(0, HIERARCHY_ID_ROLE) or "")
        if not name or name in self._loaded_category_names:
            return
        category = self._hierarchy_category(name)
        if category is None:
            return

        item.takeChildren()
        for series in category.series:
            series_item = QTreeWidgetItem([series.name])
            series_item.setData(0, HIERARCHY_KIND_ROLE, "series")
            series_item.setData(0, HIERARCHY_ID_ROLE, series.id)
            series_item.setToolTip(0, f"{len(series.quest_ids)} quêtes")
            if series.quest_ids:
                series_item.addChild(self._hierarchy_placeholder())
            item.addChild(series_item)
            self.series_items[series.id] = series_item
        self._loaded_category_names.add(name)

    def _materialize_hierarchy_series(self, item: QTreeWidgetItem) -> None:
        series_id = str(item.data(0, HIERARCHY_ID_ROLE) or "")
        if not series_id or series_id in self._loaded_series_ids:
            return
        series = self.hierarchy.series_by_id.get(series_id)
        if series is None:
            return

        item.takeChildren()
        completed_quest_ids = self._hierarchy_completed_quest_ids
        for quest_id in series.quest_ids:
            quest = self.catalog.by_id.get(int(quest_id))
            if quest is None:
                continue
            quest_item = QTreeWidgetItem(
                [self.hierarchy_quest_label(quest, completed_quest_ids)]
            )
            quest_item.setData(0, HIERARCHY_KIND_ROLE, "quest")
            quest_item.setData(0, HIERARCHY_ID_ROLE, int(quest.id))
            quest_item.setToolTip(0, quest.name)
            item.addChild(quest_item)
            self.quest_tree_items.setdefault(int(quest.id), []).append(quest_item)
        self._loaded_series_ids.add(series_id)

    def on_hierarchy_item_expanded(self, item: QTreeWidgetItem) -> None:
        kind = str(item.data(0, HIERARCHY_KIND_ROLE) or "")
        if kind == "category":
            self._materialize_hierarchy_category(item)
        elif kind == "series":
            self._materialize_hierarchy_series(item)

    def rebuild_hierarchy(self) -> None:
        selected_id = self.selected_quest_id
        preferred_series = self.active_series_id
        completed_quest_ids = (
            self.quest_progress_service.completed_quest_ids(self.current_character_key)
            if self.current_character_key
            else set()
        )
        self._hierarchy_completed_quest_ids = frozenset(
            int(value) for value in completed_quest_ids
        )
        if self._rendered_hierarchy is self.hierarchy and self.hierarchy_tree.topLevelItemCount():
            for quest_id, items in self.quest_tree_items.items():
                quest = self.catalog.by_id.get(quest_id)
                if quest is not None:
                    label = self.hierarchy_quest_label(quest, self._hierarchy_completed_quest_ids)
                    for item in items:
                        if item.text(0) != label:
                            item.setText(0, label)
            if selected_id is not None:
                self.sync_hierarchy_selection(selected_id, preferred_series)
            self.render_breadcrumb()
            return
        previous_blocked = self.hierarchy_tree.blockSignals(True)
        previous_updates = self.hierarchy_tree.updatesEnabled()
        self.hierarchy_tree.setUpdatesEnabled(False)
        try:
            self.hierarchy_tree.clear()
            self.category_items.clear()
            self.series_items.clear()
            self.quest_tree_items.clear()
            self._loaded_category_names.clear()
            self._loaded_series_ids.clear()
            for category in self.hierarchy.categories:
                category_item = QTreeWidgetItem([category.name])
                category_item.setData(0, HIERARCHY_KIND_ROLE, "category")
                category_item.setData(0, HIERARCHY_ID_ROLE, category.name)
                category_item.setToolTip(0, f"{len(category.series)} suites")
                if category.series:
                    category_item.addChild(self._hierarchy_placeholder())
                self.hierarchy_tree.addTopLevelItem(category_item)
                self.category_items[category.name] = category_item
            self._rendered_hierarchy = self.hierarchy
        finally:
            self.hierarchy_tree.blockSignals(previous_blocked)
            self.hierarchy_tree.setUpdatesEnabled(previous_updates)
        if selected_id is not None:
            self.sync_hierarchy_selection(selected_id, preferred_series)
        self.render_breadcrumb()

    def hierarchy_quest_label(
        self,
        quest: QuestRecord,
        completed_quest_ids: set[int] | frozenset[int] | None = None,
    ) -> str:
        if completed_quest_ids is None:
            completed = bool(self.current_character_key and self.is_quest_done(int(quest.id)))
        else:
            completed = int(quest.id) in completed_quest_ids
        marker = "✓ " if completed else ""
        return f"{marker}{quest.name}"

    def on_hierarchy_item_clicked(self, item: QTreeWidgetItem, _column: int) -> None:
        if item.data(0, HIERARCHY_KIND_ROLE) != "quest":
            return
        quest_id = item.data(0, HIERARCHY_ID_ROLE)
        parent = item.parent()
        series_id = str(parent.data(0, HIERARCHY_ID_ROLE) or "") if parent is not None else ""
        self.select_quest(int(quest_id), series_id=series_id)

    def sync_hierarchy_selection(self, quest_id: int, preferred_series_id: str = "") -> QuestHierarchyPath | None:
        path = self.hierarchy.path_for(int(quest_id), preferred_series_id)
        if path is None:
            self.active_series_id = ""
            return None

        self.active_series_id = path.series.id
        category_item = self.category_items.get(path.category.name)
        if category_item is None:
            return path
        self._materialize_hierarchy_category(category_item)

        series_item = self.series_items.get(path.series.id)
        if series_item is None:
            return path
        self._materialize_hierarchy_series(series_item)

        category_item.setExpanded(True)
        series_item.setExpanded(True)
        quest_item = next(
            (
                item
                for item in self.quest_tree_items.get(int(quest_id), ())
                if item.parent() is series_item
            ),
            None,
        )
        if quest_item is not None:
            previous_blocked = self.hierarchy_tree.blockSignals(True)
            try:
                self.hierarchy_tree.setCurrentItem(quest_item)
                self.hierarchy_tree.scrollToItem(quest_item)
            finally:
                self.hierarchy_tree.blockSignals(previous_blocked)
        return path

    def render_breadcrumb(self) -> None:
        clear_unity_widget_layout(self.breadcrumb_layout)
        home = AtlasButton("Quêtes", variant="guide_breadcrumb")
        home.clicked.connect(lambda _checked=False: self.hierarchy_tree.setFocus())
        self.breadcrumb_layout.addWidget(home)
        if self.selected_quest_id is None:
            self.breadcrumb_layout.addStretch(1)
            return
        path = self.hierarchy.path_for(self.selected_quest_id, self.active_series_id)
        quest = self.catalog.by_id.get(int(self.selected_quest_id))
        if path is None or quest is None:
            self.breadcrumb_layout.addStretch(1)
            return
        self.breadcrumb.add_separator()
        category_button = AtlasButton(path.category.name, variant="guide_breadcrumb")
        category_button.setMaximumWidth(QUEST_GEOMETRY["category_button_max_width"])
        category_button.setToolTip(path.category.name)
        category_button.clicked.connect(
            lambda _checked=False, name=path.category.name: self.focus_hierarchy_category(name)
        )
        self.breadcrumb_layout.addWidget(category_button)
        self.breadcrumb.add_separator()
        series_button = AtlasButton(path.series.name, variant="guide_breadcrumb")
        series_button.setMaximumWidth(QUEST_GEOMETRY["series_button_max_width"])
        series_button.setToolTip(path.series.name)
        series_button.clicked.connect(
            lambda _checked=False, series_id=path.series.id: self.focus_hierarchy_series(series_id)
        )
        self.breadcrumb_layout.addWidget(series_button)
        self.breadcrumb.add_separator()
        current = self.breadcrumb.add_current(quest.name)
        current.setToolTip(quest.name)
        current.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)

    def focus_hierarchy_category(self, category_name: str) -> None:
        item = self.category_items.get(str(category_name))
        if item is not None:
            item.setExpanded(True)
            self.hierarchy_tree.setCurrentItem(item)
            self.hierarchy_tree.scrollToItem(item)
            self.hierarchy_tree.setFocus()

    def focus_hierarchy_series(self, series_id: str) -> None:
        item = self.ensure_series_quests_loaded(series_id)
        if item is not None:
            item.parent().setExpanded(True)
            item.setExpanded(True)
            self.hierarchy_tree.setCurrentItem(item)
            self.hierarchy_tree.scrollToItem(item)
            self.hierarchy_tree.setFocus()

from __future__ import annotations


from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtGui import QIcon, QKeySequence, QShortcut
from app.ui.unity_skin import apply_unity_panel_shadow, sprite_icon_path
from app.ui.unity_palette import UNITY_MODULE_GEOMETRY_PX, UNITY_SPACING_PX
from app.ui.components import (
    AtlasButton, AtlasGuidePreparationPanel, AtlasGuideReadingHeader, configure_unity_scroll_area,
)

GUIDE_CATALOG_GEOMETRY = UNITY_MODULE_GEOMETRY_PX["guide_catalog"]
from PySide6.QtWidgets import (
    QAbstractItemView, QFrame, QHBoxLayout, QLabel, QListView, QListWidgetItem,
    QScrollArea, QStackedWidget, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)
from app.modules.encyclopedia.views.guide_featured_home import (
    FEATURED, FeaturedGuideCard, FeaturedPair,
)
from app.modules.encyclopedia.views.guide_library_sources import (
    ATLAS_EQUIVALENTS, CATEGORIES, displayable_listings, load_ganymede_listings,
)

from app.modules.encyclopedia.services.guide_catalog_hints import (
    catalog_route_map_count_hint,
)
from app.modules.encyclopedia.services.quest_progress_service import QuestProgressService
from app.modules.encyclopedia.widgets.guide_card import (
    GUIDE_ID_ROLE,
    GuideCardDelegate,
    GuideHomeColumns,
    GuideListModel,
)

GUIDE_SUCCESS_CATALOG_ID = "guide_complet"
GUIDE_ULTIME_TITLE = "Guide Ultime"
CATALOG_MANUAL_GUIDE_IDS = frozenset({"dofus_sylvestre"})
OPTIMIZED_GUIDE_IDS = frozenset(guide_id for guide_id, _title in FEATURED)



class GuideCatalogView(QWidget):
    """Small Guide catalogue surface; rich Guide UI is imported on selection only."""

    guideRequested = Signal(str)
    achievementRuntimeRequested = Signal()

    CATALOG = "catalog"
    QUEST_DETAIL = "quest_detail"

    def __init__(
        self,
        status_callback,
        *,
        provider,
        quest_progress_path,
        character_key: str = "",
        initial_progress_by_guide: dict[str, tuple[int, int, str]] | None = None,
        initial_progress_character_key: str = "",
        graph=None,
        achievement_provider=None,
        quest_provider=None,
        defer_runtime: bool = False,
        imported_source_catalog_provider=None,
        imported_source_ids=(),
        guide_progress_service=None,
        **_kwargs,
    ) -> None:
        super().__init__()
        self.setObjectName("GuidesView")
        self.status_callback = status_callback
        self.provider = provider
        self.quest_progress_path = quest_progress_path
        self.current_character_key = str(character_key or "")
        self.current_guide_id: str | None = None
        self.current_quest_id: int | None = None
        self.state = self.CATALOG
        self.graph = graph
        self.achievement_provider = achievement_provider
        self.quest_provider = quest_provider
        self._runtime_ready = False
        self._grid_sync_queued = False
        self._pending_guide_container: QWidget | None = None
        self.search_text = ""
        self.guides = []
        self.visible_guides = []
        self._imported_source_catalog_provider = imported_source_catalog_provider
        self._imported_source_ids = frozenset(imported_source_ids)
        self._source_catalog_guides = ()
        self._guide_progress_service = guide_progress_service
        self.ganymede_listings = ()
        self._ganymede_by_id = {}
        self._ganymede_shell = None
        # One labeled UI pilot, never a playable replacement for Atlas Cawotte.
        self._cawotte_pilot_item: QTreeWidgetItem | None = None
        self.library_category = "dofus"
        self._initial_progress_by_guide = dict(initial_progress_by_guide or {})
        self._initial_progress_character_key = str(initial_progress_character_key or "")

        # Outer scrolling is only for genuinely small windows; each catalogue
        # view keeps its own scrolling for large inventories.
        shell = QVBoxLayout(self)
        shell.setContentsMargins(0, 0, 0, 0)
        shell.setSpacing(0)
        self.home_scroll = configure_unity_scroll_area(
            QScrollArea(self), borderless=True,
        )
        content = QWidget(self.home_scroll)
        content.setObjectName("GuidesHomeContent")
        root = QVBoxLayout(content)
        inset = UNITY_SPACING_PX["md"]
        root.setContentsMargins(inset, inset, inset, inset)
        root.setSpacing(inset)
        self.home_scroll.setWidget(content)
        # One lazy metadata-only container for all 95 indexed source IDs.
        # It cannot dispatch a playable guide or allocate 95 Qt pages at Home.
        self.pages = QStackedWidget(self)
        self.pages.addWidget(self.home_scroll)
        shell.addWidget(self.pages, 1)

        def heading(text: str) -> QLabel:
            label = QLabel(text)
            label.setObjectName("GuideLibrarySectionTitle")
            return label

        # Exactly two highlighted guides; alignments remain in the browsable library.
        self.featured_cards = {
            guide_id: FeaturedGuideCard(guide_id, title, self.select_guide, self)
            for guide_id, title in FEATURED
        }
        # The agreed home is a single two-column workspace, not a full-width
        # featured banner followed by a second, disconnected catalogue.
        # Optimized routes and Alignements stay on the left; Dofus on the right.
        self.library_left = QWidget(self)
        self.library_left.setObjectName("GuideLibraryLeft")
        left_layout = QVBoxLayout(self.library_left)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.setSpacing(UNITY_SPACING_PX["sm"])
        left_layout.addWidget(heading("GUIDES OPTIMISÉS"))
        self.optimized_pair = FeaturedPair(
            (self.featured_cards["guide_complet"],
             self.featured_cards["dofus_sylvestre"]), self.library_left
        )
        left_layout.addWidget(self.optimized_pair)
        left_layout.addWidget(heading("EXPLORER LES GUIDES"))

        # Preserve the legacy model roles for integrations and external progress.
        self.result_model = GuideListModel(self)
        self.home_dofus_model = GuideListModel(self)
        self.home_list = QListView(self)
        self.home_list.setModel(self.result_model)
        self.home_list.setVisible(False)

        self.home_dofus_list = QListView(self)
        self.home_dofus_list.setObjectName("GuidesHomeDofusGrid")
        self.home_dofus_list.setModel(self.home_dofus_model)
        self.home_dofus_list.setItemDelegate(GuideCardDelegate(self.home_dofus_list))
        self.home_dofus_list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.home_dofus_list.setMouseTracking(True)
        self.home_dofus_list.setViewMode(QListView.IconMode)
        self.home_dofus_list.setFlow(QListView.LeftToRight)
        self.home_dofus_list.setWrapping(True)
        self.home_dofus_list.setResizeMode(QListView.Adjust)
        self.home_dofus_list.setGridSize(QSize(220, 96))
        # A double-click emits both clicked and activated in Qt. Wiring both
        # directly causes duplicate guide navigation (and redundant loading).
        # Mouse uses clicked; focused keyboard users get Return/Numpad Enter.
        self.home_dofus_list.clicked.connect(self._on_clicked)
        self._grid_open_shortcuts = []
        for key in (Qt.Key_Return, Qt.Key_Enter):
            shortcut = QShortcut(QKeySequence(key), self.home_dofus_list)
            shortcut.setContext(Qt.WidgetShortcut)
            shortcut.activated.connect(self._activate_selected_card)
            self._grid_open_shortcuts.append(shortcut)

        # Tree nodes are stable across refreshes: expansion is user-controlled.
        self.library_categories = QTreeWidget(self)
        self.library_categories.setObjectName("GuideLibraryCategories")
        self.library_categories.setHeaderHidden(True)
        self.library_categories.setIndentation(14)
        self.library_categories.setMinimumWidth(0)
        self.library_categories.setUniformRowHeights(True)
        # Pixel scrolling ends at the final visible row, rather than exposing
        # an extra whole item of blank viewport at the bottom of dense menus.
        self.library_categories.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.library_categories.setMaximumHeight(GUIDE_CATALOG_GEOMETRY["category_tree_max_height"])
        self._category_nodes = {}
        # Dofus is the default, selectable category; events come last.
        # Featured optimized routes stay in their own permanent left column.
        for category_key, text in sorted(
            CATEGORIES, key=lambda entry: (
                entry[0] != "dofus", entry[0] == "events",
            ),
        ):
            if category_key == "optimized":
                continue
            node = QTreeWidgetItem((text,))
            node.setData(0, Qt.UserRole, category_key)
            art = sprite_icon_path("guide")
            if art:
                node.setIcon(0, QIcon(str(art)))
            self.library_categories.addTopLevelItem(node)
            self._category_nodes[category_key] = node
        self.library_categories.setCurrentItem(self._category_nodes["dofus"])
        self.library_categories.currentItemChanged.connect(self._on_category_changed)
        self.library_categories.itemClicked.connect(self._toggle_library_category)
        self.library_categories.itemActivated.connect(self._activate_library_item)
        # Keep the compact menu only as tall as its visible rows. Expanded
        # categories can still scroll inside the 250px Unity panel.
        self.library_categories.itemExpanded.connect(self._on_library_category_expanded)
        self.library_categories.itemCollapsed.connect(self._sync_library_tree_height)
        apply_unity_panel_shadow(self.library_categories)
        left_layout.addWidget(self.library_categories, 0)
        self._sync_library_tree_height()
        left_layout.addStretch(1)

        self.library_right = QWidget(self)
        self.library_right.setObjectName("GuideLibraryResults")
        result_layout = QVBoxLayout(self.library_right)
        result_layout.setContentsMargins(0, 0, 0, 0)
        result_layout.setSpacing(UNITY_SPACING_PX["sm"])
        self.library_results_title = heading("DOFUS")
        result_layout.addWidget(self.library_results_title)

        result_layout.addWidget(self.home_dofus_list, 1)
        self.home_empty = QLabel("Aucun parcours disponible dans cette catégorie.")
        self.home_empty.setObjectName("GuidesHomeEmptyText")
        self.home_empty.setAlignment(Qt.AlignCenter)
        self.home_empty.setVisible(False)
        result_layout.addWidget(self.home_empty, 1)

        self.home_columns = GuideHomeColumns(
            self.library_left, self.library_right, self
        )
        root.addWidget(self.home_columns, 1)

        if defer_runtime:
            self._show_runtime_loading()
        else:
            self.hydrate_runtime(
                graph=graph,
                initial_progress_by_guide=initial_progress_by_guide,
                initial_progress_character_key=initial_progress_character_key,
            )

    def _show_runtime_loading(self) -> None:
        self.home_dofus_list.setVisible(False)
        self.home_empty.setText("Chargement des guides…")
        self.home_empty.setWordWrap(False)
        self.home_empty.setVisible(True)

    def show_runtime_error(self, message: str) -> None:
        self.home_dofus_list.setVisible(False)
        self.home_empty.setText(str(message or "Chargement des guides impossible."))
        self.home_empty.setWordWrap(True)
        self.home_empty.setVisible(True)

    def hydrate_runtime(
        self,
        *,
        graph=None,
        initial_progress_by_guide: dict[str, tuple[int, int, str]] | None = None,
        initial_progress_character_key: str = "",
    ) -> bool:
        if self._runtime_ready:
            return True
        guides = self.provider.load_all()
        if not guides:
            raise RuntimeError("Aucun guide chargé depuis catalog.json")
        self.graph = graph
        self.guides = list(guides)
        # Metadata are deliberately not playable Atlas guides.
        try:
            self.ganymede_listings = load_ganymede_listings()
            self._ganymede_by_id = {row.source_id: row for row in self.ganymede_listings}
        except (OSError, ValueError, KeyError, TypeError) as exc:
            self.ganymede_listings = ()
            self._ganymede_by_id = {}
            self.status_callback(f"Inventaire Ganymède indisponible : {exc}")
        if initial_progress_by_guide is not None:
            self._initial_progress_by_guide = dict(initial_progress_by_guide)
        if initial_progress_character_key:
            self._initial_progress_character_key = str(initial_progress_character_key)
        self._runtime_ready = True
        try:
            self._populate_library_tree()
            self.refresh_home()
        except Exception:
            # refresh_home needs the ready flag while building the catalogue,
            # but a partial render is not a successful hydration. Keep retry
            # available so the next worker result can actually rebuild it.
            self._runtime_ready = False
            raise
        self.status_callback(f"{len(self.guides)} guide(s) chargés.")
        return True

    def _on_clicked(self, index) -> None:
        guide_id = index.data(GUIDE_ID_ROLE)
        if guide_id:
            self.select_guide(str(guide_id))

    def _activate_selected_card(self) -> None:
        """Open the actual selected model item, without duplicate mouse signals."""
        index = self.home_dofus_list.currentIndex()
        if index.isValid():
            self._on_clicked(index)

    def select_guide(self, guide_id: str) -> bool:
        guide_id = str(guide_id or "")
        if not guide_id:
            return False
        if guide_id.startswith("source_guide:"):
            self.refresh_home()
            if not any(guide.id == guide_id for guide in self._source_catalog_guides):
                return False
        elif not any(str(getattr(guide, "id", "")) == guide_id for guide in self.guides):
            return False
        self.current_guide_id = guide_id
        self.pages.setCurrentWidget(self.home_scroll)
        self.guideRequested.emit(guide_id)
        return True

    def show_pending_guide(self, guide_id: str) -> None:
        guide = next((guide for guide in self.guides if guide.id == guide_id), None)
        if guide is None:
            return
        self._close_pending_guide()
        self.current_guide_id = guide_id
        panel = QWidget(self)
        panel.setObjectName("GuidePendingContainer")
        body = QVBoxLayout(panel)
        inset = UNITY_SPACING_PX["md"]
        body.setContentsMargins(inset, inset, inset, inset)
        body.setSpacing(inset)
        back = AtlasButton("Retour aux guides")
        back.clicked.connect(self._close_pending_guide)
        body.addWidget(back, 0, Qt.AlignLeft)
        header = AtlasGuideReadingHeader(
            guide.title, image_path=guide.image_path, category=guide.category,
        )
        header.participants_button.hide()
        preparation = AtlasGuidePreparationPanel(())
        preparation.category_filter.hide()
        preparation_empty = QLabel("La préparation sera affichée ici.")
        preparation_empty.setObjectName("GuidePreparationEmpty")
        preparation_empty.setWordWrap(True)
        preparation.rows_layout.addWidget(preparation_empty)
        preparation.rows_layout.addStretch(1)
        header.attach_preparation(preparation)
        summary_empty = QListWidgetItem("Le sommaire sera affiché ici.")
        summary_empty.setFlags(Qt.NoItemFlags)
        header.summary_panel.addItem(summary_empty)
        header.global_details_button.setChecked(True)
        body.addWidget(header)
        pending = QLabel("Suivi des quêtes · En attente du parcours Ganymède")
        pending.setObjectName("GuidesHomeEmptyText")
        pending.setWordWrap(True)
        body.addWidget(pending)
        body.addStretch(1)
        self._pending_guide_container = panel
        self.home_scroll.hide()
        self.layout().addWidget(panel, 1)
        back.setFocus()

    def release_source_runtime(self) -> None:
        """Evict the read-only source payload before the catalogue is disposed."""
        shell = self._ganymede_shell
        if shell is not None:
            listing = shell._listing
            if listing is not None:
                shell.set_listing(listing, artwork=shell.guide_icon_label.pixmap())

    def _close_pending_guide(self) -> None:
        panel = self._pending_guide_container
        if panel is not None:
            self._pending_guide_container = None
            self.current_guide_id = None
            self.layout().removeWidget(panel)
            panel.hide()
            panel.deleteLater()
            self.home_scroll.show()

    def set_search_text(self, text: str) -> None:
        """Retain the programmatic navigation contract without a search widget."""
        text = str(text or "")
        if text == self.search_text:
            return
        self.search_text = text
        if self._runtime_ready:
            self.refresh_home()

    def set_character_key(self, character_key: str) -> None:
        character_key = str(character_key or "")
        if character_key == self.current_character_key:
            return
        self.current_character_key = character_key
        self._initial_progress_by_guide = {}
        self._initial_progress_character_key = ""
        if self._runtime_ready:
            self.refresh_home()

    def refresh_external_progress(self) -> None:
        if not self._runtime_ready:
            return
        self._initial_progress_by_guide = {}
        self._initial_progress_character_key = ""
        self.refresh_home()

    def _progress_snapshot(self) -> dict[str, tuple[int, int, str]]:
        source_progress = {}
        legacy_guides = []
        for guide in self.visible_guides:
            if guide.id.startswith("source_guide:"):
                from app.modules.encyclopedia.services.guide_trusted_source_package import source_catalog_progress
                source_progress[guide.id] = source_catalog_progress(
                    guide, self.current_character_key, self._guide_progress_service,
                )
            else:
                legacy_guides.append(guide)
        visible_ids = {str(guide.id) for guide in legacy_guides}
        if (
            self._initial_progress_by_guide
            and self._initial_progress_character_key == self.current_character_key
            and visible_ids.issubset(self._initial_progress_by_guide)
        ):
            result = {
                guide_id: self._initial_progress_by_guide[guide_id]
                for guide_id in visible_ids
            }
            self._initial_progress_by_guide = {}
            return {**result, **source_progress}
        if not legacy_guides:
            return source_progress

        completed_ids = QuestProgressService(
            self.quest_progress_path
        ).completed_quest_ids(self.current_character_key)
        compact_ids = getattr(self.provider, "progress_quest_ids_for", None)
        result: dict[str, tuple[int, int, str]] = dict(source_progress)
        for guide in legacy_guides:
            guide_id = str(getattr(guide, "id", ""))
            if guide_id == GUIDE_SUCCESS_CATALOG_ID:
                result[guide_id] = (0, 0, "")
                continue
            raw_ids = (
                compact_ids(guide_id)
                if callable(compact_ids)
                else getattr(guide, "quest_ids", ())
            )
            ids: list[int] = []
            seen: set[int] = set()
            for raw_id in raw_ids or ():
                try:
                    quest_id = int(raw_id)
                except (TypeError, ValueError):
                    continue
                if quest_id in seen:
                    continue
                seen.add(quest_id)
                ids.append(quest_id)
            completed = sum(1 for quest_id in ids if quest_id in completed_ids)
            total = len(ids)
            state = (
                "Terminé"
                if total and completed >= total
                else "En cours"
                if completed
                else "Non commencé"
            )
            result[guide_id] = (completed, total, state)
        return result

    def _apply_catalog_overrides(self) -> None:
        self.result_model.set_title_override(
            GUIDE_SUCCESS_CATALOG_ID,
            GUIDE_ULTIME_TITLE,
        )
        for guide_id in CATALOG_MANUAL_GUIDE_IDS:
            count = int(catalog_route_map_count_hint(guide_id) or 0)
            if count <= 0:
                continue
            suffix = "map" if count == 1 else "maps"
            self.result_model.set_subtitle_override(
                guide_id,
                f"Parcours optimisé · {count} {suffix}",
            )

    def _populate_library_tree(self) -> None:
        """Group real guides and preview-only Ganymède references.

        Source-index rows open only the empty UI container; they cannot
        dispatch guideRequested or acquire a route/runtime service.
        """
        # Cawotte is suppressed from ordinary metadata lists because Atlas
        # already has its own Guide card. Offer a distinct first UI pilot,
        # without replacing the real guide or enabling uncertified steps.
        cawotte = self._ganymede_by_id.get(2205)
        if cawotte is not None and not cawotte.playable:
            if self._cawotte_pilot_item is None:
                pilot = QTreeWidgetItem(("Cawotte · Test UI",))
                pilot.setData(0, Qt.UserRole + 2, 2205)
                pilot.setToolTip(0, "Aperçu du conteneur Cawotte, sans fiches chargées")
                self.library_categories.addTopLevelItem(pilot)
                self._cawotte_pilot_item = pilot
        elif self._cawotte_pilot_item is not None:
            index = self.library_categories.indexOfTopLevelItem(self._cawotte_pilot_item)
            if index >= 0:
                self.library_categories.takeTopLevelItem(index)
            self._cawotte_pilot_item = None
        catalogue = [*self.guides, *self._source_catalog_guides]
        catalog_ids = {str(guide.id) for guide in catalogue}
        featured = {guide_id for guide_id, _title in FEATURED}
        for category, parent in self._category_nodes.items():
            parent.takeChildren()
            for guide in catalogue:
                group = self._library_group(guide.category)
                if group != category or str(guide.id) in featured:
                    continue
                child = QTreeWidgetItem((str(guide.title),))
                child.setData(0, Qt.UserRole + 1, str(guide.id))
                child.setToolTip(0, str(guide.title))
                parent.addChild(child)

            for entry in displayable_listings(self.ganymede_listings, catalog_ids, category):
                if f"source_guide:{entry.source_id}" in catalog_ids:
                    continue
                child = QTreeWidgetItem((entry.title,))
                child.setData(0, Qt.UserRole + 2, entry.source_id)
                child.setToolTip(0, "Voir le conteneur UI — parcours indisponible dans Atlas.")
                parent.addChild(child)
            # A dense category menu starts folded instead of occupying
            # half of the Guide home before the user chooses a section.
            parent.setExpanded(False)

        self._sync_library_tree_height()

    def _sync_library_tree_height(self, _item: QTreeWidgetItem | None = None) -> None:
        """No dead space below collapsed categories; scroll expanded lists."""
        tree = self.library_categories
        visible_rows = tree.topLevelItemCount()
        for index in range(tree.topLevelItemCount()):
            parent = tree.topLevelItem(index)
            if parent.isExpanded():
                visible_rows += parent.childCount()

        # Qt's delegate can be taller than its font on Windows/high DPI.
        # Keep the actual styled first-row hint and a small frame/padding
        # gutter so the last category is never clipped.
        row_height = max(23, tree.fontMetrics().lineSpacing() + 8, tree.sizeHintForRow(0))
        wanted = max(row_height + 12, visible_rows * row_height + 12)
        tree.setFixedHeight(min(GUIDE_CATALOG_GEOMETRY["category_tree_max_height"], wanted))

    def _on_library_category_expanded(self, item: QTreeWidgetItem) -> None:
        """Expanding an arrow selects that same category in the right pane."""
        self._sync_library_tree_height(item)
        if item.data(0, Qt.UserRole) and self.library_categories.currentItem() is not item:
            # QTreeWidget's expander arrow does not emit currentItemChanged:
            # go through the normal selection path rather than duplicating it.
            self.library_categories.setCurrentItem(item)

    def _on_category_changed(self, item: QTreeWidgetItem | None, _previous=None) -> None:
        if item is None or not (item.flags() & Qt.ItemIsEnabled):
            return
        guide_id = item.data(0, Qt.UserRole + 1)
        if guide_id:
            self.select_guide(str(guide_id))
            return
        source_id = item.data(0, Qt.UserRole + 2)
        if type(source_id) is int:
            self.open_ganymede_container(source_id, review_steps=item is self._cawotte_pilot_item)
            return
        category = item.data(0, Qt.UserRole)
        if category:
            self.library_category = str(category)
            self.refresh_home()

    def open_ganymede_container(self, source_id: int, *, review_steps: bool = False) -> bool:
        """Open metadata or the explicit read-only Cawotte draft; no live route."""
        if type(source_id) is not int or (review_steps and source_id != 2205):
            return False
        listing = self._ganymede_by_id.get(source_id)
        if listing is None or listing.playable:
            return False
        if self._ganymede_shell is None:
            # Import the canonical Guide reader only when a preview is opened.
            from app.modules.encyclopedia.views.ganymede_guide_shell import (
                GanymedeGuideShell,
            )

            self._ganymede_shell = GanymedeGuideShell(self._show_ganymede_catalog, self)
            self.pages.addWidget(self._ganymede_shell)
        # Pass the very same cached local artwork as the Home Guide card.
        atlas_id = ATLAS_EQUIVALENTS.get(source_id)
        local_guide = next(
            (guide for guide in self.guides if guide.id == atlas_id), None
        ) if atlas_id else None
        artwork = (
            self.home_dofus_model.artwork_for_guide(local_guide)
            if local_guide is not None else None
        )
        self._ganymede_shell.set_listing(listing, artwork=artwork)
        if review_steps:
            try:
                if not self._ganymede_shell.show_cawotte_review():
                    return False
            except (OSError, ValueError, KeyError, TypeError) as exc:
                self.status_callback(f"Étapes Cawotte indisponibles pour revue : {exc}")
                return False
        self.current_guide_id = None
        self.pages.setCurrentWidget(self._ganymede_shell)
        return True

    def _show_ganymede_catalog(self) -> None:
        self.pages.setCurrentWidget(self.home_scroll)

    def _toggle_library_category(self, item: QTreeWidgetItem, _column: int) -> None:
        source_id = item.data(0, Qt.UserRole + 2)
        if type(source_id) is int:
            # Clicking the same selected item after Back must reopen it;
            # currentItemChanged does not fire on repeated selection.
            if self.pages.currentWidget() is self.home_scroll:
                self.open_ganymede_container(source_id, review_steps=item is self._cawotte_pilot_item)
            return
        if item.data(0, Qt.UserRole) and item.childCount():
            item.setExpanded(not item.isExpanded())

    def _activate_library_item(self, item: QTreeWidgetItem, column: int) -> None:
        # Enter also reopens an already selected source-only UI shell.
        # Existing playable routes still dispatch guideRequested unchanged.
        source_id = item.data(0, Qt.UserRole + 2)
        if type(source_id) is int:
            if self.pages.currentWidget() is self.home_scroll:
                self.open_ganymede_container(source_id, review_steps=item is self._cawotte_pilot_item)
            return
        if item.data(0, Qt.UserRole):
            self._toggle_library_category(item, column)

    @staticmethod
    def _library_group(category: str) -> str:
        return {"aventure": "adventures", "iles": "islands", "evenements": "events"}.get(
            category, category,
        )

    def refresh_home(self) -> None:
        if not self._runtime_ready:
            return
        matched = list(self.provider.search(self.search_text))
        if self._imported_source_catalog_provider is not None:
            from app.core.text import normalize_key
            from app.modules.encyclopedia.services.guide_trusted_source_package import trusted_catalog_entries

            catalogue = trusted_catalog_entries(
                self._imported_source_catalog_provider, self._imported_source_ids,
            )
            if catalogue != self._source_catalog_guides:
                self._source_catalog_guides = catalogue
                was_blocked = self.library_categories.blockSignals(True)
                try:
                    self._populate_library_tree()
                finally:
                    self.library_categories.blockSignals(was_blocked)
            terms = tuple(filter(None, normalize_key(self.search_text).split("_")))
            matched.extend(
                guide for guide in self._source_catalog_guides
                if all(token in normalize_key(
                    f"{guide.title} {guide.description} {guide.category_label}"
                ) for token in terms)
            )
        featured_ids = {guide_id for guide_id, _title in FEATURED}
        catalog_by_id = {
            str(guide.id): guide for guide in [*self.guides, *self._source_catalog_guides]
        }
        self.result_model.set_home_column(matched, "left")
        self._apply_catalog_overrides()

        # Only real playable routes enter this catalogue; source-index
        # metadata stay outside the navigation and cannot become fake cards.
        category = self.library_category
        shown_guides = [
            guide for guide in matched
            if (
                self._library_group(guide.category) == category
                and str(guide.id) not in featured_ids
            )
        ]

        # Read progress only for rendered cards; no eager per-guide widget creation.
        self.visible_guides = list({
            str(guide.id): guide for guide in
            [*(catalog_by_id[id_] for id_ in featured_ids if id_ in catalog_by_id),
             *shown_guides]
        }.values())
        progress = self._progress_snapshot()
        self.result_model.set_progress(progress)
        for guide_id, _title in FEATURED:
            self.featured_cards[guide_id].set_guide(
                catalog_by_id.get(guide_id), progress.get(guide_id, (0, 0, ""))
            )

        self.home_dofus_model.set_home_column(shown_guides, "catalog")
        self.home_dofus_model.set_progress(progress)
        self.library_results_title.setText(
            dict(CATEGORIES).get(category, "Dofus").upper()
        )
        self.home_dofus_list.setVisible(bool(shown_guides))

        self.home_empty.setText(
            "Aucun Dofus disponible."
            if category == "dofus"
            else "Aucun parcours disponible pour cette catégorie."
        )
        self.home_empty.setVisible(not shown_guides)
        self._sync_grid_columns()

    def _sync_grid_columns(self) -> None:
        """Fit whole cells to the real viewport, with no empty heading cell."""
        width = self.home_dofus_list.viewport().width()
        if width <= 0:
            return
        count = self.home_dofus_model.rowCount()
        columns = self._balanced_grid_columns(width, count)
        # Leave a small safety gutter: Qt's style/frame/scroll viewport can
        # consume pixels after the column decision. Without it, 4 nominal
        # columns became 3 rendered columns and stranded the 22nd Dofus.
        cell_width = min(320, max(1, width // columns - 8))
        wanted = QSize(cell_width, 96)
        if self.home_dofus_list.gridSize() != wanted:
            self.home_dofus_list.setGridSize(wanted)

    @staticmethod
    def _balanced_grid_columns(viewport_width: int, count: int) -> int:
        """Balance the *physical* Qt grid, including the 320px cell cap.

        Requesting two columns can actually draw three when the viewport is
        wider than two capped cells. Rank the layouts Qt can really fit:
        fewer rows first, then no lone last card, then full rows.
        """
        limit = min(4, max(1, viewport_width // 205), max(1, count))
        if count <= 1:
            return 1
        choices: list[tuple[int, bool, bool, int, int]] = []
        for candidate in range(1, limit + 1):
            cell_width = min(320, max(1, viewport_width // candidate - 8))
            if max(1, viewport_width // cell_width) != candidate:
                continue  # Qt would pack more cards than requested.
            rows = (count + candidate - 1) // candidate
            remainder = count % candidate
            choices.append((rows, remainder == 1, remainder != 0,
                            -candidate, candidate))
        return min(choices)[-1] if choices else limit

    @staticmethod
    def _grid_cell_width(viewport_width: int) -> int:
        """Never create a grid cell wider than its actual viewport.

        A 215px minimum clipped the last card when the panel was narrower
        (notably in the stacked layout or at high Windows DPI).
        """
        if viewport_width <= 0:
            return 0
        columns = max(1, viewport_width // 230)
        return min(320, max(1, viewport_width // columns))

    def _flush_grid_sync(self) -> None:
        self._grid_sync_queued = False
        if self._runtime_ready:
            self._sync_grid_columns()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if hasattr(self, "home_columns"):
            # QScrollArea may retain the old child minimum before relayout;
            # force the real host width so 610px genuinely stacks both panes.
            self.home_columns.set_available_width(event.size().width())
        # A DPI/resize burst previously enqueued a Qt callback per pixel-sized
        # event. Only the final viewport geometry matters for the icon grid.
        if not self._grid_sync_queued:
            self._grid_sync_queued = True
            QTimer.singleShot(0, self._flush_grid_sync)


__all__ = ["GuideCatalogView"]

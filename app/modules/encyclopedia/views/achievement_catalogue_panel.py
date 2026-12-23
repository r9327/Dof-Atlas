"""Success catalogue: categories, search filter and viewport-sized result batches.

Extracted from ``achievements_view.py`` (Atlas V4-22) without any behaviour
change. ``AchievementsView`` inherits this mixin; every method keeps its name.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import QSignalBlocker, Qt
from PySide6.QtGui import QColor, QPainter, QPalette
from PySide6.QtWidgets import (
    QListWidgetItem,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QTreeWidgetItem,
)

from app.core.text import normalize_key as normalize_text
from app.ui.theme import PALETTE

if TYPE_CHECKING:
    from collections.abc import Callable

    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QLineEdit, QListWidget, QTreeWidget

    from app.modules.encyclopedia.providers import AchievementProvider
    from app.modules.encyclopedia.services import AchievementProgressService


# Same logger as the page: log records keep their name.
_LOGGER = logging.getLogger("app.modules.encyclopedia.views.achievements_view")

CATEGORY_ROLE = Qt.UserRole
TOP_CATEGORY_ROLE = Qt.UserRole + 1
COMPLETED_ROLE = Qt.UserRole + 2
_RESULT_BATCH_SIZE = 8
_INITIAL_RESULT_ROWS = 16


@dataclass(frozen=True, slots=True)
class _AchievementListRef:
    id: int


class AchievementListDelegate(QStyledItemDelegate):
    """Keep completed achievements visibly grey, even while selected."""

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index) -> None:
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        text = opt.text
        opt.text = ""
        style = opt.widget.style() if opt.widget is not None else None
        if style is None:
            super().paint(painter, option, index)
            return
        style.drawControl(QStyle.CE_ItemViewItem, opt, painter, opt.widget)

        completed = bool(index.data(COMPLETED_ROLE))
        if completed:
            shade = QColor(PALETTE["BG"])
            shade.setAlpha(105)
            painter.fillRect(opt.rect.adjusted(1, 1, -1, -1), shade)
        painter.save()
        painter.setFont(opt.font)
        painter.setPen(QColor(PALETTE["TEXT_DISABLED"] if completed else PALETTE["TEXT_SOFT"]))
        painter.setOpacity(0.68 if completed else 1.0)
        painter.drawText(
            opt.rect.adjusted(10, 4, -10, -4),
            int(Qt.AlignLeft | Qt.AlignVCenter | Qt.TextWordWrap),
            text,
        )
        painter.restore()


class AchievementCatalogueMixin:
    """Category tree, filtered snapshot and lazily painted Success rows."""

    if TYPE_CHECKING:
        provider: AchievementProvider
        progress_service: AchievementProgressService
        status_callback: Callable[..., Any]
        character_key: str
        search: QLineEdit
        category_tree: QTreeWidget
        list_widget: QListWidget
        filtered: list[_AchievementListRef]
        current_achievement_id: int | None
        selected_category_id: int | None
        _runtime_ready: bool
        _tree_items: dict[int, QTreeWidgetItem]
        _catalog_refresh_signature: tuple[object, ...] | None
        _achievement_render_generation: int
        _achievement_pending_rows: list[int]
        _achievement_visible_row_by_id: dict[int, int]
        _achievement_pending_selected_id: int | None
        _achievement_rows_dirty: bool
        _achievement_batch_retry_count: int
        _achievement_completed_ids: frozenset[int]
        _achievement_batch_timer: QTimer | None
        _achievement_rendering_batch: bool
        _achievement_initializing: bool

        def isVisible(self) -> bool: ...
        def palette(self) -> QPalette: ...
        def show_empty(self) -> None: ...
        def close_detail_panel(self) -> None: ...

    def _discard_pending_catalogue(self) -> None:
        """Invalidate stale list work before an async loading/error placeholder."""

        timer = getattr(self, "_achievement_batch_timer", None)
        if timer is not None:
            timer.stop()
        self._achievement_render_generation += 1
        self._achievement_pending_rows.clear()
        self._achievement_visible_row_by_id.clear()
        self._achievement_batch_retry_count = 0
        self._achievement_pending_selected_id = None
        self._achievement_rows_dirty = False
        self._catalog_refresh_signature = None
        self.filtered = []
        self._tree_items.clear()

    def populate_categories(self) -> None:
        with QSignalBlocker(self.category_tree):
            self.category_tree.clear()
            self._tree_items.clear()
            first_item: QTreeWidgetItem | None = None
            count_by_category = getattr(self.provider, "count_by_category", None)
            for category in self.provider.get_retained_categories():
                top_value = count_by_category(category.id) if callable(count_by_category) else None
                top_count = (
                    top_value
                    if isinstance(top_value, int)
                    else len(self.provider.get_by_category(category.id))
                )
                top_item = QTreeWidgetItem([f"{category.name}  ({top_count})"])
                top_font = top_item.font(0)
                top_font.setBold(True)
                top_item.setFont(0, top_font)
                top_item.setToolTip(0, category.name)
                top_item.setData(0, CATEGORY_ROLE, category.id)
                top_item.setData(0, TOP_CATEGORY_ROLE, category.id)
                self.category_tree.addTopLevelItem(top_item)
                self._tree_items[category.id] = top_item
                if first_item is None:
                    first_item = top_item
                for subcategory in self.provider.get_subcategories(category.id):
                    child_value = (
                        count_by_category(subcategory.id)
                        if callable(count_by_category)
                        else None
                    )
                    child_count = (
                        child_value
                        if isinstance(child_value, int)
                        else len(self.provider.get_by_category(subcategory.id))
                    )
                    child = QTreeWidgetItem([f"{subcategory.name}  ({child_count})"])
                    child.setToolTip(0, subcategory.name)
                    child.setData(0, CATEGORY_ROLE, subcategory.id)
                    child.setData(0, TOP_CATEGORY_ROLE, category.id)
                    top_item.addChild(child)
                    self._tree_items[subcategory.id] = child
                top_item.setExpanded(False)
            if first_item is not None:
                self.selected_category_id = int(first_item.data(0, CATEGORY_ROLE))
                self.category_tree.setCurrentItem(first_item)

    def category_label(self, category_id: int | None) -> str:
        if category_id is None:
            return "catalogue"
        item = self._tree_items.get(int(category_id))
        if item is None:
            return "catalogue"
        return item.text(0).rsplit("  (", 1)[0]

    def on_category_changed(self, current: QTreeWidgetItem | None, _previous: QTreeWidgetItem | None) -> None:
        if current is None:
            return
        value = current.data(0, CATEGORY_ROLE)
        if value is None:
            return
        self.selected_category_id = int(value)
        if self.search.text():
            # A category change is an explicit navigation, not a keystroke:
            # refresh its catalogue now so direct success links never inspect
            # stale search results while the debounce timer is still pending.
            self.search.clear()
            timer = getattr(self, "_search_debounce_timer", None)
            if timer is not None:
                timer.stop()
        self.refresh()

    def _current_catalog_signature(self) -> tuple[object, ...]:
        search = getattr(self, "search", None)
        query = normalize_text(search.text()) if search is not None else ""
        return (int(self.selected_category_id) if self.selected_category_id is not None else None, query)

    def _filtered_achievements(self):
        query = normalize_text(self.search.text())
        tokens = [token for token in query.split("_") if token]

        catalogue_ids = getattr(self.provider, "catalogue_ids", None)
        if not tokens and callable(catalogue_ids):
            category_id = (
                int(self.selected_category_id)
                if self.selected_category_id is not None
                else None
            )
            return [
                _AchievementListRef(int(achievement_id))
                for achievement_id in catalogue_ids(category_id)
            ], tokens

        if tokens:
            compact_search = getattr(self.provider, "search_catalogue_ids", None)
            if callable(compact_search):
                return [
                    _AchievementListRef(int(ident))
                    for ident in compact_search(self.search.text())
                ], tokens
            candidates = self.provider.search(self.search.text())
        elif self.selected_category_id is not None:
            candidates = self.provider.get_by_category(self.selected_category_id)
        else:
            candidates = self.provider.load_retained()
        filtered = [
            _AchievementListRef(int(achievement.id))
            for achievement in candidates
            if self.provider.is_retained(achievement.id)
            and (not tokens or all(token in achievement.search_text for token in tokens))
        ]
        return filtered, tokens

    @staticmethod
    def _achievement_row_text(name: str, level: int | None, points: int) -> str:
        meta: list[str] = []
        if level is not None:
            meta.append(f"Niveau {level}")
        if points:
            meta.append(f"{points} pt{'s' if points > 1 else ''}")
        text = str(name or "")
        if meta:
            text = f"{text}\n{'  ·  '.join(meta)}"
        return text

    def refresh(self) -> None:
        if not self._runtime_ready:
            return
        signature = self._current_catalog_signature()
        if (
            not self._achievement_initializing
            and self._catalog_refresh_signature == signature
            and hasattr(self, "list_widget")
            and (
                self.list_widget.count() > 0
                or self._achievement_pending_rows
                or not self.filtered
            )
        ):
            # Pending rows are the intentionally deferred part of the *same*
            # catalogue snapshot. A redundant refresh while scrolling must
            # not clear the visible list, restart batches and lose selection.
            # An explicit refresh after both bounded I/O attempts, however,
            # is the recovery path for a cache that has since been repaired.
            if (
                getattr(self, "_achievement_batch_retry_count", 0) >= 2
                and self._achievement_pending_rows
                and self.isVisible()
            ):
                timer = self._achievement_batch_timer
                if timer is not None and not timer.isActive():
                    self._achievement_batch_retry_count = 0
                    timer.start(0)
            return

        self.close_detail_panel()
        filtered, tokens = self._filtered_achievements()
        self.filtered = filtered
        previous_id = self.current_achievement_id
        selected_id = previous_id if any(row.id == previous_id for row in filtered) else (filtered[0].id if filtered else None)

        self._achievement_render_generation += 1
        self._achievement_visible_row_by_id.clear()
        self._achievement_batch_retry_count = 0
        self._achievement_pending_selected_id = int(selected_id) if selected_id is not None else None
        self._achievement_completed_ids = frozenset(
            int(value) for value in self.progress_service.state_for(self.character_key).completed_achievements
        )
        self._achievement_pending_rows = [
            int(achievement.id)
            for achievement in filtered
        ]
        self._achievement_rows_dirty = bool(self._achievement_pending_rows)

        timer = self._achievement_batch_timer
        if timer is not None:
            timer.stop()
        if hasattr(self, "list_widget"):
            self.list_widget.clear()

        if not filtered:
            self.show_empty()
        else:
            self.current_achievement_id = self._achievement_pending_selected_id

        scope = "recherche globale" if tokens else self.category_label(self.selected_category_id)
        self.status_callback(f"Succès · {scope} : {len(self.filtered)}")
        self._catalog_refresh_signature = signature

        # During the base constructor and while the tab is hidden, keep only the
        # lightweight filtered snapshot. The first visible paint can happen
        # before hundreds of QListWidgetItem objects are materialized.
        if not self._achievement_rows_dirty or self._achievement_initializing or not self.isVisible():
            return
        if timer is not None:
            timer.start()

    def _apply_pending_achievement_selection(self) -> None:
        selected_id = self._achievement_pending_selected_id
        if selected_id is None:
            return
        current = self.list_widget.currentItem()
        if current is not None and current.data(Qt.UserRole) == selected_id:
            # setCurrentRow() scrolls the viewport to the active row. Repeating
            # it on every batch snaps users back to the first Success.
            return
        row = self._achievement_visible_row_by_id.get(selected_id)
        if row is not None:
            item = self.list_widget.item(row)
            if item is not None and item.data(Qt.UserRole) == selected_id:
                self.list_widget.setCurrentRow(row)

    def _render_next_achievement_batch(self) -> None:
        if (
            self._achievement_rendering_batch
            or not self.isVisible()
            or not self._achievement_pending_rows
        ):
            self._achievement_rows_dirty = bool(self._achievement_pending_rows)
            return

        self._achievement_rendering_batch = True
        try:
            generation = self._achievement_render_generation
            batch = self._achievement_pending_rows[:_RESULT_BATCH_SIZE]
            del self._achievement_pending_rows[:_RESULT_BATCH_SIZE]
            done_color = self.palette().color(QPalette.Disabled, QPalette.Text)
            todo_color = self.palette().color(QPalette.Active, QPalette.Text)

            with QSignalBlocker(self.list_widget):
                # Only real batch-capable providers use the optimized path.
                # Existing test doubles keep the original single-row contract.
                batch_loader = getattr(type(self.provider), "catalogue_rows_by_ids", None)
                try:
                    if callable(batch_loader):
                        primitive_rows = batch_loader(self.provider, batch)
                    else:
                        row_loader = getattr(self.provider, "catalogue_row_by_id", None)
                        primitive_rows = [
                            row_loader(ident) if callable(row_loader) else None
                            for ident in batch
                        ]
                    if len(primitive_rows) != len(batch):
                        raise ValueError("Incomplete compact Success batch")
                except Exception:
                    # Restore the batch for an explicit retry. Never drop
                    # Success IDs silently after a temporary cache read error.
                    self._achievement_pending_rows[:0] = batch
                    self._achievement_rows_dirty = True
                    self._achievement_batch_retry_count = (
                        getattr(self, "_achievement_batch_retry_count", 0) + 1
                    )
                    _LOGGER.exception("Chargement du catalogue Succès interrompu")
                    self.status_callback("Liste des Succès momentanément indisponible")
                    if self._achievement_batch_retry_count == 1:
                        # One bounded retry for transient I/O, not an infinite
                        # 0-ms loop that would freeze the Qt event loop.
                        timer = self._achievement_batch_timer
                        if timer is not None:
                            timer.start(250)
                    return
                self._achievement_batch_retry_count = 0
                for achievement_id, payload in zip(batch, primitive_rows):
                    if generation != self._achievement_render_generation:
                        return
                    if (
                        payload is not None
                        and (
                            not isinstance(payload, (tuple, list))
                            or len(payload) != 4
                            or type(payload[0]) is not int
                            or payload[0] != achievement_id
                        )
                    ):
                        # A damaged source index must not display the wrong
                        # Success under another ID or open the wrong detail.
                        payload = None
                    if payload is None:
                        try:
                            achievement = self.provider.get_by_id(int(achievement_id))
                        except (OSError, UnicodeError, ValueError, TypeError, KeyError):
                            # A single damaged cached record cannot prevent
                            # later, valid successes in this same viewport
                            # batch from becoming visible.
                            _LOGGER.exception(
                                "Lecture de la ligne Succès %s impossible",
                                achievement_id,
                            )
                            continue
                        if achievement is None:
                            continue
                        name = str(achievement.name or "")
                        level = achievement.level
                        points = int(achievement.points or 0)
                    else:
                        _row_id, name, level, points = payload
                    completed = achievement_id in self._achievement_completed_ids
                    item = QListWidgetItem(
                        self._achievement_row_text(str(name), level, int(points))
                    )
                    item.setData(Qt.UserRole, achievement_id)
                    item.setToolTip(str(name))
                    item.setForeground(done_color if completed else todo_color)
                    item.setData(COMPLETED_ROLE, completed)
                    self.list_widget.addItem(item)
                    self._achievement_visible_row_by_id[achievement_id] = self.list_widget.count() - 1

            if generation != self._achievement_render_generation:
                return

            self._apply_pending_achievement_selection()
            self._achievement_rows_dirty = bool(self._achievement_pending_rows)
            if self._achievement_pending_rows:
                # The old timer chain eventually instantiated every success in
                # the selected category. Keep only an initial viewport resident;
                # the next batch is requested by scrolling or direct navigation.
                # The viewport may fit the initial rows on a tall window.
                # With no scrollbar there is no valueChanged signal to load
                # the remaining results, so keep filling until scrolling
                # becomes possible (without eagerly materializing the catalog).
                bar = self.list_widget.verticalScrollBar()
                needs_more_visible_rows = (
                    bar.maximum() == 0
                    and self.list_widget.viewport().height() > 0
                )
                if self.list_widget.count() < _INITIAL_RESULT_ROWS or needs_more_visible_rows:
                    timer = self._achievement_batch_timer
                    if timer is not None:
                        timer.start()
                return
        finally:
            self._achievement_rendering_batch = False

    def _maybe_render_more_achievement_rows(self, value: int) -> None:
        if (
            self._achievement_rendering_batch
            or not self._achievement_pending_rows
            or not self.isVisible()
        ):
            return
        bar = self.list_widget.verticalScrollBar()
        threshold = max(0, bar.maximum() - max(1, bar.pageStep() // 2))
        if int(value) >= threshold:
            self._render_next_achievement_batch()

    def refresh_completion_styles(self) -> None:
        """Project one immutable completion snapshot across visible and pending rows."""

        state = self.progress_service.state_for(self.character_key)
        completed_ids = frozenset(int(value) for value in state.completed_achievements)
        self._achievement_completed_ids = completed_ids
        done_color = self.palette().color(QPalette.Disabled, QPalette.Text)
        todo_color = self.palette().color(QPalette.Active, QPalette.Text)
        for row in range(self.list_widget.count()):
            item = self.list_widget.item(row)
            achievement_id = item.data(Qt.UserRole)
            if achievement_id is None:
                continue
            completed = int(achievement_id) in completed_ids
            item.setForeground(done_color if completed else todo_color)
            item.setData(COMPLETED_ROLE, completed)

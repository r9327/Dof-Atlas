"""Success navigation: direct links, list activation and links to other tabs.

Extracted from ``achievements_view.py`` (Atlas V4-22) without any behaviour
change. ``AchievementsView`` inherits this mixin; every method keeps its name.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from PySide6.QtCore import Qt

if TYPE_CHECKING:
    from collections.abc import Callable

    from PySide6.QtWidgets import QLineEdit, QListWidget, QListWidgetItem, QTreeWidget, QTreeWidgetItem

    from app.modules.encyclopedia.providers import AchievementProvider, QuestProvider


def _positive_entity_id(value: object) -> int | None:
    """Accept only real positive IDs from local or cross-module entity links."""

    if type(value) is int:
        return value if value > 0 else None
    if not isinstance(value, str):
        return None
    cleaned = value.strip()
    if not cleaned.isascii() or not cleaned.isdecimal():
        return None
    try:
        identifier = int(cleaned)
    except (TypeError, ValueError, OverflowError):
        return None
    return identifier if identifier > 0 else None


class AchievementNavigationMixin:
    """Validate positive IDs once, then select a Success or leave the tab."""

    if TYPE_CHECKING:
        provider: AchievementProvider
        quest_provider: QuestProvider
        navigate_callback: Callable[..., bool] | None
        search: QLineEdit
        category_tree: QTreeWidget
        list_widget: QListWidget
        filtered: list[Any]
        current_achievement_id: int | None
        _tree_items: dict[int, QTreeWidgetItem]
        _detail_open: bool
        _achievement_pending_selected_id: int | None
        _achievement_visible_row_by_id: dict[int, int]

        def refresh(self) -> None: ...
        def show_achievement(self, achievement_id: int) -> None: ...

    def select_achievement(self, achievement_id: int) -> bool:
        # The same positive-ID contract protects every entry point to
        # Quêtes/Succès, including external links and injected entity rows.
        achievement_id = _positive_entity_id(achievement_id)
        if achievement_id is None:
            return False
        # A stale/deleted deep link is never permission to read a compatibility
        # Achievement JSONL on the Qt thread. Cheap membership comes first,
        # including when a compact sidecar cannot resolve its category.
        if not self.provider.is_retained(achievement_id):
            return False
        # Deep links need only the category and retained-membership proof.
        # The compact provider already keeps both in its small sidecar;
        # hydrating an Achievement here can read JSONL on the Qt thread.
        category_lookup = getattr(type(self.provider), "catalogue_category_for_id", None)
        target_category_id = (
            category_lookup(self.provider, achievement_id)
            if callable(category_lookup) else None
        )
        if target_category_id is None and not callable(category_lookup):
            # Older providers lack a resident category index and retain their
            # existing compatibility lookup. A compact provider can report an
            # absent/corrupt category index even for a retained Success: never
            # scan its JSONL on the Qt navigation path just to find a tab.
            achievement = self.provider.get_by_id(achievement_id)
            if achievement is None:
                return False
            target_category_id = achievement.subcategory_id or achievement.category_id
        tree_item = self._tree_items.get(target_category_id)
        if tree_item is not None:
            if tree_item.parent() is not None:
                tree_item.parent().setExpanded(True)
            self.category_tree.setCurrentItem(tree_item)
        if self.search.text():
            # setCurrentItem emits no category change when the target is
            # already selected. Clear the stale search snapshot before
            # looking for a directly linked achievement in this category.
            self.search.clear()
            timer = getattr(self, "_search_debounce_timer", None)
            if timer is not None:
                timer.stop()
            self.refresh()
        if any(candidate.id == achievement_id for candidate in self.filtered):
            # A damaged compact record can be skipped when batches render.
            # The filtered-index position then diverges from QListWidget rows:
            # never highlight a different Success simply because the index
            # happens to be smaller than the visible list length.
            self._achievement_pending_selected_id = achievement_id
            visible_row = self._achievement_visible_row_by_id.get(achievement_id)
            item = self.list_widget.item(visible_row) if visible_row is not None else None
            if item is not None and item.data(Qt.UserRole) == achievement_id:
                self.list_widget.setCurrentRow(visible_row)
            else:
                # A deferred or corrupted target has no legitimate painted
                # item yet. Clear the *previous* row highlight rather than
                # visually associating another Success with the opened detail.
                self.list_widget.setCurrentRow(-1)
            # The real detail opens immediately, regardless of whether the
            # catalogue viewport has materialized the requested row.
            self.show_achievement(achievement_id)
            return True
        if callable(category_lookup):
            # Retained membership was verified before any category lookup.
            # A stale sidecar/category tree/filtered snapshot must not suppress
            # a valid direct link. Leave the old row unselected rather than
            # highlighting an unrelated Success or hydrating JSONL on Qt.
            self._achievement_pending_selected_id = achievement_id
            self.list_widget.setCurrentRow(-1)
            self.show_achievement(achievement_id)
            return True
        return False

    def on_achievement_clicked(self, item: QListWidgetItem) -> None:
        achievement_id = _positive_entity_id(item.data(Qt.UserRole))
        if achievement_id is None:
            # A corrupt/deferred compact row may leave a malformed UserRole.
            # Do not raise from a Qt itemClicked/itemActivated callback.
            return
        # Re-activating the selected success must never silently empty column 3.
        # A pending request is already deduplicated in show_achievement().
        if self.current_achievement_id == achievement_id and self._detail_open:
            return
        self.show_achievement(achievement_id)

    def show_quest(self, quest_id: int) -> bool:
        return self.open_quest_in_quests(quest_id)

    def open_guide(self, guide_id: str) -> bool:
        if self.navigate_callback is None:
            return False
        return bool(self.navigate_callback("guide", guide_id, source="achievement"))

    def open_linked_entity(self, entity_type: str, entity_id: int) -> bool:
        if str(entity_type) == "quest":
            return self.open_quest_in_quests(entity_id)
        if str(entity_type) == "achievement":
            return self.select_achievement(entity_id)
        valid_id = _positive_entity_id(entity_id)
        if self.navigate_callback is None or valid_id is None:
            return False
        return bool(self.navigate_callback(str(entity_type), valid_id, source="achievement"))

    def open_prerequisite_in_quests(self, quest_id: int) -> bool:
        valid_id = _positive_entity_id(quest_id)
        if self.navigate_callback is None or valid_id is None:
            return False
        return bool(
            self.navigate_callback(
                "quest",
                valid_id,
                source="achievement_prerequisite",
                achievement_id=self.current_achievement_id,
            )
        )

    def open_shared_entity(self, entity_type: str, entity_id: int | str, **_context: object) -> bool:
        if str(entity_type) == "achievement":
            return self.select_achievement(entity_id)
        if str(entity_type) == "quest":
            return self.open_quest_in_quests(entity_id)
        if self.navigate_callback is None:
            return False
        return bool(self.navigate_callback(str(entity_type), entity_id, source="achievement"))

    def open_quest_in_quests(self, quest_id: int) -> bool:
        """Leave Succès and open the shared Quêtes page for linked quests."""

        quest_id = _positive_entity_id(quest_id)
        if quest_id is None or self.navigate_callback is None:
            return False
        if self.quest_provider.get_quest(quest_id) is None:
            return False
        return bool(
            self.navigate_callback(
                "quest",
                quest_id,
                source="achievement_link",
                achievement_id=self.current_achievement_id,
            )
        )

"""V4-22: the Success view is split into page, catalogue, alignment, navigation.

``achievements_view`` keeps construction, hydration and the detail worker;
``achievement_catalogue_panel`` owns categories, search and lazy rows;
``achievement_alignment_panel`` owns the Order tracking; ``achievement_navigation``
owns direct links. ``achievement_source_rows`` holds the provider's raw row
conversion. Every method stays reachable on the same class.
"""

from __future__ import annotations

import os
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

ROOT = Path(__file__).resolve().parents[1]
VIEWS = "app/modules/encyclopedia/views/"
PROVIDERS = "app/modules/encyclopedia/providers/"
SPLIT_FILES = (
    VIEWS + "achievements_view.py",
    VIEWS + "achievement_catalogue_panel.py",
    VIEWS + "achievement_alignment_panel.py",
    VIEWS + "achievement_navigation.py",
    PROVIDERS + "achievement_provider.py",
    PROVIDERS + "achievement_source_rows.py",
)
CATALOGUE_METHODS = (
    "populate_categories", "category_label", "on_category_changed", "refresh",
    "refresh_completion_styles", "_filtered_achievements", "_render_next_achievement_batch",
    "_maybe_render_more_achievement_rows", "_discard_pending_catalogue",
)
ALIGNMENT_METHODS = (
    "build_alignment_order_panel", "add_alignment_guide_button", "valid_alignment_choice",
    "alignment_tracking_overrides", "on_alignment_choice_changed", "effective_quest_refs",
    "on_alignment_quest_activated",
)
NAVIGATION_METHODS = (
    "select_achievement", "on_achievement_clicked", "show_quest", "open_guide",
    "open_linked_entity", "open_prerequisite_in_quests", "open_shared_entity",
    "open_quest_in_quests",
)
ROW_METHODS = (
    "_load_categories", "_objectives_by_achievement", "_rewards_from_row", "_dungeon_links",
    "_named_rows", "_entity_rewards", "_objective_entity_refs", "_objective_type",
    "_image_for_icon", "_local_image_index", "_unique_refs",
)


class AchievementsViewSplitTests(unittest.TestCase):
    def test_each_split_file_stays_under_the_line_cap(self) -> None:
        for relative in SPLIT_FILES:
            with self.subTest(relative):
                lines = (ROOT / relative).read_text(encoding="utf-8").count("\n")
                self.assertLessEqual(lines, 1000)

    def test_view_inherits_each_responsibility_once(self) -> None:
        from app.modules.encyclopedia.views import achievement_alignment_panel as alignment
        from app.modules.encyclopedia.views import achievement_catalogue_panel as catalogue
        from app.modules.encyclopedia.views import achievement_navigation as navigation
        from app.modules.encyclopedia.views.achievements_view import AchievementsView

        for mixin, names in (
            (catalogue.AchievementCatalogueMixin, CATALOGUE_METHODS),
            (alignment.AchievementAlignmentMixin, ALIGNMENT_METHODS),
            (navigation.AchievementNavigationMixin, NAVIGATION_METHODS),
        ):
            self.assertTrue(issubclass(AchievementsView, mixin))
            for name in names:
                with self.subTest(name):
                    self.assertIs(getattr(AchievementsView, name), vars(mixin)[name])
                    self.assertNotIn(name, vars(AchievementsView))

    def test_provider_inherits_raw_row_conversion(self) -> None:
        from app.modules.encyclopedia.providers import achievement_provider as provider
        from app.modules.encyclopedia.providers import achievement_source_rows as rows

        self.assertTrue(issubclass(provider.AchievementProvider, rows.AchievementSourceRowsMixin))
        for name in ROW_METHODS:
            with self.subTest(name):
                self.assertIn(name, vars(rows.AchievementSourceRowsMixin))
                self.assertNotIn(name, vars(provider.AchievementProvider))

    def test_row_conversion_still_invalidates_the_success_startup_stamp(self) -> None:
        from app import startup_cache_warmup as warmup

        self.assertIn(
            PROVIDERS + "achievement_source_rows.py",
            warmup._DOMAIN_IMPLEMENTATION_FILES["success"],
        )


if __name__ == "__main__":
    unittest.main()

"""V4-21: the Quests page is split into page, hierarchy navigation and fiches.

``app/pages/_quests_page_impl.py`` keeps the page (launch, search, selection,
items panel); ``quest_hierarchy_panel`` owns hierarchy navigation and the
breadcrumb; ``quest_detail_html`` owns the HTML fiche helpers. Every name that
callers imported from ``_quests_page_impl`` before the split still resolves to
the same object, and each file stays under the 1 000-line cap.
"""

from __future__ import annotations

import os
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

ROOT = Path(__file__).resolve().parents[1]
SPLIT_FILES = (
    "app/pages/_quests_page_impl.py",
    "app/pages/quest_hierarchy_panel.py",
    "app/pages/quest_detail_html.py",
)
FICHE_NAMES = (
    "QUEST_PANEL_ITEM_OBJECTIVE_TYPES", "achievement_context_section",
    "achievement_reward_label", "clean_requirement_line", "clear_layout",
    "empty_detail_html", "guides_section", "is_alteration_objective",
    "linkify_travel_coordinates", "list_section", "load_owned_items",
    "local_image_url", "normalize_owned_items", "objective_html",
    "quest_detail_html", "quest_required_items", "reward_label",
    "rewards_section", "save_owned_item_quantity", "steps_section",
    "travel_command_from_url",
)
HIERARCHY_NAMES = ("HIERARCHY_ID_ROLE", "HIERARCHY_KIND_ROLE", "QUEST_HIERARCHY_COLLAPSED_WIDTH",
                   "QUEST_HIERARCHY_OPEN_WIDTH")
HIERARCHY_METHODS = (
    "_build_hierarchy_ui", "set_hierarchy_collapsed", "rebuild_hierarchy",
    "on_hierarchy_item_expanded", "on_hierarchy_item_clicked", "sync_hierarchy_selection",
    "render_breadcrumb", "focus_hierarchy_category", "focus_hierarchy_series",
    "ensure_category_series_loaded", "ensure_series_quests_loaded",
)


class QuestsPageSplitTests(unittest.TestCase):
    def test_each_split_file_stays_under_the_line_cap(self) -> None:
        for relative in SPLIT_FILES:
            with self.subTest(relative):
                lines = (ROOT / relative).read_text(encoding="utf-8").count("\n")
                self.assertLessEqual(lines, 1000)

    def test_page_inherits_hierarchy_navigation_unchanged(self) -> None:
        from app.pages import _quests_page_impl as impl
        from app.pages import quest_hierarchy_panel as hierarchy
        from app.pages.quests_page import QuestsPage as CanonicalQuestsPage

        self.assertTrue(issubclass(impl.QuestsPage, hierarchy.QuestHierarchyMixin))
        self.assertTrue(issubclass(CanonicalQuestsPage, hierarchy.QuestHierarchyMixin))
        for name in HIERARCHY_METHODS:
            with self.subTest(name):
                self.assertIn(name, vars(hierarchy.QuestHierarchyMixin))
                self.assertNotIn(name, vars(impl.QuestsPage))

    def test_previous_import_surface_is_preserved(self) -> None:
        from app.pages import _quests_page_impl as impl
        from app.pages import quest_detail_html as fiche
        from app.pages import quest_hierarchy_panel as hierarchy
        from app.pages import quests_page

        for name in FICHE_NAMES:
            with self.subTest(name):
                self.assertIs(getattr(impl, name), getattr(fiche, name))
        for name in HIERARCHY_NAMES:
            with self.subTest(name):
                self.assertEqual(getattr(impl, name), getattr(hierarchy, name))
        for name in quests_page.__all__:
            with self.subTest(name):
                self.assertTrue(hasattr(quests_page, name))
        self.assertTrue(callable(impl.owned_item_identifier))

    def test_large_data_contracts_match_the_shipped_files(self) -> None:
        # The enriched quests changed seven times without its contract (audit #524).
        from tools.atlas_doctor_lib.audit import _validated_large_file_contracts

        contracts, errors = _validated_large_file_contracts(ROOT)
        self.assertEqual(errors, [])
        self.assertIn("data/encyclopedia/quests/quests_enriched.json", contracts)


if __name__ == "__main__":
    unittest.main()

from __future__ import annotations

import unittest
from pathlib import Path

from app.ui.styles import (
    guide_manual_stylesheet,
    guide_universal_stylesheet,
    guide_v5_stylesheet,
)
from app.ui.styles.guide import (
    guide_manual_stylesheet as canonical_manual_stylesheet,
    guide_universal_stylesheet as canonical_universal_stylesheet,
    guide_v5_stylesheet as canonical_v5_stylesheet,
)


class GuideStyleSingleSourceTests(unittest.TestCase):
    def test_theme_and_skin_use_canonical_unity_palette(self) -> None:
        from app.ui import theme, unity_palette, unity_skin

        self.assertIs(unity_skin.UNITY_PALETTE, unity_palette.UNITY_PALETTE)
        self.assertEqual(theme.PALETTE, unity_palette.UNITY_PALETTE)

    def test_number_editors_keep_the_shared_unity_blue_surface(self) -> None:
        from app.ui.theme import atlas_stylesheet
        style = atlas_stylesheet({"PANEL_2": "#31486B"})
        selector = "QSpinBox#GuideCompactPageJump,"
        self.assertIn(selector, style)
        block = style.split(selector, 1)[1].split("}", 1)[0]
        self.assertIn("background: #31486B;", block)
        self.assertIn("QSpinBox#GuideCompactPageJump QLineEdit,", style)
        self.assertIn("QSpinBox#GuidePreparationQuantity QLineEdit {", style)

    def test_optimized_and_imported_guide_actions_do_not_inject_bullets(self) -> None:
        source = Path(
            "app/modules/encyclopedia/views/shared_manual_guide_view.py"
        ).read_text(encoding="utf-8")
        self.assertIn('prefix = "⚠ " if kind == "warning" else ""', source)
        self.assertNotIn('else "• "', source)

    def test_public_and_legacy_imports_share_one_canonical_implementation(self) -> None:
        self.assertIs(guide_manual_stylesheet, canonical_manual_stylesheet)
        self.assertIs(guide_universal_stylesheet, canonical_universal_stylesheet)
        self.assertIs(guide_v5_stylesheet, canonical_v5_stylesheet)
        self.assertFalse(Path("app/ui/styles/guide_manual.py").exists())
        self.assertFalse(Path("app/ui/styles/guide_universal.py").exists())
        self.assertFalse(Path("app/ui/styles/guide_v5.py").exists())

    def test_guide_styles_render_global_theme_tokens(self) -> None:
        for renderer in (
            guide_manual_stylesheet,
            guide_universal_stylesheet,
            guide_v5_stylesheet,
        ):
            with self.subTest(renderer=renderer.__name__):
                stylesheet = renderer()
                self.assertTrue(stylesheet.strip())
                self.assertNotIn("@PANEL", stylesheet)
                self.assertNotIn("@TEXT", stylesheet)
                self.assertNotIn("@GREEN", stylesheet)

    def test_phase2_views_do_not_install_page_level_stylesheets(self) -> None:
        guarded_views = (
            "app/modules/encyclopedia/views/achievements_view.py",
            "app/modules/encyclopedia/views/guides_view.py",
            "app/modules/encyclopedia/views/guide_ultime_generated_view.py",
            "app/modules/encyclopedia/views/guide_ultime_manual_view.py",
            "app/modules/encyclopedia/views/guide_ultime_universal_view.py",
            "app/modules/encyclopedia/widgets/quest_item_row.py",
            "app/pages/_quests_page_impl.py",
        )
        for path in guarded_views:
            with self.subTest(path=path):
                source = Path(path).read_text(encoding="utf-8")
                self.assertNotIn("setStyleSheet(", source)
                self.assertNotIn("apply_local_style", source)

        self.assertFalse(Path("app/ui/styles/quests.py").exists())

    def test_shared_guide_content_uses_global_type_and_surface_roles(self) -> None:
        from app.ui.entity_link_roles import (
            ENTITY_LINK_COLOR_ROLES, GUIDE_SOURCE_HIGHLIGHT_COLOR_ROLES,
        )
        from app.ui.theme import PALETTE, atlas_stylesheet

        source = Path(
            "app/modules/encyclopedia/views/shared_manual_guide_view.py"
        ).read_text(encoding="utf-8")
        self.assertNotIn("rgba(174, 183, 177", source)
        self.assertNotIn("QFrame#GuideManualLineRow {", source)
        self.assertNotIn('status_label.setStyleSheet(', source)
        for role in (*ENTITY_LINK_COLOR_ROLES.values(),
                     *GUIDE_SOURCE_HIGHLIGHT_COLOR_ROLES.values()):
            self.assertIn(role, PALETTE)
        theme = atlas_stylesheet()
        for selector in (
            'QFrame#GuideManualCombatSection',
            'QFrame#GuideManualCombatInlineRow',
            'QFrame#GuideManualLineRow[guideRole="combat"]',
            'QLabel#GuideManualCombatInlineText',
            'QLabel#GuideManualLine[guideRole="preparation"]',
            'QLabel#GuidePreparationRowStatus[state="complete"]',
        ):
            self.assertIn(selector, theme)

    def test_global_theme_owns_phase2_view_selectors(self) -> None:
        source = Path("app/ui/theme.py").read_text(encoding="utf-8")
        for selector in (
            "QWidget#AchievementsView QLineEdit#EncyclopediaSearch",
            "QTreeWidget#QuestHierarchyTree",
            'QFrame#GuideQuestLine[state="done"]',
            "#GuideManualProgress",
            "#GuideUltimeProgressHeader",
        ):
            with self.subTest(selector=selector):
                self.assertIn(selector, source)


if __name__ == "__main__":
    unittest.main()

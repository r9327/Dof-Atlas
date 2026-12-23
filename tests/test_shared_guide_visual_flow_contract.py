from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
import unittest


ROOT = Path(__file__).resolve().parents[1]
VIEWS = ROOT / "app/modules/encyclopedia/views"
SOURCE = VIEWS / "shared_manual_guide_view.py"


def _source() -> str:
    return SOURCE.read_text(encoding="utf-8")


def _reader_source() -> str:
    return "\n".join(path.read_text(encoding="utf-8") for path in sorted(VIEWS.glob("shared_manual_*.py")))



class SharedGuideVisualFlowContractTests(unittest.TestCase):
    def test_compact_progress_header_is_built_before_scroll_and_bottom_navigation(self) -> None:
        source = _source()
        progress = source.index("self._build_compact_header(root)")
        scroll = source.index("self.scroll = configure_unity_scroll_area(")
        navigation = source.index("nav = AtlasGuideReadingNav()")
        assert progress < scroll < navigation
        assert "header = AtlasGuideReadingHeader(" in source


    def test_detached_combat_fallback_is_gone(self) -> None:
        source = _reader_source()
        assert "_add_unmatched_combats(root)" not in source
        assert "def _add_unmatched_combats" not in source


    def test_lanyel_position_deduplication_is_part_of_shared_renderer(self) -> None:
        from app.modules.encyclopedia.views.shared_manual_guide_view import SharedGuideManualCard

        card = SimpleNamespace(
            _position_key=SharedGuideManualCard._position_key,
            _last_route_position_key=None,
        )
        display = SharedGuideManualCard._display_position
        self.assertEqual(display(card, "[5,-6]"), "[5,-6]")
        self.assertEqual(display(card, "[5, -6]"), "")
        self.assertEqual(display(card, "[7,-6]"), "[7,-6]")
        self.assertEqual(display(card, "[5,-6]"), "[5,-6]")


    def test_combat_rows_use_neutral_translucent_shared_style(self) -> None:
        source = _reader_source()
        assert "GuideManualCombatInlineText" in source
        assert "GuideManualCombatInlineRow" in source
        theme = (ROOT / "app/ui/theme.py").read_text(encoding="utf-8")
        combat_style = theme.split("QFrame#GuideManualCombatInlineRow {", 1)[1].split("}", 1)[0]
        assert "background: @GLASS_SUBTLE_SURFACE;" in combat_style
        # Imported sources have their own dungeon objectives. The shared
        # legacy card must not reintroduce a detached dungeon section.
        for path in VIEWS.glob("shared_manual_*.py"):
            if path.name != "shared_manual_objectives.py":
                assert '"GuideManualDungeonSection"' not in path.read_text(encoding="utf-8"), path.name
        assert "_source_objectives_layout(layout, dungeon=True)" in source

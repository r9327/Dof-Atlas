"""Qt-free color and geometry tokens for the Organizer interface."""
from __future__ import annotations

from collections.abc import Mapping

UNITY_PALETTE = {
    "BG": "#151821",
    "BG_GRADIENT_START": "#253967",
    "SIDEBAR": "#19243F",
    "PANEL": "#1B2746",
    "PANEL_2": "#213154",
    "PANEL_HOVER": "#2C3C69",
    "PANEL_ACTIVE": "#344978",
    # Glass/overlay surfaces are semantic Unity roles, never per-page palettes.
    "LIST_SURFACE": "#15203B",
    "NAV_SURFACE": "#19264B",
    "SCROLL_SURFACE": "#151D32",
    "TOOLTIP_SURFACE": "#192657",
    "FIELD_SURFACE": "#141D37",
    "BORDER": "#475F89",
    "BORDER_SOFT": "#354966",
    "BORDER_CARD": "#617CA6",
    "BORDER_STRONG": "#7B9BC8",
    "TEXT": "#F1F6FB",
    "TEXT_SOFT": "#D9EAF2",
    "TEXT_MUTED": "#B8C6E3",
    "TEXT_DISABLED": "#8998B6",
    "GREEN": "#9FCE51",
    "GREEN_HOVER": "#B1DC64",
    "GREEN_DARK": "#497332",
    "GREEN_BORDER": "#94BA62",
    # Existing map-canvas paint colors, centralized without changing artwork.
    "MAP_GRID": "#182536",
    "MAP_OUTLINE": "#223044",
    "MAP_SELECTION": "#F8C84E",
    "MAP_LINK": "#A98222",
    "MAP_LINK_BORDER": "#FFE082",
    "MAP_LABEL": "#F2F6FF",
    "SHELL_GRADIENT": "qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #192657, stop:1 #151821)",
    "PANEL_GRADIENT": "qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #24395F, stop:1 #192657)",
    "ACTIVE_GRADIENT": "qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #6E9B41, stop:1 #497332)",
    # Semantic statuses already used throughout Atlas QSS. Their color
    # values live in the same Qt-free palette as the other Unity roles.
    "RED": "#D71920",
    "RED_HOVER": "#EF2028",
    "RED_DARK": "#9F1016",
    "YELLOW": "#D6B22D",
    "DANGER_PANEL": "#2A1118",
    "DANGER_TEXT": "#FFD6D9",
    "BADGE_BG": "#2A2B11",
    "BADGE_BORDER": "#7D8424",
    "BADGE_TEXT": "#C9D44C",
}


# Shared geometrical tokens for Qt theme and Unity skin. Keep the exact
# existing values: a style override must reach both layers without drift.
UNITY_RADII = {
    "RADIUS_XS": "4px",
    "RADIUS_SM": "6px",
    "RADIUS_MD": "8px",
    "RADIUS_LG": "10px",
    "RADIUS_XL": "12px",
}


# What each color does in the actual UI, not another color palette.
# Keep the darkStone component sprites and their original Qt state mapping.
# The gallery highlights the small, meaningful palette. Full technical
# variants remain available separately and never become a second theme.
# The exact frosted-glass intensity previously owned by Organizer is
# centralized here so the shell, global QSS and its preview cannot drift.
# This module stays Qt-free for the standalone Tk launcher.
# Approved optical glass strength across Unity panels, controls and hairlines.
# 16% of the original translucent delta: preserves readability and darkStone palette.
UNITY_GLASS_INTENSITY = 0.16

# Single gentle relief shared by all static demo surfaces.
UNITY_PANEL_SHADOW = {"blur": 17, "vertical": 5, "alpha": 135}


def unity_rgba(
    role: str, opacity: int, palette: Mapping[str, str] | None = None,
) -> str:
    """Qt-free equivalent of QColor('#RRGGBB') for QSS gradients."""
    colors = UNITY_PALETTE if palette is None else palette
    color = str(colors[role])
    try:
        if len(color) != 7 or not color.startswith("#"):
            raise ValueError(color)
        red, green, blue = (int(color[i:i + 2], 16) for i in (1, 3, 5))
    except ValueError:
        # QColor invalid-input semantics used by the previous Organizer code.
        red, green, blue = 0, 0, 0
    return f"rgba({red}, {green}, {blue}, {opacity})"


def unity_glass_gradient(
    top: str = "PANEL_ACTIVE", bottom: str = "PANEL_2", *,
    top_alpha: int = 180, bottom_alpha: int = 196,
    palette: Mapping[str, str] | None = None,
) -> str:
    """One formula for Unity Organizer glass, regardless of consumer."""
    alpha = lambda value: 255 - round((255 - value) * UNITY_GLASS_INTENSITY)
    return (
        "qlineargradient(x1:0,y1:0,x2:0,y2:1,"
        f"stop:0 {unity_rgba(top, alpha(top_alpha), palette)},"
        f"stop:1 {unity_rgba(bottom, alpha(bottom_alpha), palette)})"
    )


# QPainter-drawn UI glyphs and splash text use semantic Unity roles too.
# This is a role index, NOT an independent palette with arbitrary colors.
UNITY_PAINTED_UI_ROLES = {
    "splash.status": "TEXT_SOFT",
    "organizer.grip": "TEXT_MUTED",
    "organizer.favorite": "YELLOW",
    "organizer.favorite_idle": "TEXT_MUTED",
    "organizer.warning_outline": "TEXT_SOFT",
    "organizer.warning_fill": "YELLOW",
    "organizer.warning_detail": "BG",
    "organizer.refresh": "TEXT_SOFT",
    "organizer.action": "TEXT_SOFT",
    "organizer.action_fill": "TEXT_SOFT",
    "organizer.shadow": "BG",
    # World Map placeholder and planet glyph use the same Unity chrome roles.
    "world_scan.placeholder": "PANEL",
    "world_scan.planet_outline": "TEXT",
    "world_scan.planet_fill": "GREEN_DARK",
}


def unity_painted_ui_color(
    name: str, overrides: Mapping[str, str] | None = None,
) -> str:
    """Resolve painter colors through the same canonical Unity token map."""
    return resolve_unity_colors(overrides)[UNITY_PAINTED_UI_ROLES[name]]


# Spacing, fonts and sizes have ONE Qt-free source for both the
# application QSS and the real QWidget layouts, with no layout redesign.
UNITY_SPACING_PX = {
    "xxs": 2, "xs": 4, "sm": 6, "md": 8,
    "lg": 10, "xl": 14, "2xl": 20, "3xl": 24,
}

# Rich text headings and Character score keep their existing pixel sizes.
# Only the token registry owns these typographic measurements.
UNITY_CONTENT_TYPOGRAPHY_PX = {
    "quest_h1": 22,
    "quest_h2": 15,
    "quest_h3": 13,
    "character_score_compact": 18,
    "character_score_regular": 23,
}

UNITY_TYPOGRAPHY = {
    # Approved local font families, with standard system fallbacks.
    "FONT_FAMILY": '"Lexend", "Segoe UI", Arial',
    "FONT_BODY": "12px",
    "FONT_SMALL": "11px",
    "FONT_TITLE": "18px",
    "FONT_SECTION": "14px",
    "FONT_BADGE": "10px",
    "FONT_CONTENT_H1": f'{UNITY_CONTENT_TYPOGRAPHY_PX["quest_h1"]}px',
    "FONT_CONTENT_H2": f'{UNITY_CONTENT_TYPOGRAPHY_PX["quest_h2"]}px',
    "FONT_CONTENT_H3": f'{UNITY_CONTENT_TYPOGRAPHY_PX["quest_h3"]}px',
    "FONT_CHARACTER_SCORE_COMPACT": f'{UNITY_CONTENT_TYPOGRAPHY_PX["character_score_compact"]}px',
    "FONT_CHARACTER_SCORE_REGULAR": f'{UNITY_CONTENT_TYPOGRAPHY_PX["character_score_regular"]}px',
}

UNITY_SIZES_PX = {
    "control_compact": 24,
    "control_normal": 32,
    "control_large": 40,
    "top_nav_height": 58,
    "top_nav_control_height": 32,
    "icon_small": 16,
    "icon_normal": 20,
    "icon_large": 24,
    "icon_xlarge": 32,
}

# same values. These are reference viewport sizes, not global widget scaling.
# Layout metrics specify reusable relationships, not compulsory fixed panel
# widths. Specific content (maps, equipment grids) can require exceptions.
# Counts are not pixel sizes and must remain distinct from geometry tokens.
# The Qt-free index keeps source images, copied quantities and nested drawers
# The four reference sizes are calibration points, NOT forced window sizes.
# Layout geometry interpolates smoothly between them. Do not resize text,
# icons, checkboxes, buttons or menu rows proportionally with the window.
# These remain semantic control roles, regardless of the viewport.
# Optional, *only* for collections of independent cards. Never use these
# breakpoints to reorder a page's structural modules, controls or submenus.
_ORGANIZER_MODE_BUTTON_WIDTH = 170
_ORGANIZER_PANEL_GUTTER = 8

UNITY_ORGANIZER_METRICS_PX = {
    # Preserved module-specific geometry, now visible in the global UI index.
    "card_padding": 12,
    "card_spacing": 10,
    "button_height": 30,
    "input_height": UNITY_SIZES_PX["control_normal"],
    "key_badge_height": 22,
    "key_badge_min_width": 34,
    "favorite_chip_height": 28,
    "character_slot_height": 36,
    "stop_button_height": 34,
    "mode_switch_width": 2 * _ORGANIZER_MODE_BUTTON_WIDTH + _ORGANIZER_PANEL_GUTTER,
    "mode_button_width": _ORGANIZER_MODE_BUTTON_WIDTH,
    "zaap_panel_min_width": 220,
    "refresh_button_width": 32,
    "speed_caption_width": 52,
    "speed_legacy_width": 78,
    "root_margin_left": 14,
    "root_margin_top": 12,
    "root_margin_right": 14,
    "root_margin_bottom": 20,
    "panel_gutter": _ORGANIZER_PANEL_GUTTER,
    # Existing visual constraints in Organizer UI; no Macro/Zaap behavior.
    "control_panel_height": 146,
    "key_badge_width": 52,
    "speed_row_gap": 4,
    "root_spacing": 12,
    "slot_name_height": UNITY_SIZES_PX["control_compact"],
    "slot_indicator_width": UNITY_SIZES_PX["icon_small"],
    "slot_horizontal_spacing": 8,
    "slot_vertical_spacing": 6,
}



def resolve_unity_colors(
    overrides: Mapping[str, str] | None = None,
) -> dict[str, str]:
    """Overlay preview colors on the application palette."""
    colors = dict(UNITY_PALETTE)
    if overrides:
        colors.update(overrides)
    return colors

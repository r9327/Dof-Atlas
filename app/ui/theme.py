from __future__ import annotations

from collections.abc import Mapping
from functools import lru_cache

from app.ui.organizer_style import ORGANIZER_STYLE_TEMPLATE
from app.ui.unity_palette import (
    UNITY_GLASS_INTENSITY,
    UNITY_RADII,
    UNITY_SIZES_PX,
    UNITY_SPACING_PX,
    UNITY_TYPOGRAPHY,
    resolve_unity_colors,
    unity_glass_gradient,
)
from app.ui.unity_skin import unity_skin_stylesheet

PALETTE = resolve_unity_colors()
TYPOGRAPHY = dict(UNITY_TYPOGRAPHY)
SPACING = {
    f"SPACE_{name.upper()}": f"{px}px"
    for name, px in UNITY_SPACING_PX.items()
}


SIZES = {
    **UNITY_RADII,
    "CONTROL_HEIGHT_COMPACT": f'{UNITY_SIZES_PX["control_compact"]}px',
    "CONTROL_HEIGHT_COMPACT_CONTENT": f'{UNITY_SIZES_PX["control_compact"] - 2}px',
    "CONTROL_HEIGHT": f'{UNITY_SIZES_PX["control_normal"]}px',
    "CONTROL_HEIGHT_LARGE": f'{UNITY_SIZES_PX["control_large"]}px',
    "ICON_SIZE_SMALL": f'{UNITY_SIZES_PX["icon_small"]}px',
    "ICON_SIZE_NORMAL": f'{UNITY_SIZES_PX["icon_normal"]}px',
    "ICON_SIZE_LARGE": f'{UNITY_SIZES_PX["icon_large"]}px',
    "ICON_SIZE_XLARGE": f'{UNITY_SIZES_PX["icon_xlarge"]}px',
    "TOP_NAV_HEIGHT": f'{UNITY_SIZES_PX["top_nav_height"]}px',
    "TOP_NAV_CONTROL_HEIGHT": f'{UNITY_SIZES_PX["top_nav_control_height"]}px',
}

THEME_TOKENS = {**PALETTE, **TYPOGRAPHY, **SPACING, **SIZES}

# Transitional aliases let existing module selectors preserve their layout
# while their rendered colors already follow the home-page palette. New QSS
# should use semantic @TOKENS directly; aliases can then shrink over time.
LEGACY_COLOR_ROLES = {
    "#5D512D": "BORDER_STRONG",
    "#1C1A12": "PANEL_2",
    "#101E2F": "PANEL_HOVER",
    "#D7E0EE": "TEXT_SOFT",
    "#16263A": "PANEL_HOVER",
    "#334761": "BORDER_STRONG",
    "#F0444B": "RED_HOVER",
    "#FF6167": "RED_HOVER",
    "#09121F": "PANEL_2",
    "#122139": "PANEL_HOVER",
    "#D6DFEB": "TEXT_SOFT",
    "#2A1118": "DANGER_PANEL",
    "#FFD6D9": "DANGER_TEXT",
    "#0A121D": "PANEL",
    "#64748B": "TEXT_DISABLED",
    "#344B66": "BORDER_STRONG",
    "#09111D": "PANEL",
    "#0D1827": "PANEL",
    "#2A3A51": "BORDER_STRONG",
    "#0A1320": "PANEL",
    "#101C2B": "PANEL_HOVER",
    "#0A4F32": "GREEN_DARK",
    "#10243A": "PANEL_ACTIVE",
    "#DCE5F2": "TEXT_SOFT",
    "#10301F": "PANEL_ACTIVE",
    "#10B981": "GREEN",
    "#0B7F3D": "GREEN_DARK",
    "#08111D": "SIDEBAR",
    "#334B66": "BORDER_STRONG",
    "#344863": "BORDER_STRONG",
    "#49617F": "TEXT_MUTED",
    "#2A2B11": "BADGE_BG",
    "#7D8424": "BADGE_BORDER",
    "#C9D44C": "BADGE_TEXT",
    "#D7DDD8": "TEXT_SOFT",
    "#13243A": "PANEL_HOVER",
    "#F2F6FF": "TEXT",
    "#101A28": "PANEL_2",
    "#9AA8BA": "TEXT_MUTED",
    "#16C766": "GREEN",
    "#F8C84E": "YELLOW",
    "#6EE7A8": "GREEN",
    "#07110C": "BG",
    "#0D1724": "PANEL",
    "#223044": "BORDER",
    "#182536": "BORDER_SOFT",
    "#58C878": "GREEN",
    "#10141D": "PANEL",
    "#F1F4FB": "TEXT",
    "#303847": "BORDER",
    "#1A202B": "PANEL_HOVER",
    "#2E7445": "GREEN_BORDER",
    "#6F4BB6": "GREEN",
    "#0B0F17": "BG",
    "#E7BF63": "YELLOW",
    "#2B3341": "BORDER",
    "#9CA5B4": "TEXT_MUTED",
    "#5E3D93": "GREEN_BORDER",
    "#8C95A3": "TEXT_MUTED",
    "#262D3A": "BORDER",
    "#AEB7C6": "TEXT_MUTED",
    "#242B37": "BORDER_SOFT",
    "#202733": "BORDER_SOFT",
    "#68717E": "TEXT_DISABLED",
    "#A78BDA": "GREEN",
    "#C9D0DC": "TEXT_SOFT",
    "#D9DFEB": "TEXT_SOFT",
    "#DFE6F3": "TEXT_SOFT",
    "#E0B75A": "YELLOW",
    "#7F5BC5": "GREEN_DARK",
    "#727B88": "TEXT_DISABLED",
    "#E8EDF7": "TEXT_SOFT",
    "#EEE7FB": "TEXT",
    "#080B12": "BG",
    "#33D46F": "GREEN",
    "#465166": "BORDER_STRONG",
    "#343B46": "BORDER_STRONG",
    "#29313F": "BORDER",
    "#28303D": "BORDER",
    "#27303D": "BORDER",
    "#252C38": "BORDER_SOFT",
    "#24183D": "PANEL_ACTIVE",
    "#202833": "BORDER",
    "#171D27": "PANEL_HOVER",
    "#141821": "PANEL_2",
    "#121720": "PANEL_2",
    "#0D1118": "PANEL",
    "#0C1118": "PANEL",
    "#687482": "TEXT_DISABLED",
    "#F5F0FF": "TEXT",
}

LEGACY_LITERAL_ALIASES = {
    "rgba(52, 142, 78, 0.20)": "rgba(159, 197, 40, 0.20)",
    "rgba(52, 142, 78, 0.28)": "rgba(159, 197, 40, 0.28)",
}


_STYLE_TEMPLATE = r"""
QMainWindow,
QWidget {
    background: @BG;
    color: @TEXT;
    font-family: @FONT_FAMILY;
    font-size: @FONT_BODY;
}

QLabel {
    background: transparent;
    color: @TEXT;
}

QScrollBar:vertical {
    background: @PANEL;
    width: 8px;
    margin: 0px;
    border: none;
    border-radius: @RADIUS_XS;
}

QScrollBar::handle:vertical {
    background: @BORDER_CARD;
    min-height: 26px;
    border-radius: @RADIUS_XS;
}

QScrollBar::handle:vertical:hover {
    background: @BORDER_STRONG;
}

QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    background: transparent;
    border: none;
    height: 0px;
}

QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {
    background: transparent;
    border: none;
}

#MutedLabel {
    color: @TEXT_MUTED;
    font-size: @FONT_SMALL;
}

#organizerPage,
#OrganizerPage {
    background: @BG;
}

#PageTitle {
    color: @TEXT;
    font-size: @FONT_TITLE;
    font-weight: 800;
    letter-spacing: 0px;
    padding: 0px;
    border: none;
}

#TitleAccent {
    background: @GREEN;
    border-radius: 2px;
}

#card {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 @GLASS_PANEL_TOP, stop:1 @GLASS_PANEL_BOTTOM);
    border: 1px solid @BORDER_SOFT;
    border-top: 1px solid @GLASS_HAIRLINE;
    border-radius: @RADIUS_MD;
}

#cardTitle {
    color: @TEXT;
    font-size: @FONT_SECTION;
    font-weight: 700;
    letter-spacing: 0px;
    padding: 0px;
}

#CardTitleAccent {
    background: @GREEN;
    border-radius: 1px;
}

#runtimeStatusActive,
#runtimeStatusInactive,
#RuntimeStatusDot {
    border: none;
    border-radius: 4px;
}

#runtimeStatusActive {
    background: @GREEN;
}

#runtimeStatusInactive,
#RuntimeStatusDot {
    background: @RED;
}

#CompactLabel {
    color: @TEXT;
    font-size: @FONT_BODY;
    padding: 0px;
}

#inputField,
#comboField {
    background: @PANEL_2;
    border: 1px solid @BORDER;
    border-radius: @RADIUS_SM;
    color: @TEXT;
}

#inputField,
#comboField {
    min-height: @CONTROL_HEIGHT_COMPACT;
    padding: 0px @SPACE_LG;
    selection-background-color: @GREEN_DARK;
    selection-color: @TEXT;
}

#inputField:focus,
#comboField:focus {
    background: @PANEL_HOVER;
    border-color: @GREEN;
}

#organizerPage #inputField,
#organizerPage #comboField {
    min-height: 30px;
    max-height: 30px;
    padding: 0px 10px;
}

QPushButton, QToolButton {
    background: @PANEL_2;
    color: @TEXT;
    border: 1px solid @BORDER;
    border-radius: @RADIUS_SM;
    padding: @SPACE_XXS @SPACE_LG;
    min-height: 22px;
}

QPushButton[atlasCompactButton="true"] {
    padding-top: 0;
    padding-bottom: 0;
}

QPushButton:hover, QToolButton:hover {
    background: @PANEL_HOVER;
    border-color: @BORDER_STRONG;
}

QPushButton:pressed, QToolButton:pressed {
    background: @PANEL_ACTIVE;
    border-color: @GREEN_BORDER;
    color: @GREEN;
}

QPushButton:disabled, QToolButton:disabled {
    background: @PANEL;
    border-color: @BORDER_SOFT;
    color: @TEXT_DISABLED;
}

#primaryButton,
#ActiveButton,
#PrimaryActionButton,
#secondaryButton,
#SecondaryButton {
    font-size: @FONT_SMALL;
    text-align: left;
    padding-left: @SPACE_LG;
    padding-right: @SPACE_MD;
}

#primaryButton,
#PrimaryActionButton {
    background: @PANEL_2;
    border-color: @BORDER_CARD;
    color: @TEXT;
    font-weight: 700;
}

#primaryButton:hover,
#PrimaryActionButton:hover {
    background: @PANEL_HOVER;
    border-color: @GREEN_BORDER;
    color: @GREEN;
}

#primaryButton:pressed,
#PrimaryActionButton:pressed,
#primaryButton:checked,
#PrimaryActionButton:checked {
    background: @PANEL_ACTIVE;
    border-color: @GREEN_BORDER;
    color: @GREEN;
}

#ActiveButton {
    background: @PANEL_ACTIVE;
    border-color: @BORDER_CARD;
    border-bottom: 2px solid @GREEN;
    color: @GREEN;
    font-weight: 700;
}

#ActiveButton:hover,
#ActiveButton:pressed {
    background: @PANEL_HOVER;
    color: @GREEN_HOVER;
}

#ActiveButton:focus {
    border-color: @TEXT_SOFT;
    border-bottom-color: @GREEN;
}

#secondaryButton,
#SecondaryButton {
    background: @PANEL_2;
    border-color: @BORDER;
    color: @TEXT_SOFT;
    font-weight: 600;
}

#secondaryButton:hover,
#SecondaryButton:hover {
    background: @PANEL_HOVER;
    border-color: @GREEN_BORDER;
    color: @TEXT;
}

#SecondaryButton:checked,
#secondaryButton:checked {
    background: @PANEL_ACTIVE;
    border-color: @GREEN_BORDER;
    color: @GREEN;
}

#SecondaryButton:checked:hover,
#secondaryButton:checked:hover {
    background: @PANEL_HOVER;
    border-color: @GREEN;
    color: @GREEN_HOVER;
}

#SecondaryButton:pressed,
#secondaryButton:pressed {
    background: @PANEL_ACTIVE;
    border-color: @GREEN_BORDER;
    color: @GREEN;
}

#segmentedButton,
#segmentedButtonActive {
    background: @PANEL_2;
    border-color: @BORDER;
    color: @TEXT_SOFT;
    font-weight: 600;
}

#segmentedButton,
#segmentedButtonActive {
    border: 1px solid @BORDER;
    text-align: center;
    padding: 0px 8px;
}

#segmentedButton:hover {
    background: @PANEL_HOVER;
    border-color: @BORDER_STRONG;
}

#segmentedButtonActive {
    background: @PANEL_ACTIVE;
    border-color: @GREEN_BORDER;
    color: @GREEN;
}

#segmentedButtonActive {
    font-weight: 700;
}

#segmentedButtonActive:hover {
    background: @PANEL_HOVER;
    border-color: @GREEN_HOVER;
    color: @GREEN_HOVER;
}

#dangerButton,
#DangerButton {
    background: @PANEL_2;
    border-color: @RED;
    color: @RED_HOVER;
    font-size: @FONT_BODY;
    font-weight: 700;
    text-align: center;
    padding-left: 8px;
    padding-right: 8px;
}

#dangerButton:hover,
#DangerButton:hover {
    background: @PANEL_HOVER;
    border-color: @RED_HOVER;
    color: @RED_HOVER;
}

#dangerButton:pressed,
#DangerButton:pressed {
    background: @PANEL_ACTIVE;
    border-color: @RED;
    color: @TEXT;
}

#primaryButton:disabled,
#ActiveButton:disabled,
#PrimaryActionButton:disabled,
#secondaryButton:disabled,
#SecondaryButton:disabled,
#segmentedButton:disabled,
#segmentedButtonActive:disabled,
#dangerButton:disabled,
#DangerButton:disabled {
    background: @PANEL;
    border-color: @BORDER_SOFT;
    color: @TEXT_DISABLED;
}

#keyBadge {
    background: @PANEL_2;
    border: 1px solid @BORDER_SOFT;
    border-radius: 5px;
    color: @TEXT;
    font-size: 10px;
    font-weight: 700;
    padding: 0px 5px;
    text-align: center;
    min-width: 34px;
    min-height: 20px;
    max-height: 20px;
}

#keyBadge:hover {
    background: @PANEL_HOVER;
    border-color: @GREEN;
}

#iconButton {
    background: @PANEL_2;
    border: 1px solid @BORDER;
    border-radius: @RADIUS_SM;
    color: @TEXT;
    font-size: 14px;
    font-weight: 800;
    padding: 0px;
    text-align: center;
}

#iconButton:hover {
    background: @PANEL_HOVER;
    border-color: @BORDER_STRONG;
    color: @TEXT;
}

#iconButtonDanger {
    background: transparent;
    border: 1px solid transparent;
    border-radius: 7px;
    color: @TEXT_SOFT;
    font-size: 10px;
    font-weight: 800;
    padding: 0px;
    text-align: center;
}

#iconButtonDanger:hover {
    background: @DANGER_PANEL;
    border-color: @RED;
    color: @DANGER_TEXT;
}

#characterSlot {
    background: @PANEL_2;
    border: 1px solid @BORDER_SOFT;
    border-radius: 7px;
    margin: 0px;
}

#characterSlot:hover {
    background: @PANEL_HOVER;
    border-color: @BORDER_STRONG;
}

#characterSlotEmpty {
    background: @PANEL;
    border: 1px solid @BORDER_SOFT;
    border-radius: 7px;
    margin: 0px;
}

#characterSlotEmpty:hover {
    background: @PANEL;
    border-color: @BORDER_STRONG;
}

#characterSlotMissing {
    background: @PANEL;
    border: 1px solid @BORDER_SOFT;
    border-radius: 7px;
    margin: 0px;
}

#characterSlotMissing:hover {
    background: @PANEL_HOVER;
    border-color: @BORDER_STRONG;
}

#characterSlotDragging {
    background: @GREEN_DARK;
    border: 1px solid @GREEN;
    border-radius: 7px;
    margin: 0px;
}

#characterSlotDropTarget {
    background: @PANEL_ACTIVE;
    border: 1px dashed @GREEN;
    border-radius: 7px;
    margin: 0px;
}

#EmptySlotAdd {
    color: @GREEN;
    font-size: 17px;
    font-weight: 400;
}

#DragHandle {
    background: transparent;
    border: none;
    color: @TEXT_MUTED;
    font-size: 15px;
    font-weight: 800;
    padding: 0px;
}

#DragHandle:hover {
    color: @GREEN;
}

#ZaapSuggestionPopup {
    background: @PANEL_2;
    border: 1px solid @GREEN;
    border-radius: @RADIUS_SM;
    padding: 4px;
}

#ZaapSuggestionPopup::item {
    color: @TEXT_SOFT;
    padding: 5px 8px;
    min-height: 25px;
    border-radius: @RADIUS_XS;
    border-bottom: 1px solid @BORDER_SOFT;
}

#ZaapSuggestionPopup::item:selected,
#ZaapSuggestionPopup::item:hover {
    background: @PANEL_ACTIVE;
    color: @TEXT;
}

#ZaapFavoritesRow {
    background: transparent;
}

#favoriteChip {
    background: @PANEL;
    border: 1px solid @BORDER;
    border-radius: 7px;
    min-height: 26px;
    max-height: 26px;
}

#favoriteChipStar {
    background: transparent;
    color: @GREEN;
    border: none;
    border-radius: 0px;
    padding: 0px;
    font-size: @FONT_BODY;
    font-weight: 800;
}

#favoriteChip:hover,
#favoriteChipStar:hover {
    background: @PANEL_ACTIVE;
    border-color: @GREEN;
    color: @TEXT;
}

#favoriteChipName {
    background: transparent;
    color: @TEXT_SOFT;
    border: none;
    border-radius: 0px;
    padding: 0px;
    font-size: @FONT_SMALL;
    font-weight: 700;
    text-align: left;
}

#favoriteChipName:hover {
    background: transparent;
    border: none;
    color: @TEXT;
}

#Divider {
    background: @BORDER_SOFT;
    border: none;
}

QFrame[guideMetricDrawer="true"] {
    background: qlineargradient(x1:0,y1:0,x2:0,y2:1,
        stop:0 @GLASS_PANEL_TOP,stop:1 @GLASS_PANEL_BOTTOM);
    border: 1px solid @BORDER_SOFT;
    border-top: 1px solid @GLASS_HAIRLINE;
    border-radius: @RADIUS_MD;
}
"""


# The scoped Organizer CSS is part of the same global Qt stylesheet, never
# a local page override. It keeps all approved geometry and effects.
_STYLE_TEMPLATE += "\n" + ORGANIZER_STYLE_TEMPLATE


def _soft_alpha(color: str, alpha: str) -> str:
    """Generate a light QSS tint from the current Unity semantic color.

    Unsupported override formats pass through unchanged rather than breaking
    previews; the canonical PANEL_HOVER/BORDER_SOFT values are #RRGGBB.
    """
    value = str(color)
    if len(value) == 7 and value.startswith("#"):
        try:
            channels = tuple(int(value[index:index + 2], 16) for index in (1, 3, 5))
        except ValueError:
            pass
        else:
            return f"rgba({channels[0]}, {channels[1]}, {channels[2]}, {alpha})"
    return value


def _render_theme_template(
    template: str,
    overrides: Mapping[str, str] | None = None,
) -> str:
    """Render any application/module QSS through the shared semantic tokens."""

    tokens = dict(THEME_TOKENS)
    if overrides:
        unknown = sorted(set(overrides) - set(tokens))
        if unknown:
            raise KeyError(f"Unknown theme token(s): {', '.join(unknown)}")
        tokens.update({key: str(value) for key, value in overrides.items()})
    # Derived translucent roles track palette overrides automatically. A
    # subtle glass treatment must not become a second hard-coded gray palette.
    tokens["GLASS_SUBTLE_SURFACE"] = _soft_alpha(tokens["PANEL_HOVER"], "0.05")
    tokens["GLASS_SUBTLE_BORDER"] = _soft_alpha(tokens["BORDER_SOFT"], "0.18")
    # Small optical glint (16% edge), not a full iOS-style backdrop blur.
    # Blue-panel opacity remains high: stars are not smeared or washed out.
    tokens["GLASS_HAIRLINE"] = _soft_alpha(
        tokens["TEXT_SOFT"], f"{UNITY_GLASS_INTENSITY:.2f}"
    )
    tokens["GLASS_PANEL_TOP"] = _soft_alpha(tokens["PANEL_2"], "0.82")
    tokens["GLASS_PANEL_BOTTOM"] = _soft_alpha(tokens["PANEL"], "0.88")
    tokens["GLASS_SECTION_TOP"] = tokens["GLASS_PANEL_TOP"]
    tokens["GLASS_SECTION_BOTTOM"] = tokens["GLASS_PANEL_BOTTOM"]
    # The exact same Unity glass gradient is consumed by Organizer and the
    # global stylesheet. All three derive from canonical theme overrides.
    tokens["GLASS_BUTTON"] = unity_glass_gradient(palette=tokens)
    tokens["GLASS_HOVER"] = unity_glass_gradient(
        "PANEL_HOVER", "PANEL_ACTIVE",
        top_alpha=199, bottom_alpha=206, palette=tokens,
    )
    tokens["GLASS_GREEN"] = unity_glass_gradient(
        "GREEN_DARK", "GREEN_DARK",
        top_alpha=196, bottom_alpha=218, palette=tokens,
    )
    style = str(template)
    for literal, role in LEGACY_COLOR_ROLES.items():
        token = f"@{role}"
        style = style.replace(literal, token).replace(literal.lower(), token)
    for literal, replacement in LEGACY_LITERAL_ALIASES.items():
        style = style.replace(literal, replacement)
    for key in sorted(tokens, key=len, reverse=True):
        style = style.replace(f"@{key}", tokens[key])
    return style


@lru_cache(maxsize=192)
def _render_static_theme_template(template: str) -> str:
    return _render_theme_template(template)


def render_theme_template(
    template: str,
    overrides: Mapping[str, str] | None = None,
) -> str:
    """Render QSS, caching immutable templates while validating overrides."""

    if overrides:
        return _render_theme_template(template, overrides)
    return _render_static_theme_template(str(template))


def clear_theme_cache() -> None:
    _render_static_theme_template.cache_clear()


def atlas_stylesheet(overrides: Mapping[str, str] | None = None) -> str:
    """Render the application stylesheet from one shared token map.

    ``overrides`` is intentionally small and optional; it lets previews and
    future theme variants change the whole application without rewriting QSS.
    """

    style = render_theme_template(_STYLE_TEMPLATE, overrides)
    if not overrides:
        return style + "\n" + unity_skin_stylesheet()
    # Preview variants must use the same tokens in the Unity widget layer.
    # The regular stylesheet still shares the original cached path.
    return style + "\n" + unity_skin_stylesheet(overrides)

"""Rich text, links and images of one Guide sheet."""
from __future__ import annotations

import html
import re
from urllib.parse import quote, unquote
from functools import lru_cache
from pathlib import Path
from typing import Any

from PySide6.QtCore import QSize, Qt, QUrl
from PySide6.QtGui import QCursor, QDesktopServices, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QLabel,
    QToolTip,
    QVBoxLayout,
    QWidget,
)

from app.core.item_artwork import item_icon_path
from app.core.map_coordinates import BRACKETED_POSITION_RE, normalize_coordinate_pair
from app.modules.encyclopedia.services.guide_atlas_worlds import AWAY
from app.modules.encyclopedia.views.guide_ultime_manual_view import (
    GuideUltimeManualCard,
)
from app.ui.components import (
    AtlasImagePopup, exec_transient_dialog,
)
from app.constants import DATA_DIR
from app.ui.theme import PALETTE
from app.ui.unity_palette import (
    UNITY_GUIDE_READING_METRICS_PX as GUIDE_READING_METRICS,
)
from app.ui.entity_link_roles import (
    ENTITY_LINK_COLOR_ROLES, GUIDE_SOURCE_HIGHLIGHT_COLOR_ROLES,
    entity_text_markup, entity_link_markup,
)



REVIEW_LINK = "atlas-review:"


def show_review_reason(label: QLabel) -> None:
    """Hovering the "*" of a line says why it is there."""
    label.linkHovered.connect(lambda href: QToolTip.showText(
        QCursor.pos(), unquote(href.removeprefix(REVIEW_LINK)), label) if href.startswith(REVIEW_LINK) else None)


@lru_cache(maxsize=512)
def _guide_entity_icon_path(kind: str, game_id: int) -> Path | None:
    """Resolve only packaged, typed game IDs; never fetch a remote image."""
    from app.core.entity_identity import canonical_entity_key

    try:
        identity = canonical_entity_key(kind, game_id)
    except ValueError:
        return None
    entity_kind, canonical_id = identity.split(":", 1)
    if entity_kind == "item":
        artwork = item_icon_path(game_id)
        return Path(artwork) if artwork else None
    if entity_kind == "profession":
        folders = (DATA_DIR / "images" / "misc" / "jobs",)
    elif entity_kind in {"monster", "boss", "dungeon", "npc", "quest", "achievement"}:
        # Optional shipped directories are treated as absent, never fabricated.
        folders = (DATA_DIR / "images" / f"{entity_kind}s",)
    else:
        return None
    for folder in folders:
        path = folder / f"{canonical_id}.png"
        if path.is_file():
            return path
    return None


class _GuideZoomableSourceImage(QLabel):
    """Thumbnail preserving original pixels for a click-to-zoom Qt popup."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("GuideManualSourceImage")
        self.setCursor(Qt.PointingHandCursor)
        self.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        self._full_source_pixmap = QPixmap()

    def set_source_pixmap(self, pixmap: QPixmap, alt: str) -> None:
        if pixmap.isNull():
            self.setText("Illustration source non affichable : " + alt)
            return
        self._full_source_pixmap = pixmap
        self.setPixmap(pixmap.scaled(
            QSize(
                GUIDE_READING_METRICS["source_image_max_width"],
                GUIDE_READING_METRICS["source_image_max_height"],
            ),
            Qt.KeepAspectRatio, Qt.SmoothTransformation,
        ))
        self.setToolTip("Cliquer pour agrandir · " + alt)
        self.setAccessibleName("Agrandir l'illustration : " + alt)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.LeftButton and not self._full_source_pixmap.isNull():
            self.open_zoom()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def open_zoom(self) -> None:
        if self._full_source_pixmap.isNull():
            return
        dialog = AtlasImagePopup(
            self._full_source_pixmap, self,
            title="Illustration du guide · zoom", interactive_zoom=True,
        )
        exec_transient_dialog(dialog)


def copy_source_link(href: str) -> None:
    """A source link only copies its text; it never opens a browser."""
    copied = GuideUltimeManualCard._copy_text_for_link(href)
    if copied:
        QApplication.clipboard().setText(copied)


class SourceTextCard(GuideUltimeManualCard):
    """Rich source text shared by every kind of Guide."""

    # Set by the concrete reader when it builds its widgets.
    card: dict[str, Any]
    index: int
    _continuous_source: bool

    def _display_position(self, raw_position: str) -> str:
        """Show one coordinate per contiguous map group for every shared guide."""
        value = str(raw_position or "").strip()
        key = self._position_key(value)
        if not key:
            return value
        if key == self._last_route_position_key:
            return ""
        self._last_route_position_key = key
        return value

    @staticmethod
    def _inline_source_item_images(rendered: str, source_action: Any) -> str:
        """Decorate verified source item links with existing local item images.

        Only an explicit numeric item ID and a matching already-clickable name
        qualify. Missing artwork keeps the exact text/link unchanged; never
        infer an ID from prose or place image URLs from imported source data.
        """
        if not isinstance(source_action, dict):
            return rendered
        items = source_action.get("items")
        if not isinstance(items, list):
            return rendered
        for item in items[:6]:
            if not isinstance(item, dict):
                continue
            item_id, name = item.get("item_id"), item.get("name")
            if type(item_id) is not int or item_id <= 0 or not isinstance(name, str):
                continue
            href = html.escape(f"item-copy:{quote(name, safe='')}", quote=True)
            anchor = f'<a href="{href}"'
            if anchor not in rendered:
                continue
            path = _guide_entity_icon_path("item", item_id)
            if path is None:
                continue
            icon = f'<img src="{html.escape(path.as_uri(), quote=True)}" width="16" height="16" alt="" /> '
            rendered = rendered.replace(anchor, icon + anchor, 1)
        return rendered

    @staticmethod
    def _source_item_kinds(source_action: Any) -> tuple[tuple[str, str], ...]:
        """Use explicit source categories; unknown items remain regular items."""
        if not isinstance(source_action, dict):
            return ()
        items = source_action.get("items")
        if not isinstance(items, list):
            return ()
        result: list[tuple[str, str]] = []
        for item in items:
            if not isinstance(item, dict):
                continue
            name = item.get("name")
            kind = item.get("item_type")
            if isinstance(name, str) and name.strip() and isinstance(kind, str) and kind in {
                "item", "resource", "equipment"
            }:
                result.append((name.strip(), "equipment" if kind == "equipment" else "item"))
        return tuple(result)

    @staticmethod
    def _source_monster_entity_links(
        source_action: Any,
    ) -> tuple[tuple[str, str, int], ...]:
        """Only source-confirmed game IDs can point to the Bestiary.

        The Bestiary will resolve the family from the monster ID itself.
        Never guess identity from an action title or a combat checkbox.
        """
        if not isinstance(source_action, dict):
            return ()
        monsters = source_action.get("monsters")
        if not isinstance(monsters, list):
            return ()
        links: list[tuple[str, str, int]] = []
        for monster in monsters:
            if not isinstance(monster, dict):
                continue
            name = monster.get("name")
            monster_id = monster.get("monster_id")
            boss_id = monster.get("boss_id")
            if not isinstance(name, str) or not name.strip():
                continue
            if type(boss_id) is int and boss_id > 0 and monster_id is None:
                links.append((name.strip(), "boss", boss_id))
            elif type(monster_id) is int and monster_id > 0 and boss_id is None:
                links.append((name.strip(), "monster", monster_id))
        return tuple(links)

    def _copy_link_target(self, href: str) -> None:
        # Keep item names and /travel copy behavior independent of Bestiary.
        match = re.fullmatch(r"atlas-entity:(monster|boss|quest|achievement):([1-9]\d{0,9})", str(href or ""))
        if match and int(match.group(2)) <= 2**31 - 1:
            kind, entity_id = match.group(1), int(match.group(2))
            if kind == "quest":
                self.questRequested.emit(
                    entity_id, str(self.card.get("manual_stage_id") or ""), self.index,
                )
            else:
                self.entityRequested.emit(kind, entity_id)
            return
        if str(href or "").startswith("https://"):
            # Imported pages render references without any web fallback.
            # Keep the existing behavior for non-imported cards only.
            if not self._continuous_source:
                QDesktopServices.openUrl(QUrl(str(href)))
            return
        super()._copy_link_target(href)

    def _set_clickable_text(self, label: QLabel, rendered: str) -> None:
        super()._set_clickable_text(label, rendered)
        if REVIEW_LINK in rendered:
            show_review_reason(label)

    @staticmethod
    def _source_rich_markup(
        runs: list[dict[str, Any]], *, local_entity_links: bool = True,
    ) -> str:
        """Source-authored spans, styled only through indexed Unity roles."""
        result: list[str] = []
        for run in runs:
            text = str(run["text"])
            role = str(run.get("role", "plain"))
            entity_id = run.get("entity_id")
            # Navigate only with an explicit typed source ID. The original
            # URL stays in the source snapshot, not in the reader markup.
            if type(entity_id) is int and 0 < entity_id <= 2**31 - 1:
                if local_entity_links and role in {"monster", "boss", "quest", "achievement"}:
                    result.append(entity_link_markup(
                        text, role, f"atlas-entity:{role}:{entity_id}", PALETTE,
                    ))
                    continue
                if role in {"item", "equipment"} and text.strip():
                    result.append(entity_link_markup(
                        text, role, f"item-copy:{quote(text.strip(), safe='')}", PALETTE,
                    ))
                    continue
            if role == "position":
                position = BRACKETED_POSITION_RE.fullmatch(text.strip())
                target = normalize_coordinate_pair(*position.groups()) if position else None
                if target is not None:
                    result.append(entity_link_markup(
                        text, "position", f"travel-copy:{target}", PALETTE,
                    ))
                    continue
            if role == AWAY:  # another world, or an unsure one: shown, never offered for /travel
                result.append(f"<b>{html.escape(text)}</b>")
                continue
            if role == "review":
                # The mark is a link only so that hovering it says why.
                reason = quote(str(run.get("why") or ""), safe="")
                result.append(f'<a href="{REVIEW_LINK}{reason}" style="color:{PALETTE["GUIDE_REVIEW"]};'
                              f'text-decoration:none;"><b>{html.escape(text)}</b></a>')
                continue
            highlight = GUIDE_SOURCE_HIGHLIGHT_COLOR_ROLES.get(role)
            if role == "warning":
                highlight = "DANGER_TEXT"
            if role == "plain" or highlight is not None:
                # Authored highlighting also applies inside a coordinate link.
                coordinate_palette = PALETTE if highlight is None else {
                    ENTITY_LINK_COLOR_ROLES["position"]: PALETTE[highlight],
                }
                pieces: list[str] = []
                cursor = 0
                for match in re.finditer(
                    r"\[(?:zaap:\s*)?\s*(-?\d+)\s*,\s*(-?\d+)\s*\]", text, re.I
                ):
                    pieces.append(html.escape(text[cursor:match.start()]))
                    target = normalize_coordinate_pair(*match.groups())
                    pieces.append(
                        entity_link_markup(match.group(), "position",
                                           f"travel-copy:{target}", coordinate_palette)
                        if target is not None else html.escape(match.group())
                    )
                    cursor = match.end()
                pieces.append(html.escape(text[cursor:]))
                mark = "".join(pieces)
                if highlight is not None:
                    mark = f'<span style="color:{PALETTE[highlight]};">{mark}</span>'
            else:
                mark = entity_text_markup(text, role, PALETTE)
            result.append(mark)
        # QLabel rich text collapses raw newlines into whitespace. The capture
        # already distinguishes authored <br> from ordinary DOM whitespace;
        # restore those breaks in HTML without altering source runs or links.
        return "".join(result).replace("\r\n", "\n").replace("\r", "\n").replace("\n", "<br/>")

    @staticmethod
    def _append_source_images(
        layout: QVBoxLayout, image_paths: tuple[str, ...], caption: str,
    ) -> None:
        if not image_paths:
            return
        # Reuse the existing asynchronous, clickable zoom viewer from Quêtes;
        # the shared Dev UI metrics own the small inline preview geometry.
        from app.modules.encyclopedia.views.guide_image_widgets import SolutionImageLabel

        size = (
            GUIDE_READING_METRICS["source_image_max_width"],
            GUIDE_READING_METRICS["source_image_max_height"],
        )
        for path in image_paths:
            layout.addWidget(
                SolutionImageLabel(
                    path, caption=caption, max_preview_size=size,
                ),
                0, Qt.AlignLeft,
            )

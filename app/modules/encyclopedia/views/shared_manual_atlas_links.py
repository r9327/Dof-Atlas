"""Clicks in an Atlas guide: a name copies itself, one arrow opens its sheet."""
from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import Any
from urllib.parse import quote

from app.core.map_coordinates import travel_command_from_link
from app.modules.encyclopedia.services.guide_next_position import NEXT_POSITIONS
from app.modules.encyclopedia.views.shared_manual_card_text import SourceTextCard
from app.ui.copied import copy_text, say
from app.ui.entity_link_roles import entity_link_markup
from app.ui.theme import PALETTE

ARROW = "↗"
COPIED_ROLES = frozenset({"quest", "achievement", "monster", "boss"})  # objects and positions already copy
READ_MS = 2500  # longer than "Copié": it says what was copied, or why nothing was


class StepLinks:
    """The links of one step, or of one list: a single arrow per sheet, where it is first named."""

    def __init__(self, has_sheet: Callable[[str, int], bool], opened_above: Iterable[tuple[str, int]] = ()) -> None:
        self._has_sheet = has_sheet
        self._opened = set(opened_above)

    def markup(self, runs: list[dict[str, Any]]) -> str:
        return "".join(self._one(run) for run in runs)

    def _one(self, run: dict[str, Any]) -> str:
        role, number, name = run.get("role"), run.get("entity_id"), str(run["text"]).strip()
        if role not in COPIED_ROLES or type(number) is not int or not name:
            return SourceTextCard._source_rich_markup([run], local_entity_links=False)
        copied = entity_link_markup(str(run["text"]), role, f"item-copy:{quote(name, safe='')}", PALETTE)
        kind = (role, number)
        if kind in self._opened or not self._has_sheet(role, number):
            return copied
        self._opened.add(kind)
        return f"{copied}&nbsp;{entity_link_markup(ARROW, role, f'atlas-entity:{role}:{number}', PALETTE)}"


def copy_next_position(widget: Any = None, *, after_last: bool = True) -> None:
    """Clipboard only: nothing is sent to the game."""
    row = NEXT_POSITIONS.take(after_last=after_last)
    if row is None:
        say("Plus de position dans ce guide" if NEXT_POSITIONS.reading else "Ouvre d'abord un guide", widget, READ_MS)
        return
    command = travel_command_from_link(f"travel-copy:{row.pair}", manual=True) if row.pair else None
    if command:
        copy_text(command, widget, f"Copié : {command}")
    else:
        say(f"Pas copié : {row.text} n'est pas sûr avec /travel", widget, READ_MS)


__all__ = ["StepLinks", "copy_next_position"]

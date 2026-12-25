"""Clicks in an Atlas guide: a name copies itself, one arrow opens its sheet, « étape 33 » opens that step."""
from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import Any
from urllib.parse import quote

from app.core.map_coordinates import travel_command_from_link
from app.modules.encyclopedia.services.guide_atlas_library import PREFIX
from app.modules.encyclopedia.services.guide_next_position import NEXT_POSITIONS
from app.modules.encyclopedia.services.guide_step_links import GuideSteps, step_href, step_of_href
from app.modules.encyclopedia.views.shared_manual_card_text import SourceTextCard
from app.ui.copied import copy_text, say
from app.ui.entity_link_roles import entity_link_markup
from app.ui.theme import PALETTE

ARROW = "↗"
COPIED_ROLES = frozenset({"quest", "achievement", "monster", "boss"})  # objects and positions already copy
READ_MS = 2500  # longer than "Copié": it says what was copied, or why nothing was


class StepLinks:
    """The links of one step, or of one list: a single arrow per sheet, where it is first named."""

    def __init__(self, has_sheet: Callable[[str, int], bool], opened_above: Iterable[tuple[str, int]] = (), *,
                 steps: GuideSteps | None = None, open_step: Callable[[str, int], None] | None = None, in_order: bool = True) -> None:
        self._has_sheet = has_sheet
        self._opened = set(opened_above)
        self._steps, self._open_step = steps, open_step
        self._in_order = in_order  # the lines of a step follow one another; those of a list do not
        self._other_above = False

    def follow(self, href: str) -> bool:
        """Open the step of that link; False for any other link."""
        target = step_of_href(href)
        if target is None:
            return False
        if self._open_step is not None:
            self._open_step(*target)
        return True

    def markup(self, runs: list[dict[str, Any]]) -> str:
        return "".join(self._one(run) for run in self._with_steps(runs))

    def _with_steps(self, runs: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """The plain words that name a step, or a guide, become runs of their own."""
        if self._steps is None:
            return runs
        line = "".join(str(run["text"]) for run in runs)
        links = self._steps.of(line, other_above=self._other_above)
        self._other_above |= self._in_order and self._steps.names_another(line)
        out: list[dict[str, Any]] = []
        begin = 0
        for run in runs:
            text, at = str(run["text"]), begin
            begin += len(text)
            for link in links if run.get("role", "plain") == "plain" else ():
                if at <= link.start and link.end <= begin:
                    out.append({**run, "text": line[at:link.start]})
                    out.append({"text": line[link.start:link.end], "role": "step", "href": step_href(link.guide, link.step)})
                    at = link.end
            out.append({**run, "text": line[at:begin]} if at > begin - len(text) else run)
        return [run for run in out if run["text"]]

    def _one(self, run: dict[str, Any]) -> str:
        role, number, name = run.get("role"), run.get("entity_id"), str(run["text"]).strip()
        if role in ("step", "guide"):
            own = self._steps.own if self._steps else ""
            href = run.get("href") or (step_href(own, number) if role == "step" else step_href(f"{PREFIX}{number}", 0))
            return entity_link_markup(str(run["text"]), "quest", href, PALETTE)
        if role not in COPIED_ROLES or type(number) is not int or not name:
            return SourceTextCard._source_rich_markup([run], local_entity_links=False)
        copied = entity_link_markup(str(run["text"]), role, f"item-copy:{quote(name, safe='')}", PALETTE)
        kind = (role, number)
        if kind in self._opened or not self._has_sheet(role, number):
            return copied
        self._opened.add(kind)
        return f"{copied}&nbsp;{entity_link_markup(ARROW, role, f'atlas-entity:{role}:{number}', PALETTE)}"


def copy_next_position(*, after_last: bool = True) -> None:
    """Clipboard only: nothing is sent to the game."""
    row = NEXT_POSITIONS.take(after_last=after_last)
    if row is None:
        say("Plus de position dans ce guide" if NEXT_POSITIONS.reading else "Ouvre d'abord un guide", READ_MS)
        return
    command = travel_command_from_link(f"travel-copy:{row.pair}", manual=True) if row.pair else None
    if command:
        copy_text(command, f"Copié : {command}")
    else:
        say(f"Pas copié : {row.text} n'est pas sûr avec /travel", READ_MS)


__all__ = ["StepLinks", "copy_next_position"]

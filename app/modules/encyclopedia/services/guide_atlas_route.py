"""Turn one Atlas guide, with the owner's edits, into the shared reader's route.

Qt-free. The step order, step IDs and line IDs come from the guide untouched:
they are what the per-character progress is tied to.
"""
from __future__ import annotations

import base64
import re
from pathlib import Path
from typing import Any

from app.modules.encyclopedia.services.guide_atlas_edits import GuideEdits, line_fingerprint
from app.modules.encyclopedia.services.guide_atlas_worlds import AWAY, TWELVE, free_text, label, position_runs
from app.modules.encyclopedia.services.guide_shared_route_contract import project_authorized_guide

ACTION = "etape"
OWN_TIP = "astuce"
PHOTO, ADVICE, INFO = "capture", "conseil", "info"
TO_DO = {PHOTO: "Photo à faire", ADVICE: "Conseil à écrire", INFO: "Info à compléter"}
_MIME = {"jpg": "image/jpeg", "png": "image/png", "webp": "image/webp"}
_LINKS = 1  # a link of one letter or less would match anywhere


def source_runs(runs: list[list[Any]]) -> list[dict[str, Any]]:
    out = []
    for run in runs:
        if len(run) == 1 or run[1] in ("position", AWAY):
            out += free_text(run[0]) if len(run) == 1 else position_runs(run)
            continue
        row: dict[str, Any] = {"text": run[0], "role": run[1]}
        if len(run) > 2:
            row["entity_id"] = run[2]
        out.append(row)
    return out


def linked_text(text: str, runs: list[list[Any]]) -> list[list[Any]]:
    """The owner's text, with the links of the names it still contains."""
    links = {run[0]: run for run in runs if len(run) > 1 and len(run[0]) > _LINKS}
    if not links:
        return [[text]]
    pattern = re.compile("(" + "|".join(re.escape(name) for name in sorted(links, key=len, reverse=True)) + ")")
    return [links.get(part, [part]) for part in pattern.split(text) if part]


class LineView:
    """One line as shown: the owner's words first, and what is left to do."""

    __slots__ = ("key", "line", "edit")

    def __init__(self, step: str, line: dict[str, Any], edits: dict[str, dict[str, Any]]) -> None:
        self.key = f"{step}/{line['id']}"
        self.line = line
        self.edit = edits.get(self.key, {})

    @property
    def fingerprint(self) -> str:
        return line_fingerprint(self.line["t"])

    @property
    def runs(self) -> list[list[Any]]:
        text = self.edit.get("text")
        return linked_text(text, self.line["t"]) if text else self.line["t"]

    @property
    def is_unwritten_advice(self) -> bool:
        """An advice of the source nobody has written yet: listed for the owner, never read by the player."""
        return ADVICE in self.line.get("r", ()) and not self.edit.get("text")

    @property
    def to_do(self) -> list[str]:
        """What the owner still has to do here, among ``TO_DO``: listed while editing only."""
        if self.edit and self.edit.get("source") != self.fingerprint:
            return [INFO]  # the line changed since the owner wrote it
        asked = self.line.get("r", ())
        photo = PHOTO in asked and not self.edit.get("capture")
        if self.edit.get("done"):
            # Kept as it was written: nothing is missing. New words do not replace the picture.
            return [PHOTO] if photo and self.edit.get("text") else []
        advice = self.is_unwritten_advice
        wanted = {PHOTO: photo and not advice, ADVICE: advice, INFO: INFO in asked}
        return [kind for kind, still in wanted.items() if still]


def step_views(step: dict[str, Any], edits: dict[str, dict[str, Any]]) -> list[LineView]:
    return [LineView(step["id"], line, edits) for line in step["lines"]]


def step_card_source(step: dict[str, Any], edits: dict[str, dict[str, Any]], store: GuideEdits) -> dict[str, Any]:
    """One step of the shared route contract: one action, blocks in the guide's order."""
    # The position is part of the first line: it reads on the same baseline as the text.
    world = step.get("world", TWELVE)
    place = [[" · "], [label(*step["at"], world), AWAY, world]] if step["at"] else []
    lead = source_runs([step["lead"][0], *place, *step["lead"][1:]])
    blocks: list[dict[str, Any]] = [{"type": "paragraph", "runs": lead}]
    own_tip = edits.get(f"{step['id']}/{OWN_TIP}", {}).get("text")
    if own_tip:
        blocks.append({"type": "paragraph", "runs": source_runs([["Mon astuce : "], [own_tip]])})
    blocks += [{"type": "paragraph", "runs": source_runs(tip["t"])} for tip in step["tips"]]
    for view in step_views(step, edits):
        if not view.is_unwritten_advice:
            _add_line(blocks, view, store)
    return {
        "source_step_id": step["id"], "title": step["title"],
        "actions": [{"action_id": ACTION, "kind": "quest", "text": "".join(run["text"] for run in lead),
                     "rich_blocks": blocks}],
    }


def _add_line(blocks: list[dict[str, Any]], view: LineView, store: GuideEdits) -> None:
    runs = source_runs(view.runs)
    if view.line.get("check"):
        item = {"id": view.line["id"], "text": "".join(run["text"] for run in runs), "checked": False, "runs": runs}
        if blocks[-1]["type"] == "checklist":
            blocks[-1]["items"].append(item)
        else:
            blocks.append({"type": "checklist", "items": [item]})
    else:
        blocks.append({"type": "paragraph", "runs": runs})
    if view.edit.get("capture"):
        blocks.append(_capture_block(store.capture_path(view.edit["capture"])))


def _capture_block(path: Path | None) -> dict[str, Any]:
    if path is None:
        return {"type": "paragraph", "runs": [{"text": "Ta capture est introuvable sur ce PC.", "role": "warning"}]}
    return {"type": "image", "alt": "Ma capture", "mime": _MIME[path.suffix[1:]], "sha256": path.stem,
            "data_base64": base64.b64encode(path.read_bytes()).decode("ascii")}


def guide_route(guide: dict[str, Any], edits: dict[str, dict[str, Any]], store: GuideEdits) -> dict[str, Any]:
    return project_authorized_guide({
        "guide_id": guide["id"], "title": guide["title"],
        "steps": [step_card_source(step, edits, store) for step in guide["steps"]],
    })


def shown_rows(step: dict[str, Any], edits: dict[str, dict[str, Any]]) -> list[str]:
    """The key behind each displayed row of ``step_card_source``, in the same order; "" when it is not a line."""
    rows = [""]
    if edits.get(f"{step['id']}/{OWN_TIP}", {}).get("text"):
        rows.append(f"{step['id']}/{OWN_TIP}")
    rows += [""] * len(step["tips"])
    for view in step_views(step, edits):
        if not view.is_unwritten_advice:
            rows += [view.key, *([""] if view.edit.get("capture") else [])]
    return rows


__all__ = ["ACTION", "ADVICE", "INFO", "LineView", "OWN_TIP", "PHOTO", "TO_DO", "guide_route", "shown_rows", "source_runs",
           "step_card_source", "step_views"]

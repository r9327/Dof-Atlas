"""Steps Atlas wrote again by hand, whole, because their sentences one by one did not explain what to do.

``rewrites.json``: "guide.step" -> ``of`` (fingerprint of the source facts they were written from) and
``lines``. A line is ``action|text``; the text may start with ``☐ `` (own tick) and name the game by ID:
``{item:7817}``, ``{quest:}``, ``{monster:}``, ``{npc:}``, ``{dungeon:}``, ``{guide:}``, ``{text:}``.
A trailing ``#`` puts the empty place of the owner's picture there.

Nothing may be lost: every position, walk, quantity, answer and game ID of the source facts must be in the
lines (``fidelity.rewritten``). ``out`` lists what is left out on purpose: a mistake of the
source that Atlas data proves, or a way replaced by its arrival.
Lines left to the owner ("Conseil à écrire") are kept after their action, except those of the
actions in ``told``: the lines say that advice now. ``said``: answers of the source
whose words read as something else ("wait for him to leave"). ``proved``: positions, or moves, the source
writes badly ("[1-15]") or skips, which its own walks or its other guides give.
"""
from __future__ import annotations

import hashlib
import json
import re
from functools import cache
from pathlib import Path
from typing import Any

from tools.guide_atlas.french import position
from tools.guide_atlas.lines import Writer, tidy

TABLE = Path(__file__).with_name("rewrites.json")
_PART = re.compile(r"(\{[a-z]+:\d+\}|\[-?\d+,-?\d+\])")


@cache
def table() -> dict[str, Any]:
    return json.loads(TABLE.read_text(encoding="utf-8")) if TABLE.is_file() else {}


def of(guide: int, step: int) -> dict[str, Any] | None:
    return table().get(f"{guide}.{step}")


def fingerprint(step: dict[str, Any]) -> str:
    body = json.dumps([[action["n"], action.get("units", [])] for action in step["actions"]], sort_keys=True)
    return hashlib.sha256(body.encode("utf-8")).hexdigest()[:12]


def rows(entry: dict[str, Any], made: list[dict[str, Any]], writer: Writer) -> list[dict[str, Any]]:
    """The lines written by hand, with what only the generated ones know: advice to write, gaps, pictures."""
    out: list[dict[str, Any]] = []
    count: dict[str, int] = {}
    for line in entry["lines"]:
        number, _, said = line.partition("|")
        rank = count[number] = count.get(number, -1) + 1
        row: dict[str, Any] = {"id": f"a{number}" + (f".{rank}" if rank else "")}
        if said.startswith("☐ "):
            said, row["check"] = said[2:], 1
        if said.endswith("#"):
            said, row["r"] = said[:-1], ["capture"]
        row["t"] = tidy([run for part in _PART.split(said) if part for run in _run(part, writer)])
        out.append(row)
    for row in made:
        number = _number(row)
        if "conseil" in row.get("r", ()):
            if number in entry.get("told", ()):
                continue
            place = max((index for index, mine in enumerate(out, 1) if _number(mine) <= number), default=0)
            count[str(number)] = rank = count.get(str(number), -1) + 1
            out.insert(place, {**row, "id": f"a{number}" + (f".{rank}" if rank else "")})
        elif "gap" in row:
            next((mine for mine in out if _number(mine) == number), out[0])["gap"] = row["gap"]
    images = sum(row.get("img", 0) for row in made if "conseil" not in row.get("r", ()))
    if images and out:
        next((row for row in out if "capture" in row.get("r", ())), out[-1])["img"] = images
    return out


def _number(row: dict[str, Any]) -> int:
    return int(re.split(r"[.-]", row["id"][1:])[0])


def _run(part: str, writer: Writer) -> list[Any]:
    if part.startswith("{"):
        return writer.written_name(*part[1:-1].split(":"))
    if _PART.fullmatch(part):
        x, y = part[1:-1].split(",")
        return [position([int(x), int(y)])]
    return [[part]]

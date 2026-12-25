"""Positions and worlds settled one by one, each with its written proof.

``settled.json``: "guide.step" -> ``of`` (fingerprint of the source facts the proof was written from),
``proof`` (French, one sentence) and what it settles:
``at`` the position of the step (null: the source only fills a blank, there is nowhere to go),
``world`` the world it is in ("" when the game itself cannot tell: never copied),
``swap`` a position written in a line -> the right one,
``count`` an item -> the quantity the game asks for,
``foes`` the opponents of the fight, when another guide names them or the source only says them in its advice;
by rank ({"1": [...]}) when the step has several fights,
``starts`` an answer (text ID) -> the fight it starts, when the French answer alone does not say it,
``gesture`` a text of the game (its ID) that is a move of the player here, not an answer to an NPC,
``mode`` "unknown": two guides say solo and group of the same fight, only the game can tell; "group": said in the advice,
``rewards`` true when the objects of the step are what a quest gives, not what to bring,
``stands`` true when the position is right though the game only knows an NPC of the step one slip away,
``nowhere`` positions of the source that no map of the game has, and nothing corrects: told as unknown.

The proof always is a fact of the game data or of the source way, never a guess: what
nothing proves stays out of this table and is told as unsure.
"""
from __future__ import annotations

import copy
import json
from functools import cache
from pathlib import Path
from typing import Any

from tools.guide_atlas.rewrites import fingerprint

_MODES = {"unknown": "fight", "group": "group_fight"}
TABLE = Path(__file__).with_name("settled.json")


@cache
def table() -> dict[str, Any]:
    return json.loads(TABLE.read_text(encoding="utf-8"))


def source(extracted: dict[str, Any]) -> dict[str, Any]:
    """The source facts of a guide with what was settled; the facts given are left as they are."""
    number = extracted["source"]["guide_id"]
    if not any(key.startswith(f"{number}.") for key in table()):
        return extracted
    steps = [_step(step, entry) if (entry := table().get(f"{number}.{step['step']}")) else step for step in extracted["steps"]]
    return {**extracted, "steps": steps}


def _step(step: dict[str, Any], entry: dict[str, Any]) -> dict[str, Any]:
    step = copy.deepcopy(step)
    where = step.get("position")
    if "at" in entry:
        place = entry["at"]
        step["position"] = where = {**(where or {}), "x": place[0], "y": place[1]} if place else None
    if "world" in entry and where:
        where["settled"] = entry["world"]
    swap = {tuple(map(int, old.split(","))): new for old, new in entry.get("swap", {}).items()}
    count = {int(item): quantity for item, quantity in entry.get("count", {}).items()}
    foes, rank = entry.get("foes", {}), 0
    for fact, advice in ((fact, unit.get("advice")) for action in step["actions"] for unit in action.get("units", ()) for fact in unit.get("path", ())):
        if isinstance(fact.get("to"), list) and tuple(fact["to"]) in swap:
            fact["to"] = list(swap[tuple(fact["to"])])
        if fact["do"].endswith("fight") and not advice:
            rank += 1
            named = foes if isinstance(foes, list) else foes.get(str(rank))
            fact |= {"foes": named} if named else {}
            fact |= {"do": _MODES[entry["mode"]]} if "mode" in entry else {}
        if fact["do"] == "say" and fact["text"] == entry.get("gesture"):
            fact |= {"do": "named", "name": fact.pop("text")}
        if fact.get("item") in count:
            fact["quantity"] = count[fact["item"]]
    for path in (unit.get("path", []) for action in step["actions"] for unit in action.get("units", ())):
        path += [fight for answer, fight in entry.get("starts", {}).items() if any(str(fact.get("text")) == answer for fact in path)]
    if entry.get("rewards"):
        step["actions"] = [{**action, "type": "mention"} if action["type"] == "obtain" else action for action in step["actions"]]
    return step


def stands(number: int, step: int) -> bool:
    """Whether the position of the step was read again and kept."""
    return bool((table().get(f"{number}.{step}") or {}).get("stands"))


def nowhere(number: int, step: int) -> set[tuple[int, int]]:
    """Positions known to be wrong, with nothing to correct them."""
    return {(x, y) for x, y in (table().get(f"{number}.{step}") or {}).get("nowhere", ())}


def outdated(number: int, steps: list[dict[str, Any]]) -> list[str]:
    """Proofs written from a source that has changed since."""
    return [f"étape {step['step']} : preuve écrite d'après une source qui a changé, à relire" for step in steps
            if (entry := table().get(f"{number}.{step['step']}")) and entry["of"] != fingerprint(step)]

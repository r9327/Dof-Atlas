"""One ``atlas.ganymede_resolution/v1`` document per lot-1 guide extract.

Each action gets a status per category: ``resolved`` (one game ID and the game
row it comes from), ``ambiguous`` (sorted candidates) or ``unknown`` (a reason
from a closed list). The lot-1 extracts are read, never modified.
"""
from __future__ import annotations

from typing import Any

import json
from collections import Counter, defaultdict

from tools.ganymede_ids.entities import MapIndex, ref_known, resolve_npc, resolve_quantity
from tools.ganymede_ids.game_data import GameData
from tools.ganymede_ids.quests import action_quest

FORMAT = "atlas.ganymede_resolution/v1"
CATEGORIES = ("type", "quest", "npc", "map", "quantity", "ref")
QUANTITY_KINDS = {"item", "monster"}


def _type_status(action: dict[str, Any]) -> dict[str, Any]:
    if action["type"] != "unknown":
        return {"status": "resolved", "value": action["type"], "basis": f"lot1:{action['type_basis']}"}
    signals = sorted({f"{r['kind']}_ref" for r in action["refs"]} | ({"coords"} if action["coords"] else set()))
    reason = "no_typed_signal_with_refs" if signals else "no_structured_signal_in_extract"
    return {"status": "unknown", "reason": reason, **({"signals": signals} if signals else {})}


class GuideResolver:
    def __init__(self, game: GameData, decisions: dict[int, dict[str, Any]], maps: MapIndex):
        self.game, self.decisions, self.maps = game, decisions, maps

    def _ref(self, ref: dict[str, Any], quest: dict[str, Any] | None, where: dict[str, int],
             contradictions: list[dict[str, Any]]) -> dict[str, Any]:
        out: dict[str, Any] = {"kind": ref["kind"], "id": ref["dofusdb_id"]}
        if ref_known(self.game, ref):
            out.update(status="resolved", basis=f"{ref['kind']}s.json:{ref['dofusdb_id']}")
        else:
            out.update(status="unknown", reason="not_in_game_data")
            contradictions.append({"kind": "ref_not_in_game_data", **where, "ref": f"{ref['kind']}:{ref['dofusdb_id']}"})
        if ref["kind"] in QUANTITY_KINDS:
            out["quantity"] = resolve_quantity(self.game, ref, quest)
            self._check_quantity(ref, quest, where, contradictions)
        if ref["kind"] == "dungeon" and self.game.dungeons.get(ref["dofusdb_id"]):
            out["entrance_map"] = self.game.dungeons[ref["dofusdb_id"]]
        return out

    def _check_quantity(self, ref, quest, where, contradictions) -> None:
        if type(ref.get("quantity")) is not int or not quest or quest["status"] != "resolved":
            return
        game_values = resolve_quantity(self.game, {**ref, "quantity": None}, quest)
        values = ([game_values["value"]] if game_values["status"] == "resolved"
                  else game_values.get("candidates", []))
        if values and ref["quantity"] not in values:
            contradictions.append({"kind": "quantity_differs_from_objectives", **where,
                                   "ref": f"{ref['kind']}:{ref['dofusdb_id']}", "quest": quest["id"],
                                   "guide": ref["quantity"], "game": values})

    def _start_map(self, action, quest, position, where, contradictions) -> dict[str, Any] | None:
        if action["type"] != "quest_start" or not quest or quest["status"] != "resolved":
            return None
        maps = sorted({m for _, m in self.game.quest_starts.get(quest["id"], []) if m in self.game.maps})
        if len(maps) != 1:
            return None
        x, y, world_map, _ = self.game.maps[maps[0]]
        if world_map != -1 and position and (position.get("x"), position.get("y")) != (x, y):
            contradictions.append({"kind": "quest_start_cell_differs", **where, "quest": quest["id"],
                                   "map": maps[0], "game_cell": [x, y],
                                   "guide_cell": [position.get("x"), position.get("y")]})
        return {"status": "resolved", "id": maps[0], "basis": f"quest:{quest['id']}/startPosition"}

    def action(self, action: dict[str, Any], position: dict[str, Any] | None, step: int,
               contradictions: list[dict[str, Any]], step_map: int | None = None) -> dict[str, Any]:
        where = {"step": step, "n": action["n"]}
        out: dict[str, Any] = {"n": action["n"], "type": _type_status(action)}
        quest = action_quest(self.game, action["quest"], self.decisions) if "quest" in action else None
        if quest is not None:
            out["quest"] = quest
            if quest.get("reason") == "quest_not_in_game_data":
                contradictions.append({"kind": "quest_not_in_game_data", **where, "lot1_id": quest["lot1_id"]})
        if "npc" in action:
            out["npc"] = resolve_npc(self.game, action, quest, step_map)
        world = (position or {}).get("world")
        maps = [{"cell": [x, y], **self.maps.resolve(world, x, y)} for x, y in action["coords"]]
        start = self._start_map(action, quest, position, where, contradictions)
        if start:
            maps.append(start)
        if maps:
            out["maps"] = maps
        refs = [self._ref(r, quest, where, contradictions) for r in action["refs"] if r.get("kind") != "guide"]
        if refs:
            out["refs"] = refs
        return out

    def guide(self, extract: dict[str, Any]) -> dict[str, Any]:
        contradictions: list[dict[str, Any]] = []
        steps = []
        for step in extract["steps"]:
            position = step.get("position")
            row: dict[str, Any] = {"step": step["step"], "stable_id": step["stable_id"]}
            if position and type(position.get("x")) is int and type(position.get("y")) is int:
                row["position_map"] = self.maps.resolve(position.get("world"), position["x"], position["y"])
            located = row.get("position_map", {})
            step_map = located.get("id") if located.get("status") == "resolved" else None
            row["actions"] = [self.action(a, position, step["step"], contradictions, step_map)
                              for a in step["actions"]]
            steps.append(row)
        guide_id = extract["source"]["guide_id"]
        return {
            "schema_version": 1, "format": FORMAT, "guide_id": guide_id,
            "extract": f"ganymede_extracted/{guide_id}.json",
            "game_data": {"source": "dofusdude/dofus3-main", "release": self.game.release},
            "editorial_text_stored": False,
            "summary": summarize(steps), "contradictions": contradictions, "steps": steps,
        }


def _statuses(steps: list[dict[str, Any]]):
    for step in steps:
        if "position_map" in step:
            yield "map", step["position_map"]
        for action in step["actions"]:
            yield "type", action["type"]
            for key in ("quest", "npc"):
                if key in action:
                    yield key, action[key]
            for entry in action.get("maps", []):
                yield "map", entry
            for ref in action.get("refs", []):
                yield "ref", ref
                if "quantity" in ref and ref["quantity"].get("basis") != "lot1:source":
                    yield "quantity", ref["quantity"]


def summarize(steps: list[dict[str, Any]]) -> dict[str, Any]:
    """Counts per category and status, plus unknown reasons per category."""
    counts: dict[str, Counter] = {c: Counter() for c in CATEGORIES}
    reasons: dict[str, Counter] = defaultdict(Counter)
    for category, status in _statuses(steps):
        counts[category][status["status"]] += 1
        if status["status"] != "resolved":
            reasons[category][status.get("reason", status["status"])] += 1
    return {
        "by_category": {c: {s: counts[c][s] for s in ("resolved", "ambiguous", "unknown")} for c in CATEGORIES},
        "not_resolved_reasons": {c: dict(sorted(reasons[c].items())) for c in CATEGORIES if reasons[c]},
    }


def dump_rows(data: dict[str, Any], list_keys: tuple[str, ...]) -> str:
    """Readable header, then one compact line per entry of each ``list_keys`` list."""
    head = {k: v for k, v in data.items() if k not in list_keys}
    text = json.dumps(head, ensure_ascii=False, indent=2)[:-2]
    for key in list_keys:
        rows = [json.dumps(r, ensure_ascii=False, separators=(",", ":")) for r in data[key]]
        body = "[\n    " + ",\n    ".join(rows) + "\n  ]" if rows else "[]"
        text += f',\n  "{key}": {body}'
    return text + "\n}\n"

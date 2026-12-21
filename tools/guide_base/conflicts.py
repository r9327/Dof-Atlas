"""Conflicts between sources, each with its provenance; none is settled here."""
from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path
from typing import Any

from tools.guide_base.criteria import mandatory, referenced
from tools.guide_base.game import BaseData
from tools.guide_base.sources import Occurrence


def _done_and_start(occurrences: list[Occurrence]) -> tuple[dict, dict]:
    """Per (source, guide, quest): first position and completion position.

    A Ganymede quest completes at its ``end`` action, else at its last
    mention; Atlas and manual steps carry the whole quest at one position.
    """
    first: dict[tuple[str, str, int], Occurrence] = {}
    done: dict[tuple[str, str, int], Occurrence] = {}
    for occ in sorted(occurrences, key=lambda o: (o.seq, o.at)):
        if occ.entity != "quest":
            continue
        key = (occ.source, occ.guide, occ.id)
        first.setdefault(key, occ)
        if occ.role == "end" or key not in done or done[key].role != "end":
            done[key] = occ
    return first, done


def order(base: BaseData, occurrences: list[Occurrence]) -> list[dict[str, Any]]:
    """A guide starts a quest before finishing one it always requires."""
    first, done = _done_and_start(occurrences)
    rows = []
    for (source, guide, qid), start in sorted(first.items(), key=lambda kv: (kv[0][0], kv[0][1], kv[1].seq)):
        quest = base.quests.get(qid)
        if quest is None:
            continue
        for need in sorted(mandatory(quest["requires"], "quest_done")):
            prerequisite = done.get((source, guide, need))
            if prerequisite is not None and prerequisite.seq > start.seq:
                rows.append({"kind": "order_before_prerequisite", "source": source, "guide": guide,
                             "quest": qid, "at": start.at, "requires": need,
                             "prerequisite_done_at": prerequisite.at})
    return rows


def declared(base: BaseData, occurrences: list[Occurrence]) -> list[dict[str, Any]]:
    """An Atlas step declares a quest prerequisite the game criterion never names."""
    rows = []
    for occ in occurrences:
        quest = base.quests.get(occ.id)
        if occ.source != "atlas" or quest is None or not occ.declared:
            continue
        game = referenced(quest["requires"], "quest_done") | referenced(quest["requires"], "quest_active")
        extra = sorted(set(occ.declared) - game)
        if extra:
            rows.append({"kind": "declared_prerequisite_not_in_game", "source": "atlas",
                         "guide": occ.guide, "quest": occ.id, "at": occ.at,
                         "declared": extra, "game": sorted(game)})
    return rows


def unknown_ids(base: BaseData, occurrences: list[Occurrence]) -> list[dict[str, Any]]:
    tables = {"quest": base.quests, "achievement": base.achievements, "dungeon": base.ids.dungeons}
    return [{"kind": "id_not_in_game_data", "source": o.source, "guide": o.guide, "at": o.at,
             "entity": o.entity, "id": o.id}
            for o in occurrences if o.id not in tables[o.entity]]


def locations(resolved_dir: Path) -> list[dict[str, Any]]:
    """Guide coordinates differing from the game fact, carried from ID resolution."""
    rows = []
    for path in sorted(resolved_dir.glob("[0-9]*.json"), key=lambda p: int(p.stem)):
        doc = json.loads(path.read_text(encoding="utf-8"))
        for step in doc["steps"]:
            for action in step["actions"]:
                contradiction = action.get("contradiction")
                if not contradiction:
                    continue
                quest = (action.get("quest") or {}).get("id")
                rows.append({"kind": "location_mismatch", "source": "ganymede",
                             "guide": str(doc["source"]["guide_id"]),
                             "at": f"{step['stable_id']}.{action['n']}", "quest": quest,
                             "basis": action.get("map", {}).get("basis"),
                             "guide_coords": contradiction["guide"], "game_coords": contradiction["game"]})
    return rows


def manual_names(unresolved: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [{"kind": "manual_name_unresolved", "source": "manual", "guide": row["chapter"],
             "at": row["stage"], "entity": row["entity"], "name": row["name"],
             "candidates": row["candidates"], "reason": row["reason"]} for row in unresolved]


def criteria(base: BaseData, cycle_rows: list[list[int]]) -> list[dict[str, Any]]:
    rows = [{"kind": "game_criterion_unreadable", "source": "game", "guide": "quests",
             "at": str(qid), "reason": q["requires"]["reason"], "raw": q["requires"]["raw"]}
            for qid, q in sorted(base.quests.items()) if q["requires"].get("status") == "unknown"]
    rows += [{"kind": "prerequisite_cycle", "source": "game", "guide": "quests",
              "at": str(cycle[0]), "quests": cycle} for cycle in cycle_rows]
    return rows


def grouped(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """One line per (kind, source, guide) keeps the file short and reviewable."""
    groups: dict[tuple[str, str, str], list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        key = (row["kind"], row["source"], row["guide"])
        groups[key].append({k: v for k, v in row.items() if k not in ("kind", "source", "guide")})
    return [{"kind": k, "source": s, "guide": g, "count": len(items), "items": items}
            for (k, s, g), items in sorted(groups.items())]

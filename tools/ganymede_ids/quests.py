"""Quest context of each action, decided per Ganymède quest number across all guides.

Lot 1 already resolved most contexts from the guide's own quest blocks. Here a
context is ``resolved`` only when the game data confirms it:

* lot-1 ID (same block or crosswalk): the quest must exist in ``quests.json``;
* lot-1 ``ambiguous``: among the candidates, exactly one quest has an objective
  naming an item or monster that the guide cites inside that quest's blocks;
* lot-1 ``absent``: exactly one game quest has such an objective, and no other
  Ganymède quest number already maps to it.

Anything else stays ``ambiguous`` (with candidates) or ``unknown`` (with a reason).
"""
from __future__ import annotations

from typing import Any, Iterable

from collections import defaultdict

from tools.ganymede_ids.game_data import GameData

MAX_LISTED_CANDIDATES = 20
EVIDENCE_KINDS = ("item", "monster")


def _actions(docs: Iterable[dict[str, Any]]):
    for doc in docs:
        for step in doc["steps"]:
            yield from step["actions"]


def block_evidence(docs: Iterable[dict[str, Any]]) -> dict[int, set[tuple[str, int]]]:
    """Item/monster IDs the guides cite inside each Ganymède quest's blocks."""
    evidence: dict[int, set[tuple[str, int]]] = defaultdict(set)
    for action in _actions(docs):
        gid = (action.get("quest") or {}).get("ganymede_quest_id")
        if type(gid) is not int:
            continue
        for ref in action["refs"]:
            if ref.get("kind") in EVIDENCE_KINDS and type(ref.get("dofusdb_id")) is int:
                evidence[gid].add((ref["kind"], ref["dofusdb_id"]))
    return evidence


def claimed_quests(docs: Iterable[dict[str, Any]]) -> dict[int, set[int]]:
    """Game quest -> Ganymède quest numbers that lot 1 already tied to it."""
    claimed: dict[int, set[int]] = defaultdict(set)
    for action in _actions(docs):
        quest = action.get("quest") or {}
        if type(quest.get("dofusdb_quest_id")) is int:
            claimed[quest["dofusdb_quest_id"]].add(quest["ganymede_quest_id"])
    return claimed


def _matches(game: GameData, evidence: set[tuple[str, int]], quest_id: int) -> list[str]:
    ids = {key for o in game.quest_objectives(quest_id) for key in o.ids()}
    return sorted(f"{kind}:{ident}" for kind, ident in evidence & ids)


def _listed(candidates: list[int]) -> dict[str, Any]:
    shown = sorted(candidates)[:MAX_LISTED_CANDIDATES]
    out: dict[str, Any] = {"candidates": shown}
    if len(candidates) > len(shown):
        out["candidate_count"] = len(candidates)
    return out


def decide_ambiguous(game: GameData, evidence: set[tuple[str, int]], candidates: list[int]) -> dict[str, Any]:
    known = [c for c in candidates if c in game.quest_names]
    supported = {c: m for c in known if (m := _matches(game, evidence, c))}
    if len(supported) == 1:
        (quest_id, matched), = supported.items()
        return {"status": "resolved", "id": quest_id, "basis": "objectives_match:" + ",".join(matched)}
    if not known:
        return {"status": "unknown", "reason": "candidates_not_in_game_data", "lot1_candidates": candidates}
    return {"status": "ambiguous", **_listed(known),
            "reason": "several_candidates_match_block_refs" if supported else "no_candidate_matches_block_refs"}


def decide_absent(game: GameData, gid: int, evidence: set[tuple[str, int]],
                  claimed: dict[int, set[int]]) -> dict[str, Any]:
    if not evidence:
        return {"status": "unknown", "reason": "no_item_or_monster_ref_in_quest_blocks"}
    quests = sorted({q for key in evidence for q in game.by_id.get(key, ())})
    if not quests:
        return {"status": "unknown", "reason": "no_game_objective_names_block_refs"}
    if len(quests) > 1:
        return {"status": "ambiguous", **_listed(quests), "reason": "several_quests_name_block_refs"}
    quest_id = quests[0]
    others = sorted(claimed.get(quest_id, set()) - {gid})
    if others:
        return {"status": "unknown", "reason": "only_match_already_tied_to_other_ganymede_quest",
                "candidates": [quest_id], "other_ganymede_quests": others}
    return {"status": "resolved", "id": quest_id,
            "basis": "objectives_match:" + ",".join(_matches(game, evidence, quest_id))}


def resolve_contexts(game: GameData, docs: list[dict[str, Any]]) -> dict[int, dict[str, Any]]:
    """Decision per Ganymède quest number that lot 1 left ambiguous or absent."""
    evidence, claimed = block_evidence(docs), claimed_quests(docs)
    decisions: dict[int, dict[str, Any]] = {}
    for action in _actions(docs):
        quest = action.get("quest") or {}
        gid = quest.get("ganymede_quest_id")
        if type(gid) is not int or gid in decisions:
            continue
        if quest.get("resolution") == "ambiguous":
            decisions[gid] = decide_ambiguous(game, evidence[gid], list(quest.get("candidates") or []))
        elif quest.get("resolution") == "absent":
            decisions[gid] = decide_absent(game, gid, evidence[gid], claimed)
    return decisions


def action_quest(game: GameData, quest: dict[str, Any], decisions: dict[int, dict[str, Any]]) -> dict[str, Any]:
    """Status of one action's quest context; labels come from the game only."""
    lot1_id, gid = quest.get("dofusdb_quest_id"), quest.get("ganymede_quest_id")
    if type(lot1_id) is int:
        if lot1_id not in game.quest_names:
            return {"status": "unknown", "reason": "quest_not_in_game_data", "lot1_id": lot1_id}
        result: dict[str, Any] = {"status": "resolved", "id": lot1_id, "basis": f"lot1:{quest.get('resolution')}"}
    elif type(gid) is int and gid in decisions:
        result = dict(decisions[gid])
    else:
        return {"status": "unknown", "reason": "no_quest_context"}
    if result["status"] == "resolved" and type(result.get("id")) is int:
        result["label"] = game.quest_names.get(result["id"], "")
    return result

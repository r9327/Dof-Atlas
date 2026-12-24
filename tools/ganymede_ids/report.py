"""Global resolution report: rates, contradictions and local data gaps."""
from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from typing import Any

from tools.ganymede_ids.game import GameData

REPORT_FORMAT = "atlas.ganymede_resolution_report/v1"
SOURCES_NOT_USED = [
    {"source": "client_export", "reason": "needs the installed Windows game client"},
    {"source": "dofusdb_api", "reason": "host not reachable from the extraction environment; "
                                        "DofusDB IDs are the game IDs checked here"},
]


def rate(counts: Mapping[str, int]) -> float | None:
    total = sum(counts.values())
    return round(counts.get("resolved", 0) / total, 4) if total else None


def guide_row(doc: Mapping[str, Any]) -> dict[str, Any]:
    cov = doc["coverage"]
    return {"guide_id": doc["source"]["guide_id"], "steps": len(doc["steps"]),
            "actions": sum(len(s["actions"]) for s in doc["steps"]),
            "resolution_rate": {k: rate(v) for k, v in cov["by_field"].items()},
            "by_field": cov["by_field"], "contradictions": len(cov["contradictions"]),
            "unresolved": sum(len(v) for v in cov["unresolved"].values())}


def gaps(resolved: Sequence[Mapping[str, Any]], entities: Mapping[str, Mapping[str, Any]],
         game: GameData) -> dict[str, Any]:
    missing: dict[str, set[int]] = defaultdict(set)
    for doc in resolved:
        for step in doc["steps"]:
            for action in step["actions"]:
                for ref in action.get("refs", []):
                    if ref.get("reason") == "id_not_in_game_data":
                        missing[ref["kind"]].add(ref["id"])
    used_objectives = {oid for d in resolved for s in d["steps"] for a in s["actions"]
                       if a.get("objective", {}).get("status") == "resolved"
                       for oid in a["objective"].get("ids") or [a["objective"]["id"]]}
    no_map = sorted(o for o in used_objectives if game.objectives[o].map is None
                    and "map" not in game.objectives[o].params)
    return {
        "ids_not_in_game_data": {k: sorted(v) for k, v in sorted(missing.items())},
        "monsters_without_zone": sorted(int(k) for k, v in entities["monster"].items()
                                        if v.get("gap")),
        "resolved_objectives_without_map": no_map,
        "item_purchase_sources": {"items": len(entities["item"]),
                                  "reason": "no_shop_data_in_pinned_sources"},
        "npc_tags_in_source": {"status": "absent",
                               "reason": "Ganymede has no NPC tag; NPCs come from game facts "
                                         "(quest objective or start position), narrowed by "
                                         "highlighted names equal to a game NPC name"},
    }


def global_report(resolved: Sequence[Mapping[str, Any]], worlds: Mapping[str, Any],
                  entities: Mapping[str, Mapping[str, Any]], game: GameData,
                  deterministic: bool) -> dict[str, Any]:
    totals: dict[str, Counter[str]] = defaultdict(Counter)
    for doc in resolved:
        for name, counts in doc["coverage"]["by_field"].items():
            totals[name].update(counts)
    contradictions = [{"guide_id": d["source"]["guide_id"], **c}
                      for d in resolved for c in d["coverage"]["contradictions"]]
    kinds = Counter(c["kind"] for c in contradictions)
    rows = [guide_row(d) for d in resolved]
    return {
        "schema_version": 1, "format": REPORT_FORMAT,
        "game_release": game.release, "game_file_sha256": game.file_sha256,
        "sources_not_used": SOURCES_NOT_USED,
        "summary": {
            "guides": len(rows), "steps": sum(r["steps"] for r in rows),
            "actions": sum(r["actions"] for r in rows),
            "by_field": {k: dict(sorted(v.items())) for k, v in sorted(totals.items())},
            "resolution_rate": {k: rate(v) for k, v in sorted(totals.items())},
            "contradictions_by_kind": dict(sorted(kinds.items())),
            "contradictions_by_decision": dict(sorted(
                Counter(c["decision"] for c in contradictions).items())),
            "contradictions_to_review": sum(1 for c in contradictions if c["review"]),
            "worlds": {w: r["status"] for w, r in worlds.items()},
            "all_deterministic": deterministic,
        },
        "gaps": gaps(resolved, entities, game),
        "contradictions": contradictions,
        "guides": rows,
    }

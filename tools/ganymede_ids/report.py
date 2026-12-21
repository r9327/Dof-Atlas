"""Global resolution report: rates per category and guide, contradictions, gaps."""
from __future__ import annotations

from typing import Any

from collections import Counter, defaultdict

from tools.ganymede_ids.resolve import CATEGORIES

REPORT_FORMAT = "atlas.ganymede_resolution_report/v1"
UNUSED = {"status": "unknown", "reason": "no_action_uses_this_ganymede_quest"}


def _rate(counts: dict[str, int]) -> float | None:
    total = sum(counts.values())
    return round(counts.get("resolved", 0) / total, 4) if total else None


def _add(total: dict[str, dict[str, int]], part: dict[str, dict[str, int]]) -> None:
    for category, counts in part.items():
        for status, value in counts.items():
            total[category][status] = total[category].get(status, 0) + value


def guide_row(doc: dict[str, Any]) -> dict[str, Any]:
    by_category = doc["summary"]["by_category"]
    return {"guide_id": doc["guide_id"],
            "resolution_rate": {c: _rate(by_category[c]) for c in CATEGORIES},
            "by_category": by_category,
            "contradictions": len(doc["contradictions"])}


def _world_gaps(docs: list[dict[str, Any]], extracts: list[dict[str, Any]]) -> dict[str, int]:
    worlds: Counter = Counter()
    for doc, extract in zip(docs, extracts):
        for step, source in zip(doc["steps"], extract["steps"]):
            reason = step.get("position_map", {}).get("reason")
            if reason in {"world_name_not_in_game_data", "no_world_in_step"}:
                worlds[(source.get("position") or {}).get("world") or "(none)"] += 1
    return dict(sorted(worlds.items(), key=lambda kv: (-kv[1], kv[0])))


def global_report(docs: list[dict[str, Any]], extracts: list[dict[str, Any]],
                  decisions: dict[int, dict[str, Any]], crosswalk_ambiguous: list[int],
                  release: str) -> dict[str, Any]:
    totals: dict[str, dict[str, int]] = defaultdict(dict)
    reasons: dict[str, Counter] = defaultdict(Counter)
    contradictions: Counter = Counter()
    for doc in docs:
        _add(totals, doc["summary"]["by_category"])
        for category, counted in doc["summary"]["not_resolved_reasons"].items():
            reasons[category].update(counted)
        contradictions.update(c["kind"] for c in doc["contradictions"])
    by_category = {c: {s: totals[c].get(s, 0) for s in ("resolved", "ambiguous", "unknown")} for c in CATEGORIES}
    decided = Counter(d["status"] for d in decisions.values())
    return {
        "schema_version": 1, "format": REPORT_FORMAT,
        "game_data": {"source": "dofusdude/dofus3-main", "release": release},
        "editorial_text_stored": False,
        "summary": {
            "guides": len(docs),
            "resolution_rate": {c: _rate(by_category[c]) for c in CATEGORIES},
            "by_category": by_category,
            "not_resolved_reasons": {c: dict(sorted(reasons[c].items())) for c in CATEGORIES if reasons[c]},
            "contradictions_by_kind": dict(sorted(contradictions.items())),
            "ganymede_quests_left_open_by_lot1": dict(sorted(decided.items())),
        },
        "crosswalk_ambiguous_quests": {str(g): decisions.get(g, UNUSED) for g in crosswalk_ambiguous},
        "ganymede_quest_decisions": {str(g): decisions[g] for g in sorted(decisions)},
        "local_gaps": {"step_worlds_without_game_world": _world_gaps(docs, extracts)},
        "guides": [guide_row(doc) for doc in docs],
    }

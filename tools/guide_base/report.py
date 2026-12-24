"""Unified-base report: coverage, unknowns and conflicts by kind."""
from __future__ import annotations

from collections import Counter
from typing import Any

from tools.guide_base.game import BaseData

REPORT_FORMAT = "atlas.guide_base_report/v1"


def _unmapped_codes(requires: dict[str, Any]) -> set[str]:
    return {a["code"] for b in requires.get("any_of", []) for a in b if a["kind"] == "unmapped"}


def requirement_status(quests: list[dict[str, Any]]) -> dict[str, Any]:
    status: Counter[str] = Counter()
    codes: Counter[str] = Counter()
    for quest in quests:
        req = quest["requires"]
        if req.get("status") == "unknown":
            status["unknown"] += 1
            continue
        unmapped = _unmapped_codes(req)
        codes.update(unmapped)
        status["typed_with_unmapped_codes" if unmapped else "typed"] += 1
    return {"by_status": dict(sorted(status.items())),
            "quests_by_unmapped_code": dict(sorted(codes.items()))}


def build_report(base: BaseData, quests: list[dict[str, Any]], achievements: list[dict[str, Any]],
                 dungeons: list[dict[str, Any]], monsters: list[dict[str, Any]],
                 conflicts: list[dict[str, Any]], deterministic: bool) -> dict[str, Any]:
    by_source: dict[str, set[int]] = {}
    for quest in quests:
        for ref in quest["sources"]:
            by_source.setdefault(ref["source"], set()).add(quest["id"])
    achievement_codes: Counter[str] = Counter()
    for ach in achievements:
        for objective in ach["objectives"]:
            achievement_codes.update(_unmapped_codes(objective["requires"]))
    places = Counter("located" if o.get("map") else "no_map" for q in quests for o in q["objectives"])
    return {
        "schema_version": 1, "format": REPORT_FORMAT,
        "game_release": base.ids.release,
        "game_file_sha256": dict(sorted(base.ids.file_sha256.items())),
        "summary": {
            "quests": len(quests),
            "quests_in_a_guide": sum(1 for q in quests if q["sources"]),
            "quests_by_source": {k: len(v) for k, v in sorted(by_source.items())},
            "quests_without_start": sum(1 for q in quests if not q["start"]),
            "requirements": requirement_status(quests),
            "objectives": dict(sorted(places.items())),
            "achievements": len(achievements),
            "achievements_in_a_guide": sum(1 for a in achievements if a["sources"]),
            "achievement_objectives_by_unmapped_code": dict(sorted(achievement_codes.items())),
            "dungeons": len(dungeons),
            "farmed_monsters": len(monsters),
            "farmed_monsters_without_zone": sum(1 for m in monsters if not m["zones"]),
            "conflicts_by_kind": dict(sorted(Counter(c["kind"] for c in conflicts).items())),
            "all_deterministic": deterministic,
        },
    }

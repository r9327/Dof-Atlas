"""What each written datum is worth: sure, to try in the game, or unknown.

``guide_trust.json`` lists, per guide, only what is **not** sure, with the reason; every other
datum is sure. Rush and Full Succès may use the sure ones and must report the rest. The file is
computed again from the committed data at each run, so it can never say better than the guides.
"""
from __future__ import annotations

import json
import re
from collections import Counter
from collections.abc import Iterator
from typing import Any

from app.modules.encyclopedia.services.guide_atlas_worlds import WORLDS
from tools.guide_atlas import conditions, disputes, opponents, worlds
from tools.guide_atlas.facts import Facts

FORMAT = "atlas.guide-trust/v1"
TRY, UNKNOWN = disputes.TRY, "inconnue"
Doubt = tuple[int, str, str, str]  # step (0: the header), kind, class, reason
_FIGHT = re.compile(r"lancer (?:le|un|\d+) combats?|combat (?:en solo|de groupe)")
_CODES = {"Sc": "état du compte", "BT": "date ou moment", "Pr": "état du personnage", "PZ": "zone"}


def doubts(guide: dict[str, Any], resolved: dict[str, Any], facts: Facts) -> list[Doubt]:
    """Every datum of a guide that is not sure, once per step and reason."""
    found = [*_places(guide, facts), *_disagreements(guide["steps"], resolved), *_fights(guide["steps"]),
             *_conditions(guide, resolved, facts), *_amounts(guide["header"])]
    return sorted(dict.fromkeys(found))


def _places(guide: dict[str, Any], facts: Facts) -> Iterator[Doubt]:
    for step in guide["steps"]:
        for line in (*step["lines"], *step["tips"]):
            for place, world in worlds.positions(line["t"]):
                text = f"[{place[0]},{place[1]}]"
                if place not in facts.known_places:
                    yield step["n"], "position", UNKNOWN, f"{text} n'existe sur aucune carte du jeu"
                elif not world and (names := worlds.among(place, facts)):  # none: a room, which has no world map
                    yield step["n"], "position", TRY, f"{text} : dimension à confirmer ({', '.join(sorted(WORLDS[key].name for key in names))})"


def _disagreements(steps: list[dict[str, Any]], resolved: dict[str, Any]) -> Iterator[Doubt]:
    numbers = {step["id"]: step["n"] for step in steps}
    for entry in resolved["coverage"]["contradictions"]:
        if entry.get("review") and (why := disputes.doubt(entry)):
            yield numbers[str(entry["at"]).rsplit(".", 1)[0]], "désaccord", TRY, why


def _fights(steps: list[dict[str, Any]]) -> Iterator[Doubt]:
    for step in steps:
        for line in step["lines"]:
            text = "".join(run[0] for run in line["t"])
            for said in (opponents.UNKNOWN_BOTH, opponents.UNKNOWN, opponents.UNKNOWN_MODE):
                if said in text:
                    yield step["n"], "combat", UNKNOWN, said
                    break


def _conditions(guide: dict[str, Any], resolved: dict[str, Any], facts: Facts) -> Iterator[Doubt]:
    for quest, place, state, atom in conditions.Conditions(guide["header"], guide["steps"], resolved["steps"], facts).rows():
        if state == conditions.UNKNOWN:
            code = str(atom.get("code") or atom["kind"])
            yield place[0], "condition", UNKNOWN, f"quête {quest} : condition du jeu non lue ({_CODES.get(code, code)})"


def _amounts(top: dict[str, Any]) -> Iterator[Doubt]:
    for row in top["preparation"]["items"]:
        if not row["quantity"]:
            yield 0, "quantité", UNKNOWN, f"{row['name']} : nombre non donné"


def totals(guide: dict[str, Any]) -> Counter[str]:
    """How many data of each kind the guide holds, sure or not."""
    rows = [line for step in guide["steps"] for line in (*step["lines"], *step["tips"])]
    return Counter({
        "position": len({(step["n"], place, world) for step in guide["steps"] for line in (*step["lines"], *step["tips"])
                         for place, world in worlds.positions(line["t"])}),
        "quête": sum(len(step["quests"]) for step in guide["steps"]),
        "combat": sum(bool(_FIGHT.search("".join(run[0] for run in line["t"]))) for line in rows if "conseil" not in line.get("r", ())),
        "quantité": len(guide["header"]["preparation"]["items"]),
    })


def report(rows: dict[str, list[Doubt]], counts: Counter[str]) -> str:
    """The file, one guide per line."""
    split = Counter((kind, worth) for found in rows.values() for _, kind, worth, _ in found)
    head = {"format": FORMAT, "rule": "Tout ce qui n'est pas listé ici est sûr.",
            "counts": {kind: {"total": counts[kind] or None, TRY: split[kind, TRY], UNKNOWN: split[kind, UNKNOWN]}
                       for kind in sorted({*counts, *(kind for kind, _ in split)})}}
    body = ",\n".join(f"{json.dumps(number)}: {json.dumps(found, ensure_ascii=False, separators=(',', ':'))}" for number, found in sorted(rows.items()))
    return f'{json.dumps(head, ensure_ascii=False)[:-1]}, "guides": {{\n{body}\n}}}}\n'


__all__ = ["FORMAT", "TRY", "UNKNOWN", "doubts", "report", "totals"]

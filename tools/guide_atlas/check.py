"""Automatic check of a written guide against its source facts and the game.

Everything listed here blocks a guide; what only needs the owner's eye is one of
the three ``REASONS`` of a line, not a problem.
"""
from __future__ import annotations

import re
from typing import Any

from tools.guide_atlas import arrivals, disputes, exits, fidelity, header, opponents, ready, rewrites, settled, travel, witness, worlds
from tools.guide_atlas.build import REASONS
from tools.guide_atlas.facts import Facts
from tools.guide_atlas.reading import unreadable

TABLES = {"item": "items", "monster": "monsters", "boss": "monsters", "npc": "npcs", "quest": "quests",
          "dungeon": "dungeons"}
FOREIGN = re.compile(r"ganym|https?:|www\.|dofuspourlesnoobs|dofusbook", re.I)
UNFINISHED = re.compile(r"(?:\b(?:ou|et|de|du|des|à|le|la|les|pour|par|avec|contre)|,)\s*$")
TWICE = re.compile(r"\b(\d+) × \1 × |\b(contre|pour|avec) \2\b")
MARK = re.compile(r"(?<!\S)\*(?!\S)|\*\s*$")  # a star alone or at the end; the game itself writes "*fredonner*"
MAX_BLOCKS = 128


def blocking(guide: dict[str, Any], extracted: dict[str, Any], facts: Facts) -> list[str]:
    number = extracted["source"]["guide_id"]
    problems = settled.outdated(number, extracted["steps"])
    problems += [f"étape {step['step']} : réécrite d'après une source qui a changé, à relire" for step in extracted["steps"]
                 if (entry := rewrites.of(number, step["step"])) and entry["of"] != rewrites.fingerprint(step)]
    extracted = settled.source(extracted)
    wanted = [(step["stable_id"], step["step"]) for step in extracted["steps"]]
    if [(step["id"], step["n"]) for step in guide["steps"]] != wanted:
        problems.append("étapes ou ordre différents de la source")
    counted = header.counted(guide["header"])
    notes = [*guide["header"]["preparation"]["notes"], *guide["header"]["prerequisites"]["told"]]
    needs = guide["header"]["prerequisites"]
    left = ready.strip(extracted["steps"], needs["advised"], counted, lambda _unit: [])[0]
    listed = {("quest", row["id"]) for row in needs["quests"]} | {("guide", row["title"]) for row in needs["guides"]}
    for step, rest in zip(extracted["steps"], left, strict=True):
        mine = [row for row in notes if row["step"] == step["step"]]
        problems += [f"étape {step['step']} : {gap}" for gap in ready.lost(
            step, rest, lambda units: fidelity.expected(units, facts, number), {*listed, *fidelity.written(notes, facts)},
            "\n".join("".join(run[0] for run in row["t"]) for row in mine), counted, needs["advised"])]
    quests = [step["quests"] for step in guide["steps"]]
    left = arrivals.name_the_inn(opponents.complete(left, quests, facts), facts)
    simple = travel.simplify(left, facts, quests)
    known = worlds.of_steps(extracted["steps"], facts)
    stood: tuple[int, int] | None = None
    places = [arrivals.place_of(step) for step in extracted["steps"]]
    for step, original, source, world, after in zip(guide["steps"], left, simple, known, [*places[1:], None]):
        where = f"étape {step['n']}"
        told = frozenset(place for place in (stood, arrivals.place_of(source)) if place)
        problems += [f"{where} : {gap}" for gap in travel.lost(original, source, facts, world, told, tuple(step["quests"]), after)]
        stood = next((tuple(slot.fact["to"]) for slot in reversed(travel.slots_of(source)) if slot.fact["do"] == "at"), arrivals.place_of(source) or stood)
        problems += [f"{where} : case sur une ligne sans objet ni monstre" for line in step["lines"]
                     if line.get("check") and not any(run[1] in ("item", "monster", "boss") if len(run) > 1 else " n° " in run[0] for run in line["t"])]
        problems += [f"{where} : raison inconnue" for line in step["lines"] if set(line.get("r", ())) - REASONS]
        place = source.get("position")
        if step["at"] != ([place["x"], place["y"]] if place else None):
            problems.append(f"{where} : position différente")
        problems += [f"{where} : {gap}" for gap in (*fidelity.gaps(step, source, facts, number), *fidelity.other_case(step, source))]
        problems += [f"{where} : [{x},{y}] n'existe sur aucune carte du jeu" for line in (*step["lines"], *step["tips"])
                     for (x, y), _ in worlds.positions(line["t"]) if (x, y) not in facts.known_places and (x, y) not in settled.nowhere(number, step["n"])]
        ids = [line["id"] for line in (*step["lines"], *step["tips"])]
        if len(ids) != len(set(ids)):
            problems.append(f"{where} : identifiants en double")
        if len(ids) > MAX_BLOCKS:
            problems.append(f"{where} : {len(ids)} lignes, trop pour le lecteur")
        for line in (row["t"] for row in (*step["lines"], *step["tips"])):
            problems += [f"{where} : {found}" for found in _runs(line, facts)]
    problems += [f"étape {step['step']} : {slip}, sans preuve écrite" for step in extracted["steps"]
                 if not settled.stands(number, step["step"]) and not disputes.told(number, step["step"]) for slip in witness.slips(step, facts)]
    problems += arrivals.unsaid(guide["steps"])
    problems += exits.missing(guide["steps"], facts)
    problems += worlds.misplaced(guide["steps"], extracted["steps"], facts)
    problems += [f"quête {quest} : nom absent ou différent du jeu" for quest in {quest for step in guide["steps"] for quest in step["quests"]}
                 if not facts.name("quests", quest) or guide["quests"].get(str(quest)) != facts.name("quests", quest)]
    problems += [f"en-tête : {found}" for found in _header(guide["header"], facts)]
    problems += [f"en-tête : {found}" for found in quantities(guide, extracted["steps"], facts)]
    problems += unreadable(guide)
    return problems


def quantities(guide: dict[str, Any], steps: list[dict[str, Any]], facts: Facts) -> list[str]:
    """What the game asks for each quest, and what the source counts for the whole guide, is in "Ressources"."""
    said = header.counted(guide["header"])
    told = ready.totals(steps)
    needs = [facts.quest_item_needs.get(quest, {}) for quest in {quest for step in guide["steps"] for quest in step["quests"]}]
    found = [f"{facts.name('items', item)} : la source compte {count}, l'en-tête {said[item]}" for item, count in told.items()
             if item in said and (said[item] or 0) < count]
    for item in {item for need in needs for item in need} & said.keys():
        most = max(need.get(item, 0) for need in needs)
        if (said[item] or 0) < most:
            found.append(f"{facts.name('items', item)} : le jeu en demande {most}, l'en-tête {said[item]}")
    return found


def _runs(runs: list[list[Any]], facts: Facts) -> list[str]:
    text = "".join(run[0] for run in runs)
    found = []
    if not text.strip():
        found.append("ligne vide")
    if UNFINISHED.search(text):
        found.append(f"phrase coupée : {text[-60:]!r}")
    if TWICE.search(text):
        found.append(f"quantité écrite deux fois : {text[:60]!r}")
    if MARK.search(text):
        found.append(f"astérisque de marquage : {text[-60:]!r}")
    # Ganymède is also a character of the game: only an entity name may say it.
    if FOREIGN.search("".join(run[0] for run in runs if len(run) == 1 or run[1] not in TABLES)):
        found.append(f"texte ou lien étranger : {text[:60]!r}")
    for run in runs:
        if len(run) == 3 and not run[0].strip():
            found.append(f"{run[1]} {run[2]} : sans nom")
        if len(run) == 3 and run[1] != worlds.AWAY and facts.name(TABLES[run[1]], run[2]) != run[0]:
            found.append(f"{run[1]} {run[2]} : ID et nom du jeu différents")
    return found


def _header(top: dict[str, Any], facts: Facts) -> list[str]:
    found = []
    needs, bring = top["prerequisites"], top["preparation"]
    groups = [("quests", [row["id"] for row in needs["quests"]]),
              ("quests", [number for row in needs["one_of"] for number in row["quests"]]),
              ("achievements", [row["id"] for row in needs["achievements"]]),
              ("monsters", [row["id"] for row in bring["monsters"]]),
              ("monsters", [row["monster"] for row in bring["soul_stones"]]),
              ("dungeons", [row["id"] for row in bring["dungeons"]]),
              ("jobs", [row["id"] for row in bring["jobs"]])]
    for table, ids in groups:
        found += [f"{table} {number} absent du jeu" for number in ids if not facts.name(table, number)]
    found += [f"objet {row['id']} nommé alors que le jeu ne le connaît pas" for row in bring["items"]
              if row["name"] != (facts.name("items", row["id"]) or None)]
    items = [row["id"] for row in bring["items"]]
    if len(items) != len(set(items)):
        found.append("objet compté deux fois")
    return found

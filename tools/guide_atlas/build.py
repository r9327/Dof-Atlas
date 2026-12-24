"""Build one Atlas guide from the extracted and resolved source facts.

Same steps, same order, same step IDs as the source. No source text, image or
link goes out: ``source`` only keeps the guide number and the fingerprints.
"""
from __future__ import annotations

import hashlib
import json
from collections import Counter
from collections.abc import Mapping
from typing import Any

from tools.guide_atlas import catalog, header, tips
from tools.guide_atlas.facts import Facts
from tools.guide_atlas.french import Run, entity
from tools.guide_atlas.lines import UNREAD, Line, Writer

FORMAT = "atlas.guide/v1"
# Why a line carries "*". The reader shows the French label.
REASONS = {
    "detail": "le guide d'origine en dit plus que ce qui est écrit ici",
    "role": "dire quoi faire de cet objet ou de ce monstre",
    "conseil": "conseil du guide d'origine à réécrire",
    "lieu": "lieu à nommer",
    "objet": "objet à cliquer à nommer",
    "pnj": "PNJ à nommer",
    "quete": "quête à nommer",
    "reponse": "réponse à choisir à préciser",
    "quantite": "quantité inconnue",
    "guide": "guide cité inconnu",
    "ecart": "le guide d'origine et le jeu ne disent pas la même chose",
    "capture": "capture à ajouter",
}
DOUZE = "Douze"


def build_guide(extracted: dict[str, Any], resolved: dict[str, Any], row: Mapping[str, Any],
                facts: Facts) -> dict[str, Any]:
    number = int(extracted["source"]["guide_id"])
    pairs = list(zip(extracted["steps"], resolved["steps"], strict=True))
    top = {"prerequisites": header.prerequisites(pairs, facts, row.get("public_tree_prerequisite_guide_ids") or []),
           "preparation": header.preparation(pairs, facts)}
    advice = tips.tips(pairs, facts, top)
    gaps = {entry["at"]: entry for entry in resolved["coverage"]["contradictions"] if entry.get("review")}
    writer = Writer(facts, number)
    steps = [_step(step, solved, writer, facts, gaps, advice.get(step["step"], [])) for step, solved in pairs]
    title, category = catalog.GUIDES[number]
    guide = {
        "format": FORMAT, "id": catalog.atlas_id(number), "title": title, "category": category,
        "category_label": catalog.CATEGORIES[category], "level": row.get("recommended_level_min"),
        "source": {"guide_id": number, "extracted": extracted["coverage"]["fingerprint"],
                   "resolved": resolved["fingerprint"]},
        "header": top, "counts": _counts(steps), "steps": steps,
    }
    body = json.dumps(guide, ensure_ascii=False, sort_keys=True).encode("utf-8")
    return {**guide, "fingerprint": hashlib.sha256(body).hexdigest()}


def _step(step: dict[str, Any], solved: dict[str, Any], writer: Writer, facts: Facts,
          gaps: Mapping[str, Mapping[str, Any]], advice: list[list[Run]]) -> dict[str, Any]:
    where = step.get("position")
    rows: list[dict[str, Any]] = []
    writer.new_step()
    for action, fact in zip(step["actions"], solved["actions"], strict=True):
        new = _rows(action, fact, writer, gaps.get(f"{step['stable_id']}.{action['n']}"))
        if rows and new and _unread(new[0]) and rows[-1]["t"] == new[0]["t"] and _unread(rows[-1]):  # said once, and it says for which lines
            rows[-1]["with"] = [*rows[-1].get("with", ()), action["n"], *new[0].get("with", ())]
            if "img" in new[0]:
                rows[-1]["img"] = rows[-1].get("img", 0) + new[0]["img"]
            new = new[1:]
        rows += new
    if not rows:
        written = any(action.get("units") for action in step["actions"])
        rows = [{"id": "a0", "t": [["Passer à l'étape suivante."]]} if written else
                {"id": "a0", "t": [["Étape sans action décrite."]], "r": ["detail"]}]
    images = sum((action.get("image") or {}).get("count", 0) for action in step["actions"])
    if images and not any(row.get("img") for row in rows):
        rows[-1]["img"] = images
    quests = list(dict.fromkeys((fact.get("quest") or {}).get("id") for fact in solved["actions"]
                                if (fact.get("quest") or {}).get("status") == "resolved"))
    lead: list[Run] = [[f"Étape {step['step']}"]]
    if where is None:
        lead.append([" · position inconnue"])  # the reader shows a known one itself, ready to copy
    elif where["world"] != DOUZE:
        lead.append([f" · {catalog.WORLDS.get(where['world'], where['world'])}"])
    for index, quest in enumerate(quests[:3]):
        lead += [[" · Quête " if not index else ", "], *entity(facts, "quest", quest)]
    return {
        "id": step["stable_id"], "n": step["step"],
        "title": facts.name("quests", quests[0]) if quests else f"Étape {step['step']}",
        "at": [where["x"], where["y"]] if where else None,
        "quests": quests, "lead": lead,
        "tips": [{"id": f"t{index}", "t": runs} for index, runs in enumerate(advice, 1)],
        "lines": rows,
    }


def _unread(row: dict[str, Any]) -> bool:
    return row["t"] in ([[UNREAD]], [["Conseil à écrire"]]) and "gap" not in row


def _rows(action: dict[str, Any], solved: dict[str, Any], writer: Writer,
          gap: Mapping[str, Any] | None) -> list[dict[str, Any]]:
    lines: list[Line] = writer.write(action, solved)
    if not lines:
        return []
    if gap is not None:
        lines[0].flag("ecart")
    out = []
    pictured = [index for index, line in enumerate(lines) if "capture" in line.review]
    shown = (pictured or [0])[0] if action.get("image") else -1
    for index, line in enumerate(lines):
        row: dict[str, Any] = {"id": f"a{action['n']}" + (f".{index}" if index else ""), "t": line.runs}
        if action["checklist"]:
            row["check"] = 1
        if line.review:
            row["r"] = line.review
        if index == shown:
            row["img"] = action["image"]["count"]
        if not index and gap is not None:
            row["gap"] = _gap(gap, writer.facts)
        out.append(row)
    return out


def _gap(gap: Mapping[str, Any], facts: Facts) -> str:
    """What the source and the game each say, for the owner to settle."""
    if gap["kind"] == "coords_mismatch":
        there = f"[{gap['guide'][0]},{gap['guide'][1]}]" if gap["guide"] else "une position inconnue"
        return f"le guide d'origine donne {there}, le jeu [{gap['game'][0]},{gap['game'][1]}]"
    if gap["kind"] == "npc_name_mismatch":
        named = facts.common_name("npcs", gap["source_names"]) or "un autre PNJ"
        return f"le guide d'origine nomme {named}, la quête du jeu {facts.name('npcs', gap['game'])}"
    item = facts.name("items", int(gap["ref"].split(":")[1])) if gap["ref"].startswith("item:") else gap["ref"]
    return f"la quête du jeu demande {gap['game']} × {item}"


def _counts(steps: list[dict[str, Any]]) -> dict[str, Any]:
    lines = [line for step in steps for line in step["lines"]]
    reasons = Counter(reason for line in lines for reason in line.get("r", ()))
    return {"steps": len(steps), "lines": len(lines), "to_review": sum("r" in line for line in lines),
            "reasons": dict(sorted(reasons.items())), "captures": sum("img" in line for line in lines),
            "tips": sum(len(step["tips"]) for step in steps)}


def dump(guide: dict[str, Any]) -> str:
    """One line per step: a diff shows which steps changed."""
    head = {key: value for key, value in guide.items() if key != "steps"}
    text = json.dumps(head, ensure_ascii=False, separators=(",", ":"))
    rows = ",\n".join(json.dumps(step, ensure_ascii=False, separators=(",", ":")) for step in guide["steps"])
    return f'{text[:-1]},"steps":[\n{rows}\n]}}\n'

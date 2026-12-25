"""Build one Atlas guide from the extracted and resolved source facts.

Same steps, same order, same step IDs as the source. No source text, image or
link goes out: ``source`` only keeps the guide number and the fingerprints.
"""
from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from typing import Any

from tools.guide_atlas import announce, arrivals, brief, catalog, conditions, disputes, exits, header, layout, needs, opponents, ready, rewrites, settled, tips, travel, worlds
from tools.guide_atlas.facts import Facts
from tools.guide_atlas.french import Run, position
from tools.guide_atlas.lines import UNREAD, Line, Writer, tidy

FORMAT = "atlas.guide/v1"
GOING = travel.WAY | {"at", "go", "exit"}
# All that a line can leave to the owner, listed in "Modifier" only.
REASONS = frozenset({"capture", "conseil", "info"})


def build_guide(extracted: dict[str, Any], resolved: dict[str, Any], row: Mapping[str, Any],
                facts: Facts) -> dict[str, Any]:
    number, extracted = int(extracted["source"]["guide_id"]), settled.source(extracted)
    pairs = list(zip(extracted["steps"], resolved["steps"], strict=True))
    top = {"prerequisites": header.prerequisites(pairs, facts, row.get("public_tree_prerequisite_guide_ids") or []),
           "preparation": header.preparation(pairs, facts)}
    advice = tips.tips(pairs, facts, top)
    gaps = {entry["at"]: entry for entry in resolved["coverage"]["contradictions"] if entry.get("review")}
    writer = Writer(facts, number)
    level = top["prerequisites"]["advised"] = header.advised(extracted["steps"], row.get("recommended_level_min"))
    left, top["preparation"]["notes"], top["prerequisites"]["told"] = ready.strip(
        extracted["steps"], level, header.counted(top), lambda unit: _told(unit, facts, number))
    quests = [_quests(solved) for _, solved in pairs]
    simple = travel.simplify(arrivals.name_the_inn(opponents.complete(left, facts=facts, quests=quests), facts), facts, quests)
    steps = [_step(step, solved, writer, facts, gaps, advice.get(step["step"], []))
             for step, (_, solved) in zip(simple, pairs, strict=True)]
    worlds.place(steps, extracted["steps"], facts)
    exits.add(steps, facts)
    needs.levels(steps, top["prerequisites"])
    top["prerequisites"]["told"] += needs.asked(steps)
    header.once(top)
    conditions.announce(top, steps, resolved["steps"], facts)
    top["preparation"]["notes"] = [{**row, "t": part["t"]} for row in top["preparation"]["notes"] for part in layout.objects({"id": "n", **row})]
    title, category = catalog.GUIDES[number]
    guide = {
        "format": FORMAT, "id": catalog.atlas_id(number), "title": title, "category": category,
        "category_label": catalog.CATEGORIES[category], "level": row.get("recommended_level_min"),
        "source": {"guide_id": number, "extracted": extracted["coverage"]["fingerprint"],
                   "resolved": resolved["fingerprint"]},
        "header": top, "counts": _counts(steps),
        "quests": {str(quest): facts.name("quests", quest) for quest in sorted({quest for step in steps for quest in step["quests"]})},
        "steps": steps,
    }
    return _signed(guide)


def shipped(whole: dict[str, Any], facts: Facts) -> dict[str, Any]:
    """The guide the player reads: the whole one, checked against its source, said with the fewest words."""
    guide = brief.shorten(whole, facts)
    announce.add(guide)
    guide["counts"] = _counts(guide["steps"])
    del guide["fingerprint"]
    return _signed(guide)


def _signed(guide: dict[str, Any]) -> dict[str, Any]:
    body = json.dumps(guide, ensure_ascii=False, sort_keys=True).encode("utf-8")
    return {**guide, "fingerprint": hashlib.sha256(body).hexdigest()}


def _told(unit: dict[str, Any], facts: Facts, number: int) -> list[Run]:
    """The sentence of one unit, for a list to read: its positions are not copied from there."""
    optional = "optional" in unit.get("when", ())
    if "hand" not in unit:  # a guide is followed from its first step; one Atlas does not have cannot be named
        path = [{key: value for key, value in fact.items() if key != "step" or value != 1} for fact in unit["path"]
                if fact.get("guide", number) in catalog.GUIDES]
        unit = {**unit, "path": path, "when": [when for when in unit.get("when", ()) if when != "optional"]}
        if not path:
            return []
    runs: list[Run] = []
    for line in Writer(facts, number).write({"n": 1, "units": [unit]}, {}):
        after = [run[:1] if len(run) > 1 and run[1] == "position" else run for run in line.runs]
        runs += [[" : "], [after[0][0][:1].lower() + after[0][0][1:], *after[0][1:]], *after[1:]] if runs else after
    return [*runs, [" (facultatif)"]] if optional else runs


def _step(step: dict[str, Any], solved: dict[str, Any], writer: Writer, facts: Facts,
          gaps: Mapping[str, Mapping[str, Any]], advice: list[list[Run]]) -> dict[str, Any]:
    where = step.get("position")
    rows: list[dict[str, Any]] = []
    writer.new_step()
    for action, fact in zip(step["actions"], solved["actions"], strict=True):
        new = _rows(action, fact, writer, gaps.get(f"{step['stable_id']}.{action['n']}"))
        if rows and new and new[0]["line"].piece and "gap" not in new[0] and rows[-1]["line"].take(new[0]["line"]):
            rows[-1]["t"] = rows[-1]["line"].runs
            rows[-1]["with"] = [*rows[-1].get("with", ()), action["n"], *new[0].get("with", ())]
            if "img" in new[0]:
                rows[-1]["img"] = rows[-1].get("img", 0) + new[0]["img"]
            if rows[-1]["line"].todo:
                rows[-1]["r"] = rows[-1]["line"].todo
            new = new[1:]
        if rows and new and _unread(new[0]) and rows[-1]["t"] == new[0]["t"] and _unread(rows[-1]):  # said once, and it says for which lines
            rows[-1]["with"] = [*rows[-1].get("with", ()), action["n"], *new[0].get("with", ())]
            if "img" in new[0]:
                rows[-1]["img"] = rows[-1].get("img", 0) + new[0]["img"]
            new = new[1:]
        rows += new
    for row, after in zip(rows, [*rows[1:], None][:len(rows)], strict=True):
        # A colon that announced the picture of the source, or that nothing follows.
        alone = "img" in row or after is None or any(fact["do"] in GOING for fact in after["line"].facts[:1])
        if alone and row["t"][-1][0].endswith(" :"):
            row["t"] = tidy([*row["t"][:-1], [row["t"][-1][0][:-2]]])
        row.pop("line")
    by_hand = rewrites.of(writer.french.guide, step["step"])
    if by_hand:
        rows = rewrites.rows(by_hand, rows, writer)
    if not rows:
        written = any(action.get("units") for action in step["actions"])
        rows = [{"id": "a0", "t": [["Tout est dans « À préparer »." if step.get("ready") else "Passer à l'étape suivante."]]}
                if written or step.get("ready") else
                {"id": "a0", "t": [["Étape sans action décrite."]], "r": ["info"]}]
    images = sum((action.get("image") or {}).get("count", 0) for action in step["actions"])
    if images and not any(row.get("img") for row in rows):
        rows[-1]["img"] = images
    for row, after in zip(rows, [*rows[1:], None], strict=True):
        opponents.tell_unknown(row, after)
    if step.get("start") and where:
        rows.insert(0, {"id": arrivals.START, "t": [["Aller en "], position([where["x"], where["y"]])]})
    return {
        "id": step["stable_id"], "n": step["step"], "at": [where["x"], where["y"]] if where else None,
        "quests": _quests(solved),
        "tips": [{"id": f"t{index}", "t": runs} for index, runs in enumerate(advice, 1)],
        "lines": layout.arrange(rows, bool(by_hand), facts.quest_names),
    }


def _quests(solved: dict[str, Any]) -> list[int]:
    found: list[dict[str, Any]] = [fact.get("quest") or {} for fact in solved["actions"]]
    return list(dict.fromkeys(quest["id"] for quest in found if quest.get("status") == "resolved"))


def _unread(row: dict[str, Any]) -> bool:
    return row["t"] in ([[UNREAD]], [["Conseil à écrire"]]) and "gap" not in row


def _rows(action: dict[str, Any], solved: dict[str, Any], writer: Writer,
          gap: Mapping[str, Any] | None) -> list[dict[str, Any]]:
    lines: list[Line] = writer.write(action, solved)
    if not lines:
        return []
    out = []
    pictured = [index for index, line in enumerate(lines) if "capture" in line.todo]
    shown = (pictured or [0])[0] if action.get("image") else -1
    legs = 0
    for index, line in enumerate(lines):
        # The zaap a way starts from hangs on the line beside it: the others keep their identifiers.
        leg = next((fact["do"] for fact in line.facts if fact.get("first_leg")), "") if len(lines) > 1 else ""
        rank = index - legs
        legs += bool(leg)
        row: dict[str, Any] = {"id": f"a{action['n']}" + (f".{rank}" if rank else "") + {"at": "-zaap", "reach": "-zaapi"}.get(leg, ""), "t": line.runs, "line": line}
        if action["checklist"] and line.listed:
            row["check"] = 1
        if line.todo:
            row["r"] = line.todo
        if index == shown:
            row["img"] = action["image"]["count"]
        if not index and gap is not None and (doubt := disputes.doubt(gap)):
            row["gap"] = doubt
        out.append(row)
    return out


def _counts(steps: list[dict[str, Any]]) -> dict[str, Any]:
    lines = [line for step in steps for line in step["lines"]]
    asked = [line.get("r", ()) for line in lines]
    return {"steps": len(steps), "lines": len(lines),
            "photos": sum("capture" in reasons and "conseil" not in reasons for reasons in asked),
            "advice": sum("conseil" in reasons for reasons in asked), "infos": sum("info" in reasons for reasons in asked),
            "tips": sum(len(step["tips"]) for step in steps)}


def dump(guide: dict[str, Any]) -> str:
    """One line per step: a diff shows which steps changed."""
    head = {key: value for key, value in guide.items() if key != "steps"}
    text = json.dumps(head, ensure_ascii=False, separators=(",", ":"))
    rows = ",\n".join(json.dumps(step, ensure_ascii=False, separators=(",", ":")) for step in guide["steps"])
    return f'{text[:-1]},"steps":[\n{rows}\n]}}\n'

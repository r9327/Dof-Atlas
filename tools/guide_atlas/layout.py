"""Last look at the lines of a step: how they read, never what they say.

- several answers in a row become a numbered list under "Parler à X, puis répondre dans l'ordre :";
- a colon only stays before a real list;
- a remark alone between brackets, or the same line twice, joins the line before;
- a long list of objects takes one line each.

A line cut in several keeps its ID: the parts are ``a1-1``, ``a1-2``.
"""
from __future__ import annotations

import re
from collections.abc import Container
from typing import Any

from tools.guide_atlas import arriving
from tools.guide_atlas.lines import tidy

Row = dict[str, Any]
Run = list[Any]
_ANSWER = r"répondre « [^«»]* »"
_CHAIN = re.compile(rf"(?:, |(?:, | )puis )?({_ANSWER}(?:(?:, puis |, | puis | et ){_ANSWER})+)", re.I)
_SAID = re.compile(r"« [^«»]* »")
# What the last answer brings about, once it has its own line.
_AFTER = ((re.compile(r"^ : un combat\b"), "Un combat"),
          (re.compile(r"^(?:,| pour| :)* commencer la quête "), "Quête commencée : "),
          (re.compile(r"^(?:,| pour| :)* commencer les quêtes "), "Quêtes commencées : "),
          (re.compile(r"^(?:,| pour| :)* terminer la quête "), "Quête terminée : "),
          (re.compile(r"^(?:,| pour| :)* terminer les quêtes "), "Quêtes terminées : "),
          (re.compile(r"^(?:[,;:]|\)| pour| puis)* +"), ""))
# Words that announce what follows them.
ANNOUNCES = re.compile(
    r"\b(suivant(?:e?s)?|ci-dessous|ces|cas|vérifier|prévoir|préparer|réunir|rassembler|ordre|ainsi|selon|choix|choisir|objectifs?|recette|contenu|"
    r"déroulement|résumé|ressources|liste|besoin|parmi|chacun|ingrédients|faut|avoir|vaincre|capturer|fabriquer|obtenir|acheter|donner|"
    r"terminer|réponses?|pour|manières|façons|vagues|règles|effets|états?|mécaniques|étapes|conditions|positions|personnages|dépend|1 sur|une seule)\b", re.I)
_BRACKETS = re.compile(r"^\((.*)\)\.?$", re.S)
_OBJECT = re.compile(r", (?=\d+ × $)")
_INSIDE = re.compile(r"^Dans (?:la mine|les égouts|la grotte)$")
_CHOICES = re.compile(r"\bpositions (?:possibles|suivantes)|\bces positions", re.I)
_TO_SAY = re.compile(r"\bchoisir les réponses suivantes( pour [^:]*?)? :$", re.I)
_SEE = re.compile(r"(?:Conseil : )?[Vv]oir la capture")
_PATH = re.compile(r"Suivre le chemin[\w ]* de la capture(?: :)?")
_WALKED = re.compile(r"Aller (?:en|\d)|(?:Comme|Passer|Prendre|Monter|Descendre|Sortir|Entrer|La porte|Le passage|Revenir)\b")
_VERBS = {"bateau": "Prendre le bateau", "kart": "Prendre le kart", "péniche": "Prendre la péniche", "barque": "Prendre la barque",
          "plate-forme": "Prendre la plate-forme", "escalier": "Prendre l'escalier", "zaapi": "Prendre le zaapi", "zaap": "Prendre le zaap",
          "portail": "Passer par le portail", "tunnel": "Passer par le tunnel", "passage": "Passer par le passage",
          "porte": "Passer par la porte", "la porte": "Passer par la porte", "l'arche": "Passer par l'arche", "cloche": "Prendre la cloche",
          "sous-marin": "Prendre le Sous-marin", "scaraplane": "Prendre le Scaraplane", "vers les": "Aller vers les",
          "l'entrée des égouts": "Passer par l'entrée des égouts", "entrée des égouts": "Passer par l'entrée des égouts",
          "temple des douze": "Entrer dans le Temple des Douze", "tour des voyageurs": "Entrer dans la Tour des Voyageurs",
          "palais de sufokia": "Passer par le Palais de Sufokia", "salle du portail": "Aller dans la Salle du Portail",
          "l'avant-poste des voyageurs": "Aller à l'Avant-poste des Voyageurs", "avant-poste des voyageurs": "Aller à l'Avant-poste des Voyageurs",
          "la caserne": "Entrer dans la caserne", "sous terre": "Aller sous terre"}
_WAY = re.compile(rf"({'|'.join(_VERBS)})\b", re.I)
_SIGN = re.compile(r"(?:Station )?\w+bz(?: \w+bz)*")  # the signs of Osavora, in the language of the place
_SHOWN = re.compile(r"\b(?:ainsi|dans l'ordre)\b[^:]* :$")  # only a picture says how
_NEXT = re.compile(r"(?:Une fois|Vérifier|Équiper|Reparler|Entrer|Descendre|Monter|Aller|Parler|Cliquer|Passer|Prendre|Traverser)\b")
_LISTING = re.compile(r"\b(?:cas|choix|choisir|objectifs|chemin|tâches|étapes|instructions|voulu|suivante?s?|positions?|façons|ces PNJ|S'il)\b|^\d+\. ")
_VERB = re.compile(r"(?:[A-ZÉ][a-zéè]+(?:er|ir|re)|Se \w+|Une fois|Avec)\b(?<!Pour)")
_STEPS = re.compile(r"(?:, l'étape \d+)+$")
_ONE_OF = re.compile(r",? choisir une des réponses suivantes(?=[^:]* :$)")
_ANSWERED = re.compile(r"(?:\d+\. )?répondre « ([^«»]*) »", re.I)
# A line of the guide, not something to say to an NPC.
_GESTURE = re.compile(r"(?:aller|parler|quête|une fois|entrer|sortir|obtenir|utiliser|cliquer|passer|monter|descendre|lui |reparler|vérifier|un combat|voir|combat|\d+ (?:×|cas))\b", re.I)
LONG = 150


def text(row: Row) -> str:
    return "".join(run[0] for run in row["t"])


def arrange(rows: list[Row], by_hand: bool = False, quests: Container[str] = ()) -> list[Row]:
    """``by_hand``: a step written whole by Atlas, whose colons were put on purpose; ``quests``: their names in the game."""
    rows = arriving.choices(rows, _absorb)
    placed = _places(_staying(_together(_answers([part for row in _met(rows) for part in objects(row)]))))
    arriving.titled([row for row in placed if not _owner(row)], quests)
    out = _pictures(_ways(placed))
    return out if by_hand else _colons(out)


def _met(rows: list[Row]) -> list[Row]:
    return arriving.said(rows, _owner, _absorb)


def _owner(row: Row) -> bool:
    return "conseil" in row.get("r", ())


# -- dialogues ----------------------------------------------------------------
def dialogue(row: Row) -> list[Row]:
    for index, run in enumerate(row["t"]):
        match = _CHAIN.search(run[0]) if len(run) == 1 and not _owner(row) else None
        if not match:
            continue
        before = tidy([*row["t"][:index], [run[0][:match.start()].rstrip(" ,:")]])
        alone = not "".join(part[0] for part in before)
        advice = len(before) == 1 and before[0][0] == "Conseil"
        head = [["Conseil : répondre dans l'ordre :"]] if advice else [["Répondre dans l'ordre :"]] if alone else [*before, [", puis répondre dans l'ordre :"]]
        parts = [head, *[[[f"{number}. {said}"]] for number, said in enumerate(_SAID.findall(match[1]), 1)]]
        left = [[run[0][match.end():]], *row["t"][index + 1:]]
        if "".join(part[0] for part in left).strip(" .,"):
            for pattern, words in _AFTER:
                if pattern.match(left[0][0]):
                    left[0] = [pattern.sub(words, left[0][0], count=1)]
                    break
            parts.append(left)
        first, *others = [{"id": f"{row['id']}-{number}", "t": tidy(part)} for number, part in enumerate(parts)]
        return [{**row, "t": first["t"]}, *others[:-1], *dialogue(others[-1])]
    return [row]


# -- lists --------------------------------------------------------------------
def objects(row: Row) -> list[Row]:
    """"3 × A, 2 × B, 5 × C" too long for one line."""
    if len(text(row)) <= LONG or _owner(row):
        return dialogue(row)
    parts: list[list[Run]] = [[]]
    for run in row["t"]:
        cuts = _OBJECT.split(run[0]) if len(run) == 1 else [run[0]]
        parts[-1].append([cuts[0], *run[1:]])
        parts += [[[cut]] for cut in cuts[1:]]
    if len(parts) < 4:
        return dialogue(row)
    first, *others = [tidy(part) for part in parts]
    return [{**row, "t": first}, *[{"id": f"{row['id']}-{number}", "t": part} for number, part in enumerate(others, 1)]]


def _together(rows: list[Row]) -> list[Row]:
    out: list[Row] = []
    for row in rows:
        last = next((made for made in reversed(out) if not _owner(made)), None)
        if text(row) == "(à la surface)":
            row = {**row, "t": [["Remonter à la surface"]]}
        said = _BRACKETS.match(text(row))
        if said and len(row["t"]) == 1 and last and not text(last).endswith(" :") and " : " not in said[1]:
            last["t"] = tidy([*last["t"], [f" ({said[1]})"]])
            _absorb(last, row)
            continue
        if said:
            runs = [list(run) for run in row["t"]]
            runs[0][0] = runs[0][0].removeprefix("(")
            runs[-1][0] = runs[-1][0].rstrip(".").removesuffix(")")
            runs[0][0] = runs[0][0][:1].upper() + runs[0][0][1:]
            row = {**row, "t": tidy(runs)}
        if out and row["t"] == out[-1]["t"] and not _owner(row) and not row.get("check"):
            if text(row) == "Sortir":
                out[-1]["t"] = [["Sortir 2 fois"]]
                _absorb(out[-1], row)
                continue
            again = [[run[0][:1].lower() + run[0][1:]] if not index and len(run) == 1 else run for index, run in enumerate(row["t"])]
            row = {**row, "t": tidy([["Puis encore : "], *again])}
        out.append({**row})
    return out


def _absorb(last: Row, row: Row) -> None:
    """The line joins the one before, with its picture and its reasons."""
    if row["id"].split(".")[0] != last["id"].split(".")[0]:
        last["with"] = [*last.get("with", ()), int(re.split(r"[.-]", row["id"][1:])[0])]
    last["with"] = [*last.get("with", ()), *row.get("with", ())]
    if not last["with"]:
        del last["with"]
    if row.get("img"):
        last["img"] = last.get("img", 0) + row["img"]
    if row.get("r"):
        last["r"] = [*last.get("r", ()), *[reason for reason in row["r"] if reason not in last.get("r", ())]]


def _places(rows: list[Row]) -> list[Row]:
    """"Positions possibles :" then one "Aller en [x,y]" each: they are choices, on one line, not a trip."""
    out: list[Row] = []
    index = 0
    while index < len(rows):
        row = rows[index]
        out.append(row)
        index += 1
        if row.get("r") or not _CHOICES.search(text(row)):
            continue
        size = 0
        while index + size < len(rows) and _lone(rows[index + size], rows[index + size + 1:]):
            size += 1
        if size > 1:
            row["t"] = tidy([*row["t"][:-1], [row["t"][-1][0].removesuffix(" :"), *row["t"][-1][1:]]])
            for number, place in enumerate(rows[index:index + size]):
                row["t"] = tidy([*row["t"], [", " if number else " : "], place["t"][1]])
                _absorb(row, place)
            index += size
    return out


def _staying(rows: list[Row]) -> list[Row]:
    """"Dans la mine" alone, then the way: the player is inside already and must not leave."""
    for row in rows:
        if _INSIDE.search(text(row)):
            row["t"] = [["Rester " + text(row)[0].lower() + text(row)[1:]]]
    return rows


def _lone(row: Row, after: list[Row]) -> bool:
    """A position with nothing to do there."""
    return (len(row["t"]) == 2 and row["t"][0] == ["Aller en "] and not row.get("img") and not row.get("r")
            and (not after or after[0]["id"].split(".")[0] != row["id"].split(".")[0]))


def _answers(rows: list[Row]) -> list[Row]:
    """"choisir les réponses suivantes :" then one answer a line: numbered, as any dialogue."""
    index = 0
    while index < len(rows):
        heading = rows[index]
        if _ONE_OF.search(heading["t"][-1][0]) and not _owner(heading):
            heading["t"] = [*heading["t"][:-1], [_ONE_OF.sub(", puis choisir une réponse", heading["t"][-1][0]), *heading["t"][-1][1:]]]
        match = _TO_SAY.search(text(heading))
        index += 1
        if not match or _owner(rows[index - 1]):
            continue
        size = 0
        while index + size < len(rows) and _is_answer(rows[index + size]):
            size += 1
        if size:
            heading, last = rows[index - 1], rows[index - 1]["t"][-1][0]
            start = len(last) - len(match[0])
            words = ("répondre dans l'ordre" if size > 1 else "répondre") + (match[1] or "") + " :"
            before = last[:start].rstrip(" ,")
            joined = f"{before}, puis {words}" if start or len(heading["t"]) > 1 else words[0].upper() + words[1:]
            heading["t"] = tidy([*heading["t"][:-1], [joined.replace("puis, puis", "puis")]])
            for number, row in enumerate(rows[index:index + size], 1):
                said = _ANSWERED.sub(r"\1", text(row)).strip(" «»")
                row["t"] = [[f"{number}. « {said} »" if size > 1 else f"« {said} »"]]
                row.pop("check", None)
            index += size
    return rows


def _is_answer(row: Row) -> bool:
    return len(row["t"]) == 1 and len(row["t"][0]) == 1 and not row.get("r") and not row.get("img") and not _GESTURE.match(text(row)) and not text(row).endswith(":") and (
        "«" not in text(row) or bool(_ANSWERED.fullmatch(text(row))))


def _pictures(rows: list[Row]) -> list[Row]:
    """No line sends to a picture Atlas does not have: the written way is enough, the place for the photo stays."""
    out: list[Row] = []
    for row, after in zip(rows, [*rows[1:], None], strict=True):
        said = text(row)
        if after is not None and not _owner(row) and (_SEE.fullmatch(said) or _PATH.fullmatch(said) and _WALKED.match(text(after))):
            if row.get("img"):
                after["img"] = after.get("img", 0) + row["img"]
                after["r"] = list(dict.fromkeys([*after.get("r", ()), *row.get("r", ())]))
            _absorb(after, {"id": row["id"], "t": [], **({"with": row["with"]} if row.get("with") else {})})
            continue
        runs = [list(run) for run in row["t"]]
        for run in runs:
            if len(run) == 1:
                run[0] = re.sub(r"^Sinon, S(?=uivre)", "Sinon, s", run[0])
                run[0] = re.sub(r"[Ss]uivre le chemin[^,(]* de la capture(?=$| :$)", lambda way: way[0].removesuffix(" de la capture"), run[0])
                run[0] = run[0].replace(" comme sur la capture", " au bon endroit").replace(" (voir la capture)", "")
        out.append({**row, "t": runs if any(run[0] for run in runs) else row["t"]})
    return out


def _ways(rows: list[Row]) -> list[Row]:
    """A way the source only names gets its verb; its link to the list one comes from says so."""
    arriving.listed(rows)
    for row in rows:
        arriving.word(row)
        arriving.tip(row)
        for run in row["t"][:1]:
            run[0] = re.sub(r"^(Une fois [^,:«]*, )([A-ZÉ])(?=[a-z]+(?:er|re|ir)\b)", lambda found: found[1] + found[2].lower(), run[0])
        if text(row).endswith("e placer au bon endroit") and row.get("img"):
            row["t"][-1][0] += " (photo à ajouter)"
        way = _WAY.match(row["t"][0][0]) if row["t"] and len(row["t"][0]) == 1 and not _owner(row) and not row.get("check") else None
        if way and not re.search(r":$|étape", text(row)):
            row["t"] = [[_VERBS[way[1].lower()] + row["t"][0][0][way.end():]], *row["t"][1:]]
        if not row.get("check") and re.match(r"\d+ maps? (?:à|en) ", row["t"][0][0]):
            row["t"] = [["Aller " + row["t"][0][0]], *row["t"][1:]]
        if len(row["t"]) == 1 and len(row["t"][0]) == 1 and _SIGN.fullmatch(text(row)):
            name = text(row).removeprefix("Station ")
            row["t"] = [[f"Choisir la station {name}" if name != text(row) else f"Cliquer sur « {name} »"]]
        if re.fullmatch(r"L'étape \d+", text(row)):
            row["t"] = [[f"Revenir à la liste, à {text(row)[0].lower()}{text(row)[1:]}"]]
        _steps(row)
        if len(row["t"]) > 1 and row["t"][0] == ["La quête "] and row["t"][1][1:2] == ["quest"] and re.match(r"$|, donjon $| :$", "".join(run[0] for run in row["t"][2:3])):
            row["t"] = row["t"][1:]  # a line that only names a quest: its colour says what it is
    return rows


def _steps(row: Row) -> None:
    """"X, l'étape 80, l'étape 81": where it comes from, between brackets."""
    last = row["t"][-1]
    if len(last) > 1 or _owner(row):
        return
    last[0] = re.sub(r"^((?:Sinon, r|R)evenir à) la liste, à l'étape 1, l'étape 2$", r"\1 une des listes : étape 1 ou étape 2", last[0]) if len(row["t"]) == 1 else last[0]
    found = _STEPS.search(last[0])
    if found and not re.search(r"étape \d+$", last[0][:found.start()]):
        numbers = [f"étape {number}" for number in re.findall(r"\d+", found[0])]
        if len(numbers) == 1 and text(row).startswith("Aller en ["):
            last[0] = f"{last[0][:found.start()]}, puis passer à l'{numbers[0]}"
            return
        last[0] = last[0][:found.start()] + " (" + " et ".join(filter(None, [", ".join(numbers[:-1]), numbers[-1]])) + ")"
    last[0] = re.sub(r" : l'(étape \d+)$", r" : \1", last[0])


# -- colons -------------------------------------------------------------------
def _colons(rows: list[Row]) -> list[Row]:
    rows = _unwritten(rows)
    seen = [row for row in rows if not _owner(row)]
    for row, after in zip(seen, [*seen[1:], None][:len(seen)], strict=True):
        said = text(row)
        if not said.endswith(":") or announces(row, after):
            continue
        shown = _SHOWN.search(said)
        row["t"] = tidy([*row["t"][:-1], [row["t"][-1][0].rstrip(" :") + (" (photo à ajouter)" if shown else "")]])
        if shown:
            row["img"] = row.get("img") or 1
    return rows


def _unwritten(rows: list[Row]) -> list[Row]:
    """A heading whose whole content is still a piece of advice to write says nothing to the player."""
    out: list[Row] = []
    for index, row in enumerate(rows):
        after = next((other for other in rows[index + 1:] if not _owner(other)), None)
        if index + 1 < len(rows) and _owner(rows[index + 1]) and not _owner(row) and text(row).endswith(":") and not announces(row, after):
            if not _VERB.match(text(row)) and all(len(run) == 1 for run in row["t"]):
                _absorb(rows[index + 1], row)
                continue
        out.append(row)
    return out


def announces(row: Row, after: Row | None) -> bool:
    if after is None:
        return False
    if after.get("check") or re.match(r"\d+[.)] ", text(after)) or text(row).startswith("Pour la quête ") and not text(after).startswith(("Aller en ", "Sortir")):
        return True
    if text(after).startswith(("Aller en ", "Sortir")) or not ANNOUNCES.search(text(row)):
        return False
    first = text(after).split(" ")[0]
    return not _NEXT.match(text(after)) or text(row).startswith(first) or bool(_LISTING.search(text(row)))

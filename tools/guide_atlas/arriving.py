"""How a line says that one has arrived, won or entered: the gesture that follows joins it."""
from __future__ import annotations

import re
from collections.abc import Callable, Container
from itertools import pairwise
from typing import Any

from tools.guide_atlas.lines import tidy

Row = dict[str, Any]
_WON = re.compile(r"^Après avoir obtenu ou vaincu (\d+ × )?$")
_PLACE = re.compile(r"^En arrivant, ((?:l'|la |le )?[A-ZÎÉ][^,:]*|la maison)(?:, | (?=à obtenir)|$)")
_SPOT = re.compile(r"^En arrivant, (?=(?:sur|dans|en bas)\b)")
_GESTURE = re.compile(r"[A-ZÉ][a-zéè]+(?:er|ir|re)\b|Lui ")
_IN = ((re.compile(r"(?=(?:Île|Îlot)\b)"), "sur l'"), (re.compile(r"(?=(?:Enutrosor|Srambad|Xélorium|Ecaflipus)$)"), "dans la dimension "),
       (re.compile(r"(?=Externam$)"), "à "), (re.compile(r"(?=Éther$)"), "dans l'"), (re.compile(r"(?=Cirque\b)"), "au "),
       (re.compile(r"(?=Champs\b)"), "dans les "), (re.compile(r"(?=Dimension\b)"), "dans la "), (re.compile(r""), "dans "))


def said(rows: list[Row], owner: Callable[[Row], bool], absorb: Callable[[Row, Row], None]) -> list[Row]:
    out: list[Row] = []
    for row in rows:
        if not owner(row):
            _arrived(row)
        last = out[-1] if out else None
        if last and not owner(last) and not owner(row) and _joins(last, row):
            absorb(last, row)
            continue
        out.append(row)
    return out


def choices(rows: list[Row], absorb: Callable[[Row, Row], None]) -> list[Row]:
    """The other case says "sinon"; "(voir l'étape 3)" goes with the line it explains."""
    out: list[Row] = []
    for row in rows:
        before = "".join(run[0] for run in out[-1]["t"]) if out else ""
        first = row["t"][0]
        if len(first) == 1 and first[0] == "Aller en " and re.match(r"(?:Si vous l'avez déjà|Entre \d+ h et \d+ h), aller (?:en|à) [^,]*$", before):
            first[0] = "Sinon, aller en "
        if out and first[0].startswith("Si vous l'avez déjà, ") and len(out[-1]["t"][0]) == 1:
            out[-1]["t"][0][0] = re.sub(r"^(Vérifier que vous n'avez pas) (?!déjà)", r"\1 déjà ", out[-1]["t"][0][0])
        whole = re.fullmatch(r"Terminer le guide (« [^»]+ »)(?:, le guide (« [^»]+ »))?", before)
        if whole and first[0].startswith("Obtenir "):
            gives = f"Les guides {whole[1]} et {whole[2]}, une fois terminés, donnent " if whole[2] else f"Le guide {whole[1]}, une fois terminé, donne "
            out[-1]["t"] = tidy([[gives + first[0].removeprefix("Obtenir ")], *row["t"][1:]])
            absorb(out[-1], row)
            continue
        note = re.fullmatch(r"(?:Conseil : v|V)(oir l'étape \d+)", "".join(run[0] for run in row["t"]))
        if note and out and not out[-1].get("r") and not before.endswith(":"):
            out[-1]["t"] = tidy([*out[-1]["t"], [f" (v{note[1]})"]])
            absorb(out[-1], row)
            continue
        out.append(row)
    return out


def _arrived(row: Row) -> None:
    first = row["t"][0]
    if len(first) > 1:
        return
    won = _WON.match(first[0])
    if won and len(row["t"]) > 1:
        met = row["t"][1][1:2] in (["monster"], ["boss"])
        after = [list(run) for run in row["t"][2:]]
        if after and len(after[0]) == 1:
            after[0][0] = re.sub(r"^ en $", ", aller en ", after[0][0])
        row["t"] = tidy([["Après avoir vaincu " if met else "Une fois que vous avez " + (won[1] or "")], row["t"][1], *after])
        return
    place = _PLACE.match(first[0])
    if place:
        where = next(words for pattern, words in _IN if pattern.match(place[1])) + place[1]
        left = first[0][place.end():]
        first[0] = f"Une fois {where}" + (", obtenir :" if left == "à obtenir :" else f", {left}" if left else "")
    first[0] = _SPOT.sub("Une fois ", first[0])
    if first[0] == "En arrivant, faire avancer la quête " and len(row["t"]) == 2:
        row["t"] = [["En arrivant, la quête "], row["t"][1], [" avance"]]


def word(row: Row) -> None:
    """The set phrases that read badly once the names are in: a purchase, a price, waves, a range of steps."""
    runs = row["t"]
    seller = len(runs) > 2 and len(runs[0]) == 1 and runs[0][0].lower().endswith("acheter auprès de ") and runs[1][1:2] == ["npc"]
    if seller and not re.match(r"L(?:e|es|a|')\b", runs[1][0]):
        runs[0][0] = runs[0][0].removesuffix("auprès de ") + "à "
        runs[2][0] = re.sub(r"^, ", " : ", runs[2][0])
    for run, after in pairwise(runs):
        if len(run) == 1 and after[1:2] in (["monster"], ["boss"]):
            run[0] = re.sub(r"( %|^|obtenir) depuis $", r"\1 sur ", run[0]).replace("  ", " ")
    for run, after in pairwise(runs):
        if run[1:2] == ["quest"] and len(after) == 1:  # "la quête X, le guide « Y »": where that quest is told
            after[0] = re.sub(r"^, le guide (« [^»]+ »)( de l'étape \d+ à l'étape \d+)?", lambda found: f" (guide {found[1]}{',' if found[2] else ''}{found[2] or ''})", after[0])
    if runs[0][0] == "Aller au donjon " and len(runs) > 2:
        runs[2][0] = re.sub(r"^ (?=dans )", ", ", runs[2][0])
    buys = bool(re.search(r"(?:^A|: a)cheter $", runs[0][0]) or runs[0][0].startswith("Acheter "))
    for run in runs:
        if len(run) == 1:
            said = " à " if buys and run[0] == " avec " else run[0].replace("» ou répondre «", "» ou «")
            said = re.sub(r"^Conseil : but, (?=[Vv]aincre|obtenir)", "But : ", said).replace("But : Vaincre", "But : vaincre")
            said = re.sub(r"^Conseil : \((\d+ vagues)\)$", r"Le combat compte \1", said).replace("Conseil : Ne ", "Conseil : ne ")
            said = {"Monter (à la surface)": "Monter à la surface", "En passant sur la map": "La quête avance en entrant sur la carte",
                    "Retour arrière": "Revenir en arrière"}.get(said, said)
            said = re.sub(r"^Puis encore : (?:passer par|(aller)) ", lambda found: "Aller encore " if found[1] else "Prendre encore ", said)
            said = re.sub(r"\(l'(étape \d+)\)", r"(\1)", said)
            said = re.sub(r"^Passer par (l'échelle|l'escalier|le passage)\b", r"Prendre \1", said)
            said = re.sub(r"^Passer par (?=l'(?:alambic|établi|enclume)\b)", "Utiliser ", said)
            said = re.sub(r"^Passer par la carte$", "Traverser simplement cette carte", said)
            said = re.sub(r"^(|Lui parler à nouveau(?: \d fois)?), (?=donner les ressources\b)", r"\1 pour ", said)
            said = re.sub(r"^, donner (?=\d|l'|la |le )", " et lui donner ", said)
            said = re.sub(r"^La (Salle des Dopeuls), aller", r"Dans la \1, aller", said)
            said = re.sub(r"^Passer par le bateau\b", "Prendre le bateau", said)
            said = re.sub(r"^À la fin du donjon, Ne pas sortir.*", "Ne pas sortir à la fin du donjon", said)
            said = re.sub(r"^L'(?=Avant-poste des Voyageurs$)", "Dans l'", said)
            said = re.sub(r"téléporté, l'avant-poste", "téléporté dans l'Avant-poste", said, flags=re.I)
            said = re.sub(r"\b(\d+ vagues)( de \d+ monstres.*) \(\1\)$", r"\1\2", said)
            said = re.sub(r"» (\d[\d ]*kamas)$", r"» (\1)", said)
            said = re.sub(r"\b(\d{2,3})(\d{3})(?= kamas)", r"\1 \2", said)
            said = re.sub(r"^, (l'étape \d+) jusqu'à (?=l'étape)", r" : de \1 à ", said)
            said = re.sub(r"(?:^|,)( ?)à (\d+) à (\d+ %)|(?<=obtenir) à (\d+) à (\d+ %)", _rate, said)
            said = re.sub(r"\b(de groupe), (à \d+ au plus) contre\b", r"\1 (\2) contre", said)
            run[0] = re.sub(r"\b(en solo|de groupe), (\d+ vagues) contre\b", r"\1, en \2, contre", said)


def tip(row: Row) -> None:
    """A piece of advice that is in fact a condition, a check or a way out is said as one."""
    runs = row["t"]
    said = runs[0][0]
    if re.match(r"Conseil : avoir terminé la quête $", said) and len(runs) > 2 and runs[2][0].removeprefix(" dans l'ordre") in (", lui parler à nouveau", ", entrer"):
        then = "lui parler" if "parler" in runs[2][0] else "entrer"
        row["t"] = [["Il faut avoir terminé la quête "], runs[1], [f" pour {then}"], *runs[3:]]
        return
    for before, after in (("avoir terminé", "Il faut avoir terminé"), ("vérifier que", "Vérifier que"), ("faire un défi sur", "Faire si possible un défi sur"),
                          ("prévoir", "Prévoir"), ("en cas d'échec", "En cas d'échec"), ("ne pas", "Ne pas"), ("affronter", "Le combat est contre")):
        if said.startswith("Conseil : " + before):
            runs[0][0] = after + said.removeprefix("Conseil : " + before)


def titled(rows: list[Row], names: Container[str]) -> None:
    """What stands over a list of objects or monsters says what the list is for."""
    for row, after in pairwise(rows):
        first = row["t"][0]
        whole = "".join(run[0] for run in row["t"]).removesuffix(" :")
        if row.get("check") or not re.match(r"\d+ × ", after["t"][0][0]):
            continue
        quests = [run for run in row["t"] if run[1:2] == ["quest"]]
        if len(quests) == 1 and whole.removeprefix("La quête ") == quests[0][0]:
            row["t"] = [["Pour la quête "], quests[0], [" :"]]
        elif len(first) == 1 and re.match(r"Vaincre les monstres (?:suivants|ci-dessous)$", whole):
            row["t"] = [["Vaincre ces monstres :"]]
        elif len(first) == 1 and re.match(r"Sur les monstres \(", whole):
            row["t"] = tidy([["Vaincre ces monstres" + first[0].removeprefix("Sur les monstres").removesuffix(" :")], *row["t"][1:], [" :"]])
        elif len(row["t"]) == 1 and len(first) == 1 and whole.casefold() in names:
            row["t"] = [[f"Pour la quête {whole} :"]]


def _rate(found: re.Match[str]) -> str:
    return f"{found[1]}de {found[2]} à {found[3]}" if found[2] else f" de {found[4]} à {found[5]}"


def listed(rows: list[Row]) -> None:
    """"Vérifier que vous avez :" then "35 × Bois", without a second verb; what is in the bag is used, not clicked."""
    heading = ""
    for row in rows:
        if row["t"][0][0].startswith("Cliquer sur ") and re.match(r"Cliquer sur (?!le puits)[^,]*,? dans vos (?:objets de quête|consommables)", "".join(run[0] for run in row["t"])):
            row["t"][0] = ["Utiliser " + row["t"][0][0].removeprefix("Cliquer sur "), *row["t"][0][1:]]
        if row.get("check"):
            verb = re.match(r"(Rapporter|Montrer|Obtenir) (?=\d|$)", row["t"][0][0])
            if verb and re.search(r"obtenir|vaincre|vérifier|avez|fabriquer" if verb[1] == "Obtenir" else r"vérifier|avez|avoir|préparer|réuni|obtenir|récupérer|donner|acheter", heading, re.I):
                row["t"] = tidy([[row["t"][0][0][verb.end():], *row["t"][0][1:]], *row["t"][1:]])
        elif not row.get("r"):
            said_ = "".join(run[0] for run in row["t"])
            heading = said_ if said_.endswith(":") else ""


def _joins(last: Row, row: Row) -> bool:
    """"Une fois dans la Tour" + "Parler à X": one gesture, one line."""
    before = "".join(run[0] for run in last["t"])
    first = row["t"][0]
    if row.get("check") or len(first) > 1:
        return False
    if before == "Entrer" and re.match(r"Passer par la (?:grande |petite )?(?:porte|grille|bouche)", first[0]):
        last["t"] = [["Entrer" + first[0].removeprefix("Passer")], *row["t"][1:]]
        return True
    if [first[0]] == ["Entrer"] and len(row["t"]) == 1 and re.match(r"(?:Cliquer sur|Parler à) [^,:]*$", before):
        last["t"] = tidy([*last["t"], [", puis entrer" if " pour " in before else " pour entrer"]])
        return True
    waits = re.match(r"(?:Une fois (?:que vous avez|dans|sur|à|au)|Après avoir vaincu) [^,:]*$", before)
    again = first[0].removeprefix("En arrivant, ")
    again = again[:1].upper() + again[1:]
    if not waits or not _GESTURE.match(again):
        return False
    last["t"] = tidy([*last["t"], [", " + again[0].lower() + again[1:]], *row["t"][1:]])
    return True

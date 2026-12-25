"""One source fact -> the French words Atlas writes for it.

A run is ``[text]``, ``[text, role]`` or ``[text, role, game ID]``. A function
returns the runs and the review reason of what the fact leaves unknown.
"""
from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

from tools.guide_atlas import catalog
from tools.guide_atlas.facts import WORN, Facts
from tools.guide_atlas.words import (
    BAGS, DIRECTIONS, EXITS, PLACES, RANKS, RELATIONS, SIDES, UNITS, WATCHES, bare, looked, of, times, with_article,
)

Run = list[Any]
Said = tuple[list[Run], str]
KINDS = {"item": "items", "monster": "monsters", "dungeon": "dungeons", "quest": "quests"}
UNNAMED = {"item": "objet", "monster": "monstre", "dungeon": "donjon", "quest": "quête"}
# Verb written before what the fact names; "donjon"/"guide" need no other word.
VERBS = {
    "obtain": "obtenir", "use_item": "utiliser", "give": "donner", "craft": "fabriquer", "buy": "acheter",
    "equip": "équiper", "beat": "vaincre", "have": "vérifier que vous avez", "have_not": "vérifier que vous n'avez pas",
    "prepare": "prévoir", "capture": "capturer", "challenge": "faire un défi sur", "facing": "affronter",
    "exchange": "échanger", "unlock": "débloquer", "lose": "vous perdez", "enter_ref": "entrer dans",
    "allows": "ce guide permet d'obtenir", "like": "comme indiqué dans", "until": "jusqu'à", "from_to": "depuis",
    "against": "contre", "front_ref": "devant", "needless": "inutile si vous avez déjà", "drop_in": "déposer", "only_in": "uniquement dans",
    "have_all": "vérifier que vous avez les ressources de", "complete": "terminer", "once": "après avoir obtenu ou vaincu",
}
FIXED = {
    "wait": "attendre", "equip_idol": "équiper les idoles avant le combat", "or": "ou", "follower": "(personnage qui vous suit)",
    "stand": "se placer", "in_order": "dans l'ordre", "monsters": "sur les monstres", "farther": "au fond",
    "at_positions": "aux positions suivantes", "for_monster": "pour le succès du monstre", "in_group": "en groupe",
    "later": "(peut s'obtenir plus tard)", "not_used": "(ne sera pas consommé)", "drop": "à obtenir",
    "see_below": "voir la capture", "next_map": "aller à la map suivante", "same_time": "en même temps",
    "by_visit": "en passant sur la map", "next_step_for": "pour l'étape suivante", "capture_list": "à capturer",
    "alignment": "selon votre alignement", "done_list": "avoir terminé", "give_all": "donner les ressources", "choose_list": "choisir les réponses suivantes", "start_list": "commencer les quêtes suivantes", "start_one": "commencer une des quêtes suivantes",
    "end_list": "terminer les quêtes suivantes", "end_one": "terminer une des quêtes suivantes", "end_here": "terminer la quête", "dungeon_here": "terminer le donjon",
    "defend": "se défendre", "help": "proposer son aide", "insist": "insister", "say_yes": "répondre oui",
}


def position(xy: list[int], world: str = "") -> Run:
    """``world``: only when a zaap that is no longer written told it; ``worlds.place`` reads it."""
    return [f"[{xy[0]},{xy[1]}]", "position", *([world] if world else [])]


def entity(facts: Facts, kind: str, number: int, quantity: int | None = None) -> list[Run]:
    name = facts.name(KINDS[kind], number)
    if not name:
        return [[(f"{quantity} × " if quantity else "") + f"{UNNAMED[kind]} n° {number}"]]
    role = "boss" if kind == "monster" and facts.is_boss(number) else kind
    return [*([[f"{quantity} × "]] if quantity else []), [name, role, number]]


class French:
    """Words of the facts of one guide."""

    def __init__(self, facts: Facts, guide: int) -> None:
        self.facts = facts
        self.guide = guide
        self.spoken = ""  # the NPC of the last "talk to"
        self.other_guide = False  # another guide was named just before
        self.npc: int | None = None  # the NPC the resolver settled for this line
        self.named: frozenset[int] = frozenset()  # those the line names itself: a name nobody knows is somebody else

    def say(self, fact: dict[str, Any]) -> Said:
        code = fact["do"]
        special: Callable[[dict[str, Any]], Said] | None = getattr(self, f"_{code}", None)
        if special is not None:
            runs, reason = special(fact)
        elif code in FIXED:
            runs, reason = [[FIXED[code]]], ""
        else:
            named = self.thing(fact)
            runs, reason = ([[VERBS[code] + " "], *named], "") if named else ([[VERBS[code]]], "info")
        if fact.get("times", 1) > 1 and code not in ("up", "down", "through", "click"):
            runs = [*runs, [times(fact)]]
        if fact.get("again") and code != "talk":
            runs = [*runs, [" à nouveau"]]
        return runs, reason

    # -- names --------------------------------------------------------------
    def thing(self, fact: dict[str, Any]) -> list[Run]:
        """What the fact names by a game ID."""
        for kind in KINDS:
            if kind in fact:
                return entity(self.facts, kind, fact[kind], fact.get("quantity"))
        if "guide" not in fact and fact.get("name"):  # the source names it without a game ID
            return [[(f"{fact['quantity']} × " if fact.get("quantity") else "") + f"« {self.facts.text(fact['name'])} »"]]
        if "guide" not in fact:
            return []
        step = f"étape {fact['step']}" if fact.get("step") else ""
        if fact["guide"] == self.guide:
            return [[f"l'{step}" if step else "ce guide"]]
        title = f"le guide « {catalog.title(fact['guide'])} »" if fact["guide"] in catalog.GUIDES else "un guide à repérer"
        self.other_guide = fact.get("step") == 1  # its first step: the guide itself
        step = "" if self.other_guide else step
        return [[f"{title}, {step}" if step else title]]

    def dungeon(self, fact: dict[str, Any]) -> list[Run]:
        """"donjon Nid du Kwakwa", but "Donjon des Tofus" says it already."""
        named = self.thing(fact)
        return named if named[0][0].startswith("Donjon") else [["donjon "], *named]

    def quest(self, fact: dict[str, Any]) -> list[Run]:
        ids = [fact["quest"]] if "quest" in fact else fact.get("quests", [])
        name = self.facts.common_name("quests", ids)
        if not name:
            return self.thing(fact)
        return [["la quête "], [name, "quest", ids[0]] if len(ids) == 1 else [name, "quest"]]

    def place(self, fact: dict[str, Any]) -> str:
        """A place by its game name, else by its common noun."""
        if fact.get("name"):
            return with_article(self.facts.text(fact["name"]))
        for table in ("subareas", "areas"):
            if fact.get(table):
                return self.facts.common_name(table, fact[table])
        noun = PLACES.get(fact.get("at") or "", "")
        second = PLACES.get(fact.get("of") or "", "")
        inner = [f"({bare(second)})"] if second else []
        return " ".join([looked(noun, fact.get("look", ())), *inner]) if noun else ""

    def person(self, ids: list[int]) -> Run | None:
        name = self.facts.common_name("npcs", ids)
        number = self.npc if self.npc in ids else ids[0] if len(ids) == 1 else None
        if not name and number:
            name = self.facts.name("npcs", number)
        if not name:
            return None
        return [name, "npc", number] if number else [name, "npc"]

    # -- travel -------------------------------------------------------------
    def _walk(self, fact: dict[str, Any]) -> Said:
        return [[f"aller {fact['maps']} map{'s' if fact['maps'] > 1 else ''} {DIRECTIONS[fact['to']]}"]], ""

    def _at(self, fact: dict[str, Any]) -> Said:
        return [["jusqu'à " if fact.get("end") else "arriver en " if fact.get("arrive") else "aller en "], position(fact["to"], fact.get("world", ""))], ""

    def _reach(self, fact: dict[str, Any]) -> Said:
        """The stop of a zaap whose position nobody knows."""
        place = self.place(fact)
        return [["rejoindre " + (": " if place[:1].isupper() else "") + place]], ""

    def _zaap(self, fact: dict[str, Any]) -> Said:
        runs: list[Run] = [["prendre le zaap"]]
        name = self.place(fact)
        if name:
            runs.append([f" : {name}"])
        if "to" in fact:
            runs += [[" "], position(fact["to"])]
        return runs, "" if name or "to" in fact else "info"

    def _zaapi(self, fact: dict[str, Any]) -> Said:
        name = self.place(fact)
        return [["prendre le zaapi" + (f" vers {name}" if name else "")]], "info" if not name and "at" in fact else ""

    def _ride(self, fact: dict[str, Any]) -> Said:
        name = self.place(fact)
        return [[f"prendre {PLACES[fact['by']]}" + (f" vers {name}" if name else "")]], "" if name else "info"

    def _go(self, fact: dict[str, Any]) -> Said:
        return [[f"aller {DIRECTIONS[fact['to']]}"]], ""

    def _go_place(self, fact: dict[str, Any]) -> Said:
        person = self.person(fact["npcs"]) if fact.get("npcs") else None
        if person:
            return [["retourner voir "], person], ""
        return [[f"retourner dans la zone {self.place(fact)}" if not fact.get("name") else f"retourner à : {self.place(fact)}"]], ""

    def _enter(self, fact: dict[str, Any]) -> Said:
        noun = self.place(fact)
        return [["entrer" + (f" dans {noun}" if noun else "") + side(fact)]], "info" if "at" in fact and not noun else ""

    def _exit(self, fact: dict[str, Any]) -> Said:
        noun = self.place(fact)
        way = " " + EXITS[fact["side"]] if fact.get("side") in EXITS else side(fact)
        return [["sortir" + (f" {of(noun)}" if noun else "") + way]], ""

    def _up(self, fact: dict[str, Any]) -> Said:
        return [["monter" + self._level(fact)]], ""

    def _down(self, fact: dict[str, Any]) -> Said:
        return [["descendre" + self._level(fact)]], ""

    def _level(self, fact: dict[str, Any]) -> str:
        noun = self.place(fact)
        link = " " if fact.get("at") in ("escalier", "echelle") else " par "
        return (f"{link}{noun}" if noun else "") + side(fact) + times(fact)

    def _through(self, fact: dict[str, Any]) -> Said:
        return [[f"passer par {self.place(fact)}{side(fact)}{times(fact)}"]], ""

    def _room(self, fact: dict[str, Any]) -> Said:
        return [[f"traverser {RANKS[fact['rank']]}"]], ""

    # -- gestures -----------------------------------------------------------
    def _click(self, fact: dict[str, Any]) -> Said:
        noun = self.place(fact)
        return [[f"cliquer sur {noun or 'un objet à repérer'}{side(fact)}{times(fact)}"]], "" if noun else "info"

    def _talk(self, fact: dict[str, Any]) -> Said:
        if fact.get("same"):
            return [["lui parler à nouveau"]], ""
        ids = fact.get("npcs") or ([self.npc] if self.npc and self.npc not in self.named else [])
        person = self.person(ids) if ids else None
        if person is None:
            return [["parler au PNJ à repérer"]], "info"
        self.spoken = person[0]
        verb = "reparler" if fact.get("again") else "parler"
        # "à Le Forgeron" is not French, and the name of an NPC never changes.
        return [[f"{verb} au PNJ " if person[0].startswith(("Le ", "Les ")) else f"{verb} à "], person], ""

    def _say(self, fact: dict[str, Any]) -> Said:
        told = answer(self.facts.text(fact["text"]))
        return ([[f"répondre « {told} »"]], "") if told else ([["choisir la bonne réponse"]], "info")

    def _choose(self, _fact: dict[str, Any]) -> Said:
        return [["choisir la bonne réponse"]], "info"

    def _named(self, fact: dict[str, Any]) -> Said:
        return [[answer(self.facts.text(fact["name"]))]], ""

    def _buy_from(self, fact: dict[str, Any]) -> Said:
        person = self.person(fact["npcs"])
        return ([["acheter auprès de "], person], "") if person else ([["acheter au PNJ à repérer"]], "info")

    def _fight(self, fact: dict[str, Any]) -> Said:
        return self._battle(fact, "")

    def _solo_fight(self, fact: dict[str, Any]) -> Said:
        return self._battle(fact, " en solo")

    def _group_fight(self, fact: dict[str, Any]) -> Said:
        return self._battle(fact, " de groupe")

    def _battle(self, fact: dict[str, Any], how: str) -> Said:
        foes = fact.get("foes", [])
        waves = fact.get("waves") if not any("waves" in foe or "wave" in foe for foe in foes) else 0
        more = f", {waves} vagues" if waves else ""
        kind = " tactique" if fact.get("tactical") else ""
        starts = "peut commencer" if fact.get("opens") == "maybe" else "commence"
        return [[f"un combat{kind}{how} {starts}{more}" if fact.get("opens")
                 else f"lancer le combat{kind}{how}{more}"], *self.foes(foes)], ""

    def foes(self, foes: list[dict[str, Any]]) -> list[Run]:
        """" : 4 × X et Y" as soon as one number is known, else " contre X et Y"."""
        if not foes:
            return []
        counted = any(set(foe) - {"monster", "one_of"} for foe in foes)
        runs: list[Run] = [[" contre l'un de ces monstres : " if foes[0].get("one_of") else " : " if counted else " contre "]]
        wave = 0
        for index, foe in enumerate(foes):
            if foe.get("wave", 0) != wave:
                wave = foe["wave"]
                runs.append([f"{' ; ' if index else ''}vague {wave}, "])
            elif index:
                last = index + 1 == len(foes) or foes[index + 1].get("wave", 0) != wave
                runs.append([" et " if last else ", "])
            runs += entity(self.facts, "monster", foe["monster"], foe.get("quantity")) if "monster" in foe else [[self._crowd(foe)]]
            if len(foes) == 1 and "monster" in foe and "quantity" not in foe and self.facts.name("monsters", foe["monster"]).casefold() == self.spoken.casefold():
                runs.append([" (ce PNJ)"])
        return runs

    def _crowd(self, foe: dict[str, Any]) -> str:
        """"8 monstres (Épaves Silencieuses)": the source gives their number and their zone, not their names."""
        if "npcs" in foe:
            return f"{foe['npcs']} PNJ"
        place = self.place(foe) if "subareas" in foe or "areas" in foe else ""
        if "dungeon" in foe:
            place = f"donjon {self.facts.name('dungeons', foe['dungeon'])}"
            if "count" not in foe:
                return f"les monstres du {place}"
        waves = f"{foe['waves']} vagues de " if foe.get("waves") else ""
        return f"{waves}{foe['count']} monstre{'s' if foe['count'] > 1 else ''}" + (" par vague" if foe.get("each") else "") + (f" ({place})" if place else "")

    # -- quests and guides ----------------------------------------------------
    def _start_quest(self, fact: dict[str, Any]) -> Said:
        if "guide" in fact:
            return [["commencer "], *self.thing(fact)], ""
        if "quest" not in fact and "quests" not in fact:
            return [["obtenir "], *self.thing(fact)], ""
        return [["commencer "], *self.quest(fact)], ""

    def _end_quest(self, fact: dict[str, Any]) -> Said:
        if "dungeon" in fact:
            return [["terminer le "], *self.dungeon(fact)], ""
        return [["terminer "], *self.quest(fact)], ""

    def _quest(self, fact: dict[str, Any]) -> Said:
        return self.quest(fact), ""

    def _quest_moves(self, fact: dict[str, Any]) -> Said:
        return [["faire avancer "], *self.quest(fact)], ""

    def _quest_opens(self, fact: dict[str, Any]) -> Said:
        return [*_capital(self.quest(fact)), [" commence"]], ""

    def _quest_ends(self, fact: dict[str, Any]) -> Said:
        return [*_capital(self.quest(fact)), [" se termine"]], ""

    def _have_done(self, fact: dict[str, Any]) -> Said:
        return [["avoir terminé "], *self.quest(fact)], ""

    def _run_guide(self, fact: dict[str, Any]) -> Said:
        if "dungeon" in fact:
            return [["faire le "], *self.dungeon(fact)], ""
        return [["suivre " if "guide" in fact else "faire avancer "], *self.thing(fact)], ""

    def _see(self, fact: dict[str, Any]) -> Said:
        if "dungeon" in fact:
            return [["aller au "], *self.dungeon(fact)], ""
        own = fact.get("guide") == self.guide
        return [["voir " if fact.get("how") == "note" or not own else "revenir à la liste, à " if fact.get("how") else "aller à "], *self.thing(fact)], ""

    def _whole_guide(self, fact: dict[str, Any]) -> Said:
        return [["faire en entier "], *self.thing(fact)], ""

    def _do_quest(self, fact: dict[str, Any]) -> Said:
        return [["faire "], *self.quest(fact)], ""

    def _first_rooms(self, fact: dict[str, Any]) -> Said:
        return [[f"terminer les {fact['count']} premières salles du "], *self.dungeon(fact)], ""

    def _range(self, fact: dict[str, Any]) -> Said:
        return [[f"obtenir {fact['least']} ou "], *self.thing({**fact, "quantity": fact["count"]})], ""

    def _advance_guides(self, fact: dict[str, Any]) -> Said:
        return [[f"avancer les {fact['count']} guides en parallèle"]], ""

    def _ref(self, fact: dict[str, Any]) -> Said:
        if "dungeon" in fact:
            return self.dungeon(fact), ""
        if fact.get("item") in WATCHES and not fact.get("quantity"):
            return [["utiliser la "], *self.thing(fact)], ""
        return self.quest(fact) if "quest" in fact else self.thing(fact), ""

    # -- precisions -----------------------------------------------------------
    def _side(self, fact: dict[str, Any]) -> Said:
        return [[SIDES[fact["side"]]]], ""

    @staticmethod
    def _each_room(fact: dict[str, Any]) -> Said:
        return [[f"dans {RANKS[fact['rank']]}"]], ""

    @staticmethod
    def _waves(fact: dict[str, Any]) -> Said:
        return [[f"({fact['count']} vagues)"]], ""

    @staticmethod
    def _versus(fact: dict[str, Any]) -> Said:
        return [[f"combat contre {fact['count']} monstres"]], ""

    @staticmethod
    def _sidekick(fact: dict[str, Any]) -> Said:
        return [["(ou avec un compagnon)" if fact.get("to") else "avec un compagnon"]], ""

    @staticmethod
    def _key(fact: dict[str, Any]) -> Said:
        return [[f"(touche {fact['key']})"]], ""

    @staticmethod
    def _surface(fact: dict[str, Any]) -> Said:
        return [["(à la surface)" if fact["level"] == "surface" else "(Monde des Douze)"]], ""

    @staticmethod
    def _give_kamas(fact: dict[str, Any]) -> Said:
        return [[f"donner {fact['count']} kamas"]], ""

    @staticmethod
    def _path_follow(fact: dict[str, Any]) -> Said:
        return [[f"suivre {looked('le chemin', fact.get('look', ()))}" + (" de la capture" if fact["shown"] else "")]], "capture" if fact["shown"] else ""

    def _furthest(self, fact: dict[str, Any]) -> Said:
        return [[f"le plus {DIRECTIONS.get(fact['to'], SIDES.get(fact['to'], ''))}"]], ""

    def _place(self, fact: dict[str, Any]) -> Said:
        return [[f"{_related(fact['rel'], self.place(fact))}{side(fact)}"]], ""

    def _against(self, fact: dict[str, Any]) -> Said:
        return [["contre " if "monster" in fact or "item" in fact and self.facts.item_type(fact["item"]) != WORN else "pour "], *self.thing(fact)], ""

    def _in_place(self, fact: dict[str, Any]) -> Said:
        place = self.place(fact)
        return [[f"à {place}" if place.startswith("l'Atelier") else f"({place})"]], ""

    def _near(self, fact: dict[str, Any]) -> Said:
        person = self.person(fact["npcs"])
        return ([["avec "], person], "") if person else ([["avec un PNJ à repérer"]], "info")

    def _rate(self, fact: dict[str, Any]) -> Said:
        return [[f"à {fact['percent'].replace('.', ',')} %"]], ""

    def _total(self, fact: dict[str, Any]) -> Said:
        return [[f"({fact['count']} pour tout le guide)"]], ""

    def _kamas(self, fact: dict[str, Any]) -> Said:
        return [[f"{fact['count']} kamas"]], ""

    def _bag(self, fact: dict[str, Any]) -> Said:
        return [[BAGS[fact["in"]]]], ""

    def _room_no(self, fact: dict[str, Any]) -> Said:
        return [[f"salle {fact['count']}"]], ""

    def _wait(self, fact: dict[str, Any]) -> Said:
        if "count" not in fact:
            return [["attendre"]], ""
        return [[f"attendre {fact['count']} {UNITS[fact['unit']]}{'s' if fact['count'] > 1 else ''}"]], ""

    def _steps(self, fact: dict[str, Any]) -> Said:
        after_guide, self.other_guide = self.other_guide, False
        if "first" in fact and "last" in fact:
            return [[f"de l'étape {fact['first']} à l'étape {fact['last']}"]], ""
        if after_guide and "last" not in fact:
            return [[f"à partir de l'étape {fact['first']}"]], ""
        return [[f"jusqu'à l'étape {fact['last']}" if "last" in fact else f"à l'étape {fact['first']}"]], ""


def _related(relation: str, place: str) -> str:
    """"à droite de la porte", "près du puits"; a name of unknown gender stands after a colon."""
    said = RELATIONS[relation]
    if not said.endswith(" de"):
        return f"{said} {place}"
    return said.removesuffix("de") + of(place) if place.startswith(("le ", "la ", "les ", "l'")) else f"{said} : {place}"


def side(fact: dict[str, Any]) -> str:
    return f" {SIDES[fact['side']]}" if fact.get("side") else ""


def answer(text: str) -> str:
    """A game answer ready to stand between « »: its own quotes become “ ”."""
    text = re.sub(r"^Répondre (?=«)", "", text.strip()).rstrip(".").strip()
    if re.fullmatch(r"«[^«»]*»", text):
        text = text[1:-1].strip()
    return re.sub(r"\s*»", "”", re.sub(r"«\s*", "“", text))


def _capital(runs: list[Run]) -> list[Run]:
    return runs

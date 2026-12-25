"""The minimum to play: what the player already reads elsewhere leaves the lines.

``shorten`` is the very last look, on the whole guide once ``check`` has compared it
with its source: nothing is looked up here, words only leave or gather.

- the quest a line ends is in the top bar: only the one it starts is named;
- in the World of the Twelve, a way whose arrival is known is that position;
- elsewhere (a tower, a cave, a dungeon, a dimension) the way stays, on one line;
- objects to have are on one line;
- an unknown opponent is no news for the player: the line goes to "Infos à compléter";
- one action has one wording.

``brief_check`` proves, without this module, that nothing else is gone.
"""
from __future__ import annotations

import copy
import re
from collections import Counter
from typing import TYPE_CHECKING, Any

from app.modules.encyclopedia.services.guide_atlas_worlds import PLACE, TWELVE, WORLDS
from tools.guide_atlas import arrivals, opponents, unclear
from tools.guide_atlas.layout import _absorb, text
from tools.guide_atlas.lines import tidy

if TYPE_CHECKING:
    from tools.guide_atlas.facts import Facts

Row = dict[str, Any]
Place = tuple[int, int]
LINE = 150  # letters of a way or a list on one line, before it goes on the next one
LIST = 215
LONGEST = 240  # as ``reading``

# -- words ----------------------------------------------------------------------
_UNKNOWN = re.compile(r" ?\((?:" + "|".join(map(re.escape, (opponents.UNKNOWN_BOTH, opponents.UNKNOWN, opponents.UNKNOWN_MODE))) + r")(?:, (?P<more>[^()]*))?\)")
_SAME = ((re.compile(r"\b([Ll])ui parler (enfin |ensuite )?à nouveau"), lambda m: f"{m[1]}ui reparler{' ' + m[2].strip() if m[2] else ''}"),
         (re.compile(r"\b([Pp])arler (?:à|de) nouveau (?=à |au |aux )"), lambda m: "Reparler " if m[1] == "P" else "reparler "),
         (re.compile(r"\b([Mm]onter|[Dd]escendre) les (?:marches|escaliers)\b"), r"\1 l'escalier"),
         (re.compile(r"\bClé(s?) : "), r"Clef\1 : "),
         (re.compile(r"^((?:\d+\. )?)Vérifier que vous avez(?=[ ,]|$)"), r"\1Avoir"),
         (re.compile(r"\b([Uu])n combat( en solo| de groupe)?((?: tactique)?(?: en solo| de groupe)?) peut commencer(?: contre(?= ))?(?P<foes>(?<=contre))?"),
          lambda m: f"{'C' if m[1] == 'U' else 'c'}ombat{m[2] or ''}{m[3] or ''} possible{' :' if m[0].endswith('contre') else ''}"),
         (re.compile(r"\b([Uu])n combat contre ([^,.:«]+?) peut commencer\b"), lambda m: f"{'C' if m[1] == 'U' else 'c'}ombat possible : {m[2]}"),
         (re.compile(r" \(ce PNJ\)"), ""),
         (re.compile(r" ?\(photo à ajouter\)"), ""))
_AGAINST = re.compile(r"\b([Uu])n combat( en solo| de groupe)? contre $")
_ENDS = re.compile(r"(?:,? pour)? terminer(?: la quête| les quêtes)? $")
_ENDS_PLAIN = re.compile(r",? pour terminer la quête(?: en cours| (?:« )?(?P<name>[^«»]+?)(?: »)?)?$")
_ENDED = re.compile(r"^(?:\d+\. )?Quêtes? terminées? : $")
_THEN = re.compile(r"^(?:,| et) (?=commencer )")

# -- ways -----------------------------------------------------------------------
_STEP = r"\d+ maps? (?:à|en) (?:haut|bas|droite|gauche)(?: à (?:droite|gauche))?"
_NUMBER = re.compile(r"^(\d+)\. ")
_AGAIN = re.compile(r"\b([Ll])ui reparler")
_MET = re.compile(r"\b(?:re)?parler\b|\bdiscuter\b|\bcombat\b|une fois terminé|\brépondre\b|\bquestion\b", re.I)
_WALK = re.compile(rf"^Aller {_STEP}(?:, {_STEP})*(?: jusqu'à )?$")
_DOOR = re.compile(r"^(?:Monter|Descendre|Prendre|Passer par|Traverser|Entrer|Rejoindre|Aller (?:dans|à|au|aux) )(?!.*(?:\bpour\b|[:«;]|\bétape|\bpuis\b|\bou\b|\bsi\b|téléport))")
_RIDE = re.compile(r"\b(?:bateau|barque|navire|péniche|voilier|scaraplane|sous-marin|dirigeable|train|traîneau|kart|diligence|transporteur|plate-forme|tyrolienne|portail|ascenseur|skis?)\b", re.I)
_GO = "Aller en "
_ARRIVE = re.compile(r"(?:^Arriver en |^Aller en | jusqu'à )$")
_INTO = re.compile(r"\b[Ee]ntrer\b|téléport|\b[Tt]erminer\b|\b(?:échelle|trou|trappe|puits|porte|passage|fenêtre|escalier|corde|portail|bateau|barque|navire|navette|"
                   r"embarquer|monter|descendre|emmen\w+|voyage\w*|partir|rejoindre|suivre|île|tunnel|grotte|donjon|zaap\w*|anomalie)\b", re.I)
_MOVES = {"droite": (1, 0), "gauche": (-1, 0), "haut": (0, -1), "bas": (0, 1)}
_LEFT = re.compile(r"^Sortir(?! de la dimension)(?! d[eu] (?:donjon|portail))(?!.*(?:téléport|[:,]))")
_THEN_GO = re.compile(r"^(?:\d+\. )?(?:Une fois [^,:«]*, |Ensuite, )?[Aa]ller en $")
_INN = "Sortir de la Taverne du Pandazaap"  # the zaap of Pandala stands inside: no longer taken, no longer left
_INN_AT = (20, -29)
_UNDER = re.compile(r"\bentrer\b|\b(?:échelle|trou|trappe|puits|bouche|tunnel|grotte|mine|crypte|égouts?)\b", re.I)  # nothing says one came out again
_VISITS = re.compile(r"\b(?:dans l'ordre|positions|endroits|cartes|places)\b", re.I)
_KEPT_ROLES = frozenset({"npc", "item", "monster", "boss", "quest", "achievement"})

# -- objects --------------------------------------------------------------------
_HAVE = re.compile(r"^(?:\d+\. )?(?:Avoir(?:, [^:]*)?|Une fois [^:]*, vérifier que vous avez|Recette|Avec ces ressources|Quête « [^»]* »|Pour la quête [^:]*|Pour la quête ) ?:$")
_THING = re.compile(r"^(?:\d+(?: ou \d+)? × )?$")


def shorten(guide: dict[str, Any], facts: Facts) -> dict[str, Any]:
    """The guide the player reads; the whole one is left as it is."""
    guide = copy.deepcopy(guide)
    ways = _Ways(facts)
    for step in guide["steps"]:
        rows = _first_words([row for row in (_said(line, facts) for line in step["lines"]) if row["t"]])
        rows = _things(unclear.clear(guide["id"], step, rows))
        step["lines"] = _numbered(ways.read(step, rows)) or [{"id": "a0", "t": [["Passer à l'étape suivante."]]}]
        for tip in step["tips"]:
            tip["t"] = _same_words(tip["t"])
    top = guide["header"]
    for row in (*top["prerequisites"]["told"], *top["preparation"]["notes"]):
        row["t"] = _same_words(row["t"])
    return guide


def _first_words(rows: list[Row]) -> list[Row]:
    """"Lui reparler" for somebody the step has just made appear: "Lui parler". A step that opens with it goes on with the last one."""
    for index, row in enumerate(rows):
        said = text(row)
        if index and _AGAIN.search(said) and not said.casefold().startswith("parler"):
            again = next(rank for rank, run in enumerate(row["t"]) if _AGAIN.search(run[0]))
            row["t"][again][0] = _AGAIN.sub(lambda m: f"{m[1]}ui parler", row["t"][again][0], count=1)
        if _MET.search(said):
            break
    return rows


def _owner(row: Row) -> bool:
    return "conseil" in row.get("r", ())


def _said(row: Row, facts: Facts) -> Row:
    """One line with its own words, without the quest it ends nor what nobody knows."""
    if _owner(row):
        return {**row, "t": _same_words(row["t"])}
    row = {**row, "r": list(row.get("r", ()))}
    whole = text(row)
    if _UNKNOWN.search(whole) and "info" not in row["r"]:
        row["r"].append("info")
    if "(photo à ajouter)" in whole and "capture" not in row["r"]:
        row["r"].append("capture")
    if not row["r"]:
        del row["r"]
    runs = _without_ends(row["t"])
    if runs and len(runs[-1]) == 1:  # a name the game has twice is written without a link
        named = _ENDS_PLAIN.search(runs[-1][0])
        if named and (len(runs) > 1 or named.start()) and (not named["name"] or "«" in named[0] or named["name"].casefold() in facts.quest_names):
            runs = [*runs[:-1], [runs[-1][0][:named.start()]]]
    row["t"] = _same_words(runs)
    return row


def _same_words(runs: list[list[Any]]) -> list[list[Any]]:
    out = []
    runs = _possible(runs)
    for run in runs:
        if len(run) == 1:
            said = _UNKNOWN.sub(lambda found: f" ({found['more']})" if found["more"] else "", run[0])
            for pattern, words in _SAME:
                said = pattern.sub(words, said)
            run = [said]
        out.append(list(run))
    if out and len(out[-1]) == 1:
        out[-1][0] = out[-1][0].rstrip() if not out[-1][0].endswith(" :") else out[-1][0]
    return [run for run in tidy(out) if run != [""]] if out else out


def _possible(runs: list[list[Any]]) -> list[list[Any]]:
    """"Un combat contre X peut commencer": "Combat possible : X"."""
    end = next((rank for rank, run in enumerate(runs) if len(run) == 1 and run[0].startswith(" peut commencer")), 0)
    found = next(((rank, match) for rank, run in enumerate(runs[:end]) if len(run) == 1 and (match := _AGAINST.search(run[0]))), None)
    if not found:
        return runs
    rank, match = found
    said = f"{'C' if match[1] == 'U' else 'c'}ombat{match[2] or ''} possible : "
    return [*runs[:rank], [runs[rank][0][:match.start()] + said], *runs[rank + 1:end], [runs[end][0].removeprefix(" peut commencer")], *runs[end + 1:]]


def _without_ends(runs: list[list[Any]]) -> list[list[Any]]:
    """"… pour terminer la quête X": the top bar names X, the line keeps its gesture."""
    if len(runs) > 1 and len(runs[0]) == 1 and _ENDED.match(runs[0][0]) and all(len(run) == 1 and run[0] in (", ", " et ") or run[1:2] == ["quest"] for run in runs[1:]):
        return []
    out: list[list[Any]] = []
    index = 0
    while index < len(runs):
        run = runs[index]
        found = _ENDS.search(run[0]) if len(run) == 1 and index + 1 < len(runs) and runs[index + 1][1:2] == ["quest"] else None
        if not found or not (out or run[0][:found.start()].strip(" ,")) or not found[0].lstrip(" ,").startswith("pour"):
            out.append(run)
            index += 1
            continue
        stop = index + 2
        while stop + 1 < len(runs) and runs[stop] in ([", "], [" et "]) and runs[stop + 1][1:2] == ["quest"]:
            stop += 2
        out.append([run[0][:found.start()]])
        if stop < len(runs) and len(runs[stop]) == 1 and _THEN.match(runs[stop][0]):
            out.append([_THEN.sub(" pour ", runs[stop][0])])
            stop += 1
        index = stop
    return out


# -- objects to have --------------------------------------------------------------
def _thing(row: Row) -> bool:
    """"10 × Oignon ou 1 × Sachet d'Oignons": an object to have, nothing to do."""
    runs = row["t"]
    if row.get("r") or row.get("img") or not any(run[1:2] == ["item"] for run in runs) or any(run[1:2] and run[1] in _KEPT_ROLES - {"item"} for run in runs):
        return False
    return bool(_THING.match(runs[0][0]) if len(runs[0]) == 1 else runs[0][1] == "item") and not text(row).endswith(":")


def _noted(runs: list[list[Any]]) -> list[list[Any]]:
    """"1 × Agathe : chez Urakoru" -> "1 × Agathe (chez Urakoru)", since a comma follows."""
    for index, run in enumerate(runs):
        if len(run) == 1 and " : " in run[0] and "(" not in run[0]:
            return [*runs[:index], [run[0].replace(" : ", " (", 1)], *runs[index + 1:], [")"]]
    return runs


def _things(rows: list[Row]) -> list[Row]:
    out: list[Row] = []
    index = 0
    while index < len(rows):
        row = rows[index]
        index += 1
        out.append(row)
        if _owner(row) or row.get("check") or not _HAVE.match(text(row)):
            continue
        first = True
        while index < len(rows) and _thing(rows[index]):
            line, thing = out[-1], rows[index]
            if len(text(line)) + len(text(thing)) > (LONGEST - 5 if first else LIST):
                out.append({**{key: value for key, value in thing.items() if key != "check"}, "t": _noted(thing["t"])})
            else:
                line["t"] = tidy([*line["t"], [" " if first else ", "], *_noted(thing["t"])])
                _absorb(line, thing)
            first = False
            index += 1
    return out


# -- ways -------------------------------------------------------------------------
class _Ways:
    """Follows the player from line to line: under the sky for sure, or not."""

    def __init__(self, facts: Facts) -> None:
        drawn: Counter[Place] = Counter()
        rooms: set[Place] = set()
        for row in facts.tables["maps_information"].values():
            place = int(row["posX"]), int(row["posY"])
            if int(row.get("worldMap") or 0) == WORLDS[TWELVE].number:
                drawn[place] += 1
            elif int(row.get("worldMap") or 0) <= 0:
                rooms.add(place)
        self.sky = frozenset(place for place, maps in drawn.items() if maps == 1)  # two maps at one place: /travel picks one
        self.drawn = frozenset(drawn)
        self.rooms = frozenset(rooms)
        self.out: bool | None = None  # None: nobody entered anything, but a room may share this position
        self.at: Place | None = None
        self.away = False  # in another world

    def sure(self, place: Place | None) -> bool:
        """Every map of the game there is drawn on the map of the World of the Twelve."""
        return place in self.sky and place not in self.rooms

    def read(self, step: dict[str, Any], rows: list[Row]) -> list[Row]:
        here = tuple(step["at"]) if step["at"] else None
        self.away = "world" in step
        if self.away:
            self.out, self.at = False, None
        elif here and here != self.at:
            self.out, self.at = self.sure(here) or None, here
        out: list[Row] = []
        index = 0
        while index < len(rows):
            size = 0
            while index + size < len(rows) and _moves(rows[index + size]):
                size += 1
                if _arrival(rows[index + size - 1]) or _elsewhere(rows[index + size - 1]):
                    break
            if not size:
                if self.out and _goal(rows[index]) and out and _WALK.match(text(out[-1])) and _plain(out[-1]) and not self.away:
                    _absorb(rows[index], out.pop())  # a few maps to a zaap nobody takes any more
                self._pass(rows[index])
                out.append(rows[index])
                index += 1
                continue
            way = self._way(rows[index:index + size])
            if _goal(way[0]) and _starts_the_way(out):
                _absorb(way[0], out.pop())
            out += way
            index += size
        return _once(out)

    def _pass(self, row: Row) -> None:
        said = text(row)
        if _owner(row):
            return
        if _LEFT.match(said) and not self.away:
            self.out = True
        elif goal := _goal(row) or _then_goes(row):
            self.out, self.at, self.away = True, goal, False
        elif _INTO.search(said):
            self.out = False
            if "téléport" in said:
                self.at = None

    def _way(self, way: list[Row]) -> list[Row]:
        goal = _arrival(way[-1])
        doors = [rank for rank, row in enumerate(way) if not _WALK.match(_walked(row))]
        if self.out is None and self.at and any(map(self.sure, _forward(self.at, way[:doors[0]] if doors else []))):
            self.out = True  # one walks under the sky before any door
        if goal is None:
            self.out = False if doors or _elsewhere(way[-1]) else self.out
            return _gathered(way)
        trail = _back(goal, way[doors[-1] + 1:] if doors else way)
        ends_out = goal in self.sky and trail is not None and all(place in self.drawn for place in trail) and any(map(self.sure, trail))
        ends_out = ends_out and not any(_UNDER.search(text(way[rank])) for rank in doors)
        # Nobody has tried /travel across the sea, by kart or on skis: that way stays, its arrival can be copied all the same.
        rides = any(_RIDE.search(text(way[rank])) for rank in doors)
        if rides:
            self.out, self.at, self.away = goal in self.sky or None, goal, False
            return _gathered(way)
        if not doors and self.out and goal in self.sky or ends_out and (self.out or self.out is None and not doors):
            self.out, self.at = True, goal
            return [_to(goal, way)]
        self.out = ends_out or None if not self.away else ends_out
        self.at = goal
        self.away = self.away and not ends_out
        return _gathered(way)


def _moves(row: Row) -> bool:
    if row.get("check") or _owner(row) or "info" in row.get("r", ()) or any(run[1:2] and run[1] in _KEPT_ROLES for run in row["t"]):
        return False
    said = text(row)
    if _arrival(row):
        return not said.startswith(_GO)
    if _elsewhere(row):
        return True
    return bool(_WALK.match(said)) or bool(_DOOR.match(said)) and len(said) < 90 and not any(run[1:2] in (["position"], ["place"]) for run in row["t"])


def _goal(row: Row) -> Place | None:
    """"Aller en [x,y]", alone on its line, in the World of the Twelve."""
    runs = row["t"]
    if len(runs) != 2 or runs[0] != [_GO] or runs[1][1:] != ["position"]:
        return None
    return _spot(runs[1])


def _starts_the_way(out: list[Row]) -> bool:
    """"Aller en A", then a way from there: A is only where that way starts. In a list of places to visit, A stays."""
    if not out or not _goal(out[-1]) or not _plain(out[-1]) or out[-1]["id"] == arrivals.START:
        return False
    return len(out) < 2 or not (_goal(out[-2]) or text(out[-2]).endswith(":") or _VISITS.search(text(out[-2])))


def _then_goes(row: Row) -> Place | None:
    """"Une fois terminé, aller en [x,y]": the same trip, with a word before."""
    runs = row["t"]
    return _spot(runs[-1]) if len(runs) == 2 and len(runs[0]) == 1 and _THEN_GO.match(runs[0][0]) and runs[1][1:] == ["position"] else None


def _spot(run: list[Any]) -> Place | None:
    found = PLACE.fullmatch(run[0])
    return (int(found[1]), int(found[2])) if found else None


def _arrival(row: Row) -> Place | None:
    """Where a way of the World of the Twelve ends: a position one can copy, last on the line."""
    runs = row["t"]
    if len(runs) != 2 or len(runs[0]) > 1 or runs[1][1:] != ["position"] or not _ARRIVE.search(runs[0][0]):
        return None
    return _spot(runs[1]) if runs[0][0] in ("Arriver en ", _GO) or _WALK.match(runs[0][0]) else None


def _elsewhere(row: Row) -> bool:
    """The end of a way in another world, or in a place of its own: "2 maps en bas jusqu'à [-31,-55] (Canaux méphitiques)"."""
    runs = row["t"]
    return (len(runs) in (2, 3) and len(runs[0]) == 1 and runs[1][1:2] in (["place"], ["position"]) and bool(_ARRIVE.search(runs[0][0]))
            and bool(_WALK.match(runs[0][0])) and (len(runs) == 2 or len(runs[2]) == 1 and bool(re.fullmatch(r" \([^()]*\)", runs[2][0]))))


def _walked(row: Row) -> str:
    return row["t"][0][0] if _arrival(row) or _elsewhere(row) else text(row)


def _back(goal: Place, walks: list[Row]) -> list[Place] | None:
    """The maps crossed after the last door, read backwards from the arrival; None when one is not certain."""
    x, y = goal
    found = [goal]
    for row in reversed(walks):
        said = _walked(row)
        if re.search(r"(?:haut|bas) à ", said):
            return None
        for maps, way in reversed(re.findall(r"(\d+) maps? (?:à|en) (\w+)", said)):
            for _ in range(int(maps)):
                x, y = x - _MOVES[way][0], y - _MOVES[way][1]
                found.append((x, y))
    return found


def _forward(start: Place, walks: list[Row]) -> list[Place]:
    """The maps crossed from there, as far as they are certain."""
    x, y = start
    found = [start]
    for maps, way in re.findall(r"(\d+) maps? (?:à|en) (\w+)", " ".join(map(_walked, walks))):
        for _ in range(int(maps)):
            x, y = x + _MOVES[way][0], y + _MOVES[way][1]
            found.append((x, y))
    return found


def _to(goal: Place, way: list[Row]) -> Row:
    """The position alone; a photo of a passage no longer taken is no longer asked."""
    first = way[0]
    line: Row = {"id": first["id"], "t": [[_GO], [f"[{goal[0]},{goal[1]}]", "position"]]}
    for row in way:
        _absorb(line, {"id": row["id"], "t": [], **({"with": row["with"]} if row.get("with") else {})})
    return line


def _gathered(way: list[Row]) -> list[Row]:
    """The gestures of a way one after the other on a line."""
    out: list[Row] = []
    for row in way:
        last = out[-1] if out else None
        said = text(row)
        if last is None or len(text(last)) + len(said) > LINE or _photo(last) and _photo(row):
            out.append({**row, "t": [list(run) for run in row["t"]]})
            continue
        runs = [list(run) for run in row["t"]]
        walks = re.search(r"\d+ maps? (?:à|en) (?:haut|bas|droite|gauche)(?: à \w+)?$", text(last))
        runs[0][0] = runs[0][0].removeprefix("Aller ") if walks and said.startswith("Aller ") and _WALK.match(_walked(row)) else runs[0][0][:1].lower() + runs[0][0][1:]
        zone = re.fullmatch(r" \(([^()]*)\)", runs[-1][0]) if len(runs) > 1 and len(runs[-1]) == 1 else None
        if zone and re.search(rf"\bvers (?:l[ea] |l')?(?:dimension )?{re.escape(zone[1])}\b", text(last)):
            runs.pop()  # the portal just taken says where one is
        last["t"] = tidy([*last["t"], [", "], *runs])
        _absorb(last, row)
    return out


def _numbered(rows: list[Row]) -> list[Row]:
    """"3. Sortir", "4. Aller 1 map à gauche": one number for the whole way, and the next ones follow."""
    out: list[Row] = []
    fewer, expected = 0, 0
    for row in rows:
        number = _NUMBER.match(text(row))
        if not number:
            out.append(row)
            continue
        if int(number[1]) != expected + 1:
            fewer = 0  # another list
        expected = int(number[1])
        bare = {**row, "t": [[_NUMBER.sub("", row["t"][0][0], count=1), *row["t"][0][1:]], *row["t"][1:]]}
        last = _NUMBER.match(text(out[-1])) if out else None
        if last and expected > 1 and _moves(bare):
            before = {**out[-1], "t": [[_NUMBER.sub("", out[-1]["t"][0][0], count=1), *out[-1]["t"][0][1:]], *out[-1]["t"][1:]]}
            way = _gathered([before, bare]) if _moves(before) and not _arrival(before) and not (_photo(before) or _photo(bare)) else []
            if len(way) == 1:
                out[-1] = {**way[0], "t": tidy([[last[0]], *way[0]["t"]])}
                fewer += 1
                continue
        out.append({**bare, "t": tidy([[f"{expected - fewer}. "], *bare["t"]])} if fewer else row)
    return out


def _photo(row: Row) -> bool:
    return bool(row.get("img")) or "capture" in row.get("r", ())


def _once(rows: list[Row]) -> list[Row]:
    """The zaap of Pandala, out of its inn or a few maps, then elsewhere: elsewhere is enough. Any other "Aller en" is a place to pass by."""
    out: list[Row] = []
    for row in rows:
        if _goal(row) and len(out) > 1 and _goal(out[-2]) and _plain(out[-1]) and _plain(out[-2]) and out[-2]["id"] != arrivals.START and (
                _goal(out[-2]) == _INN_AT and text(out[-1]) in (_INN, "Sortir") or _WALK.match(text(out[-1]))):
            for gone in (out[-1], out[-2]):
                _absorb(row, gone)
                out.pop()
        out.append(row)
    return out


def _plain(row: Row) -> bool:
    return not row.get("r") and not row.get("img") and not row.get("check")


__all__ = ["shorten"]

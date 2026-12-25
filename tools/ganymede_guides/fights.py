"""Against whom a fight is, read in its own sentence and in the advice under it.

The source says it as "You face 4 X", or only by describing X ("X heals its
allies"). An ally or a summoned monster is never an opponent, whatever else is
said of it. Only game IDs, numbers and places are kept.
"""
from __future__ import annotations

import re
from typing import Any

from tools.ganymede_guides import units
from tools.ganymede_guides.actions import refs_with_quantities
from tools.ganymede_guides.npc_names import GameNames, normalize
from tools.ganymede_guides.segments import Segment

CODES = frozenset({"fight", "solo_fight", "group_fight"})
_REF = r"\x02\d+\x03"
_ONE = rf"(?:the |an? |your |\d+ ?x? ?)*{_REF}"
_LIST = rf"{_ONE}(?:(?: ?,? and | ?, | ?& | ?\+ | with ){_ONE})*"
_CROWD = (r"(?:(?P<waves>\d) ?(?:x|waves of) ?)?(?P<count>\d{1,2}) (?:\w+ )?monsters?\b(?! (?:per|at the) )"
          r"(?: (?:from|of|in) (?:the )?(?:area (?:of )?(?:the )?)?(?P<place>[a-z][^.,;:!?()\x02\n]{3,50}?)"
          r"(?= area| each| which| that| who| and (?=\d|\x02)|$|[.,;:!?(\n])(?: area)?)?")
_ITEM = re.compile(rf"(?:,|and|&|\+|with| )*(?:(?P<npcs>\d) npcs|{_CROWD}|(?P<named>{_ONE})(?! ?(?:area|spell)))")
_FACES = re.compile(r"\b(?:(?:you|to|and) (?:will |are |now |must |be |have to |need to )*(?:face|facing|fight|fighting)(?: against)?|against"
                    r"|(?:fight|combat|wave)s? (?:alone )?(?:with|of|consists of)|(?:consists|composed) of|\bwave with) ")
_WAVE = re.compile(r"\b(?:(\d)(?:st|nd|rd|th) wave|wave (\d) ?:)")
_ALLY = re.compile(
    rf"accompanied by (?P<with>{_LIST})|(?P<alive>{_REF}),? (?:who |which |that |you control )*(?:must|should|can)(?: not|n't)? (?:not )?(?:die|be destroyed|survive|stay alive)"
    rf"|(?P<yours>{_REF})(?:,? (?:that|whom|who))? you (?:also )?control|\b(?:help (?:from|of)|protect|heal|escort|control|lose|save|transformed into|as an?|allied|ally|teleport onto|appearance of) (?P<kept>{_ONE})"
    rf"|\b(?:let|leave) (?P<tank>{_ONE}) (?:tank|kill|do|take|attack|die)|fight is that (?P<kills>{_ONE}) kills|for (?P<appears>{_ONE}) to appear"
    rf"|(?P<helps>{_REF})(?: \w+)? (?:will (?:come|be there) to help|will help|helps you|no longer follows|as a follower|dying|dies)|without (?P<without>{_ONE}) dying"
    rf"|(?:do not|don't) let (?P<pulls>{_ONE}) pull")
_SUMMONED = re.compile(rf"\bsummon(?:s|ed|ing)?\b(?! to )[^.;:\x02]{{0,60}}?({_LIST})|({_REF}) summoned")
_FOE = re.compile(
    rf"(?:^|[.:] |, )(?:\W|when |if |as long as |once |only |on turn \d+,? |also,? |be careful (?:of|with) |the \d+ )*(?:the |an? |\d+ )?({_REF})(?! ?(?:(?:as a|in|to|of|and|is your)\b|{_REF}))"
    rf"|\b(?:kill|killing|eliminating|defeating|defeat|beat|eliminate|focus|focusing|hit|hitting|attack|push|push back|pull|avoid|tackle|start with|finish with|finish|prioritize|keep|leave|from|against|on|reduce|unlock|remove|vulnerable) (?:on )?(?:his |her |its )?({_LIST})")
_NEVER = re.compile(r"\b(?:cannot|can't|do not|don't) (?:attack|defeat|kill)|^\W*(?:or )?go (?!focus)")
_ONE_OF = re.compile(r"\brandom\w*(?! effects?\b)\b")
_HELPED = re.compile(r"\byour (?:melee|ranged) allies\b")
_NUMBER = re.compile(r"(?:\b(\d{1,2}) ?x? )?\x02(\d+)\x03")


class Sentence:
    """One unit of a step as the fights read it: its words, and the game IDs behind its references."""

    def __init__(self, text: str, refs: list[dict[str, Any]], unit: dict[str, Any]) -> None:
        self.text = re.sub(r" +", " ", re.sub(r"(\x02\d+\x03)", r" \1 ", text)).lower().strip()
        self.text = re.sub(r" (?=[,.;:!?)'])", "", self.text)
        self.refs, self.unit = refs, unit

    def monsters(self, said: str | None) -> list[dict[str, Any]]:
        found = [(count, self.refs[int(rank)]) for count, rank in _NUMBER.findall(said or "")]
        return [{"monster": ref["dofusdb_id"], **({"quantity": int(count)} if count else {})}
                for count, ref in found if ref["kind"] == "monster"]


def sentences(segment: Segment, texts: list[units.Unit], read: list[dict[str, Any]]) -> list[Sentence]:
    refs = refs_with_quantities(segment)
    return [Sentence(text.text, refs, unit) for text, unit in zip(texts, read, strict=True)]


def _is_fight(sentence: Sentence) -> bool:
    return not sentence.unit.get("advice") and any(fact["do"] in CODES for fact in sentence.unit.get("path", ()))


def name_opponents(step: list[Sentence], names: GameNames) -> None:
    """Write ``foes`` on each fight whose opponents the source gives, ``allies`` when it only gives those."""
    allies = {row["monster"] for sentence in step for row in _allies(sentence)}
    for index, sentence in enumerate(step):
        if not _is_fight(sentence):
            continue
        about, near = [sentence], True
        for after in step[index + 1:]:
            if not after.unit.get("advice"):
                if after.text.startswith("- ") and not _is_fight(after):
                    near = False
                    continue  # a tip Atlas could read whole: the advice goes on under it
                break
            about.append(after)
        fact = next(fact for fact in sentence.unit["path"] if fact["do"] in CODES)
        if any("monster" in other or other["do"] == "versus" for other in sentence.unit["path"]):
            continue  # the line itself already says it
        foes = _foes(about, allies, names)
        if foes:
            fact["foes"] = foes
            for after in about[1:] if near else ():  # further down, its line stays: the names of the next lines do not move
                if _repeats(after.unit, foes):
                    after.unit["said"] = True
        elif allies:
            fact["allies"] = sorted(allies)  # so that the game data never names one of them instead


def _repeats(unit: dict[str, Any], foes: list[dict[str, Any]]) -> bool:
    """"You face 4 X", read whole: the fight line says it already."""
    named = [fact for fact in unit.get("path", ()) if fact["do"] in ("facing", "ref", "waves")]
    return ("more" not in unit and len(named) == len(unit.get("path", ())) and any(fact["do"] == "facing" for fact in named)
            and all({"monster": fact.get("monster"), **({"quantity": fact["quantity"]} if fact.get("quantity") else {})} in foes for fact in named))


def _allies(sentence: Sentence) -> list[dict[str, Any]]:
    return [row for match in _ALLY.finditer(sentence.text) for said in match.groupdict().values() for row in sentence.monsters(said)]


def _foes(about: list[Sentence], allies: set[int], names: GameNames) -> list[dict[str, Any]]:
    faced: list[dict[str, Any]] = []
    described: list[dict[str, Any]] = []
    summoned = {row["monster"] for sentence in about for match in _SUMMONED.finditer(sentence.text)
                for said in match.groups() for row in sentence.monsters(said)}
    for sentence in about:
        if _NEVER.search(sentence.text):
            continue
        faced += _faced(sentence, names)
        described += [{"monster": row["monster"]} for match in _FOE.finditer(sentence.text) for said in match.groups()
                      for row in sentence.monsters(said) if row["monster"] not in summoned]
    if not faced and allies and any(_HELPED.search(sentence.text) for sentence in about):
        return []  # monsters fight at the player's side: a mere description no longer tells who is who
    kept: list[dict[str, Any]] = []
    for row in faced or described:
        if row.get("monster") not in allies and row not in kept:
            kept.append(row)
    if len(kept) > 1 and any(_ONE_OF.search(sentence.text) for sentence in about):
        kept[0]["one_of"] = True
    return kept


def _faced(sentence: Sentence, names: GameNames) -> list[dict[str, Any]]:
    """"You face 1 X and 4 monsters from the Y area": all that follows the verb, as long as it is a list."""
    wave = _WAVE.search(sentence.text)
    rows: list[dict[str, Any]] = []
    start = 0
    for verb in _FACES.finditer(sentence.text):
        if verb.start() < start:
            continue  # "consists of 3 waves of 4 monsters" is one count
        start = verb.end()
        while item := _ITEM.match(sentence.text, start):
            start = item.end()
            if item.group("named"):
                rows += sentence.monsters(item.group("named"))
            elif item.group("npcs"):
                rows.append({"npcs": int(item.group("npcs"))})
            else:
                rows.append(_crowd(item, names))
    return [{**row, **({"wave": int(wave.group(1) or wave.group(2))} if wave else {})} for row in rows]


def _crowd(match: re.Match[str], names: GameNames) -> dict[str, Any]:
    """"8 monsters from the Jairy Moor area": how many, and the game place they come from."""
    row: dict[str, Any] = {"count": int(match.group("count"))}
    if match.group("waves"):
        row["waves"] = int(match.group("waves"))
    said = normalize(re.sub(r"\bthe the\b", "the", match.group("place") or "").replace("the possessed atoll", "atoll of the possessed"))
    for key, table in (("subareas", names.places), ("areas", names.areas)):
        if said in table:
            return {**row, key: list(table[said])}
    return row

"""Ordered facts of one guide line: walk, enter, talk, start a quest, click, obtain.

``classify`` gives an action one type; a source line often chains several
gestures. This module reads them in order and keeps only closed codes, numbers,
coordinates and game IDs. Words it does not know are never written out: when
some remain, the line is flagged ``more`` so nobody believes it is complete.
"""
from __future__ import annotations

import re
import unicodedata
from typing import Any

from tools.ganymede_guides.npc_names import GameNames, NameTable, normalize
from tools.ganymede_guides.places import RIDES, side, thing
from tools.ganymede_guides.segments import Ref, Segment

_DIRECTION = {"top": "up", "north": "up", "bottom": "down", "south": "down", "east": "right", "west": "left",
              "top-left": "up-left", "top-right": "up-right", "bottom-left": "down-left", "bottom-right": "down-right"}
_REF = r"\x02(?P<{0}>\d+)\x03"
_TIMES = r"(?P<{0}>\d{{1,2}}) (?:more )?times|twice"
# Ordered alternation: at one place in the line, the first pattern that matches wins.
_FACTS = tuple((code, re.compile(pattern)) for code, pattern in (
    ("zaap", r"\[ ?zaap ?: ?(-?\d{1,3}) ?, ?(-?\d{1,3}) ?\]"),
    ("at", r"\[ ?(-?\d{1,3}) ?, ?(-?\d{1,3}) ?\]"),
    ("walk", r"(\d{1,2}) maps? (?:to the |at the )?((?:top|bottom|up|down)-(?:left|right)|left|right|up|down|top|bottom|north|south|east|west|back)"),
    ("zaap_of", r"zaap (?:of|from|to|towards|for) (?:the )?(?P<place>[^.,;:!?()\[\]\x02\n\d]{2,50})"),
    ("zaapi_of", r"zaapi (?:of|to|towards|for) (?:the )?(?P<place>[^.,;:!?()\[\]\x02\n\d]{2,50})"),
    ("zaapi", r"\bzaapi\b"),
    ("ride", rf"\b(?P<ride>{RIDES}) (?:to|towards|for) (?:the )*(?P<place>[^.,;:!?()\[\]\x02\n\d]{{2,50}})"),
    ("start_quest", r"(?:\bto |\band |\bthen )?\b(?:start|begin|launch|accept|take|get|obtain|pick up|collect|receive|retrieve)s?(?:ing)? (?:a |the |his |her |their |its |quests? |following |both |two |next )*" + _REF.format("ref")),
    ("end_quest", r"(?:\bto |\band |\bthen )?\b(?:finish|complete|validate|end|turn in|conclude)(?:s|ing)? (?:a |the |his |her |quests? |following |both |two )*" + _REF.format("ref")),
    ("tip", r"\b(?:tips?|warning|note|reminder|advice|careful) ?(?:: ?-?|,|!)"),
    ("quest_named", r"\bquests? (?P<quest>[^:!?()\[\]\x02\n]{3,70})"),
    ("solo_fight", r"\b(?:solo (?:fight|combat)|(?:fight|combat) (?:alone|solo)|alone against)\b"),
    ("group_fight", r"\bgroup (?:fight|combat)\b"),
    ("fight", r"\b(?:start|launch|begin|win|do) (?:a |the |this |another )?(?:fight|combat|battle)\b"),
    ("talk", r"\b(?:speak|talk)(?:ing)? (?:again |once more |back )?(?:to|with) (?:the |a |an )?(?P<name>(?:[^.,;:!?()\[\]\x02\n]|(?<=\b[a-z])\.|(?<=\b[dm]r)\.){0,60})"),
    ("use_item", r"\b(?:(?:double[- ]?)?click(?: again)?(?: on)?|use|consume|eat|drink|activate|open)(?:ing)? (?:the |a |an |your |one |\d+ )*" + _REF.format("ref")),
    ("click", r"\b(?:double[- ])?click(?:ing)?(?: again| once| twice)?(?: on)? (?P<what>[^.,;:!?()\[\]\x02\n]{2,60})"),
    ("enter", r"\b(?:re-?enter|enter|go into|go inside|get into)\b(?P<what>[^.,;:!?()\[\]\x02\n]{0,50})"),
    ("exit", r"\b(?:exit|leave|get out|go out|go back outside)\b(?P<what>[^.,;:!?()\[\]\x02\n]{0,40})"),
    ("up", r"\b(?:go|climb|head|walk) (?:back )?up\b(?P<what>[^.,;:!?()\[\]\x02\n]{0,40})"),
    ("down", r"\b(?:go|climb|head|walk) (?:back )?down\b(?P<what>[^.,;:!?()\[\]\x02\n]{0,40})"),
    ("give", r"\b(?:give|bring|hand over|hand|deliver|return)(?:ing)? (?:him |her |them |it |back )*(?:the |a |an |\d+ |x)*" + _REF.format("ref")),
    ("obtain", r"\b(?:obtain|get|receive|recover|collect|pick up|loot|drop|retrieve|harvest|gather|find)(?:ing|s)? (?:the |a |an |some |\d+ |x)*" + _REF.format("ref")),
    ("craft", r"\b(?:craft|make|create|fabricate)(?:ing)? (?:the |a |an |\d+ |x)*" + _REF.format("ref")),
    ("buy", r"\b(?:buy|purchase)(?:ing)? (?:the |a |an |\d+ |x)*" + _REF.format("ref")),
    ("equip", r"\b(?:equip|wear|put on)(?:ping|ing)? (?:the |a |an |your )*" + _REF.format("ref")),
    ("beat", r"\b(?:kill|defeat|beat|fight|vanquish|eliminate|win against)(?:ing)? (?:the |a |an |\d+ |x|against )*" + _REF.format("ref")),
    ("through", r"\b(?:take|use|via|through|by) (?P<what>[^.,;:!?()\[\]\x02\n]{2,50})"),
    ("choose", r"\b(?:choose|select|answer|reply|say|ask|agree|accept|refuse|option)\b"),
    ("equip_idol", r"\bidols? before the fight\b"),
    ("wait", r"\bwait\b"),
    ("ref", _REF.format("ref")),
))
# After "Tip:", an ID only illustrates advice until the line orders a new gesture.
_GESTURES = frozenset({"at", "zaap", "walk", "zaapi", "talk", "click", "enter", "exit", "up", "down",
                       "start_quest", "end_quest", "obtain", "give", "craft"})
_CONDITIONS = (("bontarian", r"\bbontarian?s?\b"), ("brakmarian", r"\bbrakmarian?s?\b"), ("optional", r"\boptional(?:ly)?\b"),
               ("neutral", r"\bneutral\b"), ("night", r"\bat night\b|\bnight time\b"), ("day", r"\bduring the day\b|\bdaytime\b"),
               ("end_of_dungeon", r"\bend of the dungeon\b"), ("last_room", r"\blast room\b"), ("before_boss", r"\bbefore the boss\b"),
               ("in_group", r"\b(?:as a team|in a group|in a team)\b"))
_ROOM = re.compile(r"\b(?:room (\d{1,2})|(first|second|third|fourth|fifth) room)\b")
_ROOMS = {"first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5}
_CUT = re.compile(r"\b(?:then|to|and|on|in|at|below|again|from|with|by|until|once|twice|if|for|near|next|behind|under|before|after|via|through|via|while|\d+ times?)\b")
_WORD = re.compile(r"[a-zà-ÿ]{3,}")
# The source glues lines together ("villageExit", "exit1 map right"): give each its place back.
_GLUED = re.compile(r"(?<=[a-z.!?:])(?=(?:Exit|Enter|Take|Go|Do|Talk|Speak|Zaap|Leave|Click|Autopilot|Stairs|Then|Once|Tip)\b)")
_COMMON = frozenset("""the and then you your are can with from this that for into once again back below above
    his her him them their its has have been will must now not don map maps step guide guides quest quests go going head
    here there same next also after before until when where which who just all one two three first second time times
    of on to in at or be is it as an if so do up down left right top bottom new finish continue follow order arrive""".split())


def _times(text: str) -> int:
    match = re.match(r"[^.,;:]*?(?:\b(\d{1,2}) times\b|\b(twice)\b)", text)
    return 1 if match is None else 2 if match.group(2) else int(match.group(1))


def _longest(raw: str, table: NameTable, limit: int) -> tuple[list[int], int]:
    """Game IDs whose exact name opens ``raw``, and how many characters it uses."""
    words = raw.split()
    for size in range(min(len(words), limit), 0, -1):
        candidate = " ".join(words[:size])
        found = table.get(normalize(candidate))
        if found:
            return list(found), len(candidate)
    return [], 0


def _linear(segment: Segment) -> str:
    refs = 0
    chunks = []
    for piece in segment.pieces:
        if isinstance(piece, Ref):
            chunks.append(f" \x02{refs}\x03 ")
            refs += 1
        else:
            chunks.append(piece)
    text = unicodedata.normalize("NFKC", _GLUED.sub(" . ", "".join(chunks))).lower().replace("’", "'")
    text = re.sub(r"(?<=[a-z])(?=\d{1,2} maps?\b)|(?<=[a-z])(?=zaap)", " . ", text)
    return re.sub(r"[ \t\r\f\v\xa0]+", " ", text)


def _thing_fact(code: str, raw: str, after: str) -> dict[str, Any] | None:
    phrase = _CUT.split(raw, maxsplit=1)[0]
    what, where = thing(phrase), side(raw if code == "exit" else phrase)
    if code in ("through", "click") and what is None:
        return None if code == "through" else {"do": code, "at": None}
    fact: dict[str, Any] = {"do": code}
    if what:
        fact["at"] = what
    elif code == "enter" and phrase.strip(" ,.") not in ("", "it"):
        fact["at"] = None
    if where:
        fact["side"] = where
    times = _times(raw + after)
    if times > 1:
        fact["times"] = times
    return fact


def _quest_fact(match: re.Match[str], text: str, quests: NameTable) -> tuple[dict[str, Any] | None, int]:
    """A quest written by its game name instead of a tag, with the verb just before it."""
    ids, used = _longest(match.group("quest"), quests, 12)
    if not ids:
        return None, match.start() + 5
    before = text[max(0, match.start() - 40):match.start()]
    if re.search(r"\b(?:start|begin|launch|accept|take|get|obtain)\b[^.]*$", before):
        code = "start_quest"
    elif re.search(r"\b(?:finish|complete|validate|end)\b[^.]*$", before):
        code = "end_quest"
    else:
        code = "quest"
    return {"do": code, "quests": ids}, match.start("quest") + used


def _towards(code: str, groups: dict[str, str], names: GameNames) -> dict[str, Any]:
    """A zaap, a zaapi or a ride with the game place it leads to."""
    fact: dict[str, Any] = {"do": code.removesuffix("_of")}
    if code == "ride":
        fact["by"] = thing(groups["ride"])
    for key, table in (("subareas", names.places), ("areas", names.areas)):
        found, _ = _longest(groups["place"], table, 7)
        if found:
            return {**fact, key: found}
    return {**fact, "at": thing(_CUT.split(groups["place"], maxsplit=1)[0])}


def _bare_thing(text: str) -> dict[str, Any] | None:
    """A line that only names a way through: "Door on the left", "Whirlpool"."""
    words = _WORD.findall(text)
    what = thing(_CUT.split(text.strip(), maxsplit=1)[0]) if len(words) <= 7 else None
    if what is None:
        return None
    where, times = side(text), _times(text)
    return {"do": "through", "at": what, **({"side": where} if where else {}), **({"times": times} if times > 1 else {})}


def _fact(code: str, match: re.Match[str], after: str, names: GameNames
          ) -> tuple[dict[str, Any] | None, int]:
    """One fact and where reading resumes in the line."""
    groups, end = match.groupdict(), match.end()
    if code in ("zaap", "at"):
        return {"do": code, "to": [int(match.group(1)), int(match.group(2))]}, end
    if code == "walk":
        return {"do": code, "maps": int(match.group(1)), "to": _DIRECTION.get(match.group(2), match.group(2))}, end
    if code in ("zaap_of", "zaapi_of", "ride"):
        return _towards(code, groups, names), end
    if code == "talk":
        ids, used = _longest(groups["name"], names.npcs, 8)
        if ids:
            return {"do": code, "npcs": ids}, match.start("name") + used
        cut = _CUT.search(groups["name"])
        pronoun = re.match(r"(?:him|her|them|it)\b", groups["name"])
        return ({"do": code, "same": True} if pronoun else {"do": code, "npcs": []},
                match.start("name") + (cut.start() if cut else len(groups["name"])))
    if "what" in groups:
        cut = _CUT.search(groups["what"].lstrip())
        lead = len(groups["what"]) - len(groups["what"].lstrip())
        stop = match.start("what") + (lead + cut.start() if cut else len(groups["what"]))
        return _thing_fact(code, groups["what"].strip(), after), max(stop, match.start("what"))
    if "ref" in groups:
        return {"do": code, "ref": int(groups["ref"])}, end
    return {"do": code}, end


def _whole(phrase: str, text: str) -> int:
    """Where ``phrase`` stands in ``text`` between word limits, or -1."""
    start = text.find(phrase)
    while start >= 0:
        stop = start + len(phrase)
        if not (text[start - 1:start].isalnum() or text[stop:stop + 1].isalnum()):
            return start
        start = text.find(phrase, start + 1)
    return -1


def _answers(text: str, npcs: list[int], names: GameNames) -> list[tuple[int, int, int]]:
    """(start, end, text ID) of the dialogue answers of these NPCs that the line quotes, in order."""
    flat = text.replace("\n", " ")
    taken: list[tuple[int, int, int]] = []
    shortened = [match.start() for match in re.finditer(r"\s?\.\.\.", flat)]
    for npc in npcs:
        for answer, text_id in names.replies.get(npc, ()):
            start = _whole(answer, flat)
            stop = start + len(answer)
            if start >= 0 and not any(a < stop and start < b for a, b, _ in taken):
                taken.append((start, stop, text_id))
                continue
            if start >= 0 or not shortened:
                continue
            opening = " ".join(answer.split()[:3])  # "Find out more about...": the source cuts long answers
            for end in shortened:
                at = flat.rfind(opening, 0, end) if len(opening) >= 10 else -1
                if at >= 0 and answer.startswith(flat[at:end]) and not any(a < end and at < b for a, b, _ in taken):
                    taken.append((at, end, text_id))
                    break
    return sorted(taken)


def read_path(segment: Segment, names: GameNames, speaker: list[int] | None = None) -> dict[str, Any]:
    """``path`` (ordered facts), ``when`` (conditions), ``room``, ``tips`` and ``more``.

    ``speaker`` is the NPC of the previous line: "continue speaking to him".
    """
    text = _linear(segment)
    facts: list[dict[str, Any]] = []
    places: list[int] = []  # where each fact stands in the line
    rest: list[str] = []
    speakers = list(speaker or ())
    position = unnamed = 0
    ahead = [pattern.search(text) for _, pattern in _FACTS]  # next match of each pattern
    advice: list[str] | None = None  # words of the current tip
    tips = 0
    while position < len(text):
        for rank, match in enumerate(ahead):
            if match is not None and match.start() < position:
                ahead[rank] = _FACTS[rank][1].search(text, position)
        found = [(match.start(), rank) for rank, match in enumerate(ahead) if match is not None]
        if not found:
            (rest if advice is None else advice).append(text[position:])
            break
        rank = min(found)[1]
        code, match = _FACTS[rank][0], ahead[rank]
        (rest if advice is None else advice).append(text[position:match.start()])
        if code == "tip":
            tips, advice, position = tips + 1, [], match.end()
            continue
        if advice is not None and code in _GESTURES:
            advice = None
        if advice is not None and code != "quest_named":
            position = match.end()
            continue
        if code == "quest_named":
            fact, resume = _quest_fact(match, text, names.quests)
        else:
            fact, resume = _fact(code, match, text[match.end():match.end() + 30], names)
        if fact is None:
            rest.append(text[match.start():resume])
        else:
            facts.append(fact)
            places.append(match.start())
            unnamed += fact.get("at", "") is None or fact.get("npcs") == []
            speakers += [npc for npc in fact.get("npcs", ()) if npc not in speakers]
        position = max(resume, match.start() + 1)
    bare = _bare_thing(text) if not facts and not tips else None
    if not facts and not tips and names.npcs.get(normalize(text)):
        bare = {"do": "talk", "npcs": list(names.npcs[normalize(text)])}
    if bare:
        facts.append(bare)
        places.append(0)
        rest = []
    said = _answers(text, speakers, names)
    if said:
        told = {text_id for _, _, text_id in said}
        quoted = {word for npc in speakers for answer, text_id in names.replies.get(npc, ())
                  if text_id in told for word in _WORD.findall(answer)}
        rest = [" ".join(word for word in _WORD.findall(chunk) if word not in quoted) for chunk in rest]
        facts = _with_answers(facts, places, said)
    out: dict[str, Any] = {"path": facts} if facts else {}
    when = [key for key, pattern in _CONDITIONS if re.search(pattern, text)]
    if when:
        out["when"] = when
    room = _ROOM.search(text)
    if room:
        out["room"] = int(room.group(1)) if room.group(1) else _ROOMS[room.group(2)]
    left = [word for chunk in rest for word in _WORD.findall(chunk) if word not in _COMMON]
    if tips:
        out["tips"] = tips
    if unnamed or len(left) >= 3:
        out["more"] = len(left)
    return out


def _with_answers(facts: list[dict[str, Any]], places: list[int],
                  said: list[tuple[int, int, int]]) -> list[dict[str, Any]]:
    """Each answer follows the talk before it; a "choose" verb it explains is dropped."""
    talks = [index for index, fact in enumerate(facts) if fact["do"] == "talk"]
    after: dict[int, list[int]] = {}
    for start, _, text_id in said:
        owner = max((index for index in talks if places[index] < start), default=-1)
        after.setdefault(owner, []).append(text_id)
    out = [{"do": "say", "text": text_id} for text_id in after.get(-1, ())]
    owner = -1
    for index, fact in enumerate(facts):
        if fact["do"] == "talk":
            owner = index
        if fact["do"] == "choose" and owner in after:
            continue
        out.append(fact)
        if index in after:
            out += [{"do": "say", "text": text_id} for text_id in after[index]]
    return out

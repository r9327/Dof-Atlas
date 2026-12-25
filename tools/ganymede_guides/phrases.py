"""Closed list of the set phrases a guide repeats. Only their key and their numbers are kept.

``WHOLE`` reads a complete unit ("move to the next step"), ``CONDITIONS`` the
circumstance around a gesture ("once teleported", "if you are Bontarian").
"""
from __future__ import annotations

import re
from typing import Any

_REF = r"\x02\d+\x03"
_N = r"(\d{1,6})"
_LIST = r"(?:the )?(?:following |necessary |required )?(?:quest |craft(?:ing)? )?(?:resources?|items?|equipments?|consumables?)(?: below| following)?"
_JOBS = {"alchemist": "alchemist", "farmer": "farmer", "miner": "miner", "lumberjack": "lumberjack", "hunter": "hunter",
         "fisherman": "fisherman"}
_WHOLE = tuple((key, re.compile(pattern)) for key, pattern in (
    ("next_step", r"(?:you can )?(?:move|go|proceed|continue|skip|pass|advance)(?: on)? (?:directly )?to the next step"),
    ("next_step", r"(?:if you follow the (?:guide|order)(?: in order)?,? ?)?(?:otherwise,? ?)?continue (?:to the next step|if you follow the order|the guide|normally)?"),
    ("congratulations", r"congratulations|well done|good luck"),
    ("read_all", r"(?:carefully )?read (?:carefully )?(?:the|this) (?:entire|whole) step (?:carefully )?before (?:doing it|starting(?: it)?)"),
    ("bonus_step", r"\W*bonus step\W*"),
    ("step", rf"\W*step {_N}\W*"),
    ("gear", r"\W*equipment (?:update|upgrade)\W*"),
    ("profession", rf"\W*(?P<job>hunter|farmer/alchemist|farmer|alchemist|miner|lumberjack|fisherman) {_N} to {_N}\W*"),
    ("profession_up", rf"continue leveling your profession (?:until|to) level {_N}"),
    ("not_exit", r"do not (?:exit|leave)(?: the dungeon)?(?: at the end)?"), ("not_exit", r"(?:be careful,? |warning,? )?(?:do not|don't) (?:exit|leave)(?: the dungeon)? at the end(?: of the dungeon)?"),
    ("have_list", rf"(?:check|make sure|verify|ensure)(?: that)? you (?:do |still |already )*have {_LIST}"),
    ("prepare_list", rf"(?:here is the list of resources to prepare|(?:prepare|plan(?: for)?|bring|you will need) {_LIST})"),
    ("obtain_list", rf"(?:obtain|collect|drop|gather|you obtain) {_LIST}"),
    ("prerequisites", r"prerequisites?"), ("prerequisites_optional", r"optional prerequisites?"),
    ("recipe", r"recipes?"),
    ("objectives", r"(?:the )?(?:objectives?|goals?)"),
    ("fight_steps", r"(?:fight|combat) (?:progression|explanations?|tips|principles?|strategy)"),
    ("tips", r"(?:fight |combat )?(?:tips?|hints?|notes?|reminders?|warning|attention)"),
    ("possibilities", rf"(?:there are|you have) {_N} (?:possibilities|choices|options|possible (?:cases|scenarios|paths))"),
    ("nothing", r"you (?:obtain|get|receive) nothing"),
    ("attacked", rf"you are attacked by {_N}(?: to {_N})? monsters?"),
    ("path_below", r"(?:follow|take) the (?:path|route)(?: as)?(?: shown)? below"),
    ("place_below", r"position yourself (?:as )?(?:shown )?(?:below|follows|as follows|as below)(?: facing the [a-z ]+)?"),
    ("positions_in_order", r"(?:go to |go |visit )(?:the )?(?:following )?positions? in order"),
    ("positions", r"(?:go to |go )?(?:example of |list of )?(?:the )?(?:following )?positions?"),
    ("positions", r"(?:example of |list of )?(?:the )?(?:possible |known )?positions?"),
    ("positions", rf"(?:go to |visit )(?:one of )?the (?:{_N} )?(?:following )?(?:positions|maps)(?: (?:below|following))?"),
    ("kill_list", r"(?:kill|defeat|fight|beat) the (?:following )?monsters?(?: below)?"),
    ("talk_list", r"talk to the (?:following )?npcs?(?: below)?(?: in (?:order|this order))?"),
    ("levers_together", r"all characters must activate their lever at the same time"),
    ("pass_map", r"(?:simply )?(?:pass|go) through the map(?: to (?:update|validate|complete) the (?:quest|objective))?"),
    ("quest_updated", r"(?:either )?the quest (?:gets|is) updated"),
    ("dialogue", r"follow the (?:next |following )?dialogue lines?"),
    ("level_advised", rf"recommended (?:minimum )?level {_N}\+?"),
    ("dialogue", r"(?:choose|follow) the (?:following |next )?dialogues?(?: lines?)?(?: (?:below|following))?"),
    ("craft_list", r"(?:enter the workshop to |use the workshop and )?craft"),
    ("legend", r"this colou?r indicates an? [a-z ]+"),
    ("summary", r"summary|table of contents"),
    ("capture_list", r"requires capturing"),
    ("consists", rf"it consists of {_N} quests?(?: and {_N} dungeons?)?"),
    ("level_job", rf"to level(?: up)? the (?P<job>hunter|farmer|alchemist|miner|lumberjack|fisherman) level {_N} profession,? (?:prepare|you will need)"),
    ("next_list", r"you will find the list (?:in the next step|below)"),
    ("one_order", r"you can choose to follow only one order you will find the list below"),
    ("skip_step", r"if so go directly to the position at the end of the next step"),
    ("example", r"here is an example"),
    ("boss_unlock", r"unlock the boss"),
    ("world_tour", r"world tour"),
    ("daily", r"(?:this|the) quest (?:is|can be done|must be done) (?:daily|every day|once a day)"),
    ("tomorrow", r"(?:come back|return|continue) (?:the next day|tomorrow)"),
))
_EDGE = r"(?:for this step|then|finally|next|now|also|otherwise|or|and|so|simply|still|directly|for this|for that|first|to do this|to do so|afterwards?|after that)"
_OPENING = re.compile(rf"^(?:\W*{_EDGE}\b[ ,:]*)+")
_FIGHT = r"(?:the )?(?:fights?|combats?|battles?)"
DONE = r"(?:finished|completed|done|over|validated|dropped|obtained|collected|crafted|recovered|captured|killed|defeated)"
_CONDITIONS = tuple((key, re.compile(pattern)) for key, pattern in (
    ("otherwise", r"^\W*otherwise\b,?"),
    ("fight_won", rf"\b(?:once|after|when|if) (?:you (?:have )?(?:win|won|finish(?:ed)?) )?{_FIGHT}(?: (?:is|are|has been))?(?: {DONE}| won)?\b"),
    ("everyone_done", rf"\bonce (?:everyone|all characters|all your characters) (?:has|have) (?:finished|completed)(?: their| the)?(?: {_FIGHT}s?)?"),
    ("teleported", r"\b(?:once|after being|when) (?:you are |you have been )?teleported\b"),
    ("dungeon_done", rf"\bonce the dungeon is {DONE}"),
    ("quest_done", rf"\bonce the quests? (?:is|are) {DONE}"),
    ("arrived", r"\bonce (?:you )?arrived?\b|^\W*once(?= (?:at|in|on|back)\b)"),
    ("obtained", r"\bonce (?:it is |they are |all )?(?:obtained|collected|received)\b"), ("found", r"\bonce found\b"),
    ("transformed", r"\bonce (?:you are )?transformed\b"),
    ("for_success", r"\bto (?:complete|get|obtain) this achievement\b"),
    ("arrived", r"\b(?:upon (?:arrival|arriving(?: on the map)?|entering(?: the map)?)|once (?:arrived|there|inside|outside|on site|on the map)|when you (?:enter|arrive on) the map)\b"),
    ("done", rf"\bonce (?:it is |this is |that is |you have |you are |all |everything is )?(?:{DONE}|complete)\b"),
    ("goal", r"^\W*(?:the )?(?:goal|objective)(?: of (?:the|this) (?:fight|combat))? is(?: to)?\b"),
    ("objective", r"^\W*objectives?\s*:(?=\s*\S)"),
    ("if_bontarian", r"^\W*bonta(?:rians?)?\s*:|\b(?:if you are|for)(?: a| the)? bontarian?s?\b"), ("if_brakmarian", r"^\W*brakmar(?:ians?)?\s*:|\b(?:if you are|for)(?: a| the)? brakmarian?s?\b"),
    ("if_neutral", r"^\W*neutral\s*:|\bif you are neutral\b"),
    *((f"if_{key}", re.compile(rf"\bif you are (?:a |an )?{word}s?\b").pattern) for word, key in _JOBS.items()),
    ("for_quest", r"\bto start the quest(?= ?,)"),
    ("optional", r"\(?\boptional(?:ly)?\b\)?"),
    ("if_needed", r"\bif (?:needed|necessary|you need(?: it)?|you don't have (?:it|them|any|one))\b"),
    ("if_fail", r"\b(?:if you (?:fail|lose)(?: the (?:fight|combat))?|in case of (?:failure|defeat))\b"),
    ("in_parallel", r"\bin parallel(?: with this one)?(?: to save time)?\b"),
    ("night", r"\b(?:at|during the) night\b|\bnight time\b"), ("day", r"\bduring the day\b|\bdaytime\b"),
    ("end_of_dungeon", r"\b(?:at the )?end of the dungeon\b"), ("last_room", r"\b(?:in the )?last room\b"),
    ("before_boss", r"\bbefore the boss\b"), ("before_fight", r"\bbefore (?:each |the |starting the )(?:fight|combat)\b"),
    ("every_character", r"\b(?:with (?:all|each of) your characters|with (?:all|each) characters?|(?:everyone|all characters|each character) must)\b"),
))


def read(text: str) -> tuple[list[str], dict[str, Any] | None, str]:
    """Conditions of the unit, its set phrase if it is one, and the text left to read."""
    when = []
    for key, pattern in _CONDITIONS:
        found = pattern.search(text)
        if found:
            when.append(key)
            text = f"{text[:found.start()]} , {text[found.end():]}"
    text = _OPENING.sub("", re.sub(r"^[\s,:]+", "", text))
    bare = re.sub(r"\s+", " ", re.sub(r"\s*[,:.!()]+\s*", " ", text)).strip(" -•?")
    for key, pattern in _WHOLE:
        found = pattern.fullmatch(bare)
        if found:
            job = found.groupdict().get("job")
            numbers = [int(value) for value in found.groups() if value and value.isdigit()]
            return when, {"do": "phrase", "key": key, **({"n": numbers} if numbers else {}),
                          **({"jobs": job.split("/")} if job else {})}, ""
    return when, None, text


KEYS = frozenset(key for key, _ in _WHOLE)
WHEN = frozenset(key for key, _ in _CONDITIONS)

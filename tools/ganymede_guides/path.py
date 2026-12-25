"""Ordered facts of one guide line: walk, enter, talk, start a quest, click, obtain.

``classify`` gives an action one type; a source line often chains several
gestures over several units. This module reads them in order and keeps only closed codes, numbers,
coordinates and game IDs. Words it does not know are never written out: when
some remain, the unit is flagged ``more`` so nobody believes it is complete.
"""
from __future__ import annotations

import re
from typing import Any

from tools.ganymede_guides import fights, hand, phrases, units
from tools.ganymede_guides.npc_names import GameNames, NameTable, closest, normalize
from tools.ganymede_guides.places import RIDES, WAYS_THROUGH, look, side, thing, unsaid
from tools.ganymede_guides.segments import Segment

_DIRECTION = {"top": "up", "north": "up", "bottom": "down", "south": "down", "east": "right", "west": "left",
              "top-left": "up-left", "top-right": "up-right", "bottom-left": "down-left", "bottom-right": "down-right"}
_REF = r"\x02(?P<{0}>\d+)\x03"
_DET = r"(?:the |a |an |some |your |his |her |their |its |one |this |that |these |both |all |following |quests? |other |\d+ ?x? |x)*"
_WAY = r"((?:top|bottom|up|down|upper|lower)[- ](?:left|right)|left|right|up|down|top|bottom|north|south|east|west|back(?:wards?)?|behind|below|above)"
_SIDE = r"(?:to|on|at|in|by|through|via) (?:the )?(?:very )?(?P<side>(?:top|bottom|upper|lower)[- ](?:left|right)|left|right|top|bottom|cent(?:er|re)|middle)(?: side| corner)?\b"
_FIGHT = r"(?:fights?|combats?|battles?)"
_GROUP = r"(?:that |which )?(?:can be )?(?:is )?(?:done |doable |feasible )?(?:in|as) (?:a )?(?:groups?|teams?)"
_GO = (r"(?:\b(?:go|return|head|come|travel|move|teleport|use (?:the )?autopilot|autopilot)(?: back)?(?: to go)? (?:to|towards|in|at) (?:position )?|\bat )?")
_RELATIONS = {"behind": "behind", "next to": "beside", "beside": "beside", "in front of": "front", "under": "under", "underneath": "under",
              "near": "near", "around": "near", "inside": "in", "in": "in", "on": "on", "with": "with", "between": "between", "against": "beside"}
_QTY = r"(?:\b\d{1,6} ?x? ?|\bx ?\d{1,6} )?"
_TIMES = re.compile(r"\b(?P<times>\d{1,2}) (?:more )?times\b|\btwice\b")
_ONE = re.compile(r"\b(?:the|an?|one|your|this|that|his|her|their|its|another|equipped)\b")
_BAG = {"quest items": "quest_items", "quest items tab": "quest_items", "consumables": "consumables", "equipment": "equipment",
        "inventory": "inventory", "resources": "resources"}
# Ordered alternation: at one place in the unit, the first pattern that matches wins.
_AGAIN = re.compile(r"\b(?:again|once more)\b")
_VERBS = {"equip": "equip", "wear": "equip", "put": "equip", "buy": "buy", "purchase": "buy", "craft": "craft", "give": "give", "bring": "give",
          "use": "use_item", "prepare": "prepare", "plan": "prepare", "kill": "beat", "defeat": "beat", "beat": "beat",
          "complete": "complete", "finish": "complete", "check": "have", "make": "have", "verify": "have"}
_ANSWER = "\x04{}\x05"  # an answer already recognised, in place of its words
_FACTS = tuple((code, re.compile(pattern)) for code, pattern in (
    ("answer", r"\x04(?P<id>\d+)\x05"),
    ("zaap", r"\[ ?zaap ?: ?(-?\d{1,3}) ?, ?(-?\d{1,3}) ?\]"),
    ("at", _GO + r"\[ ?(-?\d{1,3}) ?, ?(-?\d{1,3}) ?\]"),
    ("walk", r"(?:\b(?:go|return|move|head) (?:back )?)?(\d{1,2}) maps? (?:to(?:wards?)? the |at the |going )?" + _WAY + r"(?:wards?)?(?![a-vx-z])"),
    ("each_room", r"\b(?:in|on|from|at|through) the (?P<rank>first|second|third|fourth|fifth|next|last|boss|throne) room\b"),
    ("each_room", r"^\W*(?P<rank>first|second|third|fourth|fifth|next|last|boss|throne) room(?= ?:)"),
    ("next_map", r"\b(?:go to|enter|on) the next map\b"),
    ("waves", r"\b(?:with|of|for) (?P<count>\d{1,2}) waves?\b"),
    ("versus", rf"\b{_FIGHT} (?:alone )?against (?:the )?(?P<count>\d{{1,2}}) monsters?\b"),
    ("sidekick", r"\b(?P<way>or )?with a sidekick\b"),
    ("same_time", r"\bat the same time\b"),
    ("key", r"\b(?:by )?press(?:ing)? (?:the )?[\"“](?P<key>[a-z])[\"”](?: key)?"),
    ("surface", r"\b(?:(?:go|head) (?:back )?(?:up )?)?(?:on|to|at|in) the (?P<level>surface|world of the twelve)(?: area)?\b"),
    ("first_rooms", r"\b(?:complete|finish|do) the first (?P<count>\d) rooms of (?:the )?" + _REF.format("ref") + r"(?: dungeon)?"),
    ("room", r"\b(?:cross(?: through)?|go (?:through|to|into)|enter|pass through|take) (?:the )?(?P<rank>first|second|third|fourth|fifth|next|last|left|right|previous) room\b(?P<side>)?"),
    ("zaap_of", r"(?:\b(?:take|use) (?:the )?)?\bzaap (?:of|from|to|towards|for) (?:the )?(?P<place>[^.,;:!?()\[\]\x02\x04\n\d]{2,50})"),
    ("zaapi_of", r"(?:\b(?:take|use) (?:the )?)?\bzaapi (?:of|to|towards|for) (?:the )?(?P<place>[^.,;:!?()\[\]\x02\x04\n\d]{2,50})"),
    ("zaapi", r"\bzaapi\b"),
    ("ride", rf"(?:\btake (?:the )?)?\b(?P<ride>{RIDES}) (?:to|towards|for) (?:the )*(?P<place>[^.,;:!?()\[\]\x02\x04\n\d]{{2,50}})"),
    ("stand", r"\b(?:position|place) yourself\b(?: as)?|\bstand\b(?: still)?"),
    ("steps", r"\bfrom (?:the )?step (?P<first>\d{1,3}) (?:through|to|until|up to) (?:the )?(?:step )?(?P<last>\d{1,3})(?: included)?"),
    ("steps", r"\b(?:until|up to|to)(?: the)? step (?P<last>\d{1,3})(?: included)?(?P<first>)?"),
    ("steps", r"\b(?:from|at)(?: the)? step (?P<first>\d{1,3})(?P<last>)?"),
    ("quest_moves", r"\b(?:the |a |both )?quests? " + _REF.format("ref") + r" (?:also |gets? |is |are )*(?:updates?|updated)(?: ,)?"),
    ("by_visit", r"\bwhen (?:you )?(?:visit(?:ing)?|enter(?:ing)?)(?: the map)?\b"),
    ("quest_opens", r"\b(?:the )?quest " + _REF.format("ref") + r" (?:also )?starts with\b"),
    ("quest_moves", r"\bto (?:update|advance|progress|continue) " + _DET + _REF.format("ref")),
    ("quest_opens", r"\b(?:the )?quests? " + _REF.format("ref") + r" (?:starts|begins|launches)(?: automatically)?"),
    ("quest_opens", r"\b(?:this )?(?:launches|starts|triggers) " + _DET + _REF.format("ref")),
    ("start_quest", r"(?:\bto |\band |\bthen )?\b(?:start|begin|launch|accept|take|get|obtain|pick up|collect|receive|retrieve)s?(?:ing)? " + _DET.replace("quests? ", "quests? |two |next ") + _REF.format("ref")),
    ("run_guide", r"\b(?:start and complete|resume|continue|start|progress|advance|follow|do) (?:on |in )?(?:the )?" + _REF.format("ref") + r"[^\x02a-z.,;]*(?: ?guides?)?"),
    ("whole_guide", r"\b(?:start and (?:finish|complete)|complete|finish) (?:the )?guide " + _REF.format("ref") + r"(?: guide)?"),
    ("whole_guide", r"\bstart and (?:finish|complete) (?:the )?" + _REF.format("ref") + r"(?: guide)?"),
    ("end_quest", r"(?:\bto |\band |\bthen )?\b(?:(?:have )?completed|completing|(?:finish|complete|validate|end|turn in|conclude)(?:s|ing)?) (?:the dungeon )?" + _DET + _REF.format("ref") + r"(?: dungeons?| guides?| quests?)?"),
    ("quest_ends", r"\b(?:the )?quest " + _REF.format("ref") + r" (?:also |then )?ends\b"),
    ("end_here", r"\b(?:to )?(?:finish|complete|validate) the quest(?= ?(?:[.,:!)]|$))"),
    ("dungeon_here", r"\b(?:finish|complete|do) the dungeon(?= ?(?:[.,:!)]|$))"),
    ("start_one", r"\b(?:start|accept|take|launch) one of (?:the )?following quests\b"),
    ("start_list", r"\b(?:start|accept|take|launch) (?:the )?following quests\b"),
    ("end_one", r"\b(?:finish|complete) one of (?:the )?following quests\b"),
    ("end_list", r"\b(?:finish|complete) (?:the )?following quests\b"),
    ("quest_named", r"(?:\b(?:to |and |then )?(?P<verb>start|begin|launch|accept|take|get|obtain|finish|complete|validate|end|update|advance|progress|continue)s?(?:ing)? )?(?:the )?\bquests? (?P<quest>[^:!?()\[\]\x02\x04\n]{3,70})"),
    ("fight_opens", rf"\b(?:which )?(?:can|may|will) (?:trigger|start|launch) (?:a |the )?(?:(?P<waves>\d{{1,2}})[- ]waves? )?(?P<kind>group |solo )?{_FIGHT}(?: {_GROUP})?"),
    ("fight_opens", rf"\b(?:a |the )?(?:(?P<waves>\d{{1,2}})[- ]waves? )?(?P<kind>group |solo )?{_FIGHT}(?: {_GROUP})? (?:can be |will be |can |may |will |is )?(?:start|starts|started|begins|launched|triggers)\b(?: automatically)?"),
    ("fight", rf"\b(?:start|launch|begin|win|do|for|trigger) (?:a |the |this |another )?(?:(?P<waves>\d{{1,2}})[- ]waves? )?(?P<kind>group |solo |tactical )?{_FIGHT}(?: (?P<how>alone|solo|{_GROUP}))?"),
    ("fight", rf"\b(?:(?P<waves>\d{{1,2}})[- ]waves? )?(?P<kind>solo |group ){_FIGHT}\b(?P<how>)?"),
    ("fight", rf"\b{_FIGHT} (?P<how>alone|solo)\b(?P<waves>)?(?P<kind>)?"),
    ("talk", r"\b(?:continue )?(?:speak|talk)(?:ing)? (?:again |once more |back )?(?:to|with) (?:the |a |an )?(?P<name>(?:[^.,;:!?()\[\]\x02\x04\n]|(?<=\b[a-z])\.|(?<=\b[dm]r)\.){0,60})"),
    ("have", r"\b(?:check|make sure|verify|ensure)(?: that)? you (?:do |still |already |also )*(?:have|obtain)(?: dropped| received| also)?(?: at least)? " + _DET + _REF.format("ref")),
    ("have", r"\bwith (?:the )?" + _REF.format("ref") + r" equipped"),
    ("have_not", r"\b(?:check|make sure|verify|ensure)(?: that)? you (?:don't|do not) (?:already )?have " + _DET + _REF.format("ref")),
    ("prepare", r"\b(?:prepare|plan(?: for)?|bring|you will (?:also |only )?need|have)(?: at least)? " + _DET + _REF.format("ref")),
    ("use_item", r"\b(?:(?:double[- ]?)?click(?: again| once| twice)?(?: on)?|use|consume|eat|drink|activate|open)(?:ing)? " + _DET + _REF.format("ref")),
    ("click", r"\b(?:(?:double[- ])?click(?:ing)?(?: again| once| twice)?(?: on)?|inspect|examine|search|activate) (?P<what>[^.,;:!?()\[\]\x02\x04\n]{2,60})"),
    ("path_follow", r"\bfollow the (?P<look>red |blue |green |white |yellow )?path(?P<way> below)?(?: to exit)?\b"),
    ("needless", r"\bnot (?:necessary|needed|required) if you (?:already )?have " + _DET + _REF.format("ref")),
    ("drop_in", r"\b(?:drop|place|put|deposit|insert) " + _DET + _REF.format("ref") + r"(?= (?:in|into|on|inside)(?: the)? (?:left |right |central |middle )?(?:hole|slab|pedestal|altar|chest|table|cauldron|furnace|basin|urn|box|slot))"),
    ("range", r"\b(?:you )?(?:will )?(?:obtain|get|receive) (?P<least>\d{1,3}) (?:or|to) (?P<count>\d{1,3}) " + _REF.format("ref")),
    ("enter_ref", r"\b(?:re-?enter|enter|go (?:back )?into) (?:the )?" + _REF.format("ref") + r"(?: dungeon)?"),
    ("enter", r"\b(?:re-?enter|enter|go into|go inside|get into|go back into)\b(?P<what>[^.,;:!?()\[\]\x02\x04\n]{0,50})"),
    ("exit", r"\b(?:exit|leave|get out|go out|go back outside)\b(?P<what>[^.,;:!?()\[\]\x02\x04\n]{0,40})"),
    ("up", r"\b(?:(?:go|climb|head|walk) (?:back )?up|climb)\b(?P<what>[^.,;:!?()\[\]\x02\x04\n]{0,40})"),
    ("down", r"\b(?:(?:go|climb|head|walk) (?:back )?down|fall)\b(?P<what>[^.,;:!?()\[\]\x02\x04\n]{0,40})"),
    ("give", r"\b(?:give|bring|hand over|hand|deliver|return)(?:ing)? (?:him |her |them |it |back )*" + _DET + _REF.format("ref")),
    ("obtain", r"\b(?:you )?(?:will |have )?(?:go |finish |finish by )?(?:also )?(?:obtain|dropping|get|receive|recover|collect|pick up|loot|drop|farm|retrieve|harvest|gather|find)(?:ing|s)? " + _DET + _REF.format("ref")),
    ("craft", r"\b(?:craft|make|create|fabricate)(?:ing)? (?:yourself )?" + _DET + _REF.format("ref")),
    ("buy", r"\b(?:buy|purchase)(?:ing)? " + _DET + _REF.format("ref")),
    ("equip", r"\b(?:equip|wear|put on)(?:ping|ing)? " + _DET + _REF.format("ref")),
    ("by_name", r"\b(?P<verb>equip|wear|put on|buy|purchase|craft|give|bring|obtain|get|receive|retrieve|drop|recover|collect|use|prepare|plan for|bring|kill|defeat|beat|complete|finish|(?:check|make sure|verify)(?: that)? you (?:still |already )?have)(?: at least)? (?:the |a |an |your |him |her |them |some )*(?:(?P<count>\d{1,4}) ?x? )?(?P<thing>[a-z][^.,;:!?()\[\]\x02\x04\n]{3,60})"),
    ("capture", r"\b(?:captur(?:e|ing)|captures? of) " + _DET + _REF.format("ref")),
    ("challenge", r"\b(?:do|complete) a challenge (?:on|against) " + _DET + _REF.format("ref")),
    ("facing", r"\byou (?:will )?(?:face|fight) (?:against )?" + _DET + _REF.format("ref")),
    ("beat", r"\b(?:kill|defeat|beat|fight|vanquish|eliminate|win against)(?:ing)? (?:against )?" + _DET + _REF.format("ref")),
    ("unlock", r"\bunlock " + _DET + _REF.format("ref")),
    ("see", r"\b(?:see|(?:return|go back) to the (?:summary|list|table of contents)(?: of [a-z ]{3,20})?(?: of the)?(?: at)?)(?: the)? " + _REF.format("ref")),
    ("rate", r"(?:\bat (?:a )?|\bdrops? (?:at )?)?(?P<rate>\b\d{1,3}(?:[.,]\d+)?) ?%(?: (?:drop ?rate|chance))?"),
    ("follower", r"\bas (?:a )?followers?\b"),
    ("bag", r"\bin (?:your|the) (?P<bag>" + "|".join(sorted(_BAG, key=len, reverse=True)) + r")\b(?: tab)?"),
    ("times", _TIMES.pattern), ("again", r"\bagain\b"),
    ("beside_it", r"\bto the (?P<way>left|right) of (?:the )?(?P<what>[a-z][^.,;:!?()\[\]\x02\x04\n]{2,40})"),
    ("side", _SIDE),
    ("in_place", r"\b(?:in|on|at|of|near|from|to) (?:the )?(?:area (?:of )?|dimension )?(?:the )?(?P<place>[a-z][^.,;:!?()\[\]\x02\x04\n\d]{2,50})"),
    ("through", r"\b(?:take|use|via|through|by) (?P<what>[^.,;:!?()\[\]\x02\x04\n]{2,50})"),
    ("through", r"\b(?:cross|go through|pass (?:through|behind|by|under)) (?P<what>[^.,;:!?()\[\]\x02\x04\n]{2,50})"),
    ("go", r"\bgo (?:back )?(?:to the |to |straight )?(?P<way>left|right|up|down)\b"),
    ("choose", r"\b(?:choose|select|answer|reply|say|ask|agree|accept|refuse|option)\b"),
    ("equip_idol", r"\bidols? before the fight\b"),
    ("wait", r"\bwait(?: for)?(?: (?P<count>\d{1,3}) (?P<unit>hours?|minutes?|days?|turns?|seconds?))?(?: before continuing)?"),
    ("room_no", r"\b(?:in )?(?:the )?room (?P<count>\d{1,2})\b"),
    ("give_kamas", r"\b(?:to |and )?(?:offer|give|pay) (?:him |her |them )?(?P<count>\d[\d ]{0,9}) ?kamas\b"),
    ("kamas", r"\b(?:for )?(?P<count>\d[\d ]{0,9}) ?kamas\b"),
    ("buy_from", r"\bbuy (?:from|to) (?:the )?(?P<name>[a-z][^.,;:!?()\[\]\x02\x04\n]{2,60})"),
    ("monsters", r"\b(?:on |farm |kill |defeat )(?:the )?(?:following )?monsters?\b"),
    ("once", r"\bonce (?:you have )?" + _DET + _REF.format("ref") + rf" (?:is|are|has been|have been)? ?{phrases.DONE}"),
    ("have_done", r"\b(?:(?:check|make sure)(?: that)? you|(?:you |it is necessary to |must |need to |will need to )+|\b|having |^) ?(?:have |having )(?:already )?(?:completed|finished|done) " + _DET + _REF.format("ref")),
    ("lose", r"\byou lose " + _DET + _REF.format("ref")),
    ("exchange", r"\b(?:exchange|trade) " + _DET + _REF.format("ref")),
    ("against", r"\b(?:in exchange )?for " + _DET + _REF.format("ref")),
    ("like", r"\b(?:like|as) (?:at|in|on) (?:the )?" + _REF.format("ref")),
    ("see", r"\b(?:return|go(?: back)?|move|proceed|refer|head) (?:directly )?to (?:the )?" + _REF.format("ref")),
    ("advance_guides", r"\b(?:advance|progress) (?:the )?(?P<count>\d) guides"),
    ("until", r"(?<=\x03) ?to " + _REF.format("ref")),
    ("only_in", r"\bonly (?:found |obtained |available )?in (?:the )?" + _REF.format("ref") + r"(?: dungeon)?"),
    ("next_step_for", r"\b(?:of|for|in) the next step\b"),
    ("capture_list", r"\b(?:requires capturing|to capture)\b(?= ?:)"),
    ("path_ref_times", r"\b(?P<times>\d+) times (?:the )?" + _REF.format("ref")),
    ("do_quest", r"\b(?:do|does) " + _DET + _REF.format("ref")),
    ("alignment", r"\baccording to your alignment\b|\bfor your alignment(?: quest)?\b"),
    ("from_to", r"\bfrom (?:the )?" + _REF.format("ref")),
    ("allows", r"\bthis guide allows you to (?:obtain|get|complete|do) " + _DET + _REF.format("ref")),
    ("not_used", r"\b(?:which )?(?:will|is|are) not (?:be )?consumed\b"),
    ("later", r"\b(?:can be )?drop(?:ped|s)? later\b|\bpossible drop on (?:location|site)\b"),
    ("in_order", r"\bin (?:this |the (?:following )?)?order\b"),
    ("in_group", rf"\b{_GROUP}|\bwith multiple characters\b"),
    ("furthest", r"\b(?:the )?furthest (?:to the |on the )?(?P<way>left|right|top|bottom)\b"),
    ("farther", r"\bat the (?:very )?back\b"),
    ("see_below", r"\(?\bsee (?:the )?(?:(?:fight |dungeon )?(?:tips|explanations)|below|image|picture)\b\)?"),
    ("at_positions", r"\b(?:go to |at |in )?(?:the )?(?:following )?positions?(?: below)?(?= ?:| in the| to )"),
    ("at_positions", r"\b(?:at|in|among|to) (?:one of )?the following positions?\b"),
    ("for_monster", r"\bfor the monster (?:achievement|success)\b"),
    ("drop", r"\bdrops?(?: on| at)?\b"),
    ("done_list", r"\b(?:it is necessary to |you must |you need to )?have completed the following (?:guides|quests)\b"),
    ("give_all", r"\b(?:to )?give (?:him |her |them )?(?:back )?the (?:following )?resources\b(?! of)"),
    ("have_all", r"\bcheck that you have the resources from (?:the )?" + _REF.format("ref")),
    ("choose_list", r"\b(?:choose|select|follow) the (?:following |next )?dialogues?(?: lines?)?(?: (?:below|following))?"),
    ("defend", r"\b(?:to |and )?defend yourself\b"), ("help", r"\b(?:to |and )?offer (?:your |to )?help\b"),
    ("insist", r"\b(?:to |and )?insist\b"), ("say_yes", r"\b(?:to |and )?say yes\b"),
    ("choose", r"\b(?:to|and) [a-z][^.\x02\x04]{3,90}\.\.\."),
    ("total", r"\((?P<total>\d{1,6}) for the (?:entire|whole) guide\)"),
    ("until", r"\b(?:until you reach|up to|until) (?:the )?" + _REF.format("ref")),
    ("against", r"\bagainst " + _DET + _REF.format("ref")),
    ("front_ref", r"\bin front of (?:the )?(?:dungeon )?" + _REF.format("ref") + r"(?: dungeon)?"),
    ("return_place", r"\b(?:return|go back|go|be teleported|teleport) to (?:the )?(?P<place>[a-z][^.,;:!?()\[\]\x02\x04\n\d]{2,50})"),
    ("ref", _QTY + _REF.format("ref") + r"(?: ?x ?\d{1,6}\b)?"),
    ("or", r"\band/or\b|\bor\b"),
    ("filler", r"\b(?:you (?:just|also|will also|only|will just)? ?need to|to access it|for example|is an example|of which one)\b"),
    ("filler", r"\bto (?:activate|use|open|start|validate|launch|do|get|obtain) (?:it|them)\b|\b(?:that|who|which) (?:has )?(?:just )?(?:opened|appeared)\b|\b(?:dimension|area|zone)\b|\byou (?:must|need to|will need to|can(?: now)?)\b|\bto (?:activate|inspect|be teleported)\b"),
    ("say", r"\b(?:to|and|then) (?P<say>[^\x02\x04]{8,})"),
    ("place", r"\b(?P<rel>behind|next to|in front of|under(?:neath)?|near|inside|in|on|with|between|against|beside|around) (?:the |a |an )?(?P<what>[^.,;:!?()\[\]\x02\x04\n]{2,50})"),
    ("near", r"(?:\b(?:with|near|from|by|against|of|to|for|on) (?:the )?|\(|^[^\w\x02\x04]*)(?P<name>[a-z][^.,;:!?()\[\]\x02\x04\n]{4,60})"),
    ("bare", r"^[^\w\x02\x04]*(?P<what>[^.,;:!?()\[\]\x02\x04\n]{3,60})"),
))
_TALKED = re.compile(r"\b(?:speak|talk)(?:ing)? (?:again |once more |back )?(?:to|with) (?:the |a |an )?([^,;:!?()\n]{2,60})")
_CUT = re.compile(r"\b(?:like|as|which|that|placed|located|present|then|to|and|on|in|at|below|again|from|with|by|until|once|twice|if|for|near|next|behind|under|before|after|via|through|via|while|\d+ times?|\d+ maps?)\b")
_WORD = re.compile(r"[a-zà-ÿ]{2,}|\d+")
# Words that carry nothing by themselves. "not", "or", "if", "all", sides and numbers always count as unread.
_COMMON = frozenset("""the and then you your are is be this that these those it its his her him them their there here to of in on at
    from for with into by as an one also now again so just only will have has can go going head take do does which who
    map maps quest quests item items guide guides dungeon position area below above following called named using
    placed located present usable finally either sure still together already called""".split())

# Among the unread words, those that change what to do: a refusal, a condition, another gesture.
_TELLING = frozenset("""if not don dont never no without unless except until before only instead otherwise avoid enough
    obtain get buy find craft make capture kill use finish complete reach offer unlock defeat hand equip wear
    collect gather harvest retrieve recover receive bring place put drop pick exchange trade sell pay save open close push pull
    click talk speak ask answer choose select validate join leave exit enter climb travel return keep wait send take
    transform fight beat win escape hide search inspect prepare help cast attack cross""".split())

# A sentence that tells something and asks nothing: "This guide covers...", "You obtain the achievement...".
_TOLD = re.compile(r"^\W*(?:\d\W+)?(?:(?:in )?(?:this|these|here|there|the (?:goal|title|next part|respawn|number|following part|alteration|quests? (?:in|of|below)))\b"
                   r"|you (?:have |will |are |can |also |now |just |then )*(?:obtain|obtained|started|finished|completed|get|find|unlock|unlocked|be|now|going)\b"
                   r"|thank|objectives?\b|goal|recommended|it is (?:recommended|possible|not|necessary to be)|congratulations|various|list of|guide content"
                   r"|explanations?|by reaching|possible|once you have obtained|if you are level|for the level|for information|as a reward|achievements?\b)")
_GESTURES = frozenset({"at", "walk", "zaap", "zaapi", "click", "talk", "say", "choose", "enter", "exit", "use_item", "fight", "solo_fight",
                       "group_fight", "ride", "give", "start_quest", "end_quest", "steps", "see", "run_guide", "whole_guide"})
# "to make them leave", "you obtain a success", "[MG9]": why, what follows, or a guide code. The gesture is complete without.
_PURPOSE = re.compile(r"\b(?:to|you|which|that|will|it|this) (?:will |also |then |now )?[a-z]+\b|\[? ?\b[a-z]{2}\d{1,3}\b ?\]?|\bnext step\b")

_NOTE = re.compile(r"see\b|.*\b(?:summary|list|table of contents)\b")  # not a move: a reminder, or the way back to a list

# The source writes a few places otherwise than the game.
_ALIASES = {"breeders' village": "breeder village", "dune of bones": "dunes of bones", "bone dune": "dunes of bones", "grobe island": "grobe",
            "island of otomai": "otomai island", "island of moon": "moon island", "city of astrub": "astrub city"}
# Two spellings of one thing.
_SAME = tuple((re.compile(pattern), same) for pattern, same in (
    (r"\bthe (?=the\b)", ""), (r"[\"“”]tactical[\"“”]", "tactical"), (r"\bpurchas(e|ing)\b", "buy"), (r"(?<=\d),(?=\d{3}\b)", ""),
    (r"\bat the same time as\b", "with"), (r"\bspeak\b", "talk"), (r"\bfight against (\d{1,2}) monsters from the area\b", r"fight against \1 monsters"), (r"\bstart a group(?! fight)\b", "start a group fight"), (r"^\W*warning\W+(?=\w)", ""), (r"\bto start,", ","),
    (r"\b(?:return|go back)(?= (?:and|,|then)\b)", "")))
_PLACE_ALIASES = re.compile("|".join(map(re.escape, _ALIASES)))


def _official(raw: str, names: GameNames, words: int, places: bool = True) -> tuple[int, int]:
    """Longest opening of ``raw`` that is a game text of at least ``words`` words, and its length."""
    parts = raw.split()
    lead = len(raw) - len(raw.lstrip())
    for size in range(min(len(parts), 24), words - 1, -1):
        candidate = " ".join(parts[:size])
        found = names.official.get(normalize(candidate))
        if found and len(normalize(candidate).split()) >= words and (not places or found in names.official_places):
            return found, lead + len(candidate)
    return 0, 0


def _longest(raw: str, table: NameTable, limit: int) -> tuple[list[int], int]:
    """Game IDs whose exact name opens ``raw``, and how many characters it uses."""
    words = raw.split()
    for size in range(min(len(words), limit), 0, -1):
        candidate = " ".join(words[:size])
        found = table.get(normalize(candidate))
        if found:
            return list(found), len(candidate)
    return [], 0


def _readable(text: str) -> str:
    """Lower case, each reference standing alone between spaces."""
    text = re.sub(r"\d\ufe0f?\u20e3|^\W*\d ?/ ?(?=[A-Za-z])", " ", text)
    text = re.sub(r"\x02(\d+)\x03", " \x02\\1\x03 ", text).lower()
    for pattern, same in _SAME:
        text = pattern.sub(same, text)
    return re.sub(r" +", " ", text)


def _thing_fact(code: str, raw: str, names: GameNames) -> tuple[dict[str, Any] | None, str]:
    """The fact and the words of the phrase it does not say."""
    phrase = _CUT.split(raw, maxsplit=1)[0]
    what, where = thing(phrase), side(phrase)
    if code in ("through", "bare") and what is None:
        return None, ""
    fact: dict[str, Any] = {"do": code if code != "bare" else "through" if what in WAYS_THROUGH else "in_place"}
    looks, phrase = look(phrase)
    if looks:
        fact["look"] = looks
    if what:
        fact["at"] = what
    elif code == "click" or code == "enter" and phrase.strip(" ,.") not in ("", "it"):
        fact["at"] = None
    if where:
        fact["side"] = where
    left = unsaid(phrase)
    second = thing(left) if what and not where else None
    if second and second != what:  # "sewer grid", "saloon door"
        fact["of"], left = second, unsaid(left)
    return fact, left


def _quest_fact(match: re.Match[str], quests: NameTable) -> tuple[dict[str, Any] | None, int]:
    """A quest written by its game name instead of a tag, with the verb just before it."""
    ids, used = _longest(match.group("quest"), quests, 12)
    if not ids:
        return None, match.start()
    verb = match.group("verb") or ""
    code = ("quest" if not verb else "end_quest" if verb in ("finish", "complete", "validate", "end")
            else "quest_moves" if verb in ("update", "advance", "progress", "continue") else "start_quest")
    return {"do": code, "quests": ids}, match.start("quest") + used


def _towards(code: str, match: re.Match[str], names: GameNames) -> tuple[dict[str, Any], int, str]:
    """A zaap, a zaapi or a ride with the game place it leads to."""
    fact: dict[str, Any] = {"do": code.removesuffix("_of")}
    if code == "ride":
        fact["by"] = thing(match.group("ride"))
    place, start = _PLACE_ALIASES.sub(lambda found: _ALIASES[found.group()], match.group("place")), match.start("place")
    changed = len(match.group("place")) - len(place)
    for key, table in (("subareas", names.places), ("areas", names.areas)):
        found, used = _longest(place, table, 7)
        if found:
            return {**fact, key: found}, start + used + max(0, changed), ""
    called, used = _official(place, names, 1, places=code.startswith("ride"))
    if called:
        return {**fact, "name": called}, start + used + max(0, changed), ""
    phrase = _CUT.split(place, maxsplit=1)[0]
    what = thing(phrase)
    return {**fact, "at": what}, start + len(phrase) + max(0, changed), unsaid(phrase) if what else ""


def _bare_thing(text: str) -> dict[str, Any] | None:
    """A line that only names a way through: "Door on the left", "Whirlpool"."""
    words = _WORD.findall(text)
    what = thing(_CUT.split(text.strip(), maxsplit=1)[0]) if len(words) <= 7 else None
    if what is None:
        return None
    where, times = side(text), _TIMES.search(text)
    return {"do": "through" if what in WAYS_THROUGH else "in_place", "at": what, **({"side": where} if where else {}),
            **({"times": int(times.group("times") or 2)} if times else {})}


def _talk(match: re.Match[str], names: GameNames) -> tuple[dict[str, Any], int, str]:
    raw, start = match.group("name"), match.start("name")
    ids, used = _longest(raw, names.npcs, 8)
    if ids:
        return {"do": "talk", "npcs": ids}, start + used, ""
    cut = _CUT.search(raw)
    stop = cut.start() if cut else len(raw)
    if re.match(r"(?:him|her|them|it)\b", raw):
        return {"do": "talk", "same": True}, start + stop, ""
    alike = closest(normalize(raw[:stop]), names.npcs) if stop >= 6 else ""
    if alike:
        return {"do": "talk", "npcs": list(names.npcs[alike])}, start + stop, ""
    return {"do": "talk", "npcs": []}, start + stop, ""


def _fight(match: re.Match[str]) -> dict[str, Any]:
    text = match.group()
    groups = match.groupdict()
    alone = re.search(r"\b(?:alone|solo)\b", text)
    code = "solo_fight" if alone else "group_fight" if re.search(r"\b(?:groups?|teams?)\b", text) else "fight"
    out: dict[str, Any] = {"do": code}
    if groups.get("waves"):
        out["waves"] = int(groups["waves"])
    if "tactical" in text:
        out["tactical"] = True
    return out


def _named(match: re.Match[str], names: GameNames) -> tuple[dict[str, Any] | None, int]:
    """A place or an NPC named after a preposition: kept only when the game knows the exact name."""
    group = "place" if "place" in match.groupdict() else "name"
    raw, start = match.group(group), match.start(group)
    tables = (("subareas", names.places), ("areas", names.areas)) if group == "place" else ()
    for key, table in (*tables, ("npcs", names.npcs)):
        found, used = _longest(raw, table, 7)
        if found and used >= 5:
            if "return" in match.re.pattern[:14]:
                return {"do": "go_place", key: found}, start + used
            return {"do": "in_place" if key != "npcs" else "near", key: found}, start + used
    called, used = _official(raw, names, 2) if group == "place" else (0, 0)
    if called:
        return {"do": "in_place", "name": called}, start + used
    return None, match.start() + 2


def _placed(match: re.Match[str], names: GameNames) -> tuple[dict[str, Any] | None, int, str]:
    """"Behind the waterfall": a relation and a thing of the closed list."""
    raw = match.group("what")
    called, used = _official(raw, names, 2)
    if called:
        return {"do": "place", "rel": _RELATIONS[match.group("rel")], "name": called}, match.start("what") + used, ""
    phrase = _CUT.split(raw, maxsplit=1)[0]
    what = thing(phrase)
    if what is None:
        return None, match.start() + 2, ""
    where = side(phrase)
    return ({"do": "place", "rel": _RELATIONS[match.group("rel")], "at": what, **({"side": where} if where else {})},
            match.start("what") + len(phrase), unsaid(phrase))


def _fixed(code: str, groups: dict[str, str | None]) -> dict[str, Any]:
    """Facts whose words all come from a closed list."""
    if code == "key":
        return {"do": code, "key": str(groups["key"]).upper()}
    if code == "surface":
        return {"do": code, "level": "surface" if groups["level"] == "surface" else "world"}
    if code == "path_follow":
        return {"do": code, **({"look": [groups["look"].strip()]} if groups["look"] else {}), "shown": bool(groups["way"])}
    if code in ("times", "filler", "again"):
        return {"do": "filler"} if code != "times" else {}
    if code == "answer":
        return {"do": "say", "text": int(groups["id"] or 0)}
    if code == "steps":
        return {"do": code, **{key: int(value) for key in ("first", "last") if (value := groups[key])}}
    if code == "bag":
        return {"do": code, "in": _BAG[groups["bag"] or ""]}
    if code == "side":
        return {"do": code, "side": side(groups["side"] or "")}
    fact: dict[str, Any] = {"do": code}
    for group, key in (("rank", "rank"), ("way", "to")):
        if groups.get(group):
            fact[key] = str(groups[group]).strip()
    if groups.get("rate"):
        fact["percent"] = str(groups["rate"])
    if groups.get("count") or groups.get("total"):
        fact["count"] = int(str(groups.get("count") or groups.get("total")).replace(" ", ""))
    if groups.get("unit"):
        fact["unit"] = str(groups["unit"]).rstrip("s")
    return fact


def _fact(code: str, match: re.Match[str], names: GameNames
          ) -> tuple[dict[str, Any] | None, int, str]:
    """One fact, where reading resumes in the unit, and the words of it that stay unsaid."""
    groups, end = match.groupdict(), match.end()
    if code in ("zaap", "at"):
        return {"do": code, "to": [int(match.group(1)), int(match.group(2))]}, end, ""
    if code == "walk":
        way = match.group(2).replace(" ", "-").replace("upper", "top").replace("lower", "bottom")
        way = {"behind": "back", "below": "bottom", "above": "top"}.get(way, way)
        way = "back" if way.startswith("back") else _DIRECTION.get(way, way)
        return {"do": code, "maps": int(match.group(1)), "to": way}, end, ""
    if code in ("zaap_of", "zaapi_of", "ride"):
        return _towards(code, match, names)
    if code == "talk":
        return _talk(match, names)
    if code in ("fight", "fight_opens"):
        opens = "maybe" if re.search(r"\b(?:can|may)\b", match[0]) else True
        return {**_fight(match), **({"opens": opens} if code == "fight_opens" else {})}, end, ""
    if code == "say":
        said, used = _official(groups["say"], names, 3, places=False)
        return ({"do": code, "text": said}, match.start("say") + used, "") if said else (None, match.start() + 2, "")
    if code == "place":
        return _placed(match, names)
    if code == "buy_from":
        found, used = _longest(groups["name"], names.npcs, 8)
        return ({"do": code, "npcs": found}, match.start("name") + used, "") if found else (None, 0, "")
    if code == "beside_it":
        fact, stop, unsaid_words = _with_stop(_thing_fact("place", groups["what"], names), match.start(), end)
        return ({**fact, "rel": groups["way"]} if fact and fact.get("at") else None), stop, unsaid_words
    if code == "by_name":
        called, used = _official(groups["thing"], names, 2, places=False)
        verb = _VERBS.get(str(groups["verb"]).split()[0], "obtain")
        count = {"quantity": int(groups["count"])} if groups["count"] else {}
        whole = names.finished(groups["thing"][:used]) if called and verb == "complete" else {}
        return ({**(whole or {"do": verb, "name": called}), **count}, match.start("thing") + used, "") if called else (None, 0, "")
    if code in ("in_place", "near", "return_place"):
        return *_named(match, names), ""
    if "what" in groups:
        called, used = _official(groups["what"], names, 2, places=code != "click")
        if called:
            return {"do": "through" if code == "bare" else code, "name": called}, match.start("what") + used, ""
        cut = _CUT.search(groups["what"].lstrip())
        lead = len(groups["what"]) - len(groups["what"].lstrip())
        stop = match.start("what") + (lead + cut.start() if cut else len(groups["what"]))
        return *_with_stop(_thing_fact(code, groups["what"].strip(), names), match.start(), stop),
    if groups.get("ref"):
        numbers = {key: int(groups[key] or 0) for key in ("least", "count", "times") if groups.get(key)}
        loose = {} if _ONE.search(match.group()) else {"loose": True}
        how = {"how": "note" if match.group().startswith("see") else "list"} if code == "see" and _NOTE.match(match.group()) else {}
        return {"do": "ref" if code == "path_ref_times" else code, "ref": int(groups["ref"]), **numbers, **loose, **how}, end, ""
    return _fixed(code, groups), end, ""


def _with_stop(read: tuple[dict[str, Any] | None, str], start: int, stop: int
               ) -> tuple[dict[str, Any] | None, int, str]:
    return (read[0], stop, read[1]) if read[0] else (None, start + 1, "")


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
    return sorted([*taken, *_alike_answers(flat, npcs, names, taken)])


# Where an answer starts, and where the source stops quoting it.
_TOLD_NEXT = re.compile(r"(?:\b(?:to|and|then|or|finally|choose|say|answer)\s+|^\W*|\.\.\.\s*|[,:]\s*)(?=[a-z\"])")
_TALKING = re.compile(r"(?:talk|speak) (?:again |back )?(?:to|with) ")
_TOLD_END = re.compile(r"\s?\.\.\.|[.!?]*\s*$|[.!?]\s|,?\s(?:then|and|to (?:start|finish|complete|end|launch|obtain|get|take))\s|\s?[\x02\x04:]")


def _alike_answers(flat: str, npcs: list[int], names: GameNames, taken: list[tuple[int, int, int]]) -> list[tuple[int, int, int]]:
    """Answers cut very short ("Ask how...") or misspelt: kept only when one answer of these NPCs fits."""
    known = {answer: text_id for npc in npcs for answer, text_id in reversed(names.replies.get(npc, ()))}
    others = not known  # what another NPC of the game says is no proof when the answers of this one are known
    found: list[tuple[int, int, int]] = []
    for begin in _TOLD_NEXT.finditer(flat) if npcs else ():
        start = begin.end()
        if _TALKING.match(flat, start):
            continue  # "Talk to Wulan" is the gesture, not the answer "Call to Wulan"
        for end in _TOLD_END.finditer(flat, start + 5):
            said = normalize(flat[start:end.start()])
            if len(said) < 5 or any(a < end.start() and start < b for a, b, _ in (*taken, *found)):
                break
            fits = [answer for answer in known if answer.startswith(said)] if "..." in end.group() else []
            best = fits[0] if len(fits) == 1 else closest(said, known) if len(said) >= 10 and not fits else ""
            told = known[best] if best else names.only_answer(said) if others and "..." in end.group() and len(said.split()) >= 4 else 0
            if told:
                found.append((start, end.end() if "..." in end.group() else end.start(), told))
                break
    return found


def read_units(segment: Segment, names: GameNames, speaker: list[int] | None = None,
               advice: bool = False, told: list[fights.Sentence] | None = None) -> list[dict[str, Any]]:
    """The segment's units in order, each with its own facts.

    ``path`` (ordered facts), ``when`` (conditions), ``advice`` (not an
    order), ``more`` (how many words stay unread) and ``miss`` (some of them
    may change what to do).
    ``speaker`` is the NPC of the previous line: "continue speaking to him".
    """
    text = units.linear(segment)
    speakers = list(speaker or ())
    everyone, kept = list(speakers), []
    for match in _TALKED.finditer(text.lower()):
        found, used = _longest(match.group(1), names.npcs, 8)
        everyone += found
        if found:
            kept.append((match.start(1), match.start(1) + used))
    kept += [(start, stop) for start, stop, _ in _answers(text.lower(), everyone, names)]
    texts = units.split(text, kept, advice)
    read = [_by_hand(unit, _read(unit, names, speakers)) for unit in texts]
    if told is not None:
        told += fights.sentences(segment, texts, read)
    return read


def _by_hand(unit: units.Unit, read: dict[str, Any]) -> dict[str, Any]:
    """A sentence Atlas wrote by hand keeps its facts, to check that the line names them all."""
    number = hand.key(unit.text)
    written = hand.table().get(number)
    if not written:
        return read
    out = {name: value for name, value in read.items() if name not in ("advice", "more", "miss", "when")}
    return {**out, "hand": number, **({"advice": True, "more": 1} if written.startswith("~") else {})}


_STOCK = re.compile(r"(?<![\w,.%\[-])(?=\d{1,6} ?x? [A-Z])|(?<=[a-z)'])(?=\d{1,6} ?x? [A-Z])")
_STOCK_LINE = re.compile(r"(?P<count>\d{1,6}) ?x? (?P<name>[A-Z][^():%]*?)\s*(?P<notes>(?:\([^()]*\)\s*)*)[.,]?")
_ALL_GUIDE = re.compile(r"\((\d+) (?:for the (?:entire|whole) guide|(?:in )?total)")


def _stock(text: str, names: GameNames) -> list[dict[str, Any]]:
    """"5 Amber6 Treechnid Amber (12 total)": a list of names without tags, or nothing if one is unknown."""
    if "\x02" in text or not re.match(r"\d{1,6} ?x? [A-Z]", text):
        return []
    facts: list[dict[str, Any]] = []
    for part in filter(None, (piece.strip() for piece in _STOCK.split(text))):
        match = _STOCK_LINE.fullmatch(part)
        known = names.thing(match.group("name")) if match else {}
        if match is None or not known:
            return []
        facts.append({"do": "ref", **known, "quantity": int(match.group("count")), "untagged": True})
        total, notes = _ALL_GUIDE.search(match.group("notes")), match.group("notes")
        if total:
            facts.append({"do": "total", "count": int(total.group(1))})
        if re.search(r"\blater\b", notes):
            facts.append({"do": "later"})
        facts += [{"do": "at", "to": [int(x), int(y)]} for x, y in re.findall(r"\[(-?\d+),\s*(-?\d+)\]", part)]
    return facts


def _read(unit: units.Unit, names: GameNames, speakers: list[int]) -> dict[str, Any]:
    stock = _stock(unit.text, names)
    if stock:
        return {**({"advice": True} if unit.advice else {}), "path": stock}
    text = _readable(unit.text)
    out: dict[str, Any] = {"advice": True} if unit.advice else {}
    when, phrase, text = phrases.read(text)
    called = 0 if phrase or "\x02" in text or text.strip().lower().startswith("exit ") else names.official.get(normalize(text), 0)
    if called and len(normalize(text).split()) > 1 and not names.npcs.get(normalize(text)):
        return {**out, **({"when": when} if when else {}), **({"list": True} if unit.text.rstrip().endswith(":") else {}), "path": [{"do": "named", "name": called}]}
    for match in _TALKED.finditer(text):
        speakers += [npc for npc in _longest(match.group(1), names.npcs, 8)[0] if npc not in speakers]
    talks = [] if re.match(r"\W*zaapi?\b", text, re.I) else speakers  # "Zaap of Frigost Village" is no answer
    for start, stop, text_id in reversed(_answers(text, talks, names)):
        text = f"{text[:start]} {_ANSWER.format(text_id)} {text[stop:]}"
    facts, rest, unnamed = _gestures(text, names, speakers)
    if not facts:
        bare = _bare_thing(text)
        if names.npcs.get(normalize(text)):
            bare = {"do": "talk", "npcs": list(names.npcs[normalize(text)])}
        if bare:
            facts, rest = [bare], []
    if facts and facts[0]["do"] == "say" and any(fact["do"] == "at" for fact in facts):
        facts[0] = {"do": "named", "name": facts[0]["text"]}  # "Some One at [1,2]": a person, not an answer
    if any(fact["do"] == "say" for fact in facts):
        facts = [fact for fact in facts if fact["do"] != "choose"]  # the answer itself follows "choose to"
    if phrase:
        facts, rest = [phrase], []
    if facts:
        out["path"] = facts
    if when:
        out["when"] = when
    if unit.text.rstrip().endswith(":"):
        out["list"] = True  # what follows is its list
    left = [word for chunk in rest for word in _WORD.findall(chunk) if word not in _COMMON]
    if left or unnamed or not facts:
        out["more"] = len(left)
        told = [word for chunk in rest for word in _WORD.findall(_PURPOSE.sub(" ", chunk)) if word not in _COMMON]
        if not facts or any(word in _TELLING for word in told):
            if _TOLD.match(text) and not any(fact["do"] in _GESTURES for fact in facts):
                out["advice"] = True
            out["miss"] = True  # what stays unread may change what to do; other words only describe
    return out


def _gestures(text: str, names: GameNames, speakers: list[int]
              ) -> tuple[list[dict[str, Any]], list[str], int]:
    """Facts in reading order, the words left aside, how many facts lack a name."""
    facts: list[dict[str, Any]] = []
    rest: list[str] = []
    position = unnamed = 0
    ahead = [pattern.search(text) for _, pattern in _FACTS]  # next match of each pattern
    while position < len(text):
        for rank, match in enumerate(ahead):
            if match is not None and match.start() < position:
                ahead[rank] = _FACTS[rank][1].search(text, position)
        found = [(match.start(), rank) for rank, match in enumerate(ahead) if match is not None]
        if not found:
            rest.append(text[position:])
            break
        rank = min(found)[1]
        code, match = _FACTS[rank][0], ahead[rank]
        if code in ("times", "again") and facts:
            rest.append(text[position:match.start()])
            facts[-1][code] = int(match.group("times") or 2) if code == "times" else True
            position = match.end()
            continue
        if code == "quest_named":
            (fact, resume), unsaid_words = _quest_fact(match, names.quests), ""
        else:
            fact, resume, unsaid_words = _fact(code, match, names)
        if not fact:  # this pattern was wrong here: another one may read the same words
            ahead[rank] = _FACTS[rank][1].search(text, match.start() + 1)
            continue
        rest += [text[position:match.start()], unsaid_words]
        if _AGAIN.search(text[match.start():max(resume, match.start() + 1)]):
            fact["again"] = True
        if fact["do"] != "filler":
            facts.append(fact)
            unnamed += fact.get("at", "") is None and "name" not in fact or fact.get("npcs") == []
            speakers += [npc for npc in fact.get("npcs", ()) if npc not in speakers]
        position = max(resume, match.start() + 1)
    return facts, rest, unnamed

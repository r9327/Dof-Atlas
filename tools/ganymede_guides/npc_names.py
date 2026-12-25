"""Game NPC names (English, pinned) -> NPC IDs, to read Ganymede's highlighted names.

Ganymede has no NPC tag: it writes NPC names highlighted in yellow. A
highlighted text that equals a game NPC name exactly (after the same
normalization on both sides) names that NPC. Only the IDs are kept; neither
the source text nor the game name is written out. ``--download`` fetches the
pinned English language file of the release the quest lock already pins.
"""
from __future__ import annotations

import argparse
import difflib
import hashlib
import json
import re
import sys
import unicodedata
import urllib.request
from bisect import bisect_left
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from functools import cached_property, lru_cache
from pathlib import Path
from typing import Any

from app.core.doduda_rows import array_rows, keyed_rows, rows_by_id

ROOT = Path(__file__).resolve().parents[2]
LOCK = Path(__file__).with_name("npc_names_lock.json")
QUEST_LOCK = ROOT / "scripts/windows/quest_assets_lock.json"
GAME_DIR = ROOT / "data/cache/dofus_maps/raw/doduda_cli"
LANGUAGE = "languages/en.json"
FRENCH = "languages/fr.json"
_ARTICLE = re.compile(r"^(?:the|a|an)\s+")
_ARTICLE_FR = re.compile(r"^(?:le |la |les |l'|un |une )")
MAX_OFFICIAL = 140
_EDGES = " \t\n.,;:!?'\"()[]«»“”‘’"

NameTable = dict[str, tuple[int, ...]]
# A quest title the source kept after the game changed it. "Woyal Suite" is "Woyal Escowt" (222, "Suite woyale"):
# the guide does it between 221 and 224, and the game puts 222 between those two.
RENAMED_QUESTS: NameTable = {"woyal suite": (222,)}


class NpcNamesError(RuntimeError):
    """The pinned name sources are missing or differ from their locks."""


def normalize(text: str) -> str:
    folded = re.sub(r"\s+", " ", unicodedata.normalize("NFKC", text).replace("’", "'")).strip(_EDGES).casefold()
    return _ARTICLE.sub("", folded).strip(_EDGES)


def _pins() -> dict[str, dict[str, object]]:
    lock = json.loads(LOCK.read_text(encoding="utf-8"))
    quest = json.loads(QUEST_LOCK.read_text(encoding="utf-8"))
    if (lock["source_repo"], lock["tag"]) != (quest["source_repo"], quest["tag"]):
        raise NpcNamesError("npc_names_lock.json and the quest lock pin different releases")
    return {LANGUAGE: lock["assets"][LANGUAGE],
            **{name: quest["assets"][name] for name in ("npcs.json", "subareas.json", "areas.json", "quests.json", "items.json", "monsters.json",
                                                           "dungeons.json")}}


def _verified(path: Path, pin: dict[str, object]) -> bytes:
    if not path.is_file():
        raise NpcNamesError(f"{path} is missing: run python -m tools.ganymede_guides.npc_names "
                            "--download (and scripts.windows.quest_assets --download)")
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != pin["sha256"]:
        raise NpcNamesError(f"{path.name} differs from its pinned sha256")
    return raw


def build_table(npc_rows: dict[int, dict[str, object]], names: dict[str, str]) -> NameTable:
    table: dict[str, set[int]] = defaultdict(set)
    for npc_id, row in npc_rows.items():
        key = normalize(names.get(str(row.get("nameId")), ""))
        if key:
            table[key].add(int(npc_id))
    return {key: tuple(sorted(ids)) for key, ids in sorted(table.items())}


def _merged(*tables: NameTable) -> NameTable:
    return {key: tuple(sorted({number for table in tables for number in table.get(key, ())})) for key in sorted(set().union(*tables))}


@dataclass(frozen=True)
class GameNames:
    """English game names -> IDs, only used to recognise what a line names."""

    npcs: NameTable = field(default_factory=dict)
    places: NameTable = field(default_factory=dict)  # subareas
    areas: NameTable = field(default_factory=dict)
    quests: NameTable = field(default_factory=dict)
    replies: dict[int, tuple[tuple[str, int], ...]] = field(default_factory=dict)  # NPC -> (text, text ID)
    official: dict[str, int] = field(default_factory=dict)  # any short game text -> text ID
    official_places: frozenset[int] = frozenset()  # those of ``official`` that name a place
    items: NameTable = field(default_factory=dict)
    monsters: NameTable = field(default_factory=dict)
    dungeons: NameTable = field(default_factory=dict)
    quest_titles: NameTable = field(default_factory=dict)  # English and French: some quest blocks are in French

    def finished(self, said: str) -> dict[str, Any]:
        """A dungeon or a quest to finish, written by the name only it has."""
        key = normalize(said)
        found = [{"do": code, kind: table[key][0], "untagged": True} for code, kind, table in (("complete", "dungeon", self.dungeons), ("end_quest", "quest", self.quests))
                 if len(table.get(key, ())) == 1]
        return found[0] if len(found) == 1 else {}

    def thing(self, said: str) -> dict[str, int]:
        """An item or a monster written by its name; when several IDs share it, the name alone."""
        for kind, table in (("item", self.items), ("monster", self.monsters)):
            for key in (normalize(said), normalize(said).removesuffix("s")):
                if len(table.get(key, ())) == 1:
                    return {kind: table[key][0]}
                if key in table and key in self.official:
                    return {"name": self.official[key]}
        for kind, table in (("item", self.items), ("monster", self.monsters)):
            alike = closest(normalize(said), table)
            if alike and len(table[alike]) == 1:
                return {kind: table[alike][0]}
        return {}

    @cached_property
    def answers(self) -> list[tuple[str, int]]:
        """Every dialogue answer of the game, in alphabetical order."""
        return sorted({answer: text_id for rows in self.replies.values() for answer, text_id in rows}.items())

    def only_answer(self, opening: str) -> int:
        """The one answer of the whole game that starts this way, or 0."""
        start = bisect_left(self.answers, (opening, 0))
        fits = [text_id for answer, text_id in self.answers[start:start + 2] if answer.startswith(opening)]
        return fits[0] if len(fits) == 1 else 0


_PLACE_FR = re.compile(
    r"^(?:vers )?(?:la |le |les |l')?(?:tours?|tavernes?|ateliers?|temples?|hotels?|quais?|palais|salles?|passages?|portails?|entrees?"
    r"|sorties?|avant-poste|avant poste|galeries?|epicerie|maison|bases?|puits|sanctuaires?|banque|milice|medecin|brasserie|auberge|bibliotheque"
    r"|chapiteau|pyramide|quartiers?|ascenseurs?|monde|dimensions?|village|cale|tunnel|cirque|horologium|laboratoire|hall|prison"
    r"|arene|foire|campement|atoll|ile|profondeurs|boutiques?|fabricant|malle|songes|zaap|os|aquadome|grotte|taniere|antre|repaire"
    r"|bateau|sous marin|sous-marin|barque|peniche|kart|station|toorbz|plate-forme|plate forme|brakdad)\b")


def is_place(french: str) -> bool:
    """A dialogue line may start the same way ("Go to"): only a common noun of place counts."""
    return bool(_PLACE_FR.match(normalize(french)))


def build_official(names: dict[str, str], french: dict[str, str]) -> dict[str, int]:
    """Every short game text -> its ID, when the game always translates it the same way.

    "Tower of Orders" has several IDs: the most usual French text wins, and only
    if it stands for more than half of them.
    """
    found: dict[str, dict[str, list[int]]] = defaultdict(lambda: defaultdict(list))
    for text_id, text in names.items():
        if 4 <= len(text) <= MAX_OFFICIAL and french.get(text_id):
            found[normalize(text)][_ARTICLE_FR.sub("", normalize(french[text_id]))].append(int(text_id))
    out = {}
    for key, versions in found.items():
        best = max(versions.values(), key=lambda ids: (len(ids), -min(ids)))
        if key and 2 * len(best) > sum(map(len, versions.values())):
            out[key] = min(best, key=lambda number: (len(french[str(number)]), number))
    return out


def build_replies(npc_rows: dict[int, dict[str, Any]], names: dict[str, str]
                  ) -> dict[int, tuple[tuple[str, int], ...]]:
    """Dialogue answers each NPC offers. One word answers ("Yes.") are too common to prove a match."""
    table = {}
    for npc_id, row in npc_rows.items():
        found = set()
        for reply in array_rows(row.get("dialogReplies")):
            values = array_rows(reply.get("values")) if isinstance(reply, dict) else ()
            text = normalize(names.get(str(values[1]), "")) if len(values) > 1 else ""
            if len(text) >= 5:
                found.add((text, int(values[1])))
        if found:
            table[int(npc_id)] = tuple(sorted(found, key=lambda row: (-len(row[0]), row)))
    return table


def load(game_dir: Path = GAME_DIR) -> GameNames:
    pins = _pins()
    names = json.loads(_verified(game_dir / LANGUAGE, pins[LANGUAGE]))["entries"]
    french = json.loads((game_dir / FRENCH).read_text(encoding="utf-8"))["entries"]
    rows = {}
    for name in ("npcs", "subareas", "areas", "quests", "items", "monsters", "dungeons"):
        payload = json.loads(_verified(game_dir / f"{name}.json", pins[f"{name}.json"]))
        rows[name] = rows_by_id(payload) or keyed_rows(payload)
    official = build_official(names, french)
    return GameNames(build_table(rows["npcs"], names), build_table(rows["subareas"], names),
                     build_table(rows["areas"], names), build_table(rows["quests"], names), build_replies(rows["npcs"], names),
                     official, frozenset(number for number in official.values() if is_place(french[str(number)])),
                     build_table(rows["items"], names), build_table(rows["monsters"], names), build_table(rows["dungeons"], names),
                     _merged(build_table(rows["quests"], names), build_table(rows["quests"], french), RENAMED_QUESTS))


_CLOSE, _APART, _MAX_LENGTH_GAP = 0.84, 0.08, 12  # how alike two spellings are, and how much better than the next one


def closest(said: str, known: Iterable[str]) -> str:
    """The one game text the source misspells ("Erazel" for "Erazal"), or nothing when two could fit."""
    return _closest(said, frozenset(text for text in known if abs(len(text) - len(said)) <= _MAX_LENGTH_GAP))


@lru_cache(maxsize=None)
def _closest(said: str, known: frozenset[str]) -> str:
    first, second = ("", 0.0), 0.0
    matcher = difflib.SequenceMatcher(None, "", said, autojunk=False)
    for text in sorted(known):
        matcher.set_seq1(text)
        if matcher.real_quick_ratio() < _CLOSE - _APART or matcher.quick_ratio() < _CLOSE - _APART:
            continue
        ratio = matcher.ratio()
        if ratio > first[1]:
            first, second = (text, ratio), first[1]
        elif ratio > second:
            second = ratio
    return first[0] if first[1] >= _CLOSE and first[1] - second >= _APART else ""


def npc_ids(highlights: list[str], table: NameTable) -> list[int]:
    found: set[int] = set()
    for text in highlights:
        found.update(table.get(normalize(text), ()))
    return sorted(found)


def download(game_dir: Path = GAME_DIR) -> int:
    lock = json.loads(LOCK.read_text(encoding="utf-8"))
    pin = _pins()[LANGUAGE]
    url = f"https://github.com/{lock['source_repo']}/releases/download/{lock['tag']}/{pin['asset']}"
    request = urllib.request.Request(url, headers={"User-Agent": "DofusAtlasGuideTools/1.0"})
    with urllib.request.urlopen(request, timeout=120) as stream:  # noqa: S310 - fixed https host
        raw = stream.read(int(str(pin["size"])) + 1)
    if hashlib.sha256(raw).hexdigest() != pin["sha256"]:
        print(f"{url}: sha256 differs from the pin", file=sys.stderr)
        return 2
    target = game_dir / LANGUAGE
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(raw)
    print(f"wrote {target}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--download", action="store_true", help="fetch the pinned English names")
    parser.add_argument("--game-dir", type=Path, default=GAME_DIR)
    args = parser.parse_args(argv)
    if args.download:
        return download(args.game_dir)
    try:
        table = load(args.game_dir)
    except NpcNamesError as error:
        print(error, file=sys.stderr)
        return 2
    print(json.dumps({"names": len(table), "shared_names": sum(len(v) > 1 for v in table.values())}))
    return 0


if __name__ == "__main__":
    sys.exit(main())

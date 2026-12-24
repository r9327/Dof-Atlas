"""Game NPC names (English, pinned) -> NPC IDs, to read Ganymede's highlighted names.

Ganymede has no NPC tag: it writes NPC names highlighted in yellow. A
highlighted text that equals a game NPC name exactly (after the same
normalization on both sides) names that NPC. Only the IDs are kept; neither
the source text nor the game name is written out. ``--download`` fetches the
pinned English language file of the release the quest lock already pins.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import unicodedata
import urllib.request
from collections import defaultdict
from dataclasses import dataclass, field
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
            **{name: quest["assets"][name] for name in ("npcs.json", "subareas.json", "areas.json", "quests.json")}}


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
    for name in ("npcs", "subareas", "areas", "quests"):
        payload = json.loads(_verified(game_dir / f"{name}.json", pins[f"{name}.json"]))
        rows[name] = rows_by_id(payload) or keyed_rows(payload)
    official = build_official(names, french)
    return GameNames(build_table(rows["npcs"], names), build_table(rows["subareas"], names),
                     build_table(rows["areas"], names), build_table(rows["quests"], names), build_replies(rows["npcs"], names),
                     official, frozenset(number for number in official.values() if is_place(french[str(number)])))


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

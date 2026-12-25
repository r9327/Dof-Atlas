"""French names and facts of the pinned game data, by ID."""
from __future__ import annotations

import json
from collections import Counter, defaultdict
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path
from typing import Any

from app.core.doduda_rows import array_rows, keyed_rows, rows_by_id
from tools.ganymede_guides.npc_names import GAME_DIR
from app.modules.encyclopedia.services.guide_atlas_worlds import WORLDS
from tools.guide_atlas import travel, zaaps

ROOT = Path(__file__).resolve().parents[2]
GUIDES = ROOT / "data/encyclopedia/guides"
KEPT = frozenset({2, 17})  # quest objectives "show" and "make": the object stays with the player
MOST = 0.8  # share of its zones that makes an area belong to one world
TABLES = ("items", "item_types", "monsters", "npcs", "quests", "quest_objectives", "subareas", "areas",
          "dungeons", "achievements", "jobs", "recipes", "maps_information")
SOUL_STONE_TYPES = frozenset({83, 85})
TWELVE = 1  # maps_information.worldMap of the World of the Twelve
WORN = 23  # item_types.id of the Dofus: a character wears one of each
QUEST_CATEGORY = 3  # item_types.categoryId of quest objects
# Objects the source still names by an ID the game data no longer has: the source says which one it is.
RETIRED_ITEMS = {7807: "Dragodinde Amande sauvage", 7809: "Dragodinde Rousse sauvage", 7864: "Dragodinde Dorée sauvage",
                 7811: "Dragodinde Rousse", 7817: "Dragodinde Dorée", 7819: "Dragodinde Amande", 16863: "Nékinéko"}


class FactsError(RuntimeError):
    """The pinned game data is missing."""


@dataclass
class Facts:
    tables: dict[str, dict[int, dict[str, Any]]]
    texts: dict[str, str]
    quests: dict[int, dict[str, Any]]  # unified base: requires, objectives

    def text(self, text_id: int) -> str:
        return " ".join(self.texts.get(str(text_id), "").split())

    def boards(self, fact: dict[str, Any]) -> bool:
        """A boat of the game, called by its name."""
        return fact["do"] == "named" and self.text(fact["name"]).startswith(("Bateau", "Barque", "Péniche"))

    def name(self, table: str, entity: int) -> str:
        row = self.tables[table].get(entity)
        return self.text(row["nameId"]) if row else RETIRED_ITEMS.get(entity, "") if table == "items" else ""

    def common_name(self, table: str, ids: list[int]) -> str:
        """The name shared by every ID, or nothing."""
        names = {self.name(table, entity) for entity in ids}
        return names.pop() if len(names) == 1 else ""

    def monsters_named(self, name: str) -> list[int]:
        """Monsters of that exact name, whatever its capitals."""
        return self._monster_names.get(name.casefold(), [])

    def npc_replies(self, npc: int) -> list[int]:
        """Text IDs of every answer the game lets you give to this NPC."""
        rows = (self.tables["npcs"].get(npc) or {}).get("dialogReplies", {}).get("Array", ())
        return [text for row in rows for text in row["values"]["Array"]]

    @cached_property
    def _monster_names(self) -> dict[str, list[int]]:
        found: dict[str, list[int]] = defaultdict(list)
        for monster in self.tables["monsters"]:
            found[self.name("monsters", monster).casefold()].append(monster)
        return found

    def is_boss(self, monster: int) -> bool:
        """A monster some dungeon lists as its boss: the monster table does not say it."""
        return monster in self._bosses

    @cached_property
    def _bosses(self) -> frozenset[int]:
        return frozenset(int(boss) for row in self.tables["dungeons"].values() for boss in array_rows(row.get("bosses")))

    @cached_property
    def outside(self) -> frozenset[tuple[int, int]]:
        """Positions of the World of the Twelve that have a map: /travel reaches them."""
        return self.world_maps[TWELVE]

    @cached_property
    def world_maps(self) -> dict[int, frozenset[tuple[int, int]]]:
        """Map number of a world -> its positions; a room without a world map counts nowhere."""
        found: dict[int, set[tuple[int, int]]] = defaultdict(set)
        for row in self.tables["maps_information"].values():
            if int(row.get("worldMap") or 0) > 0:
                found[int(row["worldMap"])].add((int(row["posX"]), int(row["posY"])))
        return {number: frozenset(places) for number, places in found.items()}

    @cached_property
    def known_places(self) -> frozenset[tuple[int, int]]:
        """Every position of the game, rooms included."""
        return frozenset((int(row["posX"]), int(row["posY"])) for row in self.tables["maps_information"].values())

    def places(self, world: str) -> frozenset[tuple[int, int]]:
        """Positions of a world that have a map."""
        return self.world_maps.get(WORLDS[world].number, frozenset())

    def worlds_at(self, place: tuple[int, int] | None) -> list[str]:
        """Worlds that have a map there."""
        return [key for key, world in WORLDS.items() if place in self.world_maps.get(world.number, ())]

    @cached_property
    def _zone_worlds(self) -> dict[int, str]:
        """Subarea -> the world most of its maps are in; rooms without a world map do not count."""
        keys = {world.number: key for key, world in WORLDS.items()}
        maps: dict[int, Counter[str]] = defaultdict(Counter)
        for row in self.tables["maps_information"].values():
            if int(row.get("worldMap") or 0) in keys:
                maps[int(row.get("subAreaId") or 0)][keys[int(row["worldMap"])]] += 1
        return {zone: count.most_common(1)[0][0] for zone, count in maps.items()}

    @cached_property
    def zones(self) -> dict[str, str]:
        """Name of a zone -> its world, when every zone of that name is in the same one."""
        found: dict[str, set[str]] = defaultdict(set)
        for zone, world in self._zone_worlds.items():
            row = self.tables["subareas"].get(zone) or {}
            found[self.name("subareas", zone).casefold()].add(world)
            found[self.name("areas", int(row.get("areaId") or 0)).casefold()].add(world)
        return {name: worlds.pop() for name, worlds in found.items() if name and len(worlds) == 1}

    def zones_at(self, place: tuple[int, int]) -> frozenset[tuple[str, str]]:
        """(world, name of its zone) of every map drawn at a position."""
        return self._zones_at.get(place, frozenset())

    @cached_property
    def _zones_at(self) -> dict[tuple[int, int], frozenset[tuple[str, str]]]:
        found: dict[tuple[int, int], set[tuple[str, str]]] = defaultdict(set)
        for row in self.tables["maps_information"].values():
            world, zone = self._world_keys.get(int(row.get("worldMap") or 0)), self.name("subareas", int(row.get("subAreaId") or 0))
            if world and zone:
                found[int(row["posX"]), int(row["posY"])].add((world, zone))
        return {place: frozenset(zones) for place, zones in found.items()}

    def world_of_map(self, number: int | None) -> str:
        """The world a map is drawn in; nothing for a room, which no world map shows."""
        row = self.tables["maps_information"].get(number or 0) or {}
        return self._world_keys.get(int(row.get("worldMap") or 0), "")

    @cached_property
    def _world_keys(self) -> dict[int, str]:
        return {world.number: key for key, world in WORLDS.items()}

    def spot(self, row: dict[str, Any]) -> tuple[tuple[int, int], str] | None:
        """Position and world of an objective or a quest start; a room is in the world of its zone."""
        fact = self.tables["maps_information"].get(int(row.get("map") or 0))
        if fact is None:
            return None
        world = self.world_of_map(row["map"]) or self._zone_worlds.get(int(fact.get("subAreaId") or 0), "")
        return (int(fact["posX"]), int(fact["posY"])), world

    def quest_spots(self, quest: int) -> list[tuple[tuple[int, int], str]]:
        """Every place the game gives for a quest: where it starts, where its objectives are."""
        row = self.quests.get(quest) or {}
        return [spot for part in (*row.get("start", ()), *row.get("objectives", ())) if (spot := self.spot(part))]

    @cached_property
    def npc_worlds(self) -> dict[str, dict[tuple[int, int], set[str]]]:
        """NPC name -> position -> worlds, from the exact maps of the quests; rooms are left out."""
        found: dict[str, dict[tuple[int, int], set[str]]] = defaultdict(lambda: defaultdict(set))
        for quest in self.quests.values():
            for part in (*quest.get("start", ()), *quest.get("objectives", ())):
                if part.get("npc") and self.world_of_map(part.get("map")):
                    place, world = self.spot(part) or ((0, 0), "")
                    found[self.name("npcs", part["npc"])][place].add(world)
        return found

    @cached_property
    def npc_spots(self) -> dict[str, set[tuple[int, int]]]:
        """NPC name -> every position the quests give, rooms included: a house keeps the position of its door."""
        found: dict[str, set[tuple[int, int]]] = defaultdict(set)
        for part in (part for quest in self.quests.values() for part in (*quest.get("start", ()), *quest.get("objectives", ()))):
            if part.get("npc") and (spot := self.spot(part)) and spot[0] != (0, 0):
                found[self.name("npcs", part["npc"])].add(spot[0])
        return found

    def worlds_of(self, fact: dict[str, Any]) -> set[str]:
        """Worlds of the zones a source fact names."""
        zones = {int(zone) for zone in fact.get("subareas", ())}
        worlds = {self._zone_worlds[zone] for zone in zones if zone in self._zone_worlds}
        for area in map(int, fact.get("areas", ())):
            count = Counter(self._zone_worlds[zone] for zone, row in self.tables["subareas"].items()
                            if int(row.get("areaId") or 0) == area and zone in self._zone_worlds)
            most = count.most_common(1)
            # "in Incarnam": its one celestial temple does not make the area uncertain.
            worlds |= {most[0][0]} if most and most[0][1] >= MOST * count.total() else set(count)
        return worlds

    @cached_property
    def zaaps(self) -> dict[tuple[Any, ...], tuple[int, int]]:
        """Named zaap or zaapi -> its position."""
        guides = [json.loads(path.read_text(encoding="utf-8")) for path in sorted((GUIDES / "ganymede_extracted").glob("[0-9]*.json"))]
        beside, every = zaaps.written_beside([slot.fact for slot in travel.slots_of(step)] for guide in guides for step in guide["steps"])
        return zaaps.places(beside, every, travel.learn_zaaps(iter(guides)), self)

    @cached_property
    def quest_names(self) -> frozenset[str]:
        return frozenset(self.name("quests", quest).casefold() for quest in self.tables["quests"]) - {""}

    def item_type(self, item: int) -> int:
        return int((self.tables["items"].get(item) or {}).get("typeId") or 0)

    def is_quest_item(self, item: int) -> bool:
        kind = self.tables["item_types"].get(self.item_type(item)) or {}
        return int(kind.get("categoryId") or 0) == QUEST_CATEGORY

    def monster_levels(self, monster: int) -> tuple[int, int] | None:
        grades = array_rows((self.tables["monsters"].get(monster) or {}).get("grades"))
        levels = [int(grade["level"]) for grade in grades if grade.get("level")]
        return (min(levels), max(levels)) if levels else None

    def monster_zones(self, monster: int) -> list[int]:
        row = self.tables["monsters"].get(monster) or {}
        favourite = int(row.get("favoriteSubareaId") or 0)
        zones = [int(zone) for zone in array_rows(row.get("subareas"))]
        return [favourite] if favourite in zones else zones

    @cached_property
    def recipe_of(self) -> dict[int, tuple[int, int]]:
        """Item -> (job, level of the item)."""
        found = {}
        for item, row in self.tables["recipes"].items():
            result = int(row.get("resultId") or item)
            found[result] = (int(row.get("jobId") or 0), int(row.get("resultLevel") or 0))
        return found

    @cached_property
    def objectives(self) -> dict[int, dict[str, Any]]:
        return {row["id"]: {**row, "quest": quest["id"]} for quest in self.quests.values()
                for row in quest.get("objectives", ())}

    def monsters_of_family(self, family: str) -> list[int]:
        """Monsters of two words whose last one is that family: "Malo Crâne", "Jude Crâne"."""
        return sorted(ids[0] for name, ids in self._monster_names.items() if name.split(" ")[1:] == [family.casefold()])

    def objective_text(self, objective: int) -> str:
        """The game's own sentence of a free objective (type 0)."""
        row = self.tables["quest_objectives"].get(objective) or {}
        return self.text((row.get("parameters") or {}).get("parameter0", 0)) if row.get("typeId") == 0 else ""

    @cached_property
    def _quest_ids(self) -> dict[str, list[int]]:
        found: dict[str, list[int]] = defaultdict(list)
        for quest in self.tables["quests"]:
            found[self.name("quests", quest).casefold()].append(quest)
        return found

    def quests_named(self, name: str) -> list[int]:
        return self._quest_ids.get(name.casefold(), []) if name else []

    @cached_property
    def quest_item_needs(self) -> dict[int, dict[int, int]]:
        """Quest -> item -> how many it takes: what is made or shown is the very thing that is given."""
        given: dict[tuple[int, int], int] = defaultdict(int)
        once: dict[tuple[int, int], int] = defaultdict(int)
        for row in self.objectives.values():
            if row.get("item") and row.get("quantity"):
                key, quantity = (row["quest"], row["item"]), int(row["quantity"])
                if row["type"] in KEPT:
                    once[key] = max(once[key], quantity)
                else:
                    given[key] += quantity
        found: dict[int, dict[int, int]] = defaultdict(dict)
        for quest, item in {**given, **once}:
            found[quest][item] = max(given[quest, item], once[quest, item])
        return found


def _rows(path: Path) -> dict[int, dict[str, Any]]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    return {int(key): row for key, row in (rows_by_id(payload) or keyed_rows(payload)).items()}


def load(game_dir: Path = GAME_DIR, guides: Path = GUIDES) -> Facts:
    try:
        tables = {name: _rows(game_dir / f"{name}.json") for name in TABLES}
        texts = json.loads((game_dir / "languages/fr.json").read_text(encoding="utf-8"))["entries"]
    except OSError as exc:
        raise FactsError(f"game data missing ({exc}); see docs/donnees.md") from exc
    quests = {}
    for path in sorted((guides / "unified").glob("quests_*.json")):
        payload = json.loads(path.read_text(encoding="utf-8"))
        rows = next(value for value in payload.values() if isinstance(value, list))
        quests.update({int(row["id"]): row for row in rows})
    return Facts(tables, texts, quests)

"""French names and facts of the pinned game data, by ID."""
from __future__ import annotations

import json
from collections import defaultdict
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path
from typing import Any

from app.core.doduda_rows import array_rows, keyed_rows, rows_by_id
from tools.ganymede_guides.npc_names import GAME_DIR
from tools.guide_atlas import travel

ROOT = Path(__file__).resolve().parents[2]
GUIDES = ROOT / "data/encyclopedia/guides"
TABLES = ("items", "item_types", "monsters", "npcs", "quests", "quest_objectives", "subareas", "areas",
          "dungeons", "achievements", "jobs", "recipes", "maps_information")
SOUL_STONE_TYPES = frozenset({83, 85})
TWELVE = 1  # maps_information.worldMap of the World of the Twelve
QUEST_CATEGORY = 3  # item_types.categoryId of quest objects


class FactsError(RuntimeError):
    """The pinned game data is missing."""


@dataclass
class Facts:
    tables: dict[str, dict[int, dict[str, Any]]]
    texts: dict[str, str]
    quests: dict[int, dict[str, Any]]  # unified base: requires, objectives

    def text(self, text_id: int) -> str:
        return " ".join(self.texts.get(str(text_id), "").split())

    def name(self, table: str, entity: int) -> str:
        row = self.tables[table].get(entity)
        return self.text(row["nameId"]) if row else ""

    def common_name(self, table: str, ids: list[int]) -> str:
        """The name shared by every ID, or nothing."""
        names = {self.name(table, entity) for entity in ids}
        return names.pop() if len(names) == 1 else ""

    def is_boss(self, monster: int) -> bool:
        """A monster some dungeon lists as its boss: the monster table does not say it."""
        return monster in self._bosses

    @cached_property
    def _bosses(self) -> frozenset[int]:
        return frozenset(int(boss) for row in self.tables["dungeons"].values() for boss in array_rows(row.get("bosses")))

    @cached_property
    def outside(self) -> frozenset[tuple[int, int]]:
        """Positions of the World of the Twelve that have a map: /travel reaches them."""
        return frozenset((int(row["posX"]), int(row["posY"])) for row in self.tables["maps_information"].values()
                         if row.get("worldMap") == TWELVE)

    @cached_property
    def zaaps(self) -> dict[tuple[Any, ...], tuple[int, int]]:
        paths = sorted((GUIDES / "ganymede_extracted").glob("[0-9]*.json"))
        return travel.learn_zaaps(json.loads(path.read_text(encoding="utf-8")) for path in paths)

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

    def objective_text(self, objective: int) -> str:
        """The game's own sentence of a free objective (type 0)."""
        row = self.tables["quest_objectives"].get(objective) or {}
        return self.text((row.get("parameters") or {}).get("parameter0", 0)) if row.get("typeId") == 0 else ""

    @cached_property
    def quest_item_needs(self) -> dict[int, dict[int, int]]:
        """Quest -> item -> quantity its objectives ask."""
        found: dict[int, dict[int, int]] = defaultdict(dict)
        for row in self.objectives.values():
            if row.get("item") and row.get("quantity"):
                needs = found[row["quest"]]
                needs[row["item"]] = needs.get(row["item"], 0) + int(row["quantity"])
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

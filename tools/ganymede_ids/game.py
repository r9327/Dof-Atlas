"""Pinned Doduda game data, verified against the repository locks and indexed.

Only identifiers and numeric facts are kept: no game text is read here.
"""
from __future__ import annotations

import hashlib
import json
from collections import defaultdict
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from app.core.doduda_rows import array_rows, keyed_rows, rows_by_id

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_SOURCE = ROOT / "data/cache/dofus_maps/raw/doduda_cli"
LOCKS = (ROOT / "scripts/windows/quest_assets_lock.json",
         ROOT / "scripts/windows/craft_assets_lock.json")
FILES = ("quests", "quest_steps", "quest_objectives", "maps_information", "subareas",
         "areas", "npcs", "monsters", "dungeons", "items", "recipes")

# Objective type -> (role of each parameter). Read from the game's own type names.
OBJECTIVE_PARAMS: dict[int, tuple[str, ...]] = {
    1: ("npc",), 9: ("npc",), 10: ("npc",),
    2: ("npc", "item", "quantity"), 3: ("npc", "item", "quantity"),
    12: ("npc", "monster", "quantity"),
    6: ("monster", "quantity"), 14: ("monster", "quantity"),
    16: ("monster", "quantity", "map"),
    17: ("item", "quantity"),
    5: ("subarea",),
}


class GameDataError(RuntimeError):
    """The pinned game data is missing or differs from the repository locks."""


@dataclass(frozen=True)
class MapFact:
    x: int
    y: int
    super_area: int
    world_map: int | None  # None for maps outside any world map (interiors)
    subarea: int

    @property
    def world_key(self) -> str:
        return f"{self.super_area}:{'' if self.world_map is None else self.world_map}"


@dataclass(frozen=True)
class Objective:
    id: int
    quest: int
    step: int
    type: int
    map: int | None
    params: Mapping[str, int]


@dataclass
class GameData:
    release: str
    file_sha256: dict[str, str]
    quests: dict[int, tuple[tuple[int, int], ...]] = field(default_factory=dict)
    quest_steps: dict[int, tuple[int, ...]] = field(default_factory=dict)
    objectives: dict[int, Objective] = field(default_factory=dict)
    maps: dict[int, MapFact] = field(default_factory=dict)
    npcs: frozenset[int] = frozenset()
    monsters: dict[int, tuple[int, ...]] = field(default_factory=dict)
    dungeons: dict[int, dict[str, Any]] = field(default_factory=dict)
    items: dict[int, tuple[int, ...]] = field(default_factory=dict)
    recipes: dict[int, tuple[int, ...]] = field(default_factory=dict)
    coords: dict[tuple[str, int, int], tuple[int, ...]] = field(default_factory=dict)
    step_objectives: dict[int, tuple[int, ...]] = field(default_factory=dict)
    zaap_maps: frozenset[int] = frozenset()

    def quest_objectives(self, quest_id: int) -> list[Objective]:
        return [self.objectives[o] for step in self.quest_steps.get(quest_id, ())
                for o in self.step_objectives.get(step, ()) if o in self.objectives]


def _ids(value: object) -> tuple[int, ...]:
    return tuple(int(v) for v in array_rows(value) if isinstance(v, int))


def _locked_files() -> tuple[str, dict[str, dict[str, Any]]]:
    tags, assets = set(), {}
    for lock in LOCKS:
        payload = json.loads(lock.read_text(encoding="utf-8"))
        tags.add(f"{payload['source_repo']}@{payload['tag']}")
        assets.update(payload["assets"])
    if len(tags) != 1:
        raise GameDataError(f"locks disagree on the release: {sorted(tags)}")
    return tags.pop(), assets


def read_verified(source: Path, names: Sequence[str] = FILES
                  ) -> tuple[str, dict[str, Any], dict[str, str]]:
    """Read the pinned files, refusing any whose bytes differ from the lock."""
    release, assets = _locked_files()
    payloads, digests = {}, {}
    for name in names:
        entry = assets.get(f"{name}.json")
        path = source / f"{name}.json"
        if entry is None:
            raise GameDataError(f"{name}.json is not pinned by the repository locks")
        if not path.is_file():
            raise GameDataError(f"{path} is missing: run scripts.windows.quest_assets "
                                "--download and scripts.windows.craft_seed --download")
        raw = path.read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        if digest != entry["sha256"]:
            raise GameDataError(f"{name}.json differs from its pinned sha256")
        payloads[name], digests[name] = json.loads(raw), digest
    return release, payloads, digests


def build(release: str, rows: Mapping[str, Mapping[int, Mapping[str, Any]]],
          digests: Mapping[str, str] | None = None) -> GameData:
    """Index decoded rows (one mapping of id -> row per source file)."""
    data = GameData(release=release, file_sha256=dict(digests or {}))
    area_super = {i: int(r.get("superAreaId", -1)) for i, r in rows["areas"].items()}
    sub_area = {i: int(r.get("areaId", -1)) for i, r in rows["subareas"].items()}
    for mid, r in rows["maps_information"].items():
        world = int(r.get("worldMap", -1))
        sub = int(r.get("subAreaId", -1))
        data.maps[mid] = MapFact(int(r["posX"]), int(r["posY"]),
                                 area_super.get(sub_area.get(sub, -1), -1),
                                 None if world == -1 else world, sub)
    coords: dict[tuple[str, int, int], list[int]] = defaultdict(list)
    for mid in sorted(data.maps):
        fact = data.maps[mid]
        coords[(fact.world_key, fact.x, fact.y)].append(mid)
    data.coords = {k: tuple(v) for k, v in coords.items()}
    for qid, r in rows["quests"].items():
        data.quests[qid] = tuple((int(p["mapId"]), int(p["npcId"]))
                                 for p in array_rows(r.get("startPosition")))
        data.quest_steps[qid] = _ids(r.get("stepIds"))
    step_quest = {sid: int(r["questId"]) for sid, r in rows["quest_steps"].items()}
    data.step_objectives = {sid: _ids(r.get("objectiveIds"))
                             for sid, r in rows["quest_steps"].items()}
    for oid, r in rows["quest_objectives"].items():
        type_id, raw = int(r["typeId"]), r.get("parameters") or {}
        roles = OBJECTIVE_PARAMS.get(type_id, ())
        params = {role: int(raw.get(f"parameter{n}", 0)) for n, role in enumerate(roles)}
        step = int(r["stepId"])
        data.objectives[oid] = Objective(oid, step_quest.get(step, -1), step, type_id,
                                         int(r.get("mapId") or 0) or None, params)
    data.npcs = frozenset(rows["npcs"])
    data.zaap_maps = frozenset(int(r["associatedZaapMapId"]) for r in rows["subareas"].values()
                               if int(r.get("associatedZaapMapId") or 0) > 0)
    monster_subs: dict[int, set[int]] = defaultdict(set)
    for sid, r in rows["subareas"].items():
        for mid in _ids(r.get("monsters")):
            monster_subs[mid].add(sid)
    for mid, r in rows["monsters"].items():
        monster_subs[mid].update(_ids(r.get("subareas")))
        data.monsters[mid] = tuple(sorted(monster_subs[mid]))
    for did, r in rows["dungeons"].items():
        data.dungeons[did] = {"entrance_map": int(r.get("entranceMapId") or 0) or None,
                              "exit_map": int(r.get("exitMapId") or 0) or None,
                              "maps": list(_ids(r.get("mapIds")))}
    data.items = {iid: tuple(sorted(set(_ids(r.get("dropMonsterIds")))))
                  for iid, r in rows["items"].items()}
    recipes: dict[int, set[int]] = defaultdict(set)
    for r in rows["recipes"].values():
        recipes[int(r["resultId"])].add(int(r.get("jobId", 0)))
    data.recipes = {k: tuple(sorted(v)) for k, v in recipes.items()}
    return data


def load(source: Path = DEFAULT_SOURCE,
         reader: Callable[[Path], tuple[str, dict[str, Any], dict[str, str]]] = read_verified,
         ) -> GameData:
    release, payloads, digests = reader(source)
    rows = {name: rows_by_id(payloads[name]) or keyed_rows(payloads[name]) for name in FILES}
    empty = [name for name, found in rows.items() if not found]
    if empty:
        raise GameDataError(f"no rows decoded from: {', '.join(empty)}")
    return build(release, rows, digests)

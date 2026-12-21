"""Pinned Doduda game data: download, hash check and the indexes the resolver reads.

Only facts exported from the game client by Doduda (``dofusdude/dofus3-main``
release JSON) are read. Every file must match the sha256 recorded in the pin;
a different release is refused instead of being resolved silently.
"""
from __future__ import annotations

from typing import Any

import hashlib
import json
import unicodedata
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from urllib.request import Request, urlopen

from app.core.doduda_rows import array_rows, rows_by_id

RELEASE_URL = "https://github.com/dofusdude/dofus3-main/releases/download/{tag}/{name}"
FILES = ("quests.json", "quest_steps.json", "quest_objectives.json", "npcs.json",
         "maps_information.json", "subareas.json", "areas.json", "superareas.json",
         "monsters.json", "items.json", "dungeons.json", "fr.json")
# Objective typeId -> parameter positions (quest_objective_types.json labels:
# 1 "Aller voir #1", 2 "Montrer à #1 : #3 #2", 3 "Ramener à #1 : x#3 #2",
# 4 "Découvrir la carte : #1", 6/14 "Vaincre x#2 #1", 9 "Retourner voir #1",
# 12 "Rapporter #3 âme de #2 à #1", 16 "... sur la carte #3", 17 "Fabriquer #2 #1").
OBJECTIVE_PARAMS: dict[int, dict[str, int]] = {
    1: {"npc": 0}, 2: {"npc": 0, "item": 1, "quantity": 2},
    3: {"npc": 0, "item": 1, "quantity": 2}, 4: {"map": 0},
    6: {"monster": 0, "quantity": 1}, 9: {"npc": 0},
    12: {"npc": 0, "monster": 1, "quantity": 2}, 14: {"monster": 0, "quantity": 1},
    16: {"monster": 0, "quantity": 1, "map": 2}, 17: {"item": 0, "quantity": 1},
}


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def load_pin(path: Path) -> dict[str, Any]:
    pin = json.loads(path.read_text(encoding="utf-8"))
    files = pin.get("files")
    if not isinstance(files, dict) or set(files) != set(FILES) or not pin.get("release"):
        raise ValueError(f"invalid game-data pin {path}: needs release and sha256 for {FILES}")
    return pin


def verify(directory: Path, pin: dict[str, Any]) -> None:
    """Refuse any missing file or any byte that differs from the pinned release."""
    for name, expected in pin["files"].items():
        path = directory / name
        if not path.is_file():
            raise ValueError(f"game data file missing: {path} (run the fetch command)")
        if sha256_file(path) != expected:
            raise ValueError(f"{path} differs from pinned release {pin['release']}")


def fetch(directory: Path, pin: dict[str, Any], *, timeout: float = 120.0) -> list[str]:
    """Download the pinned release files that are missing or differ; return their names."""
    directory.mkdir(parents=True, exist_ok=True)
    fetched = []
    for name, expected in pin["files"].items():
        path = directory / name
        if path.is_file() and sha256_file(path) == expected:
            continue
        url = RELEASE_URL.format(tag=pin["release"], name=name)
        request = Request(url, headers={"User-Agent": "dof-atlas-ganymede-ids"})
        partial = path.with_suffix(".part")
        with urlopen(request, timeout=timeout) as response, partial.open("wb") as out:  # noqa: S310 - pinned https URL
            while block := response.read(1 << 20):
                out.write(block)
        if sha256_file(partial) != expected:
            partial.unlink()
            raise ValueError(f"{url} does not match the pinned sha256")
        partial.replace(path)
        fetched.append(name)
    return fetched


def normalize_name(text: str) -> str:
    """Exact comparison key: accents, case and spacing only; never fuzzy."""
    stripped = "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))
    return " ".join(stripped.casefold().replace("-", " ").split())


def _params(row: dict[str, Any]) -> list[int]:
    raw = row.get("parameters")
    values = [raw.get(f"parameter{i}") for i in range(5)] if isinstance(raw, dict) else []
    return [v if type(v) is int else 0 for v in values] + [0] * (5 - len(values))


@dataclass(frozen=True)
class Objective:
    id: int
    quest_id: int
    step_id: int
    type_id: int
    npc: int | None = None
    item: int | None = None
    monster: int | None = None
    quantity: int | None = None
    map: int | None = None
    at_map: int | None = None

    def ids(self) -> set[tuple[str, int]]:
        return {(k, v) for k in ("npc", "item", "monster", "map") if (v := getattr(self, k))}


def objective_from_row(row: dict[str, Any], quest_id: int) -> Objective:
    params, layout = _params(row), OBJECTIVE_PARAMS.get(int(row.get("typeId") or 0), {})
    values = {key: params[pos] or None for key, pos in layout.items()}
    map_id = row.get("mapId")
    at_map = map_id if type(map_id) is int and map_id > 0 else None
    return Objective(id=int(row["id"]), quest_id=quest_id, step_id=int(row.get("stepId") or 0),
                     type_id=int(row.get("typeId") or 0), at_map=at_map, **values)


@dataclass
class GameData:
    release: str
    quest_names: dict[int, str] = field(default_factory=dict)
    quest_steps: dict[int, list[int]] = field(default_factory=dict)
    quest_starts: dict[int, list[tuple[int, int]]] = field(default_factory=dict)
    objectives: dict[int, list[Objective]] = field(default_factory=dict)
    npc_names: dict[int, str] = field(default_factory=dict)
    items: set[int] = field(default_factory=set)
    monsters: set[int] = field(default_factory=set)
    dungeons: dict[int, int] = field(default_factory=dict)
    maps: dict[int, tuple[int, int, int, int]] = field(default_factory=dict)
    subarea_area: dict[int, int] = field(default_factory=dict)
    area_names: dict[int, str] = field(default_factory=dict)
    superarea_worldmaps: dict[str, int] = field(default_factory=dict)
    by_id: dict[tuple[str, int], set[int]] = field(default_factory=lambda: defaultdict(set))

    def quest_objectives(self, quest_id: int) -> list[Objective]:
        return self.objectives.get(quest_id, [])

    def last_step_objectives(self, quest_id: int) -> list[Objective]:
        steps = self.quest_steps.get(quest_id) or []
        return [o for o in self.quest_objectives(quest_id) if steps and o.step_id == steps[-1]]


def _text(entries: dict[str, Any], row: dict[str, Any]) -> str:
    value = entries.get(str(row.get("nameId")))
    return value if isinstance(value, str) else ""


def _rows(directory: Path, name: str) -> dict[int, dict[str, Any]]:
    return rows_by_id(json.loads((directory / name).read_text(encoding="utf-8")))


def load(directory: Path, pin: dict[str, Any]) -> GameData:
    verify(directory, pin)
    entries = json.loads((directory / "fr.json").read_text(encoding="utf-8")).get("entries", {})
    data = GameData(release=str(pin["release"]))
    steps = _rows(directory, "quest_steps.json")
    objectives = _rows(directory, "quest_objectives.json")
    for qid, row in _rows(directory, "quests.json").items():
        data.quest_names[qid] = _text(entries, row)
        data.quest_steps[qid] = [s for s in array_rows(row.get("stepIds")) if type(s) is int]
        data.quest_starts[qid] = [(int(p.get("npcId") or 0), int(p.get("mapId") or 0))
                                  for p in array_rows(row.get("startPosition")) if isinstance(p, dict)]
        rows = [objectives[o] for s in data.quest_steps[qid]
                for o in array_rows(steps.get(s, {}).get("objectiveIds")) if o in objectives]
        data.objectives[qid] = [objective_from_row(r, qid) for r in rows]
        for objective in data.objectives[qid]:
            for key in objective.ids():
                data.by_id[key].add(qid)
    data.npc_names = {i: _text(entries, r) for i, r in _rows(directory, "npcs.json").items()}
    data.items = set(_rows(directory, "items.json"))
    data.monsters = set(_rows(directory, "monsters.json"))
    data.dungeons = {i: int(r.get("entranceMapId") or 0) for i, r in _rows(directory, "dungeons.json").items()}
    data.maps = {i: (int(r["posX"]), int(r["posY"]), int(r.get("worldMap") or 0), int(r.get("subAreaId") or 0))
                 for i, r in _rows(directory, "maps_information.json").items()
                 if type(r.get("posX")) is int and type(r.get("posY")) is int}
    data.subarea_area = {i: int(r.get("areaId", -1)) for i, r in _rows(directory, "subareas.json").items()}
    data.area_names = {i: _text(entries, r) for i, r in _rows(directory, "areas.json").items()}
    data.superarea_worldmaps = {normalize_name(_text(entries, r)): int(r.get("worldmapId") or 0)
                                for r in _rows(directory, "superareas.json").values()
                                if r.get("hasWorldMap")}
    return data

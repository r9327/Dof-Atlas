"""Convert raw Success rows (categories, objectives, rewards, links) to models.

Extracted from ``achievement_provider.py`` (Atlas V4-22) without any behaviour
change. ``AchievementProvider`` inherits this mixin; every method keeps its name.
"""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Mapping
from typing import TYPE_CHECKING, Any

from app.constants import DATA_DIR
from app.core.numbers import optional_int as safe_int
from app.modules.encyclopedia.models.achievement import AchievementCategory, AchievementObjective
from app.modules.encyclopedia.models.entity_ref import EntityRef
from app.modules.encyclopedia.models.reward import Reward
from app.quest_catalog import array_value, localized_name, normalize_text, text_for

if TYPE_CHECKING:
    from pathlib import Path

    from app.quest_source_index import QuestSources

QUEST_CRITERION_RE = re.compile(r"\bQf\s*[=><!]+\s*(\d+)", re.IGNORECASE)
MONSTER_CRITERION_RE = re.compile(r"\bEM\s*[=><!]+\s*(\d+)", re.IGNORECASE)
ACHIEVEMENT_CRITERION_RE = re.compile(r"\bOA\s*[=><!]+\s*(\d+)", re.IGNORECASE)
CRITERION_CODE_RE = re.compile(r"\b([A-Za-z]{1,3})\s*[=><!]+")


class AchievementSourceRowsMixin:
    """Pure row conversion; sources, entries and caches stay on the provider."""

    if TYPE_CHECKING:
        data_dir: Path
        _sources: QuestSources
        _entries: Mapping[str, Any] | None
        _image_indexes: dict[tuple[str, ...], dict[int, str]]

    def _load_categories(
        self,
        rows: Mapping[int, dict[str, Any]],
        entries: Mapping[str, Any],
    ) -> dict[int, AchievementCategory]:
        categories = {}
        for category_id, row in rows.items():
            categories[category_id] = AchievementCategory(
                id=category_id,
                name=text_for(
                    entries,
                    row.get("nameId"),
                    f"Categorie {category_id}",
                ),
                parent_id=safe_int(row.get("parentId"), 0) or 0,
                order=safe_int(row.get("order"), 0) or 0,
                achievement_ids=tuple(
                    int(value)
                    for value in array_value(row.get("achievementIds"))
                    if safe_int(value) is not None
                ),
            )
        return categories

    def _objectives_by_achievement(
        self,
        rows: Mapping[int, dict[str, Any]],
        achievement_rows: Mapping[int, dict[str, Any]],
        entries: Mapping[str, Any],
        quest_names: dict[int, str],
        monster_names: dict[int, str],
        achievement_names: dict[int, str],
    ) -> dict[int, tuple[AchievementObjective, ...]]:
        result: dict[int, list[AchievementObjective]] = defaultdict(list)
        for objective_id, row in rows.items():
            achievement_id = safe_int(row.get("achievementId"))
            if achievement_id is None:
                continue
            criterion = str(row.get("criterion") or "")
            entity_refs = self._objective_entity_refs(
                criterion,
                quest_names,
                monster_names,
                achievement_names,
            )
            result[achievement_id].append(
                AchievementObjective(
                    id=objective_id,
                    achievement_id=achievement_id,
                    text=text_for(
                        entries,
                        row.get("nameId"),
                        f"Objectif {objective_id}",
                    ),
                    criterion=criterion,
                    order=safe_int(row.get("order"), 0) or 0,
                    objective_type=self._objective_type(criterion),
                    required_quantity=1,
                    entity_ref=entity_refs[0] if entity_refs else None,
                    entity_refs=entity_refs,
                )
            )
        ordered: dict[int, tuple[AchievementObjective, ...]] = {}
        for achievement_id, objectives in result.items():
            declared = [
                int(value)
                for value in array_value(
                    achievement_rows.get(achievement_id, {}).get("objectiveIds")
                )
                if safe_int(value) is not None
            ]
            positions = {
                objective_id: position
                for position, objective_id in enumerate(declared)
            }
            ordered[achievement_id] = tuple(
                sorted(
                    objectives,
                    key=lambda objective: (
                        positions.get(objective.id, 999999),
                        objective.order,
                        objective.id,
                    ),
                )
            )
        return ordered

    def _rewards_from_row(
        self,
        reward_id: int,
        row: dict[str, Any],
    ) -> list[Reward]:
        rewards: list[Reward] = []
        experience_ratio = safe_int(row.get("experienceRatio"), 0) or 0
        kamas_ratio = safe_int(row.get("kamasRatio"), 0) or 0
        guild_points = safe_int(row.get("guildPoints"), 0) or 0
        if experience_ratio > 0:
            rewards.append(
                Reward(
                    "xp_ratio",
                    "Expérience",
                    experience_ratio,
                    source_id=reward_id,
                )
            )
        if kamas_ratio > 0:
            rewards.append(
                Reward(
                    "kamas_ratio",
                    "Kamas",
                    kamas_ratio,
                    source_id=reward_id,
                )
            )
        if guild_points > 0:
            rewards.append(
                Reward(
                    "guild_points",
                    "Points de guilde",
                    guild_points,
                    source_id=reward_id,
                )
            )

        item_ids = [safe_int(value) for value in array_value(row.get("itemsReward"))]
        quantities = [
            safe_int(value, 1) or 1
            for value in array_value(row.get("itemsQuantityReward"))
        ]
        item_rows = self._sources.rows(self.data_dir / "items.json")
        entries = self._entries or {}
        for index, item_id in enumerate(
            item_id for item_id in item_ids if item_id is not None
        ):
            item_row = item_rows.get(item_id)
            if not isinstance(item_row, dict):
                continue
            item_name = localized_name(item_row, entries, f"Objet {item_id}")
            if not item_name or normalize_text(item_name) == normalize_text(
                f"Objet {item_id}"
            ):
                continue
            quantity = quantities[index] if index < len(quantities) else 1
            rewards.append(
                Reward(
                    kind="item",
                    name=item_name,
                    quantity=quantity,
                    entity_id=item_id,
                    image_path=self._image_for_icon(
                        safe_int(item_row.get("iconId")),
                        ("items", "resources"),
                    ),
                    source_id=reward_id,
                )
            )

        rewards.extend(
            self._entity_rewards(
                "spell",
                row.get("spellsReward"),
                "spells.json",
                "Sort",
                reward_id,
            )
        )
        rewards.extend(
            self._entity_rewards(
                "title",
                row.get("titlesReward"),
                "titles.json",
                "Titre",
                reward_id,
            )
        )
        rewards.extend(
            self._entity_rewards(
                "emote",
                row.get("emotesReward"),
                "emoticons.json",
                "Emote",
                reward_id,
            )
        )
        rewards.extend(
            self._entity_rewards(
                "ornament",
                row.get("ornamentsReward"),
                "ornaments.json",
                "Ornement",
                reward_id,
            )
        )
        rewards.extend(
            self._entity_rewards(
                "alteration",
                row.get("alterationsReward"),
                "alterations.json",
                "Alteration",
                reward_id,
            )
        )
        return rewards

    def _dungeon_links(
        self,
        dungeon_rows: Mapping[int, dict[str, Any]],
        dungeon_names: dict[int, str],
    ) -> dict[int, tuple[EntityRef, ...]]:
        result: dict[int, list[EntityRef]] = defaultdict(list)
        for dungeon_id, row in dungeon_rows.items():
            for achievement_id in array_value(row.get("achievements")):
                aid = safe_int(achievement_id)
                if aid is None:
                    continue
                result[aid].append(
                    EntityRef(
                        "dungeon",
                        dungeon_id,
                        dungeon_names.get(
                            dungeon_id,
                            f"Donjon {dungeon_id}",
                        ),
                    )
                )
        return {
            achievement_id: tuple(self._unique_refs(refs))
            for achievement_id, refs in result.items()
        }

    def _named_rows(
        self,
        rows: Mapping[int, dict[str, Any]],
        entries: Mapping[str, Any],
        fallback: str,
    ) -> dict[int, str]:
        return {
            row_id: localized_name(row, entries, f"{fallback} {row_id}")
            for row_id, row in rows.items()
        }

    def _entity_rewards(
        self,
        kind: str,
        value: Any,
        filename: str,
        fallback: str,
        source_id: int,
    ) -> list[Reward]:
        rewards = []
        path = self.data_dir / filename
        if not path.is_file():
            return rewards
        rows = self._sources.rows(path)
        entries = self._entries or {}
        for ident in array_value(value):
            entity_id = safe_int(ident)
            if entity_id is None:
                continue
            row = rows.get(entity_id)
            if not isinstance(row, dict):
                continue
            name = localized_name(row, entries, f"{fallback} {entity_id}")
            if not name or normalize_text(name) == normalize_text(
                f"{fallback} {entity_id}"
            ):
                continue
            rewards.append(
                Reward(
                    kind=kind,
                    name=name,
                    quantity=1,
                    entity_id=entity_id,
                    source_id=source_id,
                )
            )
        return rewards

    def _objective_entity_refs(
        self,
        criterion: str,
        quest_names: dict[int, str],
        monster_names: dict[int, str],
        achievement_names: dict[int, str],
    ) -> tuple[EntityRef, ...]:
        matches: list[tuple[int, EntityRef]] = []
        for match in QUEST_CRITERION_RE.finditer(criterion):
            quest_id = safe_int(match.group(1))
            if quest_id is not None and quest_id in quest_names:
                matches.append(
                    (
                        match.start(),
                        EntityRef("quest", quest_id, quest_names[quest_id]),
                    )
                )
        for match in MONSTER_CRITERION_RE.finditer(criterion):
            monster_id = safe_int(match.group(1))
            if monster_id is not None and monster_id in monster_names:
                matches.append(
                    (
                        match.start(),
                        EntityRef("monster", monster_id, monster_names[monster_id]),
                    )
                )
        for match in ACHIEVEMENT_CRITERION_RE.finditer(criterion):
            achievement_id = safe_int(match.group(1))
            if achievement_id is not None and achievement_id in achievement_names:
                matches.append(
                    (
                        match.start(),
                        EntityRef(
                            "achievement",
                            achievement_id,
                            achievement_names[achievement_id],
                        ),
                    )
                )
        matches.sort(key=lambda value: value[0])
        return tuple(self._unique_refs(ref for _position, ref in matches))

    def _objective_type(self, criterion: str) -> str:
        if QUEST_CRITERION_RE.search(criterion):
            return "Quête"
        if MONSTER_CRITERION_RE.search(criterion):
            return "Monstre"
        if ACHIEVEMENT_CRITERION_RE.search(criterion):
            return "Succès"
        match = CRITERION_CODE_RE.search(criterion)
        return f"Critère {match.group(1)}" if match else ""

    def _image_for_icon(
        self,
        icon_id: int | None,
        folders: tuple[str, ...],
    ) -> str:
        if icon_id is None:
            return ""
        return self._local_image_index(folders).get(int(icon_id), "")

    def _local_image_index(self, folders: tuple[str, ...]) -> dict[int, str]:
        if folders in self._image_indexes:
            return self._image_indexes[folders]
        index: dict[int, str] = {}
        for folder in folders:
            root = DATA_DIR / "images" / folder
            if not root.exists():
                continue
            for path in root.rglob("*"):
                if path.suffix.casefold() not in {
                    ".png",
                    ".jpg",
                    ".jpeg",
                    ".webp",
                    ".ico",
                }:
                    continue
                ident = safe_int(path.stem)
                if ident is None:
                    continue
                index.setdefault(ident, str(path))
        self._image_indexes[folders] = index
        return index

    def _unique_refs(self, refs: Any) -> list[EntityRef]:
        unique: dict[tuple[str, int], EntityRef] = {}
        for ref in refs:
            if not isinstance(ref, EntityRef):
                continue
            unique.setdefault((ref.entity_type, ref.entity_id), ref)
        return list(unique.values())

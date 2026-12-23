"""Compact Guide summaries: what the Guide home keeps of a full source file.

Pure projection between a Guide source, its catalogue row and the resident
summary. Cache files, processes and memory policy stay in the provider.
"""
from __future__ import annotations

from typing import Any, Iterable

from app.core.text import normalize_key as normalize_text
from app.modules.encyclopedia.models import EntityRef, Guide, GuideSection, GuideStep
from app.modules.encyclopedia.providers.achievement_provider import safe_int
from app.modules.encyclopedia.providers.guide_provider import DOFUS_UNKNOWN_ICON, GUIDE_COMPLETENESS_STATUSES
from app.modules.encyclopedia.providers.indexed_guide_provider import IndexedGuideProvider, _drop_nested_raw

_INDEXED_ENTITY_TYPES = frozenset(
    {"quest", "achievement", "dungeon", "monster", "wanted", "archmonster"}
)
_PROGRESS_STEP_TYPES = frozenset({"quest", "achievement", "info"})
_SEARCH_KEYS = frozenset({"title", "description", "notes", "content", "label", "source_reference"})


def _walk_dicts(value: object) -> Iterable[dict[str, Any]]:
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from _walk_dicts(child)
    elif isinstance(value, list):
        for child in value:
            yield from _walk_dicts(child)


def _summary_progress_quest_ids(guide: Guide) -> list[int]:
    result: list[int] = []
    seen: set[int] = set()
    for step in guide.steps:
        if step.step_type != "quest" or step.optional or step.entity_id is None:
            continue
        quest_id = int(step.entity_id)
        if quest_id in seen:
            continue
        seen.add(quest_id)
        result.append(quest_id)
    return result


def _summary_payload(guide: Guide) -> dict[str, object]:
    """Serialize only metadata needed by the Guide home.

    Rich step/entity indexes stay on separate cache rows so opening the Guide
    catalogue never asks json.loads() to materialize those temporary graphs in
    Atlas' long-lived process.
    """

    return {
        "id": guide.id,
        "title": guide.title,
        "category": guide.category,
        "category_label": guide.category_label,
        "description": guide.description,
        "recommended_level_min": guide.recommended_level_min,
        "recommended_level_max": guide.recommended_level_max,
        "reward_item_id": guide.reward_item_id,
        "illustration_item_id": guide.illustration_item_id,
        "image_path": guide.image_path,
        "order": guide.order,
        "completeness_status": guide.completeness_status,
        "verified_steps": guide.verified_steps,
        "total_steps": guide.total_steps,
        "validation_warnings": list(guide.validation_warnings),
        "generation_source": guide.generation_source,
        "progress_quest_ids": _summary_progress_quest_ids(guide),
        "search_text": guide.search_text,
        "source_file": str(guide.raw.get("source_file") or ""),
    }


def _entity_index_payload(
    guide_id: str,
    entity_keys: set[tuple[str, int]],
) -> dict[str, object]:
    return {
        "guide_id": str(guide_id),
        "entity_keys": [
            [entity_type, entity_id]
            for entity_type, entity_id in sorted(entity_keys)
        ],
    }


class GuideSummaryProvider(IndexedGuideProvider):
    """Build summaries from complete sources or from already compact rows."""

    @staticmethod
    def _progress_quest_ids_from_row(row: dict[str, Any]) -> tuple[int, ...]:
        result: list[int] = []
        seen: set[int] = set()
        compact_ids = row.get("progress_quest_ids")
        if isinstance(compact_ids, list):
            for raw_id in compact_ids:
                quest_id = safe_int(raw_id)
                if quest_id is None or int(quest_id) in seen:
                    continue
                seen.add(int(quest_id))
                result.append(int(quest_id))
            return tuple(result)

        # Backward-compatible fallback for transient schema-1 subprocess rows.
        raw_steps = row.get("steps")
        if not isinstance(raw_steps, list):
            return ()
        for raw_step in raw_steps:
            if not isinstance(raw_step, dict):
                continue
            if str(raw_step.get("step_type") or "") != "quest":
                continue
            if bool(raw_step.get("optional", False)):
                continue
            quest_id = safe_int(raw_step.get("entity_id"))
            if quest_id is None or int(quest_id) in seen:
                continue
            seen.add(int(quest_id))
            result.append(int(quest_id))
        return tuple(result)

    def _summary_from_compact_row(self, row: dict[str, Any]) -> Guide:
        # Guide home is metadata-only. Exact steps/entities/items are loaded by
        # get_by_id() after the player explicitly opens one guide.
        return Guide(
            id=str(row.get("id") or ""),
            title=str(row.get("title") or ""),
            category=str(row.get("category") or ""),
            category_label=str(row.get("category_label") or ""),
            description=str(row.get("description") or ""),
            recommended_level_min=safe_int(row.get("recommended_level_min")),
            recommended_level_max=safe_int(row.get("recommended_level_max")),
            reward_item_id=safe_int(row.get("reward_item_id")),
            illustration_item_id=safe_int(row.get("illustration_item_id")),
            image_path=str(row.get("image_path") or ""),
            order=int(row.get("order") or 0),
            completeness_status=str(row.get("completeness_status") or "complete"),
            verified_steps=safe_int(row.get("verified_steps")),
            total_steps=safe_int(row.get("total_steps")),
            validation_warnings=tuple(str(value) for value in row.get("validation_warnings", [])),
            generation_source=str(row.get("generation_source") or ""),
            search_text=str(row.get("search_text") or ""),
            raw={"source_file": str(row.get("source_file") or "")},
        )

    def _summary_from_payload(
        self,
        payload: dict[str, Any],
        catalog_entry: dict[str, Any],
        *,
        guide_id: str,
        order: int,
        source_file: str,
    ) -> tuple[Guide, set[tuple[str, int]]]:
        category = self._canonical_category(catalog_entry.get("category") or payload.get("category"))
        category_label = self.get_category_label(category)
        reward_item_id = safe_int(payload.get("reward_item_id"))
        illustration_item_id = safe_int(payload.get("illustration_item_id"))
        reward_item = self.dofus_item_provider.get_by_id(reward_item_id)
        illustration_item = self.dofus_item_provider.get_by_id(illustration_item_id)
        image_path = self._resolve_image_path(payload.get("image"))
        if not image_path and illustration_item is not None:
            image_path = illustration_item.image_path
        if not image_path and DOFUS_UNKNOWN_ICON.exists():
            image_path = str(DOFUS_UNKNOWN_ICON)

        entity_keys: set[tuple[str, int]] = set()
        achievement_ids: set[int] = set()
        progress_steps: list[GuideStep] = []
        progress_step_keys: set[tuple[str, object]] = set()
        search_chunks: set[str] = {
            normalize_text(str(payload.get("title") or guide_id)),
            normalize_text(str(payload.get("description") or "")),
            normalize_text(category),
            normalize_text(category_label),
        }
        catalog = self.quest_provider.get_catalog()

        for node in _walk_dicts(payload):
            for key in _SEARCH_KEYS:
                value = node.get(key)
                if isinstance(value, str) and value.strip():
                    normalized = normalize_text(value)
                    if normalized:
                        search_chunks.add(normalized)

            linked = node.get("linked_achievement_ids")
            if isinstance(linked, list):
                for raw_id in linked:
                    achievement_id = safe_int(raw_id)
                    if achievement_id is not None:
                        achievement_ids.add(achievement_id)
                        entity_keys.add(("achievement", achievement_id))

            step_type = str(node.get("type") or node.get("step_type") or "").strip()
            entity_id = safe_int(node.get("entity_id"))
            if step_type in _INDEXED_ENTITY_TYPES and entity_id is not None:
                entity_keys.add((step_type, entity_id))
                if step_type == "achievement":
                    achievement_ids.add(entity_id)

            if step_type in _PROGRESS_STEP_TYPES:
                raw_step_id = str(node.get("id") or "").strip()
                identity: tuple[str, object]
                if raw_step_id:
                    identity = (step_type, raw_step_id)
                elif entity_id is not None:
                    identity = (step_type, entity_id)
                else:
                    identity = (step_type, len(progress_steps))
                if identity not in progress_step_keys:
                    progress_step_keys.add(identity)
                    title = str(node.get("title") or "").strip()
                    if step_type == "quest" and entity_id is not None:
                        quest = catalog.by_id.get(entity_id)
                        if quest is not None:
                            title = quest.name
                            search_chunks.add(normalize_text(quest.name))
                    elif step_type == "achievement" and entity_id is not None:
                        name = self._achievement_name(entity_id)
                        if name:
                            title = name
                            search_chunks.add(normalize_text(name))
                    progress_steps.append(
                        GuideStep(
                            id=raw_step_id or f"{guide_id}__summary_{step_type}_{entity_id if entity_id is not None else len(progress_steps)}",
                            step_type=step_type,
                            order=safe_int(node.get("order"), len(progress_steps) + 1) or len(progress_steps) + 1,
                            title=title,
                            entity_id=entity_id,
                            optional=bool(node.get("optional", False)),
                        )
                    )

            raw_ids = node.get("quest_ids")
            if isinstance(raw_ids, list):
                for raw_id in raw_ids:
                    quest_id = safe_int(raw_id)
                    if quest_id is None:
                        continue
                    entity_keys.add(("quest", quest_id))
                    identity = ("quest", quest_id)
                    if identity in progress_step_keys:
                        continue
                    progress_step_keys.add(identity)
                    quest = catalog.by_id.get(quest_id)
                    title = quest.name if quest is not None else f"Quête {quest_id}"
                    search_chunks.add(normalize_text(title))
                    progress_steps.append(
                        GuideStep(
                            id=f"{guide_id}__summary_quest_{quest_id}",
                            step_type="quest",
                            order=len(progress_steps) + 1,
                            title=title,
                            entity_id=quest_id,
                        )
                    )

        context_entities: list[EntityRef] = []
        for achievement_id in sorted(achievement_ids):
            name = self._achievement_name(achievement_id) or f"Succès {achievement_id}"
            search_chunks.add(normalize_text(name))
            context_entities.append(EntityRef("achievement", achievement_id, name))

        sections = (
            GuideSection(
                id=f"{guide_id}__summary",
                title="",
                order=0,
                steps=tuple(progress_steps),
            ),
        ) if progress_steps else ()

        completeness = str(payload.get("completeness_status") or "complete").strip().casefold()
        if completeness not in GUIDE_COMPLETENESS_STATUSES:
            completeness = "draft"
        summary = Guide(
            id=guide_id,
            title=str(payload.get("title") or guide_id).strip(),
            category=category,
            category_label=category_label,
            description=str(payload.get("description") or "").strip(),
            recommended_level_min=safe_int(payload.get("recommended_level_min")),
            recommended_level_max=safe_int(payload.get("recommended_level_max")),
            reward_item_id=reward_item_id,
            illustration_item_id=illustration_item_id,
            reward_item=reward_item,
            illustration_item=illustration_item,
            image_path=image_path,
            order=safe_int(catalog_entry.get("order"), safe_int(payload.get("order"), order)) or order,
            completeness_status=completeness,
            verified_steps=safe_int(payload.get("verified_steps")),
            total_steps=safe_int(payload.get("total_steps")),
            validation_warnings=tuple(
                str(value).strip()
                for value in payload.get("validation_warnings", [])
                if str(value).strip()
            ) if isinstance(payload.get("validation_warnings"), list) else (),
            generation_source=str(payload.get("generation_source") or "").strip(),
            sections=sections,
            context_entities=tuple(context_entities),
            search_text="_".join(sorted(chunk for chunk in search_chunks if chunk)),
            raw={"source_file": source_file},
        )
        return summary, entity_keys

    @staticmethod
    def _compact_detail_raw(guide: Guide) -> None:
        object.__setattr__(guide, "raw", _drop_nested_raw(guide.raw, "sections", "parts"))
        for section in guide.sections:
            object.__setattr__(section, "raw", _drop_nested_raw(section.raw, "steps"))
        for part in guide.parts:
            object.__setattr__(part, "raw", _drop_nested_raw(part.raw, "chapters"))
            for chapter in part.chapters:
                object.__setattr__(chapter, "raw", _drop_nested_raw(chapter.raw, "series"))
                for series in chapter.series:
                    object.__setattr__(series, "raw", _drop_nested_raw(series.raw, "steps"))

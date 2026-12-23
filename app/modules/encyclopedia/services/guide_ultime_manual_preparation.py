"""Preparation, structured rows and resources authored for a manual chapter."""
from __future__ import annotations

import copy
import json
from typing import Any

from app.core.text import normalize_key as normalize_text
from app.modules.encyclopedia.services.guide_ultime_manual_stage_fields import (
    _CHAPTER_PREPARATION_FIELDS,
)


class GuideUltimeManualPreparationMixin:
    """Read authored preparation without rendering it."""

    @classmethod
    def _chapter_preparation_schedule(
        cls,
        chapter: dict[str, Any],
        stages: list[dict[str, Any]],
    ) -> dict[int, list[dict[str, Any]]]:
        schedule: dict[int, list[dict[str, Any]]] = {}
        if not stages:
            return schedule
        evidence_by_stage = [normalize_text(json.dumps(stage, ensure_ascii=False, sort_keys=True)) for stage in stages]

        for field in _CHAPTER_PREPARATION_FIELDS:
            source = chapter.get(field)
            for row, context in cls._iter_chapter_preparation_rows(source):
                target = row.get("for")
                target_index: int | None = None
                if target not in (None, "", []):
                    targets = target if isinstance(target, list) else [target]
                    for index, evidence in enumerate(evidence_by_stage):
                        if any(cls._preparation_target_matches(value, evidence) for value in targets):
                            target_index = index
                            break
                elif field == "preparation":
                    context_tokens = [
                        token for token in normalize_text(context).split("_")
                        if len(token) >= 4 and token not in {"access", "route", "full", "plan"}
                    ]
                    if context_tokens:
                        target_index = next(
                            (
                                index
                                for index, evidence in enumerate(evidence_by_stage)
                                if any(token in evidence for token in context_tokens)
                            ),
                            None,
                        )
                    else:
                        target_index = 0
                else:
                    # A row deliberately authored as global but without a target is
                    # safer on the chapter's first card than silently invisible.
                    target_index = 0

                if target_index is None:
                    continue
                schedule.setdefault(target_index, []).append(copy.deepcopy(row))

        for index, rows in list(schedule.items()):
            unique: list[dict[str, Any]] = []
            seen: set[str] = set()
            for row in rows:
                key = normalize_text(json.dumps(row, ensure_ascii=False, sort_keys=True))
                if key and key not in seen:
                    seen.add(key)
                    unique.append(row)
            schedule[index] = unique
        return schedule

    @classmethod
    def _iter_chapter_preparation_rows(
        cls,
        value: Any,
        context: str = "",
    ) -> list[tuple[dict[str, Any], str]]:
        result: list[tuple[dict[str, Any], str]] = []
        if isinstance(value, list):
            for child in value:
                result.extend(cls._iter_chapter_preparation_rows(child, context))
            return result
        if not isinstance(value, dict):
            return result

        descriptor_keys = {
            "name",
            "item",
            "resource",
            "requirement",
            "kamas",
            "note",
            "policy",
            "warning",
        }
        if descriptor_keys.intersection(value):
            result.append((value, context))
            return result

        for key, child in value.items():
            child_context = f"{context}_{key}".strip("_")
            result.extend(cls._iter_chapter_preparation_rows(child, child_context))
        return result

    @staticmethod
    def _preparation_target_matches(target: Any, evidence: str) -> bool:
        raw = str(target or "").strip()
        if not raw:
            return False
        exact = normalize_text(raw)
        if exact and exact in evidence:
            return True

        stop = {
            "avec",
            "pour",
            "dans",
            "sans",
            "avant",
            "apres",
            "capture",
            "utile",
            "hors",
            "ocre",
            "pass",
            "boss",
            "quete",
            "quetes",
        }
        tokens = [
            token for token in exact.split("_")
            if len(token) >= 5 and token not in stop
        ]
        return any(token in evidence for token in tokens)

    @classmethod
    def _structured_rows_from_fields(
        cls,
        stage: dict[str, Any],
        fields: tuple[str, ...],
    ) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for field in fields:
            rows.extend(cls._structured_rows(stage.get(field), field))
        return cls._dedupe_structured_rows(rows)

    @classmethod
    def _structured_rows(cls, value: Any, source_field: str) -> list[dict[str, Any]]:
        if value is None or value is False or value == "":
            return []
        if isinstance(value, list):
            rows: list[dict[str, Any]] = []
            for child in value:
                rows.extend(cls._structured_rows(child, source_field))
            return rows
        if isinstance(value, dict):
            row = copy.deepcopy(value)
            row.setdefault("_source_field", source_field)
            return [row]
        if isinstance(value, str):
            text = value.strip()
            return [{"instruction": text, "_source_field": source_field}] if text else []
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return [{"value": value, "_source_field": source_field}]
        return []

    @staticmethod
    def _dedupe_structured_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        result: list[dict[str, Any]] = []
        seen: set[str] = set()
        for row in rows:
            try:
                key = json.dumps(row, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
            except TypeError:
                key = repr(row)
            if key not in seen:
                seen.add(key)
                result.append(row)
        return result

    @classmethod
    def _player_text_from_fields(
        cls,
        stage: dict[str, Any],
        fields: tuple[str, ...],
    ) -> list[str]:
        result: list[str] = []
        for field in fields:
            cls._collect_player_text(stage.get(field), result)
        unique: list[str] = []
        seen: set[str] = set()
        for value in result:
            text = " ".join(str(value or "").split()).strip()
            key = normalize_text(text)
            if text and key and key not in seen:
                seen.add(key)
                unique.append(text)
        return unique

    @classmethod
    def _collect_player_text(cls, value: Any, result: list[str]) -> None:
        if isinstance(value, str):
            text = value.strip()
            if text:
                result.append(text)
            return
        if isinstance(value, list):
            for child in value:
                cls._collect_player_text(child, result)
            return
        if not isinstance(value, dict):
            return

        preferred = (
            "action",
            "instruction",
            "requirement",
            "warning",
            "note",
            "policy",
            "condition",
            "do",
        )
        found = False
        for key in preferred:
            child = value.get(key)
            if isinstance(child, str) and child.strip():
                result.append(child.strip())
                found = True
        if found:
            return
        for child in value.values():
            cls._collect_player_text(child, result)

    @classmethod
    def _stage_resource_names(cls, chapter: dict[str, Any], stage: dict[str, Any]) -> list[str]:
        values: list[str] = []
        sources = [
            chapter.get("resource_plan"),
            chapter.get("preparation"),
            chapter.get("global_preparation"),
            chapter.get("global_ebene_preparation"),
            chapter.get("global_preparation_post_eliocalypse"),
            stage.get("preparation"),
            stage.get("resource_plan"),
            stage.get("resources"),
            stage.get("required_items"),
            stage.get("items_to_prepare"),
            stage.get("a_preparer"),
            stage.get("manual_preparation"),
            stage.get("keep_in_bank"),
            stage.get("bank_items"),
        ]
        for source in sources:
            cls._collect_named_resources(source, values)

        result: list[str] = []
        seen: set[str] = set()
        for value in values:
            text = " ".join(str(value or "").split()).strip()
            key = normalize_text(text)
            if text and key and key not in seen:
                seen.add(key)
                result.append(text)
        return sorted(result, key=len, reverse=True)

    @classmethod
    def _collect_named_resources(cls, value: Any, result: list[str]) -> None:
        if isinstance(value, dict):
            for key in ("name", "item", "resource"):
                named = value.get(key)
                if isinstance(named, str) and named.strip():
                    result.append(named.strip())
            for child in value.values():
                cls._collect_named_resources(child, result)
            return
        if isinstance(value, list):
            for child in value:
                cls._collect_named_resources(child, result)

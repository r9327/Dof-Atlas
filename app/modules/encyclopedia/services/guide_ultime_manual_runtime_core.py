"""Load, hydrate and expose the canonical hand-authored Guide Ultime route."""
from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

from app.core.json_store import decode_compact_json, encode_compact_json
from app.core.map_coordinates import extract_bracketed_coordinates
from app.core.numbers import ordered_int_ids
from app.core.text import normalize_key as normalize_text
from app.modules.encyclopedia.services.guide_ultime_manual_conditions import GuideUltimeManualConditionsMixin
from app.modules.encyclopedia.services.guide_ultime_manual_lines import GuideUltimeManualLinesMixin
from app.modules.encyclopedia.services.guide_ultime_manual_preparation import (
    GuideUltimeManualPreparationMixin,
)
from app.modules.encyclopedia.services.guide_ultime_manual_route import load_manual_chapter
from app.modules.encyclopedia.services.guide_ultime_manual_runtime_cache import (
    _MANUAL_BUNDLE_CACHE,
    _manual_bundle_cache_key,
    _MANUAL_BUNDLE_LOCK,
    _manual_bundle_snapshot,
    _MAX_MANUAL_BUNDLE_CACHE_ENTRIES,
    _restore_manual_bundle,
    clear_manual_bundle_cache,
    MANIFEST_PATH,
    MANUAL_DIR,
    restore_manual_runtime_compact_cache,
    ROOT,
    write_manual_runtime_compact_cache,
)
from app.modules.encyclopedia.services.guide_ultime_manual_stage_fields import (
    _BEFORE_LEAVING_STAGE_FIELDS,
    _PROFESSION_STAGE_FIELDS,
    _RUNTIME_GATE_STAGE_FIELDS,
    _RUNTIME_METADATA_STAGE_FIELDS,
    _STRUCTURED_PREPARATION_FIELDS,
    _SUPPORTED_STAGE_FIELDS,
)
from app.modules.encyclopedia.services.guide_ultime_runtime_service import GuideUltimeRuntimeService


class GuideUltimeManualRuntimeService(
    GuideUltimeManualLinesMixin,
    GuideUltimeManualPreparationMixin,
    GuideUltimeManualConditionsMixin,
    GuideUltimeRuntimeService,
):
    """Runtime consumer of the canonical hand-authored Guide Ultime route.

    The manual manifest and its resolved canonical chapters are the primary
    source of truth. The generated V5 artifacts loaded by the parent service are
    kept only as an emergency fallback if the manual route cannot be resolved.
    """

    def __init__(
        self,
        *args,
        quest_provider: Any = None,
        manual_dir: Path = MANUAL_DIR,
        cache_manual_bundle: bool = True,
        compact_runtime: bool = False,
        use_disk_cache: bool = True,
        **kwargs,
    ) -> None:
        self.quest_provider = quest_provider
        self.manual_dir = Path(manual_dir)
        self.cache_manual_bundle = bool(cache_manual_bundle)
        self.compact_runtime = bool(compact_runtime)
        self.use_disk_cache = bool(use_disk_cache)
        self.manual_preview_active = False
        self.manual_preview_error = ""
        self.manual_preview_chapters: tuple[str, ...] = ()
        self.manual_manifest_active = False
        self.manual_chapters: tuple[str, ...] = ()
        self.manual_audit_data: dict[str, Any] = {}
        self._quest_name_to_id: dict[str, int] = {}
        super().__init__(*args, **kwargs)
        self._build_quest_name_index()
        try:
            restored = (
                bool(getattr(self, "compact_runtime", False))
                and self.use_disk_cache
                and restore_manual_runtime_compact_cache(self)
            )
            if not restored:
                self._load_manual_preview()
        except Exception as exc:
            self.manual_preview_error = f"{type(exc).__name__}: {exc}"

    def _build_quest_name_index(self) -> None:
        provider = self.quest_provider
        if provider is None:
            return

        compact_name_index = getattr(provider, "compact_name_index", None)
        if callable(compact_name_index):
            try:
                compact = compact_name_index()
            except Exception:
                compact = {}
            if isinstance(compact, dict) and compact:
                self._quest_name_to_id = {
                    str(name): int(quest_id)
                    for name, quest_id in compact.items()
                    if str(name)
                }
                return

        try:
            quests = provider.list_quests()
        except Exception:
            return
        for quest in quests:
            name = normalize_text(getattr(quest, "name", ""))
            qid = getattr(quest, "id", None)
            try:
                qid = int(qid)
            except (TypeError, ValueError):
                continue
            if name and name not in self._quest_name_to_id:
                self._quest_name_to_id[name] = qid

    def _load_manual_preview_uncached(self) -> None:
        """Load every canonical chapter declared by manifest_v1.json.

        The method name is kept for compatibility with the first manual rollout;
        it no longer selects a preview subset.
        """
        manifest_path = self.manual_dir / "manifest_v1.json"
        payload = json.loads(manifest_path.read_text(encoding="utf-8"))
        canonical = payload.get("canonical") if isinstance(payload.get("canonical"), dict) else {}
        chapters = [row for row in canonical.get("chapters", []) or [] if isinstance(row, dict)]
        chapters.sort(key=lambda row: int(row.get("order") or 0))
        if not chapters:
            raise ValueError("Le manifeste manuel ne contient aucun chapitre canonique")

        chapter_ids = tuple(str(row.get("id") or "").strip() for row in chapters)
        if any(not value for value in chapter_ids):
            raise ValueError("Un chapitre canonique du manifeste n'a pas d'id")
        if len(chapter_ids) != len(set(chapter_ids)):
            raise ValueError(f"Ids de chapitres canoniques dupliqués: {chapter_ids}")

        artifact_route = self.route if isinstance(self.route, dict) else {}
        cards: list[dict[str, Any]] = []
        empty_cards: list[str] = []
        unsupported_by_chapter: dict[str, list[str]] = {}
        stage_count_by_chapter: dict[str, int] = {}
        resolved_files_by_chapter: dict[str, list[str]] = {}
        index = 1

        for chapter_meta in chapters:
            chapter_id = str(chapter_meta.get("id") or "").strip()
            filename = str(chapter_meta.get("file") or "").strip()
            if not filename:
                raise ValueError(f"Chapitre canonique sans fichier: {chapter_id}")
            # Bound composition memory to one canonical chapter. Sharing this
            # memo across the whole 267-card route retained every expanded
            # dependency graph until the very end of first-open hydration.
            chapter_memo: dict[tuple[Path, bool], dict[str, Any]] = {}
            chapter = load_manual_chapter(self.manual_dir / filename, _memo=chapter_memo)
            stages = [row for row in chapter.get("stages", []) or [] if isinstance(row, dict)]
            stage_count_by_chapter[chapter_id] = len(stages)
            resolved_files_by_chapter[chapter_id] = [
                str(value) for value in chapter.get("_resolved_from", []) or [] if str(value).strip()
            ]

            declared = chapter_meta.get("stage_count")
            if declared is not None and self._as_int(declared) != len(stages):
                raise ValueError(
                    f"Stage count canonique incohérent pour {chapter_id}: manifeste={declared}, résolu={len(stages)}"
                )

            # In compact runtime, do not build every full player card only to
            # discard its authored source afterwards. That old path rendered all
            # lines, built preparation schedules and allocated structured payloads
            # for 267 sheets in Atlas' long-lived process. Keep a tiny route index
            # instead; the visible sheet is hydrated from its source on demand.
            # Resolve chapter-level preparation once while the already-resolved
            # chapter is in hand. Compact cards keep only their own compressed
            # preparation rows, so visible-card hydration never has to rebuild the
            # complete chapter dependency graph later.
            chapter_preparation_schedule = self._chapter_preparation_schedule(chapter, stages)
            unsupported: set[str] = set()
            for stage_position, stage in enumerate(stages):
                unsupported.update(str(key) for key in stage.keys() if str(key) not in _SUPPORTED_STAGE_FIELDS)
                if bool(getattr(self, "compact_runtime", False)):
                    card = self._stage_to_compact_card(
                        chapter_id,
                        chapter_meta,
                        chapter,
                        stage,
                        index,
                    )
                    # Persist only the resolved source for this one sheet. Bytes
                    # are immutable/compact and survive route navigation without
                    # retaining a Python object graph for all 267 authored stages.
                    card["_manual_stage_payload"] = encode_compact_json(stage)
                    preparation = chapter_preparation_schedule.get(stage_position, [])
                    if preparation:
                        card["_manual_chapter_preparation_payload"] = encode_compact_json(preparation)
                else:
                    card = self._stage_to_card(
                        chapter_id,
                        chapter_meta,
                        chapter,
                        stage,
                        index,
                        chapter_preparation=chapter_preparation_schedule.get(stage_position, []),
                    )
                card["manual_source_file"] = filename
                card["manual_stage_position"] = int(stage_position)
                card["manual_capture_transition"] = bool(stage.get("capture_transition"))
                if not bool(card.get("manual_has_lines", card.get("manual_lines"))):
                    empty_cards.append(f"{chapter_id}:{card.get('manual_stage_id')}")
                cards.append(card)
                index += 1
            if unsupported:
                unsupported_by_chapter[chapter_id] = sorted(unsupported)

            # Drop the resolved dependency graph before opening the next chapter.
            # This is ordinary ownership cleanup, not a memory trim: no runtime
            # behavior depends on chapter_memo after the compact rows are built.
            chapter_memo.clear()

        self._link_next_cards(cards)

        self.manual_audit_data = {
            "manifest_status": str(payload.get("status") or ""),
            "chapter_count": len(chapters),
            "card_count": len(cards),
            "chapter_ids": list(chapter_ids),
            "stage_count_by_chapter": stage_count_by_chapter,
            "resolved_files_by_chapter": resolved_files_by_chapter,
            "empty_cards": empty_cards,
            "unsupported_stage_fields": unsupported_by_chapter,
        }

        if not cards:
            raise ValueError("Aucune fiche manuelle canonique résolue")
        if empty_cards:
            raise ValueError(f"Fiches manuelles sans instructions utiles: {empty_cards}")

        branches = artifact_route.get("conditional_branches") if isinstance(artifact_route.get("conditional_branches"), dict) else {}
        self.route = {
            "schema_version": 5,
            "id": "guide_ultime_manual_runtime",
            "source": "data/routes/guide_ultime_manual/manifest_v1.json",
            "manual_preview": False,
            "manual_manifest": True,
            "manual_chapters": list(chapter_ids),
            "manual_manifest_status": str(payload.get("status") or ""),
            "manual_audit": copy.deepcopy(self.manual_audit_data),
            "universal_route": {"common_route_quest_count": 0, "qq_required_count": 0},
            "conditional_branches": branches,
            "full_success_cards": {},
            "steps": cards,
        }
        self.cards = cards
        self._common_quest_ids = self._collect_common_quest_ids()
        self.route["universal_route"]["common_route_quest_count"] = len(self._common_quest_ids)
        self._full_success_ids = ()
        self.manual_preview_active = True
        self.manual_preview_chapters = chapter_ids
        self.manual_manifest_active = True
        self.manual_chapters = chapter_ids

    def _load_manual_preview(self) -> None:
        if not bool(getattr(self, "cache_manual_bundle", True)):
            self._load_manual_preview_uncached()
            return

        key = _manual_bundle_cache_key(self)
        with _MANUAL_BUNDLE_LOCK:
            cached = _MANUAL_BUNDLE_CACHE.get(key)
        if cached is not None:
            _restore_manual_bundle(self, cached)
            return
        self._load_manual_preview_uncached()
        bundle = _manual_bundle_snapshot(self)
        with _MANUAL_BUNDLE_LOCK:
            _MANUAL_BUNDLE_CACHE[key] = bundle
            while len(_MANUAL_BUNDLE_CACHE) > _MAX_MANUAL_BUNDLE_CACHE_ENTRIES:
                _MANUAL_BUNDLE_CACHE.pop(next(iter(_MANUAL_BUNDLE_CACHE)))

    def manual_audit(self) -> dict[str, Any]:
        return copy.deepcopy(self.manual_audit_data)

    def _stage_card_metadata(
        self,
        chapter_id: str,
        chapter_meta: dict[str, Any],
        chapter: dict[str, Any],
        stage: dict[str, Any],
        index: int,
    ) -> dict[str, Any]:
        start = stage.get("start") if isinstance(stage.get("start"), dict) else {}
        end = stage.get("end") if isinstance(stage.get("end"), dict) else {}
        location = start if start else end
        x = self._as_int(location.get("x"))
        y = self._as_int(location.get("y"))

        first_route_position = self._first_route_position(stage)
        if x is None or y is None:
            route_coords = self._coords_from_text(first_route_position)
            if route_coords is not None:
                x, y = route_coords

        coverage = chapter.get("coverage") if isinstance(chapter.get("coverage"), dict) else {}
        zone = str(
            location.get("zone")
            or location.get("label")
            or coverage.get("chapter")
            or chapter_meta.get("label")
            or chapter_id.replace("_", " ").title()
        ).strip()
        destination = self._location_text(x, y, zone)
        if not destination and first_route_position:
            destination = first_route_position

        quest_names = self._stage_quest_names(stage)
        quest_ids = [
            self._quest_name_to_id[name]
            for name in quest_names
            if name in self._quest_name_to_id
        ]
        temporal_hooks = self._string_list(stage.get("temporal_hooks"))
        temporal_hooks.extend(self._string_list(stage.get("temporal_hook")))
        temporal_hooks = list(dict.fromkeys(temporal_hooks))
        success_names = self._string_list(stage.get("successes"))
        resource_names = self._stage_resource_names(chapter, stage)

        return {
            "index": index,
            "manual_source": True,
            "_manual_route_cacheable": True,
            "manual_chapter_id": chapter_id,
            "manual_chapter_label": str(
                chapter_meta.get("label")
                or coverage.get("chapter")
                or chapter_id.replace("_", " ").title()
            ).strip(),
            "manual_stage_id": str(stage.get("id") or f"{chapter_id}-{index}"),
            "manual_title": str(stage.get("title") or zone or "Fiche de route").strip(),
            "expected_level": str(stage.get("expected_level") or stage.get("level") or "").strip(),
            "x": x,
            "y": y,
            "zone": zone,
            "subzone": zone,
            "destination": destination,
            "manual_quest_ids": quest_ids,
            "manual_quest_names": quest_names,
            "manual_resource_names": resource_names,
            "manual_success_names": success_names,
            "manual_temporal_hooks": temporal_hooks,
            "a_prendre": [],
            "a_faire_ici": [],
            "progresse_aussi": {"quest_ids": quest_ids, "success_ids": []},
        }

    def _stage_to_compact_card(
        self,
        chapter_id: str,
        chapter_meta: dict[str, Any],
        chapter: dict[str, Any],
        stage: dict[str, Any],
        index: int,
    ) -> dict[str, Any]:
        """Build only the route/progress metadata required while a card is hidden."""

        card = self._stage_card_metadata(chapter_id, chapter_meta, chapter, stage, index)
        search_chunks = [
            str(stage.get("title") or ""),
            card["destination"],
            " ".join(card["manual_quest_names"]),
            " ".join(card["manual_success_names"]),
            " ".join(card["manual_temporal_hooks"]),
            " ".join(self._string_list(stage.get("route_hooks"))),
        ]
        manual_search_text = normalize_text(" ".join(value for value in search_chunks if value))
        metadata_only = {
            "id",
            "title",
            "expected_level",
            "level",
            "start",
            "end",
            "notes",
            "note",
        }
        manual_has_lines = any(
            value not in (None, "", [], {})
            for key, value in stage.items()
            if str(key) not in metadata_only
        )

        return {
            **card,
            "manual_lines": [],
            "manual_has_lines": bool(manual_has_lines),
            "manual_search_text": manual_search_text,
            "a_preparer": [],
            "hard_runtime_gates": [],
            "profession_gates": [],
            "avant_de_partir": [],
            "succes_monstres_a_faire": [],
            "succes_donjon_a_faire": [],
            "ensuite": None,
        }

    def _hydrate_manual_card_source(self, card: dict[str, Any]) -> dict[str, Any] | None:
        """Hydrate only the currently visible authored stage in compact runtime mode."""

        stage = card.get("manual_stage_data")
        if isinstance(stage, dict):
            return stage
        if not bool(getattr(self, "compact_runtime", False)):
            return None

        filename = str(card.get("manual_source_file") or "").strip()
        position = self._as_int(card.get("manual_stage_position"))
        if not filename or position is None or position < 0:
            return None

        previous = getattr(self, "_manual_hydrated_card", None)
        if isinstance(previous, dict) and previous is not card:
            previous.pop("manual_stage_data", None)
            previous.pop("manual_chapter_preparation", None)
        self._manual_base_lines_cache = None

        # Normal compact path: decode only the already-resolved sheet selected by
        # the player. This avoids resolving an entire canonical chapter (and its
        # base/import graph) again in Atlas' long-lived process.
        decoded = decode_compact_json(card.get("_manual_stage_payload"), dict)
        if decoded is not None:
            preparation_payload = card.get("_manual_chapter_preparation_payload")
            prepared = [] if preparation_payload is None else decode_compact_json(preparation_payload, list)
            if prepared is not None:
                card["manual_stage_data"] = decoded
                card["manual_chapter_preparation"] = [
                    row for row in prepared if isinstance(row, dict)
                ]
                self._manual_hydrated_card = card
                return decoded
        # Malformed/oversized payloads fall back to the authored chapter rather
        # than losing preparation rows or crashing on a corrupt compressed cache.

        # Compatibility fallback for old/manual cards that predate the compact
        # per-sheet payload. New canonical cards should never take this branch.
        chapter_memo: dict[tuple[Path, bool], dict[str, Any]] = {}
        chapter = load_manual_chapter(self.manual_dir / filename, _memo=chapter_memo)
        stages = [row for row in chapter.get("stages", []) or [] if isinstance(row, dict)]
        if position >= len(stages):
            return None
        stage = stages[position]
        preparation = self._chapter_preparation_schedule(chapter, stages).get(position, [])
        card["manual_stage_data"] = stage
        card["manual_chapter_preparation"] = preparation
        self._manual_hydrated_card = card
        return stage

    def _stage_to_card(
        self,
        chapter_id: str,
        chapter_meta: dict[str, Any],
        chapter: dict[str, Any],
        stage: dict[str, Any],
        index: int,
        *,
        chapter_preparation: Any = None,
    ) -> dict[str, Any]:
        card = self._stage_card_metadata(chapter_id, chapter_meta, chapter, stage, index)
        quest_names = card["manual_quest_names"]
        lines = self._stage_lines(stage, quest_names, chapter_preparation=chapter_preparation)
        manual_search_text = normalize_text(
            " ".join(
                f"{row.get('position', '')} {row.get('text', '')}"
                for row in lines
                if isinstance(row, dict)
            )
        )
        structured_runtime_lines = self._stage_structured_runtime_lines(stage)

        structured_preparation = self._structured_rows_from_fields(stage, _STRUCTURED_PREPARATION_FIELDS)
        structured_preparation = self._dedupe_structured_rows(
            [*self._structured_rows(chapter_preparation, "chapter_preparation"), *structured_preparation]
        )
        profession_gates = self._structured_rows_from_fields(stage, _PROFESSION_STAGE_FIELDS)
        runtime_gates = self._structured_rows_from_fields(stage, _RUNTIME_GATE_STAGE_FIELDS)
        before_leaving = self._player_text_from_fields(stage, _BEFORE_LEAVING_STAGE_FIELDS)
        runtime_metadata = {
            field: copy.deepcopy(stage.get(field))
            for field in _RUNTIME_METADATA_STAGE_FIELDS
            if stage.get(field) not in (None, "", [], {})
        }

        return {
            **card,
            # Atlas renders one sheet at a time. In compact runtime mode, keep
            # only the compact search fingerprint and rebuild the visible sheet lines
            # from the authored stage instead of retaining 267 rendered lists.
            "manual_lines": [] if bool(getattr(self, "compact_runtime", False)) else lines,
            "manual_has_lines": bool(lines),
            "manual_search_text": manual_search_text,
            "structured_runtime_lines": structured_runtime_lines,
            "manual_runtime_metadata": runtime_metadata,
            # Non-compact callers retain the authored structured values directly.
            # Compact runtime hydrates only the visible sheet and releases it again,
            # so this rich payload does not stay resident across the whole route.
            "manual_stage_data": stage,
            "manual_chapter_preparation": chapter_preparation or [],
            "a_preparer": structured_preparation,
            "hard_runtime_gates": runtime_gates,
            "profession_gates": profession_gates,
            "avant_de_partir": before_leaving,
            "succes_monstres_a_faire": [],
            "succes_donjon_a_faire": [],
            "ensuite": None,
        }

    def card_quest_ids(self, card: dict[str, Any]) -> tuple[int, ...]:
        if card.get("manual_source"):
            return ordered_int_ids(card.get("manual_quest_ids", []) or [])
        return super().card_quest_ids(card)

    def _stage_structured_runtime_lines(
        self,
        stage: dict[str, Any],
    ) -> list[dict[str, Any]]:
        """Emit only semantics proven directly by canonical manual fields.

        Current manual chapters provide authoritative waypoint coordinates and
        optional quest names, but most NPC/item/monster targets are still free
        text. Until those targets gain canonical ids, do not infer them from
        rendered French instructions: only coordinate-backed travel actions are
        safe to promote to the HARD structured contract.
        """

        result: list[dict[str, Any]] = []
        seen: set[tuple[str, tuple[int, ...]]] = set()
        for waypoint in stage.get("waypoints", []) or []:
            if not isinstance(waypoint, dict):
                continue
            x = self._as_int(waypoint.get("x"))
            y = self._as_int(waypoint.get("y"))
            if x is None or y is None:
                continue

            label = str(waypoint.get("label") or "").strip()
            position = self._location_text(x, y, label)
            quest_ids: list[int] = []
            for value in waypoint.get("quests", []) or []:
                if not isinstance(value, str) or value.startswith("conditional:"):
                    continue
                quest_id = self._quest_name_to_id.get(normalize_text(value))
                if quest_id is not None and quest_id not in quest_ids:
                    quest_ids.append(quest_id)

            key = (position, tuple(quest_ids))
            if key in seen:
                continue
            seen.add(key)
            result.append(
                {
                    "kind": "semantic",
                    "position": position,
                    "guide_actions": [
                        {
                            "action_type": "travel",
                            "quantity": 1,
                            "quest_ids": quest_ids,
                            "purchase_alternative": False,
                            "requires_preparation": False,
                            "position": position,
                            "metadata": {"source": "manual_waypoint"},
                        }
                    ],
                }
            )
        return result

    @staticmethod
    def _link_next_cards(cards: list[dict[str, Any]]) -> None:
        for index, card in enumerate(cards):
            if index + 1 >= len(cards):
                card["ensuite"] = None
                continue
            nxt = cards[index + 1]
            card["ensuite"] = {
                "destination": str(nxt.get("destination") or ""),
                "x": nxt.get("x"),
                "y": nxt.get("y"),
                "zone": str(nxt.get("zone") or ""),
                "subzone": str(nxt.get("subzone") or ""),
                "manual_stage_id": str(nxt.get("manual_stage_id") or ""),
            }

    def _stage_quest_names(self, stage: dict[str, Any]) -> list[str]:
        values: list[str] = []
        for field in ("quest_sequence", "parallel_quests", "quests"):
            raw = stage.get(field)
            rows = raw if isinstance(raw, list) else [raw] if raw else []
            for value in rows:
                if isinstance(value, str) and value.strip() and not value.startswith("conditional:"):
                    values.append(value.strip())
        for waypoint in stage.get("waypoints", []) or []:
            if not isinstance(waypoint, dict):
                continue
            for value in waypoint.get("quests", []) or []:
                if isinstance(value, str) and value.strip() and not value.startswith("conditional:"):
                    values.append(value.strip())
        result: list[str] = []
        seen: set[str] = set()
        for value in values:
            key = normalize_text(value)
            if key and key not in seen:
                seen.add(key)
                result.append(key)
        return result

    @staticmethod
    def _first_route_position(stage: dict[str, Any]) -> str:
        for row in stage.get("route", []) or []:
            if isinstance(row, dict):
                value = GuideUltimeManualRuntimeService._route_row_position(row)
                if value:
                    return value
        for row in stage.get("waypoints", []) or []:
            if not isinstance(row, dict):
                continue
            x = GuideUltimeManualRuntimeService._as_int(row.get("x"))
            y = GuideUltimeManualRuntimeService._as_int(row.get("y"))
            label = str(row.get("label") or "").strip()
            value = GuideUltimeManualRuntimeService._location_text(x, y, label)
            if value:
                return value
        return ""

    @staticmethod
    def _coords_from_text(text: str) -> tuple[int, int] | None:
        return extract_bracketed_coordinates(text)


__all__ = [
    "GuideUltimeManualRuntimeService",
    "MANIFEST_PATH",
    "MANUAL_DIR",
    "ROOT",
    "clear_manual_bundle_cache",
    "restore_manual_runtime_compact_cache",
    "write_manual_runtime_compact_cache",
]

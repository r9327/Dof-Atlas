"""Player lines and UI sections rendered from one authored manual stage."""
from __future__ import annotations

import copy
import re
from typing import Any

from app.core.numbers import optional_int
from app.core.text import normalize_key as normalize_text
from app.modules.encyclopedia.services.guide_source_media import (
    carry_source_images, has_source_images, source_image_key,
)
from app.modules.encyclopedia.services.guide_ultime_manual_stage_fields import (
    _BEFORE_LEAVING_STAGE_FIELDS,
    _META_INSTRUCTION_TOKENS,
    _PREPARATION_STAGE_FIELDS,
    _PREREQUISITE_STAGE_FIELDS,
    _RUNTIME_NARRATIVE_STAGE_FIELDS,
)


class GuideUltimeManualLinesMixin:
    """Turn authored fields into ordered player instructions, nothing else."""

    quest_provider: Any
    _quest_name_to_id: dict[str, int]
    manual_lines_for_card: Any

    def manual_sections_for_card(
        self,
        character_key: str,
        card: dict[str, Any],
    ) -> dict[str, list[dict[str, Any]]]:
        """Expose the canonical walkthrough as stable UI sections.

        The authored stage remains the source of truth. This method only
        classifies the already-rendered player instructions so the UI can
        present actions, opportunities, conservation rules, boss/captures and
        exit warnings without reverse-engineering free text.
        """

        full_lines = self.manual_lines_for_card(character_key, card)
        sections: dict[str, list[dict[str, Any]]] = {
            "prepare": [],
            "now": [],
            "opportunity": [],
            "keep": [],
            "boss": [],
            "before_leave": [],
        }
        if not full_lines:
            return sections

        stage = card.get("manual_stage_data")
        if not isinstance(stage, dict):
            target = sections["prepare"] if any(
                str(row.get("kind") or "") == "warning" for row in full_lines
            ) else sections["now"]
            target.extend(copy.deepcopy(full_lines))
            return sections

        quest_names = [
            normalize_text(value)
            for value in card.get("manual_quest_names", []) or []
            if normalize_text(value)
        ]
        source_by_fingerprint: dict[str, str] = {}
        suppressed: set[str] = set()

        def fingerprint(row: dict[str, Any]) -> str:
            return normalize_text(
                f"{row.get('position', '')} {row.get('text', '')}"
            )

        def remember(bucket: str, rows: list[dict[str, Any]]) -> None:
            for row in rows:
                key = fingerprint(row)
                if key:
                    source_by_fingerprint[key] = bucket

        def player_value(
            bucket: str,
            value: Any,
            *,
            kind: str,
            preparation: bool = False,
        ) -> None:
            rows: list[dict[str, Any]] = []
            self._append_player_value(
                rows,
                value,
                quest_names,
                kind=kind,
                preparation=preparation,
            )
            remember(bucket, rows)

        def player_line(
            bucket: str,
            position: str,
            value: Any,
            *,
            kind: str,
        ) -> None:
            rows: list[dict[str, Any]] = []
            self._append_line(rows, kind, position, value, quest_names)
            remember(bucket, rows)

        for field in _PREREQUISITE_STAGE_FIELDS:
            player_value("prepare", stage.get(field), kind="warning")

        player_value(
            "prepare",
            card.get("manual_chapter_preparation"),
            kind="warning",
            preparation=True,
        )
        for field in _PREPARATION_STAGE_FIELDS:
            bucket = "keep" if field in {"keep_in_bank", "bank_items"} else "prepare"
            player_value(
                bucket,
                stage.get(field),
                kind="warning",
                preparation=True,
            )

        player_value("now", stage.get("take"), kind="action")

        for waypoint in stage.get("waypoints", []) or []:
            if not isinstance(waypoint, dict):
                continue
            wx = self._as_int(waypoint.get("x"))
            wy = self._as_int(waypoint.get("y"))
            label = str(waypoint.get("label") or "").strip()
            position = self._location_text(wx, wy, label)
            waypoint_quests = [
                normalize_text(value)
                for value in waypoint.get("quests", []) or []
                if isinstance(value, str) and normalize_text(value)
            ]
            for action in waypoint.get("actions", []) or []:
                rows: list[dict[str, Any]] = []
                self._append_line(
                    rows,
                    "action",
                    position,
                    action,
                    waypoint_quests or quest_names,
                )
                remember("now", rows)

        for route_row in stage.get("route", []) or []:
            if not isinstance(route_row, dict):
                continue
            position = self._route_row_position(route_row)
            action = (
                route_row.get("do")
                or route_row.get("action")
                or route_row.get("instruction")
                or route_row.get("note")
            )
            player_line("now", position, action, kind="action")

        for field in ("conditional_actions", "instructions"):
            player_value("now", stage.get(field), kind="action")
        for field in ("opportunistic", "progress_also", "progress_alongside"):
            player_value("opportunity", stage.get(field), kind="action")

        dungeon = stage.get("dungeon")
        if dungeon:
            rows: list[dict[str, Any]] = []
            text = self._structured_target_instruction(dungeon, "donjon")
            if text:
                self._append_line(rows, "action", "", text, quest_names)
            remember("boss", rows)
        dungeons = stage.get("dungeons")
        if dungeons:
            rows = []
            self._append_structured_targets(rows, dungeons, "donjon", quest_names)
            remember("boss", rows)
        monsters = stage.get("monsters")
        if monsters:
            rows = []
            self._append_structured_targets(rows, monsters, "monstre", quest_names)
            remember("boss", rows)

        for success in self._string_list(stage.get("successes")):
            rows = []
            self._append_line(
                rows,
                "action",
                "",
                f"Profite du passage pour faire le succès « {success} » s'il est encore ouvert.",
                quest_names,
            )
            suppressed.update(fingerprint(row) for row in rows if fingerprint(row))

        for field in ("capture_note", "capture_transition"):
            player_value("boss", stage.get(field), kind="warning")
        for field in ("carry_forward", "defer", "future_merge"):
            player_value("keep", stage.get(field), kind="warning")
        for field in ("choice_policy", "conditional", "branch_policy"):
            player_value("now", stage.get(field), kind="warning")
        player_value("prepare", stage.get("temporal_rule"), kind="warning")

        for field in _BEFORE_LEAVING_STAGE_FIELDS:
            player_value("before_leave", stage.get(field), kind="warning")
        for field in (
            "conditions",
            "runtime_conditions",
            "runtime_gate",
            "runtime_gates",
            "hard_runtime_gates",
        ):
            player_value("prepare", stage.get(field), kind="warning")

        for row in full_lines:
            key = fingerprint(row)
            if key and key in suppressed:
                continue
            bucket = source_by_fingerprint.get(key)
            if not bucket:
                bucket = "prepare" if str(row.get("kind") or "") == "warning" else "now"
            sections[bucket].append(copy.deepcopy(row))

        return {
            key: self._dedupe_lines(rows)
            for key, rows in sections.items()
        }

    def _stage_lines(
        self,
        stage: dict[str, Any],
        quest_names: list[str],
        *,
        chapter_preparation: Any = None,
    ) -> list[dict[str, Any]]:
        result: list[dict[str, Any]] = []

        # Blocking information must be visible before any travel/action instruction.
        for field in _PREREQUISITE_STAGE_FIELDS:
            self._append_player_value(result, stage.get(field), quest_names, kind="warning")

        # Chapter-wide shopping/profession plans are surfaced only on the first
        # stage where their authored target becomes relevant.
        self._append_player_value(
            result,
            chapter_preparation,
            quest_names,
            kind="warning",
            preparation=True,
        )

        # Stage-local preparation comes before route/actions so the player never
        # discovers a key, profession, group size or resource after travelling.
        for field in _PREPARATION_STAGE_FIELDS:
            self._append_player_value(result, stage.get(field), quest_names, kind="warning", preparation=True)

        self._append_player_value(result, stage.get("take"), quest_names, kind="action")

        waypoints = [row for row in stage.get("waypoints", []) or [] if isinstance(row, dict)]
        for waypoint in waypoints:
            wx = self._as_int(waypoint.get("x"))
            wy = self._as_int(waypoint.get("y"))
            label = str(waypoint.get("label") or "").strip()
            position = self._location_text(wx, wy, label)
            waypoint_quests = [
                normalize_text(value)
                for value in waypoint.get("quests", []) or []
                if isinstance(value, str) and normalize_text(value)
            ]
            for action in waypoint.get("actions", []) or []:
                # A waypoint action may carry its own screenshot. Preserve
                # only explicitly authored media on that exact action row.
                value = (
                    action.get("do") or action.get("action")
                    or action.get("instruction") or action.get("text")
                    if isinstance(action, dict) else action
                )
                before = len(result)
                self._append_line(
                    result, "action", position, value,
                    waypoint_quests or quest_names,
                )
                self._forward_authored_line_images(
                    result, before, action if isinstance(action, dict) else {},
                    position=position,
                )

        for route_row in stage.get("route", []) or []:
            if not isinstance(route_row, dict):
                continue
            position = self._route_row_position(route_row)
            raw_action = (
                route_row.get("do")
                or route_row.get("action")
                or route_row.get("instruction")
                or route_row.get("note")
            )
            before = len(result)
            self._append_line(result, "action", position, raw_action, quest_names)
            self._forward_authored_line_images(
                result, before, route_row, position=position,
            )

        for field in (
            "conditional_actions",
            "instructions",
            "opportunistic",
            "progress_also",
            "progress_alongside",
        ):
            self._append_player_value(result, stage.get(field), quest_names, kind="action")

        dungeon = stage.get("dungeon")
        if dungeon:
            text = self._structured_target_instruction(dungeon, "donjon")
            if text and not self._line_mentions_target(result, dungeon):
                self._append_line(result, "action", "", text, quest_names)
        dungeons = stage.get("dungeons")
        if dungeons:
            self._append_structured_targets(result, dungeons, "donjon", quest_names)

        monsters = stage.get("monsters")
        if monsters:
            self._append_structured_targets(result, monsters, "monstre", quest_names)

        successes = self._string_list(stage.get("successes"))
        if successes:
            # One normalized view of authored lines for this stage. Re-running
            # normalize_text on *every* line for each Success dominated the
            # final Guide-complet checkpoint on the Windows Doctor trace.
            normalized_lines = [normalize_text(row.get("text")) for row in result]
            for success in successes:
                needle = normalize_text(success)
                if not needle or not any(needle in text for text in normalized_lines):
                    previous_count = len(result)
                    self._append_line(
                        result, "action", "",
                        f"Profite du passage pour faire le succès « {success} » s'il est encore ouvert.",
                        quest_names,
                    )
                    # A source instruction can be filtered by the canonical
                    # authoring rules; cache only rows actually appended.
                    normalized_lines.extend(
                        normalize_text(row.get("text"))
                        for row in result[previous_count:]
                    )

        # Narrative authoring fields are not decorative: they carry capture,
        # deferral, temporal and branch policies that must remain visible at the
        # exact stage where the route author placed them.
        for field in _RUNTIME_NARRATIVE_STAGE_FIELDS:
            self._append_player_value(result, stage.get(field), quest_names, kind="warning")

        for field in _BEFORE_LEAVING_STAGE_FIELDS:
            self._append_player_value(result, stage.get(field), quest_names, kind="warning")

        for field in ("conditions", "runtime_conditions", "runtime_gate", "runtime_gates", "hard_runtime_gates"):
            self._append_player_value(result, stage.get(field), quest_names, kind="warning")

        return self._dedupe_lines(result)

    def _append_player_value(
        self,
        result: list[dict[str, Any]],
        value: Any,
        quest_names: list[str],
        *,
        kind: str,
        preparation: bool = False,
    ) -> None:
        if value is None or value is False:
            return
        if isinstance(value, str):
            self._append_line(result, kind, "", value, quest_names)
            return
        if isinstance(value, (int, float)):
            return
        if isinstance(value, list):
            for child in value:
                self._append_player_value(result, child, quest_names, kind=kind, preparation=preparation)
            return
        if not isinstance(value, dict):
            return

        name = str(value.get("name") or value.get("item") or value.get("resource") or "").strip()
        quantity = value.get("quantity")
        if preparation and name:
            text = f"Prépare {quantity} × {name}." if quantity not in (None, "") else f"Prépare {name}."
            alternative = str(value.get("alternative") or "").strip()
            policy = str(value.get("policy") or "").strip()
            why = str(value.get("why") or value.get("for") or "").strip()
            if alternative:
                text += f" Alternative : {alternative}."
            if policy:
                text += f" {policy}"
            elif why:
                text += f" À garder pour {why}."
            self._append_line(result, kind, "", text, quest_names)

        kamas = value.get("kamas")
        if preparation and kamas not in (None, ""):
            suffix = str(value.get("for") or value.get("policy") or "").strip()
            text = f"Prévois {kamas} kamas."
            if suffix:
                text += f" {suffix}"
            self._append_line(result, kind, "", text, quest_names)

        media_attached = False
        for key in ("requirement", "instruction", "action", "do", "note", "policy", "warning", "condition"):
            child = value.get(key)
            if isinstance(child, str) and child.strip():
                before = len(result)
                self._append_line(result, kind, "", child, quest_names)
                if not media_attached and len(result) > before:
                    self._forward_authored_line_images(result, before, value)
                    media_attached = True

        if not media_attached and has_source_images(value):
            # The authored value might contain an image but no text at all.
            self._forward_authored_line_images(result, len(result), value)

        if not name and kamas in (None, ""):
            for key, child in value.items():
                if key in {"requirement", "instruction", "action", "do", "note", "policy", "warning", "condition"}:
                    continue
                if isinstance(child, (list, dict)):
                    self._append_player_value(result, child, quest_names, kind=kind, preparation=preparation)

    def _append_structured_targets(
        self,
        result: list[dict[str, Any]],
        value: Any,
        target_kind: str,
        quest_names: list[str],
    ) -> None:
        rows = value if isinstance(value, list) else [value]
        for row in rows:
            text = self._structured_target_instruction(row, target_kind)
            if text and not self._line_mentions_target(result, row):
                self._append_line(result, "action", "", text, quest_names)

    @staticmethod
    def _structured_target_instruction(value: Any, target_kind: str) -> str:
        if isinstance(value, str):
            text = value.strip()
            if not text:
                return ""
            if target_kind == "donjon":
                return f"Fais le donjon {text}."
            if target_kind == "monstre":
                return f"Tue {text}."
            return text
        if not isinstance(value, dict):
            return ""
        name = str(value.get("name") or value.get("boss") or value.get("monster") or "").strip()
        if not name:
            return ""
        boss = str(value.get("boss") or "").strip()
        if target_kind == "donjon":
            return f"Fais le donjon {name}{f' et bats {boss}' if boss and boss != name else ''}."
        quantity = value.get("quantity")
        return f"Tue {quantity} × {name}." if quantity not in (None, "") else f"Tue {name}."

    @staticmethod
    def _forward_authored_line_images(
        result: list[dict[str, Any]],
        first_new_line: int,
        source: dict[str, Any],
        *, position: str = "",
    ) -> None:
        if not has_source_images(source):
            return
        if len(result) <= first_new_line:
            # A documented screenshot can stand alone without fake prose.
            result.append({"kind": "image", "position": position, "text": ""})
        carry_source_images(source, result[first_new_line])

    def _append_line(
        self,
        result: list[dict[str, Any]],
        kind: str,
        position: str,
        raw_text: Any,
        quest_names: list[str],
    ) -> None:
        if raw_text is None:
            return
        text = self._clean_player_instruction(str(raw_text), quest_names)
        if text and not self._meta_instruction(text):
            result.append({"kind": kind, "position": str(position or "").strip(), "text": text})

    def _clean_player_instruction(self, text: str, normalized_quest_names: list[str]) -> str:
        value = " ".join(str(text or "").split()).strip()
        if not value:
            return ""
        normalized_value = normalize_text(value)
        for quest_key in sorted(normalized_quest_names, key=len, reverse=True):
            quest_id = self._quest_name_to_id.get(quest_key)
            quest_name = ""
            if quest_id is not None and self.quest_provider is not None:
                try:
                    quest = self.quest_provider.get_quest(quest_id)
                    quest_name = str(getattr(quest, "name", "") or "").strip()
                except Exception:
                    quest_name = ""
            if not quest_name or normalize_text(quest_name) not in normalized_value:
                continue
            start_verbs = (
                "prendre",
                "prends",
                "lancer",
                "lance",
                "demarrer",
                "demarre",
                "accepter",
                "accepte",
                "commencer",
                "commence",
                "ouvrir",
                "ouvre",
            )
            keep_for_take = any(f"{verb}_{quest_key}" in normalized_value for verb in start_verbs)
            if keep_for_take:
                continue
            value = re.sub(re.escape(quest_name), "la quête en cours", value, flags=re.IGNORECASE)
            normalized_value = normalize_text(value)

        value = re.sub(r"\bla quête en cours\s+(?:et\s+)?la quête en cours\b", "la quête en cours", value, flags=re.IGNORECASE)
        value = re.sub(r"\b(?:avancer|avance|progresser|progresse)\s+la quête en cours\s+avec\s+", "Parler avec ", value, flags=re.IGNORECASE)
        value = re.sub(r"\b(?:terminer|termine|rendre)\s+la quête en cours\s+(?:auprès de|aupres de|avec|à|a)\s+", "Parler à ", value, flags=re.IGNORECASE)
        return value.strip()

    @staticmethod
    def _route_row_position(row: dict[str, Any]) -> str:
        return str(
            row.get("pos")
            or row.get("position")
            or row.get("area")
            or row.get("zone")
            or row.get("label")
            or ""
        ).strip()

    @staticmethod
    def _string_list(value: Any) -> list[str]:
        rows = value if isinstance(value, list) else [value] if value else []
        return [str(row).strip() for row in rows if isinstance(row, str) and str(row).strip()]

    @staticmethod
    def _line_contains(lines: list[dict[str, Any]], target: str) -> bool:
        needle = normalize_text(target)
        return bool(needle) and any(needle in normalize_text(row.get("text")) for row in lines)

    @classmethod
    def _line_mentions_target(cls, lines: list[dict[str, Any]], value: Any) -> bool:
        if isinstance(value, str):
            return cls._line_contains(lines, value)
        if isinstance(value, dict):
            for key in ("name", "boss", "monster"):
                target = str(value.get(key) or "").strip()
                if target and cls._line_contains(lines, target):
                    return True
        return False

    @staticmethod
    def _meta_instruction(text: str) -> bool:
        value = normalize_text(text)
        return any(normalize_text(token) in value for token in _META_INSTRUCTION_TOKENS)

    @staticmethod
    def _dedupe_lines(lines: list[dict[str, Any]]) -> list[dict[str, Any]]:
        result: list[dict[str, Any]] = []
        seen: set[str] = set()
        for row in lines:
            key = normalize_text(f"{row.get('position', '')} {row.get('text', '')}")
            # Two distinct authored screenshots are not duplicate route
            # instructions even if their captions are both empty.
            media_key = source_image_key(row)
            if media_key:
                key += "|source-image:" + media_key
            if key and key not in seen:
                seen.add(key)
                result.append(row)
        return result

    @staticmethod
    def _as_int(value: Any) -> int | None:
        return optional_int(value)

    @staticmethod
    def _location_text(x: int | None, y: int | None, zone: str) -> str:
        coords = f"[{x},{y}]" if x is not None and y is not None else ""
        return " — ".join(value for value in (coords, str(zone or "").strip()) if value)

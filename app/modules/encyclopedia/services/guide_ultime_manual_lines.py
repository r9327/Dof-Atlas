"""Player lines and UI sections rendered from one authored manual stage."""
from __future__ import annotations

import copy
import re
from collections.abc import Iterable, Iterator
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

_GATE_FIELDS = ("conditions", "runtime_conditions", "runtime_gate", "runtime_gates", "hard_runtime_gates")
_OPPORTUNITY_FIELDS = ("opportunistic", "progress_also", "progress_alongside")
_AUTHORED_TEXT_KEYS = ("requirement", "instruction", "action", "do", "note", "policy", "warning", "condition")


def _fingerprint(row: dict[str, Any]) -> str:
    return normalize_text(f"{row.get('position', '')} {row.get('text', '')}")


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
        bucket_by_fingerprint = self._stage_buckets(
            stage, quest_names, chapter_preparation=card.get("manual_chapter_preparation"),
        )
        suppressed = self._success_fingerprints(stage, quest_names)
        for row in full_lines:
            key = _fingerprint(row)
            if key and key in suppressed:
                continue
            bucket = bucket_by_fingerprint.get(key)
            if not bucket:
                bucket = "prepare" if str(row.get("kind") or "") == "warning" else "now"
            sections[bucket].append(copy.deepcopy(row))

        return {
            key: self._dedupe_lines(rows)
            for key, rows in sections.items()
        }

    def _stage_buckets(
        self, stage: dict[str, Any], quest_names: list[str], *, chapter_preparation: Any,
    ) -> dict[str, str]:
        """Map each authored line to its UI section; the last authored field wins."""
        buckets: dict[str, str] = {}

        def remember(bucket: str, rows: list[dict[str, Any]]) -> None:
            for row in rows:
                key = _fingerprint(row)
                if key:
                    buckets[key] = bucket

        def fields(bucket: str, names: Iterable[str], kind: str, *, preparation: bool = False) -> None:
            for field in names:
                remember(bucket, self._player_value_lines(
                    stage.get(field), quest_names, kind=kind, preparation=preparation,
                ))

        fields("prepare", _PREREQUISITE_STAGE_FIELDS, "warning")
        remember("prepare", self._player_value_lines(
            chapter_preparation, quest_names, kind="warning", preparation=True,
        ))
        for field in _PREPARATION_STAGE_FIELDS:
            bucket = "keep" if field in {"keep_in_bank", "bank_items"} else "prepare"
            fields(bucket, (field,), "warning", preparation=True)
        fields("now", ("take",), "action")

        moves: list[dict[str, Any]] = []
        for position, action, names, _source in self._waypoint_actions(stage, quest_names):
            self._append_line(moves, "action", position, action, names)
        for position, action, _source in self._route_actions(stage):
            self._append_line(moves, "action", position, action, quest_names)
        remember("now", moves)

        fields("now", ("conditional_actions", "instructions"), "action")
        fields("opportunity", _OPPORTUNITY_FIELDS, "action")
        targets: list[dict[str, Any]] = []
        for value, target_kind in self._stage_targets(stage):
            rows: list[dict[str, Any]] = []
            self._append_structured_targets(rows, value, target_kind, quest_names)
            targets.extend(rows)
        remember("boss", targets)

        fields("boss", ("capture_note", "capture_transition"), "warning")
        fields("keep", ("carry_forward", "defer", "future_merge"), "warning")
        fields("now", ("choice_policy", "conditional", "branch_policy"), "warning")
        fields("prepare", ("temporal_rule",), "warning")
        fields("before_leave", _BEFORE_LEAVING_STAGE_FIELDS, "warning")
        fields("prepare", _GATE_FIELDS, "warning")
        return buckets

    def _success_fingerprints(self, stage: dict[str, Any], quest_names: list[str]) -> set[str]:
        rows: list[dict[str, Any]] = []
        for success in self._string_list(stage.get("successes")):
            self._append_success_line(rows, success, quest_names)
        return {key for key in map(_fingerprint, rows) if key}

    def _append_success_line(
        self, result: list[dict[str, Any]], success: str, quest_names: list[str],
    ) -> None:
        self._append_line(
            result, "action", "",
            f"Profite du passage pour faire le succès « {success} » s'il est encore ouvert.",
            quest_names,
        )

    @staticmethod
    def _stage_targets(stage: dict[str, Any]) -> list[tuple[Any, str]]:
        return [
            (stage[field], target_kind)
            for field, target_kind in (("dungeon", "donjon"), ("dungeons", "donjon"), ("monsters", "monstre"))
            if stage.get(field)
        ]

    def _waypoint_actions(
        self, stage: dict[str, Any], quest_names: list[str],
    ) -> Iterator[tuple[str, Any, list[str], dict[str, Any]]]:
        """Yield position, text, quest names and image source of each waypoint action."""
        for waypoint in stage.get("waypoints", []) or []:
            if not isinstance(waypoint, dict):
                continue
            position = self._location_text(
                self._as_int(waypoint.get("x")),
                self._as_int(waypoint.get("y")),
                str(waypoint.get("label") or "").strip(),
            )
            waypoint_quests = [
                normalize_text(value)
                for value in waypoint.get("quests", []) or []
                if isinstance(value, str) and normalize_text(value)
            ]
            for action in waypoint.get("actions", []) or []:
                source = action if isinstance(action, dict) else {}
                value = (
                    source.get("do") or source.get("action")
                    or source.get("instruction") or source.get("text")
                ) if isinstance(action, dict) else action
                yield position, value, waypoint_quests or quest_names, source

    def _route_actions(self, stage: dict[str, Any]) -> Iterator[tuple[str, Any, dict[str, Any]]]:
        """Yield position, text and image source of each authored route row."""
        for row in stage.get("route", []) or []:
            if isinstance(row, dict):
                yield (
                    self._route_row_position(row),
                    row.get("do") or row.get("action") or row.get("instruction") or row.get("note"),
                    row,
                )

    def _player_value_lines(
        self, value: Any, quest_names: list[str], *, kind: str, preparation: bool = False,
    ) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        self._append_player_value(rows, value, quest_names, kind=kind, preparation=preparation)
        return rows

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

        # An action may carry its own screenshot: only explicitly authored
        # media stays attached, on that exact action row.
        for position, action, names, source in self._waypoint_actions(stage, quest_names):
            before = len(result)
            self._append_line(result, "action", position, action, names)
            self._forward_authored_line_images(result, before, source, position=position)
        for position, action, source in self._route_actions(stage):
            before = len(result)
            self._append_line(result, "action", position, action, quest_names)
            self._forward_authored_line_images(result, before, source, position=position)

        for field in ("conditional_actions", "instructions", *_OPPORTUNITY_FIELDS):
            self._append_player_value(result, stage.get(field), quest_names, kind="action")
        for value, target_kind in self._stage_targets(stage):
            self._append_structured_targets(result, value, target_kind, quest_names)
        self._append_missing_successes(result, stage, quest_names)

        # Narrative authoring fields are not decorative: they carry capture,
        # deferral, temporal and branch policies that must remain visible at the
        # exact stage where the route author placed them.
        for field in _RUNTIME_NARRATIVE_STAGE_FIELDS:
            self._append_player_value(result, stage.get(field), quest_names, kind="warning")

        for field in _BEFORE_LEAVING_STAGE_FIELDS:
            self._append_player_value(result, stage.get(field), quest_names, kind="warning")

        for field in _GATE_FIELDS:
            self._append_player_value(result, stage.get(field), quest_names, kind="warning")

        return self._dedupe_lines(result)

    def _append_missing_successes(
        self, result: list[dict[str, Any]], stage: dict[str, Any], quest_names: list[str],
    ) -> None:
        successes = self._string_list(stage.get("successes"))
        if not successes:
            return
        # One normalized view of authored lines for this stage. Re-running
        # normalize_text on *every* line for each Success dominated the
        # final Guide-complet checkpoint on the Windows Doctor trace.
        normalized_lines = [normalize_text(row.get("text")) for row in result]
        for success in successes:
            needle = normalize_text(success)
            if needle and any(needle in text for text in normalized_lines):
                continue
            previous_count = len(result)
            self._append_success_line(result, success, quest_names)
            # A source instruction can be filtered by the canonical
            # authoring rules; cache only rows actually appended.
            normalized_lines.extend(
                normalize_text(row.get("text")) for row in result[previous_count:]
            )

    def _append_player_value(
        self,
        result: list[dict[str, Any]],
        value: Any,
        quest_names: list[str],
        *,
        kind: str,
        preparation: bool = False,
    ) -> None:
        if isinstance(value, str):
            self._append_line(result, kind, "", value, quest_names)
            return
        if isinstance(value, list):
            for child in value:
                self._append_player_value(result, child, quest_names, kind=kind, preparation=preparation)
            return
        if not isinstance(value, dict):
            return

        name = str(value.get("name") or value.get("item") or value.get("resource") or "").strip()
        kamas = value.get("kamas")
        if preparation and name:
            self._append_line(result, kind, "", self._preparation_text(name, value), quest_names)
        if preparation and kamas not in (None, ""):
            suffix = str(value.get("for") or value.get("policy") or "").strip()
            self._append_line(
                result, kind, "", f"Prévois {kamas} kamas." + (f" {suffix}" if suffix else ""), quest_names,
            )
        self._append_authored_texts(result, value, quest_names, kind=kind)

        if not name and kamas in (None, ""):
            for key, child in value.items():
                if key not in _AUTHORED_TEXT_KEYS and isinstance(child, (list, dict)):
                    self._append_player_value(result, child, quest_names, kind=kind, preparation=preparation)

    @staticmethod
    def _preparation_text(name: str, value: dict[str, Any]) -> str:
        quantity = value.get("quantity")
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
        return text

    def _append_authored_texts(
        self, result: list[dict[str, Any]], value: dict[str, Any], quest_names: list[str], *, kind: str,
    ) -> None:
        media_attached = False
        for key in _AUTHORED_TEXT_KEYS:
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

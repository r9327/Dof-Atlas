"""Lossless, Qt-free adapter for the existing SharedGuideManualCard contract.

This is an additive source adapter, not another guide renderer or progress store.
The application must load one independently verified guide on selection; route
projection alone never marks a guide as source-verified or game-certified.
"""
from __future__ import annotations

import copy
import re
from typing import Any, NamedTuple

from app.modules.encyclopedia.services.guide_source_rich_blocks import (
    GuideRichContentError, source_reward_block_indexes, validate_source_rich_blocks,
)

_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,119}\Z")
_TRAVEL_COORDINATE = re.compile(r"\[\s*(-?\d+)\s*,\s*(-?\d+)\s*\]")
_SECTIONS = ("now", "opportunity", "keep", "boss", "before_leave")
_KINDS = frozenset({
    "travel", "talk", "item", "collect", "craft", "interact", "fight",
    "combat", "dungeon", "quest", "achievement", "choice", "warning",
    "prepare", "keep", "optional",
})
_SECTION_BY_KIND = {"warning": "before_leave", "keep": "keep", "prepare": "prepare"}
_UI_SECTIONS = frozenset((*_SECTIONS, "prepare"))
# These fields can carry actions that the shared card currently keeps only
# as opaque source metadata. Keeping bytes is not equivalent to displaying
# or making a user choice actionable. Block before a guide can be staged.
_UNRENDERED_ACTION_FIELDS = frozenset({
    "dialogue_options", "choices", "branches", "branching",
    "alternative_routes", "subactions", "substeps", "interactions",
    "achievement_ids", "success_ids", "images", "image", "media",
    "attachments", "links", "commands",
    "conditions", "validation", "validation_rule", "completion_rule",
    "required_level", "required_class", "required_alignment", "required_order",
    "prerequisites", "objectives", "dungeon_successes", "challenges",
})
_UNRENDERED_ENTRY_FIELDS = frozenset({
    "choices", "condition", "conditions", "location", "equip", "consume",
    "buy", "collect", "craft_recipe", "drop", "success_ids",
    "achievement_ids", "challenges", "media", "links", "actions",
})
_UNRENDERED_STEP_FIELDS = frozenset({
    "choices", "branches", "branching", "alternative_routes",
    "images", "image", "media", "attachments", "links",
})
# Non-gameplay capture/provenance metadata remains verbatim in source_step
# and source_action; novel gameplay keys must receive an explicit projection
# instead of being quietly buried in that opaque metadata.
_EVIDENCE_ONLY_FIELDS = frozenset({
    "evidence_ref", "source_url", "source_hash", "source_revision",
    "capture", "capture_id", "capture_timestamp", "author", "metadata",
})
_SUPPORTED_ACTION_FIELDS = frozenset({
    "action_id", "kind", "text", "coordinates", "items", "monsters",
    "npc", "dialogue_choice", "section", "quest_ids", "rich_blocks",
}) | _EVIDENCE_ONLY_FIELDS | _UNRENDERED_ACTION_FIELDS
_SUPPORTED_STEP_FIELDS = frozenset({
    "source_step_id", "title", "coordinates", "actions",
    "quest_ids", "quest_names", "prerequisites",
    "prerequisite_block_indexes", "preparation_block_indexes",
    "prerequisite_inline_leads", "reward_block_indexes",
}) | _EVIDENCE_ONLY_FIELDS | _UNRENDERED_STEP_FIELDS


class GuideRouteContractError(ValueError):
    """Reject invalid or lossy source data rather than inventing a route."""


def _identifier(raw: Any, label: str) -> str:
    if isinstance(raw, bool) or not isinstance(raw, (str, int)):
        raise GuideRouteContractError(f"{label}: stable string/int ID required")
    value = str(raw)
    if not _ID.fullmatch(value) or value in {".", ".."}:
        raise GuideRouteContractError(f"{label}: unsafe or empty identifier")
    return value


def _text(raw: Any, label: str) -> str:
    if not isinstance(raw, str) or not raw.strip():
        raise GuideRouteContractError(f"{label}: nonempty text required")
    return raw


def _position(raw: Any, label: str) -> str:
    if raw is None:
        return ""
    if (not isinstance(raw, (list, tuple)) or len(raw) != 2
            or any(type(v) is not int for v in raw)):
        raise GuideRouteContractError(f"{label}: [integer x, integer y] required")
    x, y = raw
    if abs(x) > 10000 or abs(y) > 10000:
        raise GuideRouteContractError(f"{label}: coordinates out of bounds")
    return f"{x},{y}"


def _items(raw: Any, label: str) -> tuple[str, ...]:
    if raw is None:
        return ()
    if not isinstance(raw, list):
        raise GuideRouteContractError(f"{label}: items list required")
    names: list[str] = []
    for index, value in enumerate(raw):
        if not isinstance(value, dict):
            raise GuideRouteContractError(f"{label}[{index}]: item object required")
        for field in sorted(_UNRENDERED_ENTRY_FIELDS & value.keys()):
            if value[field] not in (None, [], {}, ""):
                raise GuideRouteContractError(
                    f"{label}[{index}].{field}: unsupported authored UI content"
                )
        name = _text(value.get("name"), f"{label}[{index}].name")
        quantity = value.get("quantity")
        if type(quantity) is not int or quantity <= 0:
            raise GuideRouteContractError(f"{label}[{index}].quantity: positive integer required")
        # UI may color equipment differently only with an explicit typed
        # source category. No name-based equipment inference is permitted.
        if "item_type" in value and value["item_type"] not in (
            "item", "resource", "equipment",
        ):
            raise GuideRouteContractError(
                f"{label}[{index}].item_type: unsupported item category"
            )
        if "item_id" in value and value["item_id"] is not None and (
            type(value["item_id"]) is not int or value["item_id"] <= 0
        ):
            raise GuideRouteContractError(
                f"{label}[{index}].item_id: positive integer required when present"
            )
        scope = value.get("quantity_scope")
        if scope is not None and scope not in ("per_character", "party_shared"):
            raise GuideRouteContractError(
                f"{label}[{index}].quantity_scope: unsupported quantity scope"
            )
        consumption = value.get("consumption")
        if consumption is not None and consumption not in (
            "consumable", "consumed", "reusable", "unknown"
        ):
            raise GuideRouteContractError(
                f"{label}[{index}].consumption: unsupported consumption rule"
            )
        names.append(name)
    return tuple(names)


_CARD_SECTIONS = ("prepare", "now", "opportunity", "keep", "boss", "before_leave")


def _assert_step_identity(
    source: dict[str, Any], original: dict[str, Any], card: dict[str, Any], prefix: str,
) -> None:
    """The card keeps the source snapshot, identity and title."""
    metadata = card.get("manual_runtime_metadata")
    captured = metadata.get("source_step") if isinstance(metadata, dict) else None
    if captured != original:
        raise GuideRouteContractError(f"{prefix}: source snapshot changed")
    if (
        card.get("source_step_id") != str(original.get("source_step_id"))
        or card.get("manual_title") != original.get("title")
        or card.get("manual_stage_id") != (
            f"source:{source['guide_id']}:{original['source_step_id']}"
        )
    ):
        raise GuideRouteContractError(f"{prefix}: identity/title changed")


def _projected_rows(
    card: dict[str, Any], actions: list[Any], prefix: str,
) -> list[dict[str, Any]]:
    """Every projected row, in section order, each filed in its own section."""
    sections = card.get("manual_sections")
    if not isinstance(sections, dict):
        raise GuideRouteContractError(f"{prefix}: source sections missing")
    rows = []
    for section in _CARD_SECTIONS:
        entries = sections.get(section, [])
        if not isinstance(entries, list):
            raise GuideRouteContractError(f"{prefix}: malformed {section} section")
        for row in entries:
            if not isinstance(row, dict) or row.get("source_section") != section:
                raise GuideRouteContractError(f"{prefix}: wrong source section")
            rows.append(row)
    if len(rows) != len(actions):
        raise GuideRouteContractError(f"{prefix}: action count changed")
    return rows


def _assert_actions_kept(
    actions: list[Any], sections: dict[str, Any], rows: list[dict[str, Any]], prefix: str,
) -> None:
    """Each source action survives once, in order, with its full snapshot."""
    for section in _CARD_SECTIONS:
        source_ids = [
            str(action["action_id"]) for action in actions
            if action.get("section", _SECTION_BY_KIND.get(
                action.get("kind"), "now",
            )) == section
        ]
        actual_ids = [
            row["source_action_id"] for row in sections.get(section, [])
        ]
        if source_ids != actual_ids:
            raise GuideRouteContractError(
                f"{prefix}: action order changed in {section}"
            )
    by_id = {row["source_action_id"]: row for row in rows}
    if len(by_id) != len(actions):
        raise GuideRouteContractError(f"{prefix}: duplicate action projection")
    for action_index, action in enumerate(actions):
        label = f"{prefix}.actions[{action_index}]"
        row = by_id.get(str(action.get("action_id")))
        if (
            not isinstance(row, dict)
            or row.get("source_action") != action
            or row.get("source_action_id") != str(action.get("action_id"))
            or row.get("text") != action.get("text")
        ):
            raise GuideRouteContractError(f"{label}: source action changed")


def _assert_visible_placement(
    original: dict[str, Any], card: dict[str, Any], prefix: str,
) -> None:
    """Visible lines and the prerequisite, preparation and reward places."""
    sections = card["manual_sections"]
    visible = [
        row for section in _CARD_SECTIONS if section != "prepare"
        for row in sections.get(section, [])
    ]
    if card.get("manual_lines") != visible:
        raise GuideRouteContractError(f"{prefix}: UI lines diverge from source")
    if card.get("manual_prerequisite_block_indexes") != original.get(
        "prerequisite_block_indexes", []
    ):
        raise GuideRouteContractError(f"{prefix}: source prerequisite placement changed")
    if card.get("manual_reward_block_indexes", []) != original.get("reward_block_indexes", []):
        raise GuideRouteContractError(f"{prefix}: source reward placement changed")
    if card.get("manual_preparation_block_indexes") != original.get(
        "preparation_block_indexes", []
    ) or card.get("manual_prerequisite_inline_leads") != original.get(
        "prerequisite_inline_leads", []
    ):
        raise GuideRouteContractError(f"{prefix}: source section placement changed")


def assert_source_fidelity(
    source: dict[str, Any], projected: dict[str, Any],
) -> None:
    """Verify a 1:1 source-to-card projection, independently of Atlas styling.

    Each original step and action must survive in order, with its complete
    source snapshot intact. Preparation stays on its original step as well
    as contributing to the Atlas-wide preparation overlay. This only proves
    data integrity; it never certifies Qt visual parity or source rights.
    """
    original_steps = source.get("steps")
    cards = projected.get("steps")
    if not isinstance(original_steps, list) or not isinstance(cards, list):
        raise GuideRouteContractError("source fidelity: missing step list")
    if len(original_steps) != len(cards):
        raise GuideRouteContractError("source fidelity: step count changed")
    source_metadata = {key: value for key, value in source.items() if key != "steps"}
    if projected.get("source_guide_metadata") != source_metadata:
        raise GuideRouteContractError("source fidelity: guide metadata changed")
    for index, (original, card) in enumerate(zip(original_steps, cards)):
        prefix = f"source fidelity: steps[{index}]"
        if not isinstance(original, dict) or not isinstance(card, dict):
            raise GuideRouteContractError(f"{prefix}: missing source step")
        _assert_step_identity(source, original, card, prefix)
        actions = original.get("actions")
        if not isinstance(actions, list):
            raise GuideRouteContractError(f"{prefix}: source actions missing")
        action_order = [str(action.get("action_id")) for action in actions]
        if card.get("manual_source_action_order") != action_order:
            raise GuideRouteContractError(f"{prefix}: original action order changed")
        rows = _projected_rows(card, actions, prefix)
        _assert_actions_kept(actions, card["manual_sections"], rows, prefix)
        _assert_visible_placement(original, card, prefix)


class _StepIndexes(NamedTuple):
    """Blocks of the single authored page that Atlas shows in their own place."""

    prerequisites: list[int]
    preparation: list[int]
    rewards: list[int]
    inline_leads: list[dict[str, Any]]


def _check_authored_fields(step: dict[str, Any], prefix: str) -> None:
    for field in sorted(step.keys() - _SUPPORTED_STEP_FIELDS):
        if step[field] not in (None, [], {}, ""):
            raise GuideRouteContractError(
                f"{prefix}.{field}: unrecognized authored step field"
            )
    for field in sorted(_UNRENDERED_STEP_FIELDS & step.keys()):
        if step[field] not in (None, [], {}, ""):
            raise GuideRouteContractError(
                f"{prefix}.{field}: unsupported authored UI content"
            )


def _step_indexes(step: dict[str, Any], prefix: str) -> _StepIndexes:
    prereq_indexes = step.get("prerequisite_block_indexes", [])
    if not isinstance(prereq_indexes, list) or any(
        type(i) is not int or i < 0 for i in prereq_indexes
    ) or prereq_indexes != sorted(set(prereq_indexes)):
        raise GuideRouteContractError(
            f"{prefix}.prerequisite_block_indexes: ordered distinct indexes required"
        )
    prep_indexes = step.get("preparation_block_indexes", [])
    if not isinstance(prep_indexes, list) or any(
        type(i) is not int or i < 0 for i in prep_indexes
    ) or prep_indexes != sorted(set(prep_indexes)) or set(prep_indexes) & set(prereq_indexes):
        raise GuideRouteContractError(
            f"{prefix}.preparation_block_indexes: distinct non-overlapping indexes required"
        )
    reward_indexes = step.get("reward_block_indexes", [])
    if not isinstance(reward_indexes, list) or any(
        type(i) is not int or i < 0 for i in reward_indexes
    ) or reward_indexes != sorted(set(reward_indexes)) or (
        set(reward_indexes) & (set(prereq_indexes) | set(prep_indexes))
    ):
        raise GuideRouteContractError(f"{prefix}.reward_block_indexes: distinct non-overlapping indexes required")
    inline_leads = step.get("prerequisite_inline_leads", [])
    if not isinstance(inline_leads, list) or any(
        not isinstance(lead, dict)
        or set(lead) != {"block_index", "prefix"}
        or type(lead["block_index"]) is not int
        or lead["block_index"] < 0
        or not isinstance(lead["prefix"], str)
        or not lead["prefix"]
        for lead in inline_leads
    ):
        raise GuideRouteContractError(
            f"{prefix}.prerequisite_inline_leads: typed original source prefixes required"
        )
    return _StepIndexes(prereq_indexes, prep_indexes, reward_indexes, inline_leads)


def _check_indexed_blocks(
    step: dict[str, Any], actions: list[Any], indexes: _StepIndexes, prefix: str,
) -> None:
    prereq_indexes, prep_indexes, reward_indexes, inline_leads = indexes
    # Validate rich content before inspecting indexed blocks or their
    # runs. Direct importer calls do not necessarily use the comparator.
    if prep_indexes or inline_leads or reward_indexes or prereq_indexes:
        if len(actions) == 1 and isinstance(actions[0], dict):
            try:
                validate_source_rich_blocks(
                    actions[0].get("rich_blocks"), actions[0].get("text"),
                    f"{prefix}.actions[0].rich_blocks",
                )
            except GuideRichContentError as exc:
                raise GuideRouteContractError(str(exc)) from exc
    if prep_indexes or inline_leads or reward_indexes:
        if len(actions) != 1 or not isinstance(actions[0], dict):
            raise GuideRouteContractError(
                f"{prefix}: source visual indexes require one authored action"
            )
        rich = actions[0].get("rich_blocks")
        if not isinstance(rich, list) or any(
            i >= len(rich) or rich[i].get("type") not in {
                "paragraph", "heading", "checklist"
            } for i in (*prep_indexes, *reward_indexes)
        ):
            raise GuideRouteContractError(
                f"{prefix}.preparation_block_indexes: invalid source blocks"
            )
        inline_indexes: set[int] = set()
        for lead in inline_leads:
            i = lead["block_index"]
            if (i in inline_indexes or i in prep_indexes or i in prereq_indexes or i in reward_indexes
                    or i >= len(rich) or rich[i].get("type") != "paragraph"):
                raise GuideRouteContractError(
                    f"{prefix}.prerequisite_inline_leads: ambiguous source paragraph"
                )
            inline_indexes.add(i)
            content = "".join(run["text"] for run in rich[i]["runs"])
            if (not content.startswith(lead["prefix"])
                    or not content[len(lead["prefix"]):].strip()
                    or not step.get("prerequisites")):
                raise GuideRouteContractError(
                    f"{prefix}.prerequisite_inline_leads: not a proven text prefix"
                )
    if prereq_indexes:
        # Saved HTML source has one authored action per original page.
        # Prerequisite indexes refer to those immutable rich blocks only.
        if len(actions) != 1 or not isinstance(actions[0], dict):
            raise GuideRouteContractError(
                f"{prefix}.prerequisite_block_indexes: single authored source action required"
            )
        blocks = actions[0].get("rich_blocks")
        if not isinstance(blocks, list) or any(
            i >= len(blocks) or blocks[i].get("type") not in {"paragraph", "checklist"}
            for i in prereq_indexes
        ):
            raise GuideRouteContractError(
                f"{prefix}.prerequisite_block_indexes: invalid source block reference"
            )
        if not step.get("prerequisites"):
            raise GuideRouteContractError(
                f"{prefix}.prerequisite_block_indexes: typed prerequisites required"
            )


def _check_action_content(
    action: dict[str, Any], label: str, prefix: str, reward_indexes: list[int],
) -> tuple[str, str]:
    """Return the verified kind and text of one authored action."""
    kind = _text(action.get("kind"), f"{label}.kind")
    if kind not in _KINDS:
        raise GuideRouteContractError(f"{label}: unsupported action kind {kind!r}")
    for field in sorted(action.keys() - _SUPPORTED_ACTION_FIELDS):
        if action[field] not in (None, [], {}, ""):
            raise GuideRouteContractError(
                f"{label}.{field}: unrecognized authored action field"
            )
    for field in sorted(_UNRENDERED_ACTION_FIELDS & action.keys()):
        if action[field] not in (None, [], {}, ""):
            raise GuideRouteContractError(
                f"{label}.{field}: unsupported authored UI content"
            )
    text = _text(action.get("text"), f"{label}.text")
    if "rich_blocks" in action:
        try:
            validate_source_rich_blocks(
                action["rich_blocks"], text, f"{label}.rich_blocks",
            )
        except GuideRichContentError as exc:
            raise GuideRouteContractError(str(exc)) from exc
        if reward_indexes and not set(reward_indexes) <= set(source_reward_block_indexes(action["rich_blocks"])):
            raise GuideRouteContractError(f"{prefix}.reward_block_indexes: not an explicit authored reward")
    return kind, text


def _check_action_targets(
    action: dict[str, Any], label: str, kind: str, text: str, step_position: str,
) -> tuple[str, tuple[str, ...]]:
    """Return the verified position and item names of one authored action."""
    position = _position(action.get("coordinates"), f"{label}.coordinates") or step_position
    names = _items(action.get("items"), f"{label}.items")
    if kind == "travel" and not position:
        raise GuideRouteContractError(f"{label}: travel requires verified coordinates")
    if kind == "travel":
        # The /travel shortcut must not contradict coordinates that
        # the authored instruction spells out. Never guess a target
        # from prose or silently substitute a step's source position.
        for x_text, y_text in _TRAVEL_COORDINATE.findall(text):
            if (len(x_text) > 6 or len(y_text) > 6
                    or f"{int(x_text)},{int(y_text)}" != position):
                raise GuideRouteContractError(
                    f"{label}.coordinates: conflicts with authored travel text"
                )
    if kind in {"item", "collect", "craft", "keep", "prepare"} and not names:
        raise GuideRouteContractError(f"{label}: item action requires structured items")
    npc = action.get("npc")
    if npc is not None:
        _text(npc, f"{label}.npc")
    # Dialogue choices are shown in the shared source detail. An
    # invalid value would be silently dropped by the Qt renderer.
    if "dialogue_choice" in action:
        _text(action["dialogue_choice"], f"{label}.dialogue_choice")
    monsters = action.get("monsters")
    if monsters is not None:
        _items(monsters, f"{label}.monsters")
        for monster_index, monster in enumerate(monsters):
            typed_ids = tuple(
                field for field in ("monster_id", "boss_id")
                if monster.get(field) is not None
            )
            if len(typed_ids) > 1:
                raise GuideRouteContractError(
                    f"{label}.monsters[{monster_index}]: one typed Bestiary ID required"
                )
            for field in typed_ids:
                game_id = monster[field]
                if type(game_id) is not int or game_id <= 0:
                    raise GuideRouteContractError(
                        f"{label}.monsters[{monster_index}].{field}: positive integer ID required"
                    )
    if kind in {"fight", "combat"} and not monsters:
        raise GuideRouteContractError(f"{label}: combat requires structured monsters")
    return position, names


def _action_section(action: dict[str, Any], label: str, kind: str) -> str:
    section = action.get("section", _SECTION_BY_KIND.get(kind, "now"))
    if not isinstance(section, str) or section not in _UI_SECTIONS:
        raise GuideRouteContractError(f"{label}.section: unknown section {section!r}")
    # The shared viewer renders "prepare" only in its global
    # inventory panel. Do not hide a talk/travel/combat action there
    # or silently omit an authored preparation from that panel.
    if (section == "prepare") != (kind == "prepare"):
        raise GuideRouteContractError(
            f"{label}.section: prepare action/section must match"
        )
    if section == "prepare":
        # Only the structured resource/quantity survives the global
        # preparation aggregation. Do not silently hide authored
        # NPCs, dialogue, combats or action-specific destinations.
        for field in ("npc", "dialogue_choice", "monsters", "coordinates"):
            if action.get(field) not in (None, []):
                raise GuideRouteContractError(
                    f"{label}.{field}: not renderable in preparation panel"
                )
    return section


def _action_row(
    action: dict[str, Any], kind: str, text: str, position: str, section: str, action_id: str,
) -> dict[str, Any]:
    # Source actions may alternate between preparation, travel,
    # conversations and warnings. Display follows the authored
    # sequence; Atlas sections are only metadata for presentation.
    return {
        "kind": "combat" if kind in {"fight", "combat"} else
                "warning" if kind == "warning" else "action",
        "text": text,
        # The shared renderer recognizes [x,y] for clickable
        # travel-copy links. Keep the raw source coordinates separately.
        "position": f"[{position}]" if position else "",
        "source_action_id": action_id,
        "source_action_kind": kind,
        "source_section": section,
        "source_action": copy.deepcopy(action),
    }


def _preparation_entries(
    action: dict[str, Any], label: str, names: tuple[str, ...], action_id: str,
) -> list[dict[str, Any]]:
    preparation: list[dict[str, Any]] = []
    if not names:
        raise GuideRouteContractError(
            f"{label}: preparation needs explicit item names and quantities"
        )
    for item_index, item in enumerate(action["items"]):
        entry = {
            "name": item["name"],
            "quantity": item["quantity"],
            "item_id": item.get("item_id"),
            "source_action_id": action_id,
            # Distinct source uses inside a card must not collapse.
            "occurrence_id": f"{action_id}:{item_index}",
        }
        for optional_field in ("consumption", "quantity_scope"):
            if optional_field in item:
                entry[optional_field] = item[optional_field]
        preparation.append(entry)
    return preparation


def _check_quest_links(step: dict[str, Any], actions: list[dict[str, Any]], prefix: str) -> None:
    for field in ("quest_ids", "quest_names", "prerequisites"):
        value = step.get(field, [])
        if not isinstance(value, list):
            raise GuideRouteContractError(f"{prefix}.{field}: list required")
    seen_quest_ids: set[int] = set()
    for quest_id in step.get("quest_ids", []):
        if type(quest_id) is not int or quest_id <= 0:
            raise GuideRouteContractError(f"{prefix}.quest_ids: positive integer IDs required")
        if quest_id in seen_quest_ids:
            raise GuideRouteContractError(f"{prefix}.quest_ids: duplicate quest ID {quest_id}")
        seen_quest_ids.add(quest_id)
    # A source action can own a precise Quest shortcut. It may only
    # reference IDs explicitly declared on its containing source step;
    # neither the reader nor an external catalog may invent that link.
    for action_index, action in enumerate(actions):
        if "quest_ids" not in action:
            continue
        linked = action["quest_ids"]
        label = f"{prefix}.actions[{action_index}].quest_ids"
        if not isinstance(linked, list):
            raise GuideRouteContractError(f"{label}: list required")
        if any(type(qid) is not int or qid <= 0 for qid in linked):
            raise GuideRouteContractError(f"{label}: positive integer IDs required")
        if len(linked) != len(set(linked)):
            raise GuideRouteContractError(f"{label}: duplicate quest ID")
        if any(qid not in seen_quest_ids for qid in linked):
            raise GuideRouteContractError(
                f"{label}: quest ID must be declared in step.quest_ids"
            )
        if linked and action.get("kind") == "prepare":
            raise GuideRouteContractError(
                f"{label}: preparation panel cannot render Quest shortcuts"
            )
    for name in step.get("quest_names", []):
        _text(name, f"{prefix}.quest_names")


def _profession_gates(step: dict[str, Any], prefix: str) -> list[dict[str, Any]]:
    # Profession gates can be listed once at the guide header, without
    # turning their required level into a countable resource.
    profession_gates: list[dict[str, Any]] = []
    # Hard gates are structured, not rendered text. Retain every unknown
    # recognized field verbatim, but refuse missing/empty opaque entries.
    for gate in step.get("prerequisites", []):
        if not isinstance(gate, dict) or not gate:
            raise GuideRouteContractError(
                f"{prefix}.prerequisites: nonempty structured gate objects required"
            )
        for typed_gate in ("quest_id", "achievement_id"):
            if typed_gate in gate and (
                type(gate[typed_gate]) is not int or gate[typed_gate] <= 0
            ):
                raise GuideRouteContractError(
                    f"{prefix}.prerequisites: invalid {typed_gate} identity"
                )
        if "profession_id" in gate:
            profession_id = gate["profession_id"]
            job_name, required_level = gate.get("profession_name"), gate.get("level")
            if (type(profession_id) is not int or profession_id <= 0
                    or not isinstance(job_name, str) or not job_name.strip()
                    or type(required_level) is not int or not 1 <= required_level <= 200):
                raise GuideRouteContractError(
                    f"{prefix}.prerequisites: unverified profession identity/level"
                )
            profession_gates.append({
                "profession_id": profession_id,
                "name": job_name.strip(),
                "level": required_level,
            })
    return profession_gates


def _step_card(
    step: Any, step_index: int, seen_steps: set[str], *, guide_id: str, title: str,
) -> dict[str, Any]:
    """Validate one authored step, then project it without reordering anything."""
    prefix = f"steps[{step_index}]"
    if not isinstance(step, dict):
        raise GuideRouteContractError(f"{prefix}: object required")
    source_id = _identifier(step.get("source_step_id"), f"{prefix}.source_step_id")
    if source_id in seen_steps:
        raise GuideRouteContractError(f"{prefix}: duplicate source_step_id {source_id}")
    seen_steps.add(source_id)
    step_title = _text(step.get("title"), f"{prefix}.title")
    _check_authored_fields(step, prefix)
    step_position = _position(step.get("coordinates"), f"{prefix}.coordinates")
    indexes = _step_indexes(step, prefix)
    actions = step.get("actions")
    if not isinstance(actions, list) or not actions:
        raise GuideRouteContractError(f"{prefix}.actions: nonempty list required")
    sections: dict[str, list[dict[str, Any]]] = {name: [] for name in _SECTIONS}
    preparation: list[dict[str, Any]] = []
    resource_names: list[str] = []
    seen_actions: set[str] = set()
    source_action_order: list[str] = []
    _check_indexed_blocks(step, actions, indexes, prefix)
    for action_index, action in enumerate(actions):
        label = f"{prefix}.actions[{action_index}]"
        if not isinstance(action, dict):
            raise GuideRouteContractError(f"{label}: object required")
        action_id = _identifier(action.get("action_id"), f"{label}.action_id")
        if action_id in seen_actions:
            raise GuideRouteContractError(f"{label}: duplicate action_id {action_id}")
        seen_actions.add(action_id)
        source_action_order.append(action_id)
        kind, text = _check_action_content(action, label, prefix, indexes.rewards)
        position, names = _check_action_targets(action, label, kind, text, step_position)
        section = _action_section(action, label, kind)
        if section == "prepare":
            preparation.extend(_preparation_entries(action, label, names, action_id))
        sections.setdefault(section, []).append(
            _action_row(action, kind, text, position, section, action_id),
        )
        for name in names:
            if name not in resource_names:
                resource_names.append(name)
    _check_quest_links(step, actions, prefix)
    profession_gates = _profession_gates(step, prefix)
    card = {
        "index": step_index + 1,
        "manual_source": True,
        "manual_chapter_id": guide_id,
        "manual_chapter_label": title,
        "manual_stage_id": f"source:{guide_id}:{source_id}",
        "source_step_id": source_id,
        "manual_title": step_title,
        "manual_route_position": step_position,
        "manual_sections": sections,
        "manual_lines": [row for name in _SECTIONS for row in sections[name]],
        "manual_source_action_order": source_action_order,
        "manual_resource_names": resource_names,
        "manual_quest_ids": copy.deepcopy(step.get("quest_ids", [])),
        "manual_quest_names": copy.deepcopy(step.get("quest_names", [])),
        "a_preparer": preparation,
        "profession_gates": profession_gates,
        "hard_runtime_gates": copy.deepcopy(step.get("prerequisites", [])),
        "manual_prerequisite_block_indexes": list(indexes.prerequisites),
        "manual_preparation_block_indexes": list(indexes.preparation),
        "manual_prerequisite_inline_leads": copy.deepcopy(indexes.inline_leads),
        "manual_runtime_metadata": {
            "source_guide_id": guide_id,
            "source_step_id": source_id,
            "source_step": copy.deepcopy(step),
        },
    }
    # Keep older canonical route projections byte-compatible when absent.
    if indexes.rewards:
        card["manual_reward_block_indexes"] = list(indexes.rewards)
    return card


def project_authorized_guide(guide: dict[str, Any]) -> dict[str, Any]:
    """Project checked source actions to the shared UI card schema.

    No guessing, no reordered actions, no index-derived persistent stage keys,
    no Qt import and no save writes. Unknown semantic fields stay in source_actions.
    This does NOT check third-party rights, provenance or gameplay correctness.
    """
    if not isinstance(guide, dict):
        raise GuideRouteContractError("guide must be an object")
    guide_id = _identifier(guide.get("guide_id"), "guide_id")
    title = _text(guide.get("title"), "title")
    steps = guide.get("steps")
    if not isinstance(steps, list) or not steps:
        raise GuideRouteContractError("steps: nonempty ordered list required")
    seen_steps: set[str] = set()
    cards = [
        _step_card(step, index, seen_steps, guide_id=guide_id, title=title)
        for index, step in enumerate(steps)
    ]
    projected = {
        "schema_version": 5,
        "id": f"source_guide:{guide_id}",
        "source": "authorized_import",
        "source_guide_metadata": copy.deepcopy({
            key: value for key, value in guide.items() if key != "steps"
        }),
        "route_model": "authored_step_actions",
        "manual_manifest": False,
        "manual_preview": False,
        "manual_chapters": [guide_id],
        "steps": cards,
        "source_compliance": "NOT_CERTIFIED",
    }
    assert_source_fidelity(guide, projected)
    return projected


__all__ = [
    "GuideRouteContractError", "assert_source_fidelity", "project_authorized_guide",
]

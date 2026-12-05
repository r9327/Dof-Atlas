"""Read-only semantic presentation of Ganymède's authored preparation blocks.

Only explicitly typed item/equipment runs can become a resource row. Other
authored paragraphs (including linked Quest titles) are contextual headings,
never countable objects or proof that the player owns a quantity.
The canonical source rich_blocks are never changed or rewritten.
"""
from __future__ import annotations

import re
from typing import Any

_SOURCE_ITEM_ROLES = frozenset({"item", "equipment"})
_QUANTITY_PREFIX = re.compile(r"^\s*(\d{1,4})(?:\s*[×x])?\s+", re.I)
_DIRECT_QUANTITY_PREFIX = re.compile(
    r"^\s*(?:pr[eé]voyez|pr[eé]parez|prepare)\s+(\d{1,4})(?:\s*[×x])?\s+", re.I,
)
_OPTIONAL_WORDS = re.compile(
    r"(?:\b(?:facultatif|facultative|optionnel|optionnelle|optional)\b"
    r"|\bsi vous (?:souhaitez|voulez)\b|\bif you (?:want|wish)\b)", re.I,
)
# The existing group editor assumes a per-player quantity. An author may
# instead specify a shared amount, range, alternative, reuse, or contingent need.
# Keep those original notes, but do not certify a fabricated numeric total.
_UNCERTAIN_QUANTITY_SUFFIX = re.compile(
    r"(?:\b(?:ou|or|[aà]|to)\s+\d|\b(?:minimum|maximum|au moins|au plus|"
    r"at least|at most|up to|environ|approximately)\b|"
    r"\b(?:au total|en tout(?!\s+cas\b)|in total|altogether)\b|"
    r"\b(?:pour (?:(?:tout )?le groupe|toute l['’][eé]quipe|l['’][eé]quipe|"
    r"l['’]ensemble des (?:personnages|joueurs))|"
    r"par groupe|for (?:the|your) (?:(?:whole|entire) )?(?:party|group|team)|per (?:group|party|team))\b|"
    r"\b(?:[aà] partager (?:entre|avec)|shared (?:between|among|with))\b|"
    r"\b(?:pour (?:les )?(?:\d+|deux|trois|quatre|cinq|six|sept|huit|tous les) (?:personnages|joueurs)|"
    r"for (?:(?:the )?\d+|two|three|four|five|six|seven|eight|all(?: the)?) (?:characters|players))\b|"
    r"\b(?:ou (?:une? autre|(?:une? )?[eé]quivalent)|or (?:another|(?:an )?equivalent))\b|"
    r"\b(?:r[eé]utilis(?:ez|er) (?:le|la|les) m[eê]mes?|reuse the same)\b|"
    r"\b(?:selon|suivant le nombre|depending on|si n[eé]cessaire|si besoin|le cas [eé]ch[eé]ant|if needed|if necessary|as needed)\b)",
    re.I,
)


def _typed_material_row(runs: list[dict[str, Any]]) -> dict[str, Any]:
    if not isinstance(runs, list) or not runs:
        raise ValueError("Source preparation requires its original text runs")
    typed = [r for r in runs if r.get("role") in _SOURCE_ITEM_ROLES]
    if not typed:
        # Preserve guide/Quest headings as grouped context, never objects.
        return {"kind": "context", "runs": runs}
    kinds = {str(r["role"]) for r in typed}
    if len(typed) != 1 or len(kinds) != 1 or any(
        run.get("role") in {"monster", "boss", "npc", "quest", "achievement", "position"}
        for run in runs
    ):
        # Cannot prove a single item and quantity from one mixed source
        # paragraph: preserve the authored phrase, but do not count it.
        return {"kind": "context", "runs": runs}
    item_name = str(typed[0]["text"]).strip()
    if not item_name:
        raise ValueError("Source typed object has empty display identity")
    item_index = runs.index(typed[0])
    prefix = "".join(str(r["text"]) for r in runs[:item_index])
    # An alternative or qualified prefix is not a proven exact amount.
    quantity = (_QUANTITY_PREFIX.fullmatch(prefix)
                or _DIRECT_QUANTITY_PREFIX.fullmatch(prefix))
    suffix = "".join(str(r["text"]) for r in runs[item_index + 1:])
    if _UNCERTAIN_QUANTITY_SUFFIX.search(suffix):
        quantity = None
    return {
        "kind": next(iter(kinds)),
        "name": item_name,
        "quantity": int(quantity.group(1)) if quantity and int(quantity.group(1)) > 0 else None,
        "item_id": typed[0].get("entity_id"),
        "optional": bool(_OPTIONAL_WORDS.search(prefix) or _OPTIONAL_WORDS.search(suffix)),
        "runs": runs,
    }


def is_explicit_source_material_row(runs: list[dict[str, Any]]) -> bool:
    """Recognize a direct authored preparation amount, outside a material list."""
    if not runs or _typed_material_row(runs)["kind"] not in _SOURCE_ITEM_ROLES:
        return False
    index = next(i for i, run in enumerate(runs) if run.get("role") in _SOURCE_ITEM_ROLES)
    prefix = "".join(str(run["text"]) for run in runs[:index])
    return _DIRECT_QUANTITY_PREFIX.fullmatch(prefix) is not None


def authored_material_rows(cards: Any) -> tuple[dict[str, Any], ...]:
    """Project only explicitly indexed material blocks, with original runs."""
    rows: list[dict[str, Any]] = []
    for card in cards:
        indexes = card.get("manual_preparation_block_indexes") or ()
        if not indexes:
            continue
        step = (card.get("manual_runtime_metadata") or {}).get("source_step") or {}
        actions = step.get("actions") or ()
        if not isinstance(actions, list) or len(actions) != 1:
            raise ValueError("Source material indexes require one authored action")
        blocks = actions[0].get("rich_blocks")
        if not isinstance(blocks, list):
            raise ValueError("Missing immutable source rich blocks")
        for index in indexes:
            if type(index) is not int or not 0 <= index < len(blocks):
                raise ValueError("Unverified material index")
            block = blocks[index]
            if block.get("type") in {"paragraph", "heading"}:
                rows.append(_typed_material_row(block["runs"]))
            elif block.get("type") == "checklist":
                for item in block["items"]:
                    runs = item.get("runs") or [
                        {"text": item["text"], "role": "plain"}
                    ]
                    rows.append(_typed_material_row(runs))
            else:
                raise ValueError("Unrenderable source material block")
    return tuple(rows)


def source_preparation_notes(
    cards: Any, *, source_rows: tuple[dict[str, Any], ...] | None = None,
) -> tuple[tuple[int, list[dict[str, Any]]], ...]:
    """Retain authored context and qualified rows beside the aggregated list.

    Suppress unqualified lines only when the global list represents their
    quantity. Keep all authored lines for an item with an unverified total.
    """
    if source_rows is None:
        cards = tuple(cards)
        source_rows = global_source_material_rows(cards)
    represented_ids = {row["item_id"] for row in source_rows if row["verified_quantity"]}
    notes: list[tuple[int, list[dict[str, Any]]]] = []
    for source_index, card in enumerate(cards):
        for row in authored_material_rows((card,)):
            runs = row["runs"]
            typed = [run for run in runs if run.get("role") in _SOURCE_ITEM_ROLES]
            if row["kind"] != "context" and len(typed) == 1:
                index = runs.index(typed[0])
                suffix = "".join(str(run["text"]) for run in runs[index + 1:])
                if (row["quantity"] is not None
                        and row["item_id"] in represented_ids and not suffix.strip()):
                    continue
            notes.append((source_index, runs))
    return tuple(notes)


def global_source_material_rows(cards: Any) -> tuple[dict[str, Any], ...]:
    """One global row per verified Ganymède item ID, never per Quest or step.

    Quantities sum only for explicit non-optional mentions, and an unknown
    quantity never becomes 1. A missing ID stays individually identifiable
    only as an unverified row; names are not trusted identifiers.
    """
    original = authored_material_rows(cards)
    grouped: dict[int, dict[str, Any]] = {}
    untyped: list[dict[str, Any]] = []
    for row in original:
        if row["kind"] == "context":
            continue  # Source headings/Quest titles belong in the author text.
        optional = row["optional"]
        item_id = row.get("item_id")
        if type(item_id) is not int or item_id <= 0:
            untyped.append({
                "item_id": None, "kind": row["kind"], "name": row["name"],
                "quantity": None, "verified_quantity": False,
                "optional": optional,
            })
            continue
        if item_id not in grouped:
            grouped[item_id] = {
                "item_id": item_id, "kind": row["kind"],
                "name": row["name"], "quantity": 0,
                "verified_quantity": True, "optional": True,
            }
        current = grouped[item_id]
        if current["name"] != row["name"]:
            # Same verified ID takes precedence over an alternative spelling.
            # Never present the author's two labels as two different objects.
            pass
        if not optional:
            current["optional"] = False
            if row["quantity"] is None:
                current["verified_quantity"] = False
            elif current["verified_quantity"]:
                current["quantity"] += row["quantity"]
    return tuple(
        {**entry,
         "verified_quantity": entry["verified_quantity"] and not entry["optional"],
         "quantity": (
             entry["quantity"] if entry["verified_quantity"] and not entry["optional"]
             else None
         )}
        for entry in grouped.values()
    ) + tuple(untyped)

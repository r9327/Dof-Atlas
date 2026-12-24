"""Strict, Qt-free contract for *authorized* source-authored guide blocks.

The original block order, text, colors-as-roles, checkboxes, links and image
bytes are data, not instructions to be summarized. This module does not fetch
remote guides or infer copyrights/permissions from a public URL.
"""
from __future__ import annotations

import base64
import binascii
import hashlib
import re
from urllib.parse import urlsplit
from typing import Any

from app.core.entity_link_categories import (
    ENTITY_LINK_CATEGORIES, GUIDE_SOURCE_HIGHLIGHT_CATEGORIES,
)

_MAX_BLOCKS = 128
_MAX_TEXT_CHARS = 16000
_MAX_IMAGE_BYTES = 2 * 1024 * 1024
_MAX_CHECK_ITEMS = 128
PLACE_ROLE = "place"  # a position of another world, or of an unsure one: read, never copied
REVIEW_ROLE = "review"  # the "*" of a line to review; "why" says what is missing
_ROLES = frozenset((
    *ENTITY_LINK_CATEGORIES, *GUIDE_SOURCE_HIGHLIGHT_CATEGORIES,
    "plain", "warning", PLACE_ROLE, REVIEW_ROLE,
))
SOURCE_ENTITY_ID_ROLES = frozenset({
    "item", "equipment", "quest", "achievement", "npc", "monster", "boss", "dungeon",
})
_MIMES = frozenset(("image/png", "image/jpeg", "image/webp"))
_SHA256 = re.compile(r"[0-9a-f]{64}\Z")
_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,119}\Z")


# Move only unambiguous reward declarations; mixed gameplay stays in the fiche.
_REWARD_LEAD = re.compile(
    r"^\s*(?:r[eé]compenses?\s*:|rewards?\s*:|"
    r"vous\s+(?:recevrez|obtiendrez|gagnerez)\s+|"
    r"you\s+will\s+(?:receive|obtain|earn)\s+)", re.I,
)
_REWARD_AMOUNT = re.compile(
    r"^\s*[0-9][0-9 \u00a0\u202f]*\s*(?:kamas?|xp|points? d['’]exp[eé]rience|"
    r"experience points?|achievement points?|points? de succ[eè]s)\s*\.?\s*$", re.I,
)
_REWARD_ITEM_AMOUNT = re.compile(r"^\s*(?:[0-9]{1,9}\s*[x×]?\s*)?$", re.I)


def source_reward_block_indexes(blocks: list[dict[str, Any]]) -> list[int]:
    """Index explicit source rewards, without inferring quantities or gameplay."""
    def runs_for(block: dict[str, Any]) -> list[dict[str, Any]]:
        return block["runs"] if block.get("type") in {"paragraph", "heading"} else []

    def reward_value(runs: list[dict[str, Any]], lead_length: int = 0) -> bool:
        text = "".join(run["text"] for run in runs)
        if _REWARD_AMOUNT.fullmatch(text[lead_length:]):
            return all(run.get("role", "plain") not in SOURCE_ENTITY_ID_ROLES
                       for run in runs)
        typed = [i for i, run in enumerate(runs)
                 if run.get("role") in SOURCE_ENTITY_ID_ROLES]
        if len(typed) != 1:
            return False
        index = typed[0]
        if runs[index].get("role") not in {"item", "equipment"}:
            return False
        prefix = "".join(run["text"] for run in runs[:index])
        suffix = "".join(run["text"] for run in runs[index + 1:])
        return (len(prefix) >= lead_length
                and _REWARD_ITEM_AMOUNT.fullmatch(prefix[lead_length:]) is not None
                and suffix.strip() in {"", "."})

    def reward_row(block: dict[str, Any]) -> bool:
        if block.get("type") == "checklist":
            return bool(block["items"]) and all(
                reward_value(item.get("runs") or [{"text": item["text"]}])
                for item in block["items"]
            )
        return reward_value(runs_for(block))

    picked: list[int] = []
    for index, block in enumerate(blocks):
        runs = runs_for(block)
        text = "".join(run["text"] for run in runs)
        lead = _REWARD_LEAD.match(text)
        if lead is None:
            continue
        if reward_value(runs, lead.end()):
            picked.append(index)
        elif not text[lead.end():].strip() and text.rstrip().endswith(":"):
            end = index + 1
            while end < len(blocks) and reward_row(blocks[end]):
                end += 1
            if end > index + 1:
                picked.extend(range(index, end))
    return sorted(set(picked))


class GuideRichContentError(ValueError):
    """Rich source content cannot be represented without losing evidence."""


def _nonempty(value: Any, label: str) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > _MAX_TEXT_CHARS:
        raise GuideRichContentError(f"{label}: nonempty bounded source text required")
    return value


def _link(url: Any, label: str) -> None:
    if not isinstance(url, str) or len(url) > 2048 or any(c.isspace() for c in url):
        raise GuideRichContentError(f"{label}: unsafe source link")
    try:
        parts = urlsplit(url)
        host = parts.hostname
        username = parts.username
        password = parts.password
        port = parts.port
    except ValueError as exc:
        raise GuideRichContentError(f"{label}: malformed HTTPS source link") from exc
    if (parts.scheme != "https" or not host or username or password
            or (port is not None and not 1 <= port <= 65535)):
        raise GuideRichContentError(f"{label}: HTTPS source link required")


def _runs(raw: Any, label: str) -> str:
    if not isinstance(raw, list) or not 1 <= len(raw) <= 256:
        raise GuideRichContentError(f"{label}: ordered text runs required")
    chunks: list[str] = []
    for i, run in enumerate(raw):
        field = f"{label}[{i}]"
        if not isinstance(run, dict) or set(run) - {"text", "role", "href", "entity_id", "entity_id_origin", "why"}:
            raise GuideRichContentError(f"{field}: unknown inline source fields")
        text = run.get("text")
        # Separately styled spaces are significant in an exact source export.
        if not isinstance(text, str) or not text or len(text) > _MAX_TEXT_CHARS:
            raise GuideRichContentError(f"{field}.text: nonempty source span required")
        role = run.get("role", "plain")
        if not isinstance(role, str) or role not in _ROLES:
            raise GuideRichContentError(f"{field}.role: unmapped Dev UI role")
        if (role == REVIEW_ROLE) != ("why" in run) or not isinstance(run.get("why", ""), str):
            raise GuideRichContentError(f"{field}.why: a review mark, and only it, carries its reason")
        if "href" in run:
            _link(run["href"], f"{field}.href")
        if "entity_id" in run and (
            role not in SOURCE_ENTITY_ID_ROLES
            or type(run["entity_id"]) is not int
            or not 0 < run["entity_id"] <= 2**31 - 1
        ):
            raise GuideRichContentError(f"{field}.entity_id: bounded typed source entity ID required")
        if "entity_id_origin" in run and (
            "entity_id" not in run or run["entity_id_origin"] != "local_exact_name"
        ):
            raise GuideRichContentError(f"{field}.entity_id_origin: invalid derived identity provenance")
        chunks.append(text)
    plain = "".join(chunks)
    if len(plain) > _MAX_TEXT_CHARS:
        raise GuideRichContentError(f"{label}: source text exceeds limit")
    return plain


def image_bytes(block: dict[str, Any], label: str = "image") -> bytes:
    """Verify embedded source media, including MIME signature, without I/O."""
    mime = block.get("mime")
    digest = block.get("sha256")
    encoded = block.get("data_base64")
    if (not isinstance(mime, str) or mime not in _MIMES
            or not isinstance(digest, str) or not _SHA256.fullmatch(digest)):
        raise GuideRichContentError(f"{label}: typed media and SHA-256 required")
    if not isinstance(encoded, str) or len(encoded) > (_MAX_IMAGE_BYTES * 4 // 3 + 8):
        raise GuideRichContentError(f"{label}: source media exceeds size limit")
    try:
        data = base64.b64decode(encoded, validate=True)
    except (ValueError, binascii.Error) as exc:
        raise GuideRichContentError(f"{label}: invalid media encoding") from exc
    if not data or len(data) > _MAX_IMAGE_BYTES:
        raise GuideRichContentError(f"{label}: invalid media size")
    valid_signature = (
        (mime == "image/png" and data.startswith(b"\x89PNG\r\n\x1a\n"))
        or (mime == "image/jpeg" and data.startswith(b"\xff\xd8\xff"))
        or (mime == "image/webp" and data.startswith(b"RIFF")
            and data[8:12] == b"WEBP")
    )
    if not valid_signature or hashlib.sha256(data).hexdigest() != digest:
        raise GuideRichContentError(f"{label}: media format or digest mismatch")
    return data


def validate_source_rich_blocks(raw: Any, action_text: str, label: str) -> None:
    """Reject loss, unsupported HTML and mismatched source action text.

    Rich blocks replace the generic action prose when present. The *first*
    paragraph must reproduce the exact raw action text, not a rewrite.
    Remaining blocks follow in source order and may carry additional authored
    paragraphs, checklists and embedded immutable images.
    """
    if not isinstance(raw, list) or not 1 <= len(raw) <= _MAX_BLOCKS:
        raise GuideRichContentError(f"{label}: nonempty bounded source blocks required")
    seen_checks: set[str] = set()
    for i, block in enumerate(raw):
        field = f"{label}[{i}]"
        if not isinstance(block, dict):
            raise GuideRichContentError(f"{field}: source block object required")
        kind = block.get("type")
        if not isinstance(kind, str):
            raise GuideRichContentError(f"{field}: source block type must be text")
        if kind in {"paragraph", "heading"}:
            allowed = {"type", "runs"} | ({"level"} if kind == "heading" else set())
            if set(block) != ({"type", "runs"} | ({"level"} if "level" in block else set())) or set(block) - allowed:
                raise GuideRichContentError(f"{field}: unexpected source text fields")
            if kind == "heading" and (
                type(block.get("level", 2)) is not int
                or block.get("level", 2) not in (1, 2, 3)
            ):
                raise GuideRichContentError(f"{field}: invalid source heading level")
            plain = _runs(block.get("runs"), f"{field}.runs")
            if i == 0 and (kind != "paragraph" or plain != action_text):
                raise GuideRichContentError(
                    f"{field}: first paragraph must match original action text exactly"
                )
        elif kind == "checklist":
            if set(block) != {"type", "items"}:
                raise GuideRichContentError(f"{field}: unexpected checklist fields")
            items = block["items"]
            if not isinstance(items, list) or not 1 <= len(items) <= _MAX_CHECK_ITEMS:
                raise GuideRichContentError(f"{field}: source checkbox items required")
            for j, item in enumerate(items):
                item_label = f"{field}.items[{j}]"
                if (not isinstance(item, dict)
                        or set(item) not in (
                            {"id", "text", "checked"},
                            {"id", "text", "checked", "runs"},
                        )):
                    raise GuideRichContentError(f"{item_label}: exact checkbox schema required")
                item_id = item["id"]
                if (not isinstance(item_id, str) or not _ID.fullmatch(item_id)
                        or item_id in seen_checks):
                    raise GuideRichContentError(f"{item_label}: duplicate/invalid checkbox id")
                seen_checks.add(item_id)
                _nonempty(item["text"], f"{item_label}.text")
                if "runs" in item and _runs(
                    item["runs"], f"{item_label}.runs"
                ) != item["text"]:
                    raise GuideRichContentError(
                        f"{item_label}: linked checkbox text differs from original"
                    )
                if type(item["checked"]) is not bool:
                    raise GuideRichContentError(f"{item_label}: boolean checked required")
        elif kind == "image":
            if set(block) != {"type", "alt", "mime", "sha256", "data_base64"}:
                raise GuideRichContentError(f"{field}: exact embedded image schema required")
            _nonempty(block["alt"], f"{field}.alt")
            image_bytes(block, field)
        else:
            raise GuideRichContentError(
                f"{field}: unsupported rich block {kind!r}; refuse lossy import"
            )
    first = raw[0]
    if first.get("type") != "paragraph":
        raise GuideRichContentError(f"{label}: original action paragraph missing")


__all__ = [
    "GuideRichContentError", "image_bytes", "validate_source_rich_blocks",
]

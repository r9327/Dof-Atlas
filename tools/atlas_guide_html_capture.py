"""Offline conversion of *authorized saved* Ganymède pages to Atlas source JSON.

No network requests, permissions inference, text summarization, live route
activation or Qt. Every saved HTML article is exactly one authored Atlas step.
An incomplete paginated capture is rejected instead of padded with guesses.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
from contextlib import contextmanager
from html.parser import HTMLParser
import json
from pathlib import Path
import re
from typing import Any
from types import SimpleNamespace
from urllib.parse import urljoin, urlsplit

from app.modules.encyclopedia.services.guide_shared_route_contract import (
    project_authorized_guide,
)
from app.modules.encyclopedia.services.guide_source_rich_blocks import (
    SOURCE_ENTITY_ID_ROLES, source_reward_block_indexes,
)
from app.modules.encyclopedia.services.guide_source_preparation_rows import (
    is_explicit_source_material_row,
)
from tools.atlas_guide_importer import _load_strict_json

TOOL_SPEC = {
    "schema_version": 1,
    "id": "atlas-guide-html-capture",
    "role": "guide_authorized_source_capture",
    "capabilities": ["guide", "conversion"],
    "modes": ["offline_html", "dry_run", "explicit_source_export"],
    "cost_hint": "low",
    "side_effects": "artifact_output",
    "structured_output": True,
    "canonical": False,
    "recommended_tests": ["tests.test_atlas_guide_html_capture"],
    "target_scopes": ["encyclopedia_guide"],
}

_MAX_HTML_PAGE_BYTES = 16 * 1024 * 1024
_VOID = frozenset(("img", "input", "br", "hr", "meta", "link", "source", "wbr"))
_STEP = re.compile(r"step-([1-9][0-9]*)\Z")
_COORD = re.compile(r"\[\s*(-?[0-9]{1,5})\s*,\s*(-?[0-9]{1,5})\s*\]")
_MIME = {"image/png": ".png", "image/jpeg": ".jpg", "image/webp": ".webp"}
_SIG = {
    "image/png": lambda b: b.startswith(b"\x89PNG\r\n\x1a\n"),
    "image/jpeg": lambda b: b.startswith(b"\xff\xd8\xff"),
    "image/webp": lambda b: b.startswith(b"RIFF") and b[8:12] == b"WEBP",
}
_ALLOWED_ROLES = SOURCE_ENTITY_ID_ROLES | {"position"}
# Inline entity glyphs are not screenshots. Ganymède uses dungeon icons too.
_DECORATIVE_TAG_IMAGE_ALTS = frozenset(
    {"item", "quest", "monster", "GuideStep", "boss", "dungeon"}
)
# Source CSS is interpreted as semantic highlights, not copied into Qt.
# Any unknown author color is BLOCKED rather than silently flattened.
_GANYMEDE_COLOR_ROLES = {
    "rgb(98,172,255)": "source-blue",
    "rgb(255,255,0)": "source-yellow",
    "rgb(255,255,255)": "source-white",
    "rgb(5,160,69)": "source-green",
    "rgb(250,0,0)": "source-red",
}


class SourceCaptureError(ValueError):
    """The saved page cannot be projected without silent content loss."""


class _Node:
    def __init__(self, tag: str, attrs: dict[str, str] | None = None):
        self.tag = tag
        self.attrs = attrs or {}
        self.children: list[_Node | str] = []
        self.source_href = ""
        self.duplicate_attrs: set[str] = set()
        self.resolved_entity_id: int | None = None


class _DOM(HTMLParser):
    def __init__(self, source: str):
        super().__init__(convert_charrefs=True)
        self.root = _Node("root")
        self.stack = [self.root]
        self.feed(source)
        self.close()

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        node = _Node(tag, {k: v or "" for k, v in attrs})
        seen_attrs: set[str] = set()
        for key, _value in attrs:
            if key in seen_attrs:
                node.duplicate_attrs.add(key)
            seen_attrs.add(key)
        # Keep the first authored value, matching HTML parsing rules.
        # A captured article with duplicate attributes is still rejected.
        if node.duplicate_attrs:
            node.attrs = {}
            for key, value in attrs:
                node.attrs.setdefault(key, value or "")
        node.source_href = (node.attrs.get("href", "") if tag == "a" else "") or self.stack[-1].source_href
        self.stack[-1].children.append(node)
        if tag not in _VOID:
            self.stack.append(node)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.handle_starttag(tag, attrs)
        if tag not in _VOID:
            self.stack.pop()

    def handle_endtag(self, tag: str) -> None:
        for i in range(len(self.stack) - 1, 0, -1):
            if self.stack[i].tag == tag:
                del self.stack[i:]
                return

    def handle_data(self, data: str) -> None:
        self.stack[-1].children.append(data)


def _desc(node: _Node):
    for child in node.children:
        if isinstance(child, _Node):
            yield child
            yield from _desc(child)


def _source_icon_container(node: _Node) -> bool:
    marker = node.attrs.get("data-type")
    return (
        marker == "custom-tag" and node.attrs.get("type") in _ALLOWED_ROLES | {"dungeon"}
        or marker == "guide-step"
    )


def _source_media_nodes(node: _Node, *, icon: bool = False, inline: bool = False):
    """One authored-media inventory for capture, preflight and live diagnostics."""
    icon = icon or _source_icon_container(node)
    inline = inline or node.tag in {"p", "h1", "h2", "h3", "h4", "li"}
    if node.tag == "img":
        if not icon and not (inline and node.attrs.get("alt") in _DECORATIVE_TAG_IMAGE_ALTS):
            yield node
        return
    for child in node.children:
        if isinstance(child, _Node):
            yield from _source_media_nodes(child, icon=icon, inline=inline)


def _source_media_url(src: str) -> str:
    """Resolve an explicit same-origin relative image; never infer a host."""
    if src.startswith("/") and not src.startswith("//"):
        src = urljoin("https://ganymede-app.com", src)
    try:
        parts = urlsplit(src)
        port = parts.port
    except ValueError as exc:
        raise SourceCaptureError("unsupported external image URL") from exc
    if (parts.scheme != "https" or not parts.hostname
            or parts.username is not None or parts.password is not None
            or (port is not None and not 1 <= port <= 65535)
            or any(c.isspace() for c in src)):
        raise SourceCaptureError("unsupported external image URL")
    return src


def _plain(node: _Node) -> str:
    return "".join(
        child if isinstance(child, str) else _plain(child)
        for child in node.children
        if isinstance(child, str) or child.tag != "img"
    )


def _source_entity_href(node: _Node) -> str:
    """Find an authored anchor that covers the typed entity's whole label."""
    if node.source_href:
        return node.source_href
    anchors = [child for child in _desc(node)
               if child.tag == "a" and child.attrs.get("href")]
    if len(anchors) == 1 and _plain(anchors[0]).split() == _plain(node).split():
        return anchors[0].attrs["href"]
    return ""


def _dofusdb_entity_link(href: str) -> tuple[str, str] | None:
    """Only the canonical HTTPS DofusDB entity paths carry typed identity."""
    if not href or any(c.isspace() or ord(c) < 32 for c in href):
        return None
    try:
        parts = urlsplit(href)
    except ValueError:
        return None  # General link validation belongs to _runs.
    if (parts.scheme != "https" or parts.netloc.lower() not in {
            "dofusdb.fr", "www.dofusdb.fr"
    }):
        return None
    match = re.fullmatch(
        r"/(?:fr|en)/database/(quest|achievement|item|object|npc|monster)/([0-9]+)/?",
        parts.path,
    )
    if match is None:
        return None
    return {"object": "item"}.get(match[1], match[1]), match[2]


def _bare_dofusdb_entity_role(node: _Node) -> str | None:
    """A plain authored entity anchor, not a second copy of a typed tag."""
    if node.tag != "a" or any(
        child.attrs.get("data-type") in {"custom-tag", "guide-step"}
        for child in _desc(node)
    ):
        return None
    linked = _dofusdb_entity_link(node.attrs.get("href", ""))
    return linked[0] if linked else None


def _authored_entity_id(role: str, raw_id: str, href: str = "") -> int | None:
    """Prefer the explicit ID, then a matching typed DofusDB link.

    Never use a number from an unrelated URL, a different entity namespace,
    or an invalid explicit ID. A contradictory authored link is blocking.
    """
    def bounded(value: str) -> int:
        if (len(value) > 10 or not value.isascii() or not value.isdigit()
                or not 0 < int(value) <= 2**31 - 1):
            raise SourceCaptureError("invalid typed entity ID")
        return int(value)

    explicit = bounded(raw_id) if raw_id else None
    link_identity = _dofusdb_entity_link(href)
    if link_identity is None:
        return explicit
    link_role, linked_id = link_identity
    expected = {"equipment": "item", "boss": "monster"}.get(role, role)
    if link_role != expected:
        raise SourceCaptureError("conflicting typed entity link role")
    linked = bounded(linked_id)
    if explicit is not None and explicit != linked:
        raise SourceCaptureError("conflicting typed entity link ID")
    return explicit if explicit is not None else linked


def _validate_typed_child_links(node: _Node, role: str, entity_id: int | None) -> None:
    """Check partial anchors without using them to establish authored identity."""
    def anchors(parent: _Node):
        for child in parent.children:
            if isinstance(child, str):
                continue
            if child.attrs.get("data-type") in {"custom-tag", "guide-step"}:
                continue  # A separate typed entity owns its own links.
            if child.tag == "a" and _bare_dofusdb_entity_role(child) is not None:
                yield child.attrs["href"]
            yield from anchors(child)

    known = entity_id
    for link in anchors(node):
        known = _authored_entity_id(role, str(known) if known is not None else "", link)
    # A partial link may detect a conflict, but cannot supply an ID to the caller.


def _runs(node: _Node) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []

    def append(value: str, role: str, href: str | None,
               entity_id: int | None = None,
               id_origin: str | None = None) -> None:
        if not value:
            return
        run = {"text": value, "role": role}
        if href:
            run["href"] = href
        if entity_id is not None and role in SOURCE_ENTITY_ID_ROLES:
            run["entity_id"] = entity_id
            if id_origin is not None:
                run["entity_id_origin"] = id_origin
        if result and {k: v for k, v in result[-1].items() if k != "text"} == {
            k: v for k, v in run.items() if k != "text"
        }:
            result[-1]["text"] += value
        else:
            result.append(run)

    def walk(current: _Node, role: str = "plain", href: str | None = None,
             icon: bool = False, entity_id: int | None = None,
             id_origin: str | None = None, typed_parent: bool = False) -> None:
        if current.tag in {"script", "style", "iframe", "video", "canvas"}:
            raise SourceCaptureError(f"unsupported source element <{current.tag}>")
        raw_style = current.attrs.get("style", "")
        if raw_style:
            for declaration in raw_style.split(";"):
                if not declaration.strip():
                    continue
                name, sep, value = declaration.partition(":")
                if not sep or name.strip().lower() != "color":
                    raise SourceCaptureError(
                        "unmapped source inline CSS: refuse style loss"
                    )
                normalized = re.sub(r"\s+", "", value).lower()
                highlight_role = _GANYMEDE_COLOR_ROLES.get(normalized)
                if highlight_role is None:
                    raise SourceCaptureError(
                        f"unmapped source text color: {value.strip()}"
                    )
                if entity_id is not None and role in SOURCE_ENTITY_ID_ROLES:
                    # One semantic run cannot represent two competing roles.
                    # Block rather than silently erase its verified identity.
                    raise SourceCaptureError("nested source color conflicts with typed entity identity")
                role = highlight_role
        marker = current.attrs.get("data-type", "")
        icon = icon or _source_icon_container(current)
        if marker == "custom-tag":
            typed = current.attrs.get("type", "")
            if typed not in _ALLOWED_ROLES:
                # The known untyped dungeon glyph is display-only. Any
                # unknown tag or authored dungeon ID needs a real role owner
                # before conversion can preserve its identity.
                if typed != "dungeon" or current.attrs.get("dofusdbid"):
                    raise SourceCaptureError(f"unsupported typed entity role: {typed!r}")
            if typed in _ALLOWED_ROLES:
                role = typed
                # A nested entity must not inherit the enclosing entity's ID.
                entity_id = None
                id_origin = None
                if typed in SOURCE_ENTITY_ID_ROLES:
                    entity_id = _authored_entity_id(
                        typed, current.attrs.get("dofusdbid", ""),
                        _source_entity_href(current) or href or "",
                    )
                    if entity_id is None and current.resolved_entity_id is not None:
                        entity_id = current.resolved_entity_id
                        id_origin = "local_exact_name"
                    _validate_typed_child_links(current, typed, entity_id)
        if current.tag == "a":
            link = current.attrs.get("href", "")
            if link:
                # Ganymède uses relative internal guide-step links. Resolve
                # them against its fixed HTTPS origin, never against the
                # user's machine or a caller-supplied arbitrary base.
                if link.startswith("/") and not link.startswith("//"):
                    link = urljoin("https://ganymede-app.com", link)
                parts = urlsplit(link)
                if (parts.scheme != "https" or not parts.hostname
                        or parts.username or parts.password):
                    raise SourceCaptureError(f"unsupported source link {link!r}")
                href = link
                bare_role = _bare_dofusdb_entity_role(current)
                if (bare_role is not None and not typed_parent
                        and marker not in {"custom-tag", "guide-step"}
                        and role not in _ALLOWED_ROLES):
                    if role != "plain":
                        raise SourceCaptureError("source color conflicts with typed entity link identity")
                    role = bare_role
                    entity_id = _authored_entity_id(role, "", href)
                    id_origin = None
        if current.tag == "img":
            if not icon and current.attrs.get("alt") not in {
                *_DECORATIVE_TAG_IMAGE_ALTS,
            }:
                raise SourceCaptureError("inline image needs a separate captured media block")
            return
        if current.tag == "input":
            return
        if current.tag == "br":
            append("\u2028", role, href, entity_id, id_origin)
            return
        for child in current.children:
            if isinstance(child, str):
                append(child, role, href, entity_id, id_origin)
            else:
                walk(child, role, href, icon, entity_id, id_origin,
                     typed_parent or marker in {"custom-tag", "guide-step"})

    walk(node)
    # HTML indentation is not authored prose: browsers collapse formatting
    # whitespace. Keep inline roles/links while matching visible text.
    # The explicit <br> sentinel remains a real Atlas line break.
    normalized: list[dict[str, Any]] = []
    for original in result:
        entry = dict(original)
        entry["text"] = re.sub(
            r"\s+", " ", entry["text"].replace("\u2028", "\x00")
        ).replace("\x00", "\n")
        if not normalized:
            entry["text"] = entry["text"].lstrip(" ")
        elif normalized[-1]["text"].endswith(" "):
            entry["text"] = entry["text"].lstrip(" ")
        if entry["text"].lstrip(" ").startswith((".", ",", ":", ";", "!", "?")):
            if normalized:
                normalized[-1]["text"] = normalized[-1]["text"].rstrip(" ")
            entry["text"] = entry["text"].lstrip(" ")
        if entry["text"]:
            normalized.append(entry)
    if normalized:
        normalized[-1]["text"] = normalized[-1]["text"].rstrip(" ")
    return [entry for entry in normalized if entry["text"]]


def _media(node: _Node, assets: dict[str, Path]) -> dict[str, Any]:
    src = node.attrs.get("src", "")
    # Many authored guide images have an empty HTML alt. This fallback is
    # accessibility-only, never displayed as original author instructions.
    alt = node.attrs.get("alt", "").strip() or "Illustration sans légende source"
    if src.startswith("data:"):
        match = re.fullmatch(r"data:(image/(?:png|jpeg|webp));base64,([A-Za-z0-9+/=]+)", src)
        if not match:
            raise SourceCaptureError("image data URL is unsupported or malformed")
        mime, encoded = match.groups()
        if len(encoded) > (2 * 1024 * 1024 * 4 // 3 + 8):
            raise SourceCaptureError("oversized source image encoding")
        try:
            data = base64.b64decode(encoded, validate=True)
        except (ValueError, base64.binascii.Error) as exc:
            raise SourceCaptureError("invalid source image bytes") from exc
    else:
        src = _source_media_url(src)
        path = assets.get(src)
        if path is None:
            raise SourceCaptureError(f"source image missing local authorized asset: {src}")
        if (path.is_symlink() or getattr(path, "is_junction", lambda: False)()
                or not path.is_file() or path.stat().st_size > 2 * 1024 * 1024):
            raise SourceCaptureError(f"invalid source media file for {src}")
        with path.open("rb") as stream:
            data = stream.read(2 * 1024 * 1024 + 1)
        suffix = path.suffix.lower()
        mime = next((name for name, ext in _MIME.items() if suffix == ext), None)
        if suffix == ".jpeg":
            mime = "image/jpeg"
        if mime is None:
            raise SourceCaptureError(f"unsupported source image format for {src}")
    if not data or len(data) > 2 * 1024 * 1024 or not _SIG[mime](data):
        raise SourceCaptureError(f"invalid or oversized source image: {src}")
    return {
        "type": "image", "alt": alt, "mime": mime,
        "sha256": hashlib.sha256(data).hexdigest(),
        "data_base64": base64.b64encode(data).decode("ascii"),
    }


def _split_inline_source_media(node: _Node, media_ids: set[int]):
    """Split a text block only at actual image boundaries, retaining wrappers.

    The output is still one authored source action/fiche. An image between
    two linked or styled fragments must not erase either fragment or
    reorder the image. Decorative inline entity glyphs remain inside runs.
    """
    if id(node) in media_ids:
        yield node
        return
    if node.tag in {"script", "style", "iframe", "video", "canvas"}:
        raise SourceCaptureError(f"unsupported source element <{node.tag}>")
    pending = _Node(node.tag, dict(node.attrs))
    pending.source_href = node.source_href
    pending.resolved_entity_id = node.resolved_entity_id
    for child in node.children:
        if isinstance(child, str):
            pending.children.append(child)
            continue
        for part in _split_inline_source_media(child, media_ids):
            if id(part) in media_ids:
                if pending.children:
                    yield pending
                yield part
                pending = _Node(node.tag, dict(node.attrs))
                pending.source_href = node.source_href
                pending.resolved_entity_id = node.resolved_entity_id
            else:
                pending.children.append(part)
    # Preserve empty inline elements such as explicit line breaks and glyphs.
    if pending.children or not node.children:
        yield pending


def _blocks(
    container: _Node, assets: dict[str, Path],
) -> tuple[list[dict[str, Any]], dict[int, int]]:
    result: list[dict[str, Any]] = []
    paragraph_indexes: dict[int, int] = {}
    check_index = 0

    def add(node: _Node) -> None:
        nonlocal check_index
        tag = node.tag
        if tag in {"script", "style", "iframe", "video", "canvas"}:
            raise SourceCaptureError(f"unsupported guide element <{tag}>")
        if tag in {"p", "h1", "h2", "h3", "h4"}:
            media_ids = {id(image) for image in _source_media_nodes(node)}
            fragments = (
                _split_inline_source_media(node, media_ids) if media_ids else (node,)
            )
            for fragment in fragments:
                if id(fragment) in media_ids:
                    result.append(_media(fragment, assets))
                    continue
                runs = _runs(fragment)
                if not "".join(run["text"] for run in runs).strip():
                    continue
                if tag == "p":
                    if not media_ids:
                        paragraph_indexes[id(node)] = len(result)
                    result.append({"type": "paragraph", "runs": runs})
                else:
                    result.append({"type": "heading", "level": min(int(tag[1]), 3), "runs": runs})
        elif tag == "img":
            result.append(_media(node, assets))
        elif tag in {"ul", "ol"}:
            entries = [child for child in node.children
                       if isinstance(child, _Node) and child.tag == "li"]
            if not entries:
                raise SourceCaptureError("source list has no items")
            if node.attrs.get("data-type") == "taskList":
                items: list[dict[str, Any]] = []
                for li in entries:
                    if li.attrs.get("data-checked") not in {"true", "false"}:
                        raise SourceCaptureError("source checklist state missing")
                    runs = _runs(li)
                    value = "".join(run["text"] for run in runs)
                    if not value.strip():
                        raise SourceCaptureError("empty source checklist entry")
                    check_index += 1
                    items.append({
                        "id": f"source-check-{check_index}",
                        "text": value, "checked": li.attrs.get("data-checked") == "true",
                        "runs": runs,
                    })
                result.append({"type": "checklist", "items": items})
            else:
                for li in entries:
                    runs = _runs(li)
                    if "".join(r["text"] for r in runs).strip():
                        result.append({"type": "paragraph", "runs": runs})
        else:
            for child in node.children:
                if isinstance(child, str):
                    if child.strip():
                        raise SourceCaptureError(f"unhandled source text inside <{tag}>")
                else:
                    add(child)

    for node in container.children:
        if isinstance(node, str):
            if node.strip():
                raise SourceCaptureError("source text outside a structured guide block")
        else:
            add(node)
    return result, paragraph_indexes



# Source-side semantic extraction is derived ONLY from explicit authored words
# and linked Ganymède entity IDs; never treat an arbitrary Quest checklist as
# a prerequisite. All prose/checklists remain on the original sheet unchanged.
_PRIOR_GUIDE = re.compile(
    r"(?:vous\s+(?:devez|devriez)\s+avoir\s+(?:fait|termin[eé])"
    r"|(?:you\s+)?(?:should|must)\s+have\s+completed)\b", re.I
)
_CONDITIONAL_PREREQUISITE = re.compile(
    r"\b(?:ou|or|si|if|unless|à\s+moins\s+(?:que|de)"
    r"|(?:au\s+moins\s+)?un(?:e)?\s+des|(?:at\s+least\s+)?one\s+of)\b", re.I,
)
_PRIOR_LISTS = {
    "quest": re.compile(r"(?:qu[eê]tes\s+suivantes|following\s+quests)", re.I),
    "achievement": re.compile(r"(?:succ[eè]s\s+suivants|following\s+achievements)", re.I),
}
_REQUIRED_LEVEL = re.compile(
    r"(?:il\s+est\s+n[eé]cessaire\s+d['’][eê]tre\s+niveau"
    r"|it\s+is\s+necessary\s+to\s+be\s+level)"
    r"\s+[1-9][0-9]{0,9}\b"
    r"(?:\s+(?:minimum|au minimum|ou plus|or higher|or above))?"
    r"(?:\s+(?:pour (?:finir|terminer|commencer|suivre|effectuer|r[eé]aliser|compl[eé]ter) "
    r"(?:ce (?:guide|parcours)|cette qu[eê]te)|"
    r"to (?:finish|complete|start|follow) this (?:guide|route|quest)))?"
    r"\s*\.?", re.I
)


_DIRECT_ENTITY_PREFIX = {
    "quest": re.compile(
        r"\s*(?:(?:vous\s+)?(?:devez|devriez)\s+avoir\s+(?:fait|termin[eé])"
        r"\s+(?:la\s+quête\s+)?|(?:you\s+)?(?:must|should)\s+have\s+completed"
        r"\s+(?:the\s+quest\s+)?)", re.I,
    ),
    "achievement": re.compile(
        r"\s*(?:(?:vous\s+)?(?:devez|devriez)\s+avoir\s+(?:fait|termin[eé])"
        r"\s+(?:le\s+succ[eè]s\s+)?|(?:you\s+)?(?:must|should)\s+have\s+completed"
        r"\s+(?:the\s+achievement\s+)?)", re.I,
    ),
}
_PREREQUISITE_GAMEPLAY_ROLES = frozenset({
    "monster", "boss", "npc", "item", "equipment", "position",
})
_CHECKLIST_ENTITY_PREFIX = {
    "quest": re.compile(r"\s*(?:(?:la\s+quête|the\s+quest)\s*)?", re.I),
    "achievement": re.compile(r"\s*(?:(?:le\s+succ[eè]s|the\s+achievement)\s*)?", re.I),
}


def _explicit_level_requirement(runs: list[dict[str, Any]]) -> str | None:
    """Only index a standalone level condition, not a mixed gameplay row."""
    content = " ".join("".join(run["text"] for run in runs).split())
    if (not _REQUIRED_LEVEL.fullmatch(content)
            or any(run.get("role") in (_PREREQUISITE_GAMEPLAY_ROLES | SOURCE_ENTITY_ID_ROLES)
                   for run in runs)
            or _ROUTE_ACTION.search(content)):
        return None
    return content


def _prerequisite_entity(
    runs: list[dict[str, Any]], *, direct: bool,
) -> tuple[str, int, str] | None:
    """A single typed quest or achievement, without mixed route instructions."""
    linked = [index for index, run in enumerate(runs)
              if run.get("role") in _DIRECT_ENTITY_PREFIX]
    if len(linked) != 1 or any(
        run.get("role") in _PREREQUISITE_GAMEPLAY_ROLES for run in runs
    ):
        return None
    index = linked[0]
    run = runs[index]
    role = run["role"]
    entity_id, name = run.get("entity_id"), run["text"].strip()
    if type(entity_id) is not int or not 0 < entity_id <= 2**31 - 1 or not name:
        return None
    prefix = "".join(value["text"] for value in runs[:index])
    suffix = "".join(value["text"] for value in runs[index + 1:])
    pattern = (_DIRECT_ENTITY_PREFIX if direct else _CHECKLIST_ENTITY_PREFIX)[role]
    if not pattern.fullmatch(prefix) or suffix.strip() not in {"", "."}:
        return None
    return role, entity_id, name


def _prerequisite_gate(role: str, entity_id: int, name: str) -> dict[str, Any]:
    label = "Quête" if role == "quest" else "Succès"
    return {"name": f"{label} à terminer : {name}",
            f"{role}_id": entity_id, "source_kind": f"{role}_prerequisite"}


def _conditional_prerequisite(node: _Node) -> bool:
    # Mask only typed entity labels, not arbitrary hyperlink text. The same
    # URL may be used for a guide title and for a separate conditional clause.
    # Inspect the authored DOM before rich runs coalesce adjacent equal links.
    def prose(current: _Node) -> str:
        marker = current.attrs.get("data-type")
        if (marker == "guide-step"
                or (marker == "custom-tag" and current.attrs.get("type") in SOURCE_ENTITY_ID_ROLES)
                or _bare_dofusdb_entity_role(current) is not None):
            return " "
        if current.tag in {"br", "img"}:
            return " "
        return "".join(child if isinstance(child, str) else prose(child)
                       for child in current.children)

    return bool(_CONDITIONAL_PREREQUISITE.search(prose(node)))


def _source_explicit_prerequisites(
    container: _Node, *, require_structured: bool,
) -> tuple[list[dict[str, Any]], set[int], set[int]]:
    """Index source-authored prerequisites, never invent or move source text."""
    items = [child for child in container.children if isinstance(child, _Node)]
    gates: list[dict[str, Any]] = []
    guide_paragraphs: set[int] = set()
    conditional_paragraphs: set[int] = set()
    known: set[tuple[str, int | str]] = set()

    def append(gate: dict[str, Any], identity: tuple[str, int | str]) -> None:
        if identity not in known:
            known.add(identity)
            gates.append(gate)

    for i, node in enumerate(items):
        if node.tag != "p":
            continue
        sentence = " ".join(_plain(node).split()).strip()
        if not sentence:
            continue
        level = (
            _explicit_level_requirement(_runs(node))
            if _REQUIRED_LEVEL.fullmatch(sentence) and not any(_source_media_nodes(node))
            else None
        )
        if level:
            append({"name": level, "source_kind": "explicit_level_requirement"},
                   ("level", level))
        if not _PRIOR_GUIDE.match(sentence) or any(_source_media_nodes(node)):
            continue
        runs = _runs(node)
        if _conditional_prerequisite(node):
            conditional_paragraphs.add(id(node))
            if require_structured:
                raise SourceCaptureError("conditional prerequisite cannot be represented as hard gates")
            continue
        direct_entity = _prerequisite_entity(runs, direct=True)
        if direct_entity:
            role, entity_id, name = direct_entity
            append(_prerequisite_gate(role, entity_id, name), (role, entity_id))
        if (_ROUTE_ACTION.search("".join(run["text"] for run in runs))
                or any(run.get("role") in _PREREQUISITE_GAMEPLAY_ROLES for run in runs)):
            continue
        # A guide prerequisite is explicit only with a typed guide-step link.
        for tag in _desc(node):
            if tag.attrs.get("data-type") != "guide-step":
                continue
            guide_id = tag.attrs.get("guideid", "")
            title = " ".join(_plain(tag).split()).strip()
            if (not guide_id or len(guide_id) > 10 or not guide_id.isascii()
                    or not guide_id.isdigit() or not 0 < int(guide_id) <= 2**31 - 1
                    or not title):
                raise SourceCaptureError("invalid typed guide prerequisite identity")
            href = _source_entity_href(tag)
            if href.startswith("/") and not href.startswith("//"):
                href = urljoin("https://ganymede-app.com", href)
            link = urlsplit(href)
            if (link.scheme != "https" or link.netloc.lower() != "ganymede-app.com"
                    or not re.fullmatch(rf"/guides/{int(guide_id)}/?", link.path)):
                raise SourceCaptureError("conflicting or missing typed guide prerequisite link")
            guide_paragraphs.add(id(node))
            append(
                {"name": f"Guide à terminer : {title}",
                 "guide_id": int(guide_id), "source_kind": "guide_dependency"},
                ("guide", int(guide_id)),
            )
        list_roles = {role for role, pattern in _PRIOR_LISTS.items()
                      if pattern.search(sentence)}
        if not list_roles:
            continue
        # Empty <p> elements are visual spacing. Find the immediately
        # following *authored* checklist, not a later unrelated objective.
        for later in items[i + 1:]:
            if later.tag == "p":
                if _plain(later).strip():
                    break
                continue
            if later.tag != "ul" or later.attrs.get("data-type") != "taskList":
                break
            for li in later.children:
                if not isinstance(li, _Node) or li.tag != "li":
                    continue
                runs = _runs(li)
                roles = {run.get("role") for run in runs}
                # A mixed checklist can contain conditional route actions
                # that do not name a prerequisite of the declared type.
                if roles & _PREREQUISITE_GAMEPLAY_ROLES and not roles & list_roles:
                    continue
                if _conditional_prerequisite(li):
                    if require_structured:
                        raise SourceCaptureError("conditional prerequisite cannot be represented as hard gates")
                    continue
                entity = _prerequisite_entity(runs, direct=False)
                if entity and entity[0] in list_roles:
                    role, entity_id, name = entity
                    append(_prerequisite_gate(role, entity_id, name), (role, entity_id))
            break
    return gates, guide_paragraphs, conditional_paragraphs



def _prerequisite_block_indexes(
    blocks: list[dict[str, Any]], gates: list[dict[str, Any]],
    guide_dependency_indexes: set[int],
    conditional_indexes: set[int],
) -> list[int]:
    """Display explicit prerequisite blocks in Prérequis, never twice.

    We preserve the original rich_blocks AND all source text. Only the
    presentation index moves the verified prerequisite paragraph/checklist
    out of Route; an unrecognized checklist remains a normal route line.
    """
    if not gates:
        return []
    result: list[int] = []
    level_names = {g.get("name") for g in gates
                   if g.get("source_kind") == "explicit_level_requirement"}
    entity_ids = {(role, g.get(f"{role}_id"))
                  for role in _DIRECT_ENTITY_PREFIX for g in gates
                  if g.get("source_kind") == f"{role}_prerequisite"}
    for index, block in enumerate(blocks):
        if block["type"] != "paragraph":
            continue
        content = "".join(run["text"] for run in block["runs"])
        if index in conditional_indexes:
            continue
        direct_entity = _prerequisite_entity(block["runs"], direct=True)
        if direct_entity and direct_entity[:2] in entity_ids:
            result.append(index)
        has_explicit_lead = (
            _explicit_level_requirement(block["runs"]) in level_names
            or index in guide_dependency_indexes
        )
        if (has_explicit_lead and not any(
                run.get("role") in _PREREQUISITE_GAMEPLAY_ROLES for run in block["runs"]
        ) and not _ROUTE_ACTION.search(content)):
            result.append(index)
        list_roles = {role for role, pattern in _PRIOR_LISTS.items()
                      if pattern.search(content)}
        if (entity_ids and _PRIOR_GUIDE.match(content)
                and list_roles
                and index + 1 < len(blocks)
                and blocks[index + 1]["type"] == "checklist"):
            # Standalone prerequisite Quest lists do not need a separate
            # guide dependency. Move only a completely identified checklist.
            # Mixed gameplay checklists stay in the authored route.
            entries = blocks[index + 1]["items"]

            def is_prerequisite_entry(entry: dict[str, Any]) -> bool:
                entity = _prerequisite_entity(entry.get("runs", ()), direct=False)
                return (entity is not None and entity[0] in list_roles
                        and entity[:2] in entity_ids)

            if (entries and all(is_prerequisite_entry(entry) for entry in entries)
                    and not any(run.get("role") in _PREREQUISITE_GAMEPLAY_ROLES
                                for run in block["runs"])
                    and not _ROUTE_ACTION.search(content)):
                result.extend((index, index + 1))
    return sorted(set(result))


# Explicit source-language section cues, never arbitrary item/quest mentions.
# Reused by all guides: no source ID or Cawotte-specific path is consulted.
_SOURCE_MATERIALS_START = re.compile(
    r"(?:pr[eé]voyez les ressources suivantes|v[eé]rifiez que vous avez "
    r"les [eé]quipements ci[- ]dessous|pr[eé]parez (?:les )?"
    r"(?:ressources|objets|[eé]quipements) suivant(?:s|es)|"
    r"prepare the following (?:resources|items|equipment)|"
    r"make sure you have the following equipment)", re.I,
)
_SOURCE_MATERIALS_END = re.compile(
    r"^\s*(?:ensuite\b|puis allez\b|continuez\b|rendez[- ]vous\b|"
    r"ensuite allez\b|then go\b|afterwards go\b|"
    r"r[eé]compenses?\s*:|rewards?\s*:|vous (?:recevrez|obtiendrez|gagnerez)\b|"
    r"you (?:will receive|will obtain|will earn)\b|"
    r"utilisez\b|donnez\b|remettez\b|[eé]quipez\b|use\b|give\b|equip\b)", re.I,
)
# Explicit gameplay after a delimiter/transition must stay on the route,
# including an item action embedded after an otherwise valid material row.
_ROUTE_ACTION = re.compile(
    r"(?:^|[\n.;:!?,]\s*|\b(?:puis|ensuite|then|afterwards)\s+)"
    r"\s*(?:(?:vous (?:devez|devrez)|il (?:faut|faudra))\s+(?:(?:d['’]abord|maintenant)\s+)?"
    r"(?:parler|combattre|affronter|tuer|vaincre|utiliser|donner|remettre|"
    r"[eé]quiper|r[eé]cup[eé]rer|ramasser|obtenir|r[eé]colter|cliquer|ouvrir|"
    r"activer|placer|[eé]changer|interagir|traverser|entrer|sortir|"
    r"vous rendre|aller|lancer|accepter|valider|commencer|inspecter|examiner|"
    r"retourner|revenir|suivre|monter|descendre|terminer|continuer|emprunter|franchir|poursuivre)|"
    r"parlez|combattez|affrontez|tuez|vainquez|utilisez|donnez|remettez|"
    r"[eé]quipez|r[eé]cup[eé]rez|ramassez|obtenez|r[eé]coltez|cliquez|ouvrez|"
    r"activez|placez|[eé]changez|interagissez|traversez|entrez|sortez|"
    r"rendez[- ]vous|allez|lancez|acceptez|validez|commencez|"
    r"inspectez|examinez|retournez|revenez|suivez|montez|descendez|terminez|continuez|empruntez|franchissez|poursuivez|"
    r"(?:(?:you (?:must|need to|have to|will need to)\s+)(?:(?:first|now)\s+)?)?"
    r"(?:talk|fight|defeat|use|give|equip|collect|pick up|open|activate|"
    r"interact|go|start|accept|inspect|examine|return|follow|complete|finish|"
    r"enter|leave|exit|cross|click|continue|head to|walk to))\b", re.I,
)
_SOURCE_GROUP_GATE = re.compile(
    r"^\s*(pr[eé]voyez l['’]aide de\s+([1-9]\d*)\s+personnages)"
    r"(\s*,\s*|\s*:\s*|\s*\.\s*)", re.I,
)


# Currency is not an inventory item and has no Dofus item ID. Only a complete,
# explicitly authored amount is movable; qualified or mixed instructions stay
# in the route. In preparation, the original rich text is rendered as a note.
_SOURCE_KAMAS = r"[1-9][0-9]*(?:[ \u00a0\u202f][0-9]{3})*\s+kamas?"
_SOURCE_KAMAS_ROW = re.compile(r"^\s*" + _SOURCE_KAMAS + r"\s*\.?\s*$", re.I)
_SOURCE_KAMAS_DIRECT = re.compile(
    r"^\s*(?:pr[eé]voyez|pr[eé]parez|apportez|munissez-vous de|bring|prepare)"
    r"\s+" + _SOURCE_KAMAS + r"\s*\.?\s*$", re.I,
)


def _source_explicit_material_indexes(
    blocks: list[dict[str, Any]], prerequisite_indexes: list[int],
) -> list[int]:
    """Index authored preparation with typed items or explicit currency.

    Keep all narrative, quantities, optional/future notes and original blocks
    untouched. Unrelated NPC/item references inside Route must not move.
    """
    excluded = set(prerequisite_indexes)

    def has_route_content(prose: str, runs: list[dict[str, Any]]) -> bool:
        return bool(
            _SOURCE_MATERIALS_END.match(prose)
            or _ROUTE_ACTION.search(prose)
            or (re.match(r"^\s*(?:lancez|acceptez|terminez|validez|commencez|start|accept|complete|finish)\b", prose, re.I)
                and any(run.get("role") in {"quest", "achievement"} for run in runs))
            or any(run.get("role") in {"monster", "boss", "npc", "position"}
                   for run in runs)
        )

    def currency_row(runs: list[dict[str, Any]], *, direct: bool = False) -> bool:
        pattern = _SOURCE_KAMAS_DIRECT if direct else _SOURCE_KAMAS_ROW
        return (not any(run.get("role") in _PREREQUISITE_GAMEPLAY_ROLES
                        or run.get("role") in {"quest", "achievement"} for run in runs)
                and pattern.fullmatch("".join(run["text"] for run in runs)) is not None)

    def currency_block(block: dict[str, Any]) -> bool:
        if block["type"] in {"paragraph", "heading"}:
            return currency_row(block["runs"])
        if block["type"] == "checklist":
            return bool(block["items"]) and all(
                currency_row(item.get("runs") or [{"text": item["text"]}])
                for item in block["items"]
            )
        return False

    picked: list[int] = []
    index = 0
    while index < len(blocks):
        block = blocks[index]
        if index not in excluded and block["type"] == "paragraph":
            runs = block["runs"]
            prose = "".join(run["text"] for run in runs)
            if (currency_row(runs, direct=True)
                    or (is_explicit_source_material_row(runs)
                        and not has_route_content(prose, runs))):
                picked.append(index)
                index += 1
                continue
        if index in excluded or block["type"] not in {"paragraph", "heading"}:
            index += 1
            continue
        intro = "".join(run["text"] for run in block["runs"])
        if not _SOURCE_MATERIALS_START.search(intro):
            index += 1
            continue
        # A mixed introduction can identify the list without leaving Route.
        first_material = index + int(has_route_content(intro, block["runs"]))
        end = index + 1
        while end < len(blocks):
            following = blocks[end]
            if end in excluded or following["type"] not in {
                "paragraph", "heading", "checklist"
            }:
                break
            # Classify each checklist entry independently. A later gameplay
            # instruction must not disappear into preparation just because
            # the first checklist entry is a resource. Keep mixed blocks whole.
            entries = (
                [("".join(run["text"] for run in following["runs"]), following["runs"])]
                if following["type"] in {"paragraph", "heading"} else
                [(item["text"], item.get("runs", ())) for item in following["items"]]
            )
            if any(has_route_content(prose, runs) for prose, runs in entries):
                break
            end += 1
        # The author must actually reference an item/equipment. Otherwise a
        # similar phrase can introduce a gameplay action, not a material list.
        def has_item_link(entry: dict[str, Any]) -> bool:
            runs = (
                entry["runs"] if entry["type"] in {"paragraph", "heading"}
                else [run for item in entry["items"] for run in item.get("runs", ())]
            )
            return any(run.get("role") in {"item", "equipment"} for run in runs)
        if any(has_item_link(blocks[i]) for i in range(index + 1, end)):
            picked.extend(range(first_material, end))
            index = end
        else:
            # A currency-only list is useful too, but cannot absorb arbitrary
            # narrative just because the author has supplied a kamas amount.
            currency_end = index + 1
            while currency_end < end and currency_block(blocks[currency_end]):
                currency_end += 1
            if currency_end > index + 1:
                picked.extend(range(first_material, currency_end))
                index = currency_end
            else:
                index += 1
    return sorted(set(picked))


def _source_inline_group_requirements(
    blocks: list[dict[str, Any]], excluded: list[int],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Split a dual-purpose opening paragraph at its exact authored comma.

    'Prévoyez l'aide de 3 personnages, placez les...' yields a prerequisite
    prefix and the remaining gameplay instruction. Concatenating both visible
    parts reconstructs the unmodified source text and styled rich runs.
    """
    gates: list[dict[str, Any]] = []
    leads: list[dict[str, Any]] = []
    for index, block in enumerate(blocks):
        if index in excluded or block["type"] != "paragraph":
            continue
        prose = "".join(run["text"] for run in block["runs"])
        match = _SOURCE_GROUP_GATE.match(prose)
        if not match or not prose[match.end():].strip():
            continue
        size = int(match.group(2))
        if not 1 <= size <= 8:
            continue  # Unknown group requirement, keep original in Route.
        gates.append({
            "name": match.group(1),
            "source_kind": "party_size_requirement",
            "party_size": size,
        })
        leads.append({"block_index": index, "prefix": match.group(0)})
    return gates, leads

def _article_structure(article: _Node, number: int) -> tuple[_Node, _Node]:
    nodes = tuple(_desc(article))
    # HTMLParser retains duplicate attributes, but conversion to a dict
    # would silently select the last ID, link, style or checkbox state.
    # Refuse ambiguous source markup within the authored article.
    for node in (article, *nodes):
        if node.duplicate_attrs:
            names = ", ".join(sorted(node.duplicate_attrs))
            raise SourceCaptureError(f"ambiguous duplicate source attributes: {names}")
    contents = [node for node in nodes
                if node.tag == "div" and "guide-content" in node.attrs.get("class", "").split()]
    if len(contents) != 1:
        raise SourceCaptureError(f"step {number}: missing/ambiguous source content")
    content = contents[0]
    body_nodes = tuple(_desc(content))
    body = set(body_nodes)
    headings = [node for node in nodes if node.tag == "h2" and node not in body]
    if len(headings) != 1:
        raise SourceCaptureError(f"step {number}: missing/ambiguous heading")

    # Only a checkbox whose state is already represented by its task item
    # can be omitted from the source runs. Numbered entries have no equivalent
    # in the current paragraph/checklist contract.
    task_inputs: set[_Node] = set()
    for node in body_nodes:
        if node.tag != "ul" or node.attrs.get("data-type") != "taskList":
            continue
        for item in node.children:
            if (not isinstance(item, _Node) or item.tag != "li"
                    or item.attrs.get("data-checked") not in {"true", "false"}):
                continue
            checkboxes = [child for child in _desc(item)
                          if child.tag == "input" and child.attrs.get("type", "").lower() == "checkbox"]
            if len(checkboxes) > 1:
                raise SourceCaptureError(f"step {number}: ambiguous source task controls")
            task_inputs.update(checkboxes)
    for node in body_nodes:
        if node.tag == "input" and node not in task_inputs:
            raise SourceCaptureError(f"step {number}: unsupported source input outside a represented task control")
        if node.tag == "ol":
            raise SourceCaptureError(f"step {number}: unsupported source ordered list numbering")
    return headings[0], content


def extract_saved_html(
    html: str, *, assets: dict[str, Path] | None = None,
    entity_lookups: dict[str, Any] | None = None,
    require_structured_prerequisites: bool = False,
) -> list[dict[str, Any]]:
    """Capture exactly the visible article boundaries from one saved HTML page."""
    dom = _DOM(html)
    articles = [node for node in _desc(dom.root)
                if node.tag == "article" and _STEP.fullmatch(node.attrs.get("id", ""))]
    if not articles:
        raise SourceCaptureError("no Ganymede step articles in saved HTML")
    result: list[dict[str, Any]] = []
    for article in articles:
        number = int(_STEP.fullmatch(article.attrs["id"]).group(1))
        heading, content = _article_structure(article, number)
        heading_text = _plain(heading).strip()
        positions = _COORD.findall(heading_text)
        if len(positions) > 1:
            raise SourceCaptureError(f"step {number}: ambiguous coordinates")
        if entity_lookups is not None:
            _verify_capture_entities(content, entity_lookups, number)
        blocks, paragraph_indexes = _blocks(content, assets or {})
        # Independent text parity against the original article DOM.
        # Whitespace is presentation; removing even one authored character
        # is not. Never accept a "successful" shortened source page.
        original_plain = "".join(_plain(content).split())
        converted_plain = "".join(
            block_run["text"] if isinstance(block_run, dict) else ""
            for block in blocks
            for block_run in (
                block.get("runs", ())
                if block.get("type") in {"paragraph", "heading"}
                else (
                    {"text": item["text"]} for item in block.get("items", ())
                ) if block.get("type") == "checklist"
                else ()
            )
        )
        if "".join(converted_plain.split()) != original_plain:
            raise SourceCaptureError(
                f"step {number}: authored page text differs after capture"
            )
        if not blocks or blocks[0]["type"] != "paragraph":
            raise SourceCaptureError(f"step {number}: source starts without paragraph")
        text = "".join(run["text"] for run in blocks[0]["runs"])
        if not text.strip():
            raise SourceCaptureError(f"step {number}: empty first paragraph")
        stage: dict[str, Any] = {
            "source_step_id": f"step-{number:04d}",
            "title": heading_text,
            "actions": [{
                "action_id": "authored-page-content", "kind": "quest",
                "text": text, "rich_blocks": blocks,
            }],
        }
        if positions:
            stage["coordinates"] = [int(positions[0][0]), int(positions[0][1])]
        # Exact source words + typed links supply the auxiliary Prérequis tab.
        # The original ordered rich blocks are retained verbatim on the sheet.
        gates, guide_paragraphs, conditional_paragraphs = _source_explicit_prerequisites(
            content,
            require_structured=require_structured_prerequisites or entity_lookups is not None,
        )
        # A plain link elsewhere may share the same URL and title.
        guide_dependency_indexes = {
            paragraph_indexes[node] for node in guide_paragraphs if node in paragraph_indexes
        }
        conditional_indexes = {
            paragraph_indexes[node] for node in conditional_paragraphs if node in paragraph_indexes
        }
        indexes = _prerequisite_block_indexes(
            blocks, gates, guide_dependency_indexes, conditional_indexes
        )
        inline_gates, inline_leads = _source_inline_group_requirements(blocks, indexes)
        if inline_gates:
            gates.extend(inline_gates)
        if gates:
            stage["prerequisites"] = gates
        if indexes:
            stage["prerequisite_block_indexes"] = indexes
        if inline_leads:
            stage["prerequisite_inline_leads"] = inline_leads
        rewards = source_reward_block_indexes(blocks)
        excluded = sorted(set(indexes) | set(rewards) | {
            lead["block_index"] for lead in inline_leads
        })
        materials = _source_explicit_material_indexes(blocks, excluded)
        if rewards:
            stage["reward_block_indexes"] = rewards
        if materials:
            stage["preparation_block_indexes"] = materials
        result.append({"number": number, "step": stage})
    return result




@contextmanager
def _local_entity_lookup(*, data_dir: Path | None = None, cache_root: Path | None = None):
    """Reuse the local catalogue owners; never fetch or infer an entity ID.

    NPCs and monsters share the canonical Doduda byte-offset reader already
    used for Quest objectives. Only requested records are decoded; the
    disposable offset cache belongs to the existing Quest source service.
    Missing IDs can be proposed from exact, unique local names, never from
    a fuzzy match or another entity type. A boss match additionally requires
    explicit membership in a locally exported dungeon's boss list.
    """
    from app.constants import RAW_QUEST_DATA_DIR
    from app.core.doduda_rows import array_rows
    from app.modules.encyclopedia.providers.dofus_item_provider import DofusItemProvider
    from app.modules.encyclopedia.providers.quest_provider import QuestProvider
    from app.quest_catalog import text_for
    from app.quest_catalog_details import _CACHE_ROOT
    from app.quest_source_index import QuestSources

    directory = Path(data_dir) if data_dir is not None else RAW_QUEST_DATA_DIR
    cache = Path(cache_root) if cache_root is not None else _CACHE_ROOT / "source_offsets"
    items = DofusItemProvider(data_dir=directory)
    quests = QuestProvider(data_dir=directory)
    sources = QuestSources(cache, disk_backed=True)
    entries = sources.mapping(directory / "languages" / "fr.json", "entries", required=True)
    english_path = directory / "languages" / "en.json"
    english = (sources.mapping(english_path, "entries", required=True)
               if english_path.is_file() else {})

    def source_names(row: dict[str, Any]) -> tuple[str, ...]:
        """Exact published labels from the same entity row, never translations."""
        raw_name = row.get("name")
        candidates = []
        if isinstance(raw_name, str):
            candidates.append(raw_name)
        elif isinstance(raw_name, dict):
            candidates.extend(raw_name.get(language) for language in ("fr", "en"))
            if not any(isinstance(name, str) and name.strip() for name in candidates):
                candidates.append(raw_name.get("name"))
        # General catalogue display helpers coerce non-text values to strings.
        # Such values are not published names and must not prove an identity.
        name_id = row.get("nameId")
        key = str(name_id)
        for mapping in (entries, english):
            value = mapping.get(key)
            if isinstance(value, str):
                candidates.append(text_for({key: value}, name_id))
        return tuple(dict.fromkeys(
            " ".join(name.split()) for name in candidates
            if isinstance(name, str) and name.strip()
        ))

    def lookup(filename: str, entity_id: int):
        row = sources.rows(directory / filename).get(entity_id)
        if row is None:
            return None
        names = source_names(row)
        return SimpleNamespace(name=names[0] if names else "", localized_names=names)

    def lookup_provider(filename: str, getter, entity_id: int):
        # The existing typed provider owns existence; the raw row owns the
        # exact localized labels (providers normally expose only French).
        if getter(entity_id) is None:
            return None
        return lookup(filename, entity_id)

    boss_ids: frozenset[int] | None = None
    dungeon_path = directory / "dungeons.json"

    def dungeon_bosses() -> frozenset[int] | None:
        nonlocal boss_ids
        if boss_ids is None:
            if not dungeon_path.is_file():
                return None  # No local boss evidence; never infer from monsters.
            verified: set[int] = set()
            for dungeon in sources.rows(dungeon_path).values():
                raw = dungeon.get("bosses")
                if not (isinstance(raw, list) or
                        isinstance(raw, dict) and isinstance(raw.get("Array"), list)):
                    raise ValueError("unrecognized local dungeon boss list")
                for ident in array_rows(raw):
                    if type(ident) is not int or not 0 < ident <= 2**31 - 1:
                        raise ValueError("invalid local dungeon boss ID")
                    verified.add(ident)
            boss_ids = frozenset(verified)
        return boss_ids

    def lookup_boss(entity_id: int):
        record = lookup("monsters.json", entity_id)
        if record is None:
            return None
        ids = dungeon_bosses()
        return SimpleNamespace(name=record.name, localized_names=record.localized_names,
                               boss_verified=ids is not None and entity_id in ids)

    # Build a compact, capture-local name index only when an authored tag has
    # no ID. Keep up to two distinct matches: that is enough to prove ambiguity.
    name_indexes: dict[tuple[str, bool], dict[str, tuple[int, ...]]] = {}

    def by_name(filename: str, name: str, *, boss_only: bool = False) -> tuple[int, ...]:
        cache_key = (filename, boss_only)
        if cache_key not in name_indexes:
            index: dict[str, tuple[int, ...]] = {}
            records = sources.rows(directory / filename)
            if boss_only:
                ids = dungeon_bosses()
                if ids is None:
                    raise FileNotFoundError("local dungeon boss evidence unavailable")
                keys = sorted(ids)
            else:
                keys = records
            for entity_id in keys:
                record = records[entity_id]
                if type(entity_id) is not int or not 0 < entity_id <= 2**31 - 1:
                    continue
                for name_variant in source_names(record):
                    key = name_variant.casefold()
                    matches = index.get(key, ())
                    if entity_id not in matches and len(matches) < 2:
                        index[key] = (*matches, entity_id)
            name_indexes[cache_key] = index
        return name_indexes[cache_key].get(" ".join(name.split()).casefold(), ())

    try:
        yield {
            "item": lambda entity_id: lookup_provider("items.json", items.get_by_id, entity_id),
            "equipment": lambda entity_id: lookup_provider("items.json", items.get_by_id, entity_id),
            "quest": lambda entity_id: lookup_provider("quests.json", quests.get_quest, entity_id),
            "achievement": lambda entity_id: lookup("achievements.json", entity_id),
            "npc": lambda entity_id: lookup("npcs.json", entity_id),
            "monster": lambda entity_id: lookup("monsters.json", entity_id),
            "boss": lookup_boss,
            "item:name": lambda name: by_name("items.json", name),
            "equipment:name": lambda name: by_name("items.json", name),
            "quest:name": lambda name: by_name("quests.json", name),
            "achievement:name": lambda name: by_name("achievements.json", name),
            "npc:name": lambda name: by_name("npcs.json", name),
            "monster:name": lambda name: by_name("monsters.json", name),
            "boss:name": lambda name: by_name("monsters.json", name, boss_only=True),
        }
    finally:
        sources.close()
        quests.release_catalogue()


def _entity_inventory_row(node: _Node, lookups: dict[str, Any]) -> dict[str, Any]:
    role = (node.attrs.get("type", "") if node.attrs.get("data-type") == "custom-tag"
            else _bare_dofusdb_entity_role(node) or "")
    raw_id = node.attrs.get("dofusdbid", "") if node.attrs.get("data-type") == "custom-tag" else ""
    name = " ".join(_plain(node).split())
    row = {"role": role, "source_name": name, "entity_id": None}
    if role not in SOURCE_ENTITY_ID_ROLES:
        return {**row, "status": "UNSUPPORTED_ROLE",
                "source_raw_id": raw_id}
    try:
        entity_id = _authored_entity_id(role, raw_id, _source_entity_href(node))
        _validate_typed_child_links(node, role, entity_id)
    except SourceCaptureError as exc:
        return {**row, "status": (
            "CONFLICTING_LINK" if "conflicting" in str(exc) else "INVALID_ID"
        ), "source_raw_id": raw_id}
    if entity_id is None:
        name_lookup = lookups.get(f"{role}:name")
        if not name or name_lookup is None:
            return {**row, "status": "MISSING_ID"}
        try:
            matches = name_lookup(name)
            if (not isinstance(matches, tuple) or len(matches) > 2
                    or any(type(value) is not int or not 0 < value <= 2**31 - 1
                           for value in matches)
                    or len(set(matches)) != len(matches)):
                raise ValueError("invalid exact-name lookup result")
        except Exception:
            return {**row, "status": "LOOKUP_FAILED"}
        if not matches:
            return {**row, "status": "UNKNOWN_NAME"}
        if len(matches) > 1:
            return {**row, "status": "AMBIGUOUS_NAME"}
        try:
            _validate_typed_child_links(node, role, matches[0])
        except SourceCaptureError as exc:
            return {**row, "status": (
                "CONFLICTING_LINK" if "conflicting" in str(exc) else "INVALID_ID"
            ), "source_raw_id": raw_id}
        # A local candidate is not an authored ID. Do not rewrite the original
        # run, downgrade its unresolved status or authorize activation.
        return {**row, "status": "NAME_CANDIDATE",
                "candidate_entity_id": matches[0]}
    row["entity_id"] = entity_id
    if not raw_id:
        row["id_origin"] = "SOURCE_LINK"
    return {**row, **_check_local_entity(role, entity_id, name, lookups)}


def _check_local_entity(
    role: str, entity_id: int, name: str, lookups: dict[str, Any],
) -> dict[str, Any]:
    """The same typed lookup validates authored IDs and exact-name candidates."""
    lookup = lookups.get(role)
    if lookup is None:
        return {"status": "UNVERIFIED_ROLE"}
    try:
        record = lookup(entity_id)
    except Exception:
        return {"status": "LOOKUP_FAILED"}
    if record is None:
        return {"status": "UNKNOWN_ID"}
    if role == "boss" and getattr(record, "boss_verified", False) is not True:
        return {"status": "UNVERIFIED_ROLE"}
    local_name = getattr(record, "name", None)
    if not isinstance(local_name, str) or not local_name.strip():
        return {"status": "UNVERIFIED_NAME"}
    aliases = getattr(record, "localized_names", ())
    if not isinstance(aliases, tuple) or any(
        not isinstance(alias, str) for alias in aliases
    ):
        return {"status": "UNVERIFIED_NAME"}
    matched = next((candidate for candidate in (local_name, *aliases)
                    if " ".join(candidate.split()).casefold() == name.casefold()), None)
    return {"local_name": matched or local_name,
            "status": "MATCHED" if matched else "NAME_MISMATCH"}


def _source_entity_nodes(container: _Node):
    """The inventory and strict converter inspect exactly the same entities."""
    def visit(parent: _Node, typed_parent: bool = False):
        for node in parent.children:
            if not isinstance(node, _Node):
                continue
            marker = node.attrs.get("data-type")
            typed = marker == "custom-tag"
            if typed:
                role = node.attrs.get("type")
                # The known untyped dungeon glyph is display-only. Retain
                # unsupported types and supplied dungeon IDs as blockers.
                if (role != "position"
                        and (role != "dungeon" or node.attrs.get("dofusdbid"))):
                    yield node
            elif not typed_parent and _bare_dofusdb_entity_role(node) is not None:
                yield node
            yield from visit(node, typed_parent or typed or marker == "guide-step")

    yield from visit(container)


def _verify_capture_entities(
    container: _Node, lookups: dict[str, Any], step_number: int,
) -> None:
    """Strict offline export: resolve unique typed names, block all ambiguity.

    The HTML source is immutable. A derived ID is stored only on its parsed
    node, with a distinct origin on the resulting rich run. It is never used
    as an authored ID or as independent certification evidence.
    """
    for node in _source_entity_nodes(container):
        row = _entity_inventory_row(node, lookups)
        status = row["status"]
        if status == "MATCHED":
            continue
        if status == "NAME_CANDIDATE":
            candidate = row["candidate_entity_id"]
            proof = _check_local_entity(row["role"], candidate, row["source_name"], lookups)
            status = proof["status"]
            if status == "MATCHED":
                node.resolved_entity_id = candidate
                continue
        raise SourceCaptureError(
            f"step {step_number}: unresolved {row['role']} identity: {status}"
        )

def _complete_single_guide(manifest: dict[str, Any], guides: list[Any]) -> bool:
    """Distinguish a declared full guide from the historical 95-guide inventory."""
    single = manifest.get("complete_single_guide", False)
    if type(single) is not bool:
        raise SourceCaptureError("complete_single_guide must be a boolean")
    if single and (len(guides) != 1 or manifest.get("complete_inventory") is True):
        raise SourceCaptureError("complete_single_guide requires exactly one guide, not the full inventory")
    return single


def _read_saved_page(path: Path) -> tuple[str, bytes]:
    """Bound the physical read and preserve original bytes for source identity."""
    try:
        if not path.is_file():
            raise SourceCaptureError("missing or oversized saved HTML page")
        with path.open("rb") as stream:
            raw = stream.read(_MAX_HTML_PAGE_BYTES + 1)
        if not raw or len(raw) > _MAX_HTML_PAGE_BYTES:
            raise SourceCaptureError("missing or oversized saved HTML page")
        # Preserve existing universal-newline parsing; hash the actual file,
        # not this normalized text, so CRLF and LF captures remain distinct.
        return raw.decode("utf-8").replace("\r\n", "\n").replace("\r", "\n"), raw
    except SourceCaptureError:
        raise
    except (OSError, UnicodeError) as exc:
        raise SourceCaptureError("unreadable or invalid UTF-8 saved HTML page") from exc


def inspect_saved_capture(
    manifest: dict[str, Any], *, root: Path,
    entity_lookups: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Inventory saved authorized pages and missing media without copying prose.

    This is a source-file preflight, NOT an import or source-fidelity proof.
    In particular, it cannot mark rights, rendered UI or gameplay certified.
    """
    if manifest.get("rights_verified") is not True or manifest.get("reference_verified") is not True:
        raise SourceCaptureError("explicit authorized rights/reference evidence required")
    guides = manifest.get("guides")
    if not isinstance(guides, list) or not guides:
        raise SourceCaptureError("nonempty guides manifest required")
    _complete_single_guide(manifest, guides)
    report: list[dict[str, Any]] = []
    seen_guides: set[str] = set()
    for guide in guides:
        if not isinstance(guide, dict):
            raise SourceCaptureError("invalid guide manifest entry")
        guide_id, count, pages = (
            guide.get("guide_id"), guide.get("expected_steps"), guide.get("pages"),
        )
        media_files = guide.get("media_files", {})
        if (not isinstance(guide_id, str) or not guide_id.strip()
                or guide_id in seen_guides or type(count) is not int or count < 1
                or not isinstance(pages, list) or not pages
                or not isinstance(media_files, dict)):
            raise SourceCaptureError("invalid guide inventory entry")
        seen_guides.add(guide_id)
        assets = _capture_assets(root, media_files)
        required: set[str] = set()
        missing: set[str] = set()
        entity_checks: list[dict[str, Any]] = []
        number = 0
        for filename in pages:
            path = _within(root, filename)
            html, raw = _read_saved_page(path)
            del raw
            dom = _DOM(html)
            articles = [
                node for node in _desc(dom.root)
                if node.tag == "article" and _STEP.fullmatch(node.attrs.get("id", ""))
            ]
            if not articles:
                raise SourceCaptureError("no Ganymede step articles in saved HTML")
            for article in articles:
                found = int(_STEP.fullmatch(article.attrs["id"]).group(1))
                number += 1
                if found != number:
                    raise SourceCaptureError(
                        f"guide {guide_id}: missing/duplicate/reordered step "
                        f"{number}, found {found}"
                    )
                _, content = _article_structure(article, number)
                if entity_lookups is not None:
                    for node in _source_entity_nodes(content):
                        entity_checks.append({
                            "step": number, **_entity_inventory_row(node, entity_lookups),
                        })
                for node in _source_media_nodes(content):
                    src = node.attrs.get("src", "")
                    if src.startswith("data:"):
                        continue  # Inlined image validation occurs during full conversion.
                    src = _source_media_url(src)
                    required.add(src)
                    local_path = assets.get(src)
                    if local_path is None or not local_path.is_file():
                        missing.add(src)
        if number != count:
            raise SourceCaptureError(
                f"guide {guide_id}: incomplete paginated capture: {number}/{count}"
            )
        report.append({
            "guide_id": guide_id,
            "steps": number,
            "required_media_urls": sorted(required),
            "missing_media_urls": sorted(missing),
            **({"entity_checks": entity_checks,
                "unresolved_entities": sum(row["status"] != "MATCHED" for row in entity_checks)}
               if entity_lookups is not None else {}),
        })
    if manifest.get("complete_inventory") is True:
        step_count = sum(guide["steps"] for guide in report)
        if len(report) != 95 or step_count != 7705:
            raise SourceCaptureError(
                f"full inventory incomplete: {len(report)}/95 guides, "
                f"{step_count}/7705 steps"
            )
    return {
        "status": "INVENTORY_ONLY_NOT_CERTIFIED",
        "guides": report,
        "certified": False,
        "text_fidelity_verified": False,
        "safe_to_activate": False,
    }

def convert_manifest(
    manifest: dict[str, Any], *, root: Path,
    entity_lookups: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Convert local, authorized, paginated HTML. Never fetch or invent text."""
    if manifest.get("rights_verified") is not True or manifest.get("reference_verified") is not True:
        raise SourceCaptureError("explicit authorized rights/reference evidence required")
    guides = manifest.get("guides")
    if not isinstance(guides, list) or not guides:
        raise SourceCaptureError("nonempty guides manifest required")
    single_complete = _complete_single_guide(manifest, guides)
    is_complete = manifest.get("complete_inventory") is True
    if single_complete and entity_lookups is None:
        raise SourceCaptureError("complete_single_guide requires strict local entity verification")
    source_guides: list[dict[str, Any]] = []
    seen_guides: set[str] = set()
    for guide in guides:
        if not isinstance(guide, dict):
            raise SourceCaptureError("invalid guide manifest entry")
        guide_id, title, count = guide.get("guide_id"), guide.get("title"), guide.get("expected_steps")
        pages = guide.get("pages")
        if (not isinstance(guide_id, str) or not guide_id.strip()
                or not isinstance(title, str) or not title.strip()
                or type(count) is not int or count < 1
                or not isinstance(pages, list) or not pages):
            raise SourceCaptureError("guide requires ID, title, expected steps and saved pages")
        if guide_id in seen_guides:
            raise SourceCaptureError(f"duplicate guide ID: {guide_id}")
        seen_guides.add(guide_id)
        assets = _capture_assets(root, guide.get("media_files", {}))
        steps: list[dict[str, Any]] = []
        for filename in pages:
            path = _within(root, filename)
            html, raw = _read_saved_page(path)
            # One fingerprint of the original bytes per page, not per article.
            capture_id = hashlib.sha256(raw).hexdigest()
            del raw
            for entry in extract_saved_html(
                html, assets=assets, entity_lookups=entity_lookups,
                require_structured_prerequisites=is_complete,
            ):
                expected_number = len(steps) + 1
                if entry["number"] != expected_number:
                    raise SourceCaptureError(
                        f"guide {guide_id}: missing/duplicate/reordered step "
                        f"{expected_number}, found {entry['number']}"
                    )
                entry["step"]["capture_id"] = capture_id
                steps.append(entry["step"])
        if len(steps) != count:
            raise SourceCaptureError(
                f"guide {guide_id}: incomplete paginated capture: {len(steps)}/{count}"
            )
        candidate = {"guide_id": guide_id, "title": title, "steps": steps}
        # Reuse the exact 95-guide projector; unrenderable source material blocks.
        project_authorized_guide(candidate)
        source_guides.append(candidate)
    step_count = sum(len(guide["steps"]) for guide in source_guides)
    if is_complete and (len(source_guides) != 95 or step_count != 7705):
        raise SourceCaptureError(
            f"full inventory incomplete: {len(source_guides)}/95 guides, "
            f"{step_count}/7705 steps"
        )
    return {
        "schema_version": 1,
        "rights_verified": True,
        "reference_verified": True,
        # Completeness is relative to the declared export scope. It is
        # not proof of independent source rights or a gameplay certificate.
        "complete": is_complete or single_complete,
        "guides": source_guides,
    }


def _capture_assets(root: Path, media_files: Any) -> dict[str, Path]:
    """Inventory and conversion validate the same explicit sidecar mapping."""
    if not isinstance(media_files, dict):
        raise SourceCaptureError("media_files must be a URL-to-file mapping")
    assets: dict[str, Path] = {}
    for url, filename in media_files.items():
        if not isinstance(url, str) or not url.startswith("https://"):
            raise SourceCaptureError("media URL must be HTTPS")
        assets[_source_media_url(url)] = _within(root, filename)
    return assets


def _within(root: Path, filename: Any) -> Path:
    if (not isinstance(filename, str) or not filename
            or "\\" in filename or ":" in filename):
        raise SourceCaptureError("invalid local capture path")
    relative = Path(filename)
    if relative.is_absolute() or ".." in relative.parts:
        raise SourceCaptureError("capture path escapes manifest directory")
    target = root / relative
    if any(
        path.is_symlink() or getattr(path, "is_junction", lambda: False)()
        for path in (target, *tuple(target.parents)[:len(relative.parts)])
    ):
        raise SourceCaptureError("linked capture path is not supported")
    return target


def _capture_output_path(path: Path) -> Path:
    """Reject redirected output directories and existing files before writing."""
    if (".." in path.parts or path.suffix != ".json"
            or ":" in path.name):
        raise SourceCaptureError("output must be a new artifacts/*.json file")
    absolute = path.absolute()
    parts = {part.casefold() for part in absolute.parts}
    if ("artifacts" not in parts
            or parts & {".git", "data", "saves", "profiles"}
            or any(boundary.is_symlink()
                   or getattr(boundary, "is_junction", lambda: False)()
                   for boundary in (absolute, *absolute.parents))
            or absolute.exists()):
        raise SourceCaptureError("output must be a new artifacts/*.json file")
    return absolute


def main(argv: list[str] | None = None) -> int:
    cli = argparse.ArgumentParser(description="Offline authorized Ganymede HTML -> full Atlas JSON")
    cli.add_argument("--inventory-only", action="store_true",
                     help="List all missing source images without importing guide text")
    cli.add_argument("--verify-entities", action="store_true",
                     help="Check local typed identities; strict export blocks unresolved entries")
    cli.add_argument("--manifest", type=Path, required=True)
    cli.add_argument("--output", type=Path, required=True,
                     help="New explicit .json under artifacts/, never installed data")
    args = cli.parse_args(argv)
    try:
        manifest = _load_strict_json(args.manifest)
        output = _capture_output_path(args.output)
        root = args.manifest.parent.resolve()
        if args.verify_entities:
            with _local_entity_lookup() as lookups:
                if args.inventory_only:
                    result = inspect_saved_capture(manifest, root=root, entity_lookups=lookups)
                else:
                    result = convert_manifest(manifest, root=root, entity_lookups=lookups)
        elif args.inventory_only:
            result = inspect_saved_capture(manifest, root=root)
        else:
            result = convert_manifest(manifest, root=root)
        output.parent.mkdir(parents=True, exist_ok=True)
        # Recheck after mkdir; exclusive creation also protects a file that
        # appeared during conversion. Stream JSON rather than building another
        # full serialized copy of all the captured guides in memory.
        output = _capture_output_path(output)
        with output.open("x", encoding="utf-8") as stream:
            json.dump(result, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
        print(json.dumps({
            "status": ("INVENTORY_ONLY_NOT_CERTIFIED" if args.inventory_only
                       else "FULL_SOURCE_CAPTURE_PREVIEW_ONLY"),
            "guides": len(result["guides"]),
            "steps": sum(
                g["steps"] if args.inventory_only else len(g["steps"])
                for g in result["guides"]
            ),
            "missing_media": (
                sum(len(g["missing_media_urls"]) for g in result["guides"])
                if args.inventory_only else 0
            ),
            "certified": False,
        }, ensure_ascii=False))
        return 0
    except (OSError, ValueError, TypeError, KeyError) as exc:
        cli.exit(2, f"GUIDE_CAPTURE_BLOCKED: {exc}\n")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())

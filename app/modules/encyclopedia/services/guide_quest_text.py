"""Cleaning and reading rules of the documentary Quest texts."""
from __future__ import annotations

import html
import re
from functools import lru_cache
from app.core.map_coordinates import (
    BRACKETED_POSITION_RE as COORD_RE,
    canonical_declared_coordinate,
)
from app.quest_catalog import (
    normalize_text,
)

TECHNICAL_CRITERION_RE = re.compile(
    r"\b(?:Qf|Qa|Qo|Ps|Pa|Pz|Po|EM|PL|BT|Sc|SC|ST|OA|HA|AN)\s*[=<>!]",
    re.IGNORECASE,
)
MARKUP_RE = re.compile(r"\{\{[^{}:]+(?:::[^{}]+)?\}\}")
MINIMAP_PLACEHOLDER_RE = re.compile(r"\s*Mini-carte\s+L[’']aperçu de la carte sera affiché ici sur le site\.?", re.IGNORECASE)


def _canonical_source_coordinate(value: object) -> str:
    """Only exact numeric coordinates enter the shared copyable start field."""

    return canonical_declared_coordinate(clean_text(value))


def meaningful_quest_instruction(value: str) -> bool:
    """An objective number, heading or waypoint is not actionable text."""
    return bool(
        value and not _canonical_source_coordinate(value)
        and not re.fullmatch(r"(?:Objectif|Étape|Etape)\s+\d+", value, re.IGNORECASE)
    )


def _clean_solution_instruction_text(text: str) -> str:
    """Avoid redundant cleanup while preserving legacy nested HTML decoding.

    solution_objective already calls clean_text. Decode again only if there are
    still entity/markup markers; the old double pass was meaningful for nested
    escapes such as &amp;lt;. Most plain instructions need no more regex work.
    """
    if "&" in text or "{{" in text or "<" in text:
        text = clean_text(text)
    if "mini-carte" not in text.casefold():
        return text
    text = MINIMAP_PLACEHOLDER_RE.sub("", text)
    return re.sub(r"\s+", " ", text).strip()


def documentary_instruction_text(value: object) -> str:
    """Keep only documentary instructions that will actually appear in a Quest.

    The local coverage audit and the runtime must agree: boilerplate
    mini-map placeholders and raw technical criteria are not instructions.
    Normal source text (including a map objective without GPS) remains intact.
    """

    text = _clean_solution_instruction_text(clean_text(value))
    return "" if _looks_technical(text) else text


def _looks_like_stat_table_row(text: str) -> bool:
    tokens = str(text or "").replace("\u202f", " ").split()
    numeric_tokens = [token for token in tokens if re.fullmatch(r"[-+]?\d+(?:[.,]\d+)?%?", token)]
    percent_count = text.count("%")
    return percent_count >= 3 and len(numeric_tokens) >= 6 and not COORD_RE.search(text)


def quest_requirement_target(line: str) -> str:
    """Extract an explicitly named Quest prerequisite, not a guessed relation."""
    key = normalize_text(clean_text(line))
    for prefix in ("quete_terminee_", "quete_active_"):
        if key.startswith(prefix):
            return key[len(prefix):]
    return ""


def resolve_quest_requirement(line: str, source, *, owner=None) -> int | None:
    """Use the catalogue-owned index; preserve lightweight custom providers."""
    target = quest_requirement_target(line)
    if not target or source is None:
        return None
    resolver = getattr(source, "requirement_name_id", None)
    if callable(resolver):
        return resolver(target)
    # Small injected providers/catalogues used by compatibility hosts may not
    # expose the catalogue API. Keep their local index scoped to the host.
    from app.quest_catalog import build_quest_requirement_name_index
    getter = getattr(source, "list_quests", None)
    rows = getattr(source, "quests", None)
    if rows is None:
        if not callable(getter):
            return None
        rows = getter()
    stamp = (id(source), id(rows), len(rows))
    cached = getattr(owner, "_compat_requirement_index", None) if owner is not None else None
    if cached is None or cached[0] != stamp:
        cached = (stamp, build_quest_requirement_name_index(rows))
        if owner is not None:
            owner._compat_requirement_index = cached
    return cached[1].get(target)


def clean_requirement_line(value: str) -> str:
    text = clean_text(value)
    normalized = re.sub(r"^Quete terminee\s*:\s*", "", text, flags=re.IGNORECASE)
    normalized = re.sub(r"^Qu[eê]te termin[ée]e\s*:\s*", "", normalized, flags=re.IGNORECASE)
    normalized = re.sub(r"^Terminer\s+[\"“”']?(.+?)[\"“”']?$", r"\1", normalized, flags=re.IGNORECASE)
    normalized = re.sub(r"^Quete active\s*:\s*", "", normalized, flags=re.IGNORECASE)
    normalized = re.sub(r"^Qu[eê]te active\s*:\s*", "", normalized, flags=re.IGNORECASE)
    normalized = re.sub(r"^Succes requis\s*:\s*", "Succès requis : ", normalized, flags=re.IGNORECASE)
    normalized = re.sub(r"^Niveau\s+(\d+)\+$", r"Niveau \1 et plus", normalized)
    return "" if _looks_technical(normalized) else normalized


def clean_text(value: object) -> str:
    """Normalize repeated Guide/Quest labels without retaining entire chapters.

    Guide cards reuse the same objective and NPC labels across many route
    positions. Cache only short, immutable text values; do not pin long
    walkthrough descriptions or objects in the process for the entire session.
    """
    raw = str(value or "")
    return _cached_clean_text(raw) if len(raw) <= 512 else _normalize_clean_text(raw)


@lru_cache(maxsize=2048)
def _cached_clean_text(raw: str) -> str:
    return _normalize_clean_text(raw)


def _normalize_clean_text(raw: str) -> str:
    text = html.unescape(raw)

    def replace_markup(match: re.Match[str]) -> str:
        content = match.group(0)[2:-2]
        if "::" in content:
            return content.rsplit("::", 1)[1]
        return ""

    text = MARKUP_RE.sub(replace_markup, text)
    text = re.sub(r"<[^>]+>", " ", text)
    text = text.replace("\r", " ").replace("\n", " ")
    text = re.sub(r"\s+", " ", text).strip()
    return text


def _positive_level(value: int | None) -> int | None:
    try:
        number = int(value or 0)
    except (TypeError, ValueError):
        return None
    return number if number > 0 else None


def _add_unique_line(lines: list[str], value: str) -> None:
    text = clean_requirement_line(value)
    key = normalize_text(text)
    if text and key and key not in {normalize_text(line) for line in lines}:
        lines.append(text)


def _looks_technical(text: str) -> bool:
    return bool(TECHNICAL_CRITERION_RE.search(str(text or "")))

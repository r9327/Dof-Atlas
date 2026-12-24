"""Short titles, levels and progress labels of the Guides view."""
from __future__ import annotations

import re
from app.modules.encyclopedia.models import Guide, GuideSeries
from app.modules.encyclopedia.services import (
    ProgressCount,
)
from app.modules.encyclopedia.views.guide_progress_presentation import guide_progress_style_state
from app.core.text import normalize_key as normalize_text
from app.modules.encyclopedia.views.guide_quest_vm_access import clean_text

GUIDE_ULTIME_LEGACY_ID = "guide_complet"
GUIDE_ULTIME_TITLE = "Guide Ultime"
CATEGORY_LABELS = {
    "aventure": "AVENTURE",
    "alignements": "ALIGNEMENTS",
    "dofus": "DOFUS",
}


def _compact_guide_tree_title(
    guide: Guide,
    title: str,
) -> str:
    text = clean_text(title)

    if guide.category != "aventure":
        return text

    # Normalize every kind of dash to ASCII "-".
    text = (
        text
        .replace("\u2013", "-")
        .replace("\u2014", "-")
        .replace("\u2212", "-")
    )

    # Normalize French level ranges:
    # "20 ? 40" -> "20-40"
    text = re.sub(
        r"\s+[a\u00e0]\s+",
        "-",
        text,
        flags=re.IGNORECASE,
    )

    # Remove:
    # -20 - Incarnam
    # 20 - Incarnam
    # Niv. 20 - Incarnam
    # Niveau 20-40 : Incarnam
    text = re.sub(
        r"^\s*-?\s*"
        r"(?:niv(?:eau)?\.?\s*)?"
        r"\d{1,3}"
        r"(?:\s*-\s*\d{1,3})?"
        r"\s*[-:|]*\s*",
        "",
        text,
        flags=re.IGNORECASE,
    ).strip()

    # Remove useless "full succes" wording.
    text = re.sub(
        r"^\s*(?:"
        r"full\s+succ\S*|"
        r"succ\S*\s+complet\S*|"
        r"tous\s+les\s+succ\S*"
        r")\s*[-:|]*\s*",
        "",
        text,
        flags=re.IGNORECASE,
    ).strip()

    key = normalize_text(text)

    # Real short semantic names.
    # No truncation and absolutely no "...".

    if "dimension" in key:
        return "Dimensions"

    if "incarnam" in key:
        return "Incarnam"

    if "astrub" in key:
        return "Astrub"

    if "bonta" in key and "amakna" in key:
        return "Bonta & Amakna"

    if "bwork" in key or "tofu" in key:
        return "Bworks & Tofus"

    if "larve" in key or "kwak" in key:
        return "Larves & Kwaks"

    if "moon" in key or "wabbit" in key:
        return "Moon & Wabbits"

    if "gelee" in key or "saharach" in key:
        return "Gel\u00e9es & Saharach"

    if "otomai" in key:
        return "Otoma\u00ef"

    if "nyee" in key or "abraknyde" in key:
        return "Ny\u00e9e & Abraknydes"

    if "rasboul" in key or "rat" in key:
        return "Rats & Rasboul"

    if "frigost" in key and "pandala" in key:
        return "Frigost & Pandala"

    if "frigost" in key:
        return "Frigost"

    if "pandala" in key:
        return "Pandala"

    if "sufokia" in key:
        return "Sufokia"

    if "brakmar" in key:
        return "Br\u00e2kmar"

    if "bonta" in key:
        return "Bonta"

    if "amakna" in key:
        return "Amakna"

    # Fallback:
    # remove generic useless wording instead of adding "...".
    text = re.sub(
        r"\b(?:"
        r"premiers?\s+succ\S*|"
        r"succ\S*|"
        r"qu[e\u00ea]tes?|"
        r"alentours?|"
        r"environs?|"
        r"zones?|"
        r"progression"
        r")\b",
        "",
        text,
        flags=re.IGNORECASE,
    )

    text = re.sub(
        r"\s{2,}",
        " ",
        text,
    ).strip(" -,:;|/")

    # If it is still verbose, keep the first meaningful
    # geographic group, without ellipsis.
    for separator in (
        " - ",
        " : ",
        " / ",
        ",",
    ):
        if separator in text:
            candidate = text.split(
                separator,
                1,
            )[0].strip()

            if candidate:
                text = candidate
                break

    return text or "\u00c9tape"


def _catalog_guide_title(guide: Guide) -> str:
    title = str(guide.title or "")
    if guide.category == "alignements":
        for prefix in ("Alignement ", "Alignements "):
            if title.startswith(prefix):
                return title[len(prefix) :]
    return title


def _catalog_subtitle(guide: Guide) -> str:
    if guide.category == "aventure":
        return "Parcours complet"

    return _display_guide_level_text(guide)


def _display_guide_level_text(guide: Guide) -> str:
    minimum = _positive_int(getattr(guide, "recommended_level_min", None))
    maximum = _positive_int(getattr(guide, "recommended_level_max", None))
    if minimum is not None and maximum is not None and minimum != maximum:
        return f"Niveau {minimum} à {maximum}"
    if minimum is not None:
        return f"Niveau {minimum}"
    if maximum is not None:
        return f"Niveau {maximum}"
    return ""


def _display_quest_level_text(quest) -> str:
    if quest is None:
        return ""
    minimum = _positive_int(getattr(quest, "level_min", None))
    if minimum is not None:
        return f"Niveau minimum : {minimum}"
    return ""


def _short_quest_level(quest) -> str:
    if quest is None:
        return ""
    minimum = _positive_int(getattr(quest, "level_min", None))
    maximum = _positive_int(getattr(quest, "level_max", None))
    if minimum is not None:
        return f"Niv. {minimum}"
    if maximum is not None:
        return f"Niv. {maximum}"
    return ""


def _positive_int(value: object) -> int | None:
    try:
        number = int(value or 0)
    except (TypeError, ValueError):
        return None
    return number if number > 0 else None


def _series_heading(series: GuideSeries) -> str:
    title = clean_text(series.title).upper()

    if not title:
        return "QUETES"

    if normalize_text(title).startswith(
        "serie_"
    ):
        return "QUETES"

    return title


def _progress_label(progress: tuple[int, int, str] | None) -> str:
    completed, total, _state = progress or (0, 0, "")
    return f"{completed}/{total}" if total else ""


def _tuple_progress_state(progress: tuple[int, int, str] | None) -> str:
    completed, total, _state = progress or (0, 0, "")
    return guide_progress_style_state(completed, total)


def _progress_state(progress: ProgressCount) -> str:
    return guide_progress_style_state(progress.completed, progress.total)

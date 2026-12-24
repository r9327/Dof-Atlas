"""Explicit public fetch, local page cache and embedded guide JSON reading.

Ganymède serves each guide page with the whole guide embedded as Inertia JSON
(``<script data-page="app">`` or the older ``<div id="app" data-page=...>``).
Raw pages hold written guide text, so the cache lives in the git-ignored
``.cache/ganymede`` folder and is never committed or republished.
"""
from __future__ import annotations

from typing import Any

import gzip
import hashlib
import html
import json
import re
import time
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[2]
INDEX = ROOT / "data/encyclopedia/guides/ganymede_main_index.json"
DEFAULT_CACHE = ROOT / ".cache/ganymede"
HOST = "ganymede-app.com"
STEPS_PER_PAGE = 250
MAX_PAGE_BYTES = 8_000_000
MIN_DELAY_SECONDS = 2.0
USER_AGENT = "DofusAtlasReferenceAudit/1.0"

_SCRIPT = re.compile(r'<script\b[^>]*\bdata-page="app"[^>]*>(.*?)</script>', re.S)
_DIV = re.compile(r'<div\b[^>]*\bid="app"[^>]*\bdata-page="([^"]*)"', re.S)


@dataclass(frozen=True)
class SourceStep:
    source_id: int | None
    order: int
    world: str | None
    x: int | None
    y: int | None
    markup: str  # transient: parsed for structure, never written out


@dataclass(frozen=True)
class SourceGuide:
    guide_id: int
    updated_at: str | None
    steps: tuple[SourceStep, ...]


def load_index(path: Path = INDEX) -> list[dict[str, Any]]:
    """Index rows; a later recheck of the public list replaces the listed counts it names.

    The snapshot count stays readable as ``snapshot_listed_step_count``.
    """
    data = json.loads(path.read_text(encoding="utf-8"))
    guides = data.get("guides")
    if not isinstance(guides, list) or not guides:
        raise ValueError("invalid Ganymède main index")
    ids = [g.get("ganymede_guide_id") for g in guides if isinstance(g, dict)]
    if len(ids) != len(guides) or len(set(ids)) != len(ids) or not all(type(i) is int for i in ids):
        raise ValueError("Ganymède main index has missing or duplicate guide IDs")
    tree = (data.get("snapshot") or {}).get("public_tree_prerequisite_graph") or {}
    changed = (tree.get("listed_step_counts_recheck") or {}).get("changed") or {}
    if not all(str(i) in {str(g) for g in ids} and type(n) is int for i, n in changed.items()):
        raise ValueError("Ganymède index recheck names unknown guides or invalid counts")
    return [{**g, "listed_step_count": changed[str(g["ganymede_guide_id"])],
             "snapshot_listed_step_count": g.get("listed_step_count")}
            if str(g["ganymede_guide_id"]) in changed else g for g in guides]


def page_payload(page_html: str) -> dict[str, Any]:
    """Return the embedded Inertia page object of one guide page."""
    match = _SCRIPT.search(page_html)
    if match:
        raw = match.group(1)
    else:
        div = _DIV.search(page_html)
        if not div:
            raise ValueError("no embedded guide data in page")
        raw = html.unescape(div.group(1))
    payload = json.loads(raw)
    if not isinstance(payload, dict) or not isinstance(payload.get("props"), dict):
        raise ValueError("invalid embedded page object")
    return payload


def _int_or_none(value: object) -> int | None:
    if value is None:
        return None
    if type(value) is int:
        return value
    if isinstance(value, str) and re.fullmatch(r"-?\d+", value.strip()):
        return int(value)
    raise ValueError(f"invalid coordinate value: {value!r}")


def parse_page(page_html: str, guide_id: int) -> tuple[str | None, list[SourceStep]]:
    guide = page_payload(page_html)["props"].get("guide")
    if not isinstance(guide, dict) or guide.get("id") != guide_id:
        raise ValueError(f"page does not describe guide {guide_id}")
    raw_steps = guide.get("steps")
    if not isinstance(raw_steps, list):
        raise ValueError("guide has no step list")
    steps = []
    for raw in raw_steps:
        if not isinstance(raw, dict) or type(raw.get("order")) is not int or raw["order"] < 1:
            raise ValueError("step without a valid order")
        markup = raw.get("text") if isinstance(raw.get("text"), str) else raw.get("web_text")
        world = raw.get("map")
        steps.append(SourceStep(
            source_id=raw.get("id") if type(raw.get("id")) is int else None,
            order=raw["order"],
            world=world if isinstance(world, str) and world.strip() else None,
            x=_int_or_none(raw.get("pos_x")),
            y=_int_or_none(raw.get("pos_y")),
            markup=markup if isinstance(markup, str) else "",
        ))
    updated = guide.get("updated_at")
    return (updated if isinstance(updated, str) else None), steps


def merge_pages(guide_id: int, pages: list[str]) -> SourceGuide:
    """Merge one or more pages into one guide, steps sorted by source order.

    A step repeated on several pages must be identical. Orders must be unique
    but may have holes (a step deleted at the source); holes are reported by
    the coverage, never renumbered.
    """
    if not pages:
        raise ValueError(f"guide {guide_id}: no page")
    by_order: dict[int, SourceStep] = {}
    updated: str | None = None
    for page in pages:
        page_updated, steps = parse_page(page, guide_id)
        updated = updated or page_updated
        for step in steps:
            known = by_order.get(step.order)
            if known is not None and known != step:
                raise ValueError(f"guide {guide_id}: conflicting copies of step order {step.order}")
            by_order[step.order] = step
    if not by_order:
        raise ValueError(f"guide {guide_id}: no step")
    return SourceGuide(guide_id, updated, tuple(by_order[o] for o in sorted(by_order)))


# --- cache -----------------------------------------------------------------

def cache_paths(cache_dir: Path, guide_id: int) -> list[Path]:
    return sorted(cache_dir.glob(f"{guide_id}-p*.html.gz"),
                  key=lambda p: int(p.name.split("-p")[1].split(".")[0]))


def read_cache(cache_dir: Path, guide_id: int) -> tuple[list[str], dict[str, Any]] | None:
    paths = cache_paths(cache_dir, guide_id)
    meta_path = cache_dir / f"{guide_id}.meta.json"
    if not paths or not meta_path.exists():
        return None
    pages = [gzip.decompress(p.read_bytes()).decode("utf-8") for p in paths]
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    if meta.get("page_sha256") != [hashlib.sha256(p.encode("utf-8")).hexdigest() for p in pages]:
        raise ValueError(f"guide {guide_id}: cache does not match its metadata")
    return pages, meta


def write_cache(cache_dir: Path, guide_id: int, pages: list[str], retrieved_on: str) -> dict[str, Any]:
    cache_dir.mkdir(parents=True, exist_ok=True)
    for old in cache_paths(cache_dir, guide_id):
        old.unlink()
    for number, page in enumerate(pages, 1):
        # mtime=0 keeps the compressed bytes reproducible.
        data = gzip.compress(page.encode("utf-8"), mtime=0)
        (cache_dir / f"{guide_id}-p{number}.html.gz").write_bytes(data)
    meta = {"guide_id": guide_id, "retrieved_on": retrieved_on,
            "page_sha256": [hashlib.sha256(p.encode("utf-8")).hexdigest() for p in pages]}
    (cache_dir / f"{guide_id}.meta.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    return meta


# --- explicit public fetch -----------------------------------------------------

def guide_url(guide_id: int, page: int = 1, per_page: int = STEPS_PER_PAGE) -> str:
    return f"https://{HOST}/guides/{guide_id}?page={page}&stepsPerPage={per_page}"


def fetch_page(guide_id: int, page: int, *, timeout: float) -> str:
    request = Request(guide_url(guide_id, page), headers={"User-Agent": USER_AGENT})
    with urlopen(request, timeout=timeout) as response:  # noqa: S310 - fixed https host
        final = urlparse(response.geturl())
        if final.scheme != "https" or final.netloc != HOST or final.path != f"/guides/{guide_id}":
            raise ValueError(f"guide {guide_id}: unexpected redirect to {final.netloc}{final.path}")
        body = response.read(MAX_PAGE_BYTES + 1)
    if len(body) > MAX_PAGE_BYTES:
        raise ValueError(f"guide {guide_id}: page larger than {MAX_PAGE_BYTES} bytes")
    return body.decode("utf-8")


def fetch_guide(guide_id: int, expected_steps: int, *, timeout: float, delay: float,
                sleep=time.sleep, fetch=fetch_page) -> list[str]:
    """Fetch pages until every step is present (Ganymède embeds all steps in page 1).

    Further pages are requested only when a page returns a full page of new
    steps and the expected count is still not reached.
    """
    if delay < MIN_DELAY_SECONDS:
        raise ValueError(f"minimum delay between public requests is {MIN_DELAY_SECONDS} s")
    pages: list[str] = []
    seen: set[int] = set()
    page = 1
    while True:
        if page > 1:
            sleep(delay)
        html_page = fetch(guide_id, page, timeout=timeout)
        _, steps = parse_page(html_page, guide_id)
        new = {s.order for s in steps} - seen
        pages.append(html_page)
        seen |= new
        if len(seen) >= expected_steps or len(new) < STEPS_PER_PAGE or page >= 50:
            return pages
        page += 1

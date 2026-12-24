from __future__ import annotations

import json
import logging
import os
import subprocess
import sys
from collections import OrderedDict, defaultdict
from pathlib import Path
from uuid import uuid4
from typing import Any

from app.constants import ROOT_DIR
from app.core.text import normalize_key as normalize_text
from app.modules.encyclopedia.models import Guide
from app.modules.encyclopedia.providers.guide_provider import (
    GUIDE_COMPLETENESS_STATUSES,
    GUIDES_DIR,
)
from app.modules.encyclopedia.providers.guide_summary_rows import (
    GuideSummaryProvider,
    _entity_index_payload,
    _summary_payload,
)


_DUMP_COMPACT_FLAG = "--dump-compact"
_BUILD_COMPACT_CACHE_FLAG = "--build-compact-cache"
_ENSURE_COMPACT_CACHE_FLAG = "--ensure-compact-cache"
GUIDE_COMPACT_CACHE = ROOT_DIR / ".cache" / "dofus_atlas" / "guide_catalogue_v1.jsonl"
_GUIDE_COMPACT_SCHEMA = 2


def _guide_compact_source_signature(guides_dir: Path = GUIDES_DIR) -> list[list[object]]:
    signature: list[list[object]] = []
    root = Path(guides_dir)
    if not root.is_dir():
        return signature
    for path in sorted(root.glob("*.json")):
        try:
            stat = path.stat()
        except OSError:
            signature.append([path.name, -1, -1, -1, -1])
            continue
        signature.append([
            path.name, int(stat.st_size), int(stat.st_mtime_ns),
            int(stat.st_ctime_ns), int(stat.st_ino),
        ])
    return signature


def _guide_compact_cache_valid(
    path: Path = GUIDE_COMPACT_CACHE,
    *,
    guides_dir: Path = GUIDES_DIR,
) -> bool:
    try:
        with path.open("r", encoding="utf-8") as stream:
            meta = json.loads(stream.readline())
    except (OSError, ValueError, TypeError, json.JSONDecodeError):
        return False
    return bool(
        isinstance(meta, dict)
        and meta.get("kind") == "meta"
        and type(meta.get("schema_version")) is int
        and meta["schema_version"] == _GUIDE_COMPACT_SCHEMA
        and meta.get("source_signature") == _guide_compact_source_signature(guides_dir)
    )


def ensure_guide_compact_cache(
    *,
    guides_dir: Path = GUIDES_DIR,
    path: Path = GUIDE_COMPACT_CACHE,
) -> int:
    """Build Guide summaries during preload so Guide open only reads compact rows."""

    if _guide_compact_cache_valid(path, guides_dir=guides_dir):
        # A matching source signature proves only the header is current.
        # Reuse requires complete, unique Guide rows and their entity indexes.
        try:
            with path.open("r", encoding="utf-8") as stream:
                meta = json.loads(stream.readline())
                expected = meta.get("guide_count")
                expected_indexes = meta.get("entity_index_count")
                if (type(expected) is not int or expected <= 0
                        or type(expected_indexes) is not int or expected_indexes < 0):
                    raise ValueError("Guide compact cache has no verified row counts")
                guide_ids: set[str] = set()
                indexed_ids: set[str] = set()
                for line in stream:
                    if not line.strip():
                        continue
                    row = json.loads(line)
                    if not isinstance(row, dict) or row.get("kind") not in (
                        "guide", "entity_index",
                    ):
                        raise ValueError("Unexpected Guide compact cache row")
                    value = row.get("value")
                    if not isinstance(value, dict):
                        raise ValueError("Malformed Guide compact cache value")
                    if row["kind"] == "guide":
                        guide_id = value.get("id")
                        target = guide_ids
                    else:
                        guide_id = value.get("guide_id")
                        target = indexed_ids
                        keys = value.get("entity_keys")
                        if (not isinstance(keys, list)
                                or any(
                                    not isinstance(key, list) or len(key) != 2
                                    or not isinstance(key[0], str) or not key[0]
                                    or type(key[1]) is not int or key[1] <= 0
                                    for key in keys
                                )):
                            raise ValueError("Malformed Guide entity relation")
                    if not isinstance(guide_id, str) or not guide_id or guide_id in target:
                        raise ValueError("Missing or duplicate Guide compact cache ID")
                    target.add(guide_id)
                if (len(guide_ids) == expected
                        and len(indexed_ids) == expected_indexes
                        and indexed_ids.issubset(guide_ids)):
                    return len(guide_ids)
        except (OSError, UnicodeError, ValueError, TypeError):
            pass  # Disposable cache: fall through to the canonical rebuild.
    if bool(getattr(sys, "frozen", False)):
        return 0
    completed = subprocess.run(
        [
            sys.executable,
            "-m",
            "app.modules.encyclopedia.providers.memory_bound_guide_provider",
            _BUILD_COMPACT_CACHE_FLAG,
            str(path),
        ],
        cwd=ROOT_DIR,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=90,
        check=True,
    )
    lines = [line.strip() for line in completed.stdout.splitlines() if line.strip()]
    if not lines:
        raise RuntimeError("La génération du cache compact Guide n'a produit aucun résultat")
    payload = json.loads(lines[-1])
    return max(0, int(payload.get("guide_count") or 0))


class _CompactGuideNoopItemProvider:
    """Compact worker does not need Dofus item rows; the parent resolves IDs."""

    @staticmethod
    def get_by_id(_item_id: int | None):
        return None


class MemoryBoundGuideProvider(GuideSummaryProvider):
    """Keep only Guide catalogue summaries resident; materialize one detail on demand."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._detail_entries: dict[str, tuple[Path, int, dict[str, Any]]] = {}
        self._progress_quest_ids_by_guide: dict[str, tuple[int, ...]] = {}
        self._detail_cache_id = ""
        self._detail_cache: Guide | None = None
        # Bounded recent relations: avoid decoding the entire compact JSONL
        # when a Quest detail repeatedly asks about the same Guide links.
        self._fast_quest_relation_stamp: tuple[str, int, int, int, int] | None = None
        self._fast_quest_relation_cache: OrderedDict[int, tuple[str, ...]] = OrderedDict()
        self._entity_query_cache_stamp: tuple[int, int, int, int] | None = None

    def release_detail_cache(self) -> None:
        self._detail_cache_id = ""
        self._detail_cache = None

    def release_catalogue(self) -> None:
        """Drop reconstructible Guide summaries/details while keeping the provider reusable."""

        self.release_detail_cache()
        self._loaded = False
        self._guides = []
        self._by_id = {}
        self._by_category = defaultdict(list)
        self._by_entity = defaultdict(list)
        self._detail_entries = {}
        self._progress_quest_ids_by_guide = {}
        self._fast_quest_relation_stamp = None
        self._fast_quest_relation_cache = OrderedDict()
        self._entity_query_cache_stamp = None
        self.validation_errors = []

    def reload(self) -> list[Guide]:
        self.release_detail_cache()
        self._fast_quest_relation_stamp = None
        self._fast_quest_relation_cache = OrderedDict()
        self._detail_entries = {}
        self._progress_quest_ids_by_guide = {}
        self._entity_query_cache_stamp = None
        return super().reload()

    def get_by_id(self, guide_id: str) -> Guide | None:
        self._ensure_loaded()
        key = str(guide_id)
        if self._detail_cache_id == key and self._detail_cache is not None:
            return self._detail_cache
        entry = self._detail_entries.get(key)
        if entry is None:
            return None
        path, order, catalog_entry = entry
        guide = super()._load_guide(path, order, catalog_entry)
        if guide is None:
            return None
        self._compact_detail_raw(guide)
        self._detail_cache_id = key
        self._detail_cache = guide
        return guide

    def get_summary_by_id(self, guide_id: str) -> Guide | None:
        self._ensure_loaded()
        return self._by_id.get(str(guide_id))

    def progress_quest_ids_for(self, guide_id: str) -> tuple[int, ...]:
        self._ensure_loaded()
        return self._progress_quest_ids_by_guide.get(str(guide_id), ())

    def guide_ids_for_quest_fast(self, quest_id: int) -> tuple[str, ...] | None:
        """Resolve one quest from the validated compact index, without loading Guides.

        None means the index cannot be trusted and the caller must fall back.
        An empty tuple means a valid index explicitly contains no relation.
        """
        if self._loaded or self.include_drafts:
            return None
        path = GUIDE_COMPACT_CACHE
        if not _guide_compact_cache_valid(path, guides_dir=self.guides_dir):
            return None
        wanted_id = int(quest_id)
        try:
            stat = path.stat()
        except OSError:
            return None
        stamp = (str(path), stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns, stat.st_ino)
        cache = getattr(self, "_fast_quest_relation_cache", None)
        if cache is None:
            cache = OrderedDict()
            self._fast_quest_relation_cache = cache
        if getattr(self, "_fast_quest_relation_stamp", None) != stamp:
            cache.clear()
            self._fast_quest_relation_stamp = stamp
        elif wanted_id in cache:
            cache.move_to_end(wanted_id)
            return cache[wanted_id]
        available: set[str] = set()
        indexed: set[str] = set()
        matches: set[str] = set()
        expected_guides: int | None = None
        expected_indexes: int | None = None
        meta_seen = False
        try:
            with path.open("r", encoding="utf-8") as stream:
                for raw_line in stream:
                    line = raw_line.strip()
                    if not line:
                        continue
                    # Validate *every* JSONL row. A truncated or corrupt row
                    # must not make an incomplete relation lookup look valid.
                    row = json.loads(line)
                    if not isinstance(row, dict):
                        return None
                    if row.get("kind") == "meta":
                        if meta_seen:
                            return None
                        meta_seen = True
                        # Schema-2 header signatures alone cannot prove that
                        # the body survived a cleanly truncated cache write.
                        # Never turn an incomplete index into an empty relation.
                        count = row.get("guide_count")
                        index_count = row.get("entity_index_count")
                        if (type(count) is not int or count <= 0
                                or type(index_count) is not int or index_count < 0):
                            return None
                        expected_guides = count
                        expected_indexes = index_count
                        continue
                    if not meta_seen or row.get("kind") not in ("guide", "entity_index"):
                        return None
                    if not isinstance(row.get("value"), dict):
                        return None
                    value = row["value"]
                    if row.get("kind") == "guide":
                        guide_id = value.get("id")
                        if not isinstance(guide_id, str) or not guide_id or guide_id in available:
                            return None
                        available.add(guide_id)
                        continue
                    if row.get("kind") != "entity_index":
                        return None
                    guide_id = value.get("guide_id")
                    keys = value.get("entity_keys")
                    if (not isinstance(guide_id, str) or not guide_id
                            or guide_id in indexed or not isinstance(keys, list)):
                        return None
                    indexed.add(guide_id)
                    if any(
                        not isinstance(key, list) or len(key) != 2
                        or not isinstance(key[0], str) or not key[0]
                        or type(key[1]) is not int or key[1] <= 0
                        for key in keys
                    ):
                        return None
                    if any(
                        key[0] == "quest" and key[1] == wanted_id
                        for key in keys
                    ):
                        matches.add(guide_id)
        except (OSError, UnicodeError, ValueError, TypeError):
            return None
        if (not meta_seen or not available or not indexed.issubset(available)
                or (expected_guides is not None and len(available) != expected_guides)
                or (expected_indexes is not None and len(indexed) != expected_indexes)):
            return None
        # Do not retain a result if a concurrent rebuild changed the file
        # during the scan. The next call must revalidate that generation.
        try:
            final_stat = path.stat()
        except OSError:
            return None
        if (final_stat.st_size, final_stat.st_mtime_ns,
                final_stat.st_ctime_ns, final_stat.st_ino) != stamp[1:]:
            cache.clear()
            self._fast_quest_relation_stamp = None
            return None
        result = tuple(sorted(matches))
        cache[wanted_id] = result
        cache.move_to_end(wanted_id)
        if len(cache) > 64:
            cache.popitem(last=False)
        return result

    def get_guides_for_entity(self, entity_type: str, entity_id: int) -> list[Guide]:
        self._ensure_loaded()
        wanted_type = str(entity_type)
        wanted_id = int(entity_id)
        key = (wanted_type, wanted_id)
        if (not bool(getattr(self, "include_drafts", False))
                and not bool(getattr(self, "_building_compact_cache", False))):
            # A memoized negative (or positive) relation must never survive a
            # different compact generation. Cache hits do no JSON decoding;
            # a single stat is enough to notice an atomic writer replacement.
            try:
                generation_stat = GUIDE_COMPACT_CACHE.stat()
                generation = (
                    generation_stat.st_size, generation_stat.st_mtime_ns,
                    generation_stat.st_ctime_ns, generation_stat.st_ino,
                )
            except OSError:
                generation = None
            if getattr(self, "_entity_query_cache_stamp", None) != generation:
                self._by_entity.clear()
                self._entity_query_cache_stamp = generation
        if key in self._by_entity:
            matches = self._by_entity[key]
            if not bool(getattr(self, "_building_compact_cache", False)):
                # Insertion-order eviction is FIFO unless cache hits refresh
                # recency. Keep frequently opened entity links in the 64 cap.
                self._by_entity.pop(key)
                self._by_entity[key] = matches
            return list(matches)

        if (not bool(getattr(self, "include_drafts", False))
                and _guide_compact_cache_valid(
                    GUIDE_COMPACT_CACHE,
                    guides_dir=self.guides_dir,
                )):
            try:
                # The signature check precedes the reader. Pin its current
                # generation so another Atlas worker cannot silently replace
                # the JSONL while we build and memoize one relation.
                before = GUIDE_COMPACT_CACHE.stat()
                generation = (
                    before.st_size, before.st_mtime_ns,
                    before.st_ctime_ns, before.st_ino,
                )
                matches: list[Guide] = []
                indexed_ids: set[str] = set()
                expected_indexes: int | None = None
                with GUIDE_COMPACT_CACHE.open("r", encoding="utf-8") as stream:
                    for raw_line in stream:
                        line = raw_line.strip()
                        if not line:
                            continue
                        if '"kind":"meta"' in line:
                            meta = json.loads(line)
                            count = meta.get("entity_index_count") if isinstance(meta, dict) else None
                            if (expected_indexes is not None or type(count) is not int
                                    or count < 0):
                                raise ValueError("Guide entity index metadata malformed")
                            expected_indexes = count
                            continue
                        # Entity rows are much richer than Guide home rows.
                        # Avoid decoding unrelated summaries on navigation.
                        if '"kind":"entity_index"' not in line:
                            continue
                        row = json.loads(line)
                        if not isinstance(row, dict) or row.get("kind") != "entity_index":
                            raise ValueError("Guide entity index row malformed")
                        value = row.get("value")
                        if not isinstance(value, dict):
                            raise ValueError("Guide entity index value malformed")
                        guide_id = value.get("guide_id")
                        raw_keys = value.get("entity_keys")
                        if (not isinstance(guide_id, str) or not guide_id
                                or guide_id not in self._by_id or guide_id in indexed_ids
                                or not isinstance(raw_keys, list)):
                            raise ValueError("Guide entity index incomplete or duplicated")
                        indexed_ids.add(guide_id)
                        if any(
                            not isinstance(raw_key, list) or len(raw_key) != 2
                            or not isinstance(raw_key[0], str) or not raw_key[0]
                            or type(raw_key[1]) is not int or raw_key[1] <= 0
                            for raw_key in raw_keys
                        ):
                            raise ValueError("Guide entity keys malformed")
                        if any(
                            raw_key[0] == wanted_type and raw_key[1] == wanted_id
                            for raw_key in raw_keys
                        ):
                            matches.append(self._by_id[guide_id])
                if expected_indexes is None or expected_indexes != len(indexed_ids):
                    raise ValueError("Guide entity index truncated")
                after = GUIDE_COMPACT_CACHE.stat()
                if (after.st_size, after.st_mtime_ns,
                        after.st_ctime_ns, after.st_ino) != generation:
                    raise ValueError("Guide entity index changed during lookup")
                matches = sorted(
                    matches,
                    key=lambda guide: (guide.order, normalize_text(guide.title), guide.id),
                )
                self._remember_entity_query(key, matches)
                return matches
            except (OSError, UnicodeError, ValueError, TypeError) as exc:
                # An atomic cache replacement may race this reader. Do not
                # retain a partial result; use the existing source fallback.
                logging.getLogger(__name__).warning(
                    "Guide compact entity index unreadable; source fallback: %s", exc,
                )
        matches: list[Guide] = []
        for guide_id in tuple(self._by_id):
            detail = self.get_by_id(guide_id)
            if detail is None:
                continue
            if any(
                ref.entity_type == wanted_type and int(ref.entity_id) == wanted_id
                for ref in detail.linked_entities
            ):
                matches.append(self._by_id[guide_id])
        self.release_detail_cache()
        matches = sorted(
            matches,
            key=lambda guide: (guide.order, normalize_text(guide.title), guide.id),
        )
        self._remember_entity_query(key, matches)
        return matches

    def _remember_entity_query(self, key: tuple[str, int], matches: list[Guide]) -> None:
        # Reuse the inherited relation index lazily, including negative results.
        # Home still installs no bulk entity index. Catalogue release/reload
        # clears this same owner; never retain heavyweight Guide details here.
        self._by_entity[key] = list(matches)
        if not bool(getattr(self, "_building_compact_cache", False)):
            while len(self._by_entity) > 64:
                self._by_entity.pop(next(iter(self._by_entity)))

    def _load(self) -> None:
        default_guides_dir = Path(GUIDES_DIR).resolve(strict=False)
        current_guides_dir = Path(self.guides_dir).resolve(strict=False)
        if current_guides_dir != default_guides_dir or self.include_drafts:
            # A compact cache signed for the default published catalogue
            # excludes draft guides. Never hide drafts requested by a caller.
            self._load_in_process()
            return
        if _guide_compact_cache_valid(
            GUIDE_COMPACT_CACHE,
            guides_dir=self.guides_dir,
        ):
            try:
                # A packaged EXE benefits from the same lightweight summaries:
                # do not parse the full Guide source graph just because frozen.
                self._load_from_compact_cache()
                return
            except (OSError, UnicodeError, ValueError, RuntimeError) as exc:
                logging.getLogger(__name__).warning(
                    "Guide compact cache rejected; rebuilding from sources: %s", exc,
                )
        if bool(getattr(sys, "frozen", False)):
            # No python -m child is available from a frozen executable.
            self._load_in_process()
            return
        self._load_from_compact_subprocess()

    def _load_from_compact_cache(self) -> None:
        # Detect an atomic cache replacement between validation and install.
        first = GUIDE_COMPACT_CACHE.stat()
        generation = (first.st_size, first.st_mtime_ns, first.st_ctime_ns, first.st_ino)
        entries = self._guide_entries()
        entry_by_file = {
            path.name: (path, order, dict(catalog_entry))
            for order, (path, catalog_entry) in enumerate(entries)
        }
        summaries: list[Guide] = []
        self._detail_entries = {}
        self._progress_quest_ids_by_guide = {}
        with GUIDE_COMPACT_CACHE.open("r", encoding="utf-8") as stream:
            meta = json.loads(stream.readline())
            expected = meta.get("guide_count") if isinstance(meta, dict) else None
            if type(expected) is not int or expected <= 0:
                raise RuntimeError("Cache compact Guide sans nombre de guides vérifiable")
            for raw_line in stream:
                line = raw_line.strip()
                # Cache schema 2 keeps heavy entity indexes on separate lines.
                # Filter textually before json.loads() so Guide home never
                # materializes those temporary Python objects.
                if not line or '"kind":"guide"' not in line:
                    continue
                row = json.loads(line)
                if not isinstance(row, dict) or row.get("kind") != "guide":
                    continue
                value = row.get("value")
                if not isinstance(value, dict):
                    continue
                guide = self._summary_from_compact_row(value)
                source_file = str(value.get("source_file") or "")
                entry = entry_by_file.get(source_file)
                if entry is None:
                    continue
                summaries.append(guide)
                self._detail_entries[guide.id] = entry
                self._progress_quest_ids_by_guide[guide.id] = self._progress_quest_ids_from_row(value)
        if (not summaries or len(summaries) != expected
                or len(self._detail_entries) != expected):
            raise RuntimeError("Cache compact Guide tronqué ou avec des guides dupliqués")
        final = GUIDE_COMPACT_CACHE.stat()
        if (final.st_size, final.st_mtime_ns, final.st_ctime_ns, final.st_ino) != generation:
            raise RuntimeError("Cache compact Guide remplacé pendant le chargement")
        self._install_summaries(summaries, {})

    def _load_from_compact_subprocess(self) -> None:
        # Reading guide_complet.json in Atlas temporarily creates a very large
        # Python object graph. Windows' allocator keeps many of those arenas
        # reserved after json.loads() returns. Build summaries in a disposable
        # process so only the compact rows ever enter Atlas' long-lived heap.
        entries = self._guide_entries()
        entry_by_file = {
            path.name: (path, order, dict(catalog_entry))
            for order, (path, catalog_entry) in enumerate(entries)
        }
        completed = subprocess.run(
            [
                sys.executable,
                "-m",
                "app.modules.encyclopedia.providers.memory_bound_guide_provider",
                _DUMP_COMPACT_FLAG,
            ],
            cwd=ROOT_DIR,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=90,
            check=True,
        )
        summaries: list[Guide] = []
        self._detail_entries = {}
        self._progress_quest_ids_by_guide = {}
        for raw_line in completed.stdout.splitlines():
            line = raw_line.strip()
            if not line:
                continue
            row = json.loads(line)
            if not isinstance(row, dict):
                continue
            guide = self._summary_from_compact_row(row)
            source_file = str(row.get("source_file") or "")
            entry = entry_by_file.get(source_file)
            if entry is None:
                continue
            summaries.append(guide)
            self._detail_entries[guide.id] = entry
            self._progress_quest_ids_by_guide[guide.id] = self._progress_quest_ids_from_row(row)
        if not summaries:
            raise RuntimeError("L'extraction compacte des Guides n'a produit aucun résultat")
        self._install_summaries(summaries, {})

    def _load_in_process(self) -> None:
        entries = self._guide_entries()
        summaries: list[Guide] = []
        by_entity_ids: dict[tuple[str, int], set[str]] = defaultdict(set)
        seen_ids: set[str] = set()
        self._detail_entries = {}
        self._progress_quest_ids_by_guide = {}

        for order, (path, catalog_entry) in enumerate(entries):
            payload = self._read_json(path, None)
            if not isinstance(payload, dict):
                continue
            guide_id = str(payload.get("id") or catalog_entry.get("id") or path.stem).strip()
            if not guide_id or guide_id in seen_ids:
                continue
            completeness = str(payload.get("completeness_status") or "complete").strip().casefold()
            if completeness not in GUIDE_COMPLETENESS_STATUSES:
                completeness = "draft"
            if completeness == "draft" and not self.include_drafts:
                continue
            summary, entity_keys = self._summary_from_payload(
                payload,
                catalog_entry,
                guide_id=guide_id,
                order=order,
                source_file=path.name,
            )
            seen_ids.add(guide_id)
            summaries.append(summary)
            self._detail_entries[guide_id] = (path, order, dict(catalog_entry))
            self._progress_quest_ids_by_guide[guide_id] = tuple(summary.quest_ids)
            for entity_key in entity_keys:
                by_entity_ids[entity_key].add(guide_id)

        self._install_summaries(summaries, by_entity_ids)
        if bool(getattr(self, "_building_compact_cache", False)):
            self._by_entity = defaultdict(
                list,
                {
                    entity_key: [
                        self._by_id[guide_id]
                        for guide_id in sorted(guide_ids)
                        if guide_id in self._by_id
                    ]
                    for entity_key, guide_ids in by_entity_ids.items()
                },
            )

    def _install_summaries(
        self,
        summaries: list[Guide],
        by_entity_ids: dict[tuple[str, int], set[str]],
    ) -> None:
        self._guides = sorted(
            summaries,
            key=lambda guide: (
                self._category_sort_key(guide.category),
                guide.order,
                normalize_text(guide.title),
                guide.id,
            ),
        )
        self._by_id = {guide.id: guide for guide in self._guides}

        by_category: dict[str, list[Guide]] = defaultdict(list)
        for guide in self._guides:
            by_category[guide.category].append(guide)
        self._by_category = defaultdict(
            list,
            {
                category: sorted(
                    values,
                    key=lambda guide: (guide.order, normalize_text(guide.title), guide.id),
                )
                for category, values in by_category.items()
            },
        )
        # Entity links are scanned from the compact cache on explicit
        # navigation instead of retaining a global map on the Guide home.
        self._by_entity = defaultdict(list)


def _build_compact_guide_cache(path: Path) -> int:
    source_generation = _guide_compact_source_signature(GUIDES_DIR)
    provider = MemoryBoundGuideProvider(
        guides_dir=GUIDES_DIR,
        dofus_item_provider=_CompactGuideNoopItemProvider(),
    )
    provider._building_compact_cache = True
    provider._load_in_process()
    if _guide_compact_source_signature(GUIDES_DIR) != source_generation:
        raise RuntimeError("Guide sources changed during compact-cache build")
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    # All Atlas instances can rebuild this shared source cache concurrently.
    # Never reuse a fixed .tmp path: keep publish atomic and writers isolated.
    temporary = path.with_name(f".{path.name}.{os.getpid()}.{uuid4().hex}.tmp")

    def line(payload: dict[str, object]) -> str:
        return json.dumps(
            payload,
            ensure_ascii=False,
            separators=(",", ":"),
        ) + "\n"

    # Build the inverse link index once instead of iterating over every
    # entity and its linked Guide objects for each catalogue row.
    entity_keys_by_guide: dict[str, set[object]] = defaultdict(set)
    for entity_key, linked_guides in provider._by_entity.items():
        for linked_guide in linked_guides:
            entity_keys_by_guide[str(linked_guide.id)].add(entity_key)

    try:
        with temporary.open("w", encoding="utf-8", newline="\n") as stream:
            stream.write(
                line(
                    {
                        "kind": "meta",
                        "schema_version": _GUIDE_COMPACT_SCHEMA,
                        "source_signature": source_generation,
                        "guide_count": len(provider._guides),
                        "entity_index_count": sum(
                            bool(entity_keys_by_guide.get(str(guide.id)))
                            for guide in provider._guides
                        ),
                    }
                )
            )
            for guide in provider._guides:
                entity_keys = entity_keys_by_guide.get(str(guide.id), set())
                stream.write(
                    line(
                        {
                            "kind": "guide",
                            "value": _summary_payload(guide),
                        }
                    )
                )
                if entity_keys:
                    stream.write(
                        line(
                            {
                                "kind": "entity_index",
                                "value": _entity_index_payload(guide.id, entity_keys),
                            }
                        )
                    )
        if _guide_compact_source_signature(GUIDES_DIR) != source_generation:
            raise RuntimeError("Guide sources changed before compact-cache publication")
        temporary.replace(path)
    finally:
        # Large Guide JSONL cache writers must not leak partial generations
        # after a disk error; the previous complete cache stays readable.
        temporary.unlink(missing_ok=True)
    print(
        json.dumps(
            {"guide_count": len(provider._guides), "path": str(path)},
            ensure_ascii=False,
            separators=(",", ":"),
        )
    )
    return 0


def _dump_compact_default_guides() -> int:
    provider = MemoryBoundGuideProvider(
        guides_dir=GUIDES_DIR,
        dofus_item_provider=_CompactGuideNoopItemProvider(),
    )
    provider._load_in_process()
    for guide in provider._guides:
        entity_keys = {
            entity_key
            for entity_key, guides in provider._by_entity.items()
            if any(candidate.id == guide.id for candidate in guides)
        }
        print(
            json.dumps(
                _summary_payload(guide),
                ensure_ascii=False,
                separators=(",", ":"),
            )
        )
    return 0


def _build_manual_runtime_compact_cache_in_worker() -> int:
    """Build the manual Guide sidecar inside this already-disposable worker."""

    from app.modules.encyclopedia.providers import QuestProvider
    from app.modules.encyclopedia.services.guide_ultime_manual_runtime_core import (
        write_manual_runtime_compact_cache,
    )
    from app.modules.encyclopedia.services.guide_ultime_manual_runtime_service import (
        GuideUltimeManualRuntimeService,
    )

    class _ColdProgressService:
        pass

    progress = _ColdProgressService()
    service = GuideUltimeManualRuntimeService(
        progress,
        progress,
        progress,
        quest_provider=QuestProvider(),
        autoload=False,
        cache_manual_bundle=False,
        compact_runtime=True,
        use_disk_cache=False,
    )
    if not service.available or not service.cards:
        raise RuntimeError("Route manuelle compacte Guide indisponible")
    return write_manual_runtime_compact_cache(service)


def _ensure_compact_guide_cache_cli() -> int:
    # Use the same validated source signature, row cardinality and entity
    # relation checks as regular preload. A syntactically plausible partial
    # JSONL cache must not become "ready" through this CLI entry point.
    count = ensure_guide_compact_cache()
    if count <= 0 and bool(getattr(sys, "frozen", False)):
        # Preserve the old in-process recovery when Python -m cannot launch
        # from a frozen executable. Never attempt a nested Python child.
        code = int(_build_compact_guide_cache(GUIDE_COMPACT_CACHE) or 0)
        if code != 0:
            return code
        count = ensure_guide_compact_cache()
    if count <= 0:
        raise RuntimeError("Guide compact cache unavailable after ensure")

    manual_count = _build_manual_runtime_compact_cache_in_worker()
    print(
        json.dumps(
            {
                "guide_count": count,
                "manual_card_count": manual_count,
                "path": str(GUIDE_COMPACT_CACHE),
            },
            ensure_ascii=False,
            separators=(",", ":"),
        )
    )
    return 0

if __name__ == "__main__" and _ENSURE_COMPACT_CACHE_FLAG in sys.argv:
    raise SystemExit(_ensure_compact_guide_cache_cli())


if __name__ == "__main__" and _BUILD_COMPACT_CACHE_FLAG in sys.argv:
    try:
        guide_cache_path = Path(sys.argv[sys.argv.index(_BUILD_COMPACT_CACHE_FLAG) + 1])
    except (ValueError, IndexError):
        raise SystemExit(2)
    raise SystemExit(_build_compact_guide_cache(guide_cache_path))

if __name__ == "__main__" and _DUMP_COMPACT_FLAG in sys.argv:
    raise SystemExit(_dump_compact_default_guides())


__all__ = [
    "GUIDE_COMPACT_CACHE",
    "MemoryBoundGuideProvider",
    "ensure_guide_compact_cache",
]

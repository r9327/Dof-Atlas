from __future__ import annotations

import io
import json
import os
import subprocess
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from contextlib import redirect_stdout
from unittest.mock import Mock, patch

from app.modules.encyclopedia.providers.memory_bound_achievement_provider import (
    MemoryBoundAchievementProvider,
    _achievement_from_dict,
    _dump_default_detail,
    _dump_compact_default_catalogue,
    _build_compact_cache,
    _unique_cache_temporary_path,
)


class AchievementCompactSubprocessTests(unittest.TestCase):
    def test_cold_catalogue_worker_reuses_one_pass_loader(self):
        from app.modules.encyclopedia.models.achievement import AchievementCategory

        provider = Mock()
        provider._categories = {8: AchievementCategory(
            id=8, name="Catégorie", parent_id=0, order=0, achievement_ids=(123,),
        )}
        provider._achievements = [_achievement_from_dict({
            "id": 123, "category_id": 8, "name": "Succès de contrôle",
        })]
        output = io.StringIO()
        with (
            patch(
                "app.modules.encyclopedia.providers.memory_bound_achievement_provider.MemoryBoundAchievementProvider",
                return_value=provider,
            ),
            redirect_stdout(output),
        ):
            self.assertEqual(_dump_compact_default_catalogue(), 0)
        provider._load_disposable_worker_fast.assert_called_once_with()
        provider._load_in_process.assert_not_called()
        rows = [json.loads(line) for line in output.getvalue().splitlines()]
        self.assertEqual([row["kind"] for row in rows], ["category", "achievement"])
        self.assertEqual(rows[1]["value"]["id"], 123)
        self.assertEqual(rows[1]["value"]["name"], "Succès de contrôle")

    def test_malformed_completed_output_never_installs_and_closes_tempfiles(self):
        provider = Mock()
        handles = []
        def run(*_args, **kwargs):
            handles.extend((kwargs["stdout"], kwargs["stderr"]))
            kwargs["stdout"].write("not json\n")
            self.assertEqual(kwargs["timeout"], 90)
            self.assertNotEqual(kwargs["stdout"], subprocess.PIPE)
            return subprocess.CompletedProcess([], 0)

        with patch(
            "app.modules.encyclopedia.providers.memory_bound_achievement_provider.subprocess.run",
            side_effect=run,
        ):
            with self.assertRaises(json.JSONDecodeError):
                MemoryBoundAchievementProvider._load_from_compact_subprocess(provider)
        provider._install_compact_rows.assert_not_called()
        self.assertTrue(all(handle.closed for handle in handles))

    def test_error_output_is_file_backed_and_failure_keeps_diagnostic(self):
        handles = []
        def run(*_args, **kwargs):
            handles.extend((kwargs["stdout"], kwargs["stderr"]))
            for handle in handles:
                self.assertFalse(handle.closed)
                self.assertGreaterEqual(handle.fileno(), 0)
            self.assertNotEqual(handles[0].fileno(), handles[1].fileno())
            kwargs["stderr"].write("synthetic subprocess failure\n")
            return subprocess.CompletedProcess([], 2)

        with patch(
            "app.modules.encyclopedia.providers.memory_bound_achievement_provider.subprocess.run",
            side_effect=run,
        ):
            with self.assertRaisesRegex(RuntimeError, "synthetic subprocess failure"):
                MemoryBoundAchievementProvider._load_from_compact_subprocess(object())
        self.assertEqual(len(handles), 2)
        self.assertTrue(all(handle.closed for handle in handles))

    def test_worker_overrides_ambient_legacy_stdout_encoding(self):
        with (
            patch.dict(os.environ, {"PYTHONIOENCODING": "cp1252", "PYTHONUTF8": "0"}),
            patch(
                "app.modules.encyclopedia.providers.memory_bound_achievement_provider.subprocess.run",
                return_value=subprocess.CompletedProcess([], 2),
            ) as start,
        ):
            with self.assertRaises(RuntimeError):
                MemoryBoundAchievementProvider._load_from_compact_subprocess(object())

        child_env = start.call_args.kwargs["env"]
        self.assertEqual(child_env["PYTHONIOENCODING"], "utf-8")
        self.assertEqual(child_env["PYTHONUTF8"], "1")

    def test_timeout_does_not_parse_partial_output_or_install_catalogue(self):
        provider = Mock()
        handles = []
        def run(*args, **kwargs):
            handles.extend((kwargs["stdout"], kwargs["stderr"]))
            kwargs["stdout"].write("partial")
            raise subprocess.TimeoutExpired(args[0], kwargs["timeout"])

        with patch(
            "app.modules.encyclopedia.providers.memory_bound_achievement_provider.subprocess.run",
            side_effect=run,
        ):
            with self.assertRaisesRegex(RuntimeError, "interrompue après 90 s"):
                MemoryBoundAchievementProvider._load_from_compact_subprocess(provider)
        provider._install_compact_rows.assert_not_called()
        self.assertTrue(all(handle.closed for handle in handles))

    def test_completed_worker_output_installs_rows_once_after_process_exit(self):
        from app.modules.encyclopedia.achievement_catalog_policy import RETAINED_TOP_CATEGORY_IDS
        provider = Mock()
        category_id = next(iter(RETAINED_TOP_CATEGORY_IDS))
        def run(*_args, **kwargs):
            provider._install_compact_rows.assert_not_called()
            for row in (
                {"kind": "category", "value": {"id": category_id, "name": "Catégorie"}},
                {"kind": "achievement", "value": {"id": 123, "name": "Succès", "category_id": category_id}},
            ):
                kwargs["stdout"].write(json.dumps(row) + "\n")
            return subprocess.CompletedProcess([], 0)

        with patch(
            "app.modules.encyclopedia.providers.memory_bound_achievement_provider.subprocess.run",
            side_effect=run,
        ):
            MemoryBoundAchievementProvider._load_from_compact_subprocess(provider)
        provider._install_compact_rows.assert_called_once()
        self.assertEqual([row.id for row in provider._install_compact_rows.call_args.args[1]], [123])


class AchievementCompactRowIdentityTests(unittest.TestCase):

    def test_compact_category_resolves_deep_links_without_summary_reads(self) -> None:
        from types import SimpleNamespace

        provider = MemoryBoundAchievementProvider()
        provider._compact_retained_set = frozenset({10, 11})
        provider._compact_category_ids = {
            1: (10, 11), 2: (10,), 3: (11,),
        }
        provider._categories = {
            1: SimpleNamespace(parent_id=0),
            2: SimpleNamespace(parent_id=1),
            3: SimpleNamespace(parent_id=1),
        }
        with (
            patch.object(provider, "_ensure_loaded"),
            patch.object(provider, "_summary_by_id",
                         side_effect=AssertionError("no JSONL summary on deep link")),
        ):
            self.assertEqual(provider.catalogue_category_for_id(10), 2)
            self.assertEqual(provider.catalogue_category_for_id(11), 3)
            self.assertIsNone(provider.catalogue_category_for_id(99))
            provider._compact_category_ids = {1: (10,)}
            self.assertEqual(provider.catalogue_category_for_id(10), 1)
            provider._compact_category_ids = {5: (10,)}
            self.assertIsNone(provider.catalogue_category_for_id(10))

    def test_compact_visible_batch_opens_jsonl_only_once(self) -> None:
        from app.modules.encyclopedia.providers import memory_bound_achievement_provider as mod

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "success.jsonl"
            rows = (
                {"kind": "achievement", "value": {
                    "id": 10, "name": "Premier", "level": 20, "points": 5}},
                {"kind": "achievement", "value": {
                    "id": 11, "name": "Second", "level": 40, "points": 10}},
            )
            content = b""
            offsets = {}
            for row in rows:
                payload = (json.dumps(row) + "\n").encode("utf-8")
                offsets[row["value"]["id"]] = (len(content), len(payload))
                content += payload
            path.write_bytes(content)
            provider = MemoryBoundAchievementProvider()
            provider._compact_retained_set = frozenset({10, 11})
            provider._compact_external_index = offsets
            open_real = Path.open
            opens = []

            def counted_open(target, *args, **kwargs):
                if target == path:
                    opens.append(True)
                return open_real(target, *args, **kwargs)

            with (
                patch.object(mod, "ACHIEVEMENT_COMPACT_CACHE", path),
                patch.object(provider, "_ensure_loaded"),
                patch.object(provider, "_summary_by_id",
                             side_effect=AssertionError("no rich object for valid compact rows")),
                patch.object(Path, "open", counted_open),
            ):
                self.assertEqual(provider.catalogue_rows_by_ids([10, 11]), [
                    (10, "Premier", 20, 5),
                    (11, "Second", 40, 10),
                ])
                self.assertEqual(len(opens), 1)

    def test_compact_batch_ignores_malformed_span_types_while_retaining_valid_rows(self):
        from app.modules.encyclopedia.providers import memory_bound_achievement_provider as mod

        with tempfile.TemporaryDirectory() as directory:
            cache = Path(directory) / "success.jsonl"
            valid = (
                json.dumps({"kind": "achievement", "value": {
                    "id": 10, "name": "Valide", "level": 50, "points": 5,
                }}) + "\n"
            ).encode("utf-8")
            cache.write_bytes(valid)
            provider = MemoryBoundAchievementProvider()
            provider._compact_retained_set = frozenset({10, 11})
            provider._compact_retained_ids = (10, 11)
            provider._compact_external_index = {10: (0, len(valid))}
            with (
                patch.object(mod, "ACHIEVEMENT_COMPACT_CACHE", cache),
                patch.object(provider, "_ensure_loaded"),
                patch.object(provider, "catalogue_row_by_id",
                             side_effect=lambda ident: None),
            ):
                self.assertEqual(provider.catalogue_rows_by_ids([10]), [
                    (10, "Valide", 50, 5),
                ])
                for broken in (
                    ("bad", 4), (True, 4), (0, False),
                    (0, -1), (0, len(valid) + 1),
                    ("0", "4"), (0,), [],
                ):
                    with self.subTest(span=broken):
                        provider._compact_external_index[11] = broken
                        self.assertEqual(
                            provider.catalogue_rows_by_ids([10, 11]),
                            [(10, "Valide", 50, 5), None],
                        )

    def test_compact_visible_batch_falls_back_for_invalid_offset(self) -> None:
        from types import SimpleNamespace
        from app.modules.encyclopedia.providers import memory_bound_achievement_provider as mod

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "success.jsonl"
            payload = (json.dumps({"kind": "achievement", "value": {
                "id": 10, "name": "Valide", "level": 1, "points": 3,
            }}) + "\n").encode("utf-8")
            path.write_bytes(payload)
            provider = MemoryBoundAchievementProvider()
            provider._compact_retained_set = frozenset({10, 11})
            provider._compact_external_index = {
                10: (0, len(payload)),
                11: (10 ** 12, 2 ** 31),  # Never an unbounded read.
            }
            fallback = SimpleNamespace(name="Récupéré", level=10, points=7)
            with (
                patch.object(mod, "ACHIEVEMENT_COMPACT_CACHE", path),
                patch.object(provider, "_ensure_loaded"),
                patch.object(provider, "_summary_by_id",
                             side_effect=lambda ident: fallback if ident == 11 else None),
                patch.object(provider, "is_retained", return_value=True),
            ):
                self.assertEqual(provider.catalogue_rows_by_ids([10, 11, 99]), [
                    (10, "Valide", 1, 3),
                    (11, "Récupéré", 10, 7),
                    None,
                ])

    def test_compact_search_uses_one_file_and_never_materializes_rich_rows(self):
        from app.modules.encyclopedia.providers import memory_bound_achievement_provider as mod

        with tempfile.TemporaryDirectory() as directory:
            cache = Path(directory) / "success.jsonl"
            rows = (
                {"kind": "achievement", "value": {
                    "id": 10, "name": "First", "search_text": "grand_monstre",
                }},
                {"kind": "achievement", "value": {
                    "id": 11, "name": "Second", "search_text": "petit_monstre",
                }},
                {"kind": "achievement", "value": {
                    "id": 12, "name": "Third", "search_text": "grand_monstre_rare",
                }},
            )
            offsets = {}
            content = b""
            for row in rows:
                payload = (json.dumps(row) + "\n").encode("utf-8")
                offsets[row["value"]["id"]] = (len(content), len(payload))
                content += payload
            cache.write_bytes(content)
            provider = MemoryBoundAchievementProvider()
            provider._compact_retained_ids = (10, 11, 12)
            provider._compact_retained_set = frozenset((10, 11, 12))
            provider._compact_external_index = offsets
            opened = []
            original_open = Path.open

            def count_open(path, *args, **kwargs):
                if path == cache:
                    opened.append(True)
                return original_open(path, *args, **kwargs)

            with (
                patch.object(mod, "ACHIEVEMENT_COMPACT_CACHE", cache),
                patch.object(provider, "_ensure_loaded"),
                patch.object(provider, "_summary_by_id",
                             side_effect=AssertionError("rich Success should stay cold")),
                patch.object(Path, "open", count_open),
            ):
                self.assertEqual(provider.search_catalogue_ids("grand monstre"), (10, 12))
                self.assertEqual(len(opened), 1)

    def test_compact_search_reuses_lightweight_strings_across_queries(self):
        from app.modules.encyclopedia.providers import memory_bound_achievement_provider as mod

        with tempfile.TemporaryDirectory() as directory:
            cache = Path(directory) / "success.jsonl"
            rows = [
                {"kind": "achievement", "value": {
                    "id": 10, "search_text": "grand_monstre",
                }},
                {"kind": "achievement", "value": {
                    "id": 11, "search_text": "petit_monstre",
                }},
            ]
            data = b""
            offsets = {}
            for row in rows:
                raw = (json.dumps(row) + "\n").encode("utf-8")
                offsets[row["value"]["id"]] = (len(data), len(raw))
                data += raw
            cache.write_bytes(data)
            provider = MemoryBoundAchievementProvider()
            provider._compact_retained_ids = (10, 11)
            provider._compact_retained_set = frozenset((10, 11))
            provider._compact_external_index = offsets
            real_open = Path.open
            opened = []

            def counted_open(path, *args, **kwargs):
                if path == cache:
                    opened.append(True)
                return real_open(path, *args, **kwargs)

            with (
                patch.object(mod, "ACHIEVEMENT_COMPACT_CACHE", cache),
                patch.object(provider, "_ensure_loaded"),
                patch.object(provider, "_summary_by_id",
                             side_effect=AssertionError("rich details stay cold")),
                patch.object(Path, "open", counted_open),
            ):
                self.assertEqual(provider.search_catalogue_ids("grand"), (10,))
                self.assertEqual(provider.search_catalogue_ids("monstre"), (10, 11))
                self.assertEqual(provider.search_catalogue_ids("petit"), (11,))
                self.assertEqual(len(opened), 1)

    def test_compact_search_cache_invalidates_after_atomic_file_swap(self):
        from app.modules.encyclopedia.providers import memory_bound_achievement_provider as mod

        with tempfile.TemporaryDirectory() as directory:
            cache = Path(directory) / "success.jsonl"
            first = (json.dumps({"kind": "achievement", "value": {
                "id": 10, "search_text": "grand",
            }}) + "\n").encode("utf-8")
            second = (json.dumps({"kind": "achievement", "value": {
                "id": 10, "search_text": "petit",
            }}) + "\n").encode("utf-8")
            self.assertEqual(len(first), len(second))
            cache.write_bytes(first)
            provider = MemoryBoundAchievementProvider()
            provider._compact_retained_ids = (10,)
            provider._compact_retained_set = frozenset({10})
            provider._compact_external_index = {10: (0, len(first))}
            with (
                patch.object(mod, "ACHIEVEMENT_COMPACT_CACHE", cache),
                patch.object(provider, "_ensure_loaded"),
            ):
                self.assertEqual(provider.search_catalogue_ids("grand"), (10,))
                replacement = cache.with_name("replacement.jsonl")
                replacement.write_bytes(second)
                stat = cache.stat()
                os.utime(replacement, ns=(stat.st_atime_ns, stat.st_mtime_ns))
                replacement.replace(cache)
                self.assertEqual(provider.search_catalogue_ids("grand"), ())
                self.assertEqual(provider.search_catalogue_ids("petit"), (10,))

    def test_precomputed_sidecar_search_needs_no_jsonl_scan(self):
        from app.modules.encyclopedia.providers import memory_bound_achievement_provider as mod

        with tempfile.TemporaryDirectory() as directory:
            cache = Path(directory) / "success.jsonl"
            category = {"kind": "category", "value": {
                "id": 1, "name": "Quêtes", "parent_id": 0,
                "order": 0, "achievement_ids": [10],
            }}
            rows = [
                {"kind": "meta", "cache_generation": "one-pair"},
                category,
                {"kind": "achievement", "value": {
                    "id": 10, "search_text": "grand_monstre",
                    "name": "Grand monstre", "level": 42, "points": 10,
                }},
            ]
            data = b""
            offsets = {}
            for row in rows:
                raw = (json.dumps(row) + "\n").encode("utf-8")
                if row["kind"] == "achievement":
                    offsets["10"] = [len(data), len(raw)]
                data += raw
            cache.write_bytes(data)
            sidecar = mod._achievement_compact_index_path(cache)
            payload = {
                "cache_generation": "one-pair",
                "retained_ids": [10],
                "offsets": offsets,
                "by_category": {"1": [10]},
                "search_texts": ["grand_monstre"],
                "startup_rows": [[10, "Grand monstre", 42, 10]],
            }
            sidecar.write_text(json.dumps(payload), encoding="utf-8")
            provider = MemoryBoundAchievementProvider()
            with (
                patch.object(mod, "ACHIEVEMENT_COMPACT_CACHE", cache),
                patch.object(mod, "_achievement_compact_cache_valid", return_value=True),
            ):
                provider._load_from_compact_cache()
                self.assertEqual(provider._compact_search_text_index, {10: "grand_monstre"})
                with (
                    patch.object(provider, "_ensure_loaded"),
                    patch.object(Path, "open",
                                 side_effect=AssertionError("search must not scan JSONL")),
                ):
                    self.assertEqual(provider.search_catalogue_ids("grand"), (10,))
                    self.assertEqual(provider.search_catalogue_ids("petit"), ())
                    self.assertEqual(provider.catalogue_rows_by_ids([10]), [(10, "Grand monstre", 42, 10)])
                    self.assertEqual(provider.catalogue_row_by_id(10), (10, "Grand monstre", 42, 10))

                # Replacing only the sidecar must invalidate resident rows.
                replacement = sidecar.with_suffix(".replacement")
                payload["startup_rows"] = [[10, "Autre nom", 42, 10]]
                replacement.write_text(json.dumps(payload), encoding="utf-8")
                replacement.replace(sidecar)
                with patch.object(provider, "_ensure_loaded"):
                    self.assertEqual(provider.catalogue_rows_by_ids([10]), [(10, "Grand monstre", 42, 10)])
                    self.assertEqual(provider._compact_startup_rows, {})

                # Old schema-5 sidecars need no migration or forced rebuild.
                payload.pop("search_texts")
                payload.pop("startup_rows")
                sidecar.write_text(json.dumps(payload), encoding="utf-8")
                provider._load_from_compact_cache()
                self.assertIsNone(provider._compact_search_text_index)
                self.assertEqual(provider._compact_startup_rows, {})
                with patch.object(provider, "_ensure_loaded"):
                    self.assertEqual(provider.search_catalogue_ids("grand"), (10,))

                # The JSON sidecar must not silently coerce malformed
                # offsets into apparently valid seek positions.
                original_offset = list(offsets["10"])
                for bad_offset in (
                    [True, 10], [0.5, 10], ["0", 10],
                    [0, False], [0, -1], [0],
                ):
                    with self.subTest(offset=bad_offset):
                        payload["offsets"]["10"] = bad_offset
                        payload["retained_ids"] = [True, 10]
                        sidecar.write_text(json.dumps(payload), encoding="utf-8")
                        provider._load_from_compact_cache()
                        self.assertEqual(provider._compact_retained_ids, (10,))
                        self.assertNotIn(10, provider._compact_external_index)

                # Category membership is a primitive index, not permission
                # to coerce booleans/floats/strings into another Success ID.
                payload["offsets"]["10"] = original_offset
                payload["retained_ids"] = [True, 10, 10, -7, 0, 10]
                payload["by_category"] = {
                    "1": [True, 10, "10", 10.0, 10, 9999, 10],
                    "2": [9999],
                    "03": [10],
                    "not-an-id": [10],
                }
                sidecar.write_text(json.dumps(payload), encoding="utf-8")
                provider._load_from_compact_cache()
                self.assertEqual(provider._compact_retained_ids, (10,))
                self.assertEqual(provider._compact_category_ids, {
                    1: (10,), 2: (),
                })
                with patch.object(provider, "_ensure_loaded"):
                    self.assertEqual(provider.catalogue_ids(1), (10,))
                    self.assertEqual(provider.count_by_category(1), 1)
                    self.assertEqual(provider.catalogue_ids(3), ())

    def test_startup_projection_is_bounded_and_rejects_invalid_rows(self):
        decode = MemoryBoundAchievementProvider._decode_startup_rows
        self.assertEqual(decode([
            [10, "Nom", None, 5], [10, "Autre", 1, 5], [True, "Bool", 1, 5],
            [11, "Level", True, 5], [11, "Points", 1, -5], [99, "Externe", 1, 5],
            [11, "Valide", 20, 3],
        ], frozenset({10, 11})), {
            10: (10, "Nom", None, 5), 11: (11, "Valide", 20, 3),
        })
        self.assertEqual(decode([[10, "Nom", 1, 5]] * 513, frozenset({10})), {})

    def test_compact_search_falls_back_only_for_broken_row_and_preserves_order(self):
        from types import SimpleNamespace
        from app.modules.encyclopedia.providers import memory_bound_achievement_provider as mod

        with tempfile.TemporaryDirectory() as directory:
            cache = Path(directory) / "success.jsonl"
            raw = (json.dumps({"kind": "achievement", "value": {
                "id": 10, "search_text": "grand_monstre",
            }}) + "\n").encode("utf-8")
            cache.write_bytes(raw)
            provider = MemoryBoundAchievementProvider()
            provider._compact_retained_ids = (10, 11)
            provider._compact_retained_set = frozenset((10, 11))
            provider._compact_external_index = {10: (0, len(raw)), 11: (0, -1)}
            with (
                patch.object(mod, "ACHIEVEMENT_COMPACT_CACHE", cache),
                patch.object(provider, "_ensure_loaded"),
                patch.object(provider, "_summary_by_id",
                             side_effect=lambda ident: SimpleNamespace(
                                 search_text="grand_monstre",
                             ) if ident == 11 else None) as fallback,
            ):
                self.assertEqual(provider.search_catalogue_ids("grand monstre"), (10, 11))
                fallback.assert_called_once_with(11)

    def test_compact_search_rejects_malformed_offsets_without_losing_valid_ids(self):
        from app.modules.encyclopedia.providers import memory_bound_achievement_provider as mod

        with tempfile.TemporaryDirectory() as directory:
            cache = Path(directory) / "success.jsonl"
            raw = (json.dumps({"kind": "achievement", "value": {
                "id": 10, "search_text": "grand_monstre",
            }}) + "\n").encode("utf-8")
            cache.write_bytes(raw)
            provider = MemoryBoundAchievementProvider()
            provider._compact_retained_ids = (10, 11)
            provider._compact_retained_set = frozenset({10, 11})
            broken_spans = (
                None, (), (0,), [], ("bad", 2), (True, 2),
                (0, False), (0, -1), (0, len(raw) + 1),
            )
            with (
                patch.object(mod, "ACHIEVEMENT_COMPACT_CACHE", cache),
                patch.object(provider, "_ensure_loaded"),
                patch.object(
                    provider, "_summary_by_id",
                    side_effect=OSError("missing compact row"),
                ) as recover,
                patch.object(mod.logging.getLogger(mod.__name__), "exception") as logged,
            ):
                for span in broken_spans:
                    with self.subTest(span=span):
                        provider._compact_external_index = {
                            10: (0, len(raw)), 11: span,
                        }
                        provider._compact_search_text_index = None
                        provider._compact_search_generation = None
                        self.assertEqual(
                            provider.search_catalogue_ids("grand monstre"), (10,),
                        )
                self.assertEqual(recover.call_count, len(broken_spans))
                self.assertEqual(logged.call_count, len(broken_spans))

    def test_compact_progress_reads_reject_bad_spans_and_wrong_achievement(self) -> None:
        from app.modules.encyclopedia.providers import memory_bound_achievement_provider as mod

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "success.jsonl"
            row = {"kind": "achievement", "value": {
                "id": 10, "category_name": "Quêtes",
                "progress_objectives": [[100, "npc", "Parler", "", []]],
            }}
            payload = (json.dumps(row) + "\n").encode("utf-8")
            path.write_bytes(payload)
            provider = MemoryBoundAchievementProvider()
            provider._compact_retained_ids = (10, 11, 12, 13)
            provider._compact_retained_set = frozenset(provider._compact_retained_ids)
            provider._compact_external_index = {
                10: (0, len(payload)),
                11: (0, len(payload)),  # Valid JSON but belongs to a different ID.
                12: (0, -1),  # read(-1) used to allocate the entire remaining file.
                13: (len(payload) + 1, len(payload)),
            }
            expected = (10, "Quêtes", ((100, "npc", "Parler", "", ()),))
            with (
                patch.object(mod, "ACHIEVEMENT_COMPACT_CACHE", path),
                patch.object(provider, "_ensure_loaded"),
            ):
                self.assertEqual(provider.progress_row_by_id(10), expected)
                for ident in (11, 12, 13):
                    with self.subTest(ident=ident):
                        self.assertIsNone(provider.progress_row_by_id(ident))
                self.assertEqual(provider.progress_catalogue(), (expected,))

    def test_malformed_progress_offsets_do_not_hide_valid_catalogue(self) -> None:
        from app.modules.encyclopedia.providers import memory_bound_achievement_provider as mod

        with tempfile.TemporaryDirectory() as directory:
            cache = Path(directory) / "success.jsonl"
            data = b""
            offsets = {}
            for ident in (10, 12):
                row = (json.dumps({"kind": "achievement", "value": {
                    "id": ident, "category_name": "Quêtes",
                    "progress_objectives": [],
                }}) + "\n").encode("utf-8")
                offsets[ident] = (len(data), len(row))
                data += row
            cache.write_bytes(data)
            provider = MemoryBoundAchievementProvider()
            provider._compact_retained_ids = (10, 11, 12)
            provider._compact_retained_set = frozenset({10, 11, 12})
            good = ((10, "Quêtes", ()), (12, "Quêtes", ()))
            broken_spans = ((), (0,), ("bad", 1), (True, 3),
                            (0, False), (0, -1), (0, len(data) + 1))
            with (
                patch.object(mod, "ACHIEVEMENT_COMPACT_CACHE", cache),
                patch.object(provider, "_ensure_loaded"),
            ):
                for broken in broken_spans:
                    with self.subTest(span=broken):
                        provider._compact_external_index = {
                            **offsets, 11: broken,
                        }
                        self.assertIsNone(provider.progress_row_by_id(11))
                        self.assertEqual(provider.progress_catalogue(), good)

    def test_malformed_detail_offset_falls_back_to_matching_cached_row(self) -> None:
        from app.modules.encyclopedia.providers import memory_bound_achievement_provider as mod

        with tempfile.TemporaryDirectory() as directory:
            cache = Path(directory) / "success.jsonl"
            cache.write_text(
                json.dumps({"kind": "achievement", "value": {
                    "id": 10, "name": "Détail conservé",
                }}) + "\n",
                encoding="utf-8",
            )
            provider = MemoryBoundAchievementProvider()
            provider._compact_retained_set = frozenset({10})
            with patch.object(mod, "ACHIEVEMENT_COMPACT_CACHE", cache):
                for broken in ((), (0,), ("bad", 8), (False, 8),
                               (0, True), (0, -1)):
                    with self.subTest(span=broken):
                        provider._compact_external_index = {10: broken}
                        row = provider._compact_value_by_id(10)
                        self.assertIsNotNone(row)
                        self.assertEqual(row["name"], "Détail conservé")

    def test_one_progress_seek_error_preserves_other_compact_rows(self) -> None:
        from app.modules.encyclopedia.providers import memory_bound_achievement_provider as mod

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "success.jsonl"
            offsets = {}
            content = b""
            for ident in (10, 11, 12):
                encoded = (json.dumps({"kind": "achievement", "value": {
                    "id": ident, "category_name": "Quêtes",
                    "progress_objectives": [],
                }}) + "\n").encode("utf-8")
                offsets[ident] = (len(content), len(encoded))
                content += encoded
            path.write_bytes(content)
            broken_offset = offsets[11][0]
            real_open = Path.open

            class BrokenRowStream(io.BytesIO):
                def seek(self, offset, whence=0):
                    if whence == 0 and offset == broken_offset:
                        raise OSError("transient seek failure on one Success")
                    return super().seek(offset, whence)

            def fake_open(target, *args, **kwargs):
                if target == path and args and args[0] == "rb":
                    return BrokenRowStream(content)
                return real_open(target, *args, **kwargs)

            provider = MemoryBoundAchievementProvider()
            provider._compact_retained_ids = (10, 11, 12)
            provider._compact_retained_set = frozenset({10, 11, 12})
            provider._compact_external_index = offsets
            with (
                patch.object(mod, "ACHIEVEMENT_COMPACT_CACHE", path),
                patch.object(provider, "_ensure_loaded"),
                patch.object(Path, "open", fake_open),
            ):
                self.assertEqual(provider.progress_catalogue(), (
                    (10, "Quêtes", ()),
                    (12, "Quêtes", ()),
                ))

    def test_compact_progress_catalogue_keeps_valid_rows_around_corrupt_json(self) -> None:
        from app.modules.encyclopedia.providers import memory_bound_achievement_provider as mod

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "success.jsonl"
            data = b""
            offsets = {}
            for ident, payload in (
                (10, {"kind": "achievement", "value": {
                    "id": 10, "category_name": "A", "progress_objectives": [],
                }}),
                (11, b"{not-valid-json}"),
                (12, {"kind": "achievement", "value": {
                    "id": 12, "category_name": "C", "progress_objectives": [],
                }}),
            ):
                row = (
                    payload if isinstance(payload, bytes)
                    else json.dumps(payload).encode("utf-8")
                ) + b"\n"
                offsets[ident] = (len(data), len(row))
                data += row
            path.write_bytes(data)
            provider = MemoryBoundAchievementProvider()
            provider._compact_retained_ids = (10, 11, 12)
            provider._compact_retained_set = frozenset((10, 11, 12))
            provider._compact_external_index = offsets
            with (
                patch.object(mod, "ACHIEVEMENT_COMPACT_CACHE", path),
                patch.object(provider, "_ensure_loaded"),
            ):
                self.assertIsNone(provider.progress_row_by_id(11))
                self.assertEqual(provider.progress_catalogue(), (
                    (10, "A", ()),
                    (12, "C", ()),
                ))

    def test_cli_ensure_repairs_invalid_sidecar_and_reuses_complete_one(self):
        from app.modules.encyclopedia.providers import memory_bound_achievement_provider as mod

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "success.jsonl"
            path.write_text('{"kind":"meta","cache_generation":"a"}\n', encoding="utf-8")
            sidecar = mod._achievement_compact_index_path(path)
            valid = {
                "achievement_count": 2, "retained_count": 1,
                "retained_ids": [10], "offsets": {"10": [30, 40]},
                "cache_generation": "a",
            }
            with (
                patch.object(mod, "ACHIEVEMENT_COMPACT_CACHE", path),
                patch.object(mod, "_achievement_compact_cache_valid", return_value=True),
                patch.object(mod, "_build_compact_cache_unlocked", return_value=0) as repair,
                redirect_stdout(io.StringIO()) as output,
            ):
                for payload in ([], {"achievement_count": 99},
                                {**valid, "cache_generation": "b"}):
                    with self.subTest(payload=payload):
                        sidecar.write_text(json.dumps(payload), encoding="utf-8")
                        self.assertEqual(mod._ensure_compact_cache_cli(), 0)
                self.assertEqual(repair.call_count, 3)
                sidecar.write_text(json.dumps(valid), encoding="utf-8")
                self.assertEqual(mod._ensure_compact_cache_cli(), 0)
                self.assertEqual(repair.call_count, 3)
                self.assertEqual(json.loads(output.getvalue())["achievement_count"], 2)

    def test_locked_builder_repairs_positive_count_but_missing_offset_sidecar(self):
        from app.modules.encyclopedia.providers import memory_bound_achievement_provider as mod

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "success.jsonl"
            path.write_text('{"kind":"meta"}\n', encoding="utf-8")
            mod._achievement_compact_index_path(path).write_text(
                '{"achievement_count":99}', encoding="utf-8",
            )
            with (
                patch.object(mod, "_achievement_compact_cache_valid", return_value=True),
                patch.object(mod, "_build_compact_cache_unlocked", return_value=0) as rebuild,
                redirect_stdout(io.StringIO()),
            ):
                self.assertEqual(mod._build_compact_cache(path), 0)
                rebuild.assert_called_once_with(path)

    def test_locked_builder_reuses_complete_valid_offset_sidecar(self):
        from app.modules.encyclopedia.providers import memory_bound_achievement_provider as mod

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "success.jsonl"
            path.write_text('{"kind":"meta"}\n', encoding="utf-8")
            mod._achievement_compact_index_path(path).write_text(json.dumps({
                "achievement_count": 3, "retained_count": 2,
                "retained_ids": [10, 11],
                "offsets": {"10": [30, 40], "11": [70, 50]},
            }), encoding="utf-8")
            with (
                patch.object(mod, "_achievement_compact_cache_valid", return_value=True),
                patch.object(mod, "_build_compact_cache_unlocked",
                             side_effect=AssertionError("complete cache must be reused")),
                redirect_stdout(io.StringIO()),
            ):
                self.assertEqual(mod._build_compact_cache(path), 0)

    def test_preload_rejects_same_count_wrong_offset_ids_or_negative_lengths(self):
        from app.modules.encyclopedia.providers import memory_bound_achievement_provider as mod

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "success.jsonl"
            path.write_text('{"kind":"meta"}\n', encoding="utf-8")
            sidecar = mod._achievement_compact_index_path(path)
            worker_result = subprocess.CompletedProcess(
                args=[], returncode=0,
                stdout='{"achievement_count":2}\n', stderr="",
            )
            for offsets in ({"99": [10, 20]}, {"10": [10, -1]},
                            {"10": [-1, 20]}, {"10": [0, True]}):
                with self.subTest(offsets=offsets):
                    sidecar.write_text(json.dumps({
                        "achievement_count": 2, "retained_count": 1,
                        "retained_ids": [10], "offsets": offsets,
                    }), encoding="utf-8")
                    with (
                        patch.object(mod, "_achievement_compact_cache_valid", return_value=True),
                        patch.object(mod.sys, "frozen", False, create=True),
                        patch.object(mod.subprocess, "run",
                                     return_value=worker_result) as worker,
                    ):
                        self.assertEqual(mod.ensure_achievement_compact_cache(path=path), 2)
                        worker.assert_called_once()
                    with (
                        patch.object(mod, "_achievement_compact_cache_valid", return_value=True),
                        patch.object(mod, "_build_compact_cache_unlocked",
                                     return_value=0) as repair,
                        redirect_stdout(io.StringIO()),
                    ):
                        self.assertEqual(mod._build_compact_cache(path), 0)
                        repair.assert_called_once_with(path)

    def test_ensure_success_preload_rebuilds_invalid_existing_sidecar(self):
        from app.modules.encyclopedia.providers import memory_bound_achievement_provider as mod

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "success.jsonl"
            path.write_text('{"kind":"meta"}\n', encoding="utf-8")
            sidecar = mod._achievement_compact_index_path(path)
            sidecar.write_text('{"achievement_count":100}', encoding="utf-8")
            completed = subprocess.CompletedProcess(
                args=[], returncode=0,
                stdout='{"achievement_count":100}\n', stderr="",
            )
            with (
                patch.object(mod, "_achievement_compact_cache_valid", return_value=True),
                patch.object(mod.sys, "frozen", False, create=True),
                patch.object(mod.subprocess, "run", return_value=completed) as worker,
            ):
                self.assertEqual(mod.ensure_achievement_compact_cache(path=path), 100)
                worker.assert_called_once()

    def test_ensure_success_preload_reuses_valid_sidecar_without_worker(self):
        from app.modules.encyclopedia.providers import memory_bound_achievement_provider as mod

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "success.jsonl"
            path.write_text('{"kind":"meta"}\n', encoding="utf-8")
            sidecar = mod._achievement_compact_index_path(path)
            sidecar.write_text(json.dumps({
                "achievement_count": 3, "retained_count": 2,
                "retained_ids": [10, 11],
                "offsets": {"10": [30, 40], "11": [70, 50]},
            }), encoding="utf-8")
            with (
                patch.object(mod, "_achievement_compact_cache_valid", return_value=True),
                patch.object(mod.subprocess, "run",
                             side_effect=AssertionError("must reuse cache")),
            ):
                self.assertEqual(mod.ensure_achievement_compact_cache(path=path), 3)

    def test_success_cache_rejects_replaced_source_with_identical_mtime(self):
        from app.modules.encyclopedia.providers import memory_bound_achievement_provider as mod

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "achievements.json"
            source.write_text("{}", encoding="utf-8")
            compact = root / "success.jsonl"
            sidecar = mod._achievement_compact_index_path(compact)
            sidecar.write_text("{}", encoding="utf-8")
            signature = mod._achievement_compact_source_signature(root)
            self.assertEqual(len(signature[0]), 5)
            compact.write_text(json.dumps({
                "kind": "meta",
                "schema_version": mod._ACHIEVEMENT_COMPACT_SCHEMA,
                "source_signature": signature,
            }) + "\n", encoding="utf-8")
            self.assertTrue(mod._achievement_compact_cache_valid(compact, data_dir=root))
            previous = source.stat()
            replacement = root / "replacement.json"
            replacement.write_text("[]", encoding="utf-8")
            os.utime(replacement, ns=(previous.st_atime_ns, previous.st_mtime_ns))
            self.assertEqual(replacement.stat().st_size, previous.st_size)
            replacement.replace(source)
            self.assertFalse(mod._achievement_compact_cache_valid(compact, data_dir=root))

    def test_stable_mismatched_compact_generation_is_not_loaded(self):
        from app.modules.encyclopedia.providers import memory_bound_achievement_provider as mod

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "catalog.jsonl"
            sidecar = mod._achievement_compact_index_path(path)
            path.write_text(
                "\n".join(json.dumps(row) for row in (
                    {"kind": "meta", "cache_generation": "new-catalog"},
                    {"kind": "category", "value": {"id": 8, "name": "Group"}},
                    {"kind": "achievement", "value": {"id": 10}},
                )) + "\n", encoding="utf-8",
            )
            sidecar.write_text(json.dumps({
                "cache_generation": "old-index",
                "achievement_count": 1, "retained_count": 1,
                "retained_ids": [10], "offsets": {"10": [5, 6]},
            }), encoding="utf-8")
            provider = MemoryBoundAchievementProvider()
            with (
                patch.object(mod, "ACHIEVEMENT_COMPACT_CACHE", path),
                patch.object(mod, "_achievement_compact_cache_valid", return_value=True),
            ):
                with self.assertRaisesRegex(RuntimeError, "générations différentes"):
                    provider._load_from_compact_cache()
                with patch.object(mod.subprocess, "run", return_value=subprocess.CompletedProcess(
                    args=[], returncode=0,
                    stdout='{"achievement_count":1}\n', stderr="",
                )) as rebuild:
                    self.assertEqual(mod.ensure_achievement_compact_cache(path=path), 1)
                    rebuild.assert_called_once()

    def test_compact_sidecar_swap_during_read_cannot_install_mixed_catalogue(self):
        from app.modules.encyclopedia.providers import memory_bound_achievement_provider as mod

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            compact = root / "catalog.jsonl"
            sidecar = mod._achievement_compact_index_path(compact)
            compact.write_text(
                "\n".join(json.dumps(row) for row in (
                    {"kind": "meta"},
                    {"kind": "category", "value": {"id": 8, "name": "Test"}},
                    {"kind": "achievement", "value": {"id": 10}},
                )) + "\n", encoding="utf-8",
            )
            sidecar.write_text(json.dumps({
                "retained_ids": [10], "offsets": {},
            }), encoding="utf-8")
            provider = MemoryBoundAchievementProvider()
            initial = tuple(provider._compact_retained_ids)
            real_stat = Path.stat
            checks = []

            def concurrent_replace(path, *args, **kwargs):
                value = real_stat(path, *args, **kwargs)
                if path == sidecar:
                    checks.append(True)
                    if len(checks) == 2:
                        return type("ChangedStat", (), {
                            "st_size": value.st_size,
                            "st_mtime_ns": value.st_mtime_ns,
                            "st_ctime_ns": value.st_ctime_ns + 1,
                            "st_ino": value.st_ino,
                        })()
                return value

            with (
                patch.object(mod, "ACHIEVEMENT_COMPACT_CACHE", compact),
                patch.object(mod, "_achievement_compact_cache_valid", return_value=True),
                patch.object(Path, "stat", concurrent_replace),
            ):
                with self.assertRaisesRegex(RuntimeError, "remplacé"):
                    provider._load_from_compact_cache()
            self.assertEqual(tuple(provider._compact_retained_ids), initial)
            self.assertEqual(len(checks), 2)

    def test_corrupt_compact_sidecar_falls_back_to_existing_worker(self):
        from app.modules.encyclopedia.providers import memory_bound_achievement_provider as mod

        provider = MemoryBoundAchievementProvider.__new__(MemoryBoundAchievementProvider)
        provider.data_dir = mod.RAW_QUEST_DATA_DIR
        with (
            patch.object(mod, "_achievement_compact_cache_valid", return_value=True),
            patch.object(provider, "_load_from_compact_cache",
                         side_effect=RuntimeError("invalid offsets")),
            patch.object(provider, "_load_from_compact_subprocess") as fallback,
        ):
            provider._load()
            fallback.assert_called_once_with()
            self.assertEqual(provider.last_catalogue_load_source, "DISPOSABLE_WORKER")

    def test_compact_builder_publishes_quest_index_without_duplicate_or_bad_refs(self):
        from types import SimpleNamespace
        from contextlib import redirect_stdout
        from io import StringIO
        from app.modules.encyclopedia.providers import memory_bound_achievement_provider as mod
        from app.modules.encyclopedia.models.achievement import AchievementCategory

        category = AchievementCategory(
            id=8, name="Retained", parent_id=0, order=0,
            achievement_ids=(10, 11),
        )
        data = [
            SimpleNamespace(
                id=10, category_id=8, subcategory_id=None,
                name="Succès 10", level=None, points=0,
                linked_quests=(
                    SimpleNamespace(entity_id=42),
                    SimpleNamespace(entity_id="42"),
                    SimpleNamespace(entity_id="invalid"),
                ),
            ),
            SimpleNamespace(
                id=11, category_id=8, subcategory_id=None,
                name="Succès 11", level=None, points=0,
                linked_quests=(
                    SimpleNamespace(entity_id=42),
                    SimpleNamespace(entity_id=99),
                ),
            ),
        ]
        provider = Mock()
        provider._achievements = data
        provider._categories = {8: category}
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "success.jsonl"
            with (
                patch.object(mod, "MemoryBoundAchievementProvider", return_value=provider),
                patch.object(mod, "RETAINED_TOP_CATEGORY_IDS", (8,)),
                patch.object(mod, "_achievement_compact_source_signature", return_value=[]),
                patch.object(mod, "_compact_achievement_dict",
                             side_effect=lambda a: {
                                 "id": a.id,
                                 "linked_quests": [{"entity_id": ref.entity_id}
                                                   for ref in a.linked_quests],
                             }),
                redirect_stdout(StringIO()),
            ):
                self.assertEqual(mod._build_compact_cache_unlocked(path), 0)
            sidecar = json.loads(mod._achievement_compact_index_path(path).read_text(
                encoding="utf-8",
            ))
            self.assertEqual(sidecar["by_quest"], {"42": [10, 11], "99": [11]})
            self.assertEqual(sidecar["by_quest_ref_count"], 3)
            self.assertEqual(sidecar["retained_count"], 2)
            # Lightweight builder/test rows are still valid without a search
            # attribute; runtime Achievement rows publish their real strings.
            self.assertEqual(sidecar["search_texts"], ["", ""])
            first = json.loads(path.read_text(encoding="utf-8").splitlines()[0])
            self.assertEqual(first["cache_generation"], sidecar["cache_generation"])

    def test_success_builder_cleans_temporary_pair_if_windows_replace_fails(self):
        from types import SimpleNamespace
        from app.modules.encyclopedia.providers import memory_bound_achievement_provider as mod
        from app.modules.encyclopedia.models.achievement import AchievementCategory

        provider = Mock()
        provider._categories = {
            8: AchievementCategory(id=8, name="Test", parent_id=0),
        }
        provider._achievements = [
            SimpleNamespace(id=10, category_id=8, subcategory_id=None,
                            name="Succès 10", level=None, points=0, linked_quests=()),
        ]
        with tempfile.TemporaryDirectory() as directory:
            cache = Path(directory) / "success.jsonl"
            index = mod._achievement_compact_index_path(cache)
            cache.write_text("previous catalogue", encoding="utf-8")
            index.write_text("previous index", encoding="utf-8")
            with (
                patch.object(mod, "MemoryBoundAchievementProvider", return_value=provider),
                patch.object(mod, "RETAINED_TOP_CATEGORY_IDS", (8,)),
                patch.object(mod, "_achievement_compact_source_signature",
                             return_value=[]),
                patch.object(mod, "_compact_achievement_dict",
                             return_value={"id": 10, "linked_quests": []}),
                patch.object(Path, "replace",
                             side_effect=OSError("Windows file locked")),
            ):
                with self.assertRaisesRegex(OSError, "Windows file locked"):
                    mod._build_compact_cache_unlocked(cache)
            self.assertEqual(cache.read_text(encoding="utf-8"), "previous catalogue")
            self.assertEqual(index.read_text(encoding="utf-8"), "previous index")
            self.assertEqual(
                [p for p in cache.parent.iterdir()
                 if p.name not in (cache.name, index.name)], [],
            )

    def test_success_builder_preserves_publication_error_if_cleanup_is_blocked(self):
        from types import SimpleNamespace
        from app.modules.encyclopedia.providers import memory_bound_achievement_provider as mod

        provider = Mock()
        provider._categories = {}
        provider._achievements = [
            SimpleNamespace(id=10, category_id=8, subcategory_id=None,
                            name="Succès 10", level=None, points=0, linked_quests=()),
        ]
        with tempfile.TemporaryDirectory() as directory:
            cache = Path(directory) / "success.jsonl"
            with (
                patch.object(mod, "MemoryBoundAchievementProvider", return_value=provider),
                patch.object(mod, "RETAINED_TOP_CATEGORY_IDS", (8,)),
                patch.object(mod, "_achievement_compact_source_signature",
                             return_value=[]),
                patch.object(mod, "_compact_achievement_dict",
                             return_value={"id": 10, "linked_quests": []}),
                patch.object(Path, "replace",
                             side_effect=OSError("publication blocked")),
                patch.object(Path, "unlink",
                             side_effect=PermissionError("cleanup blocked")),
            ):
                with self.assertLogs(mod.__name__, level="WARNING") as logs:
                    with self.assertRaisesRegex(OSError, "publication blocked"):
                        mod._build_compact_cache_unlocked(cache)
            self.assertEqual(len(logs.output), 2)
            self.assertTrue(all("cleanup blocked" in line for line in logs.output))

    def test_success_compact_builder_rejects_changed_sources_without_partial_publication(self):
        from types import SimpleNamespace
        from app.modules.encyclopedia.providers import memory_bound_achievement_provider as mod
        from app.modules.encyclopedia.models.achievement import AchievementCategory

        fake = Mock()
        fake._categories = {
            8: AchievementCategory(id=8, name="Test", parent_id=0),
        }
        fake._achievements = [
            SimpleNamespace(id=10, category_id=8, subcategory_id=None,
                            name="Succès 10", level=None, points=0, linked_quests=()),
        ]
        with tempfile.TemporaryDirectory() as directory:
            cache = Path(directory) / "success.jsonl"
            sidecar = mod._achievement_compact_index_path(cache)
            cache.write_text("old success\n", encoding="utf-8")
            sidecar.write_text("old offsets\n", encoding="utf-8")
            for signatures in (
                [[], [["changed", 1]]],
                [[], [], [["changed", 2]]],
            ):
                with self.subTest(signatures=signatures):
                    with (
                        patch.object(mod, "MemoryBoundAchievementProvider", return_value=fake),
                        patch.object(mod, "RETAINED_TOP_CATEGORY_IDS", (8,)),
                        patch.object(mod, "_compact_achievement_dict",
                                     return_value={"id": 10, "linked_quests": []}),
                        patch.object(mod, "_achievement_compact_source_signature",
                                     side_effect=signatures),
                        redirect_stdout(io.StringIO()),
                    ):
                        with self.assertRaisesRegex(RuntimeError, "Success sources changed"):
                            mod._build_compact_cache_unlocked(cache)
                    self.assertEqual(cache.read_text(encoding="utf-8"), "old success\n")
                    self.assertEqual(sidecar.read_text(encoding="utf-8"), "old offsets\n")
                    self.assertEqual(
                        [p for p in cache.parent.iterdir()
                         if p.name not in (cache.name, sidecar.name)], [],
                    )

    def test_new_sidecar_quest_relations_skip_jsonl_scan_and_preserve_order(self):
        from app.modules.encyclopedia.providers import memory_bound_achievement_provider as mod

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            cache = root / "success.jsonl"
            sidecar = mod._achievement_compact_index_path(cache)
            cache.write_text("\n".join(json.dumps(row) for row in (
                {"kind": "meta"},
                {"kind": "category", "value": {"id": 8, "name": "Test"}},
                {"kind": "external_start"},
            )) + "\n", encoding="utf-8")
            sidecar.write_text(json.dumps({
                "retained_ids": [10, 20],
                "by_quest": {"42": [20, 10], "99": [10]},
                "by_quest_ref_count": 3,
            }), encoding="utf-8")
            provider = MemoryBoundAchievementProvider()
            with (
                patch.object(mod, "ACHIEVEMENT_COMPACT_CACHE", cache),
                patch.object(mod, "_achievement_compact_cache_valid", return_value=True),
            ):
                provider._load_from_compact_cache()
                with patch.object(Path, "open",
                                  side_effect=AssertionError("unexpected JSONL scan")):
                    self.assertEqual(provider._compact_achievement_ids_for_quest(42), (20, 10))
                    self.assertEqual(provider._compact_achievement_ids_for_quest(99), (10,))
                    self.assertEqual(provider._compact_achievement_ids_for_quest(100), ())

    def test_old_sidecar_without_by_quest_remains_searchable(self):
        from app.modules.encyclopedia.providers import memory_bound_achievement_provider as mod

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            cache = root / "success.jsonl"
            cache.write_text("\n".join(json.dumps(row) for row in (
                {"kind": "meta"},
                {"kind": "category", "value": {"id": 8, "name": "Test"}},
                {"kind": "achievement", "value": {
                    "id": 10, "linked_quests": [{"entity_id": 42}],
                }},
                {"kind": "external_start"},
            )) + "\n", encoding="utf-8")
            mod._achievement_compact_index_path(cache).write_text(
                json.dumps({"retained_ids": [10]}), encoding="utf-8",
            )
            provider = MemoryBoundAchievementProvider()
            with (
                patch.object(mod, "ACHIEVEMENT_COMPACT_CACHE", cache),
                patch.object(mod, "_achievement_compact_cache_valid", return_value=True),
            ):
                provider._load_from_compact_cache()
                self.assertIsNone(provider._compact_quest_ids_by_quest)
                self.assertEqual(provider._compact_achievement_ids_for_quest(42), (10,))

    def test_new_map_is_discarded_after_same_mtime_atomic_jsonl_change(self):
        from app.modules.encyclopedia.providers import memory_bound_achievement_provider as mod

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            cache = root / "success.jsonl"
            sidecar = mod._achievement_compact_index_path(cache)

            def publish(path, quest):
                path.write_text("\n".join(json.dumps(row, separators=(",", ":"))
                                          for row in (
                                              {"kind": "meta"},
                                              {"kind": "category", "value": {
                                                  "id": 8, "name": "Test",
                                              }},
                                              {"kind": "achievement", "value": {
                                                  "id": 10, "linked_quests": [
                                                      {"entity_id": quest},
                                                  ],
                                              }},
                                              {"kind": "external_start"},
                                          )) + "\n", encoding="utf-8")

            publish(cache, 42)
            sidecar.write_text(json.dumps({
                "retained_ids": [10],
                "by_quest": {"42": [10]}, "by_quest_ref_count": 1,
            }), encoding="utf-8")
            provider = MemoryBoundAchievementProvider()
            with (
                patch.object(mod, "ACHIEVEMENT_COMPACT_CACHE", cache),
                patch.object(mod, "_achievement_compact_cache_valid", return_value=True),
            ):
                provider._load_from_compact_cache()
                self.assertEqual(provider._compact_achievement_ids_for_quest(42), (10,))
                previous = cache.stat()
                candidate = root / "replacement.jsonl"
                publish(candidate, 99)
                os.utime(candidate, ns=(previous.st_atime_ns, previous.st_mtime_ns))
                self.assertEqual(previous.st_size, candidate.stat().st_size)
                candidate.replace(cache)
                self.assertEqual(provider._compact_achievement_ids_for_quest(42), ())
                self.assertIsNone(provider._compact_quest_ids_by_quest)
                self.assertEqual(provider._compact_achievement_ids_for_quest(99), (10,))

    def test_new_relation_map_invalidates_after_sidecar_swap_same_size_and_mtime(self):
        from app.modules.encyclopedia.providers import memory_bound_achievement_provider as mod

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            cache = root / "success.jsonl"
            sidecar = mod._achievement_compact_index_path(cache)
            cache.write_text("\n".join(json.dumps(row, separators=(",", ":"))
                                      for row in (
                                          {"kind": "meta"},
                                          {"kind": "category", "value": {
                                              "id": 8, "name": "Test",
                                          }},
                                          {"kind": "achievement", "value": {
                                              "id": 10, "linked_quests": [
                                                  {"entity_id": 42},
                                              ],
                                          }},
                                          {"kind": "external_start"},
                                      )) + "\n", encoding="utf-8")

            def publish(path, quest):
                path.write_text(json.dumps({
                    "retained_ids": [10],
                    "by_quest": {str(quest): [10]},
                    "by_quest_ref_count": 1,
                }), encoding="utf-8")

            publish(sidecar, 42)
            provider = MemoryBoundAchievementProvider()
            with (
                patch.object(mod, "ACHIEVEMENT_COMPACT_CACHE", cache),
                patch.object(mod, "_achievement_compact_cache_valid", return_value=True),
            ):
                provider._load_from_compact_cache()
                self.assertEqual(provider._compact_achievement_ids_for_quest(42), (10,))
                previous = sidecar.stat()
                candidate = root / "new.idx.json"
                publish(candidate, 99)
                os.utime(candidate, ns=(previous.st_atime_ns, previous.st_mtime_ns))
                self.assertEqual(previous.st_size, candidate.stat().st_size)
                candidate.replace(sidecar)
                self.assertEqual(provider._compact_achievement_ids_for_quest(42), (10,))
                self.assertIsNone(provider._compact_quest_ids_by_quest)
                # Canonical JSONL still describes quest 42, not sidecar 99.
                self.assertEqual(provider._compact_achievement_ids_for_quest(99), ())

    def test_overlong_numeric_quest_key_uses_fallback_instead_of_crashing(self):
        from app.modules.encyclopedia.providers import memory_bound_achievement_provider as mod

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            cache = root / "success.jsonl"
            cache.write_text("\n".join(json.dumps(row) for row in (
                {"kind": "meta"},
                {"kind": "category", "value": {"id": 8, "name": "Test"}},
                {"kind": "achievement", "value": {
                    "id": 10, "linked_quests": [{"entity_id": 42}],
                }},
                {"kind": "external_start"},
            )) + "\n", encoding="utf-8")
            mod._achievement_compact_index_path(cache).write_text(json.dumps({
                "retained_ids": [10],
                "by_quest": {"9" * 5000: [10]},
                "by_quest_ref_count": 1,
            }), encoding="utf-8")
            provider = MemoryBoundAchievementProvider()
            with (
                patch.object(mod, "ACHIEVEMENT_COMPACT_CACHE", cache),
                patch.object(mod, "_achievement_compact_cache_valid", return_value=True),
            ):
                provider._load_from_compact_cache()
                self.assertIsNone(provider._compact_quest_ids_by_quest)
                self.assertEqual(provider._compact_achievement_ids_for_quest(42), (10,))

    def test_invalid_sidecar_quest_map_falls_back_to_canonical_scan(self):
        from app.modules.encyclopedia.providers import memory_bound_achievement_provider as mod

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            cache = root / "success.jsonl"
            sidecar = mod._achievement_compact_index_path(cache)
            cache.write_text("\n".join(json.dumps(row) for row in (
                {"kind": "meta"},
                {"kind": "category", "value": {"id": 8, "name": "Test"}},
                {"kind": "achievement", "value": {
                    "id": 10, "linked_quests": [{"entity_id": 42}],
                }},
                {"kind": "external_start"},
            )) + "\n", encoding="utf-8")
            sidecar.write_text(json.dumps({
                "retained_ids": [10],
                "by_quest": {"42": [10]},
                "by_quest_ref_count": 2,
            }), encoding="utf-8")
            provider = MemoryBoundAchievementProvider()
            with (
                patch.object(mod, "ACHIEVEMENT_COMPACT_CACHE", cache),
                patch.object(mod, "_achievement_compact_cache_valid", return_value=True),
            ):
                provider._load_from_compact_cache()
                self.assertIsNone(provider._compact_quest_ids_by_quest)
                self.assertEqual(provider._compact_achievement_ids_for_quest(42), (10,))

    def test_quest_link_truncation_is_not_cached_and_repairs_on_next_lookup(self):
        from app.modules.encyclopedia.providers import memory_bound_achievement_provider as mod

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "success.jsonl"
            provider = MemoryBoundAchievementProvider()
            provider._compact_retained_ids = (10, 20)
            rows = [
                {"kind": "meta"},
                {"kind": "achievement", "value": {
                    "id": 10, "linked_quests": [{"entity_id": 42}],
                }},
                {"kind": "achievement", "value": {
                    "id": 20, "linked_quests": [],
                }},
                {"kind": "external_start"},
            ]

            def publish(records):
                path.write_text(
                    "\n".join(json.dumps(row, separators=(",", ":"))
                              for row in records) + "\n", encoding="utf-8",
                )

            with patch.object(mod, "ACHIEVEMENT_COMPACT_CACHE", path):
                publish(rows[:2])
                self.assertEqual(provider._compact_achievement_ids_for_quest(99), ())
                self.assertEqual(len(provider._compact_quest_link_cache), 0)
                publish(rows)
                self.assertEqual(provider._compact_achievement_ids_for_quest(42), (10,))
                self.assertEqual(provider._compact_achievement_ids_for_quest(99), ())
                self.assertIn(99, provider._compact_quest_link_cache)

    def test_quest_link_cache_invalidates_atomic_same_mtime_replacement(self):
        from app.modules.encyclopedia.providers import memory_bound_achievement_provider as mod

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / "success.jsonl"
            provider = MemoryBoundAchievementProvider()
            provider._compact_retained_ids = (10,)

            def publish(target, quest):
                target.write_text(
                    "\n".join(json.dumps(row, separators=(",", ":")) for row in (
                        {"kind": "meta"},
                        {"kind": "achievement", "value": {
                            "id": 10, "linked_quests": [{"entity_id": quest}],
                        }},
                        {"kind": "external_start"},
                    )) + "\n", encoding="utf-8",
                )

            with patch.object(mod, "ACHIEVEMENT_COMPACT_CACHE", path):
                publish(path, 42)
                self.assertEqual(provider._compact_achievement_ids_for_quest(42), (10,))
                previous = path.stat()
                candidate = root / "candidate.jsonl"
                publish(candidate, 99)
                os.utime(candidate, ns=(previous.st_atime_ns, previous.st_mtime_ns))
                self.assertEqual(candidate.stat().st_size, previous.st_size)
                candidate.replace(path)
                self.assertEqual(path.stat().st_mtime_ns, previous.st_mtime_ns)
                self.assertEqual(provider._compact_achievement_ids_for_quest(42), ())
                self.assertEqual(provider._compact_achievement_ids_for_quest(99), (10,))

    def test_bad_compact_offsets_never_read_entire_file_and_recover_retained_id(self):
        from app.modules.encyclopedia.providers import memory_bound_achievement_provider as mod

        with tempfile.TemporaryDirectory() as directory:
            cache = Path(directory) / "success.jsonl"
            cache.write_text(
                "\n".join(json.dumps(row) for row in (
                    {"kind": "meta"},
                    {"kind": "achievement", "value": {"id": 10, "name": "Retained"}},
                    {"kind": "external_start"},
                )) + "\n", encoding="utf-8",
            )
            provider = MemoryBoundAchievementProvider()
            provider._compact_retained_set = frozenset({10})
            with patch.object(mod, "ACHIEVEMENT_COMPACT_CACHE", cache):
                for span in ((0, -1), (-2, 3), (0, 999999)):
                    with self.subTest(span=span):
                        provider._compact_external_index = {10: span}
                        self.assertEqual(
                            provider._compact_value_by_id(10)["name"], "Retained",
                        )
                # A genuinely external ID still uses the external section.
                self.assertIsNone(provider._compact_value_by_id(99))

    def test_exceptional_compact_lookup_skips_corrupt_rows_not_valid_success(self):
        from app.modules.encyclopedia.providers import memory_bound_achievement_provider as mod

        with tempfile.TemporaryDirectory() as directory:
            cache = Path(directory) / "success.jsonl"
            cache.write_text(
                "\n".join((
                    json.dumps({"kind": "meta"}),
                    "{not-valid-json",
                    json.dumps({"kind": "achievement", "value": {
                        "id": 10, "name": "Retained",
                    }}),
                    json.dumps({"kind": "external_start"}),
                    '{"kind":"achievement","value":BROKEN}',
                    json.dumps({"kind": "achievement", "value": {
                        "id": 999, "name": "External",
                    }}),
                )) + "\n", encoding="utf-8",
            )
            provider = MemoryBoundAchievementProvider.__new__(
                MemoryBoundAchievementProvider
            )
            provider._compact_external_index = {10: (0, -1)}
            provider._compact_retained_set = frozenset({10})
            with patch.object(mod, "ACHIEVEMENT_COMPACT_CACHE", cache):
                self.assertEqual(
                    provider._compact_value_by_id(10)["name"], "Retained",
                )
                self.assertEqual(
                    provider._compact_value_by_id(999)["name"], "External",
                )

    def test_compact_compat_list_skips_corrupt_and_nonobject_rows(self):
        from app.modules.encyclopedia.providers import memory_bound_achievement_provider as mod

        with tempfile.TemporaryDirectory() as directory:
            cache = Path(directory) / "success.jsonl"
            cache.write_text(
                "\n".join((
                    json.dumps({"kind": "meta"}),
                    "[]",
                    '{"kind":"achievement","value":BAD}',
                    json.dumps({"kind": "achievement", "value": {"id": 10, "name": "First"}}),
                    json.dumps({"kind": "achievement", "value": {"name": "Missing ID"}}),
                    json.dumps({"kind": "achievement", "value": {"id": 20, "name": "Second"}}),
                )) + "\n", encoding="utf-8",
            )
            provider = MemoryBoundAchievementProvider()
            with (
                patch.object(mod, "ACHIEVEMENT_COMPACT_CACHE", cache),
                patch.object(mod, "_achievement_compact_cache_valid", return_value=True),
                patch.object(mod.sys, "frozen", False, create=True),
                patch.object(provider, "_ensure_loaded"),
                patch.object(provider, "_compat_achievement", side_effect=lambda value: value),
            ):
                rows = provider.load_all()
            self.assertEqual([row.id for row in rows], [10, 20])

    def test_external_compat_lookup_rejects_boolean_achievement_id(self):
        from app.modules.encyclopedia.providers import memory_bound_achievement_provider as mod

        with tempfile.TemporaryDirectory() as directory:
            compact = Path(directory) / "success.jsonl"
            compact.write_text(
                '\n'.join(json.dumps(row, separators=(",", ":")) for row in (
                    {"kind": "meta"},
                    {"kind": "external_start"},
                    {"kind": "achievement", "value": {"id": True, "name": "Invalid"}},
                )) + '\n', encoding="utf-8",
            )
            provider = MemoryBoundAchievementProvider.__new__(MemoryBoundAchievementProvider)
            provider._compact_external_index = {}
            with patch.object(mod, "ACHIEVEMENT_COMPACT_CACHE", compact):
                self.assertIsNone(provider._compact_value_by_id(1))

    def test_external_compat_avoids_decoding_unrelated_retained_details(self):
        from app.modules.encyclopedia.providers import memory_bound_achievement_provider as mod

        with tempfile.TemporaryDirectory() as directory:
            cache = Path(directory) / "success.jsonl"
            rows = [{"kind": "meta"}]
            rows.extend({
                "kind": "achievement", "value": {
                    "id": item_id, "name": "Retained",
                    "progress_objectives": [["large"] * 200],
                },
            } for item_id in range(1, 101))
            rows.extend((
                {"kind": "external_start"},
                {"kind": "achievement", "value": {"id": 999, "name": "External"}},
            ))
            cache.write_text(
                "\n".join(json.dumps(row, separators=(",", ":")) for row in rows)
                + "\n", encoding="utf-8",
            )
            provider = MemoryBoundAchievementProvider.__new__(MemoryBoundAchievementProvider)
            provider._compact_external_index = {}
            provider._compact_retained_set = frozenset(range(1, 101))
            loader = json.loads
            with (
                patch.object(mod, "ACHIEVEMENT_COMPACT_CACHE", cache),
                patch.object(mod.json, "loads", wraps=loader) as decode,
            ):
                self.assertEqual(provider._compact_value_by_id(999)["name"], "External")
                # Boundary + external row only. No 100 heavyweight decodes.
                self.assertLessEqual(decode.call_count, 3)

    def test_retained_list_bad_offset_falls_back_without_unbounded_read(self):
        from types import SimpleNamespace
        from app.modules.encyclopedia.providers import memory_bound_achievement_provider as mod

        provider = MemoryBoundAchievementProvider.__new__(MemoryBoundAchievementProvider)
        provider._compact_retained_set = frozenset({10})
        provider._compact_startup_rows = {}
        summary = SimpleNamespace(name="Recovered", level=199, points=30)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "success.jsonl"
            path.write_bytes(b'{"kind":"achievement","value":{"id":10}}\n')
            with (
                patch.object(mod, "ACHIEVEMENT_COMPACT_CACHE", path),
                patch.object(provider, "_ensure_loaded"),
                patch.object(provider, "_summary_by_id", return_value=summary),
                patch.object(provider, "is_retained", return_value=True),
            ):
                for span in ((0, -1), (-4, 1), (0, 10**9), (10**9, 12)):
                    with self.subTest(span=span):
                        provider._compact_external_index = {10: span}
                        self.assertEqual(
                            provider.catalogue_row_by_id(10),
                            (10, "Recovered", 199, 30),
                        )

    def test_retained_catalogue_list_row_checks_offset_identity(self):
        from app.modules.encyclopedia.providers import memory_bound_achievement_provider as mod

        provider = MemoryBoundAchievementProvider.__new__(MemoryBoundAchievementProvider)
        provider._compact_retained_set = frozenset({10})
        provider._compact_startup_rows = {}
        with tempfile.TemporaryDirectory() as directory:
            cache = Path(directory) / "success.jsonl"
            with (
                patch.object(mod, "ACHIEVEMENT_COMPACT_CACHE", cache),
                patch.object(provider, "_ensure_loaded"),
                patch.object(provider, "_summary_by_id", return_value=None) as fallback,
            ):
                for payload in (
                    {"kind": "achievement", "value": {"id": 20, "name": "Wrong"}},
                    {"kind": "category", "value": {"id": 10, "name": "Wrong"}},
                    {"kind": "achievement", "value": {"id": True, "name": "Wrong"}},
                    {"kind": "achievement", "value": {
                        "id": 10, "name": "Correct", "points": 30,
                    }},
                ):
                    with self.subTest(payload=payload):
                        raw = (json.dumps(payload) + "\n").encode("utf-8")
                        cache.write_bytes(raw)
                        provider._compact_external_index = {10: (0, len(raw))}
                        row = provider.catalogue_row_by_id(10)
                        if payload["kind"] == "achievement" and type(payload["value"]["id"]) is int and payload["value"]["id"] == 10:
                            self.assertEqual(row, (10, "Correct", None, 30))
                        else:
                            self.assertIsNone(row)
                self.assertEqual(fallback.call_count, 3)

    def test_name_lookup_rejects_replaced_generation_and_boolean_id(self):
        from app.modules.encyclopedia.providers import memory_bound_achievement_provider as mod

        provider = MemoryBoundAchievementProvider.__new__(MemoryBoundAchievementProvider)
        provider.data_dir = mod.RAW_QUEST_DATA_DIR
        with tempfile.TemporaryDirectory() as directory:
            cache = Path(directory) / "success.jsonl"
            cache.write_text("\n".join(json.dumps(row, separators=(",", ":"))
                                      for row in (
                                          {"kind": "meta"},
                                          {"kind": "achievement", "value": {
                                              "id": True, "name": "Bad",
                                          }},
                                          {"kind": "achievement", "value": {
                                              "id": 17, "name": "Good",
                                          }},
                                      )) + "\n", encoding="utf-8")
            original = Path.stat
            observed = []

            def changed(path, *args, **kwargs):
                result = original(path, *args, **kwargs)
                if path == cache:
                    observed.append(True)
                    if len(observed) == 2:
                        return type("ChangedStamp", (), {
                            "st_size": result.st_size,
                            "st_mtime_ns": result.st_mtime_ns,
                            "st_ctime_ns": result.st_ctime_ns + 1,
                            "st_ino": result.st_ino,
                        })()
                return result

            with (
                patch.object(mod, "ACHIEVEMENT_COMPACT_CACHE", cache),
                patch.object(mod, "_achievement_compact_cache_valid", return_value=True),
            ):
                self.assertEqual(provider.compact_name_index(), {"good": (17, "Good")})
                with patch.object(Path, "stat", changed):
                    self.assertEqual(provider.compact_name_index(), {})
                self.assertEqual(len(observed), 2)

    def test_retained_offset_must_point_to_matching_success(self) -> None:
        from app.modules.encyclopedia.providers import memory_bound_achievement_provider as mod

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "success.jsonl"
            provider = MemoryBoundAchievementProvider.__new__(MemoryBoundAchievementProvider)
            provider._compact_external_index = {10: (0, 0)}
            with patch.object(mod, "ACHIEVEMENT_COMPACT_CACHE", path):
                for payload in (
                    {"kind": "achievement", "value": {"id": 20}},
                    {"kind": "guide", "value": {"id": 10}},
                    {"kind": "achievement", "value": {"id": True}},
                    {"kind": "achievement", "value": {"id": 10}},
                ):
                    raw = (json.dumps(payload) + "\n").encode("utf-8")
                    path.write_bytes(raw)
                    provider._compact_external_index = {10: (0, len(raw))}
                    with self.subTest(payload=payload):
                        value = provider._compact_value_by_id(10)
                        if payload["kind"] == "achievement" and payload["value"]["id"] == 10 and type(payload["value"]["id"]) is int:
                            self.assertEqual(value, {"id": 10})
                        else:
                            self.assertIsNone(value)


class AchievementDetailColdTimingTests(unittest.TestCase):
    def test_cold_subprocess_reports_real_blocking_and_decode_phases(self) -> None:
        from threading import current_thread
        from app.modules.encyclopedia.providers.memory_bound_achievement_provider import (
            RAW_QUEST_DATA_DIR,
        )

        provider = MemoryBoundAchievementProvider(data_dir=RAW_QUEST_DATA_DIR)
        completed = subprocess.CompletedProcess(
            args=[], returncode=0,
            stdout='{"id":123,"name":"Succès témoin","category_id":8}\n',
            stderr="",
        )
        with (
            patch.object(MemoryBoundAchievementProvider, "_ensure_loaded"),
            patch.object(
                __import__("sys"), "frozen", False, create=True
            ),
            patch(
                "app.modules.encyclopedia.providers.memory_bound_achievement_provider.subprocess.run",
                return_value=completed,
            ) as child,
        ):
            detail = provider.get_detail_by_id(123)
            self.assertEqual(detail.id, 123)
            child.assert_called_once()
            self.assertEqual(child.call_args.kwargs["timeout"], 90)
            self.assertEqual(
                child.call_args.kwargs["creationflags"],
                getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0,
            )
            timing = provider.last_detail_breakdown_ms
            self.assertEqual(timing["thread"], current_thread().name)
            self.assertTrue(timing["subprocess_path_used"])
            self.assertGreaterEqual(timing["synchronous_subprocess_ms"], 0.0)
            self.assertGreaterEqual(timing["decode_ms"], 0.0)
            self.assertGreaterEqual(timing["total_ms"], timing["decode_ms"])
            # Returning to the same detail remains a cheap cache hit.
            self.assertIs(provider.get_detail_by_id(123), detail)
            child.assert_called_once()

    def test_recent_success_details_reuse_small_bounded_cache(self) -> None:
        from app.modules.encyclopedia.providers.memory_bound_achievement_provider import (
            RAW_QUEST_DATA_DIR,
        )
        provider = MemoryBoundAchievementProvider(data_dir=RAW_QUEST_DATA_DIR)
        opened: list[int] = []

        def worker(argv, **_kwargs):
            ident = int(argv[-1])
            opened.append(ident)
            return subprocess.CompletedProcess(
                args=argv, returncode=0,
                stdout=json.dumps({"id": ident, "category_id": 8,
                                   "name": f"Achievement {ident}"}) + "\n",
                stderr="",
            )

        with (
            patch.object(MemoryBoundAchievementProvider, "_ensure_loaded"),
            patch.object(__import__("sys"), "frozen", False, create=True),
            patch(
                "app.modules.encyclopedia.providers.memory_bound_achievement_provider.subprocess.run",
                side_effect=worker,
            ),
        ):
            first = provider.get_detail_by_id(1)
            provider.get_detail_by_id(2)
            self.assertIs(provider.get_detail_by_id(1), first)
            self.assertEqual(opened, [1, 2])
            self.assertEqual(provider.last_detail_breakdown_ms["cache_source"], "recent")
            self.assertEqual(provider.last_detail_breakdown_ms["synchronous_subprocess_ms"], 0.0)
            self.assertFalse(provider.last_detail_breakdown_ms["subprocess_path_used"])

            self.assertIs(provider.get_detail_by_id(1), first)
            self.assertEqual(provider.last_detail_breakdown_ms["cache_source"], "hot")
            provider.get_detail_by_id(3)
            provider.get_detail_by_id(4)
            self.assertEqual(len(provider._recent_rich_details), 2)
            self.assertEqual(opened, [1, 2, 3, 4])
            # ID 2 was evicted on the fourth distinct detail.
            provider.get_detail_by_id(2)
            self.assertEqual(opened, [1, 2, 3, 4, 2])
            self.assertEqual(provider.last_detail_breakdown_ms["cache_source"], "cold")

        provider.release_catalogue()
        self.assertEqual(len(provider._recent_rich_details), 0)
        self.assertIsNone(provider._detail_cache)
        self.assertIsNone(provider._detail_cache_id)

    def test_cold_worker_cost_survives_hot_hit_then_clears_on_release(self) -> None:
        from threading import Thread
        from app.modules.encyclopedia.providers.memory_bound_achievement_provider import (
            RAW_QUEST_DATA_DIR,
        )
        provider = MemoryBoundAchievementProvider(data_dir=RAW_QUEST_DATA_DIR)
        output = subprocess.CompletedProcess(
            args=[], returncode=0,
            stdout=json.dumps({"id": 123, "category_id": 8,
                               "name": "Warmup success"}) + "\n",
            stderr="",
        )
        errors = []

        def warm_one():
            try:
                provider.get_detail_by_id(123)
            except Exception as exc:
                errors.append(exc)

        with (
            patch.object(MemoryBoundAchievementProvider, "_ensure_loaded"),
            patch.object(__import__("sys"), "frozen", False, create=True),
            patch(
                "app.modules.encyclopedia.providers.memory_bound_achievement_provider.subprocess.run",
                return_value=output,
            ) as child,
        ):
            worker = Thread(target=warm_one, name="DofusAtlasAchievementStage")
            worker.start()
            worker.join(timeout=5)
            self.assertFalse(worker.is_alive())
            self.assertEqual(errors, [])
            child.assert_called_once()
            cold = provider.last_cold_detail_breakdown_ms
            self.assertEqual(cold["achievement_id"], 123)
            self.assertEqual(cold["status"], "OBSERVED")
            self.assertEqual(cold["thread"], "DofusAtlasAchievementStage")
            self.assertTrue(cold["subprocess_path_used"])
            self.assertGreaterEqual(cold["total_ms"], 0)
            self.assertIs(provider.get_detail_by_id(123), provider._detail_cache)
            self.assertEqual(provider.last_detail_breakdown_ms["cache_source"], "hot")
            self.assertEqual(provider.last_detail_breakdown_ms["total_ms"], 0.0)
            self.assertEqual(provider.last_cold_detail_breakdown_ms, cold)
            child.assert_called_once()

        provider.release_catalogue()
        self.assertEqual(provider.last_cold_detail_breakdown_ms, {})

    def test_failed_subprocess_still_records_blocking_phase(self) -> None:
        from app.modules.encyclopedia.providers.memory_bound_achievement_provider import (
            RAW_QUEST_DATA_DIR,
        )
        provider = MemoryBoundAchievementProvider(data_dir=RAW_QUEST_DATA_DIR)
        with (
            patch.object(MemoryBoundAchievementProvider, "_ensure_loaded"),
            patch.object(__import__("sys"), "frozen", False, create=True),
            patch(
                "app.modules.encyclopedia.providers.memory_bound_achievement_provider.subprocess.run",
                side_effect=subprocess.TimeoutExpired(cmd="detail", timeout=90),
            ),
        ):
            with self.assertRaises(subprocess.TimeoutExpired):
                provider.get_detail_by_id(123)
        timing = provider.last_detail_breakdown_ms
        self.assertTrue(timing["subprocess_path_used"])
        self.assertGreaterEqual(timing["synchronous_subprocess_ms"], 0.0)


class AchievementDetailWorkerFastPathTests(unittest.TestCase):
    def test_disposable_detail_uses_existing_fast_loader_and_preserves_data(self) -> None:
        detail = _achievement_from_dict({
            "id": 123,
            "category_id": 8,
            "name": "Succès de contrôle",
            "objective_ids": [7],
            "reward_ids": [21],
        })
        provider = Mock()
        provider._get_detail_in_process.return_value = detail
        output = io.StringIO()
        with (
            patch("app.modules.encyclopedia.providers.memory_bound_achievement_provider.load_single_detail", return_value=None),
            patch(
                "app.modules.encyclopedia.providers.memory_bound_achievement_provider.MemoryBoundAchievementProvider",
                return_value=provider,
            ) as ctor,
            redirect_stdout(output),
        ):
            self.assertEqual(_dump_default_detail(123), 0)

        # One partial attempt, then a fresh provider for the complete fallback.
        self.assertEqual(ctor.call_count, 2)
        provider._load_disposable_worker_fast.assert_called_once_with()
        provider._load_in_process.assert_not_called()
        self.assertTrue(provider._loaded)
        provider.prepare_detail_sources.assert_called_once_with()
        provider._get_detail_in_process.assert_called_once_with(123)
        payload = json.loads(output.getvalue().strip())
        self.assertEqual(payload["id"], 123)
        self.assertEqual(payload["name"], "Succès de contrôle")
        self.assertEqual(payload["objective_ids"], [7])
        self.assertEqual(payload["reward_ids"], [21])

    def test_missing_detail_reports_failure_instead_of_fake_success(self) -> None:
        provider = Mock()
        provider._get_detail_in_process.return_value = None
        output = io.StringIO()
        with (
            patch("app.modules.encyclopedia.providers.memory_bound_achievement_provider.load_single_detail", return_value=None),
            patch(
                "app.modules.encyclopedia.providers.memory_bound_achievement_provider.MemoryBoundAchievementProvider",
                return_value=provider,
            ),
            redirect_stdout(output),
        ):
            self.assertEqual(_dump_default_detail(999), 2)
        provider._load_disposable_worker_fast.assert_called_once_with()
        provider.prepare_detail_sources.assert_called_once_with()
        self.assertEqual(output.getvalue(), "")


class AchievementNameIndexIntegrityTests(unittest.TestCase):
    def test_name_index_rejects_bad_rows_and_duplicate_success_ids(self):
        from app.modules.encyclopedia.services import achievement_index_warmup as warm

        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "success.jsonl"
            valid = [
                {"kind": "meta", "schema_version": 5},
                {"kind": "achievement", "value": {"id": 10, "name": "Un"}},
                {"kind": "external_start"},
                {"kind": "achievement", "value": {"id": 20, "name": "Deux"}},
            ]
            with patch.object(warm, "_ACHIEVEMENT_COMPACT_CACHE", source):
                source.write_text(
                    "\n".join(json.dumps(row) for row in valid) + "\n",
                    encoding="utf-8",
                )
                self.assertEqual(warm.achievement_name_index(), {10: "Un", 20: "Deux"})
                for broken in (
                    {"kind": "achievement", "value": {"id": 10, "name": "Duplicate"}},
                    {"kind": "achievement", "value": {"id": True}},
                    {"kind": "achievement", "value": {"id": "30"}},
                    {"kind": "achievement", "value": None},
                ):
                    with self.subTest(broken=broken):
                        source.write_text(
                            "\n".join(json.dumps(row) for row in [*valid, broken]) + "\n",
                            encoding="utf-8",
                        )
                        self.assertEqual(warm.achievement_name_index(), {})

    def test_names_builder_rejects_mid_scan_replaced_catalogue(self):
        from app.modules.encyclopedia.services import achievement_index_warmup as warm

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            catalogue = root / "success.jsonl"
            destination = root / "names.json"
            catalogue.write_text(
                "\n".join(json.dumps(row) for row in (
                    {"kind": "meta"},
                    {"kind": "achievement", "value": {"id": 10, "name": "New"}},
                )) + "\n", encoding="utf-8",
            )
            destination.write_text('{"10":"Previous"}', encoding="utf-8")
            real_stat = Path.stat
            hits = []

            def changed_generation(path, *args, **kwargs):
                value = real_stat(path, *args, **kwargs)
                if path == catalogue:
                    hits.append(True)
                    if len(hits) % 2 == 0:
                        # Both the direct read and the later write's read
                        # observe a concurrent source change at their end.
                        return type("NewStat", (), {
                            "st_size": value.st_size,
                            "st_mtime_ns": value.st_mtime_ns,
                            "st_ctime_ns": value.st_ctime_ns + 1,
                            "st_ino": value.st_ino,
                        })()
                return value

            with (
                patch.object(warm, "_ACHIEVEMENT_COMPACT_CACHE", catalogue),
                patch.object(warm, "_ACHIEVEMENT_NAMES_FILE", destination),
                patch.object(Path, "stat", changed_generation),
            ):
                self.assertEqual(warm.achievement_name_index(), {})
                with self.assertRaisesRegex(RuntimeError, "empty or corrupt"):
                    warm.write_achievement_name_index()
            self.assertEqual(destination.read_text(encoding="utf-8"), '{"10":"Previous"}')
            self.assertEqual(len(hits), 4)
            self.assertFalse(list(root.glob(".*.tmp")))

    def test_identical_names_reuse_existing_cache_without_republication(self):
        from app.modules.encyclopedia.services import achievement_index_warmup as warm

        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "achievement_names.json"
            target.write_text('{"17":"Succès"}', encoding="utf-8")
            before = target.stat().st_mtime_ns
            with (
                patch.object(warm, "_ACHIEVEMENT_NAMES_FILE", target),
                patch.object(warm, "achievement_name_index",
                             return_value={17: "Succès"}),
                patch.object(Path, "replace",
                             side_effect=AssertionError("same cache must not replace")),
            ):
                self.assertEqual(warm.write_achievement_name_index(), 1)
            self.assertEqual(target.stat().st_mtime_ns, before)
            self.assertEqual(target.read_text(encoding="utf-8"), '{"17":"Succès"}')
            self.assertFalse(list(target.parent.glob("*.tmp")))

    def test_name_index_writer_keeps_previous_version_on_failed_serialization(self):
        from app.modules.encyclopedia.services import achievement_index_warmup as warm

        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "achievement_names.json"
            target.write_text('{"17":"Old"}', encoding="utf-8")
            with (
                patch.object(warm, "_ACHIEVEMENT_NAMES_FILE", target),
                patch.object(warm, "achievement_name_index", return_value={17: "New"}),
                patch.object(warm.json, "dump", side_effect=OSError("disk full")),
            ):
                with self.assertRaisesRegex(OSError, "disk full"):
                    warm.write_achievement_name_index()
            self.assertEqual(target.read_text(encoding="utf-8"), '{"17":"Old"}')
            self.assertFalse(list(target.parent.glob(".*.tmp")))

    def test_invalid_names_do_not_overwrite_previous_atomic_index(self):
        from app.modules.encyclopedia.services import achievement_index_warmup as warm

        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "names.json"
            target.write_text('{"10":"previous"}', encoding="utf-8")
            with (
                patch.object(warm, "_ACHIEVEMENT_NAMES_FILE", target),
                patch.object(warm, "achievement_name_index", return_value={}),
            ):
                with self.assertRaisesRegex(RuntimeError, "empty or corrupt"):
                    warm.write_achievement_name_index()
            self.assertEqual(target.read_text(encoding="utf-8"), '{"10":"previous"}')
            self.assertFalse(list(target.parent.glob("*.tmp")))


class AchievementParallelCacheBuilderTests(unittest.TestCase):
    def test_temporary_file_names_are_unique_for_a_shared_cache(self):
        dest = Path("cache") / "achievement_catalogue_v1.jsonl"
        paths = {_unique_cache_temporary_path(dest) for _ in range(20)}
        self.assertEqual(len(paths), 20)
        self.assertTrue(all(p.parent == dest.parent and p.name.endswith(".tmp") for p in paths))
        self.assertNotIn(dest.with_suffix(dest.suffix + ".tmp"), paths)

    def test_simultaneous_builders_publish_a_complete_cache(self):
        with tempfile.TemporaryDirectory() as directory:
            destination = Path(directory) / "achievement_catalogue_v1.jsonl"
            worker = Mock()
            worker._categories = {}
            worker._achievements = []
            with patch(
                "app.modules.encyclopedia.providers.memory_bound_achievement_provider.MemoryBoundAchievementProvider",
                return_value=worker,
            ), ThreadPoolExecutor(max_workers=4) as pool:
                completed = list(pool.map(_build_compact_cache, [destination] * 4))
            self.assertEqual(completed, [0] * 4)
            with destination.open(encoding="utf-8") as src:
                self.assertEqual(json.loads(src.readline())["kind"], "meta")
                self.assertEqual(json.loads(src.readline())["kind"], "external_start")
            index = destination.with_suffix(destination.suffix + ".idx.json")
            self.assertEqual(json.loads(index.read_text(encoding="utf-8"))["achievement_count"], 0)

    def test_parallel_achievement_names_dont_share_temporary_file(self):
        from app.modules.encyclopedia.services import achievement_index_warmup as warm
        with tempfile.TemporaryDirectory() as directory:
            dest = Path(directory) / "achievement_names.json"
            with (
                patch.object(warm, "_ACHIEVEMENT_NAMES_FILE", dest),
                patch.object(warm, "achievement_name_index", return_value={17: "Succès"}),
                ThreadPoolExecutor(max_workers=4) as pool,
            ):
                counts = list(pool.map(lambda _: warm.write_achievement_name_index(), range(4)))
            self.assertEqual(counts, [1] * 4)
            self.assertEqual(json.loads(dest.read_text(encoding="utf-8")), {"17": "Succès"})


    def test_independent_name_index_workers_publish_without_collision(self):
        # Real subprocesses exercise the OS lock, not only Python thread timing.
        worker = r"""
import sys, time
from pathlib import Path
from app.modules.encyclopedia.services import achievement_index_warmup as warm
root, ident = Path(sys.argv[1]), sys.argv[2]
warm._ACHIEVEMENT_NAMES_FILE = root / 'achievement_names.json'
warm.achievement_name_index = lambda: {17: 'Success'}
(root / ('ready_' + ident)).write_text('1', encoding='utf-8')
deadline = time.monotonic() + 15
while len(list(root.glob('ready_*'))) < 3:
    if time.monotonic() >= deadline:
        raise SystemExit('name index barrier timeout')
    time.sleep(0.01)
assert warm.write_achievement_name_index() == 1
"""
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            processes = []
            try:
                for number in range(3):
                    processes.append(subprocess.Popen(
                        [os.sys.executable, "-c", worker, str(root), str(number)],
                        cwd=Path(__file__).resolve().parents[1],
                        env={**os.environ, "PYTHONUTF8": "1"},
                        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                    ))
                for process in processes:
                    try:
                        output, error = process.communicate(timeout=30)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.communicate(timeout=5)
                        self.fail("Name index writer deadlock")
                    self.assertEqual(process.returncode, 0, error or output)
                self.assertEqual(
                    json.loads((root / "achievement_names.json").read_text(encoding="utf-8")),
                    {"17": "Success"},
                )
                self.assertFalse(list(root.glob("*.tmp")))
            finally:
                for process in processes:
                    if process.poll() is None:
                        process.kill()
                        process.communicate(timeout=5)


if __name__ == "__main__":
    unittest.main()

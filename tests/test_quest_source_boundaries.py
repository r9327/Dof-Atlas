from __future__ import annotations

import gzip
import json
import sqlite3
import tempfile
import tracemalloc
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from app.quest_source_index import QuestSourceError, QuestSources


class QuestSourceBoundaryTests(unittest.TestCase):
    def test_disk_backed_offsets_answer_selected_rows_without_heap_index(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "rows.json"
            source.write_text(
                json.dumps({"entries": {
                    "101": "Quête",
                    "102": "Étape",
                    "103": "Objectif",
                    "104": "Récompense",
                    "105": "Succès",
                }}),
                encoding="utf-8",
            )
            sources = QuestSources(root / "cache", disk_backed=True)
            try:
                rows = sources.mapping(source, "entries")
                self.assertEqual(rows["102"], "Étape")
                connection = rows._disk_connection
                self.assertIsNotNone(connection)
                self.assertEqual(rows["103"], "Objectif")
                self.assertIs(rows._disk_connection, connection)
                self.assertEqual(rows["104"], "Récompense")
                self.assertIs(rows._disk_connection, connection)
                self.assertEqual(rows["101"], "Quête")
                self.assertIs(rows._disk_connection, connection)
                self.assertEqual(rows["105"], "Succès")
                self.assertIs(rows._disk_connection, connection)
                self.assertEqual(len(rows), 5)
                self.assertEqual(set(rows), {"101", "102", "103", "104", "105"})
                self.assertEqual(rows._offsets, {})
                self.assertTrue(rows._disk_index.is_file())
            finally:
                sources.close()
            self.assertIsNone(rows._disk_connection)

    def test_corrupt_disk_offsets_rebuild_before_source_read(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "source.json"
            source.write_text(
                json.dumps({"entries": {"101": "Premier", "102": "Deuxième"}}),
                encoding="utf-8",
            )
            sources = QuestSources(root / "cache", disk_backed=True)
            try:
                rows = sources.mapping(source, "entries")
                self.assertEqual(rows["101"], "Premier")
                db = rows._disk_index
                self.assertIsNotNone(db)
            finally:
                sources.close()

            with closing(sqlite3.connect(db)) as conn, conn:
                conn.execute("UPDATE offsets SET end = ?", (source.stat().st_size * 2,))
            fresh = QuestSources(root / "cache", disk_backed=True)
            try:
                rows = fresh.mapping(source, "entries")
                self.assertEqual(rows["101"], "Premier")
                self.assertEqual(rows["102"], "Deuxième")
                with closing(sqlite3.connect(db)) as conn:
                    bad = conn.execute(
                        "SELECT COUNT(*) FROM offsets WHERE end > ?",
                        (source.stat().st_size,),
                    ).fetchone()[0]
                self.assertEqual(bad, 0)
            finally:
                fresh.close()

    def test_corrupt_nonfirst_disk_offset_fails_closed_without_full_read(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "source.json"
            source.write_text(
                json.dumps({"entries": {"1": "Premier", "2": "Deuxième"}}),
                encoding="utf-8",
            )
            sources = QuestSources(root / "cache", disk_backed=True)
            try:
                rows = sources.mapping(source, "entries")
                self.assertEqual(rows["1"], "Premier")
                db = rows._disk_index
                self.assertIsNotNone(db)
                # The initial representative row remains valid; only the
                # second offset is damaged after index initialization.
                for start, end in (
                    (0, -1),
                    (-1, 10),
                    (0, source.stat().st_size * 100),
                    ("invalid", 10),
                ):
                    with self.subTest(start=start, end=end):
                        with closing(sqlite3.connect(db)) as conn, conn:
                            conn.execute(
                                "UPDATE offsets SET start=?, end=? WHERE key='2'",
                                (start, end),
                            )
                        with self.assertRaises(QuestSourceError):
                            _ = rows["2"]
                        self.assertNotIn("2", rows._cache)
                        self.assertEqual(rows["1"], "Premier")
            finally:
                sources.close()

    def test_optional_corrupt_disk_offset_is_not_materialized(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "source.json"
            source.write_text(
                json.dumps({"entries": {"1": "Valide", "2": "Invalide"}}),
                encoding="utf-8",
            )
            sources = QuestSources(root / "cache", disk_backed=True)
            try:
                rows = sources.mapping(source, "entries", required=False)
                self.assertEqual(rows["1"], "Valide")
                with closing(sqlite3.connect(rows._disk_index)) as conn, conn:
                    conn.execute("UPDATE offsets SET end=-1 WHERE key='2'")
                self.assertIsNone(rows.get("2"))
                self.assertEqual(rows["1"], "Valide")
            finally:
                sources.close()

    def test_in_bounds_but_non_json_offset_respects_required_boundary(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "source.json"
            source.write_text(
                json.dumps({"entries": {"1": "Sain", "2": "Valide"}}),
                encoding="utf-8",
            )
            required = QuestSources(root / "cache", disk_backed=True)
            optional = QuestSources(root / "cache", disk_backed=True)
            try:
                rows = required.mapping(source, "entries")
                self.assertEqual(rows["1"], "Sain")
                # Structurally valid span, but only a single opening brace.
                with closing(sqlite3.connect(rows._disk_index)) as conn, conn:
                    conn.execute(
                        "UPDATE offsets SET start=0, end=1 WHERE key='2'"
                    )
                with self.assertRaises(QuestSourceError):
                    _ = rows["2"]
                self.assertNotIn("2", rows._cache)
                other = optional.mapping(source, "entries", required=False)
                self.assertEqual(other["1"], "Sain")
                self.assertIsNone(other.get("2"))
                self.assertNotIn("2", other._cache)
            finally:
                required.close()
                optional.close()

    def test_missing_offsets_schema_rebuilds_readable_index(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "source.json"
            source.write_text(
                json.dumps({"entries": {"1": "bonne donnée"}}),
                encoding="utf-8",
            )
            reader = QuestSources(root / "cache", disk_backed=True)
            rows = reader.mapping(source, "entries")
            self.assertEqual(rows["1"], "bonne donnée")
            db = rows._disk_index
            reader.close()
            with closing(sqlite3.connect(db)) as conn, conn:
                conn.execute("DROP TABLE offsets")
                conn.execute("CREATE TABLE other(id INTEGER)")
            fresh = QuestSources(root / "cache", disk_backed=True)
            try:
                self.assertEqual(
                    fresh.mapping(source, "entries")["1"], "bonne donnée",
                )
            finally:
                fresh.close()

    def test_empty_disk_offsets_rebuild_from_existing_source(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "source.json"
            source.write_text(
                json.dumps({"entries": {"1": "vrai", "2": "second"}}),
                encoding="utf-8",
            )
            first = QuestSources(root / "cache", disk_backed=True)
            rows = first.mapping(source, "entries")
            self.assertEqual(rows["1"], "vrai")
            db = rows._disk_index
            first.close()
            with closing(sqlite3.connect(db)) as conn, conn:
                conn.execute("DELETE FROM offsets")
            fresh = QuestSources(root / "cache", disk_backed=True)
            try:
                rebuilt = fresh.mapping(source, "entries")
                self.assertEqual(rebuilt["1"], "vrai")
                self.assertEqual(len(rebuilt), 2)
            finally:
                fresh.close()

    def test_missing_disk_index_is_not_recreated_by_a_reader(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "source.json"
            source.write_text(json.dumps({"entries": {"1": 42}}), encoding="utf-8")
            owner = QuestSources(root / "cache", disk_backed=True)
            try:
                mapping = owner.mapping(source, "entries")
                mapping._ensure()
                db = mapping._disk_index
                self.assertTrue(db.is_file())
                db.unlink()
                with self.assertRaises(sqlite3.OperationalError):
                    _ = mapping["1"]
                self.assertFalse(db.exists(), "Read-only SQLite must not recreate an index")
            finally:
                owner.close()

    def test_disk_backed_connection_pool_is_bounded(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            sources = QuestSources(root / "cache", disk_backed=True)
            mappings = []
            try:
                for index in range(sources.MAX_OPEN_DISK_CONNECTIONS + 2):
                    source = root / f"rows_{index}.json"
                    source.write_text(
                        json.dumps({"entries": {"1": index}}),
                        encoding="utf-8",
                    )
                    mapping = sources.mapping(source, "entries")
                    self.assertEqual(mapping["1"], index)
                    mappings.append(mapping)

                self.assertEqual(
                    len(sources._disk_connections),
                    sources.MAX_OPEN_DISK_CONNECTIONS,
                )
                self.assertIsNone(mappings[0]._disk_connection)
                self.assertIsNone(mappings[1]._disk_connection)
                self.assertIsNotNone(mappings[-1]._disk_connection)
            finally:
                sources.close()

    def test_required_rows_reject_missing_business_source(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            sources = QuestSources(root / "cache")
            try:
                with self.assertRaises(QuestSourceError):
                    len(sources.rows(root / "quests.json"))
            finally:
                sources.close()

    def test_required_rows_reject_malformed_business_source(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            path = root / "quests.json"
            path.write_text('{"RefIds": [{"data": {"id": 1}}', encoding="utf-8")
            sources = QuestSources(root / "cache")
            try:
                with self.assertRaises(QuestSourceError):
                    list(sources.rows(path).items())
            finally:
                sources.close()

    def test_required_rows_read_valid_doduda_source(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            path = root / "quests.json"
            path.write_text(
                json.dumps({"RefIds": [{"data": {"id": 42, "nameId": 7}}]}),
                encoding="utf-8",
            )
            sources = QuestSources(root / "cache")
            try:
                self.assertEqual(sources.rows(path)[42]["nameId"], 7)
            finally:
                sources.close()

    def test_index_cannot_reassign_valid_doduda_row_to_another_quest(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            path = root / "quests.json"
            path.write_text(
                json.dumps({"RefIds": [
                    {"data": {"id": 42, "nameId": 7}},
                    {"data": {"id": 43, "nameId": 8}},
                ]}),
                encoding="utf-8",
            )
            sources = QuestSources(root / "cache", disk_backed=True)
            optional = QuestSources(root / "cache", disk_backed=True)
            try:
                rows = sources.rows(path)
                self.assertEqual(rows[42]["nameId"], 7)
                db = rows._disk_index
                with closing(sqlite3.connect(db)) as conn, conn:
                    start, end = conn.execute(
                        "SELECT start, end FROM offsets WHERE key='42'"
                    ).fetchone()
                    conn.execute(
                        "UPDATE offsets SET start=?, end=? WHERE key='43'",
                        (start, end),
                    )
                with self.assertRaises(QuestSourceError):
                    _ = rows[43]
                self.assertNotIn(43, rows._cache)
                self.assertEqual(rows[42]["nameId"], 7)
                fallback = optional.mapping(
                    path, "RefIds", doduda=True, required=False,
                )
                self.assertIsNone(fallback.get(43))
                self.assertEqual(fallback[42]["nameId"], 7)
            finally:
                sources.close()
                optional.close()

    def test_completed_source_read_drops_decoded_rows_but_reuses_offsets(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            path = root / "quests_enriched.json"
            payload = {"quests": {
                "18": {"text": "Détails " + "longs " * 10000, "steps": [1, 2, 3]},
                "19": {"text": "Deuxième quête", "steps": [4]},
            }}
            path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
            sources = QuestSources(root / "cache")
            mapping = sources.mapping(path, "quests")
            try:
                before = mapping["18"]
                offsets = mapping._offsets
                self.assertEqual(len(mapping._cache), 1)
                sources.close()
                self.assertEqual(len(mapping._cache), 0)
                self.assertIs(mapping._offsets, offsets)
                self.assertIsNone(mapping._stream)
                self.assertEqual(mapping["18"], before)
                self.assertEqual(mapping["19"], payload["quests"]["19"])
                self.assertEqual(len(mapping._cache), 2)
                sources.close()
                self.assertEqual(len(mapping._cache), 0)
                self.assertIs(mapping._offsets, offsets)
            finally:
                sources.close()

    def test_primed_objective_ids_still_require_valid_canonical_source(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            sources = QuestSources(root / "cache")
            try:
                sources.prime_objective_steps({10: [40, 41]})
                with self.assertRaises(QuestSourceError):
                    list(sources.objectives_for_steps(root / "quest_objectives.json", [10]))
            finally:
                sources.close()

    def test_large_source_offsets_skip_quoted_json_without_losing_boundaries(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            path = root / "quests_enriched.json"
            records = {
                "18": {
                    "text": "long " + ("écriture \\\" [{}] " * 8500),
                    "nested": [{"inner": {"}": "[escaped \\\\ path]"}}],
                },
                "19": {
                    "text": "small",
                    "nested": [1, {"nested": "quotation: \\\" and } ]"}],
                },
                "20": {"text": "final"},
            }
            path.write_text(
                json.dumps({"quests": records}, ensure_ascii=False),
                encoding="utf-8",
            )
            self.assertGreater(path.stat().st_size, 64 * 1024)
            for _ in range(2):
                sources = QuestSources(root / "cache")
                try:
                    mapping = sources.mapping(path, "quests")
                    self.assertEqual(set(mapping), set(records))
                    for key, value in records.items():
                        self.assertEqual(mapping[key], value)
                finally:
                    sources.close()

    def test_optional_enrichment_fallback_is_logged_and_empty(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            sources = QuestSources(root / "cache")
            path = root / "quests_enriched.json"
            try:
                with self.assertLogs("dofus_atlas_pyside", level="WARNING") as logs:
                    mapping = sources.mapping(path, "quests")
                    self.assertEqual(len(mapping), 0)
                self.assertTrue(any("optionnelle" in message for message in logs.output))
            finally:
                sources.close()

    def test_disk_index_streams_the_same_offsets_as_the_in_memory_index(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            # Source order must survive, and a repeated key behaves like a dict.
            entries = root / "entries.json"
            entries.write_text(
                '{"entries": {"10": "dix", "9": "vieux", "2": {"a": [1, 2]}, "9": "neuf"}}',
                encoding="utf-8",
            )
            rows = root / "rows.json"
            rows.write_text(
                json.dumps({"references": {"RefIds": [
                    {"rid": 1, "data": {"id": 30, "name": "x"}},
                    {"rid": 2, "data": {"id": 4, "name": "y"}},
                ]}}),
                encoding="utf-8",
            )
            read: dict[bool, tuple[object, ...]] = {}
            for disk_backed in (False, True):
                cache = root / f"cache_{disk_backed}"
                sources = QuestSources(cache, disk_backed=disk_backed)
                try:
                    read[disk_backed] = (
                        list(sources.mapping(entries, "entries").items()),
                        list(sources.rows(rows).items()),
                        {path.name: list(json.loads(gzip.decompress(path.read_bytes())).items())
                         for path in cache.glob("*.json.gz")},
                    )
                finally:
                    sources.close()
            self.assertEqual(read[True], read[False])
            self.assertEqual(
                read[True][0], [("10", "dix"), ("9", "neuf"), ("2", {"a": [1, 2]})]
            )
            self.assertEqual([key for key, _row in read[True][1]], [30, 4])

    def test_disk_index_never_holds_the_whole_source_in_memory(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "language.json"
            source.write_text(
                json.dumps({"entries": {str(key): "mot" for key in range(60_000)}}),
                encoding="utf-8",
            )
            sources = QuestSources(root / "cache", disk_backed=True)
            tracemalloc.start()
            try:
                self.assertEqual(sources.mapping(source, "entries")["59999"], "mot")
                peak = tracemalloc.get_traced_memory()[1]
            finally:
                tracemalloc.stop()
                sources.close()
            # The former dictionary of offsets alone exceeded 10 MiB here.
            self.assertLess(peak, 4 * 1024 * 1024)

    def test_malformed_source_leaves_no_partial_index(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "broken.json"
            source.write_text('{"entries": {"1": "un", "2": "deux" "3"', encoding="utf-8")
            sources = QuestSources(root / "cache", disk_backed=True)
            try:
                with self.assertRaises(QuestSourceError):
                    len(sources.mapping(source, "entries"))
            finally:
                sources.close()
            self.assertEqual(list((root / "cache").iterdir()), [])

    def test_native_shortcuts_keep_every_awkward_value(self) -> None:
        # Quotes, escapes, brackets and long texts fall on many buffer ends.
        texts = ["", "é", '"', "\\", '\\"', "{", "}]", "a,b", ":", "\n", "mot " * 40, "x" * 70_000]
        entries: dict[str, object] = {}
        for number in range(6_000):
            text = texts[number % 11] + texts[number // 11 % 11]
            entries[f"{number}{text}"] = (
                text, {"a": [text, {"b": [[], {}]}]}, [[text], text], number, None, text,
            )[number % 6]
        entries["long"] = texts[-1]
        entries["last"] = "fin"
        for style in ({}, {"indent": 1}, {"separators": (",", ":"), "ensure_ascii": False}):
            with self.subTest(style=style), tempfile.TemporaryDirectory() as tmp:
                source = Path(tmp) / "source.json"
                source.write_text(json.dumps({"entries": entries}, **style), encoding="utf-8")
                sources = QuestSources(Path(tmp) / "cache")
                try:
                    self.assertEqual(list(sources.mapping(source, "entries").items()),
                                     list(entries.items()))
                finally:
                    sources.close()

    def test_native_shortcuts_still_refuse_malformed_values(self) -> None:
        for broken in ('"1": {"a": [1}]', '"1": "un" "2": "deux"', '"1": "un", "2": ["x"',
                       '"1" "un", "2": "deux"', '"1": "un", "2": "deux'):
            with self.subTest(broken=broken), tempfile.TemporaryDirectory() as tmp:
                source = Path(tmp) / "broken.json"
                source.write_text('{"entries": {' + broken + "}}", encoding="utf-8")
                sources = QuestSources(Path(tmp) / "cache")
                try:
                    with self.assertRaises(QuestSourceError):
                        len(sources.mapping(source, "entries"))
                finally:
                    sources.close()

    def test_index_already_published_and_open_elsewhere_is_reused(self) -> None:
        # Windows: WinError 5 when another reader holds the target file.
        for disk_backed in (False, True):
            with self.subTest(disk_backed=disk_backed), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                source = root / "source.json"
                source.write_text('{"entries": {"1": "un", "2": "deux"}}', encoding="utf-8")

                def lose_the_race(temporary, target):
                    target.write_bytes(temporary.read_bytes())
                    raise PermissionError(13, "Access is denied")

                sources = QuestSources(root / "cache", disk_backed=disk_backed)
                try:
                    with patch.object(Path, "replace", autospec=True, side_effect=lose_the_race):
                        self.assertEqual(dict(sources.mapping(source, "entries")), {"1": "un", "2": "deux"})
                finally:
                    sources.close()
                self.assertEqual(list((root / "cache").glob("*.tmp")), [])

    def test_index_being_published_elsewhere_is_awaited(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "source.json"
            source.write_text('{"entries": {"1": "un"}}', encoding="utf-8")
            pending = []

            def other_reader_is_publishing(temporary, target):
                pending.append((target, temporary.read_bytes()))
                raise PermissionError(13, "Access is denied")

            def publish(_seconds):
                target, content = pending.pop()
                target.write_bytes(content)

            sources = QuestSources(root / "cache")
            try:
                with patch.object(Path, "replace", autospec=True, side_effect=other_reader_is_publishing), \
                        patch("app.quest_source_index.sleep", side_effect=publish):
                    self.assertEqual(dict(sources.mapping(source, "entries")), {"1": "un"})
            finally:
                sources.close()
            self.assertEqual(pending, [])

    def test_unwritable_index_folder_still_reports_the_failure(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "source.json"
            source.write_text('{"entries": {"1": "un"}}', encoding="utf-8")
            sources = QuestSources(root / "cache")
            try:
                with patch.object(Path, "replace", side_effect=PermissionError(13, "denied")):
                    with self.assertRaises(PermissionError):
                        len(sources.mapping(source, "entries"))
            finally:
                sources.close()


if __name__ == "__main__":
    unittest.main()

"""Direct SQLite regressions for the compact Craft metadata owner."""
from __future__ import annotations

from contextlib import closing
from pathlib import Path
import sqlite3
import tempfile
import unittest

from app.craft_preload import build_local_leveling_suggestions


class CraftPreloadTests(unittest.TestCase):
    def test_orphan_recipe_cannot_displace_an_available_recipe(self):
        with tempfile.TemporaryDirectory() as root:
            database = Path(root) / "craft.sqlite"
            with closing(sqlite3.connect(database)) as db:
                db.executescript("""
                    CREATE TABLE items (id INTEGER PRIMARY KEY, ankama_id INTEGER UNIQUE);
                    CREATE TABLE recipes (
                        id INTEGER PRIMARY KEY, level INTEGER, job_name TEXT,
                        result_name_fr TEXT, result_ankama_id INTEGER UNIQUE
                    );
                    CREATE TABLE recipe_ingredients (id INTEGER PRIMARY KEY, recipe_id INTEGER);
                    INSERT INTO items VALUES (10, 100), (200, 999), (11, 101);
                    INSERT INTO recipes VALUES
                        (1, 1, 'Forgeron', 'Objet fictif', 100),
                        (2, 20, 'Forgeron', 'Objet absent', 200),
                        (3, 20, 'Forgeron', 'Objet disponible', 101);
                    INSERT INTO recipe_ingredients VALUES (1, 1), (2, 2), (3, 3), (4, 3);
                """)
            before = database.read_bytes()
            guide = build_local_leveling_suggestions("Forgeron", database_path=database)
            self.assertEqual(database.read_bytes(), before)
            self.assertEqual([row["craft"]["ankama_id"] for row in guide["entries"]], [100, 101])
            self.assertEqual([row["level_range"] for row in guide["entries"]], ["Niv. 1+", "Niv. 20+"])
            # An internal row with id 200 does not identify Ankama item 200.
            self.assertNotIn("Objet absent", str(guide))

    def test_no_catalogue_result_is_not_a_usable_suggestion(self):
        with tempfile.TemporaryDirectory() as root:
            database = Path(root) / "craft.sqlite"
            with closing(sqlite3.connect(database)) as db:
                db.executescript("""
                    CREATE TABLE items (id INTEGER PRIMARY KEY, ankama_id INTEGER UNIQUE);
                    CREATE TABLE recipes (
                        id INTEGER PRIMARY KEY, level INTEGER, job_name TEXT,
                        result_name_fr TEXT, result_ankama_id INTEGER UNIQUE
                    );
                    CREATE TABLE recipe_ingredients (id INTEGER PRIMARY KEY, recipe_id INTEGER);
                    INSERT INTO recipes VALUES (1, 1, 'Forgeron', 'Objet absent', 200);
                    INSERT INTO recipe_ingredients VALUES (1, 1);
                """)
            self.assertIsNone(build_local_leveling_suggestions("Forgeron", database_path=database))


if __name__ == "__main__":
    unittest.main()

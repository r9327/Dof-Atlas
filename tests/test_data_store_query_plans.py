"""Query-plan guards for the local SQLite store (Atlas V4 L23, ATV4-192).

The recipe lookup used by craft/shopping-list flows filters on
``result_ankama_id OR result_item_id``. Without an index on
``result_item_id`` SQLite falls back to a full ``SCAN recipes`` for every
lookup; these tests pin the indexed plan.
"""

from __future__ import annotations

import sqlite3
import tempfile
import unittest
from pathlib import Path

from local_dofus_data.data_store import DataStore
from tests.helpers import make_config

RECIPE_LOOKUP_SQL = "SELECT * FROM recipes WHERE result_ankama_id=? OR result_item_id=?"


def _plan_details(connection: sqlite3.Connection, sql: str, params: tuple) -> list[str]:
    rows = connection.execute(f"EXPLAIN QUERY PLAN {sql}", params).fetchall()
    return [str(row[-1]) for row in rows]


class RecipeLookupQueryPlanTests(unittest.TestCase):
    def test_recipe_result_lookup_uses_indexes_instead_of_full_scan(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = DataStore(config=make_config(Path(tmp)))
            try:
                store.initialize()
                details = _plan_details(store.connect(), RECIPE_LOOKUP_SQL, (1, 1))
            finally:
                store.close()
        joined = " | ".join(details)
        self.assertNotIn("SCAN recipes", joined)
        self.assertIn("idx_recipes_result_item", joined)

    def test_reinitializing_an_existing_store_adds_the_result_item_index(self):
        with tempfile.TemporaryDirectory() as tmp:
            config = make_config(Path(tmp))
            store = DataStore(config=config)
            try:
                store.initialize()
                connection = store.connect()
                connection.execute("DROP INDEX IF EXISTS idx_recipes_result_item")
                connection.commit()
            finally:
                store.close()

            reopened = DataStore(config=config)
            try:
                reopened.initialize()
                names = {
                    row[0]
                    for row in reopened.connect().execute(
                        "SELECT name FROM sqlite_master WHERE type='index' AND tbl_name='recipes'"
                    )
                }
            finally:
                reopened.close()
        self.assertIn("idx_recipes_result_item", names)


if __name__ == "__main__":
    unittest.main()

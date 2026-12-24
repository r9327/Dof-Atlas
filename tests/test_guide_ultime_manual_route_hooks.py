"""The flat route keeps every declared hook next to its concrete player payload."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from app.modules.encyclopedia.services.guide_ultime_manual_route import load_manual_chapter

ROUTE_BASE = Path(__file__).resolve().parents[1] / "data" / "routes" / "guide_ultime_manual"


class GuideUltimeManualRouteHooksTests(unittest.TestCase):
    def _stages(self) -> list[tuple[str, dict]]:
        manifest = json.loads((ROUTE_BASE / "manifest_v1.json").read_text(encoding="utf-8"))
        return [
            (meta["file"], stage)
            for meta in manifest["canonical"]["chapters"]
            for stage in load_manual_chapter(ROUTE_BASE / meta["file"])["stages"]
        ]

    def test_every_hooked_stage_has_quests_or_actions(self) -> None:
        hooked = [(name, stage) for name, stage in self._stages() if stage.get("route_hooks")]
        self.assertTrue(hooked)
        for name, stage in hooked:
            with self.subTest(file=name, stage=stage["id"]):
                self.assertTrue(stage.get("route") or stage.get("quests"))

    def test_stage_ids_are_present_and_unique_across_the_route(self) -> None:
        ids = [stage.get("id") for _name, stage in self._stages()]
        self.assertTrue(all(ids))
        self.assertEqual(len(ids), len(set(ids)))

    def test_stacked_route_file_fails_loudly(self) -> None:
        for key in ("base_file", "stage_patches", "stage_removals", "stage_imports",
                    "insertions", "stage_order", "entry_patches", "entry_insertions"):
            with self.subTest(key=key), tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp) / "chapter.json"
                path.write_text(json.dumps({"stages": [], key: {}}), encoding="utf-8")
                with self.assertRaisesRegex(ValueError, key):
                    load_manual_chapter(path)

    def test_each_read_is_private_and_sees_the_current_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "chapter.json"
            path.write_text('{"stages": [{"id": "A"}]}', encoding="utf-8")
            load_manual_chapter(path)["stages"].append({"id": "B"})
            self.assertEqual(load_manual_chapter(path)["stages"], [{"id": "A"}])
            path.write_text('{"stages": []}', encoding="utf-8")
            self.assertEqual(load_manual_chapter(path)["stages"], [])
            path.write_text("[]", encoding="utf-8")
            with self.assertRaises(ValueError):
                load_manual_chapter(path)


if __name__ == "__main__":
    unittest.main()

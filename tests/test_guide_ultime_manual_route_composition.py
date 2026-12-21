from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from app.modules.encyclopedia.services.guide_ultime_manual_route import load_manual_chapter

ROOT = Path(__file__).resolve().parents[1]
ROUTE_BASE = ROOT / "data" / "routes" / "guide_ultime_manual"


class GuideUltimeManualRouteCompositionTests(unittest.TestCase):
    def _write(self, root: Path, name: str, payload: dict) -> Path:
        path = root / name
        path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        return path

    def test_stage_order_reorders_without_losing_stages(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._write(root, "base.json", {
                "schema_version": 1,
                "stages": [{"id": "A"}, {"id": "B"}, {"id": "C"}],
            })
            path = self._write(root, "v2.json", {
                "schema_version": 2,
                "base_file": "base.json",
                "stage_order": ["A", "C", "B"],
            })
            resolved = load_manual_chapter(path)
            self.assertEqual([row["id"] for row in resolved["stages"]], ["A", "C", "B"])
            self.assertEqual(resolved["stage_count"], 3)

    def test_stage_order_rejects_missing_stage(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._write(root, "base.json", {"stages": [{"id": "A"}, {"id": "B"}, {"id": "C"}]})
            path = self._write(root, "v2.json", {"base_file": "base.json", "stage_order": ["A", "C"]})
            with self.assertRaises(ValueError):
                load_manual_chapter(path)

    def test_stage_order_rejects_duplicate_stage(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._write(root, "base.json", {"stages": [{"id": "A"}, {"id": "B"}]})
            path = self._write(root, "v2.json", {"base_file": "base.json", "stage_order": ["A", "A"]})
            with self.assertRaises(ValueError):
                load_manual_chapter(path)


if __name__ == "__main__":
    unittest.main()

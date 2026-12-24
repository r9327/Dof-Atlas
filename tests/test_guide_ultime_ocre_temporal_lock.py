from __future__ import annotations

import json
import unittest
from pathlib import Path

from app.modules.encyclopedia.services.guide_ultime_temporal_registry import load_temporal_registry


ROOT = Path(__file__).resolve().parents[1]
MANUAL = ROOT / "data" / "routes" / "guide_ultime_manual"


class GuideUltimeOcreTemporalLockTests(unittest.TestCase):
    def test_ocre_final_route_depends_on_current_temporal_registry(self) -> None:
        route = json.loads((MANUAL / "ocre_final_route.json").read_text(encoding="utf-8"))
        self.assertEqual(sorted(route["depends_on"]), ["ocre_capture_registry.json", "temporal_registry.json"])
        self.assertTrue(any("temporal_registry" in str(rule) for rule in route.get("rules", [])))

    def test_kralamoure_hook_exists_in_resolved_temporal_registry(self) -> None:
        route = json.loads((MANUAL / "ocre_final_route.json").read_text(encoding="utf-8"))
        stage = next(row for row in route["stages"] if row.get("id") == "OCRE-F4")
        hook = str(stage.get("temporal_hook") or "")
        self.assertEqual(hook, "kralamoure_server_opening")

        registry = load_temporal_registry(MANUAL / "temporal_registry.json")
        entries = {str(row.get("id") or ""): row for row in registry.get("entries", [])}
        self.assertIn(hook, entries)
        kralamoure = entries[hook]
        self.assertEqual(kralamoure.get("minimum_people_to_open"), 49)
        self.assertTrue(kralamoure.get("hard_wait_forbidden"))

    def test_ocre_final_route_is_resolved_with_five_stages(self) -> None:
        route = json.loads((MANUAL / "ocre_final_route.json").read_text(encoding="utf-8"))
        self.assertIs(route.get("resolved"), True)
        self.assertNotIn("base_file", route)
        self.assertEqual(int(route.get("stage_count") or 0), 5)
        self.assertEqual(len(route["stages"]), 5)


if __name__ == "__main__":
    unittest.main()

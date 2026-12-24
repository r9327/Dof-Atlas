from __future__ import annotations

import unittest
from pathlib import Path

from app.modules.encyclopedia.services.guide_ultime_manual_route import load_manual_chapter

ROOT = Path(__file__).resolve().parents[1]
ROUTE_BASE = ROOT / "data" / "routes" / "guide_ultime_manual"


class GuideUltimeTemporalRegistryTests(unittest.TestCase):

    def test_every_timer_has_its_own_id(self) -> None:
        ids = [row.get("id") for row in load_manual_chapter(ROUTE_BASE / "temporal_registry.json")["entries"]]
        self.assertTrue(ids and all(ids))
        self.assertEqual(len(ids), len(set(ids)))

    def test_repository_resolves_all_async_contracts(self) -> None:
        resolved = load_manual_chapter(ROUTE_BASE / "temporal_registry.json")
        rows = [row for row in resolved["entries"] if isinstance(row, dict)]
        entries = {str(row["id"]): row for row in rows}
        self.assertEqual(len(rows), len(entries))

        blessure = entries["frigost_hunter_blessure_to_chasse"]
        self.assertEqual(blessure["delay_hours"], 13)
        self.assertEqual(blessure["position_policy"], "weekday_variable")
        self.assertEqual(len(blessure["weekday_start_positions"]), 7)

        chasse = entries["frigost_hunter_chasse_to_brocouille"]
        self.assertEqual(chasse["delay_hours"], 13)
        self.assertEqual(chasse["position_policy"], "weekday_variable")
        self.assertEqual(len(chasse["weekday_start_positions"]), 7)

        bonmonstres = entries["frigost_bonmonstres_attempt_window"]
        self.assertEqual(bonmonstres["attempt_window_minutes"], 5)
        self.assertEqual(bonmonstres["failure_cooldown_hours"], 1)

        self.assertEqual(entries["pandala_selenite_fight_respawn"]["approx_respawn_minutes"], 60)
        self.assertEqual(entries["pandala_yokaiku_itinerant_respawn"]["approx_respawn_minutes"], 120)
        self.assertEqual(entries["fungus_agrypnite_grilled_respawn"]["approx_respawn_minutes"], 10)
        self.assertEqual(entries["fungus_sword_fishing_spot_respawn"]["approx_respawn_minutes"], 1)

        season = entries["osavora_season_cycle"]
        self.assertEqual(season["rotation_order"], ["Naissance", "Chasse", "Repos"])
        self.assertEqual((season["change_weekday"], season["change_local_time"]), ("MO", "08:00"))
        self.assertTrue(season["hard_wait_forbidden"])

        titan = entries["osavora_gargandyas_weekend"]
        self.assertEqual((titan["open_weekday"], titan["open_local_time"]), ("FR", "19:00"))
        self.assertEqual((titan["close_weekday"], titan["close_local_time"]), ("MO", "08:00"))
        self.assertFalse(titan["capture_allowed"])
        self.assertTrue(titan["hard_wait_forbidden"])

        kral = entries["kralamoure_server_opening"]
        self.assertEqual(kral["minimum_people_to_open"], 49)
        self.assertEqual(kral["open_duration_minutes"], 40)
        self.assertTrue(kral["hard_wait_forbidden"])
        self.assertIn("étape19", kral["preferred_merge_condition"])

        lulu = entries["frigost_depot_lulu_day_window"]
        self.assertEqual((lulu["open_local_time"], lulu["close_local_time"]), ("08:00", "20:00"))
        self.assertTrue(lulu["hard_wait_forbidden"])

        slip = entries["frigost_chaud_slip_night_window"]
        self.assertEqual((slip["open_local_time"], slip["close_local_time"]), ("20:00", "08:00"))
        self.assertTrue(slip["wraps_midnight"])
        self.assertTrue(slip["hard_wait_forbidden"])

if __name__ == "__main__":
    unittest.main()

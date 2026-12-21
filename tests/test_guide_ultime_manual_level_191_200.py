from __future__ import annotations

import json
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "data" / "routes" / "guide_ultime_manual"


class GuideUltimeManualLevel191200Tests(unittest.TestCase):
    def test_order100_keeps_exactly_one_persisted_order(self) -> None:
        payload = json.loads((BASE / "bonta_order_rank100.json").read_text(encoding="utf-8"))
        policy = payload["selection_policy"]
        self.assertEqual(policy["selector"], "persisted_bonta_order")
        self.assertTrue(policy["exactly_one"])
        self.assertTrue(policy["order_change_forbidden"])
        self.assertTrue(policy["unselected_routes_hidden"])
        self.assertEqual(set(payload["options"]), {"coeur vaillant", "oeil attentif", "esprit salvateur"})
        for option in payload["options"].values():
            self.assertIn("Aquadôme de Merkator", json.dumps(payload["shared_contract"], ensure_ascii=False))
            self.assertIn("Examen de passage", json.dumps(option, ensure_ascii=False))


if __name__ == "__main__":
    unittest.main()

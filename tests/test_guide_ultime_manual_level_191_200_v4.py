from __future__ import annotations

import json
import unittest
from pathlib import Path

from app.modules.encyclopedia.services.guide_ultime_manual_route import load_manual_chapter

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "data" / "routes" / "guide_ultime_manual"


class GuideUltimeManualLevel191200V4Tests(unittest.TestCase):
    def test_ebene_never_fakes_songes(self) -> None:
        resolved = load_manual_chapter(BASE / "level_191_200.json")
        by_id = {str(x.get("id") or ""): x for x in resolved["stages"]}
        first = json.dumps(by_id["L200-15E1"], ensure_ascii=False)
        self.assertIn("12/12", first)
        self.assertIn("SUSPENDRE", first)
        koutoulou = json.dumps(by_id["L200-15E2"], ensure_ascii=False)
        self.assertIn("RERUN CAUSAL", koutoulou)
        final = json.dumps(by_id["L200-15E6"], ensure_ascii=False)
        self.assertIn("runtime confirme", final)

    def test_nebuleux_shares_nidas_and_uses_one_vortex(self) -> None:
        resolved = load_manual_chapter(BASE / "level_191_200.json")
        by_id = {str(x.get("id") or ""): x for x in resolved["stages"]}
        self.assertIn("Aucun Nidas isolé", json.dumps(by_id["L200-NEB1"], ensure_ascii=False))
        vortex = by_id["L200-NEB5"]
        self.assertEqual(vortex["dungeon"]["name"], "Œil de Vortex")
        text = json.dumps(vortex, ensure_ascii=False)
        self.assertIn("La vérité est au fond du puits", text)
        self.assertIn("Les sables du temps", text)
        self.assertIn("Faire UN Vortex", text)
        final = json.dumps(by_id["L200-NEB6"], ensure_ascii=False)
        self.assertIn("4 personnages", final)
        self.assertIn("runtime confirme", final)


if __name__ == "__main__":
    unittest.main()

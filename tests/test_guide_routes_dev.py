"""Offline developer generator boundary tests; no game data is shipped."""
from pathlib import Path
from runpy import run_path
import tempfile
import unittest

from tools.guide_routes.__main__ import ENGINE, staging

C = run_path(str(ENGINE / "compiler-bilan-parcours.py"))
R = run_path(str(ENGINE / "compiler-variantes-classe.py"))
PARSE = run_path(str(ENGINE / "compiler-prerequis-global.py"))["normalized_choices"]


class GuideRoutesDevTests(unittest.TestCase):
    def test_bookkeeping_does_not_count_unknown_transfers_as_zero(self):
        plan = {"etapes": [{"quete": q} for q in range(5)]}
        stats = {"transferts_total": 4, "même_carte": 1,
                 "transferts_candidats_dans_le_sous_graphe": [{"cartes": [1, 2]}]}
        r = C["walking_coverage"](plan, stats)
        self.assertEqual(r["hors_mesure_cardinale"], 2)
        self.assertTrue(r["distance_optimale_globale_non_démontrée"])

    def test_class_rules_keep_the_level_and_competing_classes(self):
        x = R["split"]("PL>49&((PG=1&Pm=11)|(PG=21&Pm=31&Qf=9))", PARSE)
        self.assertEqual(x, ({1: (11,None), 21: (31,9)}, ["PL>49"], 50))
        self.assertIsNone(R["split"]("(PG=1&Pm=11)|(PG=1&Pm=31)", PARSE))
        self.assertIsNone(R["split"]("(PG=1&Pm=11)|(PG=21&Pm=31&PO=9)", PARSE))

    def test_only_approved_input_locations_are_staged(self):
        with tempfile.TemporaryDirectory() as raw:
            root=Path(raw)
            (root/"criteres-quest.json").write_text("{}",encoding="utf-8")
            (root/"verifier-bilan-parcours.py").write_text("not the shipped tool",encoding="utf-8")
            (root/"notes-privees.txt").write_text("not an input",encoding="utf-8")
            with staging(root) as temp:
                self.assertEqual((temp/"criteres-quest.json").read_text(encoding="utf-8"),"{}")
                self.assertEqual((temp/"verifier-bilan-parcours.py").read_bytes(),
                                 (ENGINE/"verifier-bilan-parcours.py").read_bytes())
                self.assertFalse((temp/"notes-privees.txt").exists())
            self.assertFalse(temp.exists())


if __name__=="__main__":
    unittest.main()

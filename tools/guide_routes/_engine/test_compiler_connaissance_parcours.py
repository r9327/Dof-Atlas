from copy import deepcopy
from pathlib import Path
from runpy import run_path
import unittest

ROOT = Path(__file__).parent
G = run_path(str(ROOT / "compiler-connaissance-parcours.py"))
WALK = run_path(str(ROOT / "indexer-sorties-cartes.py"))["paths"]


class GeographicKnowledge(unittest.TestCase):
    def setUp(self):
        self.raw = {
            "quests": {7: {"stepIds": [10, 11], "startPosition": [{"mapId": 100, "npcId": 5}]},
                       8: {"stepIds": [12], "startPosition": [{"mapId": 102, "npcId": 6}]}},
            "queststeps": {10: {"questId": 7, "objectiveIds": [21, 22]},
                           11: {"questId": 7, "objectiveIds": [23]},
                           12: {"questId": 8, "objectiveIds": [24]}},
            "questobjectives": {
                o: {"stepId": s, "mapId": m, "typeId": 1, "parameters": {"parameter0": 5}}
                for o, s, m in [(21,10,100),(22,10,100),(23,11,102),(24,12,105)]},
            "mapsinformation": {i: {"posX": x, "posY": 0, "worldMap": w}
                                for i, x, w in [(100,0,1),(102,2,1),(105,2,2),(110,1,1)]},
            "npcs": {5: {}, 6: {}},
        }
        self.c = {
            "quêtes": {7: {"journal_relié": True, "objectifs": [21, 22, 23]},
                       8: {"journal_relié": True, "objectifs": [24]}},
            "objectifs_expliqués": {o: {"type": 1, "genre": "dialogue", "entités": {"pnj": 5}}
                                   for o in [21,22,23,24]}}
        self.links = {100: [{"destination": 110}], 110: [{"destination": 102}]}
        self.plan = {"etapes": [{"quete": 7}, {"quete": 8}]}

    def report(self):
        i = G["compile_all"](self.raw, self.c, lambda r, k: r.get(k, ()))
        a = G["create_analyzer"](self.raw, self.links, WALK)
        return i, a(i, self.plan)

    def test_exact_native_phase_not_line_number_and_no_mutation(self):
        before = deepcopy((self.raw, self.c, self.plan, self.links))
        index, r = self.report()
        self.assertEqual(self.raw, before[0])
        self.assertEqual(self.c, before[1])
        self.assertEqual(self.plan, before[2])
        self.assertEqual(self.links, before[3])
        self.assertEqual(index["quêtes"][7]["phases"][0]["carte_unique"], 100)
        legs = [v for v in r["liaisons_internes"] if v["état"] == "marche_candidate"]
        self.assertEqual(len(legs), 1)
        self.assertEqual(legs[0]["cartes"], [100, 110, 102])
        self.assertEqual((legs[0]["depuis_phase"], legs[0]["vers_phase"]), (10, 11))

    def test_unknown_action_does_not_inherit_its_neighbors_map(self):
        self.raw["questobjectives"][22]["mapId"] = 0
        i, r = self.report()
        self.assertIsNone(i["quêtes"][7]["phases"][0]["carte_unique"])
        self.assertFalse(any(f["quête"] == 7 for f in r["liaisons_internes"]))

    def test_multiple_locations_not_a_fixed_arrival_or_exit(self):
        self.raw["questobjectives"][22]["mapId"] = 110
        i, r = self.report()
        self.assertIsNone(i["quêtes"][7]["phases"][0]["carte_unique"])
        self.assertFalse(any(f["quête"] == 7 for f in r["liaisons_internes"]))

    def test_ownership_mismatch_withholds_journal(self):
        self.raw["queststeps"][11]["questId"] = 8
        i, r = self.report()
        self.assertFalse(i["quêtes"][7]["journal_relié"])
        self.assertFalse(r["relais_à_confirmer"])

    def test_equal_xy_different_world_not_a_transfer(self):
        _, r = self.report()
        self.assertEqual(r["stats"]["monde_distinct_ou_non_connu"], 1)
        self.assertFalse(any(f["quête"] == 8 for f in r["liaisons_internes"]))

    def test_graph_gap_cannot_be_filled_by_manhattan_distance(self):
        self.links = {}
        _, r = self.report()
        self.assertEqual(r["stats"]["liaison_non_documentée"], 1)
        self.assertNotIn("marche_candidate", r["stats"])

    def test_unknown_start_variant_does_not_become_unique(self):
        self.raw["quests"][8]["startPosition"].append({"mapId": 222, "npcId": 6})
        i, r = self.report()
        self.assertFalse(i["quêtes"][8]["départ_unique"])
        self.assertFalse(r["relais_à_confirmer"])

    def test_offer_is_confirmed_only_with_actual_completion_and_access(self):
        _, r = self.report()
        relay, = r["relais_à_confirmer"]
        good = dict(carte=102, pnj=6, accès_confirmé=True, quêtes_terminées=[7], prises_disponibles=[8])
        self.assertTrue(G["relay_ready"](relay, good))
        for bad in (dict(carte=105), dict(pnj=5), dict(accès_confirmé=False), dict(quêtes_terminées=[]),
                    dict(prises_disponibles=[]), dict(prises_disponibles=["8"])):
            self.assertFalse(G["relay_ready"](relay, good | bad))
        self.assertFalse(G["relay_ready"](relay, None))


if __name__ == "__main__":
    unittest.main()

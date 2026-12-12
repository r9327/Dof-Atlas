from copy import deepcopy
from pathlib import Path
from runpy import run_path
import unittest

D = run_path(str(Path(__file__).with_name("recouper-dialogues-sans-carte.py")))

class DialogueStops(unittest.TestCase):
    def setUp(self):
        self.native = dict(quests={}, queststeps={}, questobjectives={}, npcs={11: {"nom": "Éloïse"}},
                           mapsinformation={
                               70: dict(posX=-8, posY=2, worldMap=-1, subAreaId=5),
                               71: dict(posX=-8, posY=2, worldMap=-1, subAreaId=5),
                               72: dict(posX=-8, posY=3, worldMap=-1, subAreaId=5),
                           })
        self.c = {"quêtes": {}, "objectifs_expliqués": {}}
        self.entry(100, 200, 300, 11, 0)
        self.entry(101, 201, 301, 11, 70)
        self.entry(102, 202, 302, 11, 70)
        self.plan = {"etapes": [dict(quete=100, actions_locales=["[-8,2] · Allez voir Éloïse en [-8, 2]."])]}

    def entry(self, q, sid, oid, npc, mid):
        self.native["quests"][q] = {"stepIds": [sid], "isEvent": False}
        self.native["queststeps"][sid] = {"questId": q, "objectiveIds": [oid]}
        self.native["questobjectives"][oid] = dict(typeId=1, mapId=mid, stepId=sid,
            parameters=dict(parameter0=npc, numParams=1, dungeonOnly=0))
        self.c["quêtes"][q] = {"journal_relié": True, "objectifs": [oid]}
        self.c["objectifs_expliqués"][oid] = {"type": 1, "genre": "dialogue", "carte": mid or None,
                                            "entités": {"pnj": npc}}

    def report(self):
        return D["compile_stops"](self.plan, self.native, self.c)

    def test_exact_ref_does_not_change_route(self):
        before = deepcopy(self.plan)
        r = self.report()
        hit, = r["arrêts"]
        self.assertEqual(self.plan, before)
        self.assertEqual((hit["quête"], hit["objectif"], hit["étape"], hit["carte"]), (100, 300, 200, 70))
        self.assertEqual(hit["quêtes_témoins"], [101, 102])
        self.assertEqual(r["liaisons_déduites"], 0)
        self.assertFalse(hit["routage_automatique_autorisé"])
        self.assertEqual(r, self.report())

    def test_other_room_same_xy_blocks_reference_even_one_witness(self):
        self.entry(103, 203, 303, 11, 71)
        self.assertEqual(self.report()["arrêts"], [])

    def test_same_npc_different_xy_never_overrides_source(self):
        self.entry(103, 203, 303, 11, 72)
        self.assertEqual(self.report()["arrêts"][0]["carte"], 70)

    def test_non_target_mention_or_conflicting_coordinate_never_counts(self):
        for line in (
            "[-8,2] · Allez voir Morine en [-8,2]. Elle vous parle d'Éloïse.",
            "[-8,2] · Allez voir Éloïse en [-8,3].",
            "[-8,2] · Allez voir Éloïse en [-8,2] ou bien visitez son atelier.",
            "[-8,2] · Allez voir Éloïse en [-8,2] puis descendez dans la cave.",
            "[-8,2] · Allez voir Éloïse en [-8,2] puis parlez en [-8,3].",
            "[-8,2] · Allez voir Éloïse.",
            "[-8,2] · Vous trouverez Éloïse-Deux en [-8,2].",
        ):
            with self.subTest(line=line):
                self.plan["etapes"][0]["actions_locales"] = [line]
                self.assertEqual(self.report()["arrêts"], [])

    def test_native_actor_name_or_owner_must_match(self):
        self.native["npcs"][99] = {"nom": "Eloïse"}
        self.assertEqual(self.report()["arrêts"], [])
        del self.native["npcs"][99]
        self.native["queststeps"][200]["questId"] = 101
        self.assertEqual(self.report()["arrêts"], [])

    def test_event_or_non_reconciled_cannot_be_a_witness(self):
        self.native["quests"][102]["isEvent"] = True
        self.assertEqual(self.report()["arrêts"], [])
        self.native["quests"][102]["isEvent"] = False
        self.c["quêtes"][102]["journal_relié"] = False
        self.assertEqual(self.report()["arrêts"], [])

    def test_two_instructions_or_two_dialogues_are_ambiguous(self):
        self.plan["etapes"][0]["actions_locales"] *= 2
        self.assertEqual(self.report()["arrêts"], [])
        self.plan["etapes"][0]["actions_locales"].pop()
        o = self.native["questobjectives"][300]
        self.native["questobjectives"][400] = o | {"mapId": 70}
        self.native["queststeps"][200]["objectiveIds"].append(400)
        self.c["quêtes"][100]["objectifs"].append(400)
        self.c["objectifs_expliqués"][400] = self.c["objectifs_expliqués"][300] | {"carte": 70}
        self.assertEqual(self.report()["arrêts"], [])

    def test_block_if_phase_is_protected(self):
        for key in ("bloc_actif", "pause_de_journal", "choix_branche_terminer"):
            self.plan["etapes"][0][key] = True
            self.assertEqual(self.report()["arrêts"], [])
            del self.plan["etapes"][0][key]

    def test_two_npcs_same_coordinates_are_not_proof_of_one_visit(self):
        self.native["npcs"][12] = {"nom": "Ada"}
        self.entry(103, 203, 303, 12, 0)
        self.entry(104, 204, 304, 12, 71)
        self.entry(105, 205, 305, 12, 71)
        self.plan["etapes"].append(dict(quete=103, actions_locales=["[-8,2] · Allez voir Ada en [-8, 2]."]))
        r = self.report()
        self.assertEqual({a["carte"] for a in r["arrêts"]}, {70, 71})
        self.assertEqual(r["coordonnées_à_ne_pas_fusionner"], [{"coordonnées": [-8,2], "cartes": [70,71]}])

    def test_runtime_state_needs_actual_room_and_objective(self):
        stop, = self.report()["arrêts"]
        s = dict(stop, accès_confirmé=True, dialogue_proposé=True)
        self.assertTrue(D["ready"](stop, s))
        for key, wrong in (("carte", 71), ("pnj", 12), ("quête", 101), ("étape", 201),
                           ("objectif", 301), ("accès_confirmé", False), ("dialogue_proposé", False)):
            self.assertFalse(D["ready"](stop, s | {key: wrong}))

if __name__ == "__main__":
    unittest.main()

from copy import deepcopy
from pathlib import Path
from runpy import run_path
import unittest

ROOT = Path(__file__).parent
V = run_path(str(ROOT / "verifier-prises-au-depart.py"))
G, PARSE = V["G"], V["PARSE"]


def assume(quest, required="", mid=220, npc=9):
    return dict(journal_relié=True, départ_unique=True, événement=False, répétable=False,
                critère_de_prise=required, départs=[dict(carte=mid, pnj=npc, coordonnées=[4,-19])])


def card(q, name, lines):
    return dict(quete=q, nom=name, actions_locales=lines, prerequis=[], ordre_avant=[])


class Starts(unittest.TestCase):
    def setUp(self):
        self.raw = dict(quests={7:{}, 8:{}, 9:{}, 10:{}}, achievements={44:{}},
                        npcs={9:{"nom":"Archie"}, 10:{"nom":"Archie"}})
        self.geo = {"quêtes": {7:assume(7,"",300), 8:assume(8), 9:assume(9,"Qf=7&PL>9&Sc=44")}}
        self.plan = {"etapes": [card(7,"Préalable",["Action"]),
            card(8,"Autre quête",["Zone : Astrub", "Départ déclaré : Archie · [4, -19]", "Faire la quête"]),
            card(9,"Ça tombe à l'eau",["Départ déclaré : Archie · [4, -19]", "Autre action"])]}

    def projection(self):
        return G["project"](self.plan,self.raw,self.geo,PARSE)

    def test_project_at_confirmed_start_and_preserve_success_marker(self):
        self.plan["etapes"][1]["succes_donjons"] = [{"avant": 2, "id": 123}]
        start = deepcopy(self.plan)
        rows, proof = self.projection()
        self.assertEqual(self.plan,start)
        self.assertEqual(rows[1]["actions_locales"][3], "Faire la quête")
        self.assertEqual(rows[1]["succes_donjons"][0]["avant"], 3)
        reminder, = proof["arrêts_groupés"]
        self.assertEqual(rows[1]["actions_locales"][2], reminder["consigne"])
        self.assertEqual(reminder["quêtes"][0]["exigences"]["niveau"], 10)
        again,_ = G["project"]({"etapes":rows},self.raw,self.geo,PARSE)
        self.assertEqual(again, rows)

    def test_declared_launch_survives_other_annotations(self):
        card = self.plan["etapes"][1]
        extras = [f"Avant la prochaine étape : rappel {x}" for x in range(10)]
        card["actions_locales"][:0] = extras
        card["succes_donjons"] = [{"avant": 12, "id": 123}]
        baseline = deepcopy(self.plan)
        rows, proof = self.projection()
        group, = proof["arrêts_groupés"]
        self.assertEqual(group["ligne"], 11)
        self.assertEqual(rows[1]["actions_locales"][:12], card["actions_locales"][:12])
        self.assertEqual(rows[1]["actions_locales"][12:], [group["consigne"], "Faire la quête"])
        self.assertEqual(rows[1]["succes_donjons"][0]["avant"], 13)
        self.assertEqual(self.plan, baseline)
        self.assertEqual(G["project"]({"etapes": rows}, self.raw, self.geo, PARSE)[0], rows)

    def test_declared_launch_needs_exact_actor_and_point(self):
        for candidate in ("Départ déclaré : Archie Junior · [4, -19]",
                          "Départ déclaré : Archie · [4, -18]",
                          "Départ déclaré : Archie · [4, -19] ou [4, -18]",
                          "Départ déclaré : Archie"):
            with self.subTest(candidate=candidate):
                self.plan["etapes"][1]["actions_locales"] = [candidate, "Parlez à Archie [4, -19]"]
                self.assertFalse(self.projection()[1]["arrêts_groupés"])

    def test_duplicate_or_conflicting_declarations_are_never_used(self):
        exact = "Départ déclaré : Archie · [4, -19]"
        for candidate in (exact, "Départ déclaré : Archie · [12, -9]"):
            with self.subTest(candidate=candidate):
                self.plan["etapes"][1]["actions_locales"] = [exact, "Autre rappel.", candidate]
                self.assertFalse(self.projection()[1]["arrêts_groupés"])

    def test_declaration_beats_an_earlier_similarly_named_actor(self):
        card = self.plan["etapes"][1]
        card["actions_locales"].insert(0, "Parlez à Archie Junior [4, -19]")
        rows, proof = self.projection()
        group, = proof["arrêts_groupés"]
        self.assertEqual(group["ligne"], 2)
        self.assertEqual(rows[1]["actions_locales"][3], group["consigne"])

    def test_accept_only_exact_map_npc_and_requirements(self):
        _, proof = self.projection()
        stop, = proof["arrêts_groupés"]
        state = dict(carte=220,pnj=9,niveau=10,accès_confirmé=True,succès=[44],quêtes_terminées=[7],
                     prises_disponibles=[9])
        self.assertEqual(G["ready"](stop,state),[9])
        for diff in (dict(carte=223),dict(pnj=10),dict(niveau=9),dict(succès=[]),dict(quêtes_terminées=[]),
                     dict(prises_disponibles=[]),dict(accès_confirmé=False),dict(quêtes_actives=[9])):
            self.assertEqual(G["ready"](stop,state | diff),[])
        self.assertEqual(G["ready"](stop,None),[])

    def test_never_select_opaque_or_serial_starts(self):
        self.geo["quêtes"][9]["critère_de_prise"] = "Qf=8"
        self.assertFalse(self.projection()[1]["arrêts_groupés"])
        self.geo["quêtes"][9]["critère_de_prise"] = "Qf=7&Qa!10"
        self.assertFalse(self.projection()[1]["arrêts_groupés"])
        self.geo["quêtes"][9]["critère_de_prise"] = "Qf=7|Qf=8"
        self.assertFalse(self.projection()[1]["arrêts_groupés"])

    def test_same_coordinates_or_homonym_do_not_share_anchor(self):
        self.geo["quêtes"][9] = assume(9,"Qf=7",221)
        self.assertFalse(self.projection()[1]["arrêts_groupés"])
        self.geo["quêtes"][9] = assume(9,"Qf=7",220,10)
        self.assertFalse(self.projection()[1]["arrêts_groupés"])

    def test_cannot_use_an_unproven_late_return_as_a_start(self):
        self.plan["etapes"][1]["actions_locales"] = ["Zone : Astrub",
            "[4, -19] · Battre le monstre", "[4, -19] · Parlez à Archie"]
        self.assertFalse(self.projection()[1]["arrêts_groupés"])


class Frozen(unittest.TestCase):
    def test_count_over_real_profiles(self):
        result = V["audit"](ROOT / "validation-atlas-20261210")["profils"]
        self.assertEqual([result[x]["prises"] for x in ("succes","dofus")],[6,5])
        self.assertEqual([len(result[x]["arrêts_groupés"]) for x in ("succes","dofus")],[5,5])
        for r in result.values():
            self.assertTrue(any(g["nom_pnj"]=="Mériana" for g in r["arrêts_groupés"]))

    def test_shared_generator_path_and_all_earlier_recommendations(self):
        result = run_path(str(ROOT / "verifier-passages-atlas-ensembles.py"))["audit"](
            ROOT / "validation-atlas-20261210", include_start_pickups=True)
        self.assertTrue(result["empreintes_des_sorties_intactes"])
        for r in result["profils"].values():
            self.assertTrue(r["preuves"]["prises_groupées_au_départ"]["arrêts_groupés"])
            self.assertFalse(r["cartes_différentes_au_second_passage"])


if __name__ == "__main__":
    unittest.main()

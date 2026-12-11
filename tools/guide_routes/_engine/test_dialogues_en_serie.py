from copy import deepcopy
from pathlib import Path
from runpy import run_path
import unittest
import test_dialogues_sans_carte as fixture

D = run_path(str(Path(__file__).with_name("recouper-dialogues-en-serie.py")))

class DialoguesEnSerie(unittest.TestCase):
    def setUp(self):
        f = fixture.DialogueStops()
        f.setUp()
        self.n, self.c, self.plan = f.native, f.c, f.plan
        self.n["npcs"][12] = {"nom": "Luc"}
        self.n["queststeps"][200]["objectiveIds"] = [300,305,306,303]
        o = self.n["questobjectives"]
        o[300]["coords"] = dict(x=-8,y=2)
        o[303] = deepcopy(o[300]) | {"id":303}
        o[305] = {"id":305,"stepId":200,"typeId":0,"mapId":0,"coords":{"x":-4,"y":1},
                  "parameters":{"numParams":1,"dungeonOnly":0,"parameter0":400}}
        o[306] = deepcopy(o[300]) | {"id":306,"coords":{"x":-9,"y":2}}
        o[306]["parameters"]["parameter0"] = 12
        self.c["quêtes"][100]["objectifs"] = [300,305,306,303]
        e = self.c["objectifs_expliqués"]
        e[303] = deepcopy(e[300])
        e[305] = {"type":0,"genre":"interaction","carte":None,"entités":{"libelle_natif":400},
                  "titre":"Rendez-vous à la taverne des Plaines à la tranche horaire prévue"}
        e[306] = {"type":1,"genre":"dialogue","carte":None,"entités":{"pnj":12}}
        self.actions = [
            "[-8,2] · Allez à l’atelier des alchimistes.",
            "Parlez à Éloïse : Demander des composants.",
            "[-4,1] · Une fois dans la tranche horaire, rendez-vous à la taverne des Plaines.",
            "Parlez à Luc : Discuter.",
            "[-8,2] · Retournez à l’atelier des alchimistes.",
            "Parlez à Éloïse : Lui annoncer la nouvelle.",
        ]
        self.plan["etapes"][0]["actions_locales"] = self.actions

    def report(self):
        return D["resolve"](self.plan,self.n,self.c)

    def test_two_cursors_same_room_not_same_visit(self):
        base = deepcopy(self.plan)
        r = self.report()
        self.assertEqual(self.plan,base)
        self.assertEqual({(s["objectif"],s["carte"],s["étape"]) for s in r["arrêts"]},
                         {(300,70,200),(303,70,200)})
        self.assertTrue(all(not s["ligne_source_assignée"] for s in r["arrêts"]))
        s,=r["visites_à_garder_distinctes"]
        self.assertEqual(s["créneaux_intercalés_dans_la_source"],[305])
        self.assertFalse(s["même_visite_autorisée"])
        self.assertFalse(r["ordre_modifié"])

    def test_no_association_from_order_alone(self):
        self.actions[1], self.actions[-1] = self.actions[-1], self.actions[1]
        r = self.report()
        self.assertTrue(all(not a["ligne_source_assignée"] for a in r["arrêts"]))
        self.assertEqual({s["objectif"] for s in r["arrêts"]},{300,303})

    def test_no_inheritance_across_another_interaction(self):
        self.actions.insert(1, "Entrez dans un souterrain.")
        self.assertEqual(self.report()["arrêts"], [])

    def test_no_same_xy_other_named_room_or_ambiguous_directions(self):
        for line in ("[-8,2] · Retournez à l’école.", "[-8,2] · Retournez à l’atelier puis descendez.",
                     "[-8,2] · Retournez à l’atelier en [-8,3]."):
            with self.subTest(line=line):
                self.actions[-2]=line
                self.assertEqual(self.report()["arrêts"],[])

    def test_native_coordinate_or_type_does_not_match(self):
        self.n["questobjectives"][303]["coords"]["y"]=3
        self.assertEqual(self.report()["arrêts"],[])
        self.n["questobjectives"][303]["coords"]["y"]=2
        self.n["questobjectives"][303]["parameters"]["parameter0"]=12
        self.assertEqual(self.report()["arrêts"],[])

    def test_unknown_extra_repeated_dialogue_is_not_ignored(self):
        self.actions.append("Reparlez à Éloïse : Autre chose.")
        self.assertEqual(self.report()["arrêts"],[])

    def test_same_coordinates_two_witness_rooms(self):
        n = self.n["questobjectives"]
        n[302]["mapId"]=71
        self.c["objectifs_expliqués"][302]["carte"]=71
        self.assertEqual(self.report()["arrêts"],[])

    def test_tavern_not_phare_and_room_unknown(self):
        r=self.report()
        t,=r["créneaux"]
        self.assertIsNone(t["carte"])
        self.assertTrue(t["créneau_horaire_requis"])
        self.assertFalse(t["routage_automatique_autorisé"])
        x,=r["lieux_à_ne_pas_confondre"]
        self.assertEqual(x["coordonnées"],[-4,1])
        self.assertEqual(x["références_à_ne_pas_réutiliser"],[dict(objectif=306,coordonnées=[-9,2],nature="dialogue")])

    def test_time_named_venue_and_coordinate_must_match(self):
        for line in (
            "[-4,1] · Rendez-vous à la taverne des Plaines.",
            "[-4,1] · Une fois dans la tranche horaire, rendez-vous à la taverne du Centre.",
            "[-4,2] · Une fois dans la tranche horaire, rendez-vous à la taverne des Plaines.",
        ):
            with self.subTest(line=line):
                self.actions[2]=line
                r=self.report()
                self.assertEqual(r["créneaux"],[])
                self.assertEqual(r["visites_à_garder_distinctes"],[])

    def test_venue_reference_never_substitutes_for_submap(self):
        self.n["questobjectives"][305]["coords"]["y"]=2
        r = self.report()
        self.assertEqual(r["créneaux"],[])
        self.assertEqual(r["lieux_à_ne_pas_confondre"],[])

if __name__=="__main__":
    unittest.main()

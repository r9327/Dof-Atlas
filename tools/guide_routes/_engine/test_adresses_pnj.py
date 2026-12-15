from copy import deepcopy
from pathlib import Path
from runpy import run_path
import unittest
import test_dialogues_sans_carte as fixture

ROOT=Path(__file__).parent
D=run_path(str(ROOT/"recouper-adresses-pnj.py"))
P=run_path(str(ROOT/"compiler-prerequis-global.py"))["normalized_choices"]

class Adresses(unittest.TestCase):
    def setUp(self):
        f=fixture.DialogueStops()
        f.setUp()
        self.n,self.c,self.plan=f.native,f.c,f.plan

    def test_explicit_native_coordinate_refuses_wrong_witness(self):
        self.n["questobjectives"][300]["coords"]={"x":-8,"y":3}
        plain=fixture.D["compile_stops"](self.plan,self.n,self.c)
        self.assertEqual(plain["stats"]["coordonnées_natives_incompatibles"],1)
        self.assertEqual(plain["arrêts"],[])
        self.plan["etapes"][0]["actions_locales"]=["[-8,3] · Allez voir Éloïse en [-8,3]."]
        r=D["audit_addresses"](self.plan,self.n,self.c)
        x,=r["contrôles"]
        self.assertEqual(x["coordonnées"],[-8,3])
        self.assertIsNone(x["carte_déduite"])
        self.assertEqual(x["témoins_à_ne_pas_réutiliser"],[dict(carte=70,coordonnées=[-8,2],quêtes=[101,102])])

    def test_sentinel_is_unknown_not_conflict_or_map_proof(self):
        for p in (None, {}, {"x":-2147483648,"y":-2147483648},{"x":False,"y":2}):
            with self.subTest(p=p):
                self.n["questobjectives"][300]["coords"]=p
                self.assertIsNone(D["position"](self.n["questobjectives"][300]))
                self.assertTrue(D["compatible"](self.n["questobjectives"][300],(-8,2)))
                self.assertEqual(D["audit_addresses"](self.plan,self.n,self.c)["contrôles"],[])

    def test_native_coordinate_never_selects_between_same_xy_rooms(self):
        self.n["questobjectives"][300]["coords"]={"x":-8,"y":2}
        self.n["questobjectives"][302]["mapId"]=71
        self.c["objectifs_expliqués"][302]["carte"]=71
        self.assertEqual(fixture.D["compile_stops"](self.plan,self.n,self.c)["arrêts"],[])

    def test_authored_address_need_exact_actor_on_or_after_heading(self):
        self.n["questobjectives"][300]["coords"]={"x":-8,"y":3}
        lines=self.plan["etapes"][0]["actions_locales"]
        lines[:]=["[-8,3] · Allez à la taverne des Plaines.", "Parlez à Éloïse : Parler du blé."]
        r=D["audit_addresses"](self.plan,self.n,self.c)
        self.assertEqual(len(r["contrôles"]),1)
        lines.insert(1,"Entrez dans un souterrain.")
        self.assertEqual(D["audit_addresses"](self.plan,self.n,self.c)["contrôles"],[])
        lines.pop(1)
        lines[1]="Parlez à la gérante : Demander où se trouve Éloïse."
        self.assertEqual(D["audit_addresses"](self.plan,self.n,self.c)["contrôles"],[])

    def test_idempotent_and_same_quest_witness_allowed_as_veto(self):
        self.n["questobjectives"][300]["coords"]={"x":-8,"y":3}
        self.plan["etapes"][0]["actions_locales"]=["[-8,3] · Allez voir Éloïse en [-8,3]."]
        self.c["quêtes"][100]["objectifs"].append(400)
        self.c["objectifs_expliqués"][400]=deepcopy(self.c["objectifs_expliqués"][300])|{"carte":72}
        self.n["questobjectives"][400]=deepcopy(self.n["questobjectives"][300])|{"mapId":72}
        self.n["queststeps"][200]["objectiveIds"].append(400)
        before=deepcopy(self.plan)
        r=D["audit_addresses"](self.plan,self.n,self.c)
        self.assertEqual(r,D["audit_addresses"](self.plan,self.n,self.c))
        self.assertEqual(self.plan,before)
        self.assertEqual(r["contrôles"][0]["témoins_à_la_bonne_adresse"],[72])
        self.assertEqual(r["contrôles"][0]["témoins_à_ne_pas_réutiliser"][0]["carte"],70)
        self.assertIsNone(r["contrôles"][0]["carte_déduite"])

    def test_existing_relay_and_item_recoupements_veto_native_conflict(self):
        import test_relais_interieurs as relays
        relays.InteriorRelays.setUpClass()
        case=relays.InteriorRelays()
        q=1906
        r=case.geo["quêtes"][q]
        start,=r["départs"]
        old=case.n["questobjectives"][13026]
        n=case.n|{"questobjectives":case.n["questobjectives"]|
                  {13026:old|{"coords":{"x":-35,"y":-60}}}}
        self.assertIsNotNone(case.first(q))
        self.assertIsNone(relays.G["_first"](n,r,case.card(q),start["carte"],start["pnj"],case.j,witnesses=case.w))

        import test_remises_sans_carte as items
        items.MissingHandovers.setUpClass()
        case=items.MissingHandovers()
        old=case.n["questobjectives"][3720]
        n=case.n|{"questobjectives":case.n["questobjectives"]|
                  {3720:old|{"coords":{"x":-81,"y":-45}}}}
        _,report=items.P["project"](case.plan,n,case.c)
        self.assertEqual(report["stats"]["coordonnées_natives_incompatibles"],1)
        self.assertEqual([x["objectif"] for x in report["repères"]],[3727])

    def pair(self):
        self.n["quests"][101]["startCriterion"]="PL>49&Qf=102"
        self.n["quests"][100]["startCriterion"]="PL>89"
        self.plan["etapes"]=[dict(quete=q,actions_locales=[]) for q in (100,102,101)]
        stops=[dict(quête=100,objectif=300,étape=200,pnj=11,carte=70,nature="donner",objet=19,quantité=6),
               dict(quête=100,objectif=304,étape=204,pnj=11,carte=70,nature="donner",objet=19,quantité=2),
               dict(quête=101,objectif=301,étape=201,pnj=11,carte=70)]
        p,=D["pairings"](self.plan,self.n,P,stops)["regroupements_non_autorisés_dans_l_ordre_actuel"]
        return p,stops

    def test_group_not_authorized_in_guide_order(self):
        p,stops=self.pair()
        self.assertFalse(p["autorisé_dans_l_ordre_actuel"])
        self.assertEqual(p["absents_au_premier_passage_du_guide"],[102])
        self.assertEqual(p["niveau_min"],90)
        for criterion in ("PL>49&Qf=100","PL>49&(Qf=102|Qf=100)","PL>49&Qa=102"):
            self.n["quests"][101]["startCriterion"]=criterion
            self.assertEqual(D["pairings"](self.plan,self.n,P,stops)["regroupements_non_autorisés_dans_l_ordre_actuel"],[])

    def test_already_open_needs_both_exact_objectives_access_and_stock(self):
        p,_=self.pair()
        s=dict(carte=70,pnj=11,niveau=90,quêtes_terminées=[102],accès_confirmé=True,
               objectifs_proposés={100:[300],101:[301]},inventaire={19:6})
        self.assertTrue(D["ready"](p,s))
        for change in (
            dict(quêtes_terminées=[]),dict(quêtes_terminées=[101,102]),dict(carte=71),
            dict(accès_confirmé=False),dict(niveau=89),dict(inventaire={19:5}),
            dict(objectifs_proposés={100:[300],101:[302]}),
            dict(objectifs_proposés={100:[300,304],101:[301]}),
        ):
            self.assertFalse(D["ready"](p,s|change))
        self.assertTrue(D["ready"](p,s|dict(objectifs_proposés={100:[304],101:[301]},inventaire={19:2})))

if __name__=="__main__":
    unittest.main()

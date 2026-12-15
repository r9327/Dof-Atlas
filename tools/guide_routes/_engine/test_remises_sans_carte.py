"""Reconcile independent intermediate hand-overs without inventing a native map."""
from copy import deepcopy
import json
from pathlib import Path
from runpy import run_path
import unittest

ROOT=Path(__file__).parent
P=run_path(str(ROOT/"recouper-remises-sans-carte.py"))
V=run_path(str(ROOT/"verifier-detours-relais.py"))["V"]


class MissingHandovers(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        d,cls.n,_,p=V["load"](ROOT/"validation-atlas-20261210")
        j=d["journal_compilé_depuis_le_client"]
        cls.c={k:{int(i):a for i,a in j[k].items()} for k in ("quêtes","objectifs_expliqués")}
        cls.card=next(a for a in p["succes"]["etapes"] if a["quete"]==615)
        cls.plan=dict(etapes=[cls.card])
        cls.rows,cls.proof=P["project"](cls.plan,cls.n,cls.c)
        cls.blood,cls.water=cls.proof["repères"]

    def test_exact_early_items_and_instance_with_own_provenance(self):
        for f,oid,sid,count,item in ((self.blood,3720,1137,6,11201),(self.water,3727,1138,1,11202)):
            self.assertEqual((f["objectif"],f["étape"],f["quantité"],f["objet"]),(oid,sid,count,item))
            self.assertEqual(f["carte"],54534177)
            self.assertEqual(f["quêtes_témoins"],[1317,1569,1942,1945])
            self.assertIsNone(f["carte_du_journal"])
            self.assertTrue(f["accès_en_jeu_non_vérifié"])
        self.assertNotEqual(self.blood["ancre_source"],self.water["ancre_source"])
        self.assertFalse(any(f["objectif"]==3728 for f in self.proof["repères"]))

    def test_same_coordinates_in_cave_do_not_license_the_return_map(self):
        mid=54535201; oid=7196
        e=self.c["objectifs_expliqués"][oid]; old=self.n["questobjectives"][oid]
        self.assertEqual(P["pos"](self.n,mid),(-80,-45))
        n=self.n|dict(questobjectives=self.n["questobjectives"]|{oid:old|dict(mapId=mid)})
        c=self.c|dict(objectifs_expliqués=self.c["objectifs_expliqués"]|{oid:e|dict(carte=mid)})
        _,r=P["project"](self.plan,n,c)
        self.assertFalse(r["repères"])
        self.assertEqual(r["stats"]["instance_non_unique_ou_pas_de_témoins"],2)

    def test_wrong_item_amount_or_narrated_floor_is_refused(self):
        for old,new,blocked in (("6 x Echantillons","5 x Echantillons",3720),
                                ("Donner l'eau de mer isotonique","Montrer l'eau de mer isotonique",3727),
                                ("obtenue à Albert Paisse","obtenue à Albert Paisse à la cave",3727)):
            plan=dict(etapes=[self.card|{"actions_locales":[x.replace(old,new) for x in self.card["actions_locales"]]}])
            _,r=P["project"](plan,self.n,self.c)
            with self.subTest(old=old):
                self.assertNotIn(blocked,{f["objectif"] for f in r["repères"]})

    def test_declared_start_is_not_replaced_by_a_later_name(self):
        plan=dict(etapes=[self.card|{"actions_locales":[x.replace("Départ déclaré : Albert Paisse",
                                                     "Départ déclaré : Capitaine Gneux")
                                               for x in self.card["actions_locales"]]}])
        self.assertFalse(P["project"](plan,self.n,self.c)[1]["repères"])
        prepended=dict(etapes=[self.card|{"actions_locales":["Avant de partir : autre rappel",
                                                              *self.card["actions_locales"]]}])
        self.assertEqual(len(P["project"](prepended,self.n,self.c)[1]["repères"]),2)

    def test_ready_checks_quantities_and_separate_stages(self):
        f=self.blood
        s={k:f[k] for k in ("carte","pnj","objectif","étape")}|dict(accès_confirmé=True,inventaire={11201:6})
        self.assertTrue(P["ready"](f,s))
        for bad in (dict(carte=54535201),dict(pnj=1243),dict(étape=1138),
                    dict(objectif=3727),dict(inventaire={11201:5}),dict(accès_confirmé=False)):
            self.assertFalse(P["ready"](f,s|bad))

    def test_no_duplicates_and_source_order_unchanged(self):
        before=deepcopy(self.plan)
        r,_=P["project"](dict(etapes=self.rows),self.n,self.c)
        self.assertEqual(self.plan,before)
        self.assertEqual(r,self.rows)
        original=self.card["actions_locales"]
        note=[k for k,l in enumerate(r[0]["actions_locales"]) if l.startswith(P["PREFIX"])]
        self.assertEqual([r[0]["actions_locales"][k+1] for k in note],[original[6],original[21]])
        self.assertEqual([l for l in r[0]["actions_locales"] if not l.startswith(P["PREFIX"])],original)

    def test_production_reader_both_profiles_frozen(self):
        x=json.loads((ROOT/"preuves-remises-sans-carte/audit.json").read_bytes())
        self.assertTrue(x["empreintes_des_sorties_intactes"])
        self.assertEqual(x["guides_régénérés"],0)
        for k,r in x["profils"].items():
            self.assertFalse(r["cartes_différentes_au_second_passage"])
            h=r["remises_sans_carte_recoupées"]
            self.assertFalse(h["ordre_modifié"])
            self.assertFalse(h["liaison_déduite"])
            self.assertEqual(h["stats"]["sans_carte"],111 if k=="succes" else 71)
            self.assertEqual([x["objectif"] for x in h["repères"]],[3720,3727])

from copy import deepcopy
from pathlib import Path
from runpy import run_path
import json
import unittest

ROOT=Path(__file__).parent
V=run_path(str(ROOT/"verifier-detours-relais.py"))
G=V["G"]


class InteriorRelays(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        d,cls.n,cls.geo,p=V["V"]["load"](ROOT/"validation-atlas-20261210")
        cls.j={int(o):r for o,r in d["journal_compilé_depuis_le_client"]["objectifs_expliqués"].items()}
        cls.w=G["RETURN_PNJ"]["index"](cls.n,cls.geo)
        cls.cards={r["quete"]:r for r in p["succes"]["etapes"]}

    def card(self,q,change=None):
        c=self.cards[q]
        return c|{"actions_locales":change(c["actions_locales"][:])} if change else c

    def first(self,q,change=None,w=None):
        r=self.geo["quêtes"][q]
        s,=r["départs"]
        return G["_first"](self.n,r,self.card(q,change),s["carte"],s["pnj"],self.j,
                           witnesses=self.w if w is None else w)

    def test_exact_native_actor_has_six_witnesses_despite_homonym(self):
        r=self.first(1906)
        self.assertEqual((r["objectif"],r["pnj"],r["lieu"]["carte"]),(13026,2933,219152384))
        self.assertTrue(r["carte_du_journal_absente"])
        self.assertEqual(len(r["quêtes_témoins"]),6)
        self.assertIsNone(self.first(1906,w={7019:{219152384:[122,433]}}))
        self.assertIsNone(self.first(1906,w={2933:{219152384:[122,433],219152386:[434]}}))

    def test_wrong_place_optional_action_and_skipped_predecessor_fail(self):
        for old,new in (("[-36,-60]","[-35,-60]"),("Roi Beldarion","Roi de Brâkmar"),
                        ("Il faut commencer","Si tu veux commencer"),("salle du trône","hall du palais")):
            with self.subTest(old=old):
                self.assertIsNone(self.first(1906,lambda a:[s.replace(old,new) for s in a]))
        self.assertIsNone(self.first(1906,lambda a:a[:3]+["Parlez d’abord au garde."]+a[3:]))

    def test_dialogue_and_craft_allow_one_independent_actor_witness(self):
        r=self.first(1986)
        self.assertEqual((r["objectif"],r["fabrication"],r["lieu"]["carte"]),(13836,13837,192939010))
        self.assertIsNone(self.first(1986,lambda a:[s.replace("1x Fléau","2x Fléau") for s in a]))
        self.assertIsNone(self.first(1986,w={4346:{192939010:[1986]}}))
        self.assertIsNone(self.first(1986,lambda a:[s for s in a if "Craftez : 1x Fléau" not in s]))

    def test_albert_only_if_named_item_and_explicit_return_upstairs(self):
        r=self.geo["quêtes"][615]
        def f(change=None,w=None):
            return G["_terminal"](self.n,r,self.card(615,change),self.j,None,self.w if w is None else w)
        end=f()
        self.assertEqual((end["objectif"],end["pnj"],end["lieu"]["carte"]),(3728,1251,54534177))
        self.assertEqual(end["quêtes_témoins"],[1317,1945])
        self.assertTrue(end["accès_en_jeu_non_vérifié"])
        for old,new in (("rez-de-chaussée","sous-sol"),("sang de La Bête","sang de Boufmouth"),
                        ("Donner l'échantillon","Montrer l'échantillon")):
            with self.subTest(old=old):
                self.assertIsNone(f(lambda a:[s.replace(old,new) for s in a]))
        self.assertIsNone(f(w={1251:{54534177:[1945,1317],54534178:[1645]}}))

    def test_canian_return_does_not_invent_first_stop_or_inventory(self):
        q=1469
        r=self.geo["quêtes"][q]
        s,=r["départs"]
        def f(c,doc):
            return G["INDOOR"]["required_return"](self.n,r,c,s["carte"],s["pnj"],doc)
        res=f(self.card(q),self.j)
        self.assertEqual(res["carte_de_vérification"],122421248)
        self.assertEqual(res["objectif_de_vérification"],8176)
        self.assertEqual(res["objets_à_montrer"],[dict(id=i,quantité=1) for i in [14993,14994,14995]])
        self.assertTrue(res["acquisition_non_modélisée"])
        self.assertIsNone(f(self.card(q,lambda a:a[:-2]+a[-1:]),self.j))
        d=self.j | {8174:deepcopy(self.j[8174])}
        d[8174]["entités"]["usage_objet"]="donner"
        self.assertIsNone(f(self.card(q),d))

    def test_replay_three_reasons_no_false_travel_or_guide_generation(self):
        d=json.loads((ROOT/"preuves-relais-interieurs/audit.json").read_bytes())
        self.assertTrue(d["empreintes_des_sorties_intactes"])
        self.assertFalse(d["guides_régénérés"])
        self.assertFalse(any("repère_du_guide_non_recoupé" in v["lacunes"] for v in d["profils"].values()))
        by={x["quête"]:x for x in d["profils"]["succes"]["relais"]}
        self.assertEqual(by[1986]["raison"],"visites_multiples_sans_dernière_carte_attestée")
        self.assertIsNone(by[1986]["preuves_partielles"]["carte_du_rendu"])
        self.assertFalse(by[1469]["carte_éliminable"])
        self.assertFalse(by[1469]["premier_arrêt_attesté"])
        self.assertEqual(by[1906]["origines"]["premier_arrêt"],219152384)
        self.assertEqual(by[1906]["raison"],"carte_connue_hors_graphe_cardinal")
        for q in (1986,1469,1906):
            self.assertNotIn("écart_documenté",by[q])
            self.assertNotIn("minimum_de_changements_évitables",by[q])


if __name__=="__main__":
    unittest.main()

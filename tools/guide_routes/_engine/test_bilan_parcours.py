from copy import deepcopy
from pathlib import Path
from runpy import run_path
import unittest

ROOT=Path(__file__).parent
A=run_path(str(ROOT/"compiler-bilan-parcours.py"))
C=run_path(str(ROOT/"compiler-variantes-classe.py"))
V=run_path(str(ROOT/"verifier-relais-de-classe.py"))
O=run_path(str(ROOT/"ordonner-conditions.py"))
W=run_path(str(ROOT/"indexer-sorties-cartes.py"))

class ParcoursBilan(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        d,cls.n,cls.geo,cls.plans=V["load"](ROOT/"validation-atlas-20261210")
        ids=lambda rows:{int(k):v for k,v in rows.items()}
        cls.j={k:ids(d["journal_compilé_depuis_le_client"][k]) for k in ("quêtes","objectifs_expliqués")}
        cls.scope=ids(d["dofus_récompensés_par_le_client"])
        cls.ref=d["progressions_dofus_officielles"]
        cls.ref["progressions"]=ids(cls.ref["progressions"])
        cls.gaps=d["couverture_dofus_officielle_à_instruire"]
        for r in cls.gaps.values():
            r["quêtes"]=ids(r["quêtes"])
        cls.over={m:ids(r) for m,r in d["comparaison_aux_progressions_dofus_officielles"].items()}
        official=run_path(str(ROOT/"compiler-progressions-dofus.py"))
        required=run_path(str(ROOT/"extraire-recompenses-parcours.py"))["required"]
        cls.emit=official["objective_quests"](cls.n["achievementobjectives"],cls.n["quests"],
                                               ids(d["index"]["succès_réductibles_à_des_quêtes"]),required)
        _,cls.bridges=V["G"]["prepare_profiles"](cls.geo,cls.plans,V["PARSE"])
        cls.labels=C["pinned_labels"](ROOT)

    def test_exact_native_rewards_and_missing_kinds_differ(self):
        r=A["reconcile"](self.ref,self.over,self.gaps,self.scope,self.plans,self.n,self.j,self.emit)
        for proof in r.values():
            self.assertEqual(proof["récompenses_entièrement_traduites"],14)
            self.assertEqual(proof["quêtes_obligatoires_identifiées_et_présentes"],334)
            self.assertEqual(proof["écarts_de_checklist_non_expliqués"],[])
            result=proof["écarts_de_checklist_expliqués"]
            item,=result["mention_indirecte_hors_chaîne_décodée"]
            self.assertEqual((item["quête"],item["succès_parent"],item["succès_qui_récompense"]),(1712,1426,1679))
            self.assertTrue(item["conditions_non_décodées_restent_à_vérifier"])
            self.assertEqual({x["quête"] for x in result["déjà_prévu_sur_une_fiche_hôte"]},{1851})

    def test_passage_needs_a_prior_host_actual_line_and_native_restriction(self):
        p=deepcopy(self.plans["dofus"])
        self.assertIsNotNone(A["_embedded"](self.n,self.j,p,1851))
        host=next(r for r in p["etapes"] if r["quete"]==1845)
        host["actions_locales"]=[x.replace("fais « À plus","ignore « À plus") for x in host["actions_locales"]]
        self.assertIsNone(A["_embedded"](self.n,self.j,p,1851))
        host["actions_locales"]=[x.replace("ignore « À plus","fais « À plus") for x in host["actions_locales"]]
        q=self.n["quests"][1851]
        tables=self.n|{"quests":self.n["quests"]|{1851:q|{"startCriterion":"PL>29&Qf=1607"}}}
        self.assertIsNone(A["_embedded"](tables,self.j,p,1851))
        p["etapes"].remove(host)
        p["etapes"].append(host)
        self.assertIsNone(A["_embedded"](self.n,self.j,p,1851))

    def test_not_outside_chain_if_reward_has_possible_or_direct_reference(self):
        q=1712
        f=self.ref["progressions"][7]
        cmp=self.over["succes"][7]
        self.assertIsNone(A["_side_reference"](f,cmp,self.scope[7]|{"possibles":[q]},self.n,self.emit,q))
        self.assertIsNone(A["_side_reference"](f,cmp|{"directes":[q]},self.scope[7],self.n,self.emit,q))

    def test_class_choices_one_each_and_do_not_create_new_card(self):
        for p in self.bridges.values():
            isolated=deepcopy(p)
            after,changes=C["project"](p,self.n,self.j,V["PARSE"],self.labels)
            self.assertEqual(p,isolated)
            self.assertEqual(len(after["etapes"]),len(p["etapes"]))
            self.assertEqual({(q["quête"],q["pnj"]) for q in changes},{(1960,8080),(1938,8043)})
            self.assertEqual(C["project"](after,self.n,self.j,V["PARSE"],self.labels),(after,[]))
            virtual=C["structural_rows"](after)
            for klass in (21,8):
                walk=O["chronology"](virtual,klass)
                self.assertEqual((2566,"prise") in walk,klass==21)
            pool={r["quete"]:r for r in after["etapes"]}
            self.assertTrue(any("Dame du Lac [21, 64]" in x for x in pool[1938]["prealables_affichables"]))
            self.assertTrue(any("Patt patrouille" in x for x in pool[2009]["actions_locales"]))
            self.assertTrue(any("34871" not in x and "Viande suprême de Saketsu" in x
                                for x in pool[2009]["actions_locales"]))

    def test_missing_bridge_and_changed_legacy_branch_are_not_guessed(self):
        p=deepcopy(self.bridges["succes"])
        p["relais_de_classe"]["variantes"][1960][21]["relais_au_même_pnj_possible"]=False
        after,changes=C["project"](p,self.n,self.j,V["PARSE"],self.labels)
        self.assertEqual([x["quête"] for x in changes],[1938])
        self.assertNotIn((2566,"prise"),[(r["quete"],"prise") for r in C["structural_rows"](after)])
        p=deepcopy(self.bridges["succes"])
        r=next(r for r in p["etapes"] if r["quete"]==1938)
        r["conditions_a_verifier"]=[x.replace("Pm=183764992","Pm=1") for x in r["conditions_a_verifier"]]
        _,changes=C["project"](p,self.n,self.j,V["PARSE"],self.labels)
        self.assertEqual([x["quête"] for x in changes],[1960])

class HistoricalCoverage(unittest.TestCase):
    def test_graph_coverage_has_unmeasured_denominator(self):
        p=dict(etapes=[dict(quete=q) for q in (10,20,30,40,50)])
        native={10:((1,),(1,)),20:((2,),(3,)),30:((3,),(4,)),
                40:((5,),None),50:((6,),(6,))}
        trips=W["profile_trips"]({1:[dict(destination=2)]},{"succes":p},native,lambda n,q:n[q])
        r=A["walking_coverage"](p,trips["succes"])
        self.assertEqual(r["hors_mesure_cardinale"],2)
        self.assertTrue(r["distance_optimale_globale_non_démontrée"])

if __name__=="__main__":
    unittest.main()

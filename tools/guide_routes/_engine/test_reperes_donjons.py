"""Probe dungeon room evidence and replay both unchanged route profiles."""
from copy import deepcopy
import json
from pathlib import Path
from runpy import run_path
import unittest

ROOT=Path(__file__).parent
P=run_path(str(ROOT/"compiler-reperes-donjons.py"))
V=run_path(str(ROOT/"verifier-relais-de-classe.py"))
G=run_path(str(ROOT/"compiler-connaissance-parcours.py"))


class DungeonMarkers(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        data,cls.n,_,plans=V["load"](ROOT/"validation-atlas-20261210")
        j=data["journal_compilé_depuis_le_client"]
        cls.c={k:{int(i):a for i,a in j[k].items()} for k in ("quêtes","objectifs_expliqués")}
        cls.cards={c["quete"]:c for c in plans["succes"]["etapes"]}
        cls.idx=P["roles"](cls.n)
        cls.plan=dict(etapes=[cls.cards[q] for q in (1799,1819,1789,1318)])
        cls.rows,cls.proof=P["project"](cls.plan,cls.n,cls.c)
        cls.visit,=cls.proof["visites_partielles"]

    def test_exact_entrance_and_inner_locations_never_merge_on_xy(self):
        self.assertEqual(self.idx[173280513],{100:["entrée","sortie"]})
        for i in [174326272,174328320,174329344,174330368]:
            self.assertEqual(self.idx[i],{100:["intérieur"]})
            self.assertEqual([self.n["mapsinformation"][i][k] for k in ("posX","posY")],[19,-61])
        self.assertEqual(self.idx[57148161],{57:["intérieur"]})
        self.assertEqual(self.idx[57279745],{57:["intérieur"]})
        self.assertNotEqual(57148161,57279745)

    def test_factual_entrance_claim_preserved_but_not_used_for_click_route(self):
        raw=self.n["questobjectives"][11827]
        explained=self.c["objectifs_expliqués"][11827]
        r=self.idx[173280513]
        self.assertEqual(P["guarded_location"](raw,explained,r),"frontière_pas_un_arrêt_de_collecte")
        for changed in (dict(titre="Entrer dans le donjon"),dict(titre="Fouiller le dernier tas d’os"),
                        dict(carte=174326272),dict(entités=dict(libelle_natif=1))):
            self.assertIsNone(P["guarded_location"](raw,explained|changed,r))
        self.assertIsNone(P["guarded_location"](raw,explained,{100:["entrée","intérieur"]}))
        g=G["compile_all"](self.n,self.c,lambda row,k:row.get(k,()))
        a,=[t for f in g["quêtes"][1799]["phases"] for t in f["actions"] if t["objectif"]==11827]
        self.assertIsNone(a["lieu"])
        self.assertEqual(a["repère_du_journal"]["carte"],173280513)

    def test_hypogee_corridors_not_ordered_by_native_list(self):
        index=self.n["dungeons"][57]["mapIds"]
        self.assertEqual(index.index(57148161),6)
        self.assertEqual(index[0],57279745)
        n=self.n|dict(dungeons=self.n["dungeons"]|
                        {57:self.n["dungeons"][57]|dict(mapIds=index[::-1])})
        _,changed=P["project"](self.plan,n,self.c)
        self.assertEqual(self.proof,changed)
        p,=[t for t in self.proof["rappels"] if t["quête"]==1789]
        self.assertEqual(p["repère_source"],"premiere salle")
        self.assertEqual(p["carte_du_journal"],57148161)
        self.assertNotIn("salle 7",p["texte"].casefold())

    def test_same_partial_visit_needs_both_active_goals_access_and_mode(self):
        v=self.visit
        self.assertEqual(v["donjon"],100)
        self.assertEqual(v["fiche"],1799)
        self.assertEqual([x["objectifs"] for x in v["visites"]],[[11827],[11951,11952,11953]])
        self.assertEqual(v["visites"][1]["salles_source"],["salle 3","salle 4","salle du boss"])
        state=dict(donjon=100,accès_confirmé=True,objectifs_proposés={1799:11827,1819:11951})
        self.assertTrue(P["ready_same_visit"](v,state))
        self.assertTrue(P["ready_same_visit"](v,state|dict(objectifs_proposés={1799:11827,1819:11952})))
        for bad in (dict(accès_confirmé=False),dict(donjon=57),
                    dict(objectifs_proposés={1799:11827,1819:11950}),dict(objectifs_proposés={1799:11827})):
            self.assertFalse(P["ready_same_visit"](v,state|bad))

    def test_two_visits_do_not_group_with_serial_dependency_or_source_exit(self):
        for what in ["serial","sortie","event"]:
            edited=deepcopy(self.plan)
            q=next(c for c in edited["etapes"] if c["quete"]==1819)
            native=self.n
            if what=="serial":
                q["prerequis"]=[1799]
            elif what=="sortie":
                at=next(i for i,t in enumerate(q["actions_locales"]) if t.startswith("Salle 4"))
                q["actions_locales"].insert(at,"Sortez avant d’aller à la salle suivante")
            else:
                native=self.n|{"quests":self.n["quests"]|{1819:self.n["quests"][1819]|{"isEvent":1}}}
            with self.subTest(what=what):
                self.assertEqual(P["project"](edited,native,self.c)[1]["visites_partielles"],[])

    def test_routing_cards_data_preserved_and_production_frozen_replay(self):
        facts=json.loads((ROOT/"preuves-reperes-donjons/audit.json").read_bytes())
        self.assertTrue(facts["empreintes_des_sorties_intactes"])
        self.assertEqual(facts["guides_régénérés"],0)
        for k,r in facts["profils"].items():
            proof=r["repères_de_donjon"]
            self.assertFalse(proof["itineraires_modifiés"])
            self.assertFalse(proof["ordinal_de_salle_par_index"])
            self.assertEqual(proof["stats"]["rappels_posés"],3 if k=="succes" else 1)
            self.assertEqual(len(facts["arrêts_indûment_déduits_prévenus"][k]),1 if k=="succes" else 0)

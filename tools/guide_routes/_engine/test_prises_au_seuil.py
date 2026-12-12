"""Verify quest offers on the exact native cursor before leaving a stop."""
from copy import deepcopy
from pathlib import Path
from runpy import run_path
import unittest
import json

ROOT=Path(__file__).parent
G=run_path(str(ROOT/"compiler-prises-au-seuil.py"))
PARSE=run_path(str(ROOT/"compiler-prerequis-global.py"))["normalized_choices"]


class SameVisit(unittest.TestCase):
    def setUp(self):
        self.plan={"etapes":[
            dict(quete=1,nom="Parent",actions_locales=["[4, -19]", "Parlez à Lili : Faire le point", "Aller ailleurs"],
                 succes_donjons=[dict(id=13,avant=2)]),
            dict(quete=2,nom="Annexe",ordre_avant=[1],actions_locales=["Départ déclaré : Lili · [4, -19]"])]}
        launch="PL>19&((Qa=1&Qo>30)|Qf=1)"
        self.n=dict(quests={1:{"stepIds":[12]},2:{}},queststeps={12:{"questId":1,"objectiveIds":[30,31]}},
                    npcs={11:{"nom":"Lili"}},mapsinformation={42:{}},achievements={},
                    questobjectives={30:{"typeId":1,"stepId":12,"mapId":42,
                                         "parameters":{"numParams":1,"parameter0":11,"dungeonOnly":0}}})
        self.c={"quêtes":{1:{"objectifs":[30,31]}},
                "objectifs_expliqués":{30:dict(type=1,genre="dialogue",carte=42,titre="Aller voir Lili",entités={"pnj":11})}}
        self.g={"quêtes":{1:dict(journal_relié=True),2:dict(journal_relié=True,départ_unique=True,
                            départs=[dict(carte=42,pnj=11,coordonnées=[4,-19])],critère_de_prise=launch)}}
        self.w={"fenêtres":{2:[dict(parent=1,seuil=30,objectif_suivant=31,prise_même_carte=True,
                                   fin_du_parent_non_requise=True,carte_du_seuil=42,
                                   curseurs_avant_ou_au_seuil=[30],curseurs_après=[31],
                                   autres_conditions=[{"type":"niveau","critère":"PL>19"}])]}}

    def apply(self,plan=None):
        return G["project"](plan or self.plan,self.n,self.c,self.g,self.w,PARSE)

    def test_insert_after_dialogue_only_and_preserve_markers(self):
        before=deepcopy(self.plan)
        rows,p=self.apply()
        offer,=p["prises"]
        self.assertEqual(self.plan,before)
        self.assertEqual(rows[1],before["etapes"][1])
        self.assertEqual(rows[0]["actions_locales"],before["etapes"][0]["actions_locales"][:2]+
                         [offer["texte"],"Aller ailleurs"])
        self.assertEqual(rows[0]["succes_donjons"],[dict(avant=3,id=13)])
        self.assertTrue(offer["branche_après_rendu"])
        self.assertFalse(p["ordre_modifié"])
        self.assertEqual(self.apply({"etapes":rows})[0],rows)

    def test_only_exact_active_next_cursor_offer_and_level(self):
        _,p=self.apply()
        a,=p["prises"]
        state=dict(carte=42,pnj=11,accès_confirmé=True,quêtes_actives=[1],quêtes_terminées=[],
                   objectif_actif_par_quête={1:31},prises_disponibles=[2],niveau=20)
        self.assertEqual(G["ready"](a,state),[2])
        for diff in (dict(carte=43),dict(niveau=19),dict(prises_disponibles=[]),
                     dict(pnj=12),dict(quêtes_terminées=[1]),dict(objectif_actif_par_quête={1:30}),
                     dict(objectif_actif_par_quête={1:32}),dict(quêtes_actives=[1,2])):
            with self.subTest(diff=diff):
                self.assertEqual(G["ready"](a,state|diff),[])

    def test_matches_escort_but_not_unnamed_actor(self):
        self.n["questobjectives"][30].update(typeId=0,parameters=dict(numParams=0,parameter0=88,dungeonOnly=0))
        data=self.c["objectifs_expliqués"][30]
        data.update(type=0,genre="interaction",titre="Livrer le colis à Lili",entités={"libelle_natif":88})
        self.assertEqual(self.apply()[1]["prises"][0]["preuve"],"acteur_nommé_dans_l'objectif_natif")
        data["titre"]="Livrer le colis à la boulangère"
        self.assertFalse(self.apply()[1]["prises"])

    def test_reject_ambiguous_dialogue_in_same_coordinates(self):
        self.plan["etapes"][0]["actions_locales"].append("Parlez à Lili : Autre phase")
        self.assertFalse(self.apply()[1]["prises"])

    def test_reject_wrong_exact_map_even_with_identical_coordinates(self):
        self.n["questobjectives"][30]["mapId"]=99
        self.assertFalse(self.apply()[1]["prises"])

    def test_reject_opaque_hidden_guard_even_if_the_parent_matches(self):
        self.g["quêtes"][2]["critère_de_prise"]="PO=123&PL>19&((Qa=1&Qo>30)|Qf=1)"
        self.assertFalse(self.apply()[1]["prises"])

    def _inventory_guard(self):
        self.n["items"]={81:{"nom":"Dom de Pin"},82:{"nom":"Broche d’Inali"}}
        self.g["quêtes"][2]["critère_de_prise"]="PO=81&PL>19&((Qa=1&Qo>30)|Qf=1)"
        self.w["fenêtres"][2][0]["autres_conditions"].append(
            {"type":"objet_en_inventaire","critère":"PO=81","objet":81,"présence":True})

    def test_actual_inventory_presence_needed_with_offer(self):
        self._inventory_guard()
        rows,p=self.apply()
        a,=p["prises"]
        self.assertIn("« Dom de Pin » en inventaire",a["texte"])
        self.assertEqual(a["inventaire_requis"],[{"objet":81,"quantité":1}])
        a=json.loads(json.dumps(a))
        state=dict(carte=42,pnj=11,accès_confirmé=True,quêtes_actives=[1],quêtes_terminées=[],
                   objectif_actif_par_quête={1:31},prises_disponibles=[2],niveau=20)
        self.assertEqual(G["ready"](a,state|{"inventaire":{81:1}}),[2])
        for inv in ({}, {82:1}, {81:0}, {81:True}, None):
            self.assertFalse(G["ready"](a,state|{"inventaire":inv}))
        self.assertEqual(self.apply({"etapes":rows})[0],rows)

    def test_object_condition_must_match_native_id_in_every_branch(self):
        self._inventory_guard()
        row=self.g["quêtes"][2]
        row["critère_de_prise"]="PL>19&((PO=81&Qa=1&Qo>30)|Qf=1)"
        self.assertFalse(self.apply()[1]["prises"])
        row["critère_de_prise"]="PO=81&PL>19&((Qa=1&Qo>30)|Qf=1)"
        self.n["items"].pop(81)
        self.assertFalse(self.apply()[1]["prises"])

    def test_localized_coordinate_only_when_entire_native_title_is_the_action(self):
        self._inventory_guard()
        self.n["questobjectives"][30].update(typeId=0,
            parameters=dict(numParams=0,parameter0=88,dungeonOnly=0))
        act="Se rendre au temple et parler à Lili"
        d=self.c["objectifs_expliqués"][30]
        d.update(type=0,genre="interaction",titre=act,entités={"libelle_natif":88})
        self.plan["etapes"][0]["actions_locales"]=["Zone : Astrub",
            "[4, -19] · Se rendre au temple et parler à Lili", "Aller ailleurs"]
        self.assertTrue(self.apply()[1]["prises"])
        self.plan["etapes"][0]["actions_locales"][1] = "[4, -19] · Lili est mentionnée ailleurs"
        self.assertFalse(self.apply()[1]["prises"])

    def _show(self):
        self.n["items"]={82:{"nom":"Broche d’Inali"}}
        self.n["questobjectives"][30].update(typeId=2,
                   parameters=dict(numParams=3,parameter0=11,parameter1=82,parameter2=1,dungeonOnly=0))
        self.c["objectifs_expliqués"][30].update(type=2,genre="item",titre="Montrer la broche",
                           entités=dict(pnj=11,objet=82,quantite=1,nom_objet="Broche d’Inali",usage_objet="montrer"))
        self.plan["etapes"][0]["actions_locales"][1]=(
            "Une fois le donjon terminé, parlez à Lili « Ouvrir le dialogue ». "
            "Puis choisissez « Montrer la broche d’Inali et expliquer ».")

    def test_show_uses_exact_pnj_and_object_without_extra_debit(self):
        self._show()
        _,p=self.apply()
        a,=p["prises"]
        self.assertEqual(a["présentation"],dict(objet=82,quantité=1,consommé=False))
        self.assertNotIn("inventaire_requis",a)
        state=dict(carte=42,pnj=11,accès_confirmé=True,quêtes_actives=[1],quêtes_terminées=[],
                   objectif_actif_par_quête={1:31},prises_disponibles=[2],niveau=20)
        self.assertEqual(G["ready"](a,state),[2])
        self.assertEqual(G["ready"](a,state|{"niveau":19}),[])
        self.n["questobjectives"][30]["parameters"]["parameter2"]=2
        self.assertFalse(self.apply()[1]["prises"])

    def test_donation_similar_item_and_wrong_actor_are_not_show_evidence(self):
        self._show()
        lines=self.plan["etapes"][0]["actions_locales"]
        line=lines[1]
        for alter in (line.replace("Montrer","Donner"), line.replace("’Inali","’Inali cassée"),
                      line.replace("à Lili «","à Lili Junior «"), line + " Parlez à Mori « Offrir »."):
            with self.subTest(alter=alter):
                lines[1]=alter
                self.assertFalse(self.apply()[1]["prises"])
        lines[1]=line
        self.c["objectifs_expliqués"][30]["entités"]["usage_objet"]="donner"
        self.assertFalse(self.apply()[1]["prises"])

    def test_keep_existing_quest_description_without_duplicate(self):
        self._show()
        self.plan["etapes"][0]["actions_locales"].append("En terminant ce dialogue, vous lancez Annexe.")
        rows,p=self.apply()
        self.assertFalse(p["prises"])
        self.assertEqual(p["déjà_couvertes"][0]["présentation"]["objet"],82)
        self.assertEqual(rows,self.plan["etapes"])

    def _unnamed_role(self):
        r=self.n["questobjectives"][30]
        r.update(typeId=0,parameters=dict(numParams=0,parameter0=88,dungeonOnly=0))
        data=self.c["objectifs_expliqués"][30]
        data.update(type=0,genre="interaction",titre="Rencontrer le guérisseur du Bourg d’Été",
                    entités={"libelle_natif":88})
        self.n["mapsinformation"][42].update(posX=4,posY=-19,subAreaId=5)
        self.n["subareas"]={5:{"nom":"Bourg d’Été"}}
        self.n["npcs"][11]["dialogReplies"]=[{"values":[81,82]}]
        self.plan["etapes"][0]["actions_locales"]=[
            "[4, -19] · Entrez dans la maison du guérisseur",
            "Parlez à Lili : Discuter du remède préparé hier",
            "Aller ailleurs"]
        return {"82":"Discuter du remède préparé hier."}

    def _run_role(self, fr):
        p=G["index_replies"](self.n,fr)
        return G["project"](self.plan,self.n,self.c,self.g,self.w,PARSE,role_replies=p)

    def test_role_bound_by_the_exact_place_source_and_native_reply(self):
        fr=self._unnamed_role()
        before=deepcopy(self.plan)
        rows,proof=self._run_role(fr)
        n,=proof["prises"]
        self.assertEqual(n["repère_du_rôle"],
                         dict(rôle="guerisseur",réplique=81,traduction=82,sous_zone=5))
        self.assertEqual(n["preuve"],"rôle_recoupé_par_lieu_et_réplique")
        self.assertEqual(n["niveau"],20)
        self.assertEqual(rows[0]["actions_locales"][2],n["texte"])
        self.assertEqual(rows[0]["succes_donjons"][0]["avant"],3)
        self.assertEqual(before,self.plan)

    def test_role_not_inferred_from_matching_coordinates_or_cast(self):
        fr=self._unnamed_role()
        self.assertFalse(self.apply()[1]["prises"])
        self.assertFalse(self._run_role({"82":"Revenir quand vous aurez trouvé un remède."})[1]["prises"])
        self.n["npcs"][77]={"nom":"Lili","dialogReplies":[{"values":[81,82]}]}
        self.assertFalse(self._run_role(fr)[1]["prises"])
        self.n["npcs"].pop(77)
        self.n["mapsinformation"][99]=self.n["mapsinformation"][42].copy()
        self.n["questobjectives"][30]["mapId"]=99
        self.assertFalse(self._run_role(fr)[1]["prises"])

    def test_role_needs_the_local_entrance_and_native_district(self):
        fr=self._unnamed_role()
        lines=self.plan["etapes"][0]["actions_locales"]
        original=lines[0]
        for cue in ("[4, -19] · Entrez dans la maison du tavernier",
                    "[4, -19] · Entrez dans la maison",
                    "[6, -19] · Entrez dans la maison du guérisseur"):
            with self.subTest(cue=cue):
                lines[0]=cue
                self.assertFalse(self._run_role(fr)[1]["prises"])
        lines[0]=original
        self.n["subareas"][5]["nom"]="Bourg d’Hiver"
        self.assertFalse(self._run_role(fr)[1]["prises"])

    def test_role_does_not_select_an_ambiguous_second_reply(self):
        fr=self._unnamed_role()
        lines=self.plan["etapes"][0]["actions_locales"]
        lines.extend(lines[:2])
        self.assertFalse(self._run_role(fr)[1]["prises"])

    def test_scheduled_after_parent_does_not_override_real_turn_in(self):
        self.plan["etapes"][1]["prerequis"]=[1]
        self.assertFalse(self.apply()[1]["prises"])


if __name__=="__main__":
    unittest.main()

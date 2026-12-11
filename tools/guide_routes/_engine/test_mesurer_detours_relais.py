from pathlib import Path
from runpy import run_path
import unittest

ROOT=Path(__file__).parent
V=run_path(str(ROOT/"verifier-detours-relais.py"))
G=V["G"]


class WalkingProofs(unittest.TestCase):
    def setUp(self):
        self.native={"mapsinformation":{
            50:{"worldMap":1,"posX":0,"posY":0},
            51:{"worldMap":1,"posX":1,"posY":0},
            52:{"worldMap":1,"posX":0,"posY":1},
            53:{"worldMap":1,"posX":2,"posY":0},
            54:{"worldMap":2,"posX":2,"posY":0},
            55:{"worldMap":1,"posX":0,"posY":0},
        }}
        self.links={}
    def pair(self,a,b,direction):
        reverse=G["GRAPH"]["RULES"][direction][0]
        self.links.setdefault(a,[]).append(dict(destination=b,sortie=direction,monde=1,
                                                cellules=[17],cellules_réciproques=[20]))
        self.links.setdefault(b,[]).append(dict(destination=a,sortie=reverse,monde=1,
                                                cellules=[20],cellules_réciproques=[17]))
    def compare(self,a,p,b):
        return G["walking_comparator"](self.native,self.links)(a,p,b)

    def test_exact_cardinal_savings_in_controlled_graph(self):
        self.pair(50,51,"right")
        self.pair(50,52,"bottom")
        m=self.compare(50,51,52)
        self.assertEqual(m["état"],"détour_cardinal_évité_si_accès")
        self.assertEqual((m["changements_avec_prise"],m["changements_sans_prise"]),(3,1))
        self.assertEqual(m["écart_documenté"],2)
        self.assertTrue(m["accès_en_jeu_non_vérifié"])

    def test_same_walking_route_even_when_interaction_moved(self):
        self.pair(50,51,"right")
        self.pair(51,53,"right")
        m=self.compare(50,51,53)
        self.assertEqual(m["état"],"mêmes_changements_documentés")
        self.assertTrue(m["itinéraire_identique"])
        self.assertEqual(m["écart_documenté"],0)

    def test_unreciprocated_edge_is_not_a_proof(self):
        self.pair(50,51,"right")
        self.pair(51,53,"right")
        self.links[51][0]["cellules"]=[99]
        m=self.compare(50,51,53)
        self.assertEqual(m["raison"],"graphe_partiel")
        self.assertNotIn("écart_documenté",m)

    def test_equal_xy_is_not_a_link_or_same_map(self):
        self.pair(50,51,"right")
        m=self.compare(55,51,50)
        self.assertEqual(m["raison"],"graphe_partiel")

    def test_endpoint_is_mandatory_even_without_a_graph_or_other_endpoint(self):
        for other in (None,54,55):
            r=self.compare(other,51,51)
            self.assertEqual(r["état"],"carte_de_prise_toujours_nécessaire")
            self.assertFalse(r["carte_éliminable"])
            self.assertTrue(r["accès_interne_non_vérifié"])
            self.assertNotIn("changements_avec_prise",r)
            self.assertNotIn("écart_documenté",r)

    def test_does_not_confuse_required_map_id_with_equal_coordinates(self):
        self.assertEqual(self.compare(None,55,50)["état"],"non_calculable")

    def test_lower_bound_without_complete_old_walk(self):
        self.pair(50,52,"bottom")
        m=self.compare(50,51,52)
        self.assertEqual(m["état"],"détour_cardinal_évité_si_accès")
        self.assertEqual(m["raison"],"borne_cardinale_sur_graphe_partiel")
        self.assertEqual(m["minimum_de_changements_évitables"],2)
        self.assertNotIn("changements_avec_prise",m)
        self.assertNotIn("écart_documenté",m)

    def test_world_change_and_no_map_are_distinct(self):
        self.assertEqual(self.compare(50,51,54)["raison"],"transition_non_pédestre")
        self.assertEqual(self.compare(50,None,54)["raison"],"carte_ou_monde_non_localisé")


class Frozen(unittest.TestCase):
    def test_real_profiles_and_unchanged_files(self):
        a=V["audit"](ROOT/"validation-atlas-20261210")
        self.assertTrue(a["empreintes_des_sorties_intactes"])
        self.assertEqual(a["guides_régénérés"],0)
        self.assertEqual(a["profils"]["succes"]["états"],
                         {"mêmes_changements_documentés":1,"carte_de_prise_toujours_nécessaire":2,"non_calculable":9})
        self.assertEqual(a["profils"]["dofus"]["états"],{"carte_de_prise_toujours_nécessaire":2,"non_calculable":10})
        good,=(r for r in a["profils"]["succes"]["relais"] if "écart_documenté" in r)
        self.assertEqual(good["titre"],"Vu du ciel")
        self.assertEqual((good["changements_avec_prise"],good["changements_sans_prise"]),(6,6))
        self.assertTrue(good["itinéraire_identique"])
        rabbit,=(r for r in a["profils"]["dofus"]["relais"] if r["quête"]==840)
        self.assertEqual((rabbit["titre"],rabbit["raison"]),("Art gastronomique","graphe_partiel"))
        self.assertNotIn("écart_documenté",rabbit)
        for mode,expected in (("succes",1582),("dofus",2195)):
            required,=(r for r in a["profils"][mode]["relais"] if r["quête"]==expected)
            self.assertEqual(required["état"],"carte_de_prise_toujours_nécessaire")
            self.assertEqual(required["origines"]["prise"],required["origines"]["premier_arrêt"])
            self.assertNotIn("écart_documenté",required)

    def test_scripted_entrance_needs_the_explicit_request_not_just_the_actor(self):
        doc,raw,geo,plans=V["V"]["load"](ROOT/"validation-atlas-20261210")
        c={int(q):r for q,r in doc["journal_compilé_depuis_le_client"]["objectifs_expliqués"].items()}
        card=next(x for x in plans["dofus"]["etapes"] if x["quete"]==2195)
        npc=geo["quêtes"][2195]["départs"][0]["pnj"]
        self.assertEqual(G["_first"](raw,geo["quêtes"][2195],card,221511680,npc,c)["objectif"],16301)
        changed=card | {"actions_locales":[x.replace("Demander à entrer dans la forêt","Demander des renseignements")
                                           for x in card["actions_locales"]]}
        self.assertIsNone(G["_first"](raw,geo["quêtes"][2195],changed,221511680,npc,c))


if __name__=="__main__":
    unittest.main()

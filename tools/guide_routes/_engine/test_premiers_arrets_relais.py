from pathlib import Path
from runpy import run_path
import unittest

ROOT=Path(__file__).parent
V=run_path(str(ROOT/"verifier-detours-relais.py"))
G=V["G"]


class Waypoints(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        doc,cls.native,cls.geo,cls.plans=V["V"]["load"](ROOT/"validation-atlas-20261210")
        cls.decoded={int(o):r for o,r in doc["journal_compilé_depuis_le_client"]["objectifs_expliqués"].items()}

    def resolve(self,mode,q,edit=None):
        c=next(r for r in self.plans[mode]["etapes"] if r["quete"]==q)
        if edit is not None:
            c=c|{"actions_locales":edit(c["actions_locales"][:])}
        data=self.geo["quêtes"][q]
        n,=data["départs"]
        return G["_first"](self.native,data,c,n["carte"],n["pnj"],self.decoded)

    def test_exact_native_arrival_and_authored_area(self):
        for mode,q,mid in (("succes",1976,191105026),("dofus",1976,191105026),
                           ("dofus",1962,189530630),("succes",2151,205520902)):
            with self.subTest(mode=mode,q=q):
                self.assertEqual(self.resolve(mode,q)["lieu"]["carte"],mid)

    def test_different_map_with_same_landmark_is_not_substituted(self):
        self.assertIsNone(self.resolve("dofus",1976,lambda a:[s.replace("-18]","-17]") for s in a]))

    def test_first_explicit_scripted_waypoint_cannot_be_an_option(self):
        self.assertIsNone(self.resolve("dofus",1976,lambda a:[s.replace("Allez au zaap","Si tu veux, allez au zaap") for s in a]))

    def test_no_hiding_an_intervening_action(self):
        def new(a):
            p=next(i for i,s in enumerate(a) if "Allez au zaap" in s)
            a.insert(p,"Traversez le portail avant de continuer.")
            return a
        self.assertIsNone(self.resolve("dofus",1976,new))

    def test_other_district_with_same_coords_is_not_equivalent(self):
        self.assertIsNone(self.resolve("dofus",1962,lambda a:[s.replace("Forêt d'Astrub","Cimetière d'Astrub") for s in a]))

    def test_unknown_npc_at_pickup_does_not_authorize_an_alias(self):
        self.assertIsNone(self.resolve("succes",2151,lambda a:[s.replace("Parlez à Daimya :", "Parlez à un autre PNJ :") for s in a]))

    def test_final_handover_is_distinguished_from_first_arrival_at_same_npc(self):
        for q,mid in ((1655,153880325),(1978,192413706)):
            with self.subTest(q=q):
                card=next(r for r in self.plans["succes"]["etapes"] if r["quete"]==q)
                marker=G["_terminal"](self.native,self.geo["quêtes"][q],card,self.decoded)
                self.assertEqual(marker["lieu"]["carte"],mid)

    def test_wrong_item_or_wrong_return_waypoint_is_not_corroborated(self):
        q=1655
        card=next(r for r in self.plans["succes"]["etapes"] if r["quete"]==q)
        other=card | {"actions_locales":[s.replace("la poudre d'Aminite","une potion") for s in card["actions_locales"]]}
        self.assertIsNone(G["_terminal"](self.native,self.geo["quêtes"][q],other,self.decoded))
        other=card | {"actions_locales":[s.replace("-5]","-6]") for s in card["actions_locales"]]}
        self.assertIsNone(G["_terminal"](self.native,self.geo["quêtes"][q],other,self.decoded))

    def test_native_known_room_outside_walking_graph_not_missing_location(self):
        raw={"mapsinformation":{1:{"worldMap":1,"posX":0,"posY":0},2:{"worldMap":-1,"posX":0,"posY":5},
                                3:{"worldMap":1,"posX":0,"posY":1}}}
        x=G["walking_comparator"](raw,{})(1,2,3)
        self.assertEqual(x["raison"],"carte_connue_hors_graphe_cardinal")
        self.assertEqual(x["ancres_hors_graphe"],["prise"])
        self.assertNotIn("écart_documenté",x)


if __name__=="__main__":
    unittest.main()

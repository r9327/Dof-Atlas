from copy import deepcopy
import json
from pathlib import Path
from runpy import run_path
import unittest

ROOT = Path(__file__).parent
G = run_path(str(ROOT / "compiler-relais-de-classe.py"))
V = run_path(str(ROOT / "verifier-relais-de-classe.py"))


def place(mid, npc):
    return dict(carte=mid, coordonnées=[5, -19], monde=1, pnj=npc)


def action(oid, pnj, mid, kind="dialogue"):
    return dict(objectif=oid, genre=kind, lieu=place(mid, pnj), pnj=pnj)


def row(rule, offers, acts=None, **changes):
    acts = acts or [action(11, 5, 6)]
    return dict(critère_de_prise=rule, événement=False, répétable=False, départs=offers,
                départ_unique=len(offers) == 1, départs_tous_localisés=True, journal_relié=True,
                phases=[dict(actions=acts)], dernier_repère_du_journal=acts[-1]) | changes


class Guards(unittest.TestCase):
    def setUp(self):
        self.geo = {"quêtes": {
            7: row("", [place(1,1)], [action(70, 5, 100), action(71, 6, 100)]),
            8: row("PG=3&Qf=7", [place(100,5)], [action(80, 5, 100)]),
            9: row("PG=4&Qf=7", [place(100,6)], [action(90, 6, 100)]),
            10: row("(PG=3&Qf=8&Pm=100)|(PG=4&Qf=9&Pm=100)", [place(100,5), place(100,6)]),
        }}
        self.plans = {"test": {"etapes": [{"quete": 7}, {"quete": 10}]}}
        self.state = dict(classe=3, carte=100, pnj=5, accès_confirmé=True,
                          quêtes_terminées=[7], prises_disponibles=[8])
    def view(self):
        _, plans = G["prepare_profiles"](self.geo, self.plans, V["PARSE"])
        return plans["test"]["relais_de_classe"]

    def test_exact_pnj_and_both_alternatives_preserved(self):
        original = deepcopy((self.geo, self.plans))
        p = self.view()
        self.assertEqual(self.geo, original[0])
        self.assertEqual(self.plans, original[1])
        self.assertEqual(set(p["variantes"][10]), {3, 4})
        x1, x2 = (p["variantes"][10][i] for i in [3, 4])
        self.assertEqual(x1["fiche_ancre"], 1)
        self.assertEqual(x1["prise_suivante"]["pnj"], 5)
        self.assertEqual(x1["dialogue_final_du_préalable"], 70)
        self.assertEqual(x2["prise_suivante"]["pnj"], 6)
        self.assertEqual(x2["dialogue_final_du_préalable"], 71)

    def test_offer_requires_state_not_native_location_only(self):
        p = self.view()
        R = G["evaluate"]
        self.assertEqual(R(p, 10, self.state)["statut"], "quête_de_classe_proposée_ici")
        for diff in [dict(pnj=6), dict(carte=101), dict(accès_confirmé=False), dict(prises_disponibles=[])]:
            self.assertEqual(R(p, 10, self.state | diff)["statut"], "prise_de_classe_à_vérifier")
        self.assertEqual(R(p, 10, self.state | dict(quêtes_terminées=[], quêtes_actives=[8]))["statut"],
                         "continuer_la_quête_de_classe")
        self.assertEqual(R(p, 10, self.state | dict(classe=4))["prochaine_quête"], 9)
        self.assertEqual(R(p, 10, self.state | dict(quêtes_actives=[10]))["statut"], "suite_déjà_prise")
        self.assertEqual(R(p, 10, {"classe": True})["statut"], "classe_non_renseignée")

    def test_projection_is_evaluable_after_json_serialization(self):
        p = self.view()
        round_trip = json.loads(json.dumps(p))
        self.assertEqual(G["evaluate"](p, 10, self.state), G["evaluate"](round_trip, 10, self.state))

    def test_no_constraint_from_unknown_alternative(self):
        self.geo["quêtes"][10]["critère_de_prise"] += "|(Qf=9&Pm=100)"
        self.assertFalse(self.view()["variantes"])

    def test_no_first_of_two_possible_branches_same_class(self):
        self.geo["quêtes"][10]["critère_de_prise"] += "|(PG=3&Qf=7&Pm=100)"
        self.assertNotIn(3, self.view()["variantes"][10])
        self.assertIn(4, self.view()["variantes"][10])

    def test_unknown_extra_guard_never_discarded(self):
        self.geo["quêtes"][8]["critère_de_prise"] += "&PZ=1"
        self.assertNotIn(3, self.view()["variantes"][10])

    def test_uncorroborated_multioffer_not_collapsed_even_at_same_xy(self):
        self.geo["quêtes"][8]["dernier_repère_du_journal"] = action(81, 5, 999)
        self.assertNotIn(3, self.view()["variantes"][10])

    def test_target_missing_one_location_withholds_assumptions(self):
        self.geo["quêtes"][10]["départs_tous_localisés"] = False
        self.assertFalse(self.view()["variantes"])

    def test_existing_out_of_order_card_is_not_silently_deleted_or_shifted(self):
        self.plans["test"]["etapes"].insert(0, {"quete": 8})
        p = self.view()
        self.assertNotIn(3, p["variantes"][10])
        self.assertEqual(p["ordre_à_vérifier"], [dict(classe=3, quête=10, intermédiaire=8)])


class RealProfiles(unittest.TestCase):
    def test_patt_and_iop_same_map_distinct_pnj_both_frozen_profiles(self):
        a = V["audit"](ROOT / "validation-atlas-20261210")
        self.assertEqual(a["classes_natives_du_gaz"], 20)
        self.assertEqual(a["guides_régénérés"], 0)
        self.assertEqual(set(a["résultats"]), {"succes", "dofus"})
        for r in a["résultats"].values():
            self.assertEqual(r["variantes_gaz"], 20)
            self.assertEqual(r["patt"]["départ"]["pnj"], 8080)
            self.assertEqual(r["iop"]["départ"]["pnj"], 4329)


if __name__ == "__main__":
    unittest.main()

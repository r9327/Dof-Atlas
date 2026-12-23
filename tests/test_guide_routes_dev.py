"""Offline developer generator boundary tests; no game data is shipped."""
from pathlib import Path
from runpy import run_path
import tempfile
import unittest

from tools.guide_routes.__main__ import ENGINE, staging

C = run_path(str(ENGINE / "compiler-bilan-parcours.py"))
R = run_path(str(ENGINE / "compiler-variantes-classe.py"))
RUSH = run_path(str(ENGINE / "rush-rentable.py"))
OPT = run_path(str(ENGINE / "optimiser.py"))
DUNGEON = run_path(str(ENGINE / "compiler-passages-combats.py"))
CARDINAL = run_path(str(ENGINE / "optimiser-segments-cartes.py"))["optimize"]
ACTIONS = run_path(str(ENGINE / "optimiser-actions-quetes.py"))
PARSE = run_path(str(ENGINE / "compiler-prerequis-global.py"))["normalized_choices"]


class GuideRoutesDevTests(unittest.TestCase):
    def test_post_return_long_window_retains_native_guards(self):
        from copy import deepcopy

        relay = run_path(str(ENGINE / "compiler-relais-apres-rendu.py"))
        geography = run_path(str(ENGINE / "compiler-connaissance-parcours.py"))
        pnj = relay["RETURN"]["PNJ"]
        array = lambda row, key: row.get(key, ())
        native = dict(
            quests={q: dict(nom=name, stepIds=[10+q], startPosition=[dict(mapId=mid, npcId=npc)],
                            startCriterion="Qf=1&PL>=20&PZ=1" if q == 2 else "")
                    for q, name, mid, npc in ((1, "Préalable témoin", 200, 11),
                                              (2, "Suite témoin", 100, 12),
                                              (3, "Étape intercalaire", 200, 13))},
            queststeps={10+q: dict(questId=q, objectiveIds=[100+q], rewardsIds=[900+q])
                        for q in (1, 2, 3)},
            questobjectives={100+q: dict(stepId=10+q, mapId=mid, typeId=1,
                                        parameters=dict(parameter0=npc, dungeonOnly=0, numParams=1))
                             for q, mid, npc in ((1, 100, 11), (2, 100, 12), (3, 200, 13))},
            mapsinformation={100: dict(posX=0, posY=0, worldMap=1),
                             101: dict(posX=0, posY=0, worldMap=2),
                             200: dict(posX=1, posY=0, worldMap=1)},
            npcs={11: dict(nom="Gardien"), 12: dict(nom="Archiviste"), 13: dict(nom="Témoin")},
            achievements={}, items={})
        journal = {"quêtes": {q: dict(journal_relié=True, objectifs=[100+q]) for q in (1, 2, 3)},
                   "objectifs_expliqués": {100+q: dict(type=1, genre="dialogue", carte=mid,
                       titre="Parler à " + native["npcs"][npc]["nom"], entités=dict(pnj=npc))
                       for q, mid, npc in ((1, 100, 11), (2, 100, 12), (3, 200, 13))}}

        def evidence(raw, *, corrupt_return=False):
            old = deepcopy(dict(quests=raw["quests"], quest_steps=raw["queststeps"],
                                quest_objectives=raw["questobjectives"]))
            if corrupt_return:
                old["quest_objectives"][101]["mapId"] = 101
            return (geography["compile_all"](raw, journal, array),
                    pnj["witness"](raw, journal, old, array, PARSE, excluded=lambda q: False))

        def plan(mode, gap):
            return dict(profil=mode, etapes=[
                dict(quete=1, nom="Préalable témoin", actions_locales=["Parlez à Gardien [0, 0].", "Fin."],
                     succes_donjons=[dict(avant=1, succès=99)]),
                dict(quete=3, nom="Étape intercalaire", actions_locales=["Continuer [1, 0]."]),
                *(dict(quete=1000+i, nom=f"Fiche {i}", actions_locales=["Continuer."])
                  for i in range(gap-2)),
                dict(quete=2, nom="Suite témoin", prerequis=[1],
                     actions_locales=["Départ déclaré : Archiviste · [0, 0]", "Faire les objectifs."])])

        def project(p, raw=native, *, wide=True, corrupt_return=False):
            geo, witness = evidence(raw, corrupt_return=corrupt_return)
            before = deepcopy((p, raw, journal, geo, witness))
            result = relay["project"](p, raw, journal, geo, witness, PARSE,
                                      **({"width": 200} if wide else {}))
            self.assertEqual((p, raw, journal, geo, witness), before)
            return result

        for mode in ("succes", "dofus"):
            for gap in (9, 10, 187):
                with self.subTest(mode=mode, gap=gap):
                    p = plan(mode, gap)
                    default_rows, default = project(p, wide=False)
                    self.assertEqual(bool(default["relais"]), gap <= 9)
                    if gap > 9:
                        self.assertEqual(default_rows, p["etapes"])
                    rows, proof = project(p)
                    placed, = proof["relais"]
                    entry, = placed["prises"]
                    self.assertEqual((placed["source"], entry["cible"], entry["fiche"],
                                      entry["carte"], entry["pnj_de_rendu"], entry["pnj_de_prise"]),
                                     (1, 2, gap+1, 100, 11, 12))
                    self.assertEqual(rows[1:], p["etapes"][1:])
                    self.assertEqual(rows[0]["actions_locales"],
                                     [p["etapes"][0]["actions_locales"][0], placed["texte"], "Fin."])
                    self.assertEqual(rows[0]["succes_donjons"], [dict(avant=2, succès=99)])
                    replay, _ = project(p | {"etapes": rows})
                    self.assertEqual(replay, rows)
                    state = dict(accès_confirmé=True, carte=100, pnj=12, quêtes_terminées=[1],
                                 prises_disponibles=[2], niveau=20, abonné=True)
                    self.assertTrue(relay["ready"](entry, state))
                    for edit in (dict(carte=101), dict(pnj=11), dict(niveau=19), dict(abonné=False),
                                 dict(accès_confirmé=False), dict(quêtes_terminées=[]),
                                 dict(prises_disponibles=[]), dict(quêtes_actives=[2])):
                        self.assertFalse(relay["ready"](entry, state | edit), edit)

            p = plan(mode, 187)
            for name in ("late_dependency", "protected_host", "already_noted", "absent_target",
                         "other_map", "no_intervening_stop", "ambiguous_criterion", "unwitnessed_return"):
                with self.subTest(mode=mode, case=name):
                    candidate, raw = deepcopy((p, native))
                    if name == "late_dependency":
                        candidate["etapes"][-1]["prerequis"].append(3)
                    elif name == "protected_host":
                        candidate["etapes"][0]["bloc_actif"] = True
                    elif name == "already_noted":
                        candidate["etapes"][2]["actions_locales"].append("Prends « Suite témoin ».")
                    elif name == "absent_target":
                        candidate["etapes"].pop()
                    elif name == "other_map":
                        raw["quests"][2]["startPosition"][0]["mapId"] = 101
                    elif name == "no_intervening_stop":
                        raw["quests"][3]["startPosition"][0]["mapId"] = 100
                    elif name == "ambiguous_criterion":
                        raw["quests"][2]["startCriterion"] = "Qf=1|Qf=3"
                    rows, proof = project(candidate, raw, corrupt_return=name == "unwitnessed_return")
                    self.assertFalse(proof["relais"])
                    self.assertEqual(rows, candidate["etapes"])

    def test_rush_reward_chain_uses_only_level_hints_before_its_anchor(self):
        engine = run_path(str(ENGINE / "compiler-recompenses-dofus.py"))
        maps = {1: {"subAreaId": 10, "worldMap": 1},
                2: {"subAreaId": 20, "worldMap": 1}}

        def card(q, level, point, **criteria):
            return {"quete": q, "niveau_indicatif": level,
                    "depart_canon": {"map_id": point}, **criteria}

        base = [card(1, 10, 2), card(2, 60, 1), card(3, 30, 1)]
        chain = {"chaîne": [4, 5], "nom": "Récompense témoin",
                 "fiches": {4: card(4, 40, 1), 5: card(5, 60, 1, prerequis=[4])}}
        for rows, level, expected, anchor in (
                (base, 1, [1, 2, 4, 5, 3], 3),
                (base, 60, [1, 4, 5, 2, 3], 2),
                (base[:2], 1, [1, 2], None),
                ([base[0], base[1] | {"prerequis": [5]}, base[2]], 1, [1, 2, 3], None),
                ([card(1, 999, 2), base[1]], 1, [1, 2], None),
                ([card(1, None, 2), base[1]], 1, [1, 2], None)):
            with self.subTest(level=level, anchor=anchor, rows=rows):
                plan, admitted, report = engine["anchor_chains"](rows, {7: chain}, maps, level=level)
                self.assertEqual([r["quete"] for r in plan], expected)
                if anchor is None:
                    self.assertFalse(admitted)
                    self.assertIn(7, report["différées"])
                else:
                    self.assertEqual(set(admitted), {4, 5})
                    self.assertEqual(report["insérées"][0]["quête_repère"], anchor)
                    engine["check_groups"]({"etapes": plan, "blocs_de_récompense": report["insérées"]})
        self.assertEqual([r["quete"] for r in base], [1, 2, 3])

    def test_rush_reward_chain_defers_or_uses_later_slot_after_editorial_order(self):
        from copy import deepcopy

        reward = run_path(str(ENGINE / "compiler-recompenses-dofus.py"))
        display_order = run_path(str(ENGINE / "ordonner-conditions.py"))["display_order"]

        def card(q, level, map_id, parents=()):
            return dict(quete=q, niveau_indicatif=level, depart_canon={"map_id": map_id},
                        prerequis=list(parents), ordre_avant=[], conditions_a_verifier=[])

        maps = {1: dict(subAreaId=10, worldMap=1), 2: dict(subAreaId=20, worldMap=1)}
        base = [card(1484, 100, 2), card(11, 10, 1), card(1618, 120, 2)]
        chain = dict(chaîne=[21, 22], nom="Récompense témoin",
                     fiches={21: card(21, 80, 1), 22: card(22, 80, 1, (21,))})
        sources = deepcopy((base, chain))
        for later in ([], [card(31, 10, 1)]):
            with self.subTest(later=bool(later)):
                rows = [*base, *later]
                plan, added, report = reward["anchor_chains"](
                    rows, {7: chain}, maps, display_order=display_order)
                if not later:
                    self.assertEqual(plan, rows)
                    self.assertEqual(added, {})
                    self.assertIn("après l’ordre éditorial", report["différées"][7])
                else:
                    self.assertEqual(set(added), {21, 22})
                    self.assertEqual(report["insérées"][0]["quête_repère"], 31)
                    ordered = display_order(plan)
                    self.assertEqual([row["quete"] for row in ordered], [11, 1484, 1618, 21, 22, 31])
                    reward["check_groups"]({"etapes": ordered, "blocs_de_récompense": report["insérées"]})
        self.assertEqual((base, chain), sources)

    def test_rush_reward_chain_projects_native_launch_dependencies_before_placement(self):
        from copy import deepcopy
        from functools import partial

        reward = run_path(str(ENGINE / "compiler-recompenses-dofus.py"))
        criteria = run_path(str(ENGINE / "compiler-prerequis-global.py"))
        display_order = run_path(str(ENGINE / "ordonner-conditions.py"))["display_order"]
        order_launches = run_path(str(ENGINE / "generer-guides-atlas.py"))["order_launches"]
        raw = {40: {"startCriterion": "(Qa=99&PG=1)|(Qf=99&PG=2)"},
               99: {"startCriterion": ""}}
        required = run_path(str(ENGINE / "extraire-recompenses-parcours.py"))["required"]
        native = dict(quests=raw, queststeps={}, questobjectives={}, items={}, achievements={})
        knowledge = dict(tables=native, index={"succès_réductibles_à_des_quêtes": {}})
        compiled = criteria["compile_conditions"](knowledge, required)["quêtes"]
        apply_native = partial(criteria["preserve_common_launch_order"], records=compiled, baseline=raw)
        arrange = partial(order_launches, apply_native_order=apply_native, display_order=display_order)

        def card(q, level, map_id, parents=()):
            return dict(quete=q, niveau_indicatif=level, depart_canon={"map_id": map_id},
                        prerequis=list(parents), ordre_avant=[], conditions_a_verifier=[])

        maps = {1: dict(subAreaId=10, worldMap=1), 2: dict(subAreaId=20, worldMap=1)}
        base = [card(40, 100, 2), card(11, 10, 1), card(99, 10, 2)]
        chain = dict(chaîne=[21, 22], nom="Récompense témoin",
                     fiches={21: card(21, 80, 1), 22: card(22, 80, 1, (21,))})
        sources = deepcopy((base, chain))

        old_plan, _, old_report = reward["anchor_chains"](base, {7: chain}, maps, display_order=display_order)
        old_order, old_notes = arrange(old_plan, speculative=True)
        self.assertEqual([row["quete"] for row in old_order], [21, 22, 11, 99, 40])
        self.assertEqual(old_notes, {40: [99]})
        reward["check_groups"]({"etapes": old_order, "blocs_de_récompense": old_report["insérées"]})

        def project(rows):
            return arrange(rows, speculative=True)[0]

        _, rejected, report = reward["anchor_chains"](base, {7: chain}, maps, display_order=project)
        self.assertEqual(rejected, {})
        self.assertIn(7, report["différées"])
        placed, admitted, report = reward["anchor_chains"](
            [*base, card(31, 10, 1)], {7: chain}, maps, display_order=project)
        self.assertEqual((base, chain), sources)
        self.assertEqual(set(admitted), {21, 22})
        self.assertEqual(report["insérées"][0]["quête_repère"], 31)
        final, notes = arrange(placed)
        self.assertEqual(notes, {40: [99]})
        self.assertEqual([row["quete"] for row in final], [11, 99, 40, 21, 22, 31])
        reward["check_groups"]({"etapes": final, "blocs_de_récompense": report["insérées"]})

    def test_reference_scope_replays_the_same_native_dependencies_for_both_profiles(self):
        from copy import deepcopy
        import json

        raw = {1: "Qf=2&(Qf=3|Qf=5)", 2: "", 3: "Qf=2", 5: "", 6: "Qf=2"}
        native = dict(quests={q: dict(startCriterion=rule) for q, rule in raw.items()},
                      items={}, achievements={}, queststeps={}, questobjectives={})
        compiler = run_path(str(ENGINE / "compiler-prerequis-global.py"))
        required = run_path(str(ENGINE / "extraire-recompenses-parcours.py"))["required"]
        conditions = compiler["compile_conditions"](
            dict(tables=native, index={"succès_réductibles_à_des_quêtes": {}}), required)["quêtes"]
        conditions[6]["critère_natif"] = "Qf=5"
        plans = {m: {"etapes": [dict(quete=q) for q in seq]}
                 for m, seq in {"succes": [2, 1, 3, 5, 6, 9], "dofus": [1, 2, 9]}.items()}
        scope = C["reference_scope"]
        proof = scope([1, 2, 3, 5, 6, 4], plans, native, conditions)
        key = "comparaison_périmètre_de_référence"
        receipt = {"sources": {"ordre_de_référence": {"quêtes_uniques": 6}}, key: proof["stats"]}
        archived = json.loads(json.dumps({key: proof}))
        snapshot_before = deepcopy(archived)
        verify = run_path(str(ENGINE / "verifier-bilan-parcours.py"))["verify_reference_scope"]
        self.assertEqual(proof["inversions_éditoriales"], [[2, 1]])
        self.assertEqual(proof["quêtes_absentes_client"], [4])
        self.assertEqual(proof["critères_à_revoir"], [1, 6])
        self.assertEqual(proof["stats"]["liens_natifs_comparables"], 2)
        self.assertEqual(proof["stats"]["succes"]["liens_comparables"], 2)
        self.assertEqual(proof["profils"]["succes"]["liens_inversés"], [])
        self.assertEqual(proof["profils"]["dofus"],
                         dict(quêtes_du_périmètre_absentes=[3, 5, 6], liens_inversés=[[2, 1]], prérequis_absents=[]))
        missing = scope(proof["ordre_éditorial"], {"dofus": {"etapes": [dict(quete=1)]}}, native, conditions)
        self.assertEqual(missing["profils"]["dofus"]["prérequis_absents"], [[2, 1]])
        self.assertEqual(verify(receipt, archived, plans, native, conditions, scope), proof)
        self.assertEqual(archived, snapshot_before)
        self.assertIsNone(verify({}, {}, plans, native, conditions, scope))
        with self.assertRaises(ValueError):
            verify(receipt, {}, plans, native, conditions, scope)
        with self.assertRaises(ValueError):
            verify({}, archived, plans, native, conditions, scope)
        with self.assertRaises(ValueError):
            verify(receipt, archived, {"dofus": plans["dofus"]}, native, conditions, scope)
        with self.assertRaises(ValueError):
            scope([1, 1], plans, native, conditions)

    def test_stock_windows_require_native_region_even_with_matching_editorial_labels(self):
        stocks = run_path(str(ENGINE / "compiler-stocks-sur-trajet.py"))
        native = dict(mapsinformation={21: {"subAreaId": 10}, 22: {"subAreaId": 20}},
                      subareas={10: {"areaId": 1}, 20: {"areaId": 2}},
                      areas={1: {"nom": "Zone témoin"}})
        compiled = {"quêtes": {1: {"objectifs": [101, 102]}},
                    "objectifs_expliqués": {101: {"carte": 21}, 102: {"carte": 22}}}
        card = dict(quete=1, zone="Zone témoin", actions_locales=["[1,2] Parlez au gardien."])
        same = stocks["same_zone"]
        coords = {(1, 2)}
        self.assertFalse(same(native, compiled, card, "Zone témoin", 1, coords))
        compiled["objectifs_expliqués"][102]["carte"] = 21
        self.assertTrue(same(native, compiled, card, "Zone témoin", 1, coords))
        self.assertFalse(same(native, compiled, card, "Zone témoin", 1, {(2, 1)}))
        self.assertTrue(same(native, compiled, card | {"zone": None}, "Zone témoin", 1, coords))
        compiled["objectifs_expliqués"].clear()
        self.assertFalse(same(native, compiled, card, "Zone témoin", 1, coords))

    def test_final_progression_audit_distinguishes_levels_dependencies_and_dungeons(self):
        from copy import deepcopy
        import json

        plan=dict(niveau_depart=1,etapes=[
            dict(quete=1,niveau_indicatif=10,niveau_requis=1),
            dict(quete=2,niveau_indicatif=40,niveau_requis=30),
            dict(quete=3,niveau_indicatif=5,prerequis=[2]),
            dict(quete=4,niveau_indicatif=None),
            dict(quete=5,niveau_indicatif=70,niveau_requis=60)],
            blocs_actions_ordonnes=[dict(premiere_fiche=2,quêtes=[2,3],niveau_minimum_du_scénario=35)])
        def rule(raw,*terms,alternatives=()):
            return dict(critère_natif=raw,conditions_expliquées=[
                dict(type="niveau",comparaison=op,valeur=n) for op,n in terms],
                alternatives_non_tranchées=list(alternatives),conditions_non_interprétées=[])
        conditions={1:rule("PL>9",(">",9)),2:rule("PL>=30",(">=",30)),
                    3:rule("PL<20",("<",20)),4:rule("PL>=50|PG=1",alternatives=["PL>=50|PG=1"])}
        native=dict(quests={**{q:dict(startCriterion=r["critère_natif"]) for q,r in conditions.items()},
                            5:dict(startCriterion="PL>=60")},
                    dungeons={7:dict(minLevel=50,mapIds=[100]),8:dict(minLevel=None,mapIds=[200])},
                    questobjectives={11:dict(mapId=100),12:dict(mapId=100),
                                     13:dict(mapId=101),14:dict(mapId=200)})
        def marker(q,oid,mid,roles):
            return dict(quête=q,objectif=oid,carte_du_journal=mid,rôles_par_donjon=roles)
        reports={"repères_de_donjon":{"repères":[
            marker(3,11,100,{7:["intérieur"]}),marker(3,12,100,{7:["intérieur"]}),
            marker(3,13,101,{7:["entrée"]}),marker(5,14,200,{8:["intérieur"]})]},
            "briefings_de_combat":{"passages":[
                dict(fiche=1,lieu=[7,100,42],objectifs_de_combat=[dict(quête=1),dict(quête=5)]),
                dict(fiche=2,lieu=[8,200,43],objectifs_de_combat=[dict(quête=2),dict(quête=3)])]}}
        original=deepcopy((plan,native,conditions,reports))
        result=C["progression_audit"](plan,native,conditions,reports)
        self.assertEqual(result["seuils_de_lancement"],[
            dict(fiche=1,quête=1,niveau_requis=10),dict(fiche=2,quête=2,niveau_requis=30),
            dict(fiche=5,quête=5,niveau_requis=60)])
        self.assertEqual(result["reculs_de_palier"],[
            dict(fiche=3,quête=3,niveau=5,précédente=2,niveau_précédent=40,prérequis_supérieurs=[2])])
        self.assertEqual([r["quête"] for r in result["seuils_à_relire"]],[1,3])
        self.assertEqual(result["conditions_natives_non_recoupées"],[5])
        self.assertEqual(result["alternatives_de_niveau"],[4])
        self.assertEqual(result["niveaux_indicatifs_inconnus"],[4])
        self.assertEqual(result["visites_de_donjon"],[dict(fiche=3,quête=3,donjon=7,
            objectifs=[11,12],niveau_donjon=50,niveau_minimum_documenté=50,niveau_indicatif=5)])
        self.assertEqual(result["objectifs_de_donjon_non_recoupés"],[
            dict(quête=3,objectif=13),dict(quête=5,objectif=14)])
        self.assertEqual(result["passages_partagés"],[dict(fiche=1,quête=1,donjon=7,quêtes=[1,5],
            niveau_minimum_documenté=60,niveau_indicatif=10,conditionnel=True)])
        self.assertEqual(result["passages_partagés_non_recoupés"],[dict(quête=2,donjon=8,quêtes=[2,3])])
        self.assertEqual(result["blocs_conditionnels"][0]["niveau_minimum_documenté"],35)
        self.assertEqual(result["stats"]["donjons_au_dessus_du_niveau_indicatif"],1)
        self.assertEqual(result["stats"]["partages_au_dessus_du_niveau_indicatif"],1)
        self.assertTrue(result["stats"]["niveau_en_jeu_non_démontré"])
        self.assertEqual(result,C["progression_audit"](plan,native,conditions,json.loads(json.dumps(reports))))
        self.assertEqual((plan,native,conditions,reports),original)

    def test_progression_audit_uses_actual_native_compiler_without_flattening_choices(self):
        required=run_path(str(ENGINE/"extraire-recompenses-parcours.py"))["required"]
        compile_conditions=run_path(str(ENGINE/"compiler-prerequis-global.py"))["compile_conditions"]
        raw={1:"PL>=20&PG=1",2:"PL>=50|PG=2",3:"PL>29",4:"PL=25",
             5:"(PL>=35&PG=1)|(PL>=35&PG=2)"}
        native=dict(quests={q:dict(startCriterion=expr) for q,expr in raw.items()},
                    queststeps={},questobjectives={},items={},achievements={})
        knowledge=dict(tables=native,index={"succès_réductibles_à_des_quêtes":{}})
        records=compile_conditions(knowledge,required)["quêtes"]
        self.assertEqual([r["valeur"] for r in records[5]["conditions_expliquées"]
                          if r["type"]=="niveau"],[35])
        self.assertFalse(any(c["type"]=="niveau" for c in records[2]["conditions_expliquées"]))
        rows=[dict(quete=q,niveau_indicatif=lvl,niveau_requis=req)
              for q,lvl,req in ((1,20,20),(2,10,None),(3,30,25),(4,25,25),(5,35,35))]
        for mode in ("succes","dofus"):
            with self.subTest(profile=mode):
                result=C["progression_audit"](dict(profil=mode,niveau_depart=1,etapes=rows),
                                              native,records,{})
                self.assertEqual(result["seuils_de_lancement"],[
                    dict(fiche=1,quête=1,niveau_requis=20),
                    dict(fiche=3,quête=3,niveau_requis=30),
                    dict(fiche=5,quête=5,niveau_requis=35)])
                self.assertIn(2,result["alternatives_de_niveau"])
                self.assertEqual([r["quête"] for r in result["seuils_à_relire"]],[3,4])
                self.assertEqual(result["seuils_à_relire"][1]["maximum_natif"],25)
                self.assertEqual(result["conditions_natives_non_recoupées"],[])

    def test_incompatible_native_level_bounds_do_not_raise_later_thresholds(self):
        required=run_path(str(ENGINE/"extraire-recompenses-parcours.py"))["required"]
        compile_conditions=run_path(str(ENGINE/"compiler-prerequis-global.py"))["compile_conditions"]
        raw={1:"PL<=19",2:"PL>200",3:"PL>=20",4:"PL=15",
             5:"PL>=40&PL<40",6:"PL>=30",7:"BT=1"}
        native=dict(quests={q:dict(startCriterion=expr) for q,expr in raw.items()},
                    queststeps={},questobjectives={},items={},achievements={})
        conditions=compile_conditions(dict(tables=native,index={
            "succès_réductibles_à_des_quêtes":{}}),required)["quêtes"]
        rows=[dict(quete=q,niveau_requis=level,niveau_indicatif=level)
              for q,level in ((1,30),(2,None),(3,20),(4,15),(5,40),(6,30),(7,False))]
        for mode in ("succes","dofus"):
            plan=dict(profil=mode,niveau_depart=1,etapes=rows)
            result=C["progression_audit"](plan,native,conditions,{})
            self.assertEqual([x["quête"] for x in result["seuils_à_relire"]],[1,2,4,5,7])
            self.assertEqual(result["seuils_de_lancement"],[
                dict(fiche=3,quête=3,niveau_requis=20),dict(fiche=6,quête=6,niveau_requis=30)])
            self.assertTrue(result["stats"]["niveau_en_jeu_non_démontré"])

    def test_bookkeeping_does_not_count_unknown_transfers_as_zero(self):
        from copy import deepcopy

        paths = run_path(str(ENGINE / "indexer-sorties-cartes.py"))
        plans = {mode: {"etapes": [{"quete": q} for q in (10, 20, 30, 40, 50)]}
                 for mode in ("succes", "dofus")}
        native = {10: ((1,), (1,)), 20: ((2,), (3,)), 30: ((3,), (4,)),
                  40: ((5,), None), 50: ((6,), (6,))}
        trips = paths["profile_trips"]({1: [{"destination": 2}]}, plans, native,
                                      lambda n, q: n[q])
        for mode, plan in plans.items():
            stats = trips[mode]
            before = deepcopy((plan, stats))
            self.assertEqual(C["walking_coverage"](plan, stats), dict(
                entre_fiches=4, carte_de_départ_du_suivant_identique_au_rendu=1,
                liaisons_cardinales_candidates=1, hors_mesure_cardinale=2,
                distance_optimale_globale_non_démontrée=True))
            field = "transferts_candidats_dans_le_sous_graphe"
            leg, = stats[field]
            for change in (
                {field: [leg, deepcopy(leg)]},
                {field: [leg | {"quête_suivante": 30}]},
                {field: [leg | {"quête_précédente": 20, "quête_suivante": 10}]},
                {field: [leg | {"quête_précédente": True}]},
                {field: [{"cartes": [1, 2]}]},
                {"même_carte": -1}, {"même_carte": True}, {"même_carte": 1.0},
                {"même_carte": 4}, {"transferts_total": 4.0}, {"transferts_total": 5},
                {field: {"duplicate": leg}},
            ):
                with self.subTest(mode=mode, change=change), self.assertRaises(ValueError):
                    C["walking_coverage"](plan, stats | change)
            self.assertEqual((plan, stats), before)
        for rows in ([], [{"quete": 10}]):
            self.assertEqual(C["walking_coverage"]({"etapes": rows}, {
                "transferts_total": 0, "même_carte": 0,
                "transferts_candidats_dans_le_sous_graphe": []})["hors_mesure_cardinale"], 0)

    def test_phase_geography_replays_native_catalogue_and_both_profiles(self):
        from copy import deepcopy
        import json

        engine=run_path(str(ENGINE/"compiler-connaissance-parcours.py"))
        paths=run_path(str(ENGINE/"indexer-sorties-cartes.py"))
        verify=run_path(str(ENGINE/"verifier-bilan-parcours.py"))["verify_phase_geography"]
        native=dict(
            quests={7:dict(stepIds=[10,11],startPosition=[dict(mapId=100,npcId=5)]),
                    8:dict(stepIds=[12],startPosition=[dict(mapId=102,npcId=5)])},
            queststeps={10:dict(questId=7,objectiveIds=[21]),11:dict(questId=7,objectiveIds=[22]),
                        12:dict(questId=8,objectiveIds=[23])},
            questobjectives={o:dict(stepId=s,mapId=m,typeId=1,parameters=dict(parameter0=5))
                             for o,s,m in ((21,10,100),(22,11,102),(23,12,105))},
            mapsinformation={i:dict(posX=x,posY=0,worldMap=w)
                             for i,x,w in ((100,0,1),(102,2,1),(105,2,2),(110,1,1))},
            npcs={5:{}})
        journal={"quêtes":{7:dict(journal_relié=True,objectifs=[21,22]),
                           8:dict(journal_relié=True,objectifs=[23])},
                 "objectifs_expliqués":{o:dict(type=1,genre="dialogue",entités=dict(pnj=5))
                                        for o in (21,22,23)}}
        geo=engine["compile_all"](native,journal,lambda r,k:r.get(k,()))
        analyze=engine["create_analyzer"](native,{100:[dict(destination=110)],
                                                 110:[dict(destination=102)]},paths["paths"])
        plans={m:dict(etapes=[dict(quete=q) for q in order])
               for m,order in {"succes":[7,8],"dofus":[8]}.items()}
        reports={m:analyze(geo,p) for m,p in plans.items()}
        key="repères_de_parcours_par_phase"
        archive=json.loads(json.dumps({key:geo | {"profils":reports}}))
        receipt={"version_rapport":2,key:{"catalogue":deepcopy(geo["stats"]),"profils":{
            m:r["stats"] | {"relais_à_confirmer":len(r["relais_à_confirmer"])}
            for m,r in reports.items()}}}
        before=deepcopy((native,journal,plans,geo,reports,archive,receipt))
        verify(receipt,archive,geo,reports)
        verify({}, {}, geo, reports)
        self.assertEqual(reports["succes"]["stats"]["marche_candidate"],1)
        self.assertEqual(len(reports["succes"]["relais_à_confirmer"]),1)
        self.assertEqual(len(reports["dofus"]["relais_à_confirmer"]),0)
        # Detailed paths must match even when counters are unmodified.
        corrupted=deepcopy(archive)
        leg=next(x for x in corrupted[key]["profils"]["succes"]["liaisons_internes"]
                 if x["état"]=="marche_candidate")
        leg["cartes"]=[100,102]
        with self.assertRaises(ValueError):
            verify(receipt,corrupted,geo,reports)
        for mode in reports:
            a,r=deepcopy((archive,receipt))
            a[key]["profils"][mode]["stats"]["inventé"]=1
            r[key]["profils"][mode]["inventé"]=1
            with self.assertRaises(ValueError):
                verify(r,a,geo,reports)
            r=deepcopy(receipt)
            r[key]["profils"][mode]["relais_à_confirmer"]+=1
            with self.assertRaises(ValueError):
                verify(r,archive,geo,reports)
        corrupted=deepcopy(archive)
        corrupted[key]["quêtes"]["7"]["phases"][0]["carte_unique"]=102
        with self.assertRaises(ValueError):
            verify(receipt,corrupted,geo,reports)
        for a,r in (({},receipt),(archive,{"version_rapport":2}),
                    ({key:archive[key] | {"profils":{"succes":reports["succes"]}}},receipt)):
            with self.assertRaises(ValueError):
                verify(r,a,geo,reports)
        self.assertEqual((native,journal,plans,geo,reports,archive,receipt),before)

    def test_snapshot_without_cardinal_index_preserves_unknown_transfers(self):
        from copy import deepcopy

        paths = run_path(str(ENGINE / "indexer-sorties-cartes.py"))
        read_profiles = run_path(str(ENGINE / "verifier-bilan-parcours.py"))["archived_walking_profiles"]
        plans = {m: {"etapes": [{"quete": q} for q in (10, 20, 30)]}
                 for m in ("succes", "dofus")}
        native = {10: ((1,), (1,)), 20: ((2,), (3,)), 30: ((3,), (4,))}
        trips = paths["profile_trips"]({1: [{"destination": 2}]}, plans, native,
                                      lambda n, q: n[q])
        key = "déplacements_client"
        archive = {key: {"sorties": {"1": [{"destination": 2}]}, "profils": trips}}
        legacy = {key: {"profils": deepcopy(trips)}}
        current = {"version_rapport": 2, key: {"profils": {
            m: C["detail_summary"](trip, (key, "profils", m)) for m, trip in trips.items()}}}
        before = deepcopy((legacy, current, archive, plans))
        absent = read_profiles({}, {}, plans)
        self.assertEqual(absent, {})
        for mode, plan in plans.items():
            missing = C["walking_coverage"](plan, absent.get(mode))
            self.assertEqual(missing["hors_mesure_cardinale"], 2)
            self.assertEqual(missing["liaisons_cardinales_candidates"], 0)
            self.assertEqual(missing["carte_de_départ_du_suivant_identique_au_rendu"], 0)
            self.assertTrue(missing["distance_optimale_globale_non_démontrée"])
            for receipt in (legacy, current):
                stored = read_profiles(receipt, archive, plans)
                self.assertEqual(C["walking_coverage"](plan, stored[mode])["hors_mesure_cardinale"], 0)
        self.assertEqual((legacy, current, archive, plans), before)
        for receipt, catalogue in (
            (legacy, {}), ({}, archive), (current, {}), ({key: None}, archive),
            (legacy, {key: None}), (legacy, {key: {"profils": trips}}),
            ({key: {"profils": {"succes": trips["succes"]}}}, archive),
            (legacy, {key: {"sorties": {}, "profils": {"succes": trips["succes"]}}}),
            (legacy, {key: {"sorties": {}, "profils": trips | {"dofus": None}}}),
            ({key: {"profils": trips | {"succes": trips["succes"] | {"même_carte": 0}}}}, archive),
        ):
            with self.subTest(receipt=receipt, catalogue=catalogue), self.assertRaises(ValueError):
                read_profiles(receipt, catalogue, plans)

    def test_compact_receipt_keeps_complete_proofs_and_checks_references(self):
        from copy import deepcopy
        import json

        modes=("succes","dofus")
        catalogue={}
        receipt={"profils":{m:{} for m in modes}}
        for field,section in C["PROFILE_DETAILS"].items():
            catalogue[section]={}
            for mode in modes:
                detail={"stats":{"total":2},"faits":[{"id":1},{"id":2}],"ordre_modifié":False}
                catalogue[section][mode]=detail
                receipt["profils"][mode][field]=detail
        trips={m:{"transferts_total":2,"même_carte":1,
                  "transferts_candidats_dans_le_sous_graphe":[{"cartes":[1,2]}]} for m in modes}
        catalogue["déplacements_client"]={"profils":trips,"sorties":{}}
        receipt["déplacements_client"]={"profils":trips}
        before=deepcopy(catalogue)
        C["verify_compact_receipt"]({"profils":{}},None)  # historical format
        C["compact_receipt"](receipt,catalogue)
        self.assertEqual(catalogue,before)
        self.assertEqual(receipt["version_rapport"],2)
        for field,section in C["PROFILE_DETAILS"].items():
            for mode in modes:
                summary=receipt["profils"][mode][field]
                self.assertEqual(summary,{"stats":{"total":2},"comptes":{"faits":2},
                                         "ordre_modifié":False,"détails_catalogue":[section,mode]})
        self.assertEqual(receipt["déplacements_client"]["profils"]["succes"]["comptes"],
                         {"transferts_candidats_dans_le_sous_graphe":1})
        C["verify_compact_receipt"](json.loads(json.dumps(receipt)),json.loads(json.dumps(catalogue)))
        with self.assertRaises(ValueError):
            C["verify_compact_receipt"](receipt,None)
        receipt["profils"]["succes"]["propositions_communes_vérifiées"]["stats"]["total"]=3
        self.assertEqual(catalogue,before)
        with self.assertRaises(ValueError):
            C["verify_compact_receipt"](receipt,catalogue)
        with self.assertRaises(ValueError):
            C["verify_compact_receipt"]({"version_rapport":2,"profils":{}},catalogue)
        divergent={"profils":{m:{f:{} for f in C["PROFILE_DETAILS"]} for m in modes},
                   "déplacements_client":{"profils":dict(trips)}}
        unchanged=deepcopy(divergent)
        with self.assertRaises(ValueError):
            C["compact_receipt"](divergent,catalogue)
        self.assertEqual(divergent,unchanged)

    def test_snapshot_manifest_requires_complete_known_formats(self):
        check=run_path(str(ENGINE/"verifier-bilan-parcours.py"))["output_hashes"]
        historical={name:"a"*64 for name in ("catalogue-jeu.json.gz",
                    "editorial/succes.json","editorial/dofus.json",
                    "apercu/succes.json","apercu/dofus.json")}
        current=historical|{"parcours/succes.md":"b"*64,"parcours/dofus.md":"c"*64}
        with tempfile.TemporaryDirectory() as raw:
            root=Path(raw)
            self.assertEqual(check(root,{"sorties_sha256":historical}),historical)
            self.assertEqual(check(root,{"sorties_sha256":current}),current)
            self.assertEqual(check(root,{"version_rapport":2,"sorties_sha256":current}),current)
            for path in current:
                with self.subTest(missing=path),self.assertRaises(ValueError):
                    check(root,{"version_rapport":2,
                                "sorties_sha256":{n:h for n,h in current.items() if n!=path}})
            for path in ("../external.json","rapport.json","editorial/autre.json"):
                with self.subTest(unexpected=path),self.assertRaises(ValueError):
                    check(root,{"sorties_sha256":historical|{path:"a"*64}})
            for digest in ("a"*63,"G"*64,None,42):
                with self.subTest(digest=digest),self.assertRaises(ValueError):
                    check(root,{"sorties_sha256":historical|{"catalogue-jeu.json.gz":digest}})
            for invalid in ({},{"sorties_sha256":[]},{"sorties_sha256":{}},
                            {"version_rapport":3,"sorties_sha256":current},
                            {"version_rapport":2,"sorties_sha256":historical},
                            {"sorties_sha256":historical|{"parcours/succes.md":"b"*64}}):
                with self.subTest(invalid=invalid),self.assertRaises(ValueError):
                    check(root,invalid)
            (root/"parcours").mkdir()
            (root/"parcours/succes.md").write_text("ancienne lecture",encoding="utf-8")
            with self.assertRaises(ValueError):
                check(root,{"sorties_sha256":historical})

    def test_snapshot_replay_refuses_incomplete_manifest_before_native_reads(self):
        import json
        from unittest.mock import patch

        verify=run_path(str(ENGINE/"verifier-bilan-parcours.py"))["verify"]
        with tempfile.TemporaryDirectory() as raw:
            root=Path(raw)
            (root/"rapport.json").write_text(json.dumps({
                "version_rapport":2,
                "sorties_sha256":{"catalogue-jeu.json.gz":"a"*64},
            }),encoding="utf-8")
            before=(root/"rapport.json").read_bytes()
            # A malformed manifest must stop before loading the native
            # verifier, rather than failing later on an unavailable bundle.
            with patch.dict(verify.__globals__,{"run_path":lambda *a,**kw:
                            self.fail("Le manifeste invalide a lancé un rejeu")}):
                with self.assertRaisesRegex(ValueError,"Inventaire des empreintes"):
                    verify(root)
            self.assertEqual(list(root.iterdir()),[root/"rapport.json"])
            self.assertEqual((root/"rapport.json").read_bytes(),before)

    def test_publication_roundtrip_preserves_proofs_formats_and_existing_outputs(self):
        from copy import deepcopy
        from hashlib import sha256
        import gzip
        import json

        modes=("succes","dofus")
        plans={m:dict(profil=m,non_certifie=True,niveau_depart=1,couverture={},avis_reperes={},
                      etapes=[dict(quete=i,nom=f"Quête {i}",actions_locales=["Parler au PNJ"],
                                   zone=f"Zone {i}",niveau_requis=i*10,niveau_indicatif=i*20,
                                   diagnostic_interne="preuve éditoriale")])
               for i,m in enumerate(modes,1)}
        catalogue={}
        receipt={"profils":{m:{"fiches":1} for m in modes}}
        for field,section in C["PROFILE_DETAILS"].items():
            catalogue[section]={}
            for i,mode in enumerate(modes,1):
                detail={"stats":{"total":i},"faits":[{"id":j} for j in range(i)]}
                catalogue[section][mode]=detail
                receipt["profils"][mode][field]=detail
        trips={m:{"transferts_total":0,"même_carte":0,
                  "transferts_candidats_dans_le_sous_graphe":[]} for m in modes}
        catalogue["déplacements_client"]={"profils":trips,"sorties":{}}
        receipt["déplacements_client"]={"profils":trips}
        progression={m:C["progression_audit"](plan,{"quests":{}},{},{})
                     for m,plan in plans.items()}
        catalogue["bilan_progression_niveaux"]=progression
        receipt["bilan_progression_niveaux"]={m:r["stats"] for m,r in progression.items()}
        C["compact_receipt"](receipt,catalogue)
        original=deepcopy((plans,catalogue,receipt))
        with tempfile.TemporaryDirectory() as raw:
            root=Path(raw)
            sources=root/"sources"
            sources.mkdir()
            # Exercise the staged generator, exactly as the offline command does.
            with staging(sources) as engine:
                publish=run_path(str(engine/"generer-guides-atlas.py"))["publish"]
                first=root/"first"
                second=root/"second"
                publish(first,plans,deepcopy(receipt),knowledge=catalogue)
                publish(second,plans,deepcopy(receipt),knowledge=catalogue)
                def contents(folder):
                    return {p.relative_to(folder).as_posix():p.read_bytes()
                            for p in folder.rglob("*") if p.is_file()}
                files=contents(first)
                self.assertEqual(files,contents(second))
                self.assertEqual(set(files),{"rapport.json","catalogue-jeu.json.gz"}|{
                    f"{kind}/{m}.{ext}" for kind,ext in
                    (("editorial","json"),("apercu","json"),("parcours","md")) for m in modes})
                saved=json.loads(files["rapport.json"])
                manifest=run_path(str(engine/"verifier-bilan-parcours.py"))["output_hashes"]
                self.assertEqual(manifest(first,saved),saved["sorties_sha256"])
                # No useful block is a valid result, not an absent proof.
                empty_readings={m:dict(blocs_rejoués=0,blocs_sans_identités=0,
                                       actions_natives_rejouées=0) for m in modes}
                self.assertEqual(saved["lecture_actions_natives"],empty_readings)
                verifier=run_path(str(engine/"verifier-bilan-parcours.py"))
                generator=run_path(str(engine/"generer-guides-atlas.py"))
                archived={m:json.loads(files[f"editorial/{m}.json"]) for m in modes}
                self.assertEqual(verifier["verify_action_exports"](
                    first,saved,archived,None,generator["route_markdown"],
                    generator["BASE"]["reader_view"]),empty_readings)
                details=json.loads(gzip.decompress(files["catalogue-jeu.json.gz"]))
                self.assertEqual(details,catalogue)
                self.assertEqual(details["bilan_progression_niveaux"],progression)
                self.assertEqual(saved["bilan_progression_niveaux"],
                                 {m:r["stats"] for m,r in progression.items()})
                C["verify_compact_receipt"](saved,details)
                self.assertEqual(saved["sorties_sha256"],
                    {name:sha256(data).hexdigest() for name,data in files.items() if name!="rapport.json"})
                for i,m in enumerate(modes,1):
                    self.assertEqual(json.loads(files[f"editorial/{m}.json"]),plans[m])
                    view=json.loads(files[f"apercu/{m}.json"])
                    self.assertNotIn("diagnostic_interne",view["etapes"][0])
                    self.assertNotIn("niveau_indicatif",view["etapes"][0])
                    self.assertNotIn("zone",view["etapes"][0])
                    self.assertTrue(view["non_certifie"])
                    reading=files[f"parcours/{m}.md"].decode()
                    self.assertIn("Parler au PNJ",reading)
                    self.assertIn(f"Zone de référence : Zone {i}. Niveau requis : {i*10}. Niveau indicatif : {i*20}.",reading)
                    self.assertEqual(reading.count("- [ ]"),1)
                with self.assertRaises(ValueError):
                    publish(first,plans,deepcopy(receipt),knowledge=catalogue)
                self.assertEqual(contents(first),files)
                invalid=deepcopy(receipt)
                invalid["profils"]["succes"]["propositions_communes_vérifiées"]["comptes"]["faits"]=99
                refused=root/"refused"
                with self.assertRaises(ValueError):
                    publish(refused,plans,invalid,knowledge=catalogue)
                self.assertFalse(refused.exists())
                broken=deepcopy(plans)
                broken["dofus"]["etapes"]=[]
                with self.assertRaises(ValueError):
                    publish(refused,broken,deepcopy(receipt),knowledge=catalogue)
                self.assertFalse(refused.exists())
                self.assertEqual(list(sources.iterdir()),[])
        self.assertEqual((plans,catalogue,receipt),original)

    def test_specialized_sources_scanned_once_for_both_profiles(self):
        import json
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as raw:
            root=Path(raw)
            folder=root/"data/encyclopedia/guides"
            folder.mkdir(parents=True)
            for gid,quests in ((42,[1,2]),(43,[1,3]),(440,[2,3])):
                doc={"source":{"guide_id":gid,"route_role":"specialized_guide"},
                     "steps":[{"source_step_number":5,"external_dofusdb_ids":{"quest":quests}}]}
                (folder/f"ganymede_{gid}_observed_links.json").write_text(json.dumps(doc),encoding="utf-8")
            profiles={"succes":[{"quete":1},{"quete":3}],"dofus":[{"quete":2},{"quete":4}]}
            fn=OPT["refs_sur_trajet"]
            with patch.dict(fn.__globals__,{"load":unittest.mock.Mock(wraps=OPT["load"])}):
                self.assertEqual(fn(root,profiles),{"succes":2,"dofus":1})
                self.assertEqual(fn.__globals__["load"].call_count,3)
            self.assertEqual(profiles["succes"][0]["renvois_guides_sur_trajet"],
                             [{"guide_source":42,"fiche":5},{"guide_source":43,"fiche":5}])
            self.assertEqual(profiles["dofus"][0]["renvois_guides_sur_trajet"],
                             [{"guide_source":42,"fiche":5}])
            self.assertEqual(profiles["dofus"][1]["renvois_guides_sur_trajet"],[])

    def test_cardinal_index_does_not_compute_provisional_profile_trips(self):
        import json
        from hashlib import sha256
        from unittest.mock import patch

        engine=run_path(str(ENGINE/"indexer-sorties-cartes.py"))
        manifest=engine["MANIFEST"]
        with tempfile.TemporaryDirectory() as raw:
            folder=Path(raw)
            maps={i:dict(worldMap=1,posX=i,posY=0) for i in (1,2)}
            links=engine["build_links"]({1:{"right":(2,[13])},2:{"left":(1,[0])}},maps)
            payload={"manifest":manifest,"bundles":{},"cartes_examinées":2,
                     "sorties_par_données_cartes":links}
            content=json.dumps(payload).encode()
            name="passages-cartes-combinés.json"
            (folder/name).write_bytes(content)
            (folder/"SHA256SUMS").write_text(f"{sha256(content).hexdigest()}  {name}\n",encoding="utf-8")
            fn=engine["import_index"]
            with patch.dict(fn.__globals__,{"profile_trips":unittest.mock.Mock(side_effect=AssertionError)}):
                index=fn(folder,{"mapsinformation":maps},{"sha256_manifeste":manifest})
            self.assertNotIn("profils",index)
            self.assertEqual(index["transitions"],2)
            self.assertEqual(index["sorties"],links)
            # Even a new matching file hash cannot make a one-way edge valid.
            payload["sorties_par_données_cartes"]={1:links[1]}
            content=json.dumps(payload).encode()
            (folder/name).write_bytes(content)
            (folder/"SHA256SUMS").write_text(f"{sha256(content).hexdigest()}  {name}\n",encoding="utf-8")
            with self.assertRaisesRegex(ValueError,"non réciproque"):
                fn(folder,{"mapsinformation":maps},{"sha256_manifeste":manifest})

    def test_cardinal_profiles_share_walks_without_retaining_all_search_trees(self):
        from collections import Counter
        from copy import deepcopy
        from unittest.mock import patch
        from weakref import ref

        engine=run_path(str(ENGINE/"indexer-sorties-cartes.py"))
        links={1:[dict(destination=2),dict(destination=3)],2:[dict(destination=4)],
               3:[dict(destination=4)],4:[dict(destination=1)],5:[]}
        native={10:((1,1),(1,1)),20:((4,1),(4,1)),30:((4,1),(1,1)),
                40:((5,1),(1,1)),50:(None,(3,1)),60:((2,1),None),70:((2,1),(1,1))}
        orders={"succes":(10,20,30,40,50,60,70),"dofus":(40,20,10,30,70,50,60),
                "vide":(),"unique":(10,)}
        plans={m:dict(etapes=[dict(quete=q) for q in seq]) for m,seq in orders.items()}
        original=deepcopy((links,native,plans))
        field="transferts_candidats_dans_le_sous_graphe"
        expected={}
        for mode,order in orders.items():
            local,legs=0,[]
            for a,b in zip(order,order[1:]):
                frm,to=native[a][1],native[b][0]
                if not frm or not to:
                    continue
                if frm[0]==to[0]:
                    local+=1
                    continue
                path=engine["route"](links,frm[0],to[0])
                if path is not None:
                    legs.append(dict(quête_précédente=a,quête_suivante=b,cartes=path,changements=len(path)-1))
            expected[mode]=dict(transferts_total=max(0,len(order)-1),même_carte=local)
            expected[mode][field]=legs
        self.assertEqual(expected["succes"][field][0]["cartes"],[1,2,4])
        calls,walks,trees=Counter(),Counter(),[]
        original_paths=engine["paths"]

        class Tree(dict):
            pass

        def endpoints(data,q):
            calls[q]+=1
            return data[q]

        def walk(graph,start):
            self.assertLessEqual(sum(tree() is not None for tree in trees),1)
            walks[start]+=1
            found=Tree(original_paths(graph,start))
            trees.append(ref(found))
            return found

        fn=engine["profile_trips"]
        with patch.dict(fn.__globals__,{"paths":walk}):
            actual=fn(links,plans,native,endpoints)
        self.assertEqual(actual,expected)
        self.assertEqual(calls,Counter({q:1 for q in native}))
        self.assertEqual(walks,Counter({1:1,3:1,4:1}))
        self.assertTrue(all(tree() is None for tree in trees))
        self.assertEqual((links,native,plans),original)

    def test_cardinal_graph_and_native_trip_replay_refuse_inconsistent_evidence(self):
        from copy import deepcopy

        engine=run_path(str(ENGINE/"indexer-sorties-cartes.py"))
        verify=run_path(str(ENGINE/"verifier-bilan-parcours.py"))["verify_walking_legs"]
        endpoints=run_path(str(ENGINE/"extraire-reperes-quetes.py"))["extract_endpoints"]
        maps={i:dict(worldMap=1,posX=i,posY=0) for i in (1,2,3)}
        links=engine["build_links"]({
            1:{"right":(2,[13])},2:{"left":(1,[0]),"right":(3,[13])},3:{"left":(2,[0])}},maps)
        native=dict(mapsinformation=maps,npcs={1:{}},quests={
            10:dict(startPosition=[dict(mapId=1,npcId=1)],stepIds=[100]),
            20:dict(startPosition=[dict(mapId=2,npcId=1)],stepIds=[200])},
            queststeps={100:dict(questId=10,objectiveIds=[101]),200:dict(questId=20,objectiveIds=[201])},
            questobjectives={101:dict(id=101,stepId=100,typeId=1,mapId=1,parameters=dict(parameter0=1)),
                             201:dict(id=201,stepId=200,typeId=1,mapId=2,parameters=dict(parameter0=1))})
        original=deepcopy((links,native))
        engine["validate_links"](links,maps)
        engine["validate_links"]({},maps)
        for changes in (
            lambda g:g[2].pop(0),lambda g:g[1][0].update(destination=3),
            lambda g:g[1][0].update(monde=True),lambda g:g[1][0].update(cellules=[0]),
            lambda g:g[1][0].update(cellules_réciproques=[14]),
            lambda g:g[1][0].update(cellules=[13,13]),lambda g:g[1].append(g[1][0]),
            lambda g:g[1][0].update(sortie=[]),lambda g:g[1][0].update(destination=[]),
            lambda g:g[1][0].update(cellules=[True]),lambda g:g[1][0].update(cellules=[]),
            lambda g:g.update({4:[]}),
        ):
            bad=deepcopy(links)
            changes(bad)
            with self.subTest(graph=bad), self.assertRaises(ValueError):
                engine["validate_links"](bad,maps)
        for key,value in (("worldMap",2),("posX",99),("posY",1)):
            bad=deepcopy(maps)
            bad[2][key]=value
            with self.subTest(map_field=key), self.assertRaises(ValueError):
                engine["validate_links"](links,bad)
        plans={m:dict(etapes=[dict(quete=q) for q in (10,20)]) for m in ("succes","dofus")}
        trips=engine["profile_trips"](links,plans,native,endpoints)
        exits={a:{edge["destination"] for edge in edges} for a,edges in links.items()}
        field="transferts_candidats_dans_le_sous_graphe"
        for mode,trip in trips.items():
            C["walking_coverage"](plans[mode],trip)
            plan = plans[mode]
            verify(plan,trip,native,exits,endpoints)
            leg,=trip[field]
            with self.assertRaisesRegex(ValueError, "même carte"):
                verify(plan,trip | {field: [], "même_carte": 1},native,exits,endpoints)
            same_map = deepcopy(native)
            same_map["questobjectives"][101]["mapId"] = 2
            local_trip = engine["profile_trips"](links,{mode:plan},same_map,endpoints)[mode]
            self.assertEqual(local_trip["même_carte"], 1)
            verify(plan,local_trip,same_map,exits,endpoints)
            with self.assertRaisesRegex(ValueError, "même carte"):
                verify(plan,local_trip | {"même_carte": 0},same_map,exits,endpoints)
            for path,count in (([2,3],1),([3,2],1),([1,2,1,2],3),([1,3,2],2),
                               ([1,2],True),([1,2],0),([True,2],1),([],0)):
                with self.subTest(mode=mode,path=path,count=count), self.assertRaises(ValueError):
                    verify(plan,trip | {field:[leg | dict(cartes=path,changements=count)]},native,exits,endpoints)
            # Historical returns may have independent source proof not present
            # in the raw native endpoint extractor. The pickup remains mandatory.
            unknown=deepcopy(native)
            unknown["questobjectives"][101]["typeId"]=9
            verify(plan,trip,unknown,exits,endpoints)
            verify(plan,local_trip,unknown,exits,endpoints)
            unknown["quests"][20]["startPosition"]=[]
            with self.assertRaises(ValueError):
                verify(plan,trip,unknown,exits,endpoints)
            with self.assertRaisesRegex(ValueError, "même carte"):
                verify(plan,local_trip,unknown,exits,endpoints)
        self.assertEqual((links,native),original)

    def test_snapshot_replay_refuses_python_optimization_before_reading_sources(self):
        import subprocess
        import sys

        script='import sys; from pathlib import Path; from runpy import run_path; run_path(sys.argv[1])["verify"](Path("absent-snapshot"))'
        result=subprocess.run([sys.executable,"-E","-X","utf8","-O","-c",script,
                               str(ENGINE/"verifier-bilan-parcours.py")],
                              capture_output=True,text=True,encoding="utf-8",check=False)
        self.assertNotEqual(result.returncode,0)
        self.assertIn("Le bilan exige Python sans optimisation",result.stderr)

    def test_snapshot_loads_utf8_catalogue_with_locale_encoding(self):
        import gzip
        import json
        import subprocess
        import sys

        script = (
            'import sys; from pathlib import Path; from runpy import run_path; '
            'run_path(sys.argv[1])["load"](Path(sys.argv[2]))'
        )
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            (root / "rapport.json").write_text('{"sorties_sha256": {}}', encoding="utf-8")
            (root / "editorial").mkdir()
            for mode in ("succes", "dofus"):
                (root / "editorial" / f"{mode}.json").write_text("{}", encoding="utf-8")
            catalogue = {"tables": {"quests": {}, "mapsinformation": {}},
                         "journal_compilé_depuis_le_client": {"quêtes": {}, "objectifs_expliqués": {}}}
            payload = json.dumps(catalogue, ensure_ascii=False).encode("utf-8")
            (root / "catalogue-jeu.json.gz").write_bytes(gzip.compress(payload))
            result = subprocess.run(
                [sys.executable, "-E", "-X", "utf8=0", "-c", script,
                 str(ENGINE / "verifier-relais-de-classe.py"), str(root)],
                capture_output=True, check=False,
            )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_class_projection_audit_replays_legacy_and_projected_exports(self):
        from copy import deepcopy

        verify=run_path(str(ENGINE/"verifier-bilan-parcours.py"))["replay_class_projection"]
        # Synthetic native records, using checkpoint IDs only to test the audit.
        q1,q2,host,branch=1960,1938,2009,2566
        m1,m2=100,200
        older="(PG=1&Pm=10)|(PG=8&Pm=20)"
        n={"quests":{
            q1:{"nom":"Suite A","startCriterion":f"PL>49&({older}|(PG=21&Pm={m1}&Qf={branch}))",
                "startPosition":[{"mapId":m1,"npcId":8080}]},
            q2:{"nom":"Suite B","startCriterion":f"{older}|(PG=21&Pm={m2})",
                "startPosition":[{"mapId":m2,"npcId":8043}]},
            host:{"nom":"Hôte"},branch:{"nom":"Branche"}},
            "npcs":{8080:{"nom":"PNJ A"},8043:{"nom":"PNJ B"}},
            "mapsinformation":{m1:{"posX":1,"posY":2},m2:{"posX":3,"posY":4}},
            "questobjectives":{90:{"stepId":91}},"queststeps":{91:{"questId":branch}}}
        journal={"quêtes":{branch:{"journal_relié":True,"objectifs":[90],"objectifs_expliqués":1}},
                 "objectifs_expliqués":{90:{"titre":"Objectif de test","position":[1,2]}}}
        point={"carte":m1,"pnj":8080}
        plan={"etapes":[{"quete":host,"actions_locales":["Texte original"]},
                         *({"quete":q,"conditions_a_verifier":[older],"actions_locales":[]}
                           for q in (q1,q2))],
              "relais_de_classe":{"variantes":{q1:{21:{"prendre":branch,"après":host,
                   "prise_suivante":point,"départ":point,"relais_au_même_pnj_possible":True}}}}}
        args=(n,journal,PARSE,R,{21:"Bellaphone"},lambda p:p["etapes"])
        original=deepcopy(plan)
        projected,facts=verify(plan,*args)
        self.assertEqual(plan,original)
        self.assertEqual(len(facts),2)
        self.assertEqual(verify(projected,*args,recorded=facts),(projected,facts))
        self.assertEqual(verify(projected,*args,recorded=[]),(projected,facts))
        for corrupted in ("note","criterion","receipt"):
            with self.subTest(corrupted=corrupted):
                copy=deepcopy(projected)
                evidence=deepcopy(facts)
                if corrupted=="note":
                    copy["etapes"][0]["actions_locales"].pop()
                elif corrupted=="criterion":
                    copy["etapes"][1]["conditions_a_verifier"][0]=older
                else:
                    evidence[0]["pnj"]=1
                with self.assertRaises(ValueError):
                    verify(copy,*args,recorded=evidence)

    def test_class_rules_keep_the_level_and_competing_classes(self):
        x = R["split"]("PL>49&((PG=1&Pm=11)|(PG=21&Pm=31&Qf=9))", PARSE)
        self.assertEqual(x, ({1: (11,None), 21: (31,9)}, ["PL>49"], 50))
        self.assertIsNone(R["split"]("(PG=1&Pm=11)|(PG=1&Pm=31)", PARSE))
        self.assertIsNone(R["split"]("(PG=1&Pm=11)|(PG=21&Pm=31&PO=9)", PARSE))

    def test_only_approved_input_locations_are_staged(self):
        with tempfile.TemporaryDirectory() as raw:
            root=Path(raw)
            (root/"criteres-quest.json").write_text("{}",encoding="utf-8")
            (root/"verifier-bilan-parcours.py").write_text("not the shipped tool",encoding="utf-8")
            (root/"notes-privees.txt").write_text("not an input",encoding="utf-8")
            with staging(root) as temp:
                self.assertEqual((temp/"criteres-quest.json").read_text(encoding="utf-8"),"{}")
                self.assertEqual((temp/"verifier-bilan-parcours.py").read_bytes(),
                                 (ENGINE/"verifier-bilan-parcours.py").read_bytes())
                self.assertFalse((temp/"notes-privees.txt").exists())
            self.assertFalse(temp.exists())


    def test_rush_quest_rewards_require_complete_applicable_native_rows(self):
        reward = {"id": 101, "stepId": 10, "levelMin": 1, "levelMax": 20,
                  "experienceRatio": 1, "kamasRatio": 1,
                  "kamasScaleWithPlayerLevel": False}
        quest = {"id": 1, "levelMin": 10, "stepIds": [10]}
        step = {"id": 10, "questId": 1, "rewardsIds": [101]}
        f = RUSH["rewards_for_quest"]
        known = f(quest, {10: step}, {101: reward}, {10: 1000})
        self.assertIsNotNone(known)
        self.assertTrue(all(v > 0 for v in known))
        alternatives = {101: reward, 102: dict(reward, id=102, levelMin=21, levelMax=30)}
        self.assertEqual(f(quest, {10: dict(step, rewardsIds=[101, 102])},
                           alternatives, {10: 1000}), known)
        cases = [
            (dict(quest, stepIds=[10, 11]), step, {101: reward}, {10: 1000}),
            (quest, dict(step, rewardsIds=[101, 102]), {101: reward}, {10: 1000}),
            (quest, dict(step, rewardsIds=[101, 101]), {101: reward}, {10: 1000}),
            (quest, dict(step, questId=2), {101: reward}, {10: 1000}),
            (quest, step, {101: dict(reward, stepId=11)}, {10: 1000}),
            (quest, step, {101: dict(reward, levelMin=20, levelMax=30)}, {10: 1000}),
            (quest, step, {101: reward}, {}),
            (quest, step, {101: dict(reward, experienceRatio=float("nan"))}, {10: 1000}),
            (quest, step, {101: dict(reward, experienceRatio=10**1000)}, {10: 1000}),
            (quest, step, {101: dict(reward, kamasScaleWithPlayerLevel=True)}, {10: 1000}),
            (quest, dict(step, rewardsIds=[101, 102]),
             {101: reward, 102: dict(reward, id=102)}, {10: 1000}),
        ]
        for n, (q, st, rs, xp) in enumerate(cases):
            with self.subTest(case=n):
                self.assertIsNone(f(q, {10: st}, rs, xp))

    def test_rush_success_markers_require_common_reward_and_no_class_lock(self):
        reward = {"id": 101, "achievementId": 20,
                  "experienceRatio": 1, "kamasRatio": 1}
        achievement = {"id": 20, "rewardIds": [101]}
        rows = [{"quete": 1}, {"quete": 2}]
        f = RUSH["rewarded_targets"]
        def markers(rs=rows, a=achievement, rewards=None, required=None):
            return f({1, 2}, rs, {20: {1, 2} if required is None else required},
                     {20: a}, {101: reward} if rewards is None else rewards)
        self.assertEqual(markers(), {2: [(20, True, True)]})
        self.assertEqual(markers(required=set()), {})
        self.assertEqual(markers(rs=[{"quete": 1}]), {})
        for condition in ("PG=1", "PL>9&(PG=1|PG=2)", "PG != 3"):
            with self.subTest(condition=condition):
                self.assertEqual(markers(rs=[{"quete": 1, "conditions_a_verifier": [condition]},
                                             {"quete": 2}]), {})
        self.assertEqual(markers(a=dict(achievement, rewardIds=[101, 102])), {})
        self.assertEqual(markers(rewards={101: dict(reward, achievementId=21)}), {})
        self.assertEqual(markers(a=dict(achievement, rewardIds=[101, 102]),
                         rewards={101: dict(reward, kamasRatio=0),
                                  102: dict(reward, id=102, experienceRatio=0)}), {})
        self.assertEqual(markers(a=dict(achievement, rewardIds=[101, 102]),
                         rewards={101: reward, 102: dict(reward, id=102, kamasRatio=0)}),
                         {2: [(20, True, False)]})


class PassageReplayTests(unittest.TestCase):
    """Direct contracts of the final read-only passage replay, without client files."""

    @classmethod
    def setUpClass(cls):
        cls.replay = run_path(str(ENGINE / "verifier-passages-atlas-ensembles.py"))

    def fixture(self, mode="succes"):
        return dict(profil=mode, non_certifie=True, couverture={}, avis_reperes={},
                    etapes=[
                        dict(quete=q, nom=f"Quête {q}",
                             actions_locales=["Entrer", "Combattre.", "Rendre"],
                             prealables_affichables=["Accès ouvert"],
                             succes_donjons=[dict(id=100 + q, avant=1, nom="Défi",
                                                  note="Condition conservée")])
                        for q in (1, 2)
                    ])

    def test_passage_reader_checks_preserve_original_sequence_and_anchors(self):
        from copy import deepcopy

        for mode in ("succes", "dofus"):
            with self.subTest(profile=mode):
                plan = self.fixture(mode)
                original = deepcopy(plan)
                rows = deepcopy(plan["etapes"])
                first = rows[0]
                first["actions_locales"].insert(1, "Préparer le combat")
                first["actions_locales"][2] = "Combattre (pour cette quête uniquement)."
                first["succes_donjons"][0]["avant"] = 2
                before = deepcopy(rows)
                facts, changes, size = self.replay["reader_checks"](plan, rows)
                self.assertEqual(facts, [(1, "Préparer le combat")])
                self.assertEqual(changes, [(1, 1)])
                self.assertEqual(size, len(self.replay["READER"]["reader_view"](
                    {**plan, "etapes": rows})))
                self.assertEqual((plan, rows), (original, before))

                for corrupt in (
                    lambda r: r["actions_locales"].pop(0),
                    lambda r: r["actions_locales"].reverse(),
                    lambda r: r["actions_locales"].insert(1, "Préparer le combat"),
                    lambda r: r["actions_locales"].insert(1, "Entrer"),
                    lambda r: r["actions_locales"].insert(1, "x" * 1101),
                    lambda r: r["actions_locales"].__setitem__(2, "Combattre !"),
                    lambda r: r["succes_donjons"][0].update(avant=1),
                    lambda r: r["succes_donjons"].clear(),
                    lambda r: r.update(prealables_affichables=[]),
                ):
                    broken = deepcopy(rows)
                    corrupt(broken[0])
                    with self.assertRaises((AssertionError, ValueError)):
                        self.replay["reader_checks"](plan, broken)

    def test_passage_incoming_copy_removes_only_archived_annotations(self):
        from copy import deepcopy

        proposal = dict(
            quêtes=[dict(quête=q, titre=f"Quête {q}", pnj="Gardien", abonnement=False)
                    for q in (1, 2)],
            position_entrée=[1, 2], clés=[dict(quantité=1, nom="Clé test")],
            trousseau_autorisé=True, titre="Donjon test", niveau_requis=10,
            boss="Boss test",
        )
        for mode in ("succes", "dofus"):
            with self.subTest(profile=mode):
                plan = self.fixture(mode)
                archived = deepcopy(plan)
                DUNGEON["render"](archived, [proposal])
                frozen = deepcopy(archived)
                self.assertEqual([r["succes_donjons"][0]["avant"]
                                  for r in archived["etapes"]], [2, 2])
                rebuilt, count = self.replay["incoming_copy"](archived, [proposal])
                self.assertEqual((rebuilt, count), (plan, 2))
                self.assertEqual(archived, frozen)
                facts, changes, _ = self.replay["reader_checks"](plan, archived["etapes"])
                self.assertEqual(len(facts), 2)
                self.assertEqual(changes, [])
                self.assertEqual({q for q, _ in facts}, {1, 2})

                broken = deepcopy(archived)
                broken["etapes"][0]["actions_locales"][0] += " autre"
                with self.assertRaises(ValueError):
                    self.replay["incoming_copy"](broken, [proposal])
                broken = deepcopy(archived)
                broken["etapes"][0]["succes_donjons"][0]["avant"] = 0
                with self.assertRaises(AssertionError):
                    self.replay["incoming_copy"](broken, [proposal])


    def test_current_passage_replay_retains_all_alternatives_and_original_cards(self):
        from copy import deepcopy
        choose=self.replay["replay_proposals"]
        selected=[{"id":"triple"}]
        alternatives=[{"id":"pair"},{"id":"triple"}]
        stored={"plans":selected,"alternatives":alternatives}
        for mode in ("succes","dofus"):
            plan=self.fixture(mode)
            before=deepcopy((plan,stored))
            rebuilt,marks,options=choose(plan,stored,current=True)
            self.assertEqual((rebuilt,marks,options),(plan,0,alternatives))
            self.assertIsNot(rebuilt["etapes"],plan["etapes"])
            self.assertEqual((plan,stored),before)
            with self.assertRaises(ValueError):
                choose(plan,{"plans":selected},current=True)


class CardinalOrderingTests(unittest.TestCase):
    """Independent synthetic walking graph; no real client files needed."""

    def fixture(self, positions=None):
        from collections import deque, namedtuple

        place = namedtuple("Place", "map_id world x y")
        stop = namedtuple("Stop", "take turn_in")
        positions = positions or [(4, 1), (0, 9), (4, 6), (6, 8), (5, 2), (3, 4), (7, 0), (3, 9)]
        ids = list(range(1, len(positions) + 1))
        profile = {"etapes": [{"quete": q} for q in ids]}
        stops = {q: stop(place(x + 1, 1, x, 0), place(y + 1, 1, y, 0))
                 for q, (x, y) in zip(ids, positions)}
        bands = dict.fromkeys(ids, 1)
        deps = {q: set() for q in ids}
        holds = {}
        links = {m: [n for n in (m - 1, m + 1) if 1 <= n <= 10]
                 for m in range(1, 11)}

        def traverse(graph, start):
            parents = {start: None}
            pending = deque([start])
            while pending:
                current = pending.popleft()
                for target in graph.get(current, ()):
                    if target not in parents:
                        parents[target] = current
                        pending.append(target)
            return parents

        def violations(route, dependencies):
            rank = {q: i for i, q in enumerate(route)}
            return sorted((p, q) for q, parents in dependencies.items()
                          for p in parents if rank[p] >= rank[q])

        def cost(a, b):
            return abs(a.x - b.x)

        def total(plan):
            route = [r["quete"] for r in plan["etapes"]]
            return sum(cost(stops[a].turn_in, stops[b].take) for a, b in zip(route, route[1:]))

        def reindex(plan):
            plan["ordre_reindexe"] = [r["quete"] for r in plan["etapes"]]

        legacy = dict(constraints=lambda *args, **kw: (stops, bands, deps, holds, violations(ids, deps)),
                      cost=cost, violations=violations, reindex=reindex,
                      minimum_window=ACTIONS["ENGINE"]["minimum_window"])
        return profile, links, legacy, traverse, total, bands, deps, holds

    def test_multiple_sweeps_find_new_earlier_window_without_changing_original(self):
        p, graph, legacy, traverse, cost, *_ = self.fixture(
            [(9, 6), (3, 3), (2, 1), (1, 7), (2, 3), (0, 1), (9, 7), (4, 3)])
        for mode in ("succes", "dofus"):
            with self.subTest(profile=mode):
                p["profil"] = mode
                new, moves = CARDINAL(p, None, None, graph, legacy, traverse, maximum=3)
                self.assertEqual(cost(p), 23)
                self.assertEqual(cost(new), 11)
                self.assertEqual(new["ordre_reindexe"], [1, 5, 2, 3, 6, 4, 7, 8])
                self.assertEqual([r["quete"] for r in p["etapes"]], list(range(1, 9)))
                self.assertNotIn("ordre_reindexe", p)
                self.assertEqual(len(moves), 2)
                self.assertEqual([(m["changements_carte_avant"],m["changements_carte_après"])
                                  for m in moves],[(3,3),(4,3)])
                self.assertTrue(all(m["changements_carte_après"] < m["changements_carte_avant"]
                                    or (m["changements_carte_après"] == m["changements_carte_avant"]
                                        and m["nouveau_chemin_documenté"] < m["ancien_minimum_cardinal"])
                                    for m in moves))
                again, extra = CARDINAL(new, None, None, graph, legacy, traverse, maximum=3)
                self.assertEqual(again, new)
                self.assertEqual(extra, [])

    def test_cardinal_sweeps_preserve_dependencies_level_and_protected_cards(self):
        p, graph, legacy, traverse, _, bands, deps, holds = self.fixture()
        deps[5].add(3)
        bands[2] = 2
        holds[4] = "fenêtre protégée"
        new, _ = CARDINAL(p, None, None, graph, legacy, traverse, maximum=3)
        order = [r["quete"] for r in new["etapes"]]
        self.assertEqual(sorted(order), list(range(1, 9)))
        self.assertEqual((order[0], order[1], order[3], order[-1]), (1, 2, 4, 8))
        self.assertLess(order.index(3), order.index(5))

    def test_missing_cardinal_links_never_authorize_permutation(self):
        p, _, legacy, traverse, _, *_ = self.fixture()
        new, moves = CARDINAL(p, None, None, {}, legacy, traverse, maximum=3)
        self.assertEqual(new, p)
        self.assertEqual(moves, [])


    def test_both_quest_ordering_passes_prefer_fewer_map_changes_over_distance(self):
        engine=ACTIONS["ENGINE"]
        for mode in ("succes","dofus"):
            p,graph,legacy,traverse,cost,bands,deps,holds=self.fixture(
                [(0,0),(1,1),(0,3),(4,4)])
            p["profil"]=mode
            stops=legacy["constraints"]()[0]
            original=[1,2,3,4]
            target=[1,3,2,4]
            self.assertEqual(engine["order_score"](stops,original),((3,3),3))
            self.assertEqual(engine["order_score"](stops,target),((2,5),3))
            route,moves=engine["optimise"](original,stops,bands,deps,holds,window=2)
            self.assertEqual(route,target)
            self.assertEqual(len(moves),1)
            self.assertEqual((moves[0]["cout_avant"],moves[0]["cout_apres"]),(3,5))
            self.assertEqual((moves[0]["changements_carte_avant"],moves[0]["changements_carte_après"]),(3,2))
            new,changes=CARDINAL(p,None,None,graph,legacy,traverse,maximum=2)
            self.assertEqual(new["ordre_reindexe"],target)
            self.assertEqual((cost(p),cost(new)),(3,5))
            self.assertEqual((changes[0]["changements_carte_avant"],changes[0]["changements_carte_après"]),(3,2))
            self.assertEqual(engine["optimise"](target,stops,bands,deps,holds,window=2),(target,[]))
            self.assertEqual(CARDINAL(new,None,None,graph,legacy,traverse,maximum=2),(new,[]))
            deps[3].add(2)
            self.assertEqual(engine["optimise"](original,stops,bands,deps,holds,window=2),(original,[]))
            self.assertEqual(CARDINAL(p,None,None,graph,legacy,traverse,maximum=2),(p,[]))

    def test_reindex_initializes_new_and_incomplete_goals_with_the_same_contract(self):
        engine=ACTIONS["ENGINE"]
        plan=dict(etapes=[dict(quete=q,zone=z) for q,z in ((1,"A"),(2,None),(3,"B"),(4,"A"))],
                  avis_reperes={"a":dict(ancre=3,fiche=99)},
                  objectifs_guides={
                      "new":dict(quetes=[2,4]),
                      "partial":dict(quetes=[1,5],fin_du_lot_documente=4),
                      "empty":dict(quetes=[]),
                      "all":dict(quetes=[1,3,4],fin_du_lot_documente=1)},
                  couverture={"changements_zone_proxy":99})
        self.assertEqual(engine["reindex"](plan),{1:1,2:2,3:3,4:4})
        self.assertEqual([x["fin_du_lot_documente"] for x in plan["objectifs_guides"].values()],
                         [4,None,0,4])
        self.assertEqual(plan["avis_reperes"]["a"]["fiche"],3)
        self.assertEqual(plan["couverture"]["changements_zone_proxy"],OPT["route_score"](plan["etapes"]))
        plan["etapes"][2:]=reversed(plan["etapes"][2:])
        engine["reindex"](plan)
        self.assertEqual([x["fin_du_lot_documente"] for x in plan["objectifs_guides"].values()],
                         [3,None,0,4])
        self.assertEqual(plan["avis_reperes"]["a"]["fiche"],4)
        self.assertEqual(plan["couverture"]["changements_zone_proxy"],1)

    def test_real_route_constraints_preserve_both_level_bands_and_incomplete_rewards(self):
        from copy import deepcopy

        engine=ACTIONS["ENGINE"]
        ids=[90001,90002,90003,90004]
        original=ids[:]
        target=[ids[0],ids[2],ids[1],ids[3]]
        positions=[(0,0),(1,1),(0,3),(4,4)]
        native=dict(quests={},queststeps={},questobjectives={},npcs={1:{}},
                    mapsinformation={m:dict(worldMap=1,posX=m-1,posY=0)
                                     for m in range(1,6)})
        for q,(x,y) in zip(ids,positions):
            native["quests"][q]=dict(startCriterion="",levelMin=10,
                                    startPosition=[dict(mapId=x+1,npcId=1)],stepIds=[q])
            native["queststeps"][q]=dict(objectiveIds=[q])
            native["questobjectives"][q]=dict(id=q,typeId=1,mapId=y+1,
                                              parameters=dict(parameter0=1))
        plan=dict(niveau_depart=1,etapes=[
            dict(quete=q,nom=f"Q{q}",zone="Zone",niveau_indicatif=10,
                 niveau_requis=None,actions_locales=["Parler"]) for q in ids],
            avis_reperes={"a":dict(ancre=ids[1],fiche=2)},
            objectifs_guides={
                "complet":dict(quetes=ids[:2],fin_du_lot_documente=2),
                "incomplet":dict(quetes=[ids[1],99999],fin_du_lot_documente=None),
                "absent":dict(quetes=[99999],fin_du_lot_documente=None),
                "vide":dict(quetes=[],fin_du_lot_documente=0)},
            couverture={"changements_zone_proxy":0})
        _,graph,_,traverse,*_=self.fixture(positions)
        for mode in ("succes","dofus"):
            plan["profil"]=mode
            untouched=deepcopy(plan)
            for run in (lambda p,n:engine["route_plan"](p,n,{},2),
                        lambda p,n:CARDINAL(p,n,{},graph,engine,traverse,maximum=2)):
                with self.subTest(profile=mode):
                    new,_=run(plan,native)
                    self.assertEqual([r["quete"] for r in new["etapes"]],target)
                    goals=new["objectifs_guides"]
                    self.assertEqual(goals["complet"]["fin_du_lot_documente"],3)
                    self.assertIsNone(goals["incomplet"]["fin_du_lot_documente"])
                    self.assertIsNone(goals["absent"]["fin_du_lot_documente"])
                    self.assertEqual(goals["vide"]["fin_du_lot_documente"],0)
                    self.assertEqual(new["avis_reperes"]["a"]["fiche"],3)
                    self.assertEqual(plan,untouched)
                    # A type 9 objective has no independently verified
                    # return anchor in this fixture; keep it immovable.
                    n=deepcopy(native)
                    n["questobjectives"][ids[1]]["typeId"]=9
                    result,_=run(plan,n)
                    self.assertEqual([r["quete"] for r in result["etapes"]],original)
                    for card_change,native_change in (
                        ({"niveau_indicatif":20},{}),
                        ({"niveau_indicatif":None},{}),
                        ({},{"levelMin":20}),
                        ({},{"levelMin":201}),
                        ({"niveau_requis":True},{}),
                        ({},{"startCriterion":"PL>=20"}),
                        ({"conditions_a_verifier":["PL>=20"]},{}),
                        ({"conditions_a_verifier":["PZ=1"]},{}),
                    ):
                        p,n=deepcopy((plan,native))
                        p["etapes"][1].update(card_change)
                        n["quests"][ids[1]].update(native_change)
                        result,_=run(p,n)
                        self.assertEqual([r["quete"] for r in result["etapes"]],original)
                    # Positive case: the same proven floor, subscription
                    # and both level bands must still permit a real gain.
                    p,n=deepcopy((plan,native))
                    for card in p["etapes"]:
                        card.update(niveau_indicatif=20,niveau_requis=20,
                                    conditions_a_verifier=["PL>=20","PZ=1"])
                        n["quests"][card["quete"]].update(levelMin=20,startCriterion="PL>19&PZ=1")
                    _,bands,_,holds,_=engine["constraints"](p,n,{})
                    self.assertFalse(holds)
                    self.assertEqual(set(bands.values()),{(1,20,True,20,1,1)})
                    result,_=run(p,n)
                    self.assertEqual([r["quete"] for r in result["etapes"]],target)
                    # Identical levels do not authorize an inversion of an
                    # actual native completion prerequisite.
                    n["quests"][ids[2]]["startCriterion"]+=f"&Qf={ids[1]}"
                    result,_=run(p,n)
                    self.assertEqual([r["quete"] for r in result["etapes"]],original)

    def test_proxy_counts_distinct_map_ids_not_coordinates_and_freezes_unknowns(self):
        engine=ACTIONS["ENGINE"]
        Place,Stop=engine["Place"],engine["Stop"]
        a,b=Place(1,1,0,0),Place(2,1,0,0)
        stops={1:Stop(a,a),2:Stop(b,b),3:Stop(a,a),4:Stop(a,a)}
        self.assertEqual(engine["order_score"](stops,[1,2,3,4]),((2,2),3))
        stops[3]=Stop(None,a)
        self.assertEqual(engine["order_score"](stops,[1,2,3,4]),((1,1),2))
        deps={q:set() for q in stops}
        self.assertEqual(engine["best_window"]([2,3],1,4,stops,deps),[2,3])

    def test_proxy_window_matches_exhaustive_map_change_first_objective(self):
        from itertools import permutations
        from random import Random

        engine=ACTIONS["ENGINE"]
        rng=Random(458)
        for _ in range(50):
            positions=[(rng.randrange(6),rng.randrange(6)) for _ in range(8)]
            _,_,legacy,_,_,_,deps,_=self.fixture(positions)
            stops=legacy["constraints"]()[0]
            chunk=list(range(2,8))
            for q in chunk:
                deps[q]={p for p in chunk if p<q and rng.randrange(5)==0}
            def score(order):
                return engine["order_score"](stops,[1,*order,8])[0]
            valid=(p for p in permutations(chunk)
                   if all(p.index(parent)<p.index(q) for q in p for parent in deps[q]))
            optimum=min(map(score,valid))
            new=engine["best_window"](chunk,1,8,stops,deps)
            self.assertEqual(score(new),optimum)
            self.assertEqual(set(new),set(chunk))
            self.assertTrue(all(new.index(p)<new.index(q) for q in new for p in deps[q]))
            if score(chunk)==optimum:
                self.assertEqual(new,chunk)


    def test_shared_window_solver_matches_exhaustive_with_unknown_edges(self):
        from itertools import permutations
        from random import Random

        solve=ACTIONS["ENGINE"]["minimum_window"]
        rng=Random(458)
        for _ in range(50):
            left,*chunk,right=rng.sample(range(1,100),8)
            ids=[left,*chunk,right]
            deps={q:{p for p in chunk[:i] if rng.randrange(5)==0} for i,q in enumerate(chunk)}
            costs={(a,b):None if rng.randrange(5)==0 else (rng.randrange(2),rng.randrange(5))
                   for a in ids for b in ids if a!=b}
            measure=lambda a,b:costs.get((a,b))
            for tie_by_id in (False,True):
                candidates=[]
                for order in permutations(chunk):
                    if any(order.index(p)>=order.index(q) for q in order for p in deps[q]):
                        continue
                    legs=[measure(a,b) for a,b in zip([left,*order],[*order,right])]
                    if None in legs:continue
                    drift=sum(abs(i-chunk.index(q)) for i,q in enumerate(order))
                    tie=order if tie_by_id else tuple(chunk.index(q) for q in order)
                    candidates.append((sum(x[0] for x in legs),sum(x[1] for x in legs),drift,tie,order))
                best=min(candidates) if candidates else None
                expected=(best[:2],list(best[4])) if best else None
                self.assertEqual(solve(chunk,left,right,deps,measure,tie_by_id=tie_by_id),expected)
        chunk=[30,10,20]
        deps={q:set() for q in chunk}
        known={(1,30),(1,10),(30,20),(20,10),(10,2),(10,30),(20,2)}
        measure=lambda a,b:(1,1) if (a,b) in known else None
        self.assertEqual(solve(chunk,1,2,deps,measure),((4,4),[30,20,10]))
        self.assertEqual(solve(chunk,1,2,deps,measure,tie_by_id=True),((4,4),[10,30,20]))


class AutomaticDialogueOrderTests(unittest.TestCase):
    def fixture(self):
        from collections import deque
        from copy import deepcopy

        qs = (101, 102)
        quests = {q: dict(id=q, nameId=q, startCriterion="", startPosition=[dict(mapId=1, npcId=7)],
                          stepIds=[q + 100]) for q in qs}
        steps = {q + 100: dict(id=q + 100, questId=q, objectiveIds=[q + 200]) for q in qs}
        objectives = {q + 200: dict(id=q + 200, stepId=q + 100, typeId=1, mapId=3,
                                    parameters=dict(parameter0=8, numParams=1, dungeonOnly=0)) for q in qs}
        data = dict(quests=quests, queststeps=steps, questobjectives=objectives,
                    mapsinformation={i: dict(worldMap=1, posX=i-1, posY=0) for i in (1,2,3)},
                    npcs={7: dict(nameId=7), 8: dict(nameId=8)},
                    questobjectivetypes={1: dict(nameId=9)}, dungeons={})
        baseline = deepcopy(dict(quests=quests, quest_steps=steps, quest_objectives=objectives))
        geo = {"quêtes": {q: {"journal_relié": True, "départ_unique": True,
                             "départs": [{"carte": 1, "pnj": 7}],
                             "phases": [{"étape": q+100, "actions": [
                                 {"objectif": q+200, "genre": "dialogue", "lieu": {"carte": 3}, "pnj": 8}]}]}
                          for q in qs}}
        fr = {"7": "Départ", "8": "Fin", "9": "Parlez à #1", "101": "Première", "102": "Seconde"}
        source = ["Objectifs issus du journal du jeu, sans itinéraire éditorial vérifié.",
                  "[2, 0] · Parlez à Fin"]
        plan = dict(niveau_depart=1, etapes=[dict(quete=q, nom=fr[str(q)], zone="Zone",
                                                  actions_locales=list(source)) for q in qs])
        graph = {1: [2], 2: [1,3], 3: [2]}

        def walk(links, start):
            parents = {start: None}
            pending = deque([start])
            while pending:
                current = pending.popleft()
                for target in links.get(current, ()):
                    if target not in parents:
                        parents[target] = current
                        pending.append(target)
            return parents

        return plan, data, baseline, geo, fr, graph, walk, lambda q: list(source)

    def test_action_summary_and_cardinal_replay_reject_inconsistent_measures(self):
        from copy import deepcopy
        import json

        args=self.fixture()
        plan,data,_,_,fr,graph=args[:6]
        native=self.native_catalogue(data,fr)
        paths=run_path(str(ENGINE/"indexer-sorties-cartes.py"))["paths"]
        links={a:[dict(destination=b) for b in targets] for a,targets in graph.items()}
        leg=ACTIONS["cardinal_legs"](native,links,paths)
        audit=run_path(str(ENGINE/"verifier-bilan-parcours.py"))
        names=audit["native_action_names"](native)
        for mode in ("succes","dofus"):
            plan["profil"]=mode
            for measured in (True,False):
                a=list(args)
                if not measured:
                    a[5]={mid:[] for mid in graph}
                result=ACTIONS["automatic_dialogue_blocks"](*a)
                block,=result["blocs"]
                report={k:v for k,v in result.items() if k!="blocs"}
                current={**plan,"blocs_actions_ordonnes":[block]}
                archived=json.loads(json.dumps(current,ensure_ascii=False))
                saved=json.loads(json.dumps(report,ensure_ascii=False))
                walk=leg if measured else ACTIONS["cardinal_legs"](native,{},paths)
                before=deepcopy((archived,saved,native))
                audit["verify_action_summary"](archived,saved,ACTIONS)
                b=archived["blocs_actions_ordonnes"][0]
                audit["replay_native_block"](archived,b,native,ACTIONS,names,walking_leg=walk)
                self.assertEqual(saved["gain_cardinal_minimum"],4 if measured else None)
                for field in ACTIONS["block_totals"]([block]):
                    bad=deepcopy(saved)
                    bad[field]=99 if bad[field]!=99 else 100
                    with self.subTest(mode=mode,measured=measured,field=field),self.assertRaises(ValueError):
                        audit["verify_action_summary"](archived,bad,ACTIONS)
                for corruption in ("retained","state","actions","source","bool"):
                    bad=deepcopy(saved)
                    coverage=bad["diagnostic_couverture"]
                    if corruption=="retained":
                        coverage["fiches_retenues"]=0
                    elif corruption=="state":
                        coverage["par_quête"]["101"]["état"]="gain_non_retenu"
                    elif corruption=="actions":
                        coverage["par_quête"]["101"]["actions"]=3
                    elif corruption=="source":
                        coverage["par_quête"]["101"]["source"]="éditorial_recoupé"
                    else:
                        coverage["validation_en_jeu"]=0
                    with self.subTest(corruption=corruption),self.assertRaises(ValueError):
                        audit["verify_action_summary"](archived,bad,ACTIONS)
                for field in ("ancien_minimum_cardinal","ancien_chemin_documenté","nouveau_chemin_documenté","comparaison"):
                    bad=deepcopy(b)
                    if field=="comparaison":
                        bad["actions"]["comparaison_cardinale"]["retenue"]=[0,0]
                    else:
                        bad[field]=0
                    with self.subTest(field=field),self.assertRaises(ValueError):
                        audit["replay_native_block"](archived,bad,native,ACTIONS,names,walking_leg=walk)
                self.assertEqual((archived,saved,native),before)

    def test_retained_directed_connections_match_independent_oracle(self):
        from itertools import permutations, product
        from types import SimpleNamespace

        check=run_path(str(ENGINE/"verifier-bilan-parcours.py"))["verify_retained_legs"]
        def location(mid):
            return SimpleNamespace(map_id=mid)
        def actions(maps):
            return [SimpleNamespace(location=location(mid)) for mid in maps]
        cases=0
        for reference in product(range(1,4),repeat=4):
            origin,border=map(location,(reference[0],reference[-1]))
            old=(reference[0],*reference,reference[-1])
            for retained in sorted(set(permutations(reference))):
                new=(reference[0],*retained,reference[-1])
                required={(a,b) for a,b in zip(new,new[1:])
                          if a!=b and not any((a,b)==edge for edge in zip(old,old[1:]))}
                for known in (set(),required,{(b,a) for a,b in required}):
                    def leg(a,b):
                        return (1,1) if (a,b) in known else None
                    if required<=known:
                        check(actions(reference),actions(retained),origin,border,leg)
                    else:
                        with self.assertRaisesRegex(ValueError,"Nouvelle liaison non documentée"):
                            check(actions(reference),actions(retained),origin,border,leg)
                    cases+=1
        self.assertEqual(cases,1917)

    def test_native_replay_never_accepts_new_unknown_directed_connections(self):
        from copy import deepcopy
        import json

        args=list(self.fixture())
        plan,data,baseline,geo,fr,graph=args[:6]
        for table in (data["questobjectives"],baseline["quest_objectives"]):
            table[301]["mapId"]=2
        geo["quêtes"][101]["phases"][0]["actions"][0]["lieu"]["carte"]=2
        plan["etapes"][0]["actions_locales"][-1]="[1, 0] · Parlez à Fin"
        args[-1]=lambda q:list(plan["etapes"][q-101]["actions_locales"])
        paths=run_path(str(ENGINE/"indexer-sorties-cartes.py"))["paths"]
        native=self.native_catalogue(data,fr)
        audit=run_path(str(ENGINE/"verifier-bilan-parcours.py"))
        names=audit["native_action_names"](native)
        links={a:[dict(destination=b) for b in targets] for a,targets in graph.items()}
        for mode in ("succes","dofus"):
            plan["profil"]=mode
            block,=ACTIONS["automatic_dialogue_blocks"](*args)["blocs"]
            b=json.loads(json.dumps(block,ensure_ascii=False))
            before=deepcopy(b)
            audit["replay_native_block"](plan,b,native,ACTIONS,names,
                                        walking_leg=ACTIONS["cardinal_legs"](native,links,paths))
            self.assertEqual(b["actions"]["taches_retenues"],
                             ["101:prise","102:prise","101:objectif:301","102:objectif:302"])
            for field,value in (("recherche","faisceau_borné"),("largeur_faisceau",32),
                                ("combats_effectivement_économisés_non_mesurés",False)):
                bad=deepcopy(b)
                bad["actions"][field]=value
                with self.subTest(field=field),self.assertRaisesRegex(ValueError,"Portée de preuve"):
                    audit["replay_native_block"](plan,bad,native,ACTIONS,names)
            bad=deepcopy(b)
            bad["accès_serveur_non_vérifié"]=False
            with self.assertRaisesRegex(ValueError,"Portée de preuve"):
                audit["replay_native_block"](plan,bad,native,ACTIONS,names)
            # Even consistent unknown measurements cannot authorize a new edge.
            forged=deepcopy(b)
            forged["actions"]["comparaison_cardinale"]={"avant":None,"retenue":None}
            for field in ("ancien_minimum_cardinal","ancien_chemin_documenté","nouveau_chemin_documenté"):
                forged[field]=None
            for missing in ({},{3:[dict(destination=2)]}):
                walk=ACTIONS["cardinal_legs"](native,missing,paths)
                with self.subTest(mode=mode,missing=missing),self.assertRaisesRegex(
                        ValueError,"Nouvelle liaison non documentée : 2 → 3"):
                    audit["replay_native_block"](plan,forged,native,ACTIONS,names,walking_leg=walk)
            self.assertEqual(b,before)
            no_links=list(args)
            no_links[5]={}
            self.assertEqual(ACTIONS["automatic_dialogue_blocks"](*no_links)["blocs"],[])

    def test_action_summary_keeps_full_coverage_partition_and_empty_results(self):
        from copy import deepcopy
        import json

        args=self.fixture()
        plan=args[0]
        block,=ACTIONS["automatic_dialogue_blocks"](*args)["blocs"]
        rows=[*plan["etapes"],*(dict(quete=q) for q in range(103,108))]
        facts={q:dict(état="admissible",actions=2,source="journal") for q in range(101,107)}
        facts[107]=dict(état="non_admissible",raison="type_objectif_non_pris_en_charge",type_objectif=4)
        verify=run_path(str(ENGINE/"verifier-bilan-parcours.py"))["verify_action_summary"]
        for mode in ("succes","dofus"):
            for blocks in ([block],[]):
                profile=dict(profil=mode,etapes=rows,blocs_actions_ordonnes=blocks)
                report=ACTIONS["block_totals"](blocks)|dict(
                    critère_optimisation="revisites_cartes_actions",lecteur_modifié=False,temps_mesuré=False,
                    diagnostic_couverture=ACTIONS["action_coverage"](
                        rows,facts,set(range(101,106)),set(range(101,105)),set(range(101,104)),blocks))
                profile,report=json.loads(json.dumps([profile,report],ensure_ascii=False))
                before=deepcopy((profile,report))
                verify(profile,report,ACTIONS)
                self.assertEqual(report["fiches_couvertes"],2 if blocks else 0)
                self.assertEqual(report["gain_cardinal_minimum"],4 if blocks else 0)
                self.assertEqual(report["diagnostic_couverture"]["fiches_admissibles"],6)
                for corruption in ("missing","extra","unknown_state","false_retained","unsupported","leading_zero"):
                    bad=deepcopy(report)
                    coverage=bad["diagnostic_couverture"]
                    entries=coverage["par_quête"]
                    if corruption=="missing":
                        del entries["106"]
                    elif corruption=="extra":
                        entries["999"]=deepcopy(entries["106"])
                    elif corruption=="unknown_state":
                        entries["105"]["état"]="inconnu"
                    elif corruption=="false_retained":
                        entries["103"]["état"]="retenue"
                    elif corruption=="unsupported":
                        coverage["types_objectifs_non_pris_en_charge"]={"4":2}
                    else:
                        entries["0106"]=entries.pop("106")
                    with self.subTest(mode=mode,blocks=bool(blocks),corruption=corruption),self.assertRaises(ValueError):
                        verify(profile,bad,ACTIONS)
                self.assertEqual((profile,report),before)

    def test_action_coverage_tracks_every_card_and_first_rejection(self):
        from copy import deepcopy

        args=list(self.fixture())
        optimize=ACTIONS["automatic_dialogue_blocks"]
        for mode in ("succes","dofus"):
            args[0]["profil"]=mode
            original=deepcopy(args[0]["etapes"])
            report=optimize(*args)
            coverage=report["diagnostic_couverture"]
            self.assertEqual(coverage["par_état"],{"retenue":2})
            self.assertEqual(coverage["fiches_total"],2)
            self.assertEqual(coverage["fiches_admissibles"],2)
            self.assertEqual(coverage["actions_admissibles"],4)
            self.assertEqual(coverage["fiches_retenues"],report["fiches_couvertes"])
            self.assertEqual(coverage["fiches_simulées"],2)
            self.assertFalse(coverage["validation_en_jeu"])
            self.assertEqual(args[0]["etapes"],original)
        args[0]["etapes"][0]["pause_de_journal"]=101
        coverage=optimize(*args)["diagnostic_couverture"]
        self.assertEqual(coverage["par_état"],{"non_admissible":1,"admissible_non_explorée":1})
        self.assertEqual(coverage["refus_par_raison"],{"fiche_protégée":1})
        self.assertEqual(coverage["par_quête"][101]["protection"],"pause_de_journal")
        self.assertEqual(coverage["fiches_explorées"],0)
        del args[0]["etapes"][0]["pause_de_journal"]
        row=args[1]["questobjectives"][301]
        row["typeId"]=14
        args[2]["quest_objectives"][301]=deepcopy(row)
        args[3]["quêtes"][101]["phases"][0]["actions"][0]["genre"]="combat"
        coverage=optimize(*args)["diagnostic_couverture"]
        self.assertEqual(coverage["types_objectifs_non_pris_en_charge"],{14:1})
        self.assertEqual(coverage["par_quête"][101]["objectif"],301)

    def test_native_label_failure_isolated_before_window_search(self):
        from copy import deepcopy

        args=list(self.fixture())
        row=args[1]["questobjectives"][301]
        row["typeId"]=9
        args[2]["quest_objectives"][301]=deepcopy(row)
        report=ACTIONS["automatic_dialogue_blocks"](*args)
        coverage=report["diagnostic_couverture"]
        self.assertEqual(coverage["par_quête"][101]["raison"],"action_native_non_interprétable")
        self.assertEqual(coverage["par_quête"][102]["état"],"admissible_non_explorée")
        self.assertEqual(coverage["fiches_explorées"],0)
        self.assertEqual(report["blocs"],[])

    def test_successful_simulation_without_gain_is_not_counted_as_coverage(self):
        from copy import deepcopy

        args=list(self.fixture())
        for q in (101,102):
            args[1]["questobjectives"][q+200]["mapId"]=1
            args[3]["quêtes"][q]["phases"][0]["actions"][0]["lieu"]["carte"]=1
            args[0]["etapes"][q-101]["actions_locales"][-1]="[0, 0] · Parlez à Fin"
        args[2]["quest_objectives"]=deepcopy(args[1]["questobjectives"])
        args[-1]=lambda q:list(args[0]["etapes"][q-101]["actions_locales"])
        report=ACTIONS["automatic_dialogue_blocks"](*args)
        coverage=report["diagnostic_couverture"]
        self.assertEqual(coverage["par_état"],{"simulée_sans_gain":2})
        self.assertEqual(coverage["fiches_simulées"],2)
        self.assertEqual(coverage["fiches_retenues"],0)
        self.assertEqual(report["limites"]["fenêtres_sans_gain"],1)
        self.assertEqual(report["revisites_évitées"],0)

    def test_coverage_partition_validates_lifecycle_and_disjoint_blocks(self):
        from copy import deepcopy

        coverage=ACTIONS["action_coverage"]
        rows=[dict(quete=q) for q in range(1,8)]
        facts={q:dict(état="admissible",actions=2,source="journal") for q in range(1,7)}
        facts[7]=dict(état="non_admissible",raison="type_objectif_non_pris_en_charge",type_objectif=4)
        before=deepcopy(facts)
        blocks=[{"quêtes":[1,2]}]
        report=coverage(rows,facts,{1,2,3,4,5},{1,2,3,4},{1,2,3},blocks)
        self.assertEqual(report["par_état"],{"retenue":2,"gain_non_retenu":1,"simulée_sans_gain":1,
                                           "simulation_non_aboutie":1,"admissible_non_explorée":1,"non_admissible":1})
        self.assertEqual(sum(report["par_état"].values()),len(rows))
        self.assertEqual(report["types_objectifs_non_pris_en_charge"],{4:1})
        self.assertEqual(facts,before)
        with self.assertRaises(ValueError):
            coverage(rows,facts,{1,2,3,4,5},{1,2,3,4},{1,2,3},blocks+[{"quêtes":[2,3]}])
        with self.assertRaises(ValueError):
            coverage(rows,facts,{1,2},{1,2,3},{1,2,3},blocks)
        with self.assertRaises(ValueError):
            coverage(rows,facts,{1,2},{1,2},{1,2},[{"quêtes":[1,7]}])

    def test_interleave_two_pickups_and_turnins_using_actual_action_engine(self):
        from copy import deepcopy

        args = self.fixture()
        before = deepcopy(args[0])
        for mode in ("succes", "dofus"):
            args[0]["profil"] = mode
            report = ACTIONS["automatic_dialogue_blocks"](*args)
            block, = report["blocs"]
            self.assertEqual(block["actions"]["taches_retenues"],
                             ["101:prise", "102:prise", "101:objectif:301", "102:objectif:302"])
            self.assertEqual((block["ancien_minimum_cardinal"], block["nouveau_chemin_documenté"]), (6,2))
            self.assertEqual(report["gain_cardinal_minimum"], 4)
            self.assertEqual(report["revisites_évitées"],2)
            self.assertEqual((report["visites_avant"],report["visites_retenues"]),(4,2))
            self.assertEqual(report["fiches_couvertes"], 2)
            self.assertTrue(block["lecture"])
            projected=[ident for card in block["lecture"] for row in card["manual_sections"]["now"]
                       for ident in row.get("native_action_ids",())]
            self.assertEqual(projected,block["actions"]["taches_retenues"])
            self.assertTrue(all(card["manual_review_only"] for card in block["lecture"]))
            self.assertEqual(args[0]["etapes"], before["etapes"])

    def test_does_not_move_opaque_actions_or_cross_level_or_completion_gates(self):
        for case in (0,1,2,4,5):
            args = list(self.fixture())
            plan, data, baseline = args[:3]
            if case == 0:
                data["quests"][102]["startCriterion"] = baseline["quests"][102]["startCriterion"] = "PL>=10"
            elif case == 1:
                data["quests"][102]["startCriterion"] = baseline["quests"][102]["startCriterion"] = "Qf=101"
            elif case == 2:
                plan["etapes"][1]["pause_de_journal"] = 101
            elif case == 4:
                data["questobjectives"][302]["parameters"]["dungeonOnly"] = 1
            else:
                plan["etapes"][1]["actions_locales"].append("Action spéciale")
            with self.subTest(case=case):
                self.assertEqual(ACTIONS["automatic_dialogue_blocks"](*args)["blocs"], [])

    def test_coordinate_prefixed_dialogue_must_match_native_location(self):
        objective = {"id": 1, "stepId": 2, "typeId": 1}
        details = {1: ("dialogue", "Parlez à Fin", None, {"nom_pnj": "Fin", "position": [2,0],
                                                         "carte": 3, "pnj": 8})}
        order = ACTIONS["chronological_dialogues"]
        self.assertEqual(order([objective], details, ["[2, 0] · Parler à Fin"]), [objective])
        with self.assertRaises(ValueError):
            order([objective], details, ["[3, 0] · Parler à Fin"])


    def item_fixture(self):
        from copy import deepcopy
        args=list(self.fixture())
        plan,data,baseline,geo,fr=args[:5]
        data["items"]={50:dict(id=50,nameId=50,typeId=4,exchangeable=True,isSaleable=True)}
        data["itemtypes"]={4:dict(categoryId=2,isInEncyclopedia=1)}
        baseline["items"]=deepcopy(data["items"])
        data["questobjectivetypes"][3]={"nameId":10}
        fr.update({"50":"Ressource","10":"Donner #2 × #3 à #1"})
        for q in (101,102):
            o=data["questobjectives"][q+200]
            o.update(typeId=3,parameters=dict(parameter0=8,parameter1=50,parameter2=3,numParams=3,dungeonOnly=0))
            geo["quêtes"][q]["phases"][0]["actions"][0]["genre"]="item"
        baseline["quest_objectives"]=deepcopy(data["questobjectives"])
        source=["Objectifs issus du journal du jeu, sans itinéraire éditorial vérifié.",
                "[2, 0] · Donner à Fin : 3 × Ressource"]
        for card in plan["etapes"]:
            card["actions_locales"]=list(source)
        args[-1]=lambda q:list(source)
        return args

    def test_ordinary_items_prepare_total_stock_without_inventing_acquisition(self):
        args=self.item_fixture()
        report=ACTIONS["automatic_dialogue_blocks"](*args)
        block,=report["blocs"]
        self.assertEqual(block["actions"]["inventaire"]["stock_initial"],{50:6})
        self.assertEqual(block["actions"]["inventaire"]["stock_final"],{50:0})
        self.assertEqual(report["blocs_avec_stock_à_préparer"],1)
        self.assertIn("6 × Ressource",str(block["lecture"]))
        stock=block["lecture"][0]["manual_sections"]["now"]
        self.assertTrue(all("native_action_ids" not in row for row in stock))
        import json
        replay=json.loads(json.dumps(block["actions"],ensure_ascii=False))
        self.assertEqual(ACTIONS["review_cards"](replay),tuple(block["lecture"]))
        self.assertEqual(report["gain_cardinal_minimum"],4)
        audit=run_path(str(ENGINE/"verifier-bilan-parcours.py"))
        native=self.native_catalogue(args[1],args[4])
        names=audit["native_action_names"](native)
        check=lambda b:audit["replay_native_block"](args[0],b,native,ACTIONS,names)
        from copy import deepcopy
        original=deepcopy((args[0],block,native))
        archived=json.loads(json.dumps(block,ensure_ascii=False))
        check(archived)
        for corruption in ("quantity","stock","use","inventory_log","visits","border","level","pickup","prerequisite"):
            bad=deepcopy(archived)
            actions=bad["actions"]
            item=actions["actions_detail"]["101:objectif:301"]
            if corruption=="quantity":
                item["quantite"]=2
            elif corruption=="stock":
                actions["inventaire"]["stock_initial"]["50"]=5
            elif corruption=="use":
                item["usage_objet"]="montrer"
            elif corruption=="inventory_log":
                actions["inventaire"]["passages_objets"][0]["stock_après"]=6
            elif corruption=="visits":
                actions["visites"]["retenues"]["revisites"]+=1
            elif corruption=="border":
                actions["raccord_sortie"]["carte"]=99
            elif corruption=="level":
                bad["niveau_minimum_du_scénario"]=False
            elif corruption=="pickup":
                actions["actions_detail"]["101:prise"]["pnj"]=8
            else:
                actions["actions_detail"]["101:prise"]["prerequis"]=[999]
            with self.subTest(corruption=corruption),self.assertRaises(ValueError):
                check(bad)
        self.assertEqual((args[0],block,native),original)
        args[1]["itemtypes"][4]["categoryId"]=3
        self.assertEqual(ACTIONS["automatic_dialogue_blocks"](*args)["blocs"],[])

    def test_published_action_blocks_preserve_native_ids_and_original_fallback(self):
        from copy import deepcopy
        import json
        from app.modules.encyclopedia.services.guide_generated_route_reading import generated_route_review_cards
        from app.modules.encyclopedia.services.guide_source_reading_pages import (
            paginate_authored_blocks, review_candidate_reading_blocks,
        )

        plans = {}
        for mode in ("succes", "dofus"):
            args = self.item_fixture()
            plan = args[0]
            plan.update(profil=mode, non_certifie=True, couverture={}, avis_reperes={})
            original = deepcopy(plan["etapes"])
            block, = ACTIONS["automatic_dialogue_blocks"](*args)["blocs"]
            self.assertEqual(plan["etapes"], original)
            plan["blocs_actions_ordonnes"] = [block]
            plans[mode] = plan

        untouched = deepcopy(plans)
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            sources = root / "sources"
            sources.mkdir()
            with staging(sources) as engine:
                publish = run_path(str(engine / "generer-guides-atlas.py"))["publish"]
                replay = run_path(str(engine / "verifier-bilan-parcours.py"))["replay_action_readings"]
                dest = root / "export"
                publish(dest, plans, {}, knowledge={})
                for mode, plan in plans.items():
                    with self.subTest(mode=mode):
                        editorial = json.loads((dest / "editorial" / f"{mode}.json").read_bytes())
                        fallback = json.loads((dest / "apercu" / f"{mode}.json").read_bytes())
                        reading = (dest / "parcours" / f"{mode}.md").read_text(encoding="utf-8")
                        self.assertTrue(editorial["non_certifie"])
                        self.assertTrue(fallback["non_certifie"])
                        self.assertEqual(editorial["etapes"], plan["etapes"])
                        self.assertEqual(fallback["etapes"], [
                            {k: row[k] for k in ("quete", "nom", "actions_locales")}
                            for row in plan["etapes"]
                        ])
                        self.assertNotIn("blocs_actions_ordonnes", fallback)
                        block, = editorial["blocs_actions_ordonnes"]
                        cards = block["lecture"]
                        self.assertEqual(ACTIONS["review_cards"](block["actions"]), tuple(cards))
                        projected = [
                            ident for card in cards for row in card["manual_sections"]["now"]
                            for ident in row.get("native_action_ids", ())
                        ]
                        expected = plan["blocs_actions_ordonnes"][0]["actions"]["taches_retenues"]
                        self.assertEqual(projected, expected)
                        self.assertEqual(projected, block["actions"]["taches_retenues"])
                        before=deepcopy(editorial)
                        fallback_before=deepcopy(fallback)
                        reader_cards=generated_route_review_cards(editorial)
                        reader_blocks=review_candidate_reading_blocks(reader_cards)
                        self.assertEqual([ident for entry in reader_blocks
                                          for ident in entry.get("native_action_ids", ())], expected)
                        self.assertTrue(all(card["manual_review_only"] and not card["manual_quest_ids"]
                                            and not card["hard_runtime_gates"] for card in reader_cards))
                        self.assertIn("6 × Ressource", str(reader_blocks))
                        self.assertTrue(any("niveau minimum" in run["text"]
                                            for entry in reader_blocks for run in entry["block"]["runs"]))
                        for width in (24, 80, 120):
                            pages=paginate_authored_blocks(reader_blocks, chars_per_line=width)
                            self.assertEqual(tuple(entry for page in pages for entry in page), reader_blocks)
                        self.assertEqual(generated_route_review_cards(editorial, reference=True),
                                         generated_route_review_cards(fallback, reference=True))
                        self.assertEqual(
                            generated_route_review_cards(editorial, reference_block_starts=(block["quêtes"][0],)),
                            generated_route_review_cards(editorial, reference=True))
                        with self.assertRaisesRegex(ValueError, "inventory"):
                            generated_route_review_cards(fallback)
                        self.assertEqual(editorial,before)
                        self.assertEqual(fallback,fallback_before)
                        self.assertEqual(replay(editorial,ACTIONS["review_cards"]),dict(
                            blocs_rejoués=1,blocs_sans_identités=0,actions_natives_rejouées=len(expected)))
                        self.assertEqual(editorial,before)
                        for corruption in ("missing","foreign","duplicate","text","gate","original","empty","note",
                                           "stock","missing_stock","extra_action"):
                            broken=deepcopy(editorial)
                            saved=broken["blocs_actions_ordonnes"][0]
                            native_rows=[row for card in saved["lecture"] for row in card["manual_sections"]["now"]
                                         if "native_action_ids" in row]
                            first=native_rows[0]
                            if corruption=="missing":
                                first.pop("native_action_ids")
                            elif corruption=="foreign":
                                first["native_action_ids"]=["999:prise"]
                            elif corruption=="duplicate":
                                first["native_action_ids"]*=2
                            elif corruption=="text":
                                first["text"]="Autre action"
                            elif corruption=="gate":
                                saved["lecture"][0]["manual_review_only"]=False
                            elif corruption=="original":
                                saved["actions"]["taches_avant"].pop()
                            elif corruption=="empty":
                                saved["lecture"]=[]
                            elif corruption=="note":
                                saved["lecture"][0]["manual_sections"]["now"][0]["native_action_ids"]=["101:prise"]
                            elif corruption=="stock":
                                saved["lecture"][0]["manual_sections"]["now"][1]["text"]="1 × Ressource"
                            elif corruption=="missing_stock":
                                saved["lecture"].pop(0)
                            elif corruption=="extra_action":
                                saved["lecture"][1]["manual_sections"]["now"].append(
                                    {"kind":"action","text":"Action ajoutée"})
                            with self.subTest(corruption=corruption),self.assertRaises(ValueError):
                                replay(broken,ACTIONS["review_cards"])
                            with self.subTest(corruption=corruption),self.assertRaises(ValueError):
                                generated_route_review_cards(broken)
                            self.assertEqual(generated_route_review_cards(broken, reference=True),
                                             generated_route_review_cards(editorial, reference=True))
                        legacy=deepcopy(editorial)
                        for card in legacy["blocs_actions_ordonnes"][0]["lecture"]:
                            for row in card["manual_sections"]["now"]:
                                row.pop("native_action_ids",None)
                        self.assertEqual(replay(legacy,ACTIONS["review_cards"]),dict(
                            blocs_rejoués=0,blocs_sans_identités=1,actions_natives_rejouées=0))
                        self.assertEqual(replay(fallback,ACTIONS["review_cards"]),dict(
                            blocs_rejoués=0,blocs_sans_identités=0,actions_natives_rejouées=0))
                        self.assertTrue(all(card["manual_review_only"] and not card["manual_quest_ids"]
                                            and not card["hard_runtime_gates"] for card in cards))
                        self.assertIn("6 × Ressource", reading)
                        self.assertIn("Fiches 1–2 — parcours mutualisé", reading)
                        self.assertNotIn("## Fiche 1 —", reading)
                        self.assertNotIn("native_action_ids", reading)
                        self.assertNotIn("calcul-actions-", reading)
            self.assertEqual(list(sources.iterdir()), [])
        self.assertEqual(plans, untouched)

    @staticmethod
    def native_catalogue(data,fr):
        from copy import deepcopy
        result=deepcopy(data)
        for table in ACTIONS["TABLES"]:
            for row in result.get(table,{}).values():
                if str(row.get("nameId")) in fr:
                    row["nom"]=fr[str(row["nameId"])]
        return result

    def test_action_receipt_requires_identities_and_matches_both_export_formats(self):
        from copy import deepcopy
        import json

        args=self.fixture()
        plan,data=args[:2]
        plan.update(non_certifie=True,couverture={},avis_reperes={})
        block,=ACTIONS["automatic_dialogue_blocks"](*args)["blocs"]
        plan["blocs_actions_ordonnes"]=[block]
        data=self.native_catalogue(data,args[4])
        plans={m:deepcopy(dict(plan,profil=m)) for m in ("succes","dofus")}
        with tempfile.TemporaryDirectory() as raw:
            root=Path(raw)
            generator=run_path(str(ENGINE/"generer-guides-atlas.py"))
            verify=run_path(str(ENGINE/"verifier-bilan-parcours.py"))["verify_action_exports"]
            dest=root/"export"
            receipt={}
            generator["publish"](dest,plans,receipt,knowledge={})
            saved=json.loads((dest/"rapport.json").read_bytes())
            archived={m:json.loads((dest/"editorial"/f"{m}.json").read_bytes()) for m in plans}
            args_verify=(ACTIONS["review_cards"],generator["route_markdown"],generator["BASE"]["reader_view"])
            def replay(report,profiles,table=data):
                return verify(dest,report,profiles,*args_verify,native=table,
                              action_engine=ACTIONS)
            self.assertEqual(replay(saved,archived),saved["lecture_actions_natives"])
            self.assertEqual(saved["lecture_actions_natives"],{m:dict(
                blocs_rejoués=1,blocs_sans_identités=0,actions_natives_rejouées=4) for m in plans})
            for mode in plans:
                for kind in ("apercu","parcours"):
                    path=dest/kind/(f"{mode}.json" if kind=="apercu" else f"{mode}.md")
                    original=path.read_bytes()
                    try:
                        path.write_bytes(original+b"\n")
                        with self.subTest(mode=mode,kind=kind),self.assertRaises(ValueError):
                            replay(saved,archived)
                    finally:
                        path.write_bytes(original)
                for corruption in ("all_ids","block","mode","certification"):
                    broken=deepcopy(archived)
                    p=broken[mode]
                    if corruption=="all_ids":
                        for card in p["blocs_actions_ordonnes"][0]["lecture"]:
                            for row in card["manual_sections"]["now"]:
                                row.pop("native_action_ids",None)
                    elif corruption=="block":
                        p["blocs_actions_ordonnes"]=[]
                    elif corruption=="mode":
                        p["profil"]="inconnu"
                    else:
                        p["non_certifie"]=False
                    with self.subTest(mode=mode,corruption=corruption),self.assertRaises(ValueError):
                        replay(saved,broken)
                    # A new generation is allowed to find no useful block.
                    # Only an archived receipt claiming a block makes its loss invalid.
                    if corruption!="block":
                        with self.assertRaises(ValueError):
                            generator["publish"](root/"refused",broken,{},knowledge={})
                        self.assertFalse((root/"refused").exists())
            for corruption in ("order","dependency","external"):
                broken=deepcopy(archived)
                b=broken["succes"]["blocs_actions_ordonnes"][0]
                actions=b["actions"]
                if corruption=="order":
                    seq=actions["taches_retenues"]
                    i,j=seq.index("101:prise"),seq.index("101:objectif:301")
                    seq[i],seq[j]=seq[j],seq[i]
                    actions["haltes_calculees"]=[
                        dict(carte=actions["actions_detail"][ident]["carte"],actions=[ident])
                        for ident in seq]
                elif corruption=="dependency":
                    actions["actions_detail"]["102:prise"]["prerequis"]=[101]
                else:
                    actions["prerequis_deja_termines"]=b["prérequis_à_confirmer"]=[999]
                b["lecture"]=list(ACTIONS["review_cards"](actions))
                with self.subTest(corruption=corruption),self.assertRaises(ValueError):
                    replay(saved,broken)
            for corruption in ("missing","boolean","wrong_count"):
                bad=deepcopy(saved)
                summary=bad["lecture_actions_natives"]
                if corruption=="missing":
                    summary.pop("dofus")
                elif corruption=="boolean":
                    summary["succes"]["blocs_rejoués"]=True
                else:
                    summary["succes"]["actions_natives_rejouées"]=3
                with self.subTest(corruption=corruption),self.assertRaises(ValueError):
                    replay(bad,archived)
            for field,value in (("mapId",2),("typeId",9)):
                bad=deepcopy(data)
                bad["questobjectives"][301][field]=value
                with self.subTest(field=field),self.assertRaises(ValueError):
                    replay(saved,archived,bad)
            bad=deepcopy(data)
            bad["quests"][101]["startPosition"][0]["npcId"]=8
            with self.assertRaises(ValueError):
                replay(saved,archived,bad)
            # Old receipts remain inspectable without declaring absent identities proved.
            legacy=deepcopy(saved)
            del legacy["lecture_actions_natives"]
            old=deepcopy(archived)
            for p in old.values():
                for card in p["blocs_actions_ordonnes"][0]["lecture"]:
                    for row in card["manual_sections"]["now"]:
                        row.pop("native_action_ids",None)
            self.assertEqual(replay(legacy,old),{m:dict(
                blocs_rejoués=0,blocs_sans_identités=1,actions_natives_rejouées=0) for m in plans})
            self.assertEqual(replay(saved,archived),saved["lecture_actions_natives"])

    def test_combat_targets_are_grouped_only_after_both_pickups(self):
        from copy import deepcopy
        args=list(self.fixture())
        plan,data,baseline,geo,fr=args[:5]
        data["monsters"]={60:dict(id=60,nameId=60,isBoss=False,isMiniBoss=False,isQuestMonster=False)}
        data["questobjectivetypes"][6]={"nameId":11}
        fr.update({"60":"Monstre","11":"Vaincre #2 × #1"})
        for q in (101,102):
            data["quests"][q].update(levelMin=1,stepIds=[q+400,q+100])
            data["queststeps"][q+400]=dict(id=q+400,questId=q,objectiveIds=[q+500])
            data["questobjectives"][q+500]=dict(id=q+500,stepId=q+400,typeId=6,mapId=3,
                parameters=dict(parameter0=60,parameter1=q-100,numParams=2,dungeonOnly=0))
            data["questobjectives"][q+200]["mapId"]=1
            phases=geo["quêtes"][q]["phases"]
            phases[0]["actions"][0]["lieu"]["carte"]=1
            phases.insert(0,{"étape":q+400,"actions":[{"objectif":q+500,"genre":"combat","lieu":{"carte":3}}]})
            plan["etapes"][q-101]["actions_locales"]=["Journal",f"[2, 0] · Vaincre {q-100} × Monstre","[0, 0] · Parlez à Fin"]
        for dst,src in (("quests","quests"),("quest_steps","queststeps"),("quest_objectives","questobjectives")):
            baseline[dst]=deepcopy(data[src])
        args[-1]=lambda q:list(plan["etapes"][q-101]["actions_locales"])
        report=ACTIONS["automatic_dialogue_blocks"](*args)
        block,=report["blocs"]
        self.assertEqual((block["ancien_minimum_cardinal"],block["nouveau_chemin_documenté"]),(8,4))
        fight,=block["actions"]["combats_mutualisables"]
        self.assertEqual(fight["quêtes"],[101,102])
        self.assertEqual(fight["quantité"],2)
        self.assertTrue(fight["validation_en_jeu_requise"])
        self.assertIn("Combat commun possible",str(block["lecture"]))
        self.assertIn("dans un seul combat",str(block["lecture"]))
        self.assertEqual(report["combats_mutualisables"],1)
        rows=[row for card in block["lecture"] for row in card["manual_sections"]["now"]]
        fight_row,=[row for row in rows if row["text"].startswith("Combat commun possible")]
        self.assertEqual(fight_row["native_action_ids"],fight["actions"])
        self.assertEqual([ident for row in rows for ident in row.get("native_action_ids",())],
                         block["actions"]["taches_retenues"])
        import json
        serialized=json.loads(json.dumps(block["actions"],ensure_ascii=False))
        self.assertEqual(ACTIONS["review_cards"](serialized),tuple(block["lecture"]))
        # The offline audit must also preserve every ID on a shared fight,
        # not just the rendered line or its first native objective.
        replay=run_path(str(ENGINE/"verifier-bilan-parcours.py"))["replay_action_readings"]
        recorded=json.loads(json.dumps({"blocs_actions_ordonnes":[block]},ensure_ascii=False))
        before=deepcopy(recorded)
        self.assertEqual(replay(recorded,ACTIONS["review_cards"]),dict(
            blocs_rejoués=1,blocs_sans_identités=0,
            actions_natives_rejouées=len(block["actions"]["taches_retenues"])))
        for corruption in ("missing","reversed","duplicate"):
            invalid=deepcopy(recorded)
            row,=[row for card in invalid["blocs_actions_ordonnes"][0]["lecture"]
                  for row in card["manual_sections"]["now"]
                  if row["text"].startswith("Combat commun possible")]
            ids=row["native_action_ids"]
            if corruption=="missing":
                ids.pop()
            elif corruption=="reversed":
                ids.reverse()
            else:
                ids[1]=ids[0]
            with self.subTest(corruption=corruption),self.assertRaises(ValueError):
                replay(invalid,ACTIONS["review_cards"])
        self.assertEqual(recorded,before)
        audit=run_path(str(ENGINE/"verifier-bilan-parcours.py"))
        native=self.native_catalogue(data,fr)
        names=audit["native_action_names"](native)
        audit["replay_native_block"](plan,recorded["blocs_actions_ordonnes"][0],native,ACTIONS,names)
        for corruption in ("quantity","monster","ungrouped"):
            invalid=deepcopy(recorded["blocs_actions_ordonnes"][0])
            group=invalid["actions"]["combats_mutualisables"][0]
            if corruption=="quantity":
                group["quantité"]=1
            elif corruption=="monster":
                group["monstre"]=999
            else:
                invalid["actions"]["combats_mutualisables"]=[]
            with self.subTest(corruption=corruption),self.assertRaises(ValueError):
                audit["replay_native_block"](plan,invalid,native,ACTIONS,names)
        for corruption in ("reordered", "foreign", "cross_stop", "missing_evidence", "extra_evidence",
                           "quantity", "monster", "map", "quest_order", "missing_live_check"):
            invalid=deepcopy(block["actions"])
            group=invalid["combats_mutualisables"][0]
            ids=group["actions"]
            if corruption=="reordered":
                ids.reverse()
            elif corruption=="foreign":
                ids[0]="999:objectif:999"
            elif corruption=="cross_stop":
                ids.append(invalid["taches_retenues"][-1])
            elif corruption=="missing_evidence":
                invalid["actions_detail"].pop(ids[0])
            elif corruption=="extra_evidence":
                invalid["actions_detail"]["999:prise"]=deepcopy(invalid["actions_detail"][ids[0]])
            elif corruption=="quantity":
                group["quantité"]-=1
            elif corruption=="monster":
                group["monstre"]+=1
            elif corruption=="map":
                group["carte"]+=1
            elif corruption=="quest_order":
                group["quêtes"].reverse()
            else:
                group.pop("validation_en_jeu_requise")
            with self.subTest(corruption=corruption), self.assertRaises(ValueError):
                ACTIONS["review_cards"](invalid)
        data["monsters"][60]["isQuestMonster"]=True
        self.assertEqual(ACTIONS["automatic_dialogue_blocks"](*args)["blocs"],[])

    def test_editorial_required_level_is_preserved(self):
        args=self.fixture()
        args[0]["etapes"][1]["niveau_requis"]=10
        self.assertEqual(ACTIONS["automatic_dialogue_blocks"](*args)["blocs"],[])


    def four_fixture(self, count=4):
        from copy import deepcopy
        args=list(self.fixture())
        plan,data,baseline,geo,fr=args[:5]
        for q in range(103,101+count):
            data["quests"][q]=deepcopy(data["quests"][101])
            data["quests"][q].update(id=q,nameId=q,stepIds=[q+100])
            data["queststeps"][q+100]=dict(id=q+100,questId=q,objectiveIds=[q+200])
            data["questobjectives"][q+200]=deepcopy(data["questobjectives"][301])
            data["questobjectives"][q+200].update(id=q+200,stepId=q+100)
            geo["quêtes"][q]=deepcopy(geo["quêtes"][101])
            geo["quêtes"][q]["phases"][0]["étape"]=q+100
            geo["quêtes"][q]["phases"][0]["actions"][0]["objectif"]=q+200
            fr[str(q)]=f"Quête {q}"
            card=deepcopy(plan["etapes"][0])
            card.update(quete=q,nom=fr[str(q)])
            plan["etapes"].append(card)
        for key,source in (("quests","quests"),("quest_steps","queststeps"),("quest_objectives","questobjectives")):
            baseline[key]=deepcopy(data[source])
        return args

    def test_four_quest_window_keeps_all_actions_and_normalizes_old_arrays(self):
        args=self.four_fixture()
        for row in args[2]["quests"].values():
            for field in ("stepIds","startPosition"):
                row[field]={"Array":row[field]}
        for row in args[2]["quest_steps"].values():
            row["objectiveIds"]={"Array":row["objectiveIds"]}
        report=ACTIONS["automatic_dialogue_blocks"](*args)
        block,=report["blocs"]
        self.assertEqual(block["quêtes"],[101,102,103,104])
        self.assertEqual((block["ancien_minimum_cardinal"],block["nouveau_chemin_documenté"]),(14,2))
        seq=block["actions"]["taches_retenues"]
        self.assertEqual(len(seq),len(set(seq)))
        self.assertEqual(set(seq),set(block["actions"]["taches_avant"]))
        self.assertEqual(report["gain_cardinal_minimum"],12)
        args[2]["quests"][104]["startPosition"]["Array"][0]["mapId"]=2
        report=ACTIONS["automatic_dialogue_blocks"](*args)
        self.assertFalse(any(104 in b["quêtes"] for b in report["blocs"]))

    def test_native_replay_requires_real_external_prerequisites_and_scenario(self):
        from copy import deepcopy
        import json

        args=self.four_fixture(count=3)
        plan,data,baseline,geo,fr=args[:5]
        plan["etapes"][0]["pause_de_journal"]=101
        for q in (102,103):
            for source in (data,baseline):
                source["quests"][q]["startCriterion"]="Qf=101&PL>=10&PZ=1"
            plan["etapes"][q-101]["prealables_affichables"]=["Terminer la quête 101"]
        block,=ACTIONS["automatic_dialogue_blocks"](*args)["blocs"]
        self.assertEqual(block["quêtes"],[102,103])
        self.assertEqual(block["premiere_fiche"],2)
        self.assertEqual(block["prérequis_à_confirmer"],[101])
        self.assertEqual(block["niveau_minimum_du_scénario"],10)
        self.assertTrue(block["abonnement_requis"])
        plan["blocs_actions_ordonnes"]=[block]
        archive=json.loads(json.dumps(plan,ensure_ascii=False))
        native=self.native_catalogue(data,fr)
        audit=run_path(str(ENGINE/"verifier-bilan-parcours.py"))
        names=audit["native_action_names"](native)
        def replay(p,b,table=native):
            return audit["replay_native_block"](p,b,table,ACTIONS,names)
        before=deepcopy((archive,native))
        for mode in ("succes","dofus"):
            archive["profil"]=mode
            b=archive["blocs_actions_ordonnes"][0]
            replay(archive,b)
            for corruption in ("parent","level","paid","native_gate","before_pickup","warning"):
                bad=deepcopy(b)
                table=deepcopy(native)
                record=bad["actions"]
                if corruption=="parent":
                    bad["prérequis_à_confirmer"]=record["prerequis_deja_termines"]=[]
                elif corruption=="level":
                    bad["niveau_minimum_du_scénario"]=record["niveau"]=9
                elif corruption=="paid":
                    bad["abonnement_requis"]=False
                elif corruption=="native_gate":
                    table["quests"][102]["startCriterion"]="Qf=999&PL>=10&PZ=1"
                elif corruption=="before_pickup":
                    seq=record["taches_retenues"]
                    i,j=seq.index("102:prise"),seq.index("102:objectif:302")
                    seq[i],seq[j]=seq[j],seq[i]
                else:
                    record["actions_detail"]["102:prise"]["préalables_affichables"]=[]
                with self.subTest(mode=mode,corruption=corruption),self.assertRaises(ValueError):
                    replay(archive,bad,table)
            missing=deepcopy(archive)
            missing["etapes"][0]["quete"]=999
            with self.assertRaises(ValueError):
                audit["replay_action_readings"](missing,ACTIONS["review_cards"],strict=True)
            self.assertEqual(b,before[0]["blocs_actions_ordonnes"][0])
            self.assertEqual(native,before[1])
        conflicting=deepcopy(native)
        conflicting["npcs"][7]["nameId"]=101
        with self.assertRaises(ValueError):
            audit["native_action_names"](conflicting)

    def test_internal_dependency_must_complete_inside_the_window(self):
        args=self.four_fixture()
        args[1]["quests"][103]["startCriterion"]=args[2]["quests"][103]["startCriterion"]="Qf=101"
        args[1]["quests"][104]["startCriterion"]=args[2]["quests"][104]["startCriterion"]="Qf=102"
        # The return of the first pair is also the start of the second.
        for q in (103,104):
            for source in (args[1]["quests"],args[2]["quests"]):
                source[q]["startPosition"][0]["mapId"]=3
            for source in (args[1]["questobjectives"],args[2]["quest_objectives"]):
                source[q+200]["mapId"]=1
            g=args[3]["quêtes"][q]
            g["départs"][0]["carte"]=3
            g["phases"][0]["actions"][0]["lieu"]["carte"]=1
            args[0]["etapes"][q-101]["actions_locales"][-1]="[0, 0] · Parlez à Fin"
            args[0]["etapes"][q-101]["prealables_affichables"]=[f"Terminer la quête {q-2}"]
        args[-1]=lambda q:list(args[0]["etapes"][q-101]["actions_locales"])
        block,=ACTIONS["automatic_dialogue_blocks"](*args)["blocs"]
        self.assertEqual(block["quêtes"],[101,102,103,104])
        self.assertEqual(block["dépendances_internes"],{103:[101],104:[102]})
        self.assertEqual(block["prérequis_à_confirmer"],[])
        seq=block["actions"]["taches_retenues"]
        self.assertLess(seq.index("101:objectif:301"),seq.index("103:prise"))
        self.assertLess(seq.index("102:objectif:302"),seq.index("104:prise"))
        self.assertEqual((block["ancien_minimum_cardinal"],block["nouveau_chemin_documenté"]),(12,4))
        details=block["actions"]["actions_detail"]
        lines=[row for card in block["lecture"] for row in card["manual_sections"]["now"]]
        render=run_path(str(ENGINE/"generer-guides-atlas.py"))["route_markdown"]
        markdown=render(dict(args[0],profil="succes",blocs_actions_ordonnes=[block]))
        for q in (103,104):
            completed="Rendu · "+details[f"{q-2}:objectif:{q+198}"]["texte"]
            condition=f"Prérequis · Terminer la quête {q-2}"
            pickup="Prise · "+details[f"{q}:prise"]["texte"]
            self.assertLess(lines.index({"kind":"action","text":completed,
                                         "native_action_ids":[f"{q-2}:objectif:{q+198}"]}),
                            lines.index({"kind":"warning","text":condition}))
            self.assertLess(lines.index({"kind":"warning","text":condition}),
                            lines.index({"kind":"action","text":pickup,
                                         "native_action_ids":[f"{q}:prise"]}))
            self.assertEqual(markdown.count(condition),1)
            self.assertIn("- "+condition,markdown)
            self.assertNotIn("- [ ] "+condition,markdown)
            self.assertLess(markdown.index("Rendu · "+details[f"{q-2}:objectif:{q+198}"]["texte"].split("[")[0]),
                            markdown.index(condition))
            self.assertLess(markdown.index(condition),markdown.index("Prise · "+details[f"{q}:prise"]["texte"].split("[")[0]))
        self.assertNotIn("**Avant la prise de",markdown)
        # The native replay must also reconstruct the internal dependencies,
        # not supply them as completed quests at the start of the block.
        import json
        audit=run_path(str(ENGINE/"verifier-bilan-parcours.py"))
        native=self.native_catalogue(args[1],args[4])
        archived=json.loads(json.dumps(block,ensure_ascii=False))
        audit["replay_native_block"](args[0],archived,native,ACTIONS,
                                     audit["native_action_names"](native))
        # Use the same read-only projection and responsive pagination as
        # the existing Atlas reader, not a second preview renderer.
        from app.modules.encyclopedia.services.guide_source_reading_pages import (
            paginate_authored_blocks, review_candidate_reading_blocks,
            source_page_for_index,
        )
        from copy import deepcopy
        cards=block["lecture"]
        untouched=deepcopy(cards)
        reading=review_candidate_reading_blocks(cards)
        self.assertEqual(
            ["".join(run["text"] for run in entry["block"]["runs"]) for entry in reading],
            [row["text"] for row in lines],
        )
        self.assertEqual(
            [(entry["source_step_id"],entry["source_action_index"]) for entry in reading],
            [(card["source_step_id"],i) for card in cards
             for i,_ in enumerate(card["manual_sections"]["now"])],
        )
        self.assertTrue(all(entry["block"]["type"]=="paragraph" for entry in reading))
        for width in (24,80,120):
            pages=paginate_authored_blocks(reading,chars_per_line=width)
            self.assertEqual(tuple(entry for page in pages for entry in page),reading)
            for index in {entry["source_index"] for entry in reading}:
                self.assertTrue(any(entry["source_index"]==index
                    for entry in pages[source_page_for_index(pages,index)]))
        self.assertEqual(cards,untouched)
        self.assertTrue(all(card["manual_review_only"] and not card["manual_quest_ids"]
                            and not card["hard_runtime_gates"] for card in cards))
        # Older serialized blocks have no pickup prerequisite projection.
        legacy=deepcopy(block)
        for q in (103,104):
            del legacy["actions"]["actions_detail"][f"{q}:prise"]["préalables_affichables"]
        legacy["lecture"]=ACTIONS["review_cards"](legacy["actions"])
        old=render(dict(args[0],profil="dofus",blocs_actions_ordonnes=[legacy]))
        self.assertIn("**Avant la prise de Quête 103 (fiche 3) :**",old)
        self.assertEqual(old.count("Terminer la quête 101"),1)
        args[1]["quests"][101]["startCriterion"]=args[2]["quests"][101]["startCriterion"]="Qf=104"
        self.assertFalse(any(101 in b["quêtes"] for b in ACTIONS["automatic_dialogue_blocks"](*args)["blocs"]))


    def multiphase_fixture(self, middle=2):
        from copy import deepcopy

        args=list(self.fixture())
        plan,data,baseline,geo,fr=args[:5]
        for q in (101,102):
            finish=q+200
            stage=q+400
            ids=[q*100+i for i in range(middle)]
            data["quests"][q]["stepIds"]=[stage,q+100]
            data["queststeps"][stage]=dict(id=stage,questId=q,objectiveIds=ids)
            data["questobjectives"][finish]["mapId"]=1
            g=geo["quêtes"][q]
            g["phases"][0]["actions"][0]["lieu"]["carte"]=1
            phase=dict(étape=stage,actions=[])
            for i,oid in enumerate(ids):
                npc=1000+i
                data["npcs"][npc]=dict(id=npc,nameId=npc)
                fr[str(npc)]=f"Interlocuteur {i+1}"
                data["questobjectives"][oid]=dict(id=oid,stepId=stage,typeId=1,mapId=3,
                    parameters=dict(parameter0=npc,numParams=1,dungeonOnly=0))
                phase["actions"].append(dict(objectif=oid,genre="dialogue",lieu=dict(carte=3),pnj=npc))
            g["phases"].insert(0,phase)
            lines=["Objectifs issus du journal du jeu, sans itinéraire éditorial vérifié.","Journal · Étape 1",
                   *[(("[2, 0] · " if i==0 else "")+f"Parlez à Interlocuteur {i+1}") for i in range(middle)],
                   "Journal · Étape 2","[0, 0] · Parlez à Fin"]
            plan["etapes"][q-101]["actions_locales"]=lines
        for key,source in (("quests","quests"),("quest_steps","queststeps"),("quest_objectives","questobjectives")):
            baseline[key]=deepcopy(data[source])
        source={r["quete"]:list(r["actions_locales"]) for r in plan["etapes"]}
        args[-1]=lambda q:list(source[q])
        return args

    def test_multi_objective_same_map_intermediate_phase_keeps_every_native_action(self):
        for middle in (2,10):
            args=self.multiphase_fixture(middle)
            for mode in ("succes","dofus"):
                args[0]["profil"]=mode
                report=ACTIONS["automatic_dialogue_blocks"](*args)
                block,=report["blocs"]
                result=block["actions"]
                self.assertEqual((report["visites_avant"],report["visites_retenues"]),(5,3))
                self.assertEqual(result["actions"],2*(middle+2))
                self.assertEqual(result["recherche"],"exacte")
                seq=result["taches_retenues"]
                self.assertEqual(len(seq),len(set(seq)))
                self.assertEqual(set(seq),set(result["taches_avant"]))
                for q in (101,102):
                    ordered=[f"{q}:prise",*[f"{q}:objectif:{q*100+i}" for i in range(middle)],
                             f"{q}:objectif:{q+200}"]
                    self.assertEqual(sorted(ordered,key=seq.index),ordered)
                self.assertEqual([x["carte"] for x in result["haltes_calculees"]],[1,3,1])
                self.assertEqual(report["actions_maximum_par_quête"],12)

    def test_multi_objective_phase_rejects_ambiguous_or_drifted_rows(self):
        from copy import deepcopy

        for case in range(7):
            args=self.multiphase_fixture()
            _,data,old,geo=args[:4]
            phase=geo["quêtes"][101]["phases"][0]
            a,b=phase["actions"]
            first,second=a["objectif"],b["objectif"]
            step=data["queststeps"][501]
            if case==0:
                phase["actions"].reverse()
            elif case==1:
                b["pnj"]=a["pnj"]
            elif case==2:
                old["quest_objectives"][second]["parameters"]["numParams"]=2
            elif case==3:
                data["mapsinformation"][4]=dict(data["mapsinformation"][3])
                data["questobjectives"][second]["mapId"]=4
                old["quest_objectives"][second]["mapId"]=4
                b["lieu"]["carte"]=4
            elif case==4:
                step["objectiveIds"]=[first,first]
                old["quest_steps"][501]["objectiveIds"]=[first,first]
                phase["actions"]=[a,deepcopy(a)]
            elif case==5:
                # A final phase with multiple markers cannot prove a turn-in.
                data["quests"][101]["stepIds"]=[501]
                old["quests"][101]["stepIds"]=[501]
                geo["quêtes"][101]["phases"]=[phase]
            else:
                step["questId"]=102
            with self.subTest(case=case):
                self.assertEqual(ACTIONS["automatic_dialogue_blocks"](*args)["blocs"],[])
        self.assertEqual(ACTIONS["automatic_dialogue_blocks"](*self.multiphase_fixture(11))["blocs"],[])

    def test_exact_editorial_reference_and_context_are_retained(self):
        from copy import deepcopy

        args=list(self.fixture())
        plan=args[0]
        canonical=list(args[-1](101))
        for card in plan["etapes"]:
            title=card["nom"]
            card["actions_locales"]=["Zone : Zone · Niveau indicatif : 1",
                "Départ déclaré : Départ",f"[0, 0] · Prendre « {title} » auprès de Départ",
                *canonical[1:]]
        before=deepcopy(plan["etapes"])
        for mode in ("succes","dofus"):
            plan["profil"]=mode
            report=ACTIONS["automatic_dialogue_blocks"](*args)
            block,=report["blocs"]
            self.assertEqual(report["fiches_éditoriales_recoupées"],2)
            self.assertEqual(report["revisites_évitées"],2)
            self.assertTrue(block["sources_recoupées"][101]["prise_explicite"])
            lines=[a["text"] for stage in block["lecture"]
                   for a in stage["manual_sections"]["now"]]
            self.assertEqual(sum("Zone : Zone" in line for line in lines),2)
            self.assertEqual(sum("Départ déclaré : Départ" in line for line in lines),2)
            self.assertEqual(sum(line.startswith("Prise ·") for line in lines),2)
            self.assertEqual(plan["etapes"],before)
        for invalid in ("[1, 0] · Prendre « Première » auprès de Départ",
                        "Prendre « Première » auprès de Fin",
                        "Action particulière à faire avant le départ"):
            plan["etapes"][0]["actions_locales"][2]=invalid
            self.assertEqual(ACTIONS["automatic_dialogue_blocks"](*args)["blocs"],[])

    def test_editorial_objective_lines_must_be_complete_and_exact(self):
        for case in range(4):
            args=self.multiphase_fixture()
            card=args[0]["etapes"][0]
            card["actions_locales"]=[line for line in card["actions_locales"][1:]
                                    if not line.startswith("Journal · Étape ")]
            report=ACTIONS["automatic_dialogue_blocks"](*args)
            self.assertEqual(report["fiches_éditoriales_recoupées"],1)
            if case==0:
                card["actions_locales"][0]="[1, 0] · Parlez à Interlocuteur 1"
            elif case==1:
                card["actions_locales"].insert(1,"Faire une action spéciale")
            elif case==2:
                card["actions_locales"].pop(1)
            else:
                card["actions_locales"][0],card["actions_locales"][1]=card["actions_locales"][1],card["actions_locales"][0]
            self.assertEqual(ACTIONS["automatic_dialogue_blocks"](*args)["blocs"],[])

    def test_declared_preparation_is_reconciled_and_combined(self):
        args=self.item_fixture()
        for card in args[0]["etapes"]:
            card["actions_locales"].insert(0,"À préparer : 3 × Ressource")
        report=ACTIONS["automatic_dialogue_blocks"](*args)
        block,=report["blocs"]
        self.assertEqual(report["fiches_avec_préparatifs_recoupés"],2)
        self.assertEqual(block["actions"]["inventaire"]["stock_initial"],{50:6})
        self.assertEqual(block["actions"]["inventaire"]["stock_final"],{50:0})
        self.assertEqual(sum(a["text"]=="6 × Ressource" for stage in block["lecture"]
                             for a in stage["manual_sections"]["now"]),1)
        for invalid in ("À préparer : 2 × Ressource","À préparer : 4 × Ressource",
                        "À préparer : 3 × Autre objet","À préparer en chemin : 3 × Ressource"):
            args[0]["etapes"][0]["actions_locales"][0]=invalid
            self.assertEqual(ACTIONS["automatic_dialogue_blocks"](*args)["blocs"],[])

    def test_long_gap_is_optimized_in_both_profiles_but_never_across_opaque_card(self):
        from copy import deepcopy

        args=self.four_fixture(count=13)
        plan,data,baseline,geo=args[:4]
        for q in range(102,113):
            mid=q-98
            data["mapsinformation"][mid]=dict(worldMap=1,posX=mid-1,posY=0)
            data["quests"][q]["startPosition"][0]["mapId"]=mid
            data["questobjectives"][q+200]["mapId"]=mid
            geo["quêtes"][q]["départs"][0]["carte"]=mid
            geo["quêtes"][q]["phases"][0]["actions"][0]["lieu"]["carte"]=mid
            plan["etapes"][q-101]["actions_locales"][-1]=f"[{mid-1}, 0] · Parlez à Fin"
        baseline["quests"]=deepcopy(data["quests"])
        baseline["quest_objectives"]=deepcopy(data["questobjectives"])
        args[5]={mid:[n for n in (mid-1,mid+1) if n in data["mapsinformation"]]
                 for mid in data["mapsinformation"]}
        args[-1]=lambda q:list(plan["etapes"][q-101]["actions_locales"])
        optimize=ACTIONS["automatic_dialogue_blocks"]
        self.assertEqual(optimize(*args,maximum=4)["blocs"],[])
        render=run_path(str(ENGINE/"generer-guides-atlas.py"))["route_markdown"]
        for mode in ("succes","dofus"):
            plan["profil"]=mode
            before=deepcopy(plan["etapes"])
            report=optimize(*args)
            block,=report["blocs"]
            self.assertEqual(block["quêtes"],list(range(101,114)))
            self.assertEqual((report["visites_avant"],report["visites_retenues"]),(15,13))
            self.assertEqual(report["revisites_évitées"],2)
            self.assertEqual(report["blocs_larges_retenus"],1)
            self.assertEqual(report["taille_maximum_bloc_retenu"],13)
            self.assertEqual(block["actions"]["recherche"],"faisceau_borné")
            self.assertEqual(set(block["actions"]["taches_avant"]),set(block["actions"]["taches_retenues"]))
            result=render({**plan,"blocs_actions_ordonnes":report["blocs"]})
            self.assertIn("Fiches 1–13 — parcours mutualisé",result)
            self.assertIn("15 → 13 visites",result)
            self.assertNotIn("## Fiche 2 —",result)
            self.assertEqual(plan["etapes"],before)
        plan["etapes"][6]["pause_de_journal"]=101
        self.assertEqual(optimize(*args)["blocs"],[])


class CardinalActionSearchTests(unittest.TestCase):
    def test_global_nonoverlap_selection(self):
        select=ACTIONS["select_disjoint_blocks"]
        self.assertEqual(select([[(3,2,"A")],[(5,2,"B")],[],[(4,2,"C")],[]]),["B","C"])

    def test_show_then_give_cannot_be_reversed_with_same_stock(self):
        from app.modules.encyclopedia.services.adventure_route_engine import (
            ItemRequirement, RouteAction, RouteLocation,
        )
        actions,evidence=[],{}
        for q,mid,mode in ((1,5,"montrer"),(2,2,"donner")):
            start=f"{q}:prise"
            end=f"{q}:rendu"
            actions.extend([
                RouteAction(action_id=start,quest_id=q,title=start,kind="start",
                            location=RouteLocation(map_id=1),requires_active_quest=False,activates_quest=True),
                RouteAction(action_id=end,quest_id=q,title=end,kind="turn_in",
                            location=RouteLocation(map_id=mid),prerequisites_actions=frozenset({start}),
                            completes_quest=True,item_requirements=(ItemRequirement(9,"Ressource",5,False),))])
            evidence[start]={"carte":1}
            evidence[end]=dict(carte=mid,objet=9,quantite=5,usage_objet=mode)
        stock=ACTIONS["minimum_initial_stock"](actions,evidence)
        self.assertEqual(stock,{9:5})
        solve=ACTIONS["best_cardinal_sequence"]
        leg=lambda a,b:(abs(a-b),abs(a-b))
        best=solve(actions,evidence,stock,set(),leg)
        self.assertLess(best.index(actions[1]),best.index(actions[3]))
        self.assertEqual(ACTIONS["minimum_initial_stock"](best,evidence),stock)
        self.assertIsNone(solve(actions,evidence,{9:4},set(),leg))



class VisitObjectiveTests(unittest.TestCase):
    def chains(self, maps, *, parents=None):
        from app.modules.encyclopedia.services.adventure_route_engine import RouteAction, RouteLocation

        actions,evidence=[],{}
        for q,chain in enumerate(maps,1):
            previous=None
            for i,mid in enumerate(chain):
                ident=f"{q}:{i}"
                last=i==len(chain)-1
                actions.append(RouteAction(action_id=ident,quest_id=q,title=ident,
                    kind="start" if i==0 else "turn_in" if last else "dialogue",
                    location=RouteLocation(map_id=mid,x=mid,y=0),
                    requires_active_quest=i!=0,activates_quest=i==0,completes_quest=last,
                    prerequisites_actions=frozenset({previous} if previous else ()),
                    prerequisites_quests=frozenset((parents or {}).get(q,()) if i==0 else ())))
                evidence[ident]={"carte":mid}
                previous=ident
        return actions,evidence

    def test_fewer_visits_win_even_when_cardinal_distance_increases(self):
        actions,evidence=self.chains(((3,5,4),(4,4,2),(1,4,5)))
        origin,border=actions[0].location,actions[-1].location
        leg=lambda a,b:(abs(a-b),abs(a-b))
        solve=ACTIONS["best_cardinal_sequence"]
        count=ACTIONS["map_visits"]
        measure=ACTIONS["cardinal_measure"]
        result=solve(actions,evidence,{},set(),leg)
        self.assertEqual((count(actions,origin,border)["total"],count(result,origin,border)["total"]),(7,6))
        self.assertEqual((measure(actions,origin,border,leg),measure(result,origin,border,leg)),((10,10),(12,12)))
        self.assertEqual(set(a.action_id for a in result),set(a.action_id for a in actions))

    def test_missing_directed_leg_is_not_invented(self):
        actions,evidence=self.chains(((1,1,2),(1,1,3)))
        origin,border=actions[0].location,actions[-1].location
        solve=ACTIONS["best_cardinal_sequence"]
        count=ACTIONS["map_visits"]
        missing=lambda a,b:(0,0) if a==b else None
        limited=solve(actions,evidence,{},set(),missing)
        self.assertEqual(count(limited,origin,border)["total"],4)
        proved=solve(actions,evidence,{},set(),lambda a,b:(abs(a-b),abs(a-b)))
        self.assertEqual(count(proved,origin,border)["total"],3)
        self.assertIsNone(ACTIONS["cardinal_measure"](limited,origin,border,missing))

    def test_required_revisit_and_completion_order_are_preserved(self):
        actions,evidence=self.chains(((1,2),(1,2)),parents={2:{1}})
        result=ACTIONS["best_cardinal_sequence"](actions,evidence,{},set(),lambda a,b:(abs(a-b),abs(a-b)))
        self.assertEqual(result,actions)
        visits=ACTIONS["map_visits"](result,actions[0].location,actions[-1].location)
        self.assertEqual(visits,dict(total=4,distinctes=2,revisites=2,par_carte={1:2,2:2}))

    def test_fixed_entry_exit_and_exact_map_ids(self):
        from dataclasses import replace
        from app.modules.encyclopedia.services.adventure_route_engine import RouteLocation

        actions,_=self.chains(((1,2),(2,2)))
        actions=[replace(a,location=RouteLocation(map_id=a.location.map_id,x=0,y=0)) for a in actions]
        origin=actions[0].location
        count=ACTIONS["map_visits"]
        self.assertEqual(count(actions,origin,actions[-1].location),
                         dict(total=2,distinctes=2,revisites=0,par_carte={1:1,2:1}))
        self.assertEqual(count(actions,origin,origin),
                         dict(total=3,distinctes=2,revisites=1,par_carte={1:2,2:1}))

    def test_search_matches_exhaustive_visit_first_objective(self):
        import random

        rng=random.Random(458)
        solve=ACTIONS["best_cardinal_sequence"]
        count=ACTIONS["map_visits"]
        measure=ACTIONS["cardinal_measure"]
        leg=lambda a,b:(abs(a-b),abs(a-b))
        for _ in range(50):
            maps=tuple(tuple(rng.randint(1,5) for _ in range(3)) for _ in range(3))
            actions,evidence=self.chains(maps)
            origin,border=actions[0].location,actions[-1].location
            def enumerated(cursors,sequence):
                if cursors==(3,3,3):
                    yield sequence
                    return
                for i,n in enumerate(cursors):
                    if n<3:
                        yield from enumerated(cursors[:i]+(n+1,)+cursors[i+1:],
                                              (*sequence,actions[3*i+n]))
            def score(sequence):
                return count(sequence,origin,border)["revisites"],measure(sequence,origin,border,leg)[1]
            expected=min(map(score,enumerated((0,0,0),())))
            actual=solve(actions,evidence,{},set(),leg)
            self.assertEqual(score(actual),expected)

    def test_unindexed_original_connections_can_remove_revisits_in_both_profiles(self):
        args=list(AutomaticDialogueOrderTests().fixture())
        args[5]={}
        for mode in ("succes","dofus"):
            args[0]["profil"]=mode
            report=ACTIONS["automatic_dialogue_blocks"](*args)
            block,=report["blocs"]
            self.assertEqual(report["revisites_évitées"],2)
            self.assertEqual((report["visites_avant"],report["visites_retenues"]),(4,2))
            self.assertIsNone(report["gain_cardinal_minimum"])
            self.assertIsNone(report["gain_cardinal_documenté"])
            self.assertIsNone(block["nouveau_chemin_documenté"])
            self.assertEqual(block["actions"]["taches_retenues"],
                             ["101:prise","102:prise","101:objectif:301","102:objectif:302"])


    def test_twenty_four_chains_group_without_new_transport_and_are_deterministic(self):
        actions,evidence=self.chains(((1,2),)*24)
        solve=ACTIONS["best_cardinal_sequence"]
        count=ACTIONS["map_visits"]
        missing=lambda a,b:None
        before=actions[:]
        result=solve(actions,evidence,{},set(),missing)
        self.assertEqual(result,solve(actions,evidence,{},set(),missing))
        self.assertEqual(actions,before)
        self.assertEqual(len(result),48)
        self.assertEqual(len({a.action_id for a in result}),48)
        self.assertEqual([a.location.map_id for a in result],[1]*24+[2]*24)
        self.assertEqual(count(result,actions[0].location,actions[-1].location)["revisites"],0)

    def test_wide_keeps_required_revisits_and_stock(self):
        solve=ACTIONS["best_cardinal_sequence"]
        missing=lambda a,b:None
        actions,evidence=self.chains(((1,2),)*12,parents={q:{q-1} for q in range(2,13)})
        self.assertEqual(solve(actions,evidence,{},set(),missing),actions)
        actions,evidence=self.chains(((1,2),)*12)
        evidence[actions[1].action_id].update(objet=7,quantite=5,usage_objet="montrer")
        evidence[actions[-1].action_id].update(objet=7,quantite=5,usage_objet="donner")
        result=solve(actions,evidence,{7:5},set(),missing)
        self.assertLess(result.index(actions[1]),result.index(actions[-1]))
        self.assertIsNone(solve(actions,evidence,{7:4},set(),missing))

    def test_wide_shortlist_limits_work_and_distributes_windows(self):
        from app.modules.encyclopedia.services.adventure_route_engine import RouteCondition

        shortlist=ACTIONS["wide_window_candidates"]
        rows=[dict(quete=i+1,zone="Zone") for i in range(200)]
        facts=[(set(),RouteCondition(),{1,2},1,1,(1,2)) for _ in rows]
        windows,omitted=shortlist(facts,rows,24,1)
        self.assertEqual(len(windows),64)
        self.assertGreater(omitted,0)
        self.assertTrue(any(i>=176 for i,n in windows))
        self.assertTrue(all(5<=n<=24 for i,n in windows))
        self.assertEqual(shortlist(facts,rows,4,1),([],0))
        facts=facts[:13]
        rows=rows[:13]
        facts[6]=({13},RouteCondition(),{1,2},1,1,(1,2))
        windows,_=shortlist(facts,rows,24,1)
        self.assertTrue(windows)
        self.assertFalse(any(i<=6<i+n for i,n in windows))
        facts[6]=(set(),RouteCondition(min_level=10),{1,2},1,10,(1,2))
        windows,_=shortlist(facts,rows,24,1)
        self.assertFalse(any(i<6<i+n for i,n in windows))

    def test_wide_search_never_loses_reference_on_directed_partial_graph(self):
        import random

        rng=random.Random(458)
        solve=ACTIONS["best_cardinal_sequence"]
        count=ACTIONS["map_visits"]
        for _ in range(30):
            maps=[tuple(rng.randint(1,9) for _ in range(rng.randint(2,5)))
                  for _ in range(rng.randint(5,12))]
            actions,evidence=self.chains(maps)
            links={(i,j) for i in range(1,10) for j in range(1,10) if rng.random()<.25}
            def leg(i,j):
                return (abs(i-j),abs(i-j)) if (i,j) in links else None
            result=solve(actions,evidence,{},set(),leg)
            origin,border=actions[0].location,actions[-1].location
            self.assertEqual(set(result),set(actions))
            self.assertLessEqual(count(result,origin,border)["total"],count(actions,origin,border)["total"])
            done=set()
            for a in result:
                self.assertTrue(a.prerequisites_actions<=done)
                done.add(a.action_id)
            old=[a.location.map_id for a in actions]
            allowed=set(zip(old,old[1:]))|links
            path=[origin.map_id,*(a.location.map_id for a in result),border.map_id]
            self.assertTrue(all(a==b or (a,b) in allowed for a,b in zip(path,path[1:])))


    def test_adaptive_cursor_budget_and_long_chain_bounds(self):
        exact=ACTIONS["exact_action_search"]
        self.assertTrue(exact([6]*4))
        self.assertTrue(exact([12]*3))
        self.assertFalse(exact([12]*4))
        self.assertFalse(exact([2]*5))
        solve=ACTIONS["best_cardinal_sequence"]
        actions,evidence=self.chains(((1,)+(2,)*11,)*4)
        result=solve(actions,evidence,{},set(),lambda a,b:None)
        self.assertEqual(len(result),48)
        self.assertEqual(set(result),set(actions))
        self.assertEqual(ACTIONS["map_visits"](result,actions[0].location,actions[-1].location)["total"],2)
        for maps in (((1,)*13,(1,2)),((1,)*12,)*13):
            actions,evidence=self.chains(maps)
            with self.assertRaises(ValueError):
                solve(actions,evidence,{},set(),lambda a,b:None)

    def test_wide_window_respects_total_action_budget(self):
        from app.modules.encyclopedia.services.adventure_route_engine import RouteCondition

        rows=[dict(quete=i+1,zone="Zone") for i in range(24)]
        facts=[(set(),RouteCondition(),{1,2},1,1,(1,)+(2,)*11) for _ in rows]
        windows,_=ACTIONS["wide_window_candidates"](facts,rows,24,1)
        self.assertTrue(windows)
        self.assertEqual(max(n for _,n in windows),12)
        self.assertTrue(all(n*12<=144 for _,n in windows))


class DungeonGroupTests(unittest.TestCase):
    def test_shared_dungeon_rejects_a_candidate_drifted_from_the_active_objective(self):
        for mode in ("succes", "dofus"):
            for drift in ({"carte": 32}, {"genre": "dialogue"}, {"monstre": 80},
                          {"donjon": False}, {"quantite": 2}, {"consigne": "condition particulière"}):
                with self.subTest(mode=mode, drift=drift):
                    plan,native,baseline,compiled,candidates,fr=self.combat_fixture()
                    plan["profil"]=mode
                    objective=compiled["objectifs_expliqués"][101]
                    (objective if drift.keys() & {"carte","genre"} else objective["entités"]).update(drift)
                    result=DUNGEON["build"](native,baseline,compiled,candidates,plan,lambda r,k:r.get(k,[]),fr)
                    self.assertEqual(len(result["alternatives"]),1)
                    self.assertEqual([x["quête"] for x in result["alternatives"][0]["quêtes"]],[2,3])
                    self.assertEqual(result["non_regroupés"],{"objectif de combat partagé non recoupé":2})

    def pair(self,a,b,dungeon=7,room=31):
        return dict(donjon=dungeon,titre="Donjon",boss="Boss",monstre=8,
                    carte_entrée=21,position_entrée=[1,2],carte_boss=room,
                    clés=[{"id":42,"quantité":1,"nom":"Clé"}],trousseau_autorisé=True,
                    quêtes=[dict(quête=q,objectif_partagé=100+q,prise=q,
                                 carte_de_prise=21,prérequis=[]) for q in (a,b)],
                    niveau_requis=max(a,b),quantité_un_combat=max(a,b),combats_distincts=2)

    def test_triple_requires_all_three_consistent_pairs(self):
        from itertools import combinations
        f=DUNGEON["group_dungeon_pairs"]
        pairs=[self.pair(a,b) for a,b in combinations((1,2,3),2)]
        triple,=f(pairs)[3:]
        self.assertEqual([v["quête"] for v in triple["quêtes"]],[1,2,3])
        self.assertEqual(triple["quantité_un_combat"],3)
        self.assertEqual(f(pairs[:2]),pairs[:2])
        for change in (dict(carte_boss=32),dict(donjon=9),dict(clés=[]),dict(carte_sortie_recoupée=33)):
            other=[*pairs[:2],pairs[2]|change]
            self.assertEqual(f(other),other)
        other=[*pairs[:2],self.pair(2,3)]
        other[-1]["quêtes"][1]["prérequis"]=[1]
        self.assertEqual(f(other),other)

    def test_selection_maximises_fights_not_first_pair(self):
        f=DUNGEON["select_dungeon_groups"]
        options=[({1,2},1,"A"),({1,3},2,"B"),({2,4},2,"C")]
        self.assertEqual(f(options),(["B","C"],0))
        options.append(({1,2,3},2,"T"))
        self.assertEqual(f(options),(["T"],0))
        self.assertEqual(f([({i,i+1},1,i) for i in range(15)]),(list(range(0,15,2)),1))

    def test_exact_selection_matches_exhaustive_synthetic_search(self):
        import random
        from itertools import combinations
        rng=random.Random(44)
        for _ in range(50):
            options=[(set(pair),rng.randrange(1,10),i) for i,pair in enumerate(combinations(range(6),2)) if rng.random()<.45]
            options.extend((set(t),rng.randrange(1,10),20+i) for i,t in enumerate(combinations(range(6),3)) if rng.random()<.12)
            chosen,fallback=DUNGEON["select_dungeon_groups"](options)
            self.assertEqual(fallback,0)
            score=lambda picks:(sum(len(q)-1 for q,_,i in options if i in picks),-sum(s for _,s,i in options if i in picks))
            best=(0,0)
            for mask in range(1<<len(options)):
                used=set(); ids=[]
                for i,(q,_,ident) in enumerate(options):
                    if mask>>i&1:
                        if used&q:
                            break
                        used.update(q); ids.append(ident)
                else:
                    best=max(best,score(ids))
            self.assertEqual(score(chosen),best)


    def combat_fixture(self):
        from copy import deepcopy
        from itertools import combinations
        quests={q:dict(id=q,startCriterion="",startPosition=[dict(mapId=21,npcId=9)],
                       stepIds=[q+10]) for q in (1,2,3)}
        steps={q+10:dict(id=q+10,questId=q,objectiveIds=[100+q,200+q]) for q in quests}
        objectives={oid:dict(id=oid,stepId=q+10) for q in quests for oid in (100+q,200+q)}
        dungeon=dict(id=7,nameId=7,nom="Donjon test",minLevel=10,entranceMapId=21,exitMapId=33,
                     mapIds=[31,32],bosses=[8],requiredObjects=[dict(id=42,quantity=1)],availableOnKeyring=1)
        native=dict(quests=quests,queststeps=steps,questobjectives=objectives,
                    dungeons={7:dungeon},monsters={8:dict(nameId=8,nom="Boss")},
                    npcs={9:dict(nameId=9,nom="Gardien")},items={42:dict(nameId=42)},
                    mapsinformation={i:dict(posX=1,posY=2,subAreaId=5) for i in (21,31,32,33)},subareas={})
        baseline=deepcopy(dict(quests=quests,quest_steps=steps,quest_objectives=objectives,dungeons={7:dungeon}))
        compiled=dict(quêtes={q:dict(journal_relié=True,objectifs=[100+q,200+q]) for q in quests},
                      objectifs_expliqués={})
        for q in quests:
            compiled["objectifs_expliqués"][100+q]=dict(genre="combat",carte=31,titre="Vaincre Boss",
                                                       entités=dict(monstre=8,donjon=True,
                                                                    quantite=1,un_seul_combat=True))
            compiled["objectifs_expliqués"][200+q]=dict(genre="dialogue",carte=32,titre="Parler au Gardien",
                                                       entités=dict(pnj=9,nom_pnj="Gardien"))
        plan=dict(profil="succes",etapes=[dict(quete=q,nom=f"Quête {q}",
             actions_locales=["Donjon : Donjon test","Parlez au Gardien"],
             succes_donjons=[dict(id=500+q,avant=1)]) for q in quests])
        candidates=[dict(donjon=7,carte=31,monstre=8,idole=None,quantité_un_combat=1,
                    profils=["succes","dofus"],objectifs=[dict(quête=q,objectif=100+q) for q in pair])
                    for pair in combinations(quests,2)]
        fr={"7":"Donjon test","8":"Boss","9":"Gardien","42":"Clé"}
        return plan,native,baseline,compiled,candidates,fr

    def test_build_and_render_triple_or_fallback_to_pair(self):
        from copy import deepcopy
        plan,native,baseline,compiled,candidates,fr=self.combat_fixture()
        quests,steps,objectives=(native[k] for k in ("quests","queststeps","questobjectives"))
        brief=run_path(str(ENGINE/"compiler-briefings-combat.py"))
        build=DUNGEON["build"]
        for mode in ("succes","dofus"):
            plan["profil"]=mode
            original=deepcopy(plan)
            result=build(native,baseline,compiled,candidates,plan,lambda r,k:r.get(k) or [],fr)
            group,=result["plans"]
            self.assertEqual(len(group["quêtes"]),3)
            rows,proof,*_=brief["project"](plan,native,compiled,{"faits":{}},{"rappels":{}},result["alternatives"])
            shared,=proof["passages"]
            self.assertEqual(len(shared["objectifs_de_combat"]),3)
            self.assertEqual(len(shared["suites"]),2)
            self.assertEqual(plan,original)
            for before,after in zip(plan["etapes"],rows,strict=True):
                self.assertEqual(after["actions_locales"][1:],before["actions_locales"])
                self.assertEqual(after["succes_donjons"][0]["avant"],2)
            # If the third post-fight action cannot be verified, keep the first pair.
            other=deepcopy(compiled)
            other["objectifs_expliqués"][203]["carte"]=33
            _,proof,*_=brief["project"](plan,native,other,{"faits":{}},{"rappels":{}},result["alternatives"])
            shared,=proof["passages"]
            self.assertEqual([x["quête"] for x in shared["objectifs_de_combat"]],[1,2])
        # Replay only the proven entrance preparations, before the shared fight.
        for q,genre in ((1,"dialogue"),(2,"discover")):
            oid=300+q
            steps[q+10]["objectiveIds"].insert(0,oid)
            baseline["quest_steps"][q+10]["objectiveIds"].insert(0,oid)
            objectives[oid]=dict(id=oid,stepId=q+10)
            baseline["quest_objectives"][oid]=deepcopy(objectives[oid])
            compiled["quêtes"][q]["objectifs"].insert(0,oid)
            compiled["objectifs_expliqués"][oid]=dict(
                genre=genre,carte=21,titre=f"Préparation {q}")
        for mode in ("succes","dofus"):
            plan["profil"]=mode
            original=deepcopy(plan)
            result=build(native,baseline,compiled,candidates,plan,lambda r,k:r.get(k) or [],fr)
            rows,proof,*_=brief["project"](plan,native,compiled,{"faits":{}},{"rappels":{}},result["alternatives"])
            shared,=proof["passages"]
            self.assertEqual([x["quête"] for x in shared["objectifs_de_combat"]],[1,2,3])
            line=shared["indication"]
            self.assertLess(line.index("Préparation 1"),line.index("Préparation 2"))
            self.assertLess(line.index("Préparation 2"),line.index("Combat :"))
            self.assertIn("Si « Préparation 2 » est l’objectif actif",line)
            self.assertTrue(shared["état_du_personnage_non_vérifié"])
            self.assertEqual(plan,original)
            for before,after in zip(plan["etapes"],rows,strict=True):
                self.assertEqual(after["actions_locales"][1:],before["actions_locales"])
                self.assertEqual(after["succes_donjons"][0]["avant"],2)
            for change in ({"carte":33},{"genre":"item"},{"titre":"Autre"}):
                other=deepcopy(compiled)
                other["objectifs_expliqués"][302].update(change)
                _,proof,*_=brief["project"](plan,native,other,{"faits":{}},{"rappels":{}},result["alternatives"])
                shared,=proof["passages"]
                self.assertEqual([x["quête"] for x in shared["objectifs_de_combat"]],[1,3])
            # A different boss in an otherwise identical proposal cannot be replayed.
            bad=deepcopy(result["alternatives"])
            for p in bad:
                p["monstre"]=999
            _,proof,*_=brief["project"](plan,native,compiled,{"faits":{}},{"rappels":{}},bad)
            self.assertEqual(proof["passages"],[])
        # Three preparations may exceed the reader limit for a triple,
        # while the same native sequence remains readable in a pair.
        expanded_native=deepcopy(native)
        expanded_baseline=deepcopy(baseline)
        expanded=deepcopy(compiled)
        expanded_native["queststeps"][12]["objectiveIds"].insert(1,402)
        expanded_native["questobjectives"][402]=dict(id=402,stepId=12)
        expanded_baseline["quest_steps"][12]["objectiveIds"].insert(1,402)
        expanded_baseline["quest_objectives"][402]=dict(id=402,stepId=12)
        expanded["quêtes"][2]["objectifs"].insert(1,402)
        expanded["objectifs_expliqués"][402]=dict(
            genre="dialogue",carte=21,titre="Préparation finale 2")
        for mode in ("succes","dofus"):
            plan["profil"]=mode
            result=build(expanded_native,expanded_baseline,expanded,candidates,plan,lambda r,k:r.get(k) or [],fr)
            original=deepcopy((plan,expanded_native,expanded_baseline,expanded,result))
            rows,proof,*_=brief["project"](plan,expanded_native,expanded,{"faits":{}},{"rappels":{}},result["alternatives"])
            shared,=proof["passages"]
            self.assertEqual([x["quête"] for x in shared["objectifs_de_combat"]],[1,2])
            self.assertEqual(proof["limites"]["capacité_du_lecteur"],1)
            line=shared["indication"]
            self.assertLessEqual(len(line),1000)
            self.assertLess(line.index("Préparation 2"),line.index("Préparation finale 2"))
            self.assertLess(line.index("Préparation finale 2"),line.index("Combat :"))
            self.assertEqual(rows[2],plan["etapes"][2])
            self.assertEqual((plan,expanded_native,expanded_baseline,expanded,result),original)
            drifted=deepcopy(expanded)
            drifted["quêtes"][2]["objectifs"][:2]=[402,302]
            _,proof,*_=brief["project"](plan,expanded_native,drifted,{"faits":{}},{"rappels":{}},result["alternatives"])
            shared,=proof["passages"]
            self.assertEqual([x["quête"] for x in shared["objectifs_de_combat"]],[1,3])
        # A mandatory higher floor is carried into the grouped visit.
        plan["etapes"][2]["niveau_requis"]=20
        result=build(native,baseline,compiled,candidates,plan,lambda r,k:r.get(k) or [],fr)
        self.assertEqual(result["plans"][0]["niveau_requis"],20)
        plan["etapes"][2]["conditions_a_verifier"]=["PG=1"]
        result=build(native,baseline,compiled,candidates,plan,lambda r,k:r.get(k) or [],fr)
        self.assertEqual([e["quête"] for e in result["plans"][0]["quêtes"]],[1,2])


    def test_shared_exit_preserves_whole_tail_and_never_reenters_dungeon(self):
        from copy import deepcopy

        plan,native,baseline,compiled,candidates,fr=self.combat_fixture()
        plan["etapes"]=plan["etapes"][:2]
        candidates=candidates[:1]
        records=compiled["objectifs_expliqués"]
        def post(q,oid,mid,kind="dialogue"):
            typ=4 if kind=="discover" else 1
            step=native["queststeps"][q+10]
            step["questId"]=q
            if oid not in step["objectiveIds"]:
                step["objectiveIds"].append(oid)
                compiled["quêtes"][q]["objectifs"].append(oid)
            baseline["quest_steps"][q+10]=deepcopy(step)
            raw=dict(id=oid,stepId=q+10,typeId=typ,mapId=mid,
                     parameters=dict(numParams=1,parameter0=19 if typ==4 else 9,dungeonOnly=0))
            native["questobjectives"][oid]=raw
            baseline["quest_objectives"][oid]=deepcopy(raw)
            records[oid]=dict(type=typ,genre=kind,carte=mid,titre=f"Objectif {oid}",
                              entités=dict(libelle_natif=19) if typ==4 else dict(pnj=9,nom_pnj="Gardien"))
        post(1,201,33)
        post(2,202,32)
        post(2,402,33,"discover")
        brief=run_path(str(ENGINE/"compiler-briefings-combat.py"))
        def generate():
            return DUNGEON["build"](native,baseline,compiled,candidates,plan,lambda r,k:r.get(k) or [],fr)
        def project(p):
            return brief["project"](plan,native,compiled,{"faits":{}},{"rappels":{}},p)
        for mode in ("succes","dofus"):
            plan["profil"]=mode
            before=deepcopy((plan,native,baseline,compiled))
            p,=generate()["plans"]
            rows,proof,*_=project([p])
            shared,=proof["passages"]
            self.assertEqual([x["objectif"] for x in shared["après"]],[202,201,402])
            self.assertEqual([bool(x.get("après_sortie")) for x in shared["après"]],[False,True,True])
            line=shared["indication"]
            self.assertLess(line.index("Objectif 202"),line.index("Objectif 201"))
            self.assertLess(line.index("Objectif 201"),line.index("Objectif 402"))
            self.assertIn("découvre cette carte sur la carte 33",line)
            self.assertTrue(shared["état_du_personnage_non_vérifié"])
            self.assertLessEqual(len(line),1000)
            for original,row in zip(plan["etapes"],rows,strict=True):
                self.assertEqual(row["actions_locales"][1:],original["actions_locales"])
            forged=deepcopy(p)
            forged["quêtes"][1]["après"].pop()
            self.assertEqual(project([forged])[1]["passages"],[])
            self.assertEqual((plan,native,baseline,compiled),before)
        post(1,401,32)  # Return to an interior room after exiting.
        p,=generate()["plans"]
        self.assertEqual(project([p])[1]["passages"],[])

    def test_shared_exit_objectives_follow_interior_actions_and_exact_native_exit(self):
        from copy import deepcopy

        plan,native,baseline,compiled,candidates,fr=self.combat_fixture()
        plan["etapes"]=plan["etapes"][:2]
        candidates=candidates[:1]
        records=compiled["objectifs_expliqués"]
        for q,mid in ((1,32),(2,33)):
            oid=200+q
            native["queststeps"][q+10]["questId"]=q
            baseline["quest_steps"][q+10]["questId"]=q
            native["questobjectives"][oid].update(typeId=1,mapId=mid,
                                                parameters=dict(numParams=1,parameter0=9,dungeonOnly=0))
            baseline["quest_objectives"][oid]=deepcopy(native["questobjectives"][oid])
            records[oid].update(type=1,carte=mid,titre=f"Parler après le combat {q}")
        build=DUNGEON["build"]
        brief=run_path(str(ENGINE/"compiler-briefings-combat.py"))
        def generate(old=baseline):
            return build(native,old,compiled,candidates,plan,lambda r,k:r.get(k) or [],fr)
        def project(options,table=native,journal=compiled):
            return brief["project"](plan,table,journal,{"faits":{}},{"rappels":{}},options)
        for mode in ("succes","dofus"):
            plan["profil"]=mode
            before=deepcopy((plan,native,baseline,compiled))
            result=generate()
            proposal,=result["plans"]
            self.assertEqual(proposal["carte_sortie_recoupée"],33)
            rows,proof,*_=project(result["alternatives"])
            shared,=proof["passages"]
            self.assertEqual(shared["carte_sortie_recoupée"],33)
            self.assertEqual([p["objectif"] for p in shared["après"]],[201,202])
            self.assertNotIn("après_sortie",shared["après"][0])
            self.assertTrue(shared["après"][1]["après_sortie"])
            line=shared["indication"]
            self.assertLess(line.index("avant de quitter le donjon"),line.index("après les objectifs intérieurs et la sortie"))
            self.assertIn("sur la carte 33",line)
            for original,row in zip(plan["etapes"],rows,strict=True):
                self.assertEqual(row["actions_locales"][1:],original["actions_locales"])
                self.assertEqual(row["succes_donjons"][0]["avant"],2)
            again,*_=brief["project"]({**plan,"etapes":rows},native,compiled,
                    {"faits":{}},{"rappels":{}},result["alternatives"])
            self.assertEqual(again,rows)
            with self.assertRaises(ValueError):
                DUNGEON["render"](deepcopy(plan),[proposal])
            for change in ("missing","exit","actor","map","type","dungeon_only","interior","journal"):
                bad_native,bad_proposal=deepcopy((native,proposal))
                raw=bad_native["questobjectives"][202]
                if change=="missing":
                    del bad_proposal["carte_sortie_recoupée"]
                elif change=="exit":
                    bad_native["dungeons"][7]["exitMapId"]=21
                elif change=="actor":
                    raw["parameters"]["parameter0"]=10
                elif change=="map":
                    raw["mapId"]=21
                elif change=="type":
                    raw["typeId"]=9
                elif change=="dungeon_only":
                    raw["parameters"]["dungeonOnly"]=1
                elif change=="interior":
                    bad_native["dungeons"][7]["mapIds"].append(33)
                else:
                    bad_native["queststeps"][12]["objectiveIds"].reverse()
                with self.subTest(mode=mode,change=change):
                    self.assertEqual(project([bad_proposal],bad_native)[1]["passages"],[])
            wrong=deepcopy(baseline)
            wrong["dungeons"][7]["exitMapId"]=21
            candidate,=generate(wrong)["plans"]
            self.assertNotIn("carte_sortie_recoupée",candidate)
            self.assertEqual(project([candidate])[1]["passages"],[])
            changed=deepcopy(compiled)
            changed["objectifs_expliqués"][202]["titre"]="Autre retour"
            self.assertEqual(project([proposal],journal=changed)[1]["passages"],[])
            self.assertEqual((plan,native,baseline,compiled),before)

    def test_exterior_pickup_requires_same_map_or_proved_cardinal_route(self):
        from copy import deepcopy
        plan,native,baseline,compiled,candidates,fr=self.combat_fixture()
        plan["etapes"]=plan["etapes"][:2]
        candidates=candidates[:1]
        for mid,x,y in ((11,0,0),(12,1,0),(21,2,0),(14,0,1)):
            native["mapsinformation"][mid]=dict(posX=x,posY=y,worldMap=1,subAreaId=5)
        for q,mid in ((1,11),(2,12)):
            for table in (native,baseline):
                table["quests"][q]["startPosition"][0]["mapId"]=mid
        route=run_path(str(ENGINE/"indexer-sorties-cartes.py"))["route"]
        links={11:[dict(destination=12),dict(destination=14)],
               12:[dict(destination=11),dict(destination=21)],
               14:[dict(destination=11)],21:[dict(destination=12)]}
        walk=lambda a,b:route(links,a,b)
        brief=run_path(str(ENGINE/"compiler-briefings-combat.py"))
        build=DUNGEON["build"]
        def compile_plan(graph=None):
            return build(native,baseline,compiled,candidates,plan,lambda r,k:r.get(k) or [],fr,
                         cardinal_route=graph)
        def project(proposals,graph=None,source=native):
            return brief["project"](plan,source,compiled,{"faits":{}},{"rappels":{}},proposals,
                                    cardinal_route=graph)
        for mode in ("succes","dofus"):
            plan["profil"]=mode
            before=deepcopy((plan,native,baseline,compiled))
            refused=compile_plan()
            self.assertEqual(refused["plans"],[])
            self.assertEqual(refused["non_regroupés"],
                             {"prise extérieure sans trajet cardinal commun recoupé":1})
            result=compile_plan(walk)
            proposal,=result["plans"]
            self.assertEqual(proposal["trajet_de_prise"],[11,12,21])
            rows,proof,*_=project(result["alternatives"],walk)
            shared,=proof["passages"]
            self.assertEqual(shared["trajet_de_prise"],[11,12,21])
            self.assertEqual(shared["ancre"],0)
            self.assertIn("carte 12",shared["indication"])
            self.assertIn("avant de rejoindre le donjon",shared["indication"])
            self.assertTrue(shared["état_du_personnage_non_vérifié"])
            for original,row in zip(plan["etapes"],rows,strict=True):
                self.assertEqual(row["actions_locales"][1:],original["actions_locales"])
                self.assertEqual(row["succes_donjons"][0]["avant"],2)
            again,*_=brief["project"]({**plan,"etapes":rows},native,compiled,
                    {"faits":{}},{"rappels":{}},result["alternatives"],cardinal_route=walk)
            self.assertEqual(again,rows)
            self.assertEqual(project(result["alternatives"])[1]["passages"],[])
            bad=deepcopy(proposal)
            bad["trajet_de_prise"]=[11,21]
            self.assertEqual(project([bad],walk)[1]["passages"],[])
            moved=deepcopy(native)
            moved["quests"][2]["startPosition"][0]["mapId"]=14
            self.assertEqual(project([proposal],walk,moved)[1]["passages"],[])
            renamed=deepcopy(native)
            renamed["npcs"][19]=deepcopy(renamed["npcs"][9])
            renamed["quests"][2]["startPosition"][0]["npcId"]=19
            self.assertEqual(project([proposal],walk,renamed)[1]["passages"],[])
            with self.assertRaises(ValueError):
                DUNGEON["render"](deepcopy(plan),[proposal])
            self.assertEqual((plan,native,baseline,compiled),before)
            # A common path cannot waive a launch prerequisite or condition.
            for criterion in ("Qf=1","Qf=999","PG=2"):
                for table in (native,baseline):
                    table["quests"][2]["startCriterion"]=criterion
                with self.subTest(mode=mode,criterion=criterion):
                    self.assertEqual(compile_plan(walk)["plans"],[])
            for table in (native,baseline):
                table["quests"][2]["startCriterion"]="PL>=40&PZ=1"
            gated,=compile_plan(walk)["plans"]
            self.assertEqual(gated["niveau_requis"],40)
            self.assertTrue(gated["quêtes"][1]["abonnement"])
            rows,proof,*_=project([gated],walk)
            guarded,=proof["passages"]
            self.assertIn("niveau 40",guarded["indication"])
            self.assertIn("Abonnement requis",guarded["indication"])
            for table in (native,baseline):
                table["quests"][2]["startCriterion"]=""
            self.assertEqual((plan,native,baseline,compiled),before)
            # A detour through a side map is not equivalent to the shortest known path.
            for table in (native,baseline):
                table["quests"][2]["startPosition"][0]["mapId"]=14
            self.assertEqual(compile_plan(walk)["plans"],[])
            for table in (native,baseline):
                table["quests"][2]["startPosition"][0]["mapId"]=11
            same,=compile_plan()["plans"]
            self.assertEqual(same["trajet_de_prise"],[11])
            self.assertEqual(len(project([same])[1]["passages"]),1)
            for table in (native,baseline):
                table["quests"][2]["startPosition"][0]["mapId"]=12
        self.assertIsNone(DUNGEON["pickup_path"](11,12,21,walk,{12}))
        self.assertEqual(DUNGEON["pickup_path"](11,21,21),[])


    def test_shared_dungeon_preparations_on_pickup_maps_follow_native_order(self):
        from copy import deepcopy

        plan,native,baseline,compiled,candidates,fr=self.combat_fixture()
        plan["etapes"]=plan["etapes"][:2]
        candidates=candidates[:1]
        for mid,x in ((11,0),(12,1),(21,2)):
            native["mapsinformation"][mid]=dict(posX=x,posY=0,worldMap=1,subAreaId=5)
        for q,mid in ((1,11),(2,12)):
            for table in (native,baseline):
                table["quests"][q]["startPosition"][0]["mapId"]=mid
            oid=300+q
            native["queststeps"][q+10]["objectiveIds"].insert(0,oid)
            baseline["quest_steps"][q+10]["objectiveIds"].insert(0,oid)
            native["questobjectives"][oid]=dict(id=oid,stepId=q+10)
            baseline["quest_objectives"][oid]=deepcopy(native["questobjectives"][oid])
            compiled["quêtes"][q]["objectifs"].insert(0,oid)
            compiled["objectifs_expliqués"][oid]=dict(genre="dialogue",carte=mid,titre=f"Préparation {q}")
        route=run_path(str(ENGINE/"indexer-sorties-cartes.py"))["route"]
        links={11:[dict(destination=12)],12:[dict(destination=11),dict(destination=21)],
               21:[dict(destination=12)]}
        walk=lambda a,b:route(links,a,b)
        brief=run_path(str(ENGINE/"compiler-briefings-combat.py"))
        def build(graph=walk):
            return DUNGEON["build"](native,baseline,compiled,candidates,plan,
                                   lambda r,k:r.get(k) or [],fr,cardinal_route=graph)
        def project(options,source=compiled,graph=walk):
            return brief["project"](plan,native,source,{"faits":{}},{"rappels":{}},options,
                                    cardinal_route=graph)
        for mode in ("succes","dofus"):
            plan["profil"]=mode
            before=deepcopy((plan,native,baseline,compiled))
            result=build()
            proposal,=result["plans"]
            self.assertEqual(proposal["trajet_de_prise"],[11,12,21])
            self.assertEqual([v["préparatifs_sur_prise"] for v in proposal["quêtes"]],
                [[dict(objectif=301,carte=11,genre="dialogue",action="Préparation 1")],
                 [dict(objectif=302,carte=12,genre="dialogue",action="Préparation 2")]])
            rows,proof,*_=project(result["alternatives"])
            shared,=proof["passages"]
            line=shared["indication"]
            self.assertEqual(shared["ancre"],0)
            self.assertLess(line.index("Préparation 1"),line.index("prends aussi"))
            self.assertLess(line.index("prends aussi"),line.index("Préparation 2"))
            self.assertLess(line.index("Préparation 2"),line.index("Combat :"))
            self.assertIn("fais-le sur la carte 11 avant de partir",line)
            self.assertIn("fais-le sur la carte 12 avant de partir",line)
            self.assertEqual([v["objectif"] for v in shared["préparatifs_sur_prise"]],[301,302])
            self.assertTrue(shared["état_du_personnage_non_vérifié"])
            self.assertLessEqual(len(line),1000)
            for original,row in zip(plan["etapes"],rows,strict=True):
                self.assertEqual(row["actions_locales"][1:],original["actions_locales"])
                self.assertEqual(row["succes_donjons"][0]["avant"],2)
            again,*_=brief["project"]({**plan,"etapes":rows},native,compiled,
                    {"faits":{}},{"rappels":{}},result["alternatives"],cardinal_route=walk)
            self.assertEqual(again,rows)
            for field,value in (("carte",21),("genre","item"),("genre","discover"),("titre","Autre")):
                drifted=deepcopy(compiled)
                drifted["objectifs_expliqués"][301][field]=value
                self.assertEqual(project([proposal],drifted)[1]["passages"],[])
            forged=deepcopy(proposal)
            del forged["quêtes"][0]["préparatifs_sur_prise"]
            self.assertEqual(project([forged])[1]["passages"],[])
            self.assertEqual((plan,native,baseline,compiled),before)
            # If the second launch is at the entrance, still warn at departure
            # about the first quest's exact preparation, without a new route claim.
            for table in (native,baseline):
                table["quests"][2]["startPosition"][0]["mapId"]=21
            compiled["objectifs_expliqués"][302]["carte"]=21
            near,=build(None)["plans"]
            self.assertNotIn("trajet_de_prise",near)
            _,proof,*_=project([near],graph=None)
            shared,=proof["passages"]
            self.assertEqual(shared["ancre"],0)
            self.assertIn("Puis rejoins l’entrée",shared["indication"])
            self.assertIn("fais-le à l’entrée",shared["indication"])
            with self.assertRaises(ValueError):
                DUNGEON["render"](deepcopy(plan),[near])
            for table in (native,baseline):
                table["quests"][2]["startPosition"][0]["mapId"]=12
            compiled["objectifs_expliqués"][302]["carte"]=12
        anchors=DUNGEON["preparation_anchors"]
        records={1:dict(genre="dialogue",carte=11,titre="Départ"),
                 2:dict(genre="discover",carte=21,titre="Entrée"),
                 3:dict(genre="dialogue",carte=12,titre="Autre carte")}
        self.assertEqual([r["objectif"] for r in anchors(records,[1,2],11,21)],[1,2])
        self.assertIsNone(anchors(records,[2,1],11,21))
        self.assertIsNone(anchors(records,[1,3],11,21))
        self.assertIsNone(anchors(records,[1],11,21,{11}))
        self.assertIsNone(anchors(records,[1,1],11,21))
        self.assertIsNone(anchors(records,[True],11,21))
        # Two missing native rows must never compare as matching evidence.
        native["questobjectives"].pop(301)
        baseline["quest_objectives"].pop(301)
        self.assertEqual(build()["plans"],[])

    def test_exterior_preparation_keeps_pairs_but_not_unproved_triple(self):
        from copy import deepcopy
        plan,native,baseline,compiled,candidates,fr=self.combat_fixture()
        native["mapsinformation"][11]=dict(posX=0,posY=2,subAreaId=5)
        for table in (native,baseline):
            table["quests"][1]["startPosition"][0]["mapId"]=11
        native["queststeps"][11]["objectiveIds"].insert(0,301)
        baseline["quest_steps"][11]["objectiveIds"].insert(0,301)
        native["questobjectives"][301]=dict(id=301,stepId=11)
        baseline["quest_objectives"][301]=deepcopy(native["questobjectives"][301])
        compiled["quêtes"][1]["objectifs"].insert(0,301)
        brief=run_path(str(ENGINE/"compiler-briefings-combat.py"))
        for mode in ("succes","dofus"):
            plan["profil"]=mode
            for mid,expected in ((21,3),(11,2)):
                with self.subTest(mode=mode,map=mid):
                    compiled["objectifs_expliqués"][301]=dict(
                        genre="dialogue",carte=mid,titre="Préparation 1")
                    before=deepcopy((plan,native,baseline,compiled))
                    result=DUNGEON["build"](native,baseline,compiled,candidates,
                                            plan,lambda r,k:r.get(k) or [],fr)
                    group,=result["plans"]
                    self.assertEqual(len(group["quêtes"]),expected)
                    self.assertEqual(len(result["alternatives"]),4 if expected==3 else 3)
                    rows,proof,*_=brief["project"](plan,native,compiled,{"faits":{}},
                                                   {"rappels":{}},result["alternatives"])
                    shared,=proof["passages"]
                    self.assertEqual([x["quête"] for x in shared["objectifs_de_combat"]],
                                     list(range(1,expected+1)))
                    self.assertEqual((plan,native,baseline,compiled),before)
                    if expected==2:
                        self.assertEqual(rows[2],plan["etapes"][2])
                        self.assertEqual(shared["ancre"],0)
                        self.assertIn("fais-le sur la carte 11 avant de partir",shared["indication"])
                        self.assertEqual(rows[2]["succes_donjons"][0]["avant"],1)

    def test_pickup_path_checks_shortest_documented_route_on_all_four_map_graphs(self):
        from itertools import combinations, permutations

        nodes=(1,2,3,4)
        possible=list(combinations(nodes,2))
        route=run_path(str(ENGINE/"indexer-sorties-cartes.py"))["route"]
        pickup=DUNGEON["pickup_path"]
        # The independent oracle enumerates simple walks, not the BFS used
        # by the production cardinal router. All 64 undirected graphs include
        # disconnected, branching, cyclic and competing shortest paths.
        def shortest(edges,a,b):
            paths=[(a,*middle,b) for n in range(len(nodes)-1)
                   for middle in permutations([x for x in nodes if x not in (a,b)],n)
                   if all(tuple(sorted((u,v))) in edges
                          for u,v in zip((a,*middle),(*middle,b)))]
            return min((len(p)-1 for p in paths),default=None)

        for mask in range(1<<len(possible)):
            edges={pair for i,pair in enumerate(possible) if mask&(1<<i)}
            links={a:[dict(destination=b) for b in nodes
                      if tuple(sorted((a,b))) in edges] for a in nodes}
            walk=lambda a,b:route(links,a,b)
            for first,later,entrance in permutations(nodes,3):
                direct,prefix,suffix=(shortest(edges,a,b) for a,b in (
                    (first,entrance),(first,later),(later,entrance)))
                expected=(None not in (direct,prefix,suffix) and direct==prefix+suffix)
                result=pickup(first,later,entrance,walk)
                with self.subTest(mask=mask,first=first,later=later,entrance=entrance):
                    self.assertEqual(result is not None,expected)
                    if expected:
                        self.assertEqual((result[0],result[-1],len(result)-1),
                                         (first,entrance,direct))
                        self.assertIn(later,result[1:-1])
                        self.assertEqual(len(result),len(set(result)))
                        self.assertTrue(all(tuple(sorted((a,b))) in edges
                                            for a,b in zip(result,result[1:])))
                        self.assertIsNone(pickup(first,later,entrance,walk,{later}))


class ReferenceOrderTests(unittest.TestCase):
    def test_ready_level_bands_and_launch_floors_precede_reference_and_geography(self):
        def step(q, parents=()):
            return dict(type="quest",entity_id=q,prerequisites=[
                dict(type="quest",entity_id=p) for p in parents])
        guides={"dofus_test":dict(title="Parcours",reward_item_id=42,
            sections=[dict(steps=[step(1),step(2),step(3),step(4),step(5,[4]),step(6)])])}
        quests={str(q):dict(name=f"Q{q}",source_meta=dict(level=level,zone=zone))
                for q,level,zone in ((1,"10","A"),(2,"10","B"),(3,"11","A"),
                                     (4,"20","B"),(5,"5","A"),(6,"","B"))}
        canon={str(q):dict(niveau=floor,pre=[],conditions=[],evenement=False)
               for q,floor in ((1,10),(2,1),(3,1),(4,20),(5,1))}
        reference={4:1,3:2,1:3,2:4,6:5,5:6}
        for mode in ("succes","dofus"):
            for strategy in range(8):
                with self.subTest(profile=mode,strategy=strategy):
                    plan=OPT["generate"](guides,quests,{},mode,1,strategy=strategy,
                                         canon=canon,reference=reference)
                    # Q5 is lower-level but cannot start before its parent Q4.
                    self.assertEqual([r["quete"] for r in plan["etapes"]],[2,1,3,4,5,6])
                    self.assertEqual(plan["bloquees"],{})
        # At a higher starting level, both unconditional floors are already
        # satisfied; keep the reference priority among that accessible band.
        self.assertEqual(OPT["progression_priority"](
            dict(niveau_indicatif=10,niveau_requis=1),20),(0,20))
        self.assertEqual(OPT["progression_priority"](
            dict(niveau_indicatif=10,niveau_requis=10),20),(0,20))
        for value in (None,0,201,True,"10"):
            self.assertIsNone(OPT["progression_band"](dict(niveau_indicatif=value),1))

    def test_zone_relocation_cannot_cross_launch_floor_or_unknown_level(self):
        # Without a launch-floor barrier, A/B/A would favor one zone visit.
        for barrier in (dict(niveau_indicatif=10,niveau_requis=10),
                        dict(niveau_indicatif=None,niveau_requis=1),
                        dict(niveau_indicatif=10,niveau_requis=1,conditions_a_verifier=["X"])):
            rows=[dict(quete=1,zone="A",niveau_indicatif=10,niveau_requis=1,guides=[]),
                  dict(quete=2,zone="B",guides=[],**barrier),
                  dict(quete=3,zone="A",niveau_indicatif=10,niveau_requis=1,guides=[])]
            edges={q:set() for q in (1,2,3)}
            for mode in ("succes","dofus"):
                self.assertEqual(OPT["improve"](rows,edges,1,mode)[0],rows)
            self.assertEqual(OPT["joint_visits"](rows,edges,1),rows)

    def test_staged_zone_solver_uses_the_staged_canonical_engine(self):
        # The public offline entry point copies the engine into a temporary
        # directory. Lazy loading must not depend on the repository cwd or
        # on native source data and must resolve the staged sibling.
        with tempfile.TemporaryDirectory() as raw:
            sources=Path(raw)
            with staging(sources) as engine:
                opt=run_path(str(engine/"optimiser.py"))
                rows=[dict(quete=i,zone=z,niveau_indicatif=10)
                      for i,z in enumerate(("A","B","A","B"),1)]
                self.assertEqual(opt["_window_solver"].cache_info().misses,0)
                for parents,expected in (({},[1,3,2,4]),({3:{2}},[2,4,1,3])):
                    result=opt["joint_visits"](rows,parents,1)
                    self.assertEqual([r["quete"] for r in result],expected)
                solver=opt["_window_solver"]()
                self.assertEqual(Path(solver.__code__.co_filename).resolve(),
                                 (engine/"optimiser-ordre-quetes.py").resolve())
                self.assertEqual(opt["_window_solver"].cache_info().misses,1)
            self.assertEqual(list(sources.iterdir()),[])

    def test_joint_zone_windows_keep_exact_ties_dependencies_and_boundaries(self):
        from copy import deepcopy

        optimize=OPT["joint_visits"]
        for zones,parents,expected in (
            (["A","B","A","B"],{},[1,3,2,4]),
            (["A","B","A","B"],{3:{2}},[2,4,1,3]),
            (["A","B","A","B","A"],{},[1,3,5,2,4]),
            (["A","B",None,"A","B","A"],{},[2,1,3,4,6,5]),
        ):
            with self.subTest(zones=zones,parents=parents):
                rows=[dict(quete=i,zone=zone,niveau_indicatif=10)
                      for i,zone in enumerate(zones,1)]
                before=deepcopy(rows)
                result=optimize(rows,parents,1)
                self.assertEqual([r["quete"] for r in result],expected)
                self.assertEqual(rows,before)
                self.assertEqual({id(r) for r in result},{id(r) for r in rows})
                self.assertLessEqual(OPT["route_score"](result),OPT["route_score"](rows))
        # Equal-zone runs, different level floors and guarded cards cannot
        # be moved merely to find a cheaper geographic arrangement.
        rows=[dict(quete=i,zone=z,niveau_indicatif=lvl,niveau_requis=req,
                   conditions_a_verifier=conditions)
              for i,(z,lvl,req,conditions) in enumerate(
                  (("A",10,1,[]),("B",10,2,[]),("A",10,1,["X"]),
                   ("B",20,1,[]),("A",10,1,[])),1)]
        self.assertEqual(optimize(rows,{},1),rows)
        self.assertIs(OPT["_window_solver"](),OPT["_window_solver"]())
        for maximum in (1,9):
            with self.assertRaises(ValueError):
                optimize(rows,{},1,maximum=maximum)

    def test_reference_excludes_ambiguous_optional_and_event_occurrences(self):
        def step(q, **kw):
            return dict(type="quest",entity_id=q,**kw)
        guide=dict(id="guide_complet",generation_source="synthetic",sections=[
            dict(steps=[step(1),step(2,optional=True),step(3),step(3),step(724),
                        step(4,relation="context"),step(5),step(6)])])
        self.assertEqual(OPT["reference_order"](guide,{"6":{"name":"Vulkania"}}),{1:1,5:7})
        self.assertEqual(OPT["reference_order"](dict(guide,id="unrelated"),{}),{})

    def test_required_predecessors_follow_earliest_reference_goal(self):
        order=OPT["reference_priorities"]({3:1,4:2},{1,2,3,4,5},{3:{2},2:{1},4:{1}})
        self.assertEqual(order,{3:1,2:1,1:1,4:2})
        self.assertEqual(OPT["reference_stats"]([{"quete":q} for q in (4,1,3)],{3:1,4:2}),
                         dict(fiches_référencées=2,fiches_hors_référence=1,paires_comparables=1,inversions=1))

    def test_reference_order_and_dependencies_survive_all_strategies_without_xp_bias(self):
        def step(q, parents=()):
            return dict(type="quest",entity_id=q,prerequisites=[
                dict(type="quest",entity_id=p) for p in parents])
        guides={"dofus_test":dict(title="Parcours",reward_item_id=42,
                 sections=[dict(steps=[step(10),step(20),step(30,[10]),step(40)])])}
        quests={str(q):dict(name=f"Q{q}",source_meta=dict(level="10",
                 zone="A" if q in (10,20,40) else "B"),rewards=[f"{q*100} XP"])
                for q in (10,20,30,40)}
        reference={30:1,20:2}
        alternate={q:r|{"rewards":[f"{1000000-int(q)*1000} XP"]} for q,r in quests.items()}
        for mode in ("succes","dofus"):
            for strategy in range(8):
                with self.subTest(mode=mode,strategy=strategy):
                    def run(qs):
                        return OPT["generate"](guides,qs,{},mode,1,strategy=strategy,reference=reference)
                    p=run(quests)
                    ids=[r["quete"] for r in p["etapes"]]
                    self.assertEqual(set(ids),{10,20,30,40})
                    self.assertLess(ids.index(10),ids.index(30))
                    self.assertLess(ids.index(30),ids.index(20))
                    self.assertEqual(ids,[r["quete"] for r in run(alternate)["etapes"]])
                    self.assertEqual(next(r for r in p["etapes"] if r["quete"]==20)["ordre_avant"],[])


    def test_equivalent_strategies_are_generated_only_once(self):
        initial=run_path(str(ENGINE/"generer-guides-atlas.py"))["initial"]
        calls=[]
        def generate(*args, **kwargs):
            calls.append(kwargs["strategy"])
            return OPT["generate"](*args, **kwargs)
        opt=dict(OPT,generate=generate)
        steps=[dict(type="quest",entity_id=q,prerequisites=[
            dict(type="quest",entity_id=p) for p in parents])
            for q,parents in ((10,()),(20,()),(30,(10,)),(40,()),(50,(30,)),(60,()))]
        guides={"dofus_test":dict(title="Parcours",reward_item_id=42,sections=[dict(steps=steps)])}
        quests={str(q):dict(name=f"Q{q}",source_meta=dict(level=level,zone=zone))
                for q,level,zone in ((10,"10","A"),(20,"10","B"),(30,"10","A"),
                                     (40,"10",""),(50,"20","B"),(60,"10","B"))}
        for mode in ("succes","dofus"):
            for reference in ({},{50:1,20:2}):
                with self.subTest(mode=mode,reference=reference):
                    calls.clear()
                    trials=[OPT["generate"](guides,quests,{},mode,1,strategy=i,reference=reference)
                            for i in range(8)]
                    self.assertEqual(trials[1],trials[2])
                    self.assertEqual(trials[5],trials[6])
                    scores=[(OPT["reference_stats"](p["etapes"],reference)["inversions"],
                             p["couverture"]["changements_zone_proxy"]) for p in trials]
                    selected=min(range(8),key=scores.__getitem__)
                    classic=min(range(4),key=scores.__getitem__)
                    result=initial(opt,guides,quests,{}, {},mode,1,None,reference)
                    self.assertEqual(calls,[0,1,3,4,5,7])
                    self.assertEqual(result["etapes"],trials[selected]["etapes"])
                    self.assertEqual(result["objectifs_guides"],trials[selected]["objectifs_guides"])
                    self.assertEqual(result["changements_zone_variantes"],[s[1] for s in scores])
                    self.assertEqual(result["stratégies_de_sélection"],dict(
                        anciennes=4,avec_regroupement=4,ancienne_retenue=classic,retenue=selected,
                        coût_ancien=scores[classic][1],coût_retenu=scores[selected][1],
                        inversions_de_référence=[s[0] for s in scores],
                        ordre_de_référence_prioritaire=bool(reference)))


class RouteMarkdownTests(unittest.TestCase):
    def test_generated_context_and_optional_rewards_are_not_mandatory_actions(self):
        from copy import deepcopy

        route=run_path(str(ENGINE/"generer-guides-atlas.py"))["route_markdown"]
        for mode in ("succes","dofus"):
            with self.subTest(profile=mode):
                card=dict(quete=1,nom="Quête",zone="Astrub",niveau_requis=10,niveau_indicatif=20,
                    prealables_affichables=["Niveau requis : 10","Condition supplémentaire"],
                    actions_locales=["Zone : Astrub · Niveau indicatif : 20",
                        "Niveau indicatif : 20","Zone : Astrub","Départ déclaré : PNJ [1, 2]",
                        "Succès sur le trajet : Test","Récompense Rush : Test (XP), sans nouvelle étape.",
                        "Bonus Rush, sans détour : Si tu repasses, parle au PNJ.",
                        "Objectifs issus du journal du jeu, sans itinéraire éditorial vérifié.",
                        "Parler à PNJ","Zone : Astrub · Niveau indicatif : 10–20",
                        "Si tu veux, parle au garde"])
                plan=dict(profil=mode,etapes=[card])
                before=deepcopy(plan)
                reading=route(plan)
                self.assertEqual(plan,before)
                self.assertEqual(reading.count("Niveau requis : 10"),1)
                self.assertNotIn("Zone : Astrub · Niveau indicatif : 20",reading)
                self.assertIn("- Zone : Astrub · Niveau indicatif : 10–20",reading)
                self.assertIn("- Condition supplémentaire",reading)
                for text in card["actions_locales"][3:8]:
                    self.assertIn("- "+text.replace("[","\\[").replace("]","\\]"),reading)
                self.assertIn("- [ ] Parler à PNJ",reading)
                self.assertIn("- [ ] Si tu veux, parle au garde",reading)
                self.assertEqual(reading.count("- [ ]"),2)
                # A line carrying an exact dungeon anchor must remain visible.
                card["succes_donjons"]=[dict(avant=0,nom="Succès A",note="Note A")]
                reading=route(plan)
                self.assertLess(reading.index("Succès de donjon — Succès A"),
                                reading.index("Zone : Astrub · Niveau indicatif : 20"))
                card["prealables_affichables"]=None
                self.assertNotIn("**Prérequis**",route(plan))
                card.update(niveau_requis=None,niveau_indicatif=None,zone=None)
                self.assertIn("- Zone : Astrub · Niveau indicatif : 20",route(plan))

    def test_readable_route_displays_only_existing_zone_and_level_context(self):
        from copy import deepcopy

        route=run_path(str(ENGINE/"generer-guides-atlas.py"))["route_markdown"]
        for mode in ("succes","dofus"):
            with self.subTest(profile=mode):
                plan=dict(profil=mode,etapes=[
                    dict(quete=1,nom="Première",zone="Zone [A]",niveau_requis=10,
                         niveau_indicatif=20,actions_locales=["Parler"]),
                    dict(quete=2,nom="Seconde",zone="Zone B",niveau_requis=30,
                         niveau_indicatif=30,actions_locales=["Avancer"]),
                    dict(quete=3,nom="Troisième",niveau_indicatif=40,
                         actions_locales=["Rendre"]),
                    dict(quete=4,nom="Inconnue",actions_locales=["Consulter le journal"]),
                ])
                before=deepcopy(plan)
                text=route(plan)
                self.assertIn("Zone de référence : Zone \\[A\\]. Niveau requis : 10. Niveau indicatif : 20.",text)
                self.assertIn("Zone de référence : Zone B. Niveau requis : 30.",text)
                self.assertNotIn("Niveau indicatif : 30",text)
                self.assertIn("Niveau indicatif : 40.",text)
                self.assertEqual(text.count("Niveau requis :"),2)
                self.assertEqual(text.count("Zone de référence :"),2)
                self.assertNotIn("Niveau",text.split("## Fiche 4 — Inconnue")[1])
                self.assertEqual(text.count("- [ ]"),4)
                self.assertEqual(plan,before)

    def test_readable_route_replaces_only_the_proven_block(self):
        from copy import deepcopy
        route=run_path(str(ENGINE/"generer-guides-atlas.py"))["route_markdown"]
        args=AutomaticDialogueOrderTests().fixture()
        plan=args[0]
        plan["profil"]="succes"
        plan["blocs_actions_ordonnes"]=ACTIONS["automatic_dialogue_blocks"](*args)["blocs"]
        plan["etapes"].append(dict(quete=200,nom="Suite intacte",
            prealables_affichables=["Prérequis de la suite"],
            actions_locales=["Entrer dans le donjon","Combattre"],
            succes_donjons=[dict(id=12,avant=1,nom="Défi",note="Condition du défi")]))
        before=deepcopy(plan)
        result=route(plan)
        self.assertIn("Fiches 1–2 — parcours mutualisé",result)
        self.assertIn("Zone de référence : Zone. Niveau minimum du scénario : 1.",result)
        self.assertEqual(result.count("Zone de référence : Zone."),1)
        self.assertIn("4 → 2 visites",result)
        self.assertIn("2 revisites évitées",result)
        self.assertEqual(result.count("Prendre « Première »"),1)
        self.assertEqual(result.count("Prendre « Seconde »"),1)
        self.assertNotIn("## Fiche 1 —",result)
        self.assertIn("## Fiche 3 — Suite intacte",result)
        self.assertIn("Prérequis de la suite",result)
        self.assertLess(result.index("Entrer dans le donjon"),result.index("Condition du défi"))
        self.assertLess(result.index("Condition du défi"),result.index("Combattre"))
        self.assertEqual(before,plan)
        plan["blocs_actions_ordonnes"][0]["quêtes"].reverse()
        with self.assertRaises(ValueError):
            route(plan)


if __name__=="__main__":
    unittest.main()

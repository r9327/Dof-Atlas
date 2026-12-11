"""Offline developer generator boundary tests; no game data is shipped."""
from pathlib import Path
from runpy import run_path
import tempfile
import unittest

from tools.guide_routes.__main__ import ENGINE, staging

C = run_path(str(ENGINE / "compiler-bilan-parcours.py"))
R = run_path(str(ENGINE / "compiler-variantes-classe.py"))
RUSH = run_path(str(ENGINE / "rush-rentable.py"))
CARDINAL = run_path(str(ENGINE / "optimiser-segments-cartes.py"))["optimize"]
ACTIONS = run_path(str(ENGINE / "optimiser-actions-quetes.py"))
PARSE = run_path(str(ENGINE / "compiler-prerequis-global.py"))["normalized_choices"]


class GuideRoutesDevTests(unittest.TestCase):
    def test_bookkeeping_does_not_count_unknown_transfers_as_zero(self):
        plan = {"etapes": [{"quete": q} for q in range(5)]}
        stats = {"transferts_total": 4, "même_carte": 1,
                 "transferts_candidats_dans_le_sous_graphe": [{"cartes": [1, 2]}]}
        r = C["walking_coverage"](plan, stats)
        self.assertEqual(r["hors_mesure_cardinale"], 2)
        self.assertTrue(r["distance_optimale_globale_non_démontrée"])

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


class CardinalOrderingTests(unittest.TestCase):
    """Independent synthetic walking graph; no real client files needed."""

    def fixture(self):
        from collections import deque, namedtuple

        place = namedtuple("Place", "map_id world x y")
        stop = namedtuple("Stop", "take turn_in")
        positions = [(4, 1), (0, 9), (4, 6), (6, 8), (5, 2), (3, 4), (7, 0), (3, 9)]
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
                      cost=cost, violations=violations, reindex=reindex)
        return profile, links, legacy, traverse, total, bands, deps, holds

    def test_multiple_sweeps_find_new_earlier_window_without_changing_original(self):
        p, graph, legacy, traverse, cost, *_ = self.fixture()
        for mode in ("succes", "dofus"):
            with self.subTest(profile=mode):
                p["profil"] = mode
                new, moves = CARDINAL(p, None, None, graph, legacy, traverse, maximum=3)
                self.assertEqual(cost(p), 16)
                self.assertEqual(cost(new), 10)
                self.assertEqual(new["ordre_reindexe"], [1, 2, 5, 6, 3, 4, 7, 8])
                self.assertEqual([r["quete"] for r in p["etapes"]], list(range(1, 9)))
                self.assertNotIn("ordre_reindexe", p)
                self.assertEqual(len(moves), 2)
                self.assertTrue(all(m["nouveau_chemin_documenté"] < m["ancien_minimum_cardinal"]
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
            self.assertEqual(report["fiches_couvertes"], 2)
            self.assertTrue(block["lecture"])
            self.assertEqual(args[0]["etapes"], before["etapes"])

    def test_does_not_move_opaque_actions_or_cross_level_or_completion_gates(self):
        for case in range(6):
            args = list(self.fixture())
            plan, data, baseline = args[:3]
            if case == 0:
                data["quests"][102]["startCriterion"] = baseline["quests"][102]["startCriterion"] = "PL>=10"
            elif case == 1:
                data["quests"][102]["startCriterion"] = baseline["quests"][102]["startCriterion"] = "Qf=101"
            elif case == 2:
                plan["etapes"][1]["pause_de_journal"] = 101
            elif case == 3:
                args[5] = {}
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
        self.assertEqual(report["gain_cardinal_minimum"],4)
        args[1]["itemtypes"][4]["categoryId"]=3
        self.assertEqual(ACTIONS["automatic_dialogue_blocks"](*args)["blocs"],[])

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
        self.assertEqual(report["combats_mutualisables"],1)
        data["monsters"][60]["isQuestMonster"]=True
        self.assertEqual(ACTIONS["automatic_dialogue_blocks"](*args)["blocs"],[])

    def test_editorial_required_level_is_preserved(self):
        args=self.fixture()
        args[0]["etapes"][1]["niveau_requis"]=10
        self.assertEqual(ACTIONS["automatic_dialogue_blocks"](*args)["blocs"],[])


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


if __name__=="__main__":
    unittest.main()

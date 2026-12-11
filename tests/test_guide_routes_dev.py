"""Offline developer generator boundary tests; no game data is shipped."""
from pathlib import Path
from runpy import run_path
import tempfile
import unittest

from tools.guide_routes.__main__ import ENGINE, staging

C = run_path(str(ENGINE / "compiler-bilan-parcours.py"))
R = run_path(str(ENGINE / "compiler-variantes-classe.py"))
RUSH = run_path(str(ENGINE / "rush-rentable.py"))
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


if __name__=="__main__":
    unittest.main()

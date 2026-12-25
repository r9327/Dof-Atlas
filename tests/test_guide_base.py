"""Unified guide base contract on a small invented game data set."""
from __future__ import annotations

import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

import tools.guide_base.__main__ as cli
from tools.ganymede_ids import game as ids_game
from tools.guide_base import conflicts, graph, sources
from tools.guide_base.criteria import mandatory, referenced, requires
from tools.guide_base.game import build

A = lambda *values: {"Array": list(values)}  # noqa: E731

IDS_ROWS = {
    "areas": {1: {"superAreaId": 0}},
    "subareas": {10: {"areaId": 1, "monsters": A(500), "associatedZaapMapId": 0}},
    "maps_information": {1001: {"posX": 0, "posY": 0, "worldMap": 1, "subAreaId": 10}},
    "quests": {1: {"startPosition": A({"mapId": 1001, "npcId": 7}), "stepIds": A(100)},
               2: {"startPosition": A(), "stepIds": A()},
               3: {"startPosition": A(), "stepIds": A()}},
    "quest_steps": {100: {"questId": 1, "objectiveIds": A(1, 2)}},
    "quest_objectives": {1: {"typeId": 6, "stepId": 100, "mapId": 1001,
                             "parameters": {"parameter0": 500, "parameter1": 2}},
                         2: {"typeId": 6, "stepId": 100, "mapId": 0,
                             "parameters": {"parameter0": 501, "parameter1": 1}}},
    "npcs": {7: {}},
    "monsters": {500: {"subareas": A()}, 501: {"subareas": A()}},
    "dungeons": {40: {"entranceMapId": 1001, "exitMapId": 1001, "mapIds": A(1001)}},
    "items": {}, "recipes": {},
}
BASE_ROWS = {
    "quests": {1: {"levelMin": 1, "levelMax": 5, "startCriterion": "", "nameId": 11},
               2: {"levelMin": 10, "levelMax": 10, "startCriterion": "PL>9&Qf=1", "nameId": 12},
               3: {"levelMin": 10, "levelMax": 10, "startCriterion": "(Qf=1|Qf=2)&Ad=4",
                   "nameId": 13, "isDungeonQuest": "1"}},
    "dungeons": {40: {"nameId": 14}},
    "achievements": {9: {"level": 10, "categoryId": 2, "points": 10, "objectiveIds": A(90), "nameId": 15},
                     8: {"level": 1, "categoryId": 2, "points": 5, "objectiveIds": A(), "nameId": 16},
                     7: {"level": 1, "categoryId": 2, "points": 5, "objectiveIds": A(), "nameId": 16}},
    "achievement_objectives": {90: {"criterion": "Qf=2"}},
}
TEXTS = {"11": "Premier pas", "12": "Deuxième pas", "13": "Le choix", "14": "Antre",
         "15": "Succès unique", "16": "Succès double"}


def _base():
    ids = ids_game.build("test/release@1", IDS_ROWS)
    return build(ids, BASE_ROWS, TEXTS)


class CriteriaTests(unittest.TestCase):
    def test_dnf_with_negations_and_comma_values(self) -> None:
        req = requires("(Qf=1|Qf=2)&PJ>26,79&Qa!3")
        self.assertEqual(len(req["any_of"]), 2)
        self.assertIn({"kind": "job", "op": ">", "code": "PJ", "value": "26,79"}, req["any_of"][0])
        self.assertIn({"kind": "quest_active", "op": "!=", "id": 3}, req["any_of"][1])
        self.assertEqual(mandatory(req, "quest_done"), set())
        self.assertEqual(referenced(req, "quest_done"), {1, 2})

    def test_unknown_codes_are_kept_never_interpreted(self) -> None:
        for code, op, value in (("QF", ">", "333,2"), ("QF", "<", "333,1"), ("PO", ">", "17965,4"), ("Qo", ">", "333,0")):
            with self.subTest(code=code, op=op):
                self.assertEqual(requires(f"{code}{op}{value}")["any_of"],
                                 [[{"kind": "unmapped", "code": code, "op": op, "value": value}]])
        self.assertEqual(requires("Ad=16")["any_of"][0][0]["kind"], "unmapped")
        self.assertEqual(requires(""), {"any_of": [[]]})
        broken = requires("PL>162&POE11563")
        self.assertEqual((broken["status"], broken["reason"]), ("unknown", "unreadable_atom"))
        self.assertEqual(requires("(Qf=1")["reason"], "unbalanced_parentheses")

    def test_more_than_zero_times_is_done_or_owned(self) -> None:
        self.assertEqual(requires("QF>333,0&PO>17965,0")["any_of"],
                         [[{"kind": "quest_done", "op": "=", "id": 333}, {"kind": "item", "op": "=", "id": 17965}]])


class GraphTests(unittest.TestCase):
    def setUp(self) -> None:
        self.base = _base()

    def test_every_quest_with_reverse_edges_and_places(self) -> None:
        nodes = {n["id"]: n for n in graph.quest_nodes(self.base, [])}
        self.assertEqual(set(nodes), {1, 2, 3})
        self.assertEqual(nodes[1]["unlocks"], {"quests": [2, 3], "achievements": []})
        self.assertEqual(nodes[2]["unlocks"], {"quests": [3], "achievements": [9]})
        self.assertEqual(nodes[1]["start"], [{"npc": 7, "map": 1001, "subarea": 10}])
        self.assertEqual(nodes[1]["objectives"][0],
                         {"id": 1, "step": 100, "type": 6, "monster": 500, "quantity": 2,
                          "map": 1001, "subarea": 10})
        self.assertEqual(nodes[1]["objectives"][1]["map"], None)
        self.assertEqual(nodes[3]["flags"], ["dungeon"])

    def test_farm_monsters_keep_their_gaps(self) -> None:
        rows = {m["id"]: m for m in graph.monster_nodes(self.base)}
        self.assertEqual(rows[500], {"id": 500, "quests": [1], "zones": [10]})
        self.assertEqual(rows[501]["reason"], "no_zone_in_game_data")

    def test_cycles_are_found(self) -> None:
        self.assertEqual(graph.cycles(self.base), [])
        self.base.quests[1]["requires"] = requires("Qf=2")
        self.assertEqual(graph.cycles(self.base), [[1, 2]])


class ConflictTests(unittest.TestCase):
    def setUp(self) -> None:
        self.base = _base()

    def test_order_and_declared_prerequisites(self) -> None:
        occ = [sources.Occurrence("quest", 2, "atlas", "g", "s1", 1, "step", (3,)),
               sources.Occurrence("quest", 1, "atlas", "g", "s2", 2, "step"),
               sources.Occurrence("quest", 1, "ganymede", "9", "a", 1000, "start"),
               sources.Occurrence("quest", 1, "ganymede", "9", "b", 3000, "end"),
               sources.Occurrence("quest", 2, "ganymede", "9", "c", 2000, "start"),
               sources.Occurrence("quest", 99, "atlas", "g", "s3", 3, "step")]
        rows = conflicts.order(self.base, occ)
        self.assertEqual([(r["source"], r["quest"], r["requires"]) for r in rows],
                         [("atlas", 2, 1), ("ganymede", 2, 1)])
        declared = conflicts.declared(self.base, occ)
        self.assertEqual(declared[0]["declared"], [3])
        self.assertEqual(declared[0]["game"], [1])
        self.assertEqual(conflicts.unknown_ids(self.base, occ)[0]["id"], 99)

    def test_manual_names_match_exactly_or_stay_unresolved(self) -> None:
        stage = {"id": "S1", "quests": ["Premier  pas", "Premier pa"], "successes": ["Succès double"],
                 "dungeon": {"name": "ANTRE"}}
        found, unresolved = sources.manual([("chap", {"stages": [stage]})], self.base)
        self.assertEqual([(o.entity, o.id) for o in found], [("quest", 1), ("dungeon", 40)])
        self.assertEqual([(u["name"], u["reason"], u["candidates"]) for u in unresolved],
                         [("Premier pa", "no_game_name", []),
                          ("Succès double", "several_game_names", [7, 8])])
        grouped = conflicts.grouped(conflicts.manual_names(unresolved))
        self.assertEqual(grouped[0]["count"], 2)


class GanymedeSourceTests(unittest.TestCase):
    def test_a_visit_can_hold_one_or_several_objectives(self) -> None:
        def action(n: int, **objective: object) -> dict[str, object]:
            return {"n": n, "type": "npc_talk", "quest": {"id": 1, "status": "resolved"},
                    "objective": {"status": "resolved", **objective}}
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "9.json").write_text(json.dumps({"source": {"guide_id": 9}, "steps": [
                {"step": 1, "stable_id": "s1", "actions": [action(1, id=4), action(2, ids=[4, 5])]}]}),
                encoding="utf-8")
            roles = [found.role for found in sources.ganymede(Path(tmp))]
        self.assertEqual(roles, ["objective:4", "objective:4+5"])


class CliTests(unittest.TestCase):
    def test_write_is_deterministic(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            guides, out = Path(tmp) / "guides", Path(tmp) / "out"
            (guides / "ganymede_resolved").mkdir(parents=True)
            (guides / "g.json").write_text(json.dumps({"id": "g", "sections": [{"steps": [
                {"id": "s1", "type": "quest", "entity_id": 2, "prerequisites": []}]}]}),
                encoding="utf-8")
            chapters = [("chap", {"stages": [{"id": "S1", "quests": ["Le choix"]}]})]
            with mock.patch.object(cli, "load", return_value=_base()), \
                    mock.patch.object(cli, "manual_chapters", return_value=chapters):
                for _ in range(2):
                    with redirect_stdout(io.StringIO()):
                        code = cli.main(["--guides-dir", str(guides), "--output-dir", str(out), "--write"])
                    self.assertEqual(code, 0)
            self.assertEqual(sorted(p.name for p in out.glob("*.json")),
                             ["_conflicts.json", "_report.json", "achievements_00000.json",
                              "dungeons.json", "monsters.json", "quests_00000.json"])
            report = json.loads((out / "_report.json").read_text(encoding="utf-8"))
            self.assertEqual(report["summary"]["quests_by_source"], {"atlas": 1, "manual": 1})
            self.assertTrue(report["summary"]["all_deterministic"])


class CommittedDataTests(unittest.TestCase):
    DATA = Path(__file__).resolve().parents[1] / "data/encyclopedia/guides/unified"

    def test_every_game_quest_once_and_files_short(self) -> None:
        report = json.loads((self.DATA / "_report.json").read_text(encoding="utf-8"))
        ids = []
        for path in sorted(self.DATA.glob("quests_*.json")):
            ids += [q["id"] for q in json.loads(path.read_text(encoding="utf-8"))["quests"]]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(len(ids), report["summary"]["quests"])
        self.assertTrue(report["summary"]["all_deterministic"])
        for path in self.DATA.glob("*.json"):
            self.assertLess(path.read_text(encoding="utf-8").count("\n"), 1000, path.name)


if __name__ == "__main__":
    unittest.main()

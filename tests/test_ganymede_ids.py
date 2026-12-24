"""Ganymede ID resolution contract on a small invented game data set."""
from __future__ import annotations

import hashlib
import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

import tools.ganymede_ids.__main__ as cli
from tools.ganymede_guides.extract import fingerprint
from tools.ganymede_ids import game as game_data
from tools.ganymede_ids.guide import build_resolved, decide, resolve_steps, used_facts
from tools.ganymede_ids.worlds import learn_worlds, world_status

A = lambda *values: {"Array": list(values)}  # noqa: E731


def _objective(type_id: int, step: int, map_id: int, *params: int) -> dict:
    return {"typeId": type_id, "stepId": step, "mapId": map_id,
            "parameters": {f"parameter{n}": v for n, v in enumerate(params)}}


ROWS = {
    "areas": {1: {"superAreaId": 0}, 2: {"superAreaId": 3}},
    "subareas": {10: {"areaId": 1, "monsters": A(500), "associatedZaapMapId": 1001},
                 20: {"areaId": 2, "monsters": A(), "associatedZaapMapId": 0}},
    "maps_information": {
        1001: {"posX": 0, "posY": 0, "worldMap": 1, "subAreaId": 10},
        1002: {"posX": 1, "posY": 0, "worldMap": 1, "subAreaId": 10},
        1003: {"posX": 1, "posY": 0, "worldMap": -1, "subAreaId": 10},
        2001: {"posX": 5, "posY": 5, "worldMap": 2, "subAreaId": 20},
        2002: {"posX": 6, "posY": 5, "worldMap": 2, "subAreaId": 20},
    },
    "quests": {
        100: {"startPosition": A({"mapId": 2001, "npcId": 7}), "stepIds": A(1000)},
        102: {"startPosition": A({"mapId": 1002, "npcId": 8}), "stepIds": A()},
        103: {"startPosition": A({"mapId": 1003, "npcId": 9}), "stepIds": A()},
    },
    "quest_steps": {1000: {"questId": 100, "objectiveIds": A(1, 2, 3, 4)}},
    "quest_objectives": {
        1: _objective(6, 1000, 1002, 500, 3),
        2: _objective(1, 1000, 1002, 8),
        3: _objective(1, 1000, 2002, 9),
        4: _objective(3, 1000, 1002, 8, 300, 2),
    },
    "npcs": {7: {}, 8: {}, 9: {}},
    "monsters": {500: {"subareas": A(10)}, 501: {"subareas": A()}},
    "dungeons": {40: {"entranceMapId": 2002, "exitMapId": 2002, "mapIds": A(2001)}},
    "items": {300: {"dropMonsterIds": A(500)}, 301: {"dropMonsterIds": A()}},
    "recipes": {1: {"resultId": 300, "jobId": 11}},
}


def _game() -> game_data.GameData:
    return game_data.build("test/release@1", ROWS)


def _quest(qid: int | None, **extra) -> dict:
    return {"ganymede_quest_id": 1, "dofusdb_quest_id": qid, "resolution": "crosswalk", **extra}


def _ref(kind: str, ident: int, quantity: int | None = None) -> dict:
    return {"kind": kind, "dofusdb_id": ident, "quantity": quantity}


def _action(n: int, type_: str, **extra) -> dict:
    return {"n": n, "type": type_, "refs": extra.pop("refs", []),
            "coords": extra.pop("coords", []), **extra}


def _step(n: int, world: str | None, xy: tuple[int, int] | None, *actions: dict) -> dict:
    position = {"world": world, "x": xy[0], "y": xy[1]} if xy else None
    return {"step": n, "stable_id": f"ganymede_9_s{n:04d}", "position": position,
            "actions": list(actions)}


STEPS = [
    _step(1, "Incarnam", (5, 5), _action(1, "quest_start", quest=_quest(100))),
    _step(2, "Douze", (1, 0), _action(1, "quest_start", quest=_quest(102)),
          _action(2, "quest_start", quest=_quest(103))),
    _step(3, "Douze", (1, 0), _action(1, "combat", refs=[_ref("monster", 500)], quest=_quest(100))),
    _step(4, "Douze", (1, 0), _action(1, "deliver", refs=[_ref("item", 300, 5)], quest=_quest(100))),
    _step(5, "Douze", (1, 0), _action(1, "npc_talk", quest=_quest(100))),
    _step(6, "Douze", (9, 9), _action(1, "combat", refs=[_ref("monster", 500)], quest=_quest(100))),
    _step(7, "Douze", (4, 4), _action(1, "move", zaap=[0, 0]),
          _action(2, "move", relative={"maps": 1, "direction": "right"}),
          _action(3, "npc_talk")),
    _step(8, None, None, _action(1, "move")),
    _step(9, "Douze", (0, 0), _action(1, "move", coords=[[1, 0]])),
    _step(10, "Incarnam", (6, 5), _action(1, "dungeon", refs=[_ref("dungeon", 40)]),
          _action(2, "obtain", refs=[_ref("item", 999, 1), _ref("guide", 0)],
                  quest={"ganymede_quest_id": 2, "dofusdb_quest_id": None,
                         "resolution": "ambiguous", "candidates": [100, 102]})),
]
DOC = {"source": {"guide_id": 9}, "coverage": {"fingerprint": "sha256:x"}, "steps": STEPS}


def _resolved() -> dict[int, list[dict]]:
    game = _game()
    worlds = learn_worlds([DOC], game)
    return {s["step"]: s["actions"] for s in resolve_steps(DOC, game, worlds)}


def _named(*ids: int) -> dict:
    return {"name_ids": list(ids), "basis": "highlighted_name_equals_game_name"}


NAMED_STEPS = [
    _step(1, None, None, _action(1, "npc_talk", quest=_quest(100))),
    _step(2, None, None, _action(1, "npc_talk", quest=_quest(100), npc=_named(9))),
    _step(3, None, None, _action(1, "npc_talk", quest=_quest(100), npc=_named(7))),
    _step(4, None, None, _action(1, "npc_talk", npc=_named(8, 9)), _action(2, "npc_talk", npc=_named(7))),
    _step(5, None, None, _action(1, "obtain", refs=[_ref("item", 300)], quest=_quest(100)),
          _action(2, "obtain", refs=[_ref("item", 300, 1)], quest=_quest(100)),
          _action(3, "obtain", refs=[_ref("item", 300, 5)], quest=_quest(100)),
          _action(4, "obtain", refs=[_ref("item", 301, 4)], quest=_quest(100))),
]


class NamedNpcAndQuantityTests(unittest.TestCase):
    def setUp(self) -> None:
        game = _game()
        doc = {**DOC, "steps": NAMED_STEPS}
        self.steps = {s["step"]: s["actions"]
                      for s in resolve_steps(doc, game, learn_worlds([DOC], game))}

    def test_two_npcs_stay_ambiguous_without_a_name(self) -> None:
        action = self.steps[1][0]
        self.assertEqual(action["objective"]["status"], "ambiguous")
        self.assertEqual(action["npc"], {"status": "ambiguous", "candidates": [8, 9],
                                         "basis": "quest_objective"})

    def test_source_name_picks_among_the_game_candidates(self) -> None:
        action = self.steps[2][0]
        self.assertEqual(action["objective"], {"id": 3, "type": 1, "status": "resolved",
                                               "basis": "quest_objective_and_source_name"})
        self.assertEqual(action["npc"]["id"], 9)
        self.assertEqual(action["map"]["id"], 2002)

    def test_a_name_outside_the_quest_refuses_the_elimination(self) -> None:
        action = self.steps[3][0]
        self.assertEqual(action["objective"]["reason"], "source_npc_not_in_quest_objectives")
        self.assertEqual(action["objective"]["game_candidates"], [2, 3, 4])
        self.assertEqual(action["npc"], {"id": 7, "status": "resolved",
                                         "basis": "source_name_unique_in_game"})

    def test_a_name_alone_resolves_only_when_unique_in_the_game(self) -> None:
        shared, unique = self.steps[4]
        self.assertEqual(shared["npc"], {"status": "ambiguous", "candidates": [8, 9],
                                         "basis": "source_name_shared_in_game"})
        self.assertEqual(unique["npc"]["id"], 7)

    def test_item_objective_gives_quantity_but_not_the_hand_in_place(self) -> None:
        missing, fewer, more, other = self.steps[5]
        self.assertEqual(missing["refs"][0]["quantity"], 2)
        self.assertEqual(missing["refs"][0]["quantity_source"], "game_objective")
        self.assertEqual(missing["objective"]["basis"], "quest_objective_names_entity")
        self.assertNotIn("npc", missing)
        self.assertNotEqual(missing["map"].get("id"), 1002)
        self.assertEqual(fewer["refs"][0]["contradiction"], {"kind": "quantity_below_quest", "game": 2})
        self.assertNotIn("contradiction", more["refs"][0])
        self.assertEqual(other["objective"]["reason"], "no_objective_names_this_entity")


class DecisionTests(unittest.TestCase):
    def test_every_disagreement_gets_a_decision(self) -> None:
        near = decide({"kind": "coords_mismatch", "guide": [1, 1], "game": [2, 2]}, "npc_talk")
        far = decide({"kind": "coords_mismatch", "guide": [1, 1], "game": [5, 1]}, "npc_talk")
        dungeon = decide({"kind": "coords_mismatch", "guide": [1, 1], "game": [9, 9]}, "dungeon")
        name = decide({"kind": "npc_name_mismatch", "game": 8, "source_names": [9]}, "npc_talk")
        quantity = decide({"kind": "quantity_mismatch", "game": 2}, "deliver")
        self.assertEqual((near["decision"], near["review"], near["distance"]),
                         ("game_map_kept_adjacent_source_position", False, 1))
        self.assertEqual((far["decision"], far["review"]),
                         ("game_map_kept_source_position_to_review", True))
        self.assertEqual((dungeon["decision"], dungeon["review"]), ("game_dungeon_entrance_kept", False))
        self.assertTrue(name["review"] and quantity["review"])


class WorldTests(unittest.TestCase):
    def test_worlds_come_only_from_exact_quest_start_matches(self) -> None:
        worlds = learn_worlds([DOC], _game())
        self.assertEqual(worlds["Incarnam"], {"status": "resolved", "keys": {"3:2": 1}})
        self.assertEqual(worlds["Douze"]["status"], "ambiguous")
        self.assertEqual(sorted(worlds["Douze"]["keys"]), ["0:", "0:1"])
        self.assertEqual(world_status("Srambad", worlds)["reason"],
                         "world_not_observed_in_exact_matches")
        self.assertEqual(world_status(None, worlds)["reason"], "no_position_in_source")


class ActionResolutionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.steps = _resolved()

    def test_quest_start_takes_npc_and_map_from_the_game(self) -> None:
        action = self.steps[1][0]
        self.assertEqual(action["quest"], {"id": 100, "status": "resolved"})
        self.assertEqual(action["npc"], {"id": 7, "status": "resolved",
                                         "basis": "quest_start_position"})
        self.assertEqual(action["map"]["id"], 2001)
        self.assertTrue(action["map"]["coords_match"])

    def test_combat_objective_fills_the_missing_quantity(self) -> None:
        action = self.steps[3][0]
        self.assertEqual(action["objective"], {"id": 1, "type": 6, "status": "resolved",
                                               "basis": "quest_objective"})
        self.assertEqual(action["refs"][0], {"kind": "monster", "id": 500, "status": "resolved",
                                             "quantity": 3, "quantity_source": "game_objective"})
        self.assertEqual(action["map"]["id"], 1002)

    def test_quantity_disagreement_is_a_contradiction_not_a_correction(self) -> None:
        ref = self.steps[4][0]["refs"][0]
        self.assertEqual(ref["quantity"], 5)
        self.assertEqual(ref["contradiction"], {"kind": "quantity_mismatch", "game": 2})
        self.assertEqual(self.steps[4][0]["npc"]["id"], 8)

    def test_objectives_of_one_step_npc_and_map_are_met_in_one_visit(self) -> None:
        action = self.steps[5][0]
        self.assertEqual(action["objective"], {"ids": [2, 4], "status": "resolved",
                                               "basis": "same_step_npc_and_map"})
        self.assertEqual(action["npc"]["id"], 8)
        self.assertEqual(action["map"]["id"], 1002)

    def test_coordinates_never_override_a_game_fact(self) -> None:
        action = self.steps[6][0]
        self.assertEqual(action["map"]["id"], 1002)
        self.assertFalse(action["map"]["coords_match"])
        self.assertEqual(action["contradiction"],
                         {"kind": "coords_mismatch", "guide": [9, 9], "game": [1, 0]})

    def test_moves_follow_the_current_place(self) -> None:
        zaap, relative, talk = self.steps[7]
        self.assertEqual(zaap["map"], {"id": 1001, "status": "resolved",
                                       "basis": "only_zaap_map_at_exact_coords"})
        self.assertEqual(relative["map"]["reason"], "relative_move_without_coords")
        self.assertEqual(talk["map"]["reason"], "place_unknown_after_relative_move")
        self.assertEqual(talk["npc"]["reason"], "no_npc_name_and_no_quest_context")
        self.assertEqual(self.steps[8][0]["map"]["reason"], "no_position_in_source")

    def test_coordinates_alone_never_resolve_a_map(self) -> None:
        self.assertEqual(self.steps[9][0]["map"], {"status": "ambiguous",
                                                   "coords_key": "Douze:1,0"})
        game = _game()
        worlds = {"Douze": {"status": "resolved", "keys": {"0:1": 1}}}
        doc = {**DOC, "steps": [_step(1, "Douze", (0, 0), _action(1, "move", coords=[[1, 0]]))]}
        only = resolve_steps(doc, game, worlds)[0]["actions"][0]
        self.assertEqual(only["map"], {"status": "ambiguous", "coords_key": "Douze:1,0"})

    def test_dungeon_entrance_and_unknown_ids(self) -> None:
        dungeon, obtain = self.steps[10]
        self.assertEqual(dungeon["map"]["basis"], "dungeon_entrance")
        self.assertTrue(dungeon["map"]["coords_match"])
        self.assertEqual(obtain["refs"][0]["reason"], "id_not_in_game_data")
        self.assertEqual(obtain["refs"][1]["status"], "not_a_game_entity")
        self.assertEqual(obtain["quest"], {"status": "ambiguous", "candidates": [100, 102]})

    def test_every_value_has_one_of_three_statuses_with_its_evidence(self) -> None:
        for actions in self.steps.values():
            for action in actions:
                for name in ("quest", "objective", "npc", "map"):
                    row = action.get(name)
                    if row is None:
                        continue
                    with self.subTest(action=action, field=name):
                        self.assertIn(row["status"], {"resolved", "ambiguous", "unknown"})
                        if row["status"] == "unknown":
                            self.assertIn("reason", row)
                        if row["status"] == "ambiguous":
                            self.assertTrue(row.get("candidates") or row.get("coords_key"))


class FactsAndReportTests(unittest.TestCase):
    def test_shared_facts_and_coverage(self) -> None:
        game = _game()
        worlds = learn_worlds([DOC], game)
        doc = build_resolved(DOC, game, worlds)
        coords, entities = used_facts([doc], game, worlds)
        self.assertEqual(coords, {"Douze:1,0": [1002, 1003], "Incarnam:6,5": [2002]})
        self.assertEqual(entities["monster"]["500"], {"zones": [10]})
        self.assertEqual(entities["item"]["300"]["drop_monsters"], [500])
        self.assertEqual(entities["item"]["300"]["craft_jobs"], [11])
        self.assertEqual(entities["item"]["300"]["purchase"]["status"], "unknown")
        self.assertEqual(entities["dungeon"]["40"]["entrance_map"], 2002)
        cov = doc["coverage"]
        self.assertEqual({c["kind"] for c in cov["contradictions"]},
                         {"coords_mismatch", "quantity_mismatch"})
        self.assertIn("ganymede_9_s0007.2", cov["unresolved"]["map:unknown:relative_move_without_coords"])
        self.assertEqual(doc["fingerprint"], fingerprint(9, doc["steps"]))


class GameDataTests(unittest.TestCase):
    def test_files_must_match_the_repository_locks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            assets = {}
            for name in game_data.FILES:
                raw = json.dumps({"references": {"RefIds": A({"rid": 1, "data": {"id": 1}})}})
                (root / f"{name}.json").write_text(raw, encoding="utf-8")
                assets[f"{name}.json"] = {"sha256": hashlib.sha256(raw.encode()).hexdigest()}
            lock = root / "lock.json"
            lock.write_text(json.dumps({"source_repo": "r", "tag": "1", "assets": assets}))
            with mock.patch.object(game_data, "LOCKS", (lock,)):
                release, payloads, _ = game_data.read_verified(root)
                self.assertEqual(release, "r@1")
                self.assertEqual(set(payloads), set(game_data.FILES))
                (root / "quests.json").write_text("{}", encoding="utf-8")
                with self.assertRaisesRegex(game_data.GameDataError, "sha256"):
                    game_data.read_verified(root)
                (root / "quests.json").unlink()
                with self.assertRaisesRegex(game_data.GameDataError, "missing"):
                    game_data.read_verified(root)


class CliTests(unittest.TestCase):
    def test_write_is_deterministic_and_compact(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            src, out = Path(tmp) / "in", Path(tmp) / "out"
            src.mkdir()
            (src / "9.json").write_text(json.dumps(DOC), encoding="utf-8")
            (out).mkdir()
            (out / "stale.json").write_text("{}", encoding="utf-8")
            with mock.patch.object(game_data, "load", return_value=_game()):
                for _ in range(2):
                    with redirect_stdout(io.StringIO()):
                        code = cli.main(["--input-dir", str(src), "--output-dir", str(out),
                                         "--write"])
                    self.assertEqual(code, 0)
            names = sorted(p.name for p in out.glob("*.json"))
            self.assertEqual(names, ["9.json", "_contradictions.json", "_entities.json",
                                     "_map_candidates.json", "_resolution_report.json",
                                     "_worlds.json"])
            report = json.loads((out / "_resolution_report.json").read_text(encoding="utf-8"))
            self.assertTrue(report["summary"]["all_deterministic"])
            self.assertEqual(report["gaps"]["ids_not_in_game_data"], {"item": [999]})

    def test_missing_game_data_is_an_input_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, redirect_stdout(io.StringIO()):
            with mock.patch("sys.stderr", io.StringIO()):
                self.assertEqual(cli.main(["--game-dir", tmp]), 2)


class CommittedDataTests(unittest.TestCase):
    """The versioned resolution matches the extraction and stores no text."""

    DATA = Path(__file__).resolve().parents[1] / "data/encyclopedia/guides"
    FREE_KEYS = {"world", "coords_key", "game_release", "release", "reason", "rule",
                 "extracted_fingerprint", "fingerprint", "source"}

    def test_one_resolved_file_per_extracted_guide(self) -> None:
        extracted = {int(p.stem): p for p in (self.DATA / "ganymede_extracted").glob("[0-9]*.json")}
        resolved_dir = self.DATA / "ganymede_resolved"
        self.assertEqual({int(p.stem) for p in resolved_dir.glob("[0-9]*.json")}, set(extracted))
        for path in resolved_dir.glob("*.json"):
            self.assertLess(path.read_text(encoding="utf-8").count("\n"), 1000, path.name)
        for gid, path in sorted(extracted.items()):
            src = json.loads(path.read_text(encoding="utf-8"))
            doc = json.loads((resolved_dir / f"{gid}.json").read_text(encoding="utf-8"))
            with self.subTest(guide=gid):
                self.assertEqual(doc["source"]["extracted_fingerprint"],
                                 src["coverage"]["fingerprint"])
                self.assertEqual(doc["fingerprint"], fingerprint(gid, doc["steps"]))
                self.assertEqual([s["stable_id"] for s in doc["steps"]],
                                 [s["stable_id"] for s in src["steps"]])
                for key, value in _strings(doc["steps"]):
                    if key not in self.FREE_KEYS:
                        self.assertRegex(value, r"^[a-z0-9_:]+$", f"{key}={value!r}")


def _strings(node, key: str = ""):
    if isinstance(node, dict):
        for k, v in node.items():
            yield from _strings(v, k)
    elif isinstance(node, list):
        for v in node:
            yield from _strings(v, key)
    elif isinstance(node, str):
        yield key, node


if __name__ == "__main__":
    unittest.main()

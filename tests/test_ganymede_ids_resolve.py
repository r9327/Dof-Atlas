"""#566 contract: lot-1 IDs resolved against a real subset of Doduda 3.8.4.9.

The fixture game data (tests/fixtures/ganymede_ids/game) is copied row for row
from the pinned release; the extracts below reuse lot-1's structure and IDs
from real guides (2203, 2209, 2293) without any Ganymède text.
"""
from __future__ import annotations

import copy
import io
import json
import shutil
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

import tools.ganymede_ids.__main__ as cli
from tools.ganymede_ids import game_data
from tools.ganymede_ids.entities import MapIndex, resolve_npc, resolve_quantity
from tools.ganymede_ids.quests import action_quest, decide_absent, resolve_contexts
from tools.ganymede_ids.resolve import GuideResolver, dump_rows

GAME = Path(__file__).resolve().parent / "fixtures" / "ganymede_ids" / "game"


def _pin(directory: Path = GAME) -> dict:
    return {"release": "3.8.4.9", "files": {f: game_data.sha256_file(directory / f) for f in game_data.FILES}}


def _action(n, kind, refs=(), coords=(), quest=None, npc=False, basis="keyword"):
    action = {"n": n, "type": kind, "type_basis": basis, "checklist": False,
              "refs": list(refs), "coords": [list(c) for c in coords]}
    if npc:
        action["npc"] = {"id": None, "status": "absent", "reason": "no_npc_tag_in_source"}
    if quest:
        action["quest_block"] = 1
        action["quest"] = quest
    return action


def _quest(gid, qid=None, resolution="same_block", **extra):
    return {"ganymede_quest_id": gid, "dofusdb_quest_id": qid, "resolution": resolution, **extra}


def _extract(guide_id, steps):
    return {"schema_version": 1, "format": "atlas.ganymede_guide/v1",
            "source": {"guide_id": guide_id, "editorial_text_stored": False},
            "steps": [{"step": i + 1, "stable_id": f"ganymede_{guide_id}_s{i + 1:04d}",
                       "position": position, "actions": actions}
                      for i, (position, actions) in enumerate(steps)]}


def _extracts():
    q1631 = _quest(1335, 1631)
    return [
        _extract(2203, [
            ({"world": "Incarnam", "x": -3, "y": -3}, [_action(1, "quest_start", quest=q1631, npc=True)]),
            ({"world": "Incarnam", "x": -2, "y": -3}, [
                _action(1, "quest_end", quest=q1631, npc=True),
                _action(2, "npc_talk", refs=[{"kind": "item", "dofusdb_id": 28361, "quantity": None}], npc=True),
                _action(3, "unknown", basis="no_typed_signal"),
                _action(4, "unknown", refs=[{"kind": "item", "dofusdb_id": 28361, "quantity": None}],
                        basis="no_typed_signal"),
                _action(5, "move", coords=[(7, -4), (5, -18), (1, 6)])]),
            ({"world": "Harebourg", "x": 7, "y": -4}, [_action(1, "move", coords=[(7, -4)])]),
        ]),
        _extract(2209, [
            ({"world": "Douze", "x": 7, "y": -4}, [
                _action(1, "move", refs=[{"kind": "quest", "dofusdb_id": 1608}],
                        quest=_quest(1312, resolution="absent", reason="no_dofusdb_quest_tag_observed")),
                _action(2, "deliver", refs=[{"kind": "item", "dofusdb_id": 16050, "quantity": None}], npc=True,
                        quest=_quest(1312, resolution="absent", reason="no_dofusdb_quest_tag_observed")),
                _action(3, "deliver", refs=[{"kind": "item", "dofusdb_id": 12872, "quantity": 5}],
                        quest=_quest(603, 848, "crosswalk")),
                _action(4, "combat", refs=[{"kind": "monster", "dofusdb_id": 999999, "quantity": None}]),
                _action(5, "dungeon", refs=[{"kind": "dungeon", "dofusdb_id": 1}]),
            ]),
        ]),
        _extract(2293, [
            (None, [_action(1, "deliver", npc=True,
                            quest=_quest(1853, resolution="ambiguous", candidates=[2159, 2203]))]),
        ]),
    ]


class GameDataPin(unittest.TestCase):
    def test_pin_refuses_missing_or_changed_file(self):
        with tempfile.TemporaryDirectory() as folder:
            copy_dir = Path(folder) / "game"
            shutil.copytree(GAME, copy_dir)
            pin = _pin(copy_dir)
            game_data.verify(copy_dir, pin)
            (copy_dir / "quests.json").write_text("{}", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "differs from pinned release"):
                game_data.load(copy_dir, pin)
            shutil.copy(GAME / "quests.json", copy_dir / "quests.json")
            (copy_dir / "npcs.json").unlink()
            with self.assertRaisesRegex(ValueError, "missing"):
                game_data.verify(copy_dir, pin)
            partial_pin = Path(folder) / "pin.json"
            partial_pin.write_text(json.dumps({"release": "x", "files": {"quests.json": "0"}}), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "invalid game-data pin"):
                game_data.load_pin(partial_pin)

    def test_fetch_rejects_bytes_that_do_not_match_the_pin(self):
        pin = {"release": "3.8.4.9", "files": {"quests.json": "0" * 64}}
        with tempfile.TemporaryDirectory() as folder, \
                mock.patch.object(game_data, "urlopen", return_value=io.BytesIO(b"{}")) as opened:
            with self.assertRaisesRegex(ValueError, "does not match the pinned sha256"):
                game_data.fetch(Path(folder), pin)
            self.assertFalse(any(Path(folder).iterdir()))
        self.assertIn("/releases/download/3.8.4.9/quests.json", opened.call_args.args[0].full_url)

    def test_world_names_compare_exactly_after_accents_and_case(self):
        self.assertEqual(game_data.normalize_name("Xélorium"), game_data.normalize_name("XELORIUM"))
        self.assertNotEqual(game_data.normalize_name("Xelor"), game_data.normalize_name("Xélorium"))


class Resolution(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.game = game_data.load(GAME, _pin())
        cls.extracts = _extracts()
        cls.decisions = resolve_contexts(cls.game, cls.extracts)
        cls.maps = MapIndex(cls.game)
        cls.docs = {e["source"]["guide_id"]: GuideResolver(cls.game, cls.decisions, cls.maps).guide(e)
                    for e in cls.extracts}

    def _action(self, guide, step, n):
        return next(a for a in self.docs[guide]["steps"][step - 1]["actions"] if a["n"] == n)

    def test_quest_start_npc_and_map_come_from_the_quest_start_position(self):
        action = self._action(2203, 1, 1)
        self.assertEqual(action["quest"], {"status": "resolved", "id": 1631, "basis": "lot1:same_block",
                                           "label": "Réponses à tout"})
        self.assertEqual(action["npc"], {"status": "resolved", "id": 7581, "label": "Ganymède",
                                         "basis": "quest:1631/startPosition"})
        self.assertEqual(action["maps"], [{"status": "resolved", "id": 241443329,
                                           "basis": "quest:1631/startPosition"}])

    def test_quest_end_npc_comes_from_the_last_step_objective(self):
        npc = self._action(2203, 2, 1)["npc"]
        self.assertEqual((npc["id"], npc["basis"]), (7581, "quest:1631/step:2251/objective:9740(type 9)"))

    def test_npc_without_quest_context_is_never_guessed(self):
        self.assertEqual(self._action(2203, 2, 2)["npc"], {"status": "unknown", "reason": "quest_context_absent"})
        self.assertEqual(self._action(2209, 1, 1).get("npc"), None)
        combat = {"type": "combat", "refs": []}
        self.assertEqual(resolve_npc(self.game, combat, {"status": "resolved", "id": 1608})["reason"],
                         "action_type_has_no_npc_role")

    def test_npc_is_narrowed_by_item_objective_then_by_exact_step_map_only(self):
        quest = {"status": "resolved", "id": 1608}
        deliver = {"type": "deliver", "refs": [{"kind": "item", "dofusdb_id": 16050}]}
        self.assertEqual(resolve_npc(self.game, deliver, quest)["id"], 2774)
        talk = {"type": "npc_talk", "refs": []}
        self.assertEqual(resolve_npc(self.game, talk, quest)["status"], "ambiguous")
        on_map = resolve_npc(self.game, talk, quest, step_map=147326976)
        self.assertEqual((on_map["id"], on_map["basis"]),
                         (2778, "quest:1608/step:2228/objective:9413(type 1)/at_step_map:147326976"))
        # 95422464 hosts objectives of two different NPCs: stays ambiguous.
        self.assertEqual(resolve_npc(self.game, talk, quest, step_map=95422464)["status"], "ambiguous")

    def test_absent_context_resolves_only_on_a_unique_unclaimed_objective_match(self):
        self.assertEqual(self.decisions[1312], {"status": "resolved", "id": 1608,
                                                "basis": "objectives_match:item:16050"})
        self.assertEqual(self._action(2209, 1, 2)["npc"]["id"], 2774)
        claimed = decide_absent(self.game, 1312, {("item", 16050)}, {1608: {77}})
        self.assertEqual((claimed["status"], claimed["other_ganymede_quests"]), ("unknown", [77]))
        self.assertEqual(decide_absent(self.game, 1312, set(), {})["reason"],
                         "no_item_or_monster_ref_in_quest_blocks")
        self.assertEqual(decide_absent(self.game, 1312, {("item", 1)}, {})["reason"],
                         "no_game_objective_names_block_refs")

    def test_ambiguous_crosswalk_quest_keeps_its_candidates_without_evidence(self):
        self.assertEqual(self.decisions[1853], {"status": "ambiguous", "candidates": [2159, 2203],
                                                "reason": "no_candidate_matches_block_refs"})
        extracts = copy.deepcopy(self.extracts)
        extracts[2]["steps"][0]["actions"][0]["refs"] = [{"kind": "item", "dofusdb_id": 23360, "quantity": None}]
        decided = resolve_contexts(self.game, extracts)[1853]
        self.assertEqual((decided["status"], decided["id"]), ("resolved", 2159))

    def test_lot1_quest_missing_from_game_is_a_contradiction(self):
        status = action_quest(self.game, _quest(1, 999999, "crosswalk"), {})
        self.assertEqual(status, {"status": "unknown", "reason": "quest_not_in_game_data", "lot1_id": 999999})

    def test_maps_resolve_only_on_one_outdoor_map_of_the_named_world(self):
        maps = self._action(2203, 2, 5)["maps"]
        self.assertEqual(maps[0], {"cell": [7, -4], "status": "unknown", "reason": "no_map_at_cell"})
        self.assertEqual(self.docs[2209]["steps"][0]["position_map"],
                         {"status": "resolved", "id": 68419587, "basis": "cell:Douze[7,-4]"})
        self.assertEqual(self.maps.resolve("Douze", 5, -18)["id"], 191105026)  # indoor 222564354 excluded
        self.assertEqual(self.maps.resolve("Incarnam", -2, -3),
                         {"status": "resolved", "id": 154010883, "basis": "cell:Incarnam[-2,-3]"})
        xelorium = self.maps.resolve("Xelorium", 1, 6)
        self.assertEqual(xelorium["status"], "ambiguous")
        self.assertEqual(xelorium["candidates"], [145098752, 145228295, 145228299, 145228303,
                                                  145229319, 145229323])
        self.assertEqual(self.docs[2203]["steps"][2]["position_map"]["reason"], "world_name_not_in_game_data")
        self.assertNotIn("position_map", self.docs[2293]["steps"][0])

    def test_quantities_come_from_objectives_and_mismatches_are_reported(self):
        quest = {"status": "resolved", "id": 848}
        self.assertEqual(resolve_quantity(self.game, {"kind": "item", "dofusdb_id": 12872, "quantity": None}, quest),
                         {"status": "resolved", "value": 30, "basis": "quest:848/step:1463/objective:5316(type 3)"})
        self.assertEqual(resolve_quantity(self.game, {"kind": "item", "dofusdb_id": 28361, "quantity": None}, quest)
                         ["reason"], "quantity_not_in_quest_objectives")
        kinds = {c["kind"]: c for c in self.docs[2209]["contradictions"]}
        self.assertEqual(kinds["quantity_differs_from_objectives"]["game"], [30])
        self.assertEqual(kinds["ref_not_in_game_data"]["ref"], "monster:999999")
        self.assertEqual(self._action(2209, 1, 5)["refs"][0]["entrance_map"], 120063489)

    def test_unknown_types_stay_unknown_with_their_signals(self):
        self.assertEqual(self._action(2203, 2, 3)["type"], {"status": "unknown",
                                                           "reason": "no_structured_signal_in_extract"})
        self.assertEqual(self._action(2203, 2, 4)["type"]["signals"], ["item_ref"])

    def test_documents_count_every_status_and_hold_no_source_text(self):
        summary = self.docs[2203]["summary"]["by_category"]
        self.assertEqual(summary["npc"], {"resolved": 2, "ambiguous": 0, "unknown": 1})
        text = dump_rows(self.docs[2203], ("contradictions", "steps"))
        self.assertEqual(json.loads(text), self.docs[2203])
        labels = {"Réponses à tout", "Ganymède"}
        found = set()
        for step in self.docs[2203]["steps"]:
            for action in step["actions"]:
                found |= {action.get(k, {}).get("label") for k in ("quest", "npc")} - {None}
        self.assertEqual(found, labels)


class Cli(unittest.TestCase):
    def test_write_creates_one_file_per_guide_and_leaves_extracts_untouched(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            extracts, output = root / "extracts", root / "out"
            extracts.mkdir()
            for extract in _extracts():
                (extracts / f"{extract['source']['guide_id']}.json").write_text(json.dumps(extract), encoding="utf-8")
            (extracts / "_completeness.json").write_text(
                json.dumps({"summary": {"crosswalk_ambiguous_quests": [602, 1853]}}), encoding="utf-8")
            before = {p.name: p.read_bytes() for p in extracts.iterdir()}
            pin = root / "pin.json"
            pin.write_text(json.dumps(_pin()), encoding="utf-8")
            args = ["resolve", "--pin", str(pin), "--game-data", str(GAME), "--extracts", str(extracts),
                    "--output-dir", str(output), "--write", "--json"]
            with redirect_stdout(io.StringIO()) as printed:
                self.assertEqual(cli.main(args), 0)
            first = {p.name: p.read_bytes() for p in output.iterdir()}
            with redirect_stdout(io.StringIO()):
                self.assertEqual(cli.main(args), 0)
            self.assertEqual(first, {p.name: p.read_bytes() for p in output.iterdir()})
            self.assertEqual(before, {p.name: p.read_bytes() for p in extracts.iterdir()})
            self.assertEqual(sorted(first), ["2203.json", "2209.json", "2293.json", "_resolution.json"])
            report = json.loads(printed.getvalue())
            self.assertEqual(report["crosswalk_ambiguous_quests"]["602"]["reason"],
                             "no_action_uses_this_ganymede_quest")
            self.assertEqual(report["local_gaps"]["step_worlds_without_game_world"], {"Harebourg": 1})
            self.assertEqual(len(report["guides"]), 3)

    def test_missing_game_data_exits_2(self):
        with tempfile.TemporaryDirectory() as folder:
            pin = Path(folder) / "pin.json"
            pin.write_text(json.dumps(_pin()), encoding="utf-8")
            with redirect_stdout(io.StringIO()), mock.patch("sys.stderr", io.StringIO()):
                self.assertEqual(cli.main(["resolve", "--pin", str(pin), "--game-data", folder]), 2)


class CommittedData(unittest.TestCase):
    """The versioned results: one per lot-1 extract, closed statuses, pinned release."""
    RESOLVED = cli.OUTPUT

    def test_one_resolution_per_extract_with_same_steps_and_closed_statuses(self):
        pin = game_data.load_pin(cli.PIN)
        extracts = sorted(cli.EXTRACTS.glob("[0-9]*.json"))
        self.assertEqual(len(extracts), 95)
        for path in extracts:
            source = json.loads(path.read_text(encoding="utf-8"))
            doc = json.loads((self.RESOLVED / path.name).read_text(encoding="utf-8"))
            self.assertEqual((doc["format"], doc["game_data"]["release"], doc["editorial_text_stored"]),
                             ("atlas.ganymede_resolution/v1", pin["release"], False))
            self.assertEqual([s["stable_id"] for s in doc["steps"]], [s["stable_id"] for s in source["steps"]])
            for step, raw in zip(doc["steps"], source["steps"]):
                self.assertEqual([a["n"] for a in step["actions"]], [a["n"] for a in raw["actions"]])
                for status in _statuses(step):
                    self.assertIn(status["status"], {"resolved", "ambiguous", "unknown"})
                    if status["status"] == "ambiguous":
                        self.assertGreaterEqual(len(status["candidates"]), 2)
                    elif status["status"] == "unknown":
                        self.assertTrue(status["reason"])
                    else:
                        self.assertTrue(status.get("basis"))
        report = json.loads((self.RESOLVED / "_resolution.json").read_text(encoding="utf-8"))
        self.assertEqual(report["summary"]["guides"], 95)


def _statuses(step):
    if "position_map" in step:
        yield step["position_map"]
    for action in step["actions"]:
        yield action["type"]
        for key in ("quest", "npc"):
            if key in action:
                yield action[key]
        yield from action.get("maps", [])
        for ref in action.get("refs", []):
            yield ref
            if "quantity" in ref:
                yield ref["quantity"]


if __name__ == "__main__":
    unittest.main()

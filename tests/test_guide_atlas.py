"""The generator of the Atlas guides, and the automatic check that blocks one."""
from __future__ import annotations

import copy
import json
import re
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from app.modules.encyclopedia.services.guide_atlas_edits import GuideEdits
from app.modules.encyclopedia.services.guide_atlas_library import AtlasGuideLibrary
from tests.atlas_guide_whole import whole
from tools.ganymede_guides import hand
from tools.guide_atlas import __main__ as cli
from tools.guide_atlas import arrivals, catalog, exits, fidelity, header, lines, opponents, ready, routes, settled, travel, worlds
from tools.guide_atlas.build import _told, build_guide, dump, shipped
from tools.guide_atlas.check import _runs, blocking
from tools.guide_atlas.facts import GUIDES, load
from tools.guide_atlas.fidelity import expected, gaps, misread
from tools.guide_atlas.header import preparation
from tools.guide_atlas.layout import text
from tools.guide_atlas.lines import Writer, tidy


def _json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def _at(x: int, y: int) -> dict:
    return {"do": "at", "to": [x, y]}


def _walk(maps: int, to: str) -> dict:
    return {"do": "walk", "maps": maps, "to": to}


class GuideAtlasTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.facts = load()

    def test_no_whole_guide_is_blocked(self) -> None:
        for number in catalog.GUIDES:
            with self.subTest(guide=number):
                guide = whole(number)
                self.assertEqual(blocking(guide, _json(GUIDES / f"ganymede_extracted/{number}.json"), self.facts), [])

    def test_shipped_guides_and_index_are_what_the_generator_writes(self) -> None:
        listed = {row["ganymede_guide_id"]: row for row in _json(GUIDES / "ganymede_main_index.json")["guides"]}
        for number in (2212, 2263):
            guide = build_guide(_json(GUIDES / f"ganymede_extracted/{number}.json"),
                                _json(GUIDES / f"ganymede_resolved/{number}.json"), listed[number], self.facts)
            self.assertEqual(dump(shipped(guide, self.facts)), (cli.OUTPUT / f"{number}.json").read_text(encoding="utf-8"))
        self.assertEqual(cli.index(cli.OUTPUT), (cli.OUTPUT / "index.json").read_text(encoding="utf-8"))
        self.assertEqual({row["id"] for row in _json(cli.OUTPUT / "index.json")["guides"]},
                         {str(number) for number in catalog.GUIDES})

    def test_a_windows_checkout_gives_the_same_index_and_opens_the_same_guides(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            checkout = Path(folder)
            for path in cli.OUTPUT.glob("*.json"):
                (checkout / path.name).write_bytes(path.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
            self.assertEqual(cli.index(checkout), (cli.OUTPUT / "index.json").read_text(encoding="utf-8"))
            library = AtlasGuideLibrary(checkout, edits=GuideEdits(checkout / "edits"))
            self.assertEqual(library.load("2212")["id"], _json(cli.OUTPUT / "2212.json")["id"])

    def test_a_moved_step_a_lost_box_a_wrong_name_and_a_foreign_link_block(self) -> None:
        source = _json(GUIDES / "ganymede_extracted/2212.json")
        good = whole(2212)

        def problems(change) -> str:
            guide = copy.deepcopy(good)
            change(guide)
            return " | ".join(blocking(guide, source, self.facts))

        self.assertIn("ordre différents", problems(lambda guide: guide["steps"].reverse()))
        self.assertIn("oubliée", problems(lambda guide: guide["steps"][8]["lines"].pop(4)))
        self.assertIn("autre ordre", problems(lambda guide: guide["steps"][8]["lines"].reverse()))
        self.assertIn("nom du jeu différents", problems(
            lambda guide: guide["steps"][8]["lines"][2].update(t=[["Pomme", "item", 381]])))
        self.assertIn("étranger", problems(
            lambda guide: guide["steps"][8]["lines"][0].update(t=[["Voir https://example.org"]])))

    def test_no_guide_carries_a_source_link_or_image(self) -> None:
        for path in cli.OUTPUT.glob("*.json"):
            self.assertIsNone(re.search(r"https?://|<img|data_base64", path.read_text(encoding="utf-8")), path.name)

    def test_an_object_asked_with_and_without_its_quest_is_counted_once(self) -> None:
        def action(number: int, quantity: int) -> dict:
            ref = {"kind": "item", "id": 381, "quantity": quantity, "status": "resolved"}
            return {"n": number, "type": "prepare", "checklist": True, "refs": [ref]}

        def step(number: int, quantity: int, quest: int | None) -> tuple[dict, dict]:
            made = action(1, quantity)
            return ({"step": number, "actions": [made]},
                    {"step": number, "actions": [{"refs": made["refs"], "quest": {"id": quest, "status": "resolved"}}]})

        rows = preparation([step(1, 20, None), step(2, 5, 999999)], self.facts)["items"]
        self.assertEqual([(row["id"], row["quantity"]) for row in rows], [(381, 20)])

    def _written(self, *units: dict) -> tuple[list, dict, dict]:
        source = {"n": 1, "type": "move", "checklist": True, "refs": [], "units": list(units)}
        lines = Writer(self.facts, 2212).write(source, {"n": 1, "refs": []})
        rows = [{"id": f"a1.{index}" if index else "a1", "t": line.runs, **({"r": line.todo} if line.todo else {})}
                for index, line in enumerate(lines)]
        return ["".join(run[0] for run in line.runs) for line in lines], {"lines": rows}, {"actions": [source]}

    def test_every_change_to_a_gesture_is_caught(self) -> None:
        text, step, source = self._written(
            {"path": [{"do": "at", "to": [4, -7]}]}, {"path": [{"do": "walk", "maps": 2, "to": "up"}]},
            {"path": [{"do": "obtain", "item": 381, "quantity": 3}]})
        self.assertEqual(text, ["Aller en [4,-7]", "Aller 2 maps en haut", f"Obtenir 3 × {self.facts.name('items', 381)}"])
        self.assertEqual(gaps(step, source, self.facts, 2212), [])
        for line, old, new in ((0, "[4,-7]", "[4,7]"), (1, "2 maps", "3 maps"), (1, "en haut", "en bas"), (2, "3 ×", "5 ×")):
            with self.subTest(change=new):
                changed = copy.deepcopy(step)
                run = next(run for run in changed["lines"][line]["t"] if old in run[0])
                run[0] = run[0].replace(old, new)
                self.assertTrue(gaps(changed, source, self.facts, 2212))

    def test_the_raw_page_is_compared_with_the_facts(self) -> None:
        _, _, source = self._written({"path": [{"do": "at", "to": [4, -7]}]}, {"path": [{"do": "ref", "item": 381}]})
        page = 'Go to [4,-7]<br><item dofusdb="381">x</item>'
        self.assertEqual(misread(page, source), [])
        self.assertTrue(misread(page + "<br>1 map left", source))
        self.assertTrue(misread(page.replace("381", "382"), source))

    def test_no_object_is_left_without_a_name(self) -> None:
        for path in cli.OUTPUT.glob("[0-9]*.json"):
            text = path.read_text(encoding="utf-8")
            self.assertNotRegex(text, r"(objet|monstre|donjon|quête) n° \d", path.stem)
            names = [row["name"] for row in json.loads(text)["header"]["preparation"]["items"]]
            self.assertTrue(all(names), path.stem)
            self.assertEqual(sum("Dragodinde" in name for name in names),
                             len({name for name in names if "Dragodinde" in name}), path.stem)

    def test_a_guide_is_resumed_from_the_step_the_source_says(self) -> None:
        guide = whole(2251)
        lines = ["".join(run[0] for run in line["t"]) for line in guide["steps"][57]["lines"]]
        self.assertIn("Facultatif, terminer le guide « Koalaks » à partir de l'étape 3", lines)
        for path in cli.OUTPUT.glob("[0-9]*.json"):
            self.assertNotRegex(path.read_text(encoding="utf-8"), r"», étape 1\b", path.stem)

    def test_what_must_be_done_first_is_never_listed_twice(self) -> None:
        needs = {"quests": [{"id": 7}], "guides": [{"title": "Srambad 1"}], "told": [
            {"step": 1, "t": [["Avoir terminé le guide « Srambad 1 »"]]},
            {"step": 1, "t": [["La quête "], ["Deux", "quest", 7], [", le guide « Srambad 1 »"]]},
            {"step": 1, "t": [["Avoir terminé le guide « Srambad 1 » pour la partie de niveau 160"]]},
            {"step": 1, "t": [["Terminer le guide « Srambad 2 »"]]}]}
        header.once({"prerequisites": needs, "preparation": {"notes": []}})
        self.assertEqual(["".join(run[0] for run in row["t"])[-10:] for row in needs["told"]], ["niveau 160", "Srambad 2 »"[-10:]])

    def test_lines_that_repeat_an_unread_gesture_are_said_once(self) -> None:
        text, _, _ = self._written({"more": 3}, {"more": 5}, {"path": [{"do": "exit"}]}, {"more": 1})
        self.assertEqual(text, ["Action à préciser", "Sortir", "Action à préciser"])

    def test_the_name_of_an_npc_never_changes_after_a(self) -> None:
        for path in cli.OUTPUT.glob("[0-9]*.json"):
            for step in _json(path)["steps"]:
                for line in step["lines"]:
                    self.assertNotRegex("".join(run[0] for run in line["t"]), r"[Pp]arler à Les? ", path.name)

    def test_a_dialogue_stays_on_the_line_of_its_npc(self) -> None:
        text, _, _ = self._written({"path": [{"do": "talk", "npcs": [393]}, {"do": "say", "text": 824076}]})
        self.assertEqual(len(text), 1)
        self.assertRegex(text[0], r"^Parler à .+, répondre « Demander ")

    # -- travel: the only thing left out of the source -----------------------------
    def _travel(self, *units: list[dict], start=(-6, -3), after=None, world="Douze", **flags) -> tuple[list[dict], list[str]]:
        """The facts left in the first of two steps, and what the control says of it."""
        step = {"step": 1, "position": {"world": world, "x": start[0], "y": start[1]},
                "actions": [{"n": n, "units": [{"path": path, **(flags if n == len(units) else {})}]}
                            for n, path in enumerate(units, 1)]}
        steps = [step]
        if after:
            steps.append({"step": 2, "position": {"world": world, "x": after[0], "y": after[1]}, "actions": []})
        simple = travel.simplify(steps, self.facts)[0]
        left = [fact for action in simple["actions"] for unit in action["units"] for fact in unit["path"]]
        return left, travel.lost(step, simple, self.facts)

    def test_an_outdoor_way_becomes_its_arrival_once(self) -> None:
        left, problems = self._travel([_walk(1, "left")], [_walk(2, "down")], after=(-7, -1))
        self.assertEqual((left, problems), ([_at(-7, -1)], []))
        zaap = next(key for key, place in self.facts.zaaps.items() if key[0][0] == "subareas" and (place[0] + 1, place[1]) in self.facts.outside)
        x, y = self.facts.zaaps[zaap]
        left, problems = self._travel([{"do": "zaap", "subareas": list(zaap[0][1])}, _walk(1, "right")], after=(x + 1, y))
        self.assertEqual((left, problems), ([_at(x + 1, y)], []))

    def test_one_leaves_the_house_before_travelling(self) -> None:
        house = [{"do": "enter", "at": "maison"}]
        left, problems = self._travel(house, [_at(-7, -3)], [{"do": "exit"}], [_walk(1, "left")], after=(-7, -3))
        self.assertEqual((left, problems), ([*house, {"do": "exit"}, _at(-7, -3)], []))

    def test_the_maps_walked_inside_before_the_exit_stay(self) -> None:
        tree = [{"do": "enter", "at": "maison"}]
        left, problems = self._travel(tree, [_walk(1, "left")], [{"do": "exit"}], [_walk(2, "down")], after=(-7, -1))
        self.assertEqual((left, problems), ([*tree, _walk(1, "left"), {"do": "exit"}, _at(-7, -1)], []))

    def test_one_goes_out_before_taking_the_zaap(self) -> None:
        zaap = {"do": "zaap", "to": [5, 7]}
        slots = travel.slots_of({"actions": [{"n": 1, "units": [{"path": [fact]} for fact in ({"do": "at", "to": [8, 7]}, dict(zaap), {"do": "exit"}, dict(zaap), _walk(3, "right"))]}]})
        arrivals.without_stops(slots, (0, 0), (8, 7), self.facts)
        left = [fact["do"] for unit in slots[0].action["units"] if not unit.get("gone") for fact in unit["path"]]
        self.assertEqual(left, ["at", "exit", "at", "walk"])

    def test_a_way_inside_or_uncertain_or_in_another_world_is_kept(self) -> None:
        cave, way = [{"do": "enter", "at": "grotte"}], [_walk(1, "left")]
        self.assertEqual(self._travel(cave, way)[0], [*cave, *way])
        self.assertEqual(self._travel(way, after=(20, 20))[0], way)  # the next step is elsewhere
        self.assertEqual(self._travel(way, start=(-600, -600))[0], way)  # no such map in the game
        there = {**_at(-7, -3), "end": True}  # the way stays, and says where it ends
        self.assertEqual(self._travel(way, after=(-7, -3), world="Xelorium"), ([*way, there], []))
        self.assertEqual(self._travel(way, after=(-7, -3), miss=True, more=2)[0], way)  # something there was not read

    def test_a_road_with_a_ride_becomes_its_arrival(self) -> None:
        way = [_at(-7, -3), {"do": "ride", "at": "bateau"}, _walk(1, "left")]
        slots = travel.slots_of({"actions": [{"n": 1, "units": [{"path": copy.deepcopy(way)}]}]})
        routes.shorten(slots, (-7, -3))
        self.assertEqual(slots[0].unit["path"], way[:1])
        kept = travel.slots_of({"actions": [{"n": 1, "units": [{"path": copy.deepcopy(way)}]}]})
        routes.shorten(kept, (20, 20))  # the next step is elsewhere: the way stays
        self.assertEqual(kept[0].unit["path"], way)

    def test_the_way_to_the_next_step_is_read_before_its_position(self) -> None:
        zone, stairs = {"do": "in_place", "areas": [54]}, {"do": "named", "name": 545571}

        def turned(*path: dict) -> list[dict]:
            slots = travel.slots_of({"actions": [{"n": 1, "units": [{"path": [fact]} for fact in copy.deepcopy([*path])]}]})
            order = arrivals.rotated(slots, (2, 2))
            arrivals.arrival_last(slots, None, (2, 2))
            left = [fact for unit in slots[0].action["units"] if not unit.get("gone") for fact in unit["path"]]
            self.assertEqual([fact["do"] for fact in left], [fact["do"] for fact in order])
            return left

        self.assertEqual(turned(_at(2, 2), zone, stairs, _walk(1, "left")), [stairs, _walk(1, "left"), {**_at(2, 2), "end": True}, zone])
        self.assertEqual(turned(_at(2, 2), _walk(1, "left"), stairs), [_walk(1, "left"), stairs, {**_at(2, 2), "arrive": True}])
        fight = {"do": "group_fight"}  # it starts there, not on the way
        self.assertEqual(turned(_at(2, 2), fight, {"do": "exit"}, _walk(1, "left"))[-1], fight)
        click = {"do": "click", "at": "coffre"}
        self.assertEqual(turned(_at(2, 2), _walk(1, "left"), click)[0], _at(2, 2))  # done once there

    def test_an_object_won_on_a_monster_says_so(self) -> None:
        writer = lines.Writer(self.facts, 2286)
        said = writer.write({"n": 1, "units": [{"path": [{"do": "ref", "item": 26096}, {"do": "rate", "percent": "10"}, {"do": "ref", "monster": 6790}]}]}, {})
        self.assertEqual("".join(run[0] for run in said[0].runs), "Jouet brigandin à 10 % sur Démoloch")

    def test_the_control_blocks_anything_else_that_goes(self) -> None:
        talk = {"do": "talk", "npcs": [393]}
        step = {"position": {"world": "Douze", "x": -6, "y": -3},
                "actions": [{"n": 1, "units": [{"path": [_walk(1, "left")]}, {"path": [talk]}, {"path": [_at(-9, -3)]}]}]}

        def said(*path: dict) -> list[str]:
            return travel.lost(step, {**step, "actions": [{"n": 1, "units": [{"path": list(path)}]}]}, self.facts)

        self.assertEqual(said(_at(-7, -3), talk, _at(-9, -3)), [])
        self.assertTrue(said(_at(-7, -3), _at(-9, -3)))  # the dialogue is lost
        self.assertTrue(said(_at(-7, -3), talk))  # a position of the source is lost
        self.assertTrue(said(_at(-8, -3), talk, _at(-9, -3)))  # a position nobody wrote
        source = _json(GUIDES / "ganymede_extracted/2211.json")
        guide = whole(2211)
        guide["steps"][5]["lines"].pop(2)  # "Sortir"
        self.assertIn("étape 6", " | ".join(blocking(guide, source, self.facts)))

    # -- every position once ---------------------------------------------------------
    def _shown(self, number: int, step: int) -> list[str]:
        return ["".join(run[0] for run in line["t"]) for line in whole(number)["steps"][step - 1]["lines"]]

    def test_in_a_dimension_one_goes_out_first_and_the_position_ends_the_way(self) -> None:
        self.assertEqual(self._shown(2245, 29)[-2:], ["Sortir", "Aller 2 maps à gauche jusqu'à [2,2] · Srambad"])
        self.assertEqual(self._shown(2245, 30)[0], "Entrer dans l'Avant-poste des Voyageurs")  # one already stands there

    def test_a_step_that_starts_elsewhere_says_it_first(self) -> None:
        steps = [{"step": number, "position": {"world": "Douze", "x": x, "y": -3},
                  "actions": [{"n": 1, "units": [{"path": path}]}]}
                 for number, (x, path) in enumerate(((-6, [_at(-7, -3)]), (-7, [{"do": "exit"}]), (20, [{"do": "exit"}]), (20, [])), 1)]
        self.assertEqual([step.get("start", False) for step in travel.simplify(steps, self.facts)], [True, False, True, False])

    def test_a_position_that_is_never_said_blocks(self) -> None:
        guide, source = whole(2211), _json(GUIDES / "ganymede_extracted/2211.json")
        step = next(step for step in guide["steps"] if step["lines"][0]["id"] == arrivals.START)
        del step["lines"][0]
        self.assertIn("jamais dite", " | ".join(blocking(guide, source, self.facts)))

    def test_a_zaap_gives_way_to_its_position_even_in_a_dimension(self) -> None:
        amakna = next(zone for zone, row in self.facts.tables["subareas"].items() if self.facts.text(row["nameId"]) == "Village d'Amakna")
        zaap = {"do": "zaap", "subareas": [amakna]}
        left, problems = self._travel([{"do": "exit"}], [zaap], [{"do": "enter", "at": "grotte"}], world="Srambad", start=(2, 2))
        self.assertEqual(left[1], {**_at(-2, 0), "stop": True, "world": "Douze"})
        self.assertEqual(problems, [])
        self.assertEqual(self._travel([zaap], [_at(5, 1)], [{"do": "talk", "npcs": [393]}], world="Srambad", start=(2, 2))[0][0]["to"], [5, 1])

    def test_the_zaap_beside_a_position_is_never_a_second_goal(self) -> None:
        for before in ([], [{"do": "enter", "at": "grotte"}]):
            left, problems = self._travel(before, [_at(-7, -3), {"do": "zaap", "to": [-2, 0]}], [{"do": "through", "at": "passage"}])
            self.assertEqual((left[len(before)], problems), (_at(-7, -3), []))
            self.assertNotIn([-2, 0], [fact.get("to") for fact in left])
        for step in (39, 43):
            self.assertIn("Retourner dans la zone Marécages nauséabonds en [-6,-3]", self._shown(2211, step))

    def test_no_line_of_the_95_guides_takes_a_zaap(self) -> None:
        for path in cli.OUTPUT.glob("[0-9]*.json"):
            for step in _json(path)["steps"]:
                for line in step["lines"]:
                    text = "".join(run[0] for run in line["t"])
                    if not text.startswith("Conseil"):  # nothing but the anomaly one clicks to travel in time
                        self.assertNotRegex(text, r"[Pp]rendre le (zaap|zaapi)\b", f"{path.stem} étape {step['n']}")

    def test_the_quest_under_way_is_only_named_when_it_starts_or_ends(self) -> None:
        def path(*facts: dict, quests: list[int]) -> list[dict]:
            steps = [{"step": 1, "position": None, "actions": [{"n": 1, "units": [{"path": [fact]} for fact in facts]}]}]
            simple = travel.simplify(copy.deepcopy(steps), self.facts, [quests])
            self.assertEqual(travel.lost(steps[0], simple[0], self.facts, None, quests=tuple(quests)), [])
            return [fact for unit in simple[0]["actions"][0]["units"] for fact in unit["path"]]

        start, moves, other = {"do": "start_quest", "quest": 7}, {"do": "quest_moves", "quest": 7}, {"do": "quest", "quest": 8}
        self.assertEqual(path(start, moves, other, quests=[7]), [start, other])
        self.assertEqual(path(start, moves, other, quests=[7, 8]), [start, moves, other])  # the name tells them apart

    # -- what the header takes from the centre --------------------------------------------
    def _header_of(self, *actions: tuple[str, dict]) -> tuple[list[str], list[str], list[str]]:
        """(what stays in the centre, notes of "Ressources", lines of "À faire") for one first step."""
        steps = [{"step": 1, "actions": [{"n": n, "type": kind, "checklist": kind == "prepare", "units": [unit]}
                                         for n, (kind, unit) in enumerate(actions, 1)]}]
        counted: dict[int, int | None] = {}
        for _, item, quantity, _ in ready.asked(steps, self.facts):
            counted[item] = max(counted.get(item) or 0, quantity or 0)
        left, notes, needs = ready.strip(steps, 60, counted, lambda unit: _told(unit, self.facts, 2212))
        told = {*fidelity.written([*notes, *needs], self.facts)}
        text = [["".join(run[0] for run in row["t"]) for row in rows] for rows in (notes, needs)]
        self.assertEqual(ready.lost(steps[0], left[0], lambda units: expected(units, self.facts, 2212), told,
                                    "\n".join(text[1]), counted, 60), [])
        return [fact["do"] for action in left[0]["actions"] for unit in action["units"] for fact in unit["path"]], *text

    def test_a_list_to_bring_leaves_the_centre_and_keeps_what_the_count_cannot_say(self) -> None:
        item = {"do": "ref", "item": 381, "quantity": 20}
        centre, notes, needs = self._header_of(
            ("mention", {"path": [{"do": "phrase", "key": "prepare_list"}], "list": True}), ("prepare", {"path": [item]}),
            ("prepare", {"path": [{**item, "quantity": 3}, {"do": "not_used"}]}), ("move", {"path": [_at(4, 5)]}))
        name = self.facts.name("items", 381)
        self.assertEqual((centre, notes, needs), (["at"], [f"3 × {name} (ne sera pas consommé)"], []))

    def test_what_must_be_done_first_leaves_the_centre(self) -> None:
        centre, notes, needs = self._header_of(
            ("mention", {"path": [{"do": "phrase", "key": "level_advised", "n": [60]}]}),
            ("mention", {"path": [{"do": "phrase", "key": "prerequisites"}], "list": True, "when": ["optional"]}),
            ("follow_guide", {"path": [{"do": "ref", "guide": 2211, "step": 1}]}), ("move", {"path": [{"do": "exit"}]}))
        self.assertEqual((centre, notes, needs), (["exit"], [], ["Le guide « Dofus Émeraude » (facultatif)"]))

    def test_an_object_that_is_in_neither_place_blocks(self) -> None:
        source, guide = _json(GUIDES / "ganymede_extracted/2211.json"), whole(2211)
        bring = guide["header"]["preparation"]
        row = next(row for row in bring["items"] if row["step"] == 5 and row["quantity"])
        row["quantity"] -= 1
        self.assertTrue(blocking(guide, source, self.facts))
        bring["items"].remove(row)
        self.assertTrue(blocking(guide, source, self.facts))

    def test_no_list_to_bring_is_left_in_the_centre(self) -> None:
        for path in cli.OUTPUT.glob("[0-9]*.json"):
            for step in _json(path)["steps"]:
                for line in step["lines"]:
                    self.assertNotRegex("".join(run[0] for run in line["t"]), r"^(Prérequis|Niveau conseillé|À préparer) ?:", f"{path.stem} étape {step['n']}")

    # -- ticks, and what is left to the owner -----------------------------------
    def test_only_a_listed_object_or_monster_has_its_own_tick(self) -> None:
        ticked = 0
        for path in cli.OUTPUT.glob("[0-9]*.json"):
            for step in _json(path)["steps"]:
                for line in step["lines"]:
                    if line.get("check"):
                        ticked += 1
                        self.assertNotRegex(line["t"][0][0], r"^(Sortir|Aller|Prendre le zaap|Parler)", path.name)
        self.assertGreater(ticked, 1000)

    def test_a_line_is_listed_only_for_a_missing_picture_or_information(self) -> None:
        def listed(*units: dict, image: int = 0) -> list[tuple[str, list[str]]]:
            source = {"n": 1, "type": "move", "checklist": False, "refs": [], "units": list(units)}
            if image:
                source["image"] = {"count": image}
            return [("".join(run[0] for run in line.runs), line.todo)
                    for line in Writer(self.facts, 2212).write(source, {"n": 1, "refs": []})]

        self.assertEqual(listed({"path": [{"do": "enter", "at": "boutique"}]}, image=1), [("Entrer dans la boutique", [])])
        self.assertEqual(listed({"path": [{"do": "exit"}], "more": 3}), [("Sortir", [])])  # the words left change nothing
        self.assertEqual(listed({"path": [{"do": "exit"}], "more": 3, "miss": True}), [("Sortir", ["info"])])
        self.assertEqual(listed({"path": [{"do": "click", "at": "levier"}]}, image=1), [("Cliquer sur le levier", ["capture"])])
        self.assertEqual(listed({"path": [{"do": "click", "at": "levier"}]}, {"path": [{"do": "side", "side": "center"}]}),
                         [("Cliquer sur le levier au centre", [])])

    def test_counts_tell_pictures_informations_and_advice_apart(self) -> None:
        for row in _json(cli.OUTPUT / "index.json")["guides"]:
            asked = [set(line["r"]) for step in _json(cli.OUTPUT / f"{row['id']}.json")["steps"]
                     for line in step["lines"] if "r" in line]
            self.assertEqual(row["counts"]["advice"], sum("conseil" in reasons for reasons in asked))
            self.assertEqual(row["counts"]["photos"], sum("capture" in reasons and "conseil" not in reasons for reasons in asked))
            self.assertEqual(row["counts"]["infos"], sum("info" in reasons for reasons in asked))
            unknown = sum(any(said in text(line) for said in (opponents.UNKNOWN, opponents.UNKNOWN_BOTH, opponents.UNKNOWN_MODE)) and "conseil" not in line.get("r", ())
                          for step in whole(int(row["id"]))["steps"] for line in step["lines"])
            self.assertEqual(row["counts"]["infos"], unknown, row["id"])  # only the fights nobody can name yet

    def test_a_star_or_a_fourth_reason_blocks(self) -> None:
        guide, source = copy.deepcopy(whole(2212)), _json(GUIDES / "ganymede_extracted" / "2212.json")
        self.assertEqual(blocking(guide, source, self.facts), [])
        line = guide["steps"][0]["lines"][0]
        line["t"], line["r"] = [*line["t"], [" *"]], ["lieu"]
        told = " ".join(blocking(guide, source, self.facts))
        self.assertIn("astérisque de marquage", told)
        self.assertIn("raison inconnue", told)

    def test_what_is_unknown_is_listed_not_guessed(self) -> None:
        source = {"n": 1, "type": "npc_talk", "checklist": False, "refs": [], "units": [{"path": [{"do": "talk", "npcs": []}], "more": 0}]}
        line = Writer(self.facts, 2212).write(source, {"n": 1, "refs": []})[0]
        self.assertEqual("".join(run[0] for run in line.runs), "Parler au PNJ à repérer")
        self.assertIn("info", line.todo)

    def test_a_hand_written_sentence_that_forgets_a_name_blocks(self) -> None:
        unit = {"path": [{"do": "talk", "npcs": [5]}, _at(4, 5)], "hand": "k"}
        for template, forgotten in (("Aller en {@}", False), ("Continuer", True)):
            with self.subTest(template=template), patch.object(hand, "table", return_value={"k": template}):
                told = [token for token in expected([unit], self.facts, 2212) if token[0] == "phrase écrite à la main"]
                self.assertEqual(bool(told), forgotten, told)

    def test_every_hand_written_sentence_is_used_and_has_no_position_outside_a_link(self) -> None:
        used = {unit["hand"] for path in (GUIDES / "ganymede_extracted").glob("[0-9]*.json") for step in _json(path)["steps"]
                for action in step["actions"] for unit in action["units"] if "hand" in unit}
        self.assertLessEqual(used, set(hand.table()))
        for sentence in hand.table().values():
            self.assertNotRegex(sentence, r"\[-?\d+, ?-?\d+\]|https?:")

    # -- fights ------------------------------------------------------------------
    @staticmethod
    def _game(objectives: list[dict], text: str = "", replies: tuple[int, ...] = ()) -> SimpleNamespace:
        names = {"npcs": {5: "Ravel"}, "monsters": {7: "Ravel", 8: "Bouftou"}}
        return SimpleNamespace(
            name=lambda table, number: names[table].get(number, ""), text=lambda number: text, objective_text=lambda number: "",
            quests={1: {"objectives": objectives}}, npc_replies=lambda npc: replies,
            monsters_named=lambda name: [number for number, known in names["monsters"].items() if known.casefold() == name.casefold()])

    def _foes(self, path: list[dict], game: SimpleNamespace) -> list[dict] | None:
        steps = opponents.complete([{"actions": [{"units": [{"path": path}]}]}], [[1]], game)
        return steps[0]["actions"][0]["units"][0]["path"][-1].get("foes")

    def test_the_game_names_an_opponent_only_with_a_proof(self) -> None:
        talk, fight = {"do": "talk", "npcs": [5]}, {"do": "solo_fight"}
        beat = {"id": 1, "type": opponents.IN_ONE_FIGHT, "monster": 7, "quantity": 2}
        self.assertEqual(self._foes([talk, fight], self._game([beat])), [{"monster": 7, "quantity": 2}])
        self.assertIsNone(self._foes([talk, fight], self._game([])))  # the same name proves nothing by itself
        self.assertEqual(self._foes([talk, fight], self._game([], "Attaquer Ravel", (1,))), [{"monster": 7}])  # an answer the game gives him
        self.assertIsNone(self._foes([talk, fight], self._game([], "Attaquer les bandits", (1,))))
        answer = [talk, {"do": "say", "text": 1}, fight]
        self.assertEqual(self._foes(answer, self._game([], "L'attaquer")), [{"monster": 7}])
        self.assertEqual(self._foes(answer, self._game([], "Attaquer le bouftou")), [{"monster": 8}])
        self.assertIsNone(self._foes(answer, self._game([], "Lui dire bonjour")))
        self.assertIsNone(self._foes([talk, {**fight, "allies": [7]}], self._game([beat])))

    def test_a_quest_sentence_names_all_the_opponents_or_none(self) -> None:
        told = {1: "Battre Ravel et Bouftou", 2: "Vaincre les Trois Crânes", 3: "Battre Ravel et un inconnu", 4: "Vaincre Ravel et ses hommes de main"}
        talk, click, fight = {"do": "talk", "npcs": [5]}, {"do": "click", "at": "statue"}, {"do": "group_fight"}

        def foes(path: list[dict], sentence: int, band: tuple[int, ...] = ()) -> list[dict] | None:
            game = self._game([{"id": sentence, "type": 0}])
            game.objective_text, game.monsters_of_family = told.get, lambda family: list(band) if family == "Crâne" else []
            return self._foes(path, game)

        self.assertEqual(foes([talk, fight], 1), [{"monster": 7}, {"monster": 8}])
        self.assertIsNone(foes([click, fight], 1))  # nobody of the sentence is spoken to
        self.assertIsNone(foes([talk, fight], 3))
        self.assertEqual(foes([talk, fight], 4), [{"monster": 7}])  # his men have no name in the game
        self.assertEqual(foes([click, fight], 2, (11, 12, 13)), [{"monster": 11}, {"monster": 12}, {"monster": 13}])
        self.assertIsNone(foes([click, fight], 2, (11, 12)))
        self.assertIsNone(foes([click, fight], 2, (11, 40, 900)))  # three monsters that share a word are not a band

    def test_the_two_fights_of_the_emerald_dofus_say_against_whom(self) -> None:
        steps = whole(2211)["steps"]
        self.assertEqual(text(steps[30]["lines"][0]), "Parler à Nikono Klaste pour lancer le combat de groupe contre Profana Tryss et Nikono Klaste")
        self.assertEqual(text(steps[48]["lines"][0]), "Cliquer sur la statue (crâne) pour lancer le combat de groupe contre Malo Crâne, Jude Crâne et Brizh Crâne")

    # -- leaving a building ------------------------------------------------------
    def _left(self, *lines: list[list], at: tuple[int, int] = (3, -17)) -> list[str]:
        steps = [{"id": "s", "n": 1, "at": list(at), "quests": [], "tips": [], "lines": [{"id": f"a{n}", "t": line} for n, line in enumerate(lines, 1)]}]
        exits.add(steps, self.facts)
        self.assertEqual(exits.missing(steps, self.facts), [])
        self.assertEqual([line["id"] for line in steps[0]["lines"] if not line["id"].endswith("-out")], [f"a{n}" for n in range(1, len(lines) + 1)])
        return [text(line) for line in steps[0]["lines"]]

    def test_leaving_a_building_is_said_once_and_only_when_it_is_sure(self) -> None:
        go, talk = [["Aller en "], ["[-4,25]", "position"]], [["Parler à X"]]
        house, cave = [["Entrer dans la maison"]], [["Entrer dans la grotte"]]
        self.assertEqual(self._left(house, talk, go), ["Entrer dans la maison", "Parler à X", "Sortir", "Aller en [-4,25]"])
        self.assertIn("Sortir", self._left(house, [["Monter les marches"]], [["Aller 1 map à droite"]], talk, go))
        self.assertIn("Sortir", self._left(cave, talk, go))
        near = [["Aller en "], ["[3,-16]", "position"]]
        self.assertNotIn("Sortir", self._left(cave, talk, near))  # may be another room of the cave
        for unsure in ([["Aller 1 map à droite"]], [["Vous êtes ensuite téléporté"]], [["Prendre le passage à gauche"]], [["Sortir par la porte"]],
                       [["Une fois téléporté, parler à X"]], [["Répondre « Se rendre au temple »"]], [["Faire l'un de ces choix :"]]):
            self.assertNotIn("Sortir", self._left(house, unsure, go), unsure)
        self.assertNotIn("Sortir", self._left([["Si vous êtes neutre, entrer dans la maison"]], talk, go))
        self.assertNotIn("Sortir", self._left(house, talk, [["Aller en "], ["[-4,25] · Incarnam", "place", "Incarnam"]]))

    def test_leaving_is_said_at_the_end_when_the_next_step_starts_elsewhere(self) -> None:
        row = {"quests": [], "tips": []}
        steps = [{**row, "id": "a", "n": 1, "at": [3, -17], "lines": [{"id": "a1", "t": [["Entrer dans la maison"]]}, {"id": "a2", "t": [["Parler à X"]]}]},
                 {**row, "id": "b", "n": 2, "at": [-4, 25], "lines": [{"id": "at", "t": [["Aller en "], ["[-4,25]", "position"]]}]}]
        exits.add(steps, self.facts)
        self.assertEqual([[line["id"] for line in step["lines"]] for step in steps], [["a1", "a2", "a2-out"], ["at"]])

    def test_a_forgotten_exit_or_a_name_said_twice_blocks(self) -> None:
        source, guide = _json(GUIDES / "ganymede_extracted/2211.json"), whole(2211)
        self.assertEqual(blocking(guide, source, self.facts), [])
        self.assertEqual(text(guide["steps"][12]["lines"][-1]), "Vous êtes ensuite téléporté")  # step 13: nobody walks out
        self.assertEqual([text(line) for line in guide["steps"][22]["lines"]][-2:], ["Sortir", "Aller en [-4,25]"])
        lines = guide["steps"][22]["lines"]
        lines[:] = [line for line in lines if text(line) != "Sortir"]
        guide["steps"][26]["lines"][4]["t"].append([" (Maître Nabur)"])
        found = " ".join(blocking(guide, source, self.facts))
        self.assertIn("« Sortir » manque", found)
        self.assertIn("nom répété entre parenthèses", found)

    def test_the_fight_line_says_against_whom_and_how_many(self) -> None:
        line = next(line for line in whole(2268)["steps"][12]["lines"] if "pour lancer le combat" in str(line["t"]))
        self.assertEqual("".join(run[0] for run in line["t"]),
                         "Parler à Gobelin de l'Aurore Pourpre pour lancer le combat en solo : 4 × Gobelin de l'Aurore Pourpre")

    def test_a_forgotten_opponent_blocks(self) -> None:
        source, guide = _json(GUIDES / "ganymede_extracted/2268.json"), whole(2268)
        line = next(line for line in guide["steps"][12]["lines"] if "pour lancer le combat" in str(line["t"]))
        line["t"] = [*line["t"][:2], [" pour lancer le combat en solo"]]
        self.assertIn("5764", " ".join(blocking(guide, source, self.facts)))

    def test_the_fight_of_the_npc_spoken_to_says_so_and_a_sure_fight_is_not_a_maybe(self) -> None:
        npc = next(number for number in range(1, 9999) if self.facts.monsters_named(self.facts.name("npcs", number) or "?"))
        foe = {"monster": self.facts.monsters_named(self.facts.name("npcs", npc))[0]}

        def said(path: list[dict]) -> str:
            source = {"n": 1, "checklist": False, "units": [{"path": path}]}
            return "".join(run[0] for line in Writer(self.facts, 2212).write(source, {"n": 1, "refs": []}) for run in line.runs)

        self.assertTrue(said([{"do": "talk", "npcs": [npc]}, {"do": "solo_fight", "foes": [foe]}]).endswith(" (ce PNJ)"))
        self.assertTrue(said([{"do": "solo_fight", "opens": "maybe"}]).endswith("peut commencer"))
        self.assertTrue(said([{"do": "solo_fight", "opens": "sure"}]).endswith("commence"))

    # -- lines -------------------------------------------------------------------
    def test_words_agree_with_what_they_introduce(self) -> None:
        click = {"do": "click", "at": "levier"}

        def said(*path: dict) -> str:
            source = {"n": 1, "checklist": False, "units": [{"path": [click, *path]}]}
            return "".join(run[0] for line in Writer(self.facts, 2212).write(source, {"n": 1, "refs": []}) for run in line.runs)

        self.assertEqual(said({"do": "place", "rel": "right", "at": "porte"}), "Cliquer sur le levier à droite de la porte")
        self.assertEqual(said({"do": "place", "rel": "beside", "at": "puits"}), "Cliquer sur le levier à côté du puits")
        self.assertEqual(said({"do": "group_fight", "opens": "maybe"}), "Cliquer sur le levier : un combat de groupe peut commencer")
        self.assertEqual(said({"do": "see_below"}), "Cliquer sur le levier (voir la capture)")
        self.assertEqual("".join(run[0] for run in tidy([["lié à "], ["le guide « X »"]])), "Lié au guide « X »")

    def test_a_cut_sentence_a_double_quantity_or_a_nameless_npc_blocks(self) -> None:
        for runs, problem in (([["Terminer le donjon et"]], "coupée"), ([["Obtenir 5 × 5 × "], ["Eau", "item", 311]], "deux fois"),
                              ([["Parler à "], ["", "npc", 5]], "sans nom")):
            with self.subTest(problem=problem):
                self.assertIn(problem, " ".join(_runs(runs, self.facts)))

    def test_a_line_keeps_its_id_as_long_as_its_action_does_not_change(self) -> None:
        for number in catalog.GUIDES:
            guide, source = whole(number), _json(GUIDES / f"ganymede_extracted/{number}.json")
            for step, read in zip(guide["steps"], source["steps"], strict=True):
                ids = [line["id"] for line in step["lines"]]
                actions = {f"a{action['n']}" for action in read["actions"]} | {"a0", arrivals.START}
                self.assertEqual((step["id"], len(ids)), (read["stable_id"], len(set(ids))), (number, ids))
                self.assertLessEqual({re.split("[.-]", name)[0] for name in ids}, actions, (number, step["n"]))

    # -- worlds ------------------------------------------------------------------
    @staticmethod
    def _source(*steps: tuple[tuple[int, int, str] | None, list[dict]]) -> list[dict]:
        return [{"step": number, "stable_id": f"s{number}",
                 "position": {"x": at[0], "y": at[1], "world": at[2]} if at else None,
                 "actions": [{"n": 1, "units": [{"path": path}]}]} for number, (at, path) in enumerate(steps, 1)]

    def _placed(self, source: list[dict], *lines: list[list]) -> list[dict]:
        steps = [{"n": row["step"], "at": [row["position"]["x"], row["position"]["y"]] if row["position"] else None,
                  "quests": [], "lines": [{"id": "a1", "t": line}], "tips": []} for row, line in zip(source, lines, strict=True)]
        worlds.place(steps, source, self.facts)
        self.assertEqual(worlds.misplaced(steps, source, self.facts), [])
        return steps

    def test_the_same_position_keeps_the_world_the_source_says(self) -> None:
        self.assertLessEqual({"Srambad", "Douze"}, worlds.among((2, 2), self.facts))
        source = self._source(((2, 2, "Srambad"), []), ((2, 2, "Douze"), []))
        inside, outside = self._placed(source, *([["Rester en "], ["[2,2]", "position"]] for _ in source))
        self.assertEqual(inside["world"], "Srambad")
        self.assertEqual(inside["lines"][0]["t"][1], ["[2,2] · Srambad", "place", "Srambad"])
        self.assertNotIn("world", outside)
        self.assertEqual(outside["lines"][0]["t"][1], ["[2,2]", "position"])

    def test_entering_and_leaving_a_dimension(self) -> None:
        def go(x: int, y: int) -> list[list]:
            return [["Aller en "], [f"[{x},{y}]", "position"]]

        source = self._source(((-1, 8, "Douze"), [{"do": "ride", "by": "portail"}]), ((2, 2, "Srambad"), []), ((2, 1, "Douze"), []))
        entering, leaving, back = self._placed(
            source, [["Prendre le portail, puis aller en "], ["[2,2]", "position"]], go(2, 1), go(2, 1))
        self.assertEqual(entering["lines"][0]["t"][1], ["[2,2] · Srambad", "place", "Srambad"])
        self.assertEqual(leaving["world"], "Srambad")
        self.assertEqual(leaving["lines"][0]["t"][1], ["[2,1]", "position"])  # the next step is back in the normal world
        self.assertNotIn("world", back)

    def test_an_unsure_world_is_never_offered(self) -> None:
        source = self._source(((2, 2, "Srambad"), [{"do": "ride", "by": "portail"}]), (None, []))
        step = self._placed(source, [["Prendre le portail, puis aller en "], ["[2,1]", "position"]], [["Fin"]])[0]
        self.assertEqual(step["lines"][0]["t"][1], ["[2,1]", "place", ""])

    def test_a_copy_to_the_wrong_world_blocks(self) -> None:
        source = self._source(((2, 2, "Srambad"), []), ((3, 2, "Srambad"), []))
        line = [["Aller en "], ["[3,2]", "position"]]
        steps = [{"n": 1, "at": [2, 2], "world": "Srambad", "quests": [], "lines": [{"t": line}], "tips": []},
                 {"n": 2, "at": [3, 2], "quests": [], "lines": [], "tips": []}]
        told = worlds.misplaced(steps, source, self.facts)
        self.assertEqual(len(told), 2, told)  # the line of step 1, and the header of step 2

    def test_no_copy_of_the_95_guides_leads_to_another_world(self) -> None:
        away = 0
        for path in cli.OUTPUT.glob("[0-9]*.json"):
            guide, source = _json(path), settled.source(_json(GUIDES / f"ganymede_extracted/{path.stem}.json"))["steps"]
            self.assertEqual(worlds.misplaced(guide["steps"], source, self.facts), [], path.name)
            away += sum("world" in step for step in guide["steps"])
        self.assertGreater(away, 1500)


if __name__ == "__main__":
    unittest.main()

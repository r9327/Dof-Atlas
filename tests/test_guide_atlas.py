"""The generator of the Atlas guides, and the automatic check that blocks one."""
from __future__ import annotations

import copy
import json
import re
import unittest

from tools.guide_atlas import __main__ as cli
from tools.guide_atlas import catalog
from tools.guide_atlas.build import build_guide, dump
from tools.guide_atlas.check import blocking
from tools.guide_atlas.facts import GUIDES, load
from tools.guide_atlas.header import preparation
from tools.guide_atlas.lines import Writer


def _json(path):
    return json.loads(path.read_text(encoding="utf-8"))


class GuideAtlasTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.facts = load()

    def test_no_shipped_guide_is_blocked(self) -> None:
        for number in catalog.GUIDES:
            with self.subTest(guide=number):
                guide = _json(cli.OUTPUT / f"{number}.json")
                self.assertEqual(blocking(guide, _json(GUIDES / f"ganymede_extracted/{number}.json"), self.facts), [])

    def test_shipped_guides_and_index_are_what_the_generator_writes(self) -> None:
        listed = {row["ganymede_guide_id"]: row for row in _json(GUIDES / "ganymede_main_index.json")["guides"]}
        for number in (2212, 2263):
            guide = build_guide(_json(GUIDES / f"ganymede_extracted/{number}.json"),
                                _json(GUIDES / f"ganymede_resolved/{number}.json"), listed[number], self.facts)
            self.assertEqual(dump(guide), (cli.OUTPUT / f"{number}.json").read_text(encoding="utf-8"))
        self.assertEqual(cli.index(cli.OUTPUT), (cli.OUTPUT / "index.json").read_text(encoding="utf-8"))
        self.assertEqual({row["id"] for row in _json(cli.OUTPUT / "index.json")["guides"]},
                         {str(number) for number in catalog.GUIDES})

    def test_a_moved_step_a_lost_box_a_wrong_name_and_a_foreign_link_block(self) -> None:
        source = _json(GUIDES / "ganymede_extracted/2212.json")
        good = _json(cli.OUTPUT / "2212.json")

        def problems(change) -> str:
            guide = copy.deepcopy(good)
            change(guide)
            return " | ".join(blocking(guide, source, self.facts))

        self.assertIn("ordre différents", problems(lambda guide: guide["steps"].reverse()))
        self.assertIn("cases absentes", problems(lambda guide: guide["steps"][0]["lines"].clear()
                                                 or guide["steps"][1]["lines"].pop(3)))
        self.assertIn("nom du jeu différents", problems(
            lambda guide: guide["steps"][1]["lines"][0].update(t=[["Pomme", "item", 381]])))
        self.assertIn("étranger", problems(
            lambda guide: guide["steps"][1]["lines"][0].update(t=[["Voir https://example.org"]])))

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

    def test_what_is_unknown_is_marked_not_guessed(self) -> None:
        source = {"n": 1, "type": "npc_talk", "checklist": False, "refs": [], "path": [{"do": "talk", "npcs": []}]}
        line = Writer(self.facts, 2212).write(source, {"n": 1, "refs": []})[0]
        self.assertEqual("".join(run[0] for run in line.runs), "Parler au PNJ à repérer")
        self.assertIn("pnj", line.review)


if __name__ == "__main__":
    unittest.main()

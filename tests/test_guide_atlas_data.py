"""The data of the guides against the game: each correction has its proof, each doubt is told, two guides agree."""
from __future__ import annotations

import copy
import json
import unittest
from collections import Counter
from pathlib import Path
from typing import Any
from unittest.mock import patch

from tests.atlas_guide_whole import all_whole
from tools.guide_atlas import __main__ as cli
from tests.atlas_guide_whole import all_whole
from tools.guide_atlas import arrivals, catalog, conditions, disputes, exits, opponents, settled, shared, trust, witness
from tools.guide_atlas.facts import GUIDES, load
from tools.guide_atlas.rewrites import fingerprint
from tools.guide_atlas.travel import slots_of

BOSS, FOE = 5806, 2  # Torkélonia, and the first monster of the table


def _json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _step(*path: dict[str, Any], at: tuple[int, int] | None = (1, 1), number: int = 1, **action: Any) -> dict[str, Any]:
    return {"step": number, "position": {"x": at[0], "y": at[1], "world": "World of the Twelve"} if at else None,
            "actions": [{"n": 1, "type": "mention", "units": [{"path": [copy.deepcopy(fact)]} for fact in path], **action}]}


def _facts_of(step: dict[str, Any]) -> list[dict[str, Any]]:
    return [slot.fact for slot in slots_of(step)]


class GuideDataTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.facts = load()
        cls.guides = all_whole()
        cls.resolved = {number: _json(GUIDES / f"ganymede_resolved/{number}.json") for number in catalog.GUIDES}

    def _lines(self, guide: int, step: int) -> dict[str, str]:
        return {row["id"]: "".join(run[0] for run in row["t"]) for row in self.guides[guide]["steps"][step - 1]["lines"]}

    # -- settled one by one, with a proof ------------------------------------------
    def _settled(self, step: dict[str, Any], **entry: Any) -> dict[str, Any]:
        with patch.object(settled, "table", lambda: {"9.1": {"of": "x", "proof": "p", **entry}}):
            return settled.source({"source": {"guide_id": 9}, "steps": [step]})["steps"][0]

    def test_a_correction_changes_only_what_its_proof_names_and_never_the_source(self) -> None:
        step = _step({"do": "at", "to": [5, -5]}, {"do": "ref", "item": 7, "quantity": 2}, {"do": "say", "text": 31}, {"do": "solo_fight"})
        before = copy.deepcopy(step)
        got = self._settled(step, at=[2, 2], swap={"5,-5": [5, 5]}, count={"7": 9}, gesture=31, world="Douze")
        self.assertEqual(step, before)
        self.assertEqual((got["position"]["x"], got["position"]["y"], got["position"]["settled"]), (2, 2, "Douze"))
        self.assertEqual(_facts_of(got), [{"do": "at", "to": [5, 5]}, {"do": "ref", "item": 7, "quantity": 9}, {"do": "named", "name": 31}, {"do": "solo_fight"}])
        self.assertIsNone(self._settled(step, at=None)["position"])
        self.assertEqual(_facts_of(self._settled(step, mode="unknown"))[-1], {"do": "fight"})
        fight = {"do": "group_fight"}
        self.assertEqual(_facts_of(self._settled(step, mode="group"))[-1], fight)
        self.assertEqual(_facts_of(self._settled(step, starts={"31": fight}))[3], fight)

    def test_opponents_settled_by_rank_leave_the_other_fights_alone(self) -> None:
        step = _step({"do": "solo_fight"}, {"do": "group_fight"})
        foes = [{"monster": FOE}]
        self.assertEqual([fact.get("foes") for fact in _facts_of(self._settled(step, foes={"2": foes}))], [None, foes])
        self.assertEqual([fact.get("foes") for fact in _facts_of(self._settled(step, foes=foes))], [foes, foes])

    def test_what_a_quest_gives_is_not_something_to_bring(self) -> None:
        self.assertEqual(self._settled(_step({"do": "obtain", "item": 7}, type="obtain"), rewards=True)["actions"][0]["type"], "mention")

    def test_every_proof_is_written_and_a_changed_source_asks_for_it_again(self) -> None:
        for key, entry in settled.table().items():
            guide, step = map(int, key.split("."))
            source = _json(GUIDES / f"ganymede_extracted/{guide}.json")["steps"]
            self.assertTrue(entry["proof"].strip(), key)
            self.assertEqual(entry["of"], fingerprint(source[step - 1]), key)
        guide, step = map(int, next(iter(settled.table())).split("."))
        source = _json(GUIDES / f"ganymede_extracted/{guide}.json")["steps"]
        changed = copy.deepcopy(source)
        changed[step - 1]["actions"].append({"n": 99, "units": []})
        self.assertEqual(settled.outdated(guide, source), [])
        self.assertIn(f"étape {step} :", settled.outdated(guide, changed)[0])

    # -- disagreements between the source and the game -----------------------------
    def test_a_disagreement_without_its_proof_or_with_other_values_blocks(self) -> None:
        entry = {"at": "ganymede_9_s0002.1", "kind": "coords_mismatch", "review": True, "game": [1, 2], "guide": [3, 4]}
        solved = {"coverage": {"contradictions": [entry, {**entry, "review": False, "at": "ganymede_9_s0003.1"}]}}
        good = {"class": disputes.TRY, "proof": "Le jeu ne dit rien.", "game": [1, 2], "guide": [3, 4]}
        for row, problem in ((None, "sans preuve"), ({**good, "proof": ""}, "sans preuve"), ({**good, "class": "?"}, "sans preuve"),
                             ({**good, "game": [9, 9]}, "autres valeurs"), ({**good, "guide": [9, 9]}, "autres valeurs"), (good, "")):
            with self.subTest(problem=problem), patch.object(disputes, "table", lambda row=row: {"9.2.1.coords": row} if row else {}):
                found = disputes.problems(solved)
                self.assertEqual(len(found), bool(problem))
                self.assertIn(problem, "".join(found))
        with patch.object(disputes, "table", lambda: {"9.2.1.coords": good}):
            self.assertEqual((disputes.doubt(entry), disputes.told(9, 2), disputes.told(9, 20)), (good["proof"], True, False))
        with patch.object(disputes, "table", lambda: {"9.2.1.coords": {**good, "class": disputes.SURE}}):
            self.assertEqual(disputes.doubt(entry), "")

    def test_every_disagreement_of_the_95_guides_has_its_proof_and_no_proof_is_left_over(self) -> None:
        self.assertEqual([row for solved in self.resolved.values() for row in disputes.problems(solved)], [])
        self.assertEqual(set().union(*map(disputes.known, self.resolved.values())), set(disputes.table()))

    # -- where a step is -----------------------------------------------------------
    def test_a_lost_sign_or_one_wrong_digit_beside_a_known_npc_is_seen(self) -> None:
        name, (place, *_) = next((name, sorted(spots)) for name, spots in sorted(self.facts.npc_spots.items())
                                 if name and len(spots) == 1 and all(abs(value) > 11 for value in next(iter(spots))))
        npc = next(number for number in range(1, 9999) if self.facts.name("npcs", number) == name)
        talk = {"do": "talk", "npcs": [npc]}
        self.assertEqual(witness.slips(_step(talk, at=place), self.facts), [])
        self.assertIn(name, witness.slips(_step(talk, at=(place[0], -place[1])), self.facts)[0])
        self.assertEqual(witness.slips(_step({"do": "walk", "maps": 3, "to": "up"}, talk, at=(place[0], -place[1])), self.facts), [])
        for other, slip in (((-16, 17), True), ((-16, 17 - 10), False), ((-16, -18), True), ((16, 17), False), ((-16, -28), False)):
            self.assertEqual(witness._slip((-16, -17), other), slip, other)

    def test_the_zaap_a_long_way_starts_from_is_said_and_moves_no_identifier(self) -> None:
        self.assertEqual(self._lines(2287, 83)["a3"], "Aller en [-78,-41]")
        rows = self._lines(2256, 42)
        self.assertEqual((rows["a1.4-zaap"], rows["a1.4"]), ("Aller en [-78,-41]", "Paire de skis rustiques jetables"))
        self.assertEqual(self._lines(2263, 669)["a4"], "Rejoindre l'Atelier des bûcherons")
        self.assertEqual(list(self._lines(2263, 586).values())[-2:], ["Aller 1 map en bas", "Aller en [-23,36]"])  # then the zaap
        boat = list(self._lines(2268, 56).values())
        self.assertEqual(boat[-6:], ["Aller en [20,-29]", "Sortir de la Taverne du Pandazaap", "Aller 2 maps en bas", "Aller 7 maps à droite",
                                     "Prendre le bateau vers l'île de Grobe", "Arriver en [34,-40]"])

    def test_a_second_zaap_or_a_way_out_is_not_a_single_leg(self) -> None:
        def leg(*path: dict[str, Any]) -> bool:
            return arrivals._one_leg(slots_of(_step(*path)))

        self.assertTrue(leg({"do": "ride", "by": "bateau"}, {"do": "walk", "maps": 1, "to": "up"}))
        self.assertTrue(leg({"do": "exit", "name": arrivals._INN}))
        for other in ({"do": "zaap"}, {"do": "exit"}, {"do": "at", "to": [1, 2]}):
            self.assertFalse(leg({"do": "ride", "by": "bateau"}, other), other)

    def test_going_to_the_bottom_of_a_cave_is_going_in(self) -> None:
        self.assertTrue(exits._HOLE.search("Aller au fond de la grotte"))
        self.assertFalse(exits._HOLE.search("Aller au fond de la salle"))
        self.assertEqual(self._lines(2261, 88)["a1.4-out"], "Sortir")

    # -- fights ---------------------------------------------------------------------
    def _only(self, fight_at: tuple[int, int] | None, monster: int, step_at: tuple[int, int], spoken: int = 0) -> bool:
        def spot(row: dict[str, Any]) -> tuple[tuple[int, int], str] | None:
            return (row["at"], "Douze") if row.get("at") else None

        rows = [{"type": 6, "monster": monster, "at": fight_at}, {"type": 1, "npc": 4, "at": (40, 40)}]
        with patch.object(self.facts, "spot", spot), patch.object(self.facts, "quests", {1: {"objectives": rows}}):
            return opponents._there([1], [spoken], step_at, self.facts)

    def test_the_only_fight_of_a_quest_is_the_one_of_the_step_only_where_the_game_puts_it(self) -> None:
        self.assertTrue(self.facts.is_boss(BOSS) and not self.facts.is_boss(FOE))
        self.assertTrue(self._only((3, 3), FOE, (3, 4)))
        self.assertFalse(self._only((3, 3), FOE, (9, 9)))
        self.assertTrue(self._only((40, 40), FOE, (9, 9), spoken=4))  # the NPC of the line stands there
        for nowhere in (None, (0, 0)):
            self.assertTrue(self._only(nowhere, FOE, (9, 9)))
            self.assertFalse(self._only(nowhere, BOSS, (9, 9)))
        self.assertNotIn("Torkélonia", " ".join(self._lines(2264, 21).values()))

    def test_a_fight_says_what_is_not_known_of_it(self) -> None:
        def told(*runs: list[Any]) -> str:
            row = {"id": "a1", "t": [list(run) for run in runs]}
            opponents.tell_unknown(row, None)
            return "".join(run[0] for run in row["t"])

        foe = ["Bouftou", "monster", 101]
        self.assertEqual(told(["Lancer le combat"]), f"Lancer le combat ({opponents.UNKNOWN_BOTH})")
        self.assertEqual(told(["Lancer le combat en solo"]), f"Lancer le combat en solo ({opponents.UNKNOWN})")
        self.assertEqual(told(["Lancer le combat contre "], foe), f"Lancer le combat ({opponents.UNKNOWN_MODE}) contre Bouftou")
        self.assertEqual(told(["Lancer le second combat de groupe contre "], foe), "Lancer le second combat de groupe contre Bouftou")

    def test_no_fight_of_the_95_guides_hides_what_is_unknown(self) -> None:
        for guide in self.guides.values():
            for step in guide["steps"]:
                rows = copy.deepcopy(step["lines"])
                for row, after in zip(rows, [*rows[1:], None], strict=True):
                    opponents.tell_unknown(row, after)
                self.assertEqual(rows, step["lines"], (guide["id"], step["n"]))

    # -- the same quest in several guides --------------------------------------------
    @staticmethod
    def _guide(number: str, *runs: list[Any]) -> dict[str, Any]:
        return {"id": number, "steps": [{"n": 1, "lines": [{"id": "a1", "t": list(runs)}]}]}

    def test_two_guides_that_tell_one_fight_or_one_quest_differently_block(self) -> None:
        npc, foe = ["Ed", "npc", 1], ["Bouftou", "monster", 101]
        solo = self._guide("1", ["Parler à "], npc, [", répondre « Oui » pour lancer le combat en solo contre "], foe)
        cases = {"solo ou groupe": [["Parler à "], npc, [", répondre « Oui » pour lancer le combat de groupe contre "], foe],
                 "adversaire différent": [["Parler à "], npc, [", répondre « Oui » pour lancer le combat en solo (adversaire inconnu)"]],
                 "": [["Parler à "], ["Ed", "npc", 2], [", répondre « Oui » pour lancer le combat en solo contre "], foe]}
        for problem, runs in cases.items():
            both = shared.Shared()
            both.add(solo)
            both.add(self._guide("2", *runs))
            self.assertEqual(len(both.problems()), bool(problem), problem)
            self.assertIn(problem, " ".join(both.problems()))
        starts = shared.Shared()
        for number, name in (("1", "Ed"), ("2", "Al")):
            starts.add(self._guide(number, ["Parler à "], [name, "npc", 1], [" pour commencer la quête "], ["Q", "quest", 3]))
        self.assertIn("commencée avec un autre PNJ", starts.problems()[0])

    def test_the_95_guides_agree(self) -> None:
        common = shared.Shared()
        for guide in self.guides.values():
            common.add(guide)
        self.assertEqual(common.problems(), [])

    # -- what the game asks before a quest ---------------------------------------------
    def test_a_quest_before_the_one_it_needs_or_an_unsaid_condition_blocks(self) -> None:
        needs = {"level": None, "told": [], "quests": [], "one_of": [], "achievements": [], "alignments": []}
        top = {"prerequisites": needs, "preparation": {"notes": [], "items": []}}

        def line(number: int, verb: str, quest: int) -> dict[str, Any]:
            return {"id": f"a{number}", "t": [[f"{verb} la quête "], ["Q", "quest", quest]]}

        def problems(asked: dict[str, Any], *lines: dict[str, Any], header: dict[str, Any] = top) -> str:
            quests = {1: {"requires": {"any_of": [[asked]]}}, 2: {"requires": {"any_of": [[]]}}}
            with patch.object(self.facts, "quests", quests):
                return " ".join(conditions.problems({"header": header, "steps": [{"n": 1, "lines": list(lines)}]}, [{"actions": []}], self.facts))

        first = {"kind": "quest_done", "op": "=", "id": 2}
        begin, end = line(3, "Commencer", 1), line(2, "Terminer", 2)
        self.assertEqual(problems(first, line(1, "Commencer", 2), end, begin), "")
        self.assertIn("commencée avant", problems(first, begin, line(4, "Commencer", 2)))
        self.assertIn("non annoncée", problems(first, begin))
        self.assertEqual(problems(first, begin, header={**top, "prerequisites": {**needs, "quests": [{"id": 2}]}}), "")
        self.assertIn("level 60", problems({"kind": "level", "op": ">", "value": 60}, begin))
        self.assertEqual(problems({"kind": "level", "op": ">", "value": 60}, begin, header={**top, "prerequisites": {**needs, "level": {"value": 61}}}), "")
        self.assertEqual(problems({"kind": "never_seen", "value": 1}, begin), "")  # unknown: reported, never guessed

    def test_no_quest_of_the_95_guides_comes_before_what_it_needs(self) -> None:
        for number, guide in self.guides.items():
            self.assertEqual(conditions.problems(guide, self.resolved[number]["steps"], self.facts), [], number)

    # -- what each datum is worth ----------------------------------------------------------
    def test_the_trust_file_is_what_the_guides_say_today(self) -> None:
        rows = {guide["id"]: trust.doubts(guide, self.resolved[number], self.facts) for number, guide in self.guides.items()}
        counts = sum((trust.totals(guide) for guide in self.guides.values()), Counter())
        path = cli.OUTPUT.parent / cli.TRUST
        self.assertEqual(path.read_text(encoding="utf-8"), trust.report(rows, counts))
        told = _json(path)
        self.assertEqual({worth for found in told["guides"].values() for _, _, worth, _ in found}, {trust.TRY, trust.UNKNOWN})
        self.assertEqual(sum(len(found) for found in told["guides"].values()),
                         sum(row[trust.TRY] + row[trust.UNKNOWN] for row in told["counts"].values()))

    def test_a_position_on_no_map_and_an_unsure_world_are_never_called_sure(self) -> None:
        guide = {"steps": [{"n": 4, "lines": [{"t": [["[999,999]", "place", ""]]}, {"t": [["[2,2]", "place", ""]]}, {"t": [["[2,2]", "position"]]}], "tips": []}]}
        found = list(trust._places(guide, self.facts))
        self.assertEqual([(step, worth) for step, _, worth, _ in found], [(4, trust.UNKNOWN), (4, trust.TRY)])


if __name__ == "__main__":
    unittest.main()

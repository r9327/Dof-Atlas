"""Ganymède guide extractor contract on invented fixture pages (no source text)."""
from __future__ import annotations

import io
import json
import re
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import tools.ganymede_guides.__main__ as cli
from tools.ganymede_guides import hand, npc_names, path, source
from tools.ganymede_guides.actions import ACTION_TYPES
from tools.ganymede_guides.extract import (
    build_crosswalk,
    build_guide,
    build_step,
    fingerprint,
)
from tools.ganymede_guides.segments import split_step

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "ganymede_guides"
PAGE_1 = (FIXTURES / "guide_901_page1.html").read_text(encoding="utf-8")
PAGE_2 = (FIXTURES / "guide_901_page2.html").read_text(encoding="utf-8")
LEGACY = (FIXTURES / "guide_902_legacy_div.html").read_text(encoding="utf-8")
# Words present only in the fixtures' written text and entity display names.
WRITTEN_WORDS = ("Invented", "intro", "keeper", "Mysterious", "lever", "Thing", "Quest name",
                 "Lair", "Beast", "Gift", "colour", "Other guide", "bell", "the key", "example.invalid")
FREE_STRING_KEYS = {"world", "source_url", "source_updated_at", "retrieved_on", "fingerprint"}


def _guides():
    g901 = source.merge_pages(901, [PAGE_1, PAGE_2])
    g902 = source.merge_pages(902, [LEGACY])
    return g901, g902


def _docs():
    g901, g902 = _guides()
    crosswalk = build_crosswalk([g901, g902])
    return (build_guide(g901, {"listed_step_count": 3}, crosswalk, "2026-12-21"),
            build_guide(g902, {"listed_step_count": 4}, crosswalk, "2026-12-21"))


def _strings(node, key=None):
    if isinstance(node, dict):
        for k, v in node.items():
            yield from _strings(v, k)
    elif isinstance(node, list):
        for v in node:
            yield from _strings(v, key)
    elif isinstance(node, str):
        yield key, node


def _typed(step):
    """The actions of a step that carry a gesture of their own, not only a mention."""
    return [action for action in step["actions"] if action["type_basis"] != "no_typed_signal" or action["checklist"]]


class SourcePageTests(unittest.TestCase):
    def test_pagination_merges_overlapping_pages(self) -> None:
        guide = source.merge_pages(901, [PAGE_1, PAGE_2])
        self.assertEqual([s.order for s in guide.steps], [1, 2, 3])
        self.assertEqual(guide, source.merge_pages(901, [PAGE_2, PAGE_1]))

    def test_conflicting_copies_of_a_step_are_rejected(self) -> None:
        altered = PAGE_2.replace("Mysterious thing", "Changed thing")
        broken = PAGE_1.replace("Talk to the keeper to begin", "Talk to someone to begin")
        with self.assertRaisesRegex(ValueError, "conflicting copies"):
            source.merge_pages(901, [broken, altered])

    def test_legacy_div_format_and_order_gap(self) -> None:
        guide = source.merge_pages(902, [LEGACY])
        self.assertEqual([s.order for s in guide.steps], [1, 2, 4])

    def test_wrong_guide_or_missing_data_is_refused(self) -> None:
        with self.assertRaisesRegex(ValueError, "does not describe guide 999"):
            source.parse_page(PAGE_1, 999)
        with self.assertRaisesRegex(ValueError, "no embedded guide data"):
            source.parse_page("<html><div id=\"app\"></div></html>", 901)

    def test_index_recheck_replaces_only_the_counts_it_names(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_name:
            path = Path(tmp_name) / "index.json"
            recheck = {"checked_on": "2026-12-24", "changed": {"901": 4}}
            path.write_text(json.dumps({
                "snapshot": {"public_tree_prerequisite_graph": {"listed_step_counts_recheck": recheck}},
                "guides": [{"ganymede_guide_id": 901, "listed_step_count": 3},
                           {"ganymede_guide_id": 902, "listed_step_count": 5}]}), encoding="utf-8")
            rows = source.load_index(path)
            self.assertEqual(rows[0], {"ganymede_guide_id": 901, "listed_step_count": 4,
                                       "snapshot_listed_step_count": 3})
            self.assertEqual(rows[1], {"ganymede_guide_id": 902, "listed_step_count": 5})
            recheck["changed"] = {"999": 1}
            path.write_text(json.dumps({
                "snapshot": {"public_tree_prerequisite_graph": {"listed_step_counts_recheck": recheck}},
                "guides": [{"ganymede_guide_id": 901, "listed_step_count": 3}]}), encoding="utf-8")
            with self.assertRaises(ValueError):
                source.load_index(path)

    def test_string_coordinates_are_numbers(self) -> None:
        step = source.merge_pages(901, [PAGE_1]).steps[1]
        self.assertEqual((step.world, step.x, step.y), ("Alpha", 5, -6))


class ActionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.doc901, self.doc902 = _docs()
        self.steps = {s["step"]: s for s in self.doc901["steps"]}

    def test_multi_action_step_keeps_order_and_ids_per_action(self) -> None:
        actions = self.steps[2]["actions"]
        self.assertEqual([a["type"] for a in actions],
                         ["quest_start", "combat", "dungeon", "deliver", "do_quest", "interact", "quest_end"])
        self.assertEqual([a["n"] for a in actions], list(range(1, 8)))
        self.assertEqual(actions[1]["refs"], [{"kind": "monster", "dofusdb_id": 201, "quantity": 4}])
        self.assertEqual(actions[1]["coords"], [[3, 3]])
        self.assertEqual(actions[3]["refs"], [{"kind": "item", "dofusdb_id": 14, "quantity": 5}])
        self.assertEqual(actions[0]["refs"], [])  # the block's own quest is context, not a ref

    def test_nested_markup_inside_a_checkbox(self) -> None:
        dungeon = self.steps[2]["actions"][2]
        self.assertEqual(dungeon["refs"], [{"kind": "dungeon", "dofusdb_id": 301}])
        self.assertEqual(dungeon["type_basis"], "tag:dungeon")

    def test_quantities_before_and_after_items(self) -> None:
        refs = [a["refs"][0] for a in _typed(self.steps[1])[:3]]
        self.assertEqual([(r["dofusdb_id"], r["quantity"]) for r in refs], [(11, 3), (12, 2), (13, 1)])
        self.assertEqual(_typed(self.steps[1])[2]["type"], "craft")

    def test_coordinates_zaap_and_relative_moves(self) -> None:
        move, relative = _typed(self.steps[1])[3:5]
        self.assertEqual((move["type"], move["coords"], move["zaap"]), ("move", [[2, -3]], [4, -5]))
        self.assertEqual(relative["relative"], {"maps": 2, "direction": "up-left"})
        self.assertEqual(self.steps[1]["position"], {"world": "Alpha", "x": 1, "y": -2})
        self.assertIsNone(self.steps[3]["position"])

    def test_guide_links_mentions_and_unknown(self) -> None:
        mention, follow, unknown = self.steps[3]["actions"]
        self.assertEqual((mention["type"], mention["checklist"]), ("mention", False))
        self.assertEqual(follow["refs"], [{"kind": "guide", "ganymede_guide_id": 903, "ganymede_step": 4}])
        self.assertEqual((unknown["type"], unknown["type_basis"]), ("unknown", "no_typed_signal"))

    def test_link_to_a_step_of_the_same_guide_is_a_cross_reference(self) -> None:
        step = source.SourceStep(None, 1, None, None, None,
                                 '<checkbox>See <guide id="901" step="3">here</guide></checkbox>'
                                 '<checkbox>See <guide id="903" step="1">there</guide></checkbox>')
        own, other = build_step(901, step, {})["actions"]
        self.assertEqual((own["type"], own["type_basis"]), ("mention", "same_guide_link"))
        self.assertEqual(own["refs"], [{"kind": "guide", "ganymede_guide_id": 901, "ganymede_step": 3}])
        self.assertEqual(other["type"], "follow_guide")

    def test_npc_is_marked_absent_never_guessed(self) -> None:
        start = self.steps[2]["actions"][0]
        self.assertEqual(start["npc"], {"id": None, "status": "absent", "reason": "no_npc_tag_in_source"})

    def test_every_type_is_declared(self) -> None:
        for doc in (self.doc901, self.doc902):
            for step in doc["steps"]:
                for action in step["actions"]:
                    self.assertIn(action["type"], ACTION_TYPES)

    def test_images_are_counted_on_their_action_never_kept(self) -> None:
        pic = '<image url="https://example.invalid/a.webp" ratio="1.5">'
        markup = (f'<image url="https://example.invalid/0.png"></image><br>'
                  f'<checkbox>Use the lever<br>{pic}</checkbox>'
                  f'Click the bell below:<br>{pic}<br>{pic}<br>'
                  '<checkbox>Take <item dofusdb="11">x</item> 2</checkbox>')
        step = build_step(901, source.SourceStep(None, 1, None, None, None, markup), {})
        interact, bell, obtain = step["actions"]
        self.assertEqual(interact["image"], {"count": 2, "relation": "mixed"})
        self.assertEqual(bell["image"], {"count": 2, "relation": "preceding_line"})
        self.assertNotIn("image", obtain)
        self.assertNotIn("images_without_action", step)
        lonely = build_step(901, source.SourceStep(None, 2, None, None, None, pic + pic), {})
        self.assertEqual((lonely["actions"], lonely["images_without_action"]), ([], 2))
        before = build_step(901, source.SourceStep(None, 3, None, None, None,
                                                   pic + '<br><checkbox>Use it</checkbox>'), {})
        self.assertEqual(before["actions"][0]["image"], {"count": 1, "relation": "following_line"})
        inside = build_step(901, source.SourceStep(None, 4, None, None, None,
                                                   f'<checkbox>Use it {pic}</checkbox>'), {})
        self.assertEqual(inside["actions"][0]["image"], {"count": 1, "relation": "inside_action"})
        for doc in (step, lonely, before, inside):
            self.assertNotIn("example.invalid", json.dumps(doc))
            self.assertNotIn("ratio", json.dumps(doc))

    def test_a_lost_step_does_not_shift_the_numbers_but_keeps_the_ids(self) -> None:
        pages = [source.SourceStep(None, order, None, None, None, "<checkbox>Use it</checkbox>") for order in (1, 2, 4)]
        guide = build_guide(source.SourceGuide(901, None, tuple(pages)), {"listed_step_count": 3}, {}, None)
        self.assertEqual([(step["step"], step["stable_id"]) for step in guide["steps"]],
                         [(1, "ganymede_901_s0001"), (2, "ganymede_901_s0002"), (3, "ganymede_901_s0004")])
        self.assertEqual((guide["coverage"]["missing_steps"], guide["coverage"]["source_order_gaps"]), ([], [3]))

    def test_an_answer_is_never_borrowed_from_another_npc(self) -> None:
        names = npc_names.GameNames(npcs={"invented keeper": (5,), "guard": (7,)},
                                    replies={5: (("ask about the strange noise", 900),), 7: (("ask about the hidden room upstairs", 901),)})
        markup = "<checkbox>Talk to the Invented Keeper to Ask about the hidden room...</checkbox>"
        step = build_step(901, source.SourceStep(None, 1, None, None, None, markup), {}, names)
        self.assertNotIn("901", json.dumps(step["actions"][0].get("units")))

    def test_talk_to_someone_is_not_an_answer_that_looks_like_it(self) -> None:
        names = SimpleNamespace(replies={7: (("call to wulan", 3),)}, only_answer=lambda _said: 0)
        self.assertEqual(path._alike_answers("then talk to wulan", [7], names, []), [])
        self.assertEqual([found[2] for found in path._alike_answers("then cal to wulan", [7], names, [])], [3])

    def test_highlighted_npc_name_gives_game_ids_only(self) -> None:
        table = npc_names.build_table(
            {5: {"nameId": 1}, 7: {"nameId": 2}, 8: {"nameId": 2}, 9: {"nameId": 3}},
            {"1": "Invented Keeper", "2": "Guard", "3": ""})
        self.assertEqual(table, {"guard": (7, 8), "invented keeper": (5,)})
        self.assertEqual(npc_names.normalize("  The   INVENTED keeper. "), "invented keeper")
        markup = ('<checkbox>Speak to <span style="color: rgb(255, 255, 0);">the Invented '
                  'Keeper</span> near the <span style="color: rgb(98, 172, 255);">Guard</span>'
                  '</checkbox><checkbox>Talk to the <span style="color: rgb(255, 255, 0);">'
                  'Mysterious one</span></checkbox>')
        named, unnamed = build_step(901, source.SourceStep(None, 1, None, None, None, markup),
                                    {}, npc_names.GameNames(npcs=table))["actions"]
        self.assertEqual(named["npc"], {"name_ids": [5], "basis": "highlighted_name_equals_game_name"})
        self.assertEqual(unnamed["npc"], {"id": None, "status": "absent", "reason": "no_npc_tag_in_source"})
        self.assertNotIn("Keeper", json.dumps(named))

    def test_a_line_keeps_the_order_of_its_gestures(self) -> None:
        names = npc_names.GameNames(npcs={"invented keeper": (5,)}, places={"invented bay": (40,)},
                                    replies={5: (("ask about the strange noise", 900),)})
        markup = ('<checkbox>Zaap of Invented Bay. Enter the library. Go up the stairs. Click on the lever 3 times. '
                  'Talk to the Invented Keeper to Ask about the... then exit to the left. 2 maps right</checkbox>'
                  '<checkbox>Continue speaking to him: ask about the strange noise. Tip: the zorble resists.</checkbox>'
                  '<checkbox>Then juggle with seven purple zorbles</checkbox>')
        step = build_step(901, source.SourceStep(None, 1, None, None, None, markup), {}, names)
        first, again, unknown = step["actions"]
        self.assertEqual([unit["path"] for unit in first["units"]], [
            [{"do": "zaap", "subareas": [40]}], [{"do": "enter", "at": "bibliotheque"}], [{"do": "up", "at": "escalier"}],
            [{"do": "click", "at": "levier", "times": 3}],
            [{"do": "talk", "npcs": [5]}, {"do": "say", "text": 900}, {"do": "exit"}, {"do": "side", "side": "left"}],
            [{"do": "walk", "maps": 2, "to": "right"}]])
        self.assertFalse(any("more" in unit for unit in first["units"]))
        self.assertEqual(again["units"][0]["path"], [{"do": "talk", "same": True}, {"do": "say", "text": 900}])
        self.assertTrue(again["units"][1]["advice"])  # a tip is not an order
        self.assertEqual(unknown["units"], [{"more": 4, "miss": True}])  # flagged, its words are not kept
        self.assertNotIn("zorble", json.dumps(step))

    def test_entity_without_identifier_is_counted(self) -> None:
        parsed = split_step('<checkbox>Take <item dofusdb="">?</item></checkbox>')
        self.assertEqual(parsed.unreadable_refs, 1)


class UnitTests(unittest.TestCase):
    """Sentence by sentence: what is read, what is advice, what stays unread."""

    names = npc_names.GameNames(npcs={"invented keeper": (5,)}, official={"tower of invention": 77},
                                official_places=frozenset({77}), items={"invented amber": (8,), "odd bark": (9,)})

    def _units(self, markup: str) -> list[dict]:
        step = build_step(901, source.SourceStep(None, 1, None, None, None, markup), {}, self.names)
        return [unit for action in step["actions"] for unit in action["units"]]

    def test_glued_and_separate_lines_read_the_same(self) -> None:
        glued = "Enter the house.Talk to the Invented Keeper.Then go to [1,2]3 maps left2 maps up"
        apart = "Enter the house.<br>Talk to the Invented Keeper.<br>Then go to [1,2]<br>3 maps left<br>2 maps up"
        self.assertEqual(self._units(glued), self._units(apart))
        self.assertEqual([unit["path"][0]["do"] for unit in self._units(glued)], ["enter", "talk", "at", "walk", "walk"])

    def test_the_words_around_a_gesture_are_kept(self) -> None:
        self.assertEqual(self._units("Once teleported, click on the red door on the left.")[0], {
            "path": [{"do": "click", "look": ["red"], "at": "porte"}, {"do": "side", "side": "left"}], "when": ["teleported"]})
        self.assertEqual(self._units("Enter the Tower of Invention.")[0]["path"], [{"do": "enter", "name": 77}])

    def test_a_dungeon_or_a_quest_finished_by_its_name_has_its_id(self) -> None:
        names = npc_names.GameNames(quests={"tour of wonders": (12,), "old tale": (1, 2)}, dungeons={"tower of invention": (4,)},
                                    official={"tower of invention": 77, "tour of wonders": 78, "old tale": 79})
        self.assertEqual(names.finished("Tower of Invention"), {"do": "complete", "dungeon": 4, "untagged": True})
        self.assertEqual(names.finished("Tour of Wonders"), {"do": "end_quest", "quest": 12, "untagged": True})
        self.assertEqual(names.finished("Old Tale"), {})

    def test_a_glued_list_of_untagged_items_is_read_or_left_whole(self) -> None:
        unit = self._units("5 Invented Amber6 Odd Bark (12 for the entire guide) (sold in [3,-4])")[0]
        self.assertEqual(unit["path"], [
            {"do": "ref", "item": 8, "quantity": 5, "untagged": True}, {"do": "ref", "item": 9, "quantity": 6, "untagged": True},
            {"do": "total", "count": 12}, {"do": "at", "to": [3, -4]}])
        self.assertNotIn("untagged", str(self._units("5 Invented Amber6 Nobody Knows It")))

    def test_a_misspelt_name_is_found_only_when_nothing_else_is_as_close(self) -> None:
        self.assertEqual(npc_names.closest("invented keepr", ["invented keeper", "tower guard"]), "invented keeper")
        self.assertEqual(npc_names.closest("invented keeper x", ["invented keeper a", "invented keeper b"]), "")
        self.assertEqual(npc_names.closest("somebody", ["invented keeper"]), "")

    def test_a_sentence_written_by_hand_keeps_the_facts_to_check_it(self) -> None:
        text = "Enter the house quietly."
        with mock.patch.object(hand, "table", return_value={hand.key(text): "Entrer sans bruit"}):
            unit = self._units(text)[0]
        self.assertEqual((unit["hand"], unit["path"][0]["do"]), (hand.key(text), "enter"))
        self.assertNotIn("more", unit)

    def test_an_answer_named_after_choose_to_is_said_once(self) -> None:
        names = npc_names.GameNames(npcs=self.names.npcs, replies={5: (("threaten to invent a tower", 31),)})
        step = build_step(901, source.SourceStep(
            None, 1, None, None, None, "Talk to the Invented Keeper, choose to Threaten to invent a tower"), {}, names)
        does = [fact["do"] for action in step["actions"] for unit in action["units"] for fact in unit["path"]]
        self.assertEqual(does, ["talk", "say"])

    def test_one_unread_word_a_negation_or_a_number_marks_the_unit(self) -> None:
        for text in ("Enter the house quietly.", "Do not enter the house.", "Enter the house 47."):
            with self.subTest(text=text):
                self.assertIn("more", self._units(text)[0])


class FightTests(unittest.TestCase):
    """Against whom: read in the fight's sentence and in the advice under it, never guessed."""

    names = npc_names.GameNames(npcs={"invented keeper": (5,)}, places={"invented moor": (12,)})

    def _units(self, text: str) -> list[dict]:
        markup = re.sub(r"#(\d+)", r'<monster id="\1" dofusdbid="\1">Beast</monster>', text)
        step = build_step(901, source.SourceStep(None, 1, None, None, None, markup), {}, self.names)
        return [unit for action in step["actions"] for unit in action["units"]]

    def _fight(self, *advice: str) -> dict:
        return self._units("<br>- ".join(["Start a group fight.<br>Tips:", *advice]))[0]["path"][0]

    def test_the_advice_names_the_opponents_and_is_not_said_twice(self) -> None:
        units = self._units("Talk to the Invented Keeper to start a group fight.<br>Tips:<br>- You face 4 #7.")
        self.assertEqual(units[0]["path"][1], {"do": "group_fight", "foes": [{"monster": 7, "quantity": 4}]})
        self.assertTrue(units[1]["said"])

    def test_waves_and_a_crowd_with_its_zone(self) -> None:
        self.assertEqual(self._fight("1st wave: you face #7 and #8.", "2nd wave: you face 2 #9.")["foes"], [
            {"monster": 7, "wave": 1}, {"monster": 8, "wave": 1}, {"monster": 9, "quantity": 2, "wave": 2}])
        self.assertEqual(self._fight("You face 4 monsters from the Invented Moor area.")["foes"], [{"count": 4, "subareas": [12]}])

    def test_an_ally_or_a_summoned_monster_is_never_an_opponent(self) -> None:
        self.assertEqual(self._fight("You are accompanied by the #8.", "#8 heals you.", "#7 heals its allies.", "#7 summons #9.")["foes"],
                         [{"monster": 7}])
        self.assertEqual(self._fight("Protect the #8."), {"do": "group_fight", "allies": [8]})
        self.assertNotIn("foes", self._fight("Don't let #7 pull the enemies.", "#6 heals.", "Let your melee allies engage."))

    def test_a_percentage_with_a_decimal_is_whole_and_a_cell_is_not_a_cage(self) -> None:
        self.assertEqual(self._units("Get it at 1.2% on the #7.")[0]["path"][0], {"do": "rate", "percent": "1.2"})
        self.assertEqual([self._units(f"Click on the {word}.")[0]["path"][0]["at"] for word in ("cell", "cage")], ["case", "cage"])


class QuestResolutionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.doc901, self.doc902 = _docs()

    def test_same_block_crosswalk_ambiguous(self) -> None:
        step2 = self.doc901["steps"][1]["actions"]
        self.assertEqual(step2[0]["quest"]["resolution"], "same_block")
        self.assertEqual(step2[1]["quest"], {"ganymede_quest_id": 51, "dofusdb_quest_id": 7002,
                                             "resolution": "crosswalk"})
        bell = _typed(self.doc902["steps"][1])[1]["quest"]
        self.assertEqual((bell["resolution"], bell["candidates"]), ("ambiguous", [7060, 7061]))
        self.assertIsNone(bell["dofusdb_quest_id"])

    def test_in_progress_body_citing_another_quest_is_not_a_pair(self) -> None:
        # Block 52 cites quest 7999 but is resolved to 7052 from guide 902.
        cited = self.doc901["steps"][1]["actions"][4]
        self.assertEqual(cited["refs"], [{"kind": "quest", "dofusdb_id": 7999}])
        self.assertEqual(cited["quest"]["dofusdb_quest_id"], 7052)

    def test_absent_without_any_pair(self) -> None:
        g901, _ = _guides()
        doc = build_guide(g901, {"listed_step_count": 3}, build_crosswalk([g901]), None)
        cited = doc["steps"][1]["actions"][4]["quest"]
        self.assertEqual((cited["resolution"], cited["reason"]), ("absent", "no_dofusdb_quest_tag_observed"))


class CoverageAndTextTests(unittest.TestCase):
    def test_coverage_lists_every_gap(self) -> None:
        doc901, doc902 = _docs()
        self.assertEqual(doc901["coverage"]["missing_steps"], [])
        self.assertEqual(doc901["coverage"]["index_delta"], 0)
        self.assertEqual(doc902["coverage"]["source_order_gaps"], [3])
        self.assertEqual(doc902["coverage"]["index_delta"], -1)
        self.assertEqual(doc902["coverage"]["quest_context_by_resolution"], {"ambiguous": 1, "same_block": 6})

    def test_two_runs_give_identical_fingerprints(self) -> None:
        first, second = _docs(), _docs()
        self.assertEqual(json.dumps(first), json.dumps(second))
        self.assertTrue(first[0]["coverage"]["fingerprint"].startswith("sha256:"))
        self.assertNotEqual(first[0]["coverage"]["fingerprint"], first[1]["coverage"]["fingerprint"])

    def test_no_written_text_is_stored(self) -> None:
        for doc in _docs():
            dumped = json.dumps(doc, ensure_ascii=False)
            for word in WRITTEN_WORDS:
                self.assertNotIn(word, dumped)
            for key, value in _strings(doc):
                if key in FREE_STRING_KEYS:
                    continue
                self.assertRegex(value, r"^[A-Za-zè0-9_:./\-]+$", f"{key}={value!r}")
                self.assertLessEqual(len(value), 64, key)


class FetchAndCacheTests(unittest.TestCase):
    def test_fetch_stops_when_all_steps_are_present(self) -> None:
        calls = []

        def fake(guide_id, page, *, timeout):
            calls.append(page)
            return PAGE_1

        pages = source.fetch_guide(901, 2, timeout=1, delay=2, sleep=lambda s: None, fetch=fake)
        self.assertEqual((len(pages), calls), (1, [1]))

    def test_fetch_requires_a_polite_delay(self) -> None:
        with self.assertRaisesRegex(ValueError, "minimum delay"):
            source.fetch_guide(901, 2, timeout=1, delay=0.5, fetch=lambda *a, **k: PAGE_1)

    def test_fetch_rejects_redirects_to_another_host(self) -> None:
        response = mock.MagicMock()
        response.__enter__.return_value = response
        response.geturl.return_value = "https://elsewhere.invalid/guides/901"
        with mock.patch.object(source, "urlopen", return_value=response):
            with self.assertRaisesRegex(ValueError, "unexpected redirect"):
                source.fetch_page(901, 1, timeout=1)

    def test_cache_round_trip_and_tamper_detection(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp)
            source.write_cache(cache, 901, [PAGE_1, PAGE_2], "2026-12-21")
            cached = source.read_cache(cache, 901)
            assert cached is not None
            pages, meta = cached
            self.assertEqual((pages, meta["retrieved_on"]), ([PAGE_1, PAGE_2], "2026-12-21"))
            first = (cache / "901-p1.html.gz").read_bytes()
            source.write_cache(cache, 901, [PAGE_1, PAGE_2], "2026-12-21")
            self.assertEqual(first, (cache / "901-p1.html.gz").read_bytes())
            (cache / "901-p2.html.gz").write_bytes((cache / "901-p1.html.gz").read_bytes())
            with self.assertRaisesRegex(ValueError, "cache does not match"):
                source.read_cache(cache, 901)


class CommittedDataTests(unittest.TestCase):
    """The versioned extraction matches its own fingerprints and stores no text."""

    DATA = Path(__file__).resolve().parents[1] / "data/encyclopedia/guides/ganymede_extracted"

    def test_every_index_guide_has_one_consistent_file(self) -> None:
        index_ids = {row["ganymede_guide_id"] for row in source.load_index()}
        files = {int(p.stem) for p in self.DATA.glob("[0-9]*.json")}
        self.assertEqual(files, index_ids)
        report = json.loads((self.DATA / "_completeness.json").read_text(encoding="utf-8"))
        self.assertEqual(report["summary"]["extracted_guides"], len(index_ids))
        self.assertTrue(report["summary"]["all_deterministic"])
        for gid in sorted(files):
            doc = json.loads((self.DATA / f"{gid}.json").read_text(encoding="utf-8"))
            with self.subTest(guide=gid):
                self.assertEqual(doc["format"], "atlas.ganymede_guide/v1")
                self.assertFalse(doc["source"]["editorial_text_stored"])
                self.assertEqual(doc["coverage"]["fingerprint"], fingerprint(gid, doc["steps"]))
                self.assertEqual(doc["coverage"]["missing_steps"], [])
                for key, value in _strings(doc):
                    if key in FREE_STRING_KEYS:
                        continue
                    self.assertRegex(value, r"^[A-Za-zè0-9_:./\-]+$", f"{key}={value!r}")
                    self.assertLessEqual(len(value), 64, key)


class CliTests(unittest.TestCase):
    def _run(self, tmp: Path, *extra: str) -> tuple[int, dict]:
        index = tmp / "index.json"
        index.write_text(json.dumps({"guides": [
            {"ganymede_guide_id": 901, "listed_step_count": 3},
            {"ganymede_guide_id": 902, "listed_step_count": 4},
            {"ganymede_guide_id": 903, "listed_step_count": 5},
        ]}), encoding="utf-8")
        out = io.StringIO()
        with redirect_stdout(out), mock.patch.object(cli.npc_names, "load", return_value=npc_names.GameNames()):
            code = cli.main(["--index", str(index), "--cache-dir", str(tmp / "cache"),
                             "--output-dir", str(tmp / "out"), "--json", *extra])
        return code, json.loads(out.getvalue())

    def test_read_only_by_default_then_explicit_write(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_name:
            tmp = Path(tmp_name)
            source.write_cache(tmp / "cache", 901, [PAGE_1, PAGE_2], "2026-12-21")
            source.write_cache(tmp / "cache", 902, [LEGACY], "2026-12-21")
            code, report = self._run(tmp)
            self.assertEqual(code, 1)
            self.assertFalse((tmp / "out").exists())
            self.assertEqual(report["gaps"], {
                "not_extracted:not_cached": [903],
                "source_order_gaps": [902],
                "source_step_count_differs_from_index": [902],
            })
            self.assertTrue(report["summary"]["all_deterministic"])
            self.assertEqual(report["summary"]["extracted_steps"], 6)
            code, _ = self._run(tmp, "--write")
            files = sorted(p.name for p in (tmp / "out").iterdir())
            self.assertEqual(files, ["901.json", "902.json", "_completeness.json", "_quest_crosswalk.json"])
            crosswalk = json.loads((tmp / "out" / "_quest_crosswalk.json").read_text(encoding="utf-8"))
            self.assertEqual(crosswalk["rows"], [{"from": 0, "pairs": {
                "50": [7001], "51": [7002], "52": [7052], "60": [7060, 7061]}}])

    def test_refresh_requires_fetch(self) -> None:
        with self.assertRaises(SystemExit), redirect_stdout(io.StringIO()), \
                mock.patch("sys.stderr", io.StringIO()):
            cli.main(["--refresh"])


if __name__ == "__main__":
    unittest.main()

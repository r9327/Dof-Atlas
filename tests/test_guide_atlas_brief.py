"""The minimum to play: each rule of the last look, and the proof that nothing else goes."""
from __future__ import annotations

import copy
import json
import re
import unittest
from typing import Any

from app.modules.encyclopedia.services.guide_atlas_route import FIRST
from tests.atlas_guide_whole import facts, whole
from tools.guide_atlas import __main__ as cli
from tools.guide_atlas import announce, brief, brief_check, catalog, unclear
from tools.guide_atlas.layout import text
from tools.guide_atlas.reading import unreadable

QUEST = ["Le voleur d'âmes", "quest", 1465]
OTHER = ["Qui botte le cul des Culs Bottés ?", "quest", 1464]


def _at(x: int, y: int) -> list[Any]:
    return [f"[{x},{y}]", "position"]


def _row(number: int, *runs: Any, **more: Any) -> dict[str, Any]:
    return {"id": f"a{number}", "t": [[run] if isinstance(run, str) else run for run in runs], **more}


def _guide(*rows: dict[str, Any], at: tuple[int, int] | None = (-6, -3), **step: Any) -> dict[str, Any]:
    return {"id": "0", "title": "", "header": {"prerequisites": {"told": [], "achievements": []}, "preparation": {"notes": [], "jobs": []}},
            "steps": [{"id": "s1", "n": 1, "at": list(at) if at else None, "quests": [], "tips": [], "lines": list(rows), **step}]}


def _read(*rows: dict[str, Any], **step: Any) -> list[str]:
    return [text(row) for row in brief.shorten(_guide(*rows, **step), facts())["steps"][0]["lines"]]


class GuideBriefTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.guides = {number: json.loads((cli.OUTPUT / f"{number}.json").read_text(encoding="utf-8")) for number in catalog.GUIDES}

    def _shown(self) -> Any:
        for number, guide in self.guides.items():
            for step in guide["steps"]:
                for line in step["lines"]:
                    if "conseil" not in line.get("r", ()):
                        yield f"{number}:{step['n']}", line, text(line)

    # -- words that go ----------------------------------------------------------------
    def test_the_quest_a_line_ends_is_only_in_the_top_bar(self) -> None:
        npc = ["Oto Mustam", "npc", 1]
        self.assertEqual(_read(_row(1, "Parler à ", npc, " pour terminer la quête ", QUEST)), ["Parler à Oto Mustam"])
        self.assertEqual(_read(_row(1, "Parler à ", npc, " pour terminer ", QUEST, " et ", OTHER)), ["Parler à Oto Mustam"])
        self.assertEqual(_read(_row(1, "Parler à ", npc, " pour terminer la quête Le voleur d'âmes")), ["Parler à Oto Mustam"])
        self.assertEqual(_read(_row(1, "Parler à ", npc, " pour commencer la quête ", QUEST)), ["Parler à Oto Mustam pour commencer la quête Le voleur d'âmes"])
        self.assertEqual(_read(_row(1, "Sortir"), _row(2, "Quête terminée : ", QUEST)), ["Sortir"])
        self.assertEqual(_read(_row(1, "Terminer la quête ", QUEST)), ["Terminer la quête Le voleur d'âmes"])  # something to do, not an end
        until = _row(1, "Parler tour à tour à ", npc, " jusqu'à terminer ", QUEST)
        self.assertEqual(_read(until), ["Parler tour à tour à Oto Mustam jusqu'à terminer Le voleur d'âmes"])

    def test_no_shipped_line_carries_the_words_the_owner_removed(self) -> None:
        for where, _, said in self._shown():
            said = re.sub(r"« [^«»]* »", "", said)
            self.assertNotRegex(said, r"pour terminer la quête [A-ZÉ«]|adversaire inconnu|\(ce PNJ\)|photo à ajouter|[Pp]arler à nouveau|les marches|^Vérifier que vous avez|(?i:un combat[^.]* peut commencer)", where)
            self.assertNotRegex(said, r"(?<!« )\bClé\b : ", where)

    def test_an_unknown_opponent_goes_to_the_informations_to_complete(self) -> None:
        guide = brief.shorten(_guide(_row(1, "Parler à Otto pour lancer le combat de groupe (adversaire inconnu, 3 vagues)")), facts())
        line = guide["steps"][0]["lines"][0]
        self.assertEqual((text(line), line["r"]), ("Parler à Otto pour lancer le combat de groupe (3 vagues)", ["info"]))
        self.assertGreater(sum(guide["counts"]["infos"] for guide in self.guides.values()), 600)

    def test_one_action_has_one_wording(self) -> None:
        self.assertEqual(_read(_row(1, "Lui parler à nouveau, répondre « Oui »"), _row(2, "Vérifier que vous avez 3 × ", ["Pomme", "item", 381]),
                               _row(3, "Un combat de groupe peut commencer contre ", ["Bouftou", "monster", 101]), _row(4, "Une fois terminé, monter les marches")),
                         ["Lui reparler, répondre « Oui »", "Avoir 3 × Pomme", "Combat de groupe possible : Bouftou", "Une fois terminé, monter l'escalier"])

    def test_objects_to_have_share_a_line(self) -> None:
        apple, pear = ["Pomme", "item", 381], ["Poire", "item", 382]
        self.assertEqual(_read(_row(1, "Vérifier que vous avez :"), _row(2, "10 × ", apple, check=1), _row(3, "8 × ", pear, check=1), _row(4, "Sortir")),
                         ["Avoir : 10 × Pomme, 8 × Poire", "Sortir"])
        self.assertEqual(_read(_row(1, "Obtenir :"), _row(2, "10 × ", apple, check=1)), ["Obtenir :", "10 × Pomme"])  # each is something to do

    # -- ways -----------------------------------------------------------------------------
    def test_outside_a_known_arrival_is_enough_even_past_a_door(self) -> None:
        start = _row(0, "Aller en ", _at(-9, 0))
        self.assertEqual(_read(start, _row(1, "Aller 1 map en haut"), _row(2, "Prendre le passage en haut"), _row(3, "Aller 3 maps en haut"), _row(4, "Aller 1 map à droite jusqu'à ", _at(-8, -4))),
                         ["Aller en [-8,-4]"])
        steps = {step["n"]: [text(line) for line in step["lines"]] for step in self.guides[2211]["steps"]}
        self.assertEqual(steps[9][-1], "Aller en [-8,-4]")

    def test_a_way_inside_or_in_a_dimension_stays_on_one_line(self) -> None:
        self.assertEqual(_read(_row(1, "Entrer dans la Tour des ordres"), _row(2, "Monter les marches"), _row(3, "Prendre le passage à droite")),
                         ["Entrer dans la Tour des ordres, monter l'escalier, prendre le passage à droite"])
        way = [_row(1, "Aller 1 map à gauche"), _row(2, "Aller 2 maps en bas"), _row(3, "Aller 1 map en haut jusqu'à ", ["[2,2] · Srambad", "place", "Srambad"])]
        self.assertEqual(_read(*way, at=(3, 1), world="Srambad"), ["Aller 1 map à gauche, 2 maps en bas, 1 map en haut jusqu'à [2,2] · Srambad"])

    def test_a_place_with_a_cave_or_two_maps_never_loses_its_way_in(self) -> None:
        reader = brief._Ways(facts())
        room = next(place for place in sorted(reader.rooms) if place in reader.sky)
        x, y = room
        inside = [_row(1, "Entrer dans la grotte"), _row(2, "Aller 1 map à droite jusqu'à ", _at(x, y))]
        self.assertEqual(_read(*inside, at=(x - 1, y)), [f"Entrer dans la grotte, aller 1 map à droite jusqu'à [{x},{y}]"])
        self.assertNotIn((2, 0), reader.sky)  # Village d'Amakna and La Cuirasse share it
        self.assertIn((2, 0), facts().outside)

    def test_a_numbered_way_has_one_number(self) -> None:
        self.assertEqual(_read(_row(1, "1. Entrer dans la grotte"), _row(2, "2. Aller 1 map à droite"), _row(3, "3. Parler à Otto"), _row(4, "4. Cliquer sur le levier")),
                         ["1. Entrer dans la grotte, aller 1 map à droite", "2. Parler à Otto", "3. Cliquer sur le levier"])

    def test_somebody_who_just_appeared_is_not_met_again(self) -> None:
        self.assertEqual(_read(_row(1, "Au clic, un esprit apparaît"), _row(2, "Lui parler à nouveau"), _row(3, "Lui parler à nouveau, répondre « Oui »")),
                         ["Au clic, un esprit apparaît", "Lui parler", "Lui reparler, répondre « Oui »"])

    def test_nobody_is_sent_away_from_where_they_just_went_in(self) -> None:
        """Volkaragnar: the cave takes the player to [-29,25]; copied as a trip, it led out of the cave."""
        for number, step in (("2261", 23), ("2261", 132), ("2278", 16), ("2233", 78)):
            said = [text(line) for line in self.guides[number]["steps"][step - 1]["lines"]]
            self.assertRegex(said[0], r"^Entrer dans la (grotte|mine), arriver en \[-29,25\]$", (number, step))
        sbab = [text(line) for line in self.guides["2263"]["steps"][122]["lines"]]
        self.assertIn("Descendre l'escalier, aller 1 map à gauche", sbab)  # Sbab is downstairs, not at [-26,33]

    def test_places_to_visit_one_after_the_other_all_stay(self) -> None:
        steps = {step["n"]: [text(line) for line in step["lines"]] for step in self.guides[2255]["steps"]}
        self.assertEqual(sum(line.startswith("Aller en [") for line in steps[26]), 8)

    def test_the_copy_of_a_position_is_never_offered_in_a_dimension(self) -> None:
        before = {number: self._copied(whole(number)) for number in (2245, 2246, 3738, 2269)}
        for number, positions in before.items():
            self.assertLessEqual(self._copied(self.guides[number]), positions)

    @staticmethod
    def _copied(guide: dict[str, Any]) -> set[tuple[int, str]]:
        return {(step["n"], run[0]) for step in guide["steps"] for line in step["lines"] for run in line["t"] if run[1:] == ["position"]}

    # -- lines nobody can follow without a photo --------------------------------------------
    def test_a_line_only_a_picture_explained_says_so_and_its_photo_comes_first(self) -> None:
        rows = unclear.clear("0", {"n": 1}, [_row(1, "Se placer au bon endroit", r=["capture"], img=1)])
        self.assertEqual((text(rows[0]), rows[0]["r"], rows[0][FIRST]), ("Se placer sur la bonne case (case exacte inconnue)", ["capture"], 1))
        for where, line, said in self._shown():
            self.assertNotRegex(said, r"au bon endroit$|\bainsi$|^Suivre le chemin$|case indiquée", where)
            if re.search(r"inconnue?s?\)$", said):
                self.assertTrue(line.get(FIRST) and "capture" in line["r"], where)

    def test_every_place_found_elsewhere_still_names_a_line(self) -> None:
        for key in unclear.SOLVED:
            where, _, line = key.partition("/")
            number, step = map(int, where.split("."))
            self.assertIn(line, [row["id"] for row in whole(number)["steps"][step - 1]["lines"]], key)

    # -- what "À faire" announces --------------------------------------------------------------
    def test_players_jobs_and_achievements_are_announced(self) -> None:
        for said, count in (("Prévoir l'aide de 5 personnages, dont 3 avec Corde d'escalade", 6), ("Prévoir 7 personnages en tout pour résoudre l'énigme", 7),
                            ("Placer 5 personnages, vous compris, sur ces dalles :", 5), ("Parler à Lui pour lancer le combat, à 4 personnages au plus", 0),
                            ("Prévoir l'aide d'un Sadida si vous ne l'êtes pas", 2), ("Duo : finir le combat à 2 personnages en moins de 20 tours", 0)):
            self.assertEqual(announce.team(said), count, said)
        self.assertEqual(announce.jobs_of("Il faut les métiers Forgeron, Sculpteur et Bricoleur au niveau 155"), [("Bricoleur", 155), ("Forgeron", 155), ("Sculpteur", 155)])
        told = {number: " | ".join(text(row) for row in guide["header"]["prerequisites"]["told"]) for number, guide in self.guides.items()}
        self.assertIn("jusqu'à 48", told[2218])
        self.assertIn("Métier Éleveur niveau 20", told[2211])
        self.assertIn("Elle a peut-être trop mangé ?", told[2211])
        self.assertEqual(sum("Personnages nécessaires" in line for line in told.values()), 12)
        self.assertEqual({number for number, line in told.items() if "Mieux à plusieurs" in line} >= {2239, 2221, 2276}, True)
        self.assertFalse([number for number, line in told.items() if re.search(r"Personnages.*kamas|Métier.*kamas", line)])

    # -- nothing else goes -------------------------------------------------------------------------
    def test_each_shipped_guide_says_all_its_whole_guide_says(self) -> None:
        for number, guide in self.guides.items():
            self.assertEqual(brief_check.lost(whole(number), guide, facts()), [], number)
            self.assertEqual(unreadable(guide), [], number)

    def test_the_check_blocks_anything_lost(self) -> None:
        full, good = whole(2211), self.guides[2211]

        def problems(change: Any) -> str:
            guide = copy.deepcopy(good)
            change({step["n"]: step for step in guide["steps"]})
            return " | ".join(brief_check.lost(full, guide, facts()))

        def drop(step: int, said: str) -> Any:
            def change(steps: dict[int, dict[str, Any]]) -> None:
                rows = [line for line in steps[step]["lines"] if said in text(line)]
                assert rows, said
                steps[step]["lines"].remove(rows[0])
            return change

        self.assertIn("perdu", problems(drop(6, "Mériana")))  # an NPC and an answer
        self.assertIn("position perdue", problems(drop(7, "Aller en")))
        self.assertIn("mots perdus", problems(drop(13, "chaudron")))
        self.assertIn("combat perdu", problems(drop(7, "Combat possible")))
        self.assertIn("infos à compléter", problems(lambda steps: [line.pop("r", None) for line in steps[14]["lines"]]))
        self.assertIn("étapes ou ordre", " ".join(brief_check.lost(full, {**good, "steps": good["steps"][::-1]}, facts())))
        visits = copy.deepcopy(self.guides[2255])
        del next(step for step in visits["steps"] if step["n"] == 26)["lines"][-3]
        self.assertIn("position perdue", " ".join(brief_check.lost(whole(2255), visits, facts())))


if __name__ == "__main__":
    unittest.main()

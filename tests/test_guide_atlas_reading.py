"""How the 95 guides read: each defect the owner listed blocks, each rule of the last look is tested."""
from __future__ import annotations

import copy
import itertools
import json
import re
import unittest

from tests.atlas_guide_whole import all_whole
from tools.ganymede_guides import hand
from tools.guide_atlas import __main__ as cli
from tools.guide_atlas import arrivals, arriving, catalog, header, layout, needs, rewrites
from tools.guide_atlas.check import blocking
from tools.guide_atlas.facts import GUIDES, load
from tools.guide_atlas.fidelity import other_case, unlinked
from tools.guide_atlas.reading import unreadable
from tools.guide_atlas.words import looked


def _json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def _row(number: int, said: str, **more) -> dict:
    return {"id": f"a{number}", "t": [[said]], **more}


def _read(*rows: dict, by_hand: bool = False) -> list[str]:
    return [layout.text(row) for row in layout.arrange([*rows], by_hand)]


class GuideReadingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.guides = all_whole()

    def test_a_place_alone_is_no_order(self) -> None:
        for said in (("L'Avant-poste des Voyageurs", "Parler à Rita Foulmétal"), ("Dans l'Avant-poste des Voyageurs", "Sortir")):
            self.assertTrue(any("lieu sans verbe" in found for found in unreadable(self._guide(*said))), said)
        for said in (("Rester dans l'Avant-poste des Voyageurs", "Sortir"), ("Dans la grotte, suivre le chemin", "Sortir"),
                     ("Vaincre :", "Le Chouque", "Sortir")):
            self.assertEqual([], unreadable(self._guide(*said)), said)
        steps = {step["n"]: [layout.text(line) for line in step["lines"]] for step in self.guides[2241]["steps"]}
        self.assertEqual(["Rester dans l'Avant-poste des Voyageurs", "Parler à Rita Foulmétal"], steps[19][:2])

    def test_answers_to_give_in_order_stand_between_quotes(self) -> None:
        for number, guide in self.guides.items():
            for step in guide["steps"]:
                said = [layout.text(line) for line in step["lines"]]
                for rank, line in enumerate(said):
                    if re.search(r"répondre dans l'ordre :$", line):
                        self.assertRegex(said[rank + 1], "^(?:\\d+[.] )?«", f"{number}:{step['n']}")
                        for answer in itertools.takewhile(re.compile(r"\d+[.] ").match, said[rank + 1:]):
                            self.assertRegex(answer, "«", f"{number}:{step['n']}")

    def _lines(self, guide: int, step: int) -> list[str]:
        return [layout.text(line) for line in self.guides[guide]["steps"][step - 1]["lines"]]

    def test_the_way_without_the_potion_says_otherwise(self) -> None:
        said = self._lines(2263, 520)
        self.assertEqual("Sinon, aller en [-12,19]", said[said.index("Utiliser Potion de Gisgoul") + 1])
        self.assertIn("Sinon, aller en [20,-29]", self._lines(2234, 192))
        self.assertIn("Sinon, continuer", self._lines(2289, 69))
        source = {"actions": [{"n": 1, "units": [{"path": [{"do": "at", "to": [1, 2]}], "when": ["otherwise"]}]}]}
        self.assertTrue(other_case({"lines": [_row(1, "Aller en [1,2]")]}, source))
        self.assertEqual([], other_case({"lines": [_row(1, "Sinon, aller en [1,2]")]}, source))

    def test_a_zaap_taken_later_is_not_written_before_the_way_out(self) -> None:
        said = self._lines(2272, 53)
        self.assertEqual(1, said.count("Aller en [20,-29]"))
        self.assertLess(said.index("Prendre le portail vers Astrub"), said.index("Aller en [20,-29]"))
        said = self._lines(2281, 63)
        self.assertLess(said.index("Descendre l'escalier"), said.index("Aller en [-11,-13]"))
        self.assertNotIn("Aller en [-5,-8]", said)

    def test_stairs_at_the_end_of_a_way_lead_to_the_position(self) -> None:
        self.assertEqual(["Aller 1 map à droite", "Monter les marches", "Arriver en [27,-88]"], self._lines(2288, 18)[-3:])
        self.assertEqual(["Aller 1 map à droite", "Descendre l'escalier", "Arriver en [-66,-69]"], self._lines(2292, 28)[-3:])

    def test_what_leads_to_a_position_is_written_before_it(self) -> None:
        for guide, number, way in (
            (2245, 14, ["Monter les marches", "Arriver en [8,7] · Srambad"]),
            (2239, 30, ["Prendre le passage à gauche", "Arriver en [-10,-5] · Enutrosor"]),
            (2213, 29, ["Aller 6 maps en bas", "Prendre la barque vers le phare", "Arriver en [-85,-36]"]),
            (2282, 10, ["Aller 5 maps en haut", "Passer par le portail des Bworks", "Arriver en [-2,8]"]),
            (2291, 6, ["Aller 2 maps à gauche", "Passer par la bouche ouverte", "Arriver en [39,-53]"]),
            (2211, 32, ["Prendre le passage en haut", "Aller en [-30,-58]"]),
            (2203, 231, ["Aller en [3,-17]", "Entrer dans la maison", "Monter l'escalier 2 fois"]),  # the house stands there
        ):
            with self.subTest(guide=guide, step=number):
                self.assertEqual(way, self._lines(guide, number)[-len(way):])

    def test_the_stop_before_a_boat_is_kept(self) -> None:
        self.assertIn("Rejoindre l'Atelier des bûcherons", self._lines(2249, 70))

    def test_the_zaap_of_a_village_is_not_an_answer(self) -> None:
        self.assertIn("Sinon, aller en [-78,-41]", self._lines(3794, 212))

    def test_one_goes_out_before_choosing_the_next_step(self) -> None:
        lines = self._lines(2249, 146)
        self.assertLess(lines.index("Sortir"), lines.index("Selon votre choix à l'étape 114"))

    def test_the_inn_of_a_zaap_is_not_left_before_that_zaap(self) -> None:
        self.assertEqual(["Parler à Mira Hagata", "Aller en [22,-29]"], self._lines(2212, 62))
        self.assertIn("Sortir", self._lines(2221, 6))
        self.assertIn("Sortir de la Taverne du Pandazaap", self._lines(2234, 7))

    def test_the_way_is_never_left_after_its_arrival(self) -> None:
        for guide, step, last in ((2289, 67, "[-74,-83]"), (2590, 8, "[-5,10]"), (2217, 38, "[27,-30]"), (2234, 192, "[34,-40]"), (2273, 11, "[2,-13]")):
            lines = self._lines(guide, step)
            self.assertIn(last, lines[-1])
            self.assertFalse([line for line in lines[:-1] if last in line], f"{guide}:{step}")

    def test_a_name_never_sticks_to_the_next_word(self) -> None:
        for number, guide in self.guides.items():
            for step in guide["steps"]:
                for line in step["lines"]:
                    for named, said in itertools.pairwise(line["t"]):
                        self.assertFalse(len(named) > 1 and re.match(r"\w{2}", said[0]), f"{number}:{step['n']} {layout.text(line)}")

    def test_one_quest_of_a_list_is_not_the_whole_list(self) -> None:
        self.assertEqual("Parler à Darwin Chester pour commencer une des quêtes suivantes :", self._lines(3794, 255)[0])

    def test_an_optional_object_is_a_note_not_a_need(self) -> None:
        for number, item, name in ((2268, 26663, "Ankre du Xélorium"), (2251, 8075, "Boomerang du Dok Alako")):
            ready = self.guides[number]["header"]["preparation"]
            self.assertNotIn(item, [row["id"] for row in ready["items"]])
            self.assertTrue(any(name in layout.text(note) and "facultatif" in layout.text(note) for note in ready["notes"]), name)

    def _guide(self, *said: str, more: int = 0) -> dict:
        steps = [{"n": 1, "lines": [_row(number, words) for number, words in enumerate(said, 1)]},
                 *({"n": number, "lines": [_row(1, "Sortir")]} for number in range(2, more + 2))]
        return {"steps": steps, "header": {"prerequisites": {"told": []}, "preparation": {"notes": []}}}

    # -- what blocks -------------------------------------------------------------
    def test_the_95_guides_have_none_of_the_listed_defects(self) -> None:
        self.assertEqual(len(self.guides), 95)
        for number, guide in self.guides.items():
            with self.subTest(guide=number):
                self.assertEqual(unreadable(guide), [])

    def test_each_listed_defect_blocks(self) -> None:
        for said, name in (
            ("Cliquer sur la dalle (voir la capture)", "capture"), ("(facultatif)", "parenthèse seule"),
            ("Entrer dans le Donjon Donjon des Bouftous", "dit deux fois"), ("Revenir au sommaire", "sommaire"),
            ("Suivre un guide à repérer", "guide inconnu"), ("Parler à Le Tavernier", "article"),
            ("Suivre le le guide", "article"), ("Répondre « »", "réponse coupée"), ("Vérifier les objets :", "sans liste"),
            ("Aller à l'étape 9", "renvoi à l'étape 9"), ("a" * 241, "241 caractères"),
            ("Sinon", "mot seul"), ("Dans la mine", "lieu sans verbe"), ("Se placer ainsi  IMG", "ponctuation"),
            ("Une fois terminé, Vérifier la carte", "majuscule après la virgule"),
        ):
            with self.subTest(said=said[:40]):
                self.assertIn(name, " | ".join(unreadable(self._guide("Sortir", said))))
        self.assertIn("rien de visible", unreadable(self._guide())[0])
        written = self._guide("Conseil à écrire")
        written["steps"][0]["lines"][0]["r"] = ["conseil"]
        self.assertIn("rien de visible", unreadable(written)[0])

    def test_a_way_written_after_its_arrival_blocks(self) -> None:
        guide = self._guide("Aller en [3,4]", "Sortir", "Aller 2 maps à droite", more=1)
        guide["steps"][1]["at"] = [3, 4]
        self.assertIn("chemin écrit après son arrivée", " | ".join(unreadable(guide)))
        guide["steps"][0]["lines"].reverse()
        self.assertEqual(unreadable(guide), [])

    def test_what_reads_well_does_not_block(self) -> None:
        self.assertEqual(unreadable(self._guide(
            "Vérifier les objets :", "1 × Pomme", "Répondre « Tenter de le calmer »", "Aller à l'étape 3",
            "Suivre le guide « Krosmoz » jusqu'à l'étape 200", "Parler au PNJ Le Grandapan", more=3)), [])

    def test_a_way_inside_says_to_stay_there(self) -> None:
        rows = [{"id": "a1", "t": [["Dans la mine"]]}, {"id": "a2", "t": [["Aller 1 map en bas"]]}]
        self.assertEqual([layout.text(row) for row in layout.arrange(rows)], ["Rester dans la mine", "Aller 1 map en bas"])

    def test_the_blocking_check_reads_the_header_too(self) -> None:
        guide = copy.deepcopy(self.guides[2212])
        guide["header"]["prerequisites"]["told"].append({"step": 1, "t": [["Suivre un guide à repérer"]]})
        found = blocking(guide, _json(GUIDES / "ganymede_extracted/2212.json"), load())
        self.assertEqual(len(found), 1)
        self.assertTrue(found[0].startswith("en-tête : guide inconnu"))

    # -- last look at the lines ----------------------------------------------------
    def test_answers_in_a_row_are_numbered_under_the_npc(self) -> None:
        self.assertEqual(_read(_row(1, "Parler à Otomaï, répondre « Un », puis répondre « Deux »")),
                         ["Parler à Otomaï, puis répondre dans l'ordre :", "1. « Un »", "2. « Deux »"])

    def test_a_colon_stays_only_before_a_list(self) -> None:
        self.assertEqual(_read(_row(1, "Sortir de la grotte :"), _row(2, "Aller en [1,2]")), ["Sortir de la grotte", "Aller en [1,2]"])
        self.assertEqual(_read(_row(1, "Acheter ces objets :"), _row(2, "1 × Pomme", check=1))[0], "Acheter ces objets :")

    def test_an_order_only_a_picture_shows_keeps_the_place_of_the_photo(self) -> None:
        rows = layout.arrange([_row(1, "Placer les personnages ainsi :"), _row(2, "Aller en [1,2]")])
        self.assertEqual((layout.text(rows[0]), rows[0]["img"]), ("Placer les personnages ainsi (photo à ajouter)", 1))

    def test_a_remark_between_brackets_joins_the_line_before(self) -> None:
        self.assertEqual(_read(_row(1, "Entrer dans la maison"), _row(2, "(à gauche)")), ["Entrer dans la maison (à gauche)"])

    def test_the_same_gesture_twice_is_said_as_such(self) -> None:
        self.assertEqual(_read(_row(1, "Sortir"), _row(2, "Sortir")), ["Sortir 2 fois"])
        self.assertEqual(_read(_row(1, "Tuer un Bouftou"), _row(2, "Tuer un Bouftou")), ["Tuer un Bouftou", "Puis encore : tuer un Bouftou"])

    def test_a_way_has_its_verb_and_a_link_back_says_so(self) -> None:
        self.assertEqual(_read(_row(1, "Porte du fond"), _row(2, "L'étape 4"), _row(3, "Temple, l'étape 8, l'étape 9")),
                         ["Passer par la porte du fond", "Revenir à la liste, à l'étape 4", "Temple (étape 8 et étape 9)"])

    def test_a_place_named_alone_gets_its_verb(self) -> None:
        self.assertEqual(_read(_row(1, "Temple des Douze"), _row(2, "Cloche vers l'île"), _row(3, "1 map en bas")),
                         ["Entrer dans le Temple des Douze", "Prendre la cloche vers l'île", "Aller 1 map en bas"])

    def test_having_arrived_or_won_is_said_with_the_gesture_that_follows(self) -> None:
        self.assertEqual(_read(_row(1, "En arrivant, la Tour des Voyageurs"), _row(2, "Parler à Otomaï")),
                         ["Une fois dans la Tour des Voyageurs, parler à Otomaï"])
        self.assertEqual(_read(_row(1, "Entrer"), _row(2, "Passer par la porte à droite")), ["Entrer par la porte à droite"])
        self.assertEqual(_read(_row(1, "En arrivant, un combat commence"), _row(2, "Sortir")), ["En arrivant, un combat commence", "Sortir"])
        won = {"id": "a1", "t": [["Après avoir obtenu ou vaincu "], ["Ougah", "boss", 1159]]}
        self.assertEqual(_read(won, _row(2, "Sortir")), ["Après avoir vaincu Ougah, sortir"])
        bread = {"id": "a1", "t": [["Après avoir obtenu ou vaincu "], ["Pain", "item", 5], [" en "], ["[1,2]", "position"]]}
        self.assertEqual(_read(bread), ["Une fois que vous avez Pain, aller en [1,2]"])

    def test_set_phrases_read_well_once_the_names_are_in(self) -> None:
        bought = {"id": "a1", "t": [["Acheter auprès de "], ["Sirea", "npc", 1], [", "], ["Pain", "item", 5]]}
        self.assertEqual(_read(bought), ["Acheter à Sirea : Pain"])
        self.assertEqual(_read(_row(1, "Parler à Max, répondre « Payer » 75000 kamas ou répondre « Refuser »")),
                         ["Parler à Max, répondre « Payer » 75 000 kamas ou répondre « Refuser »"])
        self.assertEqual(_read(_row(1, "Répondre « Oui » ou répondre « Non »")), ["Répondre « Oui » ou « Non »"])

    def test_a_list_does_not_repeat_the_verb_of_its_heading(self) -> None:
        self.assertEqual(_read(_row(1, "Vérifier que vous avez :"), _row(2, "Rapporter 3 × Bois", check=1)),
                         ["Vérifier que vous avez :", "3 × Bois"])
        self.assertEqual(_read(_row(1, "Sortir"), _row(2, "Obtenir 3 × Bois", check=1)), ["Sortir", "Obtenir 3 × Bois"])

    def test_the_name_of_a_quest_over_its_objects_says_so(self) -> None:
        rows = [_row(1, "Pain noir"), _row(2, "2 × Farine")]
        self.assertEqual([layout.text(row) for row in layout.arrange(rows, quests={"pain noir"})], ["Pour la quête Pain noir :", "2 × Farine"])
        self.assertEqual([layout.text(row) for row in layout.arrange([rows[0], _row(2, "Sortir")], quests={"pain noir"})], ["Pain noir", "Sortir"])
        self.assertEqual(_read(_row(1, "Vaincre les monstres suivants"), _row(2, "3 × Bouftou")), ["Vaincre ces monstres :", "3 × Bouftou"])

    def test_the_aim_of_a_fight_and_its_waves_are_no_advice(self) -> None:
        self.assertEqual(_read(_row(1, "Conseil : but, vaincre Ougah")), ["But : vaincre Ougah"])
        self.assertEqual(_read(_row(1, "Conseil : (5 vagues)")), ["Le combat compte 5 vagues"])

    def test_the_other_case_says_otherwise(self) -> None:
        self.assertEqual(_read(_row(1, "Vérifier que vous n'avez pas la clef"),
                               _row(2, "Si vous l'avez déjà, aller à la position donnée à la fin de l'étape suivante"),
                               {"id": "a3", "t": [["Aller en "], ["[1,2]", "position"]]}),
                         ["Vérifier que vous n'avez pas déjà la clef",
                          "Si vous l'avez déjà, aller à la position donnée à la fin de l'étape suivante", "Sinon, aller en [1,2]"])

    def test_a_reminder_a_list_and_a_way_are_not_the_same(self) -> None:
        said = {number: [layout.text(row) for step in guide["steps"] for row in step["lines"]] for number, guide in self.guides.items()}
        self.assertIn("Revenir à la liste, à l'étape 66", said[2289])  # "return to the list at step 66"
        self.assertTrue(any(line.endswith("(voir l'étape 1)") for line in said[3794]))  # "(see step 1)"
        self.assertIn("Puis aller directement à l'étape 29", said[2271])  # "go directly to step 29"

    def test_a_step_to_read_again_goes_with_the_line_it_explains(self) -> None:
        self.assertEqual(_read(_row(1, "Avoir la clef"), _row(2, "Voir l'étape 3"), _row(3, "Sortir")), ["Avoir la clef (voir l'étape 3)", "Sortir"])

    def test_what_a_finished_guide_gives_is_one_line(self) -> None:
        self.assertEqual(_read(_row(1, "Terminer le guide « Dokoko »"), {"id": "a2", "t": [["Obtenir "], ["Dokoko", "item", 5]]}),
                         ["Le guide « Dokoko », une fois terminé, donne Dokoko"])

    def test_a_heading_whose_content_is_only_advice_to_write_is_not_shown_alone(self) -> None:
        rows = layout.arrange([_row(1, "Remarques sur le gardien :"), _row(2, "Conseil à écrire", r=["conseil"]), _row(3, "Sortir")])
        self.assertEqual([layout.text(row) for row in rows], ["Conseil à écrire", "Sortir"])
        self.assertEqual(rows[0]["with"], [1])

    # -- header ---------------------------------------------------------------------
    def test_a_condition_of_the_first_steps_reaches_the_header(self) -> None:
        steps = [{"n": 1, "lines": [_row(1, "Il faut avoir terminé les quêtes suivantes :"), {"id": "a2", "t": [["Un pas", "quest", 5]]}, _row(3, "Sortir")]},
                 {"n": 2, "lines": [_row(1, "Avoir terminé le guide « Krosmoz »"), _row(2, "Avoir terminé le guide « Osavora » (facultatif)")]},
                 {"n": 3, "lines": [_row(1, "Avoir terminé le guide « Otomaï 1 »")]}]
        self.assertEqual([(row["step"], layout.text(row)) for row in needs.asked(steps)], [(1, "Un pas"), (2, "Avoir terminé le guide « Krosmoz »")])

    def test_the_level_is_said_once_in_the_header(self) -> None:
        steps = [{"n": 1, "lines": [_row(1, "Niveau conseillé : 60"), _row(2, "Niveau 30 pour commencer, niveau 60 pour terminer"),
                                    _row(3, "Niveau 80 nécessaire pour l'étape 39"), _row(4, "Sortir")]}]
        top = {"advised": 70, "told": []}
        needs.levels(steps, top)
        self.assertEqual((top["advised"], [layout.text(row) for row in top["told"]]), (60, ["Niveau 30 pour commencer, niveau 60 pour terminer"]))
        self.assertEqual([row["id"] for row in steps[0]["lines"]], ["a3", "a4"])

    def test_a_step_that_only_tells_the_level_keeps_it(self) -> None:
        steps = [{"n": 1, "lines": [_row(1, "Niveau conseillé : 60")]}]
        needs.levels(steps, {"advised": 60, "told": []})
        self.assertEqual(len(steps[0]["lines"]), 1)

    def test_every_object_to_bring_has_a_quantity(self) -> None:
        unknown = [(number, row["id"]) for number, guide in self.guides.items() for row in guide["header"]["preparation"]["items"] if not row["quantity"]]
        self.assertEqual(unknown, [])
        bars = {row["id"]: row["quantity"] for row in self.guides[2230]["header"]["preparation"]["items"] if row["id"] in header.AT_LEAST}
        self.assertEqual(bars, header.AT_LEAST)  # the quest asks for 8 jokes of each of the 6 flavours

    def test_an_object_worn_or_earned_is_asked_once(self) -> None:
        self.assertEqual(header.WORN, 23)
        self.assertTrue(header.ONE)
        self.assertFalse({row["id"] for guide in self.guides.values() for row in guide["header"]["preparation"]["items"]} & set(header.FOUND_THERE))

    # -- phrases said the way a player says them -------------------------------------
    def test_the_colour_and_the_size_agree_with_the_object(self) -> None:
        for noun, look, said in (("la porte", "red", "la porte rouge"), ("la porte", "small", "la petite porte"), ("le livre", "open", "le livre ouvert"),
                                 ("la porte", "open", "la porte ouverte"), ("les planches", "open", "les planches ouvertes"), ("les débris", "grey", "les débris gris")):
            self.assertEqual(looked(noun, [look]), said)

    def test_a_set_phrase_reads_like_a_gesture(self) -> None:
        for before, after in (
            ("Passer par l'échelle", "Prendre l'échelle"), ("Passer par le bateau", "Prendre le bateau"), ("Retour arrière", "Revenir en arrière"),
            ("Puis encore : passer par le passage à gauche", "Prendre encore le passage à gauche"), ("Puis encore : aller 1 map à gauche", "Aller encore 1 map à gauche"),
            ("Le donjon (l'étape 50)", "Le donjon (étape 50)"), ("En passant sur la map", "La quête avance en entrant sur la carte"),
        ):
            row = _row(1, before)
            arriving.word(row)
            self.assertEqual(layout.text(row), after)

    def test_a_condition_is_not_called_a_piece_of_advice(self) -> None:
        for before, after in (("Conseil : vérifier que tout y est", "Vérifier que tout y est"), ("Conseil : prévoir 3 clefs", "Prévoir 3 clefs"),
                              ("Conseil : en cas d'échec, recommencer", "En cas d'échec, recommencer"), ("Conseil : rester loin", "Conseil : rester loin")):
            row = _row(1, before)
            arriving.tip(row)
            self.assertEqual(layout.text(row), after)
        row = {"id": "a1", "t": [["Conseil : avoir terminé la quête "], ["Star ski et Dutch", "quest", 1], [", lui parler à nouveau"]]}
        arriving.tip(row)
        self.assertEqual(layout.text(row), "Il faut avoir terminé la quête Star ski et Dutch pour lui parler")

    def test_a_gesture_and_its_purpose_make_one_line(self) -> None:
        self.assertEqual(_read(_row(1, "Cliquer sur la porte"), _row(1, "Entrer")), ["Cliquer sur la porte pour entrer"])
        self.assertEqual(_read(_row(1, "Entrer"), _row(1, "Passer par la grille à droite")), ["Entrer par la grille à droite"])

    def test_one_goes_out_of_the_inn_only_after_its_zaap(self) -> None:
        self.assertTrue(arrivals.is_inn({"do": "zaap"}, {"do": "exit", "name": 848546}))
        self.assertFalse(arrivals.is_inn({"do": "enter"}, {"do": "exit", "name": 848546}))
        self.assertFalse(arrivals.is_inn({"do": "zaap"}, {"do": "exit", "name": 1}))

    def test_a_guide_the_source_does_not_link_is_refused(self) -> None:
        page = '<guide data-id="2278">a</guide><guide data-id="2279">b</guide>'
        step = {"lines": [_row(1, f"Terminer le guide « {catalog.title(2278)} »")]}
        self.assertEqual(unlinked(page, step), [])
        step["lines"].append(_row(2, f"Terminer le guide « {catalog.title(2212)} »"))
        self.assertEqual(len(unlinked(page, step)), 1)

    # -- steps and sentences written by hand ------------------------------------------
    def test_a_step_written_by_hand_is_written_from_the_source_of_today(self) -> None:
        sources = {}
        for name, entry in rewrites.table().items():
            guide, step = map(int, name.split("."))
            if guide not in sources:
                sources[guide] = _json(GUIDES / f"ganymede_extracted/{guide}.json")["steps"]
            source = sources[guide][step - 1]
            self.assertEqual(entry["of"], rewrites.fingerprint(source), name)
            numbers = {action["n"] for action in source["actions"]}
            self.assertLessEqual({int(line.split("|")[0]) for line in entry["lines"]} | set(entry.get("told", ())), numbers, name)
            self.assertFalse(re.search(r"dofuspourlesnoobs|ganym|https?:", " ".join(entry["lines"]), re.I), name)

    def test_no_sentence_written_by_hand_is_in_english(self) -> None:
        english = re.compile(r"\b(the|with|you|your|then|from|click|talk|this|fight)\b", re.I)
        for key, said in hand.table().items():
            self.assertFalse(len(english.findall(said)) > 1, (key, said))


if __name__ == "__main__":
    unittest.main()

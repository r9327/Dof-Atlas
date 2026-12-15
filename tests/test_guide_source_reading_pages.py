"""No split paragraphs, invented steps or lost source content on resize."""
import copy
import unittest

from app.modules.encyclopedia.services.guide_source_reading_pages import (
    authored_reading_blocks,
    generated_route_review_cards,
    native_action_review_cards,
    paginate_authored_blocks,
    review_candidate_reading_blocks,
    source_dungeon_target,
    source_page_for_index,
)


def _card(blocks, *, prereq=(), prep=(), inline=()):
    return {
        "manual_runtime_metadata": {"source_step": {
            "actions": [{"rich_blocks": blocks}],
        }},
        "manual_prerequisite_block_indexes": list(prereq),
        "manual_preparation_block_indexes": list(prep),
        "manual_prerequisite_inline_leads": list(inline),
    }


def _p(text, role="plain"):
    return {"type": "paragraph", "runs": [{"role": role, "text": text}]}


class OriginalReadingPagesTests(unittest.TestCase):
    def test_original_64_fiches_are_one_continuous_document_without_fake_steps(self):
        cards = [_card([_p(f"Instruction originale {i}, parlez au personnage."),
                         _p(f"Suite de la phrase {i}, dans le bon ordre.")])
                 for i in range(64)]
        saved = copy.deepcopy(cards)
        authored = authored_reading_blocks(cards)
        self.assertEqual(len(authored), 128)
        pages = paginate_authored_blocks(authored, chars_per_line=80)
        self.assertLess(len(pages), len(cards))
        self.assertGreater(len(pages), 1)
        self.assertEqual([b["block"] for pg in pages for b in pg],
                         [b["block"] for b in authored])
        self.assertEqual(cards, saved)
        self.assertTrue(all(0 <= source_page_for_index(pages, n) < len(pages)
                            for n in range(64)))

    def test_source_sections_are_not_duplicated_or_reordered(self):
        original = [
            _p("Niveau 60 obligatoire."),
            _p("Prévoyez des objets."),
            _p("Parlez au PNJ, puis revenez."),
            {"type": "checklist", "items": [
                {"text": "Quête A", "runs": [{"text": "Quête A", "role": "quest"}]},
                {"text": "Quête B", "runs": [{"text": "Quête B", "role": "quest"}]},
            ]},
            {"type": "image", "alt": "Plan source", "mime": "image/png",
             "data_base64": "original-immutable"},
        ]
        cards = [_card(original, prereq=[0], prep=[1])]
        rows = authored_reading_blocks(cards)
        self.assertEqual([e["block"]["type"] for e in rows],
                         ["paragraph", "checklist_item", "checklist_item", "image"])
        self.assertEqual(rows[1]["block"]["item"]["text"], "Quête A")
        self.assertEqual(rows[2]["block"]["item"]["text"], "Quête B")
        self.assertEqual(len(original), 5)

    def test_route_preserves_directions_and_zaap_prose(self):
        image = {"type": "image", "alt": "Zaap", "data_base64": "original"}
        illustration = {**image, "alt": "Passage des trous"}
        coordinate = _p("Allez en [24,-3]")
        compact = _p("[24,-3]", "position")
        directions = {"type": "checklist", "items": [
            {"text": "Entrez dans le passage souterrain."},
            {"text": "Faites 1 carte à droite."},
            {"text": "Actionnez le levier."},
        ]}
        warning = _p("Zaap interdit dans cette zone : prenez le bateau.")
        avoid = _p("Évitez [1,2].")
        move = _p("Faites 1 carte à droite.")
        invalid = _p("Allez en [2147483648,0]")
        cards = [
            _card([coordinate, directions, illustration]),
            _card([image, warning, avoid, move, invalid]),
        ]
        original = copy.deepcopy(cards)

        self.assertEqual(
            [entry["block"] for entry in authored_reading_blocks(cards)],
            [compact, *({"type": "checklist_item", "item": item}
                        for item in directions["items"]),
             illustration, warning, avoid, move, invalid],
        )
        self.assertEqual(cards, original)

    def test_hidden_source_heading_keeps_its_position_without_duplicate(self):
        no_position = _card([_p("Parlez au PNJ.")])
        different_position = _card([_p("Revenez ensuite en [1,2].")])
        existing_position = _card([{"type": "checklist", "items": [
            {"text": "Parlez au PNJ en [24, -3]."},
        ]}])
        invalid_position = _card([_p("Poursuivez.")])
        cards = [no_position, different_position, existing_position, invalid_position]
        for card, coordinates in zip(cards, ([24, -3], [24, -3], [24, -3], [2147483648, 0])):
            card["manual_runtime_metadata"]["source_step"]["coordinates"] = coordinates
        original = copy.deepcopy(cards)

        rows = authored_reading_blocks(cards)
        self.assertEqual([row["source_index"] for row in rows], [0, 0, 1, 1, 2, 3])
        self.assertEqual([row["source_block_index"] for row in rows], [None, 0, None, 0, 0, 0])
        self.assertEqual(rows[0]["block"], _p("[24,-3]", "position"))
        self.assertEqual(rows[2]["block"], _p("[24,-3]", "position"))
        self.assertEqual(cards, original)

    def test_dungeon_controls_require_an_affirmative_instruction(self):
        dungeon = {"role": "dungeon", "text": "Donjon fictif", "entity_id": 42}
        self.assertEqual(source_dungeon_target([{"text": "Effectuez le donjon "}, dungeon]), 42)
        guard = [{"text": "Parlez au "}, {"text": "Gardien fictif", "role": "npc"}]
        self.assertEqual(source_dungeon_target([
            *guard, {"text": " pour effectuer le donjon "}, dungeon,
        ]), 42)
        self.assertIsNone(source_dungeon_target([
            *guard, {"text": " pour éviter de faire le donjon "}, dungeon,
        ]))
        self.assertIsNone(source_dungeon_target([
            {"text": "Il n’est pas nécessaire de faire le donjon "}, dungeon,
        ]))

    def test_inline_requirement_only_moves_its_proven_prefix(self):
        cards = [_card([_p("Prévoyez l'aide de 3 personnages, placez-les ici.")],
                       inline=[{"block_index": 0,
                                "prefix": "Prévoyez l'aide de 3 personnages, "}])]
        original = copy.deepcopy(cards)
        rows = authored_reading_blocks(cards)
        self.assertEqual(rows[0]["block"]["runs"][0]["text"], "placez-les ici.")
        self.assertEqual(cards, original)

    def test_wide_and_narrow_keep_complete_source_sentences(self):
        huge = "Texte original " * 40 + "fin."
        cards = [_card([_p(huge), _p("Deuxième phrase intacte."),
                        _p("Troisième phrase intacte.")])]
        blocks = authored_reading_blocks(cards)
        for width in (35, 68, 120):
            pages = paginate_authored_blocks(blocks, chars_per_line=width)
            self.assertEqual([x for p in pages for x in p], list(blocks))
            self.assertEqual(pages[0][0]["block"]["runs"][0]["text"], huge)
        self.assertGreaterEqual(
            len(paginate_authored_blocks(blocks, chars_per_line=35)),
            len(paginate_authored_blocks(blocks, chars_per_line=120)),
        )

    def test_review_pilot_groups_actions_without_losing_source_ids(self):
        cards = [
            {
                "manual_review_only": True, "source_step_id": f"pilot_{i}",
                "manual_sections": {"now": [
                    {"text": f"Instruction originale {i}.{k}", "position": f"[{i},-{k}]"}
                    for k in range(3)
                ] if i else []},
                "a_preparer": [{"name": "Clef", "quantity": 2}] if i == 0 else [],
            }
            for i in range(26)
        ]
        original = copy.deepcopy(cards)
        blocks = review_candidate_reading_blocks(cards)
        pages = paginate_authored_blocks(blocks, chars_per_line=65)
        self.assertGreater(len(pages), 1)
        self.assertLess(len(pages), len(cards))
        self.assertEqual(len(blocks), 25 * 3)
        self.assertEqual([row for page in pages for row in page], list(blocks))
        self.assertEqual(cards, original)
        self.assertEqual(source_page_for_index(pages, 0), 0)
        self.assertEqual(blocks[0]["source_index"], 1)
        self.assertEqual(blocks[0]["block"]["runs"][0]["href"], "travel-copy:1,0")
        self.assertTrue(all(
            "Étape" not in "".join(run["text"] for run in row["block"]["runs"])
            for row in blocks
        ))

    def test_generated_profiles_replace_only_proven_blocks_and_keep_reference(self):
        for profile in ("succes", "dofus"):
            plan = self._generated_fixture(profile)
            original = copy.deepcopy(plan)
            cards = generated_route_review_cards(plan)
            blocks = review_candidate_reading_blocks(cards)
            text = "\n".join("".join(run["text"] for run in entry["block"]["runs"])
                             for entry in blocks)
            sequence = plan["blocs_actions_ordonnes"][0]["actions"]["taches_retenues"]
            self.assertEqual([identity for entry in blocks
                              for identity in entry.get("native_action_ids", ())], sequence)
            self.assertIn("niveau minimum 10", text)
            self.assertTrue(any(run["role"] == "warning" and "niveau minimum 10" in run["text"]
                                for entry in blocks for run in entry["block"]["runs"]))
            self.assertIn("Abonnement requis", text)
            self.assertIn("parcours de référence", text)
            self.assertIn("Prendre A", text)
            self.assertLess(text.index("Prendre A"), text.index("Prendre B"))
            self.assertIn("Combat partagé", text)
            self.assertNotIn("Original 101", text)
            self.assertNotIn("Original 102", text)
            self.assertLess(text.index("Original 100"), text.index("Prendre A"))
            self.assertLess(text.index("Combat partagé"), text.index("Original 103"))
            self.assertLess(text.index("Succès de donjon"), text.index("Original 103"))
            self.assertTrue(all(card["manual_review_only"] and not card["manual_quest_ids"]
                                for card in cards))
            self.assertEqual([run["href"] for entry in blocks for run in entry["block"]["runs"]
                              if "href" in run], ["travel-copy:0,0", "travel-copy:2,0"])
            for width in (24, 80, 120):
                pages = paginate_authored_blocks(blocks, chars_per_line=width)
                self.assertEqual(tuple(entry for page in pages for entry in page), blocks)
            fallback = review_candidate_reading_blocks(generated_route_review_cards(plan, reference=True))
            self.assertFalse(any("native_action_ids" in entry for entry in fallback))
            self.assertEqual([run["text"] for entry in fallback for run in entry["block"]["runs"]
                              if run["text"].startswith("Original ")],
                             [f"Original {qid}" for qid in range(100, 104)])
            self.assertEqual(plan, original)

    @staticmethod
    def _generated_fixture(profile="succes", quest_offset=0):
        ids = [f"{101 + quest_offset}:prise", f"{102 + quest_offset}:prise",
               f"{101 + quest_offset}:objectif:301", f"{102 + quest_offset}:objectif:302"]
        texts = ("Prendre A", "Prendre B", "Combat partagé A", "Combat partagé B")
        rows = [{"quete": qid, "nom": f"Quête {qid}", "actions_locales": [f"Original {qid}"]}
                for qid in range(100 + quest_offset, 104 + quest_offset)]
        rows[-1]["succes_donjons"] = [{"avant": 0, "nom": "Défi", "note": "Condition du défi"}]
        actions = {
            "gain_retenu": True, "taches_retenues": ids,
            "taches_avant": [ids[0], ids[2], ids[1], ids[3]],
            "taches_calculees": list(ids),
            "haltes_calculees": [{"carte": 1, "actions": ids[:2]},
                                 {"carte": 2, "actions": ids[2:]}],
            "combats_mutualisables": [{
                "actions": ids[2:], "quantité": 2, "carte": 2, "monstre": 60,
                "quêtes": [101 + quest_offset, 102 + quest_offset],
                "validation_en_jeu_requise": True,
            }],
            "actions_detail": {
                ident: {"carte": 1 if i < 2 else 2, "position": [0 if i < 2 else 2, 0],
                        "phase": "prise" if i < 2 else "objectif", "texte": texts[i],
                        **({"type": 6, "monstre": 60, "quantite": i - 1} if i >= 2 else {})}
                for i, ident in enumerate(ids)
            },
            "raccord_sortie": {"carte": 2, "position": [2, 0], "nécessaire": False},
        }
        return {
            "profil": profile, "non_certifie": True, "etapes": rows,
            "blocs_actions_ordonnes": [{
                "premiere_fiche": 2, "derniere_fiche": 3,
                "quêtes": [101 + quest_offset, 102 + quest_offset],
                "niveau_minimum_du_scénario": 10, "abonnement_requis": True,
                "actions": actions,
                "lecture": list(native_action_review_cards(actions)),
            }],
        }

    def test_shared_combat_review_checks_native_facts_and_preserves_context(self):
        for profile in ("succes", "dofus"):
            plan = self._generated_fixture(profile)
            block = plan["blocs_actions_ordonnes"][0]
            actions = block["actions"]
            group = actions["combats_mutualisables"][0]
            first, second = group["actions"]
            actions["actions_detail"][first]["contexte_source"] = ["Contexte A"]
            actions["actions_detail"][second]["contexte_source"] = ["Contexte B"]
            block["lecture"] = list(native_action_review_cards(actions))
            before = copy.deepcopy(plan)
            rows = block["lecture"][1]["manual_sections"]["now"]
            self.assertEqual([row["text"] for row in rows[:2]],
                             ["Contexte · Contexte A", "Contexte · Contexte B"])
            self.assertNotIn("native_action_ids", rows[0])
            self.assertNotIn("native_action_ids", rows[1])
            self.assertEqual(rows[2]["native_action_ids"], [first, second])
            self.assertIn("au moins 2", rows[2]["text"])
            self.assertIn("Contexte B", str(generated_route_review_cards(plan)))
            self.assertEqual(plan, before)
            fallback = generated_route_review_cards(plan, reference=True)
            for field, value in (("quantité", 1), ("quantité", True), ("monstre", 61),
                                 ("carte", 3), ("quêtes", [102, 101]),
                                 ("validation_en_jeu_requise", False)):
                with self.subTest(profile=profile, field=field, value=value):
                    broken = copy.deepcopy(plan)
                    saved = broken["blocs_actions_ordonnes"][0]
                    saved["actions"]["combats_mutualisables"][0][field] = value
                    with self.assertRaises(ValueError):
                        native_action_review_cards(saved["actions"])
                    with self.assertRaises(ValueError):
                        generated_route_review_cards(broken)
                    self.assertEqual(generated_route_review_cards(broken, reference=True), fallback)
            for field, value in (("type", 2), ("phase", "rendu"), ("monstre", 61),
                                 ("quantite", 0), ("quantite", True)):
                with self.subTest(profile=profile, field=field, value=value):
                    broken = copy.deepcopy(actions)
                    broken["actions_detail"][second][field] = value
                    with self.assertRaises(ValueError):
                        native_action_review_cards(broken)

    def test_generated_review_requires_exact_archived_reading(self):
        plan = self._generated_fixture()
        block = plan["blocs_actions_ordonnes"][0]
        actions = block["actions"]
        actions["stock_à_préparer"] = True
        actions["inventaire"] = {"stock_initial": {"50": 6}}
        actions["actions_detail"]["101:prise"].update(
            objet=50, nom_objet="Ressource",
            contexte_source=["Contexte témoin"], préalables_affichables=["Prérequis témoin"],
        )
        actions["raccord_sortie"] = {"carte": 3, "position": [3, 0], "nécessaire": True}
        block["lecture"] = list(native_action_review_cards(actions))
        before = copy.deepcopy(plan)
        rendered = str(generated_route_review_cards(plan))
        for expected in ("6 × Ressource", "Contexte témoin", "Prérequis témoin",
                         "Raccord au parcours de référence", "[3, 0]"):
            self.assertIn(expected, rendered)
        reference = generated_route_review_cards(plan, reference=True)
        for corruption in ("action_text", "missing_stock", "stock_amount", "missing_context",
                           "missing_prerequisite", "missing_exit", "extra_action",
                           "wrong_combat", "invalid_evidence"):
            broken = copy.deepcopy(plan)
            saved = broken["blocs_actions_ordonnes"][0]
            reading = saved["lecture"]
            halt_rows = reading[1]["manual_sections"]["now"]
            if corruption == "action_text":
                halt_rows[2]["text"] = "Autre action"
            elif corruption == "missing_stock":
                reading.pop(0)
            elif corruption == "stock_amount":
                reading[0]["manual_sections"]["now"][1]["text"] = "1 × Ressource"
            elif corruption == "missing_context":
                halt_rows.pop(0)
            elif corruption == "missing_prerequisite":
                halt_rows.pop(1)
            elif corruption == "missing_exit":
                reading.pop()
            elif corruption == "extra_action":
                halt_rows.append({"kind": "action", "text": "Action ajoutée"})
            elif corruption == "wrong_combat":
                reading[2]["manual_sections"]["now"][0]["text"] = "Autre combat"
            else:
                saved["actions"]["raccord_sortie"] = {}
            snapshot = copy.deepcopy(broken)
            with self.subTest(corruption=corruption):
                with self.assertRaises(ValueError):
                    generated_route_review_cards(broken)
                self.assertEqual(generated_route_review_cards(broken, reference=True), reference)
                self.assertEqual(generated_route_review_cards(
                    broken, reference_block_starts=(101,)), reference)
                self.assertEqual(broken, snapshot)
        self.assertEqual(plan, before)

    def test_generated_review_rejects_bad_evidence_without_silent_fallback(self):
        for corruption in ("bounds", "anchor", "missing", "reordered", "foreign", "map",
                           "halt", "group", "pickup_group", "certified"):
            plan = self._generated_fixture()
            block = plan["blocs_actions_ordonnes"][0]
            line = block["lecture"][1]["manual_sections"]["now"][0]
            if corruption == "bounds":
                block["derniere_fiche"] = 4
            elif corruption == "anchor":
                plan["etapes"][1]["succes_donjons"] = [{"avant": 0, "nom": "Défi", "note": "Condition"}]
            elif corruption == "missing":
                line["native_action_ids"].pop()
            elif corruption == "reordered":
                line["native_action_ids"].reverse()
            elif corruption == "foreign":
                line["native_action_ids"][0] = "999:prise"
            elif corruption == "map":
                block["actions"]["actions_detail"]["102:objectif:302"]["carte"] = 3
            elif corruption == "halt":
                block["actions"]["haltes_calculees"][1]["carte"] = 3
            elif corruption == "group":
                block["actions"]["combats_mutualisables"] = []
            elif corruption == "pickup_group":
                rows = block["lecture"][0]["manual_sections"]["now"]
                rows[0]["native_action_ids"].extend(rows.pop()["native_action_ids"])
            else:
                plan["non_certifie"] = False
            before = copy.deepcopy(plan)
            with self.subTest(corruption=corruption), self.assertRaises(ValueError):
                generated_route_review_cards(plan)
            self.assertEqual(plan, before)
            if corruption != "certified":
                self.assertEqual(len(generated_route_review_cards(plan, reference=True)), 4)

    def test_optimized_review_requires_explicit_block_inventory(self):
        for profile in ("succes", "dofus"):
            plan = self._generated_fixture(profile)
            reference = generated_route_review_cards(plan, reference=True)
            plan.pop("blocs_actions_ordonnes")
            with self.subTest(profile=profile), self.assertRaisesRegex(ValueError, "inventory"):
                generated_route_review_cards(plan)
            self.assertEqual(generated_route_review_cards(plan, reference=True), reference)
            for invalid in (None, {}, "", False):
                plan["blocs_actions_ordonnes"] = invalid
                with self.subTest(profile=profile, invalid=invalid), self.assertRaises(ValueError):
                    generated_route_review_cards(plan)
            plan["blocs_actions_ordonnes"] = []
            self.assertEqual(generated_route_review_cards(plan), reference)

    def test_generated_review_rechecks_original_inventory_and_native_chain_order(self):
        for corruption in ("missing_original", "deleted_action", "chain_order",
                           "calculated_order", "fake_position", "unknown_row_kind"):
            plan = self._generated_fixture()
            block = plan["blocs_actions_ordonnes"][0]
            actions = block["actions"]
            rows = block["lecture"][0]["manual_sections"]["now"]
            if corruption == "missing_original":
                del actions["taches_avant"]
            elif corruption == "deleted_action":
                removed = actions["taches_retenues"].pop(0)
                actions["taches_calculees"].pop(0)
                del actions["actions_detail"][removed]
                actions["haltes_calculees"][0]["actions"].pop(0)
                rows.pop(0)
            elif corruption == "chain_order":
                original = actions["taches_avant"]
                original[0], original[1] = original[1], original[0]
            elif corruption == "calculated_order":
                actions["taches_calculees"].reverse()
            elif corruption == "fake_position":
                rows[0]["position"] = "[99,99]"
            else:
                rows.insert(0, {"kind": "unknown", "text": "Instruction non reconnue"})
            before = copy.deepcopy(plan)
            with self.subTest(corruption=corruption), self.assertRaises(ValueError):
                generated_route_review_cards(plan)
            self.assertEqual(len(generated_route_review_cards(plan, reference=True)), 4)
            self.assertEqual(plan, before)

    def test_generated_review_can_explicitly_fallback_one_block_without_losing_others(self):
        for profile in ("succes", "dofus"):
            plan = self._generated_fixture(profile)
            second = self._generated_fixture(profile, quest_offset=100)
            block = second["blocs_actions_ordonnes"][0]
            block["premiere_fiche"] += len(plan["etapes"])
            block["derniere_fiche"] += len(plan["etapes"])
            plan["etapes"].extend(second["etapes"])
            plan["blocs_actions_ordonnes"].append(block)
            before = copy.deepcopy(plan)
            cards = generated_route_review_cards(plan, reference_block_starts=(101,))
            entries = review_candidate_reading_blocks(cards)
            self.assertEqual([ident for entry in entries for ident in entry.get("native_action_ids", ())],
                             block["actions"]["taches_retenues"])
            rendered = [run["text"] for entry in entries for run in entry["block"]["runs"]]
            self.assertIn("Original 101", rendered)
            self.assertIn("Original 102", rendered)
            self.assertNotIn("Original 201", rendered)
            self.assertNotIn("Original 202", rendered)
            self.assertTrue(all(card["manual_review_only"] and not card["manual_quest_ids"] for card in cards))
            self.assertEqual(generated_route_review_cards(plan, reference_block_starts=(101, 201)),
                             generated_route_review_cards(plan, reference=True))
            for invalid in ((102,), (101, 101), ("101",), (True,), "101", None):
                with self.subTest(profile=profile, invalid=invalid), self.assertRaises(ValueError):
                    generated_route_review_cards(plan, reference_block_starts=invalid)
            with self.assertRaises(ValueError):
                generated_route_review_cards(plan, reference=True, reference_block_starts=(101,))
            self.assertEqual(plan, before)
            plan["blocs_actions_ordonnes"][0]["actions"] = None
            self.assertEqual(generated_route_review_cards(plan, reference_block_starts=(101,)), cards)
            with self.assertRaises(ValueError):
                generated_route_review_cards(plan)
            plan["blocs_actions_ordonnes"][1]["actions"] = None
            with self.assertRaises(ValueError):
                generated_route_review_cards(plan, reference_block_starts=(101,))

    def test_generated_optimized_review_requires_readable_original_fallback(self):
        for field, invalid in (("nom", ""), ("actions_locales", []),
                               ("prealables_affichables", "not a list"),
                               ("succes_donjons", False)):
            plan = self._generated_fixture()
            plan["etapes"][1][field] = invalid
            before = copy.deepcopy(plan)
            for options in ({}, {"reference": True}, {"reference_block_starts": (101,)}):
                with self.subTest(field=field, options=options), self.assertRaises(ValueError):
                    generated_route_review_cards(plan, **options)
            self.assertEqual(plan, before)

    def test_native_review_ids_survive_reflow_and_reject_invalid_rows(self):
        cards = generated_route_review_cards(self._generated_fixture())
        blocks = review_candidate_reading_blocks(cards)
        self.assertTrue(any("native_action_ids" in entry for entry in blocks))
        for bad in ([], ["0:prise"], ["101:objectif:0"], ["101:prise", "101:prise"], "101:prise"):
            card = {"manual_review_only": True, "source_step_id": "bad",
                    "manual_sections": {"now": [{"kind": "action", "text": "Action",
                                                 "native_action_ids": bad}]}}
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                review_candidate_reading_blocks([card])

    def test_last_page_is_balanced_instead_of_one_line(self):
        blocks = tuple({
            "source_index": i,
            "block": _p(f"Consigne originale {i}."),
        } for i in range(181))
        pages = paginate_authored_blocks(blocks, chars_per_line=80)
        self.assertEqual(len(pages), 10)
        self.assertTrue(all(16 <= len(page) <= 20 for page in pages))
        self.assertEqual([entry for page in pages for entry in page], list(blocks))
        self.assertGreater(len(pages[-1]), 1)

    def test_adjacent_long_blocks_never_overfill_the_estimated_page_budget(self):
        blocks = authored_reading_blocks([_card([
            _p("a" * 288), _p("b" * 288), _p("c" * 288),
            _p("d" * 720), _p("Dernière phrase."), _p("Encore une phrase."),
        ])])
        pages = paginate_authored_blocks(blocks, chars_per_line=24)
        self.assertEqual([entry for page in pages for entry in page], list(blocks))
        self.assertEqual(len(pages), 5)
        self.assertEqual([len(page) for page in pages], [1, 1, 1, 1, 2])
        self.assertEqual(pages[3][0]["block"]["runs"][0]["text"], "d" * 720)

    def test_prerequisite_only_source_card_maps_to_next_readable_page(self):
        blocks = authored_reading_blocks([
            _card([_p("Prérequis")], prereq=[0]),
            _card([_p("Lire le trajet")]),
        ])
        pages = paginate_authored_blocks(blocks, chars_per_line=80)
        self.assertEqual(source_page_for_index(pages, 0), 0)
        self.assertEqual(source_page_for_index(pages, 1), 0)


if __name__ == "__main__":
    unittest.main()

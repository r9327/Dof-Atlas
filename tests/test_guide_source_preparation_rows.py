"""Source material titles/Quest links are not items; source bytes remain intact."""
import copy
import unittest

from app.modules.encyclopedia.services.guide_source_preparation_rows import (
    authored_material_rows,
)


class SourceMaterialDisplayTests(unittest.TestCase):
    def test_linked_quest_title_is_context_not_object(self):
        blocks = [
            {"type": "paragraph", "runs": [{"text": "Prévoyez les ressources suivantes :",
                                            "role": "plain"}]},
            {"type": "paragraph", "runs": [{"text": "Art gastronomique:", "role": "plain"}]},
            {"type": "paragraph", "runs": [
                {"text": "1 ", "role": "plain"},
                {"text": "Cawotte", "role": "item", "href": "https://example.org/items/1"},
                {"text": " (droppable plus tard)", "role": "plain"},
            ]},
            {"type": "paragraph", "runs": [
                {"text": "L'œuf ou la cawotte ?", "role": "quest",
                 "href": "https://example.org/quests/1"}
            ]},
            {"type": "paragraph", "runs": [
                {"text": "1 ", "role": "plain"},
                {"text": "Couronne du Wa Wabbit", "role": "equipment",
                 "href": "https://example.org/equip/2"},
                {"text": " (HDV ou craft plus tard)", "role": "plain"},
            ]},
        ]
        card = {"manual_preparation_block_indexes": list(range(len(blocks))),
                "manual_runtime_metadata": {"source_step": {
                    "actions": [{"rich_blocks": blocks}]
                }}}
        before = copy.deepcopy(card)
        rows = authored_material_rows([card])
        self.assertEqual([r["kind"] for r in rows],
                         ["context", "context", "item", "context", "equipment"])
        self.assertEqual(
            [(r["name"], r["quantity"]) for r in rows if r["kind"] != "context"],
            [("Cawotte", 1), ("Couronne du Wa Wabbit", 1)],
        )
        self.assertEqual(rows[3]["runs"][0]["role"], "quest")
        self.assertEqual(rows[2]["runs"][-1]["text"], " (droppable plus tard)")
        self.assertEqual(card, before)

    def test_untyped_or_ambiguous_rows_never_become_fabricated_inventory(self):
        blocks = [
            {"type": "checklist", "items": [
                {"id": "a", "text": "10 Cawottes", "checked": False,
                 "runs": [{"text": "10 Cawottes", "role": "plain"}]},
                {"id": "b", "text": "1 équipement X et Y", "checked": False,
                 "runs": [
                    {"text": "1 ", "role": "plain"},
                    {"text": "X", "role": "equipment"},
                    {"text": " et ", "role": "plain"},
                    {"text": "Y", "role": "equipment"},
                ]},
            ]}
        ]
        card = {"manual_preparation_block_indexes": [0],
                "manual_runtime_metadata": {"source_step": {
                    "actions": [{"rich_blocks": blocks}]
                }}}
        rows = authored_material_rows([card])
        self.assertEqual([r["kind"] for r in rows], ["context", "context"])
        self.assertTrue(all("quantity" not in r for r in rows))


    def test_global_rows_merge_same_verified_item_id_without_quest_titles(self):
        blocks = [
            {"type": "paragraph", "runs": [
                {"text": "Quest A", "role": "quest"},
            ]},
            {"type": "paragraph", "runs": [
                {"text": "3 ", "role": "plain"},
                {"text": "Cawotte", "role": "item", "entity_id": 44},
            ]},
            {"type": "paragraph", "runs": [
                {"text": "Quest B", "role": "quest"},
            ]},
            {"type": "paragraph", "runs": [
                {"text": "5 ", "role": "plain"},
                {"text": "Cawotte", "role": "item", "entity_id": 44},
            ]},
            {"type": "paragraph", "runs": [
                {"text": "2 ", "role": "plain"},
                {"text": "Une autre Cawotte", "role": "item", "entity_id": 88},
            ]},
        ]
        card = {"manual_preparation_block_indexes": list(range(len(blocks))),
                "manual_runtime_metadata": {
                    "source_step": {"actions": [{"rich_blocks": blocks}]}
                }}
        before = copy.deepcopy(card)
        from app.modules.encyclopedia.services.guide_source_preparation_rows import (
            global_source_material_rows,
        )
        entries = global_source_material_rows([card])
        self.assertEqual(len(entries), 2)
        self.assertEqual([(r["item_id"], r["quantity"]) for r in entries],
                         [(44, 8), (88, 2)])
        self.assertEqual(card, before)
        self.assertTrue(all("Quest" not in r["name"] for r in entries))

    def test_unknown_amount_never_becomes_complete_count(self):
        blocks = [
            {"type": "paragraph", "runs": [
                {"text": "Cawotte", "role": "item", "entity_id": 44},
            ]},
            {"type": "paragraph", "runs": [
                {"text": "2 ", "role": "plain"},
                {"text": "Cawotte", "role": "item", "entity_id": 44},
            ]},
        ]
        card = {"manual_preparation_block_indexes": [0, 1],
                "manual_runtime_metadata": {
                    "source_step": {"actions": [{"rich_blocks": blocks}]}
                }}
        from app.modules.encyclopedia.services.guide_source_preparation_rows import (
            global_source_material_rows,
        )
        row = global_source_material_rows([card])[0]
        self.assertEqual(row["item_id"], 44)
        self.assertIsNone(row["quantity"])


    def test_mixed_entity_roles_are_not_countable_items(self):
        for role in ("monster", "boss", "npc", "quest", "position"):
            with self.subTest(role=role):
                card = {
                    "manual_preparation_block_indexes": [0],
                    "manual_runtime_metadata": {"source_step": {
                        "actions": [{"rich_blocks": [{
                            "type": "paragraph", "runs": [
                                {"text": "2 ", "role": "plain"},
                                {"text": "Objet", "role": "item", "entity_id": 44},
                                {"text": " et ", "role": "plain"},
                                {"text": "Autre", "role": role, "entity_id": 44},
                            ],
                        }]}],
                    }},
                }
                self.assertEqual(authored_material_rows([card])[0]["kind"], "context")

    def test_alternative_and_qualified_prefixes_do_not_invent_quantity(self):
        for prefix, expected in (
            ("3 ou 5 ", None), ("2 à 4 ", None), ("1 pour chaque ", None),
            ("3 ", 3), ("3 × ", 3), ("0 ", None),
            ("Prévoyez 3 ", 3), ("Prepare 3 × ", 3),
            ("Prévoyez 3 ou 5 ", None),
        ):
            with self.subTest(prefix=prefix):
                card = {
                    "manual_preparation_block_indexes": [0],
                    "manual_runtime_metadata": {"source_step": {
                        "actions": [{"rich_blocks": [{
                            "type": "paragraph", "runs": [
                                {"text": prefix, "role": "plain"},
                                {"text": "Cawotte", "role": "item", "entity_id": 44},
                            ],
                        }]}],
                    }},
                }
                self.assertEqual(authored_material_rows([card])[0]["quantity"], expected)


    def test_qualified_amounts_remain_unverified(self):
        from app.modules.encyclopedia.services.guide_source_preparation_rows import (
            global_source_material_rows, source_preparation_notes,
        )
        for suffix in (
            " ou 5", " (au minimum)", " pour le groupe", " par groupe",
            " for the party", " selon le nombre de personnages", " si nécessaire",
            " ou un équivalent", " ou une autre ressource", " or an equivalent",
            " or another item", " (réutilisez les mêmes à l'étape suivante)",
            " (reuse the same items from the previous step)",
            " pour tout le groupe", " for the whole party",
            " pour 4 personnages", " pour les 4 joueurs", " pour deux personnages",
            " pour tous les personnages", " à partager entre les personnages",
            " for 4 players", " for all characters", " for two players",
            " (shared between the characters)", " (shared among players)",
            " au total", " en tout", " in total", " altogether",
            " pour l’ensemble des personnages", " pour l'ensemble des joueurs",
            " for the entire party", " for your entire team",
            " si besoin", " le cas échéant", " if necessary", " as needed",
        ):
            with self.subTest(suffix=suffix):
                runs = [{"text": "2 "}, {"text": "Objet", "role": "item", "entity_id": 44},
                        {"text": suffix}]
                card = {"manual_preparation_block_indexes": [0],
                        "manual_runtime_metadata": {"source_step": {
                            "actions": [{"rich_blocks": [{"type": "paragraph", "runs": runs}]}]
                        }}}
                row = global_source_material_rows([card])[0]
                self.assertIsNone(row["quantity"])
                self.assertFalse(row["verified_quantity"])
                self.assertEqual(source_preparation_notes([card]), ((0, runs),))
        # Alternative ways to obtain the same item preserve the exact amount.
        for suffix in (" (droppable plus tard)", " (HDV ou craft)", " (drop or craft)",
                       " par personnage", " per character", " chacun",
                       " en tout cas disponible en HDV"):
            with self.subTest(suffix=suffix):
                runs[-1]["text"] = suffix
                self.assertEqual(global_source_material_rows([card])[0]["quantity"], 2)

    def test_optional_materials_never_become_required_quantities(self):
        from app.modules.encyclopedia.services.guide_source_preparation_rows import (
            global_source_material_rows,
        )
        def block(item_id, suffix, quantity=2):
            entity = {"text": "Objet", "role": "item"}
            if item_id is not None:
                entity["entity_id"] = item_id
            return {"type": "paragraph", "runs": [
                {"text": f"{quantity} ", "role": "plain"},
                entity, {"text": suffix, "role": "plain"},
            ]}
        blocks = [
            block(44, " (facultatif)"),
            block(55, " (if you want)"),
            block(None, " (optional)"),
            block(66, " (optionnel)", 8),
            block(66, "", 3),
            block(77, "", 4),
        ]
        blocks[-1]["runs"][1]["text"] = "Accessoire facultatif"
        card = {"manual_preparation_block_indexes": list(range(len(blocks))),
                "manual_runtime_metadata": {
                    "source_step": {"actions": [{"rich_blocks": blocks}]}
                }}
        rows = global_source_material_rows([card])
        self.assertEqual(
            [(row["item_id"], row["quantity"], row["verified_quantity"], row["optional"])
             for row in rows],
            [(44, None, False, True), (55, None, False, True),
             (66, 3, True, False), (77, 4, True, False), (None, None, False, True)],
        )


    def test_source_notes_keep_context_and_qualified_quantities_verbatim(self):
        from app.modules.encyclopedia.services.guide_source_preparation_rows import (
            global_source_material_rows, source_preparation_notes,
        )
        blocks = [
            {"type": "paragraph", "runs": [{"text": "Ressources à prévoir"}]},
            {"type": "paragraph", "runs": [
                {"text": "2 "}, {"text": "Objet", "role": "item", "entity_id": 44},
            ]},
            {"type": "paragraph", "runs": [
                {"text": "3 "}, {"text": "Objet", "role": "item", "entity_id": 44},
                {"text": " si vous voulez obtenir le bonus"},
            ]},
            {"type": "paragraph", "runs": [{"text": "Attention au choix du joueur."}]},
        ]
        card = {"manual_preparation_block_indexes": list(range(len(blocks))),
                "manual_runtime_metadata": {
                    "source_step": {"actions": [{"rich_blocks": blocks}]}
                }}
        before = copy.deepcopy(card)
        self.assertEqual(source_preparation_notes([card]), tuple(
            (0, blocks[i]["runs"]) for i in (0, 2, 3)
        ))
        self.assertEqual(card, before)

        # If the aggregate cannot supply a total, the exact authored line
        # must remain visible alongside the alternative.
        for suffix in (" ou un équivalent", " au total", " in total", " si besoin"):
            with self.subTest(suffix=suffix):
                blocks[2]["runs"][-1]["text"] = suffix
                row = global_source_material_rows([card])[0]
                self.assertIsNone(row["quantity"])
                self.assertFalse(row["verified_quantity"])
                self.assertEqual(source_preparation_notes([card]), tuple(
                    (0, block["runs"]) for block in blocks
                ))


if __name__ == "__main__":
    unittest.main()

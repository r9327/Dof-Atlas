"""No split paragraphs, invented steps or lost source content on resize."""
import copy
import unittest

from app.modules.encyclopedia.services.guide_generated_route_reading import (
    generated_route_review_cards, native_action_review_cards,
)
from app.modules.encyclopedia.services.guide_source_reading_pages import (
    paginate_authored_blocks,
    review_candidate_reading_blocks,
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


class GeneratedRouteReadingTests(unittest.TestCase):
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


if __name__ == "__main__":
    unittest.main()

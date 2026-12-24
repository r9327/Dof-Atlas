"""Guide runtime decisions that reach the player: current sheet, links, details."""
from __future__ import annotations

import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from app.modules.encyclopedia.providers import achievement_provider
from app.modules.encyclopedia.providers import memory_bound_guide_provider as guides
from app.modules.encyclopedia.services import guide_auto_validation_contract as contracts
from app.modules.encyclopedia.services import guide_prebuilt_rewards as rewards
from app.modules.encyclopedia.services.guide_catalog_manual_runtime_service import (
    GuideCatalogManualRuntimeService,
)
from app.modules.encyclopedia.services.guide_path_profiles import GuidePathResolver, _loose_name
from app.modules.encyclopedia.services.guide_source_media import carry_source_images
from app.modules.encyclopedia.services.guide_ultime_generated_service import GuideUltimeGeneratedService
from app.modules.encyclopedia.services.guide_ultime_manual_runtime_service import (
    GuideUltimeManualRuntimeService,
)
from app.modules.encyclopedia.services.guide_ultime_runtime_service import GuideUltimeRuntimeService
from app.core.text import normalize_key
from app.quest_catalog import QUEST_CATALOG_SOURCE_FILES


def _rows(*rows: dict) -> dict:
    return {"references": {"RefIds": [{"data": row} for row in rows]}}


def _write(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


class _TempRoot(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)


class DungeonAchievementLabelsTests(_TempRoot):
    """These labels decide which success a dungeon sheet may complete."""

    def setUp(self) -> None:
        super().setUp()
        self.data = self.root / "raw"
        patcher = patch.object(achievement_provider, "ROOT_DIR", self.root)
        patcher.start()
        self.addCleanup(patcher.stop)
        _write(self.data / "dungeons.json", _rows(
            {"id": 42, "achievements": [11, 8, 11, 99, 12]}, {"id": 43, "achievements": [13]},
        ))
        _write(self.data / "achievements.json", _rows(
            {"id": 8, "nameId": 1}, {"id": 11, "nameId": 2},
            {"id": 12, "nameId": 404}, {"id": 13, "nameId": 3},
        ))
        _write(self.data / "languages" / "fr.json", {
            "entries": {"1": "Donjon", "2": "Boss", "3": "Autre donjon"},
        })

    def labels(self, dungeon_id: int):
        return achievement_provider.dungeon_achievement_labels(dungeon_id, data_dir=self.data)

    def test_only_the_named_achievements_of_that_dungeon_in_source_order(self) -> None:
        self.assertEqual(self.labels(42), ((11, "Boss"), (8, "Donjon")))
        self.assertEqual(self.labels(43), ((13, "Autre donjon"),))
        self.assertEqual(self.labels(7), ())

    def test_a_replaced_source_is_read_again(self) -> None:
        self.assertEqual(self.labels(43), ((13, "Autre donjon"),))
        _write(self.data / "dungeons.json", _rows({"id": 43, "achievements": [8, 13]}))
        self.assertEqual(self.labels(43), ((8, "Donjon"), (13, "Autre donjon")))

    def test_sources_are_closed_after_every_lookup(self) -> None:
        """An open source file blocks its replacement on Windows."""
        close = achievement_provider.QuestSources.close
        with patch.object(achievement_provider.QuestSources, "close",
                          autospec=True, side_effect=close) as closed:
            self.labels(42)
            self.labels(7)
        self.assertEqual(closed.call_count, 2)

    def test_language_file_without_texts_is_reported(self) -> None:
        _write(self.data / "languages" / "fr.json", {"other": {}})
        with self.assertLogs(achievement_provider.LOGGER, "WARNING"):
            self.assertEqual(self.labels(42), ())

    def test_missing_or_corrupt_source_offers_nothing(self) -> None:
        (self.data / "achievements.json").write_text("{broken", encoding="utf-8")
        with self.assertLogs(achievement_provider.LOGGER, "WARNING"):
            self.assertEqual(self.labels(42), ())
        (self.data / "achievements.json").unlink()
        self.assertEqual(self.labels(42), ())


class _Route(GuideUltimeRuntimeService):
    def __init__(self, complete: list[bool]) -> None:
        self.cards = [{"index": n} for n, _ in enumerate(complete)]
        self.complete = complete

    def route_sheet_progress(self, _character_key: str) -> tuple[int, int]:
        return sum(self.complete), len(self.complete)

    def first_incomplete_index(self, _character_key: str) -> int:
        return self.complete.index(False)


class CompactRawTests(unittest.TestCase):
    def test_no_level_keeps_a_second_copy_of_its_children(self) -> None:
        from app.modules.encyclopedia.providers.guide_provider import GuideProvider
        from app.modules.encyclopedia.models import Guide, GuideSection

        old = GuideSection(
            id="s", title="S", description="", order=1, steps=(),
            raw={"steps": [{"id": "a"}], "linked_achievement_ids": [7]},
        )
        parts = GuideProvider._parts_from_sections((old,))
        guide = Guide(
            id="g", title="G", category="c", sections=(old,), parts=parts,
            raw={"sections": [1], "parts": [2], "category": "c"},
        )
        guides.MemoryBoundGuideProvider._compact_raw(guide)

        self.assertEqual(guide.raw, {"category": "c"})
        chapter = parts[0].chapters[0]
        for node in (old, parts[0], chapter, chapter.series[0]):
            self.assertEqual(node.raw, {"linked_achievement_ids": [7]})


class ActiveRouteCardTests(unittest.TestCase):
    def test_current_sheet_is_the_first_incomplete_even_after_later_ones(self) -> None:
        self.assertEqual(
            _Route([True, False, True]).active_route_card("slot:1"), (1, {"index": 1}),
        )

    def test_finished_route_stays_on_its_last_sheet_and_empty_route_has_none(self) -> None:
        self.assertEqual(_Route([True, True]).active_route_card("slot:1"), (1, {"index": 1}))
        self.assertEqual(_Route([]).active_route_card("slot:1"), (0, None))


class _Orders(GuideUltimeManualRuntimeService):
    def __init__(self, choice) -> None:
        self.achievement_progress = SimpleNamespace(alignment_order_choice=lambda _key: choice)
        self._quest_name_to_id = {
            normalize_key(name): qid for name, qid in
            {"Entrée": 20, "Cœur 1": 101, "Cœur 2": 102, "Œil 1": 201}.items()
        }
        self._manual_order_routes_cache = tuple(
            {"id": f"bonta_order_rank{rank}", "rank": rank, "required_quest": required,
             "required_quest_key": normalize_key(required), "route": {}, "options": options}
            for rank, required, options in (
                (20, "Entrée", {"coeur vaillant": {"quest": "Cœur 1"},
                                "oeil attentif": {"quest": "Œil 1"},
                                "esprit salvateur": {"quest": "Inconnue"}}),
                (40, "Suite", {"coeur vaillant": {"quest": "Cœur 2"},
                               "oeil attentif": {"quest": "Œil 1"}}),
            )
        )


class BontaOrderTests(unittest.TestCase):
    def test_only_the_chosen_order_selects_a_quest_at_each_rank(self) -> None:
        for choice, expected in (
            (("bonta", "Cœur Vaillant"), ["Cœur 1", "Cœur 2"]),
            (("bonta", "Œil Attentif"), ["Œil 1", "Œil 1"]),
            (("bonta", "Esprit Salvateur"), ["Inconnue", None]),
            (("brakmar", "Cœur Vaillant"), [None, None]),
            (None, [None, None]),
        ):
            with self.subTest(choice=choice):
                service = _Orders(choice)
                selected = normalize_key(service.selected_order_name("slot:1"))
                options = [
                    service._selected_order_option(gate, selected)
                    for gate in service._manual_order_routes_cache
                ]
                self.assertEqual([option and option["quest"] for option in options], expected)

    def test_the_choice_is_offered_only_on_the_rank_twenty_sheet(self) -> None:
        service = _Orders(None)
        gates = service._manual_order_routes_cache
        for gate, expected in (
            (gates[0], ("Cœur Vaillant", "Œil Attentif", "Esprit Salvateur")),
            (gates[1], ()),
            (None, ()),
        ):
            with patch.object(service, "manual_order_gate_for_card", return_value=gate):
                self.assertEqual(service.manual_order_options_for_card({}), expected)


class GeneratedRouteKeyTests(unittest.TestCase):
    def setUp(self) -> None:
        self.service = object.__new__(GuideUltimeGeneratedService)

    def test_saved_resource_keys_keep_their_exact_format(self) -> None:
        """These keys are stored in player progress: changing one loses a tick."""
        for card, row, expected in (
            ({"index": 7}, {"item_id": 311, "name": "Eau", "quantity": 4}, "resource:gps:7:311:4:2"),
            ({"index": 7}, {"item_id": 0}, "resource:gps:7:0:1:2"),
            ({"index": 7}, {"name": "Eau"}, "resource:gps:7:eau:1:2"),
            ({}, {}, "resource:gps:5:item:1:2"),
        ):
            with self.subTest(row=row):
                self.assertEqual(self.service.resource_key(card, row, 2, 5), expected)

    def test_page_check_is_written_under_the_key_that_is_read_back(self) -> None:
        saved: dict = {}
        self.service.set_manual_checked = lambda who, key, value: saved.update({(who, key): value})
        self.service.manual_checked = lambda who, key: saved.get((who, key), False)
        self.service.set_page_checked("slot:1", {"index": 3}, 0, True)
        self.assertEqual(saved, {("slot:1", "page:gps:3"): True})
        self.assertTrue(self.service.page_checked("slot:1", {"index": 3}))
        self.assertFalse(self.service.page_checked("slot:2", {"index": 3}))


class SourceImageTests(unittest.TestCase):
    def test_media_is_copied_without_sharing_the_source(self) -> None:
        source = {"images": [{"path": "a.png"}], "caption": 12, "text": "Ne pas copier"}
        target: dict = {"text": "Parler"}
        carry_source_images(source, target)
        self.assertEqual(target, {"text": "Parler", "images": [{"path": "a.png"}], "caption": "12"})
        target["images"][0]["path"] = "b.png"
        self.assertEqual(source["images"], [{"path": "a.png"}])

    def test_image_block_path_is_used_only_without_explicit_media(self) -> None:
        for source, expected in (
            ({"kind": "image", "path": "a.png"}, {"image_path": "a.png"}),
            ({"kind": "image", "path": "a.png", "local_image_path": "b.png"},
             {"local_image_path": "b.png"}),
            ({"kind": "action", "path": "a.png", "caption": "x"}, {}),
            ({"kind": "image", "caption": "x"}, {}),
        ):
            with self.subTest(source=source):
                target: dict = {}
                carry_source_images(source, target)
                self.assertEqual(target, expected)


class PrebuiltRewardSourceTests(_TempRoot):
    """Real files, no patched digest: stale rewards must never be displayed."""

    def setUp(self) -> None:
        super().setUp()
        self.guides, self.raw = self.root / "guides", self.root / "raw"
        for _label, relative in QUEST_CATALOG_SOURCE_FILES:
            _write(self.raw / relative, {})
        _write(self.guides / "dofus_test.json", {"id": "dofus_test"})
        for name, value in (("GUIDES_DIR", self.guides), ("RAW_QUEST_DATA_DIR", self.raw)):
            patcher = patch.object(rewards, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.guide = SimpleNamespace(
            id="dofus_test", category="dofus", reward_item=None, context_entities=[], parts=[],
            required_steps=[SimpleNamespace(step_type="quest", entity_id=1)],
        )
        self.bundle = self.root / "rewards.json"
        reward = SimpleNamespace(kind="kamas", name="Kamas", quantity=100, image_path="")
        catalog = SimpleNamespace(by_id={1: SimpleNamespace(rewards=[reward], source_info={})})
        self.write = lambda: rewards.write_bundle(
            [self.guide], catalog, SimpleNamespace(get_by_id=lambda _id: None),
            self.bundle, source_sha="a" * 40,
        )
        self.write()

    def cached(self):
        return rewards.cached_rewards(self.guide, path=self.bundle)

    def test_unchanged_sources_reuse_the_bundle(self) -> None:
        self.assertEqual([(r.name, r.quantity) for r in self.cached()], [("Kamas", 100)])

    def test_changed_guide_file_refuses_the_bundle(self) -> None:
        _write(self.guides / "dofus_test.json", {"id": "dofus_tesT"})
        self.assertIsNone(self.cached())

    def test_changed_or_missing_quest_source_refuses_the_bundle(self) -> None:
        source = self.raw / QUEST_CATALOG_SOURCE_FILES[1][1]
        _write(source, {"changed": True})
        self.assertIsNone(self.cached())
        source.unlink()
        self.assertIsNone(self.cached())
        with self.assertRaises(FileNotFoundError):
            self.write()

    def test_guide_identifier_cannot_leave_the_guides_folder(self) -> None:
        _write(self.root / "outside.json", {})
        for guide_id in ("", "../outside", "a/b", "a\\b", ".."):
            with self.subTest(guide_id=guide_id), self.assertRaisesRegex(ValueError, "identifier"):
                rewards._guide_sha(guide_id)


class AutoValidationContractCacheTests(_TempRoot):
    def setUp(self) -> None:
        super().setUp()
        _write(self.root / "achievements.json", {})
        _write(self.root / "languages" / "fr.json", {})
        self.cards = [{"manual_source": True, "_manual_route_cacheable": True, "index": 1}]
        for target, value in (
            (patch.object(contracts, "_CONTRACT_CACHE", {}), None),
            (patch.object(contracts, "_manual_tree_signature", return_value="tree"), None),
            (patch.object(contracts, "_build_route_auto_validation_contract_uncached",
                          side_effect=lambda *_a, **_k: {}), None),
        ):
            target.start()
            self.addCleanup(target.stop)

    def build(self, provider):
        return contracts.build_route_auto_validation_contract(
            self.cards, achievement_provider=provider,
        )

    def test_contract_is_shared_until_an_achievement_source_or_state_changes(self) -> None:
        provider = SimpleNamespace(data_dir=self.root, _loaded=False)
        current = self.build(provider)
        self.assertIs(self.build(SimpleNamespace(data_dir=self.root, _loaded=False)), current)
        for change in (
            lambda: _write(self.root / "achievements.json", {"new": 1}),
            lambda: _write(self.root / "languages" / "fr.json", {"new": 1}),
            lambda: setattr(provider, "_loaded", True),
        ):
            change()
            rebuilt = self.build(provider)
            self.assertIsNot(rebuilt, current)
            current = rebuilt

    def test_providers_without_a_source_folder_are_never_confused(self) -> None:
        first, second = SimpleNamespace(), SimpleNamespace()
        contract = self.build(first)
        self.assertIs(self.build(first), contract)
        self.assertIsNot(self.build(second), contract)
        self.assertIsNot(self.build(None), contract)


class CatalogueSegmentTests(unittest.TestCase):
    def setUp(self) -> None:
        self.service = object.__new__(GuideCatalogManualRuntimeService)
        self.service.guide_id = "dofus_test"
        self.service.guide_title = "Dofus test"

    def segment(self, position: str, quest: int, *texts: str):
        value = self.service._new_segment(
            position=position, zone="Astrub", quest_id=quest,
            quest_name=f"Quête {quest}", guide_step_id=f"step-{quest}",
        )
        value["resource_names"].append(f"Objet {quest}")
        value["structured_preparation"].append({"name": f"Objet {quest}"})
        value["sections"]["now"].extend(
            self.service._line("action", position, text) for text in texts
        )
        return value

    def test_two_quests_on_one_map_become_one_complete_sheet(self) -> None:
        cards = [
            self.service._segment_to_card(row, index) for index, row in enumerate(
                self.service._merge_consecutive_positions([
                    self.segment("[1,-2]", 41, "Commun", "Premier"),
                    self.segment("[1,-2]", 42, "Commun", "Second"),
                    self.segment("[3,4]", 43, "Ailleurs"),
                ])
            )
        ]
        self.assertEqual(len(cards), 2)
        first = cards[0]
        self.assertEqual(first["manual_quest_ids"], [41, 42])
        self.assertEqual(first["manual_quest_names"], ["Quête 41", "Quête 42"])
        self.assertEqual(first["manual_resource_names"], ["Objet 41", "Objet 42"])
        self.assertEqual([row["text"] for row in first["manual_lines"]], ["Commun", "Premier", "Second"])
        self.assertEqual((first["index"], first["x"], first["y"]), (1, 1, -2))
        self.assertEqual(first["manual_stage_id"], "dofus_test:gps:step-41+step-42:1")
        self.assertEqual(first["destination"], "[1,-2] — Astrub")
        self.assertEqual(cards[1]["manual_stage_id"], "dofus_test:gps:step-43:2")

    def test_merge_keeps_every_preparation_and_does_not_repeat_a_quest(self) -> None:
        target, source = self.segment("[1,2]", 41, "A"), self.segment("[1,2]", 41, "B")
        self.service._merge_segment(target, source)
        self.assertEqual(target["quest_ids"], [41])
        self.assertEqual(len(target["structured_preparation"]), 2)
        self.assertIsNot(target["structured_preparation"][1], source["structured_preparation"][0])
        self.assertEqual([row["text"] for row in target["manual_lines"]], ["A", "B"])

    def test_saved_sheet_identifier_counts_the_steps_it_does_not_list(self) -> None:
        """Player progress is stored under this identifier."""
        for count, expected in (
            (0, "dofus_test:gps:map-5:5"),
            (3, "dofus_test:gps:s0+s1+s2:5"),
            (4, "dofus_test:gps:s0+s1+s2+1:5"),
            (5, "dofus_test:gps:s0+s1+s2+2:5"),
        ):
            segment = self.segment("[1,2]", 41, "A")
            segment["guide_step_ids"] = [f"s{n}" for n in range(count)]
            with self.subTest(count=count):
                self.assertEqual(
                    self.service._segment_to_card(segment, 4)["manual_stage_id"], expected,
                )

    def test_sheet_does_not_share_its_rows_with_the_source(self) -> None:
        target, source = self.segment("[1,2]", 41, "A"), self.segment("[1,2]", 42, "B")
        self.service._merge_segment(target, source)
        card = self.service._segment_to_card(target, 0)
        self.assertTrue(card["manual_source"] and card["_manual_route_cacheable"])
        self.assertIsNot(target["sections"]["now"][1], source["sections"]["now"][0])
        self.assertIsNot(target["manual_lines"][0], target["sections"]["now"][0])
        self.assertIsNot(card["manual_lines"], target["manual_lines"])
        self.assertIsNot(card["manual_sections"], target["sections"])
        self.assertEqual(card["manual_stage_data"]["waypoints"], [
            {"label": "[1,2]", "quests": ["Quête 41", "Quête 42"], "x": 1, "y": 2},
        ])

    def test_sheet_without_position_is_named_after_its_quests(self) -> None:
        segment = self.segment("", 41, "A")
        segment["zone"] = ""
        card = self.service._segment_to_card(segment, 0)
        self.assertEqual((card["manual_title"], card["x"], card["y"]), ("Quête 41", None, None))
        self.assertEqual(card["destination"], "Quête 41")
        segment["zone"] = "Astrub"
        self.assertEqual(
            self.service._segment_to_card(segment, 0)["manual_stage_data"]["waypoints"][0]["label"],
            "Astrub",
        )
        segment["zone"] = ""
        segment["quest_names"].append("Quête 42")
        self.assertEqual(
            self.service._segment_to_card(segment, 0)["manual_title"], "Étape GPS — 2 quêtes",
        )


class AchievementNameResolutionTests(unittest.TestCase):
    """A Guide must link the right success or stop: never guess."""

    def resolver(self, *names: str) -> GuidePathResolver:
        value = object.__new__(GuidePathResolver)
        value.achievement_by_name, value.achievement_by_loose_name = {}, {}
        for ident, name in enumerate(names, 1):
            row = SimpleNamespace(id=ident, name=name)
            value.achievement_by_name.setdefault(normalize_key(name), []).append(row)
            value.achievement_by_loose_name.setdefault(_loose_name(name), []).append(row)
        return value

    def test_exact_and_aliased_names(self) -> None:
        resolver = self.resolver("Bouftou", "Je suis malade, complètement malade")
        self.assertEqual(resolver.resolve_achievement("Bouftou").id, 1)
        self.assertEqual(resolver.resolve_achievement("Je suis malade, complétement malade").id, 2)

    def test_exact_name_wins_over_a_look_alike(self) -> None:
        resolver = self.resolver("L'œuf", "L'oeuf")
        self.assertEqual(resolver.resolve_achievement("L'œuf").id, 1)
        self.assertEqual(resolver.resolve_achievement("L'oeuf").id, 2)

    def test_punctuation_variant_uses_the_loose_name(self) -> None:
        resolver = self.resolver("Bouftou")
        resolver.achievement_by_name.clear()
        self.assertEqual(resolver.resolve_achievement("« Bouftou ! »").id, 1)

    def test_unknown_or_ambiguous_name_stops(self) -> None:
        with self.assertRaisesRegex(RuntimeError, "introuvable"):
            self.resolver("Bouftou").resolve_achievement("Tofu")
        with self.assertRaisesRegex(RuntimeError, "ambigu"):
            self.resolver("Bouftou", "Bouftou").resolve_achievement("Bouftou")
        # Both names share one exact key: the loose name must not pick a winner.
        with self.assertRaisesRegex(RuntimeError, "ambigu"):
            self.resolver("L'œuf", "L'uf").resolve_achievement("L'œuf")


class GuideDetailLoadingTests(_TempRoot):
    def setUp(self) -> None:
        super().setUp()
        self.write_guide("Premier titre")
        _write(self.root / "catalog.json", {
            "schema_version": 1,
            "categories": [{"id": "aventure", "label": "Aventure"}],
            "guides": [{"id": "guide_test", "file": "guide_test.json", "category": "aventure"}],
        })
        self.provider = self.new_provider()

    def new_provider(self):
        catalog = SimpleNamespace(by_id={}, quests=[])
        return guides.MemoryBoundGuideProvider(
            guides_dir=self.root,
            quest_provider=SimpleNamespace(
                get_by_id=lambda _id: None, get_catalog=lambda: catalog,
            ),
            achievement_provider=SimpleNamespace(get_by_id=lambda _id: None),
            dofus_item_provider=SimpleNamespace(get_by_id=lambda _id: None),
        )

    def write_guide(self, title: str) -> None:
        _write(self.root / "guide_test.json", {
            "schema_version": 1, "id": "guide_test", "title": title, "category": "aventure",
            "authored": "kept",
            "sections": [{"id": "s1", "title": "Section", "note": "kept", "steps": [
                {"id": "step1", "type": "info", "title": "Lire", "content": "Texte"},
            ]}],
        })

    def test_detail_has_its_steps_without_a_second_copy_of_the_source(self) -> None:
        detail = self.provider.get_by_id("guide_test")
        self.assertEqual([step.id for step in detail.sections[0].steps], ["step1"])
        self.assertEqual(detail.raw["authored"], "kept")
        self.assertNotIn("sections", detail.raw)
        self.assertEqual(detail.sections[0].raw["note"], "kept")
        self.assertNotIn("steps", detail.sections[0].raw)
        for part in detail.parts:
            self.assertNotIn("steps", part.chapters[0].series[0].raw)
        self.assertIs(self.provider.get_by_id("guide_test"), detail)
        self.assertIsNone(self.provider.get_by_id("absent"))

    def test_source_that_became_unreadable_opens_no_detail(self) -> None:
        self.provider.load_all()
        (self.root / "guide_test.json").write_text("{broken", encoding="utf-8")
        with self.assertLogs(level="WARNING"):
            self.assertIsNone(self.provider.get_by_id("guide_test"))

    def test_reload_replaces_the_opened_detail(self) -> None:
        self.assertEqual(self.provider.get_by_id("guide_test").title, "Premier titre")
        self.write_guide("Second titre")
        self.assertEqual([guide.title for guide in self.provider.reload()], ["Second titre"])
        self.assertEqual(self.provider.get_by_id("guide_test").title, "Second titre")

    def test_worker_rows_restore_summaries_progress_and_details(self) -> None:
        self.provider.load_all()
        row = guides._summary_payload(self.provider.get_summary_by_id("guide_test"))
        row = {**row, "progress_quest_ids": [5, 5, 3]}
        output = "\n".join((
            json.dumps(row), "", "[]", json.dumps({**row, "id": "x", "source_file": "unknown.json"}),
        ))
        other = self.new_provider()
        with patch.object(guides.subprocess, "run",
                          return_value=SimpleNamespace(stdout=output)) as run:
            other._load_from_compact_subprocess()
        for option in ("check", "text", "capture_output"):
            self.assertTrue(run.call_args.kwargs[option], option)
        other._loaded = True
        self.assertEqual([guide.id for guide in other.load_all()], ["guide_test"])
        self.assertEqual(other.progress_quest_ids_for("guide_test"), (5, 3))
        self.assertEqual(other.get_by_id("guide_test").sections[0].steps[0].id, "step1")

    def test_failed_or_empty_worker_is_an_error_not_an_empty_catalogue(self) -> None:
        with patch.object(guides.subprocess, "run", return_value=SimpleNamespace(stdout="\n")):
            with self.assertRaisesRegex(RuntimeError, "aucun résultat"):
                self.provider._load_from_compact_subprocess()
        failure = subprocess.CalledProcessError(1, "worker")
        with patch.object(guides.subprocess, "run", side_effect=failure):
            with self.assertRaises(subprocess.CalledProcessError):
                self.provider._load_from_compact_subprocess()


if __name__ == "__main__":
    unittest.main()

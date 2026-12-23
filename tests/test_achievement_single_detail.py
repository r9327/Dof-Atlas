"""V4-23: the disposable worker converts one Success, never the catalogue."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from dataclasses import asdict
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from app.modules.encyclopedia.achievement_catalog_policy import RETAINED_TOP_CATEGORY_IDS
from app.modules.encyclopedia.models.achievement import Achievement
from app.modules.encyclopedia.providers import achievement_single_detail as single
from app.modules.encyclopedia.providers import memory_bound_achievement_provider as mod


def _write(path: Path, rows: list[dict[str, object]]) -> None:
    path.write_text(json.dumps({
        "references": {"RefIds": [{"rid": row["id"], "data": row} for row in rows]},
    }), encoding="utf-8")


def _array(*values: int) -> dict[str, list[int]]:
    return {"Array": list(values)}


class SingleDetailTests(unittest.TestCase):
    """The fixture chains 10 -> 11 -> 12; 13 is unrelated and 20 <-> 21 loop."""

    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.data = self.root / "data"
        (self.data / "languages").mkdir(parents=True)
        names = {
            "1": "Quêtes", "2": "Sous-catégorie", "10": "Chaîne", "11": "Milieu", "12": "Fin",
            "13": "Seul", "20": "Boucle A", "21": "Boucle B", "50": "Quête liée",
            "60": "Monstre lié", "70": "Donjon B", "71": "Donjon A", "80": "Objet offert",
            "90": "Objectif", "91": "Objectif non déclaré",
        }
        (self.data / "languages" / "fr.json").write_text(
            json.dumps({"entries": names}, ensure_ascii=False), encoding="utf-8",
        )
        top = int(RETAINED_TOP_CATEGORY_IDS[0])
        _write(self.data / "achievement_categories.json", [
            {"id": top, "nameId": 1, "parentId": 0, "order": 1, "achievementIds": _array()},
            {"id": 9002, "nameId": 2, "parentId": top, "order": 1,
             "achievementIds": _array(10, 11, 12, 13)},
        ])
        _write(self.data / "achievements.json", [
            {"id": ident, "nameId": ident, "descriptionId": ident, "categoryId": 9002, "points": 10,
             "level": 5, "order": ident, "iconId": 1, "objectiveIds": _array(ident * 10),
             "rewardIds": _array(ident) if ident == 10 else _array()}
            for ident in (10, 11, 12, 13, 20, 21)
        ])
        objectives = [
            (100, 10, "OA=11"), (110, 11, "OA=12"), (120, 12, "Qf=50"), (130, 13, "EM=60"),
            (200, 20, "OA=21"), (210, 21, "OA=20"),
            # Owned by 10 through ``achievementId`` but missing from its list.
            (101, 10, "EM=60"),
        ]
        _write(self.data / "achievement_objectives.json", [
            {"id": ident, "achievementId": owner, "nameId": 91 if ident == 101 else 90,
             "criterion": criterion, "order": 0}
            for ident, owner, criterion in objectives
        ])
        _write(self.data / "quests.json", [{"id": 50, "nameId": 50}, {"id": 51, "nameId": 50}])
        _write(self.data / "monsters.json", [{"id": 60, "nameId": 60}])
        # Source order, not ID order, drives the displayed dungeon order.
        _write(self.data / "dungeons.json", [
            {"id": 71, "nameId": 71, "achievements": _array(12)},
            {"id": 7, "nameId": 70, "achievements": _array(12)},
        ])
        _write(self.data / "achievement_rewards.json", [
            {"id": 10, "kamasRatio": 2, "itemsReward": _array(80), "itemsQuantityReward": _array(3)},
        ])
        _write(self.data / "items.json", [{"id": 80, "nameId": 80, "iconId": 1}])
        for name in ("spells", "titles", "emoticons", "ornaments", "alterations"):
            _write(self.data / f"{name}.json", [])
        for target in (single, mod):
            root = patch.object(target, "ROOT_DIR", self.root)
            root.start()
            self.addCleanup(root.stop)

    def _provider(self) -> mod.MemoryBoundAchievementProvider:
        return mod.MemoryBoundAchievementProvider(data_dir=self.data)

    def _targeted(self, achievement_id: int) -> Achievement:
        detail = single.load_single_detail(self._provider(), achievement_id)
        assert detail is not None
        return detail

    def _complete(self, achievement_id: int) -> Achievement:
        provider = self._provider()
        provider._load_disposable_worker_fast()
        provider._loaded = True
        provider.prepare_detail_sources()
        detail = provider._get_detail_in_process(achievement_id)
        assert detail is not None
        return detail

    def test_targeted_detail_equals_the_complete_catalogue_detail(self) -> None:
        for achievement_id in (10, 11, 12, 13):
            with self.subTest(achievement_id=achievement_id):
                self.assertEqual(
                    asdict(self._targeted(achievement_id)), asdict(self._complete(achievement_id)),
                )

    def test_chain_keeps_transitive_links_rewards_and_undeclared_objectives(self) -> None:
        detail = self._targeted(10)
        self.assertEqual({item.id for item in detail.objectives}, {100, 101})
        self.assertEqual([ref.entity_id for ref in detail.resolved_linked_quests], [50])
        self.assertEqual([ref.entity_id for ref in detail.resolved_linked_dungeons], [71, 7])
        self.assertIn("Objet offert", [reward.name for reward in detail.rewards])

    def test_only_the_referenced_successes_are_converted(self) -> None:
        provider = self._provider()
        single.load_single_detail(provider, 11)
        self.assertEqual(set(provider._by_id), {11, 12})

    def test_cycle_unknown_or_unreadable_source_requests_the_complete_load(self) -> None:
        self.assertIsNone(single.load_single_detail(self._provider(), 999))
        with self.assertLogs(single.LOGGER, "WARNING"):
            self.assertIsNone(single.load_single_detail(self._provider(), 20))
        (self.data / "achievement_objectives.json").unlink()
        with self.assertLogs(single.LOGGER, "WARNING"):
            self.assertIsNone(single.load_single_detail(self._provider(), 10))

    def test_worker_prints_the_targeted_detail_without_the_complete_load(self) -> None:
        with (
            patch.object(mod, "RAW_QUEST_DATA_DIR", self.data),
            patch.object(
                mod.MemoryBoundAchievementProvider, "_load_disposable_worker_fast",
                side_effect=AssertionError("complete catalogue load"),
            ),
            patch("builtins.print") as printed,
        ):
            self.assertEqual(mod._dump_default_detail(10), 0)
        self.assertEqual(json.loads(printed.call_args.args[0])["id"], 10)

    def _packaged(self) -> mod.MemoryBoundAchievementProvider:
        """Packaged app on a compact catalogue: IDs only, no rich row resident."""
        provider = self._provider()
        provider._loaded = True
        provider._compact_retained_ids = (10, 11, 12, 13, 20, 21)
        return provider

    def test_packaged_app_with_compact_catalogue_opens_the_complete_detail(self) -> None:
        # 20 loops with 21: the targeted load refuses it, the complete one answers.
        for achievement_id in (10, 13, 20):
            with (
                self.subTest(achievement_id=achievement_id),
                patch.object(sys, "frozen", True, create=True),
                patch.object(mod.MemoryBoundAchievementProvider, "_summary_by_id",
                             return_value=SimpleNamespace(id=achievement_id)),
                patch.object(mod.subprocess, "run", side_effect=AssertionError("no child")),
            ):
                provider = self._packaged()
                detail = provider.get_detail_by_id(achievement_id)
                assert detail is not None
                self.assertEqual(asdict(detail), asdict(self._complete(achievement_id)))
                # The resident provider keeps one detail, never a catalogue.
                self.assertEqual(provider._by_id, {})
                self.assertIs(provider.get_detail_by_id(achievement_id), detail)

    def test_packaged_app_reports_an_unknown_success_without_any_load(self) -> None:
        with (
            patch.object(sys, "frozen", True, create=True),
            patch.object(mod.MemoryBoundAchievementProvider, "_summary_by_id", return_value=None),
            patch.object(mod, "load_rich_detail", side_effect=AssertionError("load")),
        ):
            self.assertIsNone(self._packaged().get_detail_by_id(999))


class CompatibilityCatalogueTests(unittest.TestCase):
    def test_rows_without_objective_never_reread_the_compact_file(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            compact = Path(directory) / "compact.jsonl"
            compact.write_text("".join(json.dumps(row) + "\n" for row in (
                {"kind": "meta"},
                {"kind": "achievement", "value": {
                    "id": 5, "name": "Sans objectif", "category_id": 1, "points": 10,
                    "progress_objectives": [],
                }},
                {"kind": "achievement", "value": {
                    "id": 6, "name": "Avec objectif", "category_id": 1, "points": 10,
                    "progress_objectives": [[61, "Quête", "Qf=50", "Texte", [["quest", 50]]]],
                }},
            )), encoding="utf-8")
            provider = mod.MemoryBoundAchievementProvider(data_dir=mod.RAW_QUEST_DATA_DIR)
            with (
                patch.object(mod, "ACHIEVEMENT_COMPACT_CACHE", compact),
                patch.object(mod, "_achievement_compact_cache_valid", return_value=True),
                patch.object(provider, "_ensure_loaded"),
                patch.object(provider, "_compact_value_by_id") as reread,
            ):
                rows = provider.load_all()
            reread.assert_not_called()
            self.assertEqual([(row.id, len(row.objectives)) for row in rows], [(5, 0), (6, 1)])


if __name__ == "__main__":
    unittest.main()

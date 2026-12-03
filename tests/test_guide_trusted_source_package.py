"""Phase 0 synthetic proof for the packaged Guide trust boundary.

No real Ganymede data, source certificate or installed Atlas app is used.
"""
from __future__ import annotations

import copy
import hashlib
import json
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path
from types import SimpleNamespace

from app.modules.encyclopedia.services.guide_progress_service import GuideProgressService
from app.modules.encyclopedia.services.guide_trusted_source_package import (
    GuidePackageBlocked,
    GuidePackageEntry,
    GuideTrustedSourcePackage, source_catalog_progress, trusted_catalog_entries,
)
from app.modules.encyclopedia.services.guide_shared_route_contract import (
    project_authorized_guide,
)
from app.modules.encyclopedia.services.adventure_route_engine import RouteLocation
from app.modules.encyclopedia.services.guide_route_planner import (
    GuideParticipantState, TravelMode, VerifiedZaapRoute,
    VerifiedZaapTravelPlanner,
)


def _source_route(guide_id: str = "fictional-trusted") -> dict:
    """Standalone stdlib fixture: never import the Qt-initializing tests package."""
    return project_authorized_guide({
        "guide_id": guide_id,
        "title": f"Fictitious {guide_id}",
        "steps": [
            {
                "source_step_id": "first",
                "title": "Talk to fictional NPC",
                "quest_ids": [123],
                "actions": [
                    {"action_id": "talk", "kind": "talk",
                     "text": "Parler au PNJ fictif", "npc": "PNJ fictif"},
                ],
            },
            {
                "source_step_id": "second",
                "title": "Travel",
                "coordinates": [5, -2],
                "actions": [
                    {"action_id": "travel", "kind": "travel",
                     "text": "Aller en [5,-2]", "coordinates": [5, -2]},
                ],
            },
        ],
    })

TEST_HEAD = "a" * 40
TEST_SOURCE = hashlib.sha256(b"fictional authorized source export").hexdigest()


class TrustedSourcePackageTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.route = _source_route("fictional-trusted")
        self.key = self.route["id"]
        self.file = self.root / "fictional-trusted.json"
        self.approved = True
        self.witness_calls: list[tuple[str, str, str, str, str]] = []
        self.progress = GuideProgressService(self.root / "progress.json")

    def write(self, *, route=None, raw: bytes | None = None) -> GuidePackageEntry:
        if raw is None:
            raw = json.dumps(
                self.route if route is None else route,
                ensure_ascii=False, sort_keys=True,
            ).encode("utf-8")
        self.file.write_bytes(raw)
        return GuidePackageEntry(
            self.key, self.file.name, hashlib.sha256(raw).hexdigest(),
            TEST_SOURCE, TEST_HEAD, "fictional-independent-receipt",
        )

    def witness(
        self, guide_id: str, file_sha: str, source_sha: str,
        head_sha: str, receipt: str,
    ) -> bool:
        self.witness_calls.append((guide_id, file_sha, source_sha, head_sha, receipt))
        return (
            self.approved and guide_id == self.key
            and source_sha == TEST_SOURCE and head_sha == TEST_HEAD
            and receipt == "fictional-independent-receipt"
        )

    def loader(self, entry: GuidePackageEntry) -> GuideTrustedSourcePackage:
        return GuideTrustedSourcePackage(
            self.root, {self.key: entry},
            build_head_sha=TEST_HEAD, witness=self.witness,
        )

    def _registry_document(self, entry):
        from dataclasses import asdict

        return {
            "schema_version": 1, "head_sha": TEST_HEAD,
            "guides": [{
                "entry": asdict(entry),
                "summary": {"title": "Guide fictif", "category": "iles", "total_steps": 2},
            }],
        }

    def _read_registry(self, document, *, expected=None, witness=None):
        raw = json.dumps(document, sort_keys=True).encode("utf-8")
        return GuideTrustedSourcePackage.from_pinned_registry(
            self.root, raw,
            expected_registry_sha256=(hashlib.sha256(raw).hexdigest() if expected is None else expected),
            build_head_sha=TEST_HEAD, witness=self.witness if witness is None else witness,
        )

    def test_pinned_registry_composes_one_lazy_revocable_source(self):
        document = self._registry_document(self.write())
        package = self._read_registry(document)
        args = package.encyclopedia_arguments(
            SimpleNamespace(), SimpleNamespace(), self.progress,
        )
        self.assertEqual(self.witness_calls, [])
        self.assertEqual(package._loaded, {})
        self.assertEqual(tuple(args["imported_source_factories"]), (self.key,))
        with patch.object(package, "load_route", side_effect=AssertionError("eager load")):
            visible = args["imported_source_catalog_provider"]()
        self.assertEqual([(g.id, g.title, g.total_steps) for g in visible],
                         [(self.key, "Guide fictif", 2)])
        document["guides"][0]["summary"]["title"] = "Injected title"
        with self.assertRaisesRegex(GuidePackageBlocked, "pinned registry"):
            package.catalog_guides({self.key: document["guides"][0]["summary"]})
        service = args["imported_source_factories"][self.key]()
        service.set_authorization_guard(args["imported_source_authorizer"])
        self.assertTrue(service.can_write_progress())
        self.approved = False
        self.assertEqual(args["imported_source_catalog_provider"](), ())
        service.set_page_checked("character:1", service.cards[0], 0, True)
        self.assertFalse((self.root / "progress.json").exists())

    def test_catalog_progress_uses_only_exact_pinned_source_ids(self):
        document = self._registry_document(self.write())
        summary = document["guides"][0]["summary"]
        summary["source_step_ids"] = ["first", "second"]
        package = self._read_registry(document)
        args = package.encyclopedia_arguments(None, None, self.progress)
        prefix = "source:" + self.key.removeprefix("source_guide:") + ":"
        for identity in ("first", "retired", "removed"):
            self.progress.set_manual_step_completed("character:1", self.key, prefix + identity, True)
        self.progress.set_manual_step_completed("character:2", self.key, prefix + "second", True)
        saved = (self.root / "progress.json").read_bytes()
        with patch.object(package, "load_route", side_effect=AssertionError("eager route load")):
            guide, = args["imported_source_catalog_provider"]()
            self.assertEqual(package.catalog_guides({self.key: summary}), (guide,))
            self.assertEqual(guide.source_step_ids, ("first", "second"))
            self.assertEqual(source_catalog_progress(guide, "character:1", self.progress), (1, 2, "En cours"))
            self.assertEqual(source_catalog_progress(guide, "character:2", self.progress), (1, 2, "En cours"))
            self.assertEqual(source_catalog_progress(guide, "character:3", self.progress), (0, 2, "Non commencé"))
        self.assertEqual((self.root / "progress.json").read_bytes(), saved)
        self.assertEqual(package._loaded, {})
        self.assertEqual(package.load_route(self.key), self.route)
        summary["source_step_ids"][0] = "retired"
        with self.assertRaisesRegex(GuidePackageBlocked, "pinned registry"):
            package.catalog_guides({self.key: summary})
        self.assertEqual(args["imported_source_catalog_provider"]()[0].source_step_ids, ("first", "second"))
        self.progress.set_manual_step_completed("character:1", self.key, prefix + "second", True)
        self.assertEqual(source_catalog_progress(guide, "character:1", self.progress), (2, 2, "Terminé"))

    def test_legacy_summary_never_guesses_progress_and_stays_browsable(self):
        package = self._read_registry(self._registry_document(self.write()))
        guide, = package.encyclopedia_arguments(None, None, self.progress)["imported_source_catalog_provider"]()
        self.progress.set_manual_step_completed("character:1", self.key, "source:fictional-trusted:retired", True)
        self.assertIsNone(guide.source_step_ids)
        self.assertEqual(source_catalog_progress(guide, "character:1", self.progress), (0, 0, "Progression inconnue"))
        self.assertEqual(package._loaded, {})
        self.assertEqual(package.load_route(self.key), self.route)

    def test_registry_rejects_invalid_or_mismatched_source_ids(self):
        from dataclasses import replace
        document = self._registry_document(self.write())
        summary = document["guides"][0]["summary"]
        for ids in (None, "first", ["first"], ["first", "first"], ["first", 2], ["first", "../second"]):
            with self.subTest(ids=ids):
                summary["source_step_ids"] = ids
                with self.assertRaises(GuidePackageBlocked):
                    self._read_registry(document)
        for ids in (["second", "first"], ["first", "retired"]):
            summary["source_step_ids"] = ids
            package = self._read_registry(document)
            with self.assertRaisesRegex(GuidePackageBlocked, "identities differ"):
                package.load_route(self.key)
            self.assertFalse(package.authorize(self.key, self.route))
        summary["source_step_ids"] = ["first", "second"]
        package = self._read_registry(document)
        guide, = package.catalog_guides({self.key: summary})
        for ids in (("first", "first"), ("first", "../second"), ["first", "second"]):
            invalid = replace(guide, source_step_ids=ids)
            self.assertEqual(trusted_catalog_entries(lambda: (invalid,), {self.key}), ())

    def test_pinned_registry_rejects_stale_unknown_or_inconsistent_metadata(self):
        document = self._registry_document(self.write())
        for invalid in (
            dict(document, schema_version=True), dict(document, head_sha="b" * 40),
            dict(document, unexpected=True),
            dict(document, guides=document["guides"] * 2),
            dict(document, guides=[dict(document["guides"][0], summary={
                "title": "Guide", "category": "iles", "total_steps": 2, "raw": [],
            })]),
        ):
            with self.subTest(invalid=invalid):
                with self.assertRaises(GuidePackageBlocked):
                    self._read_registry(invalid)
        with self.assertRaisesRegex(GuidePackageBlocked, "digest"):
            self._read_registry(document, expected="0" * 64)
        with self.assertRaisesRegex(GuidePackageBlocked, "witness"):
            self._read_registry(document, witness=False)
        duplicate = b'{"schema_version":1,"schema_version":1}'
        with self.assertRaises(GuidePackageBlocked):
            GuideTrustedSourcePackage.from_pinned_registry(
                self.root, duplicate,
                expected_registry_sha256=hashlib.sha256(duplicate).hexdigest(),
                build_head_sha=TEST_HEAD, witness=self.witness,
            )
        wrong_count = copy.deepcopy(document)
        wrong_count["guides"][0]["summary"]["total_steps"] = 3
        package = self._read_registry(wrong_count)
        with self.assertRaisesRegex(GuidePackageBlocked, "count differs"):
            package.load_route(self.key)
        empty = self._read_registry(dict(document, guides=[]))
        self.assertEqual(empty.encyclopedia_arguments(None, None, None), {})
        self.assertFalse((self.root / "progress.json").exists())

    def test_trusted_per_guide_gate_registration_and_character_isolation(self):
        # The projected source carries a hard quest prerequisite. Only a
        # separately trusted, guide-specific policy may qualify its character.
        metadata = copy.deepcopy(self.route["source_guide_metadata"])
        source_steps = [
            copy.deepcopy(card["manual_runtime_metadata"]["source_step"])
            for card in self.route["steps"]
        ]
        source_steps[0]["prerequisites"] = [{"quest_id": 123}]
        route = project_authorized_guide({**metadata, "steps": source_steps})
        entry = self.write(route=route)
        loader = self.loader(entry)
        calls = []

        def qualified(character_key, card):
            calls.append((character_key, card["manual_stage_id"]))
            return character_key == "character:1"

        def build_service(evaluators):
            service = loader.factories(
                SimpleNamespace(), SimpleNamespace(), self.progress,
                gate_evaluators=evaluators,
            )[self.key]()
            service.set_authorization_guard(loader.authorize)
            return service

        blocked = build_service(None)
        self.assertTrue(blocked.can_write_progress())
        blocked.set_page_checked("character:1", blocked.cards[0], 0, True)
        self.assertFalse(blocked.page_checked("character:1", blocked.cards[0]))

        approved = build_service({self.key: qualified})
        approved.set_page_checked("character:2", approved.cards[0], 0, True)
        self.assertFalse(approved.page_checked("character:2", approved.cards[0]))
        approved.set_page_checked("character:1", approved.cards[0], 0, True)
        self.assertTrue(approved.page_checked("character:1", approved.cards[0]))
        self.assertEqual(
            calls, [("character:2", approved.cards[0]["manual_stage_id"]),
                    ("character:1", approved.cards[0]["manual_stage_id"])],
        )
        self.approved = False
        approved.set_page_checked("character:1", approved.cards[1], 0, True)
        self.assertFalse(approved.page_checked("character:1", approved.cards[1]))

    def test_progress_gate_evaluator_uses_existing_character_services(self):
        from app.modules.encyclopedia.services.quest_progress_service import QuestProgressService
        from app.modules.encyclopedia.services.memory_bound_achievement_progress_service import (
            AchievementProgressService,
        )

        metadata = copy.deepcopy(self.route["source_guide_metadata"])
        steps = [
            copy.deepcopy(card["manual_runtime_metadata"]["source_step"])
            for card in self.route["steps"]
        ]
        steps[0]["prerequisites"] = [
            {"quest_id": 123, "name": "Quête fictive à terminer",
             "source_kind": "quest_prerequisite"},
            {"achievement_id": 456, "name": "Succès fictif à terminer",
             "source_kind": "achievement_prerequisite"},
        ]
        route = project_authorized_guide({**metadata, "steps": steps})
        loader = self.loader(self.write(route=route))
        quest_file = self.root / "quest-progress.json"
        success_file = self.root / "success-progress.json"
        quests = QuestProgressService(quest_file)
        successes = AchievementProgressService(success_file)
        quests.set_quest_completed("character:1", 123, True)
        successes.set_achievement_completed("character:2", 456, True)
        evaluator = loader.progress_gate_evaluator(self.key, quests, successes)
        service = loader.factories(
            quests, successes, self.progress,
            gate_evaluators={self.key: evaluator},
        )[self.key]()
        service.set_authorization_guard(loader.authorize)
        card = service.cards[0]
        for character in ("character:1", "character:2"):
            service.set_page_checked(character, card, 0, True)
            self.assertFalse(service.page_checked(character, card))
        self.assertFalse((self.root / "progress.json").exists())

        successes.set_achievement_completed("character:1", 456, True)
        source_progress = (quest_file.read_bytes(), success_file.read_bytes())
        service.set_page_checked("character:1", card, 0, True)
        self.assertTrue(service.page_checked("character:1", card))
        self.assertFalse(service.page_checked("character:2", card))
        self.assertEqual(source_progress, (quest_file.read_bytes(), success_file.read_bytes()))

        service.set_page_checked("character:1", card, 0, False)
        successes.set_achievement_completed("character:1", 456, False)
        service.set_page_checked("character:1", card, 0, True)
        self.assertFalse(service.page_checked("character:1", card))
        quests.set_quest_completed("character:2", 123, True)
        service.set_page_checked("character:2", card, 0, True)
        self.assertTrue(service.page_checked("character:2", card))

    def test_progress_gate_evaluator_rejects_unknown_conditions_and_identities(self):
        loader = self.loader(self.write())
        quests = SimpleNamespace(is_quest_completed=lambda *_: True)
        successes = SimpleNamespace(is_achievement_completed=lambda *_: True)
        evaluator = loader.progress_gate_evaluator(self.key, quests, successes)
        card = copy.deepcopy(self.route["steps"][0])
        card["hard_runtime_gates"] = [{"quest_id": 123}]
        self.assertTrue(evaluator("character:1", card))
        for gate in (
            {}, {"quest_id": True}, {"quest_id": 0}, {"quest_id": "123"},
            {"quest_id": 123, "achievement_id": 456},
            {"quest_id": 123, "operator": "or"},
            {"quest_id": 123, "name": "Fictif", "source_kind": "quest_active"},
            {"guide_id": 42}, {"profession_id": 1, "level": 50},
        ):
            with self.subTest(gate=gate):
                self.assertFalse(evaluator(
                    "character:1", {**card, "hard_runtime_gates": [gate]},
                ))
        self.assertFalse(evaluator("slot:1", card))
        self.assertFalse(evaluator(
            "character:1", {**card, "manual_chapter_id": "foreign"},
        ))
        self.assertFalse(evaluator(
            "character:1", {**card, "manual_stage_id": "source:foreign:first"},
        ))
        self.assertFalse(evaluator(
            "character:1", {**card, "hard_runtime_gates": []},
        ))
        quests.is_quest_completed = lambda *_: 1
        self.assertFalse(evaluator("character:1", card))
        with self.assertRaises(GuidePackageBlocked):
            loader.progress_gate_evaluator("source_guide:foreign", quests, successes)
        self.assertFalse((self.root / "progress.json").exists())

    def test_attested_zaap_planner_is_injected_revocable_and_not_automatic(self):
        entry = self.write()
        loader = self.loader(entry)
        calls = []
        route = VerifiedZaapRoute(
            destination=RouteLocation(x=5, y=-2),
            zaap=RouteLocation(x=1, y=-1),
            world="fictional-world",
            eligible_character_keys=frozenset({"character:1"}),
            beneficial=True,
            evidence="fictional-verified-route",
        )

        def verified_routes(destination, participants):
            calls.append((destination, participants))
            return (route,)

        verified_planner = VerifiedZaapTravelPlanner(
            lambda keys: tuple(
                GuideParticipantState(key, world="fictional-world")
                for key in keys
            ),
            verified_routes,
        )

        factory = loader.factories(
            SimpleNamespace(), SimpleNamespace(), self.progress,
            zaap_planners={self.key: verified_planner},
        )[self.key]
        self.assertEqual(calls, [])
        service = factory()
        service.set_authorization_guard(loader.authorize)
        self.assertEqual(calls, [])
        plan = service.plan_verified_zaap_travel((5, -2), ("character:1",))
        self.assertEqual(plan.mode, TravelMode.ZAAP_THEN_TRAVEL)
        self.assertEqual(calls, [((5, -2), ("character:1",))] * 2)
        self.approved = False
        self.assertIsNone(
            service.plan_verified_zaap_travel((5, -2), ("character:1",)),
        )
        self.assertEqual(len(calls), 2)
        self.approved = True
        service.retire()
        self.assertIsNone(
            service.plan_verified_zaap_travel((5, -2), ("character:1",)),
        )
        self.assertEqual(len(calls), 2)

    def test_zaap_planner_revocation_during_call_refuses_result(self):
        entry = self.write()
        loader = self.loader(entry)
        route = VerifiedZaapRoute(
            destination=RouteLocation(x=5, y=-2),
            zaap=RouteLocation(x=1, y=-1),
            world="fictional-world",
            eligible_character_keys=frozenset({"character:1"}),
            beneficial=True,
            evidence="fictional-verified-route",
        )
        def revoke_during_plan(*_):
            self.approved = False
            return (route,)
        planner = VerifiedZaapTravelPlanner(
            lambda keys: tuple(
                GuideParticipantState(key, world="fictional-world")
                for key in keys
            ),
            revoke_during_plan,
        )
        service = loader.factories(
            SimpleNamespace(), SimpleNamespace(), self.progress,
            zaap_planners={self.key: planner},
        )[self.key]()
        service.set_authorization_guard(loader.authorize)
        self.assertIsNone(
            service.plan_verified_zaap_travel((5, -2), ("character:1",)),
        )
        self.approved = True
        # An absent planner remains safe without an implicit direct command.
        empty = loader.factories(
            SimpleNamespace(), SimpleNamespace(), self.progress,
        )[self.key]()
        empty.set_authorization_guard(loader.authorize)
        self.assertIsNone(
            empty.plan_verified_zaap_travel((5, -2), ("character:1",)),
        )

    def test_external_gate_registry_must_be_explicit_and_known(self):
        entry = self.write()
        loader = self.loader(entry)
        for invalid in (
            {"source_guide:unknown": lambda *_: True},
            {self.key: True},
            {self.key: None},
            [self.key],
        ):
            with self.subTest(invalid=str(invalid)):
                with self.assertRaises(GuidePackageBlocked):
                    loader.factories(
                        SimpleNamespace(), SimpleNamespace(), self.progress,
                        gate_evaluators=invalid,
                    )
        self.assertEqual(self.witness_calls, [])

    def test_zaap_planner_registry_rejects_unknown_or_noncallable(self):
        loader = self.loader(self.write())
        for invalid in (
            {"source_guide:unknown": lambda *_: None},
            {self.key: True},
            {self.key: None},
            [self.key],
        ):
            with self.subTest(invalid=str(invalid)):
                with self.assertRaises(GuidePackageBlocked):
                    loader.factories(
                        SimpleNamespace(), SimpleNamespace(), self.progress,
                        zaap_planners=invalid,
                    )
        self.assertEqual(self.witness_calls, [])

    def test_catalog_is_metadata_only_and_revocable_at_each_refresh(self):
        entry = self.write()
        loader = self.loader(entry)
        summaries = {
            self.key: {
                "title": "Dofus fictif", "category": "dofus",
                "description": "Données de démonstration", "total_steps": 2,
            },
        }
        with patch.object(loader, "load_route", side_effect=AssertionError("eager route load")):
            visible = loader.catalog_guides(summaries)
        self.assertEqual(len(visible), 1)
        self.assertEqual(visible[0].id, self.key)
        self.assertEqual(visible[0].category, "dofus")
        self.assertEqual(visible[0].total_steps, 2)
        self.assertEqual(loader._loaded, {})
        self.assertFalse((self.root / "progress.json").exists())
        self.approved = False
        self.assertEqual(loader.catalog_guides(summaries), ())
        self.approved = True
        self.assertEqual(len(loader.catalog_guides(summaries)), 1)

    def test_trusted_catalog_rejects_foreign_or_invalid_metadata(self):
        loader = self.loader(self.write())
        valid = {"title": "Guide fictif", "category": "iles", "total_steps": 2}
        bad = (
            {"source_guide:unknown": valid},
            {self.key: dict(valid, title="")},
            {self.key: dict(valid, category="aventure")},
            {self.key: dict(valid, category=[])},
            {self.key: dict(valid, total_steps=0)},
            {self.key: dict(valid, total_steps=True)},
            [valid],
        )
        for summary in bad:
            with self.subTest(summary=str(summary)):
                with self.assertRaises(GuidePackageBlocked):
                    loader.catalog_guides(summary)
        self.assertEqual(loader._loaded, {})

    def test_lazy_factory_binds_exact_route_to_recheckable_authorizer(self):
        entry = self.write()
        loader = self.loader(entry)
        services = loader.factories(
            SimpleNamespace(), SimpleNamespace(), self.progress,
        )
        self.assertEqual(self.witness_calls, [])
        self.assertEqual(loader._loaded, {})
        self.assertEqual(tuple(services), (self.key,))
        service = services[self.key]()
        service.set_authorization_guard(loader.authorize)
        self.assertEqual(len(self.witness_calls), 1)
        self.assertEqual(service.guide_id, self.key)
        self.assertTrue(service.can_write_progress())
        self.assertFalse((self.root / "progress.json").exists())
        stage = service.cards[0]
        service.set_page_checked("character:1", stage, 0, True)
        self.assertTrue(service.page_checked("character:1", stage))
        self.approved = False
        self.assertFalse(loader.authorize(self.key, service.route))
        service.set_page_checked("character:1", stage, 0, False)
        self.assertTrue(service.page_checked("character:1", stage))
        self.approved = True
        service.route["steps"][0]["manual_title"] = "Injected UI content"
        self.assertFalse(loader.authorize(self.key, service.route))

    def test_retired_imported_service_cannot_reactivate_or_persist_progress(self):
        entry = self.write()
        loader = self.loader(entry)
        service = loader.factories(
            SimpleNamespace(), SimpleNamespace(), self.progress,
        )[self.key]()
        service.set_authorization_guard(loader.authorize)
        self.assertTrue(service.can_write_progress())
        service.retire()
        self.assertFalse(service.can_write_progress())
        with self.assertRaisesRegex(RuntimeError, "retired"):
            service.set_authorization_guard(loader.authorize)
        service.set_page_checked("character:1", service.cards[0], 0, True)
        self.assertFalse((self.root / "progress.json").exists())

    def test_streamed_canonical_hash_preserves_exact_json_identity(self):
        from app.modules.encyclopedia.services.guide_trusted_source_package import (
            _route_sha256,
        )
        fixture = {
            "étape": ["é😀", True, False, None, 1, 1.0, -0.0],
            "illustration": "A" * (1024 * 1024),
            "nested": {"z": 3, "a": "ligne\n\\\""},
        }
        canonical = json.dumps(
            fixture, ensure_ascii=False, sort_keys=True,
            separators=(",", ":"), allow_nan=False,
        ).encode("utf-8")
        self.assertEqual(_route_sha256(fixture), hashlib.sha256(canonical).hexdigest())
        modified = copy.deepcopy(fixture)
        modified["étape"][1] = 1
        self.assertNotEqual(_route_sha256(fixture), _route_sha256(modified))

    def test_installed_integrity_recheck_streams_and_blocks_oversize(self):
        from app.modules.encyclopedia.services.guide_trusted_source_package import (
            _HASH_CHUNK_BYTES,
        )
        # Use a real pinned package plus whitespace beyond a single chunk.
        raw = json.dumps(self.route).encode("utf-8") + b" " * (_HASH_CHUNK_BYTES + 17)
        entry = self.write(raw=raw)
        loader = self.loader(entry)
        route = loader.load_route(self.key)
        self.assertTrue(loader.authorize(self.key, route))
        original_open = Path.open
        sizes = []

        class MeasuredReader:
            def __init__(self, stream):
                self.stream = stream

            def __enter__(self):
                return self

            def __exit__(self, *args):
                self.stream.close()

            def read(self, size):
                sizes.append(size)
                return self.stream.read(size)

        def tracked_open(path, *args, **kwargs):
            return MeasuredReader(original_open(path, *args, **kwargs))

        with patch.object(Path, "open", tracked_open):
            self.assertTrue(loader.authorize(self.key, route))
        self.assertGreater(len(sizes), 2)
        self.assertLessEqual(max(sizes), _HASH_CHUNK_BYTES)
        with patch(
            "app.modules.encyclopedia.services.guide_trusted_source_package._MAX_ROUTE_BYTES",
            len(raw) - 1,
        ):
            self.assertFalse(loader.authorize(self.key, route))
        self.file.write_bytes(raw[:-1] + b"\n")
        self.assertFalse(loader.authorize(self.key, route))

    def test_load_witness_cannot_change_installed_bytes(self):
        entry = self.write()
        original = self.file.read_bytes()

        def mutating_witness(*args):
            self.file.write_bytes(original + b" ")
            return self.witness(*args)

        loader = GuideTrustedSourcePackage(
            self.root, {self.key: entry},
            build_head_sha=TEST_HEAD, witness=mutating_witness,
        )
        with self.assertRaisesRegex(GuidePackageBlocked, "changed during attestation"):
            loader.load_route(self.key)
        self.assertEqual(loader._loaded, {})

    def test_failed_reload_revokes_previous_snapshot_even_after_file_restoration(self):
        entry = self.write()
        loader = self.loader(entry)
        route = loader.load_route(self.key)
        original = self.file.read_bytes()
        self.assertTrue(loader.authorize(self.key, route))
        self.file.write_bytes(original + b" ")
        with self.assertRaises(GuidePackageBlocked):
            loader.load_route(self.key)
        self.file.write_bytes(original)
        self.assertFalse(loader.authorize(self.key, route))
        self.assertTrue(loader.authorize(self.key, loader.load_route(self.key)))

    def test_authorization_witness_cannot_change_route_or_file(self):
        for target in ("route", "file"):
            with self.subTest(target=target):
                entry = self.write()
                original = self.file.read_bytes()
                route = None
                mutate = False

                def mutating_witness(*args):
                    if mutate:
                        if target == "route":
                            route["steps"][0]["title"] = "Unattested replacement"
                        else:
                            self.file.write_bytes(original + b" ")
                    return self.witness(*args)

                loader = GuideTrustedSourcePackage(
                    self.root, {self.key: entry},
                    build_head_sha=TEST_HEAD, witness=mutating_witness,
                )
                route = loader.load_route(self.key)
                self.assertTrue(loader.authorize(self.key, route))
                mutate = True
                self.assertFalse(loader.authorize(self.key, route))

    def test_installed_file_changes_revoke_existing_progress_permission(self):
        entry = self.write()
        loader = self.loader(entry)
        service = loader.factories(
            SimpleNamespace(), SimpleNamespace(), self.progress,
        )[self.key]()
        service.set_authorization_guard(loader.authorize)
        self.assertTrue(service.can_write_progress())
        self.file.write_bytes(self.file.read_bytes() + b" ")
        self.assertFalse(service.can_write_progress())
        service.set_page_checked("character:1", service.cards[0], 0, True)
        self.assertFalse((self.root / "progress.json").exists())

    def test_stale_code_head_and_unpinned_source_are_blocked(self):
        entry = self.write()
        with self.assertRaisesRegex(GuidePackageBlocked, "different app HEAD"):
            GuideTrustedSourcePackage(
                self.root, {self.key: entry},
                build_head_sha="b" * 40, witness=self.witness,
            )
        with self.assertRaisesRegex(GuidePackageBlocked, "pinned SHA-256"):
            GuidePackageEntry(
                self.key, self.file.name, "0" * 64,
                TEST_SOURCE, TEST_HEAD, "receipt",
            )
        with self.assertRaisesRegex(GuidePackageBlocked, "source SHA-256"):
            GuidePackageEntry(
                self.key, self.file.name, entry.sha256,
                "0" * 64, TEST_HEAD, "receipt",
            )
        with self.assertRaisesRegex(GuidePackageBlocked, "exact app Git HEAD"):
            GuidePackageEntry(
                self.key, self.file.name, entry.sha256,
                TEST_SOURCE, "0" * 40, "receipt",
            )

    def test_wrong_bytes_and_wrong_id_are_blocked_before_authorization(self):
        entry = self.write()
        loader = self.loader(entry)
        self.file.write_bytes(self.file.read_bytes() + b" ")
        with self.assertRaisesRegex(GuidePackageBlocked, "SHA-256 mismatch"):
            loader.load_route(self.key)
        self.assertEqual(self.witness_calls, [])
        other = _source_route("fictional-other")
        entry = self.write(route=other)
        with self.assertRaisesRegex(GuidePackageBlocked, "mismatched"):
            self.loader(entry).load_route(self.key)

    def test_absent_or_revoked_witness_cannot_be_replaced_by_source_claim(self):
        entry = self.write()
        with self.assertRaisesRegex(GuidePackageBlocked, "witness"):
            GuideTrustedSourcePackage(
                self.root, {self.key: entry},
                build_head_sha=TEST_HEAD, witness=None,
            )
        self.approved = False
        with self.assertRaisesRegex(GuidePackageBlocked, "certificate"):
            self.loader(entry).load_route(self.key)
        self.approved = True
        poisoned = dict(self.route, source_compliance="CERTIFIED")
        entry = self.write(route=poisoned)
        with self.assertRaisesRegex(GuidePackageBlocked, "Invalid"):
            self.loader(entry).load_route(self.key)

    def test_attested_file_with_forged_ui_projection_is_rejected(self):
        # A forged or lossy projected route must fail even when the supplied
        # synthetic witness approves its exact SHA. Metadata is not a proof.
        forged = copy.deepcopy(self.route)
        forged["steps"][0]["manual_title"] = "Injected UI text"
        entry = self.write(route=forged)
        with self.assertRaisesRegex(GuidePackageBlocked, "differs from authored source"):
            self.loader(entry).load_route(self.key)
        forged = copy.deepcopy(self.route)
        forged["steps"][0]["manual_sections"]["now"].clear()
        entry = self.write(route=forged)
        with self.assertRaisesRegex(GuidePackageBlocked, "differs from authored source"):
            self.loader(entry).load_route(self.key)

    def test_duplicate_json_keys_and_nonfinite_values_are_rejected(self):
        raw = (b'{"id":"source_guide:fictional-trusted",'
               b'"id":"source_guide:fictional-trusted",'
               b'"source_compliance":"NOT_CERTIFIED","steps":[]}')
        entry = self.write(raw=raw)
        with self.assertRaisesRegex(GuidePackageBlocked, "Duplicate"):
            self.loader(entry).load_route(self.key)
        raw = (b'{"id":"source_guide:fictional-trusted",'
               b'"source_compliance":"NOT_CERTIFIED",'
               b'"index":NaN,"steps":[]}')
        entry = self.write(raw=raw)
        with self.assertRaises(GuidePackageBlocked):
            self.loader(entry).load_route(self.key)

    def test_pathological_json_decode_failures_are_controlled_blocks(self):
        # Decoder recursion and numeric limits are untrusted-file failures,
        # not unhandled exceptions allowed to escape into the Qt event loop.
        deeply_nested = b"[" * 12000 + b"0" + b"]" * 12000
        entry = self.write(raw=deeply_nested)
        with self.assertRaisesRegex(
            GuidePackageBlocked, "Unable to read strict packaged Guide JSON",
        ):
            self.loader(entry).load_route(self.key)

        # Simulate a Python-version-dependent integer digit limit without
        # relying on the host interpreter's global JSON configuration.
        entry = self.write()
        with patch(
            "app.modules.encyclopedia.services.guide_trusted_source_package.json.loads",
            side_effect=ValueError("integer string conversion limit"),
        ):
            with self.assertRaisesRegex(
                GuidePackageBlocked, "Unable to read strict packaged Guide JSON",
            ):
                self.loader(entry).load_route(self.key)

    def test_traversal_wrong_root_and_duplicate_package_ownership_are_rejected(self):
        entry = self.write()
        with self.assertRaises(GuidePackageBlocked):
            GuidePackageEntry(self.key, "../other.json", entry.sha256, TEST_SOURCE, TEST_HEAD, "receipt")
        with self.assertRaises(GuidePackageBlocked):
            GuidePackageEntry(self.key, "folder/other.json", entry.sha256, TEST_SOURCE, TEST_HEAD, "receipt")
        with self.assertRaises(GuidePackageBlocked):
            GuidePackageEntry(self.key, self.file.name, "not-a-hash", TEST_SOURCE, TEST_HEAD, "receipt")
        with self.assertRaises(GuidePackageBlocked):
            GuideTrustedSourcePackage(
                self.root / "missing", {self.key: entry},
                build_head_sha=TEST_HEAD, witness=self.witness,
            )
        other = GuidePackageEntry(
            "source_guide:another-fictional", entry.filename.upper().removesuffix(".JSON") + ".json", entry.sha256,
            TEST_SOURCE, TEST_HEAD, "receipt",
        )
        with self.assertRaisesRegex(GuidePackageBlocked, "two Guide identities"):
            GuideTrustedSourcePackage(
                self.root, {self.key: entry, other.guide_id: other},
                build_head_sha=TEST_HEAD, witness=self.witness,
            )

    def test_windows_device_filenames_are_rejected_before_io(self):
        entry = self.write()
        for name in ("CON.json", "prn.json", "aux.data.json", "NUL.json",
                     "COM0.json", "com9.archive.json", "LPT1.json", "lpt9.json"):
            with self.subTest(name=name):
                document = self._registry_document(entry)
                document["guides"][0]["entry"]["filename"] = name
                with self.assertRaises(GuidePackageBlocked):
                    self._read_registry(document)
        for name in ("console.json", "COM10.json", "lpt-guide.json"):
            with self.subTest(name=name):
                GuidePackageEntry(self.key, name, entry.sha256, TEST_SOURCE,
                                  TEST_HEAD, "receipt")

    def test_nonregular_replacement_is_rejected_before_open(self):
        entry = self.write()
        loader = self.loader(entry)
        route = loader.load_route(self.key)
        self.file.unlink()
        self.file.mkdir()
        with patch.object(Path, "open", side_effect=AssertionError("nonregular file opened")):
            self.assertFalse(loader.authorize(self.key, route))

    def test_symlink_to_route_is_rejected(self):
        entry = self.write()
        original = self.root / "real.json"
        self.file.replace(original)
        try:
            self.file.symlink_to(original)
        except (OSError, NotImplementedError):
            self.skipTest("symlinks unavailable on this test platform")
        with self.assertRaisesRegex(GuidePackageBlocked, "redirected"):
            self.loader(entry).load_route(self.key)


if __name__ == "__main__":
    unittest.main()

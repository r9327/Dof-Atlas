"""Guide providers share one achievement-name lookup for links and steps."""

from __future__ import annotations

import unittest
from pathlib import Path
from types import SimpleNamespace

from app.modules.encyclopedia.models import GuideSection
from app.modules.encyclopedia.providers.guide_provider import GuideProvider
from app.modules.encyclopedia.providers.indexed_guide_provider import IndexedGuideProvider


class _Achievements:
    _loaded = True
    data_dir = Path(".")

    @staticmethod
    def get_by_id(achievement_id: int):
        return SimpleNamespace(id=42, name="Succès test") if int(achievement_id) == 42 else None


def _section(raw: dict) -> GuideSection:
    return GuideSection(id="s", title="", description="", order=1, steps=(), validation_errors=(), raw=raw)


def _provider(cls=GuideProvider):
    return cls(quest_provider=object(), achievement_provider=_Achievements(), dofus_item_provider=object())


class GuideAchievementNameLookupTests(unittest.TestCase):
    def test_indexed_provider_only_swaps_the_name_source(self) -> None:
        for name in ("_context_entities", "_resolve_entity"):
            assert name not in IndexedGuideProvider.__dict__
        assert "_achievement_name" in IndexedGuideProvider.__dict__


    def test_context_links_and_steps_use_the_same_lookup(self) -> None:
        class Renamed(GuideProvider):
            def _achievement_name(self, achievement_id: int) -> str | None:
                return "Index" if achievement_id == 7 else None

        provider = _provider(Renamed)
        refs, errors = provider._context_entities({"linked_achievement_ids": [7, 8]}, (_section({"linked_achievement_ids": [7]}),))
        assert [(ref.entity_id, ref.label) for ref in refs] == [(7, "Index")]
        assert errors == ["succes contextuel inexistant: 8"]

        ref, available, step_errors = provider._resolve_entity("achievement", 7, {"title": ""})
        assert (ref.label, available, step_errors) == ("Index", True, [])


    def test_base_and_indexed_providers_resolve_identically(self) -> None:
        for cls in (GuideProvider, IndexedGuideProvider):
            provider = _provider(cls)
            refs, errors = provider._context_entities({"linked_achievement_ids": [42, 99]}, ())
            assert [(ref.entity_type, ref.entity_id, ref.label) for ref in refs] == [("achievement", 42, "Succès test")]
            assert errors == ["succes contextuel inexistant: 99"]

            ok = provider._resolve_entity("achievement", 42, {"title": ""})
            missing = provider._resolve_entity("achievement", 99, {"title": "Titre"})
            absent = provider._resolve_entity("achievement", None, {"title": ""})
            assert (ok[0].label, ok[1], ok[2]) == ("Succès test", True, [])
            assert (missing[0].label, missing[1], missing[2]) == ("Titre", False, ["succes inexistant: 99"])
            assert absent == (None, False, ["entity_id absent pour achievement"])


if __name__ == "__main__":
    unittest.main()

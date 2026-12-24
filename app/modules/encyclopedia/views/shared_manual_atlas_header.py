"""Header of an Atlas guide: what to bring ("Ressources") and what to have done ("À faire").

Every row is a game ID, ticked per character. Quests and achievements follow the
shared progress; quantities use the shared counters; the rest is ticked here.
"""
from __future__ import annotations

from collections.abc import Callable
from typing import Any, NamedTuple

from PySide6.QtWidgets import QFrame, QHBoxLayout

from app.modules.encyclopedia.services.guide_atlas_route import source_runs
from app.ui.components import set_unity_progress_counts
from app.ui.guide_fields import AtlasGuideNote, AtlasGuideRichLine, AtlasGuideTick

UNKNOWN = "inconnu"
RESOURCES, TO_DO = "À préparer", "Prérequis"  # the two tabs the shared drawer already has
TAB_TITLES = {RESOURCES: "Ressources", TO_DO: "À faire"}


class Tick(NamedTuple):
    """One row ticked per character: by shared quest or achievement progress, else by hand."""

    runs: list[list[Any]]
    manual: str = ""
    quests: tuple[int, ...] = ()
    achievement: int = 0
    image: tuple[str, int, str] | None = None  # kind, game ID, name to copy


class AtlasGuideHeader:
    def __init__(self, view: Any, rich_label: Callable[[list[list[Any]], int], AtlasGuideRichLine]) -> None:
        self.view, self.service, self._rich_label = view, view.service, rich_label
        self._place = ""
        self._following = False
        self._tabs = {str(button.property("tabKey")): button for button in view.preparation_tab_group.buttons()}
        with_content = {RESOURCES: bool(self.service.material_rows() or self.resource_ticks()),
                        TO_DO: bool(self.to_do_ticks())}
        for tab, button in self._tabs.items():
            button.setVisible(with_content[tab])
        view.reading_header.set_metric_available("preparation", any(with_content.values()))
        view.preparation_button.setChecked(any(with_content.values()))
        done, total = self._count(TO_DO)
        first = TO_DO if done < total or not with_content[RESOURCES] else RESOURCES
        self._tabs[first].setChecked(True)
        view._preparation_tab_changed(first)
        view.global_details_button.toggled.connect(self._opened)

    # -- open or folded ---------------------------------------------------------
    def follow_page(self, page: range) -> None:
        """Open on the first page, folded after it, unless the reader chose otherwise."""
        place = "first" if page.start == 0 else "after"
        if place == self._place:
            return
        self._place = place
        self._following = True
        self.view.global_details_button.setChecked(self._choices().get(place, place == "first"))
        self._following = False

    def _opened(self, opened: bool) -> None:
        if self._following or not self._place:
            return
        self._choices()[self._place] = opened
        save = getattr(self.view.participant_service, "save_header_open", None)
        if callable(save):
            save(self._place, opened)

    def _choices(self) -> dict[str, bool]:
        if not hasattr(self, "_chosen"):
            saved = getattr(self.view.participant_service, "header_open", dict)
            self._chosen: dict[str, bool] = dict(saved())
        return self._chosen

    # -- counters ---------------------------------------------------------------
    def refresh_counts(self) -> None:
        """"Ressources 3/12" on each tab; the metric adds both up."""
        counts = {tab: self._count(tab) for tab in TAB_TITLES}
        for tab, (done, total) in counts.items():
            self._tabs[tab].setText(f"{TAB_TITLES[tab]} {done}/{total}")
        done, total = (sum(values) for values in zip(*counts.values(), strict=True))
        set_unity_progress_counts(self.view.preparation_bar, done, total)
        self.view.preparation_progress_label.setText(f"{done}/{total}")

    def _count(self, tab: str) -> tuple[int, int]:
        """Rows ready for every character taking part, out of all the rows of the tab."""
        keys = self.view.selected_participant_keys()
        ticks = self.resource_ticks() if tab == RESOURCES else self.to_do_ticks()
        rows = [all(self._ticked(key, tick) for key in keys) for tick in ticks]
        if tab == RESOURCES:
            owned = self.service.guide_progress.preparation_quantities_for_characters(keys, self.service.progress_id)
            rows += [all(owned[key].get(f"item:{row['item_id']}", 0) >= row["quantity"] for key in keys)
                     for row in self.service.material_rows()]
        return (sum(rows) if keys else 0), len(rows)

    # -- "Ressources": what has no counter of its own ----------------------------
    def resource_ticks(self) -> tuple[Tick, ...]:
        bring = self.service.header["preparation"]
        listed = {row["id"] for row in bring["items"]}
        rows = [Tick([[f"Quantité {UNKNOWN}e : "], [row["name"] or str(row["id"]), "item", row["id"]]],
                     f"objet-{row['id']}", image=("item", row["id"], row["name"] or str(row["id"])))
                for row in bring["items"] if not row["quantity"]]
        rows += [Tick([[f"Âme à capturer : {row['quantity']} × "], [row["name"], "monster", row["monster"]]],
                      f"ame-{row['monster']}", image=("monster", row["monster"], row["name"]))
                 for row in bring["soul_stones"]]
        for dungeon in bring["dungeons"]:
            for key in dungeon["keys"]:
                if key["id"] in listed or not key["name"]:
                    continue
                listed.add(key["id"])
                ring = " · ou ton trousseau de clefs" if dungeon["keyring"] else ""
                rows.append(Tick([[f"{key['quantity']} × "], [key["name"], "item", key["id"]],
                                  [f" par entrée{ring}"]], f"clef-{key['id']}", image=("item", key["id"], key["name"])))
        return tuple(rows)

    # -- "À faire": before starting the guide ------------------------------------
    def to_do_ticks(self) -> tuple[Tick, ...]:
        needs, bring = self.service.header["prerequisites"], self.service.header["preparation"]
        rows: list[Tick] = []
        if needs["level"]:
            rows.append(Tick([[f"Niveau requis par le jeu : {needs['level']['value']}"]], "niveau"))
        for row in needs["alignments"]:
            rank = f" rang {row['rank']}" if row["rank"] else ""
            rows.append(Tick([[f"Alignement {row['name']}{rank}"]], f"alignement-{row['side']}"))
        rows += [Tick([[f"Guide {row['title']}"]], f"guide-{row['id']}") for row in needs["guides"]]
        rows += [Tick([["Quête "], self._entity(row, "quest")], quests=(row["id"],)) for row in needs["quests"]]
        for row in needs["one_of"]:
            runs: list[list[Any]] = [["Une de ces quêtes : "]]
            for number, name in zip(row["quests"], row["names"], strict=True):
                runs += [self._entity({"id": number, "name": name}, "quest"), [", "]]
            rows.append(Tick(runs[:-1], quests=tuple(row["quests"])))
        rows += [Tick([["Succès "], self._entity(row, "achievement")], achievement=row["id"])
                 for row in needs["achievements"]]
        rows += [Tick([[f"Métier {row['name']} : pour fabriquer "], [row["item_name"], "item", row["item"]],
                       [f" (objet de niveau {row['level']})"]], f"metier-{row['id']}") for row in bring["jobs"]]
        for row in bring["dungeons"]:
            steps = ", ".join(map(str, row["steps"][:8]))
            rows.append(Tick([["Donjon "], [row["name"], "dungeon", row["id"]],
                              [f" · niveau {row['level'] or UNKNOWN} · étape {steps}"]], f"donjon-{row['id']}"))
        return tuple(rows)

    @staticmethod
    def _entity(row: dict[str, Any], role: str) -> list[Any]:
        return [row["name"], role, row["id"]] if row["name"] else [f"{row['id']} (nom {UNKNOWN})"]

    def level_note(self) -> str:
        """Both levels, side by side: what the guide advises and what the game demands."""
        needs, advised = self.service.header["prerequisites"], self.service.atlas_guide["level"]
        asked = needs["level"]["value"] if needs["level"] else None
        text = f"Niveau conseillé : {advised or UNKNOWN} · niveau requis par le jeu : {asked or 'aucun'}"
        hardest = needs["hardest_quest"]
        if hardest and hardest["level"] > (advised or 0):
            text += f" · quête la plus haute : {hardest['name'] or hardest['id']}, niveau {hardest['level']}"
        return text + "."

    def render_to_do(self) -> None:
        self._note(self.level_note())
        self.add_ticks(self.to_do_ticks())
        unread = self.service.header["prerequisites"]["unread"]
        if unread:
            self._note(f"Prérequis {UNKNOWN}s pour {len(unread)} quête(s) de ce guide : "
                       "le jeu ne les donne pas de façon lisible.")
        self.view.preparation_rows_layout.addStretch(1)

    # -- rows ---------------------------------------------------------------------
    def _note(self, text: str) -> None:
        self.view.preparation_rows_layout.addWidget(AtlasGuideNote(text))

    def add_ticks(self, ticks: tuple[Tick, ...]) -> None:
        names = {row.key: row.label for row in self.view.participant_service.available_characters()}
        keys = self.view.selected_participant_keys()
        for tick in ticks:
            frame = QFrame()
            frame.setObjectName("GuidePreparationRow")
            row = QHBoxLayout(frame)
            row.setContentsMargins(0, 0, 0, 0)
            if tick.image:
                kind, number, name = tick.image
                row.addWidget(self.view._copyable_preparation_item(name, "", number, image_kind=kind))
            row.addWidget(self._rich_label(tick.runs, 0), 1)
            for key in keys:
                box = AtlasGuideTick(names.get(key, "Personnage"))
                box.setChecked(self._ticked(key, tick))
                # One quest among several cannot be told apart by a single tick.
                box.setEnabled(self.service.can_write_progress() and len(tick.quests) < 2)
                box.toggled.connect(lambda checked, who=key, what=tick: self._set(who, what, bool(checked)))
                row.addWidget(box)
            self.view.preparation_rows_layout.addWidget(frame)

    def _manual_id(self, tick: Tick) -> str:
        return f"__ui:preparation_ready:{self.service.guide_id}:prerequis:{tick.manual}"

    def _ticked(self, key: str, tick: Tick) -> bool:
        if tick.quests:
            return any(self.service.quest_progress.is_quest_completed(key, quest) for quest in tick.quests)
        if tick.achievement:
            return bool(self.service.achievement_progress.is_achievement_completed(key, tick.achievement))
        return bool(self.service.manual_checked(key, self._manual_id(tick)))

    def _set(self, key: str, tick: Tick, checked: bool) -> None:
        if not self.service.can_write_progress() or key not in self.view.selected_participant_keys():
            return
        if tick.quests:
            self.service.quest_progress.set_quest_completed(key, tick.quests[0], checked)
            self.view.questProgressChanged.emit(tick.quests[0])
        elif tick.achievement:
            self.service.achievement_progress.set_achievement_completed(key, tick.achievement, checked)
        else:
            self.service.set_manual_checked(key, self._manual_id(tick), checked)
        self.refresh_counts()


__all__ = ["AtlasGuideHeader", "Tick"]

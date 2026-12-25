"""Header of an Atlas guide: "Ressources" to tick, "À faire" to read.

One tick per object, for all the characters taking part; its quantity is theirs
together. "À faire" is a plain list: what Atlas knows done for each of them is gray.
"""
from __future__ import annotations

from collections.abc import Callable
from typing import Any, NamedTuple

from PySide6.QtWidgets import QLabel

from app.modules.encyclopedia.services.guide_preparation_model import preparation_stock_presentation
from app.modules.encyclopedia.views.shared_manual_atlas_links import StepLinks
from app.ui.components import AtlasGuidePreparationRow, set_unity_progress_counts
from app.ui.guide_fields import AtlasGuideNote, AtlasGuideRichLine

UNKNOWN = "inconnu"
FIRST_PAGES = 5  # a list written there is for the whole guide
RESOURCES, TO_DO = "À préparer", "Prérequis"  # the two tabs the shared drawer already has
TAB_TITLES = {RESOURCES: "Ressources", TO_DO: "À faire"}


class Bring(NamedTuple):
    """One object the shared counters do not follow: a soul, a key, an unknown quantity."""

    text: str
    quantity: int | None  # for one character
    manual: str
    image: tuple[str, int, str]  # kind, game ID, name to copy


class Do(NamedTuple):
    """One line to read; quests, achievement or guide say whether Atlas knows it done."""

    runs: list[list[Any]]
    quests: tuple[int, ...] = ()
    achievement: int = 0
    guide: str = ""


class AtlasGuideHeader:
    def __init__(self, view: Any, rich_label: Callable[[list[list[Any]], StepLinks], AtlasGuideRichLine],
                 new_links: Callable[[], StepLinks]) -> None:
        self.view, self.service, self._rich_label, self._new_links = view, view.service, rich_label, new_links
        self._place = ""
        self._following = False
        self._tabs = {str(button.property("tabKey")): button for button in view.preparation_tab_group.buttons()}
        with_content = {RESOURCES: bool(self.service.material_rows() or self.others() or self._notes()), TO_DO: bool(self.to_do())}
        for tab, button in self._tabs.items():
            button.setText(TAB_TITLES[tab])
            button.setVisible(with_content[tab])
        view.reading_header.global_details_rows.hide()  # each portrait already says its character's progress
        view.reading_header.set_metric_available("preparation", any(with_content.values()))
        view.preparation_button.setChecked(any(with_content.values()))
        first = RESOURCES if with_content[RESOURCES] and all(map(self._known_done, self.to_do())) else TO_DO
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

    # -- "Ressources" --------------------------------------------------------------
    def refresh_counts(self) -> None:
        """"Ressources 3/12": the objects ready for everyone taking part."""
        done, total = self._count()
        self._tabs[RESOURCES].setText(f"{TAB_TITLES[RESOURCES]} {done}/{total}")
        set_unity_progress_counts(self.view.preparation_bar, done, total)
        self.view.preparation_progress_label.setText(f"{done}/{total}")

    def _count(self) -> tuple[int, int]:
        keys, materials, others = self.view.selected_participant_keys(), self.service.material_rows(), self.others()
        owned = self.service.guide_progress.preparation_quantities_for_characters(keys, self.service.progress_id)
        rows = [all(owned[key].get(f"item:{row['item_id']}", 0) >= row["quantity"] for key in keys) for row in materials]
        rows += [self._ready(row) for row in others]
        return (sum(rows) if keys else 0), len(rows)

    def others(self) -> tuple[Bring, ...]:
        bring = self.service.header["preparation"]
        listed = {row["id"] for row in bring["items"]}
        rows = [Bring(row["name"] or f"Objet {row['id']} (nom {UNKNOWN})", None, f"objet-{row['id']}",
                      ("item", row["id"], row["name"] or str(row["id"]))) for row in bring["items"] if not row["quantity"]]
        rows += [Bring(f"Âme de {row['name']}", row["quantity"], f"ame-{row['monster']}", ("monster", row["monster"], row["name"]))
                 for row in bring["soul_stones"]]
        for dungeon in bring["dungeons"]:
            for key in dungeon["keys"]:
                if key["id"] in listed or not key["name"]:
                    continue
                listed.add(key["id"])
                ring = " · ou ton trousseau de clefs" if dungeon["keyring"] else ""
                rows.append(Bring(f"{key['name']}, par entrée{ring}", key["quantity"], f"clef-{key['id']}", ("item", key["id"], key["name"])))
        return tuple(rows)

    def _notes(self) -> list[dict[str, Any]]:
        return self.service.header["preparation"]["notes"]

    def add_others(self, rows: tuple[Bring, ...]) -> None:
        """Same rows as the counted objects, then what the source adds about some of them."""
        team = self.view.selected_participant_keys()
        for row in rows:
            kind, number, name = row.image
            frame = AtlasGuidePreparationRow(
                row.text, quantity=None, participants=len(team), stock_formatter=preparation_stock_presentation,
                name_button=self.view._copyable_preparation_item(name, row.text, number, image_kind=kind))
            frame.status_label.hide()
            amount = frame.findChild(QLabel, "GuidePreparationQuantityPlaceholder")
            amount.setText(str(row.quantity * max(1, len(team))) if row.quantity else "?")
            amount.setToolTip("" if row.quantity else "Le guide ne dit pas combien")
            frame.ready_button.setToolTip("Valider l'objet pour les personnages sélectionnés")
            frame.ready_button.setChecked(self._ready(row))
            frame.ready_button.setEnabled(bool(team) and self.service.can_write_progress())
            frame.ready_button.toggled.connect(lambda checked, what=row, who=team: self._set_ready(what, checked, who))
            self.view.preparation_rows_layout.addWidget(frame)
        links = self._new_links()
        for note in self._notes():
            self._line(note["t"], links, note["step"])

    def _manual_id(self, row: Bring) -> str:
        return f"__ui:preparation_ready:{self.service.guide_id}:prerequis:{row.manual}"

    def _ready(self, row: Bring) -> bool:
        keys = self.view.selected_participant_keys()
        return bool(keys) and all(self.service.manual_checked(key, self._manual_id(row)) for key in keys)

    def _set_ready(self, row: Bring, checked: bool, team: tuple[str, ...]) -> None:
        if self.service.can_write_progress() and team == self.view.selected_participant_keys():
            for key in team:
                self.service.set_manual_checked(key, self._manual_id(row), checked)
        self.refresh_counts()

    # -- "À faire" -----------------------------------------------------------------
    def to_do(self) -> tuple[Do, ...]:
        needs, bring = self.service.header["prerequisites"], self.service.header["preparation"]
        rows: list[Do] = []
        for row in needs["alignments"]:
            rank = f" rang {row['rank']}" if row["rank"] else ""
            rows.append(Do([[f"Alignement {row['name']}{rank}"]]))
        rows += [Do([["Guide "], [row["title"], "guide", row["id"]]], guide=row["id"]) for row in needs["guides"]]
        rows += [Do([["Quête "], self._entity(row, "quest")], quests=(row["id"],)) for row in needs["quests"]]
        for row in needs["one_of"]:
            runs: list[list[Any]] = [["Une de ces quêtes : "]]
            for number, name in zip(row["quests"], row["names"], strict=True):
                runs += [self._entity({"id": number, "name": name}, "quest"), [", "]]
            rows.append(Do(runs[:-1], quests=tuple(row["quests"])))
        rows += [Do([["Succès "], self._entity(row, "achievement")], achievement=row["id"]) for row in needs["achievements"]]
        rows += [Do([[f"Métier {row['name']} : pour fabriquer "], [row["item_name"], "item", row["item"]],
                     [f" (objet de niveau {row['level']})"]]) for row in bring["jobs"]]
        for row in bring["dungeons"]:
            steps = [run for step in row["steps"][:8] for run in ([str(step), "step", step], [", "])]
            rows.append(Do([["Donjon "], [row["name"], "dungeon", row["id"]],
                            [f" · niveau {row['level'] or UNKNOWN} · étape "], *steps[:-1]]))
        return (*rows, *(Do(self._from_step(row["t"], row["step"]), quests=self._only_quest(row["t"])) for row in needs["told"]))

    @staticmethod
    def _entity(row: dict[str, Any], role: str) -> list[Any]:
        return [row["name"], role, row["id"]] if row["name"] else [f"{row['id']} (nom {UNKNOWN})"]

    @staticmethod
    def _only_quest(runs: list[list[Any]]) -> tuple[int, ...]:
        """The quest a line of the guide asks for, when it asks for nothing else."""
        named = [run[2] for run in runs if len(run) == 3 and run[1] == "quest"]
        return tuple(named) if len(named) == 1 and "guide «" not in "".join(run[0] for run in runs) else ()

    def _known_done(self, row: Do) -> bool:
        keys = self.view.selected_participant_keys()
        return bool(keys) and all(self._done_by(key, row) for key in keys)

    def _done_by(self, key: str, row: Do) -> bool:
        if row.quests:
            return any(self.service.quest_progress.is_quest_completed(key, quest) for quest in row.quests)
        if row.achievement:
            return bool(self.service.achievement_progress.is_achievement_completed(key, row.achievement))
        return bool(row.guide) and self.service.guide_done(key, row.guide)

    def level_note(self) -> str:
        """Both levels, side by side: what the guide advises and what the game demands."""
        needs = self.service.header["prerequisites"]
        asked = needs["level"]["value"] if needs["level"] else None
        text = f"Niveau conseillé : {needs['advised'] or UNKNOWN} · niveau requis par le jeu : {asked or 'aucun'}"
        hardest = needs["hardest_quest"]
        if hardest and hardest["level"] > (needs["advised"] or 0):
            text += f" · quête la plus haute : {hardest['name'] or hardest['id']}, niveau {hardest['level']}"
        return text + "."

    def render_to_do(self) -> None:
        self._note(self.level_note())
        links = self._new_links()
        for row in self.to_do():
            self._line(row.runs, links, done=self._known_done(row))
        unread = self.service.header["prerequisites"]["unread"]
        if unread:
            self._note(f"Prérequis {UNKNOWN}s pour {len(unread)} quête(s) de ce guide : "
                       "le jeu ne les donne pas de façon lisible.")
        self.view.preparation_rows_layout.addStretch(1)

    # -- rows ---------------------------------------------------------------------
    def _note(self, text: str) -> None:
        self.view.preparation_rows_layout.addWidget(AtlasGuideNote(text))

    @staticmethod
    def _from_step(runs: list[list[Any]], step: int) -> list[list[Any]]:
        return runs if step <= FIRST_PAGES else [["Pour l'"], [f"étape {step}", "step", step], [" : "], *runs]

    def _line(self, runs: list[list[Any]], links: StepLinks, step: int = 0, *, done: bool = False) -> None:
        runs = self._from_step(runs, step)
        if not done:
            self.view.preparation_rows_layout.addWidget(self._rich_label(runs, links))
            return
        gray = AtlasGuideNote("".join(run[0] for run in runs))
        gray.setToolTip("Déjà fait")
        self.view.preparation_rows_layout.addWidget(gray)


__all__ = ["AtlasGuideHeader", "Bring", "Do"]

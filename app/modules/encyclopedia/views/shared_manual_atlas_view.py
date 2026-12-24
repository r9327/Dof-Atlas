"""What the shared reader adds on an Atlas guide: header by ID, marks, own words."""
from __future__ import annotations

from typing import Any

from PySide6.QtCore import QSignalBlocker, Qt
from PySide6.QtWidgets import QCheckBox, QFrame, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from app.modules.encyclopedia.services.guide_atlas_route import source_runs
from app.modules.encyclopedia.views.shared_manual_atlas_edit import StepEditor
from app.modules.encyclopedia.views.shared_manual_card_text import SourceTextCard
from app.ui.components import AtlasButton
from app.ui.unity_palette import UNITY_GUIDE_READING_METRICS_PX as GUIDE_READING_METRICS

UNKNOWN = "inconnu"


class AtlasGuideTools:
    """Three buttons under the sheet title, and the Atlas header; the reader stays the shared one."""

    def __init__(self, view: Any) -> None:
        self.view, self.service = view, view.service
        self._editing = self._listing_captures = False
        self.step_editor: StepEditor | None = None

    def build_bar(self) -> QWidget:
        bar = QFrame(self.view)
        bar.setObjectName("GuideAtlasReviewBar")
        row = QHBoxLayout(bar)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(GUIDE_READING_METRICS["row_spacing"])
        self.review_button = AtlasButton("", size="compact")
        self.review_button.setToolTip("Aller à la prochaine étape qui porte un * à modifier")
        self.review_button.clicked.connect(lambda _checked=False: self.show_next_to_review())
        self.captures_button = AtlasButton("", size="compact")
        self.captures_button.setCheckable(True)
        self.captures_button.toggled.connect(self._captures_toggled)
        self.edit_button = AtlasButton("Modifier cette étape", size="compact")
        self.edit_button.setCheckable(True)
        self.edit_button.toggled.connect(self._edit_toggled)
        for button in (self.review_button, self.captures_button, self.edit_button):
            row.addWidget(button)
        row.addStretch(1)
        self._refresh_review_bar()
        return bar

    # -- marks, editor and captures --------------------------------------------
    def _refresh_review_bar(self) -> None:
        count, captures = self.service.lines_to_review(), len(self.service.captures_to_do())
        self.review_button.setText(f"* {count} à modifier" if count else "Rien à modifier")
        self.review_button.setEnabled(bool(count))
        self.captures_button.setText(f"Captures à faire · {captures}")
        self.captures_button.setEnabled(bool(captures) or self._listing_captures)

    def show_next_to_review(self) -> None:
        """The next marked step after this one, then the first of the guide."""
        steps = self.service.steps_to_review()
        if steps:
            self.view._show_index(next((index for index in steps if index > self.view.view_index), steps[0]))

    def _edit_toggled(self, opened: bool) -> None:
        self._editing = opened
        self.view._render_window()

    def _captures_toggled(self, opened: bool) -> None:
        self._listing_captures = opened
        self.view._render_window(reset_scroll=True)

    def _line_saved(self) -> None:
        self._refresh_review_bar()
        self.view._render_window()

    def after_render(self) -> None:
        """Put the open panels around the sheet the reader has just drawn."""
        layout = self.view.cards_layout
        if self._listing_captures:
            layout.insertWidget(0, self._captures_panel())
        if self._editing:
            # The last row of the layout is its stretch.
            self.step_editor = StepEditor(self.service, self.view.view_index, self._line_saved, self.view.content)
            layout.insertWidget(layout.count() - 1, self.step_editor)

    def _captures_panel(self) -> QFrame:
        """In route order: which step, which position to copy, what to show."""
        panel = QFrame(self.view.content)
        panel.setObjectName("GuideAtlasCaptures")
        layout = QVBoxLayout(panel)
        for index, view in self.service.captures_to_do():
            step = self.service.atlas_guide["steps"][index]
            place = [["[{},{}]".format(*step["at"]), "position"]] if step["at"] else [["position inconnue"]]
            row = QHBoxLayout()
            layout.addLayout(row)
            go = AtlasButton(f"Étape {step['n']}", size="compact")
            go.clicked.connect(lambda _checked=False, target=index: self._open_capture_step(target))
            row.addWidget(go)
            row.addWidget(self._rich_label([*place, [" · À montrer : "], *view.runs], index), 1)
        return panel

    def _open_capture_step(self, index: int) -> None:
        with QSignalBlocker(self.captures_button), QSignalBlocker(self.edit_button):
            self.captures_button.setChecked(False)
            self.edit_button.setChecked(True)
        self._listing_captures, self._editing = False, True
        self.view._show_index(index)

    def _rich_label(self, runs: list[list[Any]], index: int) -> QLabel:
        label = QLabel()
        label.setObjectName("GuideManualLine")
        label.setTextFormat(Qt.RichText)
        label.setTextInteractionFlags(Qt.TextBrowserInteraction)
        label.setOpenExternalLinks(False)
        label.setWordWrap(True)
        label.setText(SourceTextCard._source_rich_markup(
            source_runs(runs), local_entity_links=callable(self.view.navigate_entity)))
        label.linkActivated.connect(lambda href: self.view._open_source_requirement_link(href, index))
        return label

    # -- header: prerequisites, ticked per character ---------------------------
    def render_prerequisites(self) -> None:
        needs = self.service.header["prerequisites"]
        if needs["level"]:
            self._add_prerequisite([[f"Niveau {needs['level']['value']}"]], "niveau")
        for row in needs["alignments"]:
            rank = f" rang {row['rank']}" if row["rank"] else ""
            self._add_prerequisite([[f"Alignement {row['name']}{rank}"]], f"alignement-{row['side']}")
        for row in needs["guides"]:
            self._add_prerequisite([[f"Guide {row['title']}"]], f"guide-{row['id']}")
        for row in needs["quests"]:
            self._add_prerequisite([["Quête "], self._entity(row, "quest")], quests=(row["id"],))
        for row in needs["one_of"]:
            runs: list[list[Any]] = [["Une de ces quêtes : "]]
            for number, name in zip(row["quests"], row["names"], strict=True):
                runs += [self._entity({"id": number, "name": name}, "quest"), [", "]]
            self._add_prerequisite(runs[:-1], quests=tuple(row["quests"]))
        for row in needs["achievements"]:
            self._add_prerequisite([["Succès "], self._entity(row, "achievement")], achievement=row["id"])
        if needs["unread"]:
            self._add_header_note(f"Prérequis {UNKNOWN}s pour {len(needs['unread'])} quête(s) de ce guide : "
                                  "le jeu ne les donne pas de façon lisible.")
        if not any(needs[key] for key in needs):
            self._add_header_note("Aucun prérequis connu.")
        self.view.preparation_rows_layout.addStretch(1)

    @staticmethod
    def _entity(row: dict[str, Any], role: str) -> list[Any]:
        return [row["name"], role, row["id"]] if row["name"] else [f"{row['id']} (nom {UNKNOWN})"]

    def _prerequisite_done(self, key: str, manual: str, quests: tuple[int, ...], achievement: int) -> bool:
        if quests:
            return any(self.service.quest_progress.is_quest_completed(key, quest) for quest in quests)
        if achievement:
            return bool(self.service.achievement_progress.is_achievement_completed(key, achievement))
        return bool(self.service.manual_checked(key, manual))

    def _add_prerequisite(self, runs: list[list[Any]], manual: str = "", *, quests: tuple[int, ...] = (),
                          achievement: int = 0) -> None:
        """Quests and achievements follow the shared progress; the rest is ticked here."""
        manual = f"__ui:preparation_ready:{self.service.guide_id}:prerequis:{manual}" if manual else ""
        frame = QFrame()
        frame.setObjectName("GuidePreparationRow")
        row = QHBoxLayout(frame)
        row.addWidget(self._rich_label(runs, 0), 1)
        names = {character.key: character.label for character in self.view.participant_service.available_characters()}
        for key in self.view.selected_participant_keys():
            box = QCheckBox(names.get(key, "Personnage"))
            box.setObjectName("GuidePreparationReady")
            box.setChecked(self._prerequisite_done(key, manual, quests, achievement))
            # One quest among several cannot be told apart by a single tick.
            box.setEnabled(self.service.can_write_progress() and len(quests) < 2)
            box.toggled.connect(lambda checked, who=key: self._set_prerequisite(
                who, bool(checked), manual, quests, achievement))
            row.addWidget(box)
        self.view.preparation_rows_layout.addWidget(frame)

    def _set_prerequisite(self, key: str, checked: bool, manual: str, quests: tuple[int, ...],
                          achievement: int) -> None:
        if not self.service.can_write_progress():
            return
        if quests:
            self.service.quest_progress.set_quest_completed(key, quests[0], checked)
            self.view.questProgressChanged.emit(quests[0])
        elif achievement:
            self.service.achievement_progress.set_achievement_completed(key, achievement, checked)
        else:
            self.service.set_manual_checked(key, manual, checked)

    # -- header: everything to prepare besides the objects ----------------------
    def preparation_notes(self) -> tuple[Any, ...]:
        bring = self.service.header["preparation"]
        team = max(1, len(self.view.selected_participant_keys()))
        notes: list[tuple[int, list[list[Any]]]] = []
        for row in bring["items"]:
            if row["quantity"] is None:
                notes.append((row["step"], [[f"Quantité {UNKNOWN}e : "], [row["name"] or str(row["id"]), "item"]]))
        for row in bring["soul_stones"]:
            notes.append((row["step"], [[f"Pierre d'âme : {row['quantity'] * team} × "],
                                        [row["name"], "monster", row["monster"]]]))
        for row in bring["dungeons"]:
            steps = ", ".join(map(str, row["steps"][:8]))
            notes.append((row["steps"][0], [["Donjon "], [row["name"], "dungeon", row["id"]],
                                            [f" · niveau {row['level'] or UNKNOWN} · étape {steps}"]]))
        for row in bring["monsters"]:
            where = f" · {', '.join(row['zones'])}" if row["zones"] else ""
            notes.append((row["step"], [[f"À combattre : {row['quantity'] * team} × "],
                                        [row["name"], "monster", row["id"]], [where or " "]]))
        for row in bring["jobs"]:
            notes.append((1, [[f"Métier {row['name']} : pour fabriquer "],
                              [row["item_name"], "item", row["item"]], [f" (objet de niveau {row['level']})"]]))
        return tuple((step - 1, source_runs(runs)) for step, runs in notes)

    def _add_header_note(self, text: str) -> None:
        note = QLabel(text)
        note.setObjectName("GuidePreparationEmpty")
        note.setWordWrap(True)
        self.view.preparation_rows_layout.addWidget(note)


__all__ = ["AtlasGuideTools"]

"""Clickable rows and foldable sections of an opened guide."""
from __future__ import annotations

from collections.abc import Callable, Iterable
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QToolButton,
    QVBoxLayout,
    QWidget,
)
from app.modules.encyclopedia.models import GuideStep
from app.modules.encyclopedia.services import (
    ProgressCount,
)
from app.modules.encyclopedia.widgets.dashboard import CollapsedColumnRail
from app.ui.components import (
    atlas_guide_state_marker,
)
from app.modules.encyclopedia.views.guide_detail_widgets import hidden_label
from app.modules.encyclopedia.views.guide_titles import _progress_state


class QuestLine(QFrame):
    selected = Signal(int)
    completionToggled = Signal(int, bool)

    def __init__(
        self,
        step: GuideStep,
        active: bool = False,
        compact: bool = False,
        activity_keys: Iterable[str] = (),
        row_number: int = 0,
        completed: bool | None = None,
        level_text: str = "",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)

        self.step = step
        self.active = bool(active)
        self.compact = bool(compact)
        self.completed = bool(completed)

        _ = activity_keys
        _ = row_number

        unavailable = not step.available

        self.setObjectName(
            "GuideQuestLineUnavailable"
            if unavailable
            else "GuideQuestLineActive"
            if active
            else "GuideQuestLine"
        )

        self.setProperty(
            "state",
            "done" if self.completed else "todo",
        )

        self.setCursor(
            Qt.PointingHandCursor
            if (
                step.step_type == "quest"
                and step.entity_id is not None
                and step.available
            )
            else Qt.ArrowCursor
        )

        self.setToolTip(step.display_title)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(
            8 if compact else 10,
            5,
            8 if compact else 10,
            5,
        )
        layout.setSpacing(8)

        title = QLabel(step.display_title)
        title.setObjectName("GuideQuestLineTitle")
        title.setProperty(
            "state",
            "done" if self.completed else "todo",
        )
        title.setWordWrap(step.step_type != "quest")
        title.setAttribute(
            Qt.WA_TransparentForMouseEvents,
            True,
        )
        layout.addWidget(title, 1)

        if level_text:
            level = QLabel(level_text)
            level.setObjectName("GuideQuestLevel")
            level.setAlignment(
                Qt.AlignRight | Qt.AlignVCenter
            )
            level.setAttribute(
                Qt.WA_TransparentForMouseEvents,
                True,
            )
            layout.addWidget(level)

        if (
            step.step_type == "quest"
            and step.entity_id is not None
        ):
            marker = QToolButton()
            marker.setObjectName("GuideQuestState")
            marker.setText(
                "\u2713"
                if self.completed
                else "\u25cb"
            )
            marker.setProperty(
                "state",
                "done" if self.completed else "todo",
            )
            marker.setFixedSize(22, 22)
            marker.setCursor(Qt.PointingHandCursor)
            marker.setFocusPolicy(Qt.NoFocus)
            marker.clicked.connect(
                self._toggle_completion
            )
            layout.addWidget(marker)

    def _toggle_completion(self) -> None:
        if (
            self.step.step_type == "quest"
            and self.step.entity_id is not None
        ):
            self.completionToggled.emit(
                int(self.step.entity_id),
                not self.completed,
            )

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if (
            event.button() == Qt.LeftButton
            and self.step.step_type == "quest"
            and self.step.entity_id is not None
            and self.step.available
        ):
            self.selected.emit(
                int(self.step.entity_id)
            )
            event.accept()
            return

        super().mouseReleaseEvent(event)


class GuideStructureRow(QFrame):
    selected = Signal(str)
    completionToggled = Signal(object, bool)

    def __init__(
        self,
        title: str,
        series_id: str,
        level: int,
        progress: ProgressCount,
        active: bool,
        quest_ids: Iterable[int] = (),
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)

        self.series_id = series_id
        self.clickable = bool(series_id)

        self.quest_ids = tuple(
            dict.fromkeys(
                int(value)
                for value in quest_ids
            )
        )

        state = _progress_state(progress)

        self.setObjectName(
            "GuideTreeRowActive"
            if active
            else "GuideTreeRow"
        )
        self.setProperty("state", state)

        self.setCursor(
            Qt.PointingHandCursor
            if self.clickable
            else Qt.ArrowCursor
        )

        self.setAttribute(Qt.WA_Hover, True)
        self.setMinimumHeight(
            24 if level else 28
        )
        self.setMaximumHeight(32)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(
            8 + level * 14,
            3,
            8,
            3,
        )
        layout.setSpacing(7)

        text = QLabel(title)
        text.setObjectName(
            "GuideTreePartText"
            if level == 0
            else "GuideTreeChildText"
        )
        text.setProperty("state", state)
        text.setWordWrap(False)
        text.setAttribute(
            Qt.WA_TransparentForMouseEvents,
            True,
        )
        layout.addWidget(text, 1)

        marker = QToolButton()
        marker.setObjectName("GuideTreeStateButton")
        marker.setProperty("state", state)
        marker.setText(
            "\u2713"
            if progress.is_complete
            else "\u25cf"
            if progress.completed
            else "\u25cb"
        )
        marker.setFixedSize(20, 20)
        marker.setFocusPolicy(Qt.NoFocus)

        marker.setEnabled(bool(self.quest_ids))
        marker.setCursor(
            Qt.PointingHandCursor
            if self.quest_ids
            else Qt.ArrowCursor
        )

        marker.setToolTip(
            "Annuler cette etape"
            if progress.is_complete
            else "Valider cette etape"
        )

        marker.clicked.connect(
            lambda: self.completionToggled.emit(
                self.quest_ids,
                not progress.is_complete,
            )
        )

        layout.addWidget(marker)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if (
            event.button() == Qt.LeftButton
            and self.clickable
        ):
            self.selected.emit(self.series_id)
            event.accept()
            return

        super().mouseReleaseEvent(event)


class GuideSeriesSummaryRow(QFrame):
    selected = Signal(str)

    def __init__(
        self,
        title: str,
        series_id: str,
        progress_text: str,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.series_id = series_id
        self.setObjectName("GuideSeriesSummaryRow")
        self.setCursor(Qt.PointingHandCursor)
        self.setAttribute(Qt.WA_Hover, True)
        self.setMinimumHeight(30)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 5, 10, 5)
        layout.setSpacing(8)

        label = QLabel(title)
        label.setObjectName("GuideSeriesSummaryTitle")
        label.setWordWrap(False)
        label.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        layout.addWidget(label, 1)

        progress = QLabel(progress_text)
        progress.setObjectName("GuideSeriesSummaryProgress")
        progress.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        progress.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        layout.addWidget(progress)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.LeftButton:
            self.selected.emit(self.series_id)
            event.accept()
            return
        super().mouseReleaseEvent(event)


class GuideCollapsedStepsRail(CollapsedColumnRail):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__("Afficher les \u00e9tapes", parent)


class CollapsibleInfoSection(QFrame):
    toggled = Signal(bool)

    def __init__(
        self,
        title: str,
        status_text: str,
        state: str,
        expanded: bool,
        widgets: list[QWidget] | Callable[[], list[QWidget]],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.expanded = bool(expanded)
        self.setObjectName("GuideCollapsibleSection")
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 8, 0, 8)
        root.setSpacing(6)
        if title == "PRÉREQUIS":
            root.addWidget(hidden_label("Prérequis"))

        header = QFrame()
        header.setObjectName("GuideCollapsibleHeader")
        header.setCursor(Qt.PointingHandCursor)
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(0, 0, 0, 0)
        header_layout.setSpacing(6)
        marker = atlas_guide_state_marker(state if state in {"done", "partial"} else "todo")
        header_layout.addWidget(marker)
        title_label = QLabel(title)
        title_label.setObjectName("GuideInfoSectionTitle")
        header_layout.addWidget(title_label, 1)
        status = QLabel(status_text)
        status.setObjectName("GuideProgressText")
        status.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        header_layout.addWidget(status)
        self.chevron = QToolButton()
        self.chevron.setObjectName("GuideChevronButton")
        self.chevron.setFixedSize(24, 24)
        self.chevron.setCursor(Qt.PointingHandCursor)
        self.chevron.setFocusPolicy(Qt.NoFocus)
        self.chevron.clicked.connect(self._toggle)
        header_layout.addWidget(self.chevron)
        header.mouseReleaseEvent = self._header_clicked  # type: ignore[method-assign]
        root.addWidget(header)

        self.body = QWidget()
        self.body.setObjectName("GuideCollapsibleBody")
        body_layout = QVBoxLayout(self.body)
        body_layout.setContentsMargins(0, 0, 0, 0)
        body_layout.setSpacing(6)
        # Collapsed prerequisite sections need only their count/header.
        # Materialize their potentially large Qt widget trees on first open.
        self._body_widgets_factory = widgets if callable(widgets) else None
        self._body_initialized = not callable(widgets)
        if not callable(widgets):
            for widget in widgets:
                body_layout.addWidget(widget)
        root.addWidget(self.body)
        self.set_expanded(self.expanded)

    def _header_clicked(self, event: QMouseEvent) -> None:
        if event.button() == Qt.LeftButton:
            self._toggle()
            event.accept()

    def _toggle(self) -> None:
        self.set_expanded(not self.expanded)
        self.toggled.emit(self.expanded)

    def set_expanded(self, expanded: bool) -> None:
        self.expanded = bool(expanded)
        if self.expanded and not self._body_initialized:
            factory = self._body_widgets_factory
            if factory is not None:
                # Build only once. Preserve existing row navigation/signals.
                self._body_initialized = True
                self._body_widgets_factory = None
                layout = self.body.layout()
                for widget in factory():
                    layout.addWidget(widget)
        self.body.setVisible(self.expanded)
        self.chevron.setText("▲" if self.expanded else "▼")
        self.chevron.setToolTip(
            "Replier la section"
            if self.expanded
            else "Déplier la section"
        )

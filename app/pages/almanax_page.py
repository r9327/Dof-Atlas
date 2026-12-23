"""Almanax calendar page, built without the shell.

The page owns its widgets and only talks to the outside through two callbacks.
``load_selected_day()`` sends the first request once the owner can route replies:
``request_day(day_key, refresh=...)`` (the shell's lazy ``AlmanaxDataService``)
and ``go_home()``. Data arrives through ``show_day``/``show_item_icon``/
``show_unavailable``; a reply for a date that is no longer selected is ignored.
Calendar rules (local date, cache, offline) stay in the service.
"""
from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QDate, Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QCalendarWidget, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from app.core.numbers import format_grouped_int
from app.ui.components import (
    AtlasBreadcrumb, AtlasButton, AtlasPageTitle, AtlasStatusBadge,
    apply_unity_calendar_weekdays,
)
from app.ui.unity_skin import apply_unity_panel_shadow

DayRequest = Callable[..., None]


def day_key_of(date: QDate) -> str:
    return date.toString("yyyy-MM-dd")


class AlmanaxPage(QWidget):
    """Browse sourced Almanax offerings, including future calendar dates."""

    def __init__(self, request_day: DayRequest, go_home: Callable[[], None],
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._request_day = request_day
        self.setObjectName("AlmanaxPage")
        self.setProperty("atlasUnityPage", True)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 16, 24, 24)
        layout.setSpacing(12)
        breadcrumb = AtlasBreadcrumb(compact=True)
        breadcrumb_home = AtlasButton("Accueil", variant="guide_breadcrumb")
        breadcrumb_home.clicked.connect(lambda: go_home())
        breadcrumb.row.addWidget(breadcrumb_home)
        breadcrumb.add_separator()
        breadcrumb.add_current("Almanax")
        apply_unity_panel_shadow(breadcrumb)
        layout.addWidget(breadcrumb)
        layout.addWidget(AtlasPageTitle("Almanax"))
        self.status_badge = AtlasStatusBadge("Chargement des données…", state="neutral")
        layout.addWidget(self.status_badge, 0, Qt.AlignLeft)

        self.calendar = calendar = QCalendarWidget(self)
        calendar.setObjectName("AlmanaxCalendar")
        calendar.setFirstDayOfWeek(Qt.Monday)
        apply_unity_calendar_weekdays(calendar)
        calendar.setVerticalHeaderFormat(QCalendarWidget.NoVerticalHeader)
        calendar.setGridVisible(True)
        calendar.setSelectedDate(QDate.currentDate())
        calendar.setMaximumWidth(680)
        apply_unity_panel_shadow(calendar)
        layout.addWidget(calendar, 0, Qt.AlignHCenter)

        day_nav = QHBoxLayout()
        day_nav.setContentsMargins(0, 0, 0, 0)
        day_nav.addStretch()
        for text, name, target in (
            ("‹ Jour précédent", "AlmanaxPreviousDayButton",
             lambda: calendar.selectedDate().addDays(-1)),
            ("Aujourd’hui", "AlmanaxTodayButton", QDate.currentDate),
            ("Jour suivant ›", "AlmanaxNextDayButton",
             lambda: calendar.selectedDate().addDays(1)),
        ):
            button = AtlasButton(text, variant="secondary")
            button.setObjectName(name)
            button.clicked.connect(lambda _=False, t=target: calendar.setSelectedDate(t()))
            day_nav.addWidget(button)
        day_nav.addStretch()
        layout.addLayout(day_nav)

        self.selected_date_label = QLabel(self)
        self.selected_date_label.setObjectName("AlmanaxSelectedDate")
        self.selected_date_label.setAlignment(Qt.AlignCenter)
        layout.addWidget(self.selected_date_label)
        self.offering_icon = QLabel(self)
        self.offering_icon.setObjectName("AlmanaxOfferingIcon")
        self.offering_icon.setFixedSize(64, 64)
        self.offering_icon.setAlignment(Qt.AlignCenter)
        self.offering_icon.hide()
        layout.addWidget(self.offering_icon, 0, Qt.AlignHCenter)
        self.day_detail = QLabel("Chargement de l'offrande et du bonus…", self)
        self.day_detail.setObjectName("AlmanaxDayDetails")
        self.day_detail.setWordWrap(True)
        self.day_detail.setAlignment(Qt.AlignCenter)
        self.day_detail.setTextInteractionFlags(Qt.TextSelectableByMouse)
        layout.addWidget(self.day_detail)

        source = QLabel("Source : Dofusdude · Dofus 3 · données communautaires", self)
        source.setObjectName("MutedLabel")
        source.setAlignment(Qt.AlignCenter)
        layout.addWidget(source)

        refresh_button = AtlasButton("Actualiser", variant="secondary")
        refresh_button.setObjectName("AlmanaxRefreshButton")
        refresh_button.clicked.connect(
            lambda: self._request_day(self.selected_day_key(), refresh=True)
        )
        layout.addWidget(refresh_button, 0, Qt.AlignHCenter)

        calendar.selectionChanged.connect(self.load_selected_day)
        self._show_loading()
        layout.addStretch(1)

    def selected_day_key(self) -> str:
        return day_key_of(self.calendar.selectedDate())

    def load_selected_day(self) -> None:
        """Request the selected day. A cached day may answer synchronously, so
        the owner must be able to route replies to this page before calling."""
        self._show_loading()
        self._request_day(self.selected_day_key())

    def _show_loading(self) -> None:
        self.selected_date_label.setText(
            self.calendar.selectedDate().toString("dddd d MMMM yyyy")
        )
        self.status_badge.setText("Chargement des données…")
        self.status_badge.set_state("neutral")
        self.day_detail.setText("Recherche des données pour le jour sélectionné…")
        self._clear_icon()

    def _clear_icon(self) -> None:
        self.offering_icon.clear()
        self.offering_icon.hide()

    def show_day(self, day_key: str, day: object, cached: bool) -> None:
        if day_key != self.selected_day_key():
            return
        offering = str(getattr(day, "offering", "") or "")
        quantity = int(getattr(day, "quantity", 0) or 0)
        bonus = str(getattr(day, "bonus", "") or "")
        category = str(getattr(day, "bonus_type", "") or "")
        reward = int(getattr(day, "reward_kamas", 0) or 0)
        rows = [
            f"Offrande : {format_grouped_int(quantity)} × {offering}" if offering
            else "Offrande non renseignée par la source",
            f"Bonus : {bonus}" if bonus else "Bonus non renseigné par la source",
        ]
        if category:
            rows.append(f"Catégorie : {category}")
        if reward > 0:
            rows.append(f"Récompense : {format_grouped_int(reward)} kamas")
        self.day_detail.setText("\n".join(rows))
        self.status_badge.setText("Dofusdude · cache local" if cached else "Dofusdude · Dofus 3")
        self.status_badge.set_state("info" if cached else "active")

    def show_item_icon(self, day_key: str, icon: QPixmap) -> None:
        if day_key != self.selected_day_key():
            return
        self.offering_icon.setPixmap(
            icon.scaled(64, 64, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        )
        self.offering_icon.show()

    def show_unavailable(self, day_key: str) -> None:
        if day_key != self.selected_day_key():
            return
        self.status_badge.setText("Données indisponibles")
        self.status_badge.set_state("blocked")
        self.day_detail.setText(
            "Aucune offrande ni bonus sourcé pour cette date. "
            "Vérifiez la connexion ou réessayez."
        )
        self._clear_icon()


__all__ = ["AlmanaxPage", "day_key_of"]

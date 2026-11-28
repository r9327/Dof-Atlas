from __future__ import annotations

from collections import OrderedDict
from pathlib import Path

from PySide6.QtCore import QAbstractListModel, QModelIndex, QRect, QSize, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QBoxLayout, QListView, QStyle, QStyledItemDelegate, QWidget

from app.constants import DATA_DIR
from app.core.file_stamp import mtime_ctime_size_stamp
from app.core.numbers import clamped_percent
from app.modules.encyclopedia.models import Guide
from app.modules.encyclopedia.services.image_service import ENCYCLOPEDIA_IMAGE_SERVICE
from app.modules.encyclopedia.services.guide_progress_wording import guide_progress_noun
from app.ui.theme import PALETTE
from app.ui.unity_palette import UNITY_MODULE_GEOMETRY_PX

GUIDE_CARD_GEOMETRY = UNITY_MODULE_GEOMETRY_PX["guide_cards"]

GUIDE_ID_ROLE = Qt.UserRole + 11
GUIDE_ROLE = Qt.UserRole + 12
GUIDE_PROGRESS_ROLE = Qt.UserRole + 13
GUIDE_GROUP_ROLE = Qt.UserRole + 14
DOFUS_UNKNOWN_ICON = DATA_DIR / "encyclopedia" / "images" / "guides" / "dofus_unknown.svg"


class GuideHomeColumns(QWidget):
    """Two virtualized columns; stack them when the available width is narrow."""

    def __init__(self, left: QListView, right: QListView, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("GuidesHomeColumns")
        layout = QBoxLayout(QBoxLayout.LeftToRight, self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(GUIDE_CARD_GEOMETRY["library_columns_spacing"])
        layout.addWidget(left, 1)
        layout.addWidget(right, 3)
        # Left is navigation, right is content: never give the menu a third
        # of the page on a normal monitor.
        self._left = left
        self._right = right
        left.setMinimumWidth(0)
        right.setMinimumWidth(0)
        left.setMaximumWidth(GUIDE_CARD_GEOMETRY["library_left_max_width"])
        self._columns_layout = layout

    def set_available_width(self, width: int) -> None:
        """Use the outer viewport width, not a stale oversized child width."""
        direction = (
            QBoxLayout.LeftToRight
            if width >= GUIDE_CARD_GEOMETRY["library_columns_horizontal_min_width"]
            else QBoxLayout.TopToBottom
        )
        if self._columns_layout.direction() != direction:
            self._columns_layout.setDirection(direction)
        # The maximum width is relaxed when the panes stack. Bound only the
        # stacked navigation height: otherwise its stretch consumes a quarter
        # of a short screen and pushes the Dofus cards below the fold.
        self._left.setMaximumWidth(
            GUIDE_CARD_GEOMETRY["library_left_max_width"]
            if direction == QBoxLayout.LeftToRight else 16777215
        )
        self._left.setMaximumHeight(
            GUIDE_CARD_GEOMETRY["library_left_stacked_max_height"]
            if direction == QBoxLayout.TopToBottom else 16777215
        )

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        parent_width = self.parentWidget().width() if self.parentWidget() else event.size().width()
        self.set_available_width(min(event.size().width(), parent_width))


class GuideListModel(QAbstractListModel):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.guides: list[Guide] = []
        self.entries: list[Guide | str] = []
        self.progress_by_guide: dict[str, tuple[int, int, str]] = {}
        self.title_overrides: dict[str, str] = {}
        self.subtitle_overrides: dict[str, str] = {}
        # A small per-model memo avoids repeated filesystem stats on each
        # Qt paint/hover event. Only 32 already-scaled 48px thumbnails.
        self._icon_cache: OrderedDict[str, tuple[tuple[int, int, int] | None, QPixmap]] = OrderedDict()

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self.entries)

    def data(self, index: QModelIndex, role: int = Qt.DisplayRole):
        if not index.isValid() or index.row() < 0 or index.row() >= len(self.entries):
            return None
        entry = self.entries[index.row()]
        if isinstance(entry, str):
            if role in (Qt.DisplayRole, GUIDE_GROUP_ROLE):
                return entry
            if role == Qt.SizeHintRole:
                return QSize(280, 28)
            return None
        guide = entry
        done, total, state = self.progress_by_guide.get(guide.id, (0, 0, "Non commencé"))
        percent = clamped_percent(done, total)
        if role == Qt.DisplayRole:
            levels = self._level_text(guide)
            title = self.display_title(guide)
            label = self.display_subtitle(guide)
            return (f"{title}\n{label}\n{levels}\n{done} / {total} {self._progress_word(guide, total)} · {percent} %"
                    if total else f"{title}\n{label}\n{levels}\nProgression inconnue")
        if role == Qt.DecorationRole:
            return self.artwork_for_guide(guide)
        if role == Qt.ToolTipRole:
            return guide.description or guide.title
        if role == GUIDE_ID_ROLE:
            return guide.id
        if role == GUIDE_ROLE:
            return guide
        if role == GUIDE_PROGRESS_ROLE:
            return done, total, state, percent
        if role == Qt.SizeHintRole:
            return QSize(280, 84)
        return None

    def artwork_for_guide(self, guide: Guide) -> QPixmap | None:
        """Same cached cover as Qt.DecorationRole on the Home Guide card."""
        image_path = Path(guide.image_path) if guide.image_path else DOFUS_UNKNOWN_ICON
        key = str(image_path)
        cached = self._icon_cache.get(key)
        if cached is not None:
            self._icon_cache.move_to_end(key)
            return QPixmap(cached[1]) if not cached[1].isNull() else None
        stamp = mtime_ctime_size_stamp(image_path)
        pixmap = (ENCYCLOPEDIA_IMAGE_SERVICE.load_scaled(image_path, QSize(48, 48))
                  if stamp is not None else QPixmap())
        self._icon_cache[key] = (stamp, QPixmap(pixmap))
        if len(self._icon_cache) > 32:
            self._icon_cache.popitem(last=False)
        return pixmap if not pixmap.isNull() else None

    def flags(self, index: QModelIndex):
        if not index.isValid():
            return Qt.NoItemFlags
        entry = self.entries[index.row()]
        if isinstance(entry, str):
            return Qt.ItemIsEnabled
        return super().flags(index)

    def set_guides(self, guides: list[Guide]) -> None:
        self.beginResetModel()
        self._icon_cache.clear()
        self.guides = list(guides)
        self.entries = self._grouped_entries(self.guides)
        self.endResetModel()

    def set_home_column(self, guides: list[Guide], column: str) -> None:
        """Partition Home without materializing a QWidget for every guide."""
        if column == "left":
            sections = (
                ("GUIDE SUCCÈS", [guide for guide in guides if guide.id == "guide_complet"]),
                ("GUIDES OPTIMISÉS", [
                    guide for guide in guides
                    if guide.category == "aventure" and guide.id != "guide_complet"
                ]),
                ("ALIGNEMENTS", [guide for guide in guides if guide.category == "alignements"]),
            )
        elif column == "right":
            # Preserve the historical Dofus grid, append only explicitly
            # registered source categories. No parallel Home renderer.
            sections = (
                ("", [guide for guide in guides if guide.category == "dofus"]),
                ("ÎLES", [guide for guide in guides if guide.category == "iles"]),
                ("DIMENSIONS", [guide for guide in guides if guide.category == "dimensions"]),
                ("ÉVÉNEMENTS", [guide for guide in guides if guide.category == "evenements"]),
            )
        elif column == "catalog":
            # The parent already selected the category, including Alignements.
            sections = (("", list(guides)),)
        else:
            raise ValueError(f"Unknown Guide Home column: {column}")
        guides_for_column: list[Guide] = []
        entries_for_column: list[Guide | str] = []
        for title, section in sections:
            if section:
                if title:
                    entries_for_column.append(title)
                entries_for_column.extend(section)
                guides_for_column.extend(section)
        # Repeated Home refreshes often show exactly the same Guide objects.
        # A model reset needlessly drops selection, relayouts the Qt grid and
        # re-requests thumbnails. Keep the existing model in that case.
        if len(self.entries) == len(entries_for_column) and all(
            old is new if isinstance(new, Guide) else old == new
            for old, new in zip(self.entries, entries_for_column)
        ):
            self._refresh_cached_artwork()
            return
        self.beginResetModel()
        self._icon_cache.clear()
        self.guides = guides_for_column
        self.entries = entries_for_column
        self.endResetModel()

    def _refresh_cached_artwork(self) -> None:
        """Check at catalogue refresh, not on every Qt hover/paint."""
        obsolete = {key for key, (stamp, _) in self._icon_cache.items()
                    if mtime_ctime_size_stamp(Path(key)) != stamp}
        if not obsolete:
            return
        for key in obsolete:
            self._icon_cache.pop(key, None)
        for row, entry in enumerate(self.entries):
            if isinstance(entry, Guide):
                key = str(Path(entry.image_path) if entry.image_path else DOFUS_UNKNOWN_ICON)
                if key in obsolete:
                    index = self.index(row, 0)
                    self.dataChanged.emit(index, index, [Qt.DecorationRole])

    def set_progress(self, progress_by_guide: dict[str, tuple[int, int, str]]) -> None:
        if self.progress_by_guide == progress_by_guide:
            return
        self.progress_by_guide = dict(progress_by_guide)
        if self.entries:
            self.dataChanged.emit(
                self.index(0, 0), self.index(len(self.entries) - 1, 0),
                [Qt.DisplayRole, GUIDE_PROGRESS_ROLE],
            )

    def row_for_guide(self, guide_id: str) -> int:
        for row, entry in enumerate(self.entries):
            if isinstance(entry, Guide) and entry.id == str(guide_id):
                return row
        return -1

    def _emit_guide_changed(self, guide_id: str) -> None:
        row = self.row_for_guide(guide_id)
        if row >= 0:
            index = self.index(row, 0)
            self.dataChanged.emit(index, index, [Qt.DisplayRole])

    def set_title_override(self, guide_id: str, title: str) -> None:
        guide_id, title = str(guide_id), str(title)
        if self.title_overrides.get(guide_id) == title:
            return
        self.title_overrides[guide_id] = title
        self._emit_guide_changed(guide_id)

    def set_subtitle_override(self, guide_id: str, subtitle: str) -> None:
        guide_id, subtitle = str(guide_id), str(subtitle)
        if self.subtitle_overrides.get(guide_id) == subtitle:
            return
        self.subtitle_overrides[guide_id] = subtitle
        self._emit_guide_changed(guide_id)

    def display_title(self, guide: Guide) -> str:
        title = self.title_overrides.get(guide.id, guide.title)
        if guide.category == "dofus" and title.casefold().startswith("dofus "):
            return title[6:] or title
        return title

    def display_subtitle(self, guide: Guide) -> str:
        override = self.subtitle_overrides.get(guide.id)
        if override is not None:
            return override
        label = guide.category_label or guide.category
        if guide.category == "dofus":
            _done, total, state = self.progress_by_guide.get(guide.id, (0, 0, ""))
            label = state if total > 0 and state else "Progression inconnue"
        status = " • Partiel" if guide.completeness_status == "partial" else ""
        return f"{label}{status}"

    @staticmethod
    def _grouped_entries(guides: list[Guide]) -> list[Guide | str]:
        entries: list[Guide | str] = []
        current_category = ""
        for guide in guides:
            if guide.category != current_category:
                current_category = guide.category
                entries.append((guide.category_label or guide.category).upper())
            entries.append(guide)
        return entries

    @staticmethod
    def _level_text(guide: Guide) -> str:
        if guide.recommended_level_min is None and guide.recommended_level_max is None:
            return "niveau ?"
        if guide.recommended_level_min == guide.recommended_level_max:
            return f"niveau {guide.recommended_level_min}"
        if guide.recommended_level_min is None:
            return f"niveau <= {guide.recommended_level_max}"
        if guide.recommended_level_max is None:
            return f"niveau >= {guide.recommended_level_min}"
        return f"niveau {guide.recommended_level_min}-{guide.recommended_level_max}"

    @staticmethod
    def _progress_word(guide: Guide, total: int) -> str:
        return guide_progress_noun(guide, total, empty_counts_as_quests=True)


class GuideCardDelegate(QStyledItemDelegate):
    @staticmethod
    def progress_rect(item_rect: QRect, text_left: int, text_right: int) -> QRect:
        """Return absolute bar geometry contained by the current item.

        ``QRect.adjusted`` expects relative deltas.  Feeding it the absolute
        text coordinate shifted every card after the first column to the
        right, which painted progress bars across neighbouring cards.
        """

        left = max(item_rect.left(), int(text_left))
        right = min(item_rect.right(), int(text_right))
        return QRect(left, item_rect.bottom() - 9, max(0, right - left + 1), 4)

    def paint(self, painter: QPainter, option, index: QModelIndex) -> None:
        guide = index.data(GUIDE_ROLE)
        group_label = index.data(GUIDE_GROUP_ROLE)
        if isinstance(group_label, str) and not isinstance(guide, Guide):
            painter.save()
            painter.setRenderHint(QPainter.Antialiasing, True)
            rect = option.rect.adjusted(6, 4, -6, -2)
            font = QFont(option.font)
            font.setPointSize(8)
            font.setBold(True)
            painter.setFont(font)
            painter.setPen(QColor(PALETTE["TEXT_MUTED"]))
            painter.drawText(rect, Qt.AlignLeft | Qt.AlignVCenter, group_label)
            painter.setPen(QPen(QColor(PALETTE["BORDER"]), 1))
            painter.drawLine(rect.left(), rect.bottom(), rect.right(), rect.bottom())
            painter.restore()
            return
        if not isinstance(guide, Guide):
            super().paint(painter, option, index)
            return

        done, total, state, percent = index.data(GUIDE_PROGRESS_ROLE) or (0, 0, "Non commencé", 0)
        selected = bool(option.state & QStyle.State_Selected)
        hovered = bool(option.state & QStyle.State_MouseOver)
        rect = option.rect.adjusted(3, 3, -3, -3)

        painter.save()
        painter.setRenderHint(QPainter.Antialiasing, True)
        fill = QColor(
            PALETTE["PANEL_ACTIVE"]
            if selected
            else PALETTE["PANEL_HOVER"]
            if hovered
            else PALETTE["PANEL_2"]
        )
        border = QColor(PALETTE["GREEN"] if selected else PALETTE["BORDER"])
        # Small raster shadow belongs to the lightweight delegate, not one
        # heavyweight graphics effect per Dofus row.
        shadow = QColor(0, 0, 0, 125 if hovered else 95)
        painter.setPen(Qt.NoPen)
        painter.setBrush(shadow)
        painter.drawRoundedRect(rect.translated(0, 2), 6, 6)
        painter.setPen(QPen(border, 1))
        painter.setBrush(fill)
        painter.drawRoundedRect(rect, 6, 6)
        if selected:
            painter.fillRect(
                rect.left(),
                rect.top() + 5,
                3,
                rect.height() - 10,
                QColor(PALETTE["GREEN"]),
            )

        icon_rect = rect.adjusted(10, 15, 0, 0)
        icon_rect.setWidth(48)
        icon_rect.setHeight(48)
        pixmap = index.data(Qt.DecorationRole)
        if isinstance(pixmap, QPixmap) and not pixmap.isNull():
            painter.drawPixmap(icon_rect, pixmap)

        text_left = icon_rect.right() + 10
        text_right = rect.right() - 10
        y = rect.top() + 8
        title_font = QFont(option.font)
        title_font.setBold(True)
        title_font.setPointSize(10)
        painter.setFont(title_font)
        painter.setPen(QColor(PALETTE["TEXT"]))
        model = index.model()
        title = model.display_title(guide) if hasattr(model, "display_title") else guide.title
        title = painter.fontMetrics().elidedText(title, Qt.ElideRight, max(0, text_right - text_left))
        painter.drawText(text_left, y, text_right - text_left, 18, Qt.AlignLeft | Qt.AlignVCenter, title)

        meta_font = QFont(option.font)
        meta_font.setPointSize(8)
        painter.setFont(meta_font)
        painter.setPen(QColor(PALETTE["TEXT_MUTED"]))
        y += 18
        label = (
            model.display_subtitle(guide)
            if hasattr(model, "display_subtitle")
            else (guide.category_label or guide.category)
        )
        painter.drawText(
            text_left,
            y,
            text_right - text_left,
            16,
            Qt.AlignLeft | Qt.AlignVCenter,
            painter.fontMetrics().elidedText(label, Qt.ElideRight, max(0, text_right - text_left)),
        )

        y += 15
        level = GuideListModel._level_text(guide)
        painter.drawText(text_left, y, text_right - text_left, 14, Qt.AlignLeft | Qt.AlignVCenter,
                         painter.fontMetrics().elidedText(level, Qt.ElideRight, max(0, text_right - text_left)))

        y += 15
        painter.setPen(QColor(PALETTE["TEXT_SOFT"]))
        if total:
            painter.drawText(text_left, y, text_right - text_left - 50, 15, Qt.AlignLeft | Qt.AlignVCenter, f"{done} / {total} {GuideListModel._progress_word(guide, total)}")
            painter.drawText(text_right - 48, y, 48, 15, Qt.AlignRight | Qt.AlignVCenter, f"{percent} %")
        else:
            painter.drawText(text_left, y, text_right - text_left, 15, Qt.AlignLeft | Qt.AlignVCenter, "Progression inconnue")

        bar_rect = self.progress_rect(rect, text_left, text_right)
        if total:
            painter.setPen(QPen(QColor(PALETTE["BORDER_SOFT"]), 1))
            painter.setBrush(QColor(PALETTE["SIDEBAR"]))
            painter.drawRoundedRect(bar_rect, 3, 3)
            chunk = bar_rect.adjusted(1, 1, -1, -1)
            chunk.setWidth(max(0, int(chunk.width() * percent / 100)))
            painter.setPen(Qt.NoPen)
            painter.setBrush(
                QColor(PALETTE["GREEN"] if state == "Terminé" else PALETTE["YELLOW"])
            )
            painter.drawRoundedRect(chunk, 3, 3)
        painter.restore()

    def sizeHint(self, option, index: QModelIndex) -> QSize:
        if isinstance(index.data(GUIDE_GROUP_ROLE), str):
            return QSize(option.rect.width(), 28)
        return QSize(option.rect.width(), 84)

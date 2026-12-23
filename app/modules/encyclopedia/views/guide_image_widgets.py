"""Guide cards and solution images decoded off the UI thread."""
from __future__ import annotations

import atexit
import logging
import time
import weakref
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from PySide6.QtCore import QEvent, QObject, QSize, Qt, QTimer, Signal, Slot
from PySide6.QtGui import QImage, QMouseEvent, QPixmap
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QLabel,
    QLayout,
    QProgressBar,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)
from shiboken6 import isValid
from app.ui.guide_glyphs import atlas_icon
from app.core.file_stamp import mtime_ctime_size_stamp_or_zero
from app.modules.encyclopedia.models import Guide
from app.modules.encyclopedia.services.image_service import ENCYCLOPEDIA_IMAGE_SERVICE, read_scaled_image
from app.ui.components import (
    AtlasImagePopup, configure_unity_progress_bar, configure_unity_scroll_area,
    present_transient_dialog,
)
from app.ui.unity_palette import (
    UNITY_GUIDE_READING_METRICS_PX,
    UNITY_MODULE_GEOMETRY_PX,
)
from app.modules.encyclopedia.views.guide_titles import (
    _catalog_guide_title,
    _catalog_subtitle,
    _progress_label,
    _tuple_progress_state,
)

GUIDE_CARD_GEOMETRY = UNITY_MODULE_GEOMETRY_PX["guide_cards"]
SOLUTION_DECODE_MAX_SIZE = QSize(1180, 860)
LOGGER = logging.getLogger("dofus_atlas.encyclopedia.images")
DOFUS_CARD_MIN_WIDTH = GUIDE_CARD_GEOMETRY["dofus_card_min_width"]
DOFUS_CARD_MAX_WIDTH = GUIDE_CARD_GEOMETRY["dofus_card_max_width"]
DOFUS_CARD_HEIGHT = GUIDE_CARD_GEOMETRY["dofus_card_height"]
DOFUS_GRID_SPACING = GUIDE_CARD_GEOMETRY["dofus_grid_gap"]
DOFUS_GRID_MAX_COLUMNS = GUIDE_CARD_GEOMETRY["dofus_grid_max_columns"]
SOLUTION_IMAGE_EXECUTOR = ThreadPoolExecutor(
    max_workers=4,
    thread_name_prefix="DofusAtlasQuestImage",
)
atexit.register(SOLUTION_IMAGE_EXECUTOR.shutdown, wait=False, cancel_futures=True)


class _AsyncImageDelivery(QObject):
    guideImageDecoded = Signal(object, object, QSize, str, object)
    solutionImageDecoded = Signal(object, object)

    def __init__(self) -> None:
        super().__init__()
        self.guideImageDecoded.connect(self._deliver_guide_image)
        self.solutionImageDecoded.connect(self._deliver_solution_image)

    @Slot(object, object, QSize, str, object)
    def _deliver_guide_image(self, target_ref, image: QImage, size: QSize, used_path: str, stamp) -> None:
        target = target_ref()
        if target is None or not isValid(target):
            return
        target.imageDecoded.emit(image, size, used_path, stamp)

    @Slot(object, object)
    def _deliver_solution_image(self, target_ref, image: QImage) -> None:
        target = target_ref()
        if target is None or not isValid(target):
            return
        target.imageLoaded.emit(image)


_ASYNC_IMAGE_DELIVERY: _AsyncImageDelivery | None = None


def _ensure_async_image_delivery() -> _AsyncImageDelivery:
    global _ASYNC_IMAGE_DELIVERY
    if _ASYNC_IMAGE_DELIVERY is None:
        _ASYNC_IMAGE_DELIVERY = _AsyncImageDelivery()
    return _ASYNC_IMAGE_DELIVERY


def _decode_guide_image(target_ref, paths: tuple[str, ...], size: QSize) -> None:
    image = QImage()
    used_path = ""
    stamp = None
    for path in paths:
        source = Path(path)
        revision = mtime_ctime_size_stamp_or_zero(source)
        if not revision[0]:
            continue
        candidate = read_scaled_image(source, size)
        if candidate.isNull():
            continue
        image = candidate
        used_path = path
        stamp = revision
        break
    delivery = _ASYNC_IMAGE_DELIVERY
    if delivery is not None:
        delivery.guideImageDecoded.emit(target_ref, image, size, used_path, stamp)


def _decode_solution_image(target_ref, image_path: str) -> None:
    started = time.perf_counter()
    image = read_scaled_image(Path(image_path), SOLUTION_DECODE_MAX_SIZE)
    LOGGER.debug(
        "scaled image decode kind=solution width=%d height=%d worker_ms=%.3f",
        image.width(), image.height(), (time.perf_counter() - started) * 1000.0,
    )
    delivery = _ASYNC_IMAGE_DELIVERY
    if delivery is not None:
        delivery.solutionImageDecoded.emit(target_ref, image)


def _single_shot(parent: QObject, delay_ms: int, callback: Callable[[], None]) -> None:
    timer = QTimer(parent)
    timer.setSingleShot(True)
    timer.timeout.connect(callback)
    timer.timeout.connect(timer.deleteLater)
    timer.start(delay_ms)


def _cancel_pending_future(future) -> None:
    if future is not None:
        future.cancel()


class GuideHomeCard(QFrame):
    """Carte compacte de la page principale des Guides."""

    selected = Signal(str)
    _atlas_async_image_loader = True
    imageDecoded = Signal(object, object, str, object)

    def __init__(
        self,
        guide: Guide,
        variant: str = "standard",
        progress: tuple[int, int, str] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        self._async_image_target: QLabel | None = None
        self._async_image_size = QSize()
        self._async_image_paths: tuple[str, ...] = ()
        self._async_image_started = False
        self._async_image_retried = False
        super().__init__(parent)
        _ensure_async_image_delivery()
        self.guide = guide
        self.variant = variant
        self.progress = progress
        self.setObjectName(
            "GuideDofusCard"
            if variant == "dofus"
            else "GuideAlignmentCard"
            if variant == "alignment"
            else "GuideAdventureCard"
        )
        self.setCursor(Qt.PointingHandCursor)
        self.setAttribute(Qt.WA_Hover, True)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setProperty("state", _tuple_progress_state(progress))
        self.setToolTip(f"Ouvrir le guide {guide.title}")

        if variant == "dofus":
            self._build_dofus_card(progress)
        elif variant == "alignment":
            self._build_alignment_card()
        else:
            self._build_adventure_card()
        self.imageDecoded.connect(self._finish_async_image)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._start_async_image()

    def _start_async_image(self) -> None:
        if self._async_image_started or not self._async_image_paths:
            return
        self._async_image_started = True
        future = SOLUTION_IMAGE_EXECUTOR.submit(
            _decode_guide_image,
            weakref.ref(self),
            self._async_image_paths,
            QSize(self._async_image_size),
        )
        self.destroyed.connect(
            lambda _obj=None, pending=future: _cancel_pending_future(pending)
        )

    def _append_home_title(self, root: QVBoxLayout) -> QLabel:
        """Same centered Guide title for adventure and alignment cards."""
        title = QLabel(_catalog_guide_title(self.guide))
        title.setObjectName("GuideHomeCardTitle")
        title.setAlignment(Qt.AlignCenter)
        title.setWordWrap(True)
        title.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        root.addWidget(title)
        return title

    def _append_progress_label(self, root: QVBoxLayout) -> QLabel | None:
        """One GuideHomeProgress role for adventure and alignment cards."""
        progress = _progress_label(self.progress)
        if not progress:
            return None
        count = QLabel(progress)
        count.setObjectName("GuideHomeProgress")
        count.setAlignment(Qt.AlignCenter)
        count.setProperty("state", _tuple_progress_state(self.progress))
        count.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        root.addWidget(count)
        return count

    def _build_adventure_card(self) -> None:
        self.setMinimumWidth(GUIDE_CARD_GEOMETRY["featured_min_width"])
        self.setMaximumWidth(GUIDE_CARD_GEOMETRY["featured_max_width"])
        self.setMinimumHeight(GUIDE_CARD_GEOMETRY["featured_min_height"])
        root = QVBoxLayout(self)
        root.setContentsMargins(12, 12, 12, 12)
        root.setSpacing(8)

        image = QLabel()
        image.setObjectName("GuideAdventureImage")
        image.setFixedHeight(GUIDE_CARD_GEOMETRY["featured_image_height"])
        image.setMinimumWidth(GUIDE_CARD_GEOMETRY["featured_image_min_width"])
        image.setAlignment(Qt.AlignCenter)
        image.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        if self._load_image(image, QSize(230, 86)):
            root.addWidget(image)

        self._append_home_title(root)

        subtitle = QLabel(_catalog_subtitle(self.guide))
        subtitle.setObjectName("GuideHomeCardMeta")
        subtitle.setAlignment(Qt.AlignCenter)
        subtitle.setWordWrap(True)
        subtitle.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        root.addWidget(subtitle)
        self._append_progress_label(root)

    def _build_alignment_card(self) -> None:
        self.setMinimumWidth(GUIDE_CARD_GEOMETRY["small_min_width"])
        self.setMaximumWidth(GUIDE_CARD_GEOMETRY["small_max_width"])
        self.setMinimumHeight(GUIDE_CARD_GEOMETRY["small_min_height"])
        root = QVBoxLayout(self)
        root.setContentsMargins(12, 12, 12, 12)
        root.setSpacing(9)
        root.addStretch(1)

        image = QLabel()
        image.setObjectName("GuideAlignmentImage")
        image.setFixedSize(62, 62)
        image.setAlignment(Qt.AlignCenter)
        image.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        if not self._load_image(image, QSize(58, 58)):
            image.setPixmap(atlas_icon("quest").pixmap(32, 32))
        root.addWidget(image, 0, Qt.AlignCenter)

        self._append_home_title(root)
        self._append_progress_label(root)
        root.addStretch(1)

    def _build_dofus_card(self, progress: tuple[int, int, str] | None) -> None:
        self.setMinimumWidth(DOFUS_CARD_MIN_WIDTH)
        self.setMaximumWidth(DOFUS_CARD_MAX_WIDTH)
        self.setFixedHeight(DOFUS_CARD_HEIGHT)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        root = QVBoxLayout(self)
        root.setContentsMargins(8, 8, 8, 8)
        root.setSpacing(5)

        image = QLabel()
        image.setObjectName("GuideDofusImage")
        image.setFixedSize(34, 34)
        image.setAlignment(Qt.AlignCenter)
        image.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        if not self._load_image(image, QSize(30, 30)):
            image.setPixmap(atlas_icon("item").pixmap(24, 24))
        root.addWidget(image, 0, Qt.AlignCenter)

        title = QLabel(_catalog_guide_title(self.guide))
        title.setObjectName("GuideDofusCardTitle")
        title.setAlignment(Qt.AlignCenter)
        title.setWordWrap(True)
        title.setFixedHeight(30)
        title.setToolTip(_catalog_guide_title(self.guide))
        title.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        root.addWidget(title)

        completed, total, _state = progress or (0, 0, "")
        count = QLabel(f"{completed} / {total}" if total else "0 / 0")
        count.setObjectName("GuideDofusProgress")
        count.setProperty("state", _tuple_progress_state(progress))
        count.setAlignment(Qt.AlignCenter)
        count.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        root.addWidget(count)

        bar = configure_unity_progress_bar(
            QProgressBar(), object_name="GuideDofusHomeBar",
            maximum=total if total else 1, height_role="progress_home_compact",
        )
        bar.setProperty("state", _tuple_progress_state(progress))
        bar.setValue(min(completed, total) if total else 0)
        bar.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        root.addWidget(bar)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.LeftButton:
            self.selected.emit(self.guide.id)
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def _load_image(self, label: QLabel, size: QSize) -> bool:
        candidates = (
            str(getattr(self.guide, "image_path", "") or ""),
            str(getattr(getattr(self.guide, "illustration_item", None), "image_path", "") or ""),
            str(getattr(getattr(self.guide, "reward_item", None), "image_path", "") or ""),
        )
        existing: list[str] = []
        for candidate in candidates:
            if not candidate:
                continue
            path = Path(candidate)
            try:
                if path.exists() and path.is_file():
                    existing.append(str(path))
            except OSError:
                continue
        if not existing:
            return False
        first_path = Path(existing[0])
        cached = ENCYCLOPEDIA_IMAGE_SERVICE.get_scaled(first_path, size)
        if not cached.isNull():
            label.setPixmap(cached)
            return True
        self._async_image_target = label
        self._async_image_size = QSize(size)
        self._async_image_paths = tuple(existing)
        return True

    def _finish_async_image(self, image: QImage, size: QSize, used_path: str, stamp=None) -> None:
        label = self._async_image_target
        if label is None:
            return
        if used_path and stamp != mtime_ctime_size_stamp_or_zero(Path(used_path)):
            if not self._async_image_retried:
                self._async_image_retried = True
                self._async_image_started = False
                if self.isVisible():
                    self._start_async_image()
                return
            image = QImage()
        if image.isNull() or not used_path:
            if self.variant == "alignment":
                label.setPixmap(atlas_icon("quest").pixmap(32, 32))
            elif self.variant == "dofus":
                label.setPixmap(atlas_icon("item").pixmap(24, 24))
            else:
                label.hide()
            return
        pixmap = QPixmap.fromImage(image)
        scaled = pixmap.scaled(size, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        scaled = ENCYCLOPEDIA_IMAGE_SERVICE.store_scaled(
            Path(used_path), size, scaled, source_stamp=stamp,
        )
        if not scaled.isNull():
            label.setPixmap(scaled)


class DofusGuideGrid(QScrollArea):
    """Grille responsive des Dofus disponibles dans l'accueil Guides."""

    def __init__(self, cards: list[GuideHomeCard], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.cards = cards
        self.current_columns = 0
        self.current_card_width = 0
        self.setObjectName("GuideDofusGridScroll")
        configure_unity_scroll_area(
            self, borderless=True, vertical_policy=Qt.ScrollBarAsNeeded,
        )
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

        self.content = QWidget()
        self.content.setObjectName("GuideDofusGridContent")
        self.grid = QGridLayout(self.content)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setHorizontalSpacing(DOFUS_GRID_SPACING)
        self.grid.setVerticalSpacing(DOFUS_GRID_SPACING)
        self.grid.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        self.grid.setSizeConstraint(QLayout.SetMinAndMaxSize)
        self.setWidget(self.content)
        self.reflow_now()
        _single_shot(self, 0, self.reflow_now)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self.reflow_now()

    def reflow_now(self) -> None:
        if not self.cards:
            return
        available = self.viewport().width() or self.width()
        available = max(1, available)
        spacing = DOFUS_GRID_SPACING
        columns = max(1, int((available + spacing) / (DOFUS_CARD_MIN_WIDTH + spacing)))
        columns = min(DOFUS_GRID_MAX_COLUMNS, columns, len(self.cards))
        while columns > 1 and columns * DOFUS_CARD_MIN_WIDTH + (columns - 1) * spacing > available:
            columns -= 1
        usable = max(1, available - (columns - 1) * spacing)
        card_width = int(usable / columns)
        card_width = min(DOFUS_CARD_MAX_WIDTH, max(DOFUS_CARD_MIN_WIDTH, card_width))
        if card_width > available:
            card_width = available
        if self.current_columns == columns and self.current_card_width == card_width and self.grid.count() == len(self.cards):
            return

        while self.grid.count():
            item = self.grid.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.hide()

        for index, card in enumerate(self.cards):
            card.setFixedWidth(card_width)
            card.setFixedHeight(DOFUS_CARD_HEIGHT)
            self.grid.addWidget(card, index // columns, index % columns)
            card.show()
        rows = (len(self.cards) + columns - 1) // columns
        previous_rows = (len(self.cards) + max(1, self.current_columns) - 1) // max(1, self.current_columns)
        for row in range(max(rows, previous_rows) + 1):
            self.grid.setRowMinimumHeight(row, 0)
            self.grid.setRowStretch(row, 0)
        for column in range(DOFUS_GRID_MAX_COLUMNS):
            self.grid.setColumnMinimumWidth(column, 0)
            self.grid.setColumnStretch(column, 0)
        for row in range(rows):
            self.grid.setRowMinimumHeight(row, DOFUS_CARD_HEIGHT)
        for column in range(columns):
            self.grid.setColumnMinimumWidth(column, card_width)
        self.content.setMinimumSize(
            columns * card_width + (columns - 1) * spacing,
            rows * DOFUS_CARD_HEIGHT + (rows - 1) * spacing,
        )
        self.content.updateGeometry()
        self.grid.invalidate()
        self.current_columns = columns
        self.current_card_width = card_width


class SolutionImageLabel(QLabel):
    imageLoaded = Signal(object)

    def __init__(
        self, image_path: str, caption: str = "", parent: QWidget | None = None,
        *, max_preview_size: tuple[int, int] | None = None,
    ) -> None:
        super().__init__(parent)
        _ensure_async_image_delivery()
        metrics = UNITY_GUIDE_READING_METRICS_PX
        if max_preview_size is None:
            max_preview_size = (
                metrics["quest_image_max_width"],
                metrics["quest_image_max_height"],
            )
        self._preview_max_width = max(1, int(max_preview_size[0]))
        self._preview_max_height = max(1, int(max_preview_size[1]))
        self.source = QPixmap()
        self._image_path = str(image_path)
        self._rendered_width = 0
        self._update_scheduled = False
        self._image_load_started = False
        self._image_load_future = None
        self._image_popup: AtlasImagePopup | None = None
        self.setObjectName("QuestSolutionImage")
        self.setAlignment(Qt.AlignCenter)
        self.setMinimumWidth(1)
        self.setMinimumHeight(UNITY_GUIDE_READING_METRICS_PX["image_preview_min_loading_height"])
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        self.setMaximumWidth(
            self._preview_max_width
            + UNITY_GUIDE_READING_METRICS_PX["image_preview_outer_width"]
        )
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip(caption)
        self.setText("Chargement de l'image…")
        self.imageLoaded.connect(self.finish_image_load)
        # Let the document and navigation settle before decoding large local
        # screenshots. Fast previous/next navigation then cancels obsolete
        # loads with the deleted widget instead of competing with the click.
        self._image_load_timer = QTimer(self)
        self._image_load_timer.setSingleShot(True)
        self._image_load_timer.timeout.connect(self.start_image_load)
        self._image_load_timer.timeout.connect(self._image_load_timer.deleteLater)

    def event(self, event) -> bool:
        if event.type() == QEvent.DeferredDelete:
            # Stop native timer delivery before Qt tears down the receiver. In a
            # long-lived QApplication, queued timeout events for rapidly removed
            # solution rows can otherwise outlive their Python wrapper.
            if isValid(self._image_load_timer):
                self._image_load_timer.stop()
            _cancel_pending_future(self._image_load_future)
        return super().event(event)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if not self._image_load_started and not self._image_load_timer.isActive():
            self._image_load_timer.start(
                UNITY_GUIDE_READING_METRICS_PX["image_load_delay_ms"]
            )

    def start_image_load(self) -> None:
        if self._image_load_started:
            return
        self._image_load_started = True
        future = SOLUTION_IMAGE_EXECUTOR.submit(
            _decode_solution_image,
            weakref.ref(self),
            self._image_path,
        )
        self._image_load_future = future
        self.destroyed.connect(
            lambda _obj=None, pending=future: _cancel_pending_future(pending)
        )

    def finish_image_load(self, image: QImage) -> None:
        if image.isNull():
            self.setText("")
            self.setMinimumHeight(0)
            return
        self.source = QPixmap.fromImage(image)
        self.setText("")
        self.setMinimumHeight(0)
        self.update_pixmap()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self.schedule_pixmap_update()

    def schedule_pixmap_update(self) -> None:
        if self._update_scheduled:
            return
        self._update_scheduled = True
        _single_shot(self, 0, self.update_pixmap)

    def update_pixmap(self) -> None:
        self._update_scheduled = False
        if self.source.isNull():
            return
        parent_width = (
            self.parentWidget().width()
            if self.parentWidget() is not None else self._preview_max_width
        )
        available_width = min(
            self._preview_max_width,
            max(
                1,
                parent_width
                - UNITY_GUIDE_READING_METRICS_PX["image_preview_parent_inset"],
            ),
        )
        target = self.source.size()
        target.scale(available_width, self._preview_max_height, Qt.KeepAspectRatio)
        width = max(1, target.width())
        if width == self._rendered_width and self.pixmap() is not None:
            return
        pixmap = self.source.scaled(target, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        self.setPixmap(pixmap)
        self.setFixedWidth(
            pixmap.width()
            + UNITY_GUIDE_READING_METRICS_PX["image_preview_frame_width"]
        )
        self.setFixedHeight(
            pixmap.height()
            + UNITY_GUIDE_READING_METRICS_PX["image_preview_frame_height"]
        )
        self._rendered_width = width

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.LeftButton and not self.source.isNull():
            if self._image_popup is not None and self._image_popup.isVisible():
                self._image_popup.close()
                self._image_popup = None
                event.accept()
                return

            dialog = AtlasImagePopup(self.source, self, title=self.toolTip())
            present_transient_dialog(self, "_image_popup", dialog)
            event.accept()
            return
        super().mouseReleaseEvent(event)


def _guide_pixmap(guide: Guide) -> QPixmap | None:
    return _pixmap_from_paths(
        [
            str(getattr(guide, "image_path", "") or ""),
            str(getattr(getattr(guide, "illustration_item", None), "image_path", "") or ""),
            str(getattr(getattr(guide, "reward_item", None), "image_path", "") or ""),
        ]
    )


def _pixmap_from_paths(paths: Iterable[str]) -> QPixmap | None:
    for candidate in paths:
        path = Path(candidate)
        if not candidate or not path.exists():
            continue
        pixmap = QPixmap(str(path))
        if not pixmap.isNull():
            return pixmap
    return None

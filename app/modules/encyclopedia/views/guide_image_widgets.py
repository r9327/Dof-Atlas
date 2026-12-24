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
    QLabel,
    QSizePolicy,
    QWidget,
)
from shiboken6 import isValid
from app.modules.encyclopedia.models import Guide
from app.modules.encyclopedia.services.image_service import read_scaled_image
from app.ui.components import (
    AtlasImagePopup, present_transient_dialog,
)
from app.ui.unity_palette import (
    UNITY_GUIDE_READING_METRICS_PX,
)

SOLUTION_DECODE_MAX_SIZE = QSize(1180, 860)
LOGGER = logging.getLogger("dofus_atlas.encyclopedia.images")
SOLUTION_IMAGE_EXECUTOR = ThreadPoolExecutor(
    max_workers=4,
    thread_name_prefix="DofusAtlasQuestImage",
)
atexit.register(SOLUTION_IMAGE_EXECUTOR.shutdown, wait=False, cancel_futures=True)


class _AsyncImageDelivery(QObject):
    solutionImageDecoded = Signal(object, object)

    def __init__(self) -> None:
        super().__init__()
        self.solutionImageDecoded.connect(self._deliver_solution_image)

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

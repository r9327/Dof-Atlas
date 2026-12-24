from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QCoreApplication, QEvent
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication, QWidget

import app.modules.encyclopedia.views.guide_image_widgets as guides_module
from app.modules.encyclopedia.services.guide_source_media import (
    resolved_source_images, source_image_values,
)
from app.modules.encyclopedia.services.image_service import ENCYCLOPEDIA_IMAGE_SERVICE
from app.modules.encyclopedia.views.guide_image_widgets import SolutionImageLabel


class _FakeExecutor:
    def __init__(self) -> None:
        self.jobs: list[tuple[object, tuple[object, ...]]] = []
        self.futures: list[_FakeFuture] = []

    def submit(self, callback, *args):
        self.jobs.append((callback, args))
        future = _FakeFuture()
        self.futures.append(future)
        return future


class _FakeFuture:
    def __init__(self) -> None:
        self.cancelled = False

    def cancel(self) -> None:
        self.cancelled = True


class GuideHomeAsyncImageTests(unittest.TestCase):
    def setUp(self) -> None:
        self.app = QApplication.instance() or QApplication([])
        ENCYCLOPEDIA_IMAGE_SERVICE.clear()

    def tearDown(self) -> None:
        ENCYCLOPEDIA_IMAGE_SERVICE.clear()

    @staticmethod
    def _png(path: Path) -> None:
        image = QImage(48, 32, QImage.Format_ARGB32)
        image.fill(0xFF336699)
        if not image.save(str(path), "PNG"):
            raise AssertionError("temporary guide image could not be saved")

    def test_shared_guide_media_reader_preserves_order_and_resolved_uniqueness(self) -> None:
        authored = {
            "image_paths": [" first.png ", "second.png", "first.png"],
            "images": [{"path": " second.png "}, {"local_image_path": "third.png"}],
            "kind": "image", "path": "first.png",
        }
        self.assertEqual(
            source_image_values(authored),
            ("first.png", "second.png", "third.png"),
        )
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            first = root / "first.png"
            second = root / "second.png"
            first.write_bytes(b"first")
            second.write_bytes(b"second")
            paths = {
                "first.png": str(first),
                "alias.png": str(first),
                "second.png": str(second),
                "missing.png": str(root / "not-present.png"),
            }
            with patch("app.quest_catalog.resolve_local_asset_path",
                       side_effect=lambda value, *, roots: paths.get(value)):
                self.assertEqual(
                    resolved_source_images(
                        {"images": list(paths)},
                        roots=(root,),
                    ),
                    (str(first), str(second)),
                )

    def test_image_workers_decode_before_ui_delivery(self) -> None:
        class SignalCapture:
            def __init__(self) -> None:
                self.calls = []

            def emit(self, *args) -> None:
                self.calls.append(args)

        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "worker-image.png"
            self._png(path)
            solution_signal = SignalCapture()
            delivery = SimpleNamespace(
                solutionImageDecoded=solution_signal,
            )

            with patch.object(guides_module, "_ASYNC_IMAGE_DELIVERY", delivery):
                guides_module._decode_solution_image(None, str(path))

            solution_args = solution_signal.calls[0]
            self.assertIsNone(solution_args[0])
            self.assertIsInstance(solution_args[1], QImage)
            self.assertFalse(solution_args[1].isNull())

    def test_hidden_images_do_not_queue_decode_work(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "guide.png"
            self._png(path)
            executor = _FakeExecutor()

            with patch.object(guides_module, "SOLUTION_IMAGE_EXECUTOR", executor):
                solution = SolutionImageLabel(str(path))
                try:
                    self.assertEqual(executor.jobs, [])
                    self.assertFalse(solution._image_load_timer.isActive())
                finally:
                    solution.deleteLater()
                    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)

    def test_solution_worker_result_is_ignored_after_label_is_destroyed(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "solution.png"
            self._png(path)
            executor = _FakeExecutor()

            with patch.object(guides_module, "SOLUTION_IMAGE_EXECUTOR", executor):
                label = SolutionImageLabel(str(path))
                label._image_load_timer.stop()
                label.start_image_load()
                self.assertEqual(len(executor.jobs), 1)
                callback, args = executor.jobs[0]
                label.deleteLater()
                QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
                self.assertTrue(executor.futures[0].cancelled)

                callback(*args)
                self.app.processEvents()

    def test_deferred_widget_callback_is_cancelled_with_its_owner(self) -> None:
        owner = QWidget()
        calls: list[str] = []
        guides_module._single_shot(owner, 0, lambda: calls.append("called"))

        owner.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
        self.app.processEvents()

        self.assertEqual(calls, [])


if __name__ == "__main__":
    unittest.main()

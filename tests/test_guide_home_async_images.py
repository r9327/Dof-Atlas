from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QCoreApplication, QEvent, QSize
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication, QLabel, QWidget

import app.modules.encyclopedia.views.guide_image_widgets as guides_module
from app.modules.encyclopedia.models import DofusItem, Guide
from app.modules.encyclopedia.services.guide_source_media import (
    resolved_source_images, source_image_values,
)
from app.modules.encyclopedia.services.image_service import ENCYCLOPEDIA_IMAGE_SERVICE
from app.modules.encyclopedia.views.guide_image_widgets import GuideHomeCard, SolutionImageLabel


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

    @staticmethod
    def _item(path: Path) -> DofusItem:
        return DofusItem(
            id=1,
            original_id=1,
            name="Illustration",
            level=1,
            type_id=1,
            type_name="Test",
            image_path=str(path),
        )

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

    def test_card_owns_its_async_loader_canonically(self) -> None:
        self.assertTrue(GuideHomeCard._atlas_async_image_loader)
        self.assertEqual(GuideHomeCard._load_image.__module__, guides_module.__name__)

    def test_image_workers_decode_before_ui_delivery(self) -> None:
        class SignalCapture:
            def __init__(self) -> None:
                self.calls = []

            def emit(self, *args) -> None:
                self.calls.append(args)

        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "worker-image.png"
            self._png(path)
            guide_signal = SignalCapture()
            solution_signal = SignalCapture()
            delivery = SimpleNamespace(
                guideImageDecoded=guide_signal,
                solutionImageDecoded=solution_signal,
            )

            with patch.object(guides_module, "_ASYNC_IMAGE_DELIVERY", delivery):
                guides_module._decode_guide_image(None, (str(path),), QSize(30, 30))
                guides_module._decode_solution_image(None, str(path))

            guide_args = guide_signal.calls[0]
            self.assertIsNone(guide_args[0])
            self.assertIsInstance(guide_args[1], QImage)
            self.assertFalse(guide_args[1].isNull())
            self.assertEqual(guide_args[2], QSize(30, 30))
            self.assertEqual(guide_args[3], str(path))

            solution_args = solution_signal.calls[0]
            self.assertIsNone(solution_args[0])
            self.assertIsInstance(solution_args[1], QImage)
            self.assertFalse(solution_args[1].isNull())

    def test_replaced_async_image_is_not_published_under_new_revision(self) -> None:
        from app.core.file_stamp import mtime_ctime_size_stamp_or_zero
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "guide.png"
            self._png(path)
            original_stamp = mtime_ctime_size_stamp_or_zero(path)
            old_image = QImage(str(path))
            guide = Guide(id="revision", title="Revision", category="dofus", image_path=str(path))
            executor = _FakeExecutor()
            with patch.object(guides_module, "SOLUTION_IMAGE_EXECUTOR", executor):
                card = GuideHomeCard(guide, variant="dofus", progress=(0, 1, "todo"))
                try:
                    card.show()
                    self.app.processEvents()
                    replacement = QImage(60, 40, QImage.Format_ARGB32)
                    replacement.fill(0xFFFF0000)
                    self.assertTrue(replacement.save(str(path), "PNG"))
                    card._finish_async_image(old_image, QSize(30, 30), str(path), original_stamp)
                    self.assertTrue(ENCYCLOPEDIA_IMAGE_SERVICE.get_scaled(path, QSize(30, 30)).isNull())
                    self.assertEqual(len(executor.jobs), 2)
                    callback, args = executor.jobs[-1]
                    callback(*args)
                    self.app.processEvents()
                    cached = ENCYCLOPEDIA_IMAGE_SERVICE.get_scaled(path, QSize(30, 30))
                    self.assertFalse(cached.isNull())
                    self.assertEqual(cached.toImage().pixelColor(0, 0).red(), 255)
                finally:
                    card.deleteLater()
                    self.app.processEvents()

    def test_hidden_images_do_not_queue_decode_work(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "guide.png"
            self._png(path)
            executor = _FakeExecutor()
            guide = Guide(
                id="hidden-image",
                title="Guide masqué",
                category="dofus",
                image_path=str(path),
            )

            with patch.object(guides_module, "SOLUTION_IMAGE_EXECUTOR", executor):
                card = GuideHomeCard(guide, variant="dofus", progress=(0, 1, "todo"))
                solution = SolutionImageLabel(str(path))
                try:
                    self.assertEqual(executor.jobs, [])
                    self.assertFalse(solution._image_load_timer.isActive())
                finally:
                    card.deleteLater()
                    solution.deleteLater()
                    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)

    def test_first_card_decodes_in_executor_then_second_card_hits_cache(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "guide.png"
            self._png(path)
            guide = Guide(
                id="async-image",
                title="Guide async",
                category="dofus",
                image_path=str(path),
            )
            executor = _FakeExecutor()

            with patch.object(guides_module, "SOLUTION_IMAGE_EXECUTOR", executor):
                first = GuideHomeCard(guide, variant="dofus", progress=(0, 1, "todo"))
                try:
                    first.show()
                    self.app.processEvents()
                    first_label = first.findChild(QLabel, "GuideDofusImage")
                    self.assertIsNotNone(first_label)
                    self.assertEqual(len(executor.jobs), 1)
                    self.assertTrue(first_label.pixmap() is None or first_label.pixmap().isNull())

                    callback, args = executor.jobs[0]
                    callback(*args)
                    self.app.processEvents()

                    self.assertIsNotNone(first_label.pixmap())
                    self.assertFalse(first_label.pixmap().isNull())
                    cached = ENCYCLOPEDIA_IMAGE_SERVICE.get_scaled(path, QSize(30, 30))
                    self.assertFalse(cached.isNull())

                    second = GuideHomeCard(guide, variant="dofus", progress=(0, 1, "todo"))
                    try:
                        second_label = second.findChild(QLabel, "GuideDofusImage")
                        self.assertIsNotNone(second_label)
                        self.assertEqual(len(executor.jobs), 1)
                        self.assertIsNotNone(second_label.pixmap())
                        self.assertFalse(second_label.pixmap().isNull())
                    finally:
                        second.deleteLater()
                finally:
                    first.deleteLater()
                    self.app.processEvents()

    def test_worker_preserves_candidate_priority_and_falls_through_corrupt_file(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            corrupt = root / "corrupt.png"
            valid = root / "valid.png"
            corrupt.write_bytes(b"not-an-image")
            self._png(valid)
            guide = Guide(
                id="fallback-image",
                title="Guide fallback",
                category="dofus",
                image_path=str(corrupt),
                illustration_item=self._item(valid),
            )
            executor = _FakeExecutor()

            with patch.object(guides_module, "SOLUTION_IMAGE_EXECUTOR", executor):
                card = GuideHomeCard(guide, variant="dofus", progress=(0, 1, "todo"))
                try:
                    card.show()
                    self.app.processEvents()
                    self.assertEqual(len(executor.jobs), 1)
                    callback, args = executor.jobs[0]
                    self.assertEqual(tuple(args[1]), (str(corrupt), str(valid)))
                    callback(*args)
                    self.app.processEvents()

                    label = card.findChild(QLabel, "GuideDofusImage")
                    self.assertIsNotNone(label)
                    self.assertIsNotNone(label.pixmap())
                    self.assertFalse(label.pixmap().isNull())
                    self.assertTrue(ENCYCLOPEDIA_IMAGE_SERVICE.get_scaled(corrupt, QSize(30, 30)).isNull())
                    self.assertFalse(ENCYCLOPEDIA_IMAGE_SERVICE.get_scaled(valid, QSize(30, 30)).isNull())
                finally:
                    card.deleteLater()
                    self.app.processEvents()

    def test_worker_result_is_ignored_after_card_is_destroyed(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "guide.png"
            self._png(path)
            guide = Guide(
                id="destroyed-image",
                title="Guide détruit",
                category="dofus",
                image_path=str(path),
            )
            executor = _FakeExecutor()

            with patch.object(guides_module, "SOLUTION_IMAGE_EXECUTOR", executor):
                card = GuideHomeCard(guide, variant="dofus", progress=(0, 1, "todo"))
                card.show()
                self.app.processEvents()
                self.assertEqual(len(executor.jobs), 1)
                callback, args = executor.jobs[0]
                card.deleteLater()
                QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
                self.assertTrue(executor.futures[0].cancelled)

                callback(*args)
                self.app.processEvents()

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

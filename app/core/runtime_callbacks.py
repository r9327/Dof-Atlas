"""What the runtime tells the application, always on the application's own thread."""
from __future__ import annotations

import threading
from collections.abc import Callable

from PySide6.QtCore import QObject, Signal, Slot


class RuntimeCallbackBridge(QObject):
    """Marshal worker callbacks back to the QObject thread that created runtime."""

    statusRequested = Signal(int, str)
    activeRequested = Signal(int, bool)
    copyPositionRequested = Signal()

    def __init__(
        self, status_callback: Callable[[str], None], active_callback: Callable[[bool], None],
        copy_position_callback: Callable[[], None] | None = None,
    ) -> None:
        super().__init__()
        self._status_callback = status_callback
        self._active_callback = active_callback
        self._copy_position_callback = copy_position_callback
        self._sequence_lock = threading.Lock()
        self._status_sequence = 0
        self._active_sequence = 0
        # AutoConnection is intentional: UI-thread emissions stay synchronous,
        # worker-thread emissions are queued onto this bridge's Qt thread.
        self.statusRequested.connect(self._deliver_status)
        self.activeRequested.connect(self._deliver_active)
        self.copyPositionRequested.connect(self._deliver_copy_position)

    def publish_status(self, text: str) -> None:
        with self._sequence_lock:
            self._status_sequence += 1
            sequence = self._status_sequence
        self.statusRequested.emit(sequence, str(text))

    def publish_active(self, active: bool) -> None:
        with self._sequence_lock:
            self._active_sequence += 1
            sequence = self._active_sequence
        self.activeRequested.emit(sequence, bool(active))

    @Slot(int, str)
    def _deliver_status(self, sequence: int, text: str) -> None:
        with self._sequence_lock:
            if int(sequence) != self._status_sequence:
                return
        self._status_callback(text)

    @Slot(int, bool)
    def _deliver_active(self, sequence: int, active: bool) -> None:
        with self._sequence_lock:
            if int(sequence) != self._active_sequence:
                return
        self._active_callback(bool(active))

    @Slot()
    def _deliver_copy_position(self) -> None:
        if self._copy_position_callback is not None:
            self._copy_position_callback()


__all__ = ["RuntimeCallbackBridge"]

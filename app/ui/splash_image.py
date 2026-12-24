from __future__ import annotations

import re
import sys
from collections import deque

from PySide6.QtGui import QImage


_BACKGROUND_BRIGHTNESS_MAX = 42
_BACKGROUND_COLOR_SPREAD_MAX = 18
_BACKGROUND_RUN = re.compile(rb"\x01+")


def _is_background_rgb(red: int, green: int, blue: int) -> bool:
    brightness = max(red, green, blue)
    color_spread = brightness - min(red, green, blue)
    return (
        brightness <= _BACKGROUND_BRIGHTNESS_MAX
        and color_spread <= _BACKGROUND_COLOR_SPREAD_MAX
    )


class _BackgroundColours(dict):
    """Background verdict of each RGBA8888 pixel value, judged on first use."""

    def __missing__(self, colour: int) -> bool:
        verdict = self[colour] = _is_background_rgb(*colour.to_bytes(4, sys.byteorder)[:3])
        return verdict


def _clear_connected_background_qrgb(image: QImage) -> QImage:
    """Portable fallback avoiding QColor allocation while keeping exact semantics."""

    width = image.width()
    height = image.height()
    visited = bytearray(width * height)
    queue: deque[int] = deque()

    for x in range(width):
        queue.append(x)
        if height > 1:
            queue.append((height - 1) * width + x)
    for y in range(1, max(1, height - 1)):
        queue.append(y * width)
        if width > 1:
            queue.append(y * width + width - 1)

    while queue:
        index = queue.popleft()
        if visited[index]:
            continue
        visited[index] = 1
        x = index % width
        y = index // width
        pixel = int(image.pixel(x, y))
        red = (pixel >> 16) & 0xFF
        green = (pixel >> 8) & 0xFF
        blue = pixel & 0xFF
        if not _is_background_rgb(red, green, blue):
            continue

        image.setPixel(x, y, pixel & 0x00FFFFFF)
        if x > 0:
            queue.append(index - 1)
        if x + 1 < width:
            queue.append(index + 1)
        if y > 0:
            queue.append(index - width)
        if y + 1 < height:
            queue.append(index + width)
    return image


def clear_connected_dark_background(image: QImage) -> QImage:
    """Make only edge-connected near-black neutral pixels transparent.

    The visual rule is intentionally identical to the historical splash flood
    fill. The fast path works directly on RGBA8888 bytes and on whole horizontal
    runs instead of single pixels: the 1254 px product icon is cleaned before the
    first window can appear. A QRgb fallback preserves the exact behavior if a
    PySide build does not expose a writable image buffer.
    """

    if image.isNull() or image.width() <= 0 or image.height() <= 0:
        return image

    rgba = image.convertToFormat(QImage.Format_RGBA8888)
    width = rgba.width()
    height = rgba.height()
    bytes_per_line = rgba.bytesPerLine()

    try:
        raw = rgba.bits()
        if hasattr(raw, "setsize"):
            raw.setsize(rgba.sizeInBytes())
        pixels = memoryview(raw).cast("B")
        if len(pixels) < rgba.sizeInBytes():
            raise BufferError("QImage buffer view is shorter than sizeInBytes")
    except (BufferError, TypeError, ValueError, AttributeError):
        return _clear_connected_background_qrgb(rgba)

    # An artwork holds few distinct colours: judge each one once, then let
    # C-level operations mark the background of a whole row.
    colours = pixels.cast("I")
    row_length = bytes_per_line // 4
    background = _BackgroundColours()
    row_runs = []
    for y in range(height):
        start = y * row_length
        mask = bytes(map(background.__getitem__, colours[start:start + width]))
        row_runs.append([match.span() for match in _BACKGROUND_RUN.finditer(mask)])

    # Fill from the borders, one horizontal run at a time.
    pending: list[tuple[int, tuple[int, int]]] = []

    def reach(y: int, first: int, last: int) -> None:
        """Queue the runs of row ``y`` sharing a column with [first, last)."""
        remaining = []
        for run in row_runs[y]:
            if run[0] < last and run[1] > first:
                pending.append((y, run))
            else:
                remaining.append(run)
        row_runs[y] = remaining

    reach(0, 0, width)
    reach(height - 1, 0, width)
    for y in range(1, height - 1):
        reach(y, 0, 1)
        reach(y, width - 1, width)
    while pending:
        y, (first, last) = pending.pop()
        offset = y * bytes_per_line
        pixels[offset + first * 4 + 3:offset + last * 4:4] = bytes(last - first)
        if y > 0:
            reach(y - 1, first, last)
        if y + 1 < height:
            reach(y + 1, first, last)

    return rgba


__all__ = ["clear_connected_dark_background"]

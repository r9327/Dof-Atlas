from __future__ import annotations

from typing import Literal

from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon, QImage, QPixmap
from PySide6.QtWidgets import (
    QFrame,
    QLayout,
    QPushButton,
    QScrollArea,
    QWidget,
)

from app.constants import APP_ICON_PATH
from app.core.file_stamp import mtime_ctime_size_stamp
from app.ui.splash_image import clear_connected_dark_background
from app.ui.unity_palette import (
    UNITY_SIZES_PX,
)

BUTTON_OBJECT_NAMES = {
    "primary": "PrimaryActionButton",
    "secondary": "SecondaryButton",
    "selected": "ActiveButton",
    "danger": "DangerButton",
    # Existing Zaap favorite QSS role, now selected through AtlasButton.
    "zaap_favorite": "favoriteChipName",
}

_APPLICATION_ICON: QIcon | None = None
_APPLICATION_ICON_STAMP: tuple[str, tuple[int, int, int] | None] | None = None


def atlas_application_icon() -> QIcon:
    """Return a cheap copy of the product icon from the canonical source asset."""

    global _APPLICATION_ICON, _APPLICATION_ICON_STAMP
    stamp = (str(APP_ICON_PATH), mtime_ctime_size_stamp(APP_ICON_PATH))
    if _APPLICATION_ICON is None or stamp != _APPLICATION_ICON_STAMP:
        if APP_ICON_PATH.is_file():
            source = QImage(str(APP_ICON_PATH))
            if source.isNull():
                _APPLICATION_ICON = QIcon(str(APP_ICON_PATH))
            else:
                # The splash already removes the edge-connected dark square
                # from this exact artwork. Do the same for the brand, tray,
                # dialogs and taskbar instead of showing a black tile.
                image = clear_connected_dark_background(source)
                _APPLICATION_ICON = QIcon(QPixmap.fromImage(image))
        else:
            _APPLICATION_ICON = QIcon()
        _APPLICATION_ICON_STAMP = stamp
    # QIcon is implicitly shared; copying preserves caller value semantics while
    # avoiding repeated file-backed icon construction during shell/dialog setup.
    return QIcon(_APPLICATION_ICON)


def refresh_unity_widget_style(widget: QWidget) -> None:
    """Repolish shared Qt property/object-name styles without local QSS."""
    style = widget.style()
    style.unpolish(widget)
    style.polish(widget)
    widget.update()


def set_unity_widget_property(widget: QWidget, name: str, value: object) -> bool:
    """Update a dynamic Qt style property only when its value changed."""
    if widget.property(name) == value:
        return False
    widget.setProperty(name, value)
    refresh_unity_widget_style(widget)
    return True


def set_unity_widget_object_name(widget: QWidget, object_name: str) -> bool:
    """Repolish only when a widget's indexed QSS object-name role changes."""
    if widget.objectName() == object_name:
        return False
    widget.setObjectName(object_name)
    refresh_unity_widget_style(widget)
    return True


def configure_unity_scroll_area(
    area: QScrollArea, *, borderless: bool = False,
    vertical_policy: Qt.ScrollBarPolicy | None = None,
    horizontal_policy: Qt.ScrollBarPolicy = Qt.ScrollBarAlwaysOff,
) -> QScrollArea:
    """Set the native Organizer scroll policy.

    Layouts, contents, object names and scroll ownership remain with callers.
    """
    area.setWidgetResizable(True)
    area.viewport().setAutoFillBackground(False)
    area.setHorizontalScrollBarPolicy(horizontal_policy)
    if borderless:
        area.setFrameShape(QFrame.NoFrame)
    if vertical_policy is not None:
        area.setVerticalScrollBarPolicy(vertical_policy)
    return area


def clear_unity_widget_layout(
    layout: QLayout, *, hide_widgets: bool = False,
    recursive: bool = False, detach_widgets: bool = True,
) -> None:
    """Clear Qt layouts without replacing their ownership or rendering policy.

    Nested item layouts are walked only when requested.
    """
    while layout.count():
        item = layout.takeAt(0)
        widget = item.widget()
        if widget is not None:
            if hide_widgets:
                widget.hide()
            if detach_widgets:
                widget.setParent(None)
            widget.deleteLater()
        elif recursive:
            child_layout = item.layout()
            if child_layout is not None:
                clear_unity_widget_layout(
                    child_layout, hide_widgets=hide_widgets,
                    recursive=True, detach_widgets=detach_widgets,
                )


class AtlasButton(QPushButton):
    """Shared push button whose visual variants are owned by the global theme."""

    def __init__(
        self,
        text: str,
        parent: QWidget | None = None,
        *,
        variant: str | None = None,
        size: Literal["compact", "normal", "large"] | None = None,
    ) -> None:
        super().__init__(text, parent)
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumHeight(UNITY_SIZES_PX["control_compact"])
        if size == "compact":
            self.setProperty("atlasCompactButton", True)
        if size is not None:
            self.setFixedHeight(UNITY_SIZES_PX[f"control_{size}"])
        if variant:
            self.set_variant(variant)

    def set_variant(self, variant: str) -> None:
        try:
            object_name = BUTTON_OBJECT_NAMES[variant]
        except KeyError as exc:
            raise ValueError(f"Unknown AtlasButton variant: {variant}") from exc
        self.set_style_name(object_name)

    def set_style_name(self, object_name: str) -> None:
        """Refresh a changed shared Qt style role without recreating the button."""
        set_unity_widget_object_name(self, object_name)

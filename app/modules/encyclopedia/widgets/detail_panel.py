from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QScrollArea, QVBoxLayout, QWidget
from app.ui.components import clear_unity_widget_layout, configure_unity_scroll_area


class DetailPanel(QScrollArea):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("EncyclopediaDetailPanel")
        configure_unity_scroll_area(
            self, borderless=True, horizontal_policy=Qt.ScrollBarAsNeeded,
        )
        self.content = QWidget()
        self.content.setObjectName("EncyclopediaDetailContent")
        self.layout = QVBoxLayout(self.content)
        self.layout.setContentsMargins(10, 10, 10, 10)
        self.layout.setSpacing(8)
        self.setWidget(self.content)

    def clear_content(self) -> None:
        clear_unity_widget_layout(self.layout)

    def finish(self) -> None:
        self.layout.addStretch(1)

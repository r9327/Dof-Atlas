"""Read-only continuous page of an authored source."""
from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QFrame,
    QLabel,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from app.ui.unity_palette import (
    UNITY_GUIDE_READING_METRICS_PX as GUIDE_READING_METRICS,
)
from app.modules.encyclopedia.services.guide_source_reading_pages import (
    source_dungeon_target,
)
from app.modules.encyclopedia.services.guide_source_rich_blocks import image_bytes
from app.modules.encyclopedia.views.shared_manual_card_text import (
    SourceTextCard, _GuideZoomableSourceImage, copy_source_link,
)
from app.modules.encyclopedia.views.shared_manual_objectives import (
    _source_dungeon_checks, _source_monster_control,
)


class _GuideContinuousSourcePage(QFrame):
    """ONE indexed reader containing whole authored blocks, never step cards."""

    def __init__(
        self, entries: tuple[dict[str, Any], ...],
        *, parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("GuideManualSheet")
        self.setProperty("sourceContinuousReading", True)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Maximum)
        layout = QVBoxLayout(self)
        spacing = GUIDE_READING_METRICS
        layout.setContentsMargins(
            spacing["sheet_horizontal"], spacing["sheet_vertical"],
            spacing["sheet_horizontal"], spacing["sheet_vertical"],
        )
        layout.setSpacing(spacing["reading_gap"])
        layout.setAlignment(Qt.AlignTop)
        for entry in entries:
            block = entry["block"]
            kind = block["type"]
            if kind in {"paragraph", "heading", "checklist_item"}:
                if kind == "checklist_item" and _source_monster_control(layout, block["item"]):
                    continue
                runs = (
                    block["item"].get("runs") or [{
                        "text": block["item"]["text"], "role": "plain",
                    }]
                    if kind == "checklist_item" else block["runs"]
                )
                label = QLabel(self)
                label.setObjectName(
                    "GuideManualSectionTitle" if kind == "heading"
                    else "GuideManualSourceChecklistText" if kind == "checklist_item"
                    else "GuideManualLine"
                )
                label.setTextFormat(Qt.RichText)
                label.setTextInteractionFlags(Qt.TextBrowserInteraction)
                label.setOpenExternalLinks(False)
                label.linkActivated.connect(self._open_source_link)
                # A metadata-only review has no Atlas navigator. References
                # stay readable without opening a browser.
                label.setText(SourceTextCard._source_rich_markup(
                    runs, local_entity_links=False,
                ))
                label.setWordWrap(True)
                layout.addWidget(label)
                dungeon_id = source_dungeon_target(runs)
                if dungeon_id is not None:
                    _source_dungeon_checks(layout, dungeon_id, runs)
            elif kind == "image":
                image = _GuideZoomableSourceImage(self)
                pix = QPixmap()
                if pix.loadFromData(image_bytes(block)):
                    image.set_source_pixmap(pix, str(block["alt"]))
                else:
                    image.setText("Image source non affichable : " + str(block["alt"]))
                layout.addWidget(image)
            else:
                raise ValueError("Unsupported original source block: " + kind)

    _open_source_link = staticmethod(copy_source_link)

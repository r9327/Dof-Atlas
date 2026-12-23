"""Craft leveling dialog and the exact identity of its suggested recipes."""
from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QFrame, QHBoxLayout, QLabel, QWidget

from app import local_data_cache
from app.constants import LOGGER
from app.core.item_identity import item_id
from app.core.numbers import INT32_MAX, exact_native_integer
from app.storage import IconCache
from app.ui.components import AtlasButton, AtlasDialog
from app.ui.unity_palette import UNITY_MODULE_GEOMETRY_PX

CRAFT_GEOMETRY = UNITY_MODULE_GEOMETRY_PX["craft"]


def leveling_quantity(craft: dict[str, Any]) -> int | None:
    """Return the amount to add, or None when the row states an invalid one."""
    raw = craft.get("quantity")
    # Historic rows can omit the quantity or store an integer as text.
    # An explicit invalid amount must never silently become one item.
    return exact_native_integer(1 if raw is None else raw, INT32_MAX)


def resolve_leveling_item(craft: dict[str, Any], find_by_name) -> dict[str, Any] | None:
    """Keep the recipe result identity: a name can belong to several items."""
    if "ankama_id" not in craft:
        # Editorial and harvest rows carry names rather than native IDs.
        return find_by_name(craft.get("name", ""))
    ident = craft["ankama_id"]
    if type(ident) is not int or ident <= 0:
        return None
    try:
        item = local_data_cache.get_item(ident)
    except Exception as exc:
        LOGGER.debug("Objet leveling %s indisponible : %s", ident, exc)
        return None
    # The compatibility adapter can also resolve an internal SQLite row ID.
    # It must not be accepted as evidence for a different Ankama identity.
    if (not isinstance(item, dict) or type(item.get("ankama_id")) is not int
            or item["ankama_id"] != ident or item_id(item) != ident):
        return None
    return item


class LevelingDialog(AtlasDialog):
    def __init__(self, job_name: str, guide: dict[str, Any], find_item_callback, add_craft_callback, parent: QWidget | None = None):
        super().__init__(parent, density="compact")
        self.find_item_callback = find_item_callback
        self.add_craft_callback = add_craft_callback
        self.icon_cache = IconCache(28)
        self.setAccessibleName("LevelingDialog")
        local = guide.get("source") == "atlas-local"
        harvest = local and guide.get("kind") == "harvest"
        self.setWindowTitle(f"{job_name} — Repères locaux" if local else f"{job_name} 0-200")
        self.resize(*CRAFT_GEOMETRY["leveling_dialog_size"])
        self.setWindowFlag(Qt.WindowStaysOnTopHint, True)

        root = self.content_layout
        self.add_header(f"{job_name} — Repères locaux" if local else f"{job_name} 0-200")
        if local:
            note = QLabel(
                "Ressources classées par progression, sans palier XP ni quantité garantie."
                if harvest else
                "Recettes du catalogue local accessibles par niveau. "
                "1 exemplaire est proposé par défaut : ce n'est pas une route XP optimisée."
            )
            note.setObjectName("MutedLabel")
            note.setWordWrap(True)
            root.addWidget(note)
        rows = self.add_scroll_rows()
        rows.setContentsMargins(0, 0, 0, 0)
        rows.setSpacing(5)
        entries = guide.get("entries") or []
        if not entries:
            empty = QLabel("Aucun guide leveling local pour ce métier.")
            empty.setAlignment(Qt.AlignCenter)
            rows.addWidget(empty)
        for entry in entries:
            craft = entry.get("craft") or {}
            item = resolve_leveling_item(craft, self.find_item_callback)
            row = QFrame()
            row.setObjectName("ListRow")
            layout = QHBoxLayout(row)
            layout.setContentsMargins(8, 5, 8, 5)
            layout.setSpacing(8)
            icon = QLabel()
            box = CRAFT_GEOMETRY["leveling_icon_box"]
            icon.setFixedSize(box, box)
            icon.setAlignment(Qt.AlignCenter)
            if item:
                icon.setPixmap(self.icon_cache.icon_for_item(item).pixmap(28, 28))
            layout.addWidget(icon)
            level = QLabel(str(entry.get("level_range", "")))
            level.setObjectName("LevelBadge")
            level.setFixedWidth(CRAFT_GEOMETRY["leveling_level_badge_width"])
            level.setAlignment(Qt.AlignCenter)
            layout.addWidget(level)
            quantity = leveling_quantity(craft)
            recipe = QLabel(
                f"Récolter : {craft.get('name', '')}" if harvest
                else f"{quantity if quantity is not None else '?'} x {craft.get('name', '')}"
            )
            recipe.setObjectName("CompactLabel")
            recipe.setWordWrap(False)
            layout.addWidget(recipe, 1)
            add = AtlasButton("Copier" if harvest else "+", variant="primary")
            add.setFixedSize(
                CRAFT_GEOMETRY["leveling_copy_action_width"] if harvest
                else CRAFT_GEOMETRY["leveling_add_action_width"],
                CRAFT_GEOMETRY["leveling_action_height"],
            )
            if harvest:
                add.clicked.connect(
                    lambda _checked=False, name=craft.get("name", ""):
                    QApplication.clipboard().setText(name)
                )
            else:
                add.clicked.connect(lambda _checked=False, target=craft: self.add_craft_callback(target))
                if quantity is None:
                    add.setEnabled(False)
                    add.setToolTip("Quantité de recette invalide.")
                elif "ankama_id" in craft and item is None:
                    add.setEnabled(False)
                    add.setToolTip("Résultat exact de la recette indisponible dans le catalogue local.")
            layout.addWidget(add)
            rows.addWidget(row)
        rows.addStretch(1)

        close = AtlasButton("Fermer", variant="secondary")
        close.clicked.connect(self.accept)
        self.add_action_row(close)

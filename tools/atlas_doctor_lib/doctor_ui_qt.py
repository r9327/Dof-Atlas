from __future__ import annotations

"""Vetted real Guide/Encyclopedia scenario, invoked only by Doctor UI.

Application imports deliberately occur after the coordinator has isolated all
mutable paths. There is one scene, one Qt thread and one evidence directory.
"""

import json
import os
import platform
import sys
import time
import traceback
from collections import Counter
from pathlib import Path

from tools.atlas_doctor_lib.doctor_ui import required_assertions, verdict, write_json


def settle(predicate=lambda: True, timeout=3.0) -> bool:
    from PySide6.QtCore import QCoreApplication, QEvent
    from PySide6.QtWidgets import QApplication

    end = time.monotonic() + timeout
    # DeferredDelete is not delivered by a processEvents-only loop.
    while True:
        QApplication.processEvents()
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
        # The production event loop releases the GIL while it waits.  QTest's
        # nested qWait can retain it on Windows and starve Atlas' Python detail
        # workers, turning a sub-second load into a false UI timeout.
        time.sleep(0.01)
        # Deliver layout, scroll and timer work that became ready while the
        # thread scheduler was yielded, matching the next real event-loop turn.
        QApplication.processEvents()
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
        if predicate():
            return True
        if time.monotonic() >= end:
            return False


def widget_tree(root) -> list[dict]:
    from PySide6.QtCore import QPoint
    from PySide6.QtWidgets import QAbstractButton, QLabel, QWidget

    nodes = []

    def visit(widget, parent_id=None, rank=0):
        if len(nodes) >= 5000:
            raise RuntimeError("Widget inventory exceeds bounded V1 scene")
        name = widget.objectName() or type(widget).__name__
        key = f"{parent_id}/{name}[{rank}]" if parent_id else name
        point = widget.mapTo(root, QPoint(0, 0))
        rect = [point.x(), point.y(), widget.width(), widget.height()]
        # Some production widgets expose a `layout` attribute that shadows the
        # QWidget method. Use the actual Qt descriptor for the inventory.
        layout = QWidget.layout(widget)
        row = {"id": key, "parent": parent_id, "rank": rank,
               "overlay_index": len(nodes),
               "class": type(widget).__name__, "objectName": widget.objectName(),
               "visible": widget.isVisible(), "hidden": widget.isHidden(),
               "enabled": widget.isEnabled(), "rect": rect,
               "layout": type(layout).__name__ if layout else None,
               "layout_count": layout.count() if layout else 0,
               "accessible_name": widget.accessibleName(),
               "tooltip": widget.toolTip()[:160],
               "source": type(widget).__module__ + "." + type(widget).__qualname__}
        owner = widget
        while owner is not None:
            card = getattr(owner, "card", None)
            if isinstance(card, dict) and card.get("manual_stage_id"):
                row["business_anchor"] = {"stage_id": card["manual_stage_id"],
                                          "guide_id": getattr(getattr(owner, "service", None), "guide_id", "guide_complet")}
                break
            owner = owner.parentWidget()
        # Only the isolated public-data scene is exported, never an arbitrary window.
        if isinstance(widget, (QLabel, QAbstractButton)):
            row["text"] = widget.text()[:240]
        if isinstance(widget, QAbstractButton):
            row.update(checkable=widget.isCheckable(), checked=widget.isChecked())
            family = {"GuideManualQuestInlineButton": "quest-navigation",
                      "GuideManualPageCheck": "manual-page-progress",
                      "GuideManualCombatCheck": "combat-objective-progress",
                      "GuideManualPrev": "page-navigation", "GuideManualNextButton": "page-navigation",
                      "GuideManualGuideButton": "catalog-navigation",
                      "GuideManualProgressLock": "route-lock"}.get(widget.objectName())
            row.update(control_family=family or "unmapped",
                       oracle_provider="Doctor V1 scenario assertions" if family else None,
                       coverage="CONTRACT_AVAILABLE" if family else "NOT_COVERED")
        nodes.append(row)
        for i, child in enumerate(widget.children()):
            if isinstance(child, QWidget):
                visit(child, key, i)

    visit(root)
    return nodes


def click_target(root, target, scroll=None) -> dict:
    """Check the real stacking/clip result before sending a QTest mouse event."""
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QCheckBox

    if scroll is not None and scroll.isAncestorOf(target):
        scroll.ensureWidgetVisible(target, 8, 8)
        settle()
    points = [target.rect().center(), target.visibleRegion().boundingRect().center()]
    if isinstance(target, QCheckBox):
        points.insert(0, QPoint(8, target.height() // 2))
    accessible = False
    point = points[0]
    hit = None
    for candidate in points:
        candidate_hit = root.childAt(target.mapTo(root, candidate))
        if (target.isVisible() and target.isEnabled()
                and (candidate_hit is target or candidate_hit is not None and target.isAncestorOf(candidate_hit))):
            point, hit, accessible = candidate, candidate_hit, True
            break
    result = {"accessible": bool(accessible), "target": target.objectName(),
              "hit": hit.objectName() if hit else None,
              "point": [point.x(), point.y()]}
    names = []
    ancestor = target
    while ancestor is not None:
        names.append(ancestor.objectName() or type(ancestor).__name__)
        if ancestor is root:
            break
        ancestor = ancestor.parentWidget()
    result["source_widget_path"] = "/".join(reversed(names))
    if accessible:
        QTest.mouseClick(target, Qt.LeftButton, Qt.NoModifier, point)
        settle()
    return result


def geometry_observations(root, view) -> dict:
    from PySide6.QtCore import QPoint
    from PySide6.QtWidgets import QAbstractButton

    buttons = [b for b in view.findChildren(QAbstractButton) if b.isVisible()]
    collisions = []
    for i, left in enumerate(buttons):
        a = left.visibleRegion().translated(left.mapTo(root, QPoint()))
        for right in buttons[i + 1:]:
            if left.isAncestorOf(right) or right.isAncestorOf(left):
                continue
            b = right.visibleRegion().translated(right.mapTo(root, QPoint()))
            intersection = a.intersected(b).boundingRect()
            if intersection.width() > 2 and intersection.height() > 2:
                collisions.append([left.objectName(), right.objectName()])
    inaccessible = []
    old_scroll = view.scroll.verticalScrollBar().value()
    for button in buttons:
        if not button.isEnabled():
            continue
        if view.scroll.isAncestorOf(button):
            view.scroll.ensureWidgetVisible(button, 8, 8)
            settle()
        point = button.rect().center()
        hit = root.childAt(button.mapTo(root, point))
        if hit is not button and not (hit is not None and button.isAncestorOf(hit)):
            inaccessible.append(button.objectName())
    view.scroll.verticalScrollBar().setValue(old_scroll)
    settle()
    viewport = view.scroll.viewport()
    # Compare content width as well as the scrollbar; AlwaysOff can hide overflow.
    overflow = view.content.width() > viewport.width() + 2
    return {"collisions": collisions, "inaccessible": inaccessible,
            "horizontal_overflow": overflow,
            "viewport": [viewport.width(), viewport.height()],
            "content_width": view.content.width()}


def bottom_guide_observations(root, view, expected_card) -> dict:
    """Inspect bottom viewport after a *real* scroll, not just saved PNGs.

    A full row's source text was verified separately by sheet_observations.
    This verifies which rows/buttons survive viewport clipping and hit testing.
    """
    from PySide6.QtCore import QPoint, QRect
    from PySide6.QtWidgets import QAbstractButton, QFrame, QLabel

    scroll = view.scroll
    viewport = scroll.viewport()
    bar = scroll.verticalScrollBar()
    bar.setValue(bar.maximum())
    settle()
    extent = bar.maximum()
    position = bar.value()
    origin = viewport.mapTo(root, QPoint(0, 0))
    viewport_rect = QRect(origin, viewport.size())
    # Several consecutive source steps may occupy the same scroll area.
    # The bottom viewport belongs to the *last* visible read-ahead card,
    # while validation/navigation still belong to the selected first card.
    sheets = [
        sheet for sheet in view.findChildren(QFrame, "GuideManualSheet")
        if sheet.isVisible()
    ]
    if not sheets:
        return {"status": "BLOCKED", "reason": "MISSING_REAL_GUIDE_SHEET"}
    expected_id = str(expected_card.get("manual_stage_id") or "")
    start = int(view.view_index)
    reading_range = getattr(view, "_reading_step_range", None)
    if callable(reading_range):
        indices = reading_range(start)
    else:
        indices = range(start, min(start + 1, len(view.service.cards)))
    expected_ids = [
        str(view.service.cards[i].get("manual_stage_id") or "")
        for i in indices
    ]
    actual_ids = [
        str(sheet.card.get("manual_stage_id") or "")
        for sheet in sheets
    ]
    if (
        not expected_id or not expected_ids or expected_ids[0] != expected_id
        or actual_ids != expected_ids
        or len(set(actual_ids)) != len(actual_ids)
        or any(sheet.parentWidget() is not view.content for sheet in sheets)
    ):
        return {
            "status": "FAIL", "reason": "BOTTOM_STAGE_CHANGED",
            "active_stage_id": expected_id,
            "mounted_stage_ids": actual_ids,
            "expected_stage_ids": expected_ids,
        }
    source_order_mismatches = []
    for displayed_sheet in sheets:
        authored_ids = displayed_sheet.card.get("manual_source_action_order")
        if authored_ids is None:
            continue
        source_rows = displayed_sheet.findChildren(QFrame, "GuideManualLineRow")
        qt_ids = [
            str(row.property("sourceActionId") or "")
            for row in source_rows
        ]
        if qt_ids != authored_ids:
            source_order_mismatches.append({
                "stage_id": displayed_sheet.card.get("manual_stage_id"),
                "authored_action_ids": authored_ids,
                "rendered_action_ids": qt_ids,
            })
    sheet = sheets[-1]
    stage_id = actual_ids[-1]
    rows = sheet.findChildren(QFrame, "GuideManualLineRow")
    visible_rows = []
    text_labels = 0
    for line in rows:
        if not line.isVisible():
            continue
        region = line.visibleRegion().boundingRect()
        pos = line.mapTo(root, region.topLeft())
        exposed = QRect(pos, region.size()).intersected(viewport_rect)
        if exposed.width() < 12 or exposed.height() < 6:
            continue
        labels = [label for label in line.findChildren(QLabel)
                  if label.isVisible() and label.text().strip()]
        text_labels += len(labels)
        visible_rows.append({
            "y": exposed.y(), "height": exposed.height(), "text_label_count": len(labels),
            "source_widget_path": line.objectName(),
        })
    buttons = []
    occluded = []
    for button in sheet.findChildren(QAbstractButton):
        if not button.isVisible() or not button.isEnabled():
            continue
        region = button.visibleRegion().boundingRect()
        pos = button.mapTo(root, region.topLeft())
        exposed = QRect(pos, region.size()).intersected(viewport_rect)
        if exposed.width() < 9 or exposed.height() < 9:
            continue
        # Use the center of the actually exposed area rather than a logical
        # center potentially outside the viewport after scroll clipping.
        hit = root.childAt(exposed.center())
        reachable = bool(hit is button or
                         (hit is not None and button.isAncestorOf(hit)))
        name = button.objectName() or type(button).__name__
        buttons.append({"name": name, "reachable": reachable,
                        "hit": hit.objectName() if hit is not None else None})
        if not reachable:
            occluded.append(name)
    hidden_horizontal = (view.content.width() > viewport.width() + 2
                         or scroll.horizontalScrollBar().maximum() > 2)
    # A page that fits needs no scrolling; expose the reason rather than
    # calling it evidence of below-fold coverage.
    issues = []
    if position != extent:
        issues.append("BOTTOM_NOT_REACHED")
    if hidden_horizontal:
        issues.append("HIDDEN_HORIZONTAL_OVERFLOW")
    if source_order_mismatches:
        issues.append("SOURCE_ACTION_ORDER_CHANGED")
    if extent > 0 and not rows:
        issues.append("BOTTOM_LINES_MISSING")
    elif rows and not visible_rows and extent > 0:
        issues.append("BOTTOM_LINES_CLIPPED")
    if visible_rows and text_labels == 0:
        issues.append("BOTTOM_LINE_TEXT_NOT_VISIBLE")
    if occluded:
        issues.append("BOTTOM_BUTTON_OCCLUDED")
    status = "FAIL" if issues else "PASS"
    return {
        "status": status, "reason": issues[0] if issues else
        "BOTTOM_CONTENT_EXPOSED" if extent > 0 else "PAGE_FITS_WITHOUT_SCROLL",
        "stage_id": stage_id, "expected_stage_id": expected_id,
        "mounted_stage_ids": actual_ids, "expected_stage_ids": expected_ids,
        "bottom_stage_id": stage_id,
        "source_order_mismatches": source_order_mismatches[:3],
        "scroll_position": position, "scroll_max": extent,
        "scroll_needed": bool(extent), "horizontal_overflow": hidden_horizontal,
        "line_rows_total": len(rows), "visible_line_rows": len(visible_rows),
        "visible_line_details": visible_rows[:10],
        "visible_line_text_labels": text_labels,
        "visible_buttons": buttons[:24], "occluded_buttons": occluded,
        "viewport": [viewport_rect.x(), viewport_rect.y(),
                     viewport_rect.width(), viewport_rect.height()],
        "limits": "Geometric viewport and hit-test evidence only; rich text pixel contrast under scroll is not certified.",
    }


class UiSession:
    def __init__(self, folder: Path, mode: str):
        self.folder = folder
        self.mode = mode
        self.assertions = []
        self.required = []
        self.evidence = []
        self.journal = []
        self.step = 0
        self.scenario = "setup"
        self.guide_id = ""
        self.card_id = ""
        self.started = time.monotonic()

    def snapshot(self, root) -> list[str]:
        from PySide6.QtGui import QColor, QPainter, QPen
        from PySide6.QtCore import QRect

        self.step += 1
        # The consolidated 5-scenario run includes four extra real PR254
        # catalog captures plus nine mandatory preparation checks across three
        # real Guide scenarios. Keep a strict 144-action ceiling, never an
        # unbounded capture or repeated GUI traversal.
        if self.step > 144:
            raise RuntimeError("Doctor UI action budget exceeded")
        prefix = f"{self.step:03d}-{self.scenario}"
        tree = widget_tree(root)
        files = [prefix + "-tree.json"]
        write_json(self.folder / files[0], tree)
        if self.mode in {"all", "capture"}:
            # Capture the actual backdrop under translucent page surfaces.
            # QWidget.grab() on a transparent child alone drops its parent paint.
            backdrop = getattr(root, "_doctor_backdrop", None)
            if backdrop is not None:
                backdrop.resize(root.size())
                pixmap = backdrop.grab()
            else:
                pixmap = root.grab()
            if pixmap.isNull() or not pixmap.save(str(self.folder / (prefix + ".png"))):
                raise RuntimeError("Qt PNG capture failed")
            files.append(prefix + ".png")
            if self.step == 1:
                overlay = pixmap.copy()
                painter = QPainter(overlay)
                painter.setPen(QPen(QColor("orange"), 1))
                for i, row in enumerate(tree):
                    if row["visible"] and row["objectName"].startswith("GuideManual"):
                        painter.drawRect(QRect(*row["rect"]))
                        painter.drawText(row["rect"][0], row["rect"][1] + 10, str(i))
                painter.end()
                overlay_name = prefix + "-blocks.png"
                if not overlay.save(str(self.folder / overlay_name)):
                    raise RuntimeError("Qt block overlay failed")
                files.append(overlay_name)
        self.evidence.extend(files)
        return files

    def check(self, key, action, expected, observed, passed, root, *, status=None):
        assertion_id = self.scenario + "/" + key
        self.required.append(assertion_id)
        row = {"assertion_id": assertion_id, "control_id": key,
               "scenario_id": self.scenario, "guide_id": self.guide_id,
               "card_id": self.card_id, "action": action, "expected": expected,
               "observed": observed, "assertion_status": status or ("PASS" if passed else "FAIL"),
               "evidence_ids": self.snapshot(root),
               "source_widget_path": observed.get("click", {}).get("source_widget_path", root.objectName())
               if isinstance(observed, dict) else root.objectName()}
        self.assertions.append(row)
        self.journal.append({"sequence": self.step, "elapsed_seconds": round(time.monotonic() - self.started, 3), **row})
        # Durable journal survives a later Qt crash or timeout.
        write_json(self.folder / "actions.json", self.journal)


def configure_validation_fonts(app) -> dict:
    """Register Windows fonts for Qt's isolated offscreen scene, without app changes."""
    from PySide6.QtGui import QFont, QFontDatabase

    font_dir = Path(os.environ.get("WINDIR") or os.environ.get("SystemRoot") or "C:/Windows") / "Fonts"
    registered = []
    for filename in ("segoeui.ttf", "arial.ttf", "tahoma.ttf", "calibri.ttf"):
        path = font_dir / filename
        if path.is_file():
            token = QFontDatabase.addApplicationFont(str(path))
            if token >= 0:
                families = list(QFontDatabase.applicationFontFamilies(token))
                registered.append({"file": filename, "families": families})
    if registered and registered[0]["families"]:
        app.setFont(QFont(registered[0]["families"][0], 10))
    return {"windows_font_dir": font_dir.is_dir(), "loaded": registered,
            "application_font_family": app.font().family()}


def _glyph_signature(font, letter: str) -> str:
    import hashlib
    from PySide6.QtCore import QRect, Qt
    from PySide6.QtGui import QImage, QPainter

    canvas = QImage(96, 72, QImage.Format_ARGB32)
    canvas.fill(Qt.white)
    painter = QPainter(canvas)
    try:
        painter.setPen(Qt.black)
        painter.setFont(font)
        painter.drawText(QRect(0, 0, 96, 72), Qt.AlignCenter, letter)
    finally:
        painter.end()
    return hashlib.sha256(canvas.bits().tobytes()).hexdigest()


def glyph_legibility_probe(page, *, screenshots=()) -> dict:
    """Reject square/tofu substitutions for text in actual live widget fonts."""
    from PySide6.QtGui import QFont, QFontInfo, QFontMetrics
    from PySide6.QtWidgets import QLabel

    labels = [label for label in page.findChildren(QLabel)
              if label.isVisible() and label.text().strip()]
    title = next((label for label in labels if label.objectName() == "AchievementDetailTitle"), None)
    chosen = ([title] if title is not None else []) + [label for label in labels if label is not title][:3]
    samples = ("A", "W", "m", "é", "ç", "8")
    results = []
    for label in chosen:
        font = QFont(label.font())
        font.setPixelSize(34)
        metrics = QFontMetrics(font)
        signatures = {char: _glyph_signature(font, char) for char in samples}
        coverage = {char: bool(metrics.inFontUcs4(ord(char))) for char in samples}
        results.append({
            "widget": label.objectName(), "requested_font": font.family(),
            "resolved_font": QFontInfo(font).family(),
            "unique_raster_glyphs": len(set(signatures.values())),
            "glyph_coverage": coverage, "raster_sha256": signatures,
            "passed": all(coverage.values()) and len(set(signatures.values())) == len(samples),
        })
    # Actual PNG pixels are authoritative. Qt can report distinct available
    # glyphs while its live stylesheet still paints hundreds of identical
    # fallback squares, as observed in the old success screenshots.
    from PySide6.QtGui import QImage
    from tools.atlas_doctor_lib.ui_raster_oracle import detect_replacement_squares

    files = list(dict.fromkeys(Path(name) for name in screenshots))
    has_stored_captures = bool(files)
    # Exactly the PNGs actually attached to all prior assertions: a clean
    # final screen must not hide an earlier unreadable capture.
    if not files:
        frames = [("live-grab", page.grab().toImage())]
    else:
        frames = [(path.name, QImage(str(path))) for path in files]
    raster_checks = []
    for name, image in frames:
        if image.isNull():
            raster = {"status": "BLOCKED", "reason": "MISSING_OR_INVALID_PNG"}
        else:
            image = image.convertToFormat(QImage.Format_Grayscale8)
            raster = detect_replacement_squares(
                image.bits().tobytes(), image.width(), image.height(),
                image.bytesPerLine(),
            )
        raster_checks.append({"capture": name, **raster})
    failed_captures = [row for row in raster_checks if row["status"] != "PASS"]
    font_passed = bool(results) and all(r["passed"] for r in results)
    square_font_glyphs = any(
        row["unique_raster_glyphs"] < len(samples) for row in results
    )
    passed = font_passed and not failed_captures
    raster = {"status": "FAIL" if failed_captures else "PASS",
              "captures_checked": len(raster_checks),
              "total_hollow_boxes": sum(row.get("box_count", 0) for row in raster_checks),
              "bad_captures": failed_captures[:20],
              "captures": raster_checks}
    return {"status": "PASS" if passed else "FAIL",
            "reason": ("REPEATED_SCREENSHOT_TOFU"
                       if raster["status"] != "PASS"
                       and (has_stored_captures or not square_font_glyphs)
                       else "MISSING_OR_SQUARE_FONT_GLYPHS" if square_font_glyphs
                       else "MISSING_OR_SQUARE_FONT_GLYPHS" if not font_passed
                       else "FONT_RASTER_OK"),
            "sample_chars": list(samples), "labels": results,
            "screenshot_raster": raster,
            "limits": "Actual rendered raster plus sampled Qt font glyphs; not OCR or full visual/contrast certification."}


def build_scene(temp: Path):
    from PySide6.QtCore import QThread
    from PySide6.QtWidgets import QApplication
    from app.modules.encyclopedia.providers import AchievementProvider, GuideProvider, QuestProvider
    from app.modules.encyclopedia.services import QuestGraphService
    from app.modules.encyclopedia.views import EncyclopediaPage
    from app.quest_catalog_details import (
        ensure_detail_source_offsets,
        ensure_lazy_catalog_cache,
    )
    from app.ui.theme import atlas_stylesheet
    from app.ui.unity_skin import UnityBackdrop

    app = QApplication.instance() or QApplication([])
    app._doctor_font_registration = configure_validation_fonts(app)
    if QThread.currentThread() != app.thread():
        raise RuntimeError("Doctor UI must run on the Qt application thread")
    app.setStyleSheet(atlas_stylesheet())
    # Production blocks on the reconstructible startup cache domains before
    # exposing Encyclopedia.  Keep the Doctor scene equally cold and honest:
    # prepare only disk indexes, never the rich record asserted below.
    ensure_lazy_catalog_cache()
    ensure_detail_source_offsets()
    quests = QuestProvider()
    if quests.count() == 0:
        raise RuntimeError("Real public Quest catalog is empty")
    achievements = AchievementProvider(quest_provider=quests)
    achievements.load_all()
    guides = GuideProvider(quest_provider=quests, achievement_provider=achievements)
    guides.load_all()
    paths = {}
    for name in ("quests", "achievements", "guides", "profiles", "clients", "items"):
        paths[name] = temp / (name + ".json")
        write_json(paths[name], {})
    backdrop = UnityBackdrop()
    page = EncyclopediaPage(
        lambda _message: None, parent=backdrop, quest_provider=quests,
        achievement_provider=achievements, guide_provider=guides,
        quest_graph=QuestGraphService(quests, guides, achievements, eager=False),
        progress_path=paths["quests"], achievement_progress_path=paths["achievements"],
        guide_progress_path=paths["guides"], profile_path=paths["profiles"],
        client_index_path=paths["clients"], owned_items_path=paths["items"])
    page.resize(1200, 800)
    backdrop.resize(page.size())
    page._doctor_backdrop = backdrop
    page.destroyed.connect(backdrop.deleteLater)
    page.set_character_key("character:990000001")
    # Local Doctor-only source fixture: genuine canonical IDs with explicit
    # verification provenance. Never infer a progression ID from a slot/name.
    bindings_path = temp / "network_bindings.json"
    write_json(bindings_path, {"characters": {
        "990000001": {"name": "Doctor Alpha", "class_key": "feca",
                      "source": "verified_network_identity"},
        "990000002": {"name": "Doctor Beta", "class_key": "cra",
                      "source": "verified_network_identity"},
    }})
    # Guides offer connected characters only: both fixtures have an Organizer window.
    write_json(paths["clients"], {"clients": [
        {"slot": 1, "character_name": "Doctor Alpha", "character_key": "character:990000001", "class_key": "feca"},
        {"slot": 2, "character_name": "Doctor Beta", "character_key": "character:990000002", "class_key": "cra"},
    ]})
    # Upgrade through the production owner; no substitute Guide or navigation mock.
    owner = page.ensure_full_guides_view()
    from app.services.guide_participant_service import GuideParticipantService
    owner.guide_participant_service = GuideParticipantService(
        profile_path=paths["profiles"], client_index_path=paths["clients"],
        binding_path=bindings_path,
    )
    # The Encyclopedia may replace its Guides owner after returning to the
    # catalog. Reapply the same isolated source provider to the NEW owner.
    page._doctor_participant_service = owner.guide_participant_service
    if not owner._runtime_ready:
        owner.hydrate_runtime(graph=page._quest_graph)
    backdrop.show()
    page.show()
    settle()
    return app, page, owner


def open_guide(page, owner, guide_id):
    from app.modules.encyclopedia.constants import GUIDES_TAB
    from app.modules.encyclopedia.views.shared_manual_guide_view import SharedGuideManualView
    from shiboken6 import isValid

    page.tabs.setCurrentIndex(page.tab_labels().index(GUIDES_TAB))
    live_owner = owner
    if not isValid(owner) or page.guides_view is not owner:
        live_owner = page.ensure_full_guides_view()
    fixture_participants = getattr(page, "_doctor_participant_service", None)
    if fixture_participants is not None:
        live_owner.guide_participant_service = fixture_participants
    if not live_owner.select_guide(guide_id):
        raise RuntimeError("Guide cannot be opened: " + guide_id)
    settle()
    view = live_owner.stack.currentWidget()
    if not isinstance(view, SharedGuideManualView) or not view.service.cards:
        raise RuntimeError("Real SharedGuideManualView unavailable")
    return view


def mounted_action_line_html(sheet) -> list[str]:
    """Reconstruct one *visible* logical action per canonical Guide row.

    Recombine one copyable position with its paired action text.
    Other shapes remain separate so the comparison detects drift.
    """
    from PySide6.QtWidgets import QFrame, QLabel

    actual = []
    row_names = {"GuideManualLineRow", "GuideManualCombatLineRow"}
    for row in sheet.findChildren(QFrame):
        if row.objectName() not in row_names:
            continue
        labels = [
            widget for widget in row.findChildren(QLabel)
            if widget.parentWidget() is row
        ]
        positions = [
            label for label in labels
            if label.objectName() == "GuideManualPositionCopy"
        ]
        normal = [
            label for label in labels
            if label.objectName() != "GuideManualPositionCopy"
        ]
        if not positions:
            actual.extend(label.text() for label in normal)
            continue
        if (len(positions) == len(normal) == 1
                and 'href="travel-copy:' in positions[0].text()
                and normal[0].text().startswith("— ")):
            actual.append(positions[0].text() + " " + normal[0].text())
        else:
            # Leave malformed or duplicated rows visible to the comparison.
            actual.extend(label.text() for label in labels)
    return actual


def sheet_observations(view, expected_card) -> dict:
    """Check the selected sheet, plus bounded read-ahead as separate evidence.

    Only the selected source step may own active validation. Read-ahead cards
    are permitted if they match the exact next canonical service cards.
    Duplicates and stale extra widgets remain failures, never false PASS.
    """
    from PySide6.QtWidgets import QFrame

    sheets = [s for s in view.findChildren(QFrame, "GuideManualSheet") if s.isVisible()]
    expected_id = expected_card.get("manual_stage_id")
    selected_index = int(view.view_index)
    active = [
        sheet for sheet in sheets
        if getattr(sheet, "index", None) == selected_index
        or getattr(sheet, "card", {}).get("manual_stage_id") == expected_id
    ]
    actual_ids = [getattr(s, "card", {}).get("manual_stage_id") for s in sheets]
    expected_ids = [
        card.get("manual_stage_id")
        for card in view.service.cards[
            selected_index:selected_index + int(
                getattr(view, "READING_WINDOW_SIZE", 1)
            )
        ]
    ]
    if not expected_ids:
        expected_ids = [expected_id]
    read_ahead_ok = (
        actual_ids == expected_ids
        and len(set(actual_ids)) == len(actual_ids)
        and len(active) == 1
        and active[0].card.get("manual_stage_id") == expected_id
    )
    result = {
        "sheet_count": len(active),
        "total_sheet_count": len(sheets),
        "expected_stage_id": expected_id,
        "stage_ids": [
            s.card.get("manual_stage_id") for s in active
        ],
        "read_ahead_stage_ids": actual_ids,
        "read_ahead_expected_stage_ids": expected_ids,
        "read_ahead_ok": read_ahead_ok,
        "mounted": all(s.parentWidget() is view.content for s in sheets),
    }
    # Provenance-aware line oracle: inspect only the active sheet.
    # Following steps must not be treated as missing/stale active actions.
    expected = []
    if len(active) == 1:
        sheet = active[0]
        last_position = sheet._last_route_position_key
        sheet._last_route_position_key = ""
        sections = sheet._without_prepare_duplicates(
            view.service.manual_sections_for_card(view.character_key, expected_card)
        )
        for section_key in ("now", "opportunity", "keep", "boss", "before_leave"):
            rows = sections.get(section_key, [])
            for row in rows:
                text = str(row.get("text") or "").strip()
                if not text:
                    continue
                position = sheet._display_position(str(row.get("position") or ""))
                prefix = "⚠ " if row.get("kind") == "warning" else ""
                expected.append(sheet._format_line_html(
                    prefix, position, text, sheet._npc_names(text),
                    sheet._resource_names,
                ))
        sheet._last_route_position_key = last_position
        actual = mounted_action_line_html(sheet)
        result.update(
            missing_lines=list((Counter(expected) - Counter(actual)).elements())[:5],
            stale_or_duplicate_lines=list(
                (Counter(actual) - Counter(expected)).elements()
            )[:5],
            expected_line_count=len(expected),
            actual_line_count=len(actual),
        )
    else:
        result.update(
            missing_lines=["No unique active sheet"],
            stale_or_duplicate_lines=[],
        )
    return result


def check_sheet(session, page, view, key):
    card = view.service.cards[view.view_index]
    session.card_id = str(card.get("manual_stage_id") or "")
    observed = sheet_observations(view, card)
    ok = (
        observed["sheet_count"] == 1
        and observed["mounted"]
        and observed["stage_ids"] == [card.get("manual_stage_id")]
        and observed["read_ahead_ok"]
        and not observed["missing_lines"]
        and not observed["stale_or_duplicate_lines"]
    )
    session.check(
        key, "Inspect mounted sheet after Qt DeferredDelete",
        "One active canonical step, bounded read-ahead and exact lines",
        observed, ok, page,
    )



def guide_runtime_identity(service) -> str | None:
    """Identify the actual renderer without requiring nonexistent fields.

    Guide Succès has a distinct canonical runtime service without `guide_id`.
    Do not replace this identity check with the requested guide ID: the
    assertion must still catch the wrong renderer after a guide switch.
    """
    from app.modules.encyclopedia.services.guide_ultime_manual_runtime_service import (
        GuideUltimeManualRuntimeService,
    )

    guide_id = getattr(service, "guide_id", None)
    if guide_id is None and isinstance(service, GuideUltimeManualRuntimeService):
        return "guide_complet"
    return str(guide_id) if guide_id else None


def exercise_guide(session, page, owner, guide_id, repeats, smoke=False):
    from app.modules.encyclopedia.constants import GUIDES_TAB
    from PySide6.QtWidgets import QPushButton, QFrame, QCheckBox
    from shiboken6 import isValid

    session.guide_id = guide_id
    if session.mode in {"capture", "inspect"}:
        page.tabs.setCurrentIndex(page.tab_labels().index(GUIDES_TAB))
        page.resize(1200, 800)
        settle()
        session.card_id = "catalog"
        session.snapshot(page)
    view = open_guide(page, owner, guide_id)
    view._show_index(0)
    settle()
    if session.mode not in {"capture", "inspect"}:
        from PySide6.QtWidgets import QPushButton

        # The browsing character is NOT an implicit Valider recipient. Exercise
        # the real Qt selection flow before asserting manual persistence.
        primary_key = "character:990000001"
        view.participant_service.save_selected_keys(())
        view._refresh_participants_panel()
        view._render_window()
        settle()
        initial_button = view.findChild(QPushButton, "GuideManualPageCheck")
        # The UX deliberately keeps Valider clickable with no selected identity:
        # its first click must open the portrait picker, NEVER write anonymous
        # progress or silently use the browsing character. This is the actual
        # product contract, not the obsolete disabled-button expectation.
        empty_blocked = (
            view.selected_participant_keys() == ()
            and initial_button is not None and initial_button.isEnabled()
            and initial_button.text() == "Valider"
            and not view.participants_button.isChecked()
        )
        # Compare both verified identities before and after the click. A prior
        # completed step is legal; only an unrequested mutation is forbidden.
        progress_keys = ("character:990000001", "character:990000002")
        before_progress = tuple(view.service.page_checked(key, view.service.cards[0], 0)
                                for key in progress_keys)
        initial_enabled = initial_button.isEnabled() if initial_button is not None else None
        picker_click = (
            click_target(page, initial_button, view.scroll)
            if initial_button is not None else {"accessible": False}
        )
        after_progress = tuple(view.service.page_checked(key, view.service.cards[0], 0)
                               for key in progress_keys)
        no_anonymous_write = (
            not view._progress_participant_keys()
            and before_progress == after_progress
        )
        session.check(
            "participant-empty-blocked", "Click Valider with no explicitly selected characters",
            "Valider opens the portrait picker without saving progress to any character",
            {"selected": list(view.selected_participant_keys()),
             "validation_enabled": initial_enabled,
             "picker_open": view.participants_button.isChecked(),
             "click": picker_click, "anonymous_write": not no_anonymous_write},
            empty_blocked and picker_click["accessible"]
            and view.participants_button.isChecked() and no_anonymous_write, page,
        )
        if not view.participants_button.isChecked():
            view.participants_button.setChecked(True)
        settle()
        portrait = view._participant_buttons.get(primary_key)
        selection_click = (
            click_target(page, portrait) if portrait is not None
            else {"accessible": False, "reason": "MISSING_VERIFIED_CHARACTER"}
        )
        settle()
        selected = view.selected_participant_keys()
        live_button = view.findChild(QPushButton, "GuideManualPageCheck")
        session.check(
            "participant-explicit-selection", "QTest click verified Doctor character portrait",
            "Physical selection persisted, Valider targets only the selected canonical ID",
            {"click": selection_click, "selected": list(selected),
             "validation_enabled": live_button.isEnabled() if live_button else None},
            selection_click["accessible"] and selected == (primary_key,)
            and live_button is not None and live_button.isEnabled(), page,
        )
        view.participants_button.setChecked(False)
        settle()
    indices = (0,) if smoke else ((0, 2) if guide_id == "guide_complet" else (0, 7))
    if session.mode in {"capture", "inspect"}:
        for index in indices:
            view._show_index(index)
            settle()
            session.card_id = str(view.service.cards[index].get("manual_stage_id") or "")
            for width, height in ((1200, 800), (960, 640)):
                page.resize(width, height)
                settle()
                session.snapshot(page)
                view.scroll.verticalScrollBar().setValue(view.scroll.verticalScrollBar().maximum())
                settle()
                session.snapshot(page)
        view._show_index(0)
        page.resize(1200, 800)
        view.scroll.verticalScrollBar().setValue(0)
        settle()
        view.global_details_button.setChecked(True)
        view.preparation_button.setChecked(True)
        settle()
        session.snapshot(page)
        for filter_name in ("Potions", "Objets"):
            if view.preparation_filter.findText(filter_name) < 0:
                raise RuntimeError(f"Missing indexed preparation category: {filter_name}")
            view.preparation_filter.setCurrentText(filter_name)
            settle()
            session.snapshot(page)
        view.preparation_button.setChecked(False)
        view.global_details_button.setChecked(False)
        view.participants_button.setChecked(True)
        settle()
        session.snapshot(page)
        view.participants_button.setChecked(False)
        view.global_details_button.setChecked(True)
        settle()
        session.snapshot(page)
        return
    check_sheet(session, page, view, "open")
    for index in indices:
        if index >= len(view.service.cards):
            raise RuntimeError("Required canonical page missing")
        view._show_index(index)
        settle()
        for width, height in ((1200, 800), (960, 640)):
            page.resize(width, height)
            settle()
            check_sheet(session, page, view, f"page-{index + 1}-{width}")
            observed = geometry_observations(page, view)
            session.check(f"geometry-{index + 1}-{width}", "Resize, scroll each interactive target, Qt hit-test",
                          "No collision, inaccessible control or hidden horizontal overflow", observed,
                          not any(observed[k] for k in ("collisions", "inaccessible", "horizontal_overflow")), page)
            bottom = bottom_guide_observations(page, view, view.service.cards[index])
            session.check(
                f"bottom-{index + 1}-{width}",
                "Scroll real Guide to viewport bottom and inspect visible row text and button hit-tests",
                "Bottom reached; visible lines remain exposed, controls reachable, no horizontal overflow",
                bottom, bottom["status"] == "PASS", page,
                status="BLOCKED" if bottom["status"] == "BLOCKED" else None,
            )
            view.scroll.verticalScrollBar().setValue(0)
            settle()
    view._show_index(0)
    settle()
    # Exercise the real Preparation drawer in the verification campaign.
    # Historically only the Dev UI fiction was captured in CI, while the
    # production Guide drawer remained closed in every real route image.
    parent_click = click_target(page, view.global_details_button)
    settle()
    preparation_click = (
        click_target(page, view.preparation_button)
        if view.preparation_button.isVisible() else
        {"accessible": False, "reason": "NO_VISIBLE_PREPARATION_COMMAND"}
    )
    settle()
    preparation_open = (
        view.global_details_panel.isVisible()
        and view.preparation_panel.isVisible()
        and view.preparation_scroll.isVisible()
        and view.preparation_filter.isVisible()
    )
    session.check(
        "preparation-open",
        "Open the actual indexed Guide preparation drawer on Windows Qt",
        "Production panel, scroll area and category selector are visibly mounted",
        {
            "open": preparation_open,
            "parent_click": parent_click,
            "preparation_click": preparation_click,
            "visible_categories": [
                view.preparation_filter.itemText(i)
                for i in range(view.preparation_filter.count())
            ],
            "drawer_height": view.preparation_scroll.height(),
            "drawer_max_height": view.preparation_scroll.maximumHeight(),
            "loaded_needs": len(view._preparation_needs),
        },
        parent_click["accessible"] and preparation_click["accessible"]
        and preparation_open
        and bool(view._preparation_needs or view._preparation_preview)
        and 0 < view.preparation_scroll.height() <= view.preparation_scroll.maximumHeight(),
        page,
    )
    for filter_name in ("Potions", "Objets"):
        index = view.preparation_filter.findText(filter_name)
        if index < 0:
            session.check(
                "preparation-filter-" + filter_name.lower(),
                "Find production preparation category", "A real indexed filter exists",
                {"filter": filter_name, "available": False},
                False, page, status="BLOCKED",
            )
            continue
        view.preparation_filter.setCurrentIndex(index)
        settle()
        session.check(
            "preparation-filter-" + filter_name.lower(),
            "Switch production preparation category via the real combo",
            "Selected category stays visible and drawer retains valid geometry",
            {"selected": view.preparation_filter.currentText(),
             "panel_visible": view.preparation_panel.isVisible(),
             "drawer_height": view.preparation_scroll.height()},
            view.preparation_filter.currentText() == filter_name
            and view.preparation_panel.isVisible()
            and 0 < view.preparation_scroll.height() <= view.preparation_scroll.maximumHeight(),
            page,
        )
    view.preparation_button.setChecked(False)
    view.global_details_button.setChecked(False)
    settle()
    for turn in range(1 if smoke else repeats):
        previous_sheet = view.findChild(QFrame, "GuideManualSheet")
        click = click_target(page, view.next_button)
        observed = {"click": click, "index": view.view_index}
        session.check(f"next-{turn}", "QTest click Suivant", "Index 1 after real click",
                      observed, click["accessible"] and view.view_index == 1, page)
        session.check(f"destroy-{turn}", "Flush DeferredDelete", "Previous sheet destroyed",
                      {"old_sheet_alive": isValid(previous_sheet)}, not isValid(previous_sheet), page)
        click = click_target(page, view.prev_button)
        session.check(f"previous-{turn}", "QTest click Précédent", "Index 0 after real click",
                      {"click": click, "index": view.view_index}, click["accessible"] and view.view_index == 0, page)
        view.refresh_external_progress()
        settle()
        check_sheet(session, page, view, f"refresh-{turn}")
    # The obsolete Route lock was removed by the shared global-first header.
    # Two real Qt clicks now verify the canonical disclosure, its accessible
    # name and that expanding content never mutates Guide progression.
    disclosure = view.global_details_button
    if disclosure.isChecked():
        disclosure.setChecked(False)
        settle()
    progress_before = view.global_progress_bar.value()
    trace_path = session.folder / "runtime-trace.json"
    if not trace_path.exists():
        from tools.atlas_doctor_lib.runtime_observation import RuntimeObserver

        observer = RuntimeObserver(Path(__file__).resolve().parents[2], max_events=200)
        with observer:
            click = click_target(page, disclosure)
        write_json(trace_path, observer.report())
        session.evidence.append(trace_path.name)
    else:
        click = click_target(page, disclosure)
    settle()
    header = view.reading_header
    nested_metrics = (
        header.preparation_column.parentWidget() is view.global_details_panel
        and header.summary_column.parentWidget() is view.global_details_panel
        and header.summary_column.isVisible() == bool(view.service.cards)
        and header.preparation_column.isVisible()
        == bool(view._preparation_needs or view._preparation_preview)
    )
    expanded = disclosure.isChecked() and view.global_details_panel.isVisible() and nested_metrics
    session.check(
        "global-open", "QTest déplier Progression globale",
        "Real indexed panel visible; accessible name updated; progress unchanged",
        {"click": click, "expanded": expanded, "label": disclosure.accessibleName(),
         "progress_before": progress_before, "progress_after": view.global_progress_bar.value()},
        click["accessible"] and expanded
        and disclosure.accessibleName() == "Replier la progression globale"
        and view.global_progress_bar.value() == progress_before, page,
    )
    close_click = click_target(page, disclosure)
    settle()
    collapsed = (
        not disclosure.isChecked() and not view.global_details_panel.isVisible()
        and not header.preparation_column.isVisible()
        and not header.summary_column.isVisible()
        and view.global_progress_bar.isVisible()
    )
    session.check(
        "global-close", "QTest replier Progression globale",
        "Panel hidden; control accessible name restored; progress unchanged",
        {"click": close_click, "collapsed": collapsed, "label": disclosure.accessibleName(),
         "progress_before": progress_before, "progress_after": view.global_progress_bar.value()},
        close_click["accessible"] and collapsed
        and disclosure.accessibleName() == "Déplier la progression globale"
        and view.global_progress_bar.value() == progress_before, page,
    )
    # Blank temporary profile is never evidence for automatic in-game completion.
    card = view.service.cards[0]
    automatic = view.service.card_auto_complete(view.character_key, card)
    session.check("no-game-proof", "Evaluate automatic completion on blank profile", False, automatic, not automatic, page)
    button = view.findChild(QPushButton, "GuideManualPageCheck")
    character = view.character_key
    other_character = "character:990000002"
    if button is None:
        session.check("manual-persist", "Find current validation control",
                      "Real GuideManualPageCheck mounted", {"reason": "MISSING_PAGE_CHECK"},
                      False, page, status="BLOCKED")
        for required in ("manual-reopen", "character-isolation", "manual-restore"):
            session.check(required, "Unable to verify missing Guide validation control",
                          "Physical validation and durable undo required",
                          {"reason": "MISSING_PAGE_CHECK"}, False, page, status="BLOCKED")
    else:
        view.service.reload_progress()
        initial = view.service.page_checked(character, card, 0)
        expected_manual = not initial
        initial_visual = button.isChecked()
        before_index = view.view_index
        before_active_index = view.active_index
        click = click_target(page, button, view.scroll)
        view.service.reload_progress()
        saved = view.service.page_checked(character, card, 0)
        # Valider synchronously rebuilds the sheet AND may advance to the next
        # incomplete card. Its NEW button can legitimately be unchecked.
        live_button = view.findChild(QPushButton, "GuideManualPageCheck")
        checked = live_button.isChecked() if live_button else None
        after_index = view.view_index
        expected_active_index = view.service.first_incomplete_index(character)
        visible_card = view.service.cards[after_index] if 0 <= after_index < len(view.service.cards) else None
        visible_saved = (
            view.service.page_checked(character, visible_card, after_index)
            if visible_card is not None else None
        )
        mounted = (
            sheet_observations(view, visible_card)
            if visible_card is not None else {"sheet_count": 0, "stage_ids": []}
        )
        stage_matches = (
            visible_card is not None
            and mounted["sheet_count"] == 1
            and mounted["stage_ids"] == [visible_card.get("manual_stage_id")]
        )
        advanced = after_index != before_index
        destination_ok = (
            after_index == expected_active_index
            and stage_matches
            and checked == (visible_saved if advanced else expected_manual)
            and (not advanced or before_index == before_active_index)
        )
        session.check(
            "manual-persist", "QTest Valider then reload canonical persisted Guide progress",
            "Source page saved; rendered page matches canonical next incomplete stage",
            {"click": click, "initial": initial, "initial_visual": initial_visual,
             "saved": saved, "checked": checked, "expected": expected_manual,
             "source_index": before_index, "old_active_index": before_active_index,
             "after_index": after_index, "expected_active_index": expected_active_index,
             "advanced": advanced, "visible_card_saved": visible_saved,
             "visible_stage": mounted.get("stage_ids"),
             "expected_visible_stage": visible_card.get("manual_stage_id") if visible_card else None},
            click["accessible"] and initial_visual == initial
            and saved == expected_manual and destination_ok, page,
        )
        previous_button = live_button
        view._show_index(0)
        settle()
        view.service.reload_progress()
        fresh = view.findChild(QPushButton, "GuideManualPageCheck")
        real_reopen = (previous_button is not None and fresh is not None
                       and fresh is not previous_button
                       and not isValid(previous_button)
                       and fresh.isChecked() == expected_manual
                       and view.service.page_checked(character, card, 0) == expected_manual)
        session.check(
            "manual-reopen", "Destroy and recreate actual Guide sheet, then reload saved progress",
            "Previous control destroyed and fresh checkbox retains disk completion",
            {"destroyed_previous": previous_button is not None and not isValid(previous_button),
             "fresh_widget": fresh is not previous_button,
             "reopened_checked": fresh.isChecked() if fresh else None,
             "disk_checked": view.service.page_checked(character, card, 0),
             "expected": expected_manual}, real_reopen, page,
        )
        # Switching browsing context alone cannot change Valider recipients.
        # Explicitly switch the verified selection in this isolated test scene.
        view.participant_service.save_selected_keys((other_character,))
        view.set_character_key(other_character)
        view._refresh_participants_panel()
        view._render_window()
        settle()
        view.service.reload_progress()
        other_button = view.findChild(QPushButton, "GuideManualPageCheck")
        other_saved = view.service.page_checked(other_character, card, 0)
        other_visual = other_button.isChecked() if other_button else None
        view.participant_service.save_selected_keys((character,))
        view.set_character_key(character)
        view._refresh_participants_panel()
        view._show_index(0)
        settle()
        view.service.reload_progress()
        back_button = view.findChild(QPushButton, "GuideManualPageCheck")
        back_saved = view.service.page_checked(character, card, 0)
        back_visual = back_button.isChecked() if back_button else None
        isolated = (other_button is not None and not other_saved
                    and other_visual is False and back_button is not None
                    and back_saved == expected_manual and back_visual == expected_manual)
        session.check(
            "character-isolation", "Switch real Guide to another character then return",
            "Other character UI/disk clear; original UI/disk retains saved progress",
            {"other_saved": other_saved, "other_visual": other_visual,
             "original_saved": back_saved, "original_visual": back_visual,
             "expected_original": expected_manual}, isolated, page,
        )
        undo = (click_target(page, back_button, view.scroll)
                if back_button is not None else {"accessible": False})
        view.service.reload_progress()
        undo_saved = view.service.page_checked(character, card, 0)
        undo_live = view.findChild(QPushButton, "GuideManualPageCheck")
        undo_visual = undo_live.isChecked() if undo_live else None
        view._show_index(0)
        settle()
        view.service.reload_progress()
        final_button = view.findChild(QPushButton, "GuideManualPageCheck")
        final_saved = view.service.page_checked(character, card, 0)
        final_visual = final_button.isChecked() if final_button else None
        session.check(
            "manual-restore", "QTest inverse Valider, persist, rebuild Guide card and reload",
            "Original saved and displayed completion fully restored after two physical clicks",
            {"undo": undo, "original": initial, "undo_saved": undo_saved,
             "undo_visual": undo_visual, "final_saved": final_saved,
             "final_visual": final_visual},
            undo["accessible"] and undo_saved == initial and undo_visual == initial
            and final_button is not None and final_saved == initial and final_visual == initial,
            page,
        )
    if not smoke:
        combat = None
        # Bound scene discovery; never traverse the entire Guide or hydrate all quests.
        for combat_index in range(min(32, len(view.service.cards))):
            view._show_index(combat_index)
            settle()
            sheet = view.findChild(QFrame, "GuideManualSheet")
            checks = sheet.findChildren(QCheckBox, "GuideManualCombatCheck")
            if checks:
                combat = (combat_index, sheet, checks[0])
                break
        if combat is None:
            session.check("combat", "Find combat in first 32 canonical pages", "Real combat checkbox with public objective oracle",
                          "No combat found within V1 bound", False, page, status="BLOCKED")
            for missing in ("combat-character", "combat-restore"):
                session.check(missing, "Combat objective not materialized in bounded pages",
                              "Independent saved objective and undo must be observable",
                              {"reason": "NO_CANONICAL_COMBAT_WITHIN_FIRST_32"}, False, page,
                              status="BLOCKED")
        else:
            combat_index, sheet, checkbox = combat
            session.card_id = str(sheet.card.get("manual_stage_id") or "")
            # The production renderer owns objective provenance/order and labels.
            sections = sheet._without_prepare_duplicates(view.service.manual_sections_for_card(view.character_key, sheet.card))
            # Already-rendered keys are intentionally excluded by the renderer's
            # allocator. Replay allocation from its initial state, then restore.
            rendered_keys = set(sheet._rendered_combat_keys)
            sheet._rendered_combat_keys.clear()
            targets = []
            for section_key in ("prepare", "now", "opportunity", "keep", "boss", "before_leave"):
                for row in sections.get(section_key, []):
                    found = sheet._combat_targets_for_row(row, section_key)
                    targets.extend(target for target in found if sheet._combat_key(target) not in sheet._rendered_combat_keys)
                    sheet._rendered_combat_keys.update(sheet._combat_key(target) for target in found)
            sheet._rendered_combat_keys = rendered_keys
            expected_labels = []
            expected_tooltips = []
            for target in targets:
                text = f"×{int(target['quantity'])} {target['monster']}"
                tooltip = text
                if target.get("quest_name"):
                    tooltip += " — " + target["quest_name"]
                expected_labels.append(text)
                expected_tooltips.append(
                    tooltip + "\nProgression partagée avec l’objectif de la fiche Quête."
                )
            observed_labels = [box.text() for box in checks]
            observed_tooltips = [box.toolTip() for box in checks]
            # Two distinct objectives may legitimately have the same label.
            # Canonical allocation order + objective keys is the oracle, not
            # text uniqueness or a guessed callback target.
            if (not targets or observed_labels != expected_labels
                    or observed_tooltips != expected_tooltips):
                session.check("combat", "Resolve rendered combat objective provenance", "One canonical objective",
                              {"expected_labels": expected_labels, "observed_labels": observed_labels,
                               "expected_tooltips": expected_tooltips, "observed_tooltips": observed_tooltips,
                               "rendered_targets": targets}, False, page, status="REVIEW")
                for missing in ("combat-character", "combat-restore"):
                    session.check(missing, "Combat provenance mismatch",
                                  "Require a resolved canonical combat target before mutation",
                                  {"reason": "COMBAT_TARGET_PROVENANCE_MISMATCH"},
                                  False, page, status="REVIEW")
            else:
                qid, oid = sheet._combat_key(targets[0])
                character = view.character_key
                other_character = "character:990000002"
                view.service.quest_progress.reload()
                original_saved = view.service.quest_progress.is_objective_completed(
                    character, qid, oid,
                )
                original_checked = checkbox.isChecked()
                expected_checked = not original_saved
                from PySide6.QtTest import QSignalSpy

                toggled = QSignalSpy(checkbox.toggled)
                click = click_target(page, checkbox, view.scroll)
                toggled_count = toggled.count()
                session.snapshot(page)
                view.service.quest_progress.reload()
                saved = view.service.quest_progress.is_objective_completed(character, qid, oid)
                view._show_index(combat_index)
                settle()
                boxes = view.findChildren(QCheckBox, "GuideManualCombatCheck")
                reopened_box = boxes[0] if boxes else None
                restored = bool(
                    reopened_box is not None
                    and reopened_box.text() == expected_labels[0]
                    and reopened_box.isChecked() == expected_checked
                    and reopened_box.property("state") == ("done" if expected_checked else "todo")
                )
                session.check(
                    "combat", "QTest combat checkbox, reload objective service and rebuild page",
                    {"quest_id": qid, "objective_id": oid, "checked": expected_checked},
                    {"click": click, "toggled_count": toggled_count,
                     "original_saved": original_saved, "original_checked": original_checked,
                     "saved": saved, "restored": restored,
                     "first_failed_transition": "unexpected-baseline" if original_checked != original_saved
                     else "checkbox-toggled" if toggled_count != 1
                     else "objective-persistence" if saved != expected_checked else None},
                    click["accessible"] and original_checked == original_saved
                    and toggled_count == 1 and saved == expected_checked and restored, page,
                )
                view.set_character_key(other_character)
                view._show_index(combat_index)
                settle()
                view.service.quest_progress.reload()
                other_boxes = view.findChildren(QCheckBox, "GuideManualCombatCheck")
                other_box = other_boxes[0] if other_boxes else None
                other_checked = other_box.isChecked() if other_box else None
                other_saved = view.service.quest_progress.is_objective_completed(
                    other_character, qid, oid,
                )
                view.set_character_key(character)
                view._show_index(combat_index)
                settle()
                view.service.quest_progress.reload()
                back_boxes = view.findChildren(QCheckBox, "GuideManualCombatCheck")
                back_box = back_boxes[0] if back_boxes else None
                original_restored = back_box.isChecked() if back_box else None
                original_disk = view.service.quest_progress.is_objective_completed(character, qid, oid)
                isolated = (
                    other_box is not None and other_checked is False and not other_saved
                    and back_box is not None and original_restored == expected_checked
                    and original_disk == expected_checked
                )
                session.check(
                    "combat-character", "Switch character while canonical combat objective is marked",
                    "Other character UI/disk clear; first character UI/disk persists",
                    {"quest_id": qid, "objective_id": oid,
                     "other_visual": other_checked, "other_saved": other_saved,
                     "first_visual": original_restored, "first_saved": original_disk,
                     "expected_first": expected_checked}, isolated, page,
                )
                rollback_spy = QSignalSpy(back_box.toggled) if back_box else None
                undo = (click_target(page, back_box, view.scroll)
                        if back_box is not None else {"accessible": False})
                rollback_toggles = rollback_spy.count() if rollback_spy else 0
                view.service.quest_progress.reload()
                undo_saved = view.service.quest_progress.is_objective_completed(character, qid, oid)
                undo_boxes = view.findChildren(QCheckBox, "GuideManualCombatCheck")
                undo_live = undo_boxes[0] if undo_boxes else None
                undo_checked = undo_live.isChecked() if undo_live else None
                view._show_index(combat_index)
                settle()
                view.service.quest_progress.reload()
                final_boxes = view.findChildren(QCheckBox, "GuideManualCombatCheck")
                final_box = final_boxes[0] if final_boxes else None
                final_checked = final_box.isChecked() if final_box else None
                final_saved = view.service.quest_progress.is_objective_completed(character, qid, oid)
                final_state = final_box.property("state") if final_box else None
                session.check(
                    "combat-restore", "QTest reverse combat objective, reload and rebuild real guide",
                    "Two real clicks restore original persisted objective and checkbox",
                    {"undo": undo, "undo_signal_count": rollback_toggles,
                     "initial_saved": original_saved, "initial_visual": original_checked,
                     "undo_saved": undo_saved, "undo_visual": undo_checked,
                     "final_saved": final_saved, "final_visual": final_checked,
                     "final_property_state": final_state},
                    undo["accessible"] and rollback_toggles == 1
                    and undo_saved == original_saved and undo_checked == original_checked
                    and final_box is not None and final_saved == original_saved
                    and final_checked == original_checked
                    and final_state == ("done" if original_checked else "todo"),
                    page,
                )
        for width, height in ((1200, 800), (960, 640)):
            page.resize(width, height)
            settle()
            observed = geometry_observations(page, view)
            session.check(f"combat-geometry-{width}", "Resize real combat page and inspect viewport/hit-test",
                          "Combat controls fit without hidden horizontal overflow", observed,
                          not any(observed[k] for k in ("collisions", "inaccessible", "horizontal_overflow")),
                          page, status="BLOCKED" if combat is None else None)
    # Return to catalog using production Guide control, then reopen via owner.
    view.go_active()
    settle()
    click = click_target(page, view.guide_button)
    catalog_visible = page.guides_view is not owner
    if catalog_visible and guide_id == "guide_complet" and not smoke:
        # Evidence of the *actual* Guide -> catalog return transition.
        from app.modules.encyclopedia.views.guide_catalog_view import GuideCatalogView
        if not isinstance(page.guides_view, GuideCatalogView):
            raise RuntimeError("Return from rich Guide did not restore lightweight catalog")
        if (not page.guides_view._runtime_ready
                or page.guides_view.home_empty.text() == "Chargement des guides…"):
            raise RuntimeError("Returning to catalog must display ready guides, not a loading placeholder")
        previous_scenario = session.scenario
        session.scenario = "guides-catalog-after-return"
        session.card_id = "catalog"
        page.resize(1200, 800)
        settle()
        session.snapshot(page)
        session.scenario = previous_scenario
    reopened = open_guide(page, owner, guide_id)
    # Production is allowed to retain the same Guide widget; identity, the
    # active owner and the rebuilt canonical sheet are the true UI contracts.
    reopened_card = (
        reopened.service.cards[reopened.view_index]
        if 0 <= reopened.view_index < len(reopened.service.cards) else None
    )
    reopened_sheet = sheet_observations(reopened, reopened_card) if reopened_card else {}
    restored = (
        isValid(reopened) and reopened.isVisible()
        and page.guides_view.stack.currentWidget() is reopened
        and guide_runtime_identity(reopened.service) == guide_id
        and reopened_sheet.get("sheet_count") == 1
        and reopened_sheet.get("mounted")
        and reopened_sheet.get("stage_ids") == [reopened_card.get("manual_stage_id")]
        and not reopened_sheet.get("missing_lines")
        and not reopened_sheet.get("stale_or_duplicate_lines")
    )
    session.check("home-reopen", "QTest Guide then reopen canonical guide",
                  "Catalog reached and correct visible canonical sheet restored (safe reuse allowed)",
                  {"click": click, "catalog": catalog_visible,
                   "fresh_view": reopened is not view,
                   "canonical_renderer": restored,
                   "sheet_count": reopened_sheet.get("sheet_count")},
                  click["accessible"] and catalog_visible and restored, page)
    if not smoke:
        from shiboken6 import isValid

        other_id = "dofus_sylvestre" if guide_id == "guide_complet" else "guide_complet"
        other = open_guide(page, owner, other_id)
        returned = open_guide(page, owner, guide_id)
        other_visible = isValid(other) and other.isVisible()
        # The Guide Succès runtime uses the canonical GuideUltimeManualRuntimeService,
        # which intentionally has no `guide_id` field. Verify its actual
        # service type, and independently check the active Encyclopedia owner.
        service_guide_id = guide_runtime_identity(returned.service)
        owner_guide_id = getattr(page.guides_view, "current_guide_id", None)
        session.check("guide-return", "Change guide then return", "Correct renderer visible; other guide hidden",
                      {"current_guide": service_guide_id, "owner_guide": owner_guide_id,
                       "other_alive": isValid(other), "other_visible": other_visible},
                      service_guide_id == guide_id and owner_guide_id == guide_id
                      and not other_visible, page)
        view = returned
    else:
        view = reopened
    check_sheet(session, page, view, "final-sheet")


def quest_outcome(page, expected_id, signal_rows) -> dict:
    from app.modules.encyclopedia.constants import QUESTS_TAB

    quests = page.quest_page
    detail = getattr(quests, "quest_detail_view", None)
    return {"signal_ids": [int(row[0]) for row in signal_rows],
            "expected_quest_id": expected_id,
            "active_tab": page.current_tab_label(), "expected_tab": QUESTS_TAB,
            "quests_initialized": quests is not None,
            "selected_quest_id": getattr(quests, "selected_quest_id", None),
            "detail_visible": detail is not None and detail.isVisible(),
            "detail_quest_id": getattr(detail, "current_quest_id", None),
            "lazy_pending": bool(getattr(quests, "_detail_pending", False))}


def first_quest_failure(observed: dict) -> str | None:
    expected = observed["expected_quest_id"]
    checks = ((observed["signal_ids"] == [expected], "questRequested"),
              (observed["active_tab"] == observed["expected_tab"], "QUESTS_TAB"),
              (observed["quests_initialized"] and not observed["lazy_pending"], "lazy-initialization"),
              (observed["selected_quest_id"] == expected, "selected_quest_id"),
              (observed["detail_visible"], "detail-visible"),
              (observed["detail_quest_id"] == expected, "detail-quest-id"))
    return next((label for ok, label in checks if not ok), None)


def first_quest_link_page(view, max_pages: int = 64):
    """Return the first bounded canonical page that actually renders a quest link."""
    from PySide6.QtWidgets import QFrame, QToolButton

    page_count = min(len(view.service.cards), max_pages)
    for index in range(page_count):
        view._show_index(index)
        settle()
        sheet = view.findChild(QFrame, "GuideManualSheet")
        buttons = sheet.findChildren(QToolButton, "GuideManualQuestInlineButton")
        if buttons:
            return index, sheet, buttons
    raise RuntimeError("Required canonical guide has no quest link")


def exercise_quest_links(session, page, owner):
    from PySide6.QtTest import QSignalSpy

    for guide_id in ("guide_complet", "dofus_sylvestre"):
        session.guide_id = guide_id
        view = open_guide(page, owner, guide_id)
        link_index, sheet, buttons = first_quest_link_page(view)
        button = buttons[0]
        candidates = [int(qid) for qid in sheet.card.get("manual_quest_ids", [])
                      if (quest := page.quest_provider.get_quest(int(qid))) is not None
                      and quest.name == button.toolTip()]
        if len(candidates) != 1:
            raise RuntimeError("Quest target has no unique public-data oracle")
        quest_id = candidates[0]
        session.card_id = str(sheet.card.get("manual_stage_id"))
        for iteration in range(2):
            view._show_index(link_index)
            settle()
            _, sheet, buttons = first_quest_link_page(view, max_pages=link_index + 1)
            button = buttons[0]
            spy = QSignalSpy(sheet.questRequested)
            click = click_target(page, button, view.scroll)
            settle(
                lambda current_page=page, current_quest_id=quest_id, current_spy=spy:
                first_quest_failure(quest_outcome(
                    current_page, current_quest_id,
                    [current_spy.at(i) for i in range(current_spy.count())])) is None,
                timeout=5,
            )
            observed = quest_outcome(page, quest_id, [spy.at(i) for i in range(spy.count())])
            failure = first_quest_failure(observed)
            observed.update(click=click, first_failed_transition=failure)
            session.check(f"{guide_id}-quest-{iteration}", "QTest real inline link → LinkService → Encyclopedia → lazy Quest detail",
                          {"quest_id": quest_id, "detail_visible": True, "signal_count": 1},
                          observed, click["accessible"] and failure is None, page)
            open_guide(page, owner, guide_id)
            settle()



def achievement_outcome(page, view, expected_id: int, expected_name: str) -> dict:
    """Observe the final *visible* result, not the selection signal alone."""
    from PySide6.QtWidgets import QLabel, QFrame
    from app.modules.encyclopedia.constants import ACHIEVEMENTS_TAB

    body = view.detail_content.findChild(QFrame, "AchievementDetailBody")
    title = body.findChild(QLabel, "AchievementDetailTitle") if body else None
    stack = view.detail_stack
    scroll = view.detail_scroll
    viewport = scroll.viewport()
    title_hit = None
    if title is not None and title.isVisible():
        hit = page.childAt(title.mapTo(page, title.rect().center()))
        title_hit = bool(hit is title or (hit is not None and title.isAncestorOf(hit)))
    return {
        "active_tab": page.current_tab_label(),
        "expected_tab": ACHIEVEMENTS_TAB,
        "expected_id": int(expected_id),
        "current_achievement_id": view.current_achievement_id,
        "detail_open": view._detail_open,
        "detail_stack_active": stack.currentWidget() is scroll,
        "stack_visible": stack.isVisible(),
        "stack_width": stack.width(), "stack_height": stack.height(),
        "scroll_visible": scroll.isVisible(), "viewport_visible": viewport.isVisible(),
        "viewport_width": viewport.width(), "viewport_height": viewport.height(),
        "detail_body_count": len(view.detail_content.findChildren(QFrame, "AchievementDetailBody")),
        "body_visible": bool(body and body.isVisible()),
        "body_achievement_id": getattr(getattr(body, "achievement", None), "id", None),
        "title": title.text() if title else None,
        "expected_title": expected_name,
        "title_visible": bool(title and title.isVisible()),
        "title_hit": title_hit,
    }


def first_achievement_failure(observed: dict) -> str | None:
    """First failed transition in the real list -> selected detail pipeline."""
    checks = (
        (observed.get("active_tab") == observed.get("expected_tab"), "SUCCES_TAB"),
        (observed.get("current_achievement_id") == observed.get("expected_id"), "selected_achievement_id"),
        (observed.get("detail_open") is True, "detail_open"),
        (observed.get("detail_stack_active") is True, "detail_stack_active"),
        (observed.get("stack_visible") is True and observed.get("scroll_visible") is True
         and observed.get("viewport_visible") is True, "detail_visible"),
        (observed.get("stack_width", 0) >= 160 and observed.get("stack_height", 0) >= 100
         and observed.get("viewport_width", 0) >= 150, "detail_geometry"),
        (observed.get("detail_body_count") == 1 and observed.get("body_visible") is True
         and observed.get("body_achievement_id") == observed.get("expected_id"), "detail_body"),
        (observed.get("title") == observed.get("expected_title")
         and observed.get("title_visible") is True and observed.get("title_hit") is True,
         "detail_title"),
    )
    return next((reason for passed, reason in checks if not passed), None)



def achievement_layout_observations(page, view) -> dict:
    """Measure the rendered Success title and actually exposed controls.

    Only the visible portion of the detail viewport is actionable. Controls
    legitimately below the fold aren't failures until scrolled into view.
    """
    from PySide6.QtCore import QPoint, QRect, Qt
    from PySide6.QtWidgets import QAbstractButton, QLabel

    scroll = view.detail_scroll
    viewport = scroll.viewport()
    content = view.detail_content
    title = content.findChild(QLabel, "AchievementDetailTitle")
    if title is None:
        return {"status": "BLOCKED", "reason": "MISSING_ACHIEVEMENT_TITLE"}
    title_rect = title.contentsRect()
    available_width = max(1, title_rect.width())
    flags = Qt.TextWordWrap if title.wordWrap() else Qt.TextSingleLine
    required = title.fontMetrics().boundingRect(
        QRect(0, 0, available_width, 4096), flags, title.text()
    )
    required_height = required.height()
    clipped_title = bool(
        not title.text().strip() or available_width < 40
        or required_height > title_rect.height() + 5
        or (not title.wordWrap() and title.fontMetrics().horizontalAdvance(title.text())
            > available_width + 5)
    )
    viewport_top_left = viewport.mapTo(page, QPoint(0, 0))
    viewport_rect = QRect(viewport_top_left, viewport.size())

    # Scrolling containers are allowed to clip offscreen children. Use
    # visibleRegion(), never bare QWidget.isVisible(), to avoid spurious
    # inaccessible-button reports for legitimate below-fold objectives.
    controls = []
    for button in content.findChildren(QAbstractButton):
        if not button.isVisible() or not button.isEnabled():
            continue
        clipped = button.visibleRegion().boundingRect()
        if clipped.width() < 8 or clipped.height() < 8:
            continue
        top_left = button.mapTo(page, clipped.topLeft())
        region = QRect(top_left, clipped.size()).intersected(viewport_rect)
        if region.width() < 8 or region.height() < 8:
            continue
        local = button.mapFrom(page, region.center())
        hit = page.childAt(button.mapTo(page, local))
        reachable = bool(
            hit is button or (hit is not None and button.isAncestorOf(hit))
        )
        controls.append({
            "name": button.objectName() or type(button).__name__,
            "rect": [region.x(), region.y(), region.width(), region.height()],
            "reachable": reachable,
            "hit": hit.objectName() if hit else None,
            "source": type(button).__module__ + "." + type(button).__qualname__,
        })
    inaccessible = [c["name"] for c in controls if not c["reachable"]]
    overlaps = []
    for i, left in enumerate(controls):
        a = QRect(*left["rect"])
        for right in controls[i + 1:]:
            b = QRect(*right["rect"])
            intersection = a.intersected(b)
            if intersection.width() > 2 and intersection.height() > 2:
                overlaps.append({
                    "left": left["name"], "right": right["name"],
                    "intersection": [intersection.x(), intersection.y(),
                                     intersection.width(), intersection.height()],
                })
    horizontal_overflow = scroll.horizontalScrollBar().maximum() > 2
    return {
        "status": "OBSERVED", "title": title.text()[:160],
        "title_word_wrap": title.wordWrap(),
        "title_available_width": available_width,
        "title_available_height": title_rect.height(),
        "title_required_height": required_height,
        "title_clipped": clipped_title,
        "horizontal_overflow": horizontal_overflow,
        "horizontal_scroll_max": scroll.horizontalScrollBar().maximum(),
        "control_count_in_viewport": len(controls),
        "visible_controls": controls[:48],
        "inaccessible_controls": inaccessible,
        "overlaps": overlaps[:24],
        "viewport": [viewport_rect.x(), viewport_rect.y(),
                     viewport_rect.width(), viewport_rect.height()],
        "limits": "Title and visible detail controls; below-fold controls, rich HTML and full pixel contrast not certified.",
    }



def achievement_title_contrast(page, view) -> dict:
    """Measure actual visible title RGB pixels, not QPalette promises.

    Intentionally scoped to a single plain-text QLabel. Other text, disabled
    controls and rich HTML are NOT_COVERED until they have real pixel oracles.
    """
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtWidgets import QLabel
    from tools.atlas_doctor_lib.ui_contrast_oracle import inspect_label_pixels

    label = view.detail_content.findChild(QLabel, "AchievementDetailTitle")
    if label is None or not label.isVisible() or not label.text().strip():
        return {"status": "BLOCKED", "reason": "MISSING_VISIBLE_TITLE"}
    if label.textFormat() == Qt.RichText or "<" in label.text():
        return {"status": "BLOCKED", "reason": "RICH_TEXT_REQUIRES_SEPARATE_ORACLE"}
    top = label.mapTo(page, QPoint(0, 0))
    image = page.grab().toImage()
    if image.isNull() or page.width() <= 0 or page.height() <= 0:
        return {"status": "BLOCKED", "reason": "INVALID_REAL_SCREENSHOT"}
    scale_x = image.width() / page.width()
    scale_y = image.height() / page.height()
    # Never accidentally certify other widgets/borders behind this title.
    # QLabel expands with its layout, but a short title does not paint across
    # that whole width. Limit the evidence crop to the measured text extent so
    # blank layout space cannot inflate the required-ink threshold.
    text_width = label.fontMetrics().horizontalAdvance(label.text())
    crop_width = min(label.width() - 2, text_width + 8, 500)
    x0 = max(0, int((top.x() + 2) * scale_x))
    y0 = max(0, int((top.y() + 1) * scale_y))
    x1 = min(image.width(), int((top.x() + crop_width) * scale_x))
    y1 = min(image.height(), int((top.y() + min(label.height() - 1, 100)) * scale_y))
    crop_width = x1 - x0
    crop_height = y1 - y0
    logical_crop_size = [crop_width / scale_x, crop_height / scale_y]
    if logical_crop_size[0] < 40 or logical_crop_size[1] < 12:
        return {"status": "BLOCKED", "reason": "TITLE_CROP_TOO_SMALL",
                "crop": [x0, y0, x1, y1],
                "logical_crop_size": logical_crop_size}
    rgb = []
    for y in range(y0, y1):
        for x in range(x0, x1):
            pixel = image.pixelColor(x, y)
            rgb.append((pixel.red(), pixel.green(), pixel.blue()))
    outcome = inspect_label_pixels(rgb, minimum_ratio=4.5)
    return {
        **outcome, "widget": "AchievementDetailTitle",
        "expected_visible_text": label.text()[:160],
        "crop": [x0, y0, crop_width, crop_height],
        "logical_crop_size": logical_crop_size,
        "capture_pixel_size": [image.width(), image.height()],
        "coverage": "one visible plain-text Success title in actual Qt screenshot",
        "not_covered": ["body rich text", "other tabs", "below-fold text", "color vision accessibility"],
    }




def achievement_readable_text_observations(page, view, *, expected_description: str) -> dict:
    """Per-widget RGB legibility of *actual* screenshot text at the top of Success.

    A single title PASS is insufficient: the description, progress and the
    completion checkbox caption are independently required. Measure the text
    region, not the icon, progress bar or a neighboring bright border.
    """
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtWidgets import QCheckBox, QLabel, QStyle, QStyleOptionButton
    from tools.atlas_doctor_lib.ui_contrast_oracle import inspect_label_pixels

    image = page.grab().toImage()
    if image.isNull() or page.width() <= 0 or page.height() <= 0:
        return {"status": "BLOCKED", "reason": "SCREENSHOT_NOT_AVAILABLE"}
    content = view.detail_content
    title = content.findChild(QLabel, "AchievementDetailTitle")
    progress = content.findChild(QLabel, "AchievementProgressText")
    description = content.findChild(QLabel, "AchievementDescription")
    checkbox = content.findChild(QCheckBox, "AchievementDoneCheck")
    targets = [("title", title, True), ("progress", progress, True),
               ("completion_label", checkbox, True)]
    if expected_description:
        targets.insert(1, ("description", description, True))
    elif description is not None:
        # An unexpected stale description is a data mismatch, not proof.
        return {"status": "BLOCKED", "reason": "UNEXPECTED_DESCRIPTION_WIDGET"}

    viewport = view.detail_scroll.viewport()
    vtop = viewport.mapTo(page, QPoint())
    visible_vp = viewport.rect().translated(vtop)
    sx, sy = image.width() / page.width(), image.height() / page.height()
    results = []
    for role, widget, required in targets:
        if widget is None or not widget.isVisible() or not widget.text().strip():
            results.append({"role": role, "status": "BLOCKED", "reason": "MISSING_VISIBLE_TEXT"})
            continue
        if widget.textFormat() == Qt.RichText if isinstance(widget, QLabel) else False:
            results.append({"role": role, "status": "BLOCKED", "reason": "RICH_TEXT_UNSUPPORTED"})
            continue
        actual = widget.text()
        if role == "description" and actual != expected_description:
            results.append({"role": role, "status": "FAIL", "reason": "WRONG_DESCRIPTION"})
            continue
        if role == "progress" and not actual.startswith("Progression"):
            results.append({"role": role, "status": "FAIL", "reason": "WRONG_PROGRESS_TEXT"})
            continue
        if role == "completion_label" and actual != "Succès terminé":
            results.append({"role": role, "status": "FAIL", "reason": "WRONG_CHECKBOX_CAPTION"})
            continue
        if isinstance(widget, QCheckBox):
            option = QStyleOptionButton()
            option.initFrom(widget)
            option.text = actual
            region = widget.style().subElementRect(QStyle.SE_CheckBoxContents, option, widget)
        else:
            region = widget.contentsRect()
        point = widget.mapTo(page, region.topLeft())
        real_rect = region.translated(point - region.topLeft()).intersected(visible_vp)
        if real_rect.width() < 35 or real_rect.height() < 12:
            results.append({"role": role, "status": "BLOCKED", "reason": "TEXT_OUTSIDE_VIEWPORT"})
            continue
        # Crop only text advance rather than an entire right-hand pane;
        # otherwise very short, unreadable captions could go undetected.
        advance = widget.fontMetrics().horizontalAdvance(actual.splitlines()[0])
        if advance <= 0:
            results.append({"role": role, "status": "BLOCKED", "reason": "NO_TEXT_ADVANCE"})
            continue
        text_width = min(540, real_rect.width(), advance + 12)
        x0 = max(0, int(real_rect.left() * sx))
        y0 = max(0, int(real_rect.top() * sy))
        x1 = min(image.width(), int((real_rect.left() + text_width) * sx))
        y1 = min(image.height(), int((real_rect.top() + min(real_rect.height(), 100)) * sy))
        if x1 - x0 < 35 or y1 - y0 < 12 or (x1-x0)*(y1-y0) > 150000:
            results.append({"role": role, "status": "BLOCKED", "reason": "TEXT_CROP_INVALID"})
            continue
        rgb = [(image.pixelColor(x, y).red(),
                image.pixelColor(x, y).green(),
                image.pixelColor(x, y).blue())
               for y in range(y0, y1) for x in range(x0, x1)]
        checked = inspect_label_pixels(rgb, minimum_ratio=4.5)
        results.append({**checked, "role": role,
                        "widget": widget.objectName(),
                        "text": actual[:160],
                        "crop": [x0, y0, x1 - x0, y1 - y0]})
    statuses = {item["role"]: item["status"] for item in results}
    if len(results) != len(targets) or any(item["status"] == "BLOCKED" for item in results):
        status = "BLOCKED"
    elif any(item["status"] == "FAIL" for item in results):
        status = "FAIL"
    else:
        status = "PASS"
    return {
        "status": status,
        "reason": "MULTIPLE_REAL_TEXT_REGIONS_VERIFIED" if status == "PASS"
                  else "MISSING_UNREADABLE_OR_UNVERIFIABLE_TEXT",
        "expected_roles": [role for role, _, _ in targets],
        "per_widget": results, "statuses": statuses,
        "screenshot_size": [image.width(), image.height()],
        "not_covered": ["rich HTML", "below-fold text", "other modules", "icon contrast"],
    }



def first_achievement_layout_failure(observed: dict) -> str | None:
    """Distinguish an absent oracle from a genuine geometric pass."""
    if observed.get("status") != "OBSERVED":
        return observed.get("reason", "LAYOUT_ORACLE_UNAVAILABLE")
    for key, reason in (
        ("title_clipped", "TITLE_CLIPPED"),
        ("horizontal_overflow", "HORIZONTAL_OVERFLOW"),
        ("overlaps", "BUTTON_OVERLAP"),
        ("inaccessible_controls", "BUTTON_OCCLUDED"),
    ):
        if observed.get(key):
            return reason
    if observed.get("control_count_in_viewport", 0) < 1:
        return "NO_EXPOSED_DETAIL_CONTROLS"
    return None



def click_achievement_row(page, view, item) -> dict:
    """QTest click on the real QListWidget viewport, not a mocked itemClicked."""
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    listing = view.list_widget
    viewport = listing.viewport()
    listing.scrollToItem(item)
    settle()
    center = listing.visualItemRect(item).center()
    local_target = listing.itemAt(center)
    point = viewport.mapTo(page, center)
    hit = page.childAt(point)
    accessible = (
        view.isVisible() and listing.isEnabled() and viewport.isVisible()
        and local_target is item and viewport.rect().contains(center)
        and hit is not None and (hit is viewport or listing.isAncestorOf(hit))
    )
    result = {
        "accessible": bool(accessible), "target": listing.objectName(),
        "row": listing.row(item),
        "item_id": int(item.data(Qt.UserRole) or 0),
        "hit": hit.objectName() if hit is not None else None,
        "point": [center.x(), center.y()],
        "source_widget_path": "EncyclopediaPage/AchievementsView/QuestResultList/viewport",
    }
    if accessible:
        QTest.mouseClick(viewport, Qt.LeftButton, Qt.NoModifier, center)
        settle()
    return result



def detailed_achievement_oracle(provider, achievement_id: int, summary_name: str) -> dict:
    """Read canonical production detail record, independent of rendered widget.

    The first catalog row is an abbreviated summary and is never sufficient
    to assert presence or absence of rich description text.
    """
    rich = provider.get_detail_by_id(int(achievement_id))
    if (rich is None or int(rich.id) != int(achievement_id)
            or str(rich.name) != str(summary_name)):
        raise RuntimeError("Detailed Success provider record mismatch after real click")
    return {"id": int(rich.id), "title": str(rich.name),
            "description": str(rich.description or "")}



def exercise_achievement_detail(session, page):
    """Cold-first Success tab then physical list click, real provider & PNG oracle."""
    from PySide6.QtCore import Qt
    from app.modules.encyclopedia.constants import ACHIEVEMENTS_TAB

    session.guide_id = "achievement-catalog"
    never_opened = page.get_achievements_view() is None
    tab = page.tab_labels().index(ACHIEVEMENTS_TAB)
    page.tabs.setCurrentIndex(tab)
    loaded = settle(
        lambda: bool(
            (view := page.get_achievements_view()) is not None
            and view._runtime_ready and view.list_widget.count() > 0
            and page.current_tab_label() == ACHIEVEMENTS_TAB
        ), timeout=10)
    view = page.get_achievements_view()
    if not loaded or view is None or view.list_widget.count() == 0:
        raise RuntimeError("Real Success tab did not materialize a clickable achievement")

    item = view.list_widget.item(0)
    achievement_id = int(item.data(Qt.UserRole) or 0)
    achievement = page.service.achievement_provider.get_by_id(achievement_id)
    if not achievement or not page.service.achievement_provider.is_retained(achievement_id):
        raise RuntimeError("First Success row lacks a real retained provider oracle")

    title = str(achievement.name)
    cold_state = {
        "view_absent_before_first_open": never_opened,
        "view_runtime_ready": view._runtime_ready,
        "public_catalogue_id": achievement_id,
        "public_catalogue_name": title,
        "row_count": view.list_widget.count(),
        "detail_already_open": view._detail_open,
    }
    click = click_achievement_row(page, view, item)
    settled = settle(
        lambda: first_achievement_failure(
            achievement_outcome(page, view, achievement_id, title)
        ) is None,
        timeout=5,
    )
    observed = achievement_outcome(page, view, achievement_id, title)
    failure = first_achievement_failure(observed)
    observed.update(click=click, settled=settled, first_failed_transition=failure)
    # The catalog row is only a summary; compare the screen with the same
    # *detailed provider API* used by the production renderer.
    detailed = detailed_achievement_oracle(
        page.service.achievement_provider, achievement_id, title
    )
    expected_description = detailed["description"]
    session.card_id = str(achievement_id)
    session.check(
        "first-open-lazy",
        "First Success tab open then QTest click a real first row",
        "Cold tab hydrates visible list and opens correct detail without a mock",
        {"cold": cold_state, "final": observed},
        bool(never_opened and loaded and cold_state["view_runtime_ready"]
             and not cold_state["detail_already_open"]
             and click["accessible"] and failure is None), page,
    )
    session.check(
        "click-opens-detail",
        "QTest mouse click on actual Success list item",
        {"id": achievement_id, "title": title, "visible_detail": True},
        observed, click["accessible"] and failure is None, page,
    )

    for width, height in ((1200, 800), (960, 640)):
        page.resize(width, height)
        view.detail_scroll.verticalScrollBar().setValue(0)
        settle()
        size_state = achievement_outcome(page, view, achievement_id, title)
        issue = first_achievement_failure(size_state)
        session.check(
            f"geometry-{width}",
            "Resize the real selected Success detail and hit-test the title",
            "Unclipped visible panel/title with matching ID, sufficient dimensions",
            {**size_state, "first_failed_transition": issue},
            issue is None, page,
        )
        layout_state = achievement_layout_observations(page, view)
        layout_issue = first_achievement_layout_failure(layout_state)
        session.check(
            f"layout-{width}",
            "Inspect real title wrapping, viewport and button hit-tests",
            "No clipped title, horizontal overflow, button collision or occlusion",
            {**layout_state, "first_failed_transition": layout_issue},
            layout_issue is None, page,
        )
        contrast = achievement_title_contrast(page, view)
        session.check(
            f"contrast-{width}",
            "Sample actual screenshot RGB inside the visible Success title",
            "At least 4.5:1 foreground/background contrast with visible ink",
            contrast, contrast["status"] == "PASS", page,
            status="BLOCKED" if contrast["status"] == "BLOCKED" else None,
        )
        readable = achievement_readable_text_observations(
            page, view, expected_description=expected_description,
        )
        session.check(
            f"text-regions-{width}",
            "Inspect RGB text regions for title, description, progress and checkbox",
            "Each required real visible text region is readable at >=4.5:1",
            readable, readable["status"] == "PASS", page,
            status="BLOCKED" if readable["status"] == "BLOCKED" else None,
        )

    exercise_achievement_completion(session, page, view, achievement_id)



def completion_transition_failure(observed: dict) -> str | None:
    """Fail if a click did not survive the canonical persistence boundary."""
    if not observed.get("click", {}).get("accessible"):
        return "BUTTON_NOT_ACCESSIBLE"
    if observed.get("before") != observed.get("expected_before"):
        return "BASELINE_MISMATCH"
    if observed.get("after_checkbox") != observed.get("expected_after"):
        return "CHECKBOX_DID_NOT_TOGGLE"
    if observed.get("after_service") != observed.get("expected_after"):
        return "SERVICE_DID_NOT_PERSIST"
    if observed.get("progress_bar") != observed.get("expected_progress_bar"):
        return "PROGRESS_BAR_NOT_UPDATED"
    return None


def exercise_achievement_completion(session, page, view, achievement_id: int):
    """QTest real Success checkbox, durable persistence and character isolation.

    The scene's DOFUS_ATLAS_USER_ROOT is a temporary isolated profile. The
    final QTest click must undo the first change and then reload the file.
    """
    from PySide6.QtWidgets import QCheckBox, QProgressBar, QFrame
    from shiboken6 import isValid

    key = view.character_key
    other_key = "character:990000002"
    service = view.progress_service
    service.reload()
    before = service.is_achievement_completed(key, achievement_id)
    button = view.detail_content.findChild(QCheckBox, "AchievementDoneCheck")
    bar = view.detail_content.findChild(QProgressBar, "EncyclopediaProgressBar")
    body = view.detail_content.findChild(QFrame, "AchievementDetailBody")
    if button is None or bar is None or body is None:
        session.check("complete-click", "Find real Success checkbox",
                      "Checkbox and progress widget available",
                      {"reason": "MISSING_REAL_COMPLETION_CONTROL"}, False, page,
                      status="BLOCKED")
        return
    # QTest clicks the real child and the real signal writes to isolated disk.
    expected = not before
    before_visible = button.isChecked()
    clicked = click_target(page, button, view.detail_scroll)
    service.reload()
    observed = {
        "click": clicked, "before": before_visible, "expected_before": before,
        "expected_after": expected, "after_checkbox": button.isChecked(),
        "after_service": service.is_achievement_completed(key, achievement_id),
        "progress_bar": bar.value(),
        "expected_progress_bar": (
            100 if expected else int(round(100 * body._progress_done / body._progress_total))
            if body._progress_total else 0
        ),
        "source_widget_path": clicked.get("source_widget_path"),
        "character": key, "achievement_id": achievement_id,
    }
    failure = completion_transition_failure(observed)
    session.check(
        "complete-click", "QTest actual 'Succès terminé' checkbox, reload serialized service",
        "One physical click persists exactly one toggle and updates progress",
        {**observed, "first_failed_transition": failure}, failure is None, page,
    )

    previous = button
    view.show_achievement(achievement_id)
    settle()
    service.reload()
    reopened = view.detail_content.findChild(QCheckBox, "AchievementDoneCheck")
    fresh = (
        reopened is not None and reopened is not previous and not isValid(previous)
        and reopened.isChecked() == expected
        and service.is_achievement_completed(key, achievement_id) == expected
    )
    session.check(
        "complete-reopen", "Destroy and recreate the real Success detail from disk",
        "Old checkbox destroyed, fresh instance reflects saved completion",
        {"old_destroyed": not isValid(previous), "new_instance": reopened is not previous,
         "reopened_checked": reopened.isChecked() if reopened else None,
         "saved_completed": service.is_achievement_completed(key, achievement_id),
         "expected": expected}, fresh, page,
    )
    # A second character must never inherit the first one's manual completion.
    view.set_character_key(other_key)
    settle()
    service.reload()
    other = view.detail_content.findChild(QCheckBox, "AchievementDoneCheck")
    other_saved = service.is_achievement_completed(other_key, achievement_id)
    other_ui = other.isChecked() if other else None
    view.set_character_key(key)
    settle()
    back = view.detail_content.findChild(QCheckBox, "AchievementDoneCheck")
    isolated = (
        other is not None and other_saved is False and other_ui is False
        and back is not None and back.isChecked() == expected
        and service.is_achievement_completed(key, achievement_id) == expected
    )
    session.check(
        "complete-character", "Change character, then return to previous profile",
        "Manual completion belongs only to character; restoring retains first profile",
        {"other_character": other_key, "other_checked": other_ui,
         "other_saved": other_saved,
         "original_restored": back.isChecked() if back else None,
         "expected_original": expected}, isolated, page,
    )

    # Restore initial state via QTest, not a service mutation or file deletion.
    click_back = click_target(page, back, view.detail_scroll) if back else {"accessible": False}
    service.reload()
    restored = (
        back is not None and click_back["accessible"]
        and back.isChecked() == before
        and service.is_achievement_completed(key, achievement_id) == before
    )
    view.show_achievement(achievement_id)
    settle()
    original = view.detail_content.findChild(QCheckBox, "AchievementDoneCheck")
    restored = (
        restored and original is not None and original.isChecked() == before
        and service.is_achievement_completed(key, achievement_id) == before
    )
    session.check(
        "complete-restore", "QTest undo completion, reload service and reopen Success",
        "No dirty state remains in isolated test profile",
        {"undo_click": click_back, "reopened_checked": original.isChecked() if original else None,
         "saved_completed": service.is_achievement_completed(key, achievement_id),
         "initial": before, "restored": restored},
        restored, page,
    )


def worker(folder: Path) -> int:
    request = json.loads((folder / "request.json").read_text(encoding="utf-8"))
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    session = UiSession(folder, request["mode"])
    report = {"schema_version": 1, "candidate_sha": manifest["candidate_sha"],
              "selected_scenarios": request["scenarios"], "status": "BLOCKED",
              "tests_executed": False, "evidence_level": "Qt offscreen",
              "not_covered": ["installed Windows EXE", "real Dofus/Npcap signals",
                              "semantic text quality", "NPC/item/travel actions"]}
    page = None
    old_exception_hook = sys.excepthook
    qt_errors = []

    def exception_hook(kind, value, tb):
        qt_errors.append("".join(traceback.format_exception(kind, value, tb)))

    try:
        if not os.environ.get("DOFUS_ATLAS_USER_ROOT") or os.environ.get("QT_QPA_PLATFORM") != "offscreen":
            raise RuntimeError("Doctor UI requires isolated paths and explicit offscreen mode")
        sys.excepthook = exception_hook
        from PySide6 import __version__ as pyside_version
        from PySide6.QtCore import qVersion
        from shiboken6 import isValid

        app, page, owner = build_scene(Path(os.environ["DOFUS_ATLAS_USER_ROOT"]))
        # Capture the *lightweight production catalog* changed by PR #254.
        # Ordinary Guide journeys upgrade straight to the rich view and never
        # photograph this screen. Do not substitute the rich home or a mock.
        if any(name in request["scenarios"] for name in
               ("guides-success", "guides-lanyel", "validator-smoke")):
            from PySide6.QtWidgets import QLineEdit
            from app.modules.encyclopedia.constants import GUIDES_TAB
            from app.modules.encyclopedia.views.guide_catalog_view import GuideCatalogView

            page._restore_guides_catalog_home()
            catalog = page.guides_view
            if not isinstance(catalog, GuideCatalogView):
                raise RuntimeError("Doctor did not restore the real lightweight GuideCatalogView")
            if not catalog._runtime_ready:
                catalog.hydrate_runtime(graph=page._quest_graph)
            page.tabs.setCurrentIndex(page.tab_labels().index(GUIDES_TAB))
            settle()
            # Playable routes only: two Atlas routes, then the shipped step-by-step guides.
            from PySide6.QtCore import Qt
            alignments = catalog._category_nodes["alignements"]
            playable_alignments = {
                str(alignments.child(i).data(0, Qt.UserRole + 1))
                for i in range(alignments.childCount())
                if alignments.child(i).data(0, Qt.UserRole + 1)
            }
            if (set(catalog.featured_cards) != {"guide_complet", "dofus_sylvestre"}
                    or playable_alignments != {"alignement_bonta", "alignement_brakmar", "source_guide:2226",
                                                "source_guide:2249", "source_guide:2263"}
                    or page.findChild(QLineEdit, "EncyclopediaSearch") is not None):
                raise RuntimeError("Catalog PR254 visible-contract mismatch")
            for label, width, height in (
                ("standard", 1200, 800),
                ("reduced", 960, 640),
                ("expanded", 1450, 900),
            ):
                page.resize(width, height)
                settle()
                session.scenario = "guides-catalog-" + label
                session.card_id = "catalog"
                session.snapshot(page)
            # Capture real expansion states as well as the compact default;
            # otherwise a visually broken dropdown can pass as invisible.
            if any(card.maximumHeight() > 100 or
                   card.open_button.isVisibleTo(catalog)
                   for card in catalog.featured_cards.values()):
                raise RuntimeError("Optimized Guide cards are not compact/click-only")
            page.resize(1200, 800)
            for category in ("alignements", "dimensions"):
                node = catalog._category_nodes[category]
                node.setExpanded(True)
                settle()
                session.scenario = "guides-catalog-" + category + "-open"
                session.snapshot(page)
                node.setExpanded(False)
            # Restore the canonical rich owner for the existing Guide scenarios.
            owner = page.ensure_full_guides_view()
            if not owner._runtime_ready:
                owner.hydrate_runtime(graph=page._quest_graph)
            settle()
        screen = app.primaryScreen()
        manifest.update(python=platform.python_version(), pyside=pyside_version,
                        qt=qVersion(), platform=platform.platform(), mode=request["mode"],
                        qt_platform=app.platformName(), dpi=screen.logicalDotsPerInch(),
                        device_pixel_ratio=screen.devicePixelRatio(),
                        data_source="canonical local public catalog + authored Guide data",
                        validation_fonts=getattr(app, "_doctor_font_registration", {}),
                        progress_source="temporary isolated canonical services",
                        background_source=("local-unity-image" if page._doctor_backdrop.has_wallpaper
                                           else "unity-blue-gradient"))
        write_json(folder / "manifest.json", manifest)
        for name in request["scenarios"]:
            session.scenario = name
            if name == "guide-quests":
                if request["mode"] in {"all", "verify"}:
                    exercise_quest_links(session, page, owner)
                else:
                    session.snapshot(page)
            elif name == "achievement-detail":
                if request["mode"] in {"all", "verify"}:
                    exercise_achievement_detail(session, page)
                else:
                    session.snapshot(page)
            else:
                gid = "dofus_sylvestre" if name == "guides-lanyel" else "guide_complet"
                exercise_guide(session, page, owner, gid, request["repeats"], name == "validator-smoke")
        report["tests_executed"] = request["mode"] in {"all", "verify"}
        if report["tests_executed"]:
            session.scenario = "session"
            session.check("qt-exceptions", "Deliver all Qt callbacks", "No callback exception", qt_errors, not qt_errors, page)
            typography = glyph_legibility_probe(
                page,
                screenshots=[folder / name for name in session.evidence
                             if name.endswith(".png") and not name.endswith("-blocks.png")],
            )
            session.check("glyph-rendering", "Inspect live Windows Qt rendered glyphs and all evidence PNGs",
                          "Distinct ASCII/French glyphs and no repeated tofu rectangles in captures",
                          typography, typography["status"] == "PASS", page)
        page.close()
        page.deleteLater()
        settle()
        destroyed = not isValid(page)
        page = None
        if not destroyed:
            raise RuntimeError("Scene still alive after DeferredDelete")
        required = required_assertions(request["scenarios"], request["repeats"])
        report["status"] = verdict(session.assertions, required) if report["tests_executed"] else "RECORDED"
        report["scene_destroyed"] = destroyed
    except Exception as exc:
        report.update(status="BLOCKED", error=f"{type(exc).__name__}: {exc}",
                      traceback=traceback.format_exc())
    finally:
        if page is not None:
            page.close()
            page.deleteLater()
            settle()
        sys.excepthook = old_exception_hook
    report.update(assertions=session.assertions,
                  tests_executed=bool(session.assertions) and request["mode"] in {"all", "verify"},
                  required_assertions=required_assertions(request["scenarios"], request["repeats"]),
                  repeats=request["repeats"],
                  required_evidence=session.evidence,
                  coverage=dict(Counter(a["assertion_status"] for a in session.assertions)))
    write_json(folder / "ui_verdict.json", report)
    return 0 if report["status"] in {"PASS", "RECORDED"} else 1


if __name__ == "__main__":
    raise SystemExit(worker(Path(sys.argv[1])))

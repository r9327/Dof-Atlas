"""Live, read-only Cawotte HTML -> source card diagnostic.

Explicitly not a legal/source-rights, installed-guide, gameplay or UI certificate.
No downloaded author HTML/images are committed, printed or uploaded as artifacts.
The standard atlas_guide_html_capture importer remains entirely offline.
"""
from __future__ import annotations

import json
import os
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import unquote, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener, urlopen

from app.constants import DATA_DIR
from app.modules.encyclopedia.services.guide_shared_route_contract import project_authorized_guide
from tools.atlas_guide_html_capture import (
    _DOM, _STEP, _desc, _media, _source_media_nodes, _source_media_url,
    extract_saved_html,
)

BASE = "https://ganymede-app.com/guides/24"
CANDIDATE = DATA_DIR / "encyclopedia" / "guides" / "ganymede_2205_action_candidates.json"
MAX_PAGE_BYTES = 4 * 1024 * 1024
MAX_IMAGE_BYTES = 2 * 1024 * 1024


def _validate_live_media_url(url: str) -> str:
    """Only exact authored image paths on the public source origin."""
    parts = urlsplit(url)
    decoded = unquote(parts.path)
    segments = decoded.split("/")
    if (parts.scheme != "https" or parts.hostname != "ganymede-app.com"
            or parts.username is not None or parts.password is not None
            or parts.port not in (None, 443)
            or not decoded.startswith("/") or "//" in decoded
            or any(part in {".", ".."} for part in segments)
            or "\\" in decoded or "%" in decoded
            or any(ord(char) < 32 or ord(char) == 127 for char in decoded)
            or not decoded.lower().endswith((".png", ".jpg", ".jpeg", ".webp"))
            or parts.query or parts.fragment):
        raise ValueError(
            "Unapproved authored image URL in source: "
            f"host={parts.hostname!r}, "
            f"extension={Path(parts.path).suffix.lower()[:12]!r}, "
            f"query={bool(parts.query)}, fragment={bool(parts.fragment)}"
        )
    return url


class _NoMediaRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ValueError("Live authored media redirect is not allowed")


def _download(url: str, limit: int) -> bytes:
    # Validate again immediately before I/O. Do not follow a CDN or any
    # redirected location; the browser-authored URL is the exact authority.
    _validate_live_media_url(url)
    opener = build_opener(_NoMediaRedirect())
    with opener.open(Request(url, headers={
        "User-Agent": "DOFUS-ATLAS-Cawotte-read-only-probe/1.0",
        "Accept": "text/html,image/webp,image/png,image/jpeg",
        "Accept-Language": "en-US,en;q=0.8",
    }), timeout=20) as response:
        data = response.read(limit + 1)
    if not data or len(data) > limit:
        raise ValueError("Empty or oversized live source response")
    return data



def _render_source_pages() -> list[str]:
    """Read only the real browser DOM. Ganymede step articles are JS-rendered."""
    from playwright.sync_api import sync_playwright
    pages: list[str] = []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True, args=["--no-sandbox"])
        try:
            context = browser.new_context(locale="fr-FR")
            page = context.new_page()
            for number in range(1, 8):
                page.goto(
                    f"{BASE}?page={number}&stepsPerPage=10",
                    wait_until="domcontentloaded", timeout=45000,
                )
                expected = 4 if number == 7 else 10
                page.wait_for_function(
                    """expected => document.querySelectorAll(
                        'article[id^="step-"]').length === expected""",
                    arg=expected, timeout=40000,
                )
                html = page.content()
                if len(html.encode("utf-8")) > MAX_PAGE_BYTES:
                    raise ValueError("Rendered HTML page exceeds size limit")
                pages.append(html)
        finally:
            browser.close()
    return pages


def _native_visual_probe(route: dict, cover_png: bytes) -> None:
    """Real Qt: one continuous container/page, 64 immutable source fiches.

    Browser-rendered French author blocks are temporary QA fixtures only.
    Pages are responsive projections, not a different Quest order.
    """
    import copy
    from html import unescape
    from PySide6.QtCore import QPoint, Qt, QTimer
    from PySide6.QtGui import QPixmap
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import (
        QApplication, QCheckBox, QDialog, QFrame, QLabel, QProgressBar, QPushButton,
        QSpinBox, QSlider, QVBoxLayout,
    )
    from app.ui.theme import GUIDE_READING_METRICS, atlas_stylesheet
    from app.ui.unity_skin import UnityBackdrop
    from app.modules.encyclopedia.views.ganymede_guide_shell import GanymedeGuideShell
    from app.modules.encyclopedia.views.guide_library_sources import GanymedeListing
    from app.modules.encyclopedia.services.guide_source_reading_pages import (
        authored_reading_blocks,
    )

    app = QApplication.instance() or QApplication([])
    app.setStyleSheet(atlas_stylesheet())
    backdrop = UnityBackdrop()
    backdrop.resize(1280, 720)
    container = QVBoxLayout(backdrop)
    shell = GanymedeGuideShell(lambda: None)
    container.addWidget(shell)
    # Preview entrypoint remains pilot-guarded; only its ephemeral Qt cards
    # are replaced by exact source /24, without installation/progress writes.
    listing = GanymedeListing(
        2205, "Dofus Cawotte", "dofus", 60, 64,
        "https://ganymede-app.com/guides/2205",
    )
    cover = QPixmap()
    if not cover.loadFromData(cover_png):
        raise AssertionError("Real Cawotte source cover did not decode")
    shell.set_listing(listing, artwork=cover)
    if not shell.show_cawotte_review():
        raise AssertionError("Read-only Cawotte preview not available")
    shell._listing = GanymedeListing(24, "Dofus Cawotte", "dofus", 60, 64, BASE)
    cards = [copy.deepcopy(card) for card in route["steps"]]
    for card in cards:
        card["manual_review_only"] = True
    shell.service.cards = tuple(cards)
    shell.service.guide_title = "Dofus Cawotte"
    shell.guide_title_label.setText("Dofus Cawotte")
    shell._preparation_loaded = False
    shell._preparation_needs = ()
    shell._preparation_preview = ()
    backdrop.show()
    app.processEvents()
    shell._refresh_header()

    original_blocks = authored_reading_blocks(cards)
    pages = shell._source_reading_pages()
    assert len(cards) == 64
    if not 4 <= len(pages) < len(cards):
        raise AssertionError(f"Invalid responsive page count {len(pages)}")
    if tuple(entry for page in pages for entry in page) != original_blocks:
        raise AssertionError("A source paragraph/link/image was lost or reordered")
    if shell.page_jump.maximum() != len(pages):
        raise AssertionError("X/X selector must index responsive source pages")

    out = Path("artifacts/visual-cawotte")
    out.mkdir(parents=True, exist_ok=True)
    reports = []
    zoom_checked = False
    for page_index in range(len(pages)):
        shell._show_reading_page(page_index)
        app.processEvents()
        frame = shell.cards_layout.itemAt(0).widget()
        if frame is None or shell.rendered_card_count != 1:
            raise AssertionError(f"Page {page_index + 1}: missing single reader")
        if frame.objectName() != "GuideManualSheet":
            raise AssertionError("Original authored blocks inside wrong container")
        if frame.property("sourceContinuousReading") is not True:
            raise AssertionError("Still using nested artificial Atlas step cards")
        if not shell.sheet_title_label.isHidden() or shell.sheet_title_label.text():
            raise AssertionError("Duplicated Step/Quest heading in reading header")
        if shell.page_jump.value() != page_index + 1:
            raise AssertionError(f"Broken page navigation at {page_index + 1}")
        if shell.page_jump.maximum() != len(pages):
            raise AssertionError("Page selector counts source fiches, not reader pages")
        if shell.scroll.objectName() != "GuideManualSourceScroll":
            raise AssertionError("Source reader still paints full empty scroll glass")
        if frame.width() > shell.scroll.viewport().width() + 2:
            raise AssertionError(f"Page {page_index + 1}: horizontal clipping")
        if frame.findChildren(QCheckBox, "GuideManualSourceChecklist"):
            raise AssertionError("Copied source checkboxes must not be interactive")
        for label in frame.findChildren(QLabel):
            if not label.isVisibleTo(frame):
                continue
            left = label.mapTo(frame, QPoint(0, 0)).x()
            if left < -4 or left + label.width() > frame.width() + 5:
                raise AssertionError(f"Page {page_index + 1}: clipped rich text")
        image_labels = frame.findChildren(QLabel, "GuideManualSourceImage")
        expected_images = sum(
            entry["block"]["type"] == "image" for entry in pages[page_index]
        )
        if len(image_labels) != expected_images:
            raise AssertionError(
                f"Page {page_index + 1}: image loss "
                f"{len(image_labels)}/{expected_images}"
            )
        for label in image_labels:
            pix = label.pixmap()
            if pix is None or pix.isNull():
                raise AssertionError("Source illustration cannot render")
            if (pix.width() > GUIDE_READING_METRICS["source_image_max_width"]
                    or pix.height() > GUIDE_READING_METRICS["source_image_max_height"]):
                raise AssertionError("Source illustration exceeds indexed thumbnail")
            if not zoom_checked:
                zoom_result: list[Exception | None] = []

                def exercise_zoom() -> None:
                    modal = app.activeModalWidget()
                    try:
                        if not isinstance(modal, QDialog):
                            raise AssertionError("Image click did not open its zoom popup")
                        slider = modal.findChild(QSlider, "GuideSourceImageZoomSlider")
                        image = modal.findChild(QLabel, "QuestSolutionImage")
                        if slider is None or image is None or image.pixmap() is None:
                            raise AssertionError("Missing zoom slider/original image")
                        first = image.pixmap().width()
                        slider.setValue(200)
                        if image.pixmap().width() <= first:
                            raise AssertionError("Zoom does not enlarge original image")
                    except Exception as exc:
                        zoom_result.append(exc)
                    else:
                        zoom_result.append(None)
                    finally:
                        if modal is not None:
                            modal.close()

                QTimer.singleShot(0, exercise_zoom)
                # Test the actual visible click, not the dialog method.
                QTest.mouseClick(label, Qt.LeftButton)
                if not zoom_result:
                    raise AssertionError("Image zoom callback did not run")
                if zoom_result[0] is not None:
                    raise zoom_result[0]
                zoom_checked = True
        if page_index == 0:
            # Source prerequisites stay in their own drawer.
            text = " ".join(label.text() for label in frame.findChildren(QLabel))
            for forbidden in ("nécessaire d'être niveau 60",
                              "Vous devriez avoir fait le guide"):
                if forbidden in text:
                    raise AssertionError("Prerequisites duplicated inside Route")
        scrollbar = shell.scroll.verticalScrollBar()
        top = out / f"page-{page_index + 1:02d}-haut.png"
        if not backdrop.grab().save(str(top), "PNG"):
            raise AssertionError("Cannot save real Qt page")
        scroll_max = scrollbar.maximum()
        bottom_name = None
        if scroll_max > 0:
            scrollbar.setValue(scroll_max)
            app.processEvents()
            bottom = out / f"page-{page_index + 1:02d}-bas.png"
            if not backdrop.grab().save(str(bottom), "PNG"):
                raise AssertionError("Cannot save page bottom")
            bottom_name = bottom.name
        reports.append({
            "page": page_index + 1,
            "original_source_fiches": sorted(set(
                entry["source_index"] + 1 for entry in pages[page_index]
            )),
            "complete_rich_blocks": len(pages[page_index]),
            "images": expected_images,
            "scroll_max": scroll_max,
            "screenshot_top": top.name,
            "screenshot_bottom": bottom_name,
        })
    if not zoom_checked:
        raise AssertionError("Source image zoom not tested")

    # Use the indexed shared header; only the redundant Route drawer is gone.
    shell._show_reading_page(0)
    shell.global_details_button.setChecked(True)
    shell.preparation_button.setChecked(True)
    app.processEvents()
    if not shell.summary_button.isEnabled():
        raise AssertionError("Shared Sommaire is not available")
    if shell.findChild(QProgressBar, "GuideManualProgress"):
        raise AssertionError("Redundant Route panel remains")
    if not shell.preparation_panel.isVisibleTo(shell):
        raise AssertionError("Prérequis drawer cannot open")
    if shell.preparation_panel.width() > shell.preparation_bar.width() + 45:
        raise AssertionError("Prérequis drawer wider than its progress column")
    if not backdrop.grab().save(str(out / "prerequis-sans-route-menu.png"), "PNG"):
        raise AssertionError("Cannot capture source header with only prerequisite drawer")
    if shell._preparation_tab != "Prérequis":
        raise AssertionError("Wrong default Prérequis subtab")
    declared = sum(len(card.get("hard_runtime_gates", ())) for card in cards)
    expected_counter = f"{declared} à vérifier" if declared else "—"
    actual_counter = shell.preparation_progress_label.text()
    if actual_counter != expected_counter:
        raise AssertionError(f"Source prerequisite counter: {actual_counter!r} != {expected_counter!r}")
    prerequisite_lines = shell.preparation_panel.findChildren(QLabel, "GuideManualLine")
    if len(prerequisite_lines) < 4 or not any(
        'href="' in line.text() for line in prerequisite_lines
    ):
        raise AssertionError("Source prerequisites lost original linked text")
    if not backdrop.grab().save(str(out / "onglet-prerequis.png"), "PNG"):
        raise AssertionError("Cannot capture prerequisites")
    for tab in shell.preparation_tab_group.buttons():
        if tab.property("tabKey") == "À préparer":
            tab.click()
            break
    app.processEvents()
    if shell._preparation_tab != "À préparer":
        raise AssertionError("Cannot open material subtab")
    from app.modules.encyclopedia.services.guide_source_preparation_rows import (
        global_source_material_rows,
    )
    grouped = global_source_material_rows(cards)
    material_buttons = shell.preparation_panel.findChildren(
        QPushButton, "GuidePreparationItemCopy"
    )
    material_spins = shell.preparation_panel.findChildren(
        QSpinBox, "GuidePreparationQuantity"
    )
    ready_boxes = shell.preparation_panel.findChildren(QCheckBox, "GuidePreparationReady")
    names = [button.text() for button in material_buttons if button.isVisibleTo(shell)]
    if not grouped or len(names) != len(grouped):
        raise AssertionError("Global source inventory is missing or duplicated")
    if "Cawotte" not in " ".join(names) or "Couronne" not in " ".join(names):
        raise AssertionError("Source typed object names missing")
    if any("Art gastronomique" in name or "L'œuf ou la cawotte" in name
           for name in names):
        raise AssertionError("Quest or category leaked into global inventory")
    if len({row["item_id"] for row in grouped if row["item_id"] is not None}) != sum(
        row["item_id"] is not None for row in grouped
    ):
        raise AssertionError("Item IDs were not deduplicated")
    if len(ready_boxes) != len(grouped):
        raise AssertionError("One validation checkbox required per global item")
    if hasattr(shell.service, "guide_progress"):
        raise AssertionError("Read-only source must never own persistent progress")
    if ready_boxes and ready_boxes[0].isEnabled():
        ready_boxes[0].click()
        if not ready_boxes[0].isChecked() or not shell._preview_preparation_checked:
            raise AssertionError("Preview checklist must remain temporary")
    if not material_spins or any(spin.isEnabled() for spin in material_spins):
        raise AssertionError("Source X/X controls must be read-only in QA preview")
    if not backdrop.grab().save(str(out / "onglet-a-preparer.png"), "PNG"):
        raise AssertionError("Cannot capture deduplicated global source inventory")

    # Responsive QA at half-width: paragraphs stay whole, page model adapts.
    old_page_count = len(pages)
    backdrop.resize(820, 720)
    app.processEvents()
    if backdrop.width() > 900:
        raise AssertionError("Qt resize is blocked by a hidden minimum width")
    shell._source_resize_reflow()
    app.processEvents()
    narrow = shell._source_reading_pages()
    if tuple(entry for pg in narrow for entry in pg) != original_blocks:
        raise AssertionError("Resize lost or duplicated an authored source block")
    if not backdrop.grab().save(str(out / "lecture-resize-etroit.png"), "PNG"):
        raise AssertionError("Cannot capture resized reader")
    (out / "controle-visuel-index.json").write_text(json.dumps({
        "commit_expected": os.environ.get("GITHUB_SHA"),
        "capture_scope": "READ_ONLY_SOURCE_NOT_CERTIFIED",
        "original_source_fiches": len(cards),
        "source_image_blocks": sum(
            entry["block"]["type"] == "image" for entry in original_blocks
        ),
        "pages_at_desktop_width": old_page_count,
        "pages_at_narrow_width": len(narrow),
        "zoom_popup_checked": zoom_checked,
        "redundant_route_drawer_removed": True,
        "unique_material_item_ids": sum(
            item["item_id"] is not None for item in grouped
        ),
        "pages": reports,
    }, indent=2, ensure_ascii=False), encoding="utf-8")
    print(
        "CAWOTTE_RESPONSIVE_QT: source_fiches=64,"
        f" pages={old_page_count}, narrow_pages={len(narrow)},"
        f" zoom={zoom_checked}, global_items={len(grouped)},"
        f" route_dropdown_removed=True",
        flush=True,
    )
    backdrop.close()
    app.processEvents()



def _cover_image_from_original_html(html: str) -> bytes:
    """Fetch only the Dofus icon explicitly linked by source step 1."""
    expected_url = "https://api.dofusdb.fr/img/items/23006.png"
    dom = _DOM(html)
    linked = [
        n for n in _desc(dom.root)
        if n.attrs.get("type") == "item" and n.attrs.get("dofusdbid") == "972"
        and n.attrs.get("imageurl") == expected_url
    ]
    if not linked:
        raise AssertionError("Cannot ground Cawotte icon in original guide markup")
    with urlopen(Request(expected_url, headers={
        "User-Agent": "DOFUS-ATLAS-Visual-Source-Icon/1.0",
    }), timeout=20) as response:
        data = response.read(256 * 1024 + 1)
    if not data.startswith(b"\x89PNG\r\n\x1a\n") or len(data) > 256 * 1024:
        raise AssertionError("Invalid source-linked icon bytes")
    return data


def _guide_image_urls(html: str) -> set[str]:
    dom = _DOM(html)
    found: set[str] = set()
    for article in _desc(dom.root):
        if article.tag != "article" or not _STEP.fullmatch(article.attrs.get("id", "")):
            continue
        contents = [
            node for node in _desc(article)
            if node.tag == "div" and "guide-content" in node.attrs.get("class", "").split()
        ]
        if len(contents) != 1:
            raise ValueError("Ambiguous source guide-content container")
        for node in _source_media_nodes(contents[0]):
            raw = node.attrs.get("src", "")
            if raw.startswith("data:"):
                _media(node, {})  # Validate embedded bytes; no HTTP request.
                continue
            src = _validate_live_media_url(_source_media_url(raw))
            found.add(src)
    return found


class LiveMediaInventoryContractTests(unittest.TestCase):
    @staticmethod
    def _html(markup: str) -> str:
        return (
            '<article id="step-1"><h2>Step 1</h2><div class="guide-content">'
            + markup + '</div></article>'
        )

    def test_typed_icons_are_not_downloaded_and_relative_media_is_exact(self):
        html = self._html(
            '<p><span data-type="custom-tag" type="item" dofusdbid="44">'
            '<img src="https://example.org/icon.png" alt="glyph">Objet</span></p>'
            '<p><img src="/storage/guides/example.png" alt="Fixture"></p>'
        )
        self.assertEqual(_guide_image_urls(html), {
            "https://ganymede-app.com/storage/guides/example.png",
        })

    def test_other_same_origin_authored_image_paths_are_supported(self):
        self.assertEqual(_guide_image_urls(self._html(
            '<p><img src="/assets/fixture.png"></p>'
        )), {"https://ganymede-app.com/assets/fixture.png"})

    def test_image_path_traversal_queries_and_non_image_paths_are_blocked(self):
        for url in (
            "https://ganymede-app.com/assets/../secret.png",
            "https://ganymede-app.com/assets/%2e%2e/secret.png",
            "https://ganymede-app.com/assets/%252e%252e/secret.png",
            "https://ganymede-app.com/assets/fixture.png?token=secret",
            "https://ganymede-app.com:444/assets/fixture.png",
            "https://ganymede-app.com/assets/not-an-image",
        ):
            with self.subTest(url=url), self.assertRaises(ValueError):
                _validate_live_media_url(url)
        with self.assertRaisesRegex(ValueError, "redirect"):
            _NoMediaRedirect().redirect_request(None, None, 302, "", {}, "https://example.org/x.png")

    def test_unapproved_real_media_remains_blocked_with_safe_diagnostic(self):
        html = self._html('<p><img src="https://example.org/photo.png?token=secret"></p>')
        with self.assertRaisesRegex(ValueError, "host='example.org'") as error:
            _guide_image_urls(html)
        self.assertNotIn("secret", str(error.exception))
        self.assertNotIn("token=", str(error.exception))

    def test_multiple_inline_images_do_not_create_extra_source_steps(self):
        import base64
        png = base64.b64decode(
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAusB9eIcyRoAAAAASUVORK5CYII="
        )
        source = "data:image/png;base64," + base64.b64encode(png).decode("ascii")
        html = self._html(
            f'<p>Avant <img src="{source}"> Entre <img src="{source}"> Après</p>'
        )
        self.assertEqual(_guide_image_urls(html), set())
        entries = extract_saved_html(html)
        self.assertEqual(len(entries), 1)
        actions = entries[0]["step"]["actions"]
        self.assertEqual(len(actions), 1)
        self.assertEqual([block["type"] for block in actions[0]["rich_blocks"]],
                         ["paragraph", "image", "paragraph", "image", "paragraph"])
        self.assertEqual(["".join(run["text"] for run in block["runs"])
                          for block in actions[0]["rich_blocks"]
                          if block["type"] == "paragraph"], ["Avant", "Entre", "Après"])

    def test_inline_image_is_validated_without_download(self):
        import base64
        # The same fictional PNG signature used by the offline fixture.
        from hashlib import sha256
        png = base64.b64decode(
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAusB9eIcyRoAAAAASUVORK5CYII="
        )
        source = "data:image/png;base64," + base64.b64encode(png).decode("ascii")
        html = self._html(f'<p>Fixture</p><p><img src="{source}"></p>')
        self.assertEqual(_guide_image_urls(html), set())
        self.assertEqual(extract_saved_html(html)[0]["step"]["actions"][0][
            "rich_blocks"][1]["sha256"], sha256(png).hexdigest())


# The live diagnostic belongs only to its explicit opt-in workflow.
# Normal test discovery still runs the offline media contracts above.
if os.environ.get("ATLAS_LIVE_CAWOTTE") == "1":
    class CawotteLiveSourceDiagnostic(unittest.TestCase):
        def test_all_64_ganymede_articles_parse_without_loss(self):
            # Do not set the importer's rights_verified/reference_verified flags.
            # This only probes source HTML parsing in an ephemeral CI workspace.
            candidate = json.loads(CANDIDATE.read_text(encoding="utf-8"))
            self.assertEqual(candidate["source_step_count"], 64)
            page_html = _render_source_pages()
            urls: set[str] = set()
            for html in page_html:
                urls.update(_guide_image_urls(html))
            with tempfile.TemporaryDirectory(prefix="atlas-cawotte-live-") as tmp:
                root = Path(tmp)

                def fetch_image(pair: tuple[int, str]) -> tuple[str, Path]:
                    index, url = pair
                    data = _download(url, MAX_IMAGE_BYTES)
                    path = root / f"asset_{index}{Path(urlsplit(url).path).suffix}"
                    path.write_bytes(data)
                    return url, path

                with ThreadPoolExecutor(max_workers=4) as pool:
                    assets = dict(pool.map(fetch_image, enumerate(sorted(urls), 1)))
                steps = []
                for html in page_html:
                    for entry in extract_saved_html(html, assets=assets):
                        self.assertEqual(entry["number"], len(steps) + 1)
                        steps.append(entry["step"])
                self.assertEqual(len(steps), 64)
                self.assertEqual(
                    [s["source_step_id"] for s in steps],
                    [f"step-{i:04d}" for i in range(1, 65)],
                )
                for i, step in enumerate(steps):
                    self.assertEqual(step.get("coordinates"), candidate["steps"][i]["at"])
                    self.assertEqual(len(step["actions"]), 1)
                    blocks = step["actions"][0]["rich_blocks"]
                    self.assertGreater(len(blocks), 0)
                # Can it pass the exact canonical converter? No staging/activation.
                projected = project_authorized_guide({
                    "guide_id": "cawotte_fr_24_probe_unverified",
                    "title": "Dofus Cawotte",
                    "steps": steps,
                })
                self.assertEqual(len(projected["steps"]), 64)
                if os.environ.get("ATLAS_CAWOTTE_VISUAL") == "1":
                    _native_visual_probe(projected, _cover_image_from_original_html(page_html[0]))
                print(
                    "READ_ONLY_NOT_CERTIFIED: "
                    f"source_articles={len(steps)} "
                    f"candidate_positions_matching={len(steps)} "
                    f"embedded_source_image_urls={len(urls)} "
                    f"projected_steps={len(projected['steps'])}"
                )

if __name__ == "__main__":
    unittest.main()

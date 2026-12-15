"""Offline tests: full source step HTML -> one exact Atlas card, no fake text."""
from __future__ import annotations

import base64
import copy
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from app.modules.encyclopedia.services.guide_shared_route_contract import (
    assert_source_fidelity,
)
from tools.atlas_guide_html_capture import (
    SourceCaptureError, convert_manifest, extract_saved_html, inspect_saved_capture,
)
from tools.atlas_guide_importer import prepare_preview


STEP_ONE = """<!doctype html><main>
<article id="step-1"><h2>Step 1 <span>[25,-4]</span></h2>
  <div class="mt-5 guide-content">
    <p>Ouvrir la première page du guide fictif.</p>
    <p>Parler au <a href="https://example.org/quest/827">
    <span data-type="custom-tag" type="quest" dofusdbid="827">
    <img src="https://example.org/icon.png" alt="quest"><span>PNJ de test</span>
    </span></a>.</p>
    <ul data-type="taskList">
      <li data-checked="false" data-type="taskItem">
        <label><input type="checkbox"><span></span></label>
        <div><p>Vérifier <a href="https://example.org/object/10">
        <span data-type="custom-tag" type="item" dofusdbid="10">
        <img src="https://example.org/item.png" alt="item"><span>Objet fictif</span>
        </span></a>.</p></div>
      </li>
    </ul>
    <p>Ne pas résumer la dernière phrase.</p>
  </div>
</article></main>"""

STEP_TWO = """<main><article id="step-2"><h2>Step 2 [-1,2]</h2>
  <div class="guide-content">
    <p>Se rendre à la deuxième fiche.</p><p>Action supplémentaire.</p>
  </div>
</article></main>"""

STEP_TWO_WITH_MEDIA = """<article id="step-2"><h2>Step 2 [-1,2]</h2>
<div class="guide-content">
  <p>Se rendre à la deuxième fiche.</p>
  <p><img src="https://example.org/photo.png" alt="Illustration fictive"></p>
  <p>Action supplémentaire.</p>
</div></article>"""

# Tiny fictional PNG fixture. Not third-party guide artwork.
PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAusB9eIcyRoAAAAASUVORK5CYII="
)


class AtlasGuideHtmlCaptureTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        (self.root / "one.html").write_text(STEP_ONE, encoding="utf-8")
        (self.root / "two.html").write_text(STEP_TWO, encoding="utf-8")
        self.manifest = {
            "rights_verified": True,
            "reference_verified": True,
            "guides": [{
                "guide_id": "fictional", "title": "Parcours fictif",
                "expected_steps": 2, "pages": ["one.html", "two.html"],
            }],
        }

    def test_two_full_source_fiches_become_two_ordered_atlas_cards(self):
        before = copy.deepcopy(self.manifest)
        source = convert_manifest(self.manifest, root=self.root)
        self.assertEqual(self.manifest, before)
        self.assertEqual(len(source["guides"]), 1)
        guide = source["guides"][0]
        self.assertEqual([s["source_step_id"] for s in guide["steps"]],
                         ["step-0001", "step-0002"])
        self.assertEqual(guide["steps"][0]["coordinates"], [25, -4])
        self.assertEqual(guide["steps"][1]["coordinates"], [-1, 2])
        first_action = guide["steps"][0]["actions"][0]
        self.assertEqual(first_action["text"],
                         "Ouvrir la première page du guide fictif.")
        blocks = first_action["rich_blocks"]
        self.assertEqual([b["type"] for b in blocks],
                         ["paragraph", "paragraph", "checklist", "paragraph"])
        self.assertEqual(
            blocks[2]["items"][0]["text"].strip(),
            "Vérifier Objet fictif.",
        )
        self.assertTrue(any(
            run.get("role") == "item" and run.get("href") ==
            "https://example.org/object/10"
            for run in blocks[2]["items"][0]["runs"]
        ))
        self.assertEqual(blocks[-1]["runs"][0]["text"],
                         "Ne pas résumer la dernière phrase.")
        self.assertEqual(guide["steps"][0]["actions"][0]["action_id"],
                         "authored-page-content")
        self.assertEqual(guide["steps"][1]["actions"][0]["action_id"],
                         "authored-page-content")
        route = prepare_preview(source, expected_guides=1,
                                expected_steps=2, partial=True)
        self.assertEqual(route["step_count"], 2)
        self.assertEqual(route["action_count"], 2)
        self.assertFalse(route["certified"])
        assert_source_fidelity(guide, route["routes"][0])
        self.assertEqual(
            route["routes"][0]["steps"][0]["manual_source_action_order"],
            ["authored-page-content"],
        )

    def test_any_silent_source_text_drop_is_blocking(self):
        # Cross-check parser output against the original DOM independently,
        # so future HTML/layout changes cannot recreate three-line summaries.
        from unittest.mock import patch
        from tools import atlas_guide_html_capture as capture

        original = capture._blocks

        def faulty_projection(container, assets):
            blocks, paragraph_indexes = original(container, assets)
            return blocks[:-1], paragraph_indexes

        with patch.object(capture, "_blocks", side_effect=faulty_projection):
            with self.assertRaisesRegex(
                SourceCaptureError, "authored page text differs after capture",
            ):
                extract_saved_html(STEP_ONE)

    def test_duplicate_authored_attributes_block_preflight_and_conversion(self):
        for original, duplicate in (
            ('id="step-1"', 'id="step-1" id="step-9"'),
            ('dofusdbid="827"', 'dofusdbid="827" dofusdbid="44"'),
            ('type="quest"', 'type="quest" type="item"'),
            ('data-checked="false"', 'data-checked="false" data-checked="true"'),
            ('href="https://example.org/quest/827"',
             'href="https://example.org/quest/827" href="https://example.org/quest/44"'),
        ):
            with self.subTest(attribute=original):
                page = STEP_ONE.replace(original, duplicate, 1)
                (self.root / "one.html").write_text(page, encoding="utf-8")
                for operation in (inspect_saved_capture, convert_manifest):
                    with self.assertRaisesRegex(SourceCaptureError, "duplicate source attributes"):
                        operation(self.manifest, root=self.root)

    def test_incomplete_paginated_capture_must_fail_not_summarize(self):
        self.manifest["guides"][0]["pages"] = ["one.html"]
        with self.assertRaisesRegex(SourceCaptureError, "incomplete paginated capture: 1/2"):
            convert_manifest(self.manifest, root=self.root)

    def test_complete_single_guide_requires_explicit_scope_and_strict_entities(self):
        from types import SimpleNamespace

        self.assertFalse(convert_manifest(self.manifest, root=self.root)["complete"])
        self.manifest["complete_single_guide"] = True
        with self.assertRaisesRegex(SourceCaptureError, "strict local entity verification"):
            convert_manifest(self.manifest, root=self.root)
        lookups = {
            "quest": lambda entity_id: SimpleNamespace(name="PNJ de test")
            if entity_id == 827 else None,
            "item": lambda entity_id: SimpleNamespace(name="Objet fictif")
            if entity_id == 10 else None,
        }
        source = convert_manifest(self.manifest, root=self.root, entity_lookups=lookups)
        self.assertTrue(source["complete"])
        self.assertEqual(len(source["guides"]), 1)
        self.assertEqual(len(source["guides"][0]["steps"]), 2)
        preview = prepare_preview(source, expected_guides=1, expected_steps=2)
        self.assertFalse(preview["certified"])
        with self.assertRaises(ValueError):
            prepare_preview(source)
        with self.assertRaisesRegex(SourceCaptureError, "unresolved"):
            convert_manifest(self.manifest, root=self.root, entity_lookups={})
        self.manifest["guides"][0]["pages"] = ["one.html"]
        with self.assertRaisesRegex(SourceCaptureError, "incomplete paginated capture"):
            convert_manifest(self.manifest, root=self.root, entity_lookups=lookups)

    def test_single_guide_scope_never_aliases_full_or_multiple_guides(self):
        for invalid in ("true", 1, None):
            with self.subTest(invalid=invalid):
                manifest = copy.deepcopy(self.manifest)
                manifest["complete_single_guide"] = invalid
                for operation in (inspect_saved_capture, convert_manifest):
                    with self.assertRaisesRegex(SourceCaptureError, "must be a boolean"):
                        operation(manifest, root=self.root)
        for conflict in ("full", "multiple"):
            with self.subTest(conflict=conflict):
                manifest = copy.deepcopy(self.manifest)
                manifest["complete_single_guide"] = True
                if conflict == "full":
                    manifest["complete_inventory"] = True
                else:
                    second = copy.deepcopy(manifest["guides"][0])
                    second["guide_id"] = "fictional-2"
                    manifest["guides"].append(second)
                for operation in (inspect_saved_capture, convert_manifest):
                    with self.assertRaisesRegex(SourceCaptureError, "requires exactly one guide"):
                        operation(manifest, root=self.root)

    def test_full_inventory_requires_95_guides_and_7705_real_pages(self):
        self.manifest["complete_inventory"] = True
        with self.assertRaisesRegex(SourceCaptureError, "full inventory incomplete"):
            convert_manifest(self.manifest, root=self.root)

    def test_duplicate_guide_source_ids_are_blocking(self):
        self.manifest["guides"].append(copy.deepcopy(self.manifest["guides"][0]))
        with self.assertRaisesRegex(SourceCaptureError, "duplicate guide ID"):
            convert_manifest(self.manifest, root=self.root)

    def test_gapped_or_duplicate_steps_are_blocking(self):
        self.manifest["guides"][0]["pages"] = ["two.html", "one.html"]
        with self.assertRaisesRegex(SourceCaptureError, "missing/duplicate/reordered"):
            convert_manifest(self.manifest, root=self.root)
        self.manifest["guides"][0]["pages"] = ["one.html", "one.html"]
        with self.assertRaisesRegex(SourceCaptureError, "missing/duplicate/reordered"):
            convert_manifest(self.manifest, root=self.root)

    def test_checklist_links_and_decorative_icons_are_preserved(self):
        steps = extract_saved_html(STEP_ONE)
        self.assertEqual(len(steps), 1)
        blocks = steps[0]["step"]["actions"][0]["rich_blocks"]
        paragraphs = blocks[1]["runs"]
        self.assertTrue(any(
            run["text"] == "PNJ de test"
            and run["role"] == "quest"
            for run in paragraphs
        ))
        self.assertNotIn("icon.png", json.dumps(blocks))

    def test_internal_heading_remains_part_of_the_source_sheet(self):
        page = STEP_ONE.replace(
            '<p>Ne pas résumer la dernière phrase.</p>',
            '<h2>Section [8,9]</h2><p>Ne pas résumer la dernière phrase.</p>',
        )
        (self.root / "one.html").write_text(page, encoding="utf-8")
        self.assertEqual(inspect_saved_capture(self.manifest, root=self.root)["guides"][0]["steps"], 2)
        step = convert_manifest(self.manifest, root=self.root)["guides"][0]["steps"][0]
        self.assertEqual(step["coordinates"], [25, -4])
        self.assertEqual(step["actions"][0]["rich_blocks"][-2], {
            "type": "heading", "level": 2, "runs": [{"text": "Section [8,9]", "role": "plain"}],
        })

    def test_preflight_and_conversion_reject_unrepresented_controls_and_numbering(self):
        for markup, diagnostic in (
            ('<p>First <input type="text" value="Authored value"> last.</p>', "source input"),
            ('<p>First <input type="checkbox"> last.</p>', "source input"),
            ('<ol start="4"><li>First.</li><li>Second.</li></ol>', "ordered list numbering"),
            ('<ul data-type="taskList"><li data-checked="false">'
             '<input type="checkbox"><input type="checkbox" checked>Deux choix.</li></ul>',
             "ambiguous source task controls"),
        ):
            with self.subTest(markup=markup):
                page = STEP_ONE.replace('<p>Ne pas résumer la dernière phrase.</p>', markup)
                (self.root / "one.html").write_text(page, encoding="utf-8")
                for capture in (inspect_saved_capture, convert_manifest):
                    with self.assertRaisesRegex(SourceCaptureError, diagnostic):
                        capture(self.manifest, root=self.root)

    def test_nested_entity_glyphs_do_not_become_authored_images(self):
        source = STEP_ONE.replace('alt="quest"', 'alt="Décor local"')
        (self.root / "one.html").write_text(source, encoding="utf-8")
        inventory = inspect_saved_capture(self.manifest, root=self.root)
        self.assertEqual(inventory["guides"][0]["required_media_urls"], [])
        blocks = convert_manifest(self.manifest, root=self.root)[
            "guides"][0]["steps"][0]["actions"][0]["rich_blocks"]
        self.assertTrue(any(run.get("entity_id") == 827
                            for run in blocks[1]["runs"]))
        self.assertNotIn("icon.png", json.dumps(blocks))

    def test_relative_source_media_uses_exact_same_origin_sidecar(self):
        source = STEP_TWO_WITH_MEDIA.replace(
            "https://example.org/photo.png", "/storage/guides/photo.png",
        )
        (self.root / "two.html").write_text(source, encoding="utf-8")
        url = "https://ganymede-app.com/storage/guides/photo.png"
        (self.root / "photo.png").write_bytes(PNG)
        self.manifest["guides"][0]["media_files"] = {url: "photo.png"}
        inventory = inspect_saved_capture(self.manifest, root=self.root)
        self.assertEqual(inventory["guides"][0]["required_media_urls"], [url])
        self.assertEqual(inventory["guides"][0]["missing_media_urls"], [])
        blocks = convert_manifest(self.manifest, root=self.root)[
            "guides"][0]["steps"][1]["actions"][0]["rich_blocks"]
        self.assertEqual(blocks[1]["sha256"], hashlib.sha256(PNG).hexdigest())
        (self.root / "two.html").write_text(
            source.replace("/storage/guides/photo.png", "//example.org/photo.png"),
            encoding="utf-8",
        )
        with self.assertRaisesRegex(SourceCaptureError, "unsupported external image URL"):
            inspect_saved_capture(self.manifest, root=self.root)
        with self.assertRaisesRegex(SourceCaptureError, "unsupported external image URL"):
            convert_manifest(self.manifest, root=self.root)

    def test_real_cawotte_html_shapes_are_lossless_and_indexed(self):
        # Fictional prose, but the actual Cawotte HTML structures: relative
        # guide-step link, dungeon glyph, and five authored RGB highlights.
        from app.modules.encyclopedia.services.guide_shared_route_contract import (
            project_authorized_guide,
        )
        source = """<article id="step-1"><h2>Step 1 [25,-4]</h2>
          <div class="guide-content"><p>Fiche fictive.</p>
          <p><span style="color: rgb(98, 172, 255);">Bleu</span>
          <span style="color: rgb(255, 255, 0);">Jaune</span>
          <span style="color: rgb(255, 255, 255);">Blanc</span>
          <span style="color: rgb(5, 160, 69);">Vert</span>
          <span style="color: rgb(250, 0, 0);">Rouge</span></p>
          <p><a href="/guides/3?page=1&amp;stepsPerPage=1">Guide lié</a></p>
          <p><span data-type="custom-tag" type="dungeon"><img
          src="https://example.org/icon-dungeon.png" alt="dungeon">Donjon fictif</span></p>
          </div></article>"""
        result = extract_saved_html(source)
        blocks = result[0]["step"]["actions"][0]["rich_blocks"]
        colors = [run["role"] for run in blocks[1]["runs"]
                  if run["role"].startswith("source-")]
        self.assertEqual(colors, [
            "source-blue", "source-yellow", "source-white",
            "source-green", "source-red",
        ])
        self.assertEqual(
            blocks[2]["runs"][0]["href"],
            "https://ganymede-app.com/guides/3?page=1&stepsPerPage=1",
        )
        self.assertEqual(blocks[3]["runs"][0]["text"], "Donjon fictif")
        self.assertTrue(project_authorized_guide({
            "guide_id": "fictive", "title": "Test",
            "steps": [result[0]["step"]],
        })["steps"])

    def test_source_unknown_color_or_unsafe_link_is_blocked(self):
        for markup, fragment in (
            ('<span style="color: rgb(1, 2, 3);">X</span>',
             "unmapped source text color"),
            ('<a href="//evil.example/attack">X</a>', "unsupported source link"),
            ('<span style="opacity:0.2">X</span>', "unmapped source inline CSS"),
        ):
            with self.subTest(markup=markup):
                html = (
                    '<article id="step-1"><h2>Step 1</h2>'
                    '<div class="guide-content"><p>Premier.</p><p>'
                    + markup + '</p></div></article>'
                )
                with self.assertRaisesRegex(SourceCaptureError, fragment):
                    extract_saved_html(html)

    def test_unlabelled_source_image_keeps_bytes_with_accessible_fallback(self):
        html = STEP_TWO_WITH_MEDIA.replace(
            'alt="Illustration fictive"', 'alt=""',
        )
        (self.root / "two.html").write_text(html, encoding="utf-8")
        (self.root / "photo.png").write_bytes(PNG)
        self.manifest["guides"][0]["media_files"] = {
            "https://example.org/photo.png": "photo.png",
        }
        blocks = convert_manifest(self.manifest, root=self.root)[
            "guides"][0]["steps"][1]["actions"][0]["rich_blocks"]
        self.assertEqual(blocks[1]["type"], "image")
        self.assertEqual(blocks[1]["alt"], "Illustration sans légende source")
        self.assertEqual(blocks[1]["sha256"], hashlib.sha256(PNG).hexdigest())

    def test_semantic_media_is_embedded_by_verified_explicit_sidecar(self):
        (self.root / "two.html").write_text(STEP_TWO_WITH_MEDIA, encoding="utf-8")
        (self.root / "photo.png").write_bytes(PNG)
        self.manifest["guides"][0]["media_files"] = {
            "https://example.org/photo.png": "photo.png",
        }
        source = convert_manifest(self.manifest, root=self.root)
        blocks = source["guides"][0]["steps"][1]["actions"][0]["rich_blocks"]
        self.assertEqual([block["type"] for block in blocks],
                         ["paragraph", "image", "paragraph"])
        self.assertEqual(blocks[1]["sha256"], hashlib.sha256(PNG).hexdigest())
        self.assertEqual(base64.b64decode(blocks[1]["data_base64"]), PNG)

    def test_inline_media_keeps_text_roles_links_and_images_in_original_order(self):
        from app.modules.encyclopedia.services.guide_shared_route_contract import (
            project_authorized_guide,
        )
        url = "https://example.org/photo.png"
        (self.root / "photo.png").write_bytes(PNG)
        source = """<article id="step-1"><h2>Step 1 [1,2]</h2>
        <div class="guide-content"><p>Texte initial.</p>
        <p><span style="color: rgb(255, 255, 0);">Avant
        <img src="https://example.org/photo.png" alt="Illustration A">Après</span>
        <a href="https://example.org/quest/827"><span data-type="custom-tag"
        type="quest" dofusdbid="827">Quête liée</span></a>
        <img src="https://example.org/photo.png" alt="Illustration B">
        Dernière instruction.</p></div></article>"""
        step = extract_saved_html(source, assets={url: self.root / "photo.png"})[0]["step"]
        self.assertEqual(len(step["actions"]), 1)
        blocks = step["actions"][0]["rich_blocks"]
        self.assertEqual([b["type"] for b in blocks], [
            "paragraph", "paragraph", "image", "paragraph", "image", "paragraph",
        ])
        self.assertEqual(blocks[1]["runs"], [{"text": "Avant", "role": "source-yellow"}])
        self.assertEqual(blocks[2]["alt"], "Illustration A")
        self.assertEqual(blocks[3]["runs"][0]["role"], "source-yellow")
        self.assertTrue(any(run.get("entity_id") == 827 and
                            run.get("href") == "https://example.org/quest/827"
                            for run in blocks[3]["runs"]))
        self.assertEqual(blocks[4]["alt"], "Illustration B")
        self.assertEqual(blocks[5]["runs"][0]["text"], "Dernière instruction.")
        self.assertTrue(all(block["sha256"] == hashlib.sha256(PNG).hexdigest()
                            for block in (blocks[2], blocks[4])))
        guide = {"guide_id": "fictional-mixed", "title": "Fixture", "steps": [step]}
        assert_source_fidelity(guide, project_authorized_guide(guide))

    def test_inline_media_inside_unsupported_widget_still_blocks(self):
        source = """<article id="step-1"><h2>Step 1</h2>
        <div class="guide-content"><p>Initial.</p>
        <p><iframe><img src="https://example.org/photo.png"></iframe></p>
        </div></article>"""
        with self.assertRaisesRegex(SourceCaptureError, "unsupported source element"):
            extract_saved_html(source)

    def test_missing_media_must_fail_not_discard_source_image(self):
        (self.root / "two.html").write_text(STEP_TWO_WITH_MEDIA, encoding="utf-8")
        with self.assertRaisesRegex(SourceCaptureError, "missing local authorized asset"):
            convert_manifest(self.manifest, root=self.root)

    def test_unsupported_embedded_interaction_is_blocked(self):
        (self.root / "two.html").write_text(
            STEP_TWO.replace("<p>Action supplémentaire.</p>",
                             '<iframe src="https://example.org/widget"></iframe>'),
            encoding="utf-8",
        )
        with self.assertRaisesRegex(SourceCaptureError, "unsupported guide element"):
            convert_manifest(self.manifest, root=self.root)

    def test_missing_rights_or_reference_proof_never_claims_import(self):
        for name in ("rights_verified", "reference_verified"):
            with self.subTest(name=name):
                source = copy.deepcopy(self.manifest)
                source[name] = False
                with self.assertRaisesRegex(SourceCaptureError, "rights/reference"):
                    convert_manifest(source, root=self.root)

    def test_inventory_and_conversion_reject_all_malformed_sidecars(self):
        for media in (
            {"http://example.org/unused.png": "photo.png"},
            {"https://example.org:99999/unused.png": "photo.png"},
            {"https://example.org/unused.png": "../photo.png"},
            {"https://example.org/unused.png": "photo.png:stream"},
        ):
            with self.subTest(media=media):
                manifest = copy.deepcopy(self.manifest)
                manifest["guides"][0]["media_files"] = media
                for reader in (inspect_saved_capture, convert_manifest):
                    with self.assertRaises(SourceCaptureError):
                        reader(manifest, root=self.root)

    def test_page_capture_digest_is_computed_once_for_multiple_articles(self):
        from unittest.mock import patch
        html = STEP_ONE + STEP_TWO
        (self.root / "both.html").write_bytes(html.encode("utf-8"))
        self.manifest["guides"][0]["pages"] = ["both.html"]
        digest = hashlib.sha256(html.encode()).hexdigest()
        with patch("tools.atlas_guide_html_capture.hashlib.sha256",
                   wraps=hashlib.sha256) as sha:
            source = convert_manifest(self.manifest, root=self.root)
        self.assertEqual([step["capture_id"] for step in source["guides"][0]["steps"]],
                         [digest, digest])
        self.assertEqual(sum(call.args == (html.encode(),)
                             for call in sha.call_args_list), 1)

    def test_capture_digest_preserves_exact_source_bytes_across_line_endings(self):
        page = self.root / "one.html"
        for raw in (STEP_ONE.encode("utf-8"),
                    STEP_ONE.replace("\n", "\r\n").encode("utf-8")):
            page.write_bytes(raw)
            step = convert_manifest(self.manifest, root=self.root)["guides"][0]["steps"][0]
            self.assertEqual(step["capture_id"], hashlib.sha256(raw).hexdigest())
            self.assertEqual(step["actions"][0]["text"],
                             "Ouvrir la première page du guide fictif.")

    def test_saved_page_rejects_oversize_and_invalid_utf8_in_both_paths(self):
        from unittest.mock import patch
        page = self.root / "one.html"
        for data, limit, message in ((b"x" * 17, 16, "oversized"),
                                     (b"\xff", 16, "invalid UTF-8")):
            page.write_bytes(data)
            with patch("tools.atlas_guide_html_capture._MAX_HTML_PAGE_BYTES", limit):
                for reader in (inspect_saved_capture, convert_manifest):
                    with self.assertRaisesRegex(SourceCaptureError, message):
                        reader(self.manifest, root=self.root)

    def test_cli_output_is_exclusive_and_cannot_escape_artifacts(self):
        from contextlib import redirect_stdout, redirect_stderr
        from io import StringIO
        from tools.atlas_guide_html_capture import main
        manifest = self.root / "manifest.json"
        manifest.write_text(json.dumps(self.manifest), encoding="utf-8")
        artifacts = self.root / "artifacts"
        target = artifacts / "report.json"
        with redirect_stdout(StringIO()), redirect_stderr(StringIO()):
            self.assertEqual(main(["--manifest", str(manifest),
                                   "--output", str(target), "--inventory-only"]), 0)
            before = target.read_bytes()
            for unsafe in (target, artifacts / ".." / "escape.json",
                           artifacts / "DATA" / "unsafe.json",
                           artifacts / "file:stream.json"):
                with self.subTest(unsafe=unsafe), self.assertRaises(SystemExit) as error:
                    main(["--manifest", str(manifest), "--output", str(unsafe),
                          "--inventory-only"])
                self.assertEqual(error.exception.code, 2)
            self.assertEqual(target.read_bytes(), before)
            self.assertFalse((self.root / "escape.json").exists())

    def test_cli_rejects_symlinked_artifact_directory(self):
        from tools.atlas_guide_html_capture import _capture_output_path
        outside = self.root / "outside"
        outside.mkdir()
        linked = self.root / "artifacts"
        try:
            linked.symlink_to(outside, target_is_directory=True)
        except OSError:
            self.skipTest("directory symlinks not available")
        with self.assertRaises(SourceCaptureError):
            _capture_output_path(linked / "new.json")
        self.assertFalse((outside / "new.json").exists())

    def test_media_traversal_or_missing_page_is_blocking(self):
        self.manifest["guides"][0]["pages"] = ["../outside.html"]
        with self.assertRaisesRegex(SourceCaptureError, "path escapes"):
            convert_manifest(self.manifest, root=self.root)
        self.manifest["guides"][0]["pages"] = ["missing.html"]
        with self.assertRaisesRegex(SourceCaptureError, "missing or oversized"):
            convert_manifest(self.manifest, root=self.root)


    def test_saved_full_source_inventory_counts_and_lists_missing_images(self):
        # Real Ganymède structure, fictional prose and local image URL.
        (self.root / "two.html").write_text(STEP_TWO_WITH_MEDIA, encoding="utf-8")
        inventory = inspect_saved_capture(self.manifest, root=self.root)
        self.assertEqual(inventory["status"], "INVENTORY_ONLY_NOT_CERTIFIED")
        self.assertEqual(inventory["guides"][0]["steps"], 2)
        self.assertEqual(
            inventory["guides"][0]["missing_media_urls"],
            ["https://example.org/photo.png"],
        )
        self.assertFalse(inventory["certified"])
        self.assertFalse(inventory["text_fidelity_verified"])
        self.assertFalse(inventory["safe_to_activate"])
        with self.assertRaisesRegex(SourceCaptureError, "missing local authorized asset"):
            convert_manifest(self.manifest, root=self.root)
        (self.root / "photo.png").write_bytes(PNG)
        self.manifest["guides"][0]["media_files"] = {
            "https://example.org/photo.png": "photo.png",
        }
        inventory = inspect_saved_capture(self.manifest, root=self.root)
        self.assertEqual(inventory["guides"][0]["missing_media_urls"], [])
        self.assertEqual(len(inventory["guides"][0]["required_media_urls"]), 1)
        self.assertEqual(len(convert_manifest(self.manifest, root=self.root)["guides"][0]["steps"]), 2)

    def test_inventory_only_enforces_declared_complete_collection(self):
        self.manifest["complete_inventory"] = True
        for operation in (inspect_saved_capture, convert_manifest):
            with self.subTest(operation=operation.__name__):
                with self.assertRaisesRegex(SourceCaptureError, "full inventory incomplete"):
                    operation(self.manifest, root=self.root)

    def test_malformed_media_map_blocks_inventory_and_conversion(self):
        for value in ([], "", 0, None):
            self.manifest["guides"][0]["media_files"] = value
            for operation in (inspect_saved_capture, convert_manifest):
                with self.subTest(value=value, operation=operation.__name__):
                    with self.assertRaises(SourceCaptureError):
                        operation(self.manifest, root=self.root)

    def test_saved_source_inventory_rejects_missing_pages_and_unverified_rights(self):
        self.manifest["guides"][0]["pages"] = ["two.html", "one.html"]
        with self.assertRaisesRegex(SourceCaptureError, "missing/duplicate/reordered"):
            inspect_saved_capture(self.manifest, root=self.root)
        self.manifest["guides"][0]["pages"] = ["one.html"]
        with self.assertRaisesRegex(SourceCaptureError, "incomplete paginated capture"):
            inspect_saved_capture(self.manifest, root=self.root)
        self.manifest["rights_verified"] = False
        with self.assertRaisesRegex(SourceCaptureError, "rights/reference"):
            inspect_saved_capture(self.manifest, root=self.root)


    def test_explicit_ganymede_prerequisites_appear_as_typed_gates(self):
        # Fictional text with the actual typed Ganymède source DOM grammar.
        page = """<article id="step-1"><h2>Step 1 [25,-4]</h2>
        <div class="guide-content">
         <p>Il est nécessaire d'être niveau 60 pour terminer ce parcours.</p>
         <p>Vous devriez avoir fait le guide
          <a href="https://ganymede-app.com/guides/3">
           <span data-type="guide-step" guideid="3" stepnumber="1"
           >[GP4] Guide de départ</span></a>
          et particulièrement les quêtes suivantes :</p><p></p>
         <ul data-type="taskList">
           <li data-checked="false"><div><p><a href="https://dofusdb.fr/fr/database/quest/827">
             <span data-type="custom-tag" type="quest" dofusdbid="827"
             ><img alt="quest" src="https://example.org/quest.png">Première quête</span>
           </a></p></div></li>
           <li data-checked="false"><div><p><a href="https://dofusdb.fr/fr/database/quest/2193">
             <span data-type="custom-tag" type="quest" dofusdbid="2193"
             ><img alt="quest" src="https://example.org/quest.png">Deuxième quête</span>
           </a></p></div></li>
         </ul>
         <p>Instructions suivantes.</p>
        </div></article>"""
        stage = extract_saved_html(page)[0]["step"]
        gates = stage["prerequisites"]
        self.assertEqual(len(gates), 4)
        self.assertEqual([gate.get("quest_id") for gate in gates], [None, None, 827, 2193])
        self.assertEqual(gates[1]["guide_id"], 3)
        from app.modules.encyclopedia.services.guide_shared_route_contract import (
            project_authorized_guide,
        )
        route = project_authorized_guide({
            "guide_id": "fictional", "title": "Fictional",
            "steps": [stage],
        })
        self.assertEqual(route["steps"][0]["hard_runtime_gates"], gates)
        self.assertEqual(stage["actions"][0]["rich_blocks"][-1]["runs"][0]["text"],
                         "Instructions suivantes.")

    def test_mixed_or_malformed_level_rows_remain_in_route(self):
        for mixed in (
            "Il est nécessaire d'être niveau 60. Affrontez "
            '<span data-type="custom-tag" type="monster" dofusdbid="44">Monstre</span>.',
            "It is necessary to be level 60, then fight the monster.",
            "Il est nécessaire d'être niveau inconnu.",
            "Il est nécessaire d'être niveau 60 avant de traverser la salle.",
            "Il est nécessaire d'être niveau 60 pour combattre le monstre.",
            "Il est nécessaire d'être niveau 60 ou 80.",
            "Il est nécessaire d'être niveau 60. Vous devez ouvrir le coffre.",
            "It is necessary to be level 60 before opening the chest.",
            "It is necessary to be level 60. You must open the chest.",
        ):
            with self.subTest(mixed=mixed):
                page = (
                    '<article id="step-1"><h2>Step 1 [1,1]</h2>'
                    '<div class="guide-content">'
                    "<p>Il est nécessaire d'être niveau 50 pour finir ce guide.</p>"
                    f"<p>{mixed}</p><p>Continuez.</p></div></article>"
                )
                step = extract_saved_html(page)[0]["step"]
                self.assertEqual(step["prerequisites"], [{
                    "name": "Il est nécessaire d'être niveau 50 pour finir ce guide.",
                    "source_kind": "explicit_level_requirement",
                }])
                self.assertEqual(step["prerequisite_block_indexes"], [0])
                self.assertEqual(len(step["actions"][0]["rich_blocks"]), 3)
                from app.modules.encyclopedia.services.guide_shared_route_contract import (
                    project_authorized_guide,
                )
                guide = {"guide_id": "fictional", "title": "Fixture", "steps": [step]}
                assert_source_fidelity(guide, project_authorized_guide(guide))

    def test_standalone_explicit_quest_prerequisites_move_to_dedicated_panel(self):
        page = """<article id="step-1"><h2>Step 1 [1,1]</h2>
        <div class="guide-content">
        <p>Vous devez avoir terminé les quêtes suivantes :</p><p></p>
        <ul data-type="taskList"><li data-checked="false"><p>
        <span data-type="custom-tag" type="quest" dofusdbid="827">Quête A</span>
        </p></li></ul><p>Continuez.</p></div></article>"""
        step = extract_saved_html(page)[0]["step"]
        self.assertEqual([g["quest_id"] for g in step["prerequisites"]], [827])
        self.assertEqual(step["prerequisite_block_indexes"], [0, 1])
        guide = {"guide_id": "fictional", "title": "Fixture", "steps": [step]}
        from app.modules.encyclopedia.services.guide_shared_route_contract import (
            project_authorized_guide,
        )
        route = project_authorized_guide(guide)
        self.assertEqual(route["steps"][0]["manual_prerequisite_block_indexes"], [0, 1])
        assert_source_fidelity(guide, route)

    def test_standalone_mixed_prerequisites_do_not_hide_combat(self):
        page = """<article id="step-1"><h2>Step 1 [1,1]</h2>
        <div class="guide-content">
        <p>Vous devez avoir terminé les quêtes suivantes :</p>
        <ul data-type="taskList">
        <li data-checked="false"><p><span data-type="custom-tag" type="quest"
        dofusdbid="827">Quête A</span></p></li>
        <li data-checked="false"><p>Affrontez <span data-type="custom-tag"
        type="monster" dofusdbid="44">Monstre</span></p></li>
        </ul><p>Continuez.</p></div></article>"""
        step = extract_saved_html(page)[0]["step"]
        self.assertEqual([g["quest_id"] for g in step["prerequisites"]], [827])
        self.assertNotIn("prerequisite_block_indexes", step)
        self.assertEqual(len(step["actions"][0]["rich_blocks"][1]["items"]), 2)

    def test_rewards_and_item_usage_are_not_preparation(self):
        for instruction in (
            "Vous recevrez 2 ", "Récompenses : 2 ", "Donnez 2 ",
            "Utilisez 2 ", "You will receive 2 ",
        ):
            with self.subTest(instruction=instruction):
                page = (
                    '<article id="step-1"><h2>Step 1 [1,1]</h2>'
                    '<div class="guide-content"><p>Prévoyez les ressources suivantes :</p>'
                    '<p>1 <span data-type="custom-tag" type="item" dofusdbid="44">Objet</span></p>'
                    f'<p>{instruction}<span data-type="custom-tag" type="item" '
                    'dofusdbid="55">Autre objet</span></p></div></article>'
                )
                step = extract_saved_html(page)[0]["step"]
                self.assertEqual(step["preparation_block_indexes"], [0, 1])
                self.assertEqual(len(step["actions"][0]["rich_blocks"]), 3)

    def test_mixed_material_checklist_keeps_later_gameplay_in_route(self):
        for instruction in ("Donnez 2 ", "Utilisez 2 ", "Vous recevrez 2 ",
                            "Give 2 ", "You will receive 2 "):
            with self.subTest(instruction=instruction):
                page = (
                    '<article id="step-1"><h2>Step 1 [1,1]</h2>'
                    '<div class="guide-content"><p>Prévoyez les ressources suivantes :</p>'
                    '<p>1 <span data-type="custom-tag" type="item" dofusdbid="44">Objet</span></p>'
                    '<ul data-type="taskList"><li data-checked="false"><p>3 '
                    '<span data-type="custom-tag" type="item" dofusdbid="55">Objet A</span></p></li>'
                    f'<li data-checked="false"><p>{instruction}'
                    '<span data-type="custom-tag" type="item" dofusdbid="66">Objet B</span>'
                    '</p></li></ul><p>Continuez.</p></div></article>'
                )
                step = extract_saved_html(page)[0]["step"]
                self.assertEqual(step["preparation_block_indexes"], [0, 1])
                blocks = step["actions"][0]["rich_blocks"]
                self.assertEqual(len(blocks[2]["items"]), 2)
                self.assertIn(instruction.strip(), blocks[2]["items"][1]["text"])

    def test_quest_action_after_preparation_remains_in_route(self):
        page = """<article id="step-1"><h2>Step 1 [1,1]</h2>
        <div class="guide-content"><p>Prévoyez les ressources suivantes :</p>
        <p>Quête A :</p>
        <p>2 <span data-type="custom-tag" type="item" dofusdbid="44">Objet</span></p>
        <p>Lancez la quête <span data-type="custom-tag" type="quest"
        dofusdbid="827">Quête A</span>.</p>
        <p>Continuez.</p></div></article>"""
        step = extract_saved_html(page)[0]["step"]
        self.assertEqual(step["preparation_block_indexes"], [0, 1, 2])
        self.assertNotIn("prerequisites", step)
        guide = {"guide_id": "fictional", "title": "Fixture", "steps": [step]}
        from app.modules.encyclopedia.services.guide_shared_route_contract import (
            project_authorized_guide,
        )
        assert_source_fidelity(guide, project_authorized_guide(guide))

    def test_material_intro_with_gameplay_remains_in_route(self):
        for intro in (
            "Prévoyez les ressources suivantes, puis parlez au garde.",
            "Prepare the following items, then open the gate.",
            "Prévoyez les ressources suivantes :<br>Parlez au garde.",
            (
                'Prévoyez les ressources suivantes pour le '
                '<span data-type="custom-tag" type="npc" dofusdbid="44">Garde</span>.'
            ),
        ):
            with self.subTest(intro=intro):
                page = f"""<article id="step-1"><h2>Step 1 [1,1]</h2>
                <div class="guide-content"><p>{intro}</p>
                <p>2 <span data-type="custom-tag" type="item" dofusdbid="55">Objet</span></p>
                <p>Continuez.</p></div></article>"""
                step = extract_saved_html(page)[0]["step"]
                self.assertEqual(step["preparation_block_indexes"], [1])
                self.assertEqual(len(step["actions"][0]["rich_blocks"]), 3)

    def test_unrelated_checklist_is_not_mislabeled_prerequisite(self):
        page = """<article id="step-1"><h2>Step 1 [1,1]</h2>
        <div class="guide-content"><p>Parlez au PNJ.</p>
        <ul data-type="taskList"><li data-checked="false"><div><p>
          <span data-type="custom-tag" type="quest" dofusdbid="827">
            <img alt="quest" src="https://example.org/i.png">Quête ordinaire
          </span></p></div></li></ul></div></article>"""
        self.assertNotIn("prerequisites", extract_saved_html(page)[0]["step"])


    def test_cawotte_prerequisites_are_indexed_out_of_route_not_deleted(self):
        # Exact structural pattern from the French Wabbit/Cawotte source.
        page = """<article id="step-1"><h2>Step 1 [25,-4]</h2>
          <div class="guide-content">
          <p>Ce guide permet l'obtention d'un dofus fictif.</p>
          <p>Il est nécessaire d'être niveau 60 pour finir ce guide.</p>
          <p>Une information de trajet à conserver.</p>
          <p>Vous devriez avoir fait le guide
          <a href="/guides/3"><span data-type="guide-step" guideid="3">
            Guide de départ</span></a> et particulièrement les quêtes suivantes :</p>
          <ul data-type="taskList">
            <li data-checked="false"><div><p><span data-type="custom-tag"
              type="quest" dofusdbid="827"><img alt="quest" src="https://example.org/q.png"
              >Quête préalable</span></p></div></li>
          </ul>
          <p>Continuer ensuite jusqu'au prochain PNJ.</p>
          </div></article>"""
        captured = extract_saved_html(page)[0]["step"]
        self.assertEqual(captured["prerequisite_block_indexes"], [1, 3, 4])
        from app.modules.encyclopedia.services.guide_shared_route_contract import (
            project_authorized_guide,
        )
        route = project_authorized_guide({
            "guide_id": "fictional", "title": "Fictional",
            "steps": [captured],
        })
        card = route["steps"][0]
        self.assertEqual(card["manual_prerequisite_block_indexes"], [1, 3, 4])
        self.assertEqual(len(card["hard_runtime_gates"]), 3)
        self.assertEqual(
            len(card["manual_runtime_metadata"]["source_step"]["actions"][0]["rich_blocks"]), 6
        )


    def test_explicit_authored_material_section_moves_to_prepare_only(self):
        """The material declaration and item links move, travel stays."""
        html = """<article id="step-1"><h2>Step 1 [25,-4]</h2>
        <div class="guide-content">
        <p>Prévoyez les ressources suivantes :</p>
        <p>Art gastronomique:</p>
        <p>1 <a href="https://example.org/item/1">
          <span data-type="custom-tag" type="item" dofusdbid="1">
          <img alt="item" src="https://example.org/i.png">Cawotte</span></a>
          (droppable plus tard)</p>
        <p>Si vous voulez obtenir le sort, prévoyez 100 Cawotte plus tard.</p>
        <p>Ensuite allez en [24,-3] [zaap:25,-4]</p>
        <p>Parlez au PNJ du village.</p>
        </div></article>"""
        step = extract_saved_html(html)[0]["step"]
        self.assertEqual(step["preparation_block_indexes"], [0, 1, 2, 3])
        self.assertNotIn("prerequisite_block_indexes", step)
        from app.modules.encyclopedia.services.guide_shared_route_contract import (
            project_authorized_guide, assert_source_fidelity,
        )
        guide = {"guide_id": "fictional", "title": "Fixture", "steps": [step]}
        projected = project_authorized_guide(guide)
        assert_source_fidelity(guide, projected)
        self.assertEqual(projected["steps"][0]["manual_preparation_block_indexes"],
                         [0, 1, 2, 3])
        original = projected["steps"][0]["manual_runtime_metadata"]["source_step"]
        self.assertEqual(original["actions"][0]["rich_blocks"][4]["runs"][0]["text"],
                         "Ensuite allez en [24,-3] [zaap:25,-4]")

    def test_equipment_before_ensuite_keeps_dialogue_in_route(self):
        html = """<article id="step-1"><h2>Step 1 [23,-4]</h2>
        <div class="guide-content">
          <p>Parlez au PNJ puis revenez.</p>
          <p>Vérifiez que vous avez les équipements ci-dessous :</p>
          <p>1 <span data-type="custom-tag" type="equipment" dofusdbid="19">
             Couronne du Wa Wabbit</span></p>
          <p>1 <span data-type="custom-tag" type="equipment" dofusdbid="18">
             Bâton du Wa Wabbit</span></p>
          <p>Astuce : prévoyez une cape pour chaque personnage.</p>
          <p>Ensuite allez en [28,-12].</p>
        </div></article>"""
        step = extract_saved_html(html)[0]["step"]
        self.assertEqual(step["preparation_block_indexes"], [1, 2, 3, 4])
        self.assertEqual(len(step["actions"][0]["rich_blocks"]), 6)

    def test_party_gate_keeps_remainder_as_route_action(self):
        html = """<article id="step-1"><h2>Step 1 [22,-10]</h2>
        <div class="guide-content">
        <p>Prévoyez l'aide de <span style="color: rgb(255, 255, 0);">
        3</span> personnages, placez les comme ci-dessous :</p>
        <p>Une fois la grille ouverte, traversez-la.</p>
        </div></article>"""
        step = extract_saved_html(html)[0]["step"]
        lead = step["prerequisite_inline_leads"][0]
        self.assertEqual(lead["block_index"], 0)
        self.assertTrue(lead["prefix"].endswith(", "))
        self.assertEqual(step["prerequisites"][0]["party_size"], 3)
        original = "".join(
            run["text"] for run in step["actions"][0]["rich_blocks"][0]["runs"]
        )
        self.assertTrue(original.startswith(lead["prefix"]))
        self.assertIn("placez les comme ci-dessous", original[len(lead["prefix"]):])
        from app.modules.encyclopedia.services.guide_shared_route_contract import (
            project_authorized_guide, assert_source_fidelity,
        )
        guide = {"guide_id": "party-fixture", "title": "Party",
                 "steps": [step]}
        assert_source_fidelity(guide, project_authorized_guide(guide))

    def test_combat_after_materials_without_transition_stays_in_route(self):
        page = """<article id="step-1"><h2>Step 1 [1,1]</h2>
        <div class="guide-content"><p>Prévoyez les ressources suivantes :</p>
        <p>2 <span data-type="custom-tag" type="item" dofusdbid="44">Objet</span></p>
        <p>Affrontez <span data-type="custom-tag" type="monster" dofusdbid="44">Monstre</span>.</p>
        <p>Parlez au PNJ.</p></div></article>"""
        step = extract_saved_html(page)[0]["step"]
        self.assertEqual(step["preparation_block_indexes"], [0, 1])
        self.assertNotIn("prerequisites", step)
        self.assertEqual(len(step["actions"][0]["rich_blocks"]), 4)

    def test_mixed_prerequisite_checklist_keeps_combat_in_route(self):
        page = """<article id="step-1"><h2>Step 1 [1,1]</h2>
        <div class="guide-content">
        <p>Vous devriez avoir fait le guide <a href="/guides/3">
        <span data-type="guide-step" guideid="3">Guide</span></a>
        et particulièrement les quêtes suivantes :</p>
        <ul data-type="taskList">
        <li data-checked="false"><p><span data-type="custom-tag" type="quest"
        dofusdbid="827">Quête préalable</span></p></li>
        <li data-checked="false"><p>Affrontez <span data-type="custom-tag"
        type="monster" dofusdbid="827">Monstre</span>{condition}</p></li>
        </ul><p>Continuez.</p></div></article>"""
        for condition in ("", " si vous choisissez ce détour"):
            with self.subTest(condition=condition):
                step = extract_saved_html(
                    page.format(condition=condition), require_structured_prerequisites=True,
                )[0]["step"]
                self.assertEqual(step["prerequisite_block_indexes"], [0])
                self.assertEqual([g.get("quest_id") for g in step["prerequisites"]], [None, 827])
                rows = step["actions"][0]["rich_blocks"][1]["items"]
                self.assertEqual(len(rows), 2)
                self.assertEqual(rows[1]["text"], "Affrontez Monstre" + condition)

    def test_mixed_quest_and_monster_entry_never_creates_a_hard_gate(self):
        page = """<article id="step-1"><h2>Step 1 [1,1]</h2>
        <div class="guide-content">
        <p>Vous devriez avoir fait le guide <a href="/guides/3">
        <span data-type="guide-step" guideid="3">Guide</span></a>
        et particulièrement les quêtes suivantes :</p>
        <ul data-type="taskList">
        <li data-checked="false"><p><span data-type="custom-tag" type="quest"
        dofusdbid="827">Quête</span> : affrontez <span data-type="custom-tag"
        type="monster" dofusdbid="827">Monstre</span></p></li>
        </ul></div></article>"""
        step = extract_saved_html(page)[0]["step"]
        self.assertEqual([g["source_kind"] for g in step["prerequisites"]],
                         ["guide_dependency"])
        self.assertEqual(step["prerequisite_block_indexes"], [0])

    def test_guide_dependency_does_not_hide_unidentified_prior_rows(self):
        page = """<article id="step-1"><h2>Step 1 [1,1]</h2>
        <div class="guide-content">
        <p>Vous devriez avoir fait le guide <a href="/guides/3">
        <span data-type="guide-step" guideid="3">Guide A</span></a>.</p>
        <p>Vous devez avoir terminé une quête non identifiée.</p>
        <p>Vous devriez avoir fait le guide <a href="/guides/4">
        <span data-type="guide-step" guideid="4">Guide B</span></a>,
        puis parlez au garde.</p>
        <p>Continuez.</p></div></article>"""
        step = extract_saved_html(page)[0]["step"]
        self.assertEqual(step["prerequisites"], [{
            "name": "Guide à terminer : Guide A", "guide_id": 3,
            "source_kind": "guide_dependency",
        }])
        self.assertEqual(step["prerequisite_block_indexes"], [0])
        self.assertEqual(len(step["actions"][0]["rich_blocks"]), 4)
        guide = {"guide_id": "fictional", "title": "Fixture", "steps": [step]}
        from app.modules.encyclopedia.services.guide_shared_route_contract import (
            project_authorized_guide,
        )
        assert_source_fidelity(guide, project_authorized_guide(guide))

    def test_alternative_guides_remain_in_route_and_block_complete_export(self):
        first = '<a href="/guides/3"><span data-type="guide-step" guideid="3">Guide A</span></a>'
        second = '<a href="/guides/4"><span data-type="guide-step" guideid="4">Guide B</span></a>'
        for prefix, alternative, expected in (
            ("Vous devez avoir terminé ", " ou ", "Vous devez avoir terminé Guide A ou Guide B."),
            ("You must have completed ", " or ", "You must have completed Guide A or Guide B."),
        ):
            with self.subTest(prefix=prefix):
                page = f"""<article id="step-1"><h2>Step 1 [1,1]</h2>
                <div class="guide-content"><p>{prefix}{first}.</p>
                <p>{prefix}{first}{alternative}{second}.</p><p>Continuez.</p>
                </div></article>"""
                step = extract_saved_html(page)[0]["step"]
                self.assertEqual([gate["guide_id"] for gate in step["prerequisites"]], [3])
                self.assertEqual(step["prerequisite_block_indexes"], [0])
                runs = step["actions"][0]["rich_blocks"][1]["runs"]
                self.assertEqual("".join(run["text"] for run in runs), expected)
                self.assertEqual(
                    [run["href"] for run in runs if "href" in run],
                    ["https://ganymede-app.com/guides/3", "https://ganymede-app.com/guides/4"],
                )
                (self.root / "one.html").write_text(page, encoding="utf-8")
                manifest = copy.deepcopy(self.manifest)
                manifest["complete_single_guide"] = True
                manifest["guides"][0].update(expected_steps=1, pages=["one.html"])
                with self.assertRaisesRegex(SourceCaptureError, "conditional prerequisite"):
                    convert_manifest(manifest, root=self.root, entity_lookups={})

    def test_simple_conditions_preserve_prose_and_block_complete_export(self):
        title = "Si et If"
        link = f'<a href="/guides/3"><span data-type="guide-step" guideid="3">{title}</span></a>'
        for prefix, condition in (
            ("Vous devez avoir terminé ", " si vous choisissez cette option."),
            ("Vous devriez avoir terminé ", " si vous choisissez cette option."),
            ("You must have completed ", " if you choose this option."),
        ):
            with self.subTest(prefix=prefix):
                page = (
                    '<article id="step-1"><h2>Step 1 [1,1]</h2><div class="guide-content">'
                    f"<p>{prefix}{link}{condition}</p><p>Continuez.</p></div></article>"
                )
                step = extract_saved_html(page)[0]["step"]
                self.assertFalse(step.get("prerequisites"))
                self.assertFalse(step.get("prerequisite_block_indexes"))
                runs = step["actions"][0]["rich_blocks"][0]["runs"]
                self.assertEqual("".join(run["text"] for run in runs), prefix + title + condition)
                self.assertIn("https://ganymede-app.com/guides/3", [run.get("href") for run in runs])

                direct = extract_saved_html(page.replace(condition, "."))[0]["step"]
                self.assertEqual([gate["guide_id"] for gate in direct["prerequisites"]], [3])
                self.assertEqual(direct["prerequisite_block_indexes"], [0])

                (self.root / "one.html").write_text(page, encoding="utf-8")
                manifest = copy.deepcopy(self.manifest)
                manifest["complete_single_guide"] = True
                manifest["guides"][0].update(expected_steps=1, pages=["one.html"])
                with self.assertRaisesRegex(SourceCaptureError, "conditional prerequisite"):
                    convert_manifest(manifest, root=self.root, entity_lookups={})

    def test_linked_condition_is_not_a_guide_title_even_with_same_href(self):
        title = "Si et If"
        for prefix, condition in (
            ("Vous devez avoir terminé ", "si vous choisissez cette option"),
            ("You must have completed ", "if you choose this option"),
        ):
            for href in ("/guides/3", "https://example.org/condition"):
                with self.subTest(condition=condition, href=href):
                    link = (f'<a href="/guides/3"><span data-type="guide-step" guideid="3">'
                            f'{title}</span></a>')
                    page = (
                        '<article id="step-1"><h2>Step 1 [1,1]</h2><div class="guide-content">'
                        f'<p>{prefix}{link}.</p>'
                        f'<p>{prefix}{link} <a href="{href}">{condition}</a>.</p>'
                        '</div></article>'
                    )
                    preview = extract_saved_html(page)[0]["step"]
                    self.assertEqual([gate["guide_id"] for gate in preview["prerequisites"]], [3])
                    self.assertEqual(preview["prerequisite_block_indexes"], [0])
                    runs = preview["actions"][0]["rich_blocks"][1]["runs"]
                    self.assertEqual("".join(run["text"] for run in runs),
                                     prefix + title + " " + condition + ".")
                    with self.assertRaisesRegex(SourceCaptureError, "conditional prerequisite"):
                        extract_saved_html(page, require_structured_prerequisites=True)

    def test_linked_condition_in_quest_checklist_is_not_hidden_by_hyperlink(self):
        page = """<article id="step-1"><h2>Step 1 [1,1]</h2>
        <div class="guide-content">
        <p>Vous devez avoir terminé les quêtes suivantes :</p>
        <ul data-type="taskList">
        <li data-checked="false"><p><span data-type="custom-tag" type="quest"
        dofusdbid="827">Si et If</span> <a href="https://example.org/condition">si nécessaire</a></p></li>
        <li data-checked="false"><p><span data-type="custom-tag" type="quest"
        dofusdbid="828">Quête B</span></p></li>
        </ul></div></article>"""
        preview = extract_saved_html(page)[0]["step"]
        self.assertEqual([gate["quest_id"] for gate in preview["prerequisites"]], [828])
        self.assertNotIn("prerequisite_block_indexes", preview)
        self.assertEqual(" ".join(preview["actions"][0]["rich_blocks"][1]["items"][0]["text"].split()),
                         "Si et If si nécessaire")
        with self.assertRaisesRegex(SourceCaptureError, "conditional prerequisite"):
            extract_saved_html(page, require_structured_prerequisites=True)

    def test_gameplay_after_line_break_does_not_create_guide_gate(self):
        link = '<a href="/guides/3"><span data-type="guide-step" guideid="3">Guide A</span></a>'
        for prefix, action in (
            ("Vous devez avoir terminé ", "Parlez au garde."),
            ("You must have completed ", "Talk to the guard."),
        ):
            with self.subTest(action=action):
                page = (
                    '<article id="step-1"><h2>Step 1 [1,1]</h2><div class="guide-content">'
                    f"<p>{prefix}{link}<br>{action}</p></div></article>"
                )
                step = extract_saved_html(page, require_structured_prerequisites=True)[0]["step"]
                self.assertNotIn("prerequisites", step)
                self.assertNotIn("prerequisite_block_indexes", step)
                runs = step["actions"][0]["rich_blocks"][0]["runs"]
                self.assertEqual("".join(run["text"] for run in runs), prefix + "Guide A\n" + action)

    def test_plain_link_to_same_guide_stays_in_route(self):
        from app.modules.encyclopedia.services.guide_shared_route_contract import project_authorized_guide
        from app.modules.encyclopedia.services.guide_source_reading_pages import authored_reading_blocks

        page = """<article id="step-1"><h2>Step 1 [1,1]</h2><div class="guide-content">
        <p>You must have completed <a href="/guides/3">
          <span data-type="guide-step" guideid="3">Guide A</span></a>.</p>
        <p>You must have completed <a href="/guides/3">Guide A</a>.</p>
        <p>Keep going.</p></div></article>"""
        step = extract_saved_html(page, require_structured_prerequisites=True)[0]["step"]
        self.assertEqual([gate["guide_id"] for gate in step["prerequisites"]], [3])
        self.assertEqual(step["prerequisite_block_indexes"], [0])
        guide = {"guide_id": "fictional", "title": "Fixture", "steps": [step]}
        route = project_authorized_guide(guide)
        assert_source_fidelity(guide, route)
        self.assertEqual(
            [row["source_block_index"] for row in authored_reading_blocks(route["steps"])],
            [None, 1, 2],
        )

    def test_checklist_alternatives_do_not_become_individual_prerequisites(self):
        checklist = """
        <ul data-type="taskList">
          <li data-checked="false"><p><span data-type="custom-tag" type="quest"
            dofusdbid="827">Quête A</span></p></li>
          <li data-checked="false"><p><span data-type="custom-tag" type="quest"
            dofusdbid="828">Quête B</span></p></li>
        </ul>
        """
        for lead in (
            "Vous devez avoir terminé au moins une des quêtes suivantes :",
            "You must have completed one of the following quests:",
        ):
            with self.subTest(lead=lead):
                page = f"""<article id="step-1"><h2>Step 1 [1,1]</h2>
                <div class="guide-content"><p>{lead}</p>{checklist}</div></article>"""
                step = extract_saved_html(page)[0]["step"]
                self.assertNotIn("prerequisites", step)
                self.assertNotIn("prerequisite_block_indexes", step)
                rows = step["actions"][0]["rich_blocks"][1]["items"]
                self.assertEqual([row["text"] for row in rows], ["Quête A", "Quête B"])

    def test_strict_prerequisite_checklist_rejects_an_alternative_entry(self):
        for lead, alternative in (
            ("Vous devez avoir terminé les quêtes suivantes :", "ou"),
            ("You must have completed the following quests:", "or"),
        ):
            with self.subTest(alternative=alternative):
                page = f"""<article id="step-1"><h2>Step 1 [1,1]</h2>
                <div class="guide-content">
                <p>{lead}</p><ul data-type="taskList">
                <li data-checked="false"><p><span data-type="custom-tag"
                type="quest" dofusdbid="827">Quête A</span> {alternative}
                <span data-type="custom-tag" type="quest" dofusdbid="828">Quête B</span></p></li>
                <li data-checked="false"><p><span data-type="custom-tag" type="quest"
                dofusdbid="829">Quête C</span></p></li>
                </ul></div></article>"""
                preview = extract_saved_html(page)[0]["step"]
                self.assertEqual([gate["quest_id"] for gate in preview["prerequisites"]], [829])
                self.assertNotIn("prerequisite_block_indexes", preview)
                rows = preview["actions"][0]["rich_blocks"][1]["items"]
                self.assertEqual(
                    [" ".join(row["text"].split()) for row in rows],
                    [f"Quête A {alternative} Quête B", "Quête C"],
                )
                with self.assertRaisesRegex(SourceCaptureError, "conditional prerequisite"):
                    extract_saved_html(page, require_structured_prerequisites=True)

    def test_guide_prerequisite_requires_consistent_typed_identity_and_link(self):
        for guide_id, href in (
            ("3", "/guides/4"), ("3", "/guides/30"),
            ("3", "/guides/3/../4"),
            ("3", "https://example.org/guides/3"), ("3", ""),
            ("3", "https://ganymede-app.com:8443/guides/3"),
            ("bad", "/guides/3"), ("0", "/guides/0"),
        ):
            with self.subTest(guide_id=guide_id, href=href):
                page = f"""<article id="step-1"><h2>Step 1 [1,1]</h2>
                <div class="guide-content"><p>Vous devriez avoir fait le guide
                <a href="{href}"><span data-type="guide-step"
                guideid="{guide_id}">Guide A</span></a>.</p>
                <p>Continuez.</p></div></article>"""
                with self.assertRaisesRegex(SourceCaptureError, "typed guide prerequisite"):
                    extract_saved_html(page)
        page = """<article id="step-1"><h2>Step 1 [1,1]</h2>
        <div class="guide-content"><p>Vous devriez avoir fait le guide
        <a href="/guides/3?page=1&amp;stepsPerPage=1"><span data-type="guide-step"
        guideid="3">Guide A</span></a>.</p><p>Continuez.</p></div></article>"""
        step = extract_saved_html(page)[0]["step"]
        self.assertEqual(step["prerequisites"][0]["guide_id"], 3)
        self.assertEqual(step["prerequisite_block_indexes"], [0])

    def test_mixed_prior_list_intro_does_not_create_quest_gates(self):
        page = """<article id="step-1"><h2>Step 1 [1,1]</h2>
        <div class="guide-content">
        <p>Vous devez avoir terminé les quêtes suivantes, puis parlez au garde :</p>
        <ul data-type="taskList"><li data-checked="false"><p>
        <span data-type="custom-tag" type="quest" dofusdbid="827">Quête A</span>
        </p></li></ul></div></article>"""
        step = extract_saved_html(page)[0]["step"]
        self.assertNotIn("prerequisites", step)
        self.assertNotIn("prerequisite_block_indexes", step)
        self.assertEqual(len(step["actions"][0]["rich_blocks"]), 2)

    def test_direct_quest_prerequisite_and_mixed_quest_instructions(self):
        page = """<article id="step-1"><h2>Step 1 [1,1]</h2>
        <div class="guide-content">
        <p>Vous devez avoir terminé la quête
        <span data-type="custom-tag" type="quest" dofusdbid="827">Quête A</span>.</p>
        <p>Vous devez avoir terminé la quête
        <span data-type="custom-tag" type="quest" dofusdbid="828">Quête B</span>,
        puis parlez au garde.</p>
        <p>Vous devez avoir terminé les quêtes suivantes :</p>
        <ul data-type="taskList">
        <li data-checked="false"><p><span data-type="custom-tag" type="quest"
        dofusdbid="829">Quête C</span></p></li>
        <li data-checked="false"><p>Parlez au garde pour lancer
        <span data-type="custom-tag" type="quest" dofusdbid="830">Quête D</span>.</p></li>
        </ul></div></article>"""
        step = extract_saved_html(page)[0]["step"]
        self.assertEqual([g["quest_id"] for g in step["prerequisites"]], [827, 829])
        self.assertEqual(step["prerequisite_block_indexes"], [0])
        guide = {"guide_id": "fictional", "title": "Fixture", "steps": [step]}
        from app.modules.encyclopedia.services.guide_shared_route_contract import (
            project_authorized_guide,
        )
        assert_source_fidelity(guide, project_authorized_guide(guide))

    def test_material_section_does_not_hide_mixed_route_or_untyped_combat(self):
        for instruction in ("2 Objet puis donnez-le au garde.",
                            "Récupérez la clé au sol.",
                            "Cliquez sur le levier.",
                            "Inspectez le coffre du village.",
                            "Retournez au village.",
                            "Terminez la quête.",
                            "Collect the object.",
                            "Return to the village.",
                            "Complete the quest.",
                            "Vous devez traverser la salle.",
                            "Il faut ouvrir le coffre.",
                            "Vous devrez inspecter le coffre.",
                            "Vous devez d’abord activer le levier.",
                            "You must open the chest.",
                            "You need to return to the village.",
                            "You have to cross the room.",
                            "You will need to activate the lever.",
                            "You must first talk to the guard.",
                            "Continue through the door.",
                            "Empruntez le passage.",
                            "Franchissez la porte.",
                            "Poursuivez vers la salle.",
                            "Il faudra ouvrir le coffre.",
                            "Vous devez maintenant ouvrir le coffre.",
                            "You must now open the chest.",
                            "Head to the next room.",
                            "Walk to the next room.",
                            "2 Objet, puis continuez vers la salle.",
                            "2 Objet, puis empruntez le passage."):
            with self.subTest(instruction=instruction):
                page = (
                    '<article id="step-1"><h2>Step 1 [1,1]</h2>'
                    '<div class="guide-content"><p>Prévoyez les ressources suivantes :</p>'
                    '<p>1 <span data-type="custom-tag" type="item" dofusdbid="44">Objet</span></p>'
                    f'<p>{instruction}</p><p>Continuez.</p></div></article>'
                )
                step = extract_saved_html(page)[0]["step"]
                self.assertEqual(step["preparation_block_indexes"], [0, 1])
                self.assertEqual(step["actions"][0]["rich_blocks"][2]["runs"][0]["text"],
                                 instruction)

    def test_material_modal_actions_and_context_preserve_section_placement(self):
        for instruction in ("Vous devez ouvrir le coffre.",
                            "You must first talk to the guard.",
                            "Vous devez maintenant ouvrir le coffre.",
                            "You must now open the chest.",
                            "Empruntez le passage.",
                            "Continuez vers la salle."):
            with self.subTest(instruction=instruction):
                page = (
                    '<article id="step-1"><h2>Step 1 [1,1]</h2>'
                    '<div class="guide-content"><p>Prévoyez les ressources suivantes :</p>'
                    '<p>1 <span data-type="custom-tag" type="item" dofusdbid="44">Objet</span></p>'
                    '<p>Vous devez avoir ces ressources en inventaire.</p>'
                    '<p>You must have these materials.</p>'
                    f'<p>{instruction}</p>'
                    '<p>Prévoyez 2 <span data-type="custom-tag" type="item" dofusdbid="44">Objet</span>'
                    f', puis {instruction}</p></div></article>'
                )
                step = extract_saved_html(page)[0]["step"]
                self.assertEqual(step["preparation_block_indexes"], [0, 1, 2, 3])
                guide = {"guide_id": "fictional", "title": "Fixture", "steps": [step]}
                from app.modules.encyclopedia.services.guide_shared_route_contract import (
                    project_authorized_guide,
                )
                from app.modules.encyclopedia.services.guide_source_reading_pages import (
                    authored_reading_blocks,
                )
                projected = project_authorized_guide(guide)
                assert_source_fidelity(guide, projected)
                self.assertEqual([entry["source_block_index"] for entry in
                                  authored_reading_blocks(projected["steps"])], [None, 4, 5])

    def test_standalone_level_gate_variants_stay_in_prerequisites(self):
        for gate in ("Il est nécessaire d'être niveau 60.",
                     "Il est nécessaire d'être niveau 60 pour terminer ce parcours.",
                     "It is necessary to be level 60 to complete this guide.",
                     "It is necessary to be level 60 or higher."):
            with self.subTest(gate=gate):
                page = (
                    '<article id="step-1"><h2>Step 1 [1,1]</h2>'
                    f'<div class="guide-content"><p>{gate}</p>'
                    '<p>Continuez.</p></div></article>'
                )
                step = extract_saved_html(page)[0]["step"]
                self.assertEqual(step["prerequisites"], [{
                    "name": gate, "source_kind": "explicit_level_requirement",
                }])
                self.assertEqual(step["prerequisite_block_indexes"], [0])

    def test_direct_typed_preparation_aggregates_without_moving_gameplay(self):
        from app.modules.encyclopedia.services.guide_shared_route_contract import (
            project_authorized_guide,
        )
        from app.modules.encyclopedia.services.guide_source_preparation_rows import (
            global_source_material_rows,
        )
        from app.modules.encyclopedia.services.guide_source_reading_pages import (
            authored_reading_blocks,
        )
        page = """<article id="step-1"><h2>Step 1 [1,1]</h2>
        <div class="guide-content">
        <p>Prévoyez 2 <span data-type="custom-tag" type="item"
        dofusdbid="44">Objet A</span>.</p>
        <p>Prepare 3 <span data-type="custom-tag" type="item"
        dofusdbid="44">Objet A</span></p>
        <p>Prévoyez 4 <span data-type="custom-tag" type="item"
        dofusdbid="44">Objet A</span>, puis inspectez le coffre.</p>
        <p>Vous recevrez 1 <span data-type="custom-tag" type="item"
        dofusdbid="44">Objet A</span>.</p>
        <p>Donnez 5 <span data-type="custom-tag" type="item"
        dofusdbid="44">Objet A</span>.</p>
        </div></article>"""
        step = extract_saved_html(page)[0]["step"]
        self.assertEqual(step["preparation_block_indexes"], [0, 1])
        self.assertEqual(step["reward_block_indexes"], [3])
        guide = {"guide_id": "fictional", "title": "Fixture", "steps": [step]}
        projected = project_authorized_guide(guide)
        assert_source_fidelity(guide, projected)
        rows = global_source_material_rows(projected["steps"])
        self.assertEqual([(r["item_id"], r["quantity"]) for r in rows], [(44, 5)])
        self.assertEqual([b["source_block_index"] for b in
                          authored_reading_blocks(projected["steps"])], [None, 2, 4])

    def test_material_row_with_gameplay_after_line_break_stays_in_route(self):
        page = """<article id="step-1"><h2>Step 1 [1,1]</h2>
        <div class="guide-content">
        <p>Prévoyez les ressources suivantes :</p>
        <p>1 <span data-type="custom-tag" type="item" dofusdbid="44">Objet A</span></p>
        <p>2 <span data-type="custom-tag" type="item" dofusdbid="55">Objet B</span><br>Donnez-les au garde.</p>
        </div></article>"""
        step = extract_saved_html(page)[0]["step"]
        self.assertEqual(step["preparation_block_indexes"], [0, 1])
        self.assertIn("\nDonnez-les au garde.", "".join(
            run["text"] for run in step["actions"][0]["rich_blocks"][2]["runs"]
        ))

    def test_currency_preparation_preserves_notes_without_fake_item_ids(self):
        from app.modules.encyclopedia.services.guide_shared_route_contract import (
            project_authorized_guide,
        )
        from app.modules.encyclopedia.services.guide_source_preparation_rows import (
            global_source_material_rows, source_preparation_notes,
        )
        from app.modules.encyclopedia.services.guide_source_reading_pages import (
            authored_reading_blocks,
        )
        page = """<article id="step-1"><h2>Step 1 [1,1]</h2>
        <div class="guide-content">
        <p>Prévoyez 2 000 kamas.</p>
        <p>Prévoyez les ressources suivantes :</p>
        <p>1 500 kamas</p>
        <p>Inspectez le coffre du village.</p>
        <p>Apportez 300 kamas puis donnez-les au garde.</p>
        <p>Apportez environ 500 kamas.</p>
        <p>Vous recevrez 800 kamas.</p>
        <p>Continuez.</p>
        </div></article>"""
        step = extract_saved_html(page)[0]["step"]
        self.assertEqual(step["preparation_block_indexes"], [0, 1, 2])
        self.assertEqual(step["reward_block_indexes"], [6])
        guide = {"guide_id": "fictional", "title": "Fixture", "steps": [step]}
        projected = project_authorized_guide(guide)
        assert_source_fidelity(guide, projected)
        cards = projected["steps"]
        self.assertEqual(global_source_material_rows(cards), ())
        notes = source_preparation_notes(cards)
        self.assertEqual(["".join(run["text"] for run in runs) for _, runs in notes],
                         ["Prévoyez 2 000 kamas.", "Prévoyez les ressources suivantes :",
                          "1 500 kamas"])
        self.assertEqual([entry["source_block_index"]
                          for entry in authored_reading_blocks(cards)], [None, 3, 4, 5, 7])

    def test_source_materials_without_typed_link_stay_in_route(self):
        html = """<article id="step-1"><h2>Step 1 [1,1]</h2>
        <div class="guide-content">
         <p>Prévoyez les ressources suivantes :</p>
         <p>Inspectez les ressources au village sans les acheter.</p>
        </div></article>"""
        step = extract_saved_html(html)[0]["step"]
        self.assertNotIn("preparation_block_indexes", step)


    def test_rich_typed_object_id_roundtrip_and_invalid_role_rejected(self):
        html = """<article id="step-1"><h2>Step 1 [1,1]</h2>
        <div class="guide-content"><p>Préparez les objets suivants :</p>
         <p>3 <a href="https://example.org/object/44"><span
          data-type="custom-tag" type="item" dofusdbid="44">Cawotte</span></a></p>
        </div></article>"""
        step = extract_saved_html(html)[0]["step"]
        block = step["actions"][0]["rich_blocks"][1]
        self.assertEqual(block["runs"][-1]["entity_id"], 44)
        from app.modules.encyclopedia.services.guide_shared_route_contract import (
            project_authorized_guide, assert_source_fidelity,
        )
        guide = {"guide_id": "fictional", "title": "Fixture", "steps": [step]}
        result = project_authorized_guide(guide)
        assert_source_fidelity(guide, result)
        self.assertEqual(
            result["steps"][0]["manual_runtime_metadata"]["source_step"]
                ["actions"][0]["rich_blocks"][1]["runs"][-1]["entity_id"], 44
        )
        broken = copy.deepcopy(guide)
        broken["steps"][0]["actions"][0]["rich_blocks"][1]["runs"][-1]["entity_id"] = True
        with self.assertRaises(ValueError):
            project_authorized_guide(broken)


    def test_explicit_entity_ids_survive_capture_and_projection(self):
        from app.modules.encyclopedia.services.guide_shared_route_contract import (
            project_authorized_guide,
        )
        roles = ("quest", "achievement", "npc", "monster", "boss", "item", "equipment")
        for role in roles:
            with self.subTest(role=role):
                html = (
                    '<article id="step-1"><h2>Step 1 [1,1]</h2>'
                    '<div class="guide-content"><p>Action fictive : '
                    f'<span data-type="custom-tag" type="{role}" '
                    'dofusdbid="44">Entité fictive</span></p></div></article>'
                )
                step = extract_saved_html(html)[0]["step"]
                guide = {"guide_id": "fictional", "title": "Fixture", "steps": [step]}
                projected = project_authorized_guide(guide)
                assert_source_fidelity(guide, projected)
                runs = step["actions"][0]["rich_blocks"][0]["runs"]
                typed = next(run for run in runs if run["role"] == role)
                self.assertEqual(typed["entity_id"], 44)
                self.assertNotIn("prerequisites", step)
                self.assertNotIn("preparation_block_indexes", step)
                for invalid_id in ("0", "-1", "abc", "2147483648", "9" * 5000):
                    with self.assertRaises(SourceCaptureError):
                        extract_saved_html(html.replace('dofusdbid="44"', f'dofusdbid="{invalid_id}"'))

    def test_nested_typed_entity_does_not_inherit_parent_id(self):
        html = """<article id="step-1"><h2>Step 1 [1,1]</h2>
        <div class="guide-content"><p>Action fictive :
        <span data-type="custom-tag" type="quest" dofusdbid="44">Quête
        <span data-type="custom-tag" type="npc">PNJ sans ID</span>
        </span></p></div></article>"""
        step = extract_saved_html(html)[0]["step"]
        runs = step["actions"][0]["rich_blocks"][0]["runs"]
        self.assertEqual(next(run for run in runs if run["role"] == "quest")["entity_id"], 44)
        self.assertNotIn("entity_id", next(run for run in runs if run["role"] == "npc"))


    def test_entity_inventory_checks_local_ids_and_reports_unresolved_mentions(self):
        from types import SimpleNamespace

        html = """<article id="step-1"><h2>Step 1 [1,1]</h2>
        <div class="guide-content"><p>
          <span data-type="custom-tag" type="item" dofusdbid="10">Objet fictif</span>
          <span data-type="custom-tag" type="equipment" dofusdbid="11">Autre nom</span>
          <span data-type="custom-tag" type="quest" dofusdbid="827">Quête inconnue</span>
          <span data-type="custom-tag" type="monster" dofusdbid="12">Monstre fictif</span>
          <span data-type="custom-tag" type="npc">PNJ sans ID</span>
          <span data-type="custom-tag" type="item" dofusdbid="0">Objet invalide</span>
        </p></div></article>"""
        (self.root / "one.html").write_text(html, encoding="utf-8")
        records = {10: SimpleNamespace(name="Objet fictif"),
                   11: SimpleNamespace(name="Nom local")}
        inventory = inspect_saved_capture(
            self.manifest, root=self.root,
            entity_lookups={"item": records.get, "equipment": records.get,
                            "quest": lambda _id: None},
        )
        guide = inventory["guides"][0]
        self.assertEqual([row["status"] for row in guide["entity_checks"]], [
            "MATCHED", "NAME_MISMATCH", "UNKNOWN_ID", "UNVERIFIED_ROLE",
            "MISSING_ID", "INVALID_ID",
        ])
        self.assertEqual(guide["unresolved_entities"], 5)
        self.assertTrue(all(row["step"] == 1 for row in guide["entity_checks"]))
        self.assertEqual(guide["entity_checks"][1]["local_name"], "Nom local")
        self.assertFalse(inventory["safe_to_activate"])
        self.assertFalse(inventory["certified"])
        self.assertNotIn("entity_checks", inspect_saved_capture(
            self.manifest, root=self.root)["guides"][0])

    def test_oversized_source_id_does_not_abort_inventory(self):
        from types import SimpleNamespace

        html = (
            '<article id="step-1"><h2>Step 1 [1,1]</h2>'
            '<div class="guide-content"><p>'
            '<span data-type="custom-tag" type="item" dofusdbid="'
            + "9" * 5000
            + '">Objet invalide</span>'
            '<span data-type="custom-tag" type="item" dofusdbid="44">Objet valide</span>'
            '</p></div></article>'
        )
        (self.root / "one.html").write_text(html, encoding="utf-8")
        inventory = inspect_saved_capture(
            self.manifest, root=self.root,
            entity_lookups={"item": {44: SimpleNamespace(name="Objet valide")}.get},
        )
        rows = inventory["guides"][0]["entity_checks"]
        self.assertEqual([row["status"] for row in rows[:2]], ["INVALID_ID", "MATCHED"])
        self.assertIsNone(rows[0]["entity_id"])
        self.assertFalse(inventory["safe_to_activate"])
        with self.assertRaisesRegex(SourceCaptureError, "invalid typed entity ID"):
            extract_saved_html(html)

    def test_production_entity_lookup_uses_typed_canonical_local_sources(self):
        from tools.atlas_guide_html_capture import _local_entity_lookup
        directory = self.root / "local_catalog"
        directory.mkdir()
        languages = directory / "languages"
        languages.mkdir()
        (languages / "fr.json").write_text(json.dumps({
            "entries": {"101": "PNJ fictif", "102": "Monstre fictif"},
        }), encoding="utf-8")
        for filename, name_id in (("npcs.json", 101), ("monsters.json", 102)):
            (directory / filename).write_text(json.dumps({
                "references": {"RefIds": [
                    {"rid": 1, "data": {"id": 44, "nameId": name_id}},
                ]},
            }), encoding="utf-8")
        page = """<article id="step-1"><h2>Step 1 [1,1]</h2>
        <div class="guide-content"><p>Parler au
        <span data-type="custom-tag" type="npc" dofusdbid="44">PNJ fictif</span>
        puis affronter <span data-type="custom-tag" type="monster" dofusdbid="44">Monstre fictif</span>
        et <span data-type="custom-tag" type="boss" dofusdbid="44">Monstre fictif</span>.
        <span data-type="custom-tag" type="npc" dofusdbid="999">PNJ inconnu</span>.
        <span data-type="custom-tag" type="monster" dofusdbid="44">Nom incorrect</span>
        </p></div></article>"""
        (self.root / "one.html").write_text(page, encoding="utf-8")
        with _local_entity_lookup(data_dir=directory,
                                  cache_root=self.root / "offset_cache") as lookups:
            result = inspect_saved_capture(
                self.manifest, root=self.root, entity_lookups=lookups,
            )
        rows = result["guides"][0]["entity_checks"]
        self.assertEqual([row["status"] for row in rows], [
            "MATCHED", "MATCHED", "UNVERIFIED_ROLE", "UNKNOWN_ID", "NAME_MISMATCH",
        ])
        self.assertEqual([row["local_name"] for row in rows[:2]],
                         ["PNJ fictif", "Monstre fictif"])
        self.assertEqual(result["guides"][0]["unresolved_entities"], 3)
        self.assertFalse(result["safe_to_activate"])

    def test_missing_ids_get_only_exact_unique_typed_name_candidates(self):
        from tools.atlas_guide_html_capture import _local_entity_lookup
        directory = self.root / "local_names"
        (directory / "languages").mkdir(parents=True)
        (directory / "languages" / "fr.json").write_text(json.dumps({
            "entries": {"101": "Nom partagé", "102": "Homonyme",
                        "103": "Homonyme", "104": "Nom partagé"},
        }), encoding="utf-8")
        for filename, pairs in (
            ("npcs.json", [(44, 101), (45, 102), (46, 103)]),
            ("monsters.json", [(88, 104)]),
        ):
            (directory / filename).write_text(json.dumps({
                "references": {"RefIds": [
                    {"rid": ident, "data": {"id": ident, "nameId": name_id}}
                    for ident, name_id in pairs
                ]},
            }), encoding="utf-8")
        page = """<article id="step-1"><h2>Step 1 [1,1]</h2>
        <div class="guide-content"><p>
        <span data-type="custom-tag" type="npc">NOM partagé</span>
        <span data-type="custom-tag" type="monster">Nom partagé</span>
        <span data-type="custom-tag" type="npc">Homonyme</span>
        <span data-type="custom-tag" type="npc">Nom</span>
        <span data-type="custom-tag" type="npc" dofusdbid="999">Nom partagé</span>
        <span data-type="custom-tag" type="boss">Nom partagé</span>
        </p></div></article>"""
        (self.root / "one.html").write_text(page, encoding="utf-8")
        # The second fixture uses quest/item tags; this test concerns NPCs and
        # monsters only, so the synthetic manifest intentionally has one page.
        self.manifest["guides"][0]["pages"] = ["one.html"]
        self.manifest["guides"][0]["expected_steps"] = 1
        with _local_entity_lookup(data_dir=directory,
                                  cache_root=self.root / "offset_cache") as lookups:
            result = inspect_saved_capture(
                self.manifest, root=self.root, entity_lookups=lookups,
            )
        rows = result["guides"][0]["entity_checks"]
        self.assertEqual([row["status"] for row in rows], [
            "NAME_CANDIDATE", "NAME_CANDIDATE", "AMBIGUOUS_NAME",
            "UNKNOWN_NAME", "UNKNOWN_ID", "LOOKUP_FAILED",
        ])
        self.assertEqual([row["candidate_entity_id"] for row in rows[:2]], [44, 88])
        self.assertIsNone(rows[0]["entity_id"])
        self.assertNotIn("candidate_entity_id", rows[2])
        self.assertNotIn("candidate_entity_id", rows[4])
        self.assertEqual(result["guides"][0]["unresolved_entities"], 6)
        self.assertFalse(result["safe_to_activate"])
        runs = extract_saved_html(page)[0]["step"]["actions"][0]["rich_blocks"][0]["runs"]
        self.assertNotIn("entity_id", next(run for run in runs if run["role"] == "npc"))

    def test_exact_french_and_english_labels_never_resolve_cross_language_homonyms(self):
        from tools.atlas_guide_html_capture import _local_entity_lookup
        directory = self.root / "localized_catalog"
        (directory / "languages").mkdir(parents=True)
        for language, entries in (
            ("fr", {"101": "PNJ A", "102": "Homonyme", "103": "PNJ C"}),
            ("en", {"101": "NPC A", "102": "NPC B", "103": "Homonyme"}),
        ):
            (directory / "languages" / f"{language}.json").write_text(
                json.dumps({"entries": entries}), encoding="utf-8",
            )
        (directory / "npcs.json").write_text(json.dumps({
            "references": {"RefIds": [
                {"rid": ident, "data": {"id": ident, "nameId": name_id}}
                for ident, name_id in ((44, 101), (45, 102), (46, 103))
            ]},
        }), encoding="utf-8")
        page = """<article id="step-1"><h2>Step 1 [1,1]</h2>
        <div class="guide-content"><p>
        <span data-type="custom-tag" type="npc" dofusdbid="44">NPC A</span>
        <span data-type="custom-tag" type="npc">NPC A</span>
        <span data-type="custom-tag" type="npc">Homonyme</span>
        <span data-type="custom-tag" type="npc" dofusdbid="44">NPC B</span>
        </p></div></article>"""
        (self.root / "one.html").write_text(page, encoding="utf-8")
        self.manifest["guides"][0].update(pages=["one.html"], expected_steps=1)
        with _local_entity_lookup(data_dir=directory,
                                  cache_root=self.root / "localized_offsets") as lookups:
            guide = inspect_saved_capture(
                self.manifest, root=self.root, entity_lookups=lookups,
            )["guides"][0]
            rows = guide["entity_checks"]
            self.assertEqual([row["status"] for row in rows], [
                "MATCHED", "NAME_CANDIDATE", "AMBIGUOUS_NAME", "NAME_MISMATCH",
            ])
            self.assertEqual(rows[0]["local_name"], "NPC A")
            self.assertEqual(rows[1]["candidate_entity_id"], 44)
            with self.assertRaisesRegex(SourceCaptureError, "AMBIGUOUS_NAME"):
                extract_saved_html(page, entity_lookups=lookups)
            valid_page = page.replace(
                '<span data-type="custom-tag" type="npc">Homonyme</span>', ""
            ).replace(
                '<span data-type="custom-tag" type="npc" dofusdbid="44">NPC B</span>', ""
            )
            runs = extract_saved_html(valid_page, entity_lookups=lookups)[0]["step"][
                "actions"][0]["rich_blocks"][0]["runs"]
            self.assertEqual([run["entity_id"] for run in runs if run.get("role") == "npc"],
                             [44, 44])

    def test_malformed_catalogue_values_never_prove_a_localized_name(self):
        from tools.atlas_guide_html_capture import _local_entity_lookup
        directory = self.root / "malformed_names"
        (directory / "languages").mkdir(parents=True)
        for language, entries in (
            ("fr", {"101": 123, "102": "PNJ valide"}),
            ("en", {"101": True, "102": "Valid NPC"}),
        ):
            (directory / "languages" / f"{language}.json").write_text(
                json.dumps({"entries": entries}), encoding="utf-8",
            )
        (directory / "npcs.json").write_text(json.dumps({
            "references": {"RefIds": [
                {"rid": 44, "data": {"id": 44, "nameId": 101}},
                {"rid": 45, "data": {"id": 45, "name": {"fr": 456, "en": "NPC B"}}},
                {"rid": 46, "data": {"id": 46, "nameId": 102}},
            ]},
        }), encoding="utf-8")
        page = """<article id="step-1"><h2>Step 1 [1,1]</h2>
        <div class="guide-content"><p>
        <span data-type="custom-tag" type="npc" dofusdbid="44">123</span>
        <span data-type="custom-tag" type="npc">True</span>
        <span data-type="custom-tag" type="npc">456</span>
        <span data-type="custom-tag" type="npc" dofusdbid="45">NPC B</span>
        <span data-type="custom-tag" type="npc">Valid NPC</span>
        </p></div></article>"""
        (self.root / "one.html").write_text(page, encoding="utf-8")
        self.manifest["guides"][0].update(pages=["one.html"], expected_steps=1)
        with _local_entity_lookup(data_dir=directory,
                                  cache_root=self.root / "malformed_offsets") as lookups:
            guide = inspect_saved_capture(
                self.manifest, root=self.root, entity_lookups=lookups,
            )["guides"][0]
            rows = guide["entity_checks"]
            self.assertEqual([row["status"] for row in rows], [
                "UNVERIFIED_NAME", "UNKNOWN_NAME", "UNKNOWN_NAME",
                "MATCHED", "NAME_CANDIDATE",
            ])
            self.assertEqual(rows[-1]["candidate_entity_id"], 46)
            with self.assertRaisesRegex(SourceCaptureError, "UNVERIFIED_NAME"):
                extract_saved_html(page, entity_lookups=lookups)

    def test_boss_identity_requires_explicit_local_dungeon_membership(self):
        from tools.atlas_guide_html_capture import _local_entity_lookup
        directory = self.root / "local_bosses"
        (directory / "languages").mkdir(parents=True)
        (directory / "languages" / "fr.json").write_text(json.dumps({
            "entries": {"101": "Nom partagé", "102": "Nom partagé",
                        "103": "Autre boss"},
        }), encoding="utf-8")
        def write_records(filename, records):
            (directory / filename).write_text(json.dumps({
                "references": {"RefIds": [
                    {"rid": index, "data": row}
                    for index, row in enumerate(records, 1)
                ]},
            }), encoding="utf-8")
        write_records("monsters.json", [
            {"id": 44, "nameId": 101}, {"id": 45, "nameId": 102},
            {"id": 46, "nameId": 103},
        ])
        write_records("dungeons.json", [
            {"id": 9, "bosses": {"Array": [44]}},
            {"id": 10, "bosses": [46]},
        ])
        page = """<article id="step-1"><h2>Step 1 [1,1]</h2>
        <div class="guide-content"><p>
        <span data-type="custom-tag" type="boss" dofusdbid="44">Nom partagé</span>
        <span data-type="custom-tag" type="boss" dofusdbid="45">Nom partagé</span>
        <span data-type="custom-tag" type="monster" dofusdbid="45">Nom partagé</span>
        <span data-type="custom-tag" type="boss" dofusdbid="46">Autre boss</span>
        <span data-type="custom-tag" type="boss">Nom partagé</span>
        <span data-type="custom-tag" type="boss" dofusdbid="999">Inconnu</span>
        </p></div></article>"""
        (self.root / "one.html").write_text(page, encoding="utf-8")
        self.manifest["guides"][0]["pages"] = ["one.html"]
        self.manifest["guides"][0]["expected_steps"] = 1
        def inventory(cache_name):
            with _local_entity_lookup(data_dir=directory,
                                      cache_root=self.root / cache_name) as lookups:
                return inspect_saved_capture(
                    self.manifest, root=self.root, entity_lookups=lookups,
                )["guides"][0]
        guide = inventory("boss_offsets")
        rows = guide["entity_checks"]
        self.assertEqual([row["status"] for row in rows], [
            "MATCHED", "UNVERIFIED_ROLE", "MATCHED", "MATCHED",
            "NAME_CANDIDATE", "UNKNOWN_ID",
        ])
        self.assertEqual(rows[4]["candidate_entity_id"], 44)
        self.assertEqual(guide["unresolved_entities"], 3)
        # A malformed dungeon list cannot make an ordinary monster a boss.
        write_records("dungeons.json", [{"id": 9, "bosses": [True]}])
        bad = inventory("invalid_boss_offsets")["entity_checks"]
        self.assertEqual(bad[0]["status"], "LOOKUP_FAILED")
        self.assertEqual(bad[2]["status"], "MATCHED")

    def test_dungeon_decoration_is_not_a_false_unresolved_entity(self):
        page = (
            '<article id="step-1"><h2>Step 1 [1,1]</h2>'
            '<div class="guide-content"><p>Visiter '
            '<span data-type="custom-tag" type="dungeon">'
            '<img src="https://example.org/dungeon.png" alt="dungeon">'
            'Donjon fictif</span>.</p></div></article>'
        )
        (self.root / "one.html").write_text(page, encoding="utf-8")
        inventory = inspect_saved_capture(
            self.manifest, root=self.root, entity_lookups={},
        )["guides"][0]
        self.assertEqual(inventory["unresolved_entities"], 0)
        self.assertEqual(inventory["entity_checks"], [])
        step = convert_manifest(
            self.manifest, root=self.root, entity_lookups={},
        )["guides"][0]["steps"][0]
        self.assertIn("Donjon fictif", step["actions"][0]["text"])

    def test_authored_dungeon_id_is_preserved_and_checked_in_its_own_catalogue(self):
        from tools.atlas_guide_html_capture import _local_entity_lookup

        page = (
            '<article id="step-1"><h2>Step 1 [1,1]</h2>'
            '<div class="guide-content"><p>Visiter '
            '<span data-type="custom-tag" type="dungeon" dofusdbid="44">'
            '<img src="https://example.org/dungeon.png" alt="dungeon">'
            'Donjon fictif</span>.</p></div></article>'
        )
        directory = self.root / "dungeon_catalogue"
        (directory / "languages").mkdir(parents=True)
        (directory / "languages" / "fr.json").write_text(json.dumps({
            "entries": {"101": "Donjon fictif"},
        }), encoding="utf-8")
        (directory / "dungeons.json").write_text(json.dumps({
            "references": {"RefIds": [{"rid": 1, "data": {"id": 44, "nameId": 101}}]},
        }), encoding="utf-8")
        with _local_entity_lookup(data_dir=directory, cache_root=self.root / "offsets") as lookups:
            step = extract_saved_html(page, entity_lookups=lookups)[0]["step"]
            runs = step["actions"][0]["rich_blocks"][0]["runs"]
            self.assertIn({"text": "Donjon fictif", "role": "dungeon", "entity_id": 44}, runs)
            with self.assertRaisesRegex(SourceCaptureError, "UNKNOWN_ID"):
                extract_saved_html(page.replace('dofusdbid="44"', 'dofusdbid="45"'),
                                   entity_lookups=lookups)

    def test_unmapped_typed_entities_cannot_disappear_from_inventory(self):
        for role, raw_id in (("profession", "827"), ("unknown", ""), ("", "12")):
            with self.subTest(role=role, raw_id=raw_id):
                page = (
                    '<article id="step-1"><h2>Step 1 [1,1]</h2>'
                    '<div class="guide-content"><p>Action fictive : '
                    f'<span data-type="custom-tag" type="{role}" dofusdbid="{raw_id}">'
                    'Entité fictive</span></p></div></article>'
                )
                (self.root / "one.html").write_text(page, encoding="utf-8")
                inventory = inspect_saved_capture(
                    self.manifest, root=self.root, entity_lookups={},
                )
                row = inventory["guides"][0]["entity_checks"][0]
                self.assertEqual(row["status"], "UNSUPPORTED_ROLE")
                self.assertEqual(row["role"], role)
                self.assertEqual(row["source_raw_id"], raw_id)
                self.assertIsNone(row["entity_id"])
                self.assertFalse(inventory["safe_to_activate"])
                with self.assertRaisesRegex(SourceCaptureError, "unsupported typed entity role"):
                    extract_saved_html(page)

    def test_typed_source_link_fallback_matches_prerequisite_and_inventory(self):
        page = """<article id="step-1"><h2>Step 1 [1,1]</h2>
        <div class="guide-content">
        <p>Vous devez avoir terminé les quêtes suivantes :</p>
        <ul data-type="taskList"><li data-checked="false"><p>
        <a href="https://dofusdb.fr/fr/database/quest/827">
        <span data-type="custom-tag" type="quest">Quête A</span></a>
        </p></li></ul><p>Continuez.</p></div></article>"""
        step = extract_saved_html(page)[0]["step"]
        self.assertEqual(step["prerequisites"][0]["quest_id"], 827)
        self.assertEqual(step["prerequisite_block_indexes"], [0, 1])
        runs = step["actions"][0]["rich_blocks"][1]["items"][0]["runs"]
        self.assertEqual(next(run["entity_id"] for run in runs
                              if run["role"] == "quest"), 827)
        (self.root / "one.html").write_text(page, encoding="utf-8")
        self.manifest["guides"][0]["pages"] = ["one.html"]
        self.manifest["guides"][0]["expected_steps"] = 1
        from types import SimpleNamespace
        inventory = inspect_saved_capture(
            self.manifest, root=self.root,
            entity_lookups={"quest": lambda ident: SimpleNamespace(name="Quête A")},
        )["guides"][0]
        self.assertEqual(inventory["unresolved_entities"], 0)
        self.assertEqual(inventory["entity_checks"][0]["id_origin"], "SOURCE_LINK")

    def test_typed_entity_accepts_a_link_wrapping_its_entire_label(self):
        from types import SimpleNamespace

        page = """<article id="step-1"><h2>Step 1 [1,1]</h2>
        <div class="guide-content">
        <p>Vous devez avoir terminé la quête
        <span data-type="custom-tag" type="quest">
        <a href="https://dofusdb.fr/fr/database/quest/827">Quête A</a></span>.</p>
        </div></article>"""
        lookups = {"quest": lambda ident: SimpleNamespace(name="Quête A") if ident == 827 else None}
        (self.root / "one.html").write_text(page, encoding="utf-8")
        self.manifest["guides"][0].update(pages=["one.html"], expected_steps=1)
        inventory = inspect_saved_capture(self.manifest, root=self.root, entity_lookups=lookups)
        row = inventory["guides"][0]["entity_checks"][0]
        self.assertEqual((row["entity_id"], row["id_origin"], row["status"]),
                         (827, "SOURCE_LINK", "MATCHED"))
        exported = convert_manifest(self.manifest, root=self.root, entity_lookups=lookups)
        step = exported["guides"][0]["steps"][0]
        self.assertEqual(step["prerequisites"][0]["quest_id"], 827)
        self.assertEqual(step["prerequisite_block_indexes"], [0])

        partial = page.replace(">Quête A</a>", ">Quête</a> A")
        blocks = extract_saved_html(partial)[0]["step"]["actions"][0]["rich_blocks"]
        linked_runs = [run for run in blocks[0]["runs"] if run["role"] == "quest"]
        self.assertTrue(linked_runs)
        self.assertTrue(all("entity_id" not in run for run in linked_runs))
        conflicting = page.replace('type="quest"', 'type="quest" dofusdbid="828"')
        with self.assertRaisesRegex(SourceCaptureError, "conflicting typed entity link ID"):
            extract_saved_html(conflicting)

    def test_partial_typed_links_validate_explicit_and_local_identity(self):
        from types import SimpleNamespace

        page = """<article id="step-1"><h2>Step 1 [1,1]</h2>
        <div class="guide-content"><p>
        <span data-type="custom-tag" type="quest" dofusdbid="828">
        <a href="https://dofusdb.fr/fr/database/quest/827">Quête</a> A</span>.
        </p></div></article>"""
        self.manifest["guides"][0].update(pages=["one.html"], expected_steps=1)
        lookups = {"quest": lambda _: SimpleNamespace(name="Quête A")}

        def inventory(html, providers):
            (self.root / "one.html").write_text(html, encoding="utf-8")
            return inspect_saved_capture(self.manifest, root=self.root,
                                         entity_lookups=providers)["guides"][0]["entity_checks"][0]

        for conflicting in (page, page.replace("database/quest/", "database/monster/")):
            with self.subTest(conflicting=conflicting):
                self.assertEqual(inventory(conflicting, lookups)["status"], "CONFLICTING_LINK")
                with self.assertRaisesRegex(SourceCaptureError, "conflicting typed entity"):
                    extract_saved_html(conflicting)

        matching = page.replace('dofusdbid="828"', 'dofusdbid="827"')
        self.assertEqual(inventory(matching, lookups)["status"], "MATCHED")
        convert_manifest(self.manifest, root=self.root, entity_lookups=lookups)
        partial = page.replace(' dofusdbid="828"', "")
        for candidate in (827, 828):
            providers = {**lookups, "quest:name": lambda _: (candidate,)}
            row = inventory(partial, providers)
            if candidate == 827:
                self.assertEqual(row["status"], "NAME_CANDIDATE")
                self.assertIsNone(row["entity_id"])
                convert_manifest(self.manifest, root=self.root, entity_lookups=providers)
            else:
                self.assertEqual(row["status"], "CONFLICTING_LINK")
                with self.assertRaisesRegex(SourceCaptureError, "CONFLICTING_LINK"):
                    convert_manifest(self.manifest, root=self.root, entity_lookups=providers)

    def test_conflicting_source_link_is_blocked_and_unrelated_url_is_not_an_id(self):
        page = """<article id="step-1"><h2>Step 1 [1,1]</h2>
        <div class="guide-content"><p>
        <a href="https://dofusdb.fr/fr/database/quest/827">
        <span data-type="custom-tag" type="quest" dofusdbid="828">Quête A</span></a>
        </p></div></article>"""
        for candidate in (
            page, page.replace("database/quest/", "database/monster/"),
        ):
            with self.subTest(candidate=candidate):
                with self.assertRaisesRegex(SourceCaptureError, "conflicting typed entity"):
                    extract_saved_html(candidate)
                (self.root / "one.html").write_text(candidate, encoding="utf-8")
                self.manifest["guides"][0]["pages"] = ["one.html"]
                self.manifest["guides"][0]["expected_steps"] = 1
                result = inspect_saved_capture(self.manifest, root=self.root,
                                               entity_lookups={})
                self.assertEqual(result["guides"][0]["entity_checks"][0]["status"],
                                 "CONFLICTING_LINK")
        unrelated = page.replace(' dofusdbid="828"', "").replace(
            "dofusdb.fr", "example.org",
        )
        runs = extract_saved_html(unrelated)[0]["step"]["actions"][0]["rich_blocks"][0]["runs"]
        self.assertNotIn("entity_id", next(run for run in runs if run["role"] == "quest"))

    def test_plain_dofusdb_links_share_typed_inventory_and_preparation(self):
        from types import SimpleNamespace
        from app.modules.encyclopedia.services.guide_shared_route_contract import (
            project_authorized_guide,
        )
        from app.modules.encyclopedia.services.guide_source_preparation_rows import (
            global_source_material_rows,
        )
        page = """<article id="step-1"><h2>Step 1 [1,1]</h2>
        <div class="guide-content">
        <p>Vous devez avoir terminé la quête
        <a href="https://dofusdb.fr/fr/database/quest/44">Quête A</a>.</p>
        <p>Prévoyez 3 <a href="https://dofusdb.fr/en/database/object/44">Objet A</a>.</p>
        <p>Donnez <a href="https://dofusdb.fr/fr/database/item/44">
        <span data-type="custom-tag" type="item" dofusdbid="44">Objet A</span></a>.</p>
        <p><a href="https://example.org/fr/database/item/44">Lien externe</a></p>
        </div></article>"""
        lookups = {
            "quest": lambda ident: SimpleNamespace(name="Quête A") if ident == 44 else None,
            "item": lambda ident: SimpleNamespace(name="Objet A") if ident == 44 else None,
        }
        (self.root / "one.html").write_text(page, encoding="utf-8")
        self.manifest["guides"][0].update(pages=["one.html"], expected_steps=1)
        inventory = inspect_saved_capture(self.manifest, root=self.root, entity_lookups=lookups)
        checks = inventory["guides"][0]["entity_checks"]
        self.assertEqual([(row["role"], row["entity_id"], row["status"]) for row in checks],
                         [("quest", 44, "MATCHED"), ("item", 44, "MATCHED"),
                          ("item", 44, "MATCHED")])
        self.assertEqual([row.get("id_origin") for row in checks[:2]],
                         ["SOURCE_LINK", "SOURCE_LINK"])
        guide = convert_manifest(self.manifest, root=self.root, entity_lookups=lookups)["guides"][0]
        step = guide["steps"][0]
        self.assertEqual(step["prerequisite_block_indexes"], [0])
        self.assertEqual(step["preparation_block_indexes"], [1])
        self.assertEqual(step["prerequisites"][0]["quest_id"], 44)
        projected = project_authorized_guide(guide)
        assert_source_fidelity(guide, projected)
        rows = global_source_material_rows(projected["steps"])
        self.assertEqual([(r["item_id"], r["quantity"]) for r in rows], [(44, 3)])
        blocks = step["actions"][0]["rich_blocks"]
        self.assertEqual(blocks[3]["runs"][0]["role"], "plain")
        self.assertNotIn("entity_id", blocks[3]["runs"][0])
        with self.assertRaisesRegex(SourceCaptureError, "NAME_MISMATCH"):
            extract_saved_html(page, entity_lookups={
                **lookups, "quest": lambda _: SimpleNamespace(name="Autre quête"),
            })

    def test_strict_export_resolves_exact_unique_local_name_with_provenance(self):
        from types import SimpleNamespace
        from app.modules.encyclopedia.services.guide_shared_route_contract import (
            project_authorized_guide,
        )
        from app.modules.encyclopedia.services.guide_source_preparation_rows import (
            global_source_material_rows,
        )
        page = """<article id="step-1"><h2>Step 1 [1,1]</h2>
        <div class="guide-content">
        <p>Vous devez avoir terminé la quête
        <span data-type="custom-tag" type="quest">Nom partagé</span>.</p>
        <p>Prévoyez les ressources suivantes :</p>
        <p>3 <span data-type="custom-tag" type="item">Nom partagé</span></p>
        </div></article>"""
        lookups = {
            "quest:name": lambda name: (827,),
            "quest": lambda ident: SimpleNamespace(name="Nom partagé") if ident == 827 else None,
            "item:name": lambda name: (44,),
            "item": lambda ident: SimpleNamespace(name="Nom partagé") if ident == 44 else None,
        }
        (self.root / "one.html").write_text(page, encoding="utf-8")
        self.manifest["guides"][0]["pages"] = ["one.html"]
        self.manifest["guides"][0]["expected_steps"] = 1
        plain = extract_saved_html(page)[0]["step"]
        self.assertNotIn("prerequisites", plain)
        exported = convert_manifest(self.manifest, root=self.root, entity_lookups=lookups)
        guide = exported["guides"][0]
        step = guide["steps"][0]
        self.assertEqual(step["prerequisites"][0]["quest_id"], 827)
        runs = [run for block in step["actions"][0]["rich_blocks"]
                for run in block["runs"] if run.get("entity_id")]
        self.assertEqual([(r["role"], r["entity_id"], r["entity_id_origin"])
                          for r in runs],
                         [("quest", 827, "local_exact_name"), ("item", 44, "local_exact_name")])
        projected = project_authorized_guide(guide)
        assert_source_fidelity(guide, projected)
        rows = global_source_material_rows(projected["steps"])
        self.assertEqual([(row["item_id"], row["quantity"]) for row in rows], [(44, 3)])
        self.assertEqual((self.root / "one.html").read_text(encoding="utf-8"), page)
        broken = copy.deepcopy(guide)
        broken["steps"][0]["actions"][0]["rich_blocks"][0]["runs"][1]["entity_id_origin"] = "guessed"
        with self.assertRaisesRegex(ValueError, "entity_id_origin"):
            project_authorized_guide(broken)

    def test_strict_export_never_resolves_ambiguous_or_conflicting_ids(self):
        from types import SimpleNamespace
        page = """<article id="step-1"><h2>Step 1 [1,1]</h2>
        <div class="guide-content"><p><span data-type="custom-tag" type="item">
        Objet fictif</span></p></div></article>"""
        for lookups, status in (
            ({"item:name": lambda name: (44, 45)}, "AMBIGUOUS_NAME"),
            ({"item:name": lambda name: ()}, "UNKNOWN_NAME"),
            ({"item:name": lambda name: (44,), "item": lambda ident: None}, "UNKNOWN_ID"),
            ({"item:name": lambda name: (44,),
              "item": lambda ident: SimpleNamespace(name="Autre nom")}, "NAME_MISMATCH"),
        ):
            with self.subTest(status=status), self.assertRaisesRegex(SourceCaptureError, status):
                extract_saved_html(page, entity_lookups=lookups)
        explicit = page.replace('type="item"', 'type="item" dofusdbid="999"')
        with self.assertRaisesRegex(SourceCaptureError, "UNKNOWN_ID"):
            extract_saved_html(explicit, entity_lookups={
                "item:name": lambda name: (44,),
                "item": lambda ident: SimpleNamespace(name="Objet fictif") if ident == 44 else None,
            })

    def test_achievement_prerequisites_keep_distinct_identity_and_route(self):
        from types import SimpleNamespace
        from app.modules.encyclopedia.services.guide_shared_route_contract import (
            project_authorized_guide,
        )
        page = """<article id="step-1"><h2>Step 1 [1,1]</h2>
        <div class="guide-content">
        <p>Vous devez avoir terminé le succès
        <span data-type="custom-tag" type="achievement">Nom partagé</span>.</p>
        <p>Vous devez avoir terminé les succès suivants :</p>
        <ul data-type="taskList"><li data-checked="false"><p>
        <span data-type="custom-tag" type="achievement" dofusdbid="45">Autre succès</span>
        </p></li></ul>
        <p>Vous devez avoir terminé la quête
        <span data-type="custom-tag" type="quest" dofusdbid="44">Nom partagé</span>.</p>
        <p>Terminez le succès <span data-type="custom-tag" type="achievement"
        dofusdbid="46">Objectif</span>.</p>
        </div></article>"""
        names = {44: "Nom partagé", 45: "Autre succès", 46: "Objectif"}
        lookups = {
            "achievement:name": lambda name: (44,),
            "achievement": lambda ident: SimpleNamespace(name=names[ident]),
            "quest": lambda ident: SimpleNamespace(name=names[ident]),
        }
        step = extract_saved_html(page, entity_lookups=lookups)[0]["step"]
        self.assertEqual(step["prerequisite_block_indexes"], [0, 1, 2, 3])
        self.assertEqual(
            [(gate.get("quest_id"), gate.get("achievement_id"))
             for gate in step["prerequisites"]],
            [(None, 44), (None, 45), (44, None)],
        )
        guide = {"guide_id": "fictional", "title": "Fixture", "steps": [step]}
        assert_source_fidelity(guide, project_authorized_guide(guide))

    def test_source_rewards_go_to_header_without_hiding_actions_or_inventing_amounts(self):
        from app.modules.encyclopedia.services.guide_shared_route_contract import (
            project_authorized_guide,
        )
        from app.modules.encyclopedia.services.guide_source_reading_pages import (
            authored_reading_blocks,
        )
        page = """<article id="step-1"><h2>Step 1 [1,1]</h2>
        <div class="guide-content">
        <p>Prévoyez les ressources suivantes :</p>
        <p>2 <span data-type="custom-tag" type="item" dofusdbid="44">Objet A</span></p>
        <h3>Récompenses :</h3>
        <p>3 <span data-type="custom-tag" type="item" dofusdbid="44">Objet A</span></p>
        <p>1 500 kamas</p>
        <p>Vous recevrez 1 <span data-type="custom-tag" type="item" dofusdbid="45">Objet B</span>.</p>
        <p>Vous recevrez 1 <span data-type="custom-tag" type="item" dofusdbid="46">Objet C</span>,
        puis parlez au garde.</p>
        <p>Continuez.</p>
        </div></article>"""
        step = extract_saved_html(page)[0]["step"]
        self.assertEqual(step["preparation_block_indexes"], [0, 1])
        self.assertEqual(step["reward_block_indexes"], [2, 3, 4, 5])
        guide = {"guide_id": "fictional", "title": "Fixture", "steps": [step]}
        projected = project_authorized_guide(guide)
        assert_source_fidelity(guide, projected)
        self.assertEqual(projected["steps"][0]["manual_reward_block_indexes"], [2, 3, 4, 5])
        self.assertEqual([entry["source_block_index"]
                          for entry in authored_reading_blocks(projected["steps"])], [None, 6, 7])
        for bad in ([0], [6], [99], [True], [2, 2]):
            invalid = copy.deepcopy(guide)
            invalid["steps"][0]["reward_block_indexes"] = bad
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                project_authorized_guide(invalid)

    def test_group_prerequisite_inside_material_section_is_not_double_indexed(self):
        from app.modules.encyclopedia.services.guide_shared_route_contract import (
            project_authorized_guide,
        )
        page = """<article id="step-1"><h2>Step 1 [1,1]</h2>
        <div class="guide-content">
        <p>Prévoyez les ressources suivantes :</p>
        <p>2 <span data-type="custom-tag" type="item" dofusdbid="44">Objet A</span></p>
        <p>Prévoyez l'aide de 3 personnages, placez-les sur les dalles.</p>
        <p>Continuez.</p></div></article>"""
        step = extract_saved_html(page)[0]["step"]
        self.assertEqual(step["preparation_block_indexes"], [0, 1])
        self.assertEqual(step["prerequisite_inline_leads"][0]["block_index"], 2)
        guide = {"guide_id": "fictional", "title": "Fixture", "steps": [step]}
        assert_source_fidelity(guide, project_authorized_guide(guide))

    def test_entity_inventory_reports_local_catalogue_failure_without_guessing(self):
        def broken(_entity_id):
            raise OSError("Local index unavailable")
        inventory = inspect_saved_capture(
            self.manifest, root=self.root,
            entity_lookups={"quest": broken, "item": broken},
        )
        rows = inventory["guides"][0]["entity_checks"]
        self.assertEqual([row["status"] for row in rows], ["LOOKUP_FAILED", "LOOKUP_FAILED"])
        self.assertEqual(inventory["guides"][0]["unresolved_entities"], 2)
        self.assertFalse(inventory["safe_to_activate"])


if __name__ == "__main__":
    unittest.main()

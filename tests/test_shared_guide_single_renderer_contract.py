from __future__ import annotations

import ast
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
VIEWS = ROOT / "app/modules/encyclopedia/views"
WIDGETS = ROOT / "app/modules/encyclopedia/widgets"
UI_STYLES = ROOT / "app/ui/styles"
LEGACY = VIEWS / "guide_ultime_manual_view.py"
SHARED = VIEWS / "shared_manual_guide_view.py"
# One reader, one responsibility per module: contracts cover all of them.
READER_MODULES = sorted(VIEWS.glob("shared_manual_*.py"))
ROUTER = VIEWS / "manual_route_guides_view.py"


def _reader_source() -> str:
    return "\n".join(path.read_text(encoding="utf-8") for path in READER_MODULES)


def _class_methods(path: Path, class_name: str) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.ClassDef) and node.name == class_name:
            return {
                child.name
                for child in node.body
                if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef))
            }
    raise AssertionError(f"Missing class {class_name} in {path}")



class SharedGuideSingleRendererContractTests(unittest.TestCase):
    def test_shared_reader_has_one_resize_handler_and_shell_inherits_navigation(self) -> None:
        tree = ast.parse(SHARED.read_text(encoding="utf-8"))
        reader = next(node for node in tree.body
                      if isinstance(node, ast.ClassDef) and node.name == "SharedGuideManualView")
        methods = [node.name for node in reader.body if isinstance(node, ast.FunctionDef)]
        self.assertEqual(methods.count("resizeEvent"), 1)
        shell_methods = _class_methods(VIEWS / "ganymede_guide_shell.py", "GanymedeGuideShell")
        self.assertNotIn("navigate_relative", shell_methods)
        self.assertNotIn("resizeEvent", shell_methods)
        self.assertNotIn("showEvent", shell_methods)
        self.assertNotIn("_refit_review_cards", shell_methods)
        self.assertIn("AtlasImagePopup(", _reader_source())

    def test_only_shared_guide_classes_own_visual_composition(self) -> None:
        legacy_view = _class_methods(LEGACY, "GuideUltimeManualView")
        legacy_card = _class_methods(LEGACY, "GuideUltimeManualCard")
        shared_view = _class_methods(SHARED, "SharedGuideManualView")
        shared_card = _class_methods(VIEWS / "shared_manual_card.py", "SharedGuideManualCard")

        assert "_build_ui" not in legacy_view
        assert "_render_window" not in legacy_view
        assert "__init__" not in legacy_card
        assert "_add_line_section" not in legacy_card

        assert "_build_ui" in shared_view
        assert "_render_window" in shared_view
        assert "__init__" in shared_card
        assert "_add_line_section" in shared_card


    def test_legacy_names_redirect_to_shared_renderer(self) -> None:
        source = LEGACY.read_text(encoding="utf-8")
        assert "return SharedGuideManualView.__new__(SharedGuideManualView)" in source
        assert "return SharedGuideManualCard.__new__(SharedGuideManualCard)" in source


    def test_sylvestre_has_no_dedicated_ui_file_or_class(self) -> None:
        """Lanyel may own route data/services, never its own UI implementation."""
        for base in (VIEWS, WIDGETS, UI_STYLES):
            if not base.exists():
                continue
            for path in base.rglob("*.py"):
                filename = path.name.casefold()
                assert "lanyel" not in filename, path
                assert "sylvestre" not in filename, path

                tree = ast.parse(path.read_text(encoding="utf-8"))
                for node in ast.walk(tree):
                    if not isinstance(node, ast.ClassDef):
                        continue
                    class_name = node.name.casefold()
                    assert "lanyel" not in class_name, f"{path}: {node.name}"
                    assert "sylvestre" not in class_name, f"{path}: {node.name}"


    def test_shared_renderer_is_guide_agnostic(self) -> None:
        """The concrete renderer must not know whether it renders Lanyel or Guide Succès."""
        source = _reader_source().casefold()
        assert "dofus_sylvestre" not in source
        assert "lanyel" not in source
        assert "sylvestre" not in source


    def test_guide_succes_and_catalogue_routes_share_the_same_renderer(self) -> None:
        source = ROUTER.read_text(encoding="utf-8")
        assert 'CATALOG_MANUAL_GUIDE_IDS = frozenset({"dofus_sylvestre"})' in source
        guides = (VIEWS / "guides_view.py").read_text(encoding="utf-8")
        assert "view = SharedGuideManualView(" in guides
        assert "self._build_manual_route_reader(service)" in guides
        assert "self._build_manual_route_reader(service)" in source
        assert "def ensure_guide_ultime_view(" not in source
        assert "SharedGuideManualView(" not in source
        assert "GuideUltimeManualRuntimeService(" in guides
        assert "GuideCatalogManualRuntimeService(" in source


    def test_all_authorized_ganymede_entrypoints_use_indexed_guide_header(self) -> None:
        """Both trusted continuous cutovers and imported manual guides share
        the indexed Guide header controls; metadata-only rows stay disabled."""
        continuous_router = (VIEWS / "guides_view.py").read_text(encoding="utf-8")
        continuous = (VIEWS / "guide_continuous_route_panel.py").read_text(encoding="utf-8")
        shared = _reader_source()
        assert "SharedGuideManualView(" in continuous_router
        assert "ContinuousGuideRoutePanel(" in continuous_router
        assert 'replacement_status") == "TRUSTED_SOURCE_STEPS"' in continuous_router
        controls = (ROOT / "app/ui/components.py").read_text(encoding="utf-8")
        for renderer in (continuous, shared):
            assert "AtlasGuideReadingHeader(" in renderer
            assert ".global_progress_bar" in renderer
            assert ".preparation_button" in renderer
            assert ".participants_button" in renderer
            # The role names belong to the real shared component, not copies.
            for role in ("GuideCompactHeader", "GuideGlobalProgress",
                         "GuideParticipantsButton", "GuideCompactPreparationProgress"):
                assert role in controls, role
                assert f'setObjectName("{role}")' not in renderer
            assert "global_details_button.hide()" not in renderer
        assert 'object_name="GuideMetricDropdown"' in controls
        assert "AtlasGuideDisclosure(" in controls
        assert "AtlasGuideSheetHeader(" in shared

    def test_sylvestre_has_no_dedicated_qss_or_style_selector(self) -> None:
        for path in UI_STYLES.rglob("*.py") if UI_STYLES.exists() else ():
            source = path.read_text(encoding="utf-8").casefold()
            assert "dofus_sylvestre" not in source, path
            assert "lanyel" not in source, path
            assert "sylvestre" not in source, path


    def test_every_manual_and_imported_source_constructs_the_same_shared_view(self) -> None:
        source = ROUTER.read_text(encoding="utf-8")
        assert 'CATALOG_MANUAL_GUIDE_IDS = frozenset({"dofus_sylvestre"})' in source
        # Guide Succès, catalogue optimisé et every authorized imported source
        # use the exact same renderer; an extra UI implementation is forbidden.
        guides = (VIEWS / "guides_view.py").read_text(encoding="utf-8")
        assert guides.count("view = SharedGuideManualView(") == 1
        assert "SharedGuideManualView(" not in source
        assert source.count("self._build_manual_route_reader(service)") == 2
        assert "ensure_imported_source_manual_view" in source
        assert "ImportedSourceManualRuntimeService" in source
        assert "GuideUltimeManualRuntimeService(" in guides
        assert "GuideCatalogManualRuntimeService(" in source

    def test_all_authored_source_pages_share_one_to_one_universal_policy(self) -> None:
        """No Cawotte-specific page composition or author-specific styling."""
        shared = _reader_source()
        shell = (VIEWS / "ganymede_guide_shell.py").read_text(encoding="utf-8")
        stylesheet = (ROOT / "app/ui/theme.py").read_text(encoding="utf-8")
        assert "return range(begin, min(total, begin + 1))" in shared
        assert 'card.get("manual_review_only") is True' in shared
        assert "self._configure_imported_sheet_layout(widget, card)" in shared
        assert "widget.page_check.hide()" in shared
        assert 'self._continuous_source' in shared
        assert "GuideManualSourceReadingSection" not in shell
        assert "QFrame#GuideManualSheet" not in shell
        assert "#GuideManualSheet" in stylesheet
        assert "GuideManualSourceReadingSection" not in stylesheet

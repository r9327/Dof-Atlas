"""Outils: one tab table drives the menu, the sub-navigation and the routes."""
from __future__ import annotations

import os
import unittest
from types import SimpleNamespace
from unittest.mock import ANY, Mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import main


class ToolsNavigationTests(unittest.TestCase):
    def _shell(self) -> SimpleNamespace:
        return SimpleNamespace(
            page_nav_group={},
            configure_module_subnav=Mock(),
            show_page=Mock(),
            show_placeholder=Mock(),
            open_tools_tab=Mock(),
        )

    def test_tabs_are_the_current_four_in_menu_order(self) -> None:
        self.assertEqual(
            main.TOOLS_TABS, ("Crafts", "Map monde", "Chasse au trésor", "Ocre")
        )

    def test_real_tools_open_their_page_in_the_outils_group(self) -> None:
        for label, page in (("Crafts", "Craft"), ("Map monde", "Scan Monde")):
            with self.subTest(label):
                shell = self._shell()
                main.AtlasWindow.open_tools_tab(shell, label)
                shell.configure_module_subnav.assert_called_once_with(
                    "Outils", main.TOOLS_TABS, label, ANY
                )
                shell.show_page.assert_called_once_with(page)
                shell.show_placeholder.assert_not_called()
                self.assertEqual(shell.page_nav_group[page], "Outils")

    def test_unbuilt_tools_show_their_placeholder(self) -> None:
        for label in ("Chasse au trésor", "Ocre"):
            with self.subTest(label):
                shell = self._shell()
                main.AtlasWindow.open_tools_tab(shell, label)
                shell.show_placeholder.assert_called_once_with(
                    label, f"Le module {label} sera intégré ici.", "Outils"
                )
                shell.show_page.assert_not_called()

    def test_unknown_label_only_updates_the_subnav(self) -> None:
        shell = self._shell()
        main.AtlasWindow.open_tools_tab(shell, "Zaap")
        shell.show_page.assert_not_called()
        shell.show_placeholder.assert_not_called()


if __name__ == "__main__":
    unittest.main()

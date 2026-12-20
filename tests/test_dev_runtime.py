from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

from app import dev_runtime

ROOT = Path(__file__).resolve().parents[1]


def _tree(root: Path) -> list[str]:
    return sorted(path.relative_to(root).as_posix() for path in root.rglob("*"))


def _git_status() -> str:
    return subprocess.run(
        ["git", "status", "--porcelain", "--untracked-files=no"], cwd=ROOT,
        text=True, capture_output=True, check=True,
    ).stdout


class DevProfileTests(unittest.TestCase):
    def test_profile_redirects_every_mutable_location(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            profile = Path(directory) / "dev"
            env = dev_runtime.prepare_profile(profile, environ={})
            self.assertEqual(env[dev_runtime.PROFILE_ENV], str(profile.resolve() / "user_root"))
            for key in ("APPDATA", "LOCALAPPDATA", "TEMP", "TMP",
                        "XDG_CACHE_HOME", "XDG_CONFIG_HOME", "XDG_DATA_HOME"):
                self.assertTrue(Path(env[key]).is_relative_to(profile.resolve()), key)
                self.assertTrue(Path(env[key]).is_dir(), key)
            # Reusing an explicit development profile is allowed.
            self.assertEqual(dev_runtime.prepare_profile(profile, environ={}), env)

    def test_profile_refuses_real_atlas_data(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            local = base / "LocalAppData"
            user_root = base / "launcher-user"
            (user_root / "data").mkdir(parents=True)
            occupied = base / "occupied"
            occupied.mkdir()
            (occupied / "client_profiles.json").write_text("{}", encoding="utf-8")
            refused = (
                (local / "DofusAtlas" / "dev", {"LOCALAPPDATA": str(local)}),
                (local, {"LOCALAPPDATA": str(local)}),
                (ROOT / "data" / "dev", {}),
                (user_root, {dev_runtime.PROFILE_ENV: str(user_root)}),
                (occupied, {}),
            )
            for profile, environ in refused:
                with self.subTest(profile=profile.name), self.assertRaises(dev_runtime.DevRuntimeError):
                    dev_runtime.prepare_profile(profile, environ=environ)
            self.assertEqual(_tree(occupied), ["client_profiles.json"])


class DevWindowTests(unittest.TestCase):
    """The dev window keeps AtlasWindow factories and only silences services."""

    def _window(self, *, integrated: bool):
        base = type("Base", (), {
            "start_startup_preload_sequence": Mock(name="preload"),
            "setup_tray": Mock(name="tray"),
            "_start_post_preload_services": Mock(name="services"),
        })
        window_type = dev_runtime._dev_window_type(base)
        window_type.dev_integrated = integrated
        return base, window_type()

    def test_isolated_mode_skips_other_modules_preload_tray_and_services(self) -> None:
        base, window = self._window(integrated=False)
        window.start_startup_preload_sequence()
        window.setup_tray()
        window._start_post_preload_services()
        base.start_startup_preload_sequence.assert_not_called()
        base.setup_tray.assert_not_called()
        base._start_post_preload_services.assert_not_called()
        self.assertTrue(window._post_preload_services_started)

    def test_integrated_mode_keeps_the_real_startup_preload_only(self) -> None:
        base, window = self._window(integrated=True)
        window.start_startup_preload_sequence()
        window.setup_tray()
        window._start_post_preload_services()
        base.start_startup_preload_sequence.assert_called_once_with()
        base.setup_tray.assert_not_called()
        base._start_post_preload_services.assert_not_called()


class ShellEntryTests(unittest.TestCase):
    """V4-07 pilot: Stuffs opens through the shell's own menu action."""

    def test_stuffs_uses_the_shell_menu_action_with_its_default_section(self) -> None:
        window = Mock()
        dev_runtime.open_entry(window, "Equipement")
        window.open_stuffs_tab.assert_called_once_with("PvM")
        window.show_page.assert_not_called()
        window = Mock()
        dev_runtime.open_entry(window, "Equipement", "Builders")
        window.open_stuffs_tab.assert_called_once_with("Builders")

    def test_other_modules_keep_show_page_and_refuse_a_section(self) -> None:
        window = Mock()
        dev_runtime.open_entry(window, "Craft")
        window.show_page.assert_called_once_with("Craft")
        with self.assertRaises(dev_runtime.DevRuntimeError):
            dev_runtime.open_entry(Mock(), "Craft", "PvP")


class DevRuntimeProcessTests(unittest.TestCase):
    def _launch(self, real: Path, *arguments: str) -> subprocess.CompletedProcess[str]:
        env = os.environ.copy()
        env.pop(dev_runtime.PROFILE_ENV, None)
        env["QT_QPA_PLATFORM"] = "offscreen"
        # A stand-in for the user's real profile: nothing may be written there.
        for key in ("HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA",
                    "XDG_CACHE_HOME", "XDG_CONFIG_HOME", "XDG_DATA_HOME"):
            env[key] = str(real / key.casefold())
            Path(env[key]).mkdir(parents=True, exist_ok=True)
        return subprocess.run(
            [sys.executable, "-X", "faulthandler", "-m", "app.dev_runtime", *arguments],
            cwd=ROOT, env=env, text=True, capture_output=True, timeout=300,
        )

    def test_isolated_module_uses_the_atlas_factory_without_user_writes(self) -> None:
        before = _git_status()
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            real, profile, report = base / "real", base / "dev", base / "report.json"
            real.mkdir()
            completed = self._launch(real, "--module", "Equipement", "--section", "PvP",
                                     "--cycle", "--smoke",
                                     "--profile", str(profile), "--report", str(report))
            self.assertEqual(completed.returncode, 0, completed.stderr[-2000:])
            result = json.loads(report.read_text(encoding="utf-8"))
            self.assertEqual(result["mode"], "isolated")
            self.assertEqual(result["page_type"], "EquipmentPage")
            self.assertTrue(result["current"])
            self.assertFalse(result["factory_pending"])
            self.assertTrue(result["closed"])
            self.assertFalse(result["timed_out"])
            self.assertEqual(set(result["preload_states"].values()), {"IDLE"})
            # Same journey as the Stuffs menu, then Home releases and reopens it.
            self.assertEqual((result["section"], result["nav_group"]), ("PvP", "Stuffs"))
            self.assertTrue(result["subnav_visible"])
            self.assertFalse(result["webengine_loaded"])
            self.assertEqual(result["cycle"], {"released_to_factory": True,
                                               "previous_page_destroyed": True,
                                               "reopened_new_page": True})
            self.assertTrue(Path(result["user_root"]).is_relative_to(profile.resolve()))
            self.assertTrue((profile / "user_root" / "logs").is_dir())
            self.assertEqual([p for p in _tree(real) if "/" in p], [])
        self.assertEqual(_git_status(), before)

    def test_unknown_module_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            real = Path(directory) / "real"
            real.mkdir()
            completed = self._launch(real, "--module", "Inexistant", "--smoke")
            self.assertEqual(completed.returncode, 2)
            self.assertIn("Unknown Atlas module", completed.stderr)
            self.assertEqual([p for p in _tree(real) if "/" in p], [])

    def test_section_outside_a_shell_entry_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            real = Path(directory) / "real"
            real.mkdir()
            completed = self._launch(real, "--module", "Craft", "--section", "PvP", "--smoke")
            self.assertEqual(completed.returncode, 2)
            self.assertIn("--section is only supported", completed.stderr)


if __name__ == "__main__":
    unittest.main()

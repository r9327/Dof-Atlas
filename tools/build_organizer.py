"""Build the portable Windows Organizer bundle and exercise the frozen entry point."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    if sys.platform != "win32":
        raise SystemExit("La compilation d’Organizer cible Windows.")
    assets = (
        "data/local/zaaps.json",
        "app/assets/themes/dofus_unity/fonts",
        "data/images/classes",
        "data/images/misc/dofus_atlas_logo.png",
        "data/images/misc/dofus_atlas.ico",
    )
    bundle = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--onedir",
              "--windowed", "--name", "Organizer", "--specpath", "build",
              "--icon", str(ROOT / "data/images/misc/dofus_atlas.ico")]
    for asset in assets:
        source = ROOT / asset
        destination = asset if source.is_dir() else str(Path(asset).parent)
        bundle.extend(("--add-data", f"{source};{destination}"))
    bundle.append("launch.py")
    subprocess.run(bundle, check=True, cwd=ROOT)
    executable = ROOT / "dist/Organizer/Organizer.exe"
    subprocess.run([executable, "--smoke-test"], cwd=executable.parent, check=True, timeout=30)


if __name__ == "__main__":
    main()

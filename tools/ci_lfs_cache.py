"""Cache of the public LFS images for the complete certification (#590, 11/n).

73 000 small images change a few times a year and were downloaded again by every
complete certification. `key` names their exact content. `verify` keeps a restored
object only when its bytes match its SHA-256 name; `git lfs pull` then downloads
what is missing. A lost or refused cache only costs time.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import os
from pathlib import Path
import re
import shutil
import subprocess

FOLDER = "data"
SUFFIXES = (".png", ".webp", ".exe")  # Same as .gitattributes; a test compares them.
OID = re.compile(r"[0-9a-f]{64}")


def cache_key(root: Path, ref: str = "HEAD") -> str:
    """Changes with any LFS file of `data/`, and with nothing else."""
    listed = subprocess.run(["git", "ls-tree", "-r", "-z", ref, "--", FOLDER],
                            cwd=root, capture_output=True, check=True).stdout.decode("utf-8")
    blobs = sorted({row.split()[2] for row in listed.split("\0") if row.endswith(SUFFIXES)})
    if not blobs:
        raise ValueError("No LFS file under " + FOLDER)
    return f"atlas-lfs-{FOLDER}-v1-" + hashlib.sha256("\n".join(blobs).encode()).hexdigest()


def verify(objects: Path) -> dict[str, int]:
    """Delete every restored file that is not the object its name announces."""
    def check(path: Path) -> bool:
        good = bool(OID.fullmatch(path.name)) and hashlib.sha256(path.read_bytes()).hexdigest() == path.name
        if not good:
            path.unlink()
        return good

    files = [path for path in objects.rglob("*") if path.is_file()] if objects.is_dir() else []
    with ThreadPoolExecutor(8) as pool:
        kept = sum(pool.map(check, files))
    return {"kept": kept, "refused": len(files) - kept}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("key", "verify"))
    args = parser.parse_args(argv)
    if args.action == "verify":
        objects = Path(".git/lfs/objects")
        try:
            found = verify(objects)
        except OSError as error:  # Not entirely verified: nothing of it is used.
            shutil.rmtree(objects, ignore_errors=True)
            print(f"LFS cache dropped: {type(error).__name__}")
            return 0
        print(f"LFS cache: {found['kept']} objects verified, {found['refused']} refused")
        return 0
    line = "key=" + cache_key(Path.cwd())
    print(line)
    if output := os.environ.get("GITHUB_OUTPUT"):
        with open(output, "a", encoding="utf-8") as stream:
            stream.write(line + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

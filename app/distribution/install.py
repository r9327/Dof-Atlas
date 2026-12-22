"""Transactional Windows release slots; no modification of running binaries."""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import stat
import tempfile
import zipfile
from pathlib import Path
from typing import Callable

from .manifest import ManifestError, ReleaseFile, ReleaseManifest, verify_file, valid_path, valid_sha
from .startup_trace import record_startup_event
from .release_client import UpdateError
from .file_clone import clone_unchanged_cow

Progress = Callable[[int, int], None]
_STATE_NAME = "state.json"
_RELEASE_METADATA_KEYS = (
    "app_version", "data_version", "schema_version", "source_sha",
    "entrypoint_size", "entrypoint_sha256",
)
_SLOT = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,119}\Z")


def _valid_slot(value: object) -> bool:
    return isinstance(value, str) and bool(_SLOT.fullmatch(value)) and not value.endswith(".")


def read_state(root: Path) -> dict:
    path = root / _STATE_NAME
    if not path.exists():
        return {"active": None, "previous": None, "pending": False}
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (ValueError, OSError) as exc:
        raise UpdateError("Broken installation state") from exc
    if not isinstance(doc, dict) or type(doc.get("pending")) is not bool:
        raise UpdateError("Invalid installation state")
    for key in ("active", "previous"):
        value = doc.get(key)
        if value is not None and (not _valid_slot(value)):
            raise UpdateError("Invalid release slot")
    return doc


def _write_state(root: Path, state: dict) -> None:
    root.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=".atlas-state-", dir=root)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(state, stream, sort_keys=True)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(name, root / _STATE_NAME)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def slot_path(root: Path, slot: str) -> Path:
    if not _valid_slot(slot):
        raise UpdateError("Invalid slot")
    return root / "versions" / slot


def active_executable(root: Path) -> Path | None:
    doc = read_state(root)
    slot = doc.get("active")
    if not slot:
        return None
    # Old first-install rollbacks left an unacknowledged EXE active while
    # marking its source blocked. Treat that legacy state as unusable even
    # before the launcher has a chance to migrate state.json.
    if (not doc.get("pending") and not doc.get("previous")
            and doc.get("source_sha")
            and doc.get("blocked_source_sha") == doc["source_sha"]):
        return None
    # entrypoint is committed by the verified installer, never fetched as a URL.
    relative = doc.get("entrypoint")
    if not isinstance(relative, str):
        raise UpdateError("Missing executable path")
    try:
        valid_path(relative)
    except ManifestError as exc:
        raise UpdateError("Invalid active executable path") from exc
    result = slot_path(root, slot) / relative
    if not result.is_file() or result.is_symlink():
        raise UpdateError("Installed executable missing")
    size, digest = doc.get("entrypoint_size"), doc.get("entrypoint_sha256")
    if size is not None or digest is not None:
        try:
            if type(size) is not int or size < 0:
                raise ManifestError("Invalid installed binary size")
            valid_sha(digest)
        except ManifestError as exc:
            raise UpdateError("Invalid installed binary integrity metadata") from exc
        if not verify_file(result, ReleaseFile(relative, size, digest)):
            raise UpdateError("Installed executable is corrupt; repair required")
    return result


def rollback_pending(root: Path) -> bool:
    state = read_state(root)
    # Compatibility: older launchers could persist a failed first candidate
    # with pending=False and blocked_source_sha equal to the *active* SHA.
    # It must be deactivated before any new network/update path uses its
    # files as a supposedly healthy installed base.
    legacy_failed_first = (
        not state["pending"] and bool(state.get("active"))
        and not state.get("previous") and bool(state.get("source_sha"))
        and state.get("blocked_source_sha") == state["source_sha"]
    )
    if not state["pending"] and not legacy_failed_first:
        return False
    old = state.get("previous")
    if old and slot_path(root, old).is_dir():
        # A rollback is not safe merely because the directory still exists.
        # Refuse to point the active state at a missing/corrupt previous EXE.
        # Modern releases carry size and SHA-256; legacy slots at least need
        # a regular executable before the fallback can be attempted.
        entrypoint = state.get("previous_entrypoint") or "AtlasApp/AtlasApp.exe"
        try:
            valid_path(entrypoint)
            if not entrypoint.casefold().endswith(".exe"):
                raise ManifestError("Previous executable path is not an EXE")
        except ManifestError as exc:
            raise UpdateError("Previous rollback executable path is invalid") from exc
        previous_exe = slot_path(root, old) / entrypoint
        if previous_exe.is_symlink() or not previous_exe.is_file():
            raise UpdateError("Previous rollback executable is missing or unsafe")
        metadata = state.get("previous_metadata")
        if metadata is None:
            metadata = {}
        if not isinstance(metadata, dict) or set(metadata) - set(_RELEASE_METADATA_KEYS):
            raise UpdateError("Previous rollback metadata is invalid")
        size, digest = metadata.get("entrypoint_size"), metadata.get("entrypoint_sha256")
        if size is not None or digest is not None:
            try:
                if type(size) is not int or size < 0:
                    raise ManifestError("Previous binary size invalid")
                valid_sha(digest)
            except ManifestError as exc:
                raise UpdateError("Previous rollback digest metadata is invalid") from exc
            if not verify_file(previous_exe, ReleaseFile(entrypoint, size, digest)):
                raise UpdateError("Previous rollback executable is corrupt")
        blocked = state.get("source_sha")
        # Replace release metadata, don't overlay it. Legacy slots may
        # have no stored digest or source SHA; inheriting those of the
        # failed candidate would make a healthy old EXE fail verification.
        for key in _RELEASE_METADATA_KEYS:
            state.pop(key, None)
        state.update(active=old, previous=None, pending=False,
                     entrypoint=entrypoint, previous_entrypoint=None,
                     blocked_source_sha=blocked, **metadata)
        state.pop("previous_metadata", None)
        _write_state(root, state)
        return True
    # A failed first install has no known-good version to restore. Never
    # leave the unacknowledged candidate as the active executable: otherwise
    # a later offline/no-op launch would start the same failed EXE again.
    # Keep its slot on disk for diagnosis, and the bad source SHA so the
    # updater refuses that candidate until a different release is published.
    blocked = state.get("source_sha")
    state.update(active=None, previous=None, pending=False,
                 blocked_source_sha=blocked)
    for key in ("entrypoint", "previous_entrypoint", "previous_metadata",
                *_RELEASE_METADATA_KEYS):
        state.pop(key, None)
    _write_state(root, state)
    return False


def mark_healthy(root: Path) -> None:
    state = read_state(root)
    if state["pending"]:
        state["pending"] = False
        _write_state(root, state)


def _validate_archive(archive: zipfile.ZipFile, manifest: ReleaseManifest,
                      selected: set[str] | None = None) -> dict[str, zipfile.ZipInfo]:
    expected = {f.path: f for f in manifest.files if selected is None or f.path in selected}
    actual: dict[str, zipfile.ZipInfo] = {}
    seen: set[str] = set()
    for info in archive.infolist():
        if info.is_dir():
            dirname = info.filename.rstrip("/")
            # Only directory entries along the expected package tree.
            if dirname and not any(p.startswith(dirname + "/") for p in expected):
                raise UpdateError("Unexpected directory in archive")
            continue
        try:
            path = valid_path(info.filename)
        except ManifestError as exc:
            raise UpdateError("Unsafe archive path") from exc
        key = path.casefold()
        if key in seen or path not in expected:
            raise UpdateError("Unexpected/duplicate archive entry")
        seen.add(key)
        mode = info.external_attr >> 16
        if stat.S_ISLNK(mode) or (stat.S_IFMT(mode) and not stat.S_ISREG(mode)):
            raise UpdateError("Archive links and device files are forbidden")
        if info.file_size != expected[path].size or info.flag_bits & 0x1:
            raise UpdateError("Archive size mismatch or encrypted content")
        actual[path] = info
    if set(actual) != set(expected):
        raise UpdateError("Release archive missing required files")
    return actual


def _copy_unchanged_verified(source: Path, destination: Path, entry: ReleaseFile,
                             progress: Callable[[int], None] | None = None) -> None:
    """Copy one unchanged delta file and verify its SHA-256 in the same pass.

    The old two-pass flow hashed the full source and then read it again for a
    copy. We still verify every copied byte before the transaction commits.
    """
    try:
        if (source.is_symlink() or not source.is_file()
                or source.stat().st_size != entry.size):
            raise UpdateError("Unchanged base file was modified or missing")
        # ReFS extent clones share copy-on-write blocks, not mutable hardlinks.
        # Hash the finished target before it can become an active release slot.
        if clone_unchanged_cow(source, destination, entry.size):
            if not verify_file(destination, entry):
                raise UpdateError("Cloned base file failed release SHA-256")
            if progress is not None:
                progress(entry.size)
            return
        digest = hashlib.sha256()
        copied = 0
        with source.open("rb") as original, destination.open("xb") as output:
            for block in iter(lambda: original.read(1024 * 1024), b""):
                copied += len(block)
                if copied > entry.size:
                    raise UpdateError("Unchanged base file exceeded manifest size")
                digest.update(block)
                output.write(block)
                if progress is not None:
                    progress(copied)
        if copied != entry.size or digest.hexdigest() != entry.sha256:
            raise UpdateError("Unchanged base file was modified or missing")
    except OSError as exc:
        raise UpdateError("Unchanged base file cannot be copied safely") from exc


_FILE_INDEX_NAME = ".atlas-file-index.json"
_MAX_INDEX_BYTES = 32 * 1024**2


def _read_local_file_index(slot: Path, source_sha: str | None) -> dict[str, tuple[int, str]]:
    """Optional hint only; each reused file is ALWAYS SHA-verified separately.

    Without an index (legacy installation), don't trial-copy every changed
    file just to discover it differs; stream from the authoritative ZIP.
    """
    if not source_sha or slot.is_symlink():
        return {}
    path = slot / _FILE_INDEX_NAME
    try:
        if path.is_symlink() or not path.is_file() or path.stat().st_size > _MAX_INDEX_BYTES:
            return {}
        doc = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(doc, dict) or doc.get("source_sha") != source_sha:
            return {}
        rows = doc.get("files")
        if not isinstance(rows, dict):
            return {}
        result: dict[str, tuple[int, str]] = {}
        for name, pair in rows.items():
            if (not isinstance(name, str) or not isinstance(pair, list)
                    or len(pair) != 2 or type(pair[0]) is not int
                    or not isinstance(pair[1], str)):
                return {}
            result[name] = (pair[0], pair[1])
        return result
    except (OSError, ValueError, UnicodeError):
        return {}


def _write_local_file_index(stage: Path, manifest: ReleaseManifest) -> None:
    """Persist *hints*, not trusted signatures, for next release's fast reuse."""
    data = {
        "source_sha": manifest.source_sha,
        "files": {entry.path: [entry.size, entry.sha256] for entry in manifest.files},
    }
    (stage / _FILE_INDEX_NAME).write_text(
        json.dumps(data, separators=(",", ":"), sort_keys=True) + "\n",
        encoding="utf-8",
    )


def _commit_verified_slot(root: Path, state: dict, slot: str,
                          manifest: ReleaseManifest, *, same_active: bool) -> None:
    """Commit a fully verified slot; caller already checked every file digest."""
    prior = state.get("previous") if same_active else state.get("active")
    old_meta = state.get("previous_metadata") if same_active else {
        key: state[key] for key in _RELEASE_METADATA_KEYS if key in state
    }
    old_entrypoint = state.get("previous_entrypoint") if same_active else state.get("entrypoint")
    entrypoint_file = next(item for item in manifest.files if item.path == manifest.entrypoint)
    _write_state(root, {
        "active": slot, "previous": prior, "pending": True,
        "entrypoint": manifest.entrypoint,
        "previous_entrypoint": old_entrypoint if prior else None,
        "app_version": manifest.app_version,
        "data_version": manifest.data_version,
        "schema_version": manifest.schema_version,
        "source_sha": manifest.source_sha,
        "entrypoint_size": entrypoint_file.size,
        "entrypoint_sha256": entrypoint_file.sha256,
        "previous_metadata": old_meta or {},
    })
    record_startup_event("install_activation_committed")


def resume_verified_full_slot(root: Path, manifest: ReleaseManifest) -> bool:
    """Commit a complete orphaned full-release slot without opening an archive.

    Only a trusted, parsed remote manifest can authorize this path. No delta
    base verification is bypassed by install_release(delta=True).
    """
    if manifest.schema_version != 1:
        raise UpdateError("Unsupported data schema; updater upgrade required")
    state = read_state(root)
    slot = f"{manifest.app_version}-{manifest.source_sha[:12]}".replace("+", "_")
    if state.get("pending") or state.get("active") == slot:
        return False
    target = slot_path(root, slot)
    if not target.exists():
        return False
    if target.is_symlink() or not target.is_dir() or not all(
        verify_file(target / entry.path, entry) for entry in manifest.files
    ):
        raise UpdateError("Conflicting existing installation slot")
    _commit_verified_slot(root, state, slot, manifest, same_active=False)
    record_startup_event("install_orphan_slot_reused", verified_files=len(manifest.files))
    return True


def install_release(root: Path, archive_path: Path, manifest: ReleaseManifest,
                    progress: Progress | None = None, *, delta: bool = False) -> bool:
    """Stage, verify every byte, then atomically activate the new version.

    Returns False if this exact version is already installed/active.
    """
    if manifest.schema_version != 1:
        raise UpdateError("Unsupported data schema; updater upgrade required")
    state = read_state(root)
    if delta:
        if (manifest.delta is None or state.get("pending")
                or state.get("source_sha") != manifest.delta.base_source_sha
                or not state.get("active")):
            raise UpdateError("Local base does not match differential release")
    slot = f"{manifest.app_version}-{manifest.source_sha[:12]}".replace("+", "_")
    same_active = state.get("active") == slot
    if same_active:
        current = slot_path(root, slot)
        if current.is_dir() and all(verify_file(current / item.path, item) for item in manifest.files):
            record_startup_event("install_noop_verified", verified_files=len(manifest.files))
            return False
        # A missing or corrupt active slot is rebuilt in a fresh stage below.
    versions = root / "versions"
    versions.mkdir(parents=True, exist_ok=True)
    target = slot_path(root, slot)
    if not delta and not same_active and target.exists():
        # Reuse a verified orphan instead of re-copying a full release.
        # Delta installations always check the base in their normal path.
        if resume_verified_full_slot(root, manifest):
            return True
        raise UpdateError("Conflicting existing installation slot")
    stage = Path(tempfile.mkdtemp(prefix=".atlas-install-", dir=root))
    record_startup_event("install_stage_begin", delta=int(delta))
    previous_file_index = (
        _read_local_file_index(slot_path(root, state["active"]), state.get("source_sha"))
        if not delta and not same_active and state.get("active") else {}
    )
    try:
        with zipfile.ZipFile(archive_path) as package:
            entries = _validate_archive(package, manifest,
                                        set(manifest.delta.paths) if delta else None)
            total = sum(f.size for f in manifest.files)
            done = 0
            reused_bytes = 0
            reused_files = 0
            extracted_bytes = 0
            extracted_files = 0
            last_percent = -1

            def report_copied(complete: int) -> None:
                nonlocal last_percent
                # At most 101 events, including progress inside large unchanged
                # files. This avoids flooding the Tk queue on multi-GB deltas.
                percent = min(100, complete * 100 // max(total, 1))
                if progress is not None and percent > last_percent:
                    last_percent = percent
                    progress(complete, total)

            for entry in manifest.files:
                destination = stage / entry.path
                destination.parent.mkdir(parents=True, exist_ok=True)
                if delta and entry.path not in entries:
                    old = slot_path(root, state["active"]) / entry.path
                    _copy_unchanged_verified(
                        old, destination, entry,
                        lambda copied: report_copied(done + copied),
                    )
                    done += entry.size
                    reused_bytes += entry.size
                    reused_files += 1
                    report_copied(done)
                    continue
                # A full ZIP may still contain files identical to the previous
                # slot (e.g. different base SHA or failed delta). Try a verified
                # local reuse first; corrupt/missing local files fall back to
                # the release archive, never to unverified cached data.
                if previous_file_index.get(entry.path) == (entry.size, entry.sha256):
                    old = slot_path(root, state["active"]) / entry.path
                    if old.is_file() and not old.is_symlink():
                        try:
                            _copy_unchanged_verified(
                                old, destination, entry,
                                lambda copied: report_copied(done + copied),
                            )
                        except UpdateError:
                            destination.unlink(missing_ok=True)
                        else:
                            done += entry.size
                            reused_bytes += entry.size
                            reused_files += 1
                            report_copied(done)
                            continue
                digest = hashlib.sha256()
                count = 0
                with package.open(entries[entry.path]) as source, destination.open("xb") as output:
                    while True:
                        part = source.read(1024 * 1024)
                        if not part:
                            break
                        count += len(part)
                        if count > entry.size:
                            raise UpdateError("Decompressed file exceeds manifest limit")
                        output.write(part)
                        digest.update(part)
                        done += len(part)
                        report_copied(done)
                if count != entry.size or digest.hexdigest() != entry.sha256:
                    raise UpdateError("Release file SHA-256 validation failed")
                extracted_bytes += count
                extracted_files += 1
        if not (stage / manifest.entrypoint).is_file():
            raise UpdateError("Missing packaged application")
        _write_local_file_index(stage, manifest)
        record_startup_event(
            "install_stage_verified", reused_bytes=reused_bytes,
            reused_files=reused_files, decompressed_bytes=extracted_bytes,
            extracted_files=extracted_files, staged_bytes=reused_bytes + extracted_bytes,
        )
        if target.exists():
            if same_active:
                quarantine = root / "quarantine"
                quarantine.mkdir(parents=True, exist_ok=True)
                damaged = quarantine / (slot + "." + next(tempfile._get_candidate_names()))
                os.replace(target, damaged)
                try:
                    os.replace(stage, target)
                except OSError:
                    os.replace(damaged, target)
                    raise
            elif not target.is_dir() or any(not verify_file(target / e.path, e) for e in manifest.files):
                raise UpdateError("Conflicting existing installation slot")
        else:
            os.replace(stage, target)
        _commit_verified_slot(root, state, slot, manifest, same_active=same_active)
    except (OSError, zipfile.BadZipFile, RuntimeError) as exc:
        if isinstance(exc, UpdateError):
            raise
        raise UpdateError("Release extraction failed") from exc
    finally:
        shutil.rmtree(stage, ignore_errors=True)
    return True

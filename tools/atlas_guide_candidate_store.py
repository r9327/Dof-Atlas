"""Atomic candidate bundle storage for independently prepared Atlas guide routes.

This module NEVER writes into installed Atlas data, the Guide manifest, or
character progress. It does not activate a runtime route or claim certification.
It preserves multiple immutable candidates and an atomic local selection pointer.
"""
from __future__ import annotations

import copy
import hashlib
import json
import math
import os
import tempfile
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from app.modules.encyclopedia.services.guide_shared_route_contract import (
    GuideRouteContractError,
    project_authorized_guide,
)

# Static contract for Atlas Doctor's derived AI tool catalog; no import side effects.
TOOL_SPEC = {
    "schema_version": 1,
    "id": "atlas-guide-candidate-store",
    "role": "guide_staged_candidate_storage",
    "capabilities": ["guide","generation"],
    "modes": [
        "trusted_publish_api", "selection_lookup",
        "read_only_preview", "rollback_api",
    ],
    "cost_hint": "variable",
    "side_effects": "repo_mutation_explicit",
    "structured_output": True,
    "canonical": False,
    "recommended_tests": ["tests.test_atlas_guide_candidate_store"],
    "target_scopes": ["encyclopedia_guide"],
}

_FORMAT = "atlas-guide-candidate-store/v1"
_ROOT_MARKER = ".atlas-guide-candidates-v1.json"
_SELECTED = "selected.json"
_FORBIDDEN_PARTS = frozenset({".git", ".cache", "data", "saves", "profiles", "user_data"})
_NO_SELECTION = "NONE"
_MAX_STORE_METADATA_BYTES = 16 * 1024
_MAX_CANDIDATE_BYTES = 128 * 1024 * 1024


def _is_redirected(path: Path) -> bool:
    """Reject symlinks and Windows directory junctions at trust boundaries."""
    # Python 3.13 Path.is_junction() catches Windows reparse points that
    # is_symlink() deliberately does not classify as symbolic links.
    return path.is_symlink() or path.is_junction()


_PREVIEW_FIELDS = frozenset({
    "schema_version", "mode", "status", "certified", "source_sha256",
    "guide_count", "step_count", "action_count", "expected_guide_count",
    "expected_step_count", "is_partial", "routes",
})


def _json_bytes(value: Any) -> bytes:
    try:
        payload = json.dumps(
            value, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
            allow_nan=False,
        )
    except (TypeError, ValueError) as exc:
        raise GuideRouteContractError("candidate contains non-JSON-compatible values") from exc
    return (payload + "\n").encode("utf-8")


def _digest(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def _source_coordinates(value: Any) -> str:
    if value is None:
        return ""
    if (not isinstance(value, (list, tuple)) or len(value) != 2
            or any(type(number) is not int or abs(number) > 10000 for number in value)):
        raise GuideRouteContractError("invalid verified source coordinates")
    return f"{value[0]},{value[1]}"


def _validate_candidate(preview: dict[str, Any]) -> None:
    if not isinstance(preview, dict):
        raise GuideRouteContractError("preview must be a JSON object")
    if set(preview) != _PREVIEW_FIELDS:
        raise GuideRouteContractError("unexpected/missing candidate preview fields")
    if (type(preview.get("schema_version")) is not int
            or preview["schema_version"] != 1
            or preview.get("mode") != "DRY_RUN_ONLY"):
        raise GuideRouteContractError("preview must come from the dry-run importer")
    if preview.get("status") != "PREVIEW_ONLY_NOT_CERTIFIED" or preview.get("certified") is not False:
        raise GuideRouteContractError("candidate must remain NOT_CERTIFIED")
    source_hash = preview.get("source_sha256")
    if (not isinstance(source_hash, str) or source_hash == "0" * 64
            or len(source_hash) != 64 or any(
                char not in "0123456789abcdef" for char in source_hash
            )):
        raise GuideRouteContractError("missing source SHA-256")
    routes = preview.get("routes")
    if not isinstance(routes, list) or not routes:
        raise GuideRouteContractError("nonempty projected routes required")
    ids: set[str] = set()
    count = 0
    for route in routes:
        if not isinstance(route, dict) or route.get("source_compliance") != "NOT_CERTIFIED":
            raise GuideRouteContractError("route cannot claim certification")
        identifier = route.get("id")
        if not isinstance(identifier, str) or not identifier.startswith("source_guide:"):
            raise GuideRouteContractError("invalid candidate route ID")
        if identifier in ids:
            raise GuideRouteContractError("duplicate candidate route")
        ids.add(identifier)
        steps = route.get("steps")
        if not isinstance(steps, list) or not steps:
            raise GuideRouteContractError("route without steps")
        keys: set[str] = set()
        for step in steps:
            if not isinstance(step, dict):
                raise GuideRouteContractError("invalid projected step")
            key = step.get("manual_stage_id")
            source_step_id = step.get("source_step_id")
            chapter = step.get("manual_chapter_id")
            if (not isinstance(source_step_id, str)
                    or not isinstance(chapter, str)
                    or not isinstance(key, str)
                    or key != f"source:{chapter}:{source_step_id}"
                    or identifier != f"source_guide:{chapter}"
                    or key in keys):
                raise GuideRouteContractError("invalid/duplicate canonical stage identity")
            keys.add(key)
            metadata = step.get("manual_runtime_metadata")
            if not isinstance(metadata, dict) or not isinstance(
                metadata.get("source_step"), dict
            ):
                raise GuideRouteContractError("missing original source step")
            source_step = metadata["source_step"]
            if str(source_step.get("source_step_id")) != source_step_id:
                raise GuideRouteContractError("stage identity differs from original source")
            if (step.get("manual_title") != source_step.get("title")
                    or step.get("manual_route_position")
                    != _source_coordinates(source_step.get("coordinates"))
                    or step.get("manual_quest_ids") != source_step.get("quest_ids", [])
                    or step.get("manual_quest_names") != source_step.get("quest_names", [])
                    or step.get("hard_runtime_gates") != source_step.get("prerequisites", [])):
                raise GuideRouteContractError("stage title, position or prerequisites altered")
            actions = source_step.get("actions")
            if not isinstance(actions, list) or not actions or any(
                not isinstance(item, dict) for item in actions
            ):
                raise GuideRouteContractError("invalid original source actions")
            sections = step.get("manual_sections")
            if not isinstance(sections, dict):
                raise GuideRouteContractError("missing projected UI sections")
            order = ("prepare", "now", "opportunity", "keep", "boss", "before_leave")
            if set(sections) - set(order):
                raise GuideRouteContractError("unexpected projected UI section")
            presented: list[tuple[str, dict[str, Any]]] = []
            rendered: list[dict[str, Any]] = []
            for section in order:
                rows = sections.get(section, [])
                if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
                    raise GuideRouteContractError("invalid projected UI rows")
                presented.extend((section, row) for row in rows)
                if section != "prepare":
                    rendered.extend(rows)
            if len(presented) != len(actions):
                raise GuideRouteContractError("projected UI action coverage mismatch")
            if step.get("manual_lines") != rendered:
                raise GuideRouteContractError("rendered UI lines differ from projected sections")
            authored_ids = [str(action.get("action_id")) for action in actions]
            if step.get("manual_source_action_order") != authored_ids:
                raise GuideRouteContractError("original source action ordering changed")
            by_action_id = {
                row.get("source_action_id"): (section, row)
                for section, row in presented
            }
            if len(by_action_id) != len(actions) or any(
                action_id not in by_action_id for action_id in authored_ids
            ):
                raise GuideRouteContractError("missing/duplicate projected source action")
            resource_names: list[str] = []
            preparation: list[dict[str, Any]] = []
            for action in actions:
                section, row = by_action_id[str(action["action_id"])]
                kind = action.get("kind")
                if not isinstance(kind, str):
                    raise GuideRouteContractError("invalid source action kind")
                expected_section = action.get("section", {
                    "prepare": "prepare", "warning": "before_leave",
                    "keep": "keep",
                }.get(kind, "now"))
                expected_kind = ("combat" if kind in {"fight", "combat"} else
                                 "warning" if kind == "warning" else "action")
                position = _source_coordinates(action.get("coordinates")) or (
                    _source_coordinates(source_step.get("coordinates"))
                )
                if (section != expected_section
                        or row.get("source_section") != section
                        or row.get("source_action_id") != str(action.get("action_id"))
                        or row.get("source_action_kind") != kind
                        or row.get("source_action") != action
                        or row.get("kind") != expected_kind
                        or row.get("text") != action.get("text")
                        or row.get("position") != (f"[{position}]" if position else "")):
                    raise GuideRouteContractError("projected UI action altered or reordered")
                items = action.get("items")
                if items is not None:
                    if not isinstance(items, list) or any(not isinstance(i, dict) for i in items):
                        raise GuideRouteContractError("invalid original source items")
                    for item_index, item in enumerate(items):
                        name = item.get("name")
                        if not isinstance(name, str) or not name:
                            raise GuideRouteContractError("invalid source resource")
                        if name not in resource_names:
                            resource_names.append(name)
                        if section == "prepare":
                            entry = {
                                "name": name, "quantity": item.get("quantity"),
                                "item_id": item.get("item_id"),
                                "source_action_id": str(action.get("action_id")),
                                "occurrence_id": f"{action.get('action_id')}:{item_index}",
                            }
                            for optional_field in ("consumption", "quantity_scope"):
                                if optional_field in item:
                                    entry[optional_field] = item[optional_field]
                            preparation.append(entry)
            if step.get("manual_resource_names") != resource_names:
                raise GuideRouteContractError("resource copy links missing from UI")
            if step.get("a_preparer") != preparation:
                raise GuideRouteContractError("preparation panel differs from source items")
        # No alternate rendering fields can sneak into a candidate bundle:
        # round-trip the original authorized step documents through the one
        # canonical adapter and demand identical UI data, including header,
        # page indexes, source flags, and any future schema extension.
        source_meta = route.get("source_guide_metadata")
        if not isinstance(source_meta, dict) or "steps" in source_meta:
            raise GuideRouteContractError("missing/invalid original guide metadata")
        if not isinstance(source_meta.get("title"), str):
            raise GuideRouteContractError("missing canonical source guide title")
        original = dict(source_meta)
        original["steps"] = [
            card["manual_runtime_metadata"]["source_step"] for card in steps
        ]
        reconstructed = project_authorized_guide(original)
        if reconstructed != route:
            raise GuideRouteContractError(
                "candidate route differs from canonical source-to-UI projection"
            )
        count += len(steps)
    for label in ("guide_count", "step_count", "action_count",
                  "expected_guide_count", "expected_step_count"):
        if type(preview.get(label)) is not int or preview[label] <= 0:
            raise GuideRouteContractError(f"invalid candidate {label}")
    if type(preview.get("is_partial")) is not bool:
        raise GuideRouteContractError("invalid candidate partial marker")
    if preview["guide_count"] != len(routes) or preview["step_count"] != count:
        raise GuideRouteContractError("preview coverage mismatch")
    action_count = sum(
        len(step["manual_runtime_metadata"]["source_step"]["actions"])
        for route in routes for step in route["steps"]
    )
    if preview["action_count"] != action_count:
        raise GuideRouteContractError("candidate action coverage mismatch")
    if preview["is_partial"]:
        if (preview["guide_count"] > preview["expected_guide_count"]
                or preview["step_count"] > preview["expected_step_count"]):
            raise GuideRouteContractError(
                "partial candidate exceeds the declared guide/step limits"
            )
    else:
        if preview["guide_count"] != preview["expected_guide_count"]:
            raise GuideRouteContractError("incomplete full guide inventory")
        if preview["step_count"] != preview["expected_step_count"]:
            raise GuideRouteContractError("incomplete full step inventory")


def _safe_root(root: Path) -> Path:
    # Path.absolute() preserves '..': artifacts/../app would otherwise
    # appear to be within the allowed staging directory.
    if ".." in Path(root).parts:
        raise GuideRouteContractError("parent traversal in candidate root")
    candidate = Path(root).absolute()
    if _is_redirected(candidate):
        raise GuideRouteContractError("symlink or junction candidate root not supported")
    if any(part.casefold() in _FORBIDDEN_PARTS for part in candidate.parts):
        raise GuideRouteContractError("candidate root must not be an Atlas data/save/cache directory")
    # An explicit staging root may be outside the checkout or inside its
    # disposable artifacts/ directory. Never accept a source, CI-policy,
    # user-data or UI directory merely because it was initially empty.
    # The store cannot reliably know a Windows install path, so this is an
    # additional source-tree guard, not a substitute for the forbidden parts.
    source_root = Path(__file__).resolve().parents[1]
    try:
        within_checkout = candidate.relative_to(source_root)
    except ValueError:
        within_checkout = None
    if within_checkout is not None and (
        len(within_checkout.parts) < 2
        or within_checkout.parts[0].casefold() != "artifacts"
    ):
        raise GuideRouteContractError(
            "candidate root must be outside repository sources or under artifacts/"
        )
    if candidate.is_file():
        raise GuideRouteContractError("candidate root is a file")
    for parent in candidate.parents:
        if _is_redirected(parent):
            raise GuideRouteContractError("symlinked parent is not supported")
    return candidate


def _sync_file(path: Path, contents: bytes) -> None:
    with path.open("xb") as stream:
        stream.write(contents)
        stream.flush()
        os.fsync(stream.fileno())


def _atomic_file(path: Path, content: bytes) -> None:
    if _is_redirected(path) or _is_redirected(path.parent):
        raise GuideRouteContractError("symlink in candidate output path")
    # Same directory guarantees a same-volume os.replace on Windows.
    fd, name = tempfile.mkstemp(prefix=".atlas-stage-", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def _read_json(path: Path, *, verified_payload: bytes | None = None) -> dict[str, Any]:
    if _is_redirected(path):
        raise GuideRouteContractError(f"symlinked candidate metadata: {path.name}")

    def no_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        data: dict[str, Any] = {}
        for key, value in pairs:
            if key in data:
                raise ValueError(f"duplicate JSON key {key!r}")
            data[key] = value
        return data

    def no_nonfinite(value: str) -> Any:
        raise ValueError(f"non-finite JSON constant {value!r}")

    def finite_float(value: str) -> float:
        parsed = float(value)
        if not math.isfinite(parsed):
            raise ValueError(f"out-of-range JSON float {value!r}")
        return parsed

    try:
        # A content-addressed generation is verified from exact bytes.
        # Reopening its path after hashing would allow a second, different
        # document to be parsed if the generation changed between reads.
        if verified_payload is None:
            with path.open("rb") as stream:
                payload = stream.read(_MAX_STORE_METADATA_BYTES + 1)
            if not payload or len(payload) > _MAX_STORE_METADATA_BYTES:
                raise ValueError("store metadata is empty or oversized")
        else:
            payload = verified_payload
            if not payload or len(payload) > _MAX_CANDIDATE_BYTES:
                raise ValueError("candidate generation is empty or oversized")
        text = payload.decode("utf-8")
        result = json.loads(
            text,
            object_pairs_hook=no_duplicate_keys,
            parse_constant=no_nonfinite,
            parse_float=finite_float,
        )
    except (ValueError, OSError, RecursionError) as exc:
        raise GuideRouteContractError(f"invalid store file: {path.name}: {exc}") from exc
    if not isinstance(result, dict):
        raise GuideRouteContractError(f"invalid store JSON object: {path.name}")
    return result


def _check_root_marker(root: Path) -> None:
    marker = _read_json(root / _ROOT_MARKER)
    if (set(marker) != {"format", "runtime_activation"}
            or marker.get("format") != _FORMAT
            or marker.get("runtime_activation") is not False):
        raise GuideRouteContractError("not a candidate store: wrong candidate directory marker")


@contextmanager
def _locked(root: Path) -> Iterator[Path]:
    root = _safe_root(root)
    # No implicit adoption of existing directories with arbitrary user data.
    if not root.exists():
        root.mkdir(parents=True, exist_ok=False)
    if not root.is_dir():
        raise GuideRouteContractError("candidate store is not a directory")
    marker = root / _ROOT_MARKER
    if not marker.exists():
        if list(root.iterdir()):
            raise GuideRouteContractError("unmanaged nonempty candidate directory")
        _sync_file(marker, _json_bytes({"format": _FORMAT, "runtime_activation": False}))
    _check_root_marker(root)
    lock = root / ".writer.lock"
    try:
        lock.mkdir()
    except FileExistsError as exc:
        raise GuideRouteContractError("concurrent publisher or interrupted write: manual review required") from exc
    try:
        yield root
    finally:
        # Only the owner of a successfully created lock removes it.
        lock.rmdir()


def _checked_pointer(value: Any, label: str) -> str:
    if not isinstance(value, str) or (value != _NO_SELECTION and (
        value == "0" * 64 or len(value) != 64
        or any(x not in "0123456789abcdef" for x in value)
    )):
        raise GuideRouteContractError(f"invalid {label}: SHA-256 or NONE required")
    return value


def _selection(root: Path) -> str:
    path = root / _SELECTED
    # A dangling symlink reports exists() == False; it is NOT an empty store.
    if _is_redirected(path):
        raise GuideRouteContractError("symlinked candidate selection")
    if not path.exists():
        return _NO_SELECTION
    doc = _read_json(path)
    value = doc.get("candidate_sha256")
    if (set(doc) != {"format", "candidate_sha256", "runtime_activation"}
            or doc.get("format") != _FORMAT
            or doc.get("runtime_activation") is not False):
        raise GuideRouteContractError("invalid selection marker")
    return _checked_pointer(value, "selection")


def _candidate_file(root: Path, digest: str) -> Path:
    return root / "generations" / (digest + ".json")


def _verify_generation(root: Path, digest: str) -> dict[str, Any] | None:
    """Validate and return the document parsed from the *hashed* bytes once."""
    if digest == _NO_SELECTION:
        return None
    path = _candidate_file(root, digest)
    if _is_redirected(path) or _is_redirected(path.parent):
        raise GuideRouteContractError("symlinked candidate generation")
    try:
        with path.open("rb") as stream:
            payload = stream.read(_MAX_CANDIDATE_BYTES + 1)
    except OSError as exc:
        raise GuideRouteContractError(f"missing candidate generation: {digest}") from exc
    if not payload or len(payload) > _MAX_CANDIDATE_BYTES:
        raise GuideRouteContractError("candidate generation is empty or oversized")
    if _digest(payload) != digest:
        raise GuideRouteContractError(f"candidate generation SHA mismatch: {digest}")
    preview = _read_json(path, verified_payload=payload)
    _validate_candidate(preview)
    return preview


def publish_candidate(
    preview: dict[str, Any],
    *,
    root: Path,
    expected_selected: str = _NO_SELECTION,
) -> dict[str, Any]:
    """Immutable candidate + atomic CAS selection; not a live Atlas install.

    The expected selection must be from a fresh call to selected_candidate()
    or explicitly NONE when initializing. A stale selection fails closed.
    """
    _validate_candidate(preview)
    _checked_pointer(expected_selected, "expected_selected")
    payload = _json_bytes(preview)
    if len(payload) > _MAX_CANDIDATE_BYTES:
        raise GuideRouteContractError("candidate generation exceeds 128 MiB")
    digest = _digest(payload)
    # An attempted CAS against a non-existent store can never succeed.
    # Do not leave a newly managed directory behind on a predictable failure.
    if expected_selected != _NO_SELECTION and not _safe_root(root).exists():
        raise GuideRouteContractError("stale candidate selection; store is missing")
    with _locked(root) as store:
        old = _selection(store)
        _verify_generation(store, old)
        if old != expected_selected:
            raise GuideRouteContractError("stale candidate selection; compare-and-swap rejected")
        folder = store / "generations"
        if _is_redirected(folder):
            raise GuideRouteContractError("symlinked candidate generations directory")
        folder.mkdir(exist_ok=True)
        target = _candidate_file(store, digest)
        if target.exists():
            _verify_generation(store, digest)
        else:
            # Never write partial bytes directly to a content-addressed name.
            # Commit an fsynced temp file atomically; failure leaves either
            # no generation or a complete one, while selection stays old.
            _atomic_file(target, payload)
        selection_path = store / _SELECTED
        # Even when os.replace() succeeds, an I/O wrapper can raise before
        # returning. The pointer may already have moved: restoration must
        # cover the write itself, not only the subsequent integrity check.
        try:
            _atomic_file(selection_path, _json_bytes({
                "format": _FORMAT, "candidate_sha256": digest,
                "runtime_activation": False,
            }))
            if _selection(store) != digest:
                raise GuideRouteContractError("post-write candidate selection mismatch")
            _verify_generation(store, digest)
        except (GuideRouteContractError, OSError) as exc:
            # Never leave a failed publication selected. Immutable generations
            # are retained; restore only the CAS pointer and verify the old
            # selection before reporting a clean rollback.
            try:
                _atomic_file(selection_path, _json_bytes({
                    "format": _FORMAT, "candidate_sha256": old,
                    "runtime_activation": False,
                }))
                if _selection(store) != old:
                    raise GuideRouteContractError("rollback selection mismatch")
                _verify_generation(store, old)
            except (GuideRouteContractError, OSError) as rollback_exc:
                raise GuideRouteContractError(
                    "post-write verification and rollback failed; manual review required"
                ) from rollback_exc
            raise GuideRouteContractError(
                "post-write verification failed; previous selection restored"
            ) from exc
    return {
        "status": "CANDIDATE_STORED_NOT_ACTIVE",
        "candidate_sha256": digest, "previous_sha256": old,
        "certified": False, "runtime_activation": False,
    }


def selected_candidate(root: Path) -> str:
    """Read and verify a managed selection; reject any invalid/foreign directory."""
    root = _safe_root(root)
    _check_root_marker(root)
    value = _selection(root)
    _verify_generation(root, value)
    _check_root_marker(root)
    if _selection(root) != value:
        raise GuideRouteContractError("candidate selection changed during lookup")
    return value


def read_selected_preview(
    *, root: Path, expected_selected: str,
) -> dict[str, Any]:
    """Explicit read-only inspection of ONE pinned staged generation.

    This never grants installation, certification or character progress. The
    caller must provide the exact SHA from its earlier selected_candidate()
    observation; neither a missing store nor a stale selection is accepted.
    The returned document is detached JSON, not a live mutable store handle.
    """
    digest = _checked_pointer(expected_selected, "expected_selected")
    if digest == _NO_SELECTION:
        raise GuideRouteContractError("no staged candidate selected for preview")
    root = _safe_root(root)
    _check_root_marker(root)
    if _selection(root) != digest:
        raise GuideRouteContractError("stale candidate preview selection")
    # This returns the exact parsed bytes whose SHA was verified. Never
    # re-open the candidate after hashing or reconstruct the source route.
    preview = _verify_generation(root, digest)
    if preview is None:
        raise GuideRouteContractError("missing candidate for preview")
    # A publisher can atomically change selected.json while the generation
    # is being read. Reject the outdated snapshot instead of displaying it.
    _check_root_marker(root)
    if _selection(root) != digest:
        raise GuideRouteContractError("candidate selection changed during preview")
    return preview


def list_selected_preview_routes(
    *, root: Path, expected_selected: str,
) -> dict[str, Any]:
    """Explicit metadata-only catalogue snapshot for staged, non-live routes.

    One inspection returns only route identities/titles/counts, never full
    action bodies. This is not an application startup dependency and does
    not expose an uncertified candidate through the live Guide catalogue.
    """
    preview = read_selected_preview(root=root, expected_selected=expected_selected)
    routes = []
    for route in preview["routes"]:
        steps = route["steps"]
        routes.append({
            "id": route["id"],
            "title": route["source_guide_metadata"]["title"],
            "step_count": len(steps),
            "action_count": sum(
                len(card["manual_runtime_metadata"]["source_step"]["actions"])
                for card in steps
            ),
        })
    return {
        "status": "STAGED_PREVIEW_ONLY",
        "candidate_sha256": expected_selected,
        "source_sha256": preview["source_sha256"],
        "route_count": len(routes),
        "routes": routes,
        "certified": False,
        "runtime_activation": False,
    }


def read_selected_route(
    *, root: Path, expected_selected: str, route_id: str,
) -> dict[str, Any]:
    """Return a detached canonical source card route for an explicit preview.

    Preview routing is not an application catalog, publishing operation or
    authorization to mutate character progress. No default or first-guide
    fallback: the caller must name exactly one projected route identity.
    """
    if not isinstance(route_id, str) or not route_id.startswith("source_guide:"):
        raise GuideRouteContractError("explicit canonical source route ID required")
    preview = read_selected_preview(root=root, expected_selected=expected_selected)
    matches = [
        route for route in preview["routes"] if route.get("id") == route_id
    ]
    if len(matches) != 1:
        raise GuideRouteContractError("unknown or ambiguous staged preview route")
    return copy.deepcopy(matches[0])


def read_selected_step(
    *, root: Path, expected_selected: str,
    route_id: str, stage_id: str,
) -> dict[str, Any]:
    """Return one pinned canonical card by *stable source* ID, never index.

    Only explicit offline preview tooling should call this function. A
    reordered or inserted source step preserves its identity, while missing
    or ambiguous stage IDs fail rather than showing the wrong instruction.
    """
    if not isinstance(stage_id, str) or not stage_id.startswith("source:"):
        raise GuideRouteContractError("explicit canonical source stage ID required")
    route = read_selected_route(
        root=root, expected_selected=expected_selected, route_id=route_id,
    )
    matches = [
        card for card in route["steps"] if card.get("manual_stage_id") == stage_id
    ]
    if len(matches) != 1:
        raise GuideRouteContractError("unknown or ambiguous staged preview step")
    return copy.deepcopy(matches[0])


def rollback_candidate(
    *,
    root: Path,
    expected_selected: str,
    restore_sha256: str = _NO_SELECTION,
) -> dict[str, Any]:
    """CAS rollback of the candidate selection only, never character progress."""
    _checked_pointer(expected_selected, "expected_selected")
    _checked_pointer(restore_sha256, "restore_sha256")
    root = _safe_root(root)
    # Rollback is never a store initializer. Missing/foreign roots fail
    # without creating a marker, lock, generations or selected.json.
    if not root.is_dir() or not (root / _ROOT_MARKER).is_file():
        raise GuideRouteContractError("missing managed candidate store for rollback")
    with _locked(root) as store:
        actual = _selection(store)
        _verify_generation(store, actual)
        if actual != expected_selected:
            raise GuideRouteContractError("stale rollback; selection changed")
        if restore_sha256 != _NO_SELECTION:
            _verify_generation(store, restore_sha256)
        selection_path = store / _SELECTED
        try:
            _atomic_file(selection_path, _json_bytes({
                "format": _FORMAT, "candidate_sha256": restore_sha256,
                "runtime_activation": False,
            }))
            # A rollback is also a publication of the selection pointer.
            # Re-read exact selected bytes, then verify their generation.
            if _selection(store) != restore_sha256:
                raise GuideRouteContractError("rollback post-write selection mismatch")
            _verify_generation(store, restore_sha256)
        except (GuideRouteContractError, OSError) as exc:
            try:
                _atomic_file(selection_path, _json_bytes({
                    "format": _FORMAT, "candidate_sha256": actual,
                    "runtime_activation": False,
                }))
                if _selection(store) != actual:
                    raise GuideRouteContractError("rollback recovery selection mismatch")
                _verify_generation(store, actual)
            except (GuideRouteContractError, OSError) as recovery_exc:
                raise GuideRouteContractError(
                    "rollback and recovery failed; manual review required"
                ) from recovery_exc
            raise GuideRouteContractError(
                "rollback verification failed; original selection restored"
            ) from exc
    return {"status": "CANDIDATE_ROLLED_BACK_NOT_ACTIVE",
            "candidate_sha256": restore_sha256, "certified": False}


__all__ = [
    "publish_candidate", "selected_candidate", "rollback_candidate",
    "read_selected_preview", "read_selected_route",
    "list_selected_preview_routes", "read_selected_step",
]

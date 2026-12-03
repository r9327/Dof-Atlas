"""Fail-closed bridge from independently attested packaged routes to the shared Guide reader.

This module neither certifies a guide nor discovers/stages candidates. The caller
must supply a trusted package directory, an exact file digest and an independent
revocable witness; JSON from a guide never acts as its own authorization.
"""
from __future__ import annotations

import hashlib
import hmac
import json
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import Any, Callable, Mapping

from app.modules.encyclopedia.services.guide_shared_route_contract import (
    GuideRouteContractError,
    _identifier as _canonical_source_identifier,
    project_authorized_guide,
)

# guide ID, projected file SHA, authorized source SHA, exact app HEAD, receipt ID
Witness = Callable[[str, str, str, str, str], bool]
_MAX_ROUTE_BYTES = 16 * 1024 * 1024
_HASH_CHUNK_BYTES = 256 * 1024
_MAX_REGISTRY_BYTES = 256 * 1024
_MAX_GUIDES = 95
_CATALOG_CATEGORIES = {
    "dofus": "Dofus", "alignements": "Alignements",
    "iles": "Îles", "dimensions": "Dimensions",
    "evenements": "Événements",
}


def _catalog_step_ids(value: Any, total: int) -> tuple[str, ...]:
    """Bound and freeze the exact authored identities, never entire cards."""
    if (type(total) is not int or not 0 < total <= 10000
            or not isinstance(value, (list, tuple)) or len(value) != total):
        raise GuidePackageBlocked("Invalid source step identity inventory")
    if any(not isinstance(item, str) for item in value):
        raise GuidePackageBlocked("Source step identities must be canonical strings")
    ids = tuple(value)
    try:
        for item in ids:
            _canonical_source_identifier(item, "source step ID")
    except GuideRouteContractError as exc:
        raise GuidePackageBlocked("Invalid source step identity") from exc
    if len(set(ids)) != total:
        raise GuidePackageBlocked("Duplicate source step identity")
    return ids


def trusted_catalog_entries(provider, known_ids):
    """Validate bounded metadata only; never load a route or trust its self-claims."""
    from itertools import islice
    from app.modules.encyclopedia.models.guide import Guide

    if not callable(provider):
        return ()
    try:
        listed = tuple(islice(provider(), _MAX_GUIDES + 1))
        if len(listed) > _MAX_GUIDES:
            return ()
        seen = set()
        for item in listed:
            if (not isinstance(item, Guide) or item.id not in known_ids
                    or item.id in seen or not item.id.startswith("source_guide:")
                    or item.category not in _CATALOG_CATEGORIES
                    or item.parts or item.sections or item.raw or item.context_entities
                    or type(item.total_steps) is not int or not 0 < item.total_steps <= 10000):
                return ()
            _canonical_source_identifier(item.id.removeprefix("source_guide:"), "source guide ID")
            if item.source_step_ids is not None:
                if not isinstance(item.source_step_ids, tuple):
                    return ()
                _catalog_step_ids(item.source_step_ids, item.total_steps)
            seen.add(item.id)
        return listed
    except Exception:
        return ()


def source_catalog_progress(guide, character_key, progress_service):
    """Count only current pinned identities, without loading or rewriting a route."""
    from app.core.character_identity import is_character_key

    ids = guide.source_step_ids
    if ids is None:
        # Legacy summaries remain browsable, but a count alone cannot identify
        # retired stages or prove completion. The existing card UI renders
        # zero denominator as unknown, never as a false 100 percent.
        return (0, 0, "Progression inconnue")
    try:
        ids = _catalog_step_ids(ids, guide.total_steps)
    except GuidePackageBlocked:
        return (0, 0, "Progression inconnue")
    total = len(ids)
    prefix = "source:" + guide.id.removeprefix("source_guide:") + ":"
    done = 0
    if progress_service is not None and is_character_key(character_key):
        checked = progress_service.manual_steps(character_key, guide.id)
        done = sum(prefix + item in checked for item in ids)
    return (done, total, "Terminé" if done == total
            else "En cours" if done else "Non commencé")


class GuidePackageBlocked(ValueError):
    """A source bundle is not safe or independently approved for runtime."""


def _json_bytes(route: dict[str, Any]) -> bytes:
    """Canonical package bytes retained for the offline publisher."""
    return json.dumps(
        route, ensure_ascii=False, sort_keys=True,
        separators=(",", ":"), allow_nan=False,
    ).encode("utf-8")


def _route_sha256(route: dict[str, Any]) -> str:
    """Hash canonical UTF-8 JSON without retaining a second serialized route.

    Keep the existing strict, sorted-key encoding (including JSON scalar
    types). Iteration bounds the temporary allocation to individual JSON
    fragments rather than concatenating all embedded source images.
    """
    encoder = json.JSONEncoder(
        ensure_ascii=False, sort_keys=True,
        separators=(",", ":"), allow_nan=False,
    )
    digest = hashlib.sha256()
    for fragment in encoder.iterencode(route):
        digest.update(fragment.encode("utf-8"))
    return digest.hexdigest()


def _no_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise GuidePackageBlocked(f"Duplicate package JSON field: {key}")
        result[key] = value
    return result


def _reject_constant(value: str) -> None:
    raise GuidePackageBlocked(f"Invalid JSON number: {value}")


def _redirected(path: Path) -> bool:
    return path.is_symlink() or (hasattr(path, "is_junction") and path.is_junction())


@dataclass(frozen=True, slots=True)
class GuidePackageEntry:
    """Trusted publisher metadata, supplied separately from the route file."""

    guide_id: str
    filename: str
    sha256: str
    source_sha256: str
    head_sha: str
    certificate_ref: str

    def __post_init__(self) -> None:
        if not isinstance(self.guide_id, str) or not self.guide_id.startswith("source_guide:"):
            raise GuidePackageBlocked("Non-canonical source Guide identifier")
        try:
            _canonical_source_identifier(
                self.guide_id.removeprefix("source_guide:"), "source guide ID",
            )
        except ValueError as exc:
            raise GuidePackageBlocked("Unsafe source Guide identifier") from exc
        if not isinstance(self.filename, str) or not self.filename.endswith(".json"):
            raise GuidePackageBlocked("A packaged Guide needs a JSON filename")
        # Only single filenames, never relative paths / drive letters / traversal.
        stem = self.filename[:-5]
        try:
            _canonical_source_identifier(stem, "package filename")
        except ValueError as exc:
            raise GuidePackageBlocked("Unsafe packaged Guide filename") from exc
        if stem in {".", ".."} or "/" in self.filename or "\\" in self.filename:
            raise GuidePackageBlocked("Package path traversal is forbidden")
        # Windows device aliases remain reserved even with a JSON extension.
        device = stem.partition(".")[0].upper()
        if (device in {"CON", "PRN", "AUX", "NUL"}
                or (len(device) == 4 and device[:3] in {"COM", "LPT"}
                    and device[3] in "0123456789")):
            raise GuidePackageBlocked("Reserved Windows package filename")
        if (not isinstance(self.sha256, str) or len(self.sha256) != 64
                or any(char not in "0123456789abcdef" for char in self.sha256)
                or self.sha256 == "0" * 64):
            raise GuidePackageBlocked("A lowercase pinned SHA-256 is required")
        if (not isinstance(self.source_sha256, str) or len(self.source_sha256) != 64
                or any(char not in "0123456789abcdef" for char in self.source_sha256)
                or self.source_sha256 == "0" * 64):
            raise GuidePackageBlocked("A pinned authorized source SHA-256 is required")
        if (not isinstance(self.head_sha, str) or len(self.head_sha) != 40
                or any(char not in "0123456789abcdef" for char in self.head_sha)
                or self.head_sha == "0" * 40):
            raise GuidePackageBlocked("A pinned exact app Git HEAD is required")
        if (not isinstance(self.certificate_ref, str)
                or not self.certificate_ref.strip()
                or len(self.certificate_ref) > 256):
            raise GuidePackageBlocked("Independent certificate reference required")


class GuideTrustedSourcePackage:
    """Explicit, lazy, one-file-per-guide loader with a revocable trust gate.

    No real guide is registered by default. The independent witness must bind
    certificate_ref and exact file SHA to the named Guide, including source
    permissions and manual/Windows evidence. Returning True in a unit test is
    only synthetic proof of this interface, never a certificate.
    """

    def __init__(
        self,
        root: Path,
        entries: Mapping[str, GuidePackageEntry],
        *,
        build_head_sha: str,
        witness: Witness | None,
    ) -> None:
        if (not isinstance(build_head_sha, str) or len(build_head_sha) != 40
                or any(c not in "0123456789abcdef" for c in build_head_sha)
                or build_head_sha == "0" * 40):
            raise GuidePackageBlocked("Trusted build HEAD must be an exact Git SHA")
        if not callable(witness):
            raise GuidePackageBlocked("Independent trusted witness required")
        self.root = Path(root)
        for boundary in (self.root, *self.root.parents):
            if _redirected(boundary):
                raise GuidePackageBlocked("Redirected package directory")
        if not self.root.is_dir():
            raise GuidePackageBlocked("Trusted package directory missing")
        if not isinstance(entries, Mapping) or len(entries) > _MAX_GUIDES:
            raise GuidePackageBlocked("Invalid bounded Guide registry")
        self._entries = dict(entries)
        self._build_head_sha = build_head_sha
        for guide_id, entry in self._entries.items():
            if not isinstance(entry, GuidePackageEntry) or guide_id != entry.guide_id:
                raise GuidePackageBlocked("Entry key and source identity differ")
            if not hmac.compare_digest(entry.head_sha, build_head_sha):
                raise GuidePackageBlocked("Certificate belongs to a different app HEAD")
        # Windows filenames are case-insensitive.
        if len({entry.filename.casefold() for entry in self._entries.values()}) != len(self._entries):
            raise GuidePackageBlocked("One packaged file cannot own two Guide identities")
        self._witness = witness
        # Only tiny SHA strings are retained, never all projected guide routes.
        self._loaded: dict[str, tuple[str, str]] = {}
        self._registry_catalog: Mapping[str, Mapping[str, Any]] | None = None

    @classmethod
    def from_pinned_registry(
        cls, root: Path, raw: bytes, *,
        expected_registry_sha256: str, build_head_sha: str,
        witness: Witness | None,
    ) -> GuideTrustedSourcePackage:
        """Bind an externally pinned metadata registry to the existing loader.

        The trusted composition owner supplies the digest independently of the
        registry bytes and the revocable per-guide certificate witness. A hash
        alone never certifies content, and this API never reads a guide route.
        """
        if (not isinstance(raw, bytes) or not 0 < len(raw) <= _MAX_REGISTRY_BYTES
                or not isinstance(expected_registry_sha256, str)
                or len(expected_registry_sha256) != 64
                or any(c not in "0123456789abcdef" for c in expected_registry_sha256)
                or not hmac.compare_digest(hashlib.sha256(raw).hexdigest(),
                                           expected_registry_sha256)):
            raise GuidePackageBlocked("Guide registry digest or size mismatch")
        try:
            document = json.loads(raw.decode("utf-8"), object_pairs_hook=_no_duplicate_keys,
                                  parse_constant=_reject_constant)
        except (ValueError, RecursionError) as exc:
            raise GuidePackageBlocked("Invalid strict Guide registry JSON") from exc
        if (not isinstance(document, dict)
                or set(document) != {"schema_version", "head_sha", "guides"}
                or type(document["schema_version"]) is not int
                or document["schema_version"] != 1
                or document["head_sha"] != build_head_sha
                or not isinstance(document["guides"], list)
                or len(document["guides"]) > _MAX_GUIDES):
            raise GuidePackageBlocked("Invalid or stale Guide registry contract")
        entries: dict[str, GuidePackageEntry] = {}
        summaries: dict[str, Mapping[str, Any]] = {}
        for record in document["guides"]:
            if (not isinstance(record, dict) or set(record) != {"entry", "summary"}
                    or not isinstance(record["entry"], dict)
                    or not isinstance(record["summary"], dict)
                    or not {"title", "category", "total_steps"} <= set(record["summary"])
                    or set(record["summary"]) - {"title", "category", "total_steps", "description", "source_step_ids"}):
                raise GuidePackageBlocked("Invalid Guide registry row")
            try:
                entry = GuidePackageEntry(**record["entry"])
            except (TypeError, GuidePackageBlocked) as exc:
                raise GuidePackageBlocked("Invalid Guide registry entry") from exc
            if entry.guide_id in entries:
                raise GuidePackageBlocked("Duplicate Guide registry identity")
            entries[entry.guide_id] = entry
            summary = dict(record["summary"])
            model = cls._catalog_model(entry.guide_id, summary)
            if model.source_step_ids is not None:
                summary["source_step_ids"] = model.source_step_ids
            summaries[entry.guide_id] = MappingProxyType(summary)
        package = cls(root, entries, build_head_sha=build_head_sha, witness=witness)
        package._registry_catalog = MappingProxyType(summaries)
        return package

    def encyclopedia_arguments(
        self, quest_progress: Any, achievement_progress: Any, guide_progress: Any,
        *,
        gate_evaluators: Mapping[str, Callable[[str, dict[str, Any]], bool]] | None = None,
        zaap_planners: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        """One consistent, lazy injection into the existing EncyclopediaPage."""
        summaries = self._registry_catalog
        if summaries is None:
            raise GuidePackageBlocked("Independently pinned Guide registry required")
        factories = self.factories(
            quest_progress, achievement_progress, guide_progress,
            gate_evaluators=gate_evaluators, zaap_planners=zaap_planners,
        )
        if not factories:
            return {}  # No provider or activation for an empty registry.
        return {
            "imported_source_factories": factories,
            "imported_source_authorizer": self.authorize,
            "imported_source_catalog_provider": lambda: self.catalog_guides(summaries),
        }

    def _attested(self, entry: GuidePackageEntry) -> bool:
        try:
            return self._witness(
                entry.guide_id, entry.sha256, entry.source_sha256,
                self._build_head_sha, entry.certificate_ref,
            ) is True
        except Exception:
            return False

    def load_route(self, guide_id: str) -> dict[str, Any]:
        """Read one exact installed route only when explicitly selected."""
        entry = self._entries.get(guide_id)
        if entry is None:
            raise GuidePackageBlocked("Unknown packaged Guide")
        # A failed reload must not leave the previous successful receipt
        # usable after files or certificates are restored.
        self._loaded.pop(guide_id, None)
        file = self.root / entry.filename
        if (any(_redirected(boundary) for boundary in
                (self.root, *self.root.parents, file)) or not file.is_file()):
            raise GuidePackageBlocked("Missing or redirected packaged Guide")
        try:
            with file.open("rb") as stream:
                raw = stream.read(_MAX_ROUTE_BYTES + 1)
            if not raw or len(raw) > _MAX_ROUTE_BYTES:
                raise GuidePackageBlocked("Packaged Guide exceeds the size limit")
            digest = hashlib.sha256(raw).hexdigest()
            if not hmac.compare_digest(digest, entry.sha256):
                raise GuidePackageBlocked("Packaged Guide SHA-256 mismatch")
            if not self._attested(entry):
                raise GuidePackageBlocked("Independent Guide certificate missing or revoked")
            route = json.loads(
                raw.decode("utf-8"),
                object_pairs_hook=_no_duplicate_keys,
                parse_constant=_reject_constant,
            )
            # The parsed snapshot now owns the source; do not keep the
            # installed byte buffer during reconstruction and verification.
            del raw
        except GuidePackageBlocked:
            # Preserve explicit duplicate-key and strict-number rejection details.
            raise
        except (OSError, ValueError, OverflowError, RecursionError) as exc:
            # The JSON decoder can also raise for excessive nesting or integer
            # digit limits. Malformed files must fail as controlled package blocks.
            raise GuidePackageBlocked("Unable to read strict packaged Guide JSON") from exc
        if (not isinstance(route, dict)
                or route.get("id") != entry.guide_id
                or route.get("source_compliance") != "NOT_CERTIFIED"
                or not isinstance(route.get("steps"), list)
                or not route["steps"]):
            raise GuidePackageBlocked("Invalid or mismatched projected Guide route")
        if (self._registry_catalog is not None
                and len(route["steps"]) != self._registry_catalog[guide_id]["total_steps"]):
            raise GuidePackageBlocked("Packaged Guide count differs from pinned registry")
        # Rebuild the canonical reader representation from the exact authored
        # steps embedded in this projected route. A matching file SHA alone
        # cannot prove that the renderer faithfully exposes the source actions:
        # reject changed UI sections, hidden steps, injected text and rerouting.
        try:
            metadata = route.get("source_guide_metadata")
            if not isinstance(metadata, dict):
                raise GuidePackageBlocked("Missing canonical source Guide metadata")
            source_steps = []
            for card in route["steps"]:
                if not isinstance(card, dict):
                    raise GuidePackageBlocked("Malformed projected Guide step")
                runtime = card.get("manual_runtime_metadata")
                source_step = (
                    runtime.get("source_step")
                    if isinstance(runtime, dict) else None
                )
                if not isinstance(source_step, dict):
                    raise GuidePackageBlocked("Missing original authored source step")
                source_steps.append(source_step)
            reconstructed = project_authorized_guide({
                **metadata, "steps": source_steps,
            })
            if self._registry_catalog is not None:
                pinned_ids = self._registry_catalog[guide_id].get("source_step_ids")
                if (pinned_ids is not None and tuple(
                        card["source_step_id"] for card in reconstructed["steps"]
                ) != pinned_ids):
                    raise GuidePackageBlocked("Packaged Guide identities differ from pinned registry")
            route_digest = _route_sha256(route)
            if not hmac.compare_digest(_route_sha256(reconstructed), route_digest):
                raise GuidePackageBlocked("Projected Guide differs from authored source")
        except (GuideRouteContractError, TypeError, ValueError, OverflowError, RecursionError) as exc:
            if isinstance(exc, GuidePackageBlocked):
                raise
            raise GuidePackageBlocked("Invalid canonical source projection") from exc
        # External witnesses can modify the filesystem while attesting.
        # Bind the successful load to the bytes still installed afterwards.
        if not self._installed_bytes_match(entry):
            raise GuidePackageBlocked("Packaged Guide changed during attestation")
        self._loaded[guide_id] = (entry.sha256, route_digest)
        return route

    def _installed_bytes_match(self, entry: GuidePackageEntry) -> bool:
        """Fail closed if a packaged route was modified or replaced after opening."""
        try:
            path = self.root / entry.filename
            if (any(_redirected(boundary) for boundary in
                    (self.root, *self.root.parents, path)) or not path.is_file()):
                return False
            digest = hashlib.sha256()
            total = 0
            with path.open("rb") as stream:
                while True:
                    payload = stream.read(min(_HASH_CHUNK_BYTES, _MAX_ROUTE_BYTES - total + 1))
                    if not payload:
                        break
                    total += len(payload)
                    if total > _MAX_ROUTE_BYTES:
                        return False
                    digest.update(payload)
            return total > 0 and hmac.compare_digest(digest.hexdigest(), entry.sha256)
        except OSError:
            return False

    def authorize(self, guide_id: str, route: dict[str, Any]) -> bool:
        """Recheck installed bytes, exact in-memory snapshot and revocable witness."""
        entry = self._entries.get(guide_id)
        receipt = self._loaded.get(guide_id)
        if entry is None or receipt is None or not isinstance(route, dict):
            return False
        if not hmac.compare_digest(receipt[0], entry.sha256):
            return False
        if route.get("id") != guide_id or route.get("source_compliance") != "NOT_CERTIFIED":
            return False
        # Run the external callback before the final route/byte checks.
        # A callback that changes either snapshot or revokes the load receipt
        # must not leave one last authorized write.
        if not self._attested(entry):
            return False
        try:
            current = _route_sha256(route)
        except (TypeError, ValueError, OverflowError, RecursionError):
            return False
        return (
            self._loaded.get(guide_id) == receipt
            and hmac.compare_digest(receipt[1], current)
            and self._installed_bytes_match(entry)
        )

    @staticmethod
    def _catalog_model(guide_id: str, summary: Mapping[str, Any]) -> Any:
        from app.modules.encyclopedia.models.guide import Guide
        from app.core.text import normalize_key

        if not isinstance(summary, Mapping):
            raise GuidePackageBlocked("Invalid trusted Guide summary")
        title = summary.get("title")
        category = summary.get("category")
        total = summary.get("total_steps")
        description = summary.get("description", "")
        if (not isinstance(title, str) or not title.strip()
                or len(title) > 180 or not isinstance(category, str)
                or category not in _CATALOG_CATEGORIES
                or type(total) is not int or not 0 < total <= 10000
                or not isinstance(description, str) or len(description) > 600):
            raise GuidePackageBlocked("Invalid trusted Guide catalogue fields")
        ids = (_catalog_step_ids(summary["source_step_ids"], total)
               if "source_step_ids" in summary else None)
        return Guide(
            id=guide_id, title=title.strip(), category=category,
            category_label=_CATALOG_CATEGORIES[category],
            description=description, total_steps=total, source_step_ids=ids,
            search_text=normalize_key(f"{title} {category} {description}"),
        )

    def catalog_guides(self, summaries: Mapping[str, Mapping[str, Any]]) -> tuple[Any, ...]:
        """Publish only trusted, revocable Home metadata without loading routes."""
        if not isinstance(summaries, Mapping):
            raise GuidePackageBlocked("Trusted Guide catalogue must be a mapping")
        if self._registry_catalog is not None:
            # Accept the JSON list representation as well as our frozen tuple.
            # Snapshot before callbacks; never let a mutable caller change the
            # pinned identities while catalogue models are being published.
            normalized = {}
            for guide_id, summary in summaries.items():
                if not isinstance(summary, Mapping):
                    raise GuidePackageBlocked("Invalid trusted Guide summary")
                snapshot = dict(summary)
                if "source_step_ids" in snapshot:
                    snapshot["source_step_ids"] = _catalog_step_ids(
                        snapshot["source_step_ids"], snapshot.get("total_steps"),
                    )
                normalized[guide_id] = snapshot
            if normalized != self._registry_catalog:
                raise GuidePackageBlocked("Catalogue differs from independently pinned registry")
            summaries = self._registry_catalog
        guides = []
        for guide_id, summary in summaries.items():
            entry = self._entries.get(guide_id)
            if entry is None:
                raise GuidePackageBlocked("Unregistered trusted Guide summary")
            model = self._catalog_model(guide_id, summary)
            if self._attested(entry):
                guides.append(model)
        return tuple(sorted(
            guides,
            key=lambda g: (list(_CATALOG_CATEGORIES).index(g.category), g.title.casefold(), g.id),
        ))

    def progress_gate_evaluator(
        self, guide_id: str, quest_progress: Any, achievement_progress: Any,
    ) -> Callable[[str, dict[str, Any]], bool]:
        """Explicit opt-in for a reviewed guide's conjunctive quest/success gates.

        Use the existing progression services; no automatic registration, game
        facts or authorization. Other conditions need a guide-specific policy.
        """
        from app.core.character_identity import is_character_key

        if not isinstance(guide_id, str) or guide_id not in self._entries:
            raise GuidePackageBlocked("Unregistered source Guide gate evaluator")
        source_id = guide_id.removeprefix("source_guide:")

        def evaluate(character_key: str, card: dict[str, Any]) -> bool:
            if not is_character_key(character_key) or not isinstance(card, dict):
                return False
            step_id = card.get("source_step_id")
            gates = card.get("hard_runtime_gates")
            if (not isinstance(step_id, str) or not step_id
                    or card.get("manual_chapter_id") != source_id
                    or card.get("manual_stage_id") != f"source:{source_id}:{step_id}"
                    or not isinstance(gates, list) or not gates):
                return False
            for gate in gates:
                if not isinstance(gate, dict):
                    return False
                if "quest_id" in gate:
                    role, progress = "quest", quest_progress
                elif "achievement_id" in gate:
                    role, progress = "achievement", achievement_progress
                else:
                    return False
                id_key = f"{role}_id"
                if set(gate) != {id_key} and (
                    set(gate) != {id_key, "name", "source_kind"}
                    or gate["source_kind"] != f"{role}_prerequisite"
                    or not isinstance(gate["name"], str) or not gate["name"].strip()
                ):
                    return False
                identity = gate[id_key]
                if type(identity) is not int or identity <= 0:
                    return False
                checker = getattr(progress, f"is_{role}_completed", None)
                if not callable(checker) or checker(character_key, identity) is not True:
                    return False
            return True

        return evaluate

    def factories(
        self, quest_progress: Any, achievement_progress: Any, guide_progress: Any,
        *,
        gate_evaluators: Mapping[str, Callable[[str, dict[str, Any]], bool]] | None = None,
        zaap_planners: Mapping[str, Any] | None = None,
    ) -> dict[str, Callable[[], Any]]:
        """Adapter for EncyclopediaPage(imported_source_factories=...).

        Only the trusted composition owner may register qualified per-guide
        prerequisite evaluators. No evaluator is ever inferred from source JSON,
        and a missing evaluator keeps hard gates blocked rather than bypassed.
        Factories retain tiny registry references, not all route bytes.
        """
        if gate_evaluators is not None and not isinstance(gate_evaluators, Mapping):
            raise GuidePackageBlocked("Trusted per-guide gate registry must be a mapping")
        evaluators = dict(gate_evaluators or {})
        for guide_id, evaluator in evaluators.items():
            if guide_id not in self._entries or not callable(evaluator):
                raise GuidePackageBlocked("Unregistered or invalid source Guide gate evaluator")
        if zaap_planners is not None and not isinstance(zaap_planners, Mapping):
            raise GuidePackageBlocked("Trusted Zaap planner registry must be a mapping")
        from app.modules.encyclopedia.services.guide_route_planner import (
            VerifiedZaapTravelPlanner,
        )
        planners = dict(zaap_planners or {})
        for guide_id, planner in planners.items():
            if (guide_id not in self._entries
                    or type(planner) is not VerifiedZaapTravelPlanner):
                raise GuidePackageBlocked("Unregistered or invalid verified Zaap planner")

        def make(
            guide_id: str,
            evaluator: Callable[[str, dict[str, Any]], bool] | None,
            planner: Callable[[tuple[int, int], tuple[str, ...]], Any] | None,
        ) -> Callable[[], Any]:
            def build() -> Any:
                from app.modules.encyclopedia.services.guide_imported_manual_runtime_service import (
                    ImportedSourceManualRuntimeService,
                )
                return ImportedSourceManualRuntimeService(
                    quest_progress, achievement_progress, guide_progress,
                    route=self.load_route(guide_id),
                    gate_evaluator=evaluator,
                    verified_zaap_planner=planner,
                )
            return build
        return {
            guide_id: make(guide_id, evaluators.get(guide_id), planners.get(guide_id))
            for guide_id in self._entries
        }


__all__ = [
    "GuidePackageBlocked", "GuidePackageEntry", "GuideTrustedSourcePackage",
]

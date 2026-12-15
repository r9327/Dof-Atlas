"""Continuous original-source Guide reading with viewport-sized pages.

A reading page is ONLY presentation. The untouched source cards keep their
original IDs, complete authored blocks, prerequisites, and progress contract.
No generated step headings, guessed Quest order, or sentence splitting.
"""
from __future__ import annotations

import copy
import math
import re
from typing import Any

from app.core.map_coordinates import BRACKETED_POSITION_RE, normalize_coordinate_pair

SOURCE_PAGE_TARGET_LINES = 18


def _remaining_runs(runs: list[dict[str, Any]], prefix: str) -> list[dict[str, Any]]:
    """Strip an explicitly indexed prerequisite prefix without altering runs."""
    size = len(prefix)
    remaining = []
    for run in runs:
        if size >= len(run["text"]):
            size -= len(run["text"])
            continue
        item = dict(run)
        item["text"] = item["text"][size:]
        size = 0
        remaining.append(item)
    if size or not remaining:
        raise ValueError("Invalid source prerequisite prefix")
    return remaining


_TRAVEL_LEAD = re.compile(
    r"(?:(?:ensuite|puis) +)?(?:allez|rendez-vous) +(?:en|à)|"
    r"(?:(?:then|next) +)?(?:go|head) +to", re.IGNORECASE,
)
_DUNGEON_ACTION = re.compile(
    r"\b(?:effectuez|effectuer|faites|faire|terminez|terminer|"
    r"parlez\s+(?:au|aux|à)\s+[^.!?;:\n]+?\s+pour\s+effectuer)"
    r"\s+(?:(?:le|ce)\s+)?donjon\b"
    r"|\b(?:complete|run|finish)\s+(?:(?:the|this)\s+)?dungeon\b", re.IGNORECASE,
)
_TRAVEL_TAIL = re.compile(r"(?:\[zaap:\s*-?\d+\s*,\s*-?\d+\s*\])?\s*\.?", re.IGNORECASE)
_MONSTER_AMOUNT = re.compile(r"\s*([1-9][0-9]{0,8})\s*[x×]?\s*", re.IGNORECASE)


def _compact_travel_runs(runs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    text = "".join(run["text"] for run in runs).strip()
    match = BRACKETED_POSITION_RE.search(text)
    if (
        match and _TRAVEL_LEAD.fullmatch(text[:match.start()].strip())
        and _TRAVEL_TAIL.fullmatch(text[match.end():].strip())
        and not any(run.get("href") or run.get("entity_id") for run in runs)
        and normalize_coordinate_pair(*match.groups()) is not None
    ):
        for run in runs:
            if run["text"].strip() == match.group():
                return [{**run, "text": match.group()}]
        return [{"role": "position", "text": match.group()}]
    return runs


def source_monster_target(item: dict[str, Any]) -> tuple[int, int, str] | None:
    runs = item.get("runs") or []
    typed = [i for i, run in enumerate(runs)
             if run.get("role") in {"monster", "boss"} and type(run.get("entity_id")) is int]
    if len(typed) != 1 or not item.get("id"):
        return None
    index = typed[0]
    amount = _MONSTER_AMOUNT.fullmatch("".join(run["text"] for run in runs[:index]))
    if amount is None or "".join(run["text"] for run in runs[index + 1:]).strip() not in {"", "."}:
        return None
    return runs[index]["entity_id"], int(amount[1]), runs[index]["text"].strip()


def source_dungeon_target(runs: list[dict[str, Any]]) -> int | None:
    ids = {run["entity_id"] for run in runs
           if run.get("role") == "dungeon" and type(run.get("entity_id")) is int}
    if len(ids) == 1 and _DUNGEON_ACTION.match("".join(run["text"] for run in runs).lstrip()):
        return next(iter(ids))
    return None


def source_route_blocks(
    rich: list[dict[str, Any]], card: dict[str, Any],
):
    """Yield the authored route blocks used for display and objective validation."""
    excluded = set(card.get("manual_prerequisite_block_indexes", ()))
    excluded.update(card.get("manual_preparation_block_indexes", ()))
    excluded.update(card.get("manual_reward_block_indexes", ()))
    inline = {
        entry["block_index"]: entry["prefix"]
        for entry in card.get("manual_prerequisite_inline_leads", ())
    }
    for block_index, block in enumerate(rich):
        if block_index in excluded:
            continue
        if block["type"] == "image" and block["alt"].strip().casefold() == "zaap":
            continue
        current = copy.deepcopy(block)
        if block_index in inline:
            if current["type"] != "paragraph":
                raise ValueError("Prerequisite prefix is not original prose")
            current["runs"] = _remaining_runs(current["runs"], inline[block_index])
        if current["type"] in {"paragraph", "heading"}:
            current["runs"] = _compact_travel_runs(current["runs"])
        if current["type"] == "checklist":
            for item in current["items"]:
                runs = item.get("runs") or []
                if runs:
                    item["runs"] = _compact_travel_runs(runs)
                yield block_index, {"type": "checklist_item", "item": item}
        else:
            yield block_index, current


def _shows_source_position(block: dict[str, Any], position: str) -> bool:
    if block["type"] == "checklist_item":
        item = block["item"]
        runs = item.get("runs") or [{"text": item["text"]}]
    else:
        runs = block.get("runs", ())
    return any(
        normalize_coordinate_pair(*match.groups()) == position
        for run in runs
        for match in BRACKETED_POSITION_RE.finditer(run["text"])
    )


def authored_reading_blocks(cards: Any) -> tuple[dict[str, Any], ...]:
    """Project source blocks in order for the coordinate-based reader."""
    result: list[dict[str, Any]] = []
    for source_index, card in enumerate(cards):
        original = (card.get("manual_runtime_metadata") or {}).get("source_step")
        if not isinstance(original, dict):
            raise ValueError(f"Source fiche {source_index + 1} has no original step")
        actions = original.get("actions")
        if not isinstance(actions, list) or len(actions) != 1:
            raise ValueError("One authored fiche must retain exactly one source action")
        rich = actions[0].get("rich_blocks")
        if not isinstance(rich, list):
            raise ValueError("Missing original source rich blocks")
        visible = tuple(source_route_blocks(rich, card))
        # The continuous reader hides the source heading. Retain its exact
        # coordinate when the authored route text has no equivalent position.
        coordinates = original.get("coordinates")
        if isinstance(coordinates, (tuple, list)) and len(coordinates) == 2:
            position = normalize_coordinate_pair(*(str(value) for value in coordinates))
            if position is not None and not any(
                _shows_source_position(block, position) for _, block in visible
            ):
                result.append({
                    "source_index": source_index,
                    "source_block_index": None,
                    "block": {"type": "paragraph", "runs": [
                        {"role": "position", "text": f"[{position}]"},
                    ]},
                })
        result.extend({
            "source_index": source_index,
            "source_block_index": block_index,
            "block": block,
        } for block_index, block in visible)
    return tuple(result)


_NATIVE_REVIEW_ID = re.compile(r"[1-9][0-9]*:(?:prise|objectif:[1-9][0-9]*)\Z")


def _native_review_ids(row: dict[str, Any]) -> tuple[str, ...]:
    if "native_action_ids" not in row:
        return ()
    ids = row["native_action_ids"]
    if (row.get("kind") != "action" or not isinstance(ids, list) or not ids
            or any(not isinstance(value, str) or not _NATIVE_REVIEW_ID.fullmatch(value)
                   for value in ids) or len(set(ids)) != len(ids)):
        raise ValueError("Invalid native action identities in review")
    return tuple(ids)


def native_action_review_cards(result,*,inventory_only=False,prefix_only=False):
    """Render a successful, isolated proposal in Atlas' existing read-only reader."""
    proof_only=(inventory_only and result.get("inventaire",{}).get("passages_objets")
                and result.get("taches_calculees")==result.get("taches_retenues"))
    partial_proof=(prefix_only and result.get("à_reprendre_au_journal")
                   and result.get("taches_calculees")==result.get("taches_retenues"))
    if not result.get("gain_retenu") and not (proof_only or partial_proof):
        raise ValueError("Aucune proposition réduisant les revisites à afficher")
    evidence=result["actions_detail"]
    phase={"prise":"Prise","objectif":"Objectif","rendu":"Rendu"}
    cards=[]
    def line(text,kind="action",*,native_ids=()):
        row={"kind":kind,"text":text}
        if native_ids:
            row["native_action_ids"]=list(native_ids)
        return row

    if result.get("stock_à_préparer") and (stock:=result["inventaire"]["stock_initial"]):
        # JSON serializes the native integer item keys as decimal strings.
        labels={str(r["objet"]):r["nom_objet"] for r in evidence.values() if "objet" in r}
        stock_by_id={str(item):qty for item,qty in stock.items()}
        if (len(stock_by_id)!=len(stock) or not set(stock_by_id)<=set(labels)
                or any(type(qty) is not int or qty<=0 for qty in stock_by_id.values())):
            raise ValueError("Stock de lecture sans identité ou quantité native")
        cards.append(("Préparation avant ce bloc",[
            line("Vérifie et réunis le stock suivant avant de commencer ; sinon conserve le parcours de référence.","warning"),
            *(line(f"{qty} × {labels[item]}") for item,qty in
              sorted(stock_by_id.items(),key=lambda entry:int(entry[0])))]))
    combat_groups=result.get("combats_mutualisables",())
    step_seq=[ident for stop in result["haltes_calculees"] for ident in stop["actions"]]
    if (step_seq!=result["taches_retenues"] or len(set(step_seq))!=len(step_seq)
            or set(step_seq)!=set(evidence)):
        raise ValueError("Étapes à afficher différentes du calcul retenu")
    if not isinstance(combat_groups,(list,tuple)):
        raise ValueError("Inventaire de combats mutualisés invalide")
    groups={}
    grouped=set()
    for group in combat_groups:
        if not isinstance(group,dict):
            raise ValueError("Combat mutualisé invalide")
        ids=_native_review_ids({"kind":"action","native_action_ids":group.get("actions")})
        if (len(ids)<2 or any(":objectif:" not in ident for ident in ids)
                or not set(ids)<=set(evidence) or grouped.intersection(ids)):
            raise ValueError("Combat mutualisé hors calcul retenu ou répété")
        quests=[int(ident.split(":",1)[0]) for ident in ids]
        facts=[evidence[ident] for ident in ids]
        if (len(set(quests))!=len(quests) or group.get("quêtes")!=quests
                or group.get("validation_en_jeu_requise") is not True
                or any(type(group.get(key)) is not int or group[key]<=0
                       for key in ("carte","monstre","quantité"))
                or any(not isinstance(fact,dict) or fact.get("phase")!="objectif"
                       or type(fact.get("type")) is not int or fact["type"]!=6
                       or any(type(fact.get(key)) is not int or fact[key]<=0
                              for key in ("carte","monstre","quantite"))
                       or fact["carte"]!=group["carte"] or fact["monstre"]!=group["monstre"]
                       for fact in facts)
                or group["quantité"]!=max(fact["quantite"] for fact in facts)):
            raise ValueError("Combat mutualisé différent des objectifs natifs")
        groups[ids[0]]=group
        grouped.update(ids)
    covered=grouped-set(groups)
    # Preserve exact map identity in the human-readable route when distinct
    # maps have identical displayed coordinates.
    locations = {}
    for row in evidence.values():
        locations.setdefault(tuple(row["position"]), set()).add(row["carte"])
    border = result["raccord_sortie"]
    locations.setdefault(tuple(border["position"]), set()).add(border["carte"])
    for stop in result["haltes_calculees"]:
        steps=[evidence[i] for i in stop["actions"]]
        if not steps or any(x["carte"]!=stop["carte"] for x in steps):
            raise ValueError("Halte calculée sans carte commune")
        x,y=steps[0]["position"]
        rows=[]
        for offset,(ident,row) in enumerate(zip(stop["actions"],steps,strict=True)):
            if ident in covered:
                continue
            if ident in groups:
                group=groups[ident]
                ids=group["actions"]
                if len(ids)<2 or ids!=stop["actions"][offset:offset+len(ids)]:
                    raise ValueError("Combat mutualisé hors ordre ou halte")
                # Context attached to either objective remains visible before
                # their common combat; it is not itself a progress identity.
                for member in ids:
                    rows.extend(line(f"Contexte · {context}","note")
                                for context in evidence[member].get("contexte_source",()))
                targets=" ; ".join(evidence[a]["texte"] for a in ids)
                rows.append(line(f"Combat commun possible · Vérifie que tous ces objectifs sont actifs : {targets}. "
                                 f"Prévois au moins {group['quantité']} du monstre requis dans un seul combat. "
                                 "Vérifie chaque objectif après le combat ; complète séparément ceux qui restent.",
                                 native_ids=ids))
            else:
                rows.extend(line(f"Contexte · {context}","note") for context in row.get("contexte_source",()))
                if row["phase"]=="prise":
                    rows.extend(line(f"Prérequis · {condition}","warning")
                                for condition in row.get("préalables_affichables",()))
                rows.append(line(f"{phase[row['phase']]} · {row['texte']}",native_ids=(ident,)))
        suffix = f" · carte {stop['carte']}" if len(locations[(x,y)]) > 1 else ""
        cards.append((f"Halte {len(cards)+1} [{x}, {y}]{suffix}",rows))
    if result["raccord_sortie"]["nécessaire"]:
        x,y=result["raccord_sortie"]["position"]
        suffix = f" (carte {border['carte']})" if len(locations[(x,y)]) > 1 else ""
        cards.append(("Raccord au parcours de référence",
                      [line(f"Reprends au dernier arrêt de la séquence de référence [{x}, {y}]{suffix}.")]))
    if result.get("à_reprendre_au_journal"):
        cards.append(("Arrêt du calcul · suite au journal",[
            line(f"« {item['titre']} » reste active. La carte d’un objectif suivant n’est pas confirmée : poursuis avec le journal.","warning")
            for item in result["à_reprendre_au_journal"]]))
    # Reading positions are not progress identities. Carry the original
    # native IDs on actionable rows, including every goal of shared combat.
    projected=[ident for _,lines in cards for row in lines
               for ident in row.get("native_action_ids",())]
    if projected!=step_seq:
        raise ValueError("Identités natives perdues ou répétées dans la lecture")
    reader=[]
    for i,(title,lines) in enumerate(cards,1):
        key=f"calcul-actions-{i}"
        reader.append({"source_step_id":key,"manual_stage_id":key,"manual_title":title,
                       "manual_source":True,"manual_review_only":True,
                       "manual_chapter_label":"Inventaire vérifié · scénario local" if inventory_only else "Ordre calculé · aperçu local",
                       "manual_sections":{"now":lines},
                       "hard_runtime_gates":[],"manual_quest_ids":[],
                       "manual_runtime_metadata":{"source_step":{"actions":[]}}})
    return tuple(reader)


def generated_route_review_cards(
    plan: dict[str, Any], *, reference: bool = False,
    reference_block_starts: tuple[int, ...] = (),
) -> tuple[dict[str, Any], ...]:
    """Project a local Ultime/Rush export, never a playable route.

    The generator owns the route calculation. Read the proven blocks in place
    of their original quest sheets, or explicitly request the original route
    or selected blocks by their first quest ID. Never fall back implicitly.
    Native identities remain evidence only; no progress keys are assigned.
    """
    if (not isinstance(plan, dict) or plan.get("non_certifie") is not True
            or plan.get("profil") not in {"succes", "dofus"} or type(reference) is not bool):
        raise ValueError("Expected an uncertified generated route")
    if (not isinstance(reference_block_starts, (list, tuple))
            or any(type(value) is not int or value <= 0 for value in reference_block_starts)
            or len(set(reference_block_starts)) != len(reference_block_starts)
            or (reference and reference_block_starts)):
        raise ValueError("Invalid generated reference block selection")
    selected_reference = frozenset(reference_block_starts)
    profile = plan["profil"]
    rows = plan.get("etapes")
    if not isinstance(rows, list) or not rows:
        raise ValueError("Generated route has no reference sheets")
    quest_ids = []
    for row in rows:
        if (not isinstance(row, dict) or type(row.get("quete")) is not int
                or row["quete"] <= 0):
            raise ValueError("Invalid generated quest identity")
        quest_ids.append(row["quete"])
    if len(set(quest_ids)) != len(quest_ids):
        raise ValueError("Repeated generated quest identity")

    def text(value):
        if not isinstance(value, str) or not value.strip():
            raise ValueError("Missing generated review text")
        return value

    def card(key, title, lines):
        identity = f"generated-review-{profile}-{key}"
        return {
            "source_step_id": identity, "manual_stage_id": identity,
            "manual_title": title, "manual_chapter_label": "Parcours local · non certifié",
            "manual_source": True, "manual_review_only": True,
            "manual_sections": {"now": lines}, "hard_runtime_gates": [],
            "manual_quest_ids": [], "manual_runtime_metadata": {"source_step": {"actions": []}},
        }

    def reference_card(row):
        title = text(row.get("nom"))
        actions = row.get("actions_locales")
        if not isinstance(actions, list) or not actions:
            raise ValueError("Missing original generated instructions")
        prerequisites = row.get("prealables_affichables")
        achievements = row.get("succes_donjons")
        if prerequisites is None:
            prerequisites = ()
        if achievements is None:
            achievements = ()
        if not isinstance(prerequisites, (list, tuple)) or not isinstance(achievements, (list, tuple)):
            raise ValueError("Invalid original generated prerequisites or achievements")
        lines = [{"kind": "note", "text": title}]
        lines.extend({"kind": "warning", "text": text(value)} for value in prerequisites)
        markers = {}
        for marker in achievements:
            if not isinstance(marker, dict):
                raise ValueError("Invalid generated achievement marker")
            anchor = marker.get("avant")
            if type(anchor) is not int or not 0 <= anchor < len(actions):
                raise ValueError("Generated achievement anchor outside original sheet")
            markers.setdefault(anchor, []).append({
                "kind": "note",
                "text": f"Succès de donjon — {text(marker.get('nom'))} : {text(marker.get('note'))}",
            })
        for index, action in enumerate(actions):
            lines.extend(markers.get(index, ()))
            lines.append({"kind": "action", "text": text(action)})
        return card(f"quest-{row['quete']}", title, lines)

    # The reference remains available even if a proposed optimization fails
    # review. Never silently choose that fallback in the optimized projection.
    if reference:
        return tuple(reference_card(row) for row in rows)

    # The compact reference export intentionally has no action inventory.
    # An explicitly empty inventory is a valid editorial result; an absent
    # inventory cannot establish that the generator found no optimized blocks.
    blocks = plan.get("blocs_actions_ordonnes")
    if not isinstance(blocks, (list, tuple)):
        raise ValueError("Missing or invalid generated action block inventory")
    by_start = {}
    last = 0
    for block in blocks:
        if not isinstance(block, dict):
            raise ValueError("Invalid generated action block")
        start, end = block.get("premiere_fiche"), block.get("derniere_fiche")
        if (type(start) is not int or type(end) is not int or not last < start < end <= len(rows)
                or block.get("quêtes") != quest_ids[start - 1:end]
                or any(row.get("succes_donjons") for row in rows[start - 1:end])):
            raise ValueError("Generated action block does not match reference sheets")
        by_start[start] = block
        last = end
    if not selected_reference <= {block["quêtes"][0] for block in by_start.values()}:
        raise ValueError("Unknown generated reference block selection")

    result = []
    index = 1
    while index <= len(rows):
        block = by_start.get(index)
        if block is None:
            result.append(reference_card(rows[index - 1]))
            index += 1
            continue
        # Even an optimized block must retain a readable original fallback.
        fallback_cards = tuple(reference_card(row) for row in rows[index - 1:block["derniere_fiche"]])
        if block["quêtes"][0] in selected_reference:
            result.extend(fallback_cards)
            index = block["derniere_fiche"] + 1
            continue
        actions = block.get("actions")
        if not isinstance(actions, dict) or actions.get("gain_retenu") is not True:
            raise ValueError("Generated action block has no proven selection")
        sequence = _native_review_ids({"kind": "action", "native_action_ids": actions.get("taches_retenues")})
        original = _native_review_ids({"kind": "action", "native_action_ids": actions.get("taches_avant")})
        if set(original) != set(sequence) or actions.get("taches_calculees") != list(sequence):
            raise ValueError("Generated block changes the original native action inventory")
        # This is a structural consumer check, not a second route solver.
        # Interleaving quests must preserve the order within each native chain.
        original_ranks = {identity: rank for rank, identity in enumerate(original)}
        last_rank_by_quest: dict[str, int] = {}
        for identity in sequence:
            quest = identity.split(":", 1)[0]
            rank = original_ranks[identity]
            if rank <= last_rank_by_quest.get(quest, -1):
                raise ValueError("Generated block changes a native quest action order")
            last_rank_by_quest[quest] = rank
        evidence = actions.get("actions_detail")
        if (not isinstance(evidence, dict) or set(sequence) != set(evidence)
                or {int(value.split(":")[0]) for value in sequence} != set(block["quêtes"])):
            raise ValueError("Generated action identities do not match block evidence")
        level, premium = block.get("niveau_minimum_du_scénario"), block.get("abonnement_requis")
        if type(level) is not int or level <= 0 or type(premium) is not bool:
            raise ValueError("Missing generated scenario conditions")
        prefix = f"block-{block['quêtes'][0]}"
        condition = (f"Bloc conditionnel · niveau minimum {level}."
                     + (" Abonnement requis." if premium else "")
                     + " Vérifier les prérequis et le stock ; sinon suivre le parcours de référence.")
        result.append(card(f"{prefix}-conditions", "Conditions du bloc", [
            {"kind": "warning", "text": condition},
        ]))
        reading = block.get("lecture")
        if not isinstance(reading, (list, tuple)) or not reading:
            raise ValueError("Missing generated block reading")
        # Reuse the producer's presentation contract, not its route solver.
        # Structural identities alone cannot prove text, stock or exit fidelity.
        try:
            expected_reading = native_action_review_cards(actions)
        except (AttributeError, IndexError, KeyError, TypeError, ValueError) as exc:
            raise ValueError("Invalid generated reading evidence") from exc
        if tuple(reading) != expected_reading:
            raise ValueError("Generated reading differs from native evidence")
        halts = actions.get("haltes_calculees")
        if not isinstance(halts, list) or not halts:
            raise ValueError("Missing calculated action halts")
        groups = {}
        for group in actions.get("combats_mutualisables", ()):
            if not isinstance(group, dict):
                raise ValueError("Invalid shared combat evidence")
            ids = _native_review_ids({"kind": "action", "native_action_ids": group.get("actions")})
            if len(ids) < 2 or ids[0] in groups or any(":objectif:" not in ident for ident in ids):
                raise ValueError("Invalid shared combat identities")
            groups[ids[0]] = ids
        seen_groups = set()
        halt_index = 0
        projected = []
        for number, sheet in enumerate(reading, 1):
            if not isinstance(sheet, dict) or sheet.get("manual_review_only") is not True:
                raise ValueError("Generated block reading must remain read-only")
            title = text(sheet.get("manual_title"))
            sections = sheet.get("manual_sections")
            lines = sections.get("now") if isinstance(sections, dict) else None
            if not isinstance(lines, list) or not lines:
                raise ValueError("Missing generated reading rows")
            lines = copy.deepcopy(lines)
            ids = []
            for line in lines:
                if (not isinstance(line, dict)
                        or line.get("kind") not in ("action", "note", "warning")
                        or set(line) - {"kind", "text", "native_action_ids"}):
                    # Only the checked native halt evidence may supply a
                    # structured position to this projection.
                    raise ValueError("Invalid generated reading row")
                text(line.get("text"))
                native = _native_review_ids(line)
                if native:
                    if native != groups.get(native[0], (native[0],)):
                        raise ValueError("Generated action row changes shared combat grouping")
                    if native[0] in groups:
                        seen_groups.add(native[0])
                    ids.extend(native)
            if ids:
                locations = []
                for identity in ids:
                    fact = evidence.get(identity)
                    pos = fact.get("position") if isinstance(fact, dict) else None
                    map_id = fact.get("carte") if isinstance(fact, dict) else None
                    if (not isinstance(pos, list) or len(pos) != 2
                            or any(type(value) is not int for value in pos)
                            or normalize_coordinate_pair(*(str(value) for value in pos)) is None
                            or type(map_id) is not int or map_id <= 0):
                        raise ValueError("Missing native location for generated action")
                    locations.append((map_id, *pos))
                if len(set(locations)) != 1:
                    raise ValueError("Generated reading combines different action maps")
                map_id, x, y = locations[0]
                halt = halts[halt_index] if halt_index < len(halts) else None
                if (not isinstance(halt, dict) or halt.get("carte") != map_id
                        or halt.get("actions") != ids):
                    raise ValueError("Generated reading changes calculated halt")
                halt_index += 1
                # The shared reading page hides sheet titles. Keep the
                # proven destination and distinguish maps with equal coordinates.
                lines.insert(0, {"kind": "note", "text": f"Carte {map_id}",
                                 "position": f"[{x}, {y}]"})
                projected.extend(ids)
            else:
                lines.insert(0, {"kind": "note", "text": title})
            result.append(card(f"{prefix}-{number}", title, lines))
        if (tuple(projected) != sequence or halt_index != len(halts)
                or seen_groups != set(groups)):
            raise ValueError("Generated reading loses or reorders native actions")
        index = block["derniere_fiche"] + 1
    return tuple(result)


def review_candidate_reading_blocks(cards: Any) -> tuple[dict[str, Any], ...]:
    """Read-only review pages using existing source or generated action labels.

    Original source IDs remain intact. Generated native identities are only
    evidence; no candidate action gains gameplay authority.
    """
    result: list[dict[str, Any]] = []
    seen_native: set[str] = set()
    for source_index, card in enumerate(cards):
        if card.get("manual_review_only") is not True or not card.get("source_step_id"):
            raise ValueError("Preview pagination requires typed review-only source IDs")
        sections = card.get("manual_sections") or {}
        rows = sections.get("now", ()) if isinstance(sections, dict) else ()
        if not isinstance(rows, (tuple, list)):
            raise ValueError("Invalid authored preview actions")
        for source_action_index, row in enumerate(rows):
            if not isinstance(row, dict):
                raise ValueError("Invalid authored preview action")
            native_ids = _native_review_ids(row)
            text = str(row.get("text") or "").strip()
            if not text:
                if native_ids:
                    raise ValueError("Native review action has no instruction")
                continue
            if seen_native.intersection(native_ids):
                raise ValueError("Repeated native action in review")
            seen_native.update(native_ids)
            position = str(row.get("position") or "").strip()
            runs: list[dict[str, Any]] = []
            match = BRACKETED_POSITION_RE.fullmatch(position)
            target = normalize_coordinate_pair(*match.groups()) if match else None
            if target is not None:
                runs.append({
                    "text": position, "role": "position",
                    "href": "travel-copy:" + target,
                })
                runs.append({"text": " · ", "role": "plain"})
            role = "warning" if row.get("kind") == "warning" else "plain"
            runs.append({"text": text, "role": role})
            entry = {
                "source_index": source_index,
                "source_step_id": str(card["source_step_id"]),
                "source_action_index": source_action_index,
                "block": {"type": "paragraph", "runs": runs},
            }
            if native_ids:
                entry["native_action_ids"] = native_ids
            result.append(entry)
    return tuple(result)


def _visual_line_cost(block: dict[str, Any], chars_per_line: int) -> int:
    kind = block["type"]
    if kind == "image":
        return 7  # Shared thumbnail <=160px at ~20px per line.
    if kind == "checklist_item":
        text = block["item"]["text"]
    else:
        text = "".join(run["text"] for run in block["runs"])
    # Author-owned hard returns remain intact; Qt handles actual wrapping.
    return max(1, sum(
        max(1, math.ceil(len(line) / max(24, chars_per_line)))
        for line in text.split("\n")
    ))


def paginate_authored_blocks(
    blocks: tuple[dict[str, Any], ...],
    *,
    chars_per_line: int,
    target_lines: int = SOURCE_PAGE_TARGET_LINES,
) -> tuple[tuple[dict[str, Any], ...], ...]:
    """Balance whole authored blocks near 18 lines; avoid short tails when possible.

    Up to two extra visual lines per page let an otherwise orphaned final
    block fit earlier. One long authored paragraph may exceed this budget:
    it scrolls intact rather than being cut between pages.
    """
    if not isinstance(chars_per_line, int) or chars_per_line < 24:
        raise ValueError("Viewport must provide an estimated reading width")
    if not 8 <= target_lines <= 32:
        raise ValueError("Invalid reading line budget")
    if not blocks:
        return ()
    max_lines = target_lines + 2
    # A large paragraph owns one scrollable page; it must not create a
    # fictitious backlog of empty pages when estimating page count.
    costs = [
        min(max_lines, _visual_line_cost(entry["block"], chars_per_line))
        for entry in blocks
    ]
    remaining_cost = sum(costs)
    remaining_pages = min(len(blocks), max(1, math.ceil(remaining_cost / max_lines)))
    pages: list[tuple[dict[str, Any], ...]] = []
    current: list[dict[str, Any]] = []
    current_cost = 0
    for index, (entry, cost) in enumerate(zip(blocks, costs)):
        # Recalculate the ideal average after EVERY finished page. A fixed
        # per-page budget would leave one lonely action on the final page.
        if current:
            ideal = remaining_cost / remaining_pages
            entries_after = len(blocks) - index
            may_close = remaining_pages > 1 and entries_after >= remaining_pages - 1
            # The average is a balancing hint, not permission to overflow a
            # page. Whole blocks can require more pages than the sum-based
            # estimate, especially when several long paragraphs are adjacent.
            if current_cost + cost > max_lines or (may_close and (
                current_cost >= ideal
                or abs(current_cost - ideal) <= abs(current_cost + cost - ideal)
            )):
                pages.append(tuple(current))
                remaining_cost -= current_cost
                remaining_pages = max(
                    1, remaining_pages - 1, math.ceil(remaining_cost / max_lines),
                )
                current = []
                current_cost = 0
        current.append(entry)
        current_cost += cost
    if current:
        pages.append(tuple(current))
    return tuple(pages)

def source_page_for_index(
    pages: tuple[tuple[dict[str, Any], ...], ...], source_index: int
) -> int:
    """Find an original step's page without losing stable source IDs."""
    for page_number, page in enumerate(pages):
        if any(entry["source_index"] == source_index for entry in page):
            return page_number
    # A source fiche may consist exclusively of dedicated prerequisites.
    # Its identity maps to the first following page (or the final page).
    for page_number, page in enumerate(pages):
        if page[0]["source_index"] > source_index:
            return page_number
    return max(0, len(pages) - 1)

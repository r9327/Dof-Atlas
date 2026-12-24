"""Read-only review cards of a generated Ultime or Rush route.

The generator owns the calculation. This module only projects its proven blocks
into the shared Guide reader, with an explicit fallback to the original sheets.
Nothing here is playable: no progress key is ever assigned.
"""
from __future__ import annotations

import copy
import re
from typing import Any

from app.core.map_coordinates import normalize_coordinate_pair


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


_PHASE_LABELS={"prise":"Prise","objectif":"Objectif","rendu":"Rendu"}


def _line(text,kind="action",*,native_ids=()):
    row={"kind":kind,"text":text}
    if native_ids:
        row["native_action_ids"]=list(native_ids)
    return row


def _initial_stock_card(result, evidence):
    """Title and rows of the stock to gather before the block, or None."""
    if not (result.get("stock_à_préparer") and (stock:=result["inventaire"]["stock_initial"])):
        return None
    # JSON serializes the native integer item keys as decimal strings.
    labels={str(r["objet"]):r["nom_objet"] for r in evidence.values() if "objet" in r}
    stock_by_id={str(item):qty for item,qty in stock.items()}
    if (len(stock_by_id)!=len(stock) or not set(stock_by_id)<=set(labels)
            or any(type(qty) is not int or qty<=0 for qty in stock_by_id.values())):
        raise ValueError("Stock de lecture sans identité ou quantité native")
    return ("Préparation avant ce bloc",[
        _line("Vérifie et réunis le stock suivant avant de commencer ; sinon conserve le parcours de référence.","warning"),
        *(_line(f"{qty} × {labels[item]}") for item,qty in
          sorted(stock_by_id.items(),key=lambda entry:int(entry[0])))])


def _checked_shared_combats(combat_groups, evidence):
    """Index shared combats by first objective, plus every identity they cover."""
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
    return groups,grouped


def _halt_rows(stop, steps, evidence, groups, covered):
    """Rows of one halt: context, prerequisites, then action or shared combat."""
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
                rows.extend(_line(f"Contexte · {context}","note")
                            for context in evidence[member].get("contexte_source",()))
            targets=" ; ".join(evidence[a]["texte"] for a in ids)
            rows.append(_line(f"Combat commun possible · Vérifie que tous ces objectifs sont actifs : {targets}. "
                             f"Prévois au moins {group['quantité']} du monstre requis dans un seul combat. "
                             "Vérifie chaque objectif après le combat ; complète séparément ceux qui restent.",
                             native_ids=ids))
        else:
            rows.extend(_line(f"Contexte · {context}","note") for context in row.get("contexte_source",()))
            if row["phase"]=="prise":
                rows.extend(_line(f"Prérequis · {condition}","warning")
                            for condition in row.get("préalables_affichables",()))
            rows.append(_line(f"{_PHASE_LABELS[row['phase']]} · {row['texte']}",native_ids=(ident,)))
    return rows


def native_action_review_cards(result,*,inventory_only=False,prefix_only=False):
    """Render a successful, isolated proposal in Atlas' existing read-only reader."""
    proof_only=(inventory_only and result.get("inventaire",{}).get("passages_objets")
                and result.get("taches_calculees")==result.get("taches_retenues"))
    partial_proof=(prefix_only and result.get("à_reprendre_au_journal")
                   and result.get("taches_calculees")==result.get("taches_retenues"))
    if not result.get("gain_retenu") and not (proof_only or partial_proof):
        raise ValueError("Aucune proposition réduisant les revisites à afficher")
    evidence=result["actions_detail"]
    cards=[]
    if (stock_card:=_initial_stock_card(result,evidence)) is not None:
        cards.append(stock_card)
    combat_groups=result.get("combats_mutualisables",())
    step_seq=[ident for stop in result["haltes_calculees"] for ident in stop["actions"]]
    if (step_seq!=result["taches_retenues"] or len(set(step_seq))!=len(step_seq)
            or set(step_seq)!=set(evidence)):
        raise ValueError("Étapes à afficher différentes du calcul retenu")
    groups,grouped=_checked_shared_combats(combat_groups,evidence)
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
        rows=_halt_rows(stop,steps,evidence,groups,covered)
        suffix = f" · carte {stop['carte']}" if len(locations[(x,y)]) > 1 else ""
        cards.append((f"Halte {len(cards)+1} [{x}, {y}]{suffix}",rows))
    if result["raccord_sortie"]["nécessaire"]:
        x,y=result["raccord_sortie"]["position"]
        suffix = f" (carte {border['carte']})" if len(locations[(x,y)]) > 1 else ""
        cards.append(("Raccord au parcours de référence",
                      [_line(f"Reprends au dernier arrêt de la séquence de référence [{x}, {y}]{suffix}.")]))
    if result.get("à_reprendre_au_journal"):
        cards.append(("Arrêt du calcul · suite au journal",[
            _line(f"« {item['titre']} » reste active. La carte d’un objectif suivant n’est pas confirmée : poursuis avec le journal.","warning")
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


def _text(value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Missing generated review text")
    return value


def _card(profile, key, title, lines):
    identity = f"generated-review-{profile}-{key}"
    return {
        "source_step_id": identity, "manual_stage_id": identity,
        "manual_title": title, "manual_chapter_label": "Parcours local · non certifié",
        "manual_source": True, "manual_review_only": True,
        "manual_sections": {"now": lines}, "hard_runtime_gates": [],
        "manual_quest_ids": [], "manual_runtime_metadata": {"source_step": {"actions": []}},
    }


def _reference_card(profile, row):
    title = _text(row.get("nom"))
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
    lines.extend({"kind": "warning", "text": _text(value)} for value in prerequisites)
    markers = {}
    for marker in achievements:
        if not isinstance(marker, dict):
            raise ValueError("Invalid generated achievement marker")
        anchor = marker.get("avant")
        if type(anchor) is not int or not 0 <= anchor < len(actions):
            raise ValueError("Generated achievement anchor outside original sheet")
        markers.setdefault(anchor, []).append({
            "kind": "note",
            "text": f"Succès de donjon — {_text(marker.get('nom'))} : {_text(marker.get('note'))}",
        })
    for index, action in enumerate(actions):
        lines.extend(markers.get(index, ()))
        lines.append({"kind": "action", "text": _text(action)})
    return _card(profile, f"quest-{row['quete']}", title, lines)


def _blocks_by_start(blocks, rows, quest_ids):
    """Index the ordered blocks, each matching its own reference sheets."""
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
    return by_start


def _proven_actions(block):
    """Selected native order of a block and the evidence of each action."""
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
    return actions, sequence, evidence


def _block_condition(block):
    """Warning shown before a block: level, subscription, stock."""
    level, premium = block.get("niveau_minimum_du_scénario"), block.get("abonnement_requis")
    if type(level) is not int or level <= 0 or type(premium) is not bool:
        raise ValueError("Missing generated scenario conditions")
    return (f"Bloc conditionnel · niveau minimum {level}."
            + (" Abonnement requis." if premium else "")
            + " Vérifier les prérequis et le stock ; sinon suivre le parcours de référence.")


def _checked_block_reading(block, actions):
    """Sheets of a block, identical to the ones its evidence produces."""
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
    return reading


def _shared_combat_ids(actions):
    """Index the identities of each shared combat by its first objective."""
    groups = {}
    for group in actions.get("combats_mutualisables", ()):
        if not isinstance(group, dict):
            raise ValueError("Invalid shared combat evidence")
        ids = _native_review_ids({"kind": "action", "native_action_ids": group.get("actions")})
        if len(ids) < 2 or ids[0] in groups or any(":objectif:" not in ident for ident in ids):
            raise ValueError("Invalid shared combat identities")
        groups[ids[0]] = ids
    return groups


def _sheet_rows(sheet):
    """Title and private copy of the rows of one read-only sheet."""
    title = _text(sheet.get("manual_title"))
    sections = sheet.get("manual_sections")
    lines = sections.get("now") if isinstance(sections, dict) else None
    if not isinstance(lines, list) or not lines:
        raise ValueError("Missing generated reading rows")
    lines = copy.deepcopy(lines)
    return title, lines


def _native_row_groups(lines, groups):
    """Native identities of each actionable row; shared combats stay whole."""
    row_groups = []
    for line in lines:
        if (not isinstance(line, dict)
                or line.get("kind") not in ("action", "note", "warning")
                or set(line) - {"kind", "text", "native_action_ids"}):
            # Only the checked native halt evidence may supply a
            # structured position to this projection.
            raise ValueError("Invalid generated reading row")
        _text(line.get("text"))
        native = _native_review_ids(line)
        if native:
            if native != groups.get(native[0], (native[0],)):
                raise ValueError("Generated action row changes shared combat grouping")
            row_groups.append(native)
    return row_groups


def _single_halt_location(ids, evidence):
    """The only map and position of a halt: ``(map_id, x, y)``."""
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
    return locations[0]


def _optimized_block_cards(profile, block):
    """Cards of a proven block, checked against its native evidence."""
    actions, sequence, evidence = _proven_actions(block)
    condition = _block_condition(block)
    cards = []
    prefix = f"block-{block['quêtes'][0]}"
    cards.append(_card(profile, f"{prefix}-conditions", "Conditions du bloc", [
        {"kind": "warning", "text": condition},
    ]))
    reading = _checked_block_reading(block, actions)
    halts = actions.get("haltes_calculees")
    if not isinstance(halts, list) or not halts:
        raise ValueError("Missing calculated action halts")
    groups = _shared_combat_ids(actions)
    seen_groups = set()
    halt_index = 0
    projected = []
    for number, sheet in enumerate(reading, 1):
        if not isinstance(sheet, dict) or sheet.get("manual_review_only") is not True:
            raise ValueError("Generated block reading must remain read-only")
        title, lines = _sheet_rows(sheet)
        row_groups = _native_row_groups(lines, groups)
        seen_groups.update(row[0] for row in row_groups if row[0] in groups)
        ids = [identity for row in row_groups for identity in row]
        if ids:
            map_id, x, y = _single_halt_location(ids, evidence)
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
        cards.append(_card(profile, f"{prefix}-{number}", title, lines))
    if (tuple(projected) != sequence or halt_index != len(halts)
            or seen_groups != set(groups)):
        raise ValueError("Generated reading loses or reorders native actions")
    return cards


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

    # The reference remains available even if a proposed optimization fails
    # review. Never silently choose that fallback in the optimized projection.
    if reference:
        return tuple(_reference_card(profile, row) for row in rows)

    # The compact reference export intentionally has no action inventory.
    # An explicitly empty inventory is a valid editorial result; an absent
    # inventory cannot establish that the generator found no optimized blocks.
    blocks = plan.get("blocs_actions_ordonnes")
    if not isinstance(blocks, (list, tuple)):
        raise ValueError("Missing or invalid generated action block inventory")
    by_start = _blocks_by_start(blocks, rows, quest_ids)
    if not selected_reference <= {block["quêtes"][0] for block in by_start.values()}:
        raise ValueError("Unknown generated reference block selection")

    result = []
    index = 1
    while index <= len(rows):
        block = by_start.get(index)
        if block is None:
            result.append(_reference_card(profile, rows[index - 1]))
            index += 1
            continue
        # Even an optimized block must retain a readable original fallback.
        fallback_cards = tuple(_reference_card(profile, row) for row in rows[index - 1:block["derniere_fiche"]])
        if block["quêtes"][0] in selected_reference:
            result.extend(fallback_cards)
            index = block["derniere_fiche"] + 1
            continue
        result.extend(_optimized_block_cards(profile, block))
        index = block["derniere_fiche"] + 1
    return tuple(result)

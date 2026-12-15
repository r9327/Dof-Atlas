"""Quest geography from one verified client, independent of guide prose.

Native stages preserve coarse order. Objective list positions inside a stage
are not execution order. Map IDs are exact referents, not a proof of access.
"""
from collections import Counter
from functools import lru_cache
from pathlib import Path
from runpy import run_path
ROOMS=run_path(str(Path(__file__).with_name("compiler-reperes-donjons.py")))


def _positive(i):
    return type(i) is int and i > 0


def _place(native, mid):
    if not _positive(mid):
        return None
    r = native["mapsinformation"].get(mid, {})
    if not r:
        return None
    xy = [r.get("posX"), r.get("posY")]
    if not all(type(v) is int and abs(v) <= 1000 for v in xy):
        return None
    return dict(carte=mid, coordonnées=xy, monde=r.get("worldMap"), sous_zone=r.get("subAreaId"))


def compile_all(native, compiled, array):
    out = {}
    counts = Counter()
    dungeon_roles=ROOMS["roles"](native)
    for q, quest in sorted(native["quests"].items()):
        launches = []
        starts = array(quest, "startPosition")
        complete = True
        for option in starts:
            mid, npc = option.get("mapId"), option.get("npcId")
            if (place := _place(native, mid)) and _positive(npc) and npc in native["npcs"]:
                row = place | dict(pnj=npc)
                if row not in launches:
                    launches.append(row)
            else:
                complete = False
        single = complete and len(launches) == 1
        counts["départ_exact_unique"] += single
        counts["départ_partiellement_localisé"] += bool(launches) and not complete
        counts["départs_multiples"] += len(launches) > 1
        counts["départ_non_localisé"] += not launches
        record = dict(départs=launches, départ_unique=single, départs_tous_localisés=complete,
                      répétable=bool(quest.get("repeatType")), critère_de_prise=quest.get("startCriterion") or "",
                      événement=bool(quest.get("isEvent")), phases=[])
        out[q] = record
        journal = compiled["quêtes"].get(q, {})
        seen = set()
        flat = []
        missing = False
        for sid in array(quest, "stepIds"):
            step = native["queststeps"].get(sid, {})
            ids = array(step, "objectiveIds")
            if step.get("questId") != q or not ids:
                missing = True
                break
            actions = []
            for oid in ids:
                raw = native["questobjectives"].get(oid, {})
                if oid in seen or raw.get("stepId") != sid:
                    missing = True
                    break
                seen.add(oid)
                flat.append(oid)
                explained = compiled["objectifs_expliqués"].get(oid, {})
                if explained.get("type") != raw.get("typeId"):
                    explained = {}
                mid = raw.get("mapId")
                place = _place(native, mid)
                npc = explained.get("entités", {}).get("pnj")
                # Coordinates supplied by the native objective are a waypoint
                # candidate, not an asserted player position (e.g. discover).
                action = dict(objectif=oid, genre=explained.get("genre"), lieu=place)
                if place and (reason:=ROOMS["guarded_location"](raw,explained,dungeon_roles.get(mid,{}))):
                    action.update(lieu=None,repère_du_journal=place,lieu_non_déduit=reason)
                if (_positive(npc) and npc in native["npcs"]
                        and npc == raw.get("parameters", {}).get("parameter0")):
                    action["pnj"] = npc
                actions.append(action)
            if missing:
                break
            mapped = {a["lieu"]["carte"] for a in actions if a["lieu"] is not None}
            # Unknown actions break chaining even if all other markers coincide.
            anchor = (next(iter(mapped)) if len(mapped) == 1
                      and all(a["lieu"] and a["genre"] is not None for a in actions) else None)
            record["phases"].append(dict(étape=sid, actions=actions, carte_unique=anchor))
        linked = (not missing and bool(flat) and journal.get("journal_relié") is True
                  and flat == list(journal.get("objectifs", ())))
        record["journal_relié"] = linked
        if not linked:
            counts["journaux_non_reliés"] += 1
            record["phases"] = []
            continue
        counts["journaux_reliés"] += 1
        counts["repères_d_entrée_non_comptés_comme_arrêts"] += sum("repère_du_journal" in a for p in record["phases"] for a in p["actions"])
        counts["objectifs_localisés"] += sum(bool(a["lieu"]) for phase in record["phases"] for a in phase["actions"])
        counts["phases_sur_une_carte"] += sum(phase["carte_unique"] is not None for phase in record["phases"])
        last = record["phases"][-1]
        record["phase_finale_sur_une_carte"] = last["carte_unique"]
        # Kept for diagnosis only. A last listed marker is not a proven turn-in.
        record["dernier_repère_du_journal"] = last["actions"][-1]
    return dict(stats=dict(counts), quêtes=out)


def create_analyzer(native, links, walk):
    """Report only short, verified map-graph legs; retain uncertainty and direction."""
    @lru_cache(maxsize=256)
    def reachable(start):
        return walk(links, start)

    def transfer(a, b):
        if a is None or b is None:
            return dict(état="repère_indéterminé")
        if a == b:
            return dict(état="même_carte", cartes=[a])
        start, end = _place(native, a), _place(native, b)
        if not start or not end:
            return dict(état="repère_indéterminé")
        world = start["monde"]
        if not _positive(world) or world != end["monde"]:
            return dict(état="monde_distinct_ou_non_connu")
        parents = reachable(a)
        if b not in parents:
            return dict(état="liaison_non_documentée")
        path = [b]
        while path[-1] != a:
            path.append(parents[path[-1]])
        return dict(état="marche_candidate", cartes=path[::-1])

    def analyze(index, plan):
        by_id = index["quêtes"]
        mode_ids = [card["quete"] for card in plan["etapes"]]
        counts = Counter()
        intra, next_quest = [], []
        for q in mode_ids:
            quest = by_id.get(q)
            if not quest or quest["événement"] or not quest["journal_relié"]:
                counts["fiches_sans_journal_exploitable"] += 1
                continue
            # One map per phase is required; do not skip a phase with an
            # unknown action and pretend a direct leg between its neighbors.
            phases = [(p["étape"], p["carte_unique"]) for p in quest["phases"]]
            if quest["départ_unique"]:
                phases.insert(0, (None, quest["départs"][0]["carte"]))
            for (s, a), (t, b) in zip(phases, phases[1:]):
                x = transfer(a, b)
                counts[x["état"]] += 1
                if "cartes" in x:
                    intra.append(dict(quête=q, depuis_phase=s, vers_phase=t) | x)
        for q, n in zip(mode_ids, mode_ids[1:]):
            a, b = by_id.get(q), by_id.get(n)
            if (not a or not b or a["événement"] or b["événement"] or not b["départ_unique"]
                    or not a.get("journal_relié")):
                continue
            goal = b["départs"][0]
            m = a["phase_finale_sur_une_carte"]
            # Even a complete final phase may finish via a scripted
            # transition. A same-map match is an opportunity, not a state.
            if m == goal["carte"]:
                next_quest.append(dict(précédente=q, suivante=n, départ=goal,
                                       statut="si_terminée_ici_et_prise_disponible"))
        return dict(stats=dict(counts), liaisons_internes=intra, relais_à_confirmer=next_quest)
    return analyze


def relay_ready(relay, state):
    """Allow follow-up only with an explicit available offer, never on a map guess."""
    if not isinstance(state, dict):
        return False
    start = relay["départ"]
    ended = state.get("quêtes_terminées")
    offers = state.get("prises_disponibles")
    return (state.get("accès_confirmé") is True
            and _positive(state.get("carte")) and state["carte"] == start["carte"]
            and _positive(state.get("pnj")) and state["pnj"] == start["pnj"]
            and isinstance(ended, (list, tuple, set, frozenset))
            and any(type(q) is int and q == relay["précédente"] for q in ended)
            and isinstance(offers, (list, tuple, set, frozenset))
            and any(type(q) is int and q == relay["suivante"] for q in offers))

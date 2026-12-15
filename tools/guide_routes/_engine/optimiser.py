#!/usr/bin/env python3
"""Build two review-only routes from individual local Atlas guides."""
import argparse
from collections import defaultdict
import csv
from functools import lru_cache
import json
from pathlib import Path
import re

EXCLUDED = {"guide_complet", "guide_ultime"}
EVENT_IDS = {440, 1551, 2045, 2673, 2590, 2595, 3737, 3795}
EVENT_NAMES = re.compile(r"\b(?:halouine|al[ _-]+howin|nowel|kwismas|pw[aâ]k|fleaster|vulkania|dokille)\b", re.I)
EVENT_GUIDES = {"dokille"}
VULBIS_NON_SAISONNIER = {2085, 2086, 2087}  # Archipel Crocuzko, chaîne permanente à vérifier en jeu.
EVENT_QUESTS = {724, 737, 738, 739, 740, 742}  # Dokille, cross-checked with Vulkania #3737.
ALIGN = {"alignement_bonta", "alignement_brakmar"}
# A known zone has a strictly positive count in its current pool; an unknown
# zone has zero. Prioritizing known zones before that count is therefore
# redundant. Keep historical strategy IDs 2 and 6 as aliases for 1 and 5.
STRATEGY_ALIASES = (0, 1, 1, 3, 4, 5, 5, 7)
COORD = re.compile(r"\s*\[\s*(-?\d+)\s*,\s*(-?\d+)\s*\]\s*")
LEVEL = re.compile(r"([1-9][0-9]{0,2})(?:\s*[-–]\s*([1-9][0-9]{0,2}))?")
XP = re.compile(r"([0-9]+(?:[ \xa0\u202f][0-9]{3})*)\s*xp", re.I)


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def seasonal(source, name=""):
    return (any(source.get(k) in EVENT_IDS for k in ("source_guide_id", "guide_id", "ganymede_guide_id"))
            or any(str(source.get(k, "")).lower() in {"event", "events", "evenement", "événement", "evenements", "événements", "seasonal"}
                   for k in ("family","category","route_role"))
            or EVENT_NAMES.search(str(name).replace("_", " ")) is not None)


def route_inputs(root, alignment):
    folder = root / "data/encyclopedia/guides"
    guides = {}
    seen = set()
    for entry in load(folder / "catalog.json")["guides"]:
        gid = entry["id"]
        if not re.fullmatch(r"[a-z0-9_]+", gid) or gid in seen:
            raise ValueError(f"Identifiant de guide non valide ou dupliqué : {gid!r}")
        seen.add(gid)
        if gid in EXCLUDED or gid in EVENT_GUIDES or seasonal(entry,gid) or (gid in ALIGN and gid != alignment):
            continue
        if entry["file"] != f"{gid}.json":
            raise ValueError(f"Fichier inattendu pour {gid}")
        original = load(folder / entry["file"])
        if original["id"] != gid:
            raise ValueError(f"Identité de guide incohérente : {gid}")
        if not seasonal(original,original.get("title","")):
            guides[gid] = original
    quests = load(root / "data/encyclopedia/quests/quests_enriched.json")["quests"]
    hints = defaultdict(set)
    for path in sorted(folder.glob("ganymede_[0-9]*_action_candidates.json")):
        data = load(path)
        gid = data.get("atlas_guide_id")
        if gid not in guides or seasonal(data):
            continue
        for step in data["steps"]:
            for action in step["actions"]:
                qid = action.get("quest_id")
                if type(qid) is int and qid > 0 and qid not in EVENT_QUESTS and action["kind"] in {"quest_start", "quest_finish"}:
                    hints[gid,qid].add((data["source_guide_id"], step["source_step_number"], action["kind"]))
    return guides, quests, hints


def refs_sur_trajet(root, profiles):
    """Scan authorized specialized sources once for the final profile selections."""
    ids = {step["quete"] for rows in profiles.values() for step in rows}
    refs = defaultdict(set)
    for path in sorted((root / "data/encyclopedia/guides").glob("ganymede_*_observed_links.json")):
        if path.name == "ganymede_master_observed_links.json":
            continue
        data = load(path)
        source = data.get("source",{})
        gid = source.get("guide_id")
        if type(gid) is not int or source.get("route_role") != "specialized_guide" or seasonal(source,source.get("name","")):
            continue
        for step in data.get("steps",[]):
            for q in step.get("external_dofusdb_ids",{}).get("quest",[]):
                if type(q) is int and q in ids:
                    refs[q].add((gid,step["source_step_number"]))
    counts = {}
    for mode, rows in profiles.items():
        sources = set()
        for step in rows:
            pairs = sorted(refs.get(step["quete"], ()))
            step["renvois_guides_sur_trajet"] = [{"guide_source":g,"fiche":n} for g,n in pairs]
            sources.update(g for g,_ in pairs)
        counts[mode] = len(sources)
    return counts


def reference_order(guide, quests):
    """Use unique mandatory occurrences of an existing local full guide.

    The reference is partial and editorial, never a native quest dependency.
    An ambiguous, optional or seasonal occurrence does not establish order.
    """
    if guide.get("id") != "guide_complet" or not guide.get("generation_source"):
        return {}
    from collections import Counter

    steps = [s for section in guide["sections"] for s in section["steps"]
             if s["type"] == "quest"]
    counts = Counter(quest_id(s) for s in steps)
    return {q: i for i, s in enumerate(steps, 1) if mandatory(s)
            and counts[q := quest_id(s)] == 1 and not event_quest(q, quests)}


def reference_priorities(reference, selected, edges):
    """Bring required predecessors forward with their earliest referenced goal."""
    priorities = {}
    for q in sorted(selected & reference.keys(), key=reference.__getitem__):
        pending = [q]
        while pending:
            current = pending.pop()
            if current in priorities:
                continue
            priorities[current] = reference[q]
            pending.extend(p for p in edges.get(current, ()) if p in selected and p not in priorities)
    return priorities


def reference_guard_edges(order, edges, reference):
    """Preserve the constructed reference subsequence in proxy-only moves.

    These edges are not written into the quest cards. A later geographically
    proven permutation can still improve this editorial starting order.
    """
    guarded = {q: set(parents) for q, parents in edges.items()}
    for card in order:
        guarded.setdefault(card["quete"], set())
    sequence = [r["quete"] for r in order if r["quete"] in reference]
    for a, b in zip(sequence, sequence[1:]):
        guarded[b].add(a)
    return guarded


def reference_stats(order, reference):
    """Measure deviations from the same reference footprint, not certification."""
    from bisect import bisect_right, insort

    seen = []
    inversions = 0
    for card in order:
        if (rank := reference.get(card["quete"])) is not None:
            inversions += len(seen) - bisect_right(seen, rank)
            insort(seen, rank)
    return dict(fiches_référencées=len(seen), fiches_hors_référence=len(order)-len(seen),
                paires_comparables=len(seen)*(len(seen)-1)//2, inversions=inversions)


def route_score(order):
    # Compare identical known zones even when unknown steps are placed between
    # them. Missing data can never conceal a recorded change of zone.
    zones = [a["zone"] for a in order if a["zone"]]
    return sum(a != b for a,b in zip(zones,zones[1:]))


def progression_band(row, start_level):
    """Known advisory band and unconditional launch floor, not player XP."""
    level=row.get("niveau_indicatif")
    required=row.get("niveau_requis")
    if (type(level) is not int or not 1<=level<=200
            or (required is not None and (type(required) is not int or not 0<=required<=200))):
        return None
    return (0 if level<=start_level else 1+(level-1)//10, required or 0)


def progression_priority(row, start_level):
    band=progression_band(row,start_level)
    if band is None:
        return 201,201
    return band[0],max(start_level,band[1])


def improve(order, edges, start_level, mode):
    """Bounded, precedence-safe local improvement, not a global optimum."""
    order=list(order)
    direct_children = defaultdict(set)
    for q, prereqs in edges.items():
        for pre in prereqs:
            direct_children[pre].add(q)
    def band(s):
        return None if s.get("conditions_a_verifier") else progression_band(s,start_level)
    # Keep Rush independent of character XP, wisdom and account multipliers.
    # Shared objectives still break equal-distance ties for the success profile.
    weight=(lambda r:0) if mode=="dofus" else (lambda r:len(r["guides"]))
    weights={r["quete"]:weight(r) for r in order}
    def local_zones(a,b,region):
        zones=[]
        for i in range(a-1,-1,-1):
            if order[i]["zone"]:
                zones.append(order[i]["zone"])
                break
        zones.extend(r["zone"] for r in region if r["zone"])
        for i in range(b+1,len(order)):
            if order[i]["zone"]:
                zones.append(order[i]["zone"])
                break
        return sum(x!=y for x,y in zip(zones,zones[1:]))
    score_before=best=route_score(order),sum(i*weights[r["quete"]] for i,r in enumerate(order))
    for _ in range(3):
        moved = False
        for direction in (1,-1):
            indices = range(len(order)) if direction == 1 else range(len(order)-1,-1,-1)
            for i in indices:
                step = order[i]
                if not step["zone"] or band(step) is None:
                    continue
                q = step["quete"]
                for n in range(1,13):
                    j = i + n*direction
                    if j < 0 or j >= len(order):
                        break
                    a = order[j]
                    if (band(a) != band(step)
                            or (direction == 1 and a["quete"] in direct_children[q])
                            or (direction == -1 and a["quete"] in edges[q])):
                        break
                    if not a["zone"] or band(a) is None:
                        continue
                    lo,hi=sorted((i,j))
                    block=order[lo:hi+1]
                    relocated=([*block[1:],block[0]] if direction==1 else [block[-1],*block[:-1]])
                    crossed=block[1:] if direction==1 else block[:-1]
                    candidate=(best[0]+local_zones(lo,hi,relocated)-local_zones(lo,hi,block),
                               best[1]+(j-i)*weights[q]-direction*sum(weights[r["quete"]] for r in crossed))
                    if candidate < best:
                        order[lo:hi+1]=relocated
                        best,moved=candidate,True
                        break
        if not moved:
            break
    return order,score_before[0]


def mandatory(step):
    return not step.get("optional", False) and step.get("relation") not in {"alternative", "context"}


def quest_id(step):
    n = step["entity_id"]
    if type(n) is not int or n <= 0:
        raise ValueError("ID de quête non valide")
    return n


def event_quest(q, quests):
    d = quests.get(str(q), {})
    return q in EVENT_QUESTS or seasonal(d,d.get("name","")) or seasonal({},d.get("source_meta",{}).get("zone",""))


def collect(guides, mode, quests=None, canon=None, *, direct_rewards=None):
    quests = quests or {}
    canon = canon or {}
    definitions = defaultdict(list)
    memberships = defaultdict(set)
    goals, unknown = {}, defaultdict(set)
    roots = set()
    for gid, guide in guides.items():
        if gid in EVENT_GUIDES or seasonal(guide,guide.get("title","")):
            continue
        steps = [s for group in guide["sections"] for s in group["steps"] if s["type"] == "quest"]
        required = {quest_id(s) for s in steps if mandatory(s)}
        for s in steps:
            definitions[quest_id(s)].append((gid,s))
        if mode == "dofus" and not guide.get("reward_item_id"):
            continue
        if not required:
            continue
        roots.update(required)
        for q in required:
            memberships[q].add(gid)
        goals[gid] = dict(titre=guide["title"], objet=guide.get("reward_item_id"),
                          succes_associes=guide.get("linked_achievement_ids", []),
                          statut_source=guide.get("completeness_status", "inconnu"),
                          quetes=sorted(required))
    # Individually documented rewards, not an import of a global itinerary.
    # Choose the confirmed "finish 2048" branch rather than attempting to
    # open 2051 midway through 2048. Preserve both native criteria in output.
    pinned_rewards = {
        "dofus_ocre": ("Dofus Ocre", 439, 7754, set(), []),
        "dofus_argente_scintillant": ("Dofus Argenté Scintillant", 2051, 20286,
                                     {"(Qa=2048&Qo>14641)|Qf=2048", "OA=1679", "PO=19629"}, [1679]),
    }
    # All simple reward roots come from native closure and verified map anchors.
    # Older standalone comparisons without the native input add no guessed root.
    if (set(pinned_rewards) | set(goals)) & set(direct_rewards or {}):
        raise ValueError("Récompense à la fois détectée et imposée")
    rewards = {**pinned_rewards, **{gid: (meta["titre"],meta["racine"],meta["objet"],set(),[])
                                  for gid,meta in (direct_rewards or {}).items()}}
    for gid, (name, q, item, required_conditions, achievements) in rewards.items():
        rule = canon.get(str(q))
        if (not rule or rule["evenement"] or not required_conditions <= set(rule["conditions"])
                or (q == 2051 and "dofus_argente" not in goals) or not quests.get(str(q))):
            continue
        required = {q}
        if q == 2051:
            required.add(2048)
            required.update(goals["dofus_argente"]["quetes"])
        for member in required:
            memberships[member].add(gid)
        roots.update(required)
        goals[gid] = dict(titre=name, objet=item, succes_associes=achievements,
                          statut_source="recoupe_non_certifie", quetes=sorted(required))
    proven = defaultdict(set)
    for gid, meta in (direct_rewards or {}).items():
        if gid in goals:
            for parent, q in meta["prérequis"]:
                proven[q].add(parent)
    selected = set()
    edges = defaultdict(set)
    pending = sorted(roots, reverse=True)
    while pending:
        q = pending.pop()
        if q in selected:
            continue
        selected.add(q)
        occurrences = [(g,s) for g,s in definitions[q] if mandatory(s)]
        required = proven[q].copy()
        if (rule:=canon.get(str(q))) is not None:
            required.update(rule["pre"])
            # This Qf branch is explicitly available to a fresh character,
            # without needing an already-progressed objective alternative.
            if q == 1629 and "Qo>19250|Qf=2502" in rule["conditions"]:
                required.add(2502)
            if q == 2051 and "dofus_argente_scintillant" in goals:
                required.update(set(goals["dofus_argente_scintillant"]["quetes"]) - {2051})
        edges[q].update(required)
        pending.extend(sorted(required-selected,reverse=True))
        if not occurrences and str(q) not in canon:
            unknown[q].add("quête préalable sans définition obligatoire")
        for gid, step in occurrences:
            for pre in step.get("prerequisites", []):
                if pre.get("type") == "quest":
                    other = quest_id(pre)
                    edges[q].add(other)
                    if other not in selected:
                        pending.append(other)
                else:
                    unknown[q].add(f"prérequis non traité dans {gid}")
    forbidden = {q for q in selected if event_quest(q,quests) or (
        canon.get(str(q),{}).get("evenement") and q not in VULBIS_NON_SAISONNIER
    )}
    excluded = set(forbidden)
    while more := {q for q in selected-excluded if edges[q] & excluded}:
        excluded.update(more)
    for g in goals.values():
        g["bloquees_sans_evenement"] = sorted(set(g["quetes"]) & excluded)
    return selected-excluded, edges, goals, memberships, unknown, forbidden, excluded-forbidden


def metadata(doc):
    m = doc.get("source_meta", {})
    l = LEVEL.fullmatch(str(m.get("level", "")).strip())
    lvl = int(l[1]) if l and int(l[1]) <= 200 else None
    pos = COORD.fullmatch(str(m.get("startCoords", "")))
    if not pos:
        pos = COORD.fullmatch(str((doc.get("launch_position") or {}).get("position", "")))
    xp = {int(re.sub(r"\s", "", found[1]))
          for v in doc.get("rewards", []) if isinstance(v,str) and (found:=XP.fullmatch(v.strip()))}
    objectives = [o for s in doc.get("solution_steps",[]) for o in s.get("objectives",[])]
    return dict(nom=doc.get("name"), zone=str(m.get("zone") or "").strip() or None,
                niveau_indicatif=lvl, depart=list(map(int,pos.groups())) if pos else None,
                xp_source=next(iter(xp)) if len(xp) == 1 else None,
                objectifs_documentes=len(objectives) or None,
                prerequis_textuels_a_relire=len(doc.get("prerequisites") or []),
                metadonnees_source=doc.get("source"))


@lru_cache(maxsize=1)
def _window_solver():
    from runpy import run_path
    return run_path(str(Path(__file__).with_name("optimiser-ordre-quetes.py")))["minimum_window"]


def joint_visits(order, parents, start_level, *, maximum=8):
    """Solve small same-level windows jointly: a whole visit may need moving."""
    if not 2 <= maximum <= 8:
        raise ValueError("Fenêtre d’optimisation de zones hors limites")
    route=list(order)
    def band(row):
        if not row["zone"] or row.get("conditions_a_verifier"):
            return None
        return progression_band(row,start_level)
    def endpoint(i,step):
        while 0<=i<len(route):
            if zone:=route[i]["zone"]:
                return zone
            i+=step
        return None
    def solve(chunk,left,right):
        zones=[r["zone"] for r in chunk]
        def changed(a,b):
            return a is not None and b is not None and a!=b
        before=sum(changed(a,b) for a,b in zip([left,*zones],[*zones,right]))
        if before<=1 or len({z for z in [left,*zones,right] if z})-1>=before:
            return None
        by_id={r["quete"]:r for r in chunk}
        @lru_cache(maxsize=None)
        def measure(a,b):
            start=left if a is None else by_id[a]["zone"]
            finish=right if b is None else by_id[b]["zone"]
            return changed(start,finish),0
        found=_window_solver()(list(by_id),None,None,
                              {q:parents.get(q,()) for q in by_id},measure)
        if found is not None and found[0][0]<before:
            return [by_id[q] for q in found[1]]
        return None
    # Improvement is bounded to two sweeps, with mirrored start order.
    for direction in (1,-1):
        for i in (range(len(route)) if direction==1 else range(len(route)-1,-1,-1)):
            key=band(route[i])
            if key is None:
                continue
            j=i+1
            while j<min(len(route),i+maximum) and band(route[j])==key:
                j+=1
            if j-i<2:
                continue
            if result:=solve(route[i:j],endpoint(i-1,-1),endpoint(j,1)):
                route[i:j]=result
    return route



def generate(guides, quests, hints, mode, start_level, completed=(), baseline=False, strategy=0, canon=None, *, direct_rewards=None, reference=None):
    canon = canon or {}
    selected, edges, goals, groups, unknown, event_quests, event_dependent = collect(guides,mode,quests,canon,direct_rewards=direct_rewards)
    completed = set(completed)
    meta = {q: metadata(quests.get(str(q), {})) for q in selected}
    for q,r in meta.items():
        v = canon.get(str(q),{})
        point=v.get("depart_canon") or {}
        r.update(niveau_requis=v.get("niveau") or None, conditions_a_verifier=v.get("conditions",[]),
                 depart_canon=point)
        if not r["zone"] and point.get("zone"):
            r["zone"] = point["zone"]
        if not r["depart"] and (pos:=COORD.fullmatch(point.get("position",""))):
            r["depart"] = list(map(int,pos.groups()))
        n=v.get("niveau_indicatif")
        if r["niveau_indicatif"] is None and type(n) is int and 1<=n<=200:
            r["niveau_indicatif"]=n
        if r["niveau_requis"]:
            r["niveau_indicatif"] = max(r["niveau_indicatif"] or 0,r["niveau_requis"])
    scheduling_edges = defaultdict(set,{q:set(v) for q,v in edges.items()})
    if canon and 2004 in selected and start_level <= 10 and 2004 not in completed:
        # Finish documented starter-island chores before taking the one-way
        # segment of Destination Astrub. These are route-order edges only.
        dep_cache={}
        def depends_on_exit(q, trail):
            if q==2004: return True
            if q in trail: return True
            if q not in dep_cache:
                dep_cache[q] = any(depends_on_exit(p,trail|{q}) for p in edges[q])
            return dep_cache[q]
        before_exit = {q for q,r in meta.items() if q!=2004 and r["zone"]=="Incarnam"
                       and (r["niveau_indicatif"] or 201)<=15 and not depends_on_exit(q,set())}
        scheduling_edges[2004].update(before_exit)
        if 1631 in selected and 1632 in selected:
            scheduling_edges[1632].add(1631)  # Published walkthrough order, not a game lock.
        starter = {2004}
        frontier = [2004]
        while frontier:
            for dep in scheduling_edges[frontier.pop()]-starter:
                starter.add(dep)
                frontier.append(dep)
        for q in selected-starter:
            # Editorial chapter boundary for a fresh character, not a game lock.
            scheduling_edges[q].add(2004)
    reference = reference or {}
    priorities = reference_priorities(reference, selected, scheduling_edges)
    style = STRATEGY_ALIASES[strategy % 4]
    order = []
    done = selected & completed
    last = {}
    todo=selected-done
    pending={q:len(scheduling_edges[q]-done) for q in todo}
    ready={q for q,n in pending.items() if not n}
    affected=defaultdict(set)
    dependents=defaultdict(set)
    for child in todo:
        for parent in scheduling_edges[child]:
            affected[parent].add(child)
        for parent in edges[child]:
            dependents[parent].add(child)
    level_priorities={q:progression_priority(row,start_level) for q,row in meta.items()}
    while todo and ready:
        # Dependencies first; among ready quests, don't cross an available
        # lower level band or a higher unconditional launch floor for geography
        # or reference order. Unknown levels remain last, not free access.
        pool=ready
        if not baseline:
            first=min(level_priorities[q] for q in ready)
            pool=[q for q in ready if level_priorities[q]==first]
        by_zone = defaultdict(int)
        for q in pool:
            if meta[q]["zone"]:
                by_zone[meta[q]["zone"]] += 1
        def key(q):
            m = meta[q]
            same = bool(last.get("zone") and last.get("zone") == m["zone"])
            dist = (sum(abs(a-b) for a,b in zip(last["depart"],m["depart"]))
                    if same and last.get("depart") and m["depart"] else 999)
            share = len(groups[q])
            impacted = len(dependents[q] & todo)
            if baseline:
                return (m["niveau_indicatif"] or 201,q)
            choice = () if style == 0 else (-by_zone[m["zone"]],)
            if style == 3:
                choice = (m["zone"] is not None, *choice)
            source_priority = priorities.get(q, float("inf"))
            if mode == "dofus":
                return (source_priority, -int(same), *choice, -int(share >= 2), -impacted, dist,
                        m["niveau_indicatif"] or 201, q)
            return (source_priority, -int(same), *choice, -share, -impacted, dist,
                    m["niveau_indicatif"] or 201, q)
        q = min(pool,key=key)
        m = meta[q]
        order.append(dict(quete=q, **m, guides=sorted(groups[q]), prerequis=sorted(edges[q]),
                          ordre_avant=sorted(scheduling_edges[q]-edges[q]),
                          indices_fiches=[dict(guide=g, guide_source=a, fiche=b, action=c)
                                          for g in sorted(groups[q]) for a,b,c in sorted(hints.get((g,q),()))],
                          a_verifier=sorted(unknown[q] | ({"quête absente du catalogue enrichi"} if not m["nom"] else set()))))
        done.add(q)
        todo.remove(q)
        ready.remove(q)
        for child in affected[q] & todo:
            pending[child]-=1
            if not pending[child]:
                ready.add(child)
        if m["zone"]:
            last=m
    before_relocation = route_score(order)
    if not baseline:
        proxy_edges = reference_guard_edges(order,scheduling_edges,reference)
        order,_ = improve(order,proxy_edges,start_level,mode)
        if strategy>=4:
            order=joint_visits(order,proxy_edges,start_level)
    position = {step["quete"]: index for index,step in enumerate(order,1)}
    for goal in goals.values():
        required = set(goal["quetes"]) - completed
        goal["fin_du_lot_documente"] = (max((position[q] for q in required),default=0)
                                         if required <= position.keys() else None)
    cycles_or_dependents = {q:sorted(scheduling_edges[q]-done) for q in sorted(selected-done)}
    assert len({r["quete"] for r in order}) == len(order)
    coverage = dict(quetes_source_distinctes=len(selected), quetes_deja_finies=len(completed & selected),
                    quetes_planifiees=len(order), zones_renseignees=sum(bool(r["zone"]) for r in order),
                    xp_indicative_renseignee=sum(r["xp_source"] is not None for r in order),
                    prerequis_textuels_a_relire=sum(bool(r["prerequis_textuels_a_relire"]) for r in order),
                    changements_zone_proxy=route_score(order),
                    changements_avant_reordonnancement=before_relocation,
                    transitions_zone_connues=max(0,sum(bool(r["zone"]) for r in order)-1),
                    detours_optionnels_ajoutes=0,
                    quetes_communes=sum(len(r["guides"]) > 1 for r in order),
                    occurrences_obligatoires=sum(len(g["quetes"]) for g in goals.values()),
                    objectifs_associes_distincts=len({aid for g in goals.values() for aid in g["succes_associes"]}))
    return dict(profil=mode, non_certifie=True, niveau_depart=start_level, couverture=coverage,
                objectifs_guides=goals, bloquees=cycles_or_dependents, etapes=order,
                filtre_evenements=dict(guide_ids_exclus=sorted(EVENT_IDS),
                     guides_atlas_exclus=sorted(EVENT_GUIDES), quetes_evenement=sorted(event_quests),
                     dependantes_non_planifiees=sorted(event_dependent)))


def report(result):
    c = result["couverture"]
    title = "Aventure · Succès" if result["profil"] == "succes" else "Rush · Dofus et niveaux"
    lines=[f"# {title} — brouillon local","",
           f"{c['quetes_planifiees']} quêtes proposées. {len(result['objectifs_guides'])} guides individuels croisés.",
           "Les zones, niveaux et XP sont des indices issus du catalogue; aucun temps réel n’a été mesuré.",
           "Les étapes sans prérequis prouvé ne constituent pas une autorisation de lancer la quête.",
           "Pas d’événement ni de quête bonus ajoutée. Les succès associés ne sont pas automatiquement validés.","",
           "## Parcours", "",
           "| Ordre | Quête | Zone | Niveau indicatif | Guides concernés |","|---:|---|---|---:|---|"]
    def safe(x):
        return str(x or "—").replace("|","\\|").replace("\n"," ")
    for i,r in enumerate(result["etapes"],1):
        labels = [result["objectifs_guides"][g]["titre"] for g in r["guides"]]
        lines.append(f"| {i} | {safe(r['nom'] or f'Quête #{r["quete"]}')} | {safe(r['zone'])} | {safe(r['niveau_indicatif'])} | {safe(', '.join(labels))} |")
    lines += ["", "## Repères par objectif", "",
              "Le rang indique la dernière quête *documentée* de ce lot. Ce n’est pas une preuve d’obtention.",
              "", "| Objectif | Dernier rang du lot | État du guide source |",
              "|---|---:|---|"]
    for goal in sorted(result["objectifs_guides"].values(),
                       key=lambda g:(g["fin_du_lot_documente"] is None, g["fin_du_lot_documente"] or 0, g["titre"])):
        lines.append(f"| {safe(goal['titre'])} | {safe(goal['fin_du_lot_documente'])} | {safe(goal['statut_source'])} |")
    if result["profil"] == "succes":
        lines += ["", "## Succès sur le trajet", "",
                  "Les succès associés aux lots déjà parcourus sont indiqués dans le JSON. Aucune sortie de route, aucun donjon supplémentaire. Les conditions propres à un succès restent à vérifier."]
    lines += ["","Voir le JSON pour les prérequis explicites, les quêtes bloquées et les références aux fiches sources."]
    return "\n".join(lines)+"\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--atlas",required=True,type=Path)
    parser.add_argument("--sortie",required=True,type=Path)
    parser.add_argument("--niveau",type=int,default=1)
    parser.add_argument("--alignement",choices=sorted(ALIGN))
    parser.add_argument("--criteres",required=True,type=Path,help="Bilan issu du jeu épinglé, produit par analyser-criteres.py")
    parser.add_argument("--terminees",type=Path,help="Fichier JSON d’IDs de quêtes déjà terminées")
    a=parser.parse_args()
    if not 1<=a.niveau<=200:
        parser.error("--niveau doit être compris entre 1 et 200")
    completed=load(a.terminees) if a.terminees else []
    if not isinstance(completed,list) or any(type(x) is not int or x<=0 for x in completed):
        parser.error("--terminees doit contenir une liste JSON d’IDs positifs")
    guides,quests,hints=route_inputs(a.atlas,a.alignement)
    canon=load(a.criteres)
    if a.sortie.resolve().is_relative_to(a.atlas.resolve()):
        parser.error("Garder la sortie hors du dépôt Atlas")
    a.sortie.mkdir(parents=True,exist_ok=True)
    for mode in ("succes","dofus"):
        aliases = STRATEGY_ALIASES[:4]
        trials = {i:generate(guides,quests,hints,mode,a.niveau,completed,strategy=i,canon=canon)
                  for i in dict.fromkeys(aliases)}
        costs = [trials[i]["couverture"]["changements_zone_proxy"] for i in aliases]
        r = trials[aliases[costs.index(min(costs))]]
        r["changements_zone_variantes"] = costs
        if mode == "succes":
            r["couverture"]["guides_croises_sur_trajet"] = refs_sur_trajet(a.atlas,{mode:r["etapes"]})[mode]
        r["comparaison_tri_niveau_id"]=generate(guides,quests,hints,mode,a.niveau,completed,True,canon=canon)["couverture"]
        (a.sortie/f"{mode}.json").write_text(json.dumps(r,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
        (a.sortie/f"{mode}.md").write_text(report(r),encoding="utf-8")
        with (a.sortie/f"{mode}.csv").open("w",encoding="utf-8-sig",newline="") as stream:
            out=csv.writer(stream,delimiter=";")
            out.writerow(["ordre","ID quête","nom","zone","niveau indicatif","XP source","guides"])
            for index,step in enumerate(r["etapes"],1):
                out.writerow([index,step["quete"],step["nom"],step["zone"],step["niveau_indicatif"],step["xp_source"],",".join(step["guides"])])
        print(mode,json.dumps(r["couverture"],ensure_ascii=False), "bloquees", len(r["bloquees"]))

if __name__ == "__main__":
    main()

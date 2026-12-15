"""Bundle quest offers that share the same corroborated active journal boundary."""
from collections import Counter, defaultdict
from copy import deepcopy
from pathlib import Path
from runpy import run_path

PICK = run_path(str(Path(__file__).parent / "compiler-prises-au-depart.py"))
START = "Au même dialogue :"


def exact(value):
    return type(value) is int and value > 0


def compile_groups(native, geographic, windows, parse):
    index = geographic["quêtes"]
    groups, rejections = defaultdict(list), Counter()
    for q, facts in windows["fenêtres"].items():
        if len(facts) != 1:
            rejections["fenêtre_non_unique"] += 1
            continue
        row = index.get(q)
        f = facts[0]
        if (not row or row["répétable"] or row["événement"] or not row["départ_unique"]
                or not row["journal_relié"] or f.get("prise_même_carte") is not True
                or f.get("fin_du_parent_non_requise") is not True or f["autres_conditions"]):
            rejections["prise_ou_fenêtre_non_recoupée"] += 1
            continue
        parent, cut, next_id = (f[k] for k in ("parent", "seuil", "objectif_suivant"))
        if not all(exact(v) for v in (parent, cut, next_id)) or parent == q:
            rejections["phase_non_recoupée"] += 1
            continue
        try:
            branches = parse(row["critère_de_prise"])
        except ValueError:
            branches = []
        if branches != [set((f"Qa={parent}", f"Qo>{cut}"))]:
            rejections["formule_native_différente"] += 1
            continue
        root = index.get(parent)
        if not root or root["événement"] or root["répétable"] or not root["journal_relié"]:
            rejections["quête_parente_non_recoupée"] += 1
            continue
        trace = [a for p in root["phases"] for a in p["actions"]]
        ids = [a["objectif"] for a in trace]
        before, after = f["curseurs_avant_ou_au_seuil"], f["curseurs_après"]
        if not before or before[-1] != cut or not after or after[0] != next_id or ids != before + after:
            rejections["ordre_du_journal_différent"] += 1
            continue
        stop = row["départs"][0]
        mid, npc = stop["carte"], stop["pnj"]
        visit = trace[len(before)-1]
        if (f["carte_du_seuil"] != mid or not visit["lieu"] or visit["lieu"]["carte"] != mid
                or visit.get("pnj") != npc or visit["genre"] != "dialogue"):
            rejections["dialogue_du_pnj_non_recoupé"] += 1
            continue
        groups[(parent,cut,next_id,mid,npc)].append(q)
    result = []
    for (p,cut,nxt,mid,npc), group in sorted(groups.items()):
        if len(group) < 2:
            rejections["aucune_autre_prise_à_cette_phase"] += 1
            continue
        stop = index[group[0]]["départs"][0]
        result.append(dict(parent=p, seuil=cut, prochain=nxt, carte=mid, pnj=npc,
                           position=stop["coordonnées"], quêtes=sorted(group)))
    return dict(groupes=result, non_proposés=dict(rejections))


def _opening(native, geo, parent, parse, rank, first):
    """Offer an early launch reminder only if all simple prior quest gates fit."""
    root = geo["quêtes"][parent]
    if not root["départ_unique"]:
        return None
    gate = PICK["_guards"](root["critère_de_prise"],parse,native)
    if (gate is None or any(rank.get(q,len(rank)) >= first for q in gate["quêtes_requises"])):
        return None
    start = root["départs"][0]
    name = native["npcs"].get(start["pnj"],{}).get("nom")
    return dict(pnj=name, position=start["coordonnées"]) if name else None


def project(plan, native, geo, parse, index, *, max_gap=8):
    rows = deepcopy(plan["etapes"])
    ranks = {r["quete"]: i for i,r in enumerate(rows)}
    cards = {r["quete"]: r for r in rows}
    notes, skipped = [], Counter()
    for p in index["groupes"]:
        parent = p["parent"]
        if parent not in ranks:
            skipped["parent_absent_du_guide"] += 1
            continue
        qids = sorted((q for q in p["quêtes"] if q in ranks),key=ranks.__getitem__)
        if len(qids) < 2 or ranks[qids[-1]] - ranks[qids[0]] > max_gap:
            skipped["prises_absentes_ou_éloignées"] += 1
            continue
        host = qids[0]
        places = [cards[q] for q in qids]
        # Never suggest an early take if completing another step is ordered before it.
        if any(c.get("bloc_actif") or c.get("pause_de_journal")
               or any(ranks.get(d,len(ranks)) >= ranks[host]
                      for d in set(c.get("prerequis", [])) | set(c.get("ordre_avant", [])))
               for c in places):
            skipped["préalables_du_guide_non_confirmés"] += 1
            continue
        c = cards[host]
        if any(line.startswith(START) for line in c["actions_locales"]):
            skipped["rappel_déjà_présent"] += 1
            continue
        npc = native["npcs"].get(p["pnj"],{}).get("nom","")
        xy = tuple(p["position"])
        i = PICK["_anchor"](c,npc,xy)
        if i is None or not npc:
            skipped["début_du_guide_non_confirmé"] += 1
            continue
        opening = _opening(native,geo,parent,parse,ranks,ranks[host])
        pname = native["quests"][parent].get("nom","")
        if not pname:
            skipped["titre_parent_absent"] += 1
            continue
        lead = ""
        if opening and ranks[parent] > ranks[host]:
            px,py = opening["position"]
            lead = (f"Si « {pname} » n’est pas encore lancée, prends-la auprès de {opening['pnj']} "
                    f"[{px}, {py}] si elle est proposée. ")
        x,y = xy
        them = ", ".join(f"« {cards[q]['nom']} »" for q in qids)
        note = (f"{START} {lead}Après avoir parlé à {npc} [{x}, {y}] pendant « {pname} », "
                f"prends {them} si ces quêtes sont proposées, sans rendre « {pname} ». "
                "Suis ensuite les objectifs aux fiches prévues.")
        if len(note)>1100 or len(c["actions_locales"])>=850:
            skipped["limite_lecteur"] += 1
            continue
        # The parent can be listed later: show its opening BEFORE the current departure.
        at = i
        c["actions_locales"].insert(at,note)
        for marker in c.get("succes_donjons", []):
            if marker["avant"] >= at:
                marker["avant"] += 1
        notes.append(p | dict(ancre=host, quêtes=qids, note=note, parent_ouverture=opening))
    return rows, dict(rappels=notes, non_proposés=dict(skipped))


def ready(group, state):
    """Only when a supplied state matches the exact phase and actual offers."""
    if not isinstance(state,dict) or state.get("accès_confirmé") is not True:
        return []
    def ids(name):
        values = state.get(name)
        return {v for v in values if exact(v)} if isinstance(values,(list,tuple,set,frozenset)) else set()
    active,finished = ids("quêtes_actives"), ids("quêtes_terminées")
    phase = state.get("objectif_actif_par_quête")
    p = group["parent"]
    cursor = phase.get(p) if isinstance(phase,dict) else None
    if (not exact(state.get("carte")) or state["carte"] != group["carte"]
            or not exact(state.get("pnj")) or state["pnj"] != group["pnj"]
            or p not in active or p in finished or not exact(cursor) or cursor != group["prochain"]):
        return []
    offers = ids("prises_disponibles")
    return [q for q in group["quêtes"] if q in offers-active-finished]

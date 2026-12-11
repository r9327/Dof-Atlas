"""Find a real launch opportunity after a nonadjacent quest's local turn-in."""
from collections import Counter, defaultdict
from copy import deepcopy
from pathlib import Path
from runpy import run_path

ROOT = Path(__file__).parent
PICK = run_path(str(ROOT / "compiler-prises-au-depart.py"))
RETURN = run_path(str(ROOT / "compiler-rendus-pnj.py"))
START = "Juste après le rendu :"


def project(plan, native, compiled, geographic, witness, parse, *, width=9):
    rows = deepcopy(plan["etapes"])
    cards = {r["quete"]: r for r in rows}
    rank = {q:i for i,q in enumerate(cards)}
    geo = geographic["quêtes"]
    proposals, reasons = defaultdict(list), Counter()
    for q,r in cards.items():
        dest = geo.get(q)
        if (not dest or not dest["journal_relié"] or not dest["départ_unique"] or dest["événement"]
                or dest["répétable"] or r.get("bloc_actif") or r.get("pause_de_journal")):
            continue
        required = PICK["_guards"](dest["critère_de_prise"],parse,native)
        if not required or not required["quêtes_requises"]:
            continue
        stop = dest["départs"][0]
        mid,npc = stop["carte"],stop["pnj"]
        xy = tuple(stop["coordonnées"])
        starter = native["npcs"][npc].get("nom","")
        if PICK["_anchor"](r,starter,xy) is None:
            reasons["prise_du_guide_non_confirmée"] += 1
            continue
        for parent in required["quêtes_requises"]:
            if parent not in rank or not 2 <= rank[q]-rank[parent] <= width:
                continue
            host = cards[parent]
            if host.get("bloc_actif") or host.get("pause_de_journal"):
                reasons["rendu_sur_une_fenêtre_complexe"] += 1
                continue
            dependencies = set(required["quêtes_requises"]) | set(r.get("prerequis", [])) | set(r.get("ordre_avant", []))
            if any(rank.get(d,len(rank)) >= rank[parent] for d in dependencies - {parent}):
                reasons["préalable_trop_tardif"] += 1
                continue
            # At least one real different launch marker occurs before the scheduled pickup.
            between = [geo.get(c["quete"], {}) for c in rows[rank[parent]+1:rank[q]]]
            if not any(t.get("départ_unique") and t["départs"][0]["carte"] != mid for t in between):
                reasons["aucun_arrêt_intercalé_localisé"] += 1
                continue
            last = geo.get(parent,{}).get("dernier_repère_du_journal",{})
            fin = last.get("pnj")
            if not fin or not last.get("lieu") or last["lieu"]["carte"] != mid:
                continue
            oid = last["objectif"]
            turn = RETURN["terminal"](native,compiled,witness,parent,oid,mid,fin)
            if turn is None:
                reasons["rendu_final_non_recoupé"] += 1
                continue
            finisher = native["npcs"][fin].get("nom","")
            i = RETURN["_anchor"](host,finisher,xy)
            if i is None:
                reasons["instruction_finale_non_localisée"] += 1
                continue
            token = PICK["fold"](r["nom"])
            if any(PICK["TAKE"].search(line) and token in PICK["fold"](line)
                   for prev in rows[max(0,rank[parent]-45):rank[q]]
                   for line in prev["actions_locales"]):
                reasons["prise_déjà_signalée"] += 1
                continue
            proposals[parent].append(dict(source=parent, cible=q, titre=r["nom"], fiche=rank[q]+1,
                                          carte=mid, pnj_de_rendu=fin,pnj_de_prise=npc,
                                          nom_du_pnj_de_prise=starter, position=list(xy), rendu=turn,
                                          exigences=required, ancre=i))
    placed = []
    for parent,entries in proposals.items():
        c = cards[parent]
        by_npc = defaultdict(list)
        for e in entries:
            by_npc[e["pnj_de_prise"]].append(e)
        if len(by_npc) != 1:
            reasons["prises_différentes_à_ce_rendu"] += 1
            continue
        same_npc, = by_npc.values()
        same_npc.sort(key=lambda t:rank[t["cible"]])
        first = same_npc[0]
        if len({t["ancre"] for t in same_npc}) != 1:
            reasons["ancre_du_rendu_incohérente"] += 1
            continue
        x,y = first["position"]
        names = "; ".join(f"« {e['titre']} » (fiche {e['fiche']})" for e in same_npc)
        only = len(same_npc)==1
        offer = "si la quête est proposée" if only else "si elles sont proposées"
        text = (f"{START} avant de quitter [{x}, {y}], prends {names} chez "
                f"{first['nom_du_pnj_de_prise']} {offer}. Garde les objectifs aux fiches prévues.")
        if len(c["actions_locales"])>=850 or len(text)>1100:
            reasons["limite_lecteur"] += 1
            continue
        at = first["ancre"]+1
        c["actions_locales"].insert(at,text)
        for m in c.get("succes_donjons", []):
            if m["avant"]>=at:
                m["avant"]+=1
        placed.append(dict(source=parent, prises=same_npc, texte=text))
    return rows,dict(relais=placed, non_proposés=dict(reasons))


def ready(entry,state):
    """Do not advise the second interaction until the completion and offer are explicit."""
    if not isinstance(state,dict):
        return False
    if state.get("accès_confirmé") is not True:
        return False
    q=entry["source"]
    done=state.get("quêtes_terminées")
    if not isinstance(done,(list,tuple,set,frozenset)) or not any(type(v) is int and v==q for v in done):
        return False
    adapted = dict(carte=entry["carte"],pnj=entry["pnj_de_prise"],
                   quêtes=[dict(quête=entry["cible"],exigences=entry["exigences"])])
    return bool(PICK["ready"](adapted,state))

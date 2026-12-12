"""Find conditional same-PNJ turn-ins, without moving or completing quests."""
from collections import Counter
from copy import deepcopy
from pathlib import Path
import re
from runpy import run_path

ROOT = Path(__file__).parent
PNJ = run_path(str(ROOT / "compiler-passages-pnj.py"))
launch = run_path(str(ROOT / "compiler-passages-combats.py"))["launch"]
DIRECT = re.compile(r"\b(?:parlez|parler|aller voir|retourn\w* voir|remett\w*|donne\w*|montr\w*|ramen\w*|résum\w*)\b", re.I)


def exact_positive(value):
    return type(value) is int and value > 0


def terminal(native, compiled, index, q, oid, mid, npc):
    """Last mapped, explicitly interactive objective in the witnessed journal."""
    row = native["quests"].get(q, {})
    rec = compiled["quêtes"].get(q, {})
    ids = rec.get("objectifs", ())
    if (not row or row.get("repeatType") or row.get("isEvent")
            or not rec.get("journal_relié") or not ids or ids[-1] != oid or ids.count(oid) != 1
            or not any(e["quête"] == q and e["objectif"] == oid for e in index["rendus"].get((mid,npc), ()))):
        return None
    goal = compiled["objectifs_expliqués"].get(oid, {})
    raw = native["questobjectives"].get(oid, {})
    tail = (row.get("stepIds") or [None])[-1]
    step = native["queststeps"].get(tail, {})
    entity, params = goal.get("entités", {}), raw.get("parameters", {})
    if (not (exact_positive(tail) and exact_positive(mid) and exact_positive(npc))
            or step.get("questId") != q or not step.get("rewardsIds")
            or not step.get("objectiveIds") or step["objectiveIds"][-1] != oid or raw.get("stepId") != tail
            or mid not in native["mapsinformation"] or npc not in native["npcs"]
            or goal.get("carte") != mid or raw.get("mapId") != mid
            or entity.get("pnj") != npc or params.get("parameter0") != npc
            or params.get("dungeonOnly") != 0
            or not goal.get("titre")):
        return None
    info = dict(quête=q, objectif=oid, étape=tail, action=goal["titre"])
    typ = raw.get("typeId")
    if typ in (1,9) and goal.get("genre") == "dialogue" and params.get("numParams") == 1:
        return info | dict(nature="dialogue")
    if typ in (2,3) and goal.get("genre") == "item" and params.get("numParams") == 3:
        item, nb = entity.get("objet"), entity.get("quantite")
        use = "montrer" if typ == 2 else "donner"
        if (exact_positive(item) and exact_positive(nb) and item in native["items"]
                and params.get("parameter1") == item and params.get("parameter2") == nb
                and entity.get("usage_objet") == use and entity.get("nom_objet")):
            return info | dict(nature=use, objet=item, nom_objet=entity["nom_objet"], quantité=nb)
    return None  # Not an interactive finale (e.g. success or auto-trigger).


def stock_needed(objectives):
    """Enough stock regardless of dialog order. Showing does not consume."""
    give, show = Counter(), Counter()
    for e in objectives:
        if e["nature"] == "donner":
            give[e["objet"]] += e["quantité"]
        elif e["nature"] == "montrer":
            show[e["objet"]] = max(e["quantité"],show[e["objet"]])
    return dict(give + show)


def verify_stop(proposal, state=None):
    """Check explicit offers at the actual current stop; never infer or mutate state."""
    if not isinstance(state,dict):
        return dict(état="personnage_non_vérifié", raisons=["aucun état du joueur"])
    fail = []
    if proposal.get("conditions_combinables") is not True:
        fail.append("effet d’un choix ou d’une condition de prise non recoupé")
    if (state.get("carte"), state.get("pnj")) != (proposal["carte"],proposal["pnj"]):
        fail.append("carte exacte ou PNJ différent")
    if state.get("accès_confirmé") is not True:
        fail.append("accès à cette instance non confirmé")
    goals = state.get("objectifs_de_rendu_disponibles")
    for e in proposal["objectifs"]:
        q, oid = e["quête"],e["objectif"]
        if not isinstance(goals,dict) or not exact_positive(goals.get(q)) or goals[q] != oid:
            fail.append(f"rendu final {oid} non proposé ici")
    inv = state.get("inventaire")
    for item,n in stock_needed(proposal["objectifs"]).items():
        if not isinstance(inv,dict) or not exact_positive(inv.get(item)) or inv[item] < n:
            fail.append(f"objet {item} : {n} requis au total")
    return dict(état="deux_rendus_possibles_ici" if not fail else "garder_les_rendus_séparés", raisons=fail)


def _deps(cards,native,q):
    walked, result = set(),set()
    pending=[q]
    while pending:
        here=pending.pop()
        if here in walked:
            continue
        walked.add(here)
        c=cards.get(here,{})
        # Walking potential ancestor edges is conservative even through a choice.
        direct=set(c.get("prerequis",()))|set(c.get("ordre_avant",())) | {
            int(i) for i in re.findall(r"(?<!\w)Q[fa]\s*=\s*(\d+)",
                           native["quests"].get(here,{}).get("startCriterion") or "")}
        result.update(direct)
        pending.extend(direct-walked)
    return result


def _anchor(card, name, xy):
    lines=card["actions_locales"]
    name_token=PNJ["normal"](name)
    if not name_token:
        return None
    # Match the final direct instruction, not a quoted tip, an early contact
    # with the same PNJ, or a distant heading. Truncated names are not guessed.
    found=[]
    cue=re.compile(r"\b(?:optionnel|facultatif|si vous|si tu|conseil|astuce)\b",re.I)
    for i,line in enumerate(lines[max(0,len(lines)-5):],max(0,len(lines)-5)):
        if (line.startswith((*PNJ["HEAD"], "Rendus au même PNJ", "Passage de combat"))
                or cue.search(line) or name_token not in PNJ["normal"](line) or not DIRECT.search(line)):
            continue
        pos={tuple(map(int,m)) for m in PNJ["COORD"].findall(line)}
        if not pos and i and name_token in PNJ["normal"](lines[i-1]):
            pos={tuple(map(int,m)) for m in PNJ["COORD"].findall(lines[i-1])}
        if pos and pos != {xy}:
            continue
        found.append(i)
    return found[0] if len(found)==1 else None


def project(plan,native,compiled,index,candidates,*,max_notes=16):
    rows = deepcopy(plan["etapes"])
    cards = {r["quete"]:r for r in rows}
    rank = {q:i for i,q in enumerate(cards)}
    known, skipped, placed = [],Counter(),[]
    anchors=[]
    for p in candidates:
        mid,npc = p["carte"],p["pnj"]
        if len(p["objectifs"]) != 2 or not all(e["quête"] in rank for e in p["objectifs"]):
            skipped["paire_hors_du_parcours"] += 1
            continue
        spec=sorted(p["objectifs"],key=lambda e:rank[e["quête"]])
        a,b=(e["quête"] for e in spec)
        one,two=(terminal(native,compiled,index,e["quête"],e["objectif"],mid,npc) for e in spec)
        if not one or not two:
            skipped["pas_deux_objectifs_finaux_interactifs_recoupés"] += 1
            continue
        deps_a,deps_b=(_deps(cards,native,q) for q in (a,b))
        if a==b or a in deps_b or b in deps_a or a in deps_a or b in deps_b:
            skipped["quête_en_série_ou_active_requise"] += 1
            continue
        qs=(a,b)
        gates=[launch(native["quests"][q].get("startCriterion")) for q in qs]
        name=native["npcs"][npc].get("nom")
        xy=tuple(native["mapsinformation"][mid].get(k) for k in ("posX","posY"))
        if not name or not all(type(v) is int and abs(v)<=1000 for v in xy):
            skipped["lieu_ou_pnj_non_nommé"] += 1
            continue
        targets=[e | dict(titre=cards[q]["nom"]) for e,q in zip((one,two),qs,strict=True)]
        combinable = all(g is not None for g in gates) and not any(
            c.get("bloc_actif") or c.get("pause_de_journal")
            or any(launch(cond) is None for cond in c.get("conditions_a_verifier",()))
            for c in (cards[a],cards[b]))
        r=dict(carte=mid,pnj=npc,nom=name,position=list(xy),objectifs=targets,
               stock_minimum=stock_needed(targets),personnage_non_vérifié=True,
               conditions_combinables=combinable)
        known.append(r)
        starts=[native["quests"][q].get("startPosition") or [] for q in qs]
        if (not combinable or any(len(s)!=1 or s[0].get("mapId") not in native["mapsinformation"]
                    or s[0].get("npcId") not in native["npcs"] for s in starts)):
            skipped["prise_ou_choix_non_recoupé_pour_le_trajet"] += 1
            continue  # Can still recognize verified current offers; don't suggest an early visit.
        if any(rank.get(parent,len(rows))>=rank[a] for parent in deps_a|deps_b):
            skipped["préalable_non_placé_avant_le_premier_rendu"] += 1
            continue
        at=_anchor(cards[a],name,xy)
        if at is None or _anchor(cards[b],name,xy) is None:
            skipped["dialogue_final_non_ancré_dans_les_deux_fiches"] += 1
            continue
        anchors.append((rank[b]-rank[a],rank[a],at,r))
    spent=set()
    for _,_,at,p in sorted(anchors,key=lambda v:v[:3]):
        first,later=p["objectifs"]
        q=first["quête"]
        if spent & {q,later["quête"]}:
            skipped["déjà_couvert_par_un_arrêt_proche"] += 1
            continue
        if len(placed)>=max_notes:
            skipped["plafond_de_rappels"] += 1
            continue
        x,y=p["position"]
        need=p["stock_minimum"]
        labels={e["objet"]:e["nom_objet"] for e in p["objectifs"] if "objet" in e}
        stock=(" Vérifie ton stock : "+", ".join(f"{n} × {labels[i]}" for i,n in sorted(need.items()))+".") if need else ""
        line=(f"Rendus au même PNJ · {p['nom']} [{x}, {y}] : si les deux rendus sont déjà proposés ici{', et que tu as les objets' if need else ''}, "
              f"termine « {first['titre']} » puis « {later['titre']} ».{stock} "
              "Sinon garde la suite du parcours.")
        c=cards[q]
        if len(c["actions_locales"])>=850 or len(line)>1000:
            skipped["capacité_du_lecteur"] += 1
            continue
        if line not in c["actions_locales"]:
            c["actions_locales"].insert(at,line)
            for m in c.get("succes_donjons",()):
                if m["avant"]>=at:
                    m["avant"]+=1
        spent.update((q,later["quête"]))
        placed.append(p | dict(fiche=q, indication=line))
    return rows,dict(pistes_examinées=len(candidates),rendus_conditionnels=known,rappels_posés=placed,
                     limites=dict(skipped),itinéraire_modifié=False)

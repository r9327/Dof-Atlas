"""Recognize two distinct, current interactions during an exact same-room stop."""
from collections import Counter, defaultdict
from copy import deepcopy
from itertools import combinations
from pathlib import Path
import re
from runpy import run_path

ROOT=Path(__file__).parent
X=run_path(str(ROOT/"compiler-actions-avant-sortie.py"))
PNJ=run_path(str(ROOT/"compiler-rendus-pnj.py"))
norm=X["norm"]
COORD=re.compile(r"\[\s*(-?\d+)\s*,\s*(-?\d+)\s*\]")
ACTION=re.compile(r"\b(?:lire|lisez|consulter|consultez|fouiller|fouillez|cliquez|cliquer|recuper\w*|prelev\w*|prendr\w*|cherch\w*|trouv\w*|examin\w*|copi\w*|ramass\w*|obtiendr\w*|recolt\w*)\b")
EXCLUDE=re.compile(r"\b(?:puis |affront\w*|combatt\w*|combat |parlez|parler|s'adresser|fabriqu\w*|choisir|votre choix|soit|donjon|agress\w*|si vous|si tu)\b")
ITEM_GATE=re.compile(r"Pm=([1-9]\d*)&Qo=([1-9]\d*)")
SUBSTRATES=(
    (r"\b(?:os|ossements?|femurs?|rotules?|vertebres?|defenses?)\b","ossements"),
    (r"\bcendres?\b","cendres"),
    (r"\beau(?:-suaire)?\b","eau"),
    (r"\b(?:livres?|ouvrages?|parchemins?|tomes?|archives?|registres?|documents?)\b","lecture"),
    (r"\b(?:ecorce|fleurs?|racines?|echantillons?|touffes?|baies|graines?)\b","échantillon"),
)


def surface(text):
    return next((kind for pattern,kind in SUBSTRATES if re.search(pattern,norm(text))),None)


def simple_goal(goal):
    if goal.get("genre")!="interaction":
        return False
    s=norm(goal.get("titre",""))
    if not ACTION.match(s) or EXCLUDE.search(s):
        return False
    return surface(s) is not None


def item_index(native,old):
    out=defaultdict(list)
    for i,rec in native["items"].items():
        criterion=rec.get("criterions") or ""
        maps=set(map(int,re.findall(r"(?<!\w)Pm=([1-9]\d*)",criterion)))
        objectives=set(map(int,re.findall(r"(?<!\w)Qo=([1-9]\d*)",criterion)))
        if not maps or not objectives:
            continue
        prior=old["items"].get(i,{})
        exact=(ITEM_GATE.fullmatch(criterion) is not None
               and prior.get("criterions")==criterion and prior.get("nameId")==rec.get("nameId"))
        name=rec.get("nom") or ""
        usable=bool(exact and name and re.search(r"double.cliquez",norm(rec.get("description",""))))
        # An opaque or contradictory object variant blocks the join. Names alone
        # never identify which item works on which map.
        for map_id in sorted(maps):
            for oid in sorted(objectives):
                out[map_id,oid].append(dict(objet=i,nom=name,critère=criterion,confirmé=usable))
    return dict(out)


def _coords(text):
    return {tuple(map(int,m)) for m in COORD.findall(text)}


def _witness(goal,xy,blocks,tool):
    """Same quest's editorial witness; a mere name or position is not enough."""
    kind=surface(goal["titre"])
    title=norm(goal["titre"])
    specific=set(re.findall(r"[a-z]{5,}",title))-{
        "fouiller","premier","second","dernier","chercher","trouver","recuperer",
        "prelever","examiner","consulter","ramasser","ossements","ossement","prelevement",
        "echantillon","livre","document","parchemin","mortuaires","cadavres","catacombes"}
    found={}
    for i,(n,text) in enumerate(blocks):
        s=norm(text)
        if EXCLUDE.search(s) or not ACTION.search(s):
            continue
        coords=_coords(text)
        if not coords and i and not EXCLUDE.search(norm(blocks[i-1][1])):
            coords=_coords(blocks[i-1][1])
        if coords!={xy}:
            continue
        if surface(s)!=kind:
            continue
        if not tool and re.search(r"double.cliquez|dans (?:votre|ton) inventaire",s):
            continue  # The needed usable item was not proved.
        # Generic "livre"/"échantillon" are not enough to distinguish a target.
        if kind in {"lecture","échantillon"} and (not specific or not specific.intersection(re.findall(r"[a-z]{5,}",s))):
            continue
        found.setdefault(s,n)
    if len(found)==1:
        return next(iter(found.values()))
    if tool:
        # The item itself ties action to this exact map and journal objective.
        # The local solution must independently describe using this kind of item,
        # not just mention that a similarly named one exists.
        short=" ".join(norm(tool["nom"]).split()[:2])
        hints=[n for n,t in blocks if short in norm(t)
                and re.search(r"double.cliquez|a l'aide",norm(t)) and not X["OPTION"].search(norm(t))]
        if hints:
            return min(hints)
    return None


def compile(native,compiled,quests,old,array,*,excluded):
    locations=defaultdict(list)
    items=item_index(native,old)
    interior=X["dungeon_catalog"](native)
    dungeon_thresholds={r.get(k) for r in native["dungeons"].values() for k in ("entranceMapId","exitMapId")}
    reasons=Counter()
    for q,j in compiled["quêtes"].items():
        nr=native["quests"].get(q,{})
        if excluded(q) or not j.get("journal_relié") or not nr or nr.get("isEvent"):
            continue
        base=old["quests"].get(q,{})
        doc=quests.get(str(q),{})
        raw_start=array(nr,"startPosition")
        previous=[oid for sid in array(base,"stepIds") for oid in array(old["quest_steps"].get(sid,{}),"objectiveIds")]
        goals=j.get("objectifs",[])
        # Stable start, choices and local source identity. Gate only the simple
        # paths here, never choose an alignment or alternate way to launch it.
        eligible=(not nr.get("repeatType") and base and previous==goals and
                  len(set(goals))==len(goals) and
                  nr.get("startCriterion")==base.get("startCriterion") and
                  PNJ["launch"](nr.get("startCriterion")) is not None and
                  len(raw_start)==1 and raw_start==array(base,"startPosition") and
                  raw_start[0].get("mapId") in native["mapsinformation"] and
                  raw_start[0].get("npcId") in native["npcs"] and
                  doc.get("quest_id")==q and doc.get("mapping_status")=="matched" and doc.get("source_url") and
                  norm(doc.get("name",""))==norm(nr.get("nom","")))
        if not eligible:
            reasons["quête_ou_lancement_non_recoupé"]+=1
            continue
        blocks=X["source_blocks"](doc)
        for order,oid in enumerate(goals):
            g=compiled["objectifs_expliqués"].get(oid,{})
            mid=g.get("carte")
            if mid is None or not simple_goal(g) or mid not in native["mapsinformation"]:
                continue
            raw=native["questobjectives"].get(oid,{})
            params=raw.get("parameters",{})
            if (not raw or raw!=old["quest_objectives"].get(oid) or raw.get("typeId")!=0
                    or raw.get("mapId")!=mid or params.get("dungeonOnly")!=0
                    or not params.get("parameter0") or params["parameter0"]!=g.get("entités",{}).get("libelle_natif")
                    or mid in dungeon_thresholds or mid in interior["by_map"]
                    or native["mapsinformation"][mid].get("subAreaId") in interior["by_sub"]):
                reasons["objectif_non_recoupé_ou_donjon"]+=1
                continue
            coords=tuple(native["mapsinformation"][mid].get(k) for k in ("posX","posY"))
            if not all(type(v) is int and abs(v)<=1000 for v in coords):
                continue
            possible=items.get((mid,oid),())
            if possible and (len(possible)!=1 or not possible[0]["confirmé"]):
                reasons["objet_d_interaction_ambigu"]+=1
                continue
            item=possible[0] if possible else None
            if (b:=_witness(g,coords,blocks,item)) is None:
                reasons["action_locale_non_recoupée"]+=1
                continue
            locations[mid].append(dict(quête=q,objectif=oid,action=g["titre"],carte=mid,position=list(coords),
                source=doc["source_url"],bloc=b,objet_utilisable=item,étape=raw["stepId"],ordre_dans_le_journal=order,
                départ=dict(raw_start[0]),famille=surface(g["titre"])))
    return dict(cartes=dict(locations),limites=dict(reasons))


def anchor(card,f):
    """Action with exact coordinates, or a guide's unique local heading plus click."""
    xy=tuple(f["position"])
    lines=card["actions_locales"]
    title=norm(f["action"])
    target=set(re.findall(r"[a-z]{5,}",title))-{"recuperer","prelever","chercher","trouver","consulter","lire"}
    matches=[]
    for i,line in enumerate(lines):
        if line.startswith(("Recherche au passage","Zone :", "Départ déclaré")) or _coords(line)!={xy}:
            continue
        if EXCLUDE.search(norm(line)):
            continue
        following=lines[i+1] if i+1<len(lines) and not _coords(lines[i+1]) and not lines[i+1].startswith("Recherche au passage") else ""
        full=norm(line+" "+following)
        strong=title in full or bool(target.intersection(re.findall(r"[a-z]{5,}",full)))
        # Typical imported representation: an exact map heading and then the
        # generic click on the object, disambiguated by the source witness.
        if ACTION.search(full) and surface(full)==f["famille"] and (
                strong or f["famille"] in {"ossements","cendres","eau"}):
            matches.append(i)
    return matches[0] if len(matches)==1 else None


def verify_here(p,state=None):
    """No live state, no automatic progress, and no inferred access or stock."""
    if not isinstance(state,dict):
        return "état_du_personnage_non_vérifié"
    active=state.get("objectifs_actifs")
    visible=state.get("actions_accessibles_dans_cette_salle")
    if (state.get("carte")!=p["carte"] or state.get("accès_confirmé") is not True
            or not isinstance(active,dict) or not isinstance(visible,(tuple,list,set))):
        return "garder_les_actions_séparées"
    inv=state.get("inventaire") or {}
    for goal in p["objectifs"]:
        oid=goal["objectif"]
        actual=active.get(goal["quête"])
        if type(actual) is not int or actual!=oid or oid not in visible:
            return "garder_les_actions_séparées"
        if item:=goal.get("objet_utilisable"):
            count=inv.get(item["objet"]) if isinstance(inv,dict) else None
            if type(count) is not int or count<1:
                return "garder_les_actions_séparées"
    return "deux_actions_distinctes_possibles_ici"


def compatible_windows(candidates):
    """Longest non-crossing windows for each pair of quest journals."""
    clusters=defaultdict(list)
    for window in candidates:
        a,b=window[-2:]
        clusters[a["quête"],b["quête"]].append(window)
    best=[]
    for group in clusters.values():
        def stages(window):
            return tuple(f["ordre_dans_le_journal"] for f in window[-2:])

        def preference(path):
            return (-len(path),tuple((stages(group[i])[1],stages(group[i])[0],group[i][3]) for i in path))

        group.sort(key=stages)
        paths=[]
        for i,v in enumerate(group):
            a,b=stages(v)
            paths.append(min([(i,),*(paths[j]+(i,) for j,w in enumerate(group[:i])
                                    if stages(w)[0]<a and stages(w)[1]<b)],key=preference))
        best.extend(group[i] for i in min(paths,key=preference))
    return best


def project(plan,native,index,*,limit=25):
    rows=deepcopy(plan["etapes"])
    cards={r["quete"]:r for r in rows}
    rank={q:i for i,q in enumerate(cards)}
    blocked=Counter()
    candidates=[]
    deps={}
    for mid,es in index["cartes"].items():
        parts=sorted((f for f in es if f["quête"] in rank),key=lambda f:rank[f["quête"]])
        for a,b in combinations(parts,2):
            q,z=a["quête"],b["quête"]
            if q==z or rank[z]-rank[q]>limit:
                continue
            needs=[deps.setdefault(x,PNJ["_deps"](cards,native,x)) if x not in deps else deps[x] for x in (q,z)]
            if {q,z}&(needs[0]|needs[1]) or any(
                    rank.get(p,len(rows))>=rank[q] for p in (needs[0]|needs[1])):
                blocked["étape_en_série_ou_préalable_plus_tard"]+=1
                continue
            if any(c.get("bloc_actif") or c.get("pause_de_journal") or
                   any(PNJ["launch"](cond) is None for cond in c.get("conditions_a_verifier",()))
                   for c in (cards[q],cards[z])):
                blocked["fenêtre_de_quête_non_recoupée"]+=1
                continue
            at=anchor(cards[q],a)
            if at is None or anchor(cards[z],b) is None:
                blocked["cible_non_ancrée_dans_les_deux_fiches"]+=1
                continue
            if (a["carte"]!=mid or b["carte"]!=mid or a["objectif"]==b["objectif"]
                    or (a["objet_utilisable"] and b["objet_utilisable"]
                        and a["objet_utilisable"]["objet"]==b["objet_utilisable"]["objet"])):
                blocked["identité_ou_stock_commun_non_prouvé"]+=1
                continue
            candidates.append((rank[z]-rank[q],rank[q],at,mid,a,b))
    offered=set()
    used=set()
    poses=defaultdict(list)
    notes=[]
    compatible=compatible_windows(candidates)
    if len(compatible)<len(candidates):
        blocked["fenêtres_qui_inversent_l_ordre_d_un_journal"]=len(candidates)-len(compatible)
    for _,_,at,mid,a,b in sorted(compatible,key=lambda v:v[:4]):
        q,z=a["quête"],b["quête"]
        combo={a["objectif"],b["objectif"]}
        if offered&combo or (q,at) in used:
            continue
        x,y=a["position"]
        sub=native["mapsinformation"][mid].get("subAreaId")
        where=native["subareas"].get(sub,{}).get("nom")
        scope=f"{where} " if where else ""
        pre=[]
        for f in (a,b):
            if item:=f["objet_utilisable"]:
                pre.append(f"Utilise la « {item['nom']} » prévue pour cette carte.")
        extra=(" "+" ".join(pre)) if pre else ""
        line=(f"Recherche au passage · {scope}[{x}, {y}] : si les deux objectifs sont actifs et accessibles dans cette salle, "
              f"fais « {a['action']} » pour « {cards[q]['nom']} » et « {b['action']} » pour « {cards[z]['nom']} »."
              f"{extra} Vérifie les deux dans le journal ; sinon garde le parcours prévu.")
        if line not in cards[q]["actions_locales"]:
            if len(cards[q]["actions_locales"])+len(poses[q])>=850 or len(line)>1000:
                blocked["capacité_du_lecteur"]+=1
                continue
            poses[q].append((at,line))
        notes.append(dict(carte=mid,fiche=q,objectifs=[a,b],indication=line,
                          personnage_non_vérifié=True,interaction_unique_prouvée=False))
        offered.update(combo)
        used.add((q,at))
    for q,edits in poses.items():
        c=cards[q]
        for at,line in sorted(edits,reverse=True):
            c["actions_locales"].insert(at,line)
            for m in c.get("succes_donjons",()):
                if m["avant"]>=at:
                    m["avant"]+=1
    return rows,dict(rappels_posés=notes,limites=dict(blocked),itinéraire_modifié=False)

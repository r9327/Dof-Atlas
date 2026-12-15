"""Recognize two NPC actions per visit, without adding map or quest edges."""
from collections import Counter, defaultdict
from copy import deepcopy
from itertools import combinations
from pathlib import Path
import re
from runpy import run_path

P=run_path(str(Path(__file__).with_name("compiler-remises-intermediaires.py")))
PREFIX=P["MAP_PREFIX"]
R=P["R"]
# Ignore prose describing another required interaction or a change of place.
UNSAFE=re.compile(r"\b(?:puis|se jeter|sortir|descendre|monter|entrer|clique\w*|combat\w*|"
                  r"agress\w*|teleport\w*|affront\w*|attaqu\w*|automatiquement)\b")


def ready(pair,state):
    """Require the current instance and individually accessible NPCs."""
    if not isinstance(state,dict) or type(state.get("carte")) is not int or state["carte"]!=pair["carte"]:
        return False
    if state.get("accès_confirmé") is not True:
        return False
    actors=state.get("pnj_accessibles")
    if not isinstance(actors,dict) or any(actors.get(v["pnj"]) is not True for v in pair["visites"]):
        return False
    if pair["classes"] and (type(state.get("classe")) is not int or state["classe"] not in pair["classes"]):
        return False
    return P["available_actions"](pair,state.get("objectifs_proposés"),state.get("inventaire"))


def action_ids(stop):
    return {f["objectif"] for f in stop["actions"]}


def anchor_dialogue(g,card,n,c):
    """Distinguish a journal dialogue from other visits to that same NPC."""
    raw=card["actions_locales"]
    lines=[(i,x) for i,x in enumerate(raw) if not x.startswith((PREFIX,P["PREFIX"]))]
    authored=[P["ACT"].fullmatch(P["norm"](line).strip(" .")) for _,line in lines]
    actor=P["norm"](n["npcs"][g["pnj"]]["nom"])
    matches=[(j,lines[j][0]) for j,m in enumerate(authored) if m and m[1]==actor]
    # The final journal dialogue cannot be the unrelated departure at a
    # homonymous actor. Require the exact final authored line as well.
    if g["final"]:
        return g["ancre"] if matches and matches[-1][1]==lines[-1][0]==g["ancre"] else None
    if len(matches)==1:
        return g["ancre"]
    # For repeated actors, corroborate with the exact native goals on
    # BOTH sides, on this instance and within the same native step.
    q=g["quête"]
    f,=g["actions"]
    ids=c["quêtes"][q]["objectifs"]
    i=ids.index(f["objectif"])
    if i==0 or i+1==len(ids):
        return None
    prev,after=(P["facts"](n,c,q,ids[k]) for k in (i-1,i+1))
    if (not prev or not after or any(a["étape"]!=f["étape"] or a["carte"]!=f["carte"]
                                    or a["nature"]!="dialogue" for a in (prev,after))
            or len({prev["pnj"],f["pnj"],after["pnj"]})!=3):
        return None
    names=[P["norm"](n["npcs"][a["pnj"]]["nom"]) for a in (prev,after)]
    exact=[]
    for j,k in matches:
        if j==0 or j+1==len(lines):
            continue
        peers=(authored[j-1],authored[j+1])
        if not all(m and m[1]==name and not UNSAFE.search(m[2]) for m,name in zip(peers,names,strict=True)):
            continue
        # The adjacent actions do not themselves switch map; require an
        # explicit local header before the contiguous conversation.
        for h in range(j+1,max(-1,j-6),-1):
            _,line=lines[h]
            pos=P["P"]["_pos"](line)
            if pos:
                if h<=j and pos=={tuple(g["position"])}:
                    exact.append(k)
                break
            if not authored[h]:
                break
    return exact[0] if len(exact)==1 else None


def describes(group,card,actors):
    actions=group["actions"]
    name=actors[group["pnj"]]["nom"]
    if actions[0]["nature"]=="dialogue":
        detail=f"parle à {name} (« {group['action_source']} »)"
    else:
        items=", ".join(f"{e['quantité']} × {e['nom_objet']}" for e in actions)
        verb="montre" if actions[0]["nature"]=="montrer" else "donne"
        detail=f"{verb} {items} à {name}"
    return f"{detail} pour « {card['nom']} »"


def project(plan,n,c,parse,*,same_npc=(),max_gap=24,limit=9):
    rows=deepcopy(plan["etapes"])
    cards,rank,guards,deps,index=P["collect"](rows,n,c,parse)
    grouped=defaultdict(list)
    already={a["objectif"] for visit in same_npc for g in visit["visites"] for a in g["actions"]}
    rejected=Counter()
    for (mid,pnj),stops in index.items():
        if not R["exact_positive"](mid) or not R["exact_positive"](pnj):
            continue
        for g in stops:
            q=g["quête"]
            i=g["ancre"]
            if g["actions"][0]["nature"]=="dialogue":
                i=anchor_dialogue(g|dict(pnj=pnj),cards[q],n,c)
                if i is None and g["ancre"] is not None:
                    rejected["dialogue_ancré_au_mauvais_moment_ou_ambigu"]+=1
            if i is None:
                continue
            line=cards[q]["actions_locales"][i]
            authored=P["ACT"].fullmatch(P["norm"](line).strip(" ."))
            if not authored or UNSAFE.search(authored[2]):
                continue
            grouped[mid].append(g|dict(pnj=pnj,ancre=i,action_source=line.partition(":")[2].strip(" .")))
    candidates=[]
    for mid,stops in grouped.items():
        for a,b in combinations(sorted(stops,key=lambda s:(rank[s["quête"]],s["ancre"],s["pnj"])),2):
            q,z=a["quête"],b["quête"]
            if a["pnj"]==b["pnj"] or q==z or rank[z]-rank[q]>max_gap:
                continue
            if q in deps[z] or z in deps[q] or q in deps[q] or z in deps[z]:
                rejected["quêtes_en_série_ou_protégées"]+=1
                continue
            if any(parent in rank and rank[parent]>=rank[q] for parent in deps[q]|deps[z]):
                rejected["préalable_après_la_première_visite"]+=1
                continue
            classes=sorted(guards[q][1]|guards[z][1])
            if len(classes)>1:
                rejected["classes_différentes"]+=1
                continue
            if already&(action_ids(a)|action_ids(b)):
                rejected["action_déjà_couverte_au_même_pnj"]+=1
                continue
            candidates.append((rank[z]-rank[q],rank[q],mid,a,b,classes))
    result,spent,annotated=[],set(),set()
    for _,_,mid,a,b,classes in sorted(candidates,key=lambda v:(*v[:3],-v[3]["ancre"])):
        q,z=a["quête"],b["quête"]
        ids=action_ids(a)|action_ids(b)
        if len(result)>=limit or spent&ids or q in annotated:
            rejected["conseil_déjà_couvert_ou_limite"]+=1
            continue
        x,y=a["position"]
        first,second=(describes(g,cards[g["quête"]],n["npcs"]) for g in (a,b))
        variant=" Pour ta variante de classe :" if classes else ""
        tip=(f"{PREFIX} [{x}, {y}].{variant} Si les deux PNJ sont accessibles ici et que les deux actions sont déjà proposées, "
             f"{first}, puis {second} si l’action est toujours proposée. Sinon, garde l’ordre prévu.")
        ix=a["ancre"]
        lines=cards[q]["actions_locales"]
        if len(tip)>1000 or len(lines)>=850 and tip not in lines:
            rejected["capacité_du_lecteur"]+=1
            continue
        # Plan unchanged: amending the player's original actions is outside this pass.
        if tip not in lines:
            lines.insert(ix,tip)
            for s in cards[q].get("succes_donjons",()):
                if s["avant"]>=ix:
                    s["avant"]+=1
        annotated.add(q)
        spent.update(ids)
        result.append(dict(fiche=q,carte=mid,monde=n["mapsinformation"][mid]["worldMap"],
                           classes=classes,visites=[{k:v for k,v in g.items() if k!="ancre"} for g in (a,b)],
                           stock_minimum=R["stock_needed"](a["actions"]+b["actions"]),
                           indication=tip,accès_en_jeu_non_vérifié=True,temps_non_mesuré=True))
    return rows,dict(visites_regroupables=result,refus=dict(rejected),itinéraire_modifié=False)

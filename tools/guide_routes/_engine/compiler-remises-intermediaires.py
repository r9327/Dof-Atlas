"""Find independent actions at one exact NPC, not necessarily quest finales."""
from collections import Counter, defaultdict
from copy import deepcopy
from itertools import combinations, groupby
from pathlib import Path
import re
from runpy import run_path

ROOT=Path(__file__).parent
R=run_path(str(ROOT/"compiler-rendus-pnj.py"))
C=run_path(str(ROOT/"compiler-ateliers-partages.py"))
P=run_path(str(ROOT/"recouper-premiere-visite.py"))
norm=P["norm"]
PREFIX="Même visite ·"
MAP_PREFIX="Même carte ·"
ACT=re.compile(r"^parle(?:z|r)? a ([^:]+?)\s*:\s*(.+)")
VERB=re.compile(r"^(?:(?:lui )?(montrer|donner|remettre|rapporter)\s+(?:le |la |les |l')?)(.+)")
SKIP=re.compile(r"\b(?:optionnel|facultatif|si tu|si vous|teleport\w*|agress\w*|lance\w* un combat|au choix)\b")


def facts(n,c,q,oid):
    raw=n["questobjectives"].get(oid,{})
    e=c["objectifs_expliqués"].get(oid,{})
    ent=e.get("entités",{})
    a=raw.get("parameters",{})
    sid=raw.get("stepId")
    row=n["queststeps"].get(sid,{})
    quest=n["quests"][q]
    t=raw.get("typeId")
    mid,actor=e.get("carte"),ent.get("pnj")
    if (t not in (1,2,3) or e.get("type")!=t or mid not in n["mapsinformation"] or raw.get("mapId")!=mid
            or actor not in n["npcs"] or a.get("parameter0")!=actor or a.get("dungeonOnly")!=0
            or sid not in quest.get("stepIds",()) or row.get("questId")!=q or row.get("objectiveIds",()).count(oid)!=1):
        return None
    m=n["mapsinformation"][mid]
    xy=(m.get("posX"),m.get("posY"))
    if not all(type(v) is int and abs(v)<=1000 for v in xy):
        return None
    f=dict(quête=q,objectif=oid,étape=sid,carte=mid,pnj=actor,position=list(xy))
    if t==1 and e.get("genre")=="dialogue" and a.get("numParams")==1:
        return f|dict(nature="dialogue")
    item,nb=ent.get("objet"),ent.get("quantite")
    verb="montrer" if t==2 else "donner"
    if (t not in (2,3) or e.get("genre")!="item" or a.get("numParams")!=3 or ent.get("usage_objet")!=verb
            or item not in n["items"] or a.get("parameter1")!=item or a.get("parameter2")!=nb
            or not R["exact_positive"](nb) or not ent.get("nom_objet") or ent["nom_objet"]!=n["items"][item]["nom"]):
        return None
    return f|dict(nature=verb,objet=item,quantité=nb,nom_objet=ent["nom_objet"])


def anchor(card,group,name,allfacts):
    f=group[0]
    loc={tuple(f["position"])}
    pn=norm(name)
    out=[]
    lines=[(i,x) for i,x in enumerate(card["actions_locales"]) if not x.startswith((PREFIX,MAP_PREFIX))]
    for j,(i,line) in enumerate(lines):
        m=ACT.fullmatch(norm(line).strip(" ."))
        if not m or m[1]!=pn or SKIP.search(m[2]):
            continue
        coords=P["_pos"](line)
        lead=lines[j-1][1] if j else ""
        if (coords or P["_pos"](lead))!=loc:
            continue
        if f["nature"]=="dialogue":
            if VERB.match(m[2]) or len([a for a in allfacts if a and a["pnj"]==f["pnj"]
                                       and a["carte"]==f["carte"] and a["nature"]=="dialogue"])!=1:
                continue
            out.append(i)
            continue
        v=VERB.match(m[2])
        if not v or ("montrer" if v[1]=="montrer" else "donner")!=f["nature"]:
            continue
        claim=v[2].strip(" .")
        named=[norm(a["nom_objet"]) for a in group]
        if len(group)==1:
            # One locally unique short reference, with at least four letters.
            target=named[0]
            alternatives={norm(a["nom_objet"]) for a in allfacts if a and a["nature"]==f["nature"]
                          and a.get("nom_objet") and a["carte"]==f["carte"] and a["pnj"]==f["pnj"]}
            if (len(claim)>=4 and (target==claim or claim in target.split()) and
                    {x for x in alternatives if x==claim or claim in x.split()}=={target}):
                out.append(i)
        elif f["nature"]=="montrer" and claim in ("produits","ingredients","ressources"):
            # A collective mention needs corroboration for every named object
            # from an explicit authored list or a previous crafting instruction.
            authored=" ".join(norm(x) for _,x in lines[max(0,j-9):j])
            if all(re.search(r"\b"+re.escape(item)+r"\b",authored) for item in named):
                out.append(i)
    return out[0] if len(out)==1 else None


def ready(pair,state):
    """Require the actual room, NPC, both offered objectives and sufficient stock."""
    if not isinstance(state,dict) or state.get("accès_confirmé") is not True:
        return False
    if any(type(state.get(k)) is not int or state[k]!=pair[k] for k in ("carte","pnj")):
        return False
    offered=state.get("objectifs_proposés")
    inv=state.get("inventaire")
    if not isinstance(offered,dict) or not isinstance(inv,dict):
        return False
    if pair["classes"] and (type(state.get("classe")) is not int or state["classe"] not in pair["classes"]):
        return False
    return available_actions(pair,offered,inv)


def available_actions(pair,offered,inv):
    """Check quest-scoped offers and stock without altering player state."""
    if not isinstance(offered,dict) or not isinstance(inv,dict):
        return False
    for g in pair["visites"]:
        active=offered.get(g["quête"])
        if type(active) is int:
            active=[active]
        if not isinstance(active,(list,tuple,set,frozenset)):
            return False
        if not {a["objectif"] for a in g["actions"]}<={x for x in active if type(x) is int}:
            return False
    return all(R["exact_positive"](inv.get(k)) and inv[k]>=v for k,v in pair["stock_minimum"].items())


def collect(rows,n,c,parse):
    """Read independently anchored native actions without modifying cards."""
    cards={x["quete"]:x for x in rows}
    rank={q:i for i,q in enumerate(cards)}
    guards,deps={},{}
    stops=defaultdict(list)
    for q,card in cards.items():
        native=n["quests"].get(q,{})
        rec=c["quêtes"].get(q,{})
        if (not rec.get("journal_relié") or native.get("isEvent") or native.get("repeatType")
                or card.get("bloc_actif") or card.get("pause_de_journal")
                or (g:=C["_guards"](n,q,parse)) is None):
            continue
        guards[q]=g
        deps[q]=R["_deps"](cards,n,q)
        ids=rec.get("objectifs",[])
        ff=[facts(n,c,q,o) for o in ids]
        # An authored action can mention all the items of one native batch.
        # Never suggest an incomplete subset as the complete hand-over.
        def key(a):
            if a and a["nature"]!="dialogue":
                return (a["carte"],a["pnj"],a["étape"],a["nature"])
            return id(a) if a else None
        for _,raw in groupby(ff,key):
            pack=list(raw)
            f=pack[0]
            if not f or len(pack)>8 or len({a.get("objet") for a in pack})!=len(pack):
                continue
            actor=n["npcs"][f["pnj"]]["nom"]
            if not actor:
                continue
            at=anchor(card,pack,actor,ff)
            # Retain this native candidate to count rejected serial and ambiguous cases.
            stops[(f["carte"],f["pnj"])].append(dict(quête=q,actions=pack,ancre=at,
                 final=pack[-1]["objectif"]==ids[-1],position=f["position"]))
    return cards,rank,guards,deps,stops


def project(plan,n,c,parse,*,max_gap=12,limit=9):
    rows=deepcopy(plan["etapes"])
    cards,rank,guards,deps,stops=collect(rows,n,c,parse)
    rejected=Counter()
    candidates=[]
    for (mid,pnj),lst in stops.items():
        for a,b in combinations(sorted(lst,key=lambda e:rank[e["quête"]]),2):
            q,z=a["quête"],b["quête"]
            if q==z or rank[z]-rank[q]>max_gap or (a["final"] and b["final"]):
                continue
            if all(t["nature"]=="dialogue" for t in a["actions"]+b["actions"]):
                continue
            if q in deps[z] or z in deps[q] or q in deps[q] or z in deps[z]:
                rejected["quêtes_en_série_ou_protégées"]+=1
                continue
            if any(parent in rank and rank[parent]>=rank[q] for parent in deps[q]|deps[z]):
                rejected["préalable_après_la_première_visite"]+=1
                continue
            if a["ancre"] is None or b["ancre"] is None:
                rejected["action_pas_explicitement_ancrée"]+=1
                continue
            classes=sorted(guards[q][1]|guards[z][1])
            if len(classes)>1:
                rejected["classes_differentes"]+=1
                continue
            candidates.append((rank[z]-rank[q],rank[q],mid,pnj,a,b,classes))
    result,spent=[],set()
    for _,_,mid,pnj,a,b,classes in sorted(candidates,key=lambda v:v[:4]):
        q,z=a["quête"],b["quête"]
        if len(result)>=limit or spent&{q,z}:
            continue
        actor=n["npcs"][pnj]["nom"]
        x,y=a["position"]
        minimum=R["stock_needed"](a["actions"]+b["actions"])
        def describe(group):
            a=group["actions"]
            if a[0]["nature"]=="dialogue":
                return f"un dialogue pour « {cards[group['quête']]['nom']} »"
            listed=", ".join(f"{o['quantité']} × {o['nom_objet']}" for o in a)
            return f"{a[0]['nature']} {listed} pour « {cards[group['quête']]['nom']} »"
        lead="Pour ta variante de classe : " if classes else ""
        tip=(f"{PREFIX} {actor} [{x}, {y}] : {lead}si le journal propose déjà les deux actions, "
             f"regroupe {describe(a)} et {describe(b)}. "
             "Suis l’ordre des fiches et ne fais la deuxième action que si elle est toujours proposée.")
        if len(tip)>1000 or len(cards[q]["actions_locales"])>=850:
            rejected["capacité_du_lecteur"]+=1
            continue
        lines=cards[q]["actions_locales"]
        if tip not in lines:
            lines.insert(a["ancre"],tip)
            for s in cards[q].get("succes_donjons",()):
                if s["avant"]>=a["ancre"]:
                    s["avant"]+=1
        spent.update((q,z))
        result.append(dict(fiche=q,carte=mid,pnj=pnj,classes=classes,visites=[
                {k:v for k,v in e.items() if k!="ancre"} for e in (a,b)],
                stock_minimum=minimum,indication=tip,accès_en_jeu_non_vérifié=True,temps_non_mesuré=True))
    return rows,dict(visites_regroupables=result,refus=dict(rejected),itinéraire_modifié=False)

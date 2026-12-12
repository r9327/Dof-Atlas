"""Find conversations and distinct resource actions at the same exact stop."""
from collections import Counter, defaultdict
from copy import deepcopy
from itertools import groupby
from pathlib import Path
import re
from runpy import run_path

ROOT = Path(__file__).parent
DIALOGUE = run_path(str(ROOT / "compiler-rendus-pnj.py"))
N = DIALOGUE["PNJ"]
norm = run_path(str(ROOT / "compiler-actions-avant-sortie.py"))["norm"]
COUNT = re.compile(r"^recuperer ([1-9]\d*) (.+)$")
LOCAL = re.compile(r"\bclique[rz]\s+sur\s+(?:les\s+)?([1-9]\d*)\s+objets?\b")
SPEAK = re.compile(r"^parle[rz]? a ([^:]+?)(?:\s*:|$)")
PREFIX = "Au même endroit ·"


def pos(line):
    return {tuple(int(v) for v in m) for m in N["COORD"].findall(line)}


def action_position(lines,i):
    if coords:=pos(lines[i]):
        return coords
    j=i-1
    while j>=0 and lines[j].startswith(PREFIX):
        j-=1
    return pos(lines[j]) if j>=0 else set()


def collect_anchor(card,xy,goals):
    # A generic click is safe here only with an exact location, unique source
    # instruction and matching number of individually identified journal objects.
    lines=card["actions_locales"]
    n=len(goals)
    found=[]
    for i,line in enumerate(lines):
        if line.startswith(PREFIX):
            continue
        coords=action_position(lines,i)
        match=LOCAL.fullmatch(norm(line).strip(" .:"))
        if coords=={xy} and match and int(match[1])==n:
            found.append(i)
    return found[0] if len(found)==1 else None


def talk_anchor(card,xy,name,actor_names):
    # An actor at this native stop must have a globally unambiguous shortened name.
    hits=[]
    lines=card["actions_locales"]
    for i,line in enumerate(lines):
        if line.startswith(PREFIX):
            continue
        m=SPEAK.match(norm(line))
        if not m:
            continue
        short=m[1].strip()
        names=[s for s in actor_names if s==short or s.startswith(short+" ")]
        if len(short.split())<2 or names!=[norm(name)]:
            continue
        coords=action_position(lines,i)
        if coords=={xy}:
            hits.append(i)
    return hits[0] if len(hits)==1 else None


def _blocked(card):
    return bool(card.get("bloc_actif") or card.get("pause_de_journal")
                or card.get("enchaînement_mécanisme") or card.get("préparation_de_succès")
                or card.get("conditions_a_verifier"))


def worksets(native,compiled,cards):
    by_map=defaultdict(list)
    objectives=compiled["objectifs_expliqués"]
    forbidden=set()
    for d in native["dungeons"].values():
        forbidden.update(d.get("mapIds",()))
        forbidden.update(d.get(k) for k in ("entranceMapId","exitMapId"))
    for q,card in cards.items():
        rec=compiled["quêtes"].get(q,{})
        row=native["quests"].get(q,{})
        if (not rec.get("journal_relié") or row.get("isEvent") or row.get("repeatType") or _blocked(card)
                or DIALOGUE["launch"](row.get("startCriterion")) is None):
            continue
        goals=rec.get("objectifs",())
        # Only a plain "recover N <named thing>" matching exactly one native
        # hand-in of that item later in the same journal qualifies.
        hand_ins=defaultdict(list)
        for i,oid in enumerate(goals):
            d=objectives.get(oid,{})
            e=d.get("entités",{})
            item=e.get("objet")
            if d.get("genre")=="item" and e.get("usage_objet")=="donner" and item in native["items"]:
                key=norm(native["items"][item].get("nom","")),e.get("quantite")
                hand_ins[key].append((i,item,oid))

        def candidate(i,oid):
            x=native["questobjectives"].get(oid,{})
            r=objectives.get(oid,{})
            k=COUNT.fullmatch(norm(r.get("titre","")))
            mid=r.get("carte")
            params=x.get("parameters",{})
            label=params.get("parameter0")
            step=native["queststeps"].get(x.get("stepId"),{})
            if (not k or r.get("genre")!="interaction" or x.get("typeId")!=0 or mid not in native["mapsinformation"]
                    or mid in forbidden or x.get("mapId")!=mid or params.get("dungeonOnly")!=0
                    or params.get("numParams")!=1 or type(label) is not int or label<=0
                    or label!=r.get("entités",{}).get("libelle_natif")
                    or step.get("questId")!=q or step.get("objectiveIds",[]).count(oid)!=1):
                return None
            expected=(k[2],int(k[1]))
            matches=[(item,give) for at,item,give in hand_ins[expected] if at>i]
            if len(matches)!=1:
                return None
            item,give=matches[0]
            raw_give=native["questobjectives"].get(give,{})
            p=raw_give.get("parameters",{})
            gstep=native["queststeps"].get(raw_give.get("stepId"),{})
            if (raw_give.get("typeId")!=3 or p.get("parameter1")!=item
                    or p.get("parameter2")!=expected[1] or gstep.get("questId")!=q
                    or gstep.get("objectiveIds",[]).count(give)!=1):
                return None
            return dict(objectif=oid,objet=item,nom=native["items"][item]["nom"],
                        quantité=expected[1],carte=mid,étape=x.get("stepId"),ordre=i)

        def key(e):
            return (e["carte"],e["étape"]) if e else None
        for k,it in groupby((candidate(i,x) for i,x in enumerate(goals)),key):
            bits=list(it)
            if not k or not 1<=len(bits)<=5 or len({b["objet"] for b in bits})!=len(bits):
                continue
            mid=k[0]
            m=native["mapsinformation"][mid]
            xy=tuple(m.get(v) for v in ("posX","posY"))
            if not all(type(v) is int and abs(v)<=1000 for v in xy):
                continue
            if (anchor:=collect_anchor(card,xy,bits)) is None:
                continue
            earlier=goals[:bits[0]["ordre"]]
            by_map[mid].append(dict(quête=q,position=list(xy),objectifs=bits,ligne=anchor,
                                    objectif_précédent_au_journal=earlier[-1] if earlier else None))
    return dict(by_map)


def verify_here(fact,state):
    """Do not presume quest progress, access to a cell, or joint completion."""
    if not isinstance(state,dict) or state.get("accès_confirmé") is not True:
        return False
    if type(state.get("carte")) is not int or state["carte"]!=fact["carte"]:
        return False
    active=state.get("objectifs_actifs")
    visible=state.get("actions_accessibles_dans_cette_salle")
    if not isinstance(active,dict) or not isinstance(visible,(tuple,list,set,frozenset)):
        return False
    allowed={v for v in visible if type(v) is int}
    def current(q):
        ids=active.get(q)
        if type(ids) is int:
            return {ids}
        return {v for v in ids if type(v) is int} if isinstance(ids,(tuple,list,set,frozenset)) else set()
    talk,basket=fact["dialogue"],fact["collectes"]
    return (talk["objectif"] in current(talk["quête"])&allowed
            and {o["objectif"] for o in basket["objectifs"]} <= current(basket["quête"])&allowed)


def project(plan,native,compiled,npc_index,*,width=12):
    rows=deepcopy(plan["etapes"])
    cards={c["quete"]:c for c in rows}
    rank={q:i for i,q in enumerate(cards)}
    if len(cards)!=len(rows):
        raise ValueError("ID de quête en double")
    by_map=worksets(native,compiled,cards)
    names=[norm(n["nom"]) for n in native["npcs"].values() if n.get("nom")]
    talks=defaultdict(list)
    for (mid,pnj),entries in npc_index["passages"].items():
        if mid in by_map and pnj in native["npcs"]:
            talks[mid].extend((pnj,e) for e in entries)
    candidates=[]
    reasons=Counter()
    deps={}
    for mid,baskets in by_map.items():
        for b in baskets:
            z=b["quête"]
            xy=tuple(b["position"])
            for pnj,t in talks[mid]:
                q,o=t["quête"],t["objectif"]
                if q==z or q not in rank or not (1<=abs(rank[q]-rank[z])<=width) or _blocked(cards[q]):
                    continue
                raw=native["questobjectives"].get(o,{})
                p=raw.get("parameters",{})
                if (raw.get("typeId")!=1 or raw.get("mapId")!=mid or p.get("parameter0")!=pnj
                        or p.get("numParams")!=1 or p.get("dungeonOnly")!=0):
                    continue
                qrec=native["quests"].get(q,{})
                rule=DIALOGUE["launch"](qrec.get("startCriterion"))
                if not rule or qrec.get("isEvent") or qrec.get("repeatType"):
                    continue
                for a in (q,z):
                    if a not in deps:
                        deps[a]=DIALOGUE["_deps"](cards,native,a)
                start=min(rank[q],rank[z])
                mandatory=set()
                for a in (q,z):
                    mandatory.update(DIALOGUE["launch"](native["quests"][a].get("startCriterion"))[0])
                    mandatory.update(cards[a].get("prerequis",()))
                    mandatory.update(cards[a].get("ordre_avant",()))
                # An optional class branch absent from both routes is not a
                # missing mandatory launch constraint for an already active goal.
                planned_ancestors=(deps[q]|deps[z]) & rank.keys()
                if {q,z}&(deps[q]|deps[z]) or any(rank.get(d,len(rows))>=start for d in mandatory|planned_ancestors):
                    reasons["préalable_tardif_ou_objectifs_en_série"]+=1
                    continue
                name=native["npcs"][pnj]["nom"]
                a=talk_anchor(cards[q],xy,name,names)
                if a is None:
                    reasons["dialogue_local_ambigu"]+=1
                    continue
                host,at=(q,a) if rank[q]<rank[z] else (z,b["ligne"])
                candidates.append((abs(rank[q]-rank[z]),host,at,mid,b,dict(quête=q,objectif=o,pnj=pnj,nom=name)))

    notes,used,edits=[],set(),defaultdict(list)
    for _,host,at,mid,b,t in sorted(candidates,key=lambda v:v[:4]):
        ids={t["objectif"],*(o["objectif"] for o in b["objectifs"])}
        if used&ids:
            continue
        z,q=b["quête"],t["quête"]
        x,y=b["position"]
        items=", ".join(f"{o['quantité']} × {o['nom']}" for o in b["objectifs"])
        msg=(f"{PREFIX} [{x}, {y}] : si les deux quêtes sont actives et que le journal te propose ces actions ici, "
             f"parle à {t['nom']} pour « {cards[q]['nom']} » et récupère {items} pour « {cards[z]['nom']} ». "
             "Ce sont des actions distinctes. Sinon, garde le parcours prévu.")
        c=cards[host]
        if msg not in c["actions_locales"]:
            if len(msg)>1000 or len(c["actions_locales"])+len(edits[host])>=850:
                reasons["limite_lecteur"]+=1
                continue
            # At the verified map heading and not after a possible map change.
            edits[host].append((at,msg))
        used.update(ids)
        notes.append(dict(fiche=host,carte=mid,dialogue=t,collectes=b,
                          ordre_des_actions_originales_conservé=True,accès_en_jeu_non_vérifié=True,
                          économie_de_trajet_non_mesurée=True,indication=msg))
    for q,arr in edits.items():
        card=cards[q]
        for i,line in sorted(arr,reverse=True):
            card["actions_locales"].insert(i,line)
            for s in card.get("succes_donjons",()):
                if s["avant"]>=i:
                    s["avant"]+=1
    return rows,dict(rappels_posés=notes,limites=dict(reasons),itinéraire_modifié=False)

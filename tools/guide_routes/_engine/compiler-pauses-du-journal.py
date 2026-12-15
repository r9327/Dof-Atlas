"""Preserve an active parent's verified take, pause, and resume sequence."""
from copy import deepcopy


def compile(native, compiled, conditions, baseline, evidence, api):
    qset=native["quests"]
    for proof in evidence:
        host=api["named"](qset,proof["quête"])
        children=[api["named"](qset,name) for name in proof["branches"]]
        after=api["named"](qset,proof["reprise_de_suite"])
        if (not host or not after or not all(children) or len(set(children))!=len(children)
                or len(children)<2 or {host,after}&set(children)):
            continue
        if any(qset[q].get("isEvent") or not compiled["quêtes"][q]["journal_relié"]
               or (qset[q].get("startCriterion") or "")!=(baseline.get(q,{}).get("startCriterion") or "")
               for q in (host,after,*children)):
            continue
        if (qset[after].get("startCriterion") or "")!=f"Qf={host}":
            continue
        ids=compiled["quêtes"][host]["objectifs"]
        actions=compiled["objectifs_expliqués"]
        ending=[o for o in ids if actions.get(o,{}).get("titre")==proof["objectif_reprise"]]
        if len(ending)!=1 or not (end:=actions[ending[0]].get("carte")):
            continue
        points={}
        for q in children:
            f=conditions["quêtes"][q]
            facts=f["conditions_expliquées"]
            qas=[a for a in facts if a["type"]=="quête_active" and a["quête"]==host]
            qos=[a for a in facts if a["type"]=="phase_active" and a["quête"]==host and a["comparaison"]=="="]
            starts=qset[q].get("startPosition") or []
            if (len(facts)!=2 or len(qas)!=1 or len(qos)!=1 or len(starts)!=1
                    or f["conditions_non_interprétées"] or f["alternatives_non_tranchées"]
                    or (o:=qos[0]["objectif"]) not in ids[:ids.index(ending[0])]
                    or starts[0]["mapId"]!=end
                    or actions[o].get("carte") not in (None,end)
                    or not (p:=api["local_point"](native,end,starts[0]["npcId"]))):
                break
            points[q]=dict(**p,objectif=o,critères=[a["critère"] for a in facts])
        else:
            if len({p["objectif"] for p in points.values()})!=len(children):
                continue
            yield dict(parent=host,reprise_de_suite=after,fils=points,objectif_de_reprise=ending[0],
                       pause_source=proof["pause_source"],reprise_source=proof["reprise_source"],
                       source=proof["sources"],position=next(iter(points.values()))["position"])


def apply(plan, blocks, insert_line):
    """Only moves the documented children; the actual task phase stays active."""
    result=list(plan["etapes"])
    reports,rejected=[],[]
    for b in blocks:
        parent,tail=b["parent"],b["reprise_de_suite"]
        if not any(r["quete"]==parent for r in result):
            continue
        lookup={r["quete"]:r for r in result}
        kids=set(b["fils"])
        if not kids|{tail}<=lookup.keys():
            rejected.append(dict(parent=parent,raison="cartes avant/après manquantes"))
            continue
        body=[r for r in result if r["quete"] not in kids]
        a=next(i for i,r in enumerate(body) if r["quete"]==parent)
        earlier={r["quete"] for r in body[:a]}
        given=lookup[parent]
        needed=lambda r:set(r.get("ordre_avant",()))|set(r.get("prerequis",()))
        if (tail in earlier or not needed(given)<=earlier
                or any(not needed(lookup[k])<=earlier for k in kids)
                or any(needed(r)&kids for r in body[:a])):
            rejected.append(dict(parent=parent,raison="ordre dépendant incompatible"))
            continue
        host=deepcopy(given)
        actions=host["actions_locales"]
        open_at=[i for i,line in enumerate(actions) if b["pause_source"].casefold() in line.casefold()]
        close_at=[i for i,line in enumerate(actions) if b["reprise_source"].casefold() in line.casefold()]
        if len(open_at)!=1 or len(close_at)!=1 or open_at[0]>=close_at[0]:
            rejected.append(dict(parent=parent,raison="passage d'ouverture ou reprise non unique"))
            continue
        children=[deepcopy(r) for r in result if r["quete"] in kids]
        pos=b["position"]
        title=host["nom"]
        npc=", ".join(dict.fromkeys(b["fils"][r["quete"]]["nom_pnj"] for r in children))
        resume=f"Reprise · Après les {len(kids)} quêtes, retourne au métier à tisser {pos} puis termine « {title} »."
        insert_line(host,close_at[0],resume)
        insert_line(host,open_at[0]+1,f"Pause · À {pos}, prends les {len(kids)} quêtes auprès de {npc} "
                    f"quand elles sont proposées. Garde « {title} » active.")
        insert_line(host,0,"Cette fiche se joue en deux temps. Suis la préparation jusqu’à Pause, fais les fiches suivantes, puis reviens au repère Reprise.")
        host["pause_de_journal"]=parent
        for r in children:
            r["pause_de_journal"]=parent
            lines=r["actions_locales"]
            lines[:]=[line for line in lines if not line.startswith(f"Avant la quête ci-dessous, garde « {title} » active.")]
            lines.insert(0,f"À prendre à la pause de « {title} » {pos}, pas après son rendu.")
        children[-1]["actions_locales"].append(resume)
        result=body[:a]+[host,*children]+body[a+1:]
        reports.append(dict(parent=parent,branches=[r["quete"] for r in children],suite=tail,
                            objectif_de_reprise=b["objectif_de_reprise"],position=pos))
    return result,dict(blocs=reports,différés=rejected)


def check(plan):
    ids=[r["quete"] for r in plan["etapes"]]
    rank={q:i for i,q in enumerate(ids)}
    for b in plan.get("pauses_de_journal",()):
        span=[b["parent"],*b["branches"]]
        n=rank[span[0]]
        if ids[n:n+len(span)]!=span or rank[b["suite"]]<n+len(span):
            raise ValueError(f"Pause/reprise non contiguë : {b['parent']}")

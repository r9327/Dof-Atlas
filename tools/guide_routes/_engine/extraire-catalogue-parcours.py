"""Index the permanent journal independently of either edited itinerary."""
from collections import Counter

FALLBACK = "Objectifs issus du journal du jeu, sans itinéraire éditorial vérifié."


def index_catalogue(data, fr, objective_info, extract_endpoints, excluded,
                    *, baseline=None, array=None, permanent_override=frozenset(), explain=None):
    index = {}
    events = []
    for q, quest in sorted(data["quests"].items()):
        if excluded(q) or (quest.get("isEvent") and q not in permanent_override):
            events.append(q)
            continue
        take, finish = extract_endpoints(data, q)
        entry = dict(prise=take,rendu_dialogue=finish,objectifs=0,localisés=0,
                     étapes=[],données_manquantes=[],journal_recoupé=False,journal_client_seul=False,étapes_expliquées=[])
        index[q] = entry
        seen = set()
        current_trace = []
        for sid in quest.get("stepIds") or ():
            step = data["queststeps"].get(sid, {})
            if step.get("questId") != q or not step.get("objectiveIds"):
                entry["données_manquantes"].append(("étape non recoupée",sid))
                continue
            stage = []
            readable = []
            current_trace.append((sid,tuple(step["objectiveIds"])))
            for oid in step["objectiveIds"]:
                entry["objectifs"] += 1
                obj = data["questobjectives"].get(oid,{})
                if oid in seen or obj.get("id") != oid or obj.get("stepId") != sid:
                    entry["données_manquantes"].append(("objectif non recoupé",oid))
                    continue
                seen.add(oid)
                mid=obj.get("mapId")
                if explain:
                    try:
                        _,label,_=explain(data,fr,obj,extended=True)
                    except (KeyError,ValueError):
                        pass
                    else:
                        m=data["mapsinformation"].get(mid,{}) if type(mid) is int and mid>0 else {}
                        x,y=m.get("posX"),m.get("posY")
                        position=(x,y) if all(type(z) is int and abs(z)<=1000 for z in (x,y)) else None
                        if isinstance(label,str) and label.strip() and len(label)<=960:
                            readable.append(dict(id=oid,titre=label,carte=mid if position else None,position=position))
                if type(mid) is not int or mid<=0 or mid not in data["mapsinformation"]:
                    entry["données_manquantes"].append(("carte non prouvée",oid))
                    continue
                try:
                    kind, name, _, location = objective_info(data, fr, obj, None)
                except (KeyError,ValueError):
                    entry["données_manquantes"].append(("action pas encore interprétée",oid))
                    continue
                entry["localisés"] += 1
                stage.append(dict(id=oid,genre=kind,titre=name,**location))
            entry["étapes"].append(dict(id=sid,actions=stage))
            entry["étapes_expliquées"].append(dict(id=sid,actions=readable))
        if baseline is not None and array is not None and q in baseline["quests"]:
            old_steps=baseline["quest_steps"]
            old_trace=[]
            for sid in array(baseline["quests"][q],"stepIds"):
                old_step=old_steps.get(sid,{})
                if old_step.get("questId")!=q:
                    break
                old_trace.append((sid, tuple(array(old_step,"objectiveIds"))))
            else:
                entry["journal_recoupé"]=bool(old_trace and old_trace==current_trace)
        # Quests new in this pinned PC version intentionally have no older
        # counterpart. Their complete native journal can be used without
        # claiming a cross-version match or supplying unknown coordinates.
        if baseline is not None and q not in baseline["quests"]:
            entry["journal_client_seul"]=bool(current_trace)
        if not entry["objectifs"]:
            entry["données_manquantes"].append(("journal vide",q))
    return index, events


def renderable(entry):
    return bool(entry and entry["prise"] and entry["objectifs"]
                and entry["localisés"]==entry["objectifs"]
                and not entry["données_manquantes"])


def actionable_journal(entry):
    """Detailed local journal, not a fully mapped itinerary."""
    if not entry or not entry["prise"] or not (entry["journal_recoupé"] or entry.get("journal_client_seul")) or not entry["objectifs"]:
        return False
    stages=entry.get("étapes_expliquées",[])
    return bool(stages and all(s["actions"] for s in stages)
                and sum(len(s["actions"]) for s in stages)==entry["objectifs"]
                and not any(reason not in ("carte non prouvée","action pas encore interprétée")
                            for reason,_ in entry["données_manquantes"]))


def localized_journal(entry):
    if not actionable_journal(entry):
        return []
    out=[FALLBACK]
    previous=None
    stages=entry["étapes_expliquées"]
    for i,stage in enumerate(stages,1):
        if len(stages)>1:
            out.append(f"Journal · Étape {i}")
        for action in stage["actions"]:
            line=action["titre"]
            if not action["position"]:
                line += " (position non fournie par le jeu)"
            elif action["carte"]!=previous:
                x,y=action["position"]
                line=f"[{x}, {y}] · {line}"
            previous=action["carte"]
            out.append(line)
    return out if len(out)<=850 and all(len(line)<=1000 for line in out) else []


def render_native_mapped(plan, index):
    """Offer exact journal steps; never override imported walkthroughs."""
    changes = {}
    for card in plan["etapes"]:
        q=card["quete"]
        lines=card["actions_locales"]
        if lines.count(FALLBACK)!=1 or not renderable(entry:=index.get(q)) or not entry["journal_recoupé"]:
            continue
        offset=lines.index(FALLBACK)
        tail=lines[offset+1:]
        # If the legacy fallback has annotations or missing objectives, leave
        # the previous guidance intact instead of silently discarding it.
        if len(tail)!=entry["objectifs"]:
            continue
        steps=[]
        previous=None
        for number, stage in enumerate(entry["étapes"],1):
            if len(entry["étapes"])>1:
                steps.append(f"Journal · Étape {number}")
            for action in stage["actions"]:
                text=action["titre"]
                if action["carte"]!=previous:
                    x,y=action["position"]
                    text=f"[{x}, {y}] · {text}"
                steps.append(text)
                previous=action["carte"]
        if not steps or max(map(len,steps))>1000 or len(steps)+offset+1>850:
            continue
        card["actions_locales"]=[*lines[:offset+1],*steps]
        changes[q]=dict(actions_cartographiées=entry["objectifs"],étapes=len(entry["étapes"]))
    return changes


def coverage(index, events, plans, known_goals):
    """Separate catalogue scope, route coverage and automatic rendering."""
    planned={name:{r["quete"] for r in p["etapes"]} for name,p in plans.items()}
    enabled=set(index)
    expected_events=set(events)
    report=dict(total_client=len(index)+len(events),permanentes=len(index),événements_ou_exclusions=len(events),
        quêtes_natives_totalement_cartographiées=sum(renderable(record) for record in index.values()),
        entrées_par_état={str(q):dict(objectifs=record["objectifs"],actions_cartographiées=record["localisés"],
            prise_déterminée=bool(record["prise"]),rendu_dialogue=bool(record["rendu_dialogue"]),
            journal_recoupé=record["journal_recoupé"],
            journal_client_seul=record["journal_client_seul"],
            journal_complet_avec_positions_indiquées_si_connues=actionable_journal(record),
            blocages=dict(Counter(reason for reason,_ in record["données_manquantes"])),
            profils=[k for k,ids in planned.items() if q in ids]) for q,record in index.items()},profils={})
    for name,p in plans.items():
        ids=planned[name]
        targets=set(known_goals.get(name,()))
        report["profils"][name]=dict(
            quêtes_du_catalogue_permanent_dans_le_profil=len(ids&enabled),
            quêtes_en_dehors_du_catalogue_permanent=sorted(ids-enabled),
            saisonniers_ou_exclusions_dans_le_profil=sorted(ids&expected_events),
            objectifs_ciblés_absents=sorted(targets-ids),objectifs_ciblés=len(targets),
            itinéraires_complets_prouvés=False,
        )
    return report

"""Use the client checklist as coverage evidence, not as instructions to force a route."""
from collections import Counter
import re

DOMAINS={1:("achievements","succès"),2:("achievementobjectives","objectif_de_succès"),
         3:("quests","quête"),4:("dofusprogressions","autre_progression")}


def compile_reference(native, reference, fr):
    rows={}
    coverage=Counter()
    for i,r in sorted(reference.items()):
        title=fr.get(str(r.get("nameId")))
        if not title or r.get("isEvent") not in (0,1):
            raise ValueError(f"Fiche officielle non identifiée : {i}")
        d=dict(nom=title,événement=bool(r["isEvent"]),niveaux_indicatifs=[r.get("minLevel"),r.get("maxLevel")],
               primordial=bool(r.get("isPrimordial")))
        for key,french in (("prerequisites","préalables"),("steps","étapes")):
            trail=r.get(key,[])
            if sorted(x.get("order") for x in trail)!=list(range(len(trail))):
                raise ValueError(f"Ordre de checklist ambigu : {i}/{key}")
            seq=[]
            for point in sorted(trail,key=lambda t:t["order"]):
                tp,value=point.get("type"),point.get("value")
                if tp not in DOMAINS or type(value) is not int or value<=0:
                    raise ValueError(f"Référence officielle non typée : {i}/{key}")
                table,kind=DOMAINS[tp]
                origin=reference if tp==4 else native[table]
                node=origin.get(value)
                if node is None or tp==4 and value==i:
                    seq.append(dict(type=kind,id=value,introuvable=True))
                    coverage["références_manquantes"]+=1
                    continue
                # Resolve against the named domain even if another table
                # happens to have exactly the same numeric identifier.
                name=node.get("nom") or fr.get(str(node.get("nameId")))
                seq.append(dict(type=kind,id=value,nom=name,
                                détail_masqué=bool(point.get("hideObjectives")),
                                **({"succès_parent":node.get("achievementId")} if tp==2 else {})))
                coverage[kind]+=1
            d[french]=seq
        rows[i]=d
    return dict(progressions=rows,stats=dict(total=len(rows),permanentes=sum(not r["événement"] for r in rows.values()),
                                           liens=dict(sorted(coverage.items()))))


def objective_quests(objectives, quests, successes, required):
    """Some checklist sub-objectives point to a pure quest/achievement completion."""
    result={}
    for oid,o in objectives.items():
        atoms,choices=required(o.get("criterion") or "")
        if choices or len(atoms)!=1:
            continue
        token=next(iter(atoms))
        if (m:=re.fullmatch(r"Qf=([1-9]\d*)",token)) and int(m[1]) in quests:
            result[oid]=[int(m[1])]
        elif (m:=re.fullmatch(r"OA=([1-9]\d*)",token)) and int(m[1]) in successes:
            result[oid]=sorted(successes[int(m[1])])
    return result


def compare(reference, pure_achievements, profiles, *, objective_refs=None):
    """Report confirmed overlap; never expand a special/event or optional profile scope."""
    progressive={}
    for i,f in reference["progressions"].items():
        if f["événement"]:
            continue
        direct=set()
        achievements=set()
        subobjectives=set()
        pending={}
        for p in [*f["préalables"],*f["étapes"]]:
            if p.get("introuvable"):
                pending.setdefault("référence_introuvable",[]).append(p["id"])
            elif p["type"]=="quête":
                direct.add(p["id"])
            elif p["type"]=="succès" and p["id"] in pure_achievements:
                achievements.update(pure_achievements[p["id"]])
            elif p["type"]=="objectif_de_succès" and p["id"] in (objective_refs or {}):
                subobjectives.update(objective_refs[p["id"]])
            else:
                pending.setdefault(p["type"],[]).append(p["id"])
        progressive[i]=dict(référence=f["nom"],directes=sorted(direct),via_succès=sorted(achievements),
                            via_objectif=sorted(subobjectives),autres_conditions=pending)
    result={}
    for mode,cards in profiles.items():
        seen={r["quete"] for r in cards}
        result[mode]={i:dict(**f,confirmées=sorted((set(f["directes"])|set(f["via_succès"])|set(f["via_objectif"]))&seen),
            absentes_à_instruire=sorted((set(f["directes"])|set(f["via_succès"])|set(f["via_objectif"]))-seen))
            for i,f in progressive.items()}
    return result


def explain_gaps(comparison, catalog, conditions, journal, launch_windows):
    """Classify missing references without declaring a quest admitted or out of scope."""
    quests=catalog["quests"]
    outputs={}
    for mode,c in comparison.items():
        gaps={}
        for p in c.values():
            for q in p["absentes_à_instruire"]:
                row=quests[q]
                entry=journal["quêtes"][q]
                facts=conditions["quêtes"][q]
                take=row.get("startPosition") or []
                statuses=[]
                if len(take)!=1:
                    statuses.append("départ absent ou variable")
                if not entry["journal_relié"] or entry["objectifs_expliqués"]!=len(entry["objectifs"]):
                    statuses.append("journal incomplet")
                if any(a["type"] in ("quête_active","phase_active") for a in facts["conditions_expliquées"]):
                    statuses.append("prise à faire avant la fin d’une autre quête")
                if any(a["type"] in ("objet_en_inventaire","quantité_en_inventaire") for a in facts["conditions_expliquées"]):
                    statuses.append("objet préalable à vérifier")
                if facts["conditions_non_interprétées"] or facts["alternatives_non_tranchées"]:
                    statuses.append("condition de lancement non entièrement choisie")
                if not statuses:
                    statuses.append("candidat de couverture à vérifier")
                g=gaps.setdefault(q,dict(nom=row.get("nom"),raison=statuses,objectifs=[],
                                        fenêtres_connues=len(launch_windows["fenêtres"].get(q,[])),
                                        ajout_automatique=False))
                g["objectifs"].append(p["référence"])
        outputs[mode]=dict(quêtes=gaps,raisons=dict(Counter(x for g in gaps.values() for x in g["raison"])))
    return outputs

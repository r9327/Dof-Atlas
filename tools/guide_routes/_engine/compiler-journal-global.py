"""Apply the same native objective grammar to the entire pinned client."""
from collections import Counter


def compile_all(native,fr,explain):
    found={}
    errors={}
    for oid,o in sorted(native["questobjectives"].items()):
        mid=o.get("mapId")
        where=native["mapsinformation"].get(mid,{}) if type(mid) is int and mid>0 else {}
        x,y=where.get("posX"),where.get("posY")
        position=[x,y] if all(type(z) is int and abs(z)<=1000 for z in (x,y)) else None
        try:
            kind,label,detail=explain(native,fr,o,extended=True)
        except (ValueError,KeyError):
            errors[oid]=dict(type=o.get("typeId"),raison="paramètres ou libellé non interprétés",
                             carte=mid if position else None)
            continue
        if not isinstance(label,str) or not label.strip() or "#" in label or len(label)>960:
            errors[oid]=dict(type=o.get("typeId"),raison="libellé incomplet ou ambigu",
                             carte=mid if position else None)
            continue
        found[oid]=dict(type=o["typeId"],genre=kind,titre=label,carte=mid if position else None,
                        position=position,entités=detail)
    quests={}
    for q,r in sorted(native["quests"].items()):
        seen=set()
        records=[]
        incomplete=False
        for sid in r.get("stepIds",[]):
            s=native["queststeps"].get(sid,{})
            if s.get("questId")!=q or not s.get("objectiveIds"):
                incomplete=True
                continue
            for oid in s["objectiveIds"]:
                o=native["questobjectives"].get(oid,{})
                if oid in seen or o.get("stepId")!=sid:
                    incomplete=True
                    continue
                seen.add(oid)
                records.append(oid)
        quests[q]=dict(objectifs=records,journal_relié=bool(records) and not incomplete,
                        objectifs_expliqués=sum(o in found for o in records),
                        objectifs_cartographiés=sum(bool(found.get(o,{}).get("position")) for o in records),
                        événement=bool(r.get("isEvent")))
    counts=Counter(row.get("typeId") for row in native["questobjectives"].values())
    types=Counter(row["type"] for row in found.values())
    stats=dict(quêtes=len(quests),objectifs=len(native["questobjectives"]),expliqués=len(found),
        positions_connues=sum(bool(r["position"]) for r in found.values()),
        quêtes_avec_journal_entièrement_expliqué=sum(
            r["journal_relié"] and len(r["objectifs"])==r["objectifs_expliqués"] for r in quests.values()),
        quêtes_avec_journal_entièrement_cartographié=sum(
            r["journal_relié"] and len(r["objectifs"])==r["objectifs_cartographiés"] for r in quests.values()),
        par_type={k:dict(total=v,expliqués=types[k]) for k,v in sorted(counts.items())})
    return dict(stats=stats,objectifs_expliqués=found,non_interprétés=errors,quêtes=quests)

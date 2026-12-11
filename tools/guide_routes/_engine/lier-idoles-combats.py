"""Cross-check exact object, alteration and valid use map, not player inventory."""
from hashlib import sha1
import re

ROOM=re.compile(r"Pm=([1-9]\d*)")
ALT=re.compile(r"HA!([1-9]\d*)")


def effect_refs(entries):
    references={}
    for entry in entries:
        d=entry.get("data") or {}
        rid=d.get("diceNum")
        if (d.get("actionId")==2892 and d.get("baseEffectId")==493
                and type(rid) is int and rid>0 and type(entry.get("rid")) is int):
            references[entry["rid"]]=rid
    return references


def client_item_refs(path,expected):
    import UnityPy
    raw=path.read_bytes()
    if sha1(raw).hexdigest()!=expected:
        raise ValueError("Bundle d’objets hors verrou")
    return effect_refs(next(o.read_typetree()["references"]["RefIds"]
                            for o in UnityPy.load(raw).objects if o.type.name=="MonoBehaviour"))


def bind(native,previous,current_refs,previous_refs,compiled,fr,array,normalized):
    modes={}
    for fact in compiled["objectifs_expliqués"].values():
        detail=fact["entités"]
        if detail.get("altération"):
            modes.setdefault(detail["altération"],set()).add(detail["idole"])
    by_effect={}
    for i,r in native["items"].items():
        old=previous.get(i,{})
        text=r.get("criterions") or ""
        if "HA!" not in text or text!=old.get("criterions") or r.get("nameId")!=old.get("nameId"):
            continue
        def alterations(entry, refs):
            return {refs[x["rid"]] for x in array(entry,"possibleEffects") if x.get("rid") in refs}
        now=alterations(r,current_refs)
        if len(now)!=1 or now!=alterations(old,previous_refs):
            continue
        ident=next(iter(now))
        label=fr.get(str(r["nameId"]))
        if modes.get(ident)!= {label}:
            continue
        try:
            ways=normalized(text)
        except ValueError:
            continue
        rooms=set()
        for way in ways:
            maps=[int(m[1]) for a in way if (m:=ROOM.fullmatch(a))]
            ids=[int(m[1]) for a in way if (m:=ALT.fullmatch(a))]
            if len(way)!=2 or ids!=[ident] or len(maps)!=1 or maps[0] not in native["mapsinformation"]:
                break
            rooms.update(maps)
        else:
            if rooms:
                by_effect.setdefault(ident,[]).append(dict(objet=i,nom=label,cartes=sorted(rooms),
                                                            condition_native=text,
                                                            inventaire_du_personnage_non_vérifié=True))
    return {i:c[0] for i,c in sorted(by_effect.items()) if len(c)==1}

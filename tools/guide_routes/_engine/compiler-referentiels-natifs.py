"""Reconcile calendar, faction titles and server references from exact bundles."""
from datetime import date
from hashlib import sha1
from pathlib import Path
import re
from runpy import run_path

ROOT=Path(__file__).parent
SLOT=re.compile(r"(\*|0[1-9]|[12]\d|3[01])/(\*|0[1-9]|1[0-2])/(\*|[12]\d{3})")


def load(manifest, *, targets=None, folder=None):
    parse=run_path(str(ROOT/"extraire-manifeste-conditions.py"))["manifest_entries"]
    rows=parse(manifest.read_bytes(),targets)
    folder=folder or ROOT/"connaissance-conditions-3.8.2.5"
    import UnityPy
    UnityPy.config.FALLBACK_UNITY_VERSION="6000.3.16f1"
    result={}
    for r in rows:
        kind=r["path"].split("/")[-1].removeprefix("data_assets_").removesuffix("dataroot.asset.bundle")
        raw=(folder/(kind+".bundle")).read_bytes()
        if len(raw)!=r["size"] or sha1(raw).hexdigest()!=r["sha"]:
            raise ValueError(f"Référentiel différent du client : {kind}")
        trace=next(o.read_typetree()["references"]["RefIds"] for o in UnityPy.load(raw).objects
                   if o.type.name=="MonoBehaviour")
        values={}
        field="uid" if kind in {"serverseasons","expeditionseasons"} else "id"
        for x in trace:
            row=x.get("data") or {}
            if field not in row:
                continue
            identity=row[field]
            if type(identity) is not int or identity in values:
                raise ValueError(f"Donnée référentielle ambigüe : {kind}")
            values[identity]=row
        if not values:
            raise ValueError(f"Référentiel vide : {kind}")
        result[kind]=values
    return result


def pattern(raw):
    m=SLOT.fullmatch(raw) if isinstance(raw,str) else None
    if not m:
        return None
    d,month,y=(None if x=="*" else int(x) for x in m.groups())
    if d is not None and month is not None:
        try:
            date(y or 2000,month,d)
        except ValueError:
            return None
    return d,month,y


def on_date(rules, observed):
    """No clock or timezone guessed: caller supplies the actual game date."""
    if type(observed) is not date:
        return None
    slots=[pattern(raw) for raw in rules]
    if not slots or None in slots:
        return None
    for slot in slots:
        if all(a is None or a==b for a,b in zip(slot,(observed.day,observed.month,observed.year))):
            return True
    return False


def calendar_slots(calendar, tables, reference):
    """Require the native offering objective to belong to the same quest."""
    updated={}
    for code,entry in calendar["repères"].items():
        row=reference.get(code,{})
        q=tables["quests"].get(entry["offrande"],{})
        obj=row.get("objectiveId")
        members=set()
        for step in q.get("stepIds",[]):
            s=tables["queststeps"].get(step,{})
            if s.get("questId")==entry["offrande"]:
                members.update(s.get("objectiveIds",()))
        days=row.get("dates") or []
        if not obj or obj not in members or not days or any(pattern(v) is None for v in days):
            continue
        updated[code]=dict(dates_client=days,objectif_offrande=obj,pnj_calendrier=row.get("npcId"))
    calendar["dates_recoupées"]=updated
    calendar["stats"]["dates_civiles_résolues"]=len(updated)
    for f in calendar["conditions_par_quête"].values():
        for r in f.values():
            if match:=updated.get(r["repère"]):
                r.update(match,date_civile_non_résolue=False)
            else:
                r["date_civile_non_résolue"]=True
                for field in ("dates_client","objectif_offrande","pnj_calendrier"):
                    r.pop(field,None)
    return calendar


def order_titles(facts, references, fr):
    out={}
    for code,rank in facts["rangs_ordre"].items():
        r=references["alignmentranks"].get(code,{})
        order=references["alignmentorders"].get(r.get("orderId"),{})
        side=references["alignmentsides"].get(order.get("sideId"),{})
        names=[fr.get(str(rec.get("nameId"))) for rec in (r,order,side)]
        minimum=r.get("minimumAlignment")
        if all(names) and type(minimum) is int and minimum==rank*20:
            title,order_name,side_name=names
            out[code]=dict(titre=title,ordre=order_name,alignement=side_name,
                           alignement_requis=minimum,spécialité_non_résolue=False)
    return out

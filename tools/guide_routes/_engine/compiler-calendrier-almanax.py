"""Index native Almanax day markers without guessing Gregorian dates."""
import re
from collections import defaultdict

DAY=re.compile(r"Ad\s*=\s*([1-9]\d*)")


def collect(tables, before, required):
    quests=tables["quests"]
    group={k for k,r in tables["questcategories"].items() if r.get("nom")=="Almanax"}
    if len(group)!=1:
        return dict(repères={},conditions_par_quête={},stats=dict(repères=0,quêtes_liées=0))
    c=next(iter(group))
    by_day=defaultdict(list)
    candidates={}
    for q,r in quests.items():
        raw=r.get("startCriterion") or ""
        old=before.get(q,{})
        if (r.get("categoryId")!=c or old.get("categoryId")!=c
                or not raw or raw!=old.get("startCriterion")):
            continue
        mandatory,_=required(raw)
        hits=[(token,int(m[1])) for token in mandatory if (m:=DAY.fullmatch(token))]
        if len(hits)!=1:
            continue
        token,day=hits[0]
        candidates[q]=(token,day)
        title=r.get("nom")
        if isinstance(title,str) and title.startswith("Offrande à "):
            by_day[day].append(dict(offrande=q,méryde=title[len("Offrande à "):]))
    markers={i:r[0] for i,r in sorted(by_day.items()) if len(r)==1}
    linked={q:{token:dict(repère=day,méryde=markers[day]["méryde"],
                          offrande_de_référence=markers[day]["offrande"],
                          date_civile_non_résolue=True)}
            for q,(token,day) in candidates.items() if day in markers}
    return dict(repères=markers,conditions_par_quête=linked,
                stats=dict(repères=len(markers),quêtes_liées=len(linked),
                           repères_ambigus=sum(len(r)!=1 for r in by_day.values()),
                           dates_civiles_résolues=0))

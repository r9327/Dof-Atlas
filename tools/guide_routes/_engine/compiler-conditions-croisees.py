"""Reconcile additional native conditions with explicit independent in-game labels."""
from collections import Counter, defaultdict
from hashlib import sha1,sha256
import json
import re
import unicodedata

STABLE="5f9820a52677123f815439ba9c2d274141fb77f25f000e5124090f7a9eb0cc2b"
JOB=re.compile(r"PJ\s*>\s*([1-9]\d*)\s*,\s*(\d+)")
COUNT=re.compile(r"PO\s*>\s*([1-9]\d*)\s*,\s*(\d+)")
ORDER=re.compile(r"Pr\s*=\s*([1-9]\d*)")
SEASON=re.compile(r"Sc\s*=\s*([1-9]\d*)")
RANK_LABEL=re.compile(r"Rang (\d+)")


def snapshot_jobs(stable_manifest, bundle, listing):
    if sha256(stable_manifest.read_bytes()).hexdigest()!=STABLE:
        raise ValueError("Version des métiers non recoupée")
    matches=[r for r in json.loads(listing.read_bytes()) if r["path"].split("/")[-1]=="data_assets_jobsdataroot.asset.bundle"]
    raw=bundle.read_bytes()
    stamp=sha1(raw).hexdigest()
    if len(matches)!=1 or matches[0]["sha"]!=stamp or matches[0].get("size",len(raw))!=len(raw):
        raise ValueError("Bundle de métiers hors verrou")
    import UnityPy
    UnityPy.config.FALLBACK_UNITY_VERSION="6000.3.16f1"
    refs=next(o.read_typetree()["references"]["RefIds"] for o in UnityPy.load(raw).objects
              if o.type.name=="MonoBehaviour")
    return {f["data"]["id"]:f["data"] for f in refs if "id" in f.get("data",{})},stamp


def fold(s):
    return "".join(c for c in unicodedata.normalize("NFKD",s.casefold()) if not unicodedata.combining(c))


def compile_facts(tables, before, previous_fr, jobs, fr, required, branches):
    items=tables["items"]
    ach=tables["achievements"]
    group=tables["achievementcategories"]
    qty=[]
    ranks=defaultdict(list)
    seasons=defaultdict(lambda:defaultdict(set))
    jobs_exacts={}
    for i,r in jobs.items():
        name=fr.get(str(r.get("nameId")))
        old=before["jobs"].get(i,{})
        if name and previous_fr.get(str(old.get("nameId")))==name:
            jobs_exacts[i]=name
    job_witnesses=[]
    for i,row in items.items():
        old=before["items"].get(i,{})
        condition=row.get("criterions") or ""
        usage=fold(row.get("description") or "")
        if (not condition or old.get("criterions")!=condition
                or not re.search(r"\b(?:recolte\w*|collecteur\w*)\b",usage)):
            continue
        try:
            ways=branches(condition)
        except ValueError:
            continue
        simple=[]
        for way in ways:
            if len(way)!=1 or not (m:=JOB.fullmatch(next(iter(way)))) or int(m[1]) not in jobs_exacts:
                break
            simple.append((int(m[1]),int(m[2])))
        else:
            if len(simple)>=2 and len({level for _,level in simple})==1:
                job_witnesses.append(dict(objet=i,nom=row.get("nom"),branches=sorted(simple)))
    for i,o in tables["achievementobjectives"].items():
        old=before["achievement_objectives"].get(i,{})
        raw=o.get("criterion") or ""
        label=o.get("nom") or ""
        goal=ach.get(o.get("achievementId"),{})
        cat=group.get(goal.get("categoryId"),{}).get("nom") or ""
        if not raw:
            continue
        atoms,_=required(raw)
        for token in atoms:
            if m:=COUNT.fullmatch(token):
                item,num=int(m[1]),int(m[2])+1
                name=items.get(item,{}).get("nom") or ""
                if not name:
                    continue
                def wording(s):
                    return " ".join(w.rstrip("s") for w in re.findall(r"[a-z0-9]+",fold(s)))
                text=wording(" ".join((label,goal.get("description") or "")))
                wanted=f"{num} {wording(name)}"
                if re.search(rf"\b{re.escape(wanted)}\b",text):
                    qty.append(dict(succès=goal.get("id"),objectif=i,objet=item,nombre=num,
                                    recoupé_entre_versions=old.get("criterion")==raw))
            if (m:=SEASON.fullmatch(token)) and cat.startswith("Saison "):
                seasons[int(m[1])][cat].add(i)
        if cat=="Alignement" and (m:=RANK_LABEL.fullmatch(label)) and old.get("criterion")==raw:
            if previous_fr.get(str(old.get("nameId")))!=label:
                continue
            try:
                ways=branches(raw)
            except ValueError:
                continue
            members=[]
            for way in ways:
                if len(way)!=1 or not (mark:=ORDER.fullmatch(next(iter(way)))):
                    break
                members.append(int(mark[1]))
            else:
                ranks[int(m[1])].append((i,frozenset(members)))

    order_codes={}
    # Verified by the two faction-success chains and exact smaller subsets.
    if len(ranks)>=3 and sorted(ranks)==list(range(1,len(ranks)+1)):
        prior=None
        items_of_rank={}
        for rank,proofs in sorted(ranks.items()):
            sets={s for _,s in proofs}
            if len(proofs)<2 or len(sets)!=1:
                break
            members=next(iter(sets))
            if not members or (prior is not None and not members<prior):
                break
            items_of_rank[rank]=members
            prior=members
        else:
            for rank,members in items_of_rank.items():
                for code in sorted(members):
                    order_codes[code]=rank

    return dict(
        métiers=jobs_exacts if len(job_witnesses)>=2 else {}, témoins_métiers=job_witnesses,
        seuils_quantité_recoupés=qty,
        quantité_disponible=len({r["objet"] for r in qty})>=2 and sum(r["recoupé_entre_versions"] for r in qty)>=3,
        rangs_ordre=order_codes,
        saisons_attestées={code:dict(nom=next(iter(contexts)),objectifs=sorted(next(iter(contexts.values()))))
                           for code,contexts in seasons.items() if len(contexts)==1})


def decode(token, tables, facts):
    if (m:=JOB.fullmatch(token)) and int(m[1]) in facts["métiers"] and int(m[2])<200:
        return dict(type="niveau_de_métier",métier=int(m[1]),nom=facts["métiers"][int(m[1])],minimum=int(m[2])+1)
    if (m:=COUNT.fullmatch(token)) and facts["quantité_disponible"] and int(m[1]) in tables["items"]:
        return dict(type="quantité_en_inventaire",objet=int(m[1]),minimum=int(m[2])+1)
    if (m:=ORDER.fullmatch(token)) and int(m[1]) in facts["rangs_ordre"]:
        code=int(m[1])
        return {**dict(type="rang_d_ordre",code=code,rang=facts["rangs_ordre"][code],
                       spécialité_non_résolue=True),**facts.get("titres_d_ordre",{}).get(code,{})}
    # Season witness is contextual evidence, not a decoded launch condition.
    return None

"""Audit pinned game quest criteria without treating choices as mandatory."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
from app.core.doduda_rows import rows_by_id, keyed_rows
from app.quest_catalog import native_quest_start_evidence, zone_for_map
from scripts.windows.quest_assets import read_lock

FULL_QUEST = re.compile(r"Qf\s*=\s*(\d+)")
LEVEL = re.compile(r"PL\s*(>=|>)\s*(\d+)")


def atoms(text):
    """Return atoms true on every branch, and residual conditions for review."""
    text=text.strip()
    if not text:
        return set(),set()
    depth=0
    switches={"&":[],"|":[]}
    outer=text.startswith("(")
    for i,c in enumerate(text):
        if c=="(":
            depth+=1
        elif c==")":
            depth-=1
            if depth==0 and i<len(text)-1:
                outer=False
            if depth<0:
                return set(),{text}
        elif depth==0 and c in switches:
            switches[c].append(i)
    if depth:
        return set(),{text}
    if outer and text.endswith(")"):
        return atoms(text[1:-1])
    for op in ("|","&"):
        if positions:=switches[op]:
            terms=[atoms(text[a+1:b]) for a,b in zip([-1,*positions],[*positions,len(text)])]
            if op=="&":
                return set().union(*(t[0] for t in terms)),set().union(*(t[1] for t in terms))
            return set.intersection(*(t[0] for t in terms)),{text}
    if FULL_QUEST.fullmatch(text) or LEVEL.fullmatch(text):
        return {text},set()
    return set(),{text} if text!="BT=1" else set()


def canonical_payload(atlas,name):
    contract=read_lock(atlas)["assets"][name]
    src=atlas/"data/cache/dofus_maps/raw/doduda_cli"/name
    data=src.read_bytes()
    if len(data)!=contract["size"] or hashlib.sha256(data).hexdigest()!=contract["sha256"]:
        raise ValueError("Quest asset outside the lock")
    return json.loads(data)


def canonical(atlas,name="quests.json"):
    doc=canonical_payload(atlas,name)
    q=keyed_rows(doc) or rows_by_id(doc)
    if not q:
        raise ValueError("Quest IDs not decoded")
    return q


def info(row):
    yes, other=atoms(str(row.get("startCriterion") or ""))
    return dict(pre=sorted({int(m[1]) for a in yes if (m:=FULL_QUEST.fullmatch(a))}),
                niveau=max((int(m[2])+(m[1]==">") for a in yes if (m:=LEVEL.fullmatch(a))),default=0),
                evenement=row.get("isEvent") in (1,"1",True), niveau_indicatif=row.get("levelMin"),
                conditions=sorted(other))


def extract_rules(atlas):
    all_q=canonical(atlas)
    maps=canonical(atlas,"maps_information.json")
    subareas=canonical(atlas,"subareas.json")
    areas=canonical(atlas,"areas.json")
    entries=canonical_payload(atlas,"languages/fr.json")["entries"]
    rules={}
    for q,v in all_q.items():
        rule=info(v)
        point=native_quest_start_evidence(v,maps).get("native_start",{})
        if "map_id" in point:
            ident=point["map_id"]
            m=maps[ident]
            rule["depart_canon"] = dict(**point, monde=m.get("worldMap"),
                                          zone=zone_for_map(ident,maps,subareas,areas,entries))
        rules[q]=rule
    return rules


def main():
    cli=argparse.ArgumentParser()
    cli.add_argument("--atlas",required=True,type=Path)
    cli.add_argument("--rush",required=True,type=Path)
    cli.add_argument("--sortie",required=True,type=Path)
    a=cli.parse_args()
    rules=extract_rules(a.atlas)
    plan=json.loads(a.rush.read_bytes())
    positions={row["quete"]:i for i,row in enumerate(plan["etapes"])}
    counts=Counter()
    for q,i in positions.items():
        rule=rules.get(q)
        if not rule:
            counts["absentes_sources_epinglees"]+=1
            continue
        counts["criteres_alternatifs_ou_non_modelises"]+=bool(rule["conditions"])
        counts["niveau_requis"]+=bool(rule["niveau"])
        counts["evenement"]+=rule["evenement"]
        for p in rule["pre"]:
            if p not in positions:
                counts["prealables_absents"]+=1
            elif positions[p]>=i:
                counts["prealables_inverses"]+=1
    print(json.dumps(counts,ensure_ascii=False))
    a.sortie.write_text(json.dumps(rules,ensure_ascii=False)+"\n",encoding="utf-8")

if __name__=="__main__":
    main()

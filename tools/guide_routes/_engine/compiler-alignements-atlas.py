"""Learn faction and rank markers from the official contiguous quest chains."""
from collections import defaultdict
import re

SIDE=re.compile(r"Ps\s*=\s*([1-9]\d*)")
RANK=re.compile(r"Pa\s*(>=|<=|=|<|>)\s*(\d+)")
DONE=re.compile(r"Qf\s*=\s*([1-9]\d*)|QF\s*>\s*([1-9]\d*)\s*,\s*0")


def collect(tables, before, previous_cats, previous_fr, required):
    quests=tables["quests"]
    groups=defaultdict(list)
    for code,category in tables["questcategories"].items():
        name=category.get("nom") or ""
        old=previous_cats.get(code,{})
        if name.startswith("Alignement ") and previous_fr.get(str(old.get("nameId")))==name:
            groups[code]=[name[len("Alignement "):],defaultdict(dict)]
    for q,r in quests.items():
        key=r.get("categoryId")
        prior=before.get(q,{})
        text=r.get("startCriterion") or ""
        if key not in groups or prior.get("categoryId")!=key or prior.get("startCriterion")!=text:
            continue
        mandatory,ors=required(text)
        sides=[int(m[1]) for a in mandatory if (m:=SIDE.fullmatch(a))]
        ranks=[int(m[2]) for a in mandatory if (m:=RANK.fullmatch(a)) and m[1]=="="]
        parents={int(m[1] or m[2]) for a in mandatory if (m:=DONE.fullmatch(a))}
        if len(sides)!=1 or len(ranks)!=1:
            continue
        groups[key][1][sides[0]].setdefault(ranks[0],[]).append((q,parents,sorted(ors)))
    result={}
    for name,candidates in groups.values():
        proven=[]
        for side,ranked in candidates.items():
            marks=sorted(ranked)
            if marks!=list(range(len(marks))) or len(marks)<12 or len(ranked[0])!=1:
                continue
            # A rank can have alternative quests or an explicit OR. Verify
            # the interpretation through the chain without selecting a variant.
            links=0
            progression=[]
            previous=set()
            for n in marks:
                records=sorted(ranked[n])
                if previous and any(previous & done for _,done,_ in records):
                    links+=1
                progression.append(dict(rang_avant=n,options=[
                    dict(quête=q,quêtes_terminées=sorted(done),alternatives=ors)
                    for q,done,ors in records]))
                previous={q for q,_,_ in records}
            if links>=len(marks)-1-max(1,len(marks)//10):
                proven.append((side,dict(alignement=name,progression=progression,
                                         liens_de_progression_recoupés=links,
                                         rang_avant_dernière_quête=len(progression)-1)))
        if len(proven)==1:
            side,proof=proven[0]
            if side in result:
                raise ValueError("Deux alignements portent le même identifiant")
            result[side]=proof
    return result


def decode(token, known):
    """State constraints only: no faction choice and no automatic quest dependency."""
    if not known:
        return None
    if (m:=SIDE.fullmatch(token)) and int(m[1]) in known:
        return dict(type="alignement",alignement=int(m[1]),nom=known[int(m[1])]["alignement"])
    if (m:=RANK.fullmatch(token)) and int(m[2])<=max(
        p["rang_avant_dernière_quête"]+1 for p in known.values()):
        return dict(type="rang_alignement",comparaison=m[1],rang=int(m[2]))
    return None

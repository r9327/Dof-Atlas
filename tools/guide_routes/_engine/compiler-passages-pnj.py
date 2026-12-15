"""Discover pickups at intermediate NPC stops and check two returns independently."""
from collections import Counter, defaultdict
from copy import deepcopy
from itertools import combinations
import re
import unicodedata

COORD=re.compile(r"\[\s*(-?\d+)\s*,\s*(-?\d+)\s*\]")
ACTION=re.compile(r"\b(?:parl\w*|discut\w*|rends?|rendre|rendez|donne\w*|remet\w*|montr\w*|rapport\w*)\b",re.I)
WALK=re.compile(r"\b(?:allez|vais?|va|retourn\w*|cherche\w*|voir|tour chez)\b",re.I)
HEAD=("Zone :", "Départ déclaré", "À préparer", "Avant ton passage", "Ocre,", "Quête à prendre", "Succès ")


def normal(s):
    return "".join(c for c in unicodedata.normalize("NFKD",s.casefold()) if c.isascii() and c.isalnum())


def witness(native,compiled,baseline,array,parse,excluded):
    """Build a catalog-wide index strictly from both pinned client versions."""
    maps=native["mapsinformation"]; npcs=native["npcs"]
    quests=native["quests"]; objectives=native["questobjectives"]
    baseline_quests=baseline["quests"]
    all_talk=defaultdict(list)
    pickups=defaultdict(list)
    receipts=defaultdict(list)
    withheld=Counter()
    for q,r in sorted(quests.items()):
        if r.get("isEvent") or excluded(q) or not r.get("nom"):
            continue
        old=baseline_quests.get(q,{})
        index=compiled["quêtes"].get(q,{})
        ids=index.get("objectifs",[])
        pattern=[o for step in array(old,"stepIds") for o in array(baseline["quest_steps"].get(step,{}),"objectiveIds")]
        if not (old and index.get("journal_relié") and ids and pattern==ids and len(set(ids))==len(ids)):
            withheld["journal_non_recoupé"]+=1
            continue
        for i,oid in enumerate(ids):
            row=compiled["objectifs_expliqués"].get(oid,{})
            mid,npc=row.get("carte"),row.get("entités",{}).get("pnj")
            if (row.get("genre") not in {"dialogue","item"} or mid not in maps or npc not in npcs
                    or objectives.get(oid)!=baseline["quest_objectives"].get(oid)):
                continue
            p=dict(quête=q,objectif=oid,pos=i)
            (receipts if i==len(ids)-1 else all_talk)[mid,npc].append(p)
        if r.get("repeatType",0):
            continue
        starts=array(r,"startPosition")
        raw=r.get("startCriterion") or ""
        if len(starts)!=1 or starts!=array(old,"startPosition") or raw!=(old.get("startCriterion") or ""):
            withheld["prise_non_recoupée"]+=1
            continue
        mid,npc=starts[0].get("mapId"),starts[0].get("npcId")
        if mid not in maps or npc not in npcs:
            withheld["prise_non_recoupée"]+=1
            continue
        try:
            terms=parse(raw) if raw else [set()]
        except ValueError:
            withheld["prise_non_modélisée"]+=1
            continue
        if len(terms)!=1:
            withheld["prise_non_modélisée"]+=1
            continue
        parents=[]
        floor=1
        for atom in sorted(terms[0]):
            if m:=re.fullmatch(r"Qf=([1-9]\d*)",atom):
                parents.append(int(m[1]))
            elif m:=re.fullmatch(r"PL(>=|>)(\d+)",atom):
                floor=max(floor,int(m[2])+(m[1]==">"))
            elif atom not in ("PZ=1","BT=1"):
                break
        else:
            if floor<=200:
                pickups[mid,npc].append(dict(quête=q,niveau=floor,abonnement="PZ=1" in terms[0],préalables=parents))
                continue
        withheld["prise_non_modélisée"]+=1
    return dict(prises=pickups,passages=all_talk,rendus=receipts,limites=withheld)


def source_line(src,name,coordinates):
    token=normal(name)
    found=[]
    for i,line in enumerate(src["actions_locales"]):
        if line.startswith(HEAD) or token not in normal(line):
            continue
        positions={tuple(map(int,m)) for m in COORD.findall(line)}
        if positions and positions!={coordinates}:
            continue
        score=2 if ACTION.search(line) else 1 if WALK.search(line) else 0
        if score:
            found.append((score,i))
    if not found:
        return None
    peak=max(score for score,_ in found)
    hits=[i for score,i in found if score==peak]
    return hits[0] if len(hits)==1 else None


def analyze(plan,native,index,*,limit=45,render=False,existing=()):
    rows=plan["etapes"]
    rank={r["quete"]:i for i,r in enumerate(rows)}
    cards={r["quete"]:r for r in rows}
    quests=native["quests"]; maps=native["mapsinformation"]
    npcs=native["npcs"]
    explicit={(r.get("source"),r.get("suivante")) for r in existing
              if not r.get("statut_differe") and r.get("statut") not in {"rendu_trop_éloigné","rôles_du_guide_non_confirmés"}}
    prior_notes=defaultdict(list)
    for first,r in enumerate(rows):
        for line in r["actions_locales"]:
            if re.search(r"\b(?:prends?|prendre|lance[rz]?|ouvre[sz]?)\b",line,re.I):
                for title in re.findall(r"«\s*([^»]+?)\s*»",line):
                    prior_notes[normal(title)].append(first)
    by_target=defaultdict(list)
    skipped=Counter()
    for (mid,npc),intermediate in sorted(index["passages"].items()):
        position=tuple(maps[mid].get(k) for k in ("posX","posY"))
        name=npcs[npc].get("nom")
        if not name or not all(type(v) is int and abs(v)<=1000 for v in position):
            continue
        for goal in index["prises"].get((mid,npc),[]):
            target=goal["quête"]
            if target not in rank:
                continue
            current=cards[target]
            if any(j<rank[target] for j in prior_notes[normal(current["nom"])]):
                skipped["prise_déjà_signalée_plus_tôt"]+=1
                continue
            needs=set(goal["préalables"])|set(current.get("prerequis",()))|set(current.get("ordre_avant",()))
            for v in intermediate:
                host=v["quête"]
                if host not in rank or not (1<=rank[target]-rank[host]<=limit):
                    continue
                if any(rank.get(q,len(rows))>=rank[host] for q in needs):
                    skipped["préalable_non_terminé_avant_le_passage"]+=1
                    continue
                if ((host,target) in explicit or cards[host].get("bloc_actif")
                        or cards[host].get("pause_de_journal")
                        or any("PG=" in e for e in cards[host].get("conditions_a_verifier",()))):
                    skipped["déjà_couvert_ou_fenêtre_complexe"]+=1
                    continue
                if any(normal(current["nom"]) in normal(x) for x in cards[host]["actions_locales"]):
                    skipped["déjà_mentionné"]+=1
                    continue
                repeats=sum(r["quête"]==host for r in intermediate)
                i=source_line(cards[host],name,position)
                if i is None or repeats!=1:
                    skipped["ligne_du_dialogue_non_unique"]+=1
                    continue
                by_target[target].append(dict(source=host,suivante=target,objectif=v["objectif"],carte=mid,pnj=npc,
                    position=list(position),nom_pnj=name,niveau=goal["niveau"],abonnement=goal["abonnement"],
                    préalables=sorted(needs),ligne=i,**{"rendu_non_anticipé":True}))
    # Prefer the nearest valid earlier visit. Keep one cue per target.
    picked=[max(options,key=lambda o:(rank[o["source"]],-o["ligne"])) for options in by_target.values()]
    picked.sort(key=lambda t:(rank[t["source"]],t["ligne"],rank[t["suivante"]]))
    returns=[]
    # Reports are review-only. More than one shared map or equal coordinates
    # do not provide evidence that both quests are ready to turn in.
    def deps(q,seen):
        if q in seen or q not in cards:
            return set()
        r=cards[q]
        direct=set(r.get("prerequis",()))|set(r.get("ordre_avant",()))
        return direct|set().union(*(deps(p,seen|{q}) for p in direct))
    for (mid,npc),parts in sorted(index["rendus"].items()):
        present=[t for t in parts if t["quête"] in rank]
        for a,b in combinations(present,2):
            x,y=a["quête"],b["quête"]
            if (x==y or abs(rank[x]-rank[y])>limit or x in deps(y,set()) or y in deps(x,set())
                    or not all(quests[q].get("repeatType",0)==0 for q in (x,y))):
                continue
            returns.append(dict(carte=mid,pnj=npc,nom=npcs[npc].get("nom"),
                                objectifs=[a,b],deux_rendus_non_confirmés=True))
    if render:
        edited=deepcopy(rows)
        indexed={r["quete"]:r for r in edited}
        # Reverse order preserves line indices and the checklist markers.
        admitted=[]
        for t in reversed(picked):
            r=indexed[t["source"]]
            x,y=t["position"]
            qualifiers=[]
            if t["niveau"]>1:
                qualifiers.append(f"tu as le niveau {t['niveau']}")
            if t["abonnement"]:
                qualifiers.append("tu es abonné")
            qualifiers.append("le PNJ la propose")
            condition=" et ".join(qualifiers)
            line=(f"Avant de repartir de [{x}, {y}], prends aussi « {cards[t['suivante']]['nom']} » "
                  f"chez {t['nom_pnj']} si {condition}. "
                  "Tu feras ses objectifs à la fiche prévue.")
            if len(line)>1100 or len(r["actions_locales"])>=850:
                skipped["limite_lecteur"]+=1
                continue
            at=t["ligne"]+1
            r["actions_locales"].insert(at,line)
            for marker in r.get("succes_donjons",[]):
                if marker["avant"]>=at:
                    marker["avant"]+=1
            admitted.append(t)
        picked=admitted[::-1]
    else:
        edited=rows
    return edited,dict(prises_au_passage=picked,rendus_potentiels=returns,à_revoir=dict(skipped))


def ready_returns(pair,state):
    """Require the two exact active turn-in objectives, not merely two quests."""
    if not isinstance(state,dict) or state.get("carte")!=pair["carte"] or state.get("pnj")!=pair["pnj"]:
        return False
    goals=state.get("objectifs_de_rendu_disponibles")
    return isinstance(goals,dict) and len(pair["objectifs"])==2 and all(
        type(goals.get(t["quête"])) is int and goals[t["quête"]]==t["objectif"] for t in pair["objectifs"])

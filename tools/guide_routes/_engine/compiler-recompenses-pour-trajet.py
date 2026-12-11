"""Subtract only proven route rewards that precede the matching withdrawals."""
from collections import Counter, defaultdict
from copy import deepcopy
from pathlib import Path
from runpy import run_path

ROOT=Path(__file__).parent
P=run_path(str(ROOT/"compiler-stocks-sur-trajet.py"))
A=run_path(str(ROOT/"compiler-ateliers-partages.py"))
PREFIX="Récompenses à garder · "


def positive(v):
    return type(v) is int and v>0


def grants(native,compiled,q):
    """Fixed stage rewards only; don't turn scaled or alternate rewards into stock."""
    quest=native["quests"].get(q,{})
    journal=compiled["quêtes"].get(q,{})
    if not quest or quest.get("isEvent") or quest.get("repeatType") or not journal.get("journal_relié"):
        return []
    found=[]
    stages=quest.get("stepIds",())
    if not stages or len(stages)!=len(set(stages)):
        return []
    for sid in stages:
        step=native["queststeps"].get(sid,{})
        ids=step.get("rewardsIds",())
        if (step.get("questId")!=q or len(ids)!=1 or not step.get("objectiveIds")
                or not set(step["objectiveIds"])<=set(journal.get("objectifs",()))):
            continue
        row=native["queststeprewards"].get(ids[0],{})
        if row.get("stepId")!=sid or row.get("levelMin")!=-1 or row.get("levelMax")!=-1:
            continue
        amounts={}
        for rec in row.get("itemsReward",()):
            pair=rec.get("values",())
            if (len(pair)!=2 or not all(positive(x) for x in pair)
                    or pair[0] in amounts):
                amounts={}
                break
            amounts[pair[0]]=pair[1]
        for item,qty in amounts.items():
            if P["_ordinary"](native,item):
                found.append(dict(quête=q,étape=sid,récompense=ids[0],objet=item,quantité=qty))
    return found


def account(events):
    """Peak prefix shortfall. Unspent grants are not credited twice."""
    start=0
    received=[]
    used=Counter()
    for e in events:
        amount=e["quantité"]
        if e["nature"]=="récompense":
            received.append([e["récompense"],amount])
        else:
            for bill in received:
                used_now=min(bill[1],amount)
                if used_now:
                    used[bill[0]]+=used_now
                    bill[1]-=used_now
                    amount-=used_now
                if not amount:
                    break
            start+=amount
    return start,dict(used)


def _recipe_uses(card,n,c,oid,recipes):
    """One native recipe and one authored action, never an inferred ingredient."""
    q=card["quete"]
    f=A["definition"](n,c,q,oid,recipes)
    if not f or (at:=A["anchor"](card,f)) is None:
        return ()
    return [dict(quête=q,objectif=oid,nature="fabriquer",objet=item,quantité=qty,
                 carte=f["carte"],produit=f["objet"],nom_produit=f["nom"],ancre=at)
            for item,qty in f["ingrédients"].items() if P["_ordinary"](n,item)]


def project(plan,n,c,parse,recipes,*,max_gap=10,include_crafts=False):
    rows=deepcopy(plan["etapes"])
    cards={a["quete"]:a for a in rows}
    idx=list(cards)
    rank={q:i for i,q in enumerate(idx)}
    valid={q for q in cards if P["_allowed"](n,cards[q],c,parse)}
    taken=defaultdict(list)
    gains=defaultdict(list)
    coords=defaultdict(set)
    zone_labels={}
    def zone_key(label):
        return P["norm"](label) if include_crafts else label
    for m,w in n["mapsinformation"].items():
        if type(area:=P["_area_by_map"](n,m)) is int:
            coords[area].add((w.get("posX"),w.get("posY")))
    for q,card in cards.items():
        if q not in valid or not card.get("zone"):
            continue
        zone=zone_key(card["zone"])
        zone_labels.setdefault(zone,card["zone"])
        for e in grants(n,c,q):
            gains[zone,e["objet"]].append(e|dict(nature="récompense"))
        for o in c["quêtes"][q]["objectifs"]:
            a=P["P"]["facts"](n,c,q,o)
            if a and a["nature"]=="donner" and P["_ordinary"](n,a["objet"]):
                name=n["npcs"][a["pnj"]]["nom"]
                if name and P["anchor"](card,a,name) is not None:
                    taken[zone,a["objet"]].append(a)
            if include_crafts:
                for use in _recipe_uses(card,n,c,o,recipes):
                    taken[zone,use["objet"]].append(use)
    results=defaultdict(list)
    rejected=Counter()
    for (zone,item),needs in taken.items():
        holds=gains[zone,item]
        if not holds:
            continue
        attempts=[]
        craft_window=include_crafts and any(x["nature"]=="fabriquer" for x in needs)
        window=max(max_gap,14) if craft_window else max_gap

        def in_zone(q,area):
            card=cards[q]
            if card.get("zone"):
                return zone_key(card["zone"])==zone
            return P["same_zone"](n,c,card,zone_labels[zone],area,coords[area])

        for i,b in enumerate(needs):
            end=rank[b["quête"]]
            area=P["_area_by_map"](n,b["carte"])
            if type(area) is not int:
                continue
            starts=sorted({rank[x["quête"]] for x in [*needs[:i+1],*holds] if 0<=end-rank[x["quête"]]<=window})
            for start in starts:
                if start>=end:
                    continue
                qs=idx[start:end+1]
                target=[x for x in needs if start<=rank[x["quête"]]<=end]
                gifts=[x for x in holds if start<=rank[x["quête"]]<end]
                if not gifts or not target or not all(
                        q in valid and in_zone(q,area) for q in qs):
                    continue
                if len({x["objectif"] for x in target})!=len(target) or any(
                        P["_area_by_map"](n,x["carte"])!=area for x in target):
                    continue
                expected={x["objectif"] for x in target}
                actual=set().union(*(P["_actual_uses"](n,c,q,recipes,{item}) for q in qs))
                if expected!=actual:
                    rejected["utilisation_non_recoupée"]+=1
                    continue
                seq=sorted([*target,*gifts],key=lambda x:(rank[x["quête"]],x["nature"]=="récompense",
                                                         x.get("récompense",0)))
                minimum,used=account(seq)
                total=sum(x["quantité"] for x in target)
                if not used or not minimum<total:
                    continue
                credited=[x|{"quantité_affectée":used[x["récompense"]]} for x in gifts if x["récompense"] in used]
                attempts.append(dict(objet=item,nom=n["items"][item]["nom"],fiche=qs[0],
                    usages=target,remises=[a for a in target if a["nature"]=="donner"],
                    recettes=[a for a in target if a["nature"]=="fabriquer"],récompenses_utilisées=credited,
                    quantité_requise=total,
                    quantité_à_donner=sum(a["quantité"] for a in target if a["nature"]=="donner"),
                    stock_de_départ=minimum,
                    fin=qs[-1],preuve_des_uses=sorted(expected),inventaire_non_lu=True))
        used=set()
        for a in sorted(attempts,key=lambda r:(-len(r["usages"]),-(r["quantité_requise"]-r["stock_de_départ"]),rank[r["fiche"]])):
            ids={r["objectif"] for r in a["usages"]}; sources={x["récompense"] for x in a["récompenses_utilisées"]}
            keys={("objectif",x) for x in ids}|{("récompense",x) for x in sources}
            if used&keys:
                continue
            used.update(keys)
            results[a["fiche"],zone].append(a)
    report=[]
    for (q,zone),items in sorted(results.items(),key=lambda x:rank[x[0][0]]):
        phrases=[]
        for a in sorted(items,key=lambda r:r["nom"]):
            sources=" et ".join(dict.fromkeys(f"« {cards[e['quête']]['nom']} »" for e in a["récompenses_utilisées"]))
            qty=a["stock_de_départ"]; total=a["quantité_requise"]
            if qty:
                phrases.append(f"{a['nom']} : {qty} au départ au lieu de {total} si tu gardes ce que donne {sources}.")
            else:
                usage="les recettes" if a["recettes"] else "la remise"
                phrases.append(f"{a['nom']} : pas à emporter d’avance si tu gardes la récompense de {sources} pour {usage}.")
        last=("Avant les recettes, vérifie ce que tu as reçu et gardé." if any(a["recettes"] for a in items)
              else "Avant de remettre les objets, vérifie ce que tu as reçu et gardé.")
        text=(f"{PREFIX}{zone_labels[zone]}. "+" ".join(phrases)+" "+last)
        lines=cards[q]["actions_locales"]; at=next((k for k,l in enumerate(lines) if not
             l.startswith(("Zone :", "Départ déclaré :", P["PREFIX"]))),0)
        if len(text)>1100 or (text not in lines and len(lines)>=850):
            continue
        if text not in lines:
            lines.insert(at,text)
            for s in cards[q].get("succes_donjons",()):
                if s["avant"]>=at:
                    s["avant"]+=1
        report.append(dict(fiche=q,zone=zone_labels[zone],ressources=items,texte=text))
    return rows,dict(rappels=report,refus=dict(rejected),ordre_modifié=False)

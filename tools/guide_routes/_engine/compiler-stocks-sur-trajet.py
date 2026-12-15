"""Combine repeated deliveries of ordinary resources across existing route cards."""
from collections import Counter, defaultdict
from copy import deepcopy
from pathlib import Path
import re
from runpy import run_path

P=run_path(str(Path(__file__).with_name("compiler-remises-intermediaires.py")))
norm=P["norm"]
PREFIX="Stock pour la zone · "
DIRECT=re.compile(r"^(?:ramenez|rapportez|donnez|vous devez lui rapporter)\b")
RELATIVE=re.compile(r"^(?:prevoyez\s*:|[1-9]\d*\s*[x×]\s)")
OPTIONAL=re.compile(r"\b(?:optionnel|facultatif|au choix|alternativement|si tu veux|si vous voulez)\b")
RECEIVER=re.compile(r"^(?:parlez a |ramenez a |rapportez a )([^:]+)\s*:")


def _quantity(text,name):
    n=re.escape(name)
    return {int(m) for p in (rf"(?<!\w)([1-9]\d*)\s*[x×]\s*{n}(?!\w)",
                               rf"(?<!\w){n}\s*[x×]\s*([1-9]\d*)(?!\d)")
            for m in re.findall(p,text)}


def anchor(card,action,npc):
    """Confirm this exact stock is for a written delivery, not a quoted recipe."""
    name=norm(npc)
    labels=norm(action["nom_objet"])
    words=card["actions_locales"]
    out=[]
    for i,line in enumerate(words):
        t=norm(line)
        if line.startswith(PREFIX) or OPTIONAL.search(t) or _quantity(t,labels)!={action["quantité"]}:
            continue
        if not (DIRECT.search(t) or RELATIVE.search(t)):
            continue
        near=[norm(v) for v in words[max(0,i-2):i+5]]
        mentions=any((m:=RECEIVER.match(v)) is not None and m[1].strip()==name
                     or re.search(r"^donnez .{1,40} a "+re.escape(name)+r"\b",v) for v in near)
        if mentions:
            out.append(i)
    return out[0] if len(out)==1 else None


def _ordinary(native,item):
    t=native["itemtypes"].get(native["items"].get(item,{}).get("typeId"),{})
    return t.get("categoryId")==2 and t.get("isInEncyclopedia")==1


def _allowed(n,card,c,parse):
    q=card["quete"]; j=c["quêtes"].get(q,{})
    w=n["quests"].get(q,{})
    return (not (card.get("bloc_actif") or card.get("pause_de_journal")
            or card.get("choix_branche_terminer") or card.get("conditions_a_verifier"))
            and j.get("journal_relié") and not w.get("isEvent") and not w.get("repeatType")
            and P["C"]["_guards"](n,q,parse) is not None)


def _area_by_map(n,mid):
    m=n["mapsinformation"].get(mid,{})
    a=n["subareas"].get(m.get("subAreaId"),{})
    return a.get("areaId")


def same_zone(n,c,card,zone,area,coords):
    """Require native region evidence even when a card has an editorial zone."""
    label=card.get("zone")
    expected=label or n["areas"].get(area,{}).get("nom","")
    if norm(expected)!=norm(zone):
        return False
    known=[f.get("carte") for i in c["quêtes"][card["quete"]]["objectifs"]
           if (f:=c["objectifs_expliqués"].get(i,{})).get("carte")]
    pins=set().union(*(P["P"]["_pos"](l) for l in card["actions_locales"]))
    return bool(known and (label or pins) and pins<=coords and all(_area_by_map(n,m)==area for m in known))


def _actual_uses(n,c,q,recipes,items):
    """Find unaccounted withdrawals or uses; missing craft data is not zero."""
    found=set()
    for i in c["quêtes"].get(q,{}).get("objectifs",()):
        x=n["questobjectives"].get(i,{})
        p=x.get("parameters",{})
        if x.get("typeId") in {2,3} and p.get("parameter1") in items:
            found.add(i)
        if x.get("typeId")==17:
            ways=recipes.get(p.get("parameter0"),())
            if not ways or any(any(obj.get("objet") in items for obj in r["ingrédients"]) for r in ways):
                found.add(i)
    return found


def needed(instruction, *, inventory, completed):
    """Count remaining gifts, never assume a stock or that progress happened."""
    if not isinstance(inventory,dict) or not isinstance(completed,(set,list,tuple,frozenset)):
        return None
    if not all(type(i) is int for i in completed):
        return None
    want=Counter()
    for a in instruction["remises"]:
        if a["objectif"] not in completed:
            want[a["objet"]]+=a["quantité"]
    result={}
    for i,value in want.items():
        seen=[inventory[k] for k in (i,str(i)) if k in inventory]
        if any(type(n) is not int or n<0 for n in seen) or len(set(seen))>1:
            return None
        if value>(seen[0] if seen else 0):
            result[i]=value-(seen[0] if seen else 0)
    return result


def project(plan,n,c,parse,recipes,*,max_gap=10):
    rows=deepcopy(plan["etapes"])
    cards={a["quete"]:a for a in rows}
    idx=list(cards)
    positions={q:k for k,q in enumerate(idx)}
    groups=defaultdict(list)
    rejected=Counter()
    for q,card in cards.items():
        if not card.get("zone") or not _allowed(n,card,c,parse):
            continue
        for o in c["quêtes"][q]["objectifs"]:
            a=P["facts"](n,c,q,o)
            if a and a["nature"]=="donner" and _ordinary(n,a["objet"]):
                name=n["npcs"][a["pnj"]]["nom"]
                if name and (at:=anchor(card,a,name)) is not None:
                    groups[card["zone"],a["objet"]].append(a|dict(ligne=at,nom_pnj=name))

    all_coords=defaultdict(set)
    for m,where in n["mapsinformation"].items():
        if type(pid:=_area_by_map(n,m)) is int:
            all_coords[pid].add((where.get("posX"),where.get("posY")))
    by_stop=defaultdict(list)
    for (zone,item),group in groups.items():
        windows=[]
        for i,a in enumerate(group):
            q=a["quête"]
            for j,b in enumerate(group[i+1:],i+1):
                z=b["quête"]
                start,end=positions[q],positions[z]
                if end-start>max_gap:
                    break
                chosen=group[i:j+1]
                if end==start or len({x["quête"] for x in chosen})!=len(chosen):
                    continue
                qs=idx[start:end+1]
                subs=[n["mapsinformation"][x["carte"]].get("subAreaId") for x in chosen]
                area=_area_by_map(n,a["carte"])
                if (not all(type(u) is int and u>0 for u in subs) or len(set(subs))!=1 or type(area) is not int):
                    rejected["sous_zone_distincte_ou_non_recoupée"]+=1
                    continue
                if any(not _allowed(n,cards[t],c,parse)
                       or not same_zone(n,c,cards[t],zone,area,all_coords[area]) for t in qs):
                    rejected["passage_distinct_ou_condition_incomplète"]+=1
                    continue
                ids={x["objectif"] for x in chosen}
                actual=set().union(*(_actual_uses(n,c,t,recipes,{item}) for t in qs))
                if actual!=ids:
                    rejected["autre_usage_dans_ce_passage"]+=1
                    continue
                if len({(x["pnj"],x["carte"]) for x in chosen})<2:
                    continue
                inferred=[t for t in qs if not cards[t].get("zone")]
                windows.append((chosen,inferred))
        used=set()
        for chosen,inferred in sorted(windows,key=lambda x:(-len(x[0]),positions[x[0][0]["quête"]])):
            ids={x["objectif"] for x in chosen}
            if ids&used:
                rejected["remises_déjà_regroupées"]+=1
                continue
            used.update(ids)
            by_stop[chosen[0]["quête"],zone].append((chosen,inferred))
    notes=[]
    for (q,zone),pool in sorted(by_stop.items(),key=lambda x: positions[x[0][0]]):
        merged=sorted((a for chosen,_ in pool for a in chosen),key=lambda a:(positions[a["quête"]],a["objectif"]))
        following=sorted({a["quête"] for a in merged}-{q},key=positions.__getitem__)
        inferred=sorted({q for _,hint in pool for q in hint})
        need=Counter()
        for a in merged:
            need[a["objet"]]+=a["quantité"]
        items={a["objet"]:a["nom_objet"] for a in merged}
        desc=" ; ".join(f"{n} × {items[i]}" for i,n in sorted(need.items()))
        receivers=" → ".join(dict.fromkeys(a["nom_pnj"] for a in merged))
        s=(f"{PREFIX}{zone}. Si tu fais ces remises, compte {desc} au total "
           f"pour {receivers}. Déduis ce que tu as déjà ; garde l’ordre prévu.")
        lines=cards[q]["actions_locales"]
        at=next((k for k,line in enumerate(lines) if not line.startswith(("Zone :", "Départ déclaré :"))),0)
        if len(s)>1100 or (s not in lines and len(lines)>=850):
            continue
        if s not in lines:
            lines.insert(at,s)
            for m in cards[q].get("succes_donjons",()):
                if m["avant"]>=at:
                    m["avant"]+=1
        notes.append(dict(fiche=q,suivantes=following,zone=zone,remises=merged,stock_total=dict(need),texte=s,
                          secteur_sans_libellé_recoupé=inferred,
                          inventaire_en_jeu_non_vérifié=True,temps_non_mesuré=True))
    return rows,dict(préparations_groupées=notes,refus=dict(rejected),ordre_modifié=False)

"""Conservative co-location of quest crafts, with shared ingredient accounting."""
from collections import Counter, defaultdict
from copy import deepcopy
from itertools import combinations
from pathlib import Path
import re
from runpy import run_path

ROOT=Path(__file__).parent
P=run_path(str(ROOT/"recouper-premiere-visite.py"))
norm=P["norm"]
GROUP="À l’atelier ·"
KEEP="À garder pour l’atelier ·"
DIRECT=re.compile(r"^craftez\s*:\s*([1-9]\d*)\s*[x×]\s*(.+)")
DESC=re.compile(r"\b(?:confectionner|fabriquer) (?:un |une |1 x )(.+?)(?:\s+necessaire\b|[.;]|$)")
OPTIONAL=re.compile(r"\b(?:optionnel|facultatif|au choix|ou bien)\b")


def definition(n,c,q,oid,recipes):
    raw=n["questobjectives"].get(oid,{})
    row=c["objectifs_expliqués"].get(oid,{})
    ent=row.get("entités",{})
    a=raw.get("parameters",{})
    sid=raw.get("stepId")
    step=n["queststeps"].get(sid,{})
    mid,item,nb=row.get("carte"),ent.get("objet"),ent.get("quantite")
    if (raw.get("typeId")!=17 or row.get("type")!=17 or row.get("genre")!="objet"
            or mid not in n["mapsinformation"] or raw.get("mapId")!=mid or item not in n["items"]
            or type(nb) is not int or nb<=0 or a.get("parameter1")!=nb or a.get("parameter0")!=item
            or a.get("numParams")!=2 or a.get("dungeonOnly")!=0 or step.get("questId")!=q
            or sid not in n["quests"].get(q,{}).get("stepIds",())
            or step.get("objectiveIds",()).count(oid)!=1):
        return None
    ways=recipes.get(item,[])
    if len(ways)!=1:
        return None
    rec,=ways
    mats=rec.get("ingrédients",[])
    name=n["items"][item]["nom"]
    if (name!=rec.get("nom") or rec.get("objet")!=item or type(rec.get("compétence")) is not int
            or rec["compétence"]<=0 or not mats or len({r.get("objet") for r in mats})!=len(mats)
            or any(i.get("objet") not in n["items"] or i["objet"]==item or
                   type(i.get("quantité")) is not int or i["quantité"]<=0 or
                   i.get("nom")!=n["items"][i["objet"]]["nom"] for i in mats)):
        return None
    xy=[n["mapsinformation"][mid].get(k) for k in ("posX","posY")]
    if not all(type(v) is int and abs(v)<=1000 for v in xy):
        return None
    return dict(quête=q,objectif=oid,carte=mid,position=xy,objet=item,nom=name,quantité=nb,
                compétence=rec["compétence"],ingrédients={r["objet"]:r["quantité"]*nb for r in mats})


def anchor(card,f):
    want=norm(f["nom"])
    out=[]
    for i,raw in enumerate(card["actions_locales"]):
        if raw.startswith((GROUP,KEEP)):
            continue
        coords=P["_pos"](raw)
        t=norm(raw)
        if OPTIONAL.search(t) or (coords and coords!={tuple(f["position"])}):
            continue
        m=DIRECT.match(t)
        if m and int(m[1])==f["quantité"] and re.match(re.escape(want)+r"(?:$|\s|[.,(])",m[2]):
            out.append(i)
        elif f["quantité"]==1 and (m:=DESC.search(t)) and m[1].strip()==want:
            # Prose needs an immediate authored coordinate and an explicit
            # workshop interaction, not merely a mention of the item.
            lead=card["actions_locales"][i-1] if i else ""
            if P["_pos"](lead)=={tuple(f["position"])} and "machine a coudre" in t:
                out.append(i)
    return out[0] if len(out)==1 else None


def _guards(native,q,parse):
    try:
        branches=parse(native["quests"].get(q,{}).get("startCriterion") or "BT=1")
    except ValueError:
        return None
    if len(branches)!=1:
        return None
    parents,classes=set(),set()
    for atom in branches[0]:
        if (m:=re.fullmatch(r"Qf=([1-9]\d*)",atom)) and int(m[1]) in native["quests"]:
            parents.add(int(m[1]))
        elif m:=re.fullmatch(r"PG=([1-9]\d*)",atom):
            classes.add(int(m[1]))
        elif atom!="BT=1" and not re.fullmatch(r"PL[=>][1-9]\d{0,2}",atom):
            return None
    return (parents,classes) if len(classes)<=1 else None


def _ancestor_paths(n,q,parse,siblings=frozenset()):
    if q in siblings or (g:=_guards(n,q,parse)) is None:
        return {}
    out={}
    for p in sorted(g[0]):
        out[p]=(p,q)
        for k,chain in _ancestor_paths(n,p,parse,siblings|{q}).items():
            out[k]=(*chain,q)
    return out


def _retained(native,compiled,recipes,a,b,chain):
    if (a["objet"] not in b["ingrédients"] or b["ingrédients"][a["objet"]]>a["quantité"]
            or len(chain)<2 or chain[0]!=a["quête"] or chain[-1]!=b["quête"]):
        return None
    item=a["objet"]
    show=[]
    until=[]
    for q in chain:
        ids=compiled["quêtes"].get(q,{}).get("objectifs",[])
        if not ids:
            return None
        if q==a["quête"]:
            if a["objectif"] not in ids:
                return None
            ids=ids[ids.index(a["objectif"])+1:]
        if q==b["quête"]:
            if b["objectif"] not in ids:
                return None
            ids=ids[:ids.index(b["objectif"])]
        for oid in ids:
            x=native["questobjectives"].get(oid,{})
            if not x:
                return None
            p=x.get("parameters",{})
            d=compiled["objectifs_expliqués"].get(oid,{})
            e=d.get("entités",{})
            if x["typeId"]==3 and p.get("parameter1")==item:
                return None
            if (q==a["quête"] and x["typeId"]==2 and p.get("parameter1")==item and p.get("parameter2")==a["quantité"]
                    and e.get("usage_objet")=="montrer" and e.get("objet")==item):
                show.append(oid)
            if x["typeId"]==17:
                other=definition(native,compiled,q,oid,recipes)
                if not other or item in other["ingrédients"]:
                    return None
            until.append(oid)
    if len(show)!=1:
        return None
    return dict(objet=item,nom=a["nom"],quantité=b["ingrédients"][item],montrer=show[0],
                quêtes_intercalées=list(chain[1:-1]),objectifs_contrôlés=until,inventaire_en_jeu_non_vérifié=True)


def ready(group,state):
    """Two active, visible crafts at the same accessible room; no stock double-counted."""
    if not isinstance(state,dict) or state.get("accès_confirmé") is not True:
        return False
    if type(state.get("carte")) is not int or state["carte"]!=group["carte"]:
        return False
    if group["classes"] and (type(state.get("classe")) is not int or state["classe"] not in group["classes"]):
        return False
    active=state.get("objectifs_actifs")
    visible=state.get("actions_accessibles_dans_cette_salle")
    skill=state.get("compétences")
    stock=state.get("stock")
    if not isinstance(active,dict) or not isinstance(stock,dict) or not isinstance(
            visible,(tuple,list,set,frozenset)) or not isinstance(skill,(tuple,list,set,frozenset)):
        return False
    allowed={v for v in visible if type(v) is int}
    def current(q):
        ids=active.get(q)
        if type(ids) is int:
            return {ids}
        return {v for v in ids if type(v) is int} if isinstance(ids,(tuple,list,set,frozenset)) else set()
    return (group["compétence"] in {s for s in skill if type(s) is int}
            and all(a["objectif"] in current(a["quête"])&allowed for a in group["fabrications"])
            and all(type(stock.get(i)) is int and stock[i]>=qty for i,qty in group["ingrédients_ensemble"].items()))


def project(plan,n,c,recipes,parse,*,max_gap=24):
    rows=deepcopy(plan["etapes"])
    cards={x["quete"]:x for x in rows}
    rank={q:i for i,q in enumerate(cards)}
    rooms,produced=defaultdict(list),defaultdict(list)
    for q,card in cards.items():
        raw=n["quests"].get(q,{})
        cr=c["quêtes"].get(q,{})
        if (raw.get("isEvent") or raw.get("repeatType") or not cr.get("journal_relié") or
                card.get("bloc_actif") or card.get("pause_de_journal") or _guards(n,q,parse) is None):
            continue
        for oid in cr["objectifs"]:
            if (f:=definition(n,c,q,oid,recipes)) and anchor(card,f) is not None:
                rooms[f["carte"]].append(f)
                produced[f["objet"]].append(f)
    grouped,kept,denied=[],[],Counter()
    edits=defaultdict(list)
    seen=set()
    paths={q:_ancestor_paths(n,q,parse) for fs in rooms.values() for q in {a["quête"] for a in fs}}

    def emit(q,at,text):
        lines=cards[q]["actions_locales"]
        if text in lines:
            return True
        if at is None or len(text)>1000 or len(lines)+len(edits[q])>=850:
            denied["limite_lecteur_ou_ancre_absente"]+=1
            return False
        edits[q].append((at,text))
        return True

    # A previous craft can spare an extra purchase even in a different
    # workshop, but may never be mistaken for a concurrent journal goal.
    for fs in rooms.values():
        for b in fs:
            z=b["quête"]
            for item in b["ingrédients"]:
                options=[]
                for a in produced[item]:
                    q=a["quête"]
                    chain=paths[z].get(q)
                    if not chain or not 1<=rank[z]-rank[q]<=max_gap:
                        continue
                    if k:=_retained(n,c,recipes,a,b,chain):
                        options.append((a,k))
                if len(options)!=1:
                    continue
                a,k=options[0]
                msg=(f"{KEEP} Dans « {cards[a['quête']]['nom']} », tu montres {k['quantité']} × {k['nom']} sans le donner. "
                     f"Si tu as gardé cet objet, utilise-le pour fabriquer {b['nom']} ; inutile d’en fabriquer un autre.")
                if emit(z,anchor(cards[z],b),msg):
                    kept.append(k|dict(fiche=z,fabrication=b["objectif"],indication=msg))
    for mid,fs in sorted(rooms.items()):
        for a,b in combinations(sorted(fs,key=lambda f:rank[f["quête"]]),2):
            q,z=a["quête"],b["quête"]
            if q==z or rank[z]-rank[q]>max_gap:
                continue
            key=frozenset((a["objectif"],b["objectif"]))
            if key&seen:
                denied["objectif_déjà_regroupé"]+=1
                continue
            if q in paths[z]:
                denied["objets_ou_quêtes_en_série"]+=1
                continue
            if (z in paths[q] or a["objet"]==b["objet"] or
                    a["objet"] in b["ingrédients"] or b["objet"] in a["ingrédients"] or
                    a["compétence"]!=b["compétence"] or
                    q in set(cards[z].get("prerequis",[]))|set(cards[z].get("ordre_avant",[])) or
                    z in set(cards[q].get("prerequis",[]))|set(cards[q].get("ordre_avant",[]))):
                denied["fabrications_non_indépendantes_ou_métier_différent"]+=1
                continue
            classes=sorted(_guards(n,q,parse)[1]|_guards(n,z,parse)[1])
            if len(classes)>1:
                denied["classes_incompatibles"]+=1
                continue
            bag=Counter(a["ingrédients"])
            bag.update(b["ingrédients"])
            numbers=", ".join(f"{bag[i]} × {n['items'][i]['nom']}" for i in sorted(bag))
            x,y=a["position"]
            lead="Variante Iop : " if classes==[8] else ("Uniquement pour la classe de la quête : " if classes else "")
            msg=(f"{GROUP} {lead}[{x}, {y}] : si les deux fabrications sont actives dans le journal, "
                 f"prépare {numbers} pour {a['nom']} (« {cards[q]['nom']} ») et {b['nom']} (« {cards[z]['nom']} »). "
                 "Fais-les au même passage si le métier et les deux actions sont accessibles. "
                 "Sinon, garde le parcours normal.")
            if not emit(q,anchor(cards[q],a),msg):
                continue
            grouped.append(dict(fiche=q,carte=mid,classes=classes,compétence=a["compétence"],fabrications=[a,b],
                                ingrédients_ensemble=dict(bag),indication=msg,gain_de_trajet_non_mesuré=True))
            seen.update(key)
    for q,arr in edits.items():
        card=cards[q]
        # Never move existing actions, even if a different plan already has the note.
        for at,msg in sorted(arr,reverse=True):
            if msg in card["actions_locales"] or len(msg)>1000 or len(card["actions_locales"])>=850:
                continue
            card["actions_locales"].insert(at,msg)
            for s in card.get("succes_donjons",()):
                if s["avant"]>=at:
                    s["avant"]+=1
    return rows,dict(fabrications_regroupables=grouped,objets_à_conserver=kept,refus=dict(denied),
                     itinéraire_modifié=False)

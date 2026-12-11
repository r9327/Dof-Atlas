#!/usr/bin/env python3
"""Feed a reviewed extract of quest actions to Atlas' native itinerary engine."""
from argparse import ArgumentParser
from collections import Counter
from hashlib import sha1
from pathlib import Path
import re
import runpy

from app.modules.encyclopedia.services.adventure_route_engine import (
    AdventureRouteEngine, ItemRequirement, RouteAction, RouteCondition, RouteLocation,
    RouteProfile, RouteProgress, format_route_step,
)

ROOT=Path(__file__).resolve().parent
ENGINE=runpy.run_path(str(ROOT/"optimiser-ordre-quetes.py"))
BASE,EXT=ENGINE["BASE"],ENGINE["EXT"]
LOAD,ENCODE=ENGINE["LOAD"],ENGINE["ENCODE"]
TABLES=("quests","queststeps","questobjectives","npcs","mapsinformation","monsters","questobjectivetypes","items")
UNSIMULATED=re.compile(r"^(?:Entrée ·|Combat en groupe|Zone .*recommandé|"
                       r"Prépa |Pendant l’escorte|Passage partagé|Si tu viens de prendre|"
                       r"Si tu as déjà|Reprise ·|Interruption ·|À lancer avant)",re.I)


def local_name(fr,index,identity):
    name=fr.get(str(index.get(identity,{}).get("nameId")))
    if not isinstance(name,str) or not name.strip():
        raise ValueError(f"Nom de jeu non résolu : {identity}")
    return name


def native_place(data,identity,zone):
    p=ENGINE["place"](data["mapsinformation"],identity)
    if p is None:
        raise ValueError(f"Carte sans point natif : {identity}")
    return RouteLocation(map_id=p.map_id,x=p.x,y=p.y,zone=zone),p.world


def objective_text(data,fr,o,*,extended=False):
    typ,p=o["typeId"],o["parameters"]
    param=p.get("parameter0")
    label=local_name(fr,data["questobjectivetypes"],typ)
    if typ in (1,9) and "#1" in label and p.get("numParams")==1:
        name=local_name(fr,data["npcs"],param)
        return ("dialogue",label.replace("#1",name),
                {"pnj":param,"nom_pnj":name})
    if typ in (2,3) and p.get("numParams")==3 and not p.get("dungeonOnly") and all(x in label for x in ("#1","#2","#3")):
        if type(param) is not int or param<=0:
            raise ValueError(f"PNJ non résolu pour l’objectif {o['id']}")
        npc=local_name(fr,data["npcs"],param)
        item=p.get("parameter1")
        qty=p.get("parameter2")
        if type(item) is not int or item<=0 or type(qty) is not int or qty<=0:
            raise ValueError(f"Objet ou quantité incertains pour l’objectif {o['id']}")
        name=local_name(fr,data.get("items",{}),item)
        mode,verb=("montrer","Montrer") if typ==2 else ("donner","Donner")
        line=f"{verb} à {npc} : {qty} × {name}"
        return "item",line,{"pnj":param,"nom_pnj":npc,"objet":item,
                                             "nom_objet":name,"quantite":qty,"usage_objet":mode}
    if typ==0 and label=="#1" and not p.get("dungeonOnly") and (p.get("numParams")==0 or (
            extended and p.get("numParams") in (1,2,3,4,5)
            and all(p.get(f"parameter{i}")==0 for i in range(1,5)))):
        prompt=fr.get(str(param))
        if not isinstance(prompt,str) or not prompt.strip() or "#" in prompt:
            raise ValueError(f"Libellé d’interaction absent : {o['id']}")
        return "interaction",prompt,{"libelle_natif":param}
    if typ==4 and "#1" in label and p.get("numParams")==1 and not p.get("dungeonOnly"):
        name=fr.get(str(param))
        if not isinstance(name,str) or not name.strip() or "#" in name:
            raise ValueError(f"Nom de la carte à découvrir non résolu : {o['id']}")
        return "discover",label.replace("#1",name),{"libelle_natif":param}
    if typ==6 and "Vaincre" in label and p.get("numParams")==2 and not p.get("dungeonOnly"):
        qty=p.get("parameter1")
        if type(qty) is not int or qty<=0:
            raise ValueError(f"Quantité de combat incertaine : {o['id']}")
        name=local_name(fr,data["monsters"],param)
        return ("combat",label.replace("#1",name).replace("#2",str(qty)),
                {"monstre":param,"quantite":qty,"nom_monstre":name})
    if extended and typ in (6,14) and all(p.get(f"parameter{i}")==0 for i in range(2,5)):
        qty=p.get("parameter1")
        if type(qty) is not int or qty<=0:
            raise ValueError(f"Quantité de combat incertaine : {o['id']}")
        allowed=(2,3,4) if typ==6 else (2,)
        if p.get("numParams") not in allowed or p.get("dungeonOnly") not in (0,1):
            raise ValueError(f"Condition de combat non interprétée : {o['id']}")
        name=local_name(fr,data["monsters"],param)
        line=label.replace("#1",name).replace("#2",str(qty))
        if p["dungeonOnly"]:
            line+=" (dans le donjon)"
        return "combat",line,{"monstre":param,"quantite":qty,"donjon":bool(p["dungeonOnly"]),
                              "un_seul_combat":typ==6}
    if extended and typ==5 and p.get("numParams")==1 and not p.get("dungeonOnly"):
        area=local_name(fr,data["subareas"],param)
        return "discover",f"Découvrir la zone « {area} »",{"sous_zone":param}
    if extended and typ==10 and p.get("numParams")==1 and all(p.get(f"parameter{i}")==0 for i in range(1,5)) and not p.get("dungeonOnly"):
        prompt=fr.get(str(param))
        if isinstance(prompt,str) and prompt.strip() and "#" not in prompt:
            return "escorte",prompt,{"libelle_natif":param}
    if extended and typ==12 and p.get("numParams")==3 and all(p.get(f"parameter{i}")==0 for i in (3,4)) and not p.get("dungeonOnly"):
        npc=local_name(fr,data["npcs"],param)
        monster=p.get("parameter1")
        name=local_name(fr,data["monsters"],monster)
        qty=p.get("parameter2")
        if type(qty) is int and qty>0:
            line=f"Rapporter à {npc} : {qty} × âme de {name}"
            return "âme",line,{"pnj":param,"monstre":monster,"quantite":qty}
    if extended and typ==16 and p.get("numParams") in (3,4) and p.get("parameter4")==0:
        k,qty = p.get("parameter2"),p.get("parameter1")
        if (type(qty) is int and qty>0 and type(k) is int and k>0 and k==o.get("mapId")
                and k in data["mapsinformation"] and p.get("dungeonOnly") in (0,1)):
            room_id=p.get("parameter3")
            room=fr.get(str(room_id),"") if room_id else "cette carte"
            if isinstance(room,str) and room.strip() and "#" not in room:
                monster=local_name(fr,data["monsters"],param)
                line=label.replace("#1",monster).replace("#2",str(qty)).replace("#3",room)
                if p["dungeonOnly"]:
                    line+=" (dans le donjon)"
                return "combat",line,{"monstre":param,"quantite":qty,"carte_requise":k,
                                      "un_seul_combat":True,"donjon":bool(p["dungeonOnly"])}
    if extended and typ in (8,17) and not p.get("dungeonOnly"):
        needed=2 if typ==17 else 1
        if p.get("numParams")==needed:
            obj=local_name(fr,data["items"],param)
            amount=p.get("parameter1") if typ==17 else 1
            if type(amount) is int and amount>0:
                verb="Fabriquer et fermer l’interface" if typ==17 else "Utiliser"
                return "objet",f"{verb} : {amount} × {obj}",{"objet":param,"quantite":amount}
    # Inventory and multi-/unknown-location fights, escorts and partial
    # or alternative stages are not modeled by the native planner here.
    raise ValueError(f"Type {typ} non simulé pour l’objectif {o['id']}")



def objective_info(data,fr,o,zone):
    mid=o["mapId"]
    loc,world=native_place(data,mid,zone)
    kind,label,detail=objective_text(data,fr,o)
    return kind,label,loc,{"carte":mid,"monde":world,"position":[loc.x,loc.y],**detail}


def chronological_dialogues(objectives, details, prose):
    """For a dialogue-only step, replay exact PNJ visits in the guide's written order.

    This avoids treating an arbitrary order in a native objective array as the
    guide's existing itinerary. Multiple steps and non-dialogue runs stay fixed.
    """
    if len({x["stepId"] for x in objectives})!=1 or any(x["typeId"] not in (1,9) for x in objectives):
        return objectives
    norm=EXT["_normalize"]
    remaining=objectives[:]
    ordered=[]
    for line in prose:
        cue = re.match(r"^(?:\[\s*(-?\d+)\s*,\s*(-?\d+)\s*\]\s*·\s*)?Parle(?:z|r)?\s+à\s", line, re.I)
        if not cue:
            continue
        actor=line[cue.end():].split(":",1)[0]
        xy=[int(cue[1]), int(cue[2])] if cue[1] is not None else None
        matches=[row for row in remaining if norm(details[row["id"]][3]["nom_pnj"]) in norm(actor)
                 and (xy is None or details[row["id"]][3]["position"]==xy)]
        anchors={(details[row["id"]][3]["carte"],details[row["id"]][3]["pnj"]) for row in matches}
        if len(anchors)>1:
            raise ValueError("Plusieurs interlocuteurs possibles sur une même action")
        if matches:
            row=matches[0]
            remaining.remove(row)
            ordered.append(row)
    if remaining or not ordered or ordered[-1]["id"]!=objectives[-1]["id"]:
        raise ValueError("Ordre des dialogues de référence non ancré")
    return ordered


def condition(raw):
    # BT=1 is the unconditional boolean recognised by Atlas quest_catalog.
    rule=re.sub(r"\s+","",raw or "")
    if rule=="BT=1": rule=""
    parsed=ENGINE["simple_rules"](rule)
    if parsed is None:
        raise ValueError(f"Critère non simulé : {raw}")
    parents,level,premium=parsed
    return parents,RouteCondition(min_level=level or None,
                                  required_flags=frozenset({"abonné"} if premium else set()))


def proof_preparation(quest,lines,details):
    """Only allow authored stock headings corroborated by the full native object rows."""
    headings=[line for line in lines if line.lower().startswith("à préparer")]
    if not headings:
        return
    expected=Counter()
    names={}
    keys=set()
    for _,_,_,row in details.values():
        if "objet" in row:
            identity=row["objet"]
            normalized=EXT["_normalize"](row["nom_objet"])
            if normalized in names and names[normalized]!=identity:
                raise ValueError(f"{quest}: noms d’objets pouvant se confondre")
            names[normalized]=identity
            keys.add(identity)
    declared=Counter()
    for line in headings:
        if not line.startswith("À préparer : "):
            raise ValueError(f"{quest}: contexte de préparation non simulé")
        for token in line.removeprefix("À préparer : ").removesuffix(".").split(" · "):
            match=re.fullmatch(r"([1-9]\d*)\s*×\s*(.+)",token)
            if not match or (identity:=names.get(EXT["_normalize"](match[2]))) is None:
                raise ValueError(f"{quest}: objet de préparation non recoupé")
            declared[identity]+=int(match[1])
    spent=Counter()
    for _,_,_,row in details.values():
        if "objet" not in row:
            continue
        i=row["objet"]
        expected[i]=max(expected[i],spent[i]+row["quantite"])
        if row["usage_objet"]=="donner":
            spent[i]+=row["quantite"]
    if set(declared)!=keys or expected!=declared:
        raise ValueError(f"{quest}: quantités de préparation en conflit ou incomplètes")


def compile_actions(plan,quest_ids,data,fr,*,prefix=False):
    rows=[(i,r) for i,r in enumerate(plan["etapes"]) if r["quete"] in quest_ids]
    if not rows or len(rows)!=len(quest_ids) or len({r["quete"] for _,r in rows})!=len(rows):
        raise ValueError("Quête absente ou répétée dans le profil")
    if len({r.get("zone") for _,r in rows})!=1:
        raise ValueError("Un bloc de preuve ne doit pas traverser plusieurs zones")
    actions,metadata=[],{}
    for rank,card in rows:
        q=card["quete"]; native=data["quests"].get(q,{})
        lines=card["actions_locales"]
        zone=card.get("zone")
        if not zone or any(UNSIMULATED.search(line) for line in lines):
            raise ValueError(f"{q}: conditions de préparation ou accès non simulés")
        if prefix:
            start,objectives,cutoff=EXT["extract_action_chain"](data,q,prefix=True)
        else:
            start,objectives=EXT["extract_action_chain"](data,q)
            cutoff=None
        start_map,npc=start
        if EXT["_normalize"](local_name(fr,data["quests"],q))!=EXT["_normalize"](card["nom"]):
            raise ValueError(f"{q}: titre de la fiche différent du client")
        starter=local_name(fr,data["npcs"],npc)
        loc,world=native_place(data,start_map,zone)
        native_parents,availability=condition(native.get("startCriterion"))
        parents=set(native_parents)
        parents|=set(card.get("prerequis",[]))|set(card.get("ordre_avant",[]))
        for extra in card.get("conditions_a_verifier",[]):
            refs,gate=condition(extra)
            parents|=refs
            if ((gate.min_level or 0)>(availability.min_level or 0)
                    or not gate.required_flags<=availability.required_flags):
                raise ValueError(f"{q}: condition éditoriale différente du client")
        if cutoff:
            # A partial plan is useful here only as a witnessed continuation on
            # the same stop. Never send the player on a detour for an unplanned quest.
            if rank!=rows[-1][0] or not any(a.completes_quest and a.quest_id in native_parents
                                           and a.location.map_id==start_map for a in actions):
                raise ValueError(f"{q}: portion sans raccord final prouvé sur la même carte")
        id_start=f"{q}:prise"
        title=card["nom"]
        actions.append(RouteAction(action_id=id_start,quest_id=q,title=f"Prendre « {title} » auprès de {starter}",
                                    kind="start",location=loc,quest_order=rank,objective_order=-1,
                                    prerequisites_quests=frozenset(parents),condition=availability,
                                    requires_active_quest=False,activates_quest=True))
        metadata[id_start]={"phase":"prise","carte":start_map,"monde":world,"position":[loc.x,loc.y],
                            "pnj":npc,"nom_pnj":starter,"condition":native.get("startCriterion"),
                            "prerequis":sorted(parents)}
        if cutoff:
            metadata[id_start]["limite_portion"]=cutoff|{"titre":title,"quete":q}
        details={row["id"]:objective_info(data,fr,row,zone) for row in objectives}
        proof_preparation(q,lines,details)
        if cutoff is None and (not objectives or objectives[-1]["typeId"] not in (1,2,3,9)):
            raise ValueError(f"{q}: pas de rendu explicite, ne pas déduire une fin de combat")
        if not cutoff:
            objectives=chronological_dialogues(objectives,details,lines)
        previous=id_start
        for i,row in enumerate(objectives):
            oid=row["id"]
            kind,label,location,origin=details[oid]
            last=cutoff is None and i==len(objectives)-1
            id_action=f"{q}:objectif:{oid}"
            phase="rendu" if last else "objectif"
            items=(ItemRequirement(item_id=origin["objet"],name=origin["nom_objet"],
                                   quantity=origin["quantite"],preparation=False),) if kind=="item" else ()
            actions.append(RouteAction(action_id=id_action,quest_id=q,title=f"« {title} » : {label}",
                                        kind="turn_in" if last else kind,location=location,
                                        quest_order=rank,objective_order=i,objective_id=oid,
                                        prerequisites_actions=frozenset({previous}),completes_quest=last,
                                        item_requirements=items,
                                        monster_ids=frozenset({origin["monstre"]} if kind=="combat" else set())))
            metadata[id_action]=origin|{"phase":phase,"objectif":oid,"type":row["typeId"]}
            previous=id_action
    return actions,metadata


def audit_sequence(seq,reference,profile,completed,expected_active=()):
    if Counter(x.action_id for x in seq)!=Counter(x.action_id for x in reference):
        raise ValueError("Le moteur n’a pas placé exactement les mêmes actions")
    known=set(completed); active=set(); done=set()
    for a in seq:
        if (not a.condition.matches(profile) or not a.prerequisites_quests<=known
                or not a.prerequisites_actions<=done):
            raise ValueError(f"Condition ou ordre empêchant l’action {a.action_id}")
        if a.is_start:
            if a.quest_id in known or a.quest_id in active:
                raise ValueError(f"Seconde prise de {a.quest_id}")
            active.add(a.quest_id)
        elif a.quest_id not in active:
            raise ValueError(f"Quête non active pour {a.action_id}")
        if a.completes_quest:
            if a.kind!="turn_in":
                raise ValueError("Une action non-rendu ne termine pas le bloc validé")
            active.remove(a.quest_id)
            known.add(a.quest_id)
        done.add(a.action_id)
    if active!=set(expected_active):
        raise ValueError("Statut actif ou terminé différent de la portion prévue")


def map_changes(seq,origin,exit_point):
    points=[origin.map_id,*(a.location.map_id for a in seq),exit_point.map_id]
    return sum(a!=b for a,b in zip(points,points[1:]))


class StockInsuffisant(ValueError):
    def __init__(self,point):
        self.point=point
        super().__init__(f"Stock insuffisant pour {point['nom_objet']} : {point['stock_avant']} sur {point['quantite']}")


def stock_scenario(entries):
    out={}
    for entry in entries:
        match=re.fullmatch(r"([1-9]\d*)=([1-9]\d*)",entry)
        if not match or int(match[1]) in out:
            raise ValueError("Stock attendu sous forme ID=quantité, sans répétition")
        out[int(match[1])]=int(match[2])
    return out


def audit_inventory(seq,evidence,stock):
    """Replay exact shown/consumed stock checkpoints without granting items."""
    if any(type(i) is not int or i<=0 or type(n) is not int or n<0 for i,n in (stock or {}).items()):
        raise ValueError("Stock initial invalide")
    remaining=Counter(stock or {})
    log=[]
    for a in seq:
        origin=evidence[a.action_id]
        if a.kind == "craft":
            ingredients=origin.get("ingrédients", ())
            produced=origin.get("production")
            expected=tuple((x["objet"],x["quantite"]) for x in ingredients)
            if (not ingredients or not isinstance(produced,dict) or not a.requires_active_quest
                    or a.completes_quest or origin.get("carte")!=a.location.map_id
                    or len({i for i,_ in expected})!=len(expected)
                    or tuple((x.item_id,x.quantity) for x in a.item_requirements)!=expected):
                raise ValueError("Fabrication ou consommation non recoupée")
            if (any(type(i) is not int or i<=0 or type(n) is not int or n<=0 for i,n in expected)
                    or type(produced.get("objet")) is not int or produced["objet"]<=0
                    or type(produced.get("quantite")) is not int or produced["quantite"]!=1
                    or produced["objet"] in {i for i,_ in expected}):
                raise ValueError("Ressource ou résultat de fabrication ambigu")
            # Atomically check every ingredient before consuming any of them.
            for item in ingredients:
                i,n=item["objet"],item["quantite"]
                if remaining[i]<n:
                    raise StockInsuffisant(item|dict(action=a.action_id,carte=origin["carte"],
                                                     usage_objet="fabriquer",stock_avant=remaining[i]))
            for item in ingredients:
                i,n=item["objet"],item["quantite"]
                before=remaining[i]
                remaining[i]-=n
                log.append(item|dict(action=a.action_id,carte=origin["carte"],
                                     usage_objet="fabriquer",stock_avant=before,stock_après=remaining[i]))
            i=produced["objet"]
            before=remaining[i]
            remaining[i]+=produced["quantite"]
            log.append(produced|dict(action=a.action_id,carte=origin["carte"],
                                     usage_objet="produire",stock_avant=before,stock_après=remaining[i]))
            continue
        if "objet" not in origin:
            if a.item_requirements:
                raise ValueError("Objet sans ancre exacte")
            continue
        identity,qty,mode=(origin[k] for k in ("objet","quantite","usage_objet"))
        if mode not in {"montrer","donner"} or type(qty) is not int or qty<=0:
            raise ValueError("Usage d’objet non simulé")
        if len(a.item_requirements)!=1 or (a.item_requirements[0].item_id,a.item_requirements[0].quantity)!=(identity,qty):
            raise ValueError("Objet natif différent de l’action")
        point={k:origin[k] for k in ("objet","nom_objet","quantite","usage_objet","carte")}
        point.update(action=a.action_id,stock_avant=remaining[identity])
        if remaining[identity]<qty:
            raise StockInsuffisant(point)
        if mode=="donner":
            remaining[identity]-=qty
        log.append(point|{"stock_après":remaining[identity]})
    return log,dict(sorted(remaining.items()))


def order_actions(plan,quest_ids,data,fr,level,premium=False,completed=(),stock=None,*,prefix=False):
    quest_ids=frozenset(quest_ids)
    actions,evidence=compile_actions(plan,quest_ids,data,fr,prefix=prefix)
    held=[e["limite_portion"] for e in evidence.values() if "limite_portion" in e]
    leave_active={e["quete"] for e in held}
    player=RouteProfile(level=level,flags=frozenset({"abonné"} if premium else set()))
    audit_sequence(actions,actions,player,completed,leave_active)
    baseline_inventory,baseline_rest=audit_inventory(actions,evidence,stock)
    origin=actions[0].location; border=actions[-1].location
    engine=AdventureRouteEngine(actions)
    result=engine.plan(player,RouteProgress(completed_quest_ids=set(completed),owned_items=dict(stock or {})),start_location=origin)
    after=[action for step in result.steps for action in step.actions]
    audit_sequence(after,actions,player,completed,leave_active)
    if (result.final_progress.active_quest_ids!=leave_active
            or result.final_progress.completed_quest_ids!=set(completed)|(quest_ids-leave_active)):
        raise ValueError("Le moteur a attribué une fin de quête non prouvée")
    if result.blocked:
        raise ValueError("Actions bloquées : "+str(result.blocked))
    before_count=map_changes(actions,origin,border)
    after_count=map_changes(after,origin,border)
    blocked_stock=None
    try:
        next_inventory,next_rest=audit_inventory(after,evidence,stock)
    except StockInsuffisant as exc:
        blocked_stock=exc.point
    # Keep an honest bound even when the native heuristic chooses a poor last stop.
    improved=after_count<before_count and blocked_stock is None
    choice=after if improved else actions
    inventory=dict(stock_initial=dict(sorted((stock or {}).items())),
                   passages_objets=next_inventory if improved else baseline_inventory,
                   stock_final=next_rest if improved else baseline_rest,
                   proposition_refusée_stock=blocked_stock)
    payload=dict(quetes=sorted(quest_ids),niveau=level,prerequis_deja_termines=sorted(completed),
                actions=len(actions),origine=origin.map_id,
                sortie_commune=border.map_id,passages_avant=before_count,
                passages_proposition=after_count,passages_retenus=after_count if improved else before_count,
                gain_retenu=improved,inventaire=inventory,
                raccord_sortie={"carte":border.map_id,"position":[border.x,border.y],
                                "nécessaire":choice[-1].location.map_id!=border.map_id},
                actions_identiques=True,combats=sum(x.kind=="combat" for x in actions),
                taches_avant=[x.action_id for x in actions],taches_calculees=[x.action_id for x in after],
                taches_retenues=[x.action_id for x in choice],
                actions_detail={x.action_id:evidence[x.action_id]|{"texte":x.title} for x in actions},
                haltes_calculees=[dict(carte=step.location.map_id,quetes=list(step.quest_ids),
                                      actions=[x.action_id for x in step.actions],texte=format_route_step(step))
                                  for step in result.steps])
    if held:
        payload.update(à_reprendre_au_journal=held,quêtes_terminées=sorted(quest_ids-leave_active),
                       quêtes_restées_actives=sorted(leave_active))
    return payload


def review_cards(result,*,inventory_only=False,prefix_only=False):
    """Render a successful, isolated proposal in Atlas' existing read-only reader."""
    proof_only=(inventory_only and result.get("inventaire",{}).get("passages_objets")
                and result.get("taches_calculees")==result.get("taches_retenues"))
    partial_proof=(prefix_only and result.get("à_reprendre_au_journal")
                   and result.get("taches_calculees")==result.get("taches_retenues"))
    if not result.get("gain_retenu") and not (proof_only or partial_proof):
        raise ValueError("Aucune proposition plus courte à afficher")
    evidence=result["actions_detail"]
    phase={"prise":"Prise","objectif":"Objectif","rendu":"Rendu"}
    cards=[]
    step_seq=[ident for stop in result["haltes_calculees"] for ident in stop["actions"]]
    if step_seq!=result["taches_retenues"] or len(set(step_seq))!=len(step_seq):
        raise ValueError("Étapes à afficher différentes du calcul retenu")
    for stop in result["haltes_calculees"]:
        steps=[evidence[i] for i in stop["actions"]]
        if not steps or any(x["carte"]!=stop["carte"] for x in steps):
            raise ValueError("Halte calculée sans carte commune")
        x,y=steps[0]["position"]
        rows=[f"{phase[row['phase']]} · {row['texte']}" for row in steps]
        cards.append((f"Halte {len(cards)+1} [{x}, {y}]",rows))
    if result["raccord_sortie"]["nécessaire"]:
        x,y=result["raccord_sortie"]["position"]
        cards.append(("Raccord au parcours de référence",
                      [f"Reprends au dernier arrêt de la séquence de référence [{x}, {y}]."]))
    if result.get("à_reprendre_au_journal"):
        cards.append(("Arrêt du calcul · suite au journal",[
            f"« {item['titre']} » reste active. La carte d’un objectif suivant n’est pas confirmée : poursuis avec le journal."
            for item in result["à_reprendre_au_journal"]]))
    reader=[]
    for i,(title,lines) in enumerate(cards,1):
        key=f"calcul-actions-{i}"
        reader.append({"source_step_id":key,"manual_stage_id":key,"manual_title":title,
                       "manual_source":True,"manual_review_only":True,
                       "manual_chapter_label":"Inventaire vérifié · scénario local" if inventory_only else "Ordre calculé · aperçu local",
                       "manual_sections":{"now":[{"kind":"action","text":line} for line in lines]},
                       "hard_runtime_gates":[],"manual_quest_ids":[],
                       "manual_runtime_metadata":{"source_step":{"actions":[]}}})
    return tuple(reader)


def automatic_dialogue_blocks(plan, data, baseline, geographic, fr, links, walk,
                              journal_lines, *, maximum=3):
    """Produce disjoint, guarded action itineraries using the existing planner.

    This first automatic pass admits only fully corroborated, simple dialogue
    journals. It neither changes quest-card order nor assumes player progress.
    """
    from functools import lru_cache

    if not 2 <= maximum <= 3:
        raise ValueError("Fenêtre d’actions hors limites (2–3)")
    rows = plan["etapes"]
    rank = {r["quete"]: i for i, r in enumerate(rows)}
    if len(rank) != len(rows):
        raise ValueError("Quête dupliquée dans le profil")
    limits = Counter()
    blocked = ("bloc_actif", "pause_de_journal", "enchaînement_mécanisme",
               "préparation_de_succès", "choix_branche_terminer", "succes_donjons",
               "a_verifier", "prerequis_textuels_a_relire")
    dungeon_maps = {m for d in data["dungeons"].values()
                    for m in (*d.get("mapIds", ()), d.get("entranceMapId"), d.get("exitMapId"))}
    packed = {q for b in plan.get("blocs_de_récompense", ())
              for q in (*b["ordre"], b["quête_repère"])}

    def eligible(card):
        q = card["quete"]
        if q in packed or any(card.get(k) for k in blocked) or not card.get("zone"):
            return None
        raw = data["quests"].get(q, {})
        old = baseline["quests"].get(q, {})
        geo = geographic["quêtes"].get(q, {})
        if (not raw or not old or raw.get("isEvent") or old.get("isEvent")
                or raw.get("repeatType") or old.get("repeatType")
                or any(raw.get(k) != old.get(k) for k in ("startCriterion", "startPosition", "stepIds"))
                or not geo.get("journal_relié") or not geo.get("départ_unique")):
            return None
        expected = journal_lines(q)
        lines = card["actions_locales"]
        if not expected or len(lines) < len(expected) or lines[-len(expected):] != expected:
            return None
        if any(not line.startswith(("Zone :", "Départ déclaré :"))
               for line in lines[:-len(expected)]):
            return None
        try:
            parents, gate = condition(raw.get("startCriterion"))
            parents |= set(card.get("prerequis", ())) | set(card.get("ordre_avant", ()))
            for extra in card.get("conditions_a_verifier", ()):
                refs, extra_gate = condition(extra)
                if ((extra_gate.min_level or 0) > (gate.min_level or 0)
                        or not extra_gate.required_flags <= gate.required_flags):
                    return None
                parents |= refs
        except ValueError:
            return None
        if not parents <= rank.keys():
            return None
        start, = geo["départs"]
        mids = [start["carte"]]
        phases = geo["phases"]
        if not 1 <= len(phases) <= 5 or [p["étape"] for p in phases] != raw.get("stepIds"):
            return None
        for phase in phases:
            sid = phase["étape"]
            step = data["queststeps"].get(sid, {})
            prior = baseline["quest_steps"].get(sid, {})
            actions = phase["actions"]
            if (len(actions) != 1 or step.get("questId") != q or prior.get("questId") != q
                    or step.get("objectiveIds") != prior.get("objectiveIds")):
                return None
            a, = actions
            oid = a["objectif"]
            obj = data["questobjectives"].get(oid, {})
            if (step.get("objectiveIds") != [oid] or obj.get("stepId") != sid
                    or obj != baseline["quest_objectives"].get(oid)
                    or obj.get("typeId") not in (1, 9) or a.get("genre") != "dialogue"
                    or not a.get("lieu") or not a.get("pnj")
                    or obj.get("parameters", {}).get("dungeonOnly") != 0
                    or obj.get("parameters", {}).get("numParams") != 1):
                return None
            mids.append(a["lieu"]["carte"])
        places = [ENGINE["place"](data["mapsinformation"], m) for m in mids]
        if (set(mids) & dungeon_maps or any(p is None or p.world <= 0 for p in places)
                or len({p.world for p in places}) != 1):
            return None
        return parents, gate, set(mids), places[0].world

    @lru_cache(maxsize=128)
    def distances(mid):
        found = {mid: 0}
        for dest, parent in walk(links, mid).items():
            if parent is not None:
                found[dest] = found[parent] + 1
        return found

    @lru_cache(maxsize=4096)
    def leg(a, b):
        start, end = (ENGINE["place"](data["mapsinformation"], m) for m in (a, b))
        bound = ENGINE["cost"](start, end)
        if bound is None:
            return None
        actual = 0 if a == b else distances(a).get(b)
        return (bound, actual) if actual is not None and actual >= bound else None

    def measure(result, key):
        mids = [result["origine"], *(result["actions_detail"][a]["carte"] for a in result[key]),
                result["sortie_commune"]]
        legs = [leg(a, b) for a, b in zip(mids, mids[1:])]
        if any(v is None for v in legs):
            return None
        return tuple(sum(v[i] for v in legs) for i in range(2))

    candidates = [eligible(card) for card in rows]
    blocks = []
    i = 0
    while i < len(rows) - 1:
        options = []
        for size in range(2, min(maximum, len(rows) - i) + 1):
            window = rows[i:i + size]
            facts = candidates[i:i + size]
            if any(f is None for f in facts):
                break
            if len({c["zone"] for c in window}) != 1 or len({f[3] for f in facts}) != 1:
                break
            parents = set().union(*(f[0] for f in facts))
            if any(rank[p] >= i for p in parents):
                limits["préalable_dans_ou_après_le_bloc"] += 1
                continue
            first_gate = facts[0][1]
            level = max(plan["niveau_depart"], first_gate.min_level or 1)
            if any((f[1].min_level or 1) > level or not f[1].required_flags <= first_gate.required_flags
                   for f in facts):
                limits["palier_ou_abonnement_non_acquis"] += 1
                continue
            if not any(a[2] & b[2] for n, a in enumerate(facts) for b in facts[n+1:]):
                continue
            ids = [r["quete"] for r in window]
            limits["fenêtres_calculées"] += 1
            try:
                result = order_actions({**plan, "etapes": window}, ids, data, fr, level,
                                       "abonné" in first_gate.required_flags, parents)
            except ValueError:
                limits["actions_non_simulables"] += 1
                continue
            if not result["gain_retenu"]:
                continue
            before, after = (measure(result, k) for k in ("taches_avant", "taches_retenues"))
            if before is None or after is None or after[1] >= before[0]:
                limits["gain_cardinal_non_démontré"] += 1
                continue
            gain = before[0] - after[1]
            proposal = dict(premiere_fiche=i + 1, derniere_fiche=i + size, quêtes=ids,
                            niveau_minimum_du_scénario=level, abonnement_requis="abonné" in first_gate.required_flags,
                            prérequis_à_confirmer=sorted(parents), ancien_minimum_cardinal=before[0],
                            ancien_chemin_documenté=before[1], nouveau_chemin_documenté=after[1],
                            actions=result, lecture=list(review_cards(result)), accès_serveur_non_vérifié=True)
            options.append((gain, size, proposal))
        if options:
            _, size, selected = max(options, key=lambda x: x[:2])
            blocks.append(selected)
            i += size
        else:
            i += 1
    return dict(blocs=blocks, limites=dict(limits),
                fiches_couvertes=sum(len(b["quêtes"]) for b in blocks),
                actions_ordonnées=sum(b["actions"]["actions"] for b in blocks),
                gain_cardinal_minimum=sum(b["ancien_minimum_cardinal"] - b["nouveau_chemin_documenté"] for b in blocks),
                lecteur_modifié=False, temps_mesuré=False)


def main():
    parser=ArgumentParser(description=__doc__)
    for name in ("stable","routes","sortie"):
        parser.add_argument("--"+name,type=Path,required=True)
    parser.add_argument("--quetes",type=int,nargs="+",required=True)
    parser.add_argument("--niveau",type=int,required=True)
    parser.add_argument("--deja-terminees",type=int,nargs="*",default=[])
    parser.add_argument("--profil",choices=("succes","dofus","les-deux"),default="les-deux")
    parser.add_argument("--abonne",action="store_true")
    parser.add_argument("--stock",action="append",default=[],metavar="ID=QUANTITÉ")
    parser.add_argument("--portions",action="store_true",help="Autoriser une suite partielle, sans jamais la marquer terminée")
    args=parser.parse_args()
    if not 1<=args.niveau<=200 or len(args.quetes)!=len(set(args.quetes)):
        parser.error("Niveau ou liste de quêtes invalide")
    if args.sortie.exists():
        parser.error("Choisir un nouveau fichier de rapport")
    data,hashes=BASE["tables"](args.stable,TABLES)
    if sha1((args.stable/"fr.bin").read_bytes()).hexdigest()!="341cd2328d5e86a42bcfc8571b6d80117234acee":
        raise ValueError("Bundle de localisation incorrect")
    fr=LOAD(args.stable/"fr-unity.json")
    profiles=("succes","dofus") if args.profil=="les-deux" else (args.profil,)
    report=dict(source=hashes,definition="Changements entre cartes d’actions documentées, à entrée et sortie communes ; ni distance de marche ni temps.",profils={})
    for profile in profiles:
        plan=LOAD(args.routes/(profile+".json"))
        report["profils"][profile]=order_actions(plan,set(args.quetes),data,fr,args.niveau,args.abonne,args.deja_terminees,
                                               stock_scenario(args.stock),prefix=args.portions)
    args.sortie.write_bytes(ENCODE(report))
    for k,r in report["profils"].items():
        print(k,{a:r[a] for a in ("actions","combats","passages_avant","passages_proposition","passages_retenus","gain_retenu")})


if __name__=="__main__":
    main()

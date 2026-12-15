#!/usr/bin/env python3
"""Feed a reviewed extract of quest actions to Atlas' native itinerary engine."""
from argparse import ArgumentParser
from collections import Counter
from hashlib import sha1
from pathlib import Path
import re
import runpy
from functools import lru_cache

from app.core.doduda_rows import array_rows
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


def map_visits(seq, origin, exit_point):
    """Count stops on exact action maps, including the fixed entry and exit.

    Consecutive actions on the same map are one visit. A return after leaving
    that map is another visit; equal coordinates never identify two maps.
    Intermediate walking maps are not action stops and are not counted.
    """
    from itertools import groupby

    points = [origin.map_id, *(a.location.map_id for a in seq), exit_point.map_id]
    if any(type(mid) is not int or mid <= 0 for mid in points):
        raise ValueError("Visite sur une carte non identifiée")
    counts = Counter(mid for mid, _ in groupby(points))
    return dict(total=sum(counts.values()), distinctes=len(counts),
                revisites=sum(n-1 for n in counts.values()), par_carte=dict(sorted(counts.items())))


def map_changes(seq,origin,exit_point):
    return map_visits(seq,origin,exit_point)["total"]-1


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


def minimum_initial_stock(actions, evidence):
    """Stock required at entry; showing is reusable, giving consumes."""
    spent, needed = Counter(), Counter()
    for action in actions:
        row = evidence[action.action_id]
        if 'objet' not in row:
            if action.item_requirements:
                raise ValueError('Objet sans preuve native')
            continue
        item, qty, mode = (row[k] for k in ('objet', 'quantite', 'usage_objet'))
        if type(item) is not int or item <= 0 or type(qty) is not int or qty <= 0 or mode not in ('montrer', 'donner'):
            raise ValueError('Stock automatique non simulable')
        needed[item] = max(needed[item], spent[item] + qty)
        if mode == 'donner':
            spent[item] += qty
    return dict(sorted(needed.items()))


def combat_key(action, evidence):
    row = evidence[action.action_id]
    if action.kind == 'combat' and row.get('type') == 6 and all(
            type(row.get(k)) is int and row[k] > 0 for k in ('monstre', 'carte', 'quantite')):
        return row['carte'], row['monstre']
    return None


def shared_combat_groups(actions, evidence):
    """Group contiguous, already active goals only; never grant a combat result."""
    groups = []
    i = 0
    while i < len(actions):
        first = actions[i]
        key = combat_key(first, evidence)
        group, seen = [first], {first.quest_id}
        j = i + 1
        while key and j < len(actions) and combat_key(actions[j], evidence) == key and actions[j].quest_id not in seen:
            group.append(actions[j])
            seen.add(actions[j].quest_id)
            j += 1
        if len(group) > 1:
            groups.append(dict(carte=key[0], monstre=key[1], actions=[a.action_id for a in group],
                               quêtes=[a.quest_id for a in group],
                               quantité=max(evidence[a.action_id]['quantite'] for a in group),
                               validation_en_jeu_requise=True))
        i = j
    return groups


def cardinal_measure(actions, origin, border, leg):
    maps = [origin.map_id, *(a.location.map_id for a in actions), border.map_id]
    edges = [(0,0) if a==b else leg(a, b) for a, b in zip(maps, maps[1:])]
    if any(v is None for v in edges):
        return None
    return tuple(sum(v[i] for v in edges) for i in range(2))


EXACT_ACTION_CHAINS = 4
EXACT_CURSOR_BUDGET = 7**4
MAX_ACTION_CHAINS = 24
MAX_CHAIN_ACTIONS = 12
MAX_BLOCK_ACTIONS = 144
WIDE_BEAM_WIDTH = 32
MAX_WIDE_WINDOWS = 64


def exact_action_search(lengths):
    """Use the exact search only within the historical cursor-state budget."""
    from math import prod

    lengths = tuple(lengths)
    return len(lengths) <= EXACT_ACTION_CHAINS and prod(n+1 for n in lengths) <= EXACT_CURSOR_BUDGET


def best_cardinal_sequence(actions, evidence, stock, completed, leg):
    """Bounded interleaving: visits first, walking evidence second.

    Small cursor spaces use the exact search. Larger windows use a deterministic
    beam and keep a feasible reference incumbent; no optimality claim there.

    An unindexed connection may only be reused in its original direction
    from the complete reference itinerary. It is not a new walking proof.
    The historical function name is retained for existing developer callers.
    """
    from functools import lru_cache

    chains_by_quest = {}
    for i, action in enumerate(actions):
        chains_by_quest.setdefault(action.quest_id, []).append(i)
    chains = list(chains_by_quest.values())
    if (not 2 <= len(chains) <= MAX_ACTION_CHAINS or len(actions)>MAX_BLOCK_ACTIONS
            or any(not 2 <= len(c) <= MAX_CHAIN_ACTIONS for c in chains)):
        raise ValueError('Bloc d’actions hors limites')
    exact = exact_action_search(map(len,chains))
    for chain in chains:
        if (not actions[chain[0]].is_start or not actions[chain[-1]].completes_quest
                or any(actions[i].is_start for i in chain[1:])
                or any(actions[i].completes_quest for i in chain[:-1])
                or any(actions[i].completion_group or actions[i].prerequisite_quest_alternatives for i in chain)):
            raise ValueError('Chaîne d’actions non prise en charge')
    ends = tuple(map(len, chains))
    completed = frozenset(completed)
    origin, border = actions[0].location.map_id, actions[-1].location.map_id
    reference_maps = [origin, *(a.location.map_id for a in actions), border]
    if any(type(mid) is not int or mid <= 0 for mid in reference_maps):
        raise ValueError("Carte d’action non identifiée")
    reference_legs = set(zip(reference_maps, reference_maps[1:]))

    @lru_cache(maxsize=None)
    def transition(a, b):
        if a == b:
            return 0, 0, 0
        edge = leg(a, b)
        if edge is not None:
            return 1, 0, edge[1]
        if (a, b) in reference_legs:
            return 1, 1, 0
        return None

    by_index = [evidence[a.action_id] for a in actions]
    keys = [combat_key(a, evidence) for a in actions]
    # The cursor vector completely determines completed actions and consumed stock.
    @lru_cache(maxsize=4096 if exact else 512)
    def state(cursors):
        done, known, spent = set(), set(completed), Counter()
        for chain, n in zip(chains, cursors):
            for i in chain[:n]:
                done.add(actions[i].action_id)
                if by_index[i].get('usage_objet') == 'donner':
                    spent[by_index[i]['objet']] += by_index[i]['quantite']
            if n == len(chain):
                known.add(actions[chain[0]].quest_id)
        return done, known, spent

    def extensions(cursors, last):
        current = origin if last < 0 else actions[last].location.map_id
        done, known, spent = state(cursors)
        for k, (chain, n) in enumerate(zip(chains, cursors)):
            if n == len(chain):
                continue
            i = chain[n]
            action, row = actions[i], by_index[i]
            if not action.prerequisites_actions <= done or not action.prerequisites_quests <= known:
                continue
            if 'objet' in row and stock.get(row['objet'], 0) < spent[row['objet']] + row['quantite']:
                continue
            edge = transition(current, action.location.map_id)
            if edge is None:
                continue
            nxt = cursors[:k] + (n + 1,) + cursors[k + 1:]
            shared = int(last >= 0 and keys[i] is not None and keys[i] == keys[last]
                         and action.quest_id != actions[last].quest_id)
            yield nxt, i, (*edge, -shared)

    def cost_add(a, b):
        return tuple(x+y for x,y in zip(a,b,strict=True))

    def finish(last):
        edge = transition(actions[last].location.map_id, border)
        return (*edge, 0) if edge is not None else None

    zero = (0,) * len(chains)
    if not exact:
        # Keep a complete, replayed reference as incumbent. A truncated
        # frontier cannot make a partial sequence look like a valid solution.
        current, last, cost = zero, -1, (0,0,0,0)
        incumbent = None
        for expected in range(len(actions)):
            step = next((v for v in extensions(current,last) if v[1]==expected),None)
            if step is None:
                break
            current,last,delta = step
            cost = cost_add(cost,delta)
        else:
            if current == ends and (edge := finish(last)) is not None:
                incumbent = cost_add(cost,edge),tuple(range(len(actions)))

        # A lower bound on future visits is the count of distinct pending
        # action maps (plus the fixed exit), excluding the current map.
        # This is not a distance estimate and never merges equal coordinates.
        bits = {mid:1<<n for n,mid in enumerate(sorted(set(reference_maps)))}
        suffixes = []
        for chain in chains:
            suffix = [0]*(len(chain)+1)
            for n in range(len(chain)-1,-1,-1):
                suffix[n] = suffix[n+1] | bits[actions[chain[n]].location.map_id]
            suffixes.append(suffix)

        @lru_cache(maxsize=512)
        def pending_maps(cursors):
            mask = bits[border]
            for suffix,n in zip(suffixes,cursors,strict=True):
                mask |= suffix[n]
            return mask

        def lower_bound(cursors,last,cost):
            current = origin if last < 0 else actions[last].location.map_id
            return cost[0]+(pending_maps(cursors) & ~bits[current]).bit_count()

        from heapq import nsmallest

        frontier = {(zero,-1):((0,0,0,0),())}
        for _ in range(len(actions)):
            following = {}
            for (cursors,last),(cost,path) in frontier.items():
                for nxt,i,delta in extensions(cursors,last):
                    combined = cost_add(cost,delta)
                    if incumbent is not None and lower_bound(nxt,i,combined)>incumbent[0][0]:
                        continue
                    key = nxt,i
                    proposal = combined,(*path,i)
                    if key not in following or proposal<following[key]:
                        following[key] = proposal
            if not following:
                break
            def rank(entry):
                (cursors,last),(cost,path)=entry
                return lower_bound(cursors,last,cost),cost,path
            frontier = dict(nsmallest(WIDE_BEAM_WIDTH,following.items(),key=rank))
        else:
            for (cursors,last),(cost,path) in frontier.items():
                if cursors == ends and (edge := finish(last)) is not None:
                    proposal = cost_add(cost,edge),path
                    if incumbent is None or proposal<incumbent:
                        incumbent = proposal
        return [actions[i] for i in incumbent[1]] if incumbent is not None else None

    @lru_cache(maxsize=None)
    def visit(cursors,last):
        if cursors == ends:
            edge = finish(last)
            return (edge,()) if edge is not None else None
        best = None
        for nxt,i,delta in extensions(cursors,last):
            tail = visit(nxt,i)
            if tail is None:
                continue
            candidate = cost_add(delta,tail[0]),(i,*tail[1])
            if best is None or candidate<best:
                best = candidate
        return best

    best = visit(zero,-1)
    return [actions[i] for i in best[1]] if best is not None else None


def select_disjoint_blocks(options):
    """Maximise summed avoided revisits over non-overlapping fixed-endpoint windows."""
    n = len(options)
    scores = [(0, 0, 0)] * (n + 1)
    choices = [None] * n
    for i in range(n - 1, -1, -1):
        scores[i] = scores[i + 1]
        for gain, size, proposal in options[i]:
            if not 2 <= size <= n - i or gain <= 0:
                raise ValueError('Fenêtre de gain invalide')
            score = (gain + scores[i + size][0], size + scores[i + size][1], scores[i+size][2]-1)
            if score > scores[i]:
                scores[i], choices[i] = score, (size, proposal)
    selected, i = [], 0
    while i < n:
        if choices[i] is None:
            i += 1
        else:
            size, proposal = choices[i]
            selected.append(proposal)
            i += size
    return selected


def order_actions(plan,quest_ids,data,fr,level,premium=False,completed=(),stock=None,*,prefix=False,
                  walking_leg=None):
    quest_ids=frozenset(quest_ids)
    actions,evidence=compile_actions(plan,quest_ids,data,fr,prefix=prefix)
    held=[e["limite_portion"] for e in evidence.values() if "limite_portion" in e]
    leave_active={e["quete"] for e in held}
    player=RouteProfile(level=level,flags=frozenset({"abonné"} if premium else set()))
    audit_sequence(actions,actions,player,completed,leave_active)
    prepare_stock = walking_leg is not None and stock is None
    if prepare_stock:
        stock = minimum_initial_stock(actions,evidence)
    baseline_inventory,baseline_rest=audit_inventory(actions,evidence,stock)
    origin=actions[0].location; border=actions[-1].location
    engine=AdventureRouteEngine(actions)
    if walking_leg is None:
        result=engine.plan(player,RouteProgress(completed_quest_ids=set(completed),owned_items=dict(stock or {})),start_location=origin)
        after=[action for step in result.steps for action in step.actions]
        if (result.final_progress.active_quest_ids!=leave_active
                or result.final_progress.completed_quest_ids!=set(completed)|(quest_ids-leave_active)):
            raise ValueError("Le moteur a attribué une fin de quête non prouvée")
        if result.blocked:
            raise ValueError("Actions bloquées : "+str(result.blocked))
        halts=[dict(carte=step.location.map_id,quetes=list(step.quest_ids),
                    actions=[x.action_id for x in step.actions],texte=format_route_step(step))
               for step in result.steps]
    else:
        if prefix or leave_active:
            raise ValueError("Portion incomplète hors calcul automatique des visites")
        after=best_cardinal_sequence(actions,evidence,stock or {},completed,walking_leg) or actions
        from itertools import groupby
        halts=[]
        for mid, batch in groupby(after,key=lambda a:a.location.map_id):
            group=list(batch)
            halts.append(dict(carte=mid,quetes=list(dict.fromkeys(a.quest_id for a in group)),
                              actions=[a.action_id for a in group],texte=" · ".join(a.title for a in group)))
    audit_sequence(after,actions,player,completed,leave_active)
    before_visits=map_visits(actions,origin,border)
    after_visits=map_visits(after,origin,border)
    if before_visits["distinctes"] != after_visits["distinctes"]:
        raise ValueError("Le calcul modifie les cartes d’action")
    before_count=before_visits["total"]-1
    after_count=after_visits["total"]-1
    blocked_stock=None
    try:
        next_inventory,next_rest=audit_inventory(after,evidence,stock)
    except StockInsuffisant as exc:
        blocked_stock=exc.point
    # The objective is fewer repeated action-map visits, not a shorter walk.
    # Both itineraries include the same entry, exit and mandatory action maps.
    improved=after_visits["revisites"]<before_visits["revisites"] and blocked_stock is None
    if improved and next_rest != baseline_rest:
        raise ValueError("Le parcours modifie le stock final")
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
                visites=dict(avant=before_visits, proposition=after_visits,
                             retenues=after_visits if improved else before_visits,
                             revisites_évitées=before_visits["revisites"]-after_visits["revisites"] if improved else 0),
                raccord_sortie={"carte":border.map_id,"position":[border.x,border.y],
                                "nécessaire":choice[-1].location.map_id!=border.map_id},
                actions_identiques=True,combats=sum(x.kind=="combat" for x in actions),
                taches_avant=[x.action_id for x in actions],taches_calculees=[x.action_id for x in after],
                taches_retenues=[x.action_id for x in choice],
                actions_detail={x.action_id:evidence[x.action_id]|{"texte":x.title} for x in actions},
                haltes_calculees=halts)
    if walking_leg is not None:
        exact = exact_action_search(Counter(a.quest_id for a in actions).values())
        payload.update(critère_optimisation="revisites_cartes_actions",
                       recherche=("exacte" if exact else "faisceau_borné"),
                       largeur_faisceau=(None if exact else WIDE_BEAM_WIDTH),
                       comparaison_cardinale=dict(
                           avant=cardinal_measure(actions,origin,border,walking_leg),
                           retenue=cardinal_measure(choice,origin,border,walking_leg)),
                       stock_à_préparer=prepare_stock,
                       combats_mutualisables=shared_combat_groups(choice,evidence),
                       combats_effectivement_économisés_non_mesurés=True)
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
        raise ValueError("Aucune proposition réduisant les revisites à afficher")
    evidence=result["actions_detail"]
    phase={"prise":"Prise","objectif":"Objectif","rendu":"Rendu"}
    cards=[]
    def line(text,kind="action",*,native_ids=()):
        row={"kind":kind,"text":text}
        if native_ids:
            row["native_action_ids"]=list(native_ids)
        return row

    if result.get("stock_à_préparer") and (stock:=result["inventaire"]["stock_initial"]):
        # JSON serializes the native integer item keys as decimal strings.
        labels={str(r["objet"]):r["nom_objet"] for r in evidence.values() if "objet" in r}
        stock_by_id={str(item):qty for item,qty in stock.items()}
        if (len(stock_by_id)!=len(stock) or not set(stock_by_id)<=set(labels)
                or any(type(qty) is not int or qty<=0 for qty in stock_by_id.values())):
            raise ValueError("Stock de lecture sans identité ou quantité native")
        cards.append(("Préparation avant ce bloc",[
            line("Vérifie et réunis le stock suivant avant de commencer ; sinon conserve le parcours de référence.","warning"),
            *(line(f"{qty} × {labels[item]}") for item,qty in
              sorted(stock_by_id.items(),key=lambda entry:int(entry[0])))]))
    combat_groups=result.get("combats_mutualisables",())
    groups={g["actions"][0]:g for g in combat_groups}
    covered={a for g in groups.values() for a in g["actions"][1:]}
    step_seq=[ident for stop in result["haltes_calculees"] for ident in stop["actions"]]
    if (step_seq!=result["taches_retenues"] or len(set(step_seq))!=len(step_seq)
            or set(step_seq)!=set(evidence)):
        raise ValueError("Étapes à afficher différentes du calcul retenu")
    if len(groups)!=len(combat_groups) or not set(groups)<=set(step_seq):
        raise ValueError("Combat mutualisé hors calcul retenu")
    # Preserve exact map identity in the human-readable route when distinct
    # maps have identical displayed coordinates.
    locations = {}
    for row in evidence.values():
        locations.setdefault(tuple(row["position"]), set()).add(row["carte"])
    border = result["raccord_sortie"]
    locations.setdefault(tuple(border["position"]), set()).add(border["carte"])
    for stop in result["haltes_calculees"]:
        steps=[evidence[i] for i in stop["actions"]]
        if not steps or any(x["carte"]!=stop["carte"] for x in steps):
            raise ValueError("Halte calculée sans carte commune")
        x,y=steps[0]["position"]
        rows=[]
        for offset,(ident,row) in enumerate(zip(stop["actions"],steps,strict=True)):
            if ident in covered:
                continue
            if ident in groups:
                group=groups[ident]
                ids=group["actions"]
                if len(ids)<2 or ids!=stop["actions"][offset:offset+len(ids)]:
                    raise ValueError("Combat mutualisé hors ordre ou halte")
                targets=" ; ".join(evidence[a]["texte"] for a in ids)
                rows.append(line(f"Combat commun possible · Vérifie que tous ces objectifs sont actifs : {targets}. "
                                 f"Prévois au moins {group['quantité']} du monstre requis dans un seul combat. "
                                 "Vérifie chaque objectif après le combat ; complète séparément ceux qui restent.",
                                 native_ids=ids))
            else:
                rows.extend(line(f"Contexte · {context}","note") for context in row.get("contexte_source",()))
                if row["phase"]=="prise":
                    rows.extend(line(f"Prérequis · {condition}","warning")
                                for condition in row.get("préalables_affichables",()))
                rows.append(line(f"{phase[row['phase']]} · {row['texte']}",native_ids=(ident,)))
        suffix = f" · carte {stop['carte']}" if len(locations[(x,y)]) > 1 else ""
        cards.append((f"Halte {len(cards)+1} [{x}, {y}]{suffix}",rows))
    if result["raccord_sortie"]["nécessaire"]:
        x,y=result["raccord_sortie"]["position"]
        suffix = f" (carte {border['carte']})" if len(locations[(x,y)]) > 1 else ""
        cards.append(("Raccord au parcours de référence",
                      [line(f"Reprends au dernier arrêt de la séquence de référence [{x}, {y}]{suffix}.")]))
    if result.get("à_reprendre_au_journal"):
        cards.append(("Arrêt du calcul · suite au journal",[
            line(f"« {item['titre']} » reste active. La carte d’un objectif suivant n’est pas confirmée : poursuis avec le journal.","warning")
            for item in result["à_reprendre_au_journal"]]))
    # Reading positions are not progress identities. Carry the original
    # native IDs on actionable rows, including every goal of shared combat.
    projected=[ident for _,lines in cards for row in lines
               for ident in row.get("native_action_ids",())]
    if projected!=step_seq:
        raise ValueError("Identités natives perdues ou répétées dans la lecture")
    reader=[]
    for i,(title,lines) in enumerate(cards,1):
        key=f"calcul-actions-{i}"
        reader.append({"source_step_id":key,"manual_stage_id":key,"manual_title":title,
                       "manual_source":True,"manual_review_only":True,
                       "manual_chapter_label":"Inventaire vérifié · scénario local" if inventory_only else "Ordre calculé · aperçu local",
                       "manual_sections":{"now":lines},
                       "hard_runtime_gates":[],"manual_quest_ids":[],
                       "manual_runtime_metadata":{"source_step":{"actions":[]}}})
    return tuple(reader)


def wide_window_candidates(candidates, rows, maximum, start_level):
    """Shortlist long, compatible windows by a visit-saving upper bound.

    At each start retain the longest promising span, favouring exact maps
    shared by quests at least four indices apart. First distribute the
    budget across non-overlapping spans. Short windows remain exhaustive.
    """
    if maximum <= EXACT_ACTION_CHAINS:
        return [],0
    proposals = []
    ranks = {r["quete"]:i for i,r in enumerate(rows)}
    for i,first in enumerate(candidates):
        if first is None:
            continue
        level = max(start_level,first[1].min_level or 1,first[4])
        flags = first[1].required_flags
        first_seen = {}
        last_mid = None
        visits = action_count = 0
        overlap = long_overlap = False
        best = None
        for j in range(i,min(len(rows),i+maximum)):
            fact = candidates[j]
            if (fact is None or rows[j]["zone"]!=rows[i]["zone"] or fact[3]!=first[3]
                    or max(fact[1].min_level or 1,fact[4])>level
                    or not fact[1].required_flags<=flags
                    or any(ranks.get(p,len(rows))>=j for p in fact[0])):
                break
            action_count += len(fact[5])
            if action_count>MAX_BLOCK_ACTIONS:
                break
            for mid in fact[2]:
                earliest=first_seen.setdefault(mid,j)
                overlap |= earliest<j
                long_overlap |= j-earliest>=EXACT_ACTION_CHAINS
            for mid in fact[5]:
                visits += mid!=last_mid
                last_mid = mid
            size=j-i+1
            upper=visits-len(first_seen)
            if size>EXACT_ACTION_CHAINS and overlap and upper>0:
                best=((int(long_overlap),upper,size),i,size)
        if best is not None:
            proposals.append(best)
    ranked=sorted(proposals,key=lambda x:(tuple(-v for v in x[0]),x[1]))
    primary,secondary=[],[]
    occupied=set()
    for entry in ranked:
        _,i,size=entry
        span=set(range(i,i+size))
        if span.isdisjoint(occupied):
            primary.append(entry)
            occupied.update(span)
        else:
            secondary.append(entry)
    selected=(primary+secondary)[:MAX_WIDE_WINDOWS]
    return sorted((i,size) for _,i,size in selected),len(proposals)-len(selected)


def verified_phase(data, baseline, quest, phase, *, final):
    """Exact ordered journal rows; multi-objective phases must share one map.

    Never infer a final turn-in from the order of multiple final markers.
    Keep the native journal sequence within a complete intermediate phase.
    """
    sid = phase["étape"]
    step = data["queststeps"].get(sid, {})
    prior = baseline["quest_steps"].get(sid, {})
    ids = array_rows(step.get("objectiveIds"))
    actions = phase["actions"]
    if (step.get("questId")!=quest or prior.get("questId")!=quest
            or not ids or len(ids)>=MAX_CHAIN_ACTIONS
            or any(type(oid) is not int or oid<=0 for oid in ids)
            or len(set(ids))!=len(ids) or ids!=array_rows(prior.get("objectiveIds"))
            or ids!=[a.get("objectif") for a in actions]
            or (final and len(ids)!=1)):
        return None
    proven=[]
    for oid,a in zip(ids,actions,strict=True):
        obj=data["questobjectives"].get(oid,{})
        mid=obj.get("mapId")
        params=obj.get("parameters")
        if (obj.get("id")!=oid or obj.get("stepId")!=sid
                or obj!=baseline["quest_objectives"].get(oid)
                or type(mid) is not int or mid<=0 or mid not in data["mapsinformation"]
                or not a.get("lieu") or a["lieu"].get("carte")!=mid
                or not isinstance(params,dict) or params.get("dungeonOnly")!=0):
            return None
        if obj.get("typeId") in (1,2,3,9):
            npc=params.get("parameter0")
            if type(npc) is not int or npc<=0 or a.get("pnj")!=npc or npc not in data["npcs"]:
                return None
        proven.append((a,obj))
    if len(proven)>1 and len({obj["mapId"] for _,obj in proven})!=1:
        return None
    return proven


def reference_context(lines, expected, pickup):
    """Match an entire reference tail; never drop arbitrary editorial prose.

    A source without the fallback caption is accepted only when every
    objective line (including coordinates) agrees with the local journal.
    The optional explicit pickup is itself checked against the native anchor.
    Only exact preparation headers can join this contract; their inventory
    quantities are independently verified by proof_preparation.
    """
    if not expected or not lines:
        return None
    variants=[("journal",list(expected))]
    caption="Objectifs issus du journal du jeu, sans itinéraire éditorial vérifié."
    if expected[0]==caption and len(expected)>1:
        body=list(expected[1:])
        variants.append(("éditorial_recoupé",body))
        compact=[line for line in body if not re.fullmatch(r"Journal · Étape [1-9]\d*",line)]
        if compact and compact!=body:
            variants.append(("éditorial_recoupé",compact))
    for mode,tail in variants:
        if len(lines)<len(tail) or list(lines[-len(tail):])!=tail:
            continue
        headers=list(lines[:-len(tail)])
        explicit=False
        if mode=="éditorial_recoupé" and headers and headers[-1] in pickup:
            explicit=True
            headers.pop()
        context=[]
        preparations=[]
        for line in headers:
            if line.startswith(("Zone : ", "Départ déclaré : ")):
                context.append(line)
            elif line.startswith("À préparer : "):
                preparations.append(line)
            else:
                break
        else:
            return dict(mode=mode, contexte=context, préparatifs=preparations,
                        prise_explicite=explicit)
    return None


def action_coverage(rows, diagnostics, attempted, simulated, improved, blocks):
    """Partition every profile card by its actual furthest stage of calculation.

    Only selected, disjoint blocks contribute to the claimed visit reduction.
    Admissibility is not a successful simulation or an in-game validation.
    """
    ids=[row["quete"] for row in rows]
    selected=[q for block in blocks for q in block["quêtes"]]
    eligible={q for q,d in diagnostics.items() if d["état"]=="admissible"}
    if (len(set(ids))!=len(ids) or set(ids)!=diagnostics.keys()
            or len(set(selected))!=len(selected)
            or not set(selected)<=improved<=simulated<=attempted<=eligible):
        raise ValueError("Couverture du calcul d’actions incohérente")
    retained=set(selected)
    by_quest={}
    states,refusals,unsupported=Counter(),Counter(),Counter()
    for q in ids:
        entry=dict(diagnostics[q])
        if q in retained:
            entry["état"]="retenue"
        elif q in improved:
            entry["état"]="gain_non_retenu"
        elif q in simulated:
            entry["état"]="simulée_sans_gain"
        elif q in attempted:
            entry["état"]="simulation_non_aboutie"
        elif q in eligible:
            entry["état"]="admissible_non_explorée"
        else:
            refusals[entry["raison"]]+=1
            if entry["raison"]=="type_objectif_non_pris_en_charge":
                unsupported[entry["type_objectif"]]+=1
        states[entry["état"]]+=1
        by_quest[q]=entry
    return dict(fiches_total=len(ids),fiches_admissibles=len(eligible),
                fiches_explorées=len(attempted),fiches_simulées=len(simulated),
                fiches_avec_gain_candidat=len(improved),fiches_retenues=len(retained),
                actions_admissibles=sum(diagnostics[q]["actions"] for q in eligible),
                par_état=dict(states),refus_par_raison=dict(refusals),
                types_objectifs_non_pris_en_charge=dict(unsupported),
                par_quête=by_quest,validation_en_jeu=False)


def cardinal_legs(data, links, walk):
    """One bounded, documented distance calculation for generation and replay."""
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

    return leg


def block_totals(blocks):
    """Count only selected blocks; never turn unknown legs into zero."""
    comparable=all(b["ancien_minimum_cardinal"] is not None and b["nouveau_chemin_documenté"] is not None for b in blocks)
    return dict(visites_avant=sum(b["actions"]["visites"]["avant"]["total"] for b in blocks),
                visites_retenues=sum(b["actions"]["visites"]["retenues"]["total"] for b in blocks),
                revisites_évitées=sum(b["revisites_évitées"] for b in blocks),
                blocs_larges_retenus=sum(len(b["quêtes"])>EXACT_ACTION_CHAINS for b in blocks),
                taille_maximum_bloc_retenu=max((len(b["quêtes"]) for b in blocks),default=0),
                fiches_couvertes=sum(len(b["quêtes"]) for b in blocks),
                fiches_éditoriales_recoupées=sum(f["mode"]=="éditorial_recoupé" for b in blocks for f in b["sources_recoupées"].values()),
                fiches_avec_préparatifs_recoupés=sum(bool(f["préparatifs"]) for b in blocks for f in b["sources_recoupées"].values()),
                actions_ordonnées=sum(b["actions"]["actions"] for b in blocks),
                gain_cardinal_minimum=(sum(b["ancien_minimum_cardinal"] - b["nouveau_chemin_documenté"] for b in blocks)
                                       if comparable else None),
                gain_cardinal_documenté=(sum(b["ancien_chemin_documenté"] - b["nouveau_chemin_documenté"] for b in blocks)
                                         if comparable else None),
                combats_mutualisables=sum(len(b["actions"]["combats_mutualisables"]) for b in blocks),
                blocs_avec_stock_à_préparer=sum(bool(b["actions"]["inventaire"]["stock_initial"]) for b in blocks))


def automatic_dialogue_blocks(plan, data, baseline, geographic, fr, links, walk,
                              journal_lines, *, maximum=MAX_ACTION_CHAINS):
    """Produce disjoint, guarded action itineraries using the existing planner.

    The historical entry point now admits simple dialogue, ordinary item
    and exterior combat journals. It neither changes quest-card order nor
    assumes player progress, stock ownership or a successful combat.
    """
    if type(maximum) is not int or not 2 <= maximum <= MAX_ACTION_CHAINS:
        raise ValueError("Fenêtre d’actions hors limites (2–24)")
    rows = plan["etapes"]
    rank = {r["quete"]: i for i, r in enumerate(rows)}
    if len(rank) != len(rows):
        raise ValueError("Quête dupliquée dans le profil")
    limits = Counter()
    diagnostics = {}
    attempted,simulated,improved=set(),set(),set()
    blocked = ("bloc_actif", "pause_de_journal", "enchaînement_mécanisme",
               "préparation_de_succès", "choix_branche_terminer", "succes_donjons",
               "a_verifier", "prerequis_textuels_a_relire")
    dungeon_maps = {m for d in data["dungeons"].values()
                    for m in (*array_rows(d.get("mapIds")), d.get("entranceMapId"), d.get("exitMapId"))}
    packed = {q for b in plan.get("blocs_de_récompense", ())
              for q in (*b["ordre"], b["quête_repère"])}

    def eligible(card):
        q = card["quete"]
        def reject(reason, **detail):
            diagnostics[q]=dict(état="non_admissible",raison=reason,**detail)
            return None

        if q in packed:
            return reject("bloc_de_récompense_protégé")
        if protected:=next((k for k in blocked if card.get(k)),None):
            return reject("fiche_protégée",protection=protected)
        if not card.get("zone"):
            return reject("zone_absente")
        raw = data["quests"].get(q, {})
        old = baseline["quests"].get(q, {})
        geo = geographic["quêtes"].get(q, {})
        if not raw or not old:
            return reject("quête_non_recoupée_entre_versions")
        if raw.get("isEvent") or old.get("isEvent") or raw.get("repeatType") or old.get("repeatType"):
            return reject("événement_ou_répétition")
        if ((raw.get("startCriterion") or "") != (old.get("startCriterion") or "")
                or any(not array_rows(raw.get(k)) or array_rows(raw.get(k)) != array_rows(old.get(k))
                       for k in ("startPosition", "stepIds"))):
            return reject("prise_ou_étapes_divergentes")
        if not geo.get("journal_relié"):
            return reject("journal_non_relié")
        if not geo.get("départ_unique"):
            return reject("départ_non_unique")
        expected = journal_lines(q)
        lines = card["actions_locales"]
        if not expected:
            return reject("journal_non_affichable")
        if any(UNSIMULATED.search(line) for line in lines):
            return reject("consigne_non_simulable")
        try:
            parents, gate = condition(raw.get("startCriterion"))
            parents |= set(card.get("prerequis", ())) | set(card.get("ordre_avant", ()))
            for extra in card.get("conditions_a_verifier", ()):
                refs, extra_gate = condition(extra)
                if ((extra_gate.min_level or 0) > (gate.min_level or 0)
                        or not extra_gate.required_flags <= gate.required_flags):
                    return reject("condition_éditoriale_non_recoupée")
                parents |= refs
        except ValueError:
            return reject("condition_non_simulable")
        if not parents <= rank.keys():
            return reject("prérequis_hors_profil")
        floor=card.get("niveau_requis")
        if floor is not None and (type(floor) is not int or not 1<=floor<=200):
            return reject("palier_non_valide")
        floor=floor or 1
        starts=geo["départs"]
        native_starts=array_rows(raw.get("startPosition"))
        if len(starts)!=1 or len(native_starts)!=1:
            return reject("départ_non_unique")
        start,=starts
        if (start.get("carte"),start.get("pnj")) != (native_starts[0].get("mapId"),native_starts[0].get("npcId")):
            return reject("ancre_de_prise_divergente")
        mid,npc=start.get("carte"),start.get("pnj")
        if type(mid) is not int or mid<=0 or mid not in data["mapsinformation"] or type(npc) is not int or npc<=0 or npc not in data["npcs"]:
            return reject("ancre_de_prise_non_localisée")
        pickup_place=ENGINE["place"](data["mapsinformation"],mid)
        if pickup_place is None:
            return reject("ancre_de_prise_non_localisée")
        try:
            title=local_name(fr,data["quests"],q)
            starter=local_name(fr,data["npcs"],npc)
        except ValueError:
            return reject("nom_natif_non_résolu")
        if EXT["_normalize"](title)!=EXT["_normalize"](card["nom"]):
            return reject("titre_éditorial_divergent")
        pickup=f"Prendre « {title} » auprès de {starter}"
        context=reference_context(lines,expected,(pickup,f"[{pickup_place.x}, {pickup_place.y}] · {pickup}"))
        if context is None:
            limits["consignes_non_recoupées"] += 1
            return reject("consignes_non_recoupées")
        mids = [mid]
        phases = geo["phases"]
        step_ids=array_rows(raw.get("stepIds"))
        if (not 1 <= len(phases) < MAX_CHAIN_ACTIONS
                or any(type(sid) is not int or sid<=0 for sid in step_ids)
                or len(set(step_ids))!=len(step_ids)
                or [p["étape"] for p in phases]!=step_ids):
            return reject("chaîne_de_phases_non_recoupée_ou_trop_longue")
        seen=set()
        preparation_details={}
        for index,phase in enumerate(phases):
            final=index==len(phases)-1
            proven=verified_phase(data,baseline,q,phase,final=final)
            if proven is None:
                return reject("phase_non_recoupée_ou_non_localisée",étape=phase["étape"])
            for a,obj in proven:
                oid=obj["id"]
                if oid in seen or len(seen)>=MAX_CHAIN_ACTIONS-1:
                    return reject("objectif_dupliqué_ou_budget_actions",objectif=oid)
                seen.add(oid)
                params=obj["parameters"]
                typ=obj.get("typeId")
                if type(typ) is not int or typ<0:
                    return reject("type_objectif_invalide",objectif=oid)
                if typ in (1,9):
                    if a.get("genre")!="dialogue" or not a.get("pnj") or params.get("numParams")!=1:
                        return reject("dialogue_non_recoupé",objectif=oid)
                elif typ in (2,3):
                    item,qty=params.get("parameter1"),params.get("parameter2")
                    r=data["items"].get(item,{})
                    kind=data["itemtypes"].get(r.get("typeId"),{})
                    old_item=baseline.get("items",{}).get(item,{})
                    if (a.get("genre")!="item" or not a.get("pnj") or params.get("numParams")!=3
                            or type(item) is not int or item<=0 or type(qty) is not int or qty<=0
                            or not r or not old_item or old_item.get("typeId")!=r.get("typeId")
                            or kind.get("categoryId")!=2 or kind.get("isInEncyclopedia")!=1
                            or r.get("exchangeable") not in (1,True) or r.get("isSaleable") not in (1,True)
                            or r.get("criteria") or r.get("criterions")):
                        return reject("objet_non_simulable",objectif=oid)
                elif typ==6:
                    monster,qty=params.get("parameter0"),params.get("parameter1")
                    r=data["monsters"].get(monster,{})
                    level=raw.get("levelMin")
                    if (a.get("genre")!="combat" or final or params.get("numParams")!=2
                            or any(params.get(f"parameter{i}",0)!=0 for i in range(2,5))
                            or type(monster) is not int or monster<=0 or type(qty) is not int or qty<=0
                            or not r or any(r.get(k) not in (0,False) for k in ("isBoss","isMiniBoss","isQuestMonster"))
                            or type(level) is not int or not 1<=level<=200):
                        return reject("combat_non_simulable",objectif=oid)
                    floor=max(floor,level)
                else:
                    return reject("type_objectif_non_pris_en_charge",objectif=oid,type_objectif=typ)
                try:
                    detail=objective_info(data,fr,obj,card["zone"])
                except (KeyError,ValueError):
                    return reject("action_native_non_interprétable",objectif=oid)
                if context["préparatifs"]:
                    preparation_details[oid]=detail
                mids.append(obj["mapId"])
        if context["préparatifs"]:
            try:
                proof_preparation(q,context["préparatifs"],preparation_details)
            except ValueError:
                limits["préparatifs_non_recoupés"] += 1
                return reject("préparatifs_non_recoupés")
        if any(m not in data["mapsinformation"] for m in mids):
            return reject("carte_non_localisée")
        places = [ENGINE["place"](data["mapsinformation"], m) for m in mids]
        if (set(mids) & dungeon_maps or any(p is None or p.world <= 0 for p in places)
                or len({p.world for p in places}) != 1):
            return reject("donjon_ou_monde_non_compatible")
        diagnostics[q]=dict(état="admissible",actions=len(mids),source=context["mode"])
        return parents, gate, set(mids), places[0].world, floor, tuple(mids), context

    leg = cardinal_legs(data, links, walk)

    candidates = [eligible(card) for card in rows]
    all_options=[[] for _ in rows]
    wide, omitted = wide_window_candidates(candidates,rows,maximum,plan["niveau_depart"])
    wide_by_start=dict(wide)
    limits["fenêtres_larges_non_explorées_budget"]=omitted
    for i in range(len(rows)-1):
        options=all_options[i]
        sizes=list(range(2,min(EXACT_ACTION_CHAINS,maximum,len(rows)-i)+1))
        if i in wide_by_start:
            sizes.append(wide_by_start[i])
        for size in sizes:
            window = rows[i:i + size]
            facts = candidates[i:i + size]
            if any(f is None for f in facts):
                break
            if len({c["zone"] for c in window}) != 1 or len({f[3] for f in facts}) != 1:
                break
            # Dependencies inside a window are legal only in the original
            # topological order. They are NOT supplied as already completed.
            ids = [r["quete"] for r in window]
            if any(rank[p] >= i+offset for offset,f in enumerate(facts) for p in f[0]):
                limits["préalable_inversé_ou_après_le_bloc"] += 1
                continue
            parents = set().union(*(f[0] for f in facts)) - set(ids)
            first_gate = facts[0][1]
            level = max(plan["niveau_depart"], first_gate.min_level or 1, facts[0][4])
            if any(max(f[1].min_level or 1,f[4]) > level or not f[1].required_flags <= first_gate.required_flags
                   for f in facts):
                limits["palier_ou_abonnement_non_acquis"] += 1
                continue
            if not any(a[2] & b[2] for n, a in enumerate(facts) for b in facts[n+1:]):
                continue
            if sum(len(f[5]) for f in facts)>MAX_BLOCK_ACTIONS:
                limits["fenêtres_hors_budget_actions"] += 1
                continue
            limits["fenêtres_calculées"] += 1
            attempted.update(ids)
            if size>EXACT_ACTION_CHAINS:
                limits["fenêtres_larges_calculées"] += 1
            try:
                result = order_actions({**plan, "etapes": window}, ids, data, fr, level,
                                       "abonné" in first_gate.required_flags, parents, walking_leg=leg)
            except ValueError:
                limits["actions_non_simulables"] += 1
                continue
            simulated.update(ids)
            if not result["gain_retenu"]:
                limits["fenêtres_sans_gain"] += 1
                continue
            improved.update(ids)
            before, after = (result["comparaison_cardinale"][k] for k in ("avant", "retenue"))
            gain = result["visites"]["revisites_évitées"]
            if gain <= 0:
                raise ValueError("Bloc retenu sans réduction de revisites")
            if before is None or after is None:
                limits["comparaison_cardinale_incomplète"] += 1
            elif after[1] >= before[0]:
                limits["réduction_cardinale_non_démontrée"] += 1
            for card,fact in zip(window,facts,strict=True):
                pickup=result["actions_detail"][f"{card['quete']}:prise"]
                pickup["contexte_source"]=fact[6]["contexte"]
                pickup["préalables_affichables"]=list(card.get("prealables_affichables") or ())
            proposal = dict(premiere_fiche=i + 1, derniere_fiche=i + size, quêtes=ids,
                            sources_recoupées={q:f[6] for q,f in zip(ids,facts,strict=True)},
                            niveau_minimum_du_scénario=level, abonnement_requis="abonné" in first_gate.required_flags,
                            prérequis_à_confirmer=sorted(parents),
                            dépendances_internes={q:sorted(f[0]&set(ids)) for q,f in zip(ids,facts,strict=True) if f[0]&set(ids)},
                            revisites_évitées=gain,
                            ancien_minimum_cardinal=before[0] if before is not None else None,
                            ancien_chemin_documenté=before[1] if before is not None else None,
                            nouveau_chemin_documenté=after[1] if after is not None else None,
                            actions=result, lecture=list(review_cards(result)), accès_serveur_non_vérifié=True)
            options.append((gain, size, proposal))
    blocks=select_disjoint_blocks(all_options)
    return dict(blocs=blocks, limites=dict(limits),
                diagnostic_couverture=action_coverage(rows,diagnostics,attempted,simulated,improved,blocks),
                critère_optimisation="revisites_cartes_actions",
                taille_maximum_fenêtre=maximum,
                actions_maximum_par_quête=MAX_CHAIN_ACTIONS,
                actions_maximum_par_bloc=MAX_BLOCK_ACTIONS,
                budget_fenêtres_larges=MAX_WIDE_WINDOWS,
                lecteur_modifié=False, temps_mesuré=False, **block_totals(blocks))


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

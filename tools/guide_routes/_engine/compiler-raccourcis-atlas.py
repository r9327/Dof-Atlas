"""Reconcile transport map markers and evaluate only player-confirmed shortcuts."""
from collections import Counter, defaultdict, deque

KINDS={"waypoints","hints","hintcategories","interactives","mapreferences","worldmaps"}


def compile_reference(reference, native, lang):
    """Use exact map ids with the same map metadata; equal coordinates alone prove nothing."""
    types={i for i,r in reference["hintcategories"].items() if lang.get(str(r["nameId"]))=="Transports"}
    if len(types)!=1 or not any(lang.get(str(r["nameId"]))=="Zaap" for r in reference["interactives"].values()):
        raise ValueError("Le référentiel transport n'est pas identifié sans ambiguïté")
    hints=defaultdict(list)
    by_entry=defaultdict(list)
    maps=native["mapsinformation"]
    subs=native["subareas"]
    for row in reference["waypoints"].values():
        by_entry[row["mapId"]].append(row)
    for h in sorted(reference["hints"].values(),key=lambda r:r["id"]):
        if h["categoryId"] in types and (label:=lang.get(str(h["nameId"]))):
            hints[h["mapId"]].append((h,label))
    zaaps,other,held={},[],[]
    for mid in sorted(hints.keys()|by_entry.keys()):
        m=maps.get(mid,{})
        expected=(m.get("posX"),m.get("posY"),m.get("worldMap"),m.get("subAreaId"))
        local=subs.get(expected[-1],{}).get("nom")
        if mid in by_entry:
            entries=by_entry[mid]
            signs=[h for h,name in hints[mid] if name=="Zaap"]
            reason=None
            if len(entries)!=1:
                reason="plusieurs entrées de waypoint pour la même carte"
            elif entries[0].get("activated")!=1:
                reason="entrée non marquée active dans le client"
            elif len(signs)!=1:
                reason="pas de repère de Zaap indépendant et unique"
            elif not local or expected != tuple(signs[0][k] for k in ("x","y","worldMapId","subareaId")) or (
                    expected[-1]!=entries[0]["subAreaId"] or expected[2] not in reference["worldmaps"]):
                reason="coordonnées, sous-zone ou monde non concordants"
            if reason:
                held.append(dict(carte=mid,zone=local,raison=reason))
            else:
                x,y,world,area=expected
                zaaps[mid]=dict(carte=mid,position=[x,y],monde=world,sous_zone=area,nom=local,
                                waypoint=entries[0]["id"],repère_carte=signs[0]["id"])
        for h,name in hints[mid]:
            # Public map pins are a list of starting hints, not a graph
            # of proven endpoints or a statement about eligibility.
            if name!="Zaap" and local and expected==tuple(h[k] for k in ("x","y","worldMapId","subareaId")):
                other.append(dict(carte=mid,position=list(expected[:2]),monde=expected[2],
                                  sous_zone=expected[-1],nom=name,zone=local,repère_carte=h["id"],
                                  destination_non_déduite=True))
    for mid,signs in hints.items():
        if mid not in by_entry and any(name=="Zaap" for _,name in signs):
            held.append(dict(carte=mid,raison="icône sans entrée de waypoint"))
    return dict(zaaps=zaaps,repères_de_transport=other,écartés=held,stats=dict(
        waypoints=len(reference["waypoints"]),zaaps=len(zaaps),autres_repères=len(other),
        raisons_des_écarts=dict(Counter(r["raison"] for r in held))))


def reachable(links,start,*,reverse=False):
    """For reverse search, keep edges directed back to the true chosen finish."""
    if reverse:
        back=defaultdict(list)
        for a,items in links.items():
            for e in items:
                back[e["destination"]].append(dict(destination=a))
        links=back
    parents={start:None}
    costs={start:0}
    todo=deque([start])
    while todo:
        here=todo.popleft()
        for edge in links.get(here, ()):
            if (nxt:=edge["destination"]) not in parents:
                parents[nxt]=here
                costs[nxt]=costs[here]+1
                todo.append(nxt)
    return parents,costs


def chain(parents,end):
    result=[end]
    while parents[result[-1]] is not None:
        result.append(parents[result[-1]])
    return result


def compare_shortcut(links, known, start, finish, state=None):
    """One optional jump. Never supply missing character state, fare, or permissions."""
    walk_start,left=reachable(links,start)
    walk_end,right=reachable(links,finish,reverse=True)
    walk=left.get(finish)
    baseline=None if walk is None else dict(cartes=chain(walk_start,finish)[::-1],transitions_à_pied=walk)
    result=dict(marche_documentée=baseline,proposition=None,manque_données_de_personnage=True)
    if not isinstance(state,dict) or not state.get("personnage") or not state.get("session"):
        return result
    money=state.get("budget_kamas")
    unlocked=state.get("zaaps_connus")
    offers=state.get("offres_confirmées")
    if type(money) is not int or money<0 or not isinstance(unlocked,(set,frozenset,list,tuple)) or not isinstance(offers,list):
        return result
    result["manque_données_de_personnage"]=False
    nodes=known["zaaps"]
    selected={}
    contradictory=set()
    for offer in offers:
        if (not isinstance(offer,dict) or offer.get("session")!=state["session"]
                or offer.get("personnage")!=state["personnage"]):
            continue
        a,b,fee=(offer.get(k) for k in ("départ","arrivée","kamas"))
        if (type(a) is not int or type(b) is not int or a==b or a not in nodes or b not in nodes
                or a not in unlocked or b not in unlocked):
            continue
        if offer.get("disponible") is not True:
            contradictory.add((a,b))
            continue
        if type(fee) is not int or fee<0:
            contradictory.add((a,b))
            continue
        if (a,b) in selected and selected[a,b]!=fee:
            contradictory.add((a,b))
        selected[a,b]=fee
    options=[]
    for (a,b),fee in selected.items():
        if (a,b) in contradictory or fee>money or a not in left or b not in right:
            continue
        cost=left[a]+right[b]
        if walk is not None and cost>=walk:
            continue
        options.append((cost,fee,a,b))
    if options:
        steps,fee,a,b=min(options)
        result["proposition"]=dict(zaap_départ=a,zaap_arrivée=b,transitions_à_pied=steps,kamas=fee,
             marche_avant=chain(walk_start,a)[::-1],marche_après=chain(walk_end,b),
             économies_de_transitions_sur_marche_documentée=None if walk is None else walk-steps,
             marqué_comme_disponible_dans_l_état_fourni=True,temps_non_mesuré=True)
    return result


def potential_transfers(links, known, profiles, native, endpoints):
    """Report where asking for both in-game endpoints might pay off, not a guide instruction."""
    from functools import lru_cache

    @lru_cache(maxsize=256)
    def outward(start):
        return reachable(links,start)[1]

    @lru_cache(maxsize=256)
    def inward(end):
        return reachable(links,end,reverse=True)[1]

    result={}
    nodes=known["zaaps"]
    maps=native["mapsinformation"]
    for mode,data in profiles.items():
        rows=[]
        ids=[r["quete"] for r in data["etapes"]]
        for first,second in zip(ids,ids[1:]):
            frm,to=endpoints(native,first)[1],endpoints(native,second)[0]
            if not frm or not to or frm[0]==to[0]:
                continue
            start,finish=frm[0],to[0]
            origin,destination=maps.get(start,{}),maps.get(finish,{})
            world=origin.get("worldMap")
            if type(world) is not int or world<=0 or destination.get("worldMap")!=world:
                continue
            coords=[r.get(k) for r in (origin,destination) for k in ("posX","posY")]
            if any(type(x) is not int for x in coords):
                continue
            # This is a geometric lower bound on cardinal walking even if
            # the full walk is not indexed. It says nothing about fast travel.
            min_walk=abs(coords[0]-coords[2])+abs(coords[1]-coords[3])
            left,right=outward(start),inward(finish)
            direct=left.get(finish)
            threshold=direct if direct is not None else min_walk
            candidates=[(left[a]+right[b],a,b) for a in sorted(nodes.keys()&left.keys())
                        for b in sorted(nodes.keys()&right.keys()) if a!=b
                        and nodes[a]["monde"]==nodes[b]["monde"]==world and left[a]+right[b]<threshold]
            if not candidates:
                continue
            steps,a,b=min(candidates)
            rows.append(dict(quête_précédente=first,quête_suivante=second,cartes_de_la_liaison=[start,finish],
                             départ=a,arrivée=b,marche_cardinale_documentée=direct,
                             minimum_cardinal=min_walk,marche_avec_saut_simulé=steps,
                             non_confirmé_en_jeu=True,pas_de_proposition_sans_menu=True))
        result[mode]=sorted(rows,key=lambda r:(r["marche_avec_saut_simulé"]-r["minimum_cardinal"],
                                              r["quête_précédente"],r["quête_suivante"]))
    return result

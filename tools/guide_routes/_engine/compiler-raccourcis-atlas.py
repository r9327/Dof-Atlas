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



def route_transport_hints(links, known, plan, native, geographic, endpoints):
    """Prepare exact-map Zaaps already on the itinerary, without player state."""
    from functools import lru_cache

    nodes = known["zaaps"]
    maps = native["mapsinformation"]
    geo = geographic["quêtes"]
    cards = plan["etapes"]
    if len({r["quete"] for r in cards}) != len(cards):
        raise ValueError("Quête dupliquée dans le parcours transport")
    visits, suggestions = {}, []
    blocked = ("bloc_actif", "pause_de_journal", "enchaînement_mécanisme",
               "choix_branche_terminer", "conditions_a_verifier", "a_verifier")

    def stops(card):
        q = card["quete"]
        fact = geo.get(q, {})
        if (any(card.get(k) for k in blocked) or not fact.get("journal_relié")
                or not fact.get("départ_unique") or fact.get("événement") or fact.get("répétable")):
            return None, None
        take, finish = endpoints(native, q)
        start = fact.get("départs", ())
        if (len(start) != 1 or not take or (start[0]["carte"], start[0]["pnj"]) != take):
            take = None
        phases = fact.get("phases", ())
        last = phases[-1]["actions"] if phases else ()
        if (len(last) != 1 or last[0].get("genre") != "dialogue" or not last[0].get("lieu")
                or not finish or (last[0]["lieu"]["carte"], last[0].get("pnj")) != finish):
            finish = None
        return (take[0] if take else None, finish[0] if finish else None)

    @lru_cache(maxsize=128)
    def incoming(finish):
        return reachable(links, finish, reverse=True)

    def coordinates(mid):
        row = maps.get(mid, {})
        x, y, world = (row.get(k) for k in ("posX", "posY", "worldMap"))
        if all(type(v) is int for v in (x,y,world)) and world > 0 and abs(x) <= 1000 and abs(y) <= 1000:
            return x,y,world
        return None

    def remember(mid, card, index, phase):
        marker = nodes.get(mid)
        pos = coordinates(mid)
        if marker and pos and marker.get("position") == list(pos[:2]) and marker.get("monde") == pos[2] and mid not in visits:
            visits[mid] = dict(carte=mid, quête=card["quete"], fiche=index, phase=phase,
                               position=marker["position"], nom=marker["nom"],
                               rappel="Si ce Zaap est disponible, mémorise-le pendant ce passage, sans détour.",
                               déblocage_non_déduit=True)

    anchors = [stops(card) for card in cards]
    for i, card in enumerate(cards,1):
        take, finish = anchors[i-1]
        remember(take,card,i,"prise")
        remember(finish,card,i,"rendu")
        if finish not in visits or i >= len(cards):
            continue
        target = anchors[i][0]
        origin, dest = coordinates(finish),coordinates(target)
        if not origin or not dest or origin[2] != dest[2] or finish == target:
            continue
        bound = max(1,abs(origin[0]-dest[0])+abs(origin[1]-dest[1]))
        parents, costs = incoming(target)
        options = [(costs[mid],mid) for mid in visits if mid != finish and mid in costs
                   and nodes[mid]["monde"] == origin[2] and costs[mid] < bound]
        if not options:
            continue
        walk, arrival = min(options)
        suggestions.append(dict(après_fiche=i, avant_fiche=i+1,
                                quête_précédente=card["quete"], quête_suivante=cards[i]["quete"],
                                zaap_départ=finish, zaap_arrivée=arrival,
                                repère_arrivée=visits[arrival],
                                marche_après=chain(parents,arrival), transitions_à_pied=walk,
                                minimum_cardinal_sans_saut=bound,
                                marche_minimum_évitée_si_saut_disponible=bound-walk,
                                rappel="Si le Zaap de destination figure dans ton menu et que son tarif te convient, utilise-le. Sinon, conserve le trajet normal.",
                                menu_et_tarif_à_confirmer=True, temps_non_mesuré=True))
    return dict(premiers_passages=list(visits.values()), liaisons_conditionnelles=suggestions,
                ordre_modifié=False, état_du_personnage_non_lu=True, temps_mesuré=False)



def project_transport_hints(plan, report):
    """Make optional route advice visible without changing quest/success anchors."""
    from copy import deepcopy

    rows = deepcopy(plan["etapes"])
    pending = defaultdict(list)
    for visit in report["premiers_passages"]:
        i = visit["fiche"]-1
        card = rows[i]
        if card["quete"] != visit["quête"]:
            raise ValueError("Repère transport hors fiche")
        at = 0 if visit["phase"] == "prise" else len(card["actions_locales"])
        x,y = visit["position"]
        text = (f"Transport au passage · Si tu es sur la carte du Zaap {visit['nom']} [{x}, {y}], "
                "mémorise-le s’il est disponible. Ne fais aucun détour pour ce rappel.")
        pending[i].append((at,text))
    for jump in report["liaisons_conditionnelles"]:
        i = jump["après_fiche"]-1
        card = rows[i]
        if card["quete"] != jump["quête_précédente"] or rows[i+1]["quete"] != jump["quête_suivante"]:
            raise ValueError("Liaison transport hors parcours")
        arrival = jump["repère_arrivée"]
        x,y = arrival["position"]
        text = (f"Transport au passage · Si tu es encore sur la carte du Zaap du rendu et que "
                f"« {arrival['nom']} » [{x}, {y}] est disponible dans ton menu, utilise ce Zaap "
                "si le tarif te convient, puis poursuis vers la prochaine fiche. Sinon, garde le trajet prévu.")
        pending[i].append((len(card["actions_locales"]),text))
    counts = Counter()
    for i, proposals in pending.items():
        card = rows[i]
        lines = card["actions_locales"]
        # Stable insertion at the same anchor: activation before departure.
        additions = defaultdict(list)
        for at, text in proposals:
            if text in lines or text in additions[at]:
                continue
            if len(text) > 1000 or len(lines) + sum(map(len,additions.values())) >= 850:
                counts["refusés_capacité"] += 1
                continue
            additions[at].append(text)
        for at, texts in sorted(additions.items(),reverse=True):
            if not texts:
                continue
            lines[at:at] = texts
            for marker in card.get("succes_donjons",()):
                if marker["avant"] >= at:
                    marker["avant"] += len(texts)
            counts["posés"] += len(texts)
    return rows, dict(counts)

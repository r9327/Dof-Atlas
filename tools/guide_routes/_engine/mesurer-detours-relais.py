"""Measure only comparable local walking legs in the pinned map subgraph."""
from collections import Counter
from functools import lru_cache
from pathlib import Path
import re
from runpy import run_path

ROOT = Path(__file__).parent
PICK = run_path(str(ROOT / "compiler-prises-au-depart.py"))
RETURN = run_path(str(ROOT / "compiler-rendus-pnj.py"))
GRAPH = run_path(str(ROOT / "indexer-sorties-cartes.py"))
EXIT = run_path(str(ROOT / "recouper-fins-scriptes.py"))
RETURN_PNJ = run_path(str(ROOT / "recouper-reperes-pnj.py"))
DUNGEON_REVISITS = run_path(str(ROOT / "compiler-revisites-donjon.py"))
FIRST_VISIT = run_path(str(ROOT / "recouper-premiere-visite.py"))
INDOOR = run_path(str(ROOT / "recouper-relais-interieurs.py"))
PHASE_WORK = run_path(str(ROOT / "recouper-premiere-phase.py"))
META = ("Départ déclaré", "Zone :", "Succès ", "Récompense ", "À préparer",
        "Au même arrêt", "Au même dialogue", "Juste après le rendu",
        "Avant de quitter la salle", "À récupérer en route")
DOOR = re.compile(r"\b(?:entre[rz]?|sors?|sorti[rz]?|franchi[rz]?|traverse[rz]?|portail|souterrain|transport)\b")


def _xy(native, mid):
    m=native["mapsinformation"].get(mid,{})
    xy=tuple(m.get(k) for k in ("posX","posY"))
    world=m.get("worldMap")
    return (world, *xy) if type(world) is int and world>0 and all(type(v) is int for v in xy) else None


def walking_comparator(native, links):
    """Compare one optional visit, never infer an access from equal XY."""
    safe={}
    for s, edges in links.items():
        a=_xy(native,s)
        if not a:
            continue
        for edge in edges:
            t=edge.get("destination")
            b=_xy(native,t)
            side=edge.get("sortie")
            if not b or side not in GRAPH["RULES"] or a[0]!=b[0] or edge.get("monde")!=a[0]:
                continue
            reverse,_,_,delta=GRAPH["RULES"][side]
            if ((b[1]-a[1],b[2]-a[2])!=delta or not edge.get("cellules") or not edge.get("cellules_réciproques")):
                continue
            if not any(other.get("destination")==s and other.get("sortie")==reverse
                       and other.get("monde")==a[0] and other.get("cellules")==edge["cellules_réciproques"]
                       and other.get("cellules_réciproques")==edge["cellules"]
                       for other in links.get(t,())):
                continue
            safe.setdefault(s,[]).append(edge)

    @lru_cache(maxsize=256)
    def from_map(mid):
        return GRAPH["paths"](safe,mid)

    def path(src,dst):
        parents=from_map(src)
        if dst not in parents:
            return None
        found=[dst]
        while found[-1]!=src:
            found.append(parents[found[-1]])
        return found[::-1]

    def compare(a,pickup,b):
        codes=("origine","prise","objectif")
        coords=[_xy(native,m) for m in (a,pickup,b)]
        # A pickup at a required endpoint does not eliminate that map from
        # the itinerary. It does not prove that the actors are reachable on
        # the same connected portion of the map (e.g. split Wabbit maps).
        same_endpoint=(type(pickup) is int and pickup>0 and pickup in native["mapsinformation"]
                       and (pickup==a or pickup==b))
        identity=dict(état="carte_de_prise_toujours_nécessaire", raison="prise_sur_un_arrêt_obligatoire",
                      carte_éliminable=False, longueur_totale_non_mesurée=True, accès_interne_non_vérifié=True)
        if not all(coords):
            if same_endpoint:
                return identity
            rows=[native["mapsinformation"].get(m,{}) for m in (a,pickup,b)]
            known=all(all(type(row.get(k)) is int for k in ("worldMap","posX","posY")) for row in rows)
            if known:
                return dict(état="non_calculable", raison="carte_connue_hors_graphe_cardinal",
                            ancres_hors_graphe=[k for k,x in zip(codes,coords,strict=True) if not x])
            return dict(état="non_calculable", raison="carte_ou_monde_non_localisé",
                        ancres_absentes=[k for k,x in zip(codes,coords,strict=True) if not x])
        if len({c[0] for c in coords})!=1:
            return identity if same_endpoint else dict(état="non_calculable",raison="transition_non_pédestre")
        lhs,mid,rhs=coords
        old_bound=sum(abs(x-y) for x,y in zip(lhs[1:],mid[1:])) + sum(abs(x-y) for x,y in zip(mid[1:],rhs[1:]))
        route=(path(a,pickup),path(pickup,b),path(a,b))
        if None in route:
            if same_endpoint:
                return identity
            direct=route[2]
            if direct is not None and len(direct)-1<old_bound:
                # The older path need not be fully known to have a lower bound.
                # This says nothing about whether either leg is accessible in game.
                after=len(direct)-1
                return dict(état="détour_cardinal_évité_si_accès", raison="borne_cardinale_sur_graphe_partiel",
                            minimum_de_changements_évitables=old_bound-after,
                            borne_cardinale_avec_prise=old_bound, changements_sans_prise=after,
                            direct=direct, accès_en_jeu_non_vérifié=True)
            return dict(état="non_calculable",raison="graphe_partiel",
                        liaisons_absentes=[k for k,x in zip(("vers_prise","vers_objectif","directe"),route,strict=True)
                                            if x is None])
        left,right,direct=route
        via=left+right[1:]
        before,after=len(via)-1,len(direct)-1
        if before==after:
            state="mêmes_changements_documentés"
        elif after<old_bound:
            state="détour_cardinal_évité_si_accès"
        else:
            state="écart_du_graphe_à_confirmer"
        return dict(état=state,changements_avec_prise=before,changements_sans_prise=after,
                    borne_cardinale_avec_prise=old_bound,écart_documenté=before-after,
                    via_prise=via,direct=direct,itinéraire_identique=via==direct,accès_en_jeu_non_vérifié=True)
    return compare



def _item_turn_in_at_end(native,card,marker,raw,decoded,npc_name):
    """Distinguish a final hand-over from a separate 'walk back to X' line."""
    data=(decoded or {}).get(marker["objectif"],{})
    detail=data.get("entités",{})
    item=detail.get("objet")
    param=raw.get("parameters",{})
    if (raw.get("typeId")!=3 or param.get("parameter1")!=item
            or param.get("parameter2")!=detail.get("quantite") or detail.get("usage_objet")!="donner"
            or data.get("carte")!=marker["lieu"]["carte"] or detail.get("pnj")!=marker["pnj"]
            or item not in native["items"]):
        return False
    tail=[line for line in card["actions_locales"][-7:] if not line.startswith(META)]
    if len(tail)<2:
        return False
    last=tail[-1].strip().casefold().replace("’","'")
    m=re.fullmatch(r"parle[rz]? à ([^:]+?)\s*:\s*(?:donner|remettre) (?:le |la |les |l')([^;:.]+?)\.?$",last)
    if not m or PICK["fold"](m[1])!=PICK["fold"](npc_name):
        return False
    expected={tuple(marker["lieu"]["coordonnées"])}
    here={tuple(map(int,p)) for p in PICK["XY"].findall(tail[-2])}
    if here!=expected:
        return False
    short=m[2].strip()
    if len(short.split())<2:
        return False
    matches={i for i,a in native["items"].items()
             if (key:=(a.get("nom") or "").casefold().replace("’","'"))==short or key.startswith(short+" ")}
    return matches=={item}


def _terminal(native,record,card,decoded=None,landmarks=None,witnesses=None):
    mark=record.get("dernier_repère_du_journal",{})
    q=card["quete"]
    loc=mark.get("lieu")
    npc=mark.get("pnj")
    if (not record.get("journal_relié") or mark.get("genre") not in {"dialogue","item","interaction"}
            or record.get("événement") or record.get("répétable")):
        return None
    oid=mark["objectif"]
    raw=native["questobjectives"].get(oid,{})
    sid=(native["quests"].get(q,{}).get("stepIds") or [None])[-1]
    step=native["queststeps"].get(sid,{})
    params=raw.get("parameters",{})
    if (step.get("questId")!=q or not step.get("rewardsIds") or not step.get("objectiveIds")
            or step["objectiveIds"][-1]!=oid or raw.get("stepId")!=sid
            or params.get("dungeonOnly")!=0):
        return None
    lines=[line for line in card["actions_locales"][-8:] if not line.startswith(META)]
    if not loc:
        if raw.get("typeId")==3:
            return INDOOR["final_after_reascent"](native,record,card,mark,decoded,witnesses,lines)
        if raw.get("mapId") not in (0,None) or raw.get("typeId")!=0 or params.get("numParams")!=0:
            return None
        return RETURN_PNJ["resolve"](native,record,card,mark,decoded,witnesses,lines)
    if raw.get("mapId")!=loc["carte"]:
        return None
    if raw.get("typeId")==0 and mark.get("genre")=="interaction":
        return EXIT["scripted"](native,record,card,mark,decoded,landmarks,lines)
    if not npc or params.get("parameter0")!=npc or raw.get("typeId") not in (1,2,3,9):
        return None
    name=native["npcs"].get(npc,{}).get("nom","")
    if RETURN["_anchor"](card,name,tuple(loc["coordonnées"])) is not None:
        return mark
    if _item_turn_in_at_end(native,card,mark,raw,decoded,name):
        return mark
    return EXIT["dungeon_exit"](native,record,mark,decoded,lines)


def _is_entry_dialogue(label,npc_name):
    # The native journal can encode an entrance conversation as a script
    # without a PNJ parameter. Require its role, actor and exact request.
    s=label.casefold().replace("’","'")
    m=re.fullmatch(r"obtenir auprès de ([\w -]+) le droit d'entrer dans (.+)",s)
    if not m or not m[1].strip() or not m[2].strip():
        return None
    if not npc_name.casefold().startswith(m[1].strip()+" ") and npc_name.casefold()!=m[1].strip():
        return None
    # Drop only the final qualifier when confirming the matching authored request.
    words=m[2].strip().split()
    if len(words)<2:
        return None
    return " ".join(words[:2])



def _pickup_dialogue(line, name, *, known_actors=()):
    """Recognize the opening dialogue, without using it as a route waypoint."""
    match=re.match(r"^parle(?:z|r)?\s+à\s+([^:;]+?)(?:\s*[:;]|$)",line,flags=re.I)
    if not match:
        return False
    given=match[1].casefold().split()
    full=name.casefold().split()
    if given and len(given[0])>=3 and (given==full or (len(given)<len(full) and given==full[:len(given)])):
        return True
    # With an already-authenticated declared departure, skip only a single
    # adjacent letter transposition that is not another named client actor.
    if not known_actors or len(given)!=1 or len(full)!=1:
        return False
    x,y=given[0],full[0]
    if len(x)!=len(y) or len(x)<8:
        return False
    changed=[i for i,(l,r) in enumerate(zip(x,y)) if l!=r]
    if len(changed)!=2 or changed[1]!=changed[0]+1:
        return False
    i,j=changed
    return (x[i]==y[j] and x[j]==y[i]
            and not any((entry.get("nom") or "").casefold()==x for entry in known_actors))


def _scripted_waypoint(native,card,anchor,first,pickup_xy,starter,label):
    """Corroborate the first authored approach to a scripted landmark."""
    raw=native["questobjectives"].get(first["objectif"],{})
    expected=tuple(first["lieu"]["coordonnées"])
    # The author can corroborate an approach on the game's stated map;
    # neither a script's completion nor a subsequent door is inferred.
    if raw.get("typeId")!=0 or raw.get("mapId")!=first["lieu"]["carte"]:
        return None
    clue=label.casefold().strip().replace("’","'")
    arrival_prefix=r"(?:au |vers le |jusqu'au )"
    if re.fullmatch(r"interroger (?:les|des) [\w -]+ du zaap",clue):
        noun="zaap"
        needs_followup=True
    elif m:=re.fullmatch(r"traverser le (pont (?:de |du |des |d')[\w -]+)",clue):
        noun=m[1]
        needs_followup=False
    elif re.fullmatch(r"aller au rendez[- ]vous fixé par [\w -]+",clue):
        district=native.get("subareas",{}).get(first["lieu"]["sous_zone"],{}).get("nom","")
        noun=district.casefold().strip().replace("’","'")
        if len(noun.split())<2 or first["lieu"]["monde"]<=0:
            return None
        arrival_prefix=r"(?:dans la |dans le |dans les |dans l')"
        needs_followup=True
    else:
        return None
    acts=card["actions_locales"]
    optional=re.compile(r"\b(?:facultatif|optionnel|si tu|si vous|ou bien)\b",re.I)
    for i,line in enumerate(acts[anchor+1:anchor+8],anchor+1):
        if line.startswith(META):
            continue
        coords={tuple(map(int,p)) for p in PICK["XY"].findall(line)}
        if not coords or coords=={pickup_xy}:
            header=card["actions_locales"][anchor]
            actor_names=native["npcs"].values() if header.startswith("Départ déclaré") else ()
            if _pickup_dialogue(line,starter,known_actors=actor_names) or line.startswith(("Prévoyez :", "Prévois :")):
                continue
            return None
        if coords!={expected} or optional.search(line):
            return None
        normalized=line.casefold().replace("’","'")
        arrival=re.search(r"\b(?:allez|va|rendez-vous|rends-toi) "+arrival_prefix
                          +re.escape(noun)+r"\b",normalized)
        if not arrival or DOOR.search(normalized):
            return None
        if needs_followup:
            after=[t for t in acts[i+1:i+4] if not t.startswith(META)]
            if not after or not RETURN["DIRECT"].search(after[0]):
                return None
            places={tuple(map(int,p)) for p in PICK["XY"].findall(after[0])}
            if places and places!={expected}:
                return None
        return first
    return None

def _first(native,record,card,pickup,pickup_npc,decoded=None,*,witnesses=None):
    """Corroborate the first mapped dialogue against the card after its pickup."""
    if not record.get("journal_relié") or not record.get("phases"):
        return None
    loc0=native["mapsinformation"].get(pickup,{})
    pickup_xy=tuple(loc0.get(k) for k in ("posX","posY"))
    pnj0=native["npcs"].get(pickup_npc,{}).get("nom","")
    anchor=PICK["_anchor"](card,pnj0,pickup_xy)
    first=record["phases"][0]["actions"][0]
    loc=first.get("lieu")
    npc=first.get("pnj")
    if not loc:
        return INDOOR["palace_dialogue"](native,card,first,pickup,pickup_npc,decoded,witnesses)
    if anchor is None:
        return None
    if first.get("genre")=="interaction" and loc["carte"]==pickup:
        raw=native["questobjectives"].get(first["objectif"],{})
        title=(decoded or {}).get(first["objectif"],{}).get("titre","")
        region=_is_entry_dialogue(title,pnj0)
        if raw.get("typeId")!=0 or raw.get("mapId")!=pickup or not region:
            return None
        # Only the very first actual authored action can corroborate an entrance
        # dialog before the next location; do not jump over a waypoint.
        actions=[line for line in card["actions_locales"][anchor+1:anchor+5] if not line.startswith(META)]
        if not actions:
            return None
        t=actions[0]
        xy={tuple(map(int,p)) for p in PICK["XY"].findall(t)}
        if (PICK["fold"](pnj0) in PICK["fold"](t) and RETURN["DIRECT"].search(t)
                and PICK["fold"]("demander à entrer dans "+region) in PICK["fold"](t)
                and (not xy or xy=={pickup_xy})):
            return first
        return None
    if first.get("genre")=="interaction":
        title=(decoded or {}).get(first["objectif"],{}).get("titre","")
        return _scripted_waypoint(native,card,anchor,first,pickup_xy,pnj0,title)
    if npc and first.get("genre") in {"dialogue","item"} and loc["carte"]!=pickup:
        substantive=[line for line in card["actions_locales"][anchor+1:anchor+7] if not line.startswith(META)]
        if len(substantive)>=3 and _pickup_dialogue(substantive[0],pnj0):
            initial=substantive[1:]
            if initial[0].startswith(("Prévoyez :", "Prévois :")) and not PICK["XY"].search(initial[0]):
                initial=initial[1:]
            siblings=record["phases"][0]["actions"][1:]
            if len(initial)>=2 and (proof:=FIRST_VISIT["prove"](native,card,first,decoded,opening=substantive[0],
                    note=initial[0],following=initial[1],witnesses=witnesses,
                    next_goal=siblings[0] if siblings else None,craft=initial[2] if len(initial)>2 else None)):
                return proof
    if not npc or first.get("genre")!="dialogue":
        return None
    name=native["npcs"].get(npc,{}).get("nom","")
    want=PICK["fold"](name)
    lead=PICK["fold"](pnj0)
    if not want or not lead:
        return None
    expected=tuple(loc["coordonnées"])
    for line in card["actions_locales"][anchor+1:anchor+9]:
        if line.startswith(META):
            continue
        xy={tuple(map(int,p)) for p in PICK["XY"].findall(line)}
        if xy and xy not in ({expected},{pickup_xy}):
            return None
        wording=PICK["fold"](line)
        # Named dialogue plus its native map identity; relative directions
        # are not used to reconstruct a route.
        if want in wording and RETURN["DIRECT"].search(line) and (not xy or xy=={expected}):
            return first
        if DOOR.search(line.casefold()):
            return None
        if RETURN["DIRECT"].search(line) and lead not in wording and not _pickup_dialogue(line,pnj0):
            return None
    return None


def _first_work(native,record,card,pickup,npc,decoded):
    where=native["mapsinformation"].get(pickup,{})
    xy=tuple(where.get(k) for k in ("posX","posY"))
    name=native["npcs"].get(npc,{}).get("nom","")
    anchor=PICK["_anchor"](card,name,xy)
    if anchor is None:
        return None
    lines=[x for x in card["actions_locales"][anchor+1:anchor+11] if not x.startswith(META)]
    if not lines or not _pickup_dialogue(lines[0],name):
        return None
    return PHASE_WORK["assess"](native,decoded,record,lines[1:],pickup,opening=lines[0])


def assess(plan,native,geographic,links,relays,*,compiled=None,landmarks=None):
    compare=walking_comparator(native,links)
    rows=plan["etapes"]
    rank={r["quete"]:i for i,r in enumerate(rows)}
    geo=geographic["quêtes"]
    npc_witnesses=RETURN_PNJ["index"](native,geographic)
    decoded=(compiled or {}).get("objectifs_expliqués")
    def terminal(record, card):
        return _terminal(native,record,card,decoded,landmarks,npc_witnesses)
    data=[]
    for group in relays:
        for entry in group["prises"]:
            q=entry["cible"]
            pos=rank.get(q)
            if pos is None or pos==0:
                continue
            prev=rows[pos-1]
            record=dict(quête=q,titre=rows[pos]["nom"],fiche=pos+1,précédente=prev["quete"])
            a=terminal(geo.get(prev["quete"],{}),prev)
            if a and a.get("preuve_fin"):
                record["preuve_du_rendu"]=a["preuve_fin"]
                if a.get("carte_avant_sortie"):
                    record["carte_avant_sortie"]=a["carte_avant_sortie"]
                if a.get("quêtes_témoins"):
                    record["quêtes_témoins_du_rendu"]=a["quêtes_témoins"]
            goal=_first(native,geo.get(q,{}),rows[pos],entry["carte"],entry["pnj_de_prise"],decoded,witnesses=npc_witnesses)
            if not goal:
                if work:=_first_work(native,geo.get(q,{}),rows[pos],entry["carte"],entry["pnj_de_prise"],decoded):
                    record["premier_travail_documenté"]=work
                    if work["nature"]=="dialogue_de_rôle_à_l_arrivée":
                        goal=dict(objectif=work["objectif"],lieu=work["lieu"])
                    elif work["nature"]=="entrée_de_donjon_sur_la_carte_de_prise":
                        # The entry is a physical stop; the boss objective belongs to an interior map.
                        goal=dict(objectif=None,lieu={"carte":work["entrée_extérieure"]})
                    else:
                        data.append(record | dict(état="non_calculable", raison={
                            "combats_de_zone":"combat_de_zone_sans_carte_fixe",
                            "ateliers_de_fabrication":"ateliers_connus_sans_ordre_imposé",
                            "collecte_si_stock_manquant":"collecte_de_zone_si_stock_manquant",
                        }[work["nature"]],
                            rendu_précédent_attesté=a is not None,
                            carte_du_rendu=a["lieu"]["carte"] if a else None))
                        continue
            if goal and (proof:=goal.get("preuve_approche")):
                record["preuve_du_premier_arrêt"]=proof
                record["accès_intérieur_non_vérifié"]=True
                if goal.get("quêtes_témoins"):
                    record["quêtes_témoins_du_premier_arrêt"]=goal["quêtes_témoins"]
                if goal.get("fabrication"):
                    record["objectif_de_fabrication"]=goal["fabrication"]
                if goal.get("objet_à_montrer"):
                    record["objet_à_montrer"]=goal["objet_à_montrer"]
                    record["quantité_à_montrer"]=goal["quantité"]
            if not a and goal and goal["lieu"]["carte"]==entry["carte"]:
                data.append(record | dict(origines=dict(rendu=None,prise=entry["carte"],premier_arrêt=entry["carte"]),
                          objectifs=dict(rendu=None,premier_arrêt=goal["objectif"]))
                      | compare(None,entry["carte"],entry["carte"]))
                continue
            if not goal and (mandatory:=INDOOR["required_return"](native,geo.get(q,{}),rows[pos],
                                                                  entry["carte"],entry["pnj_de_prise"],decoded)):
                # The verified check is mandatory even if the acquisition route
                # is unknown. Do not silently substitute it for the first stop.
                data.append(record | dict(retour_obligatoire=mandatory,premier_arrêt_attesté=False,
                                  carte_du_rendu=a["lieu"]["carte"] if a else None)
                            | compare(None,entry["carte"],entry["carte"]))
                continue
            if not a or not goal:
                visited=geo.get(prev["quete"],{}).get("phases",[])
                discovery=(goal and not a and len(visited)==1 and len(visited[0]["actions"])>=2 and
                           all(x.get("genre")=="discover" and x.get("lieu") for x in visited[0]["actions"]))
                data.append(record | dict(état="non_calculable",
                    raison="visites_multiples_sans_dernière_carte_attestée" if discovery else "repère_du_guide_non_recoupé",
                    rendu_précédent_attesté=a is not None,premier_arrêt_attesté=goal is not None,
                    preuves_partielles=dict(carte_du_rendu=a["lieu"]["carte"] if a else None,
                                            carte_du_premier_arrêt=goal["lieu"]["carte"] if goal else None)))
                continue
            a_id,pick,b_id=a["lieu"]["carte"],entry["carte"],goal["lieu"]["carte"]
            data.append(record | dict(origines=dict(rendu=a_id,prise=pick,premier_arrêt=b_id),
                                       objectifs=dict(rendu=a["objectif"],premier_arrêt=goal["objectif"]))
                        | compare(a_id,pick,b_id))
    return dict(relais=data, états=dict(Counter(r["état"] for r in data)),
                lacunes=dict(Counter(r["raison"] for r in data if r["état"]=="non_calculable")),
                revisites_de_donjon=DUNGEON_REVISITS["scan"](plan,native,geographic,terminal),
                temps_mesuré=False, périmètre="marche cardinale du sous-graphe local, sans changement des objectifs")

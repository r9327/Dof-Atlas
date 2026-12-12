"""Plan the actual missing contents of a documented mid-quest success gate."""
from collections import defaultdict
from functools import lru_cache


def typed_launch(native, record, q, parse):
    quest=native["quests"].get(q,{})
    raw=quest.get("startCriterion") or ""
    try:
        atoms=parse(raw) if raw else [frozenset()]
    except ValueError:
        return None
    facts=record.get("conditions_expliquées",())
    if (record.get("critère_natif")!=raw or record.get("alternatives_non_tranchées")
            or record.get("conditions_non_interprétées") or len(atoms)!=1
            or set(atoms[0])!={f["critère"] for f in facts}):
        return None
    level=0
    before=set()
    inventory={}
    for f in facts:
        k=f["type"]
        if k=="niveau" and f["comparaison"] in (">",">="):
            level=max(level,f["valeur"]+(f["comparaison"]==">"))
        elif k=="fin_de_quête" and f["quête"]!=q:
            before.add(f["quête"])
        elif k in {"objet_en_inventaire","quantité_en_inventaire"} and (
                f.get("présence") is True or f.get("minimum",0)>0):
            inventory[f["objet"]]=max(f.get("minimum",1),inventory.get(f["objet"],0))
        else:
            return None
    return (level,before,inventory) if level<=200 else None


def geometry_order(rows, portal):
    """Minimize the between-card coordinate proxy only on fully comparable blocks."""
    keys=sorted(rows)
    if not keys or len(keys)>9:
        return None
    points=[p for q in keys for p in (rows[q]["visite"],rows[q]["rendu"])]
    common=portal.get("monde")
    common_area=portal.get("sous_zone")
    if any(not p or p.get("monde")!=common or p.get("sous_zone")!=common_area for p in points):
        return None
    cost=lambda a,b:sum(abs(x-y) for x,y in zip(a["xy"],b["xy"],strict=True))
    full=(1<<len(keys))-1
    mask=[sum(1<<j for j,p in enumerate(keys) if p in rows[q]["avant"]) for q in keys]

    @lru_cache(maxsize=None)
    def visit(done,last):
        point=portal if last<0 else rows[keys[last]]["rendu"]
        if done==full:
            return cost(point,portal),()
        options=[]
        for i,q in enumerate(keys):
            if done&(1<<i) or mask[i]&~done:
                continue
            if (nxt:=visit(done|(1<<i),i)) is not None:
                options.append((cost(point,rows[q]["visite"])+nxt[0],(q,*nxt[1])))
        return min(options,default=None)
    return visit(0,-1)


def compile_lots(native, compiled, conditions, access_items, parse, api, *, excluded, texts):
    def xy(mid):
        m=native["mapsinformation"].get(mid,{})
        x,y=m.get("posX"),m.get("posY")
        if all(type(v) is int and abs(v)<=1000 for v in (x,y)):
            return dict(carte=mid,xy=(x,y),monde=m.get("worldMap"),sous_zone=m.get("subAreaId"))
        return None

    def trace(q):
        if not compiled["quêtes"].get(q,{}).get("journal_relié"):
            return []
        rows=api["actions_of"](compiled,q)
        return rows if rows and None not in rows else []

    blocks=[]
    for gate in access_items.get("succès_en_cours",()):
        if gate.get("prérequis_de_prise") or excluded(gate["quête"]):
            continue
        need=set(gate["objectifs_de_quêtes"])
        rows={}
        for q in sorted(need):
            quest=native["quests"].get(q)
            if (not quest or quest.get("isEvent") or excluded(q) or not (journal:=trace(q))
                or not (launch:=typed_launch(native,conditions["quêtes"].get(q,{}),q,parse))):
                break
            floor,before,inventory=launch
            starts=quest.get("startPosition") or []
            trigger=access_items["déclencheurs"].get(q)
            finish=xy(journal[-1]["carte"])
            if trigger:
                # The visit is the first documented conversation after use,
                # never a guessed start map or NPC for the item itself.
                visit=xy(trigger.get("premier_rendez_vous",{}).get("carte"))
                point={"zone":trigger.get("premier_rendez_vous",{}).get("zone")} if visit else None
                if starts:
                    break
            elif len(starts)==1:
                entry=starts[0]
                point=api["local_point"](native,entry["mapId"],entry["npcId"])
                visit=xy(entry["mapId"])
            else:
                break
            if not (point and visit and finish):
                break
            sources={}
            for item,qty in inventory.items():
                witnesses=[w for w in access_items["fabrications"] if w["objet"]==item
                           and q in w["quêtes_demandant_de_posséder"]]
                if len(witnesses)!=1 or not native["items"].get(item,{}).get("nom"):
                    break
                sources[item]=witnesses[0]
            else:
                detail=texts(q,journal,trigger)
                if not detail:
                    break
                base=api["card"](q,native,point,floor,parents=before,
                                residual=[f["critère"] for f in conditions["quêtes"][q]["conditions_expliquées"]
                                          if f["type"] in ("quantité_en_inventaire","objet_en_inventaire")])
                base.update(actions_locales=list(detail),préparation_de_succès=gate["succès"],
                            prealables_affichables=([f"Niveau de prise : {floor} minimum."] if floor else [])+
                                [f"Quête à terminer avant la prise : {native['quests'][p]['nom']}." for p in sorted(before)]+
                                [f"À avoir pour lancer : {count} × {native['items'][item]['nom']}."
                                 for item,count in sorted(inventory.items())])
                if trigger:
                    base["depart_canon"]={}
                    base["déclenchement_par_objet"]=trigger["objet"]
                # Distinguish ordinary consumables before a documented early
                # dialogue from quest objects earned later in the journal.
                prepared=defaultdict(int)
                for action in journal:
                    ent=action.get("entités",{})
                    item=native["items"].get(ent.get("objet"),{})
                    kind=native["itemtypes"].get(item.get("typeId"),{})
                    if (not trigger and action.get("carte")==point.get("map_id")
                            and action.get("genre")=="item" and ent.get("usage_objet")=="donner"
                            and item.get("nom") and kind.get("categoryId") in (1,2)
                            and type(ent.get("quantite")) is int and ent["quantite"]>0):
                        prepared[item["nom"]]+=ent["quantite"]
                if prepared:
                    base["prealables_affichables"].append(
                        "À préparer pour le dialogue suivant : "+", ".join(f"{n} × {name}" for name,n in prepared.items())+".")
                rows[q]=dict(fiche=base,visite=visit,rendu=finish,avant=before,minimum=floor,
                             objets_préalables=sources,origine=compiled["quêtes"][q]["objectifs"])
                continue
            break
        if set(rows)!=need:
            blocks.append(dict(porte=gate,raison="lot incomplet : prise, journal ou objet non recoupé"))
            continue
        # The point at the gate is witnessed in the game's own journal.
        anchors={act["carte"] for act in trace(gate["quête"])
                 if act.get("position")==gate["position"] and act.get("carte") in native["mapsinformation"]}
        atr=[xy(m) for m in sorted(anchors)]
        if (not atr or any(not p or p["sous_zone"]!=atr[0]["sous_zone"] or p["monde"]!=atr[0]["monde"]
                          for p in atr)):
            blocks.append(dict(porte=gate,raison="sous-zone de la porte ambiguë"))
            continue
        blocks.append(dict(porte=gate,fiches=rows,repère=atr[0]))
    return blocks


def apply(plan, blocks, access, *, phase_hosts=None):
    """Insert a whole late-level preparation kit; never move unrelated rows."""
    phase_hosts=phase_hosts or {}
    output=list(plan["etapes"])
    reports,rejected=[],[]
    for block in blocks:
        gate=block["porte"]
        q=gate["quête"]
        rank={row["quete"]:i for i,row in enumerate(output)}
        if q not in rank:
            continue
        if "raison" in block:
            rejected.append(dict(quête=q,raison=block["raison"]))
            continue
        rows=block["fiches"]
        needs=set(rows)
        if needs<=rank.keys():
            if any(rank[n]>=rank[q] for n in needs):
                rejected.append(dict(quête=q,raison="fiches préexistantes hors de la fenêtre"))
            continue
        # An on-the-way acceptance can count in the route, but not as a
        # simulated completion or as an excuse to drop the verification.
        cues={x["quête"]:x for x in access["accès"] if x.get("sur_le_trajet")}
        early={n:cues[n]["hôte"] for n in needs if n in cues and cues[n]["hôte"] in rank}
        missing=needs-rank.keys()-early.keys()
        if not missing:
            continue
        anchor=phase_hosts.get(q,q)
        if anchor not in rank or rank[anchor]>rank[q]:
            rejected.append(dict(quête=q,raison="place d'ouverture du parent non confirmée"))
            continue
        slot=rank[anchor]
        existing={n for n in needs if n in rank}
        if (any(rank[n]>=slot for n in existing) or any(rank[h]>=slot for h in early.values())
                or any(rank.get(p,len(output))>=slot for n in missing
                       for p in (rows[n]["avant"]-missing)-early.keys())
                or any(rank.get(w["quête_productrice"],len(output))>=slot
                       for n in missing for w in rows[n]["objets_préalables"].values())
                or any(missing&(set(r.get("prerequis",()))|set(r.get("ordre_avant",()))) for r in output[:slot])
                or any(rows[n]["avant"]&early.keys() for n in missing)):
            rejected.append(dict(quête=q,raison="prise ou préparation antérieure manquante"))
            continue
        required_level=max(rows[n]["minimum"] for n in missing)
        if (output[slot].get("niveau_indicatif") or 0)<required_level:
            rejected.append(dict(quête=q,raison="niveau du passage inférieur au vrai minimum"))
            continue
        # Gate may be an interior cave. Estimate on its documented
        # coordinates using one same-subarea outdoor visit group. Never
        # identify an exterior map by equal coordinates or assign a walking edge.
        p=block["repère"]
        groups=defaultdict(set)
        for n in missing:
            a,b=(rows[n][kind] for kind in ("visite","rendu"))
            if (a["sous_zone"]==b["sous_zone"]==p["sous_zone"]
                    and a["monde"]==b["monde"] and type(a["monde"]) is int and a["monde"]>0):
                groups[a["monde"]].add(n)
        winner=sorted(groups,key=lambda w:(-len(groups[w]),w))
        if winner and (len(winner)==1 or len(groups[winner[0]])>len(groups[winner[1]])):
            on_site=groups[winner[0]]
            p={**p,"monde":winner[0],"carte":None}
        else:
            on_site=set()
        elsewhere=missing-on_site
        done=[]
        while len(done)<len(elsewhere):
            ready=sorted(n for n in elsewhere if n not in done and rows[n]["avant"]&missing<=set(done))
            if not ready:
                break
            done.append(ready[0])
        if len(done)!=len(elsewhere):
            rejected.append(dict(quête=q,raison="aller-retour interzone nécessaire sans ordre recoupé"))
            continue
        # Let incidental monster fights happen before asking the player
        # to farm a trigger item; not a new game prerequisite.
        order_rows={n:rows[n] for n in on_site}
        normal={n for n in on_site if not rows[n]["fiche"].get("déclenchement_par_objet")}
        for n in on_site-normal:
            if all(n not in rows[other]["avant"] for other in normal):
                order_rows[n]={**rows[n],"avant":rows[n]["avant"]|normal}
        measured=geometry_order(order_rows,p)
        if measured:
            distance,local=measured
        else:
            distance,local=None,()
            while len(local)<len(on_site):
                ready=sorted(n for n in on_site if n not in local and rows[n]["avant"]&missing<=set(done)|set(local))
                if not ready:
                    break
                local=(*local,ready[0])
            if len(local)!=len(on_site):
                rejected.append(dict(quête=q,raison="ordre local incohérent"))
                continue
        sequence=[*done,*local]
        output[slot:slot]=[dict(rows[n]["fiche"]) for n in sequence]
        reports.append(dict(succès=gate["succès"],nom_succès=gate["nom_succès"],porte=q,ancre=anchor,
                            déjà_placées=sorted(existing),sur_passage_antérieur=early,ordre=sequence,
                            visites_départ_dans_la_sous_zone=list(local),minimum=required_level,
                            proxy_coordonnées_entre_fiches=distance,retours_non_mesurés=True,aucun_chemin_complet_déduit=True))
    return output,dict(lots=reports,différés=rejected)


def check(plan):
    ids=[r["quete"] for r in plan["etapes"]]
    rank={q:i for i,q in enumerate(ids)}
    for g in plan.get("lots_avant_une_porte",()):
        span=g["ordre"]+[g["ancre"]]
        st=rank[span[0]]
        if (ids[st:st+len(span)]!=span or rank[g["ancre"]]>rank[g["porte"]]
                or any(rank[q]>=st for q in g["sur_passage_antérieur"].values())):
            raise ValueError(f"Lot de succès hors fenêtre : {g['succès']}")


def journal_text(q,journal,trigger):
    lines=[]
    if trigger:
        who=trigger["premier_rendez_vous"]
        x,y=who["position"]
        monsters=", ".join(r["nom"] for r in trigger["monstres"])
        lines.extend((f"Avant d’entrer au donjon, obtiens « {trigger['nom_objet']} » sur {monsters}, puis utilise-le.",
                      f"[{x}, {y}] · Ensuite, parle à {who['pnj']}. Ce n’est pas le point de lancement."))
    previous=None
    for goal in journal:
        line=goal["titre"]
        if goal.get("position") and goal.get("carte")!=previous:
            x,y=goal["position"]
            line=f"[{x}, {y}] · {line}"
        elif not goal.get("position"):
            line+=" (position non fournie par le journal)"
        previous=goal.get("carte")
        lines.append(line)
    return lines if 0<len(lines)<=850 and all(len(line)<=1000 for line in lines) else []


def render(plan, native):
    by_id={r["quete"]:r for r in plan["etapes"]}
    for lot in plan.get("lots_avant_une_porte",()):
        need=lot["nom_succès"]
        first=by_id[lot["ordre"][0]]
        last=by_id[lot["ordre"][-1]]
        first["actions_locales"].insert(0,f"Préparation · Termine ce lot pour « {need} » "
                    "avant la porte du parcours Dofus. Les quêtes déjà terminées ne sont pas à refaire.")
        for n in lot["sur_passage_antérieur"]:
            title=native["quests"][n]["nom"]
            first["prealables_affichables"].insert(0,f"Vérifie « {title} », signalée à ton premier passage.")
        last["actions_locales"].append(f"Une fois les quêtes de la liste terminées, valide « {need} » "
                                       "avant de poursuivre le guide.")

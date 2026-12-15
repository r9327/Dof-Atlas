"""One ordered briefing per proved dungeon visit. Never grants quest progress."""
from collections import Counter, defaultdict
from copy import deepcopy
from pathlib import Path
from runpy import run_path

ROOT = Path(__file__).parent
EXIT = run_path(str(ROOT / "compiler-actions-avant-sortie.py"))
TIMING = run_path(str(ROOT / "compiler-conditions-combat-atlas.py"))
PAIRS = run_path(str(ROOT / "compiler-passages-combats.py"))
norm = EXIT["norm"]
contains = EXIT["contains"]


def _journal(compiled, q):
    j = compiled["quêtes"].get(q, {})
    return j.get("objectifs", ()) if j.get("journal_relié") else ()


def exact_fight(native, catalog, compiled, q, oid):
    if _journal(compiled, q).count(oid) != 1:
        return None
    return EXIT["reference_fight"](native, catalog, compiled["objectifs_expliqués"].get(oid, {}))


def independent(native, cards, quests):
    """Known permanent launch rules; neither quest can require the other's end."""
    def parents(q):
        row = native["quests"].get(q)
        if not row or row.get("isEvent") or row.get("repeatType"):
            return None
        parsed = PAIRS["launch"](row.get("startCriterion"))
        if parsed is None:
            return None
        card = cards.get(q, {})
        return parsed[0] | set(card.get("prerequis", ())) | set(card.get("ordre_avant", ()))

    def reaches(q, target, seen):
        for parent in parents(q) or ():
            if parent == target or (parent not in seen and reaches(parent, target, seen | {parent})):
                return True
        return False

    from itertools import permutations
    return (len(quests)>=2 and len(quests)==len(set(quests))
            and all(parents(q) is not None for q in quests)
            and not any(reaches(a,b,{a}) for a,b in permutations(quests,2)))


def _exit_step(ref, cid, q, oid, action, *, source=None):
    e = action.get("entités", {})
    return dict(quête=q, objectif=oid, après_objectif_de_combat=cid, lieu=list(ref),
                carte=action["carte"], pnj=e.get("pnj"), nom_pnj=e.get("nom_pnj"),
                genre=action["genre"], action=action["titre"], source=source)


def _same_actor_return(native, catalog, compiled, ref, q, cid, fact, lines, at):
    """A proved pre-fight actor plus an explicit source warning after the fight."""
    ids = _journal(compiled, q)
    records = compiled["objectifs_expliqués"]
    pos = ids.index(cid)
    after = ids[pos + 1:pos + 2]
    if pos == 0 or ids[pos - 1] != fact["objectif"] or not after or not fact.get("pnj"):
        return None
    oid = after[0]
    post = records.get(oid, {})
    if post.get("genre") != "dialogue" or post.get("entités", {}).get("pnj") != fact["pnj"]:
        return None
    loc = EXIT["objective_location"](native, catalog, post)
    if not loc or loc[0] != ref[0] or loc[1] == ref[1]:
        return None
    boss = EXIT["actor"](fact["boss"])
    combat = [i for i, t in enumerate(lines) if i > at
              and EXIT["COMBAT_START"].search(norm(t)) and contains(norm(t), boss)
              and not contains(norm(t), norm(fact["acteur"]))
              and not TIMING["LAUNCH"].search(norm(t))
              and not EXIT["OPTION"].search(norm(t)) and not EXIT["BRANCH"].search(norm(t))]
    reminders = [i for i, t in enumerate(lines) if EXIT["action_hints"](t)[0] == "action"
                 and EXIT["EXIT"].search(norm(t))
                 and any(kind == "dialogue" and contains(detail, EXIT["actor"](fact["acteur"]))
                         for kind, detail, _ in EXIT["action_hints"](t)[1])]
    if len(combat) != 1 or len(reminders) != 1 or not 0 < reminders[0] - combat[0] <= 2:
        return None
    return _exit_step(ref, cid, q, oid, post, source=fact["source"])


def _proper_anchor(card, native, ref, exit_fact=None, time_fact=None):
    lines = card["actions_locales"]
    # Don't count a previously compiled briefing as another visit.
    plain = ["" if t.startswith("Passage de combat · ") else t for t in lines]
    if time_fact:
        return TIMING["_anchor"](plain, time_fact, native)
    if exit_fact is None:
        d = native["dungeons"][ref[0]]
        exit_fact = dict(nom_donjon=d["nom"], boss_du_donjon=[native["monsters"][ref[2]]["nom"]])
    return EXIT["_entry"](plain, exit_fact)


def _phase_line(title, parts):
    return f"Passage de combat · {title} — " + " ".join(
        f"{phase} : {' '.join(sentences)}" for phase, sentences in parts if sentences
    )


def _if_goal(title, quest, body):
    return f"Si « {title} » est l’objectif actif de « {quest} », {body}"


def _finish(entry, title):
    if entry.get("après_sortie"):
        action=(f"parle à {entry['nom_pnj']}" if entry["genre"]=="dialogue"
                else "découvre cette carte")
        return _if_goal(entry["action"],title,
                        f"{action} sur la carte {entry['carte']} après les objectifs intérieurs et la sortie.")
    if entry["genre"] == "dialogue" and entry["nom_pnj"]:
        action = f"parle à {entry['nom_pnj']}"
    elif entry["genre"] == "discover":
        action = "passe par la salle de sortie"
    else:
        action = "fais-le"
    return _if_goal(entry["action"], title, f"{action} avant de quitter le donjon.")


def _shared_exit_posts(native, catalog, compiled, ref, proposal):
    """Only a full, ordered post-fight tail on one interior map then the exact exit."""
    exit_map=proposal.get("carte_sortie_recoupée")
    dungeon=native["dungeons"][ref[0]]
    if (type(exit_map) is not int or exit_map<=0 or dungeon.get("exitMapId")!=exit_map
            or exit_map not in native["mapsinformation"] or catalog["by_map"].get(exit_map)):
        return None
    records=compiled["objectifs_expliqués"]
    posts=[]
    interior_maps=set()
    for member in proposal["quêtes"]:
        q,cid=member["quête"],member["objectif_partagé"]
        ids=_journal(compiled,q)
        native_ids=[]
        for sid in native["quests"][q].get("stepIds") or ():
            step=native["queststeps"].get(sid,{})
            objectives=step.get("objectiveIds") or ()
            if (step.get("questId")!=q or not objectives or any(
                    native["questobjectives"].get(oid,{}).get("stepId")!=sid for oid in objectives)):
                return None
            native_ids.extend(objectives)
        if list(ids)!=native_ids or len(native_ids)!=len(set(native_ids)):
            return None
        tail=ids[ids.index(cid)+1:]
        if not tail:
            return None
        if member["après"]!=[dict(objectif=oid,carte=records.get(oid,{}).get("carte"),
                                  action=records.get(oid,{}).get("titre")) for oid in tail]:
            return None
        left=False
        for oid in tail:
            row=records.get(oid,{})
            raw=native["questobjectives"].get(oid,{})
            mid,kind=row.get("carte"),row.get("genre")
            typ=raw.get("typeId")
            params=raw.get("parameters") or {}
            ent=row.get("entités") or {}
            if (type(mid) is not int or mid<=0 or mid not in native["mapsinformation"]
                    or raw.get("id")!=oid or raw.get("mapId")!=mid
                    or row.get("type")!=typ or params.get("numParams")!=1
                    or not isinstance(row.get("titre"),str) or not row["titre"].strip()):
                return None
            if kind=="dialogue" and typ in (1,9):
                npc=params.get("parameter0")
                name=native["npcs"].get(npc,{}).get("nom")
                if type(npc) is not int or npc<=0 or ent.get("pnj")!=npc or not name or ent.get("nom_pnj")!=name:
                    return None
            elif kind=="discover" and typ==4:
                label=params.get("parameter0")
                if type(label) is not int or label<=0 or ent.get("libelle_natif")!=label or params.get("dungeonOnly"):
                    return None
            else:
                return None
            outside=mid==exit_map
            if outside:
                if params.get("dungeonOnly") not in (0,False):
                    return None
                left=True
            else:
                if left or mid==ref[1] or catalog["by_map"].get(mid)!= {ref[0]}:
                    return None
                interior_maps.add(mid)
            post=_exit_step(ref,cid,q,oid,row)
            if outside:
                post["après_sortie"]=True
            posts.append(post)
    if len(interior_maps)>1 or not any(p.get("après_sortie") for p in posts):
        return None
    # Stable within each quest: all interior actions before leaving once.
    return sorted(posts,key=lambda p:bool(p.get("après_sortie")))


def _paired(native, catalog, compiled, cards, proposal, *, cardinal_route=None):
    if not proposal.get("documenté_sans_jeu") or len(proposal.get("quêtes", ())) not in (2,3):
        return None
    left,*others = proposal["quêtes"]
    right=others[0]
    members=[left,*others]
    qs = [x["quête"] for x in members]
    if not all(q in cards for q in qs) or not independent(native, cards, qs):
        return None
    refs = [exact_fight(native, catalog, compiled, q, e["objectif_partagé"])
            for q, e in zip(qs, members, strict=True)]
    if not refs[0] or any(ref!=refs[0] for ref in refs[1:]):
        return None
    ref = refs[0]
    if ref != (proposal["donjon"], proposal["carte_boss"], proposal["monstre"]):
        return None
    dungeon = native["dungeons"][ref[0]]
    entrance=proposal["carte_entrée"]
    if entrance!=dungeon["entranceMapId"]:
        return None
    exterior=any(v["carte_de_prise"]!=entrance for v in others)
    early=exterior or any(v.get("préparatifs_sur_prise") for v in members)
    if early and len(members)!=2:
        return None
    if exterior:
        path=PAIRS["pickup_path"](left["carte_de_prise"],right["carte_de_prise"],
                                  entrance,cardinal_route,catalog["by_map"])
        if path is None or proposal.get("trajet_de_prise")!=path:
            return None
    elif proposal.get("trajet_de_prise"):
        return None
    if early:
        # Early instructions must refer to the exact native launch anchors.
        for e in members:
            q,mid=e["quête"],e["carte_de_prise"]
            start=native["quests"][q].get("startPosition") or []
            loc=native["mapsinformation"].get(mid,{})
            if (len(start)!=1 or start[0].get("mapId")!=mid
                    or start[0].get("npcId")!=e.get("pnj_de_prise")
                    or native["npcs"].get(start[0].get("npcId"),{}).get("nom")!=e["pnj"]
                    or [loc.get("posX"),loc.get("posY")]!=e["position"]
                    or cards[q]["nom"]!=e["titre"]):
                return None
    # Replay the same preparation rule as the pair compiler.
    records = compiled["objectifs_expliqués"]
    preparations = []
    at_pickup = defaultdict(list)
    exterior_preparations = []
    posts = []
    exit_map=dungeon.get("exitMapId")
    shared_exit=any(e.get("après") and (
        e["après"][0]["carte"]==exit_map or
        "carte_sortie_recoupée" in proposal and
        e["après"][0]["carte"]==proposal["carte_sortie_recoupée"]) for e in members)
    for e in members:
        q, cid = e["quête"], e["objectif_partagé"]
        ids = _journal(compiled, q)
        pos = ids.index(cid)
        prior=PAIRS["preparation_anchors"](records,ids[:pos],e["carte_de_prise"],entrance,
                                          catalog["by_map"])
        if prior is None or e["avant"]!=[w["action"] for w in prior]:
            return None
        outside=[w for w in prior if w["carte"]!=entrance]
        if e.get("préparatifs_sur_prise")!=(prior if outside else None):
            return None
        for w in prior:
            mid=w["carte"]
            if mid==entrance:
                preparations.append(_if_goal(w["action"],e["titre"],"fais-le à l’entrée."))
            else:
                at_pickup[q].append(_if_goal(w["action"],e["titre"],
                                            f"fais-le sur la carte {mid} avant de partir."))
                exterior_preparations.append(w|{"quête":q})
        # Ordinary groups keep the historical first-interior-objective scope.
        # An exterior exit requires the full native tail for every member.
        if shared_exit:
            continue
        tail = ids[pos+1:pos+2]
        if not tail:
            return None
        oid = tail[0]
        witness = records.get(oid, {})
        if not e.get("après") or e["après"][0]!=dict(objectif=oid,carte=witness.get("carte"),
                                                   action=witness.get("titre")):
            return None
        loc = EXIT["objective_location"](native, catalog, witness)
        if (not loc or loc[0] != ref[0] or loc[1] == ref[1]
                or witness["genre"] not in {"dialogue", "discover"}):
            return None
        posts.append(_exit_step(ref, cid, q, oid, witness))
    if shared_exit:
        posts=_shared_exit_posts(native,catalog,compiled,ref,proposal)
        if posts is None:
            return None
    at = _proper_anchor(cards[qs[0]], native, ref)
    if at is None:
        return None
    starts=[]
    for e in others:
        start = native["quests"][e["quête"]].get("startPosition") or []
        if len(start) != 1 or start[0].get("mapId") != e["carte_de_prise"] or not start[0].get("npcId"):
            return None
        starts.append(start[0]["npcId"])
    x, y = right["position"]
    ticket = ", ".join(f"{e['quantité']} × {e['nom']}" for e in proposal["clés"])
    if proposal["trousseau_autorisé"]:
        ticket += " (ou trousseau disponible)"
    paid = " Abonnement requis." if any(v["abonnement"] for v in members) else ""
    prep = (f"Si ses prérequis sont remplis, prends aussi « {right['titre']} » auprès de {right['pnj']} "
            f"[{x}, {y}]. Vérifie l’accès, le niveau {proposal['niveau_requis']} et {ticket}.{paid}")
    if early:
        at=0  # Warn before the first quest's trip, never at the already reached entrance.
    if exterior:
        prep=(f"Après avoir pris « {left['titre']} », si ses prérequis sont remplis, prends aussi "
              f"« {right['titre']} » auprès de {right['pnj']} [{x}, {y}] "
              f"(carte {right['carte_de_prise']}) avant de rejoindre le donjon. "
              f"Vérifie l’accès, le niveau {proposal['niveau_requis']} et {ticket}.{paid} "
              "Si cette prise n’est pas possible, conserve le parcours prévu.")
    elif early:
        prep="Puis rejoins l’entrée. "+prep+" Sinon conserve le parcours prévu."
    targets = [dict(quête=q, objectif=e["objectif_partagé"],
                    action=records[e["objectif_partagé"]]["titre"], titre=e["titre"])
               for q,e in zip(qs, members, strict=True)]
    for e, witness in zip(targets, members, strict=True):
        e["prérequis"] = list(witness["prérequis"])
    both = " et ".join(f"« {e['action']} » dans « {e['titre']} »" for e in targets)
    combat = (f"Vérifie que les deux objectifs sont actifs avant d’engager : {both}. "
              "Après le combat, vérifie que le journal confirme les deux.")
    if len(members)==3:
        names=" ; ".join(f"« {v['titre']} » auprès de {v['pnj']}" for v in others)
        prep=(f"Si leurs prérequis sont remplis, prends aussi {names} [{x}, {y}]. "
              f"Vérifie l’accès, le niveau {proposal['niveau_requis']} et {ticket}.{paid}")
        combat=(f"Vérifie que les trois objectifs sont actifs avant d’engager : {both}. "
                "Après le combat, vérifie chaque objectif ; complète séparément ceux qui restent.")
    titles={t["quête"]:t["titre"] for t in targets}
    after = [_finish(e,titles[e["quête"]]) for e in posts]
    label = native["monsters"][ref[2]]["nom"]
    before=[*at_pickup[qs[0]],prep,*at_pickup[qs[1]],*preparations]
    line = _phase_line(label,[("Avant",before), ("Combat",[combat]), ("Après",after)])
    later_line = (f"Passage de combat · {label} — Ne passe à la suite de « {right['titre']} » "
                  "que si le journal confirme le combat déjà validé pour cette quête.")
    result=dict(fiche=qs[0], ancre=at, lieu=list(ref), objectifs_de_combat=targets,
                après=posts, prise_pnj=starts[0],
                avant_provenance=deepcopy(proposal["clés"]), indication=line, fiche_de_suite=qs[1],
                indication_de_suite=later_line, état_du_personnage_non_vérifié=True)
    if exterior:
        result["trajet_de_prise"]=list(path)
    if exterior_preparations:
        result["préparatifs_sur_prise"]=exterior_preparations
    if shared_exit:
        result["carte_sortie_recoupée"]=exit_map
    if len(members)==3:
        result["suites"]=[dict(fiche=q,pnj=npc,indication=(
            f"Passage de combat · {label} — Ne passe à la suite de « {v['titre']} » "
            "que si le journal confirme le combat déjà validé pour cette quête."))
            for q,npc,v in zip(qs[1:],starts,others,strict=True)]
    return result


def project(plan, native, compiled, time_index, exit_index, proposals=(), *, cardinal_route=None):
    """Insert guarded summaries and return which source warnings were consolidated."""
    rows = deepcopy(plan["etapes"])
    cards = {r["quete"]: r for r in rows}
    catalog = EXIT["dungeon_catalog"](native)
    records = compiled["objectifs_expliqués"]
    groups = defaultdict(list)
    limits = Counter()
    consumed_times, consumed_exits = set(), set()
    seen = set()
    briefings = []
    inserts = defaultdict(lambda: defaultdict(list))

    def may_insert(q, at, line):
        return at is not None and (line in cards[q]["actions_locales"] or (
            len(line) <= 1000 and len(cards[q]["actions_locales"])
            + sum(map(len, inserts[q].values())) < 850))

    def insert(q, at, line):
        if not may_insert(q, at, line):
            return False
        if line not in cards[q]["actions_locales"] and line not in inserts[q][at]:
            inserts[q][at].append(line)
        return True

    options=[]
    rank={q:i for i,q in enumerate(cards)}
    for p in proposals:
        b = _paired(native, catalog, compiled, cards, p, cardinal_route=cardinal_route)
        if not b:
            limits["plan_commun_non_assemblé"] += 1
            continue
        lead=b["fiche"]
        suites=b.get("suites",[dict(fiche=b["fiche_de_suite"],indication=b["indication_de_suite"])])
        ids = {(t["quête"], t["objectif"]) for t in b["objectifs_de_combat"]}
        # The pair proof does not evaluate special spell/equipment windows.
        # Keep the independent reminders when such a constraint is attached
        # to either goal, instead of hinting that the simple pair is ready.
        if any(f.get("objectif_de_combat", f["objectif"]) == oid
               for q,oid in ids for f in time_index["faits"].get(q, ())):
            limits["condition_de_combat_non_arbitrée_entre_quêtes"] += 1
            continue
        if not (may_insert(lead, b["ancre"], b["indication"])
                and all(may_insert(v["fiche"],0,v["indication"]) for v in suites)):
            limits["capacité_du_lecteur"] += 1
            continue
        qs={q for q,_ in ids}
        options.append((qs,max(rank[q] for q in qs)-min(rank[q] for q in qs),(b,suites,ids)))
    selected,fallbacks=PAIRS["select_dungeon_groups"](options)
    if fallbacks:
        limits["composantes_heuristiques"]=fallbacks
    if len(options)>len(selected):
        limits["groupes_concurrents_non_retenus"]=len(options)-len(selected)
    for b,suites,ids in selected:
        insert(b["fiche"],b["ancre"],b["indication"])
        for v in suites:
            insert(v["fiche"],0,v["indication"])
        seen.update(ids)
        briefings.append(b)

    for q,facts in time_index["faits"].items():
        if q not in cards:
            continue
        for f in facts:
            cid = f.get("objectif_de_combat", f["objectif"])
            ref = exact_fight(native,catalog,compiled,q,cid)
            if not ref or ref[1:] != (f.get("carte_du_combat"), f.get("monstre")) or (
                    f.get("donjon") is not None and f["donjon"] != ref[0]):
                limits["condition_gardée_sans_identité_exacte_de_combat"] += 1
                continue
            at = _proper_anchor(cards[q], native, ref, time_fact=f)
            if at is not None:
                groups[q,cid,ref,at].append(f)

    for (q,cid,ref,at),facts in sorted(groups.items()):
        if (q,cid) in seen:
            continue
        card = cards[q]
        ids = _journal(compiled,q)
        posts = {}
        for f in exit_index["rappels"].get(q, ()):
            if (tuple(f.get("combat_natif") or ()) != (cid,*ref[1:]) or f["donjon"] != ref[0]
                    or f["objectif"] not in ids or ids.index(f["objectif"]) <= ids.index(cid)
                    or _proper_anchor(card,native,ref,exit_fact=f) != at):
                continue
            oid = f["objectif"]
            post = records[oid]
            loc = EXIT["objective_location"](native,catalog,post)
            if loc and loc[:2] == (ref[0],f["carte_exacte"]):
                posts[oid] = _exit_step(ref,cid,q,oid,post,source=f["source"])
        phases = defaultdict(list)
        for f in facts:
            if f["type"] == "dialogue_avant_combat":
                # Keep the pre-combat and combat objectives distinct.
                if (f["objectif"] not in ids or ids.index(f["objectif"]) >= ids.index(cid)
                        or not f.get("acteur") or not f.get("pnj")):
                    continue
                pre = f"parle à {f['acteur']} avant d’engager le combat."
                phases["Avant"].append((f, _if_goal(f["objectif_titre"], card["nom"], pre)))
                if after := _same_actor_return(native,catalog,compiled,ref,q,cid,f,card["actions_locales"],at):
                    posts.setdefault(after["objectif"], after)
            else:
                phase = "Pendant" if f["type"] == "sort_pendant_combat" else "Avant"
                if f["type"] not in {"sort_pendant_combat", "équiper_avant_combat"}:
                    continue
                text = TIMING["_message"](f)
                phases[phase].append((f, _if_goal(records[cid]["titre"], card["nom"], text[0].lower() + text[1:])))
        after = [posts[i] for i in sorted(posts,key=ids.index)]
        timing = [(p, [s for _,s in phases[p]]) for p in ("Avant","Pendant") if phases[p]]
        if not (timing and after or len(timing) > 1):
            continue  # The stand-alone notes are still rendered.
        boss = native["monsters"][ref[2]]["nom"]
        combat = f"Engage {boss} pour cette quête seulement quand « {records[cid]['titre']} » est actif."
        parts = [*timing[:1], ("Combat", [combat]), *timing[1:]] if timing[0][0] == "Avant" else [
            ("Combat",[combat]),*timing]
        line = _phase_line(boss, parts + [("Après", [_finish(e,card["nom"]) for e in after])])
        if not insert(q,at,line):
            limits["capacité_du_lecteur"] += 1
            continue
        briefings.append(dict(fiche=q,ancre=at,lieu=list(ref),
                 objectifs_de_combat=[dict(quête=q,objectif=cid,action=records[cid]["titre"])],
                 préparation=[f for t in ("Avant","Pendant") for f,_ in phases[t]],
                 après=after,indication=line,état_du_personnage_non_vérifié=True))
        consumed_times.update((q,f["objectif"],f["type"]) for t in ("Avant","Pendant") for f,_ in phases[t])
        consumed_exits.update((q,e["objectif"]) for e in after)

    for q, positions in inserts.items():
        card = cards[q]
        for at,lines in sorted(positions.items(), reverse=True):
            if not lines:
                continue
            card["actions_locales"][at:at] = lines
            for mark in card.get("succes_donjons", ()):
                if mark["avant"] >= at:
                    mark["avant"] += len(lines)

    return rows, dict(passages=briefings, limites=dict(limits)), consumed_times, consumed_exits

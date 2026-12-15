"""Plan opening, active children and turn-in using two independent kinds of proof."""
from itertools import permutations


def named(rows, name):
    hits=[k for k,r in rows.items() if r.get("nom")==name]
    return hits[0] if len(hits)==1 else None


def local_point(native, mid, npc):
    m=native["mapsinformation"].get(mid,{})
    xy=m.get("posX"),m.get("posY")
    zone=native["subareas"].get(m.get("subAreaId"),{}).get("nom")
    name=native["npcs"].get(npc,{}).get("nom")
    if name and zone and all(type(v) is int and abs(v)<=1000 for v in xy):
        return dict(map_id=mid,npc_id=npc,nom_pnj=name,position=f"[{xy[0]}, {xy[1]}]",
                    zone=zone,monde=m.get("worldMap"),xy=xy)
    return None


def card(q, native, point, floor, parents=(), residual=()):
    r=native["quests"][q]
    return dict(quete=q,nom=r["nom"],zone=point["zone"],niveau_requis=floor or None,
                niveau_indicatif=max(r.get("levelMin") or 0,floor or 0,1),
                depart_canon=point,prerequis=sorted(parents),ordre_avant=[],conditions_a_verifier=list(residual),
                conditions_source=(r.get("startCriterion") or "").split("&"),choix_branche_terminer=[],guides=[],
                indices_fiches=[],a_verifier=[],renvois_guides_sur_trajet=[],objectifs_documentes=0,
                prerequis_textuels_a_relire=[],metadonnees_source={},depart=[],xp_source=None)


def actions_of(compiled,q):
    j=compiled["quêtes"].get(q,{})
    return [compiled["objectifs_expliqués"].get(o) for o in j.get("objectifs",())]


def identify(native, phase, compiled, pure, official, evidence):
    candidates=[]
    quests=native["quests"]
    for proof in evidence:
        host=named(quests,proof["quête"])
        aid=named(native["achievements"],proof["succès"])
        children={named(quests,x) for x in proof["branches"]}
        if (not host or not aid or None in children or host in children or len(children)<2
                or len(children)!=len(proof["branches"]) or set(pure.get(aid,()))!=children|{host}
                or not any(not p["événement"] and any(
                    x["type"]=="succès" and children|{host}<=set(pure.get(x["id"],()))
                    for x in p["étapes"]+p["préalables"])
                    for p in official["progressions"].values())):
            continue
        if any(quests[q].get("isEvent") or not compiled["quêtes"].get(q,{}).get("journal_relié")
               or not (j:=actions_of(compiled,q)) or None in j for q in (children|{host})):
            continue
        starts=[local_point(native,p["mapId"],p["npcId"]) for p in quests[host].get("startPosition",())]
        journal=actions_of(compiled,host)
        end=journal[-1]
        end_pn=end.get("entités",{}).get("pnj")
        finish=local_point(native,end.get("carte"),end_pn) if end["genre"]=="dialogue" else None
        # The journals and the walkthrough independently describe the same
        # number of intermediate objectives and the same return NPC.
        if (not finish or not starts or None in starts or len(journal)!=len(children)+1
                or any(x["genre"]!="interaction" for x in journal[:-1])
                or any(x["npc_id"]!=end_pn or x["xy"]!=finish["xy"] for x in starts)):
            continue
        cards,preps={},{}
        for child in children:
            condition=phase["fenêtres"].get(child,{})
            if (condition.get("parent")!=host or condition.get("après_objectif")
                    or condition.get("alternative_après_rendu") or not condition.get("niveau")):
                break
            starts_child=quests[child].get("startPosition",[])
            if len(starts_child)!=1 or not (p:=local_point(native,starts_child[0]["mapId"],starts_child[0]["npcId"])):
                break
            residual=[f"Qa={host}"]
            if condition.get("abonnement"):
                residual.append("PZ=1")
            cards[child]=card(child,native,p,condition["niveau"],residual=residual)
            # Show inventory requests early without treating them as quest
            # acceptance criteria or assuming a mid-quest item is already held.
            preps[child]=[dict(objet=a["entités"]["objet"],nom=a["entités"]["nom_objet"],
                               quantité=a["entités"]["quantite"])
                           for a in actions_of(compiled,child) if a["genre"]=="item"
                           and a.get("entités",{}).get("usage_objet")=="montrer"]
        else:
            candidates.append(dict(parent=host,succès=aid,fiches=cards,retour=finish,préparatifs_en_cours=preps,
                                   sources=proof["sources"]))
    return candidates


def apply(plan,candidates,*,eligible,path_cost=None):
    """Keep the original host slot for the return and only move proven children."""
    output=list(plan["etapes"])
    reports,rejected,new=[],[],set()
    taken=set()
    for block in candidates:
        host=block["parent"]; kids=set(block["fiches"])
        ran={row["quete"]:i for i,row in enumerate(output)}
        if host not in ran:
            continue
        if (kids|{host})&taken or any(not eligible(q) for q in kids-ran.keys()):
            rejected.append(dict(parent=host,raison="journal ou bloc en conflit"))
            continue
        anchor=output[ran[host]]
        host_req=set(anchor.get("prerequis",()))|set(anchor.get("ordre_avant",()))
        head=[r for r in output[:ran[host]] if r["quete"] not in kids]
        tail=[r for r in output[ran[host]+1:] if r["quete"] not in kids]
        if (host in host_req or not host_req<={r["quete"] for r in head}
                or any(kids&(set(r.get("ordre_avant",()))|set(r.get("prerequis",()))) for r in head)):
            rejected.append(dict(parent=host,raison="un prérequis sort de sa fenêtre"))
            continue
        group=[]
        for q in kids:
            original=output[ran[q]] if q in ran else None
            if original and (host in original.get("ordre_avant",()) or original.get("prerequis")
                    or set(original.get("ordre_avant",()))-set(r["quete"] for r in head)):
                break
            group.append({**(original or {}),**{k:v for k,v in block["fiches"][q].items()
                if not original or k in ("zone","depart_canon","niveau_requis","conditions_a_verifier")},
                "bloc_actif":host})
        else:
            # Without independently documented full route links, preserve
            # the already listed sibling first, then stable IDs. No route
            # optimality or mandatory sibling order is inferred.
            group.sort(key=lambda r:(ran.get(r["quete"],len(output)),r["quete"]))
            if path_cost is not None and len(group)<=6:
                paths=[(idx,value,p) for idx,p in enumerate(permutations(group))
                       if (value:=path_cost(block,p)) is not None]
                if paths:
                    group=list(min(paths,key=lambda t:(t[1],t[0]))[-1])
            shape=[r["quete"] for r in group]
            current={**anchor,"bloc_actif":host}
            output=[*head,*group,current,*tail]
            reports.append(dict(parent=host,branches=shape,retour=block["retour"],succès=block["succès"],
                                préparatifs_en_cours=block["préparatifs_en_cours"],sources=block["sources"]))
            new.update(kids-ran.keys())
            taken.update(kids|{host})
            continue
        rejected.append(dict(parent=host,raison="une branche existante a un ordre incompatible"))
    return output,new,dict(blocs=reports,différés=rejected)


def check(plan, chronology=None):
    ids=[r["quete"] for r in plan["etapes"]]
    report=plan.get("blocs_de_quêtes_actives",())
    for b in report:
        seq=b["branches"]+[b["parent"]]
        st=ids.index(seq[0])
        if ids[st:st+len(seq)]!=seq:
            raise ValueError(f"Un bloc de quêtes actives a perdu son ordre : {b['parent']}")
    if chronology is not None and report:
        by_id={r["quete"]:r for r in plan["etapes"]}
        for b in report:
            h=b["parent"]
            subset=[by_id[q] for q in (*b["branches"],h)]
            # Whole-profile class choices are validated separately. This
            # trace checks each universal active block regardless of class.
            trace=chronology(subset,1,required_completions={h:b["branches"]})
            rank={v:i for i,v in enumerate(trace)}
            for q in b["branches"]:
                if not rank[(h,"prise")]<rank[(q,"prise")]<rank[(q,"rendu")]<rank[(h,"rendu")]:
                    raise ValueError(f"Fenêtre active incohérente : {q} / {h}")


def render(plan, native):
    by_id={r["quete"]:r for r in plan["etapes"]}
    for b in plan.get("blocs_de_quêtes_actives",()):
        host=by_id[b["parent"]]
        first=by_id[b["branches"][0]]
        point=b["retour"]; npc,coords=point["nom_pnj"],point["position"]
        title=host["nom"]
        first["actions_locales"][:]=[
            f"Avant ce bloc, accepte « {title} » auprès de {npc} {coords}. Garde la quête ouverte.",
            *[s for s in first["actions_locales"] if not s.startswith(f"Avant la quête ci-dessous, garde « {title} » active.")]]
        for q,items in b["préparatifs_en_cours"].items():
            for i in reversed(items):
                by_id[q]["prealables_affichables"].insert(0,f"En cours de quête : prévoir {i['quantité']} × {i['nom']} à montrer.")
        names=", ".join(f"« {by_id[q]['nom']} »" for q in b["branches"])
        guide_markers=[s for s in host["actions_locales"] if s.startswith("Succès sur le trajet :")]
        host["actions_locales"][:]=[
            f"Rendu de « {title} » : termine {names} avant de revenir.",
            f"{coords} · Retourne voir {npc}. L’ordre des branches est libre.",
            *guide_markers]

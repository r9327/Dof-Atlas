"""Surface evidence-backed party prep, reusable doors and on-site quest continuations."""
from copy import deepcopy


def exact(rows,name):
    hits=[k for k,r in rows.items() if r.get("nom")==name]
    return hits[0] if len(hits)==1 else None


def compile(native,compiled,evidence):
    quests=native["quests"]; maps=native["mapsinformation"]

    def journal(q):
        stub=compiled["quêtes"].get(q,{})
        if q not in quests or quests[q].get("isEvent") or not stub.get("journal_relié"):
            return []
        rows=[compiled["objectifs_expliqués"].get(o) for o in stub.get("objectifs",[])]
        return [(oid,row) for oid,row in zip(stub["objectifs"],rows,strict=True) if row] if None not in rows else []

    def anchor(q,title):
        hits=[(i,r) for i,r in journal(q) if r.get("titre")==title]
        return hits[0] if len(hits)==1 else (None,{})

    def xy(mid):
        m=maps.get(mid,{})
        return [m.get("posX"),m.get("posY")] if m else None

    groups=[]
    for p in evidence["dalles"]:
        q=exact(quests,p["quête"])
        oid,target=anchor(q,p["objectif"])
        if not oid or not 1<=p["groupe_total"]<=8:
            continue
        if "position" in p:
            map_id=target.get("carte")
            if xy(map_id)!=p["position"]:
                continue
            where=p["position"]
            kind="carte_de_l_objectif"
        else:
            starts=quests[q].get("startPosition") or []
            npc=exact(native["npcs"],p["pnj"])
            if (not npc or len(starts)!=1 or starts[0].get("npcId")!=npc
                    or target.get("entités",{}).get("pnj")!=npc
                    or xy(starts[0].get("mapId"))!=p["position_du_rendez_vous"]):
                continue
            # This is the proven rendezvous, not the cave map's ID.
            map_id=None
            where=p["position_du_rendez_vous"]
            kind="rendez_vous_avant_la_cave"
        groups.append(dict(quête=q,objectif=oid,position=where,carte_de_la_dalle=map_id,
                           position_type=kind,groupe_total=p["groupe_total"],aides=p["groupe_total"]-1,
                           rôle=p["rôle"],sources=p["sources"]))

    reuse=[]
    for p in evidence["accès_réutilisables"]:
        left,right=(exact(quests,p[key]) for key in ("première","autre"))
        npc=exact(native["npcs"],p["pnj"])
        if not (left and right and left!=right and npc):
            continue
        conversations=[]
        for q in (left,right):
            found=[(oid,r) for oid,r in journal(q) if r.get("genre")=="dialogue"
                   and r.get("entités",{}).get("pnj")==npc and xy(r.get("carte"))==p["position"]]
            if len(found)==1:
                conversations.append(found[0])
        if len(conversations)!=2 or conversations[0][1]["carte"]!=conversations[1][1]["carte"]:
            continue
        reuse.append(dict(quêtes=[left,right],pnj=npc,nom=p["pnj"],carte=conversations[0][1]["carte"],
                          position=p["position"],objectifs=[o for o,_ in conversations],
                          état_de_l_énigme_requis=True,groupe_total_sinon=p["groupe_total_sinon"],
                          mécanisme=p["mécanisme"],sources=p["sources"]))

    continues=[]
    for p in evidence["continuités"]:
        before,after,repeat=(exact(quests,p[k]) for k in ("quête","suivante","répétable"))
        a,x=anchor(before,p["objectif_avant"])
        b,y=anchor(after,p["objectif_après"])
        c,f=anchor(after,p["objectif_de_combat"])
        d,g=anchor(repeat,p["objectif_de_combat"])
        npc=exact(native["npcs"],p["nom_du_gardien"])
        if (not all((a,b,c,d,npc)) or quests[after].get("startCriterion")!=f"Qf={before}"
                or quests[repeat].get("startCriterion")!=f"Qf={after}"
                or quests[after].get("startPosition") or y.get("genre")!="discover"
                or f.get("carte")!=g.get("carte") or f.get("carte")!=y.get("carte")
                or x.get("carte")==y.get("carte") or not xy(x.get("carte"))
                or xy(x["carte"])!=xy(y.get("carte"))):
            continue
        later=quests[repeat].get("startPosition",[])
        # The repeatable quest is an independent proof of the guard's identity
        # on the very same map. It does NOT prove the initial launch can occur early.
        if len(later)!=1 or later[0]!={"mapId":x["carte"],"npcId":npc}:
            continue
        continues.append(dict(quête=before,suivante=after,répétable=repeat,
                              objectif_avant=a,objectif_après=b,objectifs_de_combats=[c,d],
                              carte=x["carte"],carte_après=y["carte"],nom_pnj=p["nom_du_gardien"],
                              type="passer_la_porte",combats_impossibles_à_fusionner=True,sources=p["sources"]))
    return dict(préparations_de_groupe=groups,réutilisations=reuse,continuités=continues)


def project(plan, native, facts):
    """Add useful timing instructions, never select/finalize quests or mark progress."""
    edited=deepcopy(plan["etapes"])
    rows={r["quete"]:r for r in edited}
    rank={r["quete"]:i for i,r in enumerate(edited)}
    proof=dict(groupes=[],passages=[],combats_indépendants=[],réutilisations=[])
    def push(q,line,*,at=0):
        r=rows[q]
        actions=r["actions_locales"]
        if line in actions:
            return False
        if len(actions)>=850 or len(line)>1100:
            raise ValueError(f"Indication de préparation trop longue : {q}")
        for m in r.get("succes_donjons",[]):
            if m["avant"]>=at:
                m["avant"]+=1
        actions.insert(at,line)
        return True
    for g in facts["préparations_de_groupe"]:
        q=g["quête"]
        if q not in rows:
            continue
        x,y=g["position"]; before=f"Avant ton passage [{x}, {y}]"
        if g["position_type"]=="rendez_vous_avant_la_cave":
            before=f"Avant de rapporter l’eau à Albert [{x}, {y}]"
        if push(q,f"{before}, prévois {g['groupe_total']} personnages au total. {g['rôle']}"):
            proof["groupes"].append(q)
    for r in facts["réutilisations"]:
        a,b=r["quêtes"]
        if a not in rows or b not in rows:
            continue
        a,b=sorted((a,b),key=rank.__getitem__)
        x,y=r["position"]
        first=rows[a]["nom"]
        rule=(f"Avant d'aller voir {r['nom']} [{x}, {y}] : si tu as résolu les dalles pendant « {first} » "
              f"ou si le {r['mécanisme']} est déjà disponible pour toi, touche le cadran au lieu de recommencer. "
              f"Sinon, prévois {r['groupe_total_sinon']} personnages.")
        if push(b,rule):
            proof["réutilisations"].append(dict(veut_réutiliser=b,passage_précédent=a,état_personnage_inconnu=True))
    for f in facts["continuités"]:
        a,b,c=(f[k] for k in ("quête","suivante","répétable"))
        if a not in rank or b not in rank or rank[a]+1!=rank[b]:
            continue
        rule=f"Avant de ressortir : termine avec le {f['nom_pnj']}, puis franchis la porte derrière lui pour lancer « {rows[b]['nom']} »."
        if push(a,rule,at=len(rows[a]["actions_locales"])):
            rows[a]["enchaînement_mécanisme"]=b
            rows[b]["enchaînement_mécanisme"]=a
            proof["passages"].append(dict(quête=a,suivante=b,sans_nouvelle_ouverture_de_la_grille=True))
        if c in rank and rank[c]>rank[b]:
            rule=(f"Ne compte pas ce combat pour « {rows[c]['nom']} ». La répétable ne se prend qu’après avoir "
                  "terminé cette quête ; ne la refais pas si tu ne veux que le Cawotte.")
            if push(b,rule):
                proof["combats_indépendants"].append([b,c])
    return edited,proof

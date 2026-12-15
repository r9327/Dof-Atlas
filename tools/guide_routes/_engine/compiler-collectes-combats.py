"""Find objectives that can progress in the same fight, without promising loot."""
from collections import Counter, defaultdict
from copy import deepcopy
from functools import lru_cache
from itertools import combinations
import re
import unicodedata


def norm(s):
    return "".join(c for c in unicodedata.normalize("NFKD",s.casefold()) if c.isascii() and c.isalnum())


def known_branch(atoms, quest, step, item, native):
    facts=[]
    matching=False
    for atom in sorted(atoms):
        if atom==f"Qa={quest}":
            matching=True
        elif atom==f"Qs={step}" and native["queststeps"].get(step,{}).get("questId")==quest:
            # Infer only this exact step-item link, not every use of Qs.
            matching=True
            facts.append(("étape",step))
        elif atom==f"PO!{item}":
            facts.append(("sous_stock",1))
        elif m:=re.fullmatch(rf"PO<{item},([1-9]\d*)",atom):
            facts.append(("sous_stock",int(m[1])))
        elif m:=re.fullmatch(r"Pm=([1-9]\d*)",atom):
            mid=int(m[1])
            if mid not in native["mapsinformation"]:
                return None
            facts.append(("carte",mid))
        else:
            return None
    return facts if matching else None


def compile(native,compiled,baseline,array,parse,excluded):
    owners={}
    for q,r in compiled["quêtes"].items():
        old=baseline["quests"].get(q,{})
        if (excluded(q) or not r["journal_relié"] or r["événement"] or not old
            or [oid for step in array(old,"stepIds") for oid in
                array(baseline["quest_steps"].get(step,{}),"objectiveIds")]!=r["objectifs"]):
            continue
        owners.update({o:q for o in r["objectifs"]})
    drops=defaultdict(list)
    fights=defaultdict(list)
    rejected=Counter()
    for o,f in sorted(compiled["objectifs_expliqués"].items()):
        if o not in owners:
            continue
        x=native["questobjectives"].get(o)
        if not x or x!=baseline["quest_objectives"].get(o):
            continue
        q=owners[o];detail=f["entités"]
        if f["genre"]=="combat":
            m=detail.get("monstre")
            if m and m in native["monsters"] and detail.get("un_seul_combat") and not detail.get("consigne") and f.get("carte"):
                fights[m].append(dict(quête=q,objectif=o,genre="vaincre",carte=f["carte"],
                                      donjon=detail.get("donjon"),altération=detail.get("altération")))
            continue
        if f["genre"]!="item" or detail.get("usage_objet")!="donner":
            continue
        item=detail.get("objet")
        r=native["items"].get(item,{})
        ident=r.get("typeId")
        requirement=detail.get("quantite")
        if (native["itemtypes"].get(ident,{}).get("categoryId")!=3 or not r.get("nom")
                or type(requirement) is not int or requirement<=0):
            continue
        sources=r.get("dropMonsterIds",[])
        prior=baseline["items"].get(item,{})
        old_sources=array(prior,"dropMonsterIds")
        if (not sources or set(sources)!=set(old_sources)
                or len(sources)!=len(set(sources)) or len(old_sources)!=len(set(old_sources))):
            continue
        for monster in sources:
            raw=native["monsters"].get(monster)
            old=baseline["monsters"].get(monster)
            if not (raw and old and raw.get("nom")):
                continue
            def cases(row):
                return [d for d in array(row,"drops") if d.get("monsterId")==monster and d.get("objectId")==item]
            now,before=cases(raw),cases(old)
            if len(now)!=1 or len(before)!=1:
                rejected["tables_de_butin_ambiguës"]+=1
                continue
            raw_rule=now[0].get("criterions") or ""
            pct=now[0].get("percentDropsForGrades",[])
            old_pct=[before[0].get(f"percentDropForGrade{i}") for i in range(1,len(pct)+1)]
            if (not raw_rule or raw_rule!=(before[0].get("criterions") or "")
                    or not pct or pct!=old_pct or not all(type(a) in (float,int) and 0<a<=100 for a in pct)):
                rejected["condition_ou_taux_non_recoupé"]+=1
                continue
            try:
                forms=parse(raw_rule)
            except ValueError:
                rejected["syntaxe_de_butin_non_reconnue"]+=1
                continue
            proved=[b for w in forms if (b:=known_branch(w,q,x["stepId"],item,native)) is not None]
            detail_row=dict(quête=q,objectif=o,genre="collecter",objet=item,nom_objet=r["nom"],quantité=requirement,
                            étape_du_journal=x["stepId"],branches=proved,branches_non_expliquées=len(forms)-len(proved),
                            condition_native=raw_rule,taux_de_base=[min(pct),max(pct)],jet_non_garanti=True)
            if not proved:
                rejected["aucune_fenêtre_de_butin_prouvée"]+=1
            drops[monster].append(detail_row)
    return dict(collectes=drops,combats=fights,limites=rejected)


def analyze(profile,native,index,parse,*,max_gap=45,render=False):
    rows=profile["etapes"]
    rank={r["quete"]:i for i,r in enumerate(rows)}
    cards={r["quete"]:r for r in rows}
    quests=native["quests"]

    @lru_cache(maxsize=None)
    def common(q):
        raw=quests[q].get("startCriterion") or ""
        if not raw:
            return set()
        try:
            return set.intersection(*(set(f) for f in parse(raw)))
        except ValueError:
            return set()

    @lru_cache(maxsize=None)
    def depends(q):
        done=set()
        todo=[q]
        while todo:
            current=todo.pop()
            if current not in cards:
                continue
            r=cards[current]
            next_=set(r.get("ordre_avant",()))|set(r.get("prerequis",()))
            for atom in common(current):
                if hit:=re.fullmatch(r"Qf=([1-9]\d*)|QF>([1-9]\d*),0",atom):
                    next_.add(int(hit[1] or hit[2]))
            todo.extend(next_-done)
            done.update(next_)
        return done

    cases={}
    rejected=Counter()
    for monster,collects in sorted(index["collectes"].items()):
        mobs=native["monsters"][monster]["nom"]
        known=[x for x in [*collects,*index["combats"].get(monster,())] if x["quête"] in rank]
        for a,b in combinations(known,2):
            if a["genre"]==b["genre"]=="vaincre" or a.get("objet") and a.get("objet")==b.get("objet"):
                continue
            qa,qb=a["quête"],b["quête"]
            if qa==qb or abs(rank[qa]-rank[qb])>max_gap:
                continue
            if (qa in depends(qb) or qb in depends(qa)
                    or f"Qa!{qa}" in common(qb) and f"Qa!{qb}" in common(qa)):
                rejected["quête_à_terminer_ou_branche_incompatible"]+=1
                continue
            if a.get("altération") or b.get("altération"):
                rejected["variante_de_combat_non_simulée"]+=1
                continue
            staged=sorted((a,b),key=lambda d:(rank[d["quête"]],d["objectif"]))
            first=cards[staged[0]["quête"]]
            def locations(t):
                if t["genre"]=="vaincre":
                    return [{t["carte"]}]
                return [{v for k,v in branch if k=="carte"} for branch in t["branches"]]
            active=any(len(x|y)<=1 for x in locations(a) for y in locations(b))
            monster_mentions=norm(mobs)
            known_passage=any(monster_mentions in norm(line) for line in first["actions_locales"]
                              if not line.startswith(("Zone :","Départ","Passage partagé",
                                  "Avant ces combats,","Passage de combat · ","Avant de sortir de ",
                                  "Rendus au même PNJ · ","Recherche au passage · ")))
            candidate=dict(monstre=monster,nom=mobs,objectifs=staged,état_personnage_inconnu=True,
                           déclencheurs_modélisés=bool(active),combat_déjà_documenté=known_passage,
                           nombre_de_combats_non_calculé=True)
            group=tuple((t["quête"],t["objectif"]) for t in staged)
            choices=cases.setdefault(group,[])
            choices.append(candidate)
    picks=[]
    opaque=[]
    for group,options in cases.items():
        good=[v for v in options if v["déclencheurs_modélisés"] and v["combat_déjà_documenté"]]
        if good:
            item={**good[0],"monstres_communs":[dict(id=m["monstre"],nom=m["nom"]) for m in good]}
            picks.append(item)
        else:
            opaque.append(options[0])
    picks.sort(key=lambda t:tuple(rank[o["quête"]] for o in t["objectifs"]))
    if not render:
        return rows,dict(collectes_au_même_combat=picks,pistes_non_insérées=opaque,limites=dict(rejected))
    updated=deepcopy(rows)
    dest={r["quete"]:r for r in updated}
    notices=Counter()
    for p in picks:
        a,b=p["objectifs"]
        q=a["quête"]; header=dest[q]
        if notices[q]>=2 or len(header["actions_locales"])>=850:
            continue
        prep=", ".join(f"{o['quantité']} × {o['nom_objet']}" for o in (a,b) if o["genre"]=="collecter")
        line=(f"Avant ces combats, vérifie que « {cards[a['quête']]['nom']} » et « {cards[b['quête']]['nom']} » "
              f"sont toutes les deux à l’objectif voulu. Sur {p['nom']}, profite de ces combats déjà prévus "
              f"pour avancer les deux objectifs ({prep}). Un butin non reçu reste à compléter.")
        if len(line)>1100 or line in header["actions_locales"]:
            continue
        header["actions_locales"].insert(0,line)
        for marker in header.get("succes_donjons",[]):
            marker["avant"]+=1
        notices[q]+=1
    return updated,dict(collectes_au_même_combat=picks,pistes_non_insérées=opaque,limites=dict(rejected),
                        alertes_posées=sum(notices.values()))


def readiness(candidate,state):
    """Simulate eligibility with observed goals, stock, monster and room, never the loot roll."""
    if not isinstance(state,dict) or state.get("monstre")!=candidate["monstre"]:
        return dict(état="non_confirmé",butin_non_garanti=True)
    goals=state.get("objectifs_actifs") or {}
    amounts=state.get("inventaire") or {}
    steps=state.get("étapes_actives") or {}
    for q in candidate["objectifs"]:
        if goals.get(q["quête"])!=q["objectif"]:
            return dict(état="non_confirmé",butin_non_garanti=True)
        if q["genre"]=="vaincre":
            if q["carte"]!=state.get("carte") or q["donjon"] and state.get("dans_le_donjon") is not True:
                return dict(état="non_confirmé",butin_non_garanti=True)
        else:
            cnt=amounts.get(q["objet"])
            if type(cnt) is not int or cnt<0 or cnt>=q["quantité"]:
                return dict(état="non_confirmé",butin_non_garanti=True)
            checks=dict(étape=lambda v:steps.get(q["quête"])==v,carte=lambda v:state.get("carte")==v,
                        sous_stock=lambda v:cnt<v)
            if not any(all(checks[t](v) for t,v in step) for step in q["branches"]):
                return dict(état="non_confirmé",butin_non_garanti=True)
    return dict(état="compatible_dans_le_modèle",butin_non_garanti=True)

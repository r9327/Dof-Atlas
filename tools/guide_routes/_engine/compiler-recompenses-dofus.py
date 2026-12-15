"""Plan strictly evidenced Dofus reward chains, not the whole client checklist."""
from collections import defaultdict
from functools import lru_cache
import re


def reward_successes(reference, native):
    # A name only connects a progression to a unique native item. The grant
    # itself is then witnessed by an exact item ID on an unconditional reward.
    items = defaultdict(list)
    for i, item in native["items"].items():
        if item.get("nom"):
            items[item["nom"]].append(i)
    rewards = defaultdict(set)
    for reward in native["achievementrewards"].values():
        aid = reward.get("achievementId")
        success = native["achievements"].get(aid,{})
        if reward.get("criterions") or reward.get("id") not in success.get("rewardIds",()):
            continue
        ii, nn = reward.get("itemsReward", ()), reward.get("itemsQuantityReward", ())
        if len(ii) != len(nn):
            continue
        for i, n in zip(ii, nn):
            if type(n) is int and n > 0:
                rewards[i].add(aid)
    out={}
    for pid, row in reference["progressions"].items():
        matches=items[row["nom"]]
        if not row["événement"] and len(matches)==1 and len(grants:=rewards[matches[0]])==1:
            out[pid]=dict(objet=matches[0],succès=next(iter(grants)))
    return out


def achievement_quest_scope(native, aid, parse):
    """Expand known direct/nested quest goals, including alternatives without choosing one."""
    @lru_cache(maxsize=None)
    def walk(aid, parents):
        success=native["achievements"].get(aid)
        if not success or aid in parents or not success.get("objectiveIds"):
            return frozenset(),frozenset(),False
        all_quests, required=set(),set()
        complete=True
        for oid in success["objectiveIds"]:
            row=native["achievementobjectives"].get(oid,{})
            if row.get("achievementId")!=aid:
                complete=False
                continue
            try:
                forms=parse(row.get("criterion") or "")
            except ValueError:
                complete=False
                continue
            branches=[]
            for atoms in forms:
                need=set()
                for atom in atoms:
                    if (m:=re.fullmatch(r"Qf=([1-9]\d*)",atom)) and (q:=int(m[1])) in native["quests"]:
                        need.add(q)
                        all_quests.add(q)
                    elif m:=re.fullmatch(r"OA=([1-9]\d*)",atom):
                        possible, necessary, proved=walk(int(m[1]),parents|{aid})
                        all_quests.update(possible)
                        need.update(necessary)
                        complete &= proved
                    else:
                        complete=False
                branches.append(need)
            if branches:
                required.update(set.intersection(*branches))
        return frozenset(all_quests),frozenset(required),complete
    possible,necessary,whole=walk(aid,frozenset())
    return dict(possibles=sorted(possible),obligatoires=sorted(necessary),objectifs_entièrement_traduits=whole)


def read_chains(reference, native, conditions, journal, pure, parse, *, excluded):
    rewards=reward_successes(reference,native)
    scopes={}
    chains={}
    for pid,reward in rewards.items():
        p=reference["progressions"][pid]
        aid=reward["succès"]
        scopes[pid]={**reward,**achievement_quest_scope(native,aid,parse)}
        needed=set(pure.get(aid,()))
        scope=scopes[pid]
        if (not scope["objectifs_entièrement_traduits"] or needed!=set(scope["obligatoires"])
                or len(needed)<2 or p["préalables"] or len(p["étapes"])!=1
                or p["étapes"][0]["type"]!="succès" or p["étapes"][0]["id"]!=aid
                or p["étapes"][0].get("introuvable") or p["étapes"][0].get("détail_masqué")):
            continue
        rows={}
        for q in sorted(needed):
            quest=native["quests"].get(q,{})
            f=conditions["quêtes"].get(q,{})
            take=quest.get("startPosition") or []
            j=journal["quêtes"].get(q,{})
            if (not quest or quest.get("isEvent") or excluded(q) or quest.get("repeatLimit")!=1
                    or f.get("critère_natif")!=(quest.get("startCriterion") or "")
                    or f.get("alternatives_non_tranchées") or f.get("conditions_non_interprétées")
                    or len(take)!=1 or not j.get("journal_relié") or not j.get("objectifs")
                    or j.get("objectifs_expliqués")!=len(j["objectifs"])):
                break
            mid,nid=take[0].get("mapId"),take[0].get("npcId")
            here=native["mapsinformation"].get(mid,{})
            x,y=here.get("posX"),here.get("posY")
            zone=native["subareas"].get(here.get("subAreaId"),{}).get("nom")
            if (not zone or not native["npcs"].get(nid,{}).get("nom")
                    or not quest.get("nom") or not all(type(v) is int and abs(v)<=1000 for v in (x,y))):
                break
            facts=f.get("conditions_expliquées",())
            # The compiled facts and the raw native conjunction must cover
            # exactly the same atoms; never treat a dropped restriction as cleared.
            try:
                raw=parse(f["critère_natif"]) if f["critère_natif"] else [frozenset()]
            except ValueError:
                break
            if len(raw)!=1 or raw[0]!={a.get("critère") for a in facts}:
                break
            parents={a["quête"] for a in facts if a["type"]=="fin_de_quête"}
            residual=[a["critère"] for a in facts if a["type"]=="abonnement"]
            levels=[a["valeur"]+(a["comparaison"]==">") for a in facts
                    if a["type"]=="niveau" and a["comparaison"] in (">",">=")]
            if (len(parents)>1 or not parents<=needed or q in parents
                    or len(facts)!=len(parents)+len(levels)+len(residual)
                    or any(v!="PZ=1" for v in residual)):
                break
            floor=max(levels,default=0)
            if floor>200:
                break
            rows[q]=dict(quete=q,nom=quest["nom"],zone=zone,niveau_requis=floor or None,
                niveau_indicatif=max(quest.get("levelMin") or 0,floor,1),
                depart_canon=dict(map_id=mid,npc_id=nid,position=f"[{x}, {y}]",zone=zone,monde=here.get("worldMap")),
                prerequis=sorted(parents),ordre_avant=[],conditions_a_verifier=residual,
                conditions_source=[a["critère"] for a in facts],choix_branche_terminer=[],guides=[],
                indices_fiches=[],a_verifier=[],renvois_guides_sur_trajet=[],objectifs_documentes=0,
                prerequis_textuels_a_relire=[],metadonnees_source={},depart=[],xp_source=None)
        else:
            chain=[]
            while len(chain)<len(rows):
                next_rows=[q for q in rows if q not in chain and rows[q]["prerequis"]==chain[-1:]]
                if len(next_rows)!=1:
                    break
                chain.extend(next_rows)
            if len(chain)==len(rows):
                chains[pid]=dict(**reward,nom=p["nom"],chaîne=chain,fiches=rows)
    return dict(récompenses=scopes,chaînes=chains)


def anchor_chains(base, chains, maps, *, level=1, eligible=lambda _q: True, display_order=None):
    """Merge a whole absent chain only before a pre-existing, same-area departure."""
    plan=list(base)
    if len({r["quete"] for r in base})!=len(base):
        raise ValueError("Fiches en double avant l’insertion")
    # The insertion is before the anchor. Its own hint and any newly
    # inserted chain must not raise the level used to select that gap.
    hints = {}
    for row in base:
        hint = row.get("niveau_indicatif")
        if type(hint) is int and 1 <= hint <= 200:
            hints[row["quete"]] = hint

    def levels_before(ids):
        result = {}
        previous = level
        for q in ids:
            result[q] = previous
            previous = max(previous, hints.get(q, level))
        return result

    level_before = levels_before(row["quete"] for row in base)
    done, admitted, pending=[],{},{}
    packed_gaps=set()
    accepted_groups = []

    def map_of(row):
        return maps.get((row.get("depart_canon") or {}).get("map_id"),{})

    for pid,found in sorted(chains.items()):
        qs=found["chaîne"]
        if set(qs)<={r["quete"] for r in plan}:
            continue
        if set(qs)&{r["quete"] for r in plan} or not all(eligible(q) for q in qs):
            pending[pid]="couverture partielle ou journal pas intégralement disponible"
            continue
        rows=found["fiches"]
        here=map_of(rows[qs[0]])
        area,world=here.get("subAreaId"),here.get("worldMap")
        if type(area) is not int or area<=0 or type(world) is not int or world<=0:
            pending[pid]="monde ou zone de départ non confirmé"
            continue
        need=max(rows[q]["niveau_indicatif"] for q in qs)
        first_consumer=next((i for i,r in enumerate(plan) if set(qs)&(
            set(r.get("ordre_avant",())) | set(r.get("prerequis",())))),len(plan))
        rejected_by_display = False
        for i, row in enumerate(plan):
            current=row["quete"]
            there=map_of(row)
            if (not i or i>first_consumer or current not in level_before or level_before[current]<need
                    or current in packed_gaps
                    or there.get("worldMap")!=world or there.get("subAreaId")!=area):
                continue
            additions=[dict(rows[q]) for q in qs]
            group = ([*qs, current], need)
            if display_order is not None:
                # The actual editorial priorities can move the level witness
                # even when the inserted chain stays attached to its anchor.
                ordered = display_order([*plan[:i], *additions, *plan[i:]])
                ids = [card["quete"] for card in ordered]
                ranks = {q: rank for rank, q in enumerate(ids)}
                projected_levels = levels_before(ids)
                if any(
                    projected_levels[span[0]] < minimum
                    or ids[ranks[span[0]]:ranks[span[0]] + len(span)] != span
                    for span, minimum in (*accepted_groups, group)
                ):
                    rejected_by_display = True
                    continue
            plan[i:i]=additions
            accepted_groups.append(group)
            packed_gaps.add(current)
            admitted.update(zip(qs,additions))
            done.append(dict(progression=pid,dofus=found["nom"],quête_repère=current,ordre=qs,sous_zone=area,
                             repère="même sous-zone au départ ; retour et coût non prouvés"))
            break
        else:
            pending[pid] = ("repère de niveau ou regroupement perdu après l’ordre éditorial" if rejected_by_display
                            else "pas de départ de même sous-zone dans la fenêtre utile")
    return plan, admitted, dict(insérées=done,différées=pending)


def check_groups(plan):
    """Report a broken placement rather than claiming the audited grouping survived."""
    ids=[row["quete"] for row in plan["etapes"]]
    rank={q:i for i,q in enumerate(ids)}
    for block in plan.get("blocs_de_récompense",()):
        span=block["ordre"]+[block["quête_repère"]]
        start=rank.get(span[0],len(ids))
        if ids[start:start+len(span)]!=span:
            raise ValueError(f"Un bloc de récompense a perdu son repère : {block['progression']}")

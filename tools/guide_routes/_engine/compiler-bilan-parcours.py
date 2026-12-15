"""Reconcile guide coverage with reward conditions, without inventing steps.

A reward proof, a checklist reference and a quest performed along another
card are different facts. Never add, remove, reorder or complete a quest.
"""
from collections import defaultdict
import re
import unicodedata

XY = re.compile(r"\[\s*(-?\d+)\s*,\s*(-?\d+)\s*\]")
LEVEL = re.compile(r"PL(>=|>)(\d{1,3})")


# The detailed proofs are already kept in the compressed local catalogue.
# The receipt carries only their counters and exact catalogue path.
PROFILE_DETAILS = {
    "propositions_communes_vérifiées": "passages_de_combat_documentés",
    "remises_sans_carte_recoupées": "remises_sans_carte_recoupées",
    "dialogues_sans_carte_recoupés": "dialogues_sans_carte_recoupés",
    "dialogues_en_série_recoupés": "dialogues_en_série_recoupés",
    "adresses_de_pnj_distinctes": "adresses_de_pnj_distinctes",
    "rendus_conditionnels_au_même_pnj": "rendus_conditionnels_au_même_pnj",
}


def detail_summary(detail, path):
    summary, counts = {}, {}
    containers = (dict,list,tuple)
    for key,value in detail.items():
        if isinstance(value,dict) and all(not isinstance(v,containers) for v in value.values()):
            summary[key]=dict(value)
        elif isinstance(value,containers):
            counts[key]=len(value)
        else:
            summary[key]=value
    return {**summary,"comptes":counts,"détails_catalogue":list(path)}


def _receipt_details(receipt, catalogue):
    if set(receipt["profils"])!={"succes","dofus"}:
        raise ValueError("Les deux profils sont nécessaires au rapport")
    for mode,profile in receipt["profils"].items():
        for field,section in PROFILE_DETAILS.items():
            yield profile,field,catalogue[section][mode],(section,mode)
        if "déplacements_client" in receipt or "déplacements_client" in catalogue:
            yield (receipt["déplacements_client"]["profils"],mode,
                   catalogue["déplacements_client"]["profils"][mode],
                   ("déplacements_client","profils",mode))


def compact_receipt(receipt, catalogue):
    """Never discard a proof unless the complete value exists in the catalogue."""
    details=list(_receipt_details(receipt,catalogue))
    if any(container[field]!=detail for container,field,detail,_ in details):
        raise ValueError("Preuve divergente entre rapport et catalogue")
    # The receipt and catalogue originally share the profile mapping here.
    # Detach it before replacing detailed trips by their summaries.
    if "déplacements_client" in receipt:
        transit=receipt["déplacements_client"]
        receipt["déplacements_client"]={**transit,"profils":dict(transit["profils"])}
    for container,field,detail,path in _receipt_details(receipt,catalogue):
        container[field]=detail_summary(detail,path)
    receipt["version_rapport"]=2


def verify_compact_receipt(receipt, catalogue):
    """Accept historical receipts and verify every reference in new receipts."""
    version=receipt.get("version_rapport",1)
    if version==1:
        return
    if version!=2 or catalogue is None:
        raise ValueError("Version de rapport ou catalogue invalide")
    for container,field,detail,path in _receipt_details(receipt,catalogue):
        if container[field]!=detail_summary(detail,path):
            raise ValueError(f"Résumé de preuve incohérent : {field}")


def _word(s):
    s = unicodedata.normalize("NFKD", s.casefold().replace("’", "'"))
    return " ".join(re.findall(r"[a-z0-9]+", "".join(c for c in s if not unicodedata.combining(c))))


def _embedded(n, journal, plan, q):
    rank = {r["quete"]:i for i,r in enumerate(plan["etapes"])}
    quest = n["quests"].get(q,{})
    j = journal["quêtes"].get(q,{})
    if (q in rank or not quest or quest.get("isEvent") or quest.get("repeatType") or not quest.get("nom")
        or len(quest.get("startPosition", ()))!=1 or not j.get("journal_relié")
        or not j.get("objectifs") or j.get("objectifs_expliqués")!=len(j["objectifs"])):
        return None
    # Deliberately admit only a level-only gate here: no inventory, class
    # choice, started/finished dependencies or unknown server predicates.
    level = LEVEL.fullmatch(quest.get("startCriterion") or "")
    if not level:
        return None
    minimum=int(level[2])+(level[1]==">")
    if not 1<=minimum<=200:
        return None
    start, = quest["startPosition"]
    mid, actor = start.get("mapId"),start.get("npcId")
    loc = n["mapsinformation"].get(mid,{})
    xy = (loc.get("posX"),loc.get("posY"))
    npc = n["npcs"].get(actor,{}).get("nom")
    if not npc or not all(type(v) is int and abs(v)<=1000 for v in xy):
        return None
    entries = []
    for group in plan.get("lots_avant_une_porte",()):
        prior = group.get("sur_passage_antérieur",{})
        h = prior.get(str(q),prior.get(q))
        if h is None:
            continue
        later = {group.get("ancre"),group.get("porte"),*group.get("ordre",())}
        if (h not in rank or not later<=rank.keys() or any(rank[h]>=rank[x] for x in later)
            or h not in n["quests"] or n["quests"][h].get("isEvent")):
            return None
        card=plan["etapes"][rank[h]]
        lines=card["actions_locales"]
        script=[]
        for i,line in enumerate(lines):
            if not i or {tuple(map(int,m.groups())) for m in XY.finditer(line)}!={xy}:
                continue
            if {tuple(map(int,m.groups())) for m in XY.finditer(lines[i-1])}!={xy}:
                continue
            titles = [_word(x) for x in re.findall(r"«([^»]+)»",line)]
            if (titles!=[_word(quest["nom"])] or not re.search(r"\b"+re.escape(_word(npc))+r"\b",_word(line))
                or not re.search(r"\b(?:fais|faites|termine|terminez)\b",_word(line))
                or not re.search(r"\bniveau "+str(minimum)+r" minimum\b",_word(line))):
                continue
            script.append(line)
        if len(script)!=1:
            return None
        entries.append(dict(quête=q,fiche_hôte=h,porte=group["porte"],carte_de_prise=mid,pnj=actor,
                            coordonnées=list(xy),niveau_min=minimum,conditionnel_si_accès_non_ouvert=True,
                            progression_en_jeu_non_vérifiée=True))
    return entries[0] if len(entries)==1 else None


def _side_reference(ref, overlap, reward, n, emitters, q):
    """Classify a late subobjective distinct from its decoded reward chain."""
    if (not reward or q in reward.get("possibles",()) or q in reward.get("obligatoires",())
        or q in overlap["directes"] or q in overlap["via_succès"] or q not in overlap["via_objectif"]):
        return None
    level=LEVEL.fullmatch(n["quests"][q].get("startCriterion") or "")
    ceiling=(ref.get("niveaux_indicatifs") or [None])[-1]
    if not level or type(ceiling) is not int or int(level[2])+(level[1]==">")<=ceiling:
        return None
    witnesses=[]
    for entry in (*ref["préalables"],*ref["étapes"]):
        if entry["type"]!="objectif_de_succès" or entry.get("introuvable") or q not in emitters.get(entry["id"],()):
            continue
        parent=entry.get("succès_parent")
        if not parent or parent==reward["succès"] or parent not in n["achievements"]:
            return None
        witnesses.append((entry["id"],parent))
    if len(witnesses)!=1:
        return None
    oid,parent=witnesses[0]
    return dict(quête=q,objectif_de_checklist=oid,succès_parent=parent,succès_qui_récompense=reward["succès"],
                niveau_min=int(level[2])+(level[1]==">"),fin_indicative=ceiling,
                hors_des_conditions_de_récompense_décodées=True,
                conditions_non_décodées_restent_à_vérifier=not reward["objectifs_entièrement_traduits"])


def reconcile(reference, overlap, gaps, reward_scope, plans, n, journal, emitters):
    out={}
    for mode,plan in plans.items():
        seen={r["quete"] for r in plan["etapes"]}
        tracked, reward_gaps, opaque = set(), [], []
        for pid,r in reward_scope.items():
            obligations=set(r["obligatoires"])
            tracked.update(obligations)
            if missing:=obligations-seen:
                reward_gaps.append(dict(progression=pid, objet=r["objet"], quêtes_absentes=sorted(missing)))
            if not r["objectifs_entièrement_traduits"]:
                opaque.append(dict(progression=pid,objet=r["objet"],nom=n["items"].get(r["objet"],{}).get("nom")))
        status=defaultdict(list)
        unresolved=[]
        for q,legacy in gaps[mode]["quêtes"].items():
            for pid, row in overlap[mode].items():
                if q not in row["absentes_à_instruire"]:
                    continue
                stamp=dict(progression=pid, nom_progression=row["référence"])
                if proof:=_embedded(n,journal,plan,q):
                    status["déjà_prévu_sur_une_fiche_hôte"].append(stamp|proof)
                elif proof:=_side_reference(reference["progressions"][pid],row,reward_scope.get(pid),n,emitters,q):
                    status["mention_indirecte_hors_chaîne_décodée"].append(stamp|proof)
                else:
                    unresolved.append(stamp|dict(quête=q,nom=legacy["nom"],raisons=legacy["raison"]))
        out[mode]=dict(
            fiches=len(seen), récompenses_recoupées=len(reward_scope),
            récompenses_entièrement_traduites=len(reward_scope)-len(opaque),
            récompenses_partielles=opaque, quêtes_obligatoires_distinctes_identifiées=len(tracked),
            quêtes_obligatoires_identifiées_et_présentes=len(tracked&seen),
            obligations_identifiées_absentes=reward_gaps, écarts_de_checklist_non_expliqués=unresolved,
            écarts_de_checklist_expliqués=dict(status),
            liaisons_et_progression_en_jeu_non_certifiées=True,
        )
    return out


def reference_scope(order, plans, native, conditions):
    """Compare the same quest IDs and mandatory native links in each route."""
    if not isinstance(order, list) or any(type(q) is not int or q <= 0 for q in order):
        raise ValueError("Identifiants de référence invalides")
    editorial_rank = {q: i for i, q in enumerate(order)}
    if len(editorial_rank) != len(order):
        raise ValueError("Identifiants de référence dupliqués")
    quests = native["quests"]
    common = [q for q in order if q in quests]
    absent = [q for q in order if q not in quests]
    links, unknown = set(), []
    for q in common:
        record = conditions.get(q)
        if record is None or record.get("critère_natif") != (quests[q].get("startCriterion") or ""):
            unknown.append(q)
            continue
        if record.get("conditions_non_interprétées") or record.get("alternatives_non_tranchées"):
            unknown.append(q)
        for gate in record["conditions_expliquées"]:
            if gate["type"] not in {"fin_de_quête", "nombre_de_fins"}:
                continue
            parent = gate["quête"]
            if parent in editorial_rank and parent in quests:
                links.add((parent, q))
    ordered_links = sorted(links)
    inversions = [[p, q] for p, q in ordered_links if editorial_rank[p] >= editorial_rank[q]]
    stats = dict(quêtes_de_référence=len(order), quêtes_communes_client=len(common),
                 quêtes_absentes_client=len(absent), critères_à_revoir=len(unknown),
                 liens_natifs_comparables=len(links), inversions_éditoriales=len(inversions))
    profiles = {}
    for mode, plan in plans.items():
        rank = {row["quete"]: i for i, row in enumerate(plan["etapes"])}
        missing = [q for q in common if q not in rank]
        comparable = [(p, q) for p, q in ordered_links if p in rank and q in rank]
        missing_parents = [[p, q] for p, q in ordered_links if p not in rank and q in rank]
        reversed_links = [[p, q] for p, q in comparable if rank[p] >= rank[q]]
        profiles[mode] = dict(quêtes_du_périmètre_absentes=missing, liens_inversés=reversed_links,
                              prérequis_absents=missing_parents)
        stats[mode] = dict(quêtes_du_périmètre_présentes=len(common)-len(missing),
                           liens_comparables=len(comparable), liens_inversés=len(reversed_links),
                           prérequis_absents=len(missing_parents))
    return dict(ordre_éditorial=order, quêtes_absentes_client=absent, critères_à_revoir=unknown,
                inversions_éditoriales=inversions, profils=profiles, stats=stats)


def progression_audit(plan, native, conditions, reports):
    """Document level gates and late low-level cards; never simulate gained XP."""
    rows=plan["etapes"]
    start=plan["niveau_depart"]
    rank={r["quete"]:i for i,r in enumerate(rows,1)}
    by_id={r["quete"]:r for r in rows}
    valid=lambda v:type(v) is int and 1<=v<=200
    indicative={q:r.get("niveau_indicatif") for q,r in by_id.items()}
    band=lambda v:0 if v<=start else 1+(v-1)//10
    thresholds,backs,unverified,conflicts,conditional=[],[],[],[],[]
    floors={}
    high=start
    previous=None
    for q,r in by_id.items():
        at=rank[q]
        level=indicative[q]
        if valid(level):
            if previous is not None and band(indicative[previous])>band(level):
                parents=set(r.get("prerequis",()))|set(r.get("ordre_avant",()))
                higher=sorted(p for p in parents if valid(indicative.get(p))
                              and band(indicative[p])>band(level))
                backs.append(dict(fiche=at,quête=q,niveau=level,précédente=previous,
                                  niveau_précédent=indicative[previous],prérequis_supérieurs=higher))
            previous=q
        declared=r.get("niveau_requis")
        floor=declared if valid(declared) else 1
        compatible=True
        current=native["quests"].get(q)
        record=conditions.get(q)
        if current is None or record is None or record.get("critère_natif")!=(current.get("startCriterion") or ""):
            unverified.append(q)
        else:
            low,upper=1,200
            for c in record.get("conditions_expliquées",()):
                if c["type"]!="niveau":
                    continue
                op,v=c["comparaison"],c["valeur"]
                if op in (">",">=","="):
                    low=max(low,v+(op==">"))
                if op in ("<","<=","="):
                    upper=min(upper,v-(op=="<"))
            compatible=max(start,high,floor,low)<=upper
            if (low>floor or not compatible or
                    (declared is not None and not (type(declared) is int and 0<=declared<=200))):
                conflicts.append(dict(fiche=at,quête=q,niveau_affiché=declared,
                                      minimum_natif=low,maximum_natif=upper,
                                      seuil_antérieur=high))
            floor=max(floor,low)
            if any(re.search(r"\bPL\s*[<>=!]",c) for c in (
                    *record.get("alternatives_non_tranchées",()),*record.get("conditions_non_interprétées",()))):
                conditional.append(q)
        floors[q]=floor
        if compatible and floor>high:
            thresholds.append(dict(fiche=at,quête=q,niveau_requis=floor))
            high=floor

    # Reuse the native room observations, not the editorial names or map
    # coordinates. Boundary, ambiguous and possible annex rooms stay unknown.
    observations=defaultdict(set)
    ambiguous=[]
    dungeons=native.get("dungeons",{})
    for witness in reports.get("repères_de_donjon",{}).get("repères",()):
        q,oid=witness["quête"],witness["objectif"]
        owners=witness["rôles_par_donjon"]
        if len(owners)==1:
            d,roles=next(iter(owners.items()))
            d=int(d)
            dungeon=dungeons.get(d,{})
            mid=witness["carte_du_journal"]
            if (q in rank and roles==["intérieur"] and mid in dungeon.get("mapIds",())
                    and native.get("questobjectives",{}).get(oid,{}).get("mapId")==mid
                    and valid(dungeon.get("minLevel"))):
                observations[q,d].add(oid)
                continue
        ambiguous.append(dict(quête=q,objectif=oid))
    visits=[]
    for q,d in sorted(observations,key=lambda pair:(rank[pair[0]],pair[1])):
        minimum=dungeons[d]["minLevel"]
        visits.append(dict(fiche=rank[q],quête=q,donjon=d,objectifs=sorted(observations[q,d]),
                           niveau_donjon=minimum,niveau_minimum_documenté=max(minimum,floors[q]),
                           niveau_indicatif=indicative[q]))
    shared,unverified_shared=[],[]
    for b in reports.get("briefings_de_combat",{}).get("passages",()):
        qs=[t["quête"] for t in b["objectifs_de_combat"]]
        if len(qs)<2:
            continue
        q,d=b["fiche"],b["lieu"][0]
        minimum=dungeons.get(d,{}).get("minLevel")
        if q not in rank or any(member not in rank for member in qs) or not valid(minimum):
            unverified_shared.append(dict(quête=q,donjon=d,quêtes=qs))
            continue
        shared.append(dict(fiche=rank[q],quête=q,donjon=d,quêtes=qs,
                           niveau_minimum_documenté=max(minimum,*(floors[m] for m in qs)),
                           niveau_indicatif=indicative[q],conditionnel=True))
    blocks=[dict(fiche=b["premiere_fiche"],quêtes=b["quêtes"],
                 niveau_minimum_documenté=b["niveau_minimum_du_scénario"],conditionnel=True)
            for b in plan.get("blocs_actions_ordonnes",())]
    unknown=[q for q,v in indicative.items() if not valid(v)]
    stats=dict(fiches=len(rows),seuils_de_lancement=len(thresholds),reculs_de_palier=len(backs),
               niveaux_indicatifs_inconnus=len(unknown),conditions_natives_non_recoupées=len(unverified),
               seuils_à_relire=len(conflicts),alternatives_de_niveau=len(conditional),
               visites_de_donjon_documentées=len(visits),objectifs_de_donjon_non_recoupés=len(ambiguous),
               donjons_au_dessus_du_niveau_indicatif=sum(valid(v["niveau_indicatif"])
                   and v["niveau_minimum_documenté"]>v["niveau_indicatif"] for v in visits),
               passages_partagés_conditionnels=len(shared),passages_partagés_non_recoupés=len(unverified_shared),
               partages_au_dessus_du_niveau_indicatif=sum(valid(v["niveau_indicatif"])
                   and v["niveau_minimum_documenté"]>v["niveau_indicatif"] for v in shared),
               blocs_conditionnels=len(blocks),
               niveau_en_jeu_non_démontré=True)
    return dict(stats=stats,niveau_depart=start,seuils_de_lancement=thresholds,reculs_de_palier=backs,
                niveaux_indicatifs_inconnus=unknown,conditions_natives_non_recoupées=unverified,
                seuils_à_relire=conflicts,alternatives_de_niveau=conditional,visites_de_donjon=visits,
                objectifs_de_donjon_non_recoupés=ambiguous,passages_partagés=shared,
                passages_partagés_non_recoupés=unverified_shared,blocs_conditionnels=blocks)


def walking_coverage(plan, data):
    """Count distinct adjacent transfers, never unavailable or duplicated legs."""
    order=[row["quete"] for row in plan["etapes"]]
    total=max(0,len(order)-1)
    if len(set(order))!=len(order):
        raise ValueError("Ordre incohérent de liaisons")
    if data is None:
        local,legs=0,[]  # No archived index: no measured transitions.
    else:
        local=data["même_carte"]
        legs=data["transferts_candidats_dans_le_sous_graphe"]
        if (type(data["transferts_total"]) is not int or data["transferts_total"]!=total
                or type(local) is not int or local<0 or not isinstance(legs,list)):
            raise ValueError("Nombre incohérent de liaisons")
    adjacent=set(zip(order,order[1:]))
    seen=set()
    for leg in legs:
        pair=(leg.get("quête_précédente"),leg.get("quête_suivante")) if isinstance(leg,dict) else ()
        if (len(pair)!=2 or any(type(q) is not int for q in pair)
                or pair not in adjacent or pair in seen):
            raise ValueError("Liaison cardinale absente de l'ordre ou dupliquée")
        seen.add(pair)
    measured=len(seen)
    if total < local+measured:
        raise ValueError("Nombre incohérent de liaisons")
    return dict(entre_fiches=total, carte_de_départ_du_suivant_identique_au_rendu=local,
                liaisons_cardinales_candidates=measured, hors_mesure_cardinale=total-local-measured,
                distance_optimale_globale_non_démontrée=True)

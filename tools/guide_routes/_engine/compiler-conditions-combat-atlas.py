"""Discover preparatory and in-combat conditions; no inferred character progress."""
from collections import Counter, defaultdict
from copy import deepcopy
from pathlib import Path
import re
from runpy import run_path

_EXIT=run_path(str(Path(__file__).with_name("compiler-actions-avant-sortie.py")))
norm,actor,contains,blocks=(_EXIT[k] for k in ("norm","actor","contains","source_blocks"))

LAUNCH=re.compile(r"\bavant (?:de |d')(?:lancer (?:le|un) combat|combattre|attaquer|affronter|entrer dans le donjon)\b")
KILL=re.compile(r"\bavant (?:de |d')(?:tuer|vaincre|achever)\b")
TALK=re.compile(r"\b(?:parlez|parler|discutez|discuter|interrogez|interroger)\b")
EQUIP=re.compile(r"\b(?:equiper|equipez|munissez-vous de|avoir [^.!?]{0,80}? equipee?s?|gard(?:er|ez) [^.!?]{0,80}? equipee?s?)\b")
USE=re.compile(r"\b(?:utiliser|utilisez|cliquez|activer)\b")
INVENTORY=re.compile(r"\b(?:sur vous|en stock|dans (?:votre|l') inventaire|posseder)\b")
SPELL=re.compile(r"\b(?:lancer|lancez|utiliser|utilisez) (?:ce|le|un|son) sort\b")
SPELL_NAME=re.compile(r"(?:nouveau sort|nom du sort)\s*:\s*([^.!?\n:]{3,85}?)(?=\s+qui\b|\s+pour\b|\s*[.!?]|$)",re.I)
ACTIONABLE_GATE=re.compile(r"\b(?:il (?:faudra|faut)|vous devez|imperativement|necessaire|obligatoire|attention)\b")
ADVICE=re.compile(r"\b(?:conseille|recommande|facultatif|je vous conseille|idealement|privilegier)\b")
TRANSPORT=re.compile(r"\b(?:portail|ankre|zaap|teleportation)\b")
POST=re.compile(r"\b(?:reparler|reparlez|avant de quitter|avant de sortir)\b")
JOINED=re.compile(r"\bcombat(?:tez)? (?:contre|en groupe|solo)\b|\b(?:vaincre|battez|terrasser)\b")
EQUIP_ATOM=re.compile(r"POE([1-9]\d*)")
MARK=re.compile(r"(Qa|Qs|Qo)([=<>])([1-9]\d*)")
SOURCE_TEMPLATE=re.compile(r"\b(?:lancer|demarrer|prendre) (?:aussi )?la quete\b")


def classify(line):
    s=norm(line)
    launch,kill=LAUNCH.search(s),KILL.search(s)
    if not (launch or kill):
        return "hors_sujet"
    if TRANSPORT.search(s):
        return "transport_hors_périmètre"
    # Read directives in clauses, not a word like "attaquer" from flavour text.
    if SPELL.search(s) and kill and ACTIONABLE_GATE.search(s):
        return "sort_pendant_le_combat"
    if (ADVICE.search(s) and not re.search(r"attention|absolument|imperativement|vous devez",s)
            or SOURCE_TEMPLATE.search(s)):
        return "conseil_ou_autre_quête"
    if not ACTIONABLE_GATE.search(s):
        return "signal_non_impératif"
    if EQUIP.search(s):
        return "équipement_avant_le_combat"
    if launch and TALK.search(s):
        return "dialogue_avant_le_combat"
    if USE.search(s):
        return "utilisation_à_recouper"
    if INVENTORY.search(s):
        return "stock_à_recouper"
    return "non_identifié"


def top_conjunction(s):
    """Return only unconditional atoms, never lift POE from an OR branch."""
    out=[]; start=0; depth=0
    for i,c in enumerate(s):
        if c=="(":
            depth+=1
        elif c==")":
            depth-=1
        elif c=="|" and not depth:
            return []
        elif c=="&" and not depth:
            out.append(s[start:i].strip());start=i+1
        if depth<0:
            return []
    parts=out+[s[start:].strip()]
    return parts if depth==0 and all(parts) else []


def linked_drop(monster,drop,old,array):
    """Check exact drop/item identity, criterion and grade rates in both snapshots."""
    rates=drop.get("percentDropsForGrades")
    if drop.get("monsterId")!=monster or not rates:
        return False
    # Decoder versions renumber individual drop rows. Reconcile the
    # monster/object pair and whole rule, not the ephemeral row number.
    stable=lambda d: (array(d,"percentDropsForGrades") or
                      [d.get(f"percentDropForGrade{i}") for i in range(1,len(rates)+1)])
    matches=[d for d in array(old.get(monster,{}),"drops") if d.get("objectId")==drop.get("objectId")
             and d.get("monsterId")==monster and d.get("criterions")==drop.get("criterions")]
    return len(matches)==1 and list(stable(matches[0]))==rates


def owner_maps(native,compiled):
    owner={}
    item_use=defaultdict(list)
    for q,r in compiled["quêtes"].items():
        if not r.get("journal_relié"):
            continue
        for oid in r["objectifs"]:
            step=native["questobjectives"].get(oid,{}).get("stepId")
            if native["queststeps"].get(step,{}).get("questId")!=q:
                continue
            owner[oid]=q
            record=compiled["objectifs_expliqués"].get(oid,{})
            if record.get("genre")=="item" and (item:=record.get("entités",{}).get("objet")):
                item_use[q,item].append(oid)
    return owner,item_use


def _gate_owners(native,owner,atoms):
    out=set()
    for c in atoms:
        hit=MARK.fullmatch(c)
        if not hit:
            continue
        kind,_,value=hit.groups(); n=int(value)
        q=(n if kind=="Qa" else native["queststeps"].get(n,{}).get("questId")
           if kind=="Qs" else owner.get(n))
        if not q:
            return set()
        out.add(q)
    return out


def _equip_records(native,compiled,old,array,owner,item_use,excluded):
    out=defaultdict(list); totals=Counter()
    for monster,m in native["monsters"].items():
        for d in m.get("drops") or []:
            criterion=d.get("criterions") or ""
            if "POE" not in criterion:
                continue
            totals["mentions_d_équipement_du_client"]+=1
            atoms=top_conjunction(criterion)
            gear=sorted({int(g[1]) for c in atoms if (g:=EQUIP_ATOM.fullmatch(c))})
            if not gear:
                totals["branche_d_équipement_non_unique"]+=1
                continue
            owners=_gate_owners(native,owner,atoms)
            if len(owners)!=1:
                totals["quête_du_butin_non_unique"]+=1
                continue
            q=next(iter(owners)); item=d.get("objectId")
            quest=native["quests"].get(q,{})
            if not quest or excluded(q) or quest.get("isEvent"):
                continue
            # A POE drop may be only the bonus compared with a POX drop.
            # Do not project equipment as necessary if any other row exists.
            if (sum(dr.get("objectId")==item for dr in m["drops"])!=1
                    or sum(dr.get("objectId")==item for dr in array(old.get(monster,{}),"drops"))!=1):
                totals["autre_variante_de_butin_pas_de_condition_imposée"]+=1
                continue
            used=item_use.get((q,item))
            if not used or not linked_drop(monster,d,old,array):
                totals["butin_de_quête_non_recoupé"]+=1
                continue
            items=native["items"]
            product=items.get(item,{}).get("nom")
            names=[items.get(i,{}).get("nom") for i in gear]
            if not product or not all(names):
                totals["objet_non_localisé"]+=1
                continue
            ids=compiled["quêtes"][q]["objectifs"]
            markers=[h.groups() for atom in atoms if (h:=MARK.fullmatch(atom))]
            scopes=[int(n) for _,_,n in markers]
            # Require one explicit combat against this monster in the quest
            # before its handoff. Without one keep the data, not a route cue.
            combats=[]
            for oid in ids[:ids.index(used[0])]:
                o=compiled["objectifs_expliqués"].get(oid,{})
                if o.get("genre")=="combat" and o.get("entités",{}).get("monstre")==monster:
                    comps=[(op,int(n)) for kind,op,n in markers if kind=="Qo"]
                    if comps and all(v in ids and (ids.index(oid)>ids.index(v) if op==">" else
                              ids.index(oid)<ids.index(v) if op=="<" else oid==v) for op,v in comps):
                        combats.append((oid,o.get("carte")))
            exact=[int(n) for kind,op,n in markers if kind=="Qo" and op=="="]
            bound=exact[0] if len(exact)==1 else None
            if (bound not in ids[:ids.index(used[0])] or
                    compiled["objectifs_expliqués"].get(bound,{}).get("genre")!="interaction"):
                bound=None
            lower=[int(n) for kind,op,n in markers if kind=="Qo" and op==">"]
            out[q].append(dict(quête=q,monstre=monster,nom_monstre=m["nom"],objets_équipés=gear,
                        noms_équipement=names,objet_butin=item,nom_butin=product,objectifs_de_remise=used,
                        preuve_critère=criterion,fenêtre_critère=scopes,
                        combat=combats[0] if len(combats)==1 else None,
                        objectif_de_combat_impliqué=bound,seuil_précédent=lower[0] if len(lower)==1 else None))
    return dict(out),totals


def _dialogue(q,native,catalog,records,local_context):
    loc=_EXIT["objective_location"]
    candidates=[]
    for i,(oid,o) in enumerate(records):
        fight=_EXIT["reference_fight"](native,catalog,o)
        if not fight or i==0:
            continue
        di,mid,mon=fight
        dungeon,boss=catalog["meta"][di]
        if not (contains(local_context,dungeon) or any(contains(local_context,a) for a in boss)):
            continue
        before_id,before=records[i-1]
        # The predecessor must be the actor mentioned in the source.
        # When it is a free-text native objective, identify the actor from
        # a separate matching dialogue inside the same instance, not its XY.
        matches=[]
        for _,witness in records[i+1:]:
            who=witness.get("entités",{}).get("nom_pnj")
            wn=witness.get("entités",{}).get("pnj")
            location=loc(native,catalog,witness)
            if (not who or not wn or not location or location[0]!=di
                    or witness.get("genre")!="dialogue"
                    or before.get("genre") not in {"dialogue","interaction"}):
                continue
            if (not contains(norm(before["titre"]),norm(who)) or not contains(local_context,norm(who))):
                continue
            if not TALK.search(local_context):
                continue
            matches.append((who,wn))
        if len(set(matches))!=1:
            continue
        who,who_id=matches[0]
        candidates.append(dict(quête=q,objectif=before_id,objectif_titre=before["titre"],
                            acteur=who,pnj=who_id,boss=native["monsters"][mon]["nom"],
                            monstre=mon,carte_du_combat=mid,donjon=di,objectif_de_combat=oid,
                            type="dialogue_avant_combat",attestation="objectif_natif_avant_le_boss"))
    return candidates[0] if len(candidates)==1 else None


def _spell(q,records,native,old,array,source):
    signals=list(SPELL_NAME.finditer(source))
    if len(signals)!=1:
        return None
    spell=signals[0][1].strip()
    if not spell.casefold().startswith("sortilège") and len(spell.split())>7:
        return None
    line=norm(source)
    if not SPELL.search(line):
        return None
    possible=[]
    for oid,o in records:
        if o.get("genre")!="item":
            continue
        item=o.get("entités",{}).get("objet")
        step_id=native["questobjectives"].get(oid,{}).get("stepId")
        step=native["queststeps"].get(step_id,{})
        if step.get("questId")!=q:
            continue
        for mon,m in native["monsters"].items():
            boss=m.get("nom","")
            if not boss or not contains(line,actor(boss)) or not contains(norm(step.get("nom","")),actor(boss)):
                continue
            # Require an explicit target "sur <exact monster>" and a drop
            # attached to this very journal step. Neither proves spell behavior.
            if not any(contains(line,phrase) for phrase in ("sur "+norm(boss),"sur "+actor(boss))):
                continue
            for d in m.get("drops") or []:
                if (d.get("objectId")==item and f"Qs={step_id}" in top_conjunction(d.get("criterions") or "")
                        and linked_drop(mon,d,old,array)):
                    possible.append(dict(quête=q,objectif=oid,objectif_titre=step["nom"],sort=spell,boss=boss,
                        monstre=mon,étape_active=step_id,objet_butin=item,
                        type="sort_pendant_combat",attestation="moment_du_sort_documenté_par_le_guide"))
    return possible[0] if len(possible)==1 else None


def _extra_equipment(rows,records,gear,quest_title,source):
    """Match equipment instructions beyond the literal 'avant de combattre' form."""
    if not gear:
        return []
    by_obj=dict(records)
    lines=[(i,norm(t)) for i,t in rows]
    result=[]
    for f in gear:
        oid=f["objectif_de_combat_impliqué"]
        if not oid or not by_obj[oid].get("carte"):
            continue
        gear_names=[norm(n) for n in f["noms_équipement"]]
        explicit=[(i,l) for i,l in lines if EQUIP.search(l)
                  and all(contains(l,n) for n in gear_names)]
        if not any("durant le combat" in t or "pendant le combat" in t for _,t in explicit):
            continue
        if not any("equipez" in t or "equiper" in t for _,t in explicit):
            continue
        result.append(dict(quête=f["quête"],quête_titre=quest_title,source=source,objectif=oid,
            objectif_titre=by_obj[oid]["titre"],boss=f["nom_monstre"],monstre=f["monstre"],
            carte_du_combat=by_obj[oid]["carte"],type="équiper_avant_combat",
            objets_équipés=f["objets_équipés"],noms_équipement=f["noms_équipement"],
            nom_butin=f["nom_butin"],critère_butin=f["preuve_critère"],
            garder_pendant_le_combat=True,bloc=explicit[0][0],
            attestation="butin_du_combat_et_équipement_recoupés"))
    groups=defaultdict(list)
    for f in gear:
        if f["seuil_précédent"] is not None and not f["combat"] and not f["objectif_de_combat_impliqué"]:
            groups[(f["seuil_précédent"],tuple(f["objets_équipés"]))].append(f)
    for (oid,equips),recs in groups.items():
        craft=by_obj.get(oid,{})
        if (len({r["monstre"] for r in recs})<2 or len(equips)!=1
                or craft.get("entités",{}).get("objet")!=equips[0]
                or not norm(craft.get("titre","")).startswith("fabriquer")
                or not craft.get("carte")):
            continue
        gear_name=recs[0]["noms_équipement"][0]
        words={w for w in re.findall(r"[a-z]{5,}",norm(gear_name))}
        hints=[(i,t) for i,t in lines if EQUIP.search(t) and "combattre" in t and
               any(contains(t,w) for w in words)]
        if len(hints)!=1:
            continue
        i,_=hints[0]
        result.append(dict(quête=recs[0]["quête"],quête_titre=quest_title,source=source,objectif=oid,
            objectif_titre=craft["titre"],type="équiper_avant_collecte",objets_équipés=list(equips),
            noms_équipement=[gear_name],indices_équipement=sorted(words),bloc=i,
            cibles=[dict(monstre=f["monstre"],nom=f["nom_monstre"],critère=f["preuve_critère"],
                         objet=f["nom_butin"]) for f in recs],
            attestation="fabrication_puis_butins_équipés_recoupés"))
    return result


def compile(native,compiled,quests,baseline,array,*,excluded):
    catalog=_EXIT["dungeon_catalog"](native)
    old=baseline["monsters"]
    owner,item_use=owner_maps(native,compiled)
    equipment,stats=_equip_records(native,compiled,old,array,owner,item_use,excluded)
    known=defaultdict(dict); review=[]
    for key,local in quests.items():
        q=int(key); rows=blocks(local)
        stats["solutions_scannées"]+=1
        stats["blocs_scannés"]+=len(rows)
        quest=native["quests"].get(q)
        linked=compiled["quêtes"].get(q,{})
        usable=(quest and not excluded(q) and not quest.get("isEvent") and linked.get("journal_relié")
                and local.get("quest_id")==q and local.get("mapping_status")=="matched"
                and norm(quest.get("nom",""))==norm(local.get("name","")) and local.get("source_url"))
        records=[(o,compiled["objectifs_expliqués"][o]) for o in linked.get("objectifs",[])
                 if o in compiled["objectifs_expliqués"]] if usable else []
        for i,(n,text) in enumerate(rows):
            kind=classify(text)
            if kind=="hors_sujet":
                continue
            stats["mentions_du_guide"]+=1
            if not usable or kind in {"transport_hors_périmètre","conseil_ou_autre_quête","signal_non_impératif"}:
                stats[kind if usable else "hors_profil_permanent_ou_identité_non_recoupée"]+=1
                continue
            fact=None
            if kind=="dialogue_avant_le_combat":
                context=" ".join(norm(t) for _,t in rows[max(0,i-1):i+3])
                fact=_dialogue(q,native,catalog,records,context)
            elif kind=="sort_pendant_le_combat":
                fact=_spell(q,records,native,old,array,text)
            elif kind=="équipement_avant_le_combat":
                found=[f for f in equipment.get(q,[]) if f["combat"]
                       and contains(norm(text),actor(f["nom_monstre"]))]
                if len(found)==1:
                    f=found[0]; objective,mid=f["combat"]
                    fact=dict(quête=q,objectif=objective,objectif_titre=dict(records)[objective]["titre"],
                        boss=f["nom_monstre"],monstre=f["monstre"],carte_du_combat=mid,
                        objets_équipés=f["objets_équipés"],noms_équipement=f["noms_équipement"],
                        nom_butin=f["nom_butin"],critère_butin=f["preuve_critère"],
                        type="équiper_avant_combat",attestation="équipement_recoupé_sur_le_butin")
            if not fact:
                review.append(dict(quête=q,bloc=n,signal=kind,motif="condition_non_recoupée"))
                continue
            known[q].setdefault((fact["type"],fact["objectif"]),
                fact|dict(quête_titre=quest["nom"],source=local["source_url"],bloc=n))
        if usable:
            for fact in _extra_equipment(rows,records,equipment.get(q,()),quest["nom"],local["source_url"]):
                known[q].setdefault((fact["type"],fact["objectif"]),fact)
    return dict(faits={q:list(v.values()) for q,v in known.items()},butins_équipés=equipment,
                limites=dict(stats),à_revoir=review)


def _anchor(lines,f,native):
    if f["type"]=="équiper_avant_collecte":
        matches=[i for i,t in enumerate(lines) if EQUIP.search(norm(t)) and "combattre" in norm(t)
                 and any(contains(norm(t),w) for w in f["indices_équipement"])]
        return matches[0] if len(matches)==1 else None
    d=f.get("donjon")
    if not d and f.get("carte_du_combat"):
        ds=[di for di,row in native["dungeons"].items() if f["carte_du_combat"] in row.get("mapIds",[])]
        d=ds[0] if len(ds)==1 else None
    dungeon=norm(native["dungeons"].get(d,{}).get("nom",""))
    if dungeon:
        headers=[i for i,t in enumerate(lines) if "donjon :" in norm(t) and contains(norm(t),dungeon)]
        if len(headers)==1:
            return headers[0]
        if headers:
            return None
    boss=actor(f["boss"])
    combat=[i for i,t in enumerate(lines) if JOINED.search(norm(t)) and contains(norm(t),boss)
            and not (SPELL.search(norm(t)) or LAUNCH.search(norm(t)) or KILL.search(norm(t)))]
    if len(combat)==1:
        return combat[0]
    if not combat and f.get("garder_pendant_le_combat"):
        gear=[norm(n) for n in f["noms_équipement"]]
        before=[i for i,t in enumerate(lines) if re.search(r"\b(?:equiper|equipez)\b",norm(t)) and
                all(contains(norm(t),n) for n in gear)]
        if len(before)==1:
            return before[0]
    return None


def _message(f):
    if f["type"]=="équiper_avant_collecte":
        names=", ".join(f["noms_équipement"])
        targets=", ".join(x["nom"] for x in f["cibles"])
        return f"Avant la collecte, équipe « {names} » pour les combats contre : {targets}."
    boss=f["boss"]
    if f["type"]=="dialogue_avant_combat":
        return f"Avant de lancer le combat contre {boss}, parle à {f['acteur']} pour cette quête. Le dialogue après le combat est une étape distincte."
    if f["type"]=="équiper_avant_combat":
        names=", ".join(f["noms_équipement"])
        extra=(" Garde cet équipement pendant le combat." if f.get("garder_pendant_le_combat") else
               " L’avoir dans l’inventaire ne suffit pas.")
        return (f"Avant d’engager {boss}, équipe « {names} » sur le personnage qui doit obtenir "
                f"« {f['nom_butin']} »."+extra)
    return f"Pendant le combat contre {boss} : lance « {f['sort']} » sur {boss} avant de l’achever."


def project(plan,native,index,*,omit=()):
    rows=deepcopy(plan["etapes"]); report=dict(rappels=[],non_insérés=[])
    for r in rows:
        lines=r["actions_locales"]; positions=defaultdict(list)
        for f in index["faits"].get(r["quete"],()):
            if (r["quete"],f["objectif"],f["type"]) in omit:
                continue
            at=_anchor(lines,f,native)
            line=_message(f)
            if at is None:
                report["non_insérés"].append(dict(quête=r["quete"],objectif=f["objectif"],
                                                   motif="passage_non_unique"))
            elif line not in lines:
                positions[at].append((f,line))
        for at,entries in sorted(positions.items(),reverse=True):
            batch=[]
            for f,line in entries:
                if line in batch or line in lines:
                    continue
                if len(lines)+len(batch)>=850 or len(line)>1100:
                    report["non_insérés"].append(dict(quête=r["quete"],objectif=f["objectif"],
                                                       motif="capacité_du_lecteur"))
                    continue
                batch.append(line)
                report["rappels"].append(f|dict(indication=line))
            lines[at:at]=batch
            for m in r.get("succes_donjons",()):
                if m["avant"]>=at:
                    m["avant"]+=len(batch)
    return rows,report

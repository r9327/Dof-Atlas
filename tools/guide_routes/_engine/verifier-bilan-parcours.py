"""One read-only release check for both fixed guides and the reusable engine."""
import argparse
from collections import Counter
from copy import deepcopy
import inspect
import json
from hashlib import sha256
from pathlib import Path
from runpy import run_path
import re
from time import monotonic

ROOT=Path(__file__).parent
LOAD=lambda path:json.loads(path.read_bytes())
ids=lambda rows:{int(k):v for k,v in rows.items()}

CLASS_CHECKPOINTS = {(21,1960,8080),(21,1938,8043)}


def replay_class_projection(plan,n,journal,parse,engine,labels,view,*,recorded=None):
    """Prove the frozen class corrections or replay an already projected export."""
    source=plan
    if recorded is not None:
        source=deepcopy(plan)
        by={r["quete"]:r for r in source["etapes"]}
        # Remove only the two checkpoint branches in memory. Keep the notes
        # and all other conditions: the canonical projector must restore the
        # exact export, and a missing note must not silently pass.
        for klass,q,_ in sorted(CLASS_CHECKPOINTS):
            conditions=by[q]["conditions_a_verifier"]
            choices=[(i,x) for i,a in enumerate(conditions) if (x:=engine["split"](a,parse))]
            if len(choices)!=1 or klass not in choices[0][1][0]:
                raise ValueError(f"Branche de classe absente ou ambiguë : {q}")
            i,(options,common,_)=choices[0]
            remaining={k:v for k,v in options.items() if k!=klass}
            conditions[i]="|".join(
                "("+ "&".join([f"PG={k}",f"Pm={m}"]+([f"Qf={z}"] if z else [])+common)+")"
                for k,(m,z) in sorted(remaining.items()))
    repaired,variants=engine["project"](source,n,journal,parse,labels)
    keys=lambda rows:{(r["classe"],r["quête"],r["pnj"]) for r in rows}
    if len(variants)!=len(CLASS_CHECKPOINTS) or keys(variants)!=CLASS_CHECKPOINTS:
        raise ValueError("Corrections de classe non recoupées")
    if recorded is None:
        if view(repaired)==view(plan):
            raise ValueError("Les corrections historiques doivent être visibles")
    elif (repaired!=plan or len(recorded)!=len(keys(recorded))
          or any(r not in variants for r in recorded)):
        raise ValueError("Projection de classe enregistrée non reproductible")
    if [r["quete"] for r in repaired["etapes"]]!=[r["quete"] for r in plan["etapes"]]:
        raise ValueError("La projection de classe a changé les fiches")
    replay,added=engine["project"](repaired,n,journal,parse,labels)
    if replay!=repaired or added:
        raise ValueError("Projection de classe non idempotente")
    return repaired,variants


def output_hashes(snapshot, receipt):
    """Require every output of the historical or current snapshot format."""
    modes=("succes","dofus")
    required={"catalogue-jeu.json.gz"}|{
        f"{kind}/{mode}.json" for kind in ("editorial","apercu") for mode in modes}
    linear={f"parcours/{mode}.md" for mode in modes}
    version=receipt.get("version_rapport",1)
    hashes=receipt.get("sorties_sha256")
    if type(version) is not int or version not in (1,2) or not isinstance(hashes,dict):
        raise ValueError("Version ou inventaire des empreintes invalide")
    if (version==2 or linear & hashes.keys()
            or any((snapshot/name).exists() or (snapshot/name).is_symlink() for name in linear)):
        required|=linear
    if set(hashes)!=required or any(
            not isinstance(h,str) or not re.fullmatch(r"[0-9a-f]{64}",h) for h in hashes.values()):
        raise ValueError("Inventaire des empreintes incomplet ou inattendu")
    return hashes


def native_action_names(native):
    """Reuse the localized strings archived by the native catalogue."""
    names={}
    for table in ("quests","npcs","questobjectivetypes","items","monsters"):
        for row in native.get(table,{}).values():
            key,name=row.get("nameId"),row.get("nom")
            if type(key) is int and key>0 and isinstance(name,str) and name.strip():
                key=str(key)
                if key in names and names[key]!=name:
                    raise ValueError(f"Localisation native divergente : {key}")
                names[key]=name
    return names


def verify_retained_legs(original, chosen, origin, border, walking_leg):
    """Reuse an undocumented directed leg only if it was in the reference."""
    def edges(sequence):
        maps=[origin.map_id,*(a.location.map_id for a in sequence),border.map_id]
        return {(a,b) for a,b in zip(maps,maps[1:]) if a!=b}
    for a,b in sorted(edges(chosen)-edges(original)):
        if walking_leg(a,b) is None:
            raise ValueError(f"Nouvelle liaison non documentée : {a} → {b}")


def replay_native_block(plan, block, native, engine, names, *, walking_leg=None):
    """Compile the native chain again; replay the retained sequence, not the search."""
    record=block["actions"]
    original,evidence=engine["compile_actions"](plan,block["quêtes"],native,names)
    by_id={a.action_id:a for a in original}
    if list(by_id)!=record["taches_avant"] or set(by_id)!=set(record["taches_retenues"]):
        raise ValueError("Chaîne d'actions natives non reproductible")
    chosen=[by_id[ident] for ident in record["taches_retenues"]]
    exact=engine["exact_action_search"](Counter(a.quest_id for a in original).values())
    if (record.get("recherche")!=("exacte" if exact else "faisceau_borné")
            or record.get("largeur_faisceau")!=(None if exact else engine["WIDE_BEAM_WIDTH"])
            or record.get("combats_effectivement_économisés_non_mesurés") is not True
            or block.get("accès_serveur_non_vérifié") is not True):
        raise ValueError("Portée de preuve du bloc incohérente")
    members=set(block["quêtes"])
    cards={r["quete"]:r for r in plan["etapes"] if r["quete"] in members}
    for action in original:
        ident=action.action_id
        detail=dict(record["actions_detail"][ident])
        if action.is_start:
            detail.pop("contexte_source",None)
            if detail.pop("préalables_affichables",None)!=list(cards[action.quest_id].get("prealables_affichables") or ()):
                raise ValueError(f"Préalables affichés différents de la fiche : {ident}")
        if detail!=evidence[ident]|{"texte":action.title}:
            raise ValueError(f"Détail natif non reproductible : {ident}")
    completed=sorted(set().union(*(a.prerequisites_quests for a in original))-members)
    if completed!=record["prerequis_deja_termines"]:
        raise ValueError("Prérequis de scénario différents de la chaîne native")
    level=block["niveau_minimum_du_scénario"]
    floors=[plan["niveau_depart"],*(r["niveau_requis"] for r in cards.values()
                                   if r.get("niveau_requis") is not None)]
    floors.extend(native["quests"][a.quest_id].get("levelMin") for a in original if a.kind=="combat")
    if (type(level) is not int or not 1<=level<=200 or record["niveau"]!=level
            or any(type(v) is not int or not 1<=v<=level for v in floors)):
        raise ValueError("Niveau de scénario incompatible avec les actions natives")
    paid=any("abonné" in a.condition.required_flags for a in original)
    if block["abonnement_requis"] is not paid:
        raise ValueError("Abonnement du scénario non reproductible")
    profile=engine["RouteProfile"](level=level,flags=frozenset({"abonné"} if paid else ()))
    for sequence in (original,chosen):
        engine["audit_sequence"](sequence,original,profile,completed)
    stock=engine["minimum_initial_stock"](original,evidence)
    _,baseline_rest=engine["audit_inventory"](original,evidence,stock)
    log,rest=engine["audit_inventory"](chosen,evidence,stock)
    normalized=lambda value:json.loads(json.dumps(value,ensure_ascii=False))
    expected_inventory=dict(stock_initial=stock,passages_objets=log,stock_final=rest,
                            proposition_refusée_stock=None)
    if (rest!=baseline_rest or record.get("stock_à_préparer") is not True
            or normalized(record["inventaire"])!=normalized(expected_inventory)):
        raise ValueError("Stock natif du bloc non reproductible")
    if record.get("combats_mutualisables")!=engine["shared_combat_groups"](chosen,evidence):
        raise ValueError("Combat commun natif non reproductible")
    origin,border=original[0].location,original[-1].location
    before=engine["map_visits"](original,origin,border)
    after=engine["map_visits"](chosen,origin,border)
    gain=before["revisites"]-after["revisites"]
    expected_visits=dict(avant=before,proposition=after,retenues=after,revisites_évitées=gain)
    raccord=dict(carte=border.map_id,position=[border.x,border.y],
                 nécessaire=chosen[-1].location.map_id!=border.map_id)
    if (gain<=0 or record["gain_retenu"] is not True or block["revisites_évitées"]!=gain
            or record["taches_calculees"]!=record["taches_retenues"]
            or before["distinctes"]!=after["distinctes"]
            or normalized(record["visites"])!=normalized(expected_visits)
            or record["origine"]!=origin.map_id or record["sortie_commune"]!=border.map_id
            or record["raccord_sortie"]!=raccord
            or record["passages_avant"]!=before["total"]-1
            or record["passages_proposition"]!=after["total"]-1
            or record["passages_retenus"]!=after["total"]-1
            or record["actions"]!=len(original)):
        raise ValueError("Mesure des revisites natives non reproductible")
    if walking_leg is not None:
        verify_retained_legs(original,chosen,origin,border,walking_leg)
        old,new=(engine["cardinal_measure"](seq,origin,border,walking_leg) for seq in (original,chosen))
        measures=dict(avant=old,retenue=new)
        fields=dict(ancien_minimum_cardinal=old[0] if old is not None else None,
                    ancien_chemin_documenté=old[1] if old is not None else None,
                    nouveau_chemin_documenté=new[1] if new is not None else None)
        if (normalized(record["comparaison_cardinale"])!=normalized(measures)
                or any(type(block[k]) is not type(v) or block[k]!=v for k,v in fields.items())):
            raise ValueError("Mesure cardinale native non reproductible")


def verify_action_summary(plan, report, engine):
    """Replay selected totals and check the recorded search partition, not search again."""
    blocks=plan.get("blocs_actions_ordonnes",())
    totals=engine["block_totals"](blocks)
    if (any(k not in report or type(report[k]) is not type(v) or report[k]!=v for k,v in totals.items())
            or report.get("critère_optimisation")!="revisites_cartes_actions"
            or report.get("lecteur_modifié") is not False or report.get("temps_mesuré") is not False):
        raise ValueError("Compteurs de blocs d'actions incohérents")
    coverage=report["diagnostic_couverture"]
    states=("retenue","gain_non_retenu","simulée_sans_gain","simulation_non_aboutie","admissible_non_explorée")
    stages=[set() for _ in states]
    diagnostics={}
    for key,entry in coverage["par_quête"].items():
        q=int(key)
        if str(q)!=str(key) or q<=0 or q in diagnostics:
            raise ValueError("Identité de couverture invalide")
        state=entry["état"]
        diagnostics[q]=dict(entry)
        if state=="non_admissible":
            continue
        if (state not in states or type(entry.get("actions")) is not int or entry["actions"]<2
                or entry.get("source") not in {"journal","éditorial_recoupé"}):
            raise ValueError("État de couverture non reconnu")
        diagnostics[q]["état"]="admissible"
        for i in range(states.index(state),len(states)):
            stages[i].add(q)
    for block in blocks:
        counts=Counter(int(ident.split(":",1)[0]) for ident in block["actions"]["taches_avant"])
        for q in block["quêtes"]:
            row=diagnostics.get(q,{})
            source=block["sources_recoupées"].get(str(q),block["sources_recoupées"].get(q,{}))
            if (q not in stages[0] or counts[q]!=row.get("actions") or row.get("source")!=source.get("mode")):
                raise ValueError("Couverture retenue différente des actions du bloc")
    expected=engine["action_coverage"](plan["etapes"],diagnostics,stages[3],stages[2],stages[1],blocks)
    canonical=lambda value:json.dumps(json.loads(json.dumps(value)),sort_keys=True)
    if canonical(expected)!=canonical(coverage):
        raise ValueError("Partition de couverture des actions incohérente")


def replay_action_readings(plan, project, *, strict=False, native_replay=None):
    """Replay archived identities; new receipts require every block's proof."""
    report=dict(blocs_rejoués=0, blocs_sans_identités=0, actions_natives_rejouées=0)
    for block in plan.get("blocs_actions_ordonnes", ()):
        reading=block["lecture"]
        if not reading:
            raise ValueError("Lecture du bloc optimisé absente")
        if not any("native_action_ids" in row for card in reading
                   for row in card["manual_sections"]["now"]):
            if strict:
                raise ValueError("Identités natives absentes du bloc optimisé")
            report["blocs_sans_identités"]+=1
            continue
        actions=block["actions"]
        before,after=actions["taches_avant"],actions["taches_retenues"]
        if Counter(before)!=Counter(after):
            raise ValueError("Actions originales différentes des actions retenues")
        if tuple(reading)!=project(actions):
            raise ValueError("Lecture des actions natives non reproductible")
        details=actions["actions_detail"]
        quests=block["quêtes"]
        if (not quests or any(type(q) is not int or q<=0 for q in quests)
                or len(set(quests))!=len(quests)):
            raise ValueError("Quêtes du bloc invalides")
        original=[]
        for q in quests:
            chain=[ident for ident in before if ident.startswith(f"{q}:")]
            if (not chain or chain[0]!=f"{q}:prise"
                    or chain!=[ident for ident in after if ident.startswith(f"{q}:")]):
                raise ValueError(f"Ordre natif de la quête modifié : {q}")
            original.extend(chain)
        if original!=before or actions["quetes"]!=sorted(block["quêtes"]):
            raise ValueError("Actions étrangères ou ordre original du bloc incohérent")
        completed=set(actions["prerequis_deja_termines"])
        if strict and (completed!=set(block["prérequis_à_confirmer"])
                       or not completed<={r["quete"] for r in plan["etapes"][:block["premiere_fiche"]-1]}):
            raise ValueError("Prérequis externes au bloc non recoupés")
        for ident in after:
            detail=details[ident]
            if detail["phase"]=="prise" and not set(detail["prerequis"])<=completed:
                raise ValueError(f"Prérequis de prise non respecté : {ident}")
            if detail["phase"]=="rendu":
                completed.add(int(ident.split(":",1)[0]))
        if native_replay is not None:
            native_replay(plan,block)
        report["blocs_rejoués"]+=1
        report["actions_natives_rejouées"]+=len(after)
    return report


def verify_action_exports(snapshot, receipt, plans, project, render, reader, *, native=None, action_engine=None, walking_leg=None):
    """Bind the two current reading formats to their editorial source."""
    strict="lecture_actions_natives" in receipt
    expected=receipt.get("lecture_actions_natives")
    if strict and (not isinstance(expected,dict) or set(expected)!=set(plans)
                   or set(plans)!={"succes","dofus"}):
        raise ValueError("Reçu des identités natives incomplet")
    native_replay=None
    if strict and native is not None and any(p.get("blocs_actions_ordonnes") for p in plans.values()):
        if action_engine is None:
            raise ValueError("Compilateur natif absent du rejeu")
        names=native_action_names(native)
        native_replay=lambda plan,block:replay_native_block(plan,block,native,action_engine,names,
                                                          walking_leg=walking_leg)
    reports={}
    for mode,plan in plans.items():
        report=replay_action_readings(plan,project,strict=strict,native_replay=native_replay)
        if strict:
            if (not isinstance(expected[mode],dict) or expected[mode]!=report
                    or any(type(v) is not int for v in expected[mode].values())):
                raise ValueError(f"Reçu des identités natives incohérent : {mode}")
            if plan.get("profil")!=mode or plan.get("non_certifie") is not True:
                raise ValueError(f"Profil ou statut de lecture incohérent : {mode}")
            if (snapshot/f"apercu/{mode}.json").read_bytes()!=reader(plan):
                raise ValueError(f"Aperçu original différent des fiches : {mode}")
            if (snapshot/f"parcours/{mode}.md").read_bytes()!=render(plan).encode("utf-8"):
                raise ValueError(f"Lecture linéaire différente des fiches : {mode}")
        reports[mode]=report
    return reports


def verify_reference_scope(receipt, catalogue, plans, native, conditions, compare):
    key = "comparaison_périmètre_de_référence"
    if key not in receipt and key not in catalogue:
        return None  # Older snapshots did not archive the reference order.
    archive = catalogue.get(key) or {}
    proof = compare(archive.get("ordre_éditorial"), plans, native, conditions)
    reference = receipt.get("sources", {}).get("ordre_de_référence", {})
    if (archive != proof or receipt.get(key) != proof["stats"]
            or reference.get("quêtes_uniques") != len(proof["ordre_éditorial"])):
        raise ValueError("Comparaison du périmètre de référence non reproductible")
    return proof


def archived_walking_profiles(receipt, catalogue, plans):
    """Missing index is allowed; a partial archive is not an absent index."""
    key="déplacements_client"
    if key not in receipt and key not in catalogue:
        return {}
    stored,reported=catalogue.get(key),receipt.get(key)
    if (not isinstance(stored,dict) or not isinstance(reported,dict)
            or not isinstance(stored.get("sorties"),dict)):
        raise ValueError("Archive des déplacements incomplète")
    details,summary=stored.get("profils"),reported.get("profils")
    if (not isinstance(details,dict) or not isinstance(summary,dict)
            or set(details)!=set(plans) or set(summary)!=set(plans)
            or any(not isinstance(trip,dict) for trip in details.values())):
        raise ValueError("Profils des déplacements incomplets")
    if receipt.get("version_rapport",1)==1 and summary!=details:
        raise ValueError("Déplacements historiques différents du catalogue")
    return details


def verify_walking_legs(plan, trip, native, exits, endpoints):
    """Bound same-map counts and match each archived path to known native anchors."""
    order = [row["quete"] for row in plan["etapes"]]
    anchors = {q: endpoints(native, q) for q in order}
    local = possible_local = 0
    walked = set()
    for record in trip["transferts_candidats_dans_le_sous_graphe"]:
        a,b=record["quête_précédente"],record["quête_suivante"]
        path=record.get("cartes")
        walked.add((a, b))
        take, _ = anchors[b]
        _, finish = anchors[a]
        if (not isinstance(path,list) or len(path)<2
                or any(type(mid) is not int or mid<=0 for mid in path)
                or len(set(path))!=len(path) or type(record.get("changements")) is not int
                or record["changements"]!=len(path)-1 or not take or path[-1]!=take[0]
                or (finish is not None and path[0]!=finish[0])
                or any(y not in exits.get(x,()) for x,y in zip(path,path[1:]))):
            raise ValueError(f"Liaison cardinale non reproductible : {a} → {b}")
    for a, b in zip(order, order[1:]):
        take, _ = anchors[b]
        _, finish = anchors[a]
        if take and finish and take[0] == finish[0]:
            local += 1
        elif take and finish is None and (a, b) not in walked:
            # Generation can have an independent return witness unavailable here.
            possible_local += 1
    if not local <= trip["même_carte"] <= local + possible_local:
        raise ValueError("Nombre de raccords sur la même carte non reproductible")


def verify_phase_geography(receipt,catalogue,geo,reports):
    """Check the native geography and both archived profile proofs for v2."""
    if receipt.get("version_rapport",1)==1:
        return  # Historical snapshots may precede the current geography compiler.
    key="repères_de_parcours_par_phase"
    expected={"stats":geo["stats"],"quêtes":{str(q):row for q,row in geo["quêtes"].items()},
              "profils":reports}
    summary={"catalogue":geo["stats"],"profils":{
        mode:r["stats"] | {"relais_à_confirmer":len(r["relais_à_confirmer"])}
        for mode,r in reports.items()}}
    if (set(reports)!={"succes","dofus"} or catalogue.get(key)!=expected
            or receipt.get(key)!=summary):
        raise ValueError("Repères de parcours par phase non reproductibles")


def verify(snapshot):
    if not __debug__:
        raise RuntimeError("Le bilan exige Python sans optimisation (-O) : contrôles actifs")
    started=monotonic()
    s=LOAD(snapshot/"rapport.json")
    hashes=output_hashes(snapshot,s)
    v=run_path(str(ROOT/"verifier-relais-de-classe.py"))
    d,n,geo,plans=v["load"](snapshot)
    cc=run_path(str(ROOT/"compiler-bilan-parcours.py"))
    walking_profiles=archived_walking_profiles(s,d,plans)
    cc["verify_compact_receipt"](s,d)
    action_engine=run_path(str(ROOT/"optimiser-actions-quetes.py"))
    render=(run_path(str(ROOT/"generer-guides-atlas.py"))["route_markdown"]
            if "lecture_actions_natives" in s else None)
    linker=run_path(str(ROOT/"indexer-sorties-cartes.py"))
    routes=ids(d.get("déplacements_client",{}).get("sorties",{}))
    linker["validate_links"](routes,n["mapsinformation"])
    leg=action_engine["cardinal_legs"](n,routes,linker["paths"])
    readings=verify_action_exports(snapshot,s,plans,action_engine["review_cards"],render,v["VIEW"],
                                  native=n,action_engine=action_engine,walking_leg=leg)
    if "lecture_actions_natives" in s:
        for mode,plan in plans.items():
            verify_action_summary(plan,s["profils"][mode]["ordre_actions_individuelles"],action_engine)
    official=run_path(str(ROOT/"compiler-progressions-dofus.py"))
    order=run_path(str(ROOT/"ordonner-conditions.py"))
    extract=run_path(str(ROOT/"extraire-recompenses-parcours.py"))
    ref=d["progressions_dofus_officielles"]
    ref={**ref,"progressions":ids(ref["progressions"])}
    pure=ids(d["index"]["succès_réductibles_à_des_quêtes"])
    emit=official["objective_quests"](n["achievementobjectives"],n["quests"],pure,extract["required"])
    overlap=official["compare"](ref,pure,{m:p["etapes"] for m,p in plans.items()},objective_refs=emit)
    assert overlap=={m:ids(a) for m,a in d["comparaison_aux_progressions_dofus_officielles"].items()}
    journal={k:ids(d["journal_compilé_depuis_le_client"][k]) for k in ("quêtes","objectifs_expliqués")}
    w=d["fenêtres_de_lancement_temporelles"]
    cond=d["conditions_de_lancement_compilées"]
    reference_scope=verify_reference_scope(s,d,plans,n,ids(cond["quêtes"]),cc["reference_scope"])
    gaps=official["explain_gaps"](overlap,n,{**cond,"quêtes":ids(cond["quêtes"])},journal,
                                  {**w,"fenêtres":ids(w["fenêtres"])})
    scope=ids(d["dofus_récompensés_par_le_client"])
    result=cc["reconcile"](ref,overlap,gaps,scope,plans,n,journal,emit)
    classes=sorted({int(token[3:]) for b in v["PARSE"](n["quests"][1960]["startCriterion"])
                    for token in b if re.fullmatch(r"PG=\d+",token)})
    assert len(classes)==20 and 21 in classes
    geo_analyzer=run_path(str(ROOT/"compiler-connaissance-parcours.py"))
    geo_analyze=geo_analyzer["create_analyzer"](n,routes,linker["paths"])
    exits={a:{b["destination"] for b in edges} for a,edges in routes.items()}
    endpoints=run_path(str(ROOT/"extraire-reperes-quetes.py"))["extract_endpoints"]
    early=run_path(str(ROOT/"compiler-lot-depart.py"))
    engine_class=run_path(str(ROOT/"compiler-variantes-classe.py"))
    _,with_bridge=v["G"]["prepare_profiles"](geo,plans,v["PARSE"])
    phase_reports={}
    for mode,plan in plans.items():
        rows=plan["etapes"]
        rank={row["quete"]:i for i,row in enumerate(rows)}
        assert len(rank)==len(rows)
        hard={row["quete"]:set(row["prerequis"])|set(row.get("ordre_avant",())) for row in rows}
        edges=sum(map(len,hard.values()))
        assert edges==s["profils"][mode]["liens_ordres_validés"]
        assert all(p in rank and rank[p]<rank[q] for q,ps in hard.items() for p in ps)
        results=result[mode]
        recorded=None
        if s.get("version_rapport")==2 or "variantes_de_classe_affichées" in s:
            recorded=d["variantes_de_classe_affichées"][mode]
            if not isinstance(recorded,list) or len(recorded)!=s["variantes_de_classe_affichées"][mode]:
                raise ValueError("Compteur de variantes de classe incohérent")
        repaired,variants=replay_class_projection(with_bridge[mode],n,journal,v["PARSE"],
            engine_class,engine_class["pinned_labels"](ROOT),v["VIEW"],recorded=recorded)
        sim=engine_class["structural_rows"](repaired)
        scenarios={}
        for klass in classes:
            sequence=order["chronology"](sim,klass)
            if klass==21:
                points=[(2009,"rendu"),(2566,"prise"),(2566,"rendu"),(1960,"prise")]
                assert [sequence.index(p) for p in points]==sorted(sequence.index(p) for p in points)
            else:
                assert (2566,"prise") not in sequence
            started_quests=set()
            completed_quests=set()
            for q,action in sequence:
                if action=="prise":
                    assert q not in started_quests
                    started_quests.add(q)
                else:
                    assert action=="rendu" and q in started_quests and q not in completed_quests
                    completed_quests.add(q)
            assert started_quests==completed_quests
            scenarios[klass]=len(completed_quests)
        trip=walking_profiles.get(mode)
        wcoverage=cc["walking_coverage"](plan,trip)
        if trip is not None:
            verify_walking_legs(plan,trip,n,exits,endpoints)
        # Separate the coverage of in-quest legs from the old frozen
        # between-card metrics: they have different endpoints and totals.
        interior=geo_analyze(geo,plan)
        phase_reports[mode]=interior
        results.update(liens_d_ordre_vérifiés=edges, scénarios_structurels_de_classe=scenarios,
                       lot_incarnam_astrub_wabbits=early["audit"](plan,n,geo,journal,routes),
                       variantes_affichées_en_mémoire=variants,
                       lecture_actions_natives=readings[mode],
                       entre_fiches=wcoverage, liaisons_entre_phases=interior["stats"],
                       validation_en_jeu=False)
        assert not results["obligations_identifiées_absentes"]  # Known checkpoint, not a universal SLA.
        assert not results["écarts_de_checklist_non_expliqués"]
    verify_phase_geography(s,d,geo,phase_reports)
    pipeline=run_path(str(ROOT/"verifier-passages-atlas-ensembles.py"))["audit"]
    flags={k:True for k in inspect.signature(pipeline).parameters if k.startswith("include_")}
    full=pipeline(snapshot,**flags)
    for mode,checks in full["profils"].items():
        # Recompute the level audit from the final cards and the replayed
        # native room observations. The archived briefings identify the
        # published conditional groups, not a new group selected in replay.
        reports={**checks["preuves"],"briefings_de_combat":s["profils"][mode].get("briefings_de_combat",{})}
        progression=cc["progression_audit"](plans[mode],n,ids(cond["quêtes"]),reports)
        if "bilan_progression_niveaux" in s or "bilan_progression_niveaux" in d:
            if (progression!=d.get("bilan_progression_niveaux",{}).get(mode)
                    or progression["stats"]!=s.get("bilan_progression_niveaux",{}).get(mode)):
                raise ValueError(f"Bilan des niveaux non reproductible : {mode}")
        result[mode]["bilan_progression_niveaux"]=progression
        result[mode]["rejeu_du_moteur"]=dict(
            fiches=checks["fiches"], rappels_en_mémoire=checks["notes"],
            fiches_visées_par_les_rappels=checks["fiches_annotées"],
            marqueurs_de_succès=checks["marqueurs_de_succès"],
            deux_passages_identiques=not checks["cartes_différentes_au_second_passage"],
            contrôles_dans_le_pipeline=sorted(checks["preuves"]))
        assert checks["fiches"]==result[mode]["fiches"]
        assert result[mode]["rejeu_du_moteur"]["deux_passages_identiques"]
    assert full["empreintes_des_sorties_intactes"] and not full["guides_régénérés"]
    assert all(sha256((snapshot/k).read_bytes()).hexdigest()==v for k,v in hashes.items())
    report=dict(client=d["source"]["client"], profils=result, couverture_de_checklist=ref["stats"],
                sorties_intactes=len(hashes), guides_régénérés=0,
                secondes_en_local=round(monotonic()-started,2), certifié_en_jeu=False)
    if reference_scope is not None:
        report["comparaison_périmètre_de_référence"]=reference_scope
    return report

if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("snapshot",type=Path)
    cli.add_argument("rapport",type=Path)
    p=cli.parse_args()
    facts=verify(p.snapshot)
    p.rapport.write_text(json.dumps(facts,ensure_ascii=False,indent=2)+"\n", encoding="utf-8")
    for mode,f in facts["profils"].items():
        print(mode,f["fiches"],"fiches",f["liens_d_ordre_vérifiés"],"liens d'ordre",
              len(f["scénarios_structurels_de_classe"]),"variantes de classe",
              f["quêtes_obligatoires_identifiées_et_présentes"],"prérequis récompenses",
              f["rejeu_du_moteur"]["rappels_en_mémoire"],"rappels",
              f["entre_fiches"], f["liaisons_entre_phases"])
        lot=f["lot_incarnam_astrub_wabbits"]
        print("  lot de départ",lot["transitions"],lot["avant"],lot["après"])
    print("Contrôle local en",facts["secondes_en_local"],"s ; sorties inchangées",facts["sorties_intactes"])

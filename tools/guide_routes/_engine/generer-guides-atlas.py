#!/usr/bin/env python3
"""Extract local Atlas sources and build independent Ultime and Rush previews."""
from argparse import ArgumentParser
from hashlib import sha1, sha256
from functools import lru_cache, partial
import gzip
import re
from pathlib import Path
import runpy
import tempfile

ROOT = Path(__file__).resolve().parent
BASE = runpy.run_path(str(ROOT / "integrer-source-aventure.py"))
LOAD, ENCODE = BASE["load"], BASE["encode"]
MODES = ("succes", "dofus")


def modules():
    return [runpy.run_path(str(ROOT / name)) for name in (
        "optimiser.py", "preparer-apercu.py", "etendre-succes.py",
        "rush-rentable.py", "optimiser-ordre-quetes.py",
    )]


_SOURCE_CAPTION = re.compile(r"(?:^|\s+)Mini-carte\s+L[’']aperçu de la carte sera affiché ici sur le site\.?\s*$")
_COORD = r"\[\s*(-?\d+)\s*,\s*(-?\d+)\s*\]"
_LEADING_COORD = re.compile(_COORD + r"\s*·\s*")
_INLINE_COORD = re.compile(_COORD)


def clean_source_action(text):
    """Keep useful source prose, never duplicate its own location or web caption."""
    text=_SOURCE_CAPTION.sub("",text).rstrip()
    if prefix:=_LEADING_COORD.match(text):
        rest=text[prefix.end():]
        coord=(int(prefix[1]),int(prefix[2]))
        if any((int(a),int(b))==coord for a,b in _INLINE_COORD.findall(rest)):
            return rest
    return text


def initial(opt, guides, quests, hints, rules, mode, start, direct, reference=None):
    reference=reference or {}
    aliases = opt["STRATEGY_ALIASES"]
    candidates = {i:opt["generate"](guides, quests, hints, mode, start, strategy=i, canon=rules,
                                    direct_rewards=direct,reference=reference)
                  for i in dict.fromkeys(aliases)}
    scores = {i:(opt["reference_stats"](p["etapes"],reference)["inversions"],
                 p["couverture"]["changements_zone_proxy"]) for i,p in candidates.items()}
    def score(i):
        return scores[aliases[i]]
    classic=min(range(4),key=score)
    # Strictly prefer the incumbent on a tie; order changes have a review cost.
    selected=min(range(len(aliases)),key=score)
    p=candidates[aliases[selected]]
    footprint=lambda p: {r["quete"] for r in p["etapes"]}
    if footprint(p)!=footprint(candidates[aliases[classic]]):
        raise ValueError("Le choix du moteur ne doit pas changer la sélection de quêtes")
    # Keep historical slot IDs and report shape for replay comparisons.
    p["changements_zone_variantes"]=[score(i)[1] for i in range(len(aliases))]
    p["stratégies_de_sélection"] = dict(anciennes=4, avec_regroupement=4, ancienne_retenue=classic,
                                      retenue=selected, coût_ancien=score(classic)[1], coût_retenu=score(selected)[1],
                                      inversions_de_référence=[score(i)[0] for i in range(len(aliases))],
                                      ordre_de_référence_prioritaire=bool(reference))
    p["nom"] = "Guide Ultime · aperçu" if mode == "succes" else "Rush Dofus · aperçu"
    p["avis_reperes"] = {}
    return p


def order_launches(rows, apply_native_order, display_order, *, speculative=False):
    """Apply the same native edges and editorial sort to previews and final cards."""
    if speculative:
        # The native pass replaces ordre_avant on each affected card.
        rows = [row.copy() for row in rows]
    notes = apply_native_order(rows)
    return display_order(rows), notes


def check(plan, opt, quests, rules, native_quests, criteria):
    rows = plan["etapes"]
    rank = {r["quete"]: i for i, r in enumerate(rows)}
    if not rows or len(rank) != len(rows) or plan["non_certifie"] is not True:
        raise ValueError("Parcours vide, cartes dupliquées ou statut de certification invalide")
    issues, changed, verified = [], [], 0
    for i, r in enumerate(rows):
        q = r["quete"]
        old = rules.get(str(q), {})
        native = native_quests.get(q)
        if opt["event_quest"](q, quests) or (
            (old.get("evenement") or (native and native.get("isEvent"))) and q not in opt["VULBIS_NON_SAISONNIER"]
        ):
            raise ValueError(f"Quête saisonnière non autorisée : {q}")
        req = set(r["prerequis"]) | set(r.get("ordre_avant", ()))
        if any(rank.get(parent, len(rows)) >= i for parent in req):
            raise ValueError(f"Prérequis de génération absent ou inversé : {q}")
        verified += len(req)
        if native is None:
            issues.append(q)
        elif old:
            current = criteria.info(native)
            if any(current[k] != old.get(k) for k in ("pre", "niveau", "conditions")):
                changed.append(q)
    report = dict(liens_ordres_validés=verified, règles_natives_différentes_à_revoir=changed,
                  quêtes_absentes_client=issues)
    return report


def route_markdown(plan):
    """Readable offline itinerary: use the calculated order, not two copies of a block."""
    def clean(value):
        return re.sub(r"([\\`*_{}\[\]<>#])",r"\\\1"," ".join(str(value).splitlines()))

    rows=plan["etapes"]
    blocks=plan.get("blocs_actions_ordonnes",())
    by_start={}
    end=0
    for block in blocks:
        a,b=block["premiere_fiche"],block["derniere_fiche"]
        if (type(a) is not int or type(b) is not int or not end<a<b<=len(rows)
                or [r["quete"] for r in rows[a-1:b]]!=block["quêtes"]
                or not block["actions"].get("gain_retenu") or not block.get("lecture")
                or any(r.get("succes_donjons") for r in rows[a-1:b])):
            raise ValueError("Bloc optimisé incompatible avec le parcours final")
        by_start[a]=block
        end=b
    title=plan.get("nom") or plan["profil"]
    out=[f"# {clean(title)} — parcours local","",
         "Aperçu de développement, non certifié en jeu. Les blocs optimisés remplacent les fiches indiquées, "
         "sans changer les objectifs à valider. Si une condition du bloc ne convient pas, suis les fiches originales "
         "dans l’aperçu correspondant.",""]
    i=1
    while i<=len(rows):
        card=rows[i-1]
        block=by_start.get(i)
        end=block["derniere_fiche"] if block else i
        context=[]
        if (zone:=card.get("zone")) and all(r.get("zone")==zone for r in rows[i-1:end]):
            context.append(f"Zone de référence : {clean(zone)}.")
        if block:
            context.append(f"Niveau minimum du scénario : {block['niveau_minimum_du_scénario']}.")
            if block["abonnement_requis"]:
                context.append("Abonnement requis.")
            out.extend([f"## Fiches {i}–{end} — parcours mutualisé",""," ".join(context),""])
            if visits:=block["actions"].get("visites"):
                out.extend([f"{visits['avant']['total']} → {visits['retenues']['total']} visites de cartes d’action ; "
                            f"{visits['revisites_évitées']} revisites évitées (raccord inclus).",""])
            if block["actions"].get("recherche")=="faisceau_borné":
                out.extend([f"Recherche locale bornée sur {len(block['quêtes'])} quêtes.",""])
            # Compatibility with older generated blocks without typed pickup prerequisites.
            details=block["actions"].get("actions_detail",{})
            for j,card in enumerate(rows[i-1:end],i):
                if ("préalables_affichables" not in details.get(f"{card['quete']}:prise",{})
                        and card.get("prealables_affichables")):
                    out.append(f"**Avant la prise de {clean(card['nom'])} (fiche {j}) :**")
                    out.extend(f"- {clean(line)}" for line in card["prealables_affichables"])
                    out.append("")
            for stage in block["lecture"]:
                out.extend([f"### {clean(stage['manual_title'])}",""])
                for row in stage["manual_sections"]["now"]:
                    prefix="- [ ] " if row.get("kind","action")=="action" else "- "
                    out.append(prefix+clean(row["text"]))
                out.append("")
            i=end+1
            continue
        out.extend([f"## Fiche {i} — {clean(card['nom'])}",""])
        required=card.get("niveau_requis")
        indicative=card.get("niveau_indicatif")
        if type(required) is int and required>0:
            context.append(f"Niveau requis : {required}.")
        if type(indicative) is int and indicative>0 and indicative!=required:
            context.append(f"Niveau indicatif : {indicative}.")
        if context:
            out.extend([" ".join(context),""])
        # Only exact repetitions of the generated heading may disappear from
        # this reading; source level ranges and different conditions remain.
        duplicate_notes={f"Zone : {zone}"} if zone else set()
        if type(indicative) is int and indicative>0:
            note=f"Niveau indicatif : {indicative}"
            duplicate_notes.add(note)
            if zone:
                duplicate_notes.add(f"Zone : {zone} · {note}")
        pres=[line for line in (card.get("prealables_affichables") or ())
              if not (type(required) is int and required>0 and line==f"Niveau requis : {required}")]
        if pres:
            out.append("**Prérequis**")
            out.extend(f"- {clean(line)}" for line in pres)
            out.append("")
        markers={}
        for marker in card.get("succes_donjons",()):
            at=marker["avant"]
            if type(at) is not int or not 0<=at<len(card["actions_locales"]):
                raise ValueError("Ancre de succès hors fiche")
            markers.setdefault(at,[]).append(marker)
        for at,line in enumerate(card["actions_locales"]):
            for marker in markers.get(at,()):
                out.append(f"- Succès de donjon — {clean(marker['nom'])} : {clean(marker['note'])}")
            if at not in markers and line in duplicate_notes:
                continue
            # These explicit generator annotations are information, not new
            # mandatory objectives. Keep all other instructions as authored.
            note=line.startswith(("Zone : ","Niveau indicatif : ","Départ déclaré : ",
                                  "Succès sur le trajet : ","Récompense Rush : ",
                                  "Bonus Rush, sans détour : ","Objectifs issus du journal du jeu, "))
            out.append(("- " if note else "- [ ] ")+clean(line))
        out.append("")
        i+=1
    return "\n".join(out)+"\n"


def publish(dest, plans, receipt, *, knowledge=None):
    # All catalogue extraction, planning and bounds checks finish before publication.
    if "version_rapport" in receipt:
        runpy.run_path(str(ROOT/"compiler-bilan-parcours.py"))["verify_compact_receipt"](receipt,knowledge)
    if set(plans)!=set(MODES) or any(
            plan.get("profil")!=mode or plan.get("non_certifie") is not True
            for mode,plan in plans.items()):
        raise ValueError("Deux profils distincts et non certifiés sont nécessaires")
    replay=runpy.run_path(str(ROOT/"verifier-bilan-parcours.py"))["replay_action_readings"]
    review=(runpy.run_path(str(ROOT/"optimiser-actions-quetes.py"))["review_cards"]
            if any(plan.get("blocs_actions_ordonnes") for plan in plans.values()) else None)
    readings={}
    files = {}
    for mode, plan in plans.items():
        readings[mode]=replay(plan,review,strict=True)
        files[f"editorial/{mode}.json"] = ENCODE(plan)
        raw = BASE["reader_view"](plan)
        if len(raw) > BASE["LIMIT"]:
            raise ValueError(f"Le lecteur Atlas ne peut pas ouvrir l’aperçu {mode}")
        files[f"apercu/{mode}.json"] = raw
        files[f"parcours/{mode}.md"] = route_markdown(plan).encode("utf-8")
    if knowledge is not None:
        files["catalogue-jeu.json.gz"] = gzip.compress(ENCODE(knowledge), compresslevel=6, mtime=0)
    receipt["lecture_actions_natives"]=readings
    receipt["sorties_sha256"] = {name: sha256(content).hexdigest() for name, content in files.items()}
    files["rapport.json"] = ENCODE(receipt)
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".atlas-generation-", dir=dest.parent) as tmp:
        stage = Path(tmp) / "generation"
        for name, content in files.items():
            f = stage / name
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_bytes(content)
        if dest.exists():
            raise ValueError("Sortie déjà présente, rien n’a été écrasé")
        stage.rename(dest)


def build(atlas, stable, level=1, *, comparer=None):
    if type(level) is not int or not 1 <= level <= 200:
        raise ValueError("Niveau initial attendu entre 1 et 200")
    opt, preview, extend, rush, order = modules()
    audit = preview["_audit"]
    rules = {str(q): row for q, row in audit.extract_rules(atlas).items()}
    guides, quests, hints = opt["route_inputs"](atlas, None)
    reference_path=atlas/"data/encyclopedia/guides/guide_complet.json"
    reference_guide=opt["load"](reference_path) if reference_path.is_file() else {}
    reference_order=opt["reference_order"](reference_guide,quests)
    if not guides or not hints:
        raise ValueError("Sources locales de l’extracteur absentes")
    index_game = runpy.run_path(str(ROOT / "indexer-connaissance-atlas.py"))
    d, hashes = BASE["tables"](stable, index_game["KINDS"])
    if sha1((stable / "fr.bin").read_bytes()).hexdigest() != "341cd2328d5e86a42bcfc8571b6d80117234acee":
        raise ValueError("Localisation du client hors verrou")
    fr = LOAD(stable / "fr-unity.json")

    native = lambda name: audit.canonical(atlas, name + ".json")
    achievements, objectives, categories = (native(n) for n in (
        "achievements", "achievement_objectives", "achievement_categories"))
    maps, local_quests, rewards = (native(n) for n in ("maps_information", "quests", "achievement_rewards"))
    french = audit.canonical_payload(atlas, "languages/fr.json")["entries"]
    display = lambda row: preview["localized_name"](row, french, "")
    achievement_names = {a: display(r) for a, r in achievements.items()}
    targets = extend["exact_targets"](achievements, objectives, categories, display)
    discover = runpy.run_path(str(ROOT / "extraire-recompenses-parcours.py"))
    knowledge = index_game["make_index"](d, fr, hashes, discover["required"], discover["array"])
    condition_engine=runpy.run_path(str(ROOT / "compiler-prerequis-global.py"))
    calendar=runpy.run_path(str(ROOT / "compiler-calendrier-almanax.py"))["collect"](
        knowledge["tables"],local_quests,discover["required"])
    reference_engine=runpy.run_path(str(ROOT / "compiler-referentiels-natifs.py"))
    references=reference_engine["load"](stable/"stable.manifest")
    reference_engine["calendar_slots"](calendar,knowledge["tables"],references["almanaxcalendars"])
    knowledge["repères_almanax_du_client"]=calendar
    knowledge["référentiels_du_client"]=references
    alignment=runpy.run_path(str(ROOT / "compiler-alignements-atlas.py"))
    known_alignments=alignment["collect"](
        knowledge["tables"],local_quests,native("quest_categories"),french,discover["required"])
    knowledge["alignements_recoupés"]=known_alignments
    extra_engine=runpy.run_path(str(ROOT / "compiler-conditions-croisees.py"))
    craft_dir=ROOT/"preuves-ordre-fabrications"/"extraits-client"
    jobs,jobs_stamp=extra_engine["snapshot_jobs"](
        stable/"stable.manifest",craft_dir/"jobs.bundle",craft_dir/"dofus3-files.json")
    extra_conditions=extra_engine["compile_facts"](
        knowledge["tables"],dict(jobs=native("jobs"),items=native("items"),
                                  achievement_objectives=objectives),
        french,jobs,fr,discover["required"],condition_engine["normalized_choices"])
    extra_conditions["sha1_bundle_métiers"]=jobs_stamp
    extra_conditions["titres_d_ordre"]=reference_engine["order_titles"](extra_conditions,references,fr)
    knowledge["conditions_natives_recoupées_par_libellé"]=extra_conditions
    compiled_conditions=condition_engine["compile_conditions"](
        knowledge,discover["required"],calendar=calendar["conditions_par_quête"],
        decode_alignment=lambda token: alignment["decode"](token,known_alignments)
            or extra_engine["decode"](token,knowledge["tables"],extra_conditions))
    knowledge["conditions_de_lancement_compilées"]=compiled_conditions
    sources = dict(quests=local_quests, achievements=achievements, achievement_objectives=objectives,
                   achievement_rewards=rewards, quest_steps=native("quest_steps"),
                   quest_step_rewards=native("quest_step_rewards"), items=native("items"),
                   quest_objectives=native("quest_objectives"))
    detected = discover["discover"](guides, sources, d, excluded=lambda q: opt["event_quest"](q, quests))
    endpoints = order["EXT"]
    catalogue = runpy.run_path(str(ROOT / "extraire-catalogue-parcours.py"))
    native_actions = runpy.run_path(str(ROOT / "optimiser-actions-quetes.py"))
    combat_engine=runpy.run_path(str(ROOT / "compiler-combats-conditionnels.py"))
    explain_with_combat=combat_engine["conditional_fallback"](
        native_actions["objective_text"],sources["quest_objectives"],french,native("alterations"))
    compiled=runpy.run_path(str(ROOT / "compiler-journal-global.py"))["compile_all"](d,fr,explain_with_combat)
    combat_proof=combat_engine["report"](compiled,d)
    knowledge["journal_compilé_depuis_le_client"]=compiled
    knowledge["combats_conditionnels_recoupés"]=combat_proof
    objective_label=condition_engine["phase_labels"](knowledge["tables"],sources,compiled,discover["array"])
    window_engine=runpy.run_path(str(ROOT / "compiler-fenetres-lancement.py"))
    launch_windows=window_engine["collect"](d,sources,compiled,compiled_conditions,discover["array"])
    knowledge["fenêtres_de_lancement_temporelles"]=launch_windows
    launch_gate=runpy.run_path(str(ROOT / "verifier-lancement-personnage.py"))
    no_character=launch_gate["audit_state_empty"](compiled_conditions,launch_windows)
    knowledge["éligibilité_sans_état_personnage"]=no_character
    official=runpy.run_path(str(ROOT / "compiler-progressions-dofus.py"))
    official_ref=reference_engine["load"](
        stable/"stable.manifest",targets={"dofusprogressions"},folder=ROOT/"connaissance-acces-serveur-3.8.2.5")
    official_paths=official["compile_reference"](knowledge["tables"],official_ref["dofusprogressions"],fr)
    knowledge["progressions_dofus_officielles"]=official_paths
    source_windows=runpy.run_path(str(ROOT / "recouper-reperes-fenetres.py"))["corroborate"](
        launch_windows,d,local_quests,quests,discover["array"],fr)
    knowledge["repères_de_prise_corroborés"]=source_windows
    verified_returns=order["return_anchors"](d,sources,compiled["objectifs_expliqués"],discover["array"])

    def explain(_native,_locale,obj,*,extended):
        found=compiled["objectifs_expliqués"].get(obj.get("id"))
        if not found or found["type"]!=obj.get("typeId"):
            raise ValueError("Objectif non résolu dans l’index général")
        return found["genre"],found["titre"],found["entités"]
    journal, events = catalogue["index_catalogue"](
        d,fr,native_actions["objective_info"],endpoints["extract_endpoints"],lambda q: opt["event_quest"](q, quests),
        baseline=sources,array=discover["array"],permanent_override=opt["VULBIS_NON_SAISONNIER"],
        explain=explain)
    direct, mapping_gaps = discover["direct_routes"](
        detected,d,fr,endpoints["extract_action_chain"],endpoints["extract_endpoints"])
    phase_engine = runpy.run_path(str(ROOT / "extraire-phases-parcours.py"))
    phases = phase_engine["detect"](
        sources, d, discover["required"], discover["array"], lambda q: opt["event_quest"](q, quests))
    families = runpy.run_path(str(ROOT / "extraire-familles-quetes.py"))
    cav, dot, dot_native, family_proof = families["extract"](
        atlas, d, audit, achievements, objectives, preview["array_rows"],
        detected, discover["linked_dungeon_rewards"], sources, french, phases, phase_engine["opening_note"], fr)
    plans = {mode: initial(opt, guides, quests, hints, rules, mode, level, direct,reference_order) for mode in MODES}
    adventure = plans["succes"]
    additions, coverage = extend["expansion"](adventure["etapes"], quests, rules, targets, {})
    adventure["etapes"] = extend["insert_route"](adventure["etapes"], additions)
    adventure["couverture"].update(coverage, ajouts_permanents=len(additions))

    # The second pass is an additive proof from the same-version success index.
    # It never adds a detour to Rush, an event or a card without an evidenced
    # start and complete structured journal. Unknown conditions stay out.
    titles = {}
    additional_rules = {}
    for q,j in journal.items():
        native_quest=d["quests"][q]
        title=fr.get(str(native_quest["nameId"]))
        if not title or not catalogue["localized_journal"](j):
            continue
        criterion=native_quest.get("startCriterion") or ""
        if q in local_quests:
            if criterion != (local_quests[q].get("startCriterion") or ""):
                continue
        elif j["journal_client_seul"]:
            map_id,npc_id=j["prise"]
            where = d["mapsinformation"][map_id]
            x,y=where.get("posX"),where.get("posY")
            if not all(type(v) is int and abs(v)<=1000 for v in (x,y)):
                continue
            zone = d["subareas"].get(where.get("subAreaId"),{})
            name = fr.get(str(zone.get("nameId")))
            if not name:
                continue
            rule=audit.info(native_quest)
            if set(rule["conditions"])-{"PZ=1"}:
                continue
            rule["depart_canon"]=dict(map_id=map_id,npc_id=npc_id,position=f"[{x}, {y}]",
                                       zone=name,monde=where.get("worldMap"))
            additional_rules[str(q)]=rule
        else:
            continue
        titles[q]=title
    native_targets = {
        a:q for a,q in knowledge["index"]["succès_réductibles_à_des_quêtes"].items()
        if all(i in journal for i in q)
    }
    # For this addition only, an absent card must have the verified journal.
    # Do not let an old, uncorroborated article qualify it indirectly.
    filtered = {qid:doc for qid,doc in quests.items() if qid.isdigit() and int(qid) in titles}
    prior_ultimate_ids={r["quete"] for r in adventure["etapes"]}
    diagnostics={}
    def journal_blocker(q):
        entry=journal.get(q,{})
        if not entry.get("prise"):
            return "prise non rattachée à une carte et à un PNJ uniques"
        if entry.get("journal_client_seul"):
            return "journal du client sans détail suffisant"
        if not entry.get("journal_recoupé"):
            return "journal non recoupé entre versions"
        if q not in local_quests or (d["quests"][q].get("startCriterion") or "")!=(local_quests[q].get("startCriterion") or ""):
            return "condition de lancement différente entre versions"
        return "objectif du journal non interprété"
    journal_only, journal_result = extend["expansion"](
        adventure["etapes"],filtered,{**rules,**additional_rules},native_targets,{},journal_titles=titles,
        diagnostics=diagnostics,explain_gap=journal_blocker,
        native_prerequisites={q:v["prérequis_vérifiés_supplémentaires"]
                              for q,v in compiled_conditions["quêtes"].items()})
    current_only_ids = {q for q in journal_only if str(q) in additional_rules}
    grouped_native=[]
    if journal_only:
        adventure["etapes"],grouped_native=extend["insert_journal_chains"](
            adventure["etapes"],journal_only,native_targets,current_only_ids,maps=d["mapsinformation"])
    adventure["couverture"]["ajouts_par_journal_recoupé"] = len(journal_only)

    # Rush may extend only for a proven, permanent item reward, not merely
    # because a quest occurs on an official checklist.
    reward_engine=runpy.run_path(str(ROOT / "compiler-recompenses-dofus.py"))
    reward_reference=reward_engine["read_chains"](
        official_paths,knowledge["tables"],compiled_conditions,compiled,native_targets,
        condition_engine["normalized_choices"],excluded=lambda q: q in events)
    reward_scope=reward_reference["récompenses"]
    knowledge["dofus_récompensés_par_le_client"]=reward_scope
    def native_launch_order(rows):
        return condition_engine["preserve_common_launch_order"](
            rows, compiled_conditions["quêtes"], local_quests)

    arrange_launches = partial(order_launches, apply_native_order=native_launch_order,
                               display_order=preview["_conditions"]["display_order"])
    rush_plan=plans["dofus"]
    rush_plan["etapes"],rush_journal,reward_merge=reward_engine["anchor_chains"](
        rush_plan["etapes"],reward_reference["chaînes"],d["mapsinformation"],level=level,
        eligible=lambda q: bool(catalogue["localized_journal"](journal.get(q))),
        display_order=lambda rows: arrange_launches(rows, speculative=True)[0])
    rush_plan["blocs_de_récompense"]=reward_merge["insérées"]
    for block in reward_merge["insérées"]:
        pid=block["progression"]
        goal=reward_scope[pid]
        if not any(r.get("objet")==goal["objet"] for r in rush_plan["objectifs_guides"].values()):
            rush_plan["objectifs_guides"][f"récompense_client_{goal['objet']}"]=dict(
                titre=block["dofus"],objet=goal["objet"],succes_associes=[goal["succès"]],
                statut_source="journal_client",quetes=block["ordre"],bloquees_sans_evenement=[])

    active_engine=runpy.run_path(str(ROOT / "compiler-blocs-actifs.py"))
    passage_evidence=LOAD(ROOT/"preuves-passage-atlas.json")
    active_candidates=active_engine["identify"](
        knowledge["tables"],phases,compiled,knowledge["index"]["succès_réductibles_à_des_quêtes"],
        official_paths,passage_evidence["rendus_après_branches"])
    access_engine=runpy.run_path(str(ROOT / "compiler-reperes-de-passage.py"))
    access_items=access_engine["evidence_items"](
        knowledge["tables"],compiled,compiled_conditions,passage_evidence)
    access_items["succès_en_cours"]=access_engine["midquest_successes"](
        knowledge["tables"],compiled,knowledge["index"]["succès_réductibles_à_des_quêtes"],
        official_paths,passage_evidence["succès_en_cours"])
    knowledge["déclenchements_et_objets_de_passage"]=access_items
    mechanism_engine=runpy.run_path(str(ROOT / "compiler-mecanismes-atlas.py"))
    mechanisms=mechanism_engine["compile"](
        knowledge["tables"],compiled,LOAD(ROOT/"preuves-mecanismes-atlas.json"))
    knowledge["mécanismes_de_passage_recoupés"]=mechanisms
    party_engine=runpy.run_path(str(ROOT / "compiler-preparatifs-passages.py"))
    party_index=party_engine["compile"](
        knowledge["tables"],compiled,quests,excluded=lambda q:q in events,
        guide_folder=atlas/"data/encyclopedia/guides")
    knowledge["préparatifs_découverts"]=party_index
    exit_engine=runpy.run_path(str(ROOT / "compiler-actions-avant-sortie.py"))
    exit_index=exit_engine["compile"](
        knowledge["tables"],compiled,quests,excluded=lambda q:q in events)
    knowledge["actions_avant_sortie"]=exit_index
    combat_times=runpy.run_path(str(ROOT / "compiler-conditions-combat-atlas.py"))
    combat_time_index=combat_times["compile"](
        knowledge["tables"],compiled,quests,{"monsters":native("monsters")},discover["array"],
        excluded=lambda q:q in events)
    knowledge["conditions_avant_et_pendant_combat"]=combat_time_index
    npc_engine=runpy.run_path(str(ROOT / "compiler-passages-pnj.py"))
    npc_index=npc_engine["witness"](
        knowledge["tables"],compiled,sources,discover["array"],condition_engine["normalized_choices"],
        excluded=lambda q:q in events)
    knowledge["passages_pnj_recoupés"]={
        "cartes_et_pnj_avec_dialogues":len(npc_index["passages"]),
        "cartes_et_pnj_avec_rendus":len(npc_index["rendus"]),
        "limites":dict(npc_index["limites"])}
    pause_engine=runpy.run_path(str(ROOT / "compiler-pauses-du-journal.py"))
    pause_candidates=list(pause_engine["compile"](
        knowledge["tables"],compiled,compiled_conditions,local_quests,
        passage_evidence["pauses_de_journal"],active_engine))
    insert_phase_line=runpy.run_path(str(ROOT / "sequencer-parents-sylvestre.py"))["insert_action"]
    gate_engine=runpy.run_path(str(ROOT / "compiler-lots-de-succes.py"))
    gate_candidates=gate_engine["compile_lots"](
        knowledge["tables"],compiled,compiled_conditions,access_items,condition_engine["normalized_choices"],
        active_engine,excluded=lambda q:q in events,texts=gate_engine["journal_text"])
    active_journal={}
    active_reports={}
    for mode,p in plans.items():
        p["etapes"],new,active_reports[mode]=active_engine["apply"](
            p,active_candidates,eligible=lambda q:bool(catalogue["localized_journal"](journal.get(q))))
        p["blocs_de_quêtes_actives"]=active_reports[mode]["blocs"]
        active_journal[mode]={row["quete"]:row for row in p["etapes"] if row["quete"] in new}

    # Fetch native journal details for both outputs, including additions.
    missing = {r["quete"] for plan in plans.values() for r in plan["etapes"] if not any(
        preview["readable"](o.get("text")) for block in quests.get(str(r["quete"]), {}).get("solution_steps", [])
        for o in block.get("objectives", [])
    )}
    # The legacy QuestCatalog rejects missing IDs instead of returning None.
    # Brand-new cards already have a complete journal from the PC bundle.
    missing &= local_quests.keys()
    cache = atlas / "data/cache/dofus_maps/raw/doduda_cli"
    fallback = preview["QuestCatalog"]._load_source(cache, quest_ids=missing,
                                                    include_enrichment=False).by_id if missing else {}
    souls = preview["soul_names"](atlas, fallback.get(439))
    scans = {}
    source_dir = atlas / "data/encyclopedia/guides"
    receipt = dict(statut="reconstruction locale à vérifier, pas un remplacement des guides",
                   client_cartes=hashes, règles_extraites_sha256=sha256(ENCODE(rules)).hexdigest(),
                   sources=dict(guides_individuels=len(guides), paires_guide_quête_avec_extraction=len(hints),
                                guides_avec_actions_typees=len({r[0] for rows in hints.values() for r in rows}),
                                fiches_actions_extraites=len({(a, b) for rows in hints.values() for a, b, _ in rows}),
                                catalogue_sha256=sha256((source_dir / "catalog.json").read_bytes()).hexdigest()),
                   familles_recoupées=family_proof, voies_récompenses_détectées=detected,
                   parcours_directs_détectés=direct, parcours_directs_non_générés=mapping_gaps,
                   phases_natives=phases, blocs_de_quêtes_actives=active_reports,
                   profils=scans)
    quest_view = {**quests}
    for q,card in ({q:journal_only[q] for q in current_only_ids}|rush_journal
                   |active_journal["succes"]|active_journal["dofus"]).items():
        old=quest_view.get(str(q),{})
        npc=fr.get(str(d["npcs"][card["depart_canon"]["npc_id"]]["nameId"]))
        source_meta={**old.get("source_meta",{}),"startNpc":npc,"startCoords":card["depart_canon"]["position"]}
        quest_view[str(q)]=dict(old,name=card["nom"],source_meta=source_meta)

    for mode in MODES:
        p = plans[mode]
        p["etapes"], native_choice_order = arrange_launches(p["etapes"])
        ids = {r["quete"] for r in p["etapes"]}
        rank = {r["quete"]: i for i, r in enumerate(p["etapes"], 1)}
        bonus = {}
        if mode == "succes":
            markers = preview["scoped_waypoints"](p["etapes"], achievements, objectives, categories, french)
            for aid,needs in native_targets.items():
                if aid not in achievements and set(needs)<=ids and current_only_ids.intersection(needs):
                    last=max(needs,key=rank.__getitem__)
                    title=knowledge["tables"]["achievements"][aid].get("nom")
                    if title:
                        markers.setdefault(last,[]).append(title)
        else:
            markers = {}
            bonus = rush["rewarded_targets"](ids, p["etapes"], targets, achievements, rewards)
        native_journal_additions=(journal_only if mode=="succes" else rush_journal)|active_journal[mode]
        for block in p.get("blocs_de_quêtes_actives",()):
            title=knowledge["tables"]["achievements"][block["succès"]]["nom"]
            at=markers.setdefault(block["parent"],[])
            if title not in at:
                at.append(title)
        for block in p.get("blocs_de_récompense",()):
            aid=reward_scope[block["progression"]]["succès"]
            markers.setdefault(block["ordre"][-1],[]).append(knowledge["tables"]["achievements"][aid]["nom"])
        prepared = preview["enrich"](p, quest_view, fallback, markers, maps, souls,
                                     local_quests, achievement_names)
        native_rendered = catalogue["render_native_mapped"](p,journal)
        slots = {r["quete"]: r for r in p["etapes"]}
        choice_notes={}
        for q, card in slots.items():
            facts=compiled_conditions["quêtes"].get(q,{})
            if facts.get("critère_natif")!=(local_quests.get(q,{}).get("startCriterion") or ""):
                continue
            if lines:=condition_engine["render_choice_notes"](card,facts,knowledge["tables"],objective_label):
                choice_notes[q]=lines
                card["actions_locales"][0:0]=lines
        for q in native_journal_additions:
            card=slots[q]
            lines=card["actions_locales"]
            for i,line in enumerate(lines):
                if line==catalogue["FALLBACK"] or line.startswith("Action détaillée absente du catalogue"):
                    lines = [*lines[:i],*catalogue["localized_journal"](journal[q])]
                    break
            card["actions_locales"]=[clean for line in lines if (clean:=clean_source_action(line))]
            if "PZ=1" in card.get("conditions_a_verifier",()):
                if set(card["conditions_a_verifier"])=={"PZ=1"}:
                    card["prealables_affichables"]=[line for line in card["prealables_affichables"]
                        if not line.startswith("Vérifier la condition de lancement dans Quêtes :")]
                card["prealables_affichables"].insert(0,"Abonnement requis pour lancer cette quête.")

        if mode=="succes":
            for q in journal_only:
                card=slots[q]
                proved=card.get("conditions_client_déduites",{})
                if not proved:
                    continue
                pre=card["prealables_affichables"]
                if set(card["conditions_a_verifier"])<=({"PZ=1"}|proved.keys()):
                    pre[:]=[v for v in pre if not v.startswith("Vérifier la condition de lancement dans Quêtes :")]
                once={p for f in proved.values() if f["kind"]=="une_fin" for p in f["quests"]}
                for parent in sorted(once):
                    name=knowledge["tables"]["quests"][parent].get("nom")
                    if not name:
                        continue
                    # Replace only the redundant generic note, not source prose.
                    pre[:]=[v for v in pre if v not in (f"Quête terminée : {name}",f"Quête terminée : Quête {parent}")]
                    pre.append(f"Avoir terminé au moins une fois « {name} ».")
                for f in proved.values():
                    if f["kind"]=="succès":
                        name=knowledge["tables"]["achievements"][f["success"]].get("nom")
                        if name:
                            pre.append(f"Valider le succès « {name} » avant de prendre cette quête.")

        for q, listed in bonus.items():
            for aid, xp, kamas in listed:
                suffix = "XP + kamas" if xp and kamas else "XP" if xp else "kamas"
                if title := achievement_names[aid]:
                    slots[q]["actions_locales"].append(f"Récompense Rush : {title} ({suffix}), sans nouvelle étape.")
        scope = {}
        if report := families["apply_cavaliers"](p, cav, preview, opt, rules, quests, maps, local_quests, achievement_names):
            scope["cavaliers"] = report
        if report := families["apply_dotruche"](p, dot, dot_native, rules):
            scope["dotruche"] = report
        active_engine["render"](p,knowledge["tables"])
        access_notes=access_engine["bind_access"](
            p,knowledge["tables"],compiled,compiled_conditions,official_paths,access_items)
        p["etapes"],pause_report=pause_engine["apply"](p,pause_candidates,insert_phase_line)
        p["pauses_de_journal"]=pause_report["blocs"]
        hosts={q:b["parent"] for b in pause_report["blocs"] for q in b["branches"]}
        p["etapes"],gate_report=gate_engine["apply"](p,gate_candidates,access_notes,phase_hosts=hosts)
        p["lots_avant_une_porte"]=gate_report["lots"]
        gate_engine["render"](p,knowledge["tables"])
        for book in gate_report["lots"]:
            # The Ivoire lot remains part of the Dofus objective, not a side bonus.
            for objective in p["objectifs_guides"].values():
                if book["porte"] in objective["quetes"]:
                    objective["quetes"]=sorted(set(objective["quetes"])|set(book["ordre"]))
        p["etapes"],mechanism_report=mechanism_engine["project"](p,knowledge["tables"],mechanisms)
        p["etapes"],party_report=party_engine["project"](
            p,party_index,already=[*mechanism_report["groupes"],
                                 *(x["veut_réutiliser"] for x in mechanism_report["réutilisations"])])
        cartographic_handoffs = discover["mark_handoffs"](p,direct,d)
        p["etapes"],npc_passages=npc_engine["analyze"](
            p,knowledge["tables"],npc_index,render=True)
        for row in p["etapes"]:
            if not row.get("actions_locales"):
                row["actions_locales"] = ["Actions non vérifiées ici : relis le journal du jeu."]
        ids = set(order["reindex"](p))
        p["couverture"]["quetes_planifiees"] = len(ids)
        p["couverture"]["zones_renseignees"] = sum(bool(r["zone"]) for r in p["etapes"])
        p["couverture"]["récompenses_au_passage"] = sum(map(len, bonus.values()))
        p["couverture"]["succès_par_objectifs_vérifiés"] = sum(map(len, markers.values()))
        p, geometry = order["route_plan"](p, d, fr, 7, verified_returns=verified_returns)
        reward_engine["check_groups"](p)
        active_engine["check"](p,preview["_conditions"]["chronology"])
        pause_engine["check"](p)
        gate_engine["check"](p)
        checks = check(p, opt, quests, rules, d["quests"], audit)
        families["check_positions"](p,cav,dot,scope)
        only_journal = {r["quete"] for r in p["etapes"] if any(t.startswith(
            "Objectifs issus du journal du jeu, sans itinéraire éditorial vérifié.") for t in r["actions_locales"])}
        scans[mode] = dict(titre=p["nom"],fiches=len(ids),fiches_journal_seul=sorted(only_journal),
                           éléments_à_confirmer=dict(prepared),réordonnancement=geometry,
                           alternatives_expliquées=choice_notes, ordre_hôtes_alternatives=native_choice_order,
                           comparaison_des_stratégies=p["stratégies_de_sélection"],
                           fiches_extraites_du_journal_cartographié=native_rendered,
                           familles_intégrées=scope, accès_et_objets_sur_trajet=access_notes,
                           pauses_de_journal=pause_report, lots_avant_une_porte=gate_report,
                           mécaniques_et_passages=mechanism_report,
                           préparatifs_découverts=party_report,
                           prises_et_rendus_au_passage=npc_passages,
                           enchaînements_auto_même_pnj=cartographic_handoffs, succès_recoupés=sum(map(len,markers.values())),
                           récompenses_rush_sans_étape=sum(map(len,bonus.values())),**checks)
        if comparer:
            previous_rows = LOAD(comparer / f"{mode}.json")["etapes"]
            previous = {r["quete"] for r in previous_rows}
            scans[mode]["comparaison_au_guide_de_travail"] = dict(
                fiches_existantes=len(previous), absentes_du_rejeu=sorted(previous-ids),
                nouvelles_dans_le_rejeu=sorted(ids-previous), comparaison_seulement=True,
            )
        plans[mode] = p
    if len(plans["succes"]["etapes"]) <= len(plans["dofus"]["etapes"]):
        raise ValueError("Ultime et Rush doivent être deux sélections distinctes")
    intended = {mode:{q for goal in plan["objectifs_guides"].values() for q in goal["quetes"]}
                for mode,plan in plans.items()}
    # Ultime also considers quest-based permanent successes that aren't Dofus
    # targets. Rush's excluded permanent quests are not treated as missing.
    permanent = set(journal)
    intended["succes"].update(q for qs in targets.values() if qs <= permanent for q in qs)
    # Keep comparable success coverage and describe any new targets separately.
    new_ultimate_ids=prior_ultimate_ids|journal_only.keys()
    newly_covered=[a for a,qs in native_targets.items()
                   if set(qs)<=new_ultimate_ids and not set(qs)<=prior_ultimate_ids]
    receipt["sélection_depuis_le_catalogue_client"] = dict(
        ajouts_ultime=sorted(journal_only),nouveaux_succès_couverts=newly_covered,
        cas_non_prouvés=dict(journal_result), raisons_par_succès=diagnostics,
        chaînes_placées_sur_une_visite=grouped_native,
        règles_de_la_version_actuelle_sans_ancien_équivalent=sorted(
            q for q in journal_only if str(q) in additional_rules),
        succès_réductibles_permanents=len(native_targets),rush_non_élargi=not rush_journal,
        chaînes_de_dofus_dans_rush=reward_merge)
    receipt["couverture_catalogue_permanent"] = catalogue["coverage"](journal,events,plans,intended)
    receipt["connaissance_jeu"] = index_game["report_use"](knowledge,plans,achievements)
    receipt["journal_compilé_depuis_le_client"] = compiled["stats"]
    receipt["combats_conditionnels_recoupés"]={k:(len(v) if isinstance(v,dict) else v) for k,v in combat_proof.items()}
    receipt["conditions_de_lancement_compilées"] = compiled_conditions["stats"]
    receipt["repères_almanax_du_client"]=calendar["stats"]
    receipt["alignements_recoupés"]={p["alignement"]:len(p["progression"]) for p in known_alignments.values()}
    receipt["conditions_natives_recoupées_par_libellé"]={
        k:len(v) if isinstance(v,(dict,list)) else v for k,v in extra_conditions.items()}
    receipt["fenêtres_de_lancement_temporelles"]=launch_windows["stats"]
    receipt["éligibilité_sans_état_personnage"]=no_character
    receipt["repères_de_prise_corroborés"]=source_windows["stats"]
    paths = runpy.run_path(str(ROOT / "indexer-sorties-cartes.py"))
    def departure_and_return(native,q):
        take,finish=endpoints["extract_endpoints"](native,q)
        return take,finish or verified_returns.get(q)
    transit = paths["import_index"](ROOT / "connaissance-cartes-3.8.2.5",d,hashes)
    if transit:
        adjust = runpy.run_path(str(ROOT / "optimiser-segments-cartes.py"))["optimize"]
        for mode,plan in plans.items():
            plan,changed = adjust(plan,d,fr,transit["sorties"],order,paths["paths"],
                                  verified_returns=verified_returns)
            reward_engine["check_groups"](plan)
            active_engine["check"](plan)
            pause_engine["check"](plan)
            gate_engine["check"](plan)
            profiles = receipt["profils"][mode]
            profiles["permutations_prouvées_par_cartes"] = changed
            if changed:
                profiles.update(check(plan,opt,quests,rules,d["quests"],audit))
                families["check_positions"](plan,cav,dot,profiles["familles_intégrées"])
            plans[mode] = plan
        transit["profils"] = paths["profile_trips"](transit["sorties"],plans,d,departure_and_return)
        receipt["déplacements_client"] = {k:v for k,v in transit.items() if k != "sorties"}
        knowledge["déplacements_client"] = transit
    route_knowledge=runpy.run_path(str(ROOT / "compiler-connaissance-parcours.py"))
    geographic=route_knowledge["compile_all"](knowledge["tables"],compiled,discover["array"])
    route_audit=route_knowledge["create_analyzer"](
        knowledge["tables"],transit["sorties"] if transit else {},paths["paths"])
    geographic["profils"]={mode:route_audit(geographic,plan) for mode,plan in plans.items()}
    knowledge["repères_de_parcours_par_phase"]=geographic
    receipt["repères_de_parcours_par_phase"]={
        "catalogue":geographic["stats"],
        "profils":{mode:r["stats"] | {"relais_à_confirmer":len(r["relais_à_confirmer"])}
                   for mode,r in geographic["profils"].items()}}
    mode_routes=runpy.run_path(str(ROOT / "compiler-modes-donjon.py"))
    dungeon_modes=mode_routes["compile_modes"](knowledge["tables"])
    knowledge["modes_de_donjon_et_succès"]=dungeon_modes
    receipt["modes_de_donjon_et_succès"]={k:len(dungeon_modes[k]) for k in ("familles","succès_à_mode_prouvé")}
    inv_engine=runpy.run_path(str(ROOT / "compiler-alternatives-inventaire.py"))
    documented_routes=LOAD(ROOT/"source-aventure-cartes.json")
    inv_choices=inv_engine["compile_choices"](knowledge["tables"],compiled,geographic,documented_routes)
    threshold_engine=runpy.run_path(str(ROOT / "compiler-preparatifs-seuil.py"))
    threshold_preps=threshold_engine["compile_preparations"](knowledge["tables"],compiled,documented_routes,inv_choices)
    knowledge["préparatifs_du_seuil"]=threshold_preps
    receipt["préparatifs_du_seuil"]=len(threshold_preps["préparatifs"])
    knowledge["alternatives_inventaire_recoupées"]=inv_choices
    receipt["alternatives_inventaire_recoupées"]=len(inv_choices["alternatives"])
    class_routes=runpy.run_path(str(ROOT / "compiler-relais-de-classe.py"))
    class_index,plans=class_routes["prepare_profiles"](geographic,plans,condition_engine["normalized_choices"])
    class_projection={mode:plan["relais_de_classe"] for mode,plan in plans.items()}
    knowledge["relais_de_classe"]={"catalogue":class_index,"profils":class_projection}
    receipt["relais_de_classe"]={
        "profils":{mode:sum(map(len,r["variantes"].values())) for mode,r in class_projection.items()},
        "non_proposés":class_index["refus"]}
    fights=combat_engine["shared_fights"](d,compiled,plans)
    idol_engine=runpy.run_path(str(ROOT / "lier-idoles-combats.py"))
    idol_inputs=idol_engine["bind"](
        d,sources["items"],idol_engine["client_item_refs"](stable/"items.bundle",hashes["sha1_fichiers"]["items"]),
        idol_engine["effect_refs"](audit.canonical_payload(atlas,"items.json")["references"]["RefIds"]),
        compiled,fr,discover["array"],condition_engine["normalized_choices"])
    knowledge["activation_idoles_recoupée"]=idol_inputs
    receipt["activation_idoles_recoupée"]=len(idol_inputs)
    recipes_engine=runpy.run_path(str(ROOT / "compiler-recettes-atlas.py"))
    recipe_dir=ROOT/"preuves-ordre-fabrications"/"extraits-client"
    raw_recipes,recipe_stamp=recipes_engine["client_rows"](
        stable/"stable.manifest",recipe_dir/"recipes.bundle",recipe_dir/"dofus3-files.json")
    recipes=recipes_engine["compile_all"](raw_recipes,d["items"],fr)
    recipes["sha1_bundle"]=recipe_stamp
    knowledge["fabrications_du_client"]=recipes
    preparations={i:recipes_engine["prepare"](r["objet"],recipes["recettes"]) for i,r in idol_inputs.items()}
    knowledge["préparation_idoles"]=preparations
    receipt["fabrications_du_client"]=recipes["totaux"]
    receipt["idoles_avec_recette_recoupée"]=sum("recette" in r for r in preparations.values())
    readiness=runpy.run_path(str(ROOT / "verifier-etat-combat.py"))["review"](
        fights,launch_windows,idol_inputs,preparations)
    knowledge["conditions_avant_combats_partagés"]=readiness
    receipt["conditions_avant_combats_partagés"]=readiness["blocages"]
    knowledge["combats_mutualisables_si_objectifs_actifs"]=fights
    receipt["combats_mutualisables_si_objectifs_actifs"]={k:v for k,v in fights.items() if k!="candidats"}
    passages=runpy.run_path(str(ROOT / "compiler-passages-combats.py"))
    loot_engine=runpy.run_path(str(ROOT / "compiler-collectes-combats.py"))
    loot_index=loot_engine["compile"](
        knowledge["tables"],compiled,{**sources,"monsters":native("monsters")},discover["array"],
        condition_engine["normalized_choices"],excluded=lambda q:q in events)
    knowledge["collectes_et_combats_recoupés"]={
        "collectes":dict(loot_index["collectes"]),"limites":dict(loot_index["limites"]),"profils":{}}
    sources["dungeons"]=native("dungeons")
    on_site=runpy.run_path(str(ROOT / "compiler-recherches-sur-place.py"))
    search_index=on_site["compile"](knowledge["tables"],compiled,quests,sources,discover["array"],
                                        excluded=lambda q:q in events)
    knowledge["recherches_sur_place_recoupées"]=search_index
    apply_passages=runpy.run_path(str(ROOT / "appliquer-passages-atlas.py"))["pipeline"]()
    role_replies=runpy.run_path(str(ROOT/"compiler-prises-au-seuil.py"))["index_replies"](knowledge["tables"],french)
    knowledge["passages_de_combat_documentés"]={}
    knowledge["rendus_conditionnels_au_même_pnj"]={}
    measure_relays=runpy.run_path(str(ROOT / "mesurer-detours-relais.py"))["assess"]
    landmark_engine=runpy.run_path(str(ROOT / "compiler-raccourcis-atlas.py"))
    landmark_refs=reference_engine["load"](stable/"stable.manifest",targets=landmark_engine["KINDS"],
                                           folder=ROOT/"connaissance-transports-3.8.2.5")
    # Use these as independent street markers only; no shortcut or transport is suggested.
    exterior_markers=landmark_engine["compile_reference"](landmark_refs,knowledge["tables"],fr)["zaaps"]
    knowledge["trajets_documentés_des_relais"]={}
    knowledge["remises_sans_carte_recoupées"]={}
    knowledge["dialogues_sans_carte_recoupés"]={}
    knowledge["dialogues_en_série_recoupés"]={}
    knowledge["adresses_de_pnj_distinctes"]={}
    cardinal_route=(lru_cache(maxsize=256)(lambda a,b:paths["route"](transit["sorties"],a,b))
                    if transit else None)
    for mode,plan in plans.items():
        proofs=passages["build"](d,sources,compiled,fights["candidats"],plan,discover["array"],fr,
                                 cardinal_route=cardinal_route)
        receipt["profils"][mode]["propositions_communes_vérifiées"]=proofs
        knowledge["passages_de_combat_documentés"][mode]=proofs
        plan["etapes"],late=apply_passages(
            plan,knowledge["tables"],compiled,condition_engine["normalized_choices"],
            loot_index=loot_index,exit_index=exit_index,time_index=combat_time_index,
            npc_index=npc_index,search_index=search_index,proposals=proofs["alternatives"],geographic=geographic,cardinal_route=cardinal_route,
            launch_windows=launch_windows,post_return=True,dungeon_modes=dungeon_modes,inventory_alternatives=inv_choices,threshold_preparations=threshold_preps,mixed_stops=True,farm_zones=True,craft_recipes=recipes["recettes"],intermediate_stops=True,dual_npc_stops=True,loot_exit_stops=True,dungeon_room_markers=True,zone_stocks=True,serial_hunts=True,reward_stocks=True,craft_reward_stocks=True,missing_handovers=True,role_replies=role_replies,missing_dialogues=True,repeated_dialogue_stops=True,address_checks=True)
        loot_report=late.pop("collectes_et_combats_au_passage")
        receipt["profils"][mode]["collectes_et_combats_au_passage"]={
            "alertes_posées":loot_report["alertes_posées"],
            "pistes_non_insérées":len(loot_report["pistes_non_insérées"])}
        receipt["profils"][mode].update(late)
        knowledge["remises_sans_carte_recoupées"][mode]=late["remises_sans_carte_recoupées"]
        knowledge["dialogues_sans_carte_recoupés"][mode]=late["dialogues_sans_carte_recoupés"]
        knowledge["dialogues_en_série_recoupés"][mode]=late["dialogues_en_série_recoupés"]
        knowledge["adresses_de_pnj_distinctes"][mode]=late["adresses_de_pnj_distinctes"]
        walking=measure_relays(plan,knowledge["tables"],geographic,transit["sorties"] if transit else {},
                               late["relais_après_rendu"]["relais"],compiled=compiled,landmarks=exterior_markers)
        knowledge["trajets_documentés_des_relais"][mode]=walking
        receipt["profils"][mode]["trajets_documentés_des_relais"]=walking["états"]
        receipt["profils"][mode]["revisites_de_donjon"]=walking["revisites_de_donjon"]["stats"]
        knowledge["collectes_et_combats_recoupés"]["profils"][mode]=loot_report
        knowledge["rendus_conditionnels_au_même_pnj"][mode]=late["rendus_conditionnels_au_même_pnj"]
    sync_classes=runpy.run_path(str(ROOT/"compiler-variantes-classe.py"))
    rendered_variants={}
    for mode,plan in plans.items():
        plans[mode],rendered_variants[mode]=sync_classes["project"](
            plan,knowledge["tables"],compiled,condition_engine["normalized_choices"],sync_classes["class_labels"](fr))
    knowledge["variantes_de_classe_affichées"]=rendered_variants
    receipt["variantes_de_classe_affichées"]={mode:len(r) for mode,r in rendered_variants.items()}
    pure=knowledge["index"]["succès_réductibles_à_des_quêtes"]
    sub=official["objective_quests"](d["achievementobjectives"],d["quests"],pure,discover["required"])
    native_overlap=official["compare"](official_paths,pure,{mode:p["etapes"] for mode,p in plans.items()},objective_refs=sub)
    knowledge["comparaison_aux_progressions_dofus_officielles"]=native_overlap
    gaps=official["explain_gaps"](native_overlap,knowledge["tables"],compiled_conditions,compiled,launch_windows)
    knowledge["couverture_dofus_officielle_à_instruire"]=gaps
    receipt["couverture_dofus_officielle_à_instruire"]={mode:len(r["quêtes"]) for mode,r in gaps.items()}
    cover=runpy.run_path(str(ROOT/"compiler-bilan-parcours.py"))
    final_check=cover["reconcile"](official_paths,native_overlap,gaps,reward_scope,plans,knowledge["tables"],compiled,sub)
    knowledge["bilan_prérequis_et_récompenses"]=final_check
    early=runpy.run_path(str(ROOT/"compiler-lot-depart.py"))
    starting={mode:early["audit"](plan,knowledge["tables"],geographic,compiled,
                    transit["sorties"] if transit else {},landmarks=exterior_markers) for mode,plan in plans.items()}
    knowledge["lot_incarnam_astrub_wabbits"]=starting
    receipt["lot_incarnam_astrub_wabbits"]={mode:{k:r[k] for k in ("transitions","avant","après")}
                                          for mode,r in starting.items()}

    receipt["bilan_prérequis_et_récompenses"]={
        mode:{k:r[k] for k in ("récompenses_recoupées","récompenses_entièrement_traduites",
                              "quêtes_obligatoires_distinctes_identifiées","quêtes_obligatoires_identifiées_et_présentes")}
             | dict(écarts_de_checklist_non_expliqués=len(r["écarts_de_checklist_non_expliqués"]))
        for mode,r in final_check.items()}
    receipt["progressions_dofus_officielles"]=official_paths["stats"]
    receipt["sources"]["ordre_de_référence"]=dict(
        guide=reference_guide.get("id"), provenance=reference_guide.get("generation_source"),
        statut=reference_guide.get("completeness_status"), quêtes_uniques=len(reference_order),
        sha256=sha256(reference_path.read_bytes()).hexdigest() if reference_guide else None,
        ordre_certifié=False)
    if reference_order:
        scope=cover["reference_scope"](list(reference_order),plans,knowledge["tables"],
                                       compiled_conditions["quêtes"])
        knowledge["comparaison_périmètre_de_référence"]=scope
        receipt["comparaison_périmètre_de_référence"]=scope["stats"]
    for mode,plan in plans.items():
        stats=opt["reference_stats"](plan["etapes"],reference_order)
        plan["comparaison_ordre_de_référence"]=stats
        receipt["profils"][mode]["comparaison_ordre_de_référence"]=stats
        # Only optimize final cards: a late special instruction must not disappear.
        local_blocks = native_actions["automatic_dialogue_blocks"](
            plan, d, sources, geographic, fr, transit["sorties"] if transit else {},
            paths["paths"], lambda q: catalogue["localized_journal"](journal[q]) if q in journal else [])
        plan["blocs_actions_ordonnes"] = local_blocks["blocs"]
        receipt["profils"][mode]["ordre_actions_individuelles"] = {
            k:v for k,v in local_blocks.items() if k != "blocs"}
    # Audit the final order, after every permutation and conditional block.
    progression={mode:cover["progression_audit"](plan,knowledge["tables"],
                        compiled_conditions["quêtes"],receipt["profils"][mode])
                 for mode,plan in plans.items()}
    knowledge["bilan_progression_niveaux"]=progression
    receipt["bilan_progression_niveaux"]={mode:r["stats"] for mode,r in progression.items()}
    # Read each specialized source once, only for the final quest selections.
    references_by_mode=opt["refs_sur_trajet"](atlas,{m:p["etapes"] for m,p in plans.items()})
    for mode,plan in plans.items():
        plan["couverture"]["guides_croises_sur_trajet"]=references_by_mode[mode]
    cover["compact_receipt"](receipt,knowledge)
    return plans, receipt, knowledge


def main():
    parser = ArgumentParser(description=__doc__)
    for key in ("atlas", "stable", "sortie"):
        parser.add_argument("--"+key, type=Path, required=True)
    parser.add_argument("--niveau",type=int,default=1)
    parser.add_argument("--comparer",type=Path,help="Aperçu de travail existant ; comparaison seulement.")
    args=parser.parse_args()
    dest=args.sortie.resolve()
    if dest.exists() or dest.is_relative_to(args.atlas.resolve()) or dest.is_relative_to(ROOT/"apercu"):
        parser.error("Choisir un nouveau dossier distinct des guides Atlas.")
    plans, receipt, knowledge=build(args.atlas,args.stable,args.niveau,comparer=args.comparer)
    publish(dest,plans,receipt,knowledge=knowledge)
    for mode,r in receipt["profils"].items():
        print(f"{r['titre']}: {r['fiches']} fiches, {len(r['fiches_journal_seul'])} journal seul, "
              f"{r['succès_recoupés']} repères succès, {r['récompenses_rush_sans_étape']} bonus au passage.")


if __name__=="__main__":
    main()

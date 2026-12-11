#!/usr/bin/env python3
"""Certify small missing objective families before admitting them to generated guides."""
from pathlib import Path
import runpy

ROOT = Path(__file__).resolve().parent


def objective_rows(data, quest):
    return [data["questobjectives"][i] for sid in data["quests"][quest]["stepIds"]
            for i in data["queststeps"][sid]["objectiveIds"]]


def native_start(data, quest):
    r = data["quests"][quest]
    if r["isEvent"]:
        raise ValueError(f"Quête événementielle dans une famille permanente : {quest}")
    return r["startCriterion"]


def extract(atlas, data, audit, achievements, objectives, array_rows,
            detected, linked_dungeon_rewards, sources, french, phases, opening_note, current_fr):
    """Join verified game requirements and local specialist material, not old route cards."""
    cav = runpy.run_path(str(ROOT / "ordonner-quatre-volontes.py"))
    dot = runpy.run_path(str(ROOT / "finaliser-parcours.py"))
    for name in ("quests", "achievements", "achievement_objectives", "quest_steps",
                 "quest_step_rewards", "languages/fr"):
        audit.canonical_payload(atlas, name + ".json")
    checked = sources["quests"], french, sources["quest_steps"]
    # The existing presentation template is selected by its parent, but
    # membership, the journal threshold and the continuation all come from
    # native discovery. Do not mix in an authored branch fallback.
    groups = [g for g in phases["groupes_recoupés"] if g["parent"] == cav["PARENT"]]
    if len(groups) != 1:
        raise ValueError("Phase Cavaliers non prouvée par la détection")
    group = groups[0]
    launch = opening_note(group, data, current_fr)
    if launch is None:
        raise ValueError("Le déclencheur du journal n’est pas lisible")
    cav.update(BRANCHES=group["branches"], RESUME=group["reprise"], OPEN_NOTE=launch,
               FINAL=tuple(b[-1] for b in group["branches"]))
    # A documented shared-dungeon layout can be reused only after the
    # discovery engine proves the reward, selected quest and its prerequisites.
    # This still uses the authored Pourpre visit and Dotruche layout; other
    # discovered chains are diagnostics, not automatically inserted cards.
    dungeon = audit.canonical(atlas, "dungeons.json")[80]
    bosses = array_rows(dungeon["bosses"])
    matches = [
        (item, way, boss, drop, hand_in)
        for item, way, boss, drop, hand_in in linked_dungeon_rewards(detected, data, bosses)
        if not detected[item]["guides"]
        and len(detected[item]["voies"]) == 1
        and not way["phases_actives"]
    ]
    dot["famille_détectée"] = None
    if len(matches) == 1:
        item, way, boss, drop, hand_in = matches[0]
        egg = way["racine"]
        prep = [q for q in way["quêtes"] if q != egg]
        p, obj = hand_in["parameter0"], drop["objectId"]
        gates = set(way["conditions"])
        level = audit.info(data["quests"][egg])["niveau"]
        # Lack of a compatible local layout never changes the discovered
        # family; it merely leaves it visible in the diagnostic report.
        if (set(way["quêtes"]) <= dot["INSTRUCTIONS"].keys()
                and len(way["succès"]) == 1 and not (gates - {
                (("quête", q), test) for q in way["quêtes"]
                for test in (set(audit.info(data["quests"][q])["conditions"])
                             | {f"PL>{audit.info(data['quests'][q])['niveau']-1}"})})
                and all(data["quests"][q]["startPosition"] == [{"mapId": dot["BOARD"], "npcId": p}]
                        for q in way["quêtes"])
                and len(objective_rows(data, egg)) == 1
                and hand_in["parameter2"] == 1
                and set(drop["criterions"].split("&")) == {f"Qa={egg}",f"PO!{obj}","Mt=1","Ms=0"}
                and any(x["typeId"] == 6 and x["parameters"]["parameter0"] == 3727
                        for x in objective_rows(data, 1527))):
            dot["famille_détectée"] = dict(quête=egg,préparatifs=prep,objet=item,
                succès=way["succès"][0],niveau=level,boss=boss,objet_de_quête=obj,
                critère_œuf=drop["criterions"])
    return cav, dot, checked, {
        "cavaliers": group,
        "dotruche": dot["famille_détectée"],
    }


def apply_cavaliers(plan, cav, preview, opt, rules, quests, maps, native_quests, achievement_names):
    rows = plan["etapes"]
    by = {r["quete"]: r for r in rows}
    parent, resume = cav["PARENT"], cav["RESUME"]
    goals = [f for f,l in plan["objectifs_guides"].items() if parent in l["quetes"] and l.get("objet")]
    if not goals:
        return None
    ids = [r["quete"] for r in rows]
    branch = [q for b in cav["BRANCHES"] for q in b]
    inserted = set(branch) - by.keys()
    if not {parent,resume,*cav["MERGE"].values(),2135} <= by.keys():
        raise ValueError("Points d’ancrage des Cavaliers absents")
    def enrich_new(plan, docs, fallbacks, successes, _maps, souls):
        return preview["enrich"](plan,docs,fallbacks,successes,maps,souls,native_quests,achievement_names)
    api = dict(preview,metadata=opt["metadata"],enrich=enrich_new)
    samples = cav["make_rows"](api,rules,quests,new_ids=inserted)
    by.update({q:samples[q] for q in inserted})
    for q, prereq in cav["MERGE"].items():
        by[q]["ordre_avant"] = sorted(set(by[q]["ordre_avant"]) | {prereq})
    by[parent]["actions_locales"].insert(0,"Interruption · "+cav["OPEN_NOTE"])
    by[resume]["actions_locales"].insert(0,"Reprise · "+cav["RESUME_NOTE"])
    by[resume]["ordre_avant"] = sorted(set(by[resume]["ordre_avant"]) | set(cav["FINAL"]) | {2135})
    for q in branch:
        by[q]["actions_locales"].insert(0,
            "Interruption · avance uniquement une fois le livre lu et les quatre tâches visibles dans « Les quatre volontés ».")
    # As in the source game, one card before the branches is only acceptance,
    # and one card after the branches is the resume. Never add Qf(parent) as a
    # dependency of the branches, since that would prevent the parent from finishing.
    prerequisite = {p for q in branch for p in set(by[q]["prerequis"]) | set(by[q]["ordre_avant"])} - set(branch)
    delayed = [q for q in ids if q in prerequisite and ids.index(q)>ids.index(parent)]
    if not set(delayed) <= {1938}:
        raise ValueError(f"Un autre prérequis retarde le bloc Cavaliers : {delayed}")
    out = []
    for q in ids:
        if q in branch or q in delayed:
            continue
        if q == parent:
            out.extend(by[d] for d in delayed)
        out.append(by[q])
        if q == parent:
            out.extend(by[i] for i in branch)
    for goal in goals:
        lot = plan["objectifs_guides"][goal]
        lot["quetes"] = sorted(set(lot["quetes"]) | set(branch))
    plan["etapes"] = out
    return dict(ajouts=sorted(inserted),lots=goals,branches=branch,reprise=resume)


def apply_dotruche(plan, dot, native, rules):
    ids=set(r["quete"] for r in plan["etapes"])
    found = dot["famille_détectée"]
    if found is None:
        return None
    prep, egg = found["préparatifs"], found["quête"]
    chain = {*prep, egg}
    if not {1526,1527} <= ids:
        return None
    # The general compiler may already have discovered part of this
    # family through a success. Reuse those cards rather than duplicating
    # them or suppressing their independently sourced preparation notes.
    existing={r["quete"]:r for r in plan["etapes"] if r["quete"] in chain}
    def card_for(q):
        if q not in existing:
            return dot["new_card"](q,rules,native,family=(prep, egg))
        base=existing[q]
        verified=dot["new_card"](q,rules,native,family=(prep, egg))
        for key in ("prerequis","ordre_avant"):
            base[key]=sorted(set(base.get(key,()))|set(verified.get(key,())))
        return base
    draft=[]
    for row in plan["etapes"]:
        q=row["quete"]
        if q in existing:
            continue
        draft.append(row)
        if q == 2004:
            for k in prep:
                extra=card_for(k)
                extra["actions_locales"].insert(0,"Interruption · À faire au passage à Astrub, seulement si le niveau et l’accès sont atteints.")
                draft.append(extra)
        elif q == 1526:
            row["actions_locales"].insert(0,"Interruption · Au passage chez Kerubim [3, -17], dès le niveau 110 et si les conditions sont remplies, active « Un œuf pour Ecaflip » avant la Volière du Pourpre.")
        elif q == 1527:
            visit = [i for i,line in enumerate(row["actions_locales"]) if "Donjon : Volière de la Haute Truche" in line]
            if len(visit)!=1:
                raise ValueError("Passage à la Volière non documenté dans la fiche du Pourpre")
            row["actions_locales"].insert(visit[0]+1,"Reprise · Après la Haute Truche, vérifie l’œuf si la quête est active. Termine le dialogue du Pourpre avant de sortir ; ne refais pas la Volière juste pour ce supplément. La Mutatruche est un autre combat.")
            extra=card_for(egg)
            extra["actions_locales"].insert(0,"Reprise · Garde l’œuf pour ton prochain passage à Astrub ; le Pourpre n’est pas bloqué ici.")
            draft.append(extra)
    plan["etapes"]=draft
    plan["objectifs_guides"]["dotruche"]=dict(titre="Dotruche",objet=found["objet"],quetes=[*prep,egg],
         succes_associes=[found["succès"]],statut_source="récompense_et_combat_recoupés",bloquees_sans_evenement=[])
    return dict(ajouts=sorted(chain-existing.keys()),fiches_réutilisées=sorted(existing),
                partage_de_passage_à_la_volière=1527,ne_bloque_pas_le_pourpre=True)


def check_positions(plan,cav,dot,scope):
    q=[r["quete"] for r in plan["etapes"]]
    if block:=scope.get("cavaliers"):
        start=q.index(cav["PARENT"])+1
        if q[start:start+len(block["branches"])]!=block["branches"] or q.index(cav["RESUME"]) < start+len(block["branches"]):
            raise ValueError("Le trajet a cassé la reprise des Cavaliers")
    if scope.get("dotruche"):
        f = dot["famille_détectée"]
        required = [2004, *f["préparatifs"], 1526, 1527, f["quête"]]
        if sorted(required, key=q.index) != required:
            raise ValueError("Le trajet a cassé le regroupement Dotruche / Pourpre")

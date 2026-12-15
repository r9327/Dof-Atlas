"""Generate read-only Atlas routes with local Quest catalogue detail, not certification."""
import argparse
import json
from pathlib import Path
import re
import textwrap
from collections import Counter
import importlib.util
from runpy import run_path
from app.quest_catalog import QuestCatalog, localized_name
from app.pages.organizer.common import DOFUS_CLASS_DEFINITIONS
from app.core.doduda_rows import array_rows
from app.modules.encyclopedia.services.quest_graph_service import QuestGraphService
from app.modules.encyclopedia.services.guide_quest_view_model import quest_solution_steps, meaningful_quest_instruction

_spec=importlib.util.spec_from_file_location("atlas_route_audit",Path(__file__).with_name("analyser-criteres.py"))
_audit=importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_audit)

_conditions = run_path(str(Path(__file__).with_name("ordonner-conditions.py")))
_legacy_static = run_path(str(Path(__file__).with_name("filtrer-succes-statiques.py")))["legacy_static_labels"]

COORD = re.compile(r"\s*\[\s*(-?\d+)\s*,\s*(-?\d+)\s*\]\s*")


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def position(p):
    m = COORD.fullmatch(str(p))
    return f"[{int(m[1])}, {int(m[2])}]" if m else ""


def readable(value):
    return " ".join(str(value or "").split()).strip()


def distinct(values):
    return list(dict.fromkeys(value for value in values if value))


def waypoint_successes(atlas, plan):
    achievements=_audit.canonical(atlas,"achievements.json")
    objectives=_audit.canonical(atlas,"achievement_objectives.json")
    entries=_audit.canonical_payload(atlas,"languages/fr.json")["entries"]
    categories=_audit.canonical(atlas,"achievement_categories.json")
    return scoped_waypoints(plan["etapes"],achievements,objectives,categories,entries)


def scoped_waypoints(rows, achievements, objectives, categories, entries):
    """Only prove achievements consisting entirely of route quests/successes."""
    indexes={r["quete"]:i for i,r in enumerate(rows)}
    direct_class={r["quete"] for r in rows if any(re.fullmatch(r"PG=\d+",c)
                  for c in r.get("conditions_a_verifier",[]))}
    seasonal=re.compile(r"nowel|vulkania|pw[âa]k|halouine|événement|saison",re.I)
    success_condition=re.compile(r"OA=(\d+)")
    from functools import lru_cache

    def permanent(a):
        cid=a.get("categoryId")
        walked=set()
        while cid:
            if cid in walked or cid not in categories:
                return False
            walked.add(cid)
            category=categories[cid]
            if seasonal.search(localized_name(category,entries,"")):
                return False
            cid=category.get("parentId")
        return not seasonal.search(localized_name(a,entries,""))

    @lru_cache(maxsize=None)
    def exact(aid, stack=frozenset()):
        a=achievements.get(aid)
        if aid in stack or not a or not a.get("points",0) or not permanent(a):
            return frozenset()
        required=set()
        for oi in array_rows(a.get("objectiveIds")):
            # One exact atom per objective; no guessed OR, counters or hidden gates.
            v=str(objectives.get(oi,{}).get("criterion") or "").strip().strip("()")
            if m:=_audit.FULL_QUEST.fullmatch(v):
                q=int(m[1])
                if q not in indexes or q in direct_class:
                    return frozenset()
                required.add(q)
            elif m:=success_condition.fullmatch(v):
                other=exact(int(m[1]),stack | {aid})
                if not other:
                    return frozenset()
                required.update(other)
            else:
                return frozenset()
        return frozenset(required)

    result={}
    for aid in sorted(achievements):
        if required:=exact(aid):
            q=max(required,key=indexes.__getitem__)
            result.setdefault(q,[]).append(localized_name(achievements[aid],entries,f"Succès {aid}"))
    return result


SOUL = re.compile(r"Rapporter (\d+) âme de (\d+) à (\d+)\.(.*)")


def soul_names(atlas, quest):
    """Keep soul objectives ordered, resolving the pinned entity IDs."""
    by_stage = {}
    if not quest:
        return by_stage
    entries=_audit.canonical_payload(atlas,"languages/fr.json")["entries"]
    monsters=_audit.canonical(atlas,"monsters.json")
    npcs=_audit.canonical(atlas,"npcs.json")
    for number, stage in enumerate(quest_solution_steps(quest,prefer_source=False),1):
        for objective in stage.objectives:
            if match:=SOUL.fullmatch(objective.text):
                qty,monster,npc,location=match.groups()
                labels=(localized_name(monsters.get(int(monster)),entries,""),
                        localized_name(npcs.get(int(npc)),entries,""))
                if all(labels):
                    value=f"Rapporter {qty} × âme de {labels[0]} à {labels[1]}.{location}"
                else:
                    value=objective.text
                by_stage[number,objective.text]=value
    return by_stage


def catalogue_prerequisites(raw_lines, criterion, achievement_names):
    false_successes = _legacy_static(criterion, achievement_names)
    return [f"À vérifier (catalogue Quêtes) : {line}"
            for value in raw_lines if (line := readable(value)) and line not in false_successes]


def enrich(plan, quests, fallbacks, successes, maps, souls, native_quests, achievement_names):
    counts = Counter()
    classes={v["id"]:v["label"] for v in DOFUS_CLASS_DEFINITIONS.values()}
    conditional={}
    for entry in plan["etapes"]:
        conditions=entry.get("conditions_a_verifier",[])
        if len(conditions)==1 and (m:=re.fullmatch(r"PG=(\d+)",conditions[0])):
            conditional[entry["quete"]]=classes.get(int(m[1]),f"classe {m[1]}")

    names={r["quete"]: r["nom"] or f"Quête {r['quete']}" for r in plan["etapes"]}
    combat = {1980, 1981, 1982, 1983}
    first_combat = next((r["quete"] for r in plan["etapes"] if r["quete"] in combat), None)
    indexes={q:i for i,q in enumerate(names)}
    starts={r["quete"]: r.get("depart_canon",{}).get("position") for r in plan["etapes"]}
    active_dependents={}
    early_starts={}
    for child,host in sorted(_conditions["active_pairs"](plan["etapes"]),key=lambda pair:indexes[pair[0]]):
        if host in indexes and indexes[child]<indexes[host] and host!=1979:
            early_starts.setdefault(host,child)
    for entry in plan["etapes"]:
        for condition in entry.get("conditions_a_verifier",[]):
            if (m:=re.fullmatch(r"Qa=(\d+)",condition)):
                active_dependents.setdefault(int(m[1]),[]).append(entry["nom"] or f"Quête {entry['quete']}")
                counts["prises_pendant_une_quete_active"]+=1
    for row in plan["etapes"]:
        q = quests.get(str(row["quete"]), {})
        counts["fiches"] += 1
        counts["fiches_catalogue_source_complete"] += int(q.get("status") == "complete")
        meta = q.get("source_meta", {})
        level = readable(meta.get("level")) if row.get("niveau_indicatif") else ""
        npc = readable(meta.get("startNpc"))
        launch = position(meta.get("startCoords"))
        launch = launch or position((q.get("launch_position") or {}).get("position"))
        # Explicit class examples are never rendered as hard, universal waypoints.
        class_text = readable((q.get("launch_position") or {}).get("source_text"))
        example = re.search(r"par exemple|selon (?:la|votre) classe|maître de classe|chef de classe",f"{class_text} {npc}",re.I)
        if example:
            launch = ""
        canon=position(row.get("depart_canon",{}).get("position"))
        if canon and launch and canon!=launch:
            notes_depart=f"Position contradictoire : catalogue {launch}, jeu épinglé {canon}. Vérifier avant déplacement."
            counts["fiches_depart_contradictoire"] += 1
            launch=""
        else:
            notes_depart=""
            if canon and not example:
                launch=launch or canon
        if launch:
            counts["fiches_depart_declare"] += 1
        branches = _conditions["class_branches"](row["conditions_a_verifier"])
        notes = [
            _conditions["ROUTE_NOTES"].get(row["quete"],""),
            ("Suis uniquement la ligne de ta classe dans Prérequis. Les autres variantes ne sont pas des étapes."
             if branches else ""),
            ("Avant ce bloc, accepte « Combat de rue » auprès de Badufron [5, -19] et prends sa liste. "
             "Garde-la ouverte, termine les quatre quêtes du bloc, puis reviens lui faire ton rapport."
             if row["quete"] == first_combat else ""),
            ("Rendu du bloc Astrub : les quatre quêtes de la liste de Badufron doivent être terminées avant ce retour."
             if row["quete"] == 1979 else ""),
            ("Avant de rejoindre l’île : prépare une aile de Scarafeuille de chaque couleur "
             "(bleu, blanc, vert, rouge). Termine Intrusion pour obtenir la protection."
             if row["quete"] == 827 else ""),
            ("Pour éviter un retour, termine « Intrusion chez les wabbits » avant de partir "
             "sur l’île. Tu peux lancer cette quête à Pandala sans le remède, mais pas faire sa partie Wabbit."
             if row["quete"] == 2193 else ""),
            ("Objectif : Dofus Ocre. Les récoltes peuvent se faire sur d’autres étapes du parcours : "
             "récupère le sort Capture d’âmes au Nid du Kwakwa, prépare les pierres et garde les âmes "
             "requises dès tes premiers passages. Le niveau 40 ouvre la quête, il ne permet pas de la terminer."
             " Reviens à la Canopée pour les rendus ; leur ordre entre les autres guides reste à optimiser."
             if row["quete"] == 439 else ""),
            ("Vérifie ton inventaire avant de te déplacer : Émeraude, Pourpre, Turquoise, Ocre, Ivoire et Ébène. "
             "La prise de cette quête demande aussi d’avoir validé les succès de ses prérequis."
             if row["quete"] == 2048 else ""),
            ("Objectif : Dofus Argenté Scintillant. Ce parcours choisit la branche après avoir terminé "
             "« Dans la gueule du Dragon ». Vérifie aussi le succès « D’Incarnam à Astrub » et que le Dofus Argenté "
             "est déjà dans ton inventaire avant de te déplacer."
             if row["quete"] == 2051 else ""),
            ("Récompense sur le parcours : Dofawa." if row["quete"] == 1959 else ""),
            f"Variante {conditional[row['quete']]} uniquement. Les autres classes ne font pas cette quête."
                if row["quete"] in conditional else "",
            " · ".join(filter(None,(f"Zone : {row['zone']}" if row.get("zone") else "",
                           f"Niveau indicatif : {level}" if level else ""))),
            " · ".join(filter(None,(f"Départ déclaré : {npc}" if npc else "",launch))),
            "Départ variable selon la classe : vérifier ton PNJ dans la fiche Quête." if example else "",
            notes_depart,
            *[f"Succès sur le trajet : {name}" for name in successes.get(row["quete"],[])],
            *[f"Avant la quête ci-dessous, garde « {names[host]} » active. "
              f"Départ déclaré {starts[host] or 'dans Quêtes'} : vérifier le niveau et les conditions propres à cette quête."
              for host,child in early_starts.items() if row["quete"]==child],
            *[f"À lancer avant de rendre cette quête : « {name} »."
              for name in active_dependents.get(row["quete"],[]) if row["quete"] != 1979],
        ]
        rows = []
        prev = ""
        for stage in q.get("solution_steps",[]):
            for objective in stage.get("objectives",[]):
                line = readable(objective.get("text"))
                if row["quete"] == 1979 and (
                    "Acquiescer. Prendre la liste" in line or "Vous devez réaliser 4 quêtes" in line
                    or line.startswith("Faites la quête :")
                ):
                    continue
                if not line:
                    continue
                where = position(objective.get("position"))
                if where and where not in line and where != prev:
                    line = f"{where} · {line}"
                if not rows or rows[-1] != line:
                    rows.append(line)
                prev = where or prev
        counts["fiches_avec_actions_locales"] += int(bool(rows))
        counts["actions_locales"] += len(rows)
        if not rows and (native:=fallbacks.get(row["quete"])):
            native_rows=[]
            for number,stage in enumerate(quest_solution_steps(native,prefer_source=False),1):
                if row["quete"] == 439 and stage.objectives:
                    native_rows.append(f"Éternelle moisson · étape {number}")
                for obj in stage.objectives:
                    if meaningful_quest_instruction(obj.text):
                        label = souls.get((number,obj.text),obj.text) if row["quete"] == 439 else obj.text
                        native_rows.append(f"{obj.position} · {label}" if obj.position and obj.position not in label else label)
            if native_rows:
                rows=["Objectifs issus du journal du jeu, sans itinéraire éditorial vérifié.",*native_rows]
                counts["fiches_avec_objectifs_natifs_seulement"]+=1
        if not rows:
            counts["fiches_sans_action_ni_objectif"]+=1
            rows = ["Action détaillée absente du catalogue local : ne pas considérer la fiche comme validée."]
        pres = [f"Niveau requis : {row['niveau_requis']}"] if row.get("niveau_requis") else []
        if row.get("ordre_avant") and row["quete"] == 2004:
            pres.append("Avant de quitter Incarnam, termine les étapes de cette zone listées plus haut.")
        for condition in row.get("conditions_a_verifier",[]):
            if (m:=re.fullmatch(r"Qa=(\d+)",condition)):
                name=quests.get(m[1],{}).get("name") or f"Quête {m[1]}"
                pres.append(f"À prendre pendant que « {name} » est encore active.")
            elif re.fullmatch(r"PG=\d+",condition):
                continue
            elif "PG=" in condition and "|" in condition:
                if not branches:
                    pres.append("Condition de classe non résolue : vérifier dans le journal.")
                else:
                    pres.append("Choisis seulement la ligne de ta classe. Les autres ne sont pas des prérequis.")
                    for ident,(map_id, prior) in sorted(branches.items()):
                        label = classes.get(ident,f"Classe {ident}")
                        needed = f"terminer « {names[prior]} », puis " if prior else ""
                        where = maps.get(map_id,{})
                        x,y = where.get("posX"),where.get("posY")
                        coord = f"[{x}, {y}]" if type(x) is int and type(y) is int else ""
                        pres.append(f"{label} : {needed}lancer sur la carte {map_id}{' '+coord if coord else ''}.")
            else:
                pres.append("Vérifier la condition de lancement dans Quêtes : choix, personnage ou objectif en cours.")
        for pid in row["prerequis"]:
            name = quests.get(str(pid),{}).get("name") or f"Quête {pid}"
            if pid in conditional:
                pres.append(f"Variante {conditional[pid]} à vérifier : {name}")
            else:
                pres.append(f"Quête terminée : {name}")
        # Keep the source alternatives as written. Do not equate flattened
        # labels to mandatory graph edges or switch classes automatically.
        native_criterion = native_quests.get(row["quete"], {}).get("startCriterion", "")
        textual = catalogue_prerequisites(q.get("prerequisites") or [], native_criterion, achievement_names)
        for aid in sorted(QuestGraphService.criterion_references(native_criterion).mandatory_achievements):
            if name := achievement_names.get(aid):
                pres.append(f"Succès requis : {name}.")
        pres = distinct([*pres,*textual])
        counts["fiches_prealables_a_verifier"] += int(bool(textual))
        row["actions_locales"] = [part for line in (distinct(notes) + rows)
                                    for part in textwrap.wrap(line, 1000)]
        row["prealables_affichables"] = pres
        if max(map(len,[*row["actions_locales"],*pres]),default=0)>1100 or len(row["actions_locales"])>850:
            raise ValueError(f"Fiche au-delà de la capacité du lecteur: {row['quete']}")
    return counts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--atlas", required=True, type=Path)
    parser.add_argument("--routes", required=True, type=Path)
    parser.add_argument("--sortie", required=True, type=Path)
    a = parser.parse_args()
    quests = load(a.atlas/"data/encyclopedia/quests/quests_enriched.json")["quests"]
    maps=_audit.canonical(a.atlas,"maps_information.json")
    native_quests=_audit.canonical(a.atlas)
    entries=_audit.canonical_payload(a.atlas,"languages/fr.json")["entries"]
    achievement_names={i:localized_name(row,entries,f"#{i}")
                       for i,row in _audit.canonical(a.atlas,"achievements.json").items()}
    example=load(a.routes/"dofus.json")
    ids={row["quete"] for row in example["etapes"] if not any(
        readable(o.get("text")) for stage in quests.get(str(row["quete"]),{}).get("solution_steps",[])
        for o in stage.get("objectives",[])
    )}
    fallbacks=QuestCatalog._load_source(a.atlas/"data/cache/dofus_maps/raw/doduda_cli",
                  quest_ids=ids,include_enrichment=False).by_id if ids else {}
    souls=soul_names(a.atlas,fallbacks.get(439))
    a.sortie.mkdir(parents=True,exist_ok=True)
    for mode in ("succes","dofus"):
        plan=load(a.routes/f"{mode}.json")
        plan["etapes"]=_conditions["display_order"](plan["etapes"])
        indexes = {r["quete"]: i for i,r in enumerate(plan["etapes"], 1)}
        for goal in plan["objectifs_guides"].values():
            ids = goal["quetes"]
            if set(ids) <= indexes.keys():
                goal["fin_du_lot_documente"] = max((indexes[q] for q in ids), default=0)
        zones = [r["zone"] for r in plan["etapes"] if r["zone"]]
        plan["couverture"]["changements_zone_proxy"] = sum(a != b for a,b in zip(zones,zones[1:]))
        success=waypoint_successes(a.atlas,plan) if mode=="succes" else {}
        print(mode,dict(enrich(plan,quests,fallbacks,success,maps,souls,native_quests,achievement_names)),
              "succes_prouves_par_lots_de_quetes",sum(map(len,success.values())),flush=True)
        # Retain traceability in the generated draft, with no production writes.
        path=a.sortie/f"{mode}.json"
        path.write_text(json.dumps(plan,ensure_ascii=False,separators=(",",":"))+"\n",encoding="utf-8")

if __name__=="__main__":
    main()

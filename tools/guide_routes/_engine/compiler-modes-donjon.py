"""Reconcile parallel dungeon modes and mode-specific native fight criteria."""
from collections import defaultdict, Counter
from copy import deepcopy
from pathlib import Path
import re
from runpy import run_path

PICK = run_path(str(Path(__file__).parent / "compiler-prises-au-depart.py"))
ADVENTURE = " (Aventure)"
START = "Avant de quitter la salle :"
FIGHT = re.compile(r"(Ek|EM)>([1-9]\d*),0,d")
LEVEL = re.compile(r"PL(>=|>)([0-9]{1,3})")


def compile_modes(native):
    family = defaultdict(lambda: {"aventure": [], "normal": []})
    for did,d in sorted(native["dungeons"].items()):
        title = d.get("nom","")
        if not title or not d.get("bosses") or not d.get("mapIds"):
            continue
        mode = "aventure" if title.endswith(ADVENTURE) else "normal"
        family[title.removesuffix(ADVENTURE),tuple(sorted(d["bosses"]))][mode].append(did)
    indexed, owners, rejected = {}, defaultdict(list), Counter()
    for (title,bosses),v in family.items():
        if len(v["normal"])!=1 or not v["aventure"]:
            continue
        normal, = v["normal"]
        rows = [native["dungeons"][d] for d in v["aventure"]]
        base = native["dungeons"][normal]
        floors = [row.get("minLevel") for row in [base,*rows]]
        maps = [m for row in [base,*rows] for m in row["mapIds"]]
        if (len(maps)!=len(set(maps)) or not all(type(f) is int for f in floors)
                or not all(m in native["mapsinformation"] for m in maps)
                or any(f >= floors[0] for f in floors[1:])):
            rejected["famille_non_recoupée"] += 1
            continue
        indexed[normal] = dict(nom=title, boss=list(bosses), aventure=v["aventure"], normal=normal)
        for did in [normal,*v["aventure"]]:
            belongs = native["dungeons"][did]
            for m in belongs["mapIds"]:
                owners[m].append(dict(famille=normal, donjon=did, mode="normal" if did==normal else "aventure",
                                     dernière_salle=m==belongs["mapIds"][-1]))
    by_map = {m:items[0] for m,items in owners.items() if len(items)==1}
    goals = {}
    for aid,achievement in native["achievements"].items():
        clauses = [native["achievementobjectives"].get(o,{}).get("criterion","").strip().strip("()")
                   for o in achievement.get("objectiveIds",())]
        fights = [p for c in clauses if (p:=FIGHT.fullmatch(c))]
        levels = [p for c in clauses if (p:=LEVEL.fullmatch(c))]
        if (len(fights)!=1 or len(fights)+len(levels)!=len(clauses)):
            continue
        spec, = fights
        boss = int(spec[2])
        matches = [f for f,d in indexed.items() if boss in d["boss"]]
        if len(matches)!=1:
            continue
        mode = "aventure" if spec[1]=="Ek" else "normal"
        if achievement.get("nom","").endswith(ADVENTURE) != (mode=="aventure"):
            rejected["mode_du_libellé_divergent"] += 1
            continue
        goals[aid] = dict(famille=matches[0],mode=mode,boss=boss,
                          niveau=max((int(p[2])+(p[1]==">") for p in levels),default=1),
                          critère=spec[0])
    return dict(familles=indexed,par_carte=by_map,succès_à_mode_prouvé=goals,refus=dict(rejected))


def eligible(index, achievement, *, instance, map_id, boss, level):
    """Require the actual room and mode; neither a matching boss nor a high level suffices."""
    if type(achievement) is not int or type(map_id) is not int:
        return "non_recoupé"
    goal = index["succès_à_mode_prouvé"].get(achievement)
    where = index["par_carte"].get(map_id)
    if not goal or not where:
        return "non_recoupé"
    if (type(instance) is not int or where["donjon"]!=instance or where["famille"]!=goal["famille"]
            or where["mode"]!=goal["mode"] or type(boss) is not int or boss!=goal["boss"]):
        return "autre_combat_ou_mode"
    if type(level) is not int or level < goal["niveau"] or level > 200:
        return "niveau_non_confirmé"
    return "compatible_si_combat_validé"


def adventure_steps(index, plan, geographic):
    """Associated maps by quest, not a claim that every marker is a combat."""
    rows = []
    for c in plan["etapes"]:
        q = c["quete"]
        for phase in geographic["quêtes"].get(q,{}).get("phases",[]):
            for action in phase["actions"]:
                where = index["par_carte"].get((action["lieu"] or {}).get("carte"))
                if where and where["mode"]=="aventure":
                    goals=index["succès_à_mode_prouvé"]
                    candidate=[i for i,f in goals.items() if f["famille"]==where["famille"]]
                    rows.append(dict(quête=q,objectif=action["objectif"],carte=action["lieu"]["carte"],
                                     succès_du_mode=[i for i in candidate if goals[i]["mode"]==where["mode"]],
                                     succès_exclus_par_le_mode=[i for i in candidate if goals[i]["mode"]!=where["mode"]])
                                | where)
    return rows


def project(plan, native, compiled, geographic, index, parse):
    """A first-run handoff can be a scripted epilogue, not a terminal PNJ opcode."""
    geo = geographic["quêtes"]
    rows = deepcopy(plan["etapes"])
    notes=[]
    for src,dest in zip(rows,rows[1:]):
        source,target = src["quete"],dest["quete"]
        a,b = geo.get(source,{}),geo.get(target,{})
        if (not a.get("journal_relié") or not b.get("journal_relié") or not b.get("départ_unique")
                or a.get("événement") or b.get("événement") or a.get("répétable") or b.get("répétable")
                or src.get("bloc_actif") or src.get("pause_de_journal")):
            continue
        gates = PICK["_guards"](b["critère_de_prise"],parse,native)
        if not gates or gates["quêtes_requises"]!=[source] or gates["succès_requis"]:
            continue
        actions=[z for phase in a["phases"] for z in phase["actions"]]
        if len(actions)<2:
            continue
        battle,ending=actions[-2:]
        start=b["départs"][0]
        if ending["genre"]!="interaction" or not ending["lieu"] or not battle["lieu"]:
            continue
        exit_room, fight_room = ending["lieu"], battle["lieu"]
        mid=start["carte"]
        if (exit_room["carte"]!=mid or fight_room["carte"]==mid or mid in index["par_carte"]
                or fight_room["monde"]!=exit_room["monde"] or fight_room["coordonnées"]!=exit_room["coordonnées"]):
            continue
        where=index["par_carte"].get(fight_room["carte"])
        if not where or where["mode"]!="aventure" or not where["dernière_salle"]:
            continue
        name=native["npcs"][start["pnj"]].get("nom","")
        boss_names=[native["monsters"].get(i,{}).get("nom","") for i in index["familles"][where["famille"]]["boss"]]
        detail=compiled["objectifs_expliqués"].get(battle["objectif"],{}).get("titre","")
        # A location alone does not turn a scripted interaction into a boss objective.
        if (not re.match(r"^Vaincre\b",detail,re.I)
                or not any(PICK["fold"](v) in PICK["fold"](detail) for v in boss_names if v)):
            continue
        xy=tuple(exit_room["coordonnées"])
        if not name or PICK["_anchor"](dest,name,xy) is None:
            continue
        end_label=compiled["objectifs_expliqués"].get(ending["objectif"],{}).get("titre","")
        if not end_label or any(line.startswith(START) and dest["nom"] in line for line in src["actions_locales"]):
            continue
        hits=[i for i,line in enumerate(src["actions_locales"]) if PICK["fold"](end_label) in PICK["fold"](line)]
        if len(hits)!=1:
            continue
        at=hits[0]+1
        x,y=xy
        note=(f"{START} après avoir terminé « {src['nom']} », prends « {dest['nom']} » auprès de "
              f"{name} [{x}, {y}] si la quête est proposée. C’est la salle après le combat, pas la carte du boss.")
        if len(src["actions_locales"])>=850 or len(note)>1100:
            continue
        src["actions_locales"].insert(at,note)
        for m in src.get("succes_donjons",()):
            if m["avant"]>=at:
                m["avant"]+=1
        notes.append(dict(quête=source,suite=target,mode=where["mode"],donjon=where["donjon"],
                          carte_boss=fight_room["carte"],carte_de_prise=mid,pnj=start["pnj"],
                          objectif_de_fin=ending["objectif"],note=note))
    return rows,dict(sorties=notes,étapes_cartographiées=adventure_steps(index,plan,geographic))

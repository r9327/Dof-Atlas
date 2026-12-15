"""One offline game-data index. Profiles filter after loading this catalogue."""
from collections import Counter, defaultdict
import re
from pathlib import Path
from runpy import run_path

KINDS = (
    "quests","queststeps","questobjectives","questobjectivetypes","questcategories","queststeprewards",
    "achievements","achievementcategories","achievementobjectives","achievementrewards",
    "dungeons","items","itemtypes","monsters","npcs","mapsinformation","areas","subareas",
)
# Large relation tables only need stable fields for the guide generator. The
# checked bundles remain the exact source for fields a future reader may need.
FIELDS = {
    "items": ("id","nameId","descriptionId","typeId","level","realWeight","criteria","criterions",
              "usable","targetable","exchangeable","isSaleable","dropMonsterIds","recipeIds"),
    "monsters": ("id","nameId","race","grades","isBoss","isMiniBoss","isQuestMonster","drops","subareas"),
    "npcs": ("id","nameId","gender","actions","dialogMessages","dialogReplies"),
    "mapsinformation": ("id","posX","posY","worldMap","subAreaId","outdoor","capabilities"),
}

MENTIONS = re.compile(r"(?<![A-Za-z])(?:(Qf|Qa|QF|Qs)\s*[=!<>]+\s*([1-9]\d*)|(OA)\s*[=!<>]+\s*([1-9]\d*))")
COMPLETE = re.compile(r"Qf\s*=\s*([1-9]\d*)|QF\s*>\s*([1-9]\d*)\s*,\s*0")
SUCCESS = re.compile(r"OA\s*=\s*([1-9]\d*)")


def make_index(data, translations, source, required, array):
    result = {}
    missing_names = []
    for name in KINDS:
        raw = data[name]
        if not raw:
            raise ValueError(f"Table du catalogue vide : {name}")
        table = result[name] = {}
        for key,row in sorted(raw.items()):
            if type(key) is not int or row.get("id") != key:
                raise ValueError(f"ID de catalogue incohérent : {name}/{key}")
            keys = FIELDS.get(name)
            item = {k:row[k] for k in keys if k in row} if keys else dict(row)
            for field,display in (("nameId","nom"),("descriptionId","description")):
                if type(item.get(field)) is int and item[field]>0:
                    item[display]=translations.get(str(item[field]))
                    if field=="nameId" and not item[display]:
                        missing_names.append((name,key,item[field]))
            table[key]=item

    missing = defaultdict(list)

    def verify(table, row, attr, target, backlink=None):
        for other in array(row,attr):
            record=result[target].get(other)
            if record is None or (backlink is not None and record.get(backlink)!=row["id"]):
                missing[(table,attr,target)].append((row["id"],other))

    def observed(expr):
        q, a = set(),set()
        for code,i,_,j in MENTIONS.findall(expr or ""):
            if code:
                q.add(int(i))
            else:
                a.add(int(j))
        return sorted(q),sorted(a)

    reverse_achievements = defaultdict(list)
    mentions_by_quest = {}
    for q,r in result["quests"].items():
        verify("quests",r,"stepIds","queststeps","questId")
        qrefs, arefs = observed(r.get("startCriterion"))
        mentions_by_quest[q]=dict(quêtes_mentionnées=qrefs,succès_mentionnés=arefs)
    for r in result["queststeps"].values():
        verify("queststeps",r,"objectiveIds","questobjectives","stepId")
        verify("queststeps",r,"rewardsIds","queststeprewards","stepId")
    for a,r in result["achievements"].items():
        verify("achievements",r,"objectiveIds","achievementobjectives","achievementId")
        verify("achievements",r,"rewardIds","achievementrewards","achievementId")
        for oid in array(r,"objectiveIds"):
            o=result["achievementobjectives"].get(oid)
            if o is None or o.get("achievementId")!=a:
                continue
            qrefs,_=observed(o.get("criterion"))
            for q in qrefs:
                reverse_achievements[q].append((a,oid))

    # A pure quest success is distinguished from those requiring another
    # system (combat/dungeon condition, crafting, achievements OR, PvP...).
    # All records still stay in the catalogue, including unparsed criteria.
    pure = {}
    blockers = {}
    actual_missing = [(a,o) for a,o in missing.get(("achievements","objectiveIds","achievementobjectives"),())
                      if o not in result["achievementobjectives"]]
    supplementation=run_path(str(Path(__file__).with_name("completer-objectifs-succes.py")))["recover"]
    recovered, unresolved=supplementation(result,actual_missing)
    broken_objectives = {a for a,_ in missing.get(("achievements","objectiveIds","achievementobjectives"),())}
    broken_objectives -= recovered.keys()
    def pure_achievement(a, visited):
        if a in pure:
            return set(pure[a])
        if a in blockers or a in visited or a in broken_objectives:
            return None
        if proof := recovered.get(a):
            if proof["type"]=="terminer_quête" and proof["nombre"]==1:
                q=proof["cible"][1]
                pure[a]=[q]
                reverse_achievements[q].append((a,proof["objectif"]))
                return {q}
            blockers[a]="objectif détaillé par le client, autre qu’une chaîne simple de quêtes"
            return None
        row=result["achievements"].get(a,{})
        oids=array(row,"objectiveIds")
        if not oids:
            return None
        quests = set()
        for oid in oids:
            raw=result["achievementobjectives"][oid].get("criterion") or ""
            atoms, disjunction=required(raw)
            if disjunction or not atoms:
                blockers[a]="alternatives ou objectif non interprété"
                return None
            for t in atoms:
                if m:=COMPLETE.fullmatch(t):
                    q=int(m[1] or m[2])
                    if q not in result["quests"]:
                        blockers[a]="quête absente des données client"
                        return None
                    quests.add(q)
                elif m:=SUCCESS.fullmatch(t):
                    expanded=pure_achievement(int(m[1]),visited|{a})
                    if not expanded:
                        blockers[a]="succès dépendant non réductible à des quêtes"
                        return None
                    quests.update(expanded)
                else:
                    blockers[a]="objectif autre que terminer une quête"
                    return None
        pure[a]=sorted(quests)
        return quests

    for a in result["achievements"]:
        if pure_achievement(a,set()) is None:
            blockers.setdefault(a,"objectifs sans lien exploitable")
    return dict(schema=1,source=source,tables=result,
                index=dict(critères_par_quête=mentions_by_quest,
                           succès_et_objectifs_mentionnant_la_quête=dict(sorted(reverse_achievements.items())),
                           succès_réductibles_à_des_quêtes=dict(sorted(pure.items())),
                           autres_types_ou_conditions_de_succès=dict(sorted(blockers.items())),
                           objectifs_retrouvés_par_description=recovered),
                intégrité=dict(totaux={k:len(v) for k,v in result.items()},
                               noms_non_localisés=missing_names,
                               objectifs_retrouvés_par_description=len(recovered),
                               objectifs_sans_détail_prouvé=unresolved,
                               références_natives_non_recoupées=[dict(champ=list(k),références=v)
                                                                 for k,v in sorted(missing.items()) if v]))


def report_use(knowledge, profiles, previous):
    tables=knowledge["tables"]
    pure=knowledge["index"]["succès_réductibles_à_des_quêtes"]
    coverage = {}
    for key,plan in profiles.items():
        ids={r["quete"] for r in plan["etapes"]}
        if not ids <= tables["quests"].keys():
            raise ValueError(f"Quête produite mais absente du catalogue actuel : {key}: {sorted(ids-tables['quests'].keys())}")
        coverage[key]=dict(quêtes_indexées=len(ids),succès_reliés_par_quêtes=sum(set(qs)<=ids for qs in pure.values()))
    current=set(tables["achievements"])
    old=set(previous)
    return dict(**knowledge["intégrité"],succès_absents_de_l_ancien_catalogue=sorted(current-old),
                anciens_succès_absents_du_client_épinglé=sorted(old-current),
                succès_réductibles_à_des_quêtes=len(pure),profils=coverage)

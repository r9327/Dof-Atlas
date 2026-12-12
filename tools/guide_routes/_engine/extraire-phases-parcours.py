"""Discover quests that must open before a parent quest is finished."""
from collections import defaultdict
import re

QUEST = re.compile(r"\(*Qf\s*=\s*([1-9]\d*)\)*")
ACTIVE = re.compile(r"Qa=([1-9]\d*)")
THRESHOLD = re.compile(r"Qo>([1-9]\d*)")
LEVEL = re.compile(r"PL(>=|>)(\d+)")


def active_shape(text, required):
    """Match mandatory active windows; exact completion alternatives stay separate."""
    raw = re.sub(r"\s+", "", text or "")
    done = None
    if alternative := re.fullmatch(r"\(([^()|]+)\)\|Qf=([1-9]\d*)", raw):
        raw, p = alternative.groups()
        done = int(p)
    atoms, residual = required(raw)
    if residual:
        return None
    parent, cut, level, premium = None,None,0,False
    for atom in sorted(atoms):
        if (m := ACTIVE.fullmatch(atom)) and parent is None:
            parent = int(m[1])
        elif (m := THRESHOLD.fullmatch(atom)) and cut is None:
            cut = int(m[1])
        elif (m := LEVEL.fullmatch(atom)) and not level:
            level = int(m[2]) + (m[1] == ">")
            if not 1 <= level <= 200:
                return None
        elif atom == "PZ=1" and not premium:
            premium = True
        else:
            return None
    if parent is None or (done is not None and (done != parent or not cut)):
        return None
    return parent, cut, level, premium, done


def detect(sources, current, required, array, excluded):
    old_q = sources["quests"]
    now = current["quests"]
    windows = {}
    groups = defaultdict(list)

    def journal(quest, quests, steps):
        ids = []
        for sid in array(quests.get(quest, {}), "stepIds"):
            step = steps.get(sid, {})
            if step.get("questId") != quest:
                return []
            ids.extend((sid, oid) for oid in array(step, "objectiveIds"))
        return ids

    def permanent(q):
        return q in old_q and q in now and not (excluded(q) or old_q[q].get("isEvent") or now[q].get("isEvent"))

    for q,r in sorted(now.items()):
        text = r.get("startCriterion") or ""
        shape = active_shape(text, required)
        if not shape or not permanent(q) or text != (old_q[q].get("startCriterion") or ""):
            continue
        p,cut,level,premium,done = shape
        if not permanent(p):
            continue
        phase = dict(parent=p, après_objectif=cut, niveau=level, abonnement=premium,
                     alternative_après_rendu=done is not None, carte=None, étapes=[])
        if cut is not None:
            stable = journal(p, now, current["queststeps"])
            if stable != journal(p,old_q,sources["quest_steps"]):
                continue
            if len({oid for _,oid in stable}) != len(stable):
                continue
            hits = [i for i,(_,oid) in enumerate(stable) if oid==cut]
            if len(hits)!=1:
                continue
            i = hits[0]
            before, after = stable[:i+1], stable[i+1:]
            if not after or any(oid>cut for _,oid in before) or any(oid<=cut for _,oid in after):
                continue
            obj = current["questobjectives"].get(cut, {})
            if obj.get("stepId") != stable[i][0] or obj.get("id") != cut:
                continue
            phase["carte"] = obj.get("mapId") if obj.get("mapId") in current["mapsinformation"] else None
            phase["étapes"] = [stable[i][0],after[0][0]]
            if done is None:
                groups[p,cut].append(q)
        windows[q] = phase

    def finish_parent(q, p):
        text = now[q].get("startCriterion") or ""
        if not permanent(q) or text != (old_q[q].get("startCriterion") or ""):
            return False
        return text.strip() == f"Qf={p}"

    def strict_chain(quests, head):
        before = {}
        for q in quests:
            if not permanent(q) or now[q].get("startCriterion") != old_q[q].get("startCriterion"):
                return None
            atoms, _ = required(now[q].get("startCriterion") or "")
            before[q] = {int(m[1]) for a in atoms if (m:=QUEST.fullmatch(a)) and int(m[1]) in quests}
        path=[]
        while len(path)<len(quests):
            ready = [q for q in before if q not in path and before[q] <= set(path)]
            if len(ready)!=1:
                return None
            path.append(ready[0])
        return tuple(path) if path[0] == head else None

    success_by_quest = defaultdict(list)
    for aid,r in sorted(sources["achievements"].items()):
        obs = array(r,"objectiveIds")
        if not obs:
            continue
        qs=[]
        for o in obs:
            raw = sources["achievement_objectives"].get(o,{}).get("criterion") or ""
            atoms, residual = required(raw)
            if residual or len(atoms) != 1 or not (m:=QUEST.fullmatch(next(iter(atoms)))):
                break
            qs.append(int(m[1]))
        if len(qs)==len(obs)==len(set(qs)):
            for q in qs:
                success_by_quest[q].append((aid,set(qs)))

    branches = []
    for (p,cut),heads in sorted(groups.items()):
        if len(heads)<2:
            continue
        choices = {}
        for h in heads:
            paths=defaultdict(list)
            for aid,qs in success_by_quest[h]:
                if len(qs)<2 or {h} != qs & set(heads):
                    continue
                if path := strict_chain(qs,h):
                    paths[path].append(aid)
            if len(paths)!=1:
                break
            choices[h]=next(iter(paths.items()))
        resume = [q for q in now if finish_parent(q,p)]
        paths = [choices[h][0] for h in heads if h in choices]
        size = sum(map(len,paths))
        if (len(choices)!=len(heads) or len(resume)!=1 or
                len({q for path in paths for q in path})!=size or
                {p,resume[0]} & {q for path in paths for q in path}):
            continue
        branches.append(dict(parent=p, après_objectif=cut, reprise=resume[0],
                             branches=paths, succès=[choices[h][1] for h in heads]))
    return dict(fenêtres=windows, groupes_recoupés=branches)


def opening_note(group, current, fr):
    """Render a pause only when the exact native journal objective has a name."""
    p = current["quests"].get(group["parent"], {})
    o = current["questobjectives"].get(group["après_objectif"], {})
    name = fr.get(str(p.get("nameId")), "")
    label = fr.get(str(o.get("parameters",{}).get("parameter0")), "") if o.get("typeId") == 0 else ""
    if not name or not label or any(c in label for c in "{}<>\r\n"):
        return None
    size = sum(map(len,group["branches"]))
    return (f"Après l’objectif « {label} », garde « {name} » active. "
            f"Fais les {size} fiches des {len(group['branches'])} branches avant de reprendre cette quête.")

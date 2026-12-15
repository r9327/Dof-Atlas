"""Find quest families from pinned native reward data; never select by quest ID."""
from collections import defaultdict
import heapq
import re

QUEST = re.compile(r"Qf\s*=\s*([1-9]\d*)|QF\s*>\s*([1-9]\d*)\s*,\s*0")
SUCCESS = re.compile(r"OA\s*=\s*([1-9]\d*)")
ACTIVE = re.compile(r"Qa\s*=\s*([1-9]\d*)")


def array(row, field):
    values = row.get(field, ())
    if isinstance(values, dict):
        values = values.get("Array", ())
    if not isinstance(values, (tuple, list)):
        raise ValueError(f"Champ de tableau natif invalide : {field}")
    return values


def required(expression):
    """Common mandatory atoms and residual OR expressions, not a chosen branch."""
    def parse(text, depth=0):
        text = text.strip()
        if not text or depth > 64:
            raise ValueError("Critère vide ou trop profond")
        opened, bare, whole = 0, {"|": [], "&": []}, text.startswith("(")
        for i, char in enumerate(text):
            if char == "(":
                opened += 1
            elif char == ")":
                opened -= 1
                if opened < 0:
                    raise ValueError("Critère mal parenthésé")
                if opened == 0 and i + 1 != len(text):
                    whole = False
            elif opened == 0 and char in bare:
                bare[char].append(i)
        if opened:
            raise ValueError("Critère mal parenthésé")
        for op, boundaries in bare.items():
            if boundaries:
                marks = [-1, *boundaries, len(text)]
                terms = [parse(text[a+1:b], depth + 1) for a, b in zip(marks, marks[1:])]
                if op == "|":
                    return set.intersection(*(a for a, _ in terms)), {text}
                return set().union(*(a for a, _ in terms)), set().union(*(b for _, b in terms))
        if whole and text.endswith(")"):
            return parse(text[1:-1], depth + 1)
        return {text}, set()
    if not expression.strip():
        return set(), set()
    try:
        return parse(expression)
    except ValueError:
        return set(), {expression}


def discover(guides, tables, current, *, excluded):
    quests, steps, q_rewards, successes, objectives, a_rewards, items = (
        tables[k] for k in ("quests", "quest_steps", "quest_step_rewards",
                            "achievements", "achievement_objectives", "achievement_rewards", "items"))
    declared = defaultdict(list)
    for name, g in sorted(guides.items()):
        if type(item := g.get("reward_item_id")) is int and item > 0:
            declared[item].append(name)
    # Infer candidate categories from agreement between specialized guides and
    # both native snapshots. An item type is not proof of a quest acquisition.
    categories = {
        old.get("typeId") for i in declared
        if (old := items.get(i)) and type(old.get("typeId")) is int
        and current["items"].get(i, {}).get("typeId") == old["typeId"]
    }
    wanted = set(declared) | {i for i, r in items.items() if r.get("typeId") in categories
                             and current["items"].get(i, {}).get("typeId") == r["typeId"]}
    producers = defaultdict(set)
    for q, row in quests.items():
        for sid in array(row, "stepIds"):
            step = steps.get(sid, {})
            if step.get("questId") != q:
                continue
            for rid in array(step, "rewardsIds"):
                reward = q_rewards.get(rid, {})
                if reward.get("stepId") != sid:
                    continue
                for entry in array(reward, "itemsReward"):
                    pair = array(entry, "values")
                    if len(pair) == 2 and type(pair[1]) is int and pair[1] > 0 and pair[0] in wanted:
                        producers[pair[0]].add(("quête", q, sid, rid, pair[1]))
    for aid, row in successes.items():
        for rid in array(row, "rewardIds"):
            reward = a_rewards.get(rid, {})
            if reward.get("achievementId") != aid:
                continue
            pairs = zip(array(reward, "itemsReward"), array(reward, "itemsQuantityReward"), strict=True)
            for item, amount in pairs:
                if item in wanted and type(amount) is int and amount > 0:
                    producers[item].add(("succès", aid, 0, rid, amount))

    def family(source):
        kind, root, sid, rid, qty = source
        done, visiting, order, issues, events, phases, gates = set(), set(), [], set(), set(), set(), set()
        requires = defaultdict(set)

        def scan(expression, owner):
            atoms, alternatives = required(expression)
            gates.update((owner, term) for term in alternatives)
            for term in sorted(atoms):
                if m := QUEST.fullmatch(term):
                    p = int(m[1] or m[2])
                    requires[owner].add(("quête", p))
                    visit("quête", p)
                elif m := SUCCESS.fullmatch(term):
                    requires[owner].add(("succès", int(m[1])))
                    visit("succès", int(m[1]))
                elif m := ACTIVE.fullmatch(term):
                    phases.add((owner, int(m[1])))
                else:
                    # Includes min/max level, items, access flags, counters and
                    # conditions whose semantics need a dedicated validator.
                    gates.add((owner, term))

        def visit(kind, i):
            k = (kind, i)
            if k in done:
                return
            if k in visiting:
                issues.add(("cycle", *k))
                return
            visiting.add(k)
            if kind == "quête":
                old, now = quests.get(i), current["quests"].get(i)
                if old is None or now is None:
                    issues.add(("quête absente d’une source", *k))
                else:
                    if old.get("isEvent") or now.get("isEvent") or excluded(i):
                        events.add(i)
                    criterion = old.get("startCriterion") or ""
                    if (now.get("startCriterion") or "") != criterion:
                        issues.add(("critère différent entre versions", *k))
                    else:
                        scan(criterion, k)
                    order.append(i)
            else:
                ids = array(successes.get(i, {}), "objectiveIds")
                if not ids:
                    issues.add(("succès sans objectifs prouvés", *k))
                for oid in ids:
                    test = objectives.get(oid, {}).get("criterion")
                    if not test:
                        issues.add(("objectif non résolu", *k, oid))
                    else:
                        scan(test, k)
            visiting.remove(k)
            done.add(k)

        visit(kind, root)
        if kind == "quête":
            now = current["queststeps"].get(sid, {})
            if (now.get("questId") != root or rid not in array(now, "rewardsIds")
                    or sid not in array(current["quests"].get(root, {}), "stepIds")):
                issues.add(("étape ou récompense non recoupée", kind, root, sid))
            reward = q_rewards[rid]
            for field in ("levelMin", "levelMax"):
                limit = reward.get(field, -1)
                if type(limit) is not int or limit >= 0:
                    gates.add(((kind, root), f"{field}={limit} (récompense)"))
        else:
            scan(a_rewards[rid].get("criterions") or "", (kind, root))
        def quest_front(k, processed):
            for dependency in requires[k]:
                if dependency[0] == "quête":
                    yield dependency[1]
                elif dependency not in processed:
                    yield from quest_front(dependency, processed | {dependency})

        edges = {(p, q) for q in order for p in quest_front(("quête", q), set())}
        # Break unconstrained ties deterministically, without claiming their
        # order is a game condition. A cycle is always flagged, never forced.
        waiting = {q:set() for q in order}
        following = defaultdict(set)
        for p,q in edges:
            if p in waiting:
                waiting[q].add(p)
                following[p].add(q)
        heap = [q for q, prereqs in waiting.items() if not prereqs]
        heapq.heapify(heap)
        result = []
        while heap:
            q = heapq.heappop(heap)
            result.append(q)
            for successor in following[q]:
                waiting[successor].remove(q)
                if not waiting[successor]:
                    heapq.heappush(heap, successor)
        if len(result) != len(order):
            issues.add(("cycle d’ordre", kind, root))
        return dict(type=kind,racine=root,étape=sid or None,récompense_native=rid,quantité=qty,
                    quêtes=result if len(result) == len(order) else order,succès=sorted(i for k,i in done if k=="succès"),
                    prérequis_directs=sorted(edges),phases_actives=sorted(phases),
                    conditions=sorted(gates),événements_exclus=sorted(events),sources_à_revoir=sorted(issues),
                    preuve_objet="récompense de la version épinglée, pas un drop probabiliste")

    return {i: dict(guides=declared.get(i, []),type_objet=items.get(i, {}).get("typeId"),
                    voies=[family(s) for s in sorted(producers[i])] ) for i in sorted(wanted)}


def linked_dungeon_rewards(discovery, data, bosses):
    """An active quest, an item granted by the dungeon boss, and its journal turn-in."""
    by_quest = defaultdict(list)
    for item, info in discovery.items():
        for way in info["voies"]:
            if way["type"] == "quête" and not way["événements_exclus"] and not way["sources_à_revoir"]:
                by_quest[way["racine"]].append((item, way))
    matches = []
    for boss in bosses:
        for drop in data["monsters"].get(boss, {}).get("drops", []):
            atoms, _ = required(drop.get("criterions") or "")
            for term in sorted(atoms):
                if not (active := ACTIVE.fullmatch(term)):
                    continue
                q = int(active[1])
                for item, way in by_quest[q]:
                    obj = [data["questobjectives"].get(i, {})
                           for s in array(data["quests"][q], "stepIds")
                           for i in array(data["queststeps"][s], "objectiveIds")]
                    turn_ins = [o["parameters"] for o in obj
                                if o.get("typeId") == 3 and o["parameters"].get("parameter1") == drop["objectId"]]
                    if len(turn_ins) == 1:
                        matches.append((item, way, boss, drop, turn_ins[0]))
    return matches


def direct_routes(discovery, data, fr, extract_action_chain, extract_endpoints):
    """Seed complete simple reward chains and locate their handoffs from map IDs."""
    import unicodedata

    accepted = {}
    diagnostics = {}
    for item, found in discovery.items():
        ways = found["voies"]
        if found["guides"] or len(ways) != 1 or ways[0]["type"] != "quête":
            continue
        w = ways[0]
        if w["événements_exclus"] or w["sources_à_revoir"] or w["phases_actives"] or w["succès"]:
            diagnostics[item] = "conditions ou prérequis encore à résoudre"
            continue
        if any(not (test == "BT=1" or re.fullmatch(r"PL\s*(?:>=|>)\s*\d+",test))
               for _, test in w["conditions"]):
            diagnostics[item] = "conditions non modélisées"
            continue
        qids = w["quêtes"]
        if not qids or w["racine"] != qids[-1] or w["étape"] != array(data["quests"][qids[-1]],"stepIds")[-1]:
            diagnostics[item] = "récompense non confirmée en fin de chaîne"
            continue
        points = {}
        for q in qids:
            start, end = extract_endpoints(data, q)
            if not start or not end:
                break
            try:
                pickup, objectives = extract_action_chain(data, q)
            except ValueError:
                break
            if pickup != start:
                break
            points[q] = dict(prise=start,rendu=end,
                étapes=[dict(objectif=o["id"], étape=o["stepId"], carte=o["mapId"]) for o in objectives])
        if len(points) != len(qids):
            diagnostics[item] = "départ, action ou rendu sans carte prouvée"
            continue
        name = fr.get(str(data["items"][item]["nameId"]))
        key = re.sub(r"[^a-z0-9]+","_",unicodedata.normalize("NFKD",name or "")
                     .encode("ascii","ignore").decode().lower()).strip("_")
        if not key:
            diagnostics[item] = "nom d’objet non résolu"
            continue
        if key in accepted:
            raise ValueError(f"Nom de récompense ambigu : {key}")
        handoffs = [{"avant":p,"suite":q,"carte":points[q]["prise"][0],"pnj":points[q]["prise"][1]}
                    for p,q in w["prérequis_directs"] if points[p]["rendu"] == points[q]["prise"]]
        accepted[key] = dict(titre=name,objet=item,racine=w["racine"],quêtes=qids,prérequis=w["prérequis_directs"],
                             points=points,passages_même_pnj=handoffs)
    return accepted, diagnostics


def mark_handoffs(plan, direct, data):
    """Do not tell a character to accept an out-of-level or undisplayed quest."""
    cards = {r["quete"]:(i,r) for i,r in enumerate(plan["etapes"])}
    marked = []
    for family in direct.values():
        for h in family["passages_même_pnj"]:
            p,q=h["avant"],h["suite"]
            if p not in cards or q not in cards or cards[p][0] >= cards[q][0]:
                continue
            start=cards[p][1]
            target=cards[q][1]
            title=target["nom"]
            if not title:
                continue
            raw=data["quests"][q]["startCriterion"] or ""
            atoms, _ = required(raw)
            levels = [(int(m[2]) + (m[1]==">")) for atom in atoms
                      if (m:=re.fullmatch(r"PL\s*(>=|>)\s*(\d+)",atom))]
            hint = f" si tu es au moins niveau {max(levels)}" if levels else ""
            if "BT=1" in atoms:
                hint += " et si le PNJ la propose" if hint else " si le PNJ la propose"
            xy=data["mapsinformation"][h["carte"]]
            if not all(type(xy.get(key)) is int and abs(xy[key])<=1000 for key in ("posX","posY")):
                continue
            start["actions_locales"].append(
                f"Au même PNJ [{xy['posX']}, {xy['posY']}] : prends « {title} »{hint} avant de partir.")
            marked.append(h)
    return marked

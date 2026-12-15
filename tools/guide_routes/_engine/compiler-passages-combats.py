"""Generate conditional one-fight plans without treating a candidate as progress."""
import re
from collections import Counter

QF=re.compile(r"Qf\s*=\s*([1-9]\d*)")
PL=re.compile(r"PL\s*(>=|>)\s*(\d+)")


def launch(text):
    """Only level/subscription and mandatory completed quests."""
    parents=set()
    level=1
    paid=False
    for atom in (text or "BT=1").split("&"):
        atom=atom.strip()
        if m:=QF.fullmatch(atom):
            parents.add(int(m[1]))
        elif m:=PL.fullmatch(atom):
            level=max(level,int(m[2])+(m[1]==">"))
        elif atom=="PZ=1":
            paid=True
        elif atom!="BT=1":
            return None
    return (parents,level,paid) if level<=200 else None


def group_dungeon_pairs(pairs):
    """Retain every pair; add a triple only when all three pair proofs agree."""
    from itertools import combinations
    from collections import defaultdict

    by_room = defaultdict(dict)
    ambiguous = set()
    for p in pairs:
        members = p['quêtes']
        if len(members) != 2 or members[0]['quête'] == members[1]['quête']:
            raise ValueError('Paire de donjon invalide')
        room = (p['donjon'], p['carte_boss'], p['monstre'])
        edge = tuple(sorted(e['objectif_partagé'] for e in members))
        if len(set(edge)) != 2:
            raise ValueError('Objectif de combat dupliqué')
        if edge in by_room[room] and by_room[room][edge] != p:
            ambiguous.add(room)
        by_room[room][edge] = p
    triples = []
    for room, edges in sorted(by_room.items()):
        goals = sorted({o for edge in edges for o in edge})
        # Never explode the search on an unexpectedly dense catalogue.
        if room in ambiguous or len(goals) > 12:
            continue
        for ids in combinations(goals, 3):
            witnesses = [edges.get(edge) for edge in combinations(ids, 2)]
            if not all(witnesses):
                continue
            first = witnesses[0]
            same = ('donjon', 'titre', 'boss', 'monstre', 'carte_entrée',
                    'position_entrée', 'carte_boss', 'clés', 'trousseau_autorisé')
            if (any(p[k] != first[k] for p in witnesses[1:] for k in same)
                    or any(p.get("carte_sortie_recoupée")!=first.get("carte_sortie_recoupée")
                           for p in witnesses[1:])):
                continue
            members = {}
            consistent = True
            for p in witnesses:
                for e in p['quêtes']:
                    oid = e['objectif_partagé']
                    if oid in members and members[oid] != e:
                        consistent = False
                    members[oid] = e
            ordered = sorted(members.values(), key=lambda e: (e['prise'], e['quête']))
            if (not consistent or len(ordered) != 3 or len({e['quête'] for e in ordered}) != 3
                    or any(e['carte_de_prise'] != first['carte_entrée'] for e in ordered[1:])
                    or any(e.get('préparatifs_sur_prise') for e in ordered)
                    or any(e['prérequis'] and set(e['prérequis']) & {v['quête'] for v in ordered} for e in ordered)):
                continue
            triples.append(first | dict(quêtes=ordered,
                                        niveau_requis=max(p['niveau_requis'] for p in witnesses),
                                        quantité_un_combat=max(p['quantité_un_combat'] for p in witnesses),
                                        combats_distincts=3))
    return [*pairs, *triples]


def select_dungeon_groups(options):
    """Maximise conditional shared fights; no quest can belong to two groups.

    Search each small connected component exactly; use deterministic bounded
    greedy selection only for components above twelve distinct quests.
    Options are (quest ids, span, payload), already validated for rendering.
    """
    from functools import lru_cache

    entries = []
    for qs, span, payload in options:
        qs = frozenset(qs)
        if not 2 <= len(qs) <= 3 or type(span) is not int or span < 1:
            raise ValueError('Groupe de donjon invalide')
        entries.append((qs, span, payload))
    remaining = set(range(len(entries)))
    selected, fallbacks = [], 0
    while remaining:
        seed = min(remaining)
        group, members = {seed}, set(entries[seed][0])
        while True:
            linked = {i for i in remaining - group if entries[i][0] & members}
            if not linked:
                break
            group.update(linked)
            for i in linked:
                members.update(entries[i][0])
        remaining.difference_update(group)
        if len(members) > 12:
            fallbacks += 1
            used = set()
            for i in sorted(group, key=lambda i: (-len(entries[i][0]), entries[i][1], i)):
                if not entries[i][0] & used:
                    selected.append(i)
                    used.update(entries[i][0])
            continue
        bits = {q: 1 << n for n, q in enumerate(sorted(members))}
        masks = {i: sum(bits[q] for q in entries[i][0]) for i in group}
        by_bit = {bit: sorted(i for i, mask in masks.items() if mask & bit)
                  for bit in bits.values()}

        @lru_cache(maxsize=None)
        def visit(available):
            if not available:
                return (0, 0, ())
            bit = available & -available
            best = visit(available ^ bit)
            for i in by_bit[bit]:
                mask = masks[i]
                if mask & available != mask:
                    continue
                score, cost, picked = visit(available ^ mask)
                candidate = (score + len(entries[i][0]) - 1,
                             cost - entries[i][1], tuple(sorted((i, *picked))))
                if candidate[:2] > best[:2] or (candidate[:2] == best[:2] and candidate[2] < best[2]):
                    best = candidate
            return best

        selected.extend(visit(sum(bits.values()))[2])
    return [entries[i][2] for i in sorted(selected)], fallbacks


def pickup_path(first, later, entrance, cardinal_route=None, interiors=()):
    """Prove an exterior pickup adds no map changes in the known subgraph."""
    if not all(type(mid) is int and mid>0 for mid in (first,later,entrance)):
        return None
    if later==entrance:
        return []
    if first in interiors or later in interiors:
        return None
    if first==later:
        return [first]  # Same exact map; no claim about the route to the dungeon.
    if cardinal_route is None:
        return None
    direct=cardinal_route(first,entrance)
    prefix=cardinal_route(first,later)
    suffix=cardinal_route(later,entrance)
    if not all((direct,prefix,suffix)):
        return None
    if any(path[0]!=a or path[-1]!=b for path,a,b in (
            (direct,first,entrance),(prefix,first,later),(suffix,later,entrance))):
        return None
    joined=prefix+suffix[1:]
    if (len(joined)!=len(direct) or len(set(joined))!=len(joined)
            or any(mid in interiors for mid in joined[:-1])):
        return None
    return joined


def preparation_anchors(records, ids, pickup, entrance, interiors=()):
    """Only the pickup map followed by the entrance, never another visit."""
    anchors=[]
    seen=set()
    reached_entrance=pickup==entrance
    for oid in ids:
        row=records.get(oid,{})
        mid,title=row.get("carte"),row.get("titre")
        if (type(oid) is not int or oid<=0 or oid in seen
                or type(mid) is not int or mid<=0
                or row.get("genre") not in {"dialogue","discover"}
                or not isinstance(title,str) or not title.strip()):
            return None
        if mid==entrance:
            reached_entrance=True
        elif reached_entrance or mid!=pickup or mid in interiors:
            return None
        seen.add(oid)
        anchors.append(dict(objectif=oid,carte=mid,genre=row["genre"],action=title))
    return anchors


def build(native, baseline, compiled, candidates, profile, array, fr, *, cardinal_route=None):
    rows=profile["etapes"]
    rank={r["quete"]:i+1 for i,r in enumerate(rows)}
    cards={r["quete"]:r for r in rows}
    checked=[]
    blocked=Counter()
    qtable=native["quests"]; old=baseline["quests"]
    interiors={m for d in native["dungeons"].values() for m in array(d,"mapIds")}
    def name(kind,id_):
        return fr.get(str(native[kind].get(id_,{}).get("nameId")))
    def coords(mid):
        row=native["mapsinformation"].get(mid,{})
        x,y=row.get("posX"),row.get("posY")
        return [x,y] if all(type(z) is int and abs(z)<=1000 for z in (x,y)) else None

    ordered=sorted((c for c in candidates if profile["profil"] in c["profils"]),
                   key=lambda a:max(rank[o["quête"]] for o in a["objectifs"]))
    for fight in ordered:
        if fight["idole"] or any(o.get("altération") is not None for o in fight["objectifs"]):
            blocked["activation de l’idole non prouvée avant le combat"]+=1
            continue
        if fight.get("quantité_un_combat")!=1:
            blocked["quantité de boss en un combat non prouvée"]+=1
            continue
        di=fight["donjon"]
        dungeon=native["dungeons"].get(di,{})
        old_d=baseline["dungeons"].get(di,{})
        entrance=dungeon.get("entranceMapId")
        keys=array(dungeon,"requiredObjects")
        boss=name("monsters",fight["monstre"])
        title=name("dungeons",di)
        floor=dungeon.get("minLevel")
        if (not title or not boss or type(floor) is not int or not 1<=floor<=200 or not coords(entrance)
                or entrance!=old_d.get("entranceMapId") or floor!=old_d.get("minLevel")
                or not keys or keys!=array(old_d,"requiredObjects")
                or fight["carte"] not in array(old_d,"mapIds")
                or fight["monstre"] not in array(old_d,"bosses")
                or fight["carte"] not in array(dungeon,"mapIds")
                or fight["monstre"] not in array(dungeon,"bosses")
                or sum(fight["carte"] in array(row,"mapIds") for row in native["dungeons"].values())!=1
                or dungeon.get("availableOnKeyring")!=old_d.get("availableOnKeyring")):
            blocked["accès au donjon ou clé non recoupé"]+=1
            continue
        requirement=[dict(id=k["id"],quantité=k["quantity"],nom=name("items",k["id"])) for k in keys]
        if any(not k["nom"] or type(k["quantité"]) is not int or k["quantité"]<=0 for k in requirement):
            blocked["clé non identifiée"]+=1
            continue
        pair=sorted(fight["objectifs"],key=lambda a:rank[a["quête"]])
        first=pair[0]["quête"]
        evidence=[]
        category=None
        for spec in pair:
            q,oid=spec["quête"],spec["objectif"]
            row,base=qtable.get(q,{}),old.get(q,{})
            raw=row.get("startCriterion") or ""
            gates=launch(raw)
            if (raw!=(base.get("startCriterion") or "") or not gates or not base
                    or any(r.get("isEvent") or r.get("repeatType") for r in (row,base))
                    or any(cards[q].get(k) for k in ("bloc_actif","pause_de_journal","choix_branche_terminer"))
                    or any(launch(v) is None for v in cards[q].get("conditions_a_verifier",()))):
                category="condition de lancement non simulée"
                break
            parents,minimum,paid=gates
            parents=parents | set(cards[q].get("prerequis",())) | set(cards[q].get("ordre_avant",()))
            for rule in cards[q].get("conditions_a_verifier",()):
                refs,level,subscription=launch(rule)
                parents |= refs
                minimum=max(minimum,level)
                paid=paid or subscription
            floor_card=cards[q].get("niveau_requis")
            if floor_card is not None and (type(floor_card) is not int or not 1<=floor_card<=200):
                category="niveau éditorial non recoupé"
                break
            minimum=max(minimum,floor_card or 1)
            if any(parent not in rank or rank[parent]>=rank[first] for parent in parents):
                category="prérequis pas tous placés avant le premier passage"
                break
            start=array(row,"startPosition")
            if len(start)!=1 or start!=array(base,"startPosition"):
                category="prise de quête non recoupée"
                break
            mid,npc=start[0].get("mapId"),start[0].get("npcId")
            who=name("npcs",npc)
            if type(npc) is not int or npc<=0 or not who or not coords(mid):
                category="prise de quête non localisée"
                break
            journal=compiled["quêtes"].get(q,{})
            ids=journal.get("objectifs",[])
            if not journal.get("journal_relié") or ids.count(oid)!=1 or ids[-1]==oid:
                category="journal ou sortie de combat non établie"
                break
            head=ids.index(oid)
            found=compiled["objectifs_expliqués"]
            objective=found.get(oid,{})
            target=objective.get("entités",{})
            if (objective.get("genre")!="combat" or objective.get("carte")!=fight["carte"]
                    or target.get("monstre")!=fight["monstre"] or target.get("donjon") is not True
                    or target.get("un_seul_combat") is not True or type(target.get("quantite")) is not int
                    or target["quantite"]!=1 or any(target.get(k) for k in ("consigne","altération","idole"))):
                category="objectif de combat partagé non recoupé"
                break
            preparations=preparation_anchors(found,ids[:head],mid,entrance,interiors)
            if preparations is None:
                category="une action préalable demande une autre visite"
                break
            old_steps=array(base,"stepIds")
            old_ids=[o for step in old_steps for o in array(baseline["quest_steps"].get(step,{}),"objectiveIds")]
            if (old_ids!=ids or any(not native["questobjectives"].get(i)
                                  or native["questobjectives"][i].get("id")!=i
                                  or native["questobjectives"][i]!=baseline["quest_objectives"].get(i)
                                  or i not in found for i in ids)):
                category="ordre des objectifs non recoupé entre versions"
                break
            member=dict(quête=q,titre=cards[q]["nom"],prise=rank[q],
                                 carte_de_prise=mid,position=coords(mid),pnj=who,pnj_de_prise=npc,
                                 lancement_minimum=minimum,abonnement=paid,prérequis=sorted(parents),
                                 objectif_partagé=oid,
                                 avant=[x["action"] for x in preparations],
                                 après=[dict(objectif=x,carte=found[x]["carte"],action=found[x]["titre"])
                                        for x in ids[head+1:]])
            if any(x["carte"]!=entrance for x in preparations):
                member["préparatifs_sur_prise"]=preparations
            evidence.append(member)
        if category:
            blocked[category]+=1
            continue
        path=pickup_path(evidence[0]["carte_de_prise"],evidence[1]["carte_de_prise"],
                         entrance,cardinal_route,interiors)
        if path is None:
            blocked["prise extérieure sans trajet cardinal commun recoupé"]+=1
            continue
        proposal=dict(documenté_sans_jeu=True,donjon=di,titre=title,boss=boss,monstre=fight["monstre"],
                     quantité_un_combat=fight["quantité_un_combat"],
                     carte_entrée=entrance,position_entrée=coords(entrance),carte_boss=fight["carte"],
                     niveau_requis=max(floor,*(e["lancement_minimum"] for e in evidence)),
                     clés=requirement,trousseau_autorisé=dungeon.get("availableOnKeyring")==1,
                     quêtes=evidence,combats_distincts=2,combats_planifiés_si_conditions_remplies=1)
        if path:
            proposal["trajet_de_prise"]=path
        exit_map=dungeon.get("exitMapId")
        if (type(exit_map) is int and exit_map>0 and exit_map==old_d.get("exitMapId")
                and exit_map not in interiors and coords(exit_map) is not None):
            proposal["carte_sortie_recoupée"]=exit_map
        checked.append(proposal)
    alternatives=group_dungeon_pairs(checked)
    enc,fallbacks=select_dungeon_groups([
        ({e["quête"] for e in p["quêtes"]},p["quêtes"][-1]["prise"]-p["quêtes"][0]["prise"],p)
        for p in alternatives])
    return dict(plans=enc,alternatives=alternatives,composantes_heuristiques=fallbacks,
                non_regroupés=dict(sorted(blocked.items())))


def render(profile,proposals):
    """Visible preview, never remove a base objective or imply game validation."""
    cards={r["quete"]:r for r in profile["etapes"]}
    for p in proposals:
        if p.get("trajet_de_prise") or any(e.get("préparatifs_sur_prise") for e in p["quêtes"]):
            raise ValueError("Prise ou préparation extérieure hors rendu historique")
        if p.get("carte_sortie_recoupée") and any(
                e.get("après") and e["après"][0]["carte"]==p["carte_sortie_recoupée"] for e in p["quêtes"]):
            raise ValueError("Objectif après sortie hors rendu historique")
        first,*others=p["quêtes"]
        later=others[0]
        x,y=p["position_entrée"]
        keys=", ".join(f"{r['quantité']} × {r['nom']}" for r in p["clés"])
        ticket=f"{keys} (ou trousseau s’il est disponible)" if p["trousseau_autorisé"] else keys
        paid=" • Abonnement requis." if any(v["abonnement"] for v in p["quêtes"]) else ""
        leading=(f"Passage partagé possible : après avoir pris « {first['titre']} », lance aussi « {later['titre']} » "
                 f"auprès de {later['pnj']} [{x}, {y}], à l’entrée de {p['titre']}. "
                 f"Niveau {p['niveau_requis']} minimum, accès ouvert et {ticket}.{paid} "
                 f"Si les deux objectifs sont actifs, bats {p['boss']} une seule fois, puis fais les suites de chaque quête.")
        callback=(f"Passage partagé possible : si tu as déjà validé le combat ici avec « {first['titre']} », "
                  f"ne refais pas {p['boss']} ; poursuis les objectifs restants de cette quête.")
        if len(others)>1:
            names=" ; ".join(f"« {v['titre']} » auprès de {v['pnj']}" for v in others)
            leading=(f"Passage partagé possible : prends aussi {names} [{x}, {y}], à l’entrée de {p['titre']}. "
                     f"Niveau {p['niveau_requis']} minimum, accès ouvert et {ticket}.{paid} "
                     "Si les trois objectifs sont actifs, fais le combat commun ; vérifie les trois journaux, "
                     "puis termine chaque suite. Sinon conserve les passages prévus.")
        for q,line in [(first["quête"],leading),*((v["quête"],callback) for v in others)]:
            card=cards[q]
            if len(card["actions_locales"])>=850 or len(line)>1000:
                raise ValueError(f"Indication de combat hors capacité du lecteur : {q}")
            card["actions_locales"].insert(0,line)
            for entry in card.get("succes_donjons",[]):
                entry["avant"]+=1

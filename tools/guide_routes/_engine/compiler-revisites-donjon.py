"""Find avoidable second stops at a dungeon entrance without reordering cards."""
from collections import Counter, defaultdict
from pathlib import Path
import re
from runpy import run_path

PICK = run_path(str(Path(__file__).with_name("compiler-prises-au-depart.py")))
PARENT = re.compile(r"Qf=([1-9]\d*)")


def _positive(v):
    return type(v) is int and v > 0


def _start(card, geo, native):
    q = card["quete"]
    loc = geo.get(q, {})
    points = loc.get("départs", ())
    if not (loc.get("journal_relié") and loc.get("départ_unique")
            and not loc.get("événement") and not loc.get("répétable") and len(points) == 1):
        return None
    pt = points[0]
    m, npc = pt["carte"], pt["pnj"]
    if m not in native["mapsinformation"] or npc not in native["npcs"]:
        return None
    if PICK["_anchor"](card, native["npcs"][npc].get("nom", ""), tuple(pt["coordonnées"])) is None:
        return None
    return pt


def scan(plan, native, geo, terminal):
    """Prove a repeated scheduled stop, not reachability, runtime, or a new order."""
    rows = plan["etapes"]
    rank = {r["quete"]: i for i, r in enumerate(rows)}
    if len(rank) != len(rows):
        raise ValueError("ID de quête dupliqué")
    entrances = defaultdict(list)
    for d, info in native["dungeons"].items():
        if _positive(m := info.get("entranceMapId")):
            entrances[m].append((d, info))
    by_quest = geo["quêtes"]
    results = []
    for i, card in enumerate(rows):
        q = card["quete"]
        nq = native["quests"].get(q, {})
        rule = PARENT.fullmatch((nq.get("startCriterion") or "").strip())
        if nq.get("isDungeonQuest") != 1 or rule is None:
            continue
        parent = int(rule[1])
        j = rank.get(parent)
        if j is None or i <= j + 1:
            continue
        start = _start(card, by_quest, native)
        gap = _start(rows[j+1], by_quest, native)
        if not start or not gap or gap["carte"] == start["carte"]:
            continue
        mid = start["carte"]
        ds = entrances.get(mid, ())
        if len(ds) != 1:
            continue
        end = terminal(by_quest.get(parent, {}), rows[j])
        if (not end or end.get("genre") != "dialogue" or end.get("pnj") != start["pnj"]
                or end.get("lieu", {}).get("carte") != mid):
            continue
        d, entry = ds[0]
        if not _positive(entry.get("minLevel")):
            continue
        required = entry.get("requiredObjects", [])
        if not isinstance(required,list) or any(
                not _positive(o.get("id")) or not _positive(o.get("quantity"))
                or o["id"] not in native["items"] for o in required):
            continue
        refs = set(card.get("prerequis", [])) | set(card.get("ordre_avant", []))
        blockers = sorted(x for x in refs if x != parent and (x not in rank or rank[x] >= j))
        # A detached advisory is safe even if a side objective protects the original order.
        protected = bool(card.get("bloc_actif") or card.get("pause_de_journal")
                         or rows[j].get("bloc_actif") or rows[j].get("pause_de_journal")
                         or card.get("conditions_a_verifier"))
        results.append(dict(
            quête=q, titre=card["nom"], préalable=parent, objectif_final=end["objectif"],
            donjon=d, pnj=start["pnj"], carte=mid, coordonnées=start["coordonnées"],
            fiches=dict(rendu=j+1, premier_arrêt_intercalé=j+2, entrée=i+1),
            carte_intercalée=gap["carte"], quête_intercalée=rows[j+1]["quete"],
            nombre_de_fiches_intercalées=i-j-1, dépendances_à_respecter=blockers,
            ordre_éditorial_protégé=protected, niveau_minimum=entry["minLevel"],
            objets_requis=required, trousseau_possible=entry.get("availableOnKeyring")==1,
            accès_en_jeu_non_vérifié=True, économies_de_marche_non_mesurées=True))
    return dict(candidats=results,
                stats=dict(Counter("contrainte_à_vérifier" if r["ordre_éditorial_protégé"]
                                   or r["dépendances_à_respecter"] else "entrée_à_proposer_si_prêt"
                                   for r in results)),
                ordre_modifié=False)

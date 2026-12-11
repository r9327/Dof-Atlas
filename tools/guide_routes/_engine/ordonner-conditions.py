"""Model quest opening separately from turning in, for review-only routes."""
from collections import defaultdict
import heapq
import re

SIMPLE_ACTIVE = re.compile(r"Qa=(\d+)")
CLASS = re.compile(r"PG=(\d+)")
MAP = re.compile(r"Pm=(\d+)")
DONE = re.compile(r"Qf=(\d+)")
# The local walkthrough of Combat de rue explicitly requires these four
# completions. A Qa predicate alone does not imply any completion dependency.
# Un sage parmi les sages can be accepted in Pandala before protection,
# but its Wabbit leg is blocked without Intrusion. Secure the remedy first
# in the proposed route; this is not a launch criterion.
# 2048 requires the Ocre in inventory (PO=7754). This route obtains
# its own Dofus instead of assuming this item is already in the inventory.
PROPOSED_GATES = {
    2193: frozenset({827}), 2048: frozenset({439}),
    # Mid-quest blockers, not acceptance criteria. The card order is kept
    # conservative so the player is not sent to a step they cannot finish.
    2079: frozenset({2085}), 2081: frozenset({2087}),
}
# Schedule 2085 at the first documented level-50 Anomalies slot.
# Schedule the Parangon quest immediately after its own chain becomes available.
VULBIS_PRIORITIES = {2085: (2062, -1), 2079: (2078, 1)}
VULBIS_NOTES = {
    2085: "Vulbis : à prendre dès le niveau 50, au zaap d’Astrub [5, -18]. Le lancement et les dialogues se font tôt ; garde les combats (recommandés 200) pour quand tu peux les passer, en groupe si besoin.",
    2078: "Vulbis : lancement possible à partir du niveau 180 après « Ce sera mieux avant ». Le niveau 200 est recommandé pour les combats.",
    2079: "Vulbis : termine « Perdu dans le temps » avant de poursuivre jusqu’à Crocuzko. Avance dès que possible jusqu’à la demande du Parangon ; attends ce point avant de faire tes donjons 200 pour le drop.",
    2086: "Vulbis : disponible à partir du niveau 180 après « Perdu dans le temps ». Enchaîne sur « Le sens du sacrifice » avant de revenir à « La Nuit-qui-rugit ».",
    2081: "Vulbis : tu peux prendre cette quête après « Cauchemar infini », mais termine « Le sens du sacrifice » avant sa partie au sanctuaire. Prépare aussi un métier Alchimiste ou Paysan niveau 200.",
}
# Two editorial checkpoints: open the first line at 80, then prioritize
# the diamond's prerequisites before the first documented level-110 outing.
VEILLEURS_OUVERTURE = (1484, 1485, 1486)
VEILLEURS_DIAMANT = (1530, 1531, 1532, 1571, 1572, 1573, 1608)
VEILLEURS_PRIORITIES = {
    **{q: (1618, index - len(VEILLEURS_OUVERTURE))
       for index, q in enumerate(VEILLEURS_OUVERTURE)},
    **{q: (1533, index - len(VEILLEURS_DIAMANT))
       for index, q in enumerate(VEILLEURS_DIAMANT)},
}
VEILLEURS_NOTES = {
    1484: "Veilleurs : commence dès le niveau 80, chez le Sergent Zlatzom [-22, -24]. Enchaîne vers Enutrosor et avance les prérequis que ton personnage peut passer avant le niveau 100.",
    1573: "Veilleurs : donne la priorité à « Traitement de choc » autour du niveau 100 pour ouvrir l’étape du diamant avant le niveau 115.",
    1608: "Veilleurs : récupère le Diamant Dimensionnel sur Malléfisk entre 100 et 114. Si tu as déjà passé 115, suis le boss indiqué dans ton journal : Fraktale (115–139), Phossile (140–164), XLII (165–189) ou Toxoliath (190–200).",
}
ROUTE_PRIORITIES = VULBIS_PRIORITIES | VEILLEURS_PRIORITIES
ROUTE_NOTES = VULBIS_NOTES | VEILLEURS_NOTES
REQUIRED_COMPLETIONS = {1979: frozenset({1980, 1981, 1982, 1983})}


def class_branches(conditions):
    """Recognize only a disjunction of PG, Pm, and optional Qf conjunctions."""
    for expr in conditions:
        if "|" not in expr or "PG=" not in expr:
            continue
        result = {}
        for branch in expr.split("|"):
            if not (branch.startswith("(") and branch.endswith(")")):
                break
            terms = branch[1:-1].split("&")
            groups = [[int(m[1]) for t in terms if (m := pattern.fullmatch(t))]
                      for pattern in (CLASS, MAP, DONE)]
            classes, maps, dones = groups
            if (len(classes) != 1 or len(maps) != 1 or len(dones) > 1
                    or sum(map(len, groups)) != len(terms) or classes[0] in result):
                break
            result[classes[0]] = (maps[0], dones[0] if dones else None)
        else:
            return result
    return {}


def active_pairs(rows):
    return {(r["quete"], int(m[1])) for r in rows
            for expr in r.get("conditions_a_verifier", []) if (m := SIMPLE_ACTIVE.fullmatch(expr))}


def topo(dependencies, priority):
    children = defaultdict(list)
    indegree = {key: len(value) for key, value in dependencies.items()}
    for key, refs in dependencies.items():
        for ref in refs:
            if ref not in indegree:
                raise ValueError(f"Prérequis de chronologie absent : {ref}")
            children[ref].append(key)
    queue = [(priority(k), k) for k, n in indegree.items() if not n]
    heapq.heapify(queue)
    result = []
    while queue:
        _, key = heapq.heappop(queue)
        result.append(key)
        for child in children[key]:
            indegree[child] -= 1
            if not indegree[child]:
                heapq.heappush(queue, (priority(child), child))
    if len(result) != len(indegree):
        raise ValueError("Cycle dans les prises/rendus : "
                         + str([key for key, n in indegree.items() if n][:25]))
    return result


def display_order(rows):
    """Reorder cards for exact class branches and confirmed quest turn-ins."""
    order = {r["quete"]: i for i, r in enumerate(rows)}
    edges = {}
    for r in rows:
        q = r["quete"]
        refs = set(r["prerequis"]) | set(r.get("ordre_avant", [])) | set(PROPOSED_GATES.get(q, ()))
        refs.update(dep for _, dep in class_branches(r["conditions_a_verifier"]).values() if dep)
        refs.update(REQUIRED_COMPLETIONS.get(q, ()))
        edges[q] = refs & order.keys()
    by_id = {r["quete"]: r for r in rows}
    def priority(q):
        anchor, offset = ROUTE_PRIORITIES.get(q, (q, 0))
        return order.get(anchor, order[q]), offset, order[q]
    return [by_id[q] for q in topo(edges, priority)]


def chronology(rows, class_id, *, required_completions=None):
    """Return a partial-evidence witness, not a gameplay walkthrough.

    Coordinates, progression conditions (e.g. Qo) and XP are not checked here.
    Optional witnessed finish-to-finish edges supplement the shared defaults.
    """
    required = dict(REQUIRED_COMPLETIONS)
    for quest, completions in (required_completions or {}).items():
        required[quest] = frozenset(required.get(quest, ())) | frozenset(completions)
    by_id = {r["quete"]: r for r in rows}
    class_only = {q: {int(m[1]) for x in r["conditions_a_verifier"] if (m := CLASS.fullmatch(x))}
                  for q, r in by_id.items()}
    selected = {q: r for q, r in by_id.items() if not class_only[q] or class_id in class_only[q]}
    order = {q: i for i, q in enumerate(selected)}
    edges = {}
    for q, r in selected.items():
        refs = set(r["prerequis"]) | set(r.get("ordre_avant", [])) | set(PROPOSED_GATES.get(q, ()))
        refs = {p for p in refs if p in selected}
        branches = class_branches(r["conditions_a_verifier"])
        if branches:
            if class_id not in branches:
                raise ValueError(f"Classe {class_id} sans branche pour {q}")
            _, prev = branches[class_id]
            if prev is not None:
                refs.add(prev)
        edges[q, "prise"] = {(p, "rendu") for p in refs}
        edges[q, "rendu"] = {(q, "prise")} | {(p, "rendu") for p in required.get(q, ())}
    for child, host in active_pairs(selected.values()):
        edges[child, "prise"].add((host, "prise"))
        edges[host, "rendu"].add((child, "prise"))
    return topo(edges, lambda k: (order[k[0]], k[1] != "prise"))

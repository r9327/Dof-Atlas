"""Find independent quest pickups at an already-planned first NPC visit."""
from collections import Counter, defaultdict
from copy import deepcopy
from functools import lru_cache
import re
import unicodedata

START = "Au même arrêt :"
XY = re.compile(r"\[\s*(-?\d+)\s*,\s*(-?\d+)\s*\]")
CUE = re.compile(r"\b(?:parl\w*|discu\w*|pren\w*|lanc\w*|demand\w*|accept\w*)\b", re.I)
TAKE = re.compile(r"\b(?:pren\w*|lanc\w*|demand\w*|accept\w*|prise|débloqu\w*)\b", re.I)


def fold(s):
    return "".join(c for c in unicodedata.normalize("NFKD", s.casefold()) if c.isascii() and c.isalnum())


def _positive(v):
    return type(v) is int and v > 0


def _guards(rule, parse, native):
    try:
        cases = parse(rule) if rule else [set()]
    except ValueError:
        return None
    if len(cases) != 1:
        return None
    quests, achievements = native["quests"], native["achievements"]
    out = dict(quêtes_requises=[], succès_requis=[], niveau=1, abonnement=False)
    for atom in sorted(cases[0]):
        if (m := re.fullmatch(r"Qf=([1-9]\d*)", atom)) and int(m[1]) in quests:
            out["quêtes_requises"].append(int(m[1]))
        elif (m := re.fullmatch(r"Sc=([1-9]\d*)", atom)) and int(m[1]) in achievements:
            out["succès_requis"].append(int(m[1]))
        elif m := re.fullmatch(r"PL(>=|>)(\d{1,3})", atom):
            out["niveau"] = max(out["niveau"], int(m[2]) + (m[1] == ">"))
        elif atom == "PZ=1":
            out["abonnement"] = True
        else:
            return None
    return out if out["niveau"] <= 200 else None


DECLARED_HEAD = re.compile(r"^Départ déclaré\s*:")
DECLARED_POINT = re.compile(r"Départ déclaré\s*:\s*([^·]+?)\s*·\s*" + XY.pattern)


def _declared(lines, name, xy):
    """Distinguish no declaration from an unverified declaration."""
    declarations = [(i, s) for i, s in enumerate(lines) if DECLARED_HEAD.match(s)]
    if not declarations:
        return False, None
    if len(declarations) != 1 or not fold(name):
        return True, None
    i, line = declarations[0]
    m = DECLARED_POINT.fullmatch(line.strip())
    if not m or fold(m[1]) != fold(name) or (int(m[2]), int(m[3])) != xy:
        return True, None
    return True, i


def _anchor(card, name, xy):
    """Prefer the native-matched structured launch over surrounding annotations."""
    lines = card["actions_locales"]
    declared, at = _declared(lines, name, xy)
    if declared:
        return at
    token = fold(name)
    if not token:
        return None
    # Without a structured launch, never scan ahead to a later return.
    for i, line in enumerate(lines[:8]):
        coords = {tuple(map(int, x)) for x in XY.findall(line)}
        if token in fold(line) and CUE.search(line) and coords == {xy}:
            return i
        if not (line.startswith(("Zone :", "Départ déclaré", "Récompense ", "Succès ", "À préparer",
                                 "Objectifs issus", "Conditions de ", "Repère ", START))
                or (coords == {xy} and XY.fullmatch(line.strip()))):
            break
    return None


def analyze(plan, native, geo, parse, *, width=9):
    rows = plan["etapes"]
    rank = {r["quete"]: i for i, r in enumerate(rows)}
    cards = {r["quete"]: r for r in rows}
    starts = defaultdict(list)
    rejected = Counter()
    @lru_cache(maxsize=None)
    def terms(q):
        return _guards(geo["quêtes"].get(q, {}).get("critère_de_prise", ""), parse, native)

    @lru_cache(maxsize=None)
    def dependencies(q):
        seen, pending = set(), [q]
        while pending:
            current = pending.pop()
            if current in seen:
                continue
            seen.add(current)
            r = cards.get(current, {})
            direct = set(r.get("prerequis", [])) | set(r.get("ordre_avant", []))
            direct |= set((terms(current) or {}).get("quêtes_requises", ()))
            pending.extend(direct - seen)
        return seen - {q}

    for q, r in cards.items():
        walk = geo["quêtes"].get(q)
        if (not walk or not walk["journal_relié"] or not walk["départ_unique"] or walk["répétable"]
                or walk["événement"] or r.get("bloc_actif") or r.get("pause_de_journal")):
            continue
        if terms(q) is None:
            rejected["condition_non_modélisée"] += 1
            continue
        place = walk["départs"][0]
        starts[place["carte"], place["pnj"]].append(q)

    groups = []
    used = set()
    for r in rows:
        for line in r["actions_locales"]:
            if not line.startswith(START):
                continue
            for title, pos in re.findall(r"« ([^»]+) » \(fiche (\d+)\)", line):
                i = int(pos)-1
                if 0 <= i < len(rows) and rows[i]["nom"] == title:
                    used.add(rows[i]["quete"])
    for (mid, pnj), qs in sorted(starts.items(), key=lambda x: rank[x[1][0]]):
        name = native["npcs"][pnj].get("nom", "")
        for i, host in enumerate(qs[:-1]):
            if host in used:
                continue
            loc = geo["quêtes"][host]["départs"][0]
            xy = tuple(loc["coordonnées"])
            src = _anchor(cards[host], name, xy)
            if src is None:
                rejected["départ_du_guide_non_confirmé"] += 1
                continue
            bundle = []
            for q in qs[i+1:]:
                if rank[q] - rank[host] > width:
                    break
                if q in used:
                    continue
                if q in dependencies(host):
                    rejected["dépendance_entre_les_prises"] += 1
                    continue
                need = dependencies(q)
                if any(rank.get(d, len(rank)) >= rank[host] for d in need):
                    rejected["préparation_non_terminée_au_premier_arrêt"] += 1
                    continue
                token = fold(cards[q]["nom"])
                if any(TAKE.search(line) and token in fold(line)
                       for earlier in rows[max(0,rank[host]-45):rank[q]]
                       for line in earlier["actions_locales"]):
                    rejected["prise_déjà_signalée"] += 1
                    continue
                if any(q in dependencies(other["quête"]) for other in bundle):
                    rejected["dépendance_entre_les_prises"] += 1
                    continue
                bundle.append(dict(quête=q, titre=cards[q]["nom"], fiche=rank[q]+1, exigences=terms(q)))
            if bundle:
                used.update(x["quête"] for x in bundle)
                groups.append(dict(ancre=host, ligne=src, carte=mid, pnj=pnj, nom_pnj=name,
                                   position=list(xy), quêtes=bundle))
    groups.sort(key=lambda g: rank[g["ancre"]])
    return groups, rejected


def project(plan, native, geo, parse):
    candidates, rejected = analyze(plan, native, geo, parse)
    out = deepcopy(plan["etapes"])
    cards = {r["quete"]: r for r in out}
    placed = []
    for group in candidates:
        c = cards[group["ancre"]]
        names = "; ".join(f"« {q['titre']} » (fiche {q['fiche']})" for q in group["quêtes"])
        x,y = group["position"]
        one = len(group["quêtes"]) == 1
        offer = "si le PNJ te la propose" if one else "si le PNJ te les propose"
        text = (f"{START} chez {group['nom_pnj']} [{x}, {y}], prends aussi {names} "
                f"{offer}. Garde les objectifs à l’étape prévue.")
        if len(text) > 1100 or len(c["actions_locales"]) >= 850:
            rejected["limite_lecteur"] += 1
            continue
        at = group["ligne"] + 1
        c["actions_locales"].insert(at, text)
        for marker in c.get("succes_donjons", []):
            if marker["avant"] >= at:
                marker["avant"] += 1
        placed.append(group | {"consigne": text})
    return out, dict(arrêts_groupés=placed, non_proposés=dict(rejected))


def ready(group, state):
    """Return only explicit available pickups that satisfy their own prerequisites."""
    if (not isinstance(state, dict) or state.get("accès_confirmé") is not True
            or not _positive(state.get("carte")) or state["carte"] != group["carte"]
            or not _positive(state.get("pnj")) or state["pnj"] != group["pnj"]):
        return []
    def ids(name):
        values = state.get(name)
        return {v for v in values if _positive(v)} if isinstance(values, (list, tuple, set, frozenset)) else set()
    level = state.get("niveau")
    finished, wins, offers = (ids(k) for k in ("quêtes_terminées", "succès", "prises_disponibles"))
    occupied = finished | ids("quêtes_actives")
    out = []
    for candidate in group["quêtes"]:
        q, g = candidate["quête"], candidate["exigences"]
        if (q in offers - occupied and set(g["quêtes_requises"]) <= finished
                and set(g["succès_requis"]) <= wins
                and (g["niveau"] == 1 or (_positive(level) and g["niveau"] <= level <= 200))
                and (not g["abonnement"] or state.get("abonné") is True)):
            out.append(q)
    return out

"""Use native coordinates as a veto, not as a substitute for an exact map."""
from collections import Counter, defaultdict
from itertools import combinations
from pathlib import Path
import re
from runpy import run_path

ROOT = Path(__file__).parent


def position(raw):
    coords = raw.get("coords", {})
    if not isinstance(coords, dict):
        return None
    xy = tuple(coords.get(k) for k in ("x", "y"))
    return xy if all(type(v) is int and abs(v)<=1000 for v in xy) else None


def compatible(raw, xy):
    """Missing/sentinel coords add no proof. A contradiction blocks inheritance."""
    native_xy = position(raw)
    return native_xy is None or native_xy == tuple(xy)


def audit_addresses(plan, n, c):
    M = run_path(str(ROOT/"recouper-dialogues-en-serie.py"))
    P = M["P"]
    witness = P["P"]["observations"](n,c)
    names = defaultdict(set)
    for i,rec in n["npcs"].items():
        if rec.get("nom"):
            names[P["norm"](rec["nom"])].add(i)
    counts, conflicts = Counter(), []
    for card in plan["etapes"]:
        q = card["quete"]
        journal = c["quêtes"].get(q,{})
        if (q not in n["quests"] or n["quests"][q].get("isEvent") or not journal.get("journal_relié")):
            continue
        lines = card["actions_locales"]
        per_actor = {}
        for oid in journal["objectifs"]:
            raw = n["questobjectives"].get(oid,{})
            if not (f := P["_fact"](n,c,q,oid)):
                continue
            counts["dialogues_sans_carte_examinés"] += 1
            xy = position(raw)
            if xy is None:
                continue
            counts["coordonnées_natives_avec_carte_absente"] += 1
            actor,name,sid = f
            elsewhere = []
            for mid,qs in witness.get(actor,{}).items():
                loc = P["P"]["pos"](n,mid)
                if loc is not None and loc != xy:
                    elsewhere.append(dict(carte=mid, coordonnées=list(loc), quêtes=sorted(qs)))
            if not elsewhere:
                continue
            counts["objectifs_avec_témoins_à_une_autre_adresse"] += 1
            # This is a conservative, separately reported subset. Seeing a
            # mismatching witness is sufficient to reject that map, but not
            # sufficient to say the source matches the journal.
            if names[P["norm"](name)] != {actor}:
                continue
            if actor not in per_actor:
                hits = set()
                for i,text in enumerate(lines):
                    if (loc := P["_match"](text,name)) is not None:
                        hits.add((i,loc))
                        continue
                    loc, body = M["_heading"](text)
                    if loc is not None and not P["UNSAFE"].search(body):
                        clause = M["PAIR"].sub("@", body)
                        actor_pattern = re.escape(P["norm"](name))
                        if re.fullmatch(r"(?:une fois [^,@]{1,100}, )?(?:on se rend|allez|rendez[ -]vous) "
                                        r"(?:a l'|a la |au |aux )[^@,:]{2,64} en @ (?:pour )?"
                                        r"parler a "+actor_pattern+r"\s*[.:]?", clause):
                            hits.add((i,loc))
                            continue
                    m = M["ACT"].fullmatch(P["norm"](text).rstrip())
                    if i and m and m[1].strip()==P["norm"](name):
                        loc, lead = M["_heading"](lines[i-1])
                        if (loc is not None and not P["UNSAFE"].search(lead) and not M["MULTI"].search(lead)
                            and (M["APPROACH"].fullmatch(lead)
                                 or re.fullmatch(r"retournez dans [a-z' -]+[. ]*",lead))):
                            hits.add((i-1,loc))
                per_actor[actor] = hits
            anchors = [i for i,loc in per_actor[actor] if loc==xy]
            if len(anchors)!=1:
                continue
            same_xy = sorted(mid for mid in witness.get(actor,{}) if P["P"]["pos"](n,mid)==xy)
            conflicts.append(dict(quête=q, étape=sid, objectif=oid, pnj=actor, acteur=name,
                                  coordonnées=list(xy), carte_du_journal=None, instruction=lines[anchors[0]],
                                  témoins_à_ne_pas_réutiliser=sorted(elsewhere,key=lambda m:m["carte"]),
                                  témoins_à_la_bonne_adresse=same_xy, accès_non_vérifié=True,
                                  carte_déduite=None, routage_automatique_autorisé=False))
    counts["écarts_confirmés_par_la_fiche_et_le_journal"] = len(conflicts)
    return dict(stats=dict(counts), contrôles=conflicts, liaisons_déduites=0)


LEVEL = re.compile(r"PL(>=|>)(\d{1,3})")
FINISHED = re.compile(r"Qf=([1-9]\d*)")


def _simple_guard(n,q,parse):
    row = n["quests"].get(q,{})
    if not row or row.get("isEvent") or row.get("repeatType"):
        return None
    text = row.get("startCriterion","")
    try:
        cases = parse(text) if text else [frozenset()]
    except ValueError:
        return None
    if len(cases)!=1:
        return None
    need, minimum = set(), 1
    for atom in cases[0]:
        if m := FINISHED.fullmatch(atom):
            p = int(m[1])
            if p==q or p not in n["quests"] or n["quests"][p].get("isEvent"):
                return None
            need.add(p)
        elif m := LEVEL.fullmatch(atom):
            minimum=max(minimum,int(m[2])+(m[1]==">"))
        else:
            return None
    return (need,minimum) if minimum<=200 else None


def pairings(plan,n,parse,*reports):
    """Record guarded opportunities separately; never change the planned order."""
    rows = {r["quete"]: r for r in plan["etapes"]}
    rank = {q:i for i,q in enumerate(rows)}
    spots = defaultdict(lambda:defaultdict(dict))
    for report in reports:
        for f in report:
            q = f["quête"]; mid = f["carte"]; actor = f["pnj"]
            if q not in rank or mid not in n["mapsinformation"] or actor not in n["npcs"]:
                continue
            if any(rows[q].get(k) for k in ("bloc_actif","pause_de_journal","choix_branche_terminer")):
                continue
            if _simple_guard(n,q,parse) is None:
                continue
            spots[mid,actor][q][f["objectif"]]=f
    pairs=[]
    for (mid,actor), groups in sorted(spots.items()):
        for a,b in combinations(sorted(groups,key=rank.__getitem__),2):
            dep_a,level_a = _simple_guard(n,a,parse)
            dep_b,level_b = _simple_guard(n,b,parse)
            deps = dep_a|dep_b
            if {a,b} & deps:  # Consuming one quest as prerequisite cannot be simultaneous.
                continue
            delayed = sorted(q for q in deps if q not in rank or rank[q]>=rank[a])
            if not delayed:
                continue
            def slim(entries):
                return [{k:f[k] for k in ("objectif","étape","nature","objet","quantité") if k in f}
                        for _,f in sorted(entries.items())]
            pairs.append(dict(carte=mid,pnj=actor,acteur=n["npcs"][actor]["nom"],
                              quêtes=[a,b], objectif_actif_requis_par_quête=[slim(groups[a]),slim(groups[b])],
                              préalables_terminés=sorted(deps), absents_au_premier_passage_du_guide=delayed,
                              niveau_min=max(level_a,level_b), autorisé_dans_l_ordre_actuel=False,
                              aucun_gain_prouvé=True))
    return dict(regroupements_non_autorisés_dans_l_ordre_actuel=pairs, ordre_modifié=False)


def ready(pair,state):
    """A player's own progress can make just one recorded action per quest eligible."""
    if (not isinstance(state,dict) or state.get("accès_confirmé") is not True
        or any(type(state.get(k)) is not int or state[k]!=pair[k] for k in ("carte","pnj"))
        or type(state.get("niveau")) is not int or state["niveau"]<pair["niveau_min"]):
        return False
    finished = state.get("quêtes_terminées")
    active = state.get("objectifs_proposés")
    inv = state.get("inventaire")
    if (not isinstance(finished,(list,tuple,set,frozenset)) or not isinstance(active,dict)
        or not isinstance(inv,dict)):
        return False
    actual = {q for q in finished if type(q) is int}
    if (not set(pair["préalables_terminés"])<=actual or bool(set(pair["quêtes"])&actual)):
        return False
    ready_choices=[]
    for q,options in zip(pair["quêtes"],pair["objectif_actif_requis_par_quête"],strict=True):
        offered = active.get(q)
        if not isinstance(offered,(list,tuple,set,frozenset)):
            return False
        options = [a for a in options if a["objectif"] in {o for o in offered if type(o)is int}]
        if len(options)!=1:
            return False
        ready_choices.extend(options)
    used, kept = Counter(), Counter()
    for f in ready_choices:
        if f.get("nature")=="donner":
            used[f["objet"]]+=f["quantité"]
        if f.get("nature")=="montrer":
            kept[f["objet"]]=max(kept[f["objet"]],f["quantité"])
    # Do not rely on an item already spent by the other action.
    need = used + kept
    return all(type(inv.get(i))is int and inv[i]>=qty for i,qty in need.items())

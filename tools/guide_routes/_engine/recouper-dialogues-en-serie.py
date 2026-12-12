"""Reconcile repeated dialogue locations without inferring which response advances them."""
from collections import Counter, defaultdict
from pathlib import Path
import re
from runpy import run_path

P = run_path(str(Path(__file__).with_name("recouper-dialogues-sans-carte.py")))
norm = P["norm"]
XY = P["XY"]
PAIR = re.compile(r"\[\s*(-?\d+)\s*,\s*(-?\d+)\s*\]")
ACT = re.compile(r"^(?:re)?parlez a ([^:]+?)\s*:\s*.+$")
APPROACH = re.compile(
    r"^(?:dirigez[ -]vous vers (?:l'|le |la |les )|(?:retournez |rendez[ -]vous |allez )"
    r"(?:a l'|a la |au |aux ))(?P<lieu>[a-z][a-z' -]{2,64}?)"
    r"(?: en " + XY + r")?(?P<entrée> et entrez)?[. ]*$"
)
MULTI = re.compile(r"\b(?:puis|ensuite|jusqu|passez|revenez|suivez|traversez|entrez)\b")
TIMED_TITLE = re.compile(
    r"^rendez[ -]vous (?:a l'|a la |au |aux )(?P<lieu>[a-z][a-z '-]+) a la tranche horaire prevue[. ]*$"
)
TIMED_SOURCE = re.compile(
    r"^une fois dans la tranche horaire, rendez[ -]vous (?:a l'|a la |au |aux )(?P<lieu>[a-z][a-z '-]+)[. ]*$"
)


def _coords(raw):
    loc = raw.get("coords", {})
    xy = tuple(loc.get(k) for k in ("x", "y"))
    return xy if all(type(x) is int and abs(x) <= 1000 for x in xy) else None


def _heading(line):
    if not P["DISPLAY"].match(line):
        return None, ""
    body = norm(P["DISPLAY"].sub("", line, count=1))
    body = re.split(r"\s+mini.carte\b", body, maxsplit=1)[0].strip()
    body = re.sub(r"^" + XY + r"\s*", "", body)
    xys = {tuple(map(int, m.groups())) for m in PAIR.finditer(line)}
    return (next(iter(xys)) if len(xys) == 1 else None), body


def _timed_windows(n, c, q, ids, lines):
    """Preserve the journal's venue and time lock even without the exact submap."""
    hats = [_heading(line) for line in lines]
    out = []
    for oid in ids:
        raw = n["questobjectives"].get(oid, {})
        decoded = c["objectifs_expliqués"].get(oid, {})
        sid = raw.get("stepId")
        step = n["queststeps"].get(sid, {})
        arg = raw.get("parameters", {})
        label = decoded.get("entités", {}).get("libelle_natif")
        xy = _coords(raw)
        if (raw.get("typeId") != 0 or decoded.get("type") != 0 or decoded.get("genre") != "interaction"
            or raw.get("mapId") not in (0,-1,None) or decoded.get("carte") is not None
            or type(label) is not int or label <= 0 or arg.get("parameter0") != label
            or arg.get("numParams") != 1 or arg.get("dungeonOnly") != 0 or xy is None
            or sid not in n["quests"][q].get("stepIds", ()) or step.get("questId") != q
            or step.get("objectiveIds", ()).count(oid) != 1):
            continue
        if not (title := TIMED_TITLE.fullmatch(norm(decoded.get("titre", "")))):
            continue
        candidates = [i for i, (loc, body) in enumerate(hats)
                      if loc == xy and (m := TIMED_SOURCE.fullmatch(body)) and m["lieu"] == title["lieu"]]
        if len(candidates) != 1:
            continue
        i, = candidates
        # The following dialogue is still just an authored encounter within
        # this checkpoint, never an association to another native objective.
        follow = ACT.fullmatch(norm(lines[i+1])) if i+1 < len(lines) else None
        label_original = re.split(r"\s+à la tranche horaire prévue\b", decoded["titre"], maxsplit=1, flags=re.I)[0].rstrip(".")
        label_original = re.sub(r"^rendez[ -]vous (?:à l'|à la |au |aux )", "", label_original, flags=re.I)
        out.append(dict(quête=q, étape=sid, objectif=oid, lieu=label_original, coordonnées=list(xy),
                        carte=None, créneau_horaire_requis=True, ancre=lines[i],
                        pnjs_cités_dans_la_visite=[follow[1]] if follow else [],
                        accès_non_vérifié=True, routage_automatique_autorisé=False, _source=i))
    claimed = Counter(a["_source"] for a in out)
    return [a for a in out if claimed[a["_source"]] == 1]


def resolve(plan, n, c):
    notes, timed, conflicts, distinct = [], [], [], []
    counts = Counter()
    witnesses = P["P"]["observations"](n,c)
    names = defaultdict(set)
    for i, npc in n["npcs"].items():
        if npc.get("nom"):
            names[norm(npc["nom"])].add(i)
    for card in plan["etapes"]:
        q = card["quete"]
        journal = c["quêtes"].get(q,{})
        if (q not in n["quests"] or n["quests"][q].get("isEvent")
            or not journal.get("journal_relié") or card.get("bloc_actif") or card.get("pause_de_journal")
            or card.get("choix_branche_terminer")):
            continue
        ids = journal["objectifs"]
        # The native journal must contain each objective uniquely, not a
        # repeated ID that could accidentally match a repeated source line.
        if len(set(ids)) != len(ids):
            continue
        lines = card["actions_locales"]
        windows = _timed_windows(n,c,q,ids,lines)
        timed.extend({k:v for k,v in x.items() if k != "_source"} for x in windows)
        for window in windows:
            if len(window["pnjs_cités_dans_la_visite"]) != 1:
                continue
            nom, = window["pnjs_cités_dans_la_visite"]
            actors = names.get(nom,set())
            if len(actors) != 1:
                continue
            actor,=actors
            other = []
            for oid in ids:
                raw = n["questobjectives"].get(oid,{})
                xy = _coords(raw)
                if xy is None or list(xy) == window["coordonnées"]:
                    continue
                f = P["_fact"](n,c,q,oid)
                if f and actor == f[0]:
                    other.append(dict(objectif=oid, coordonnées=list(xy), nature="dialogue"))
                elif (item := P["P"]["_fact"](n,c,q,oid)) and actor == item["pnj"]:
                    other.append(dict(objectif=oid, coordonnées=list(xy), nature=item["nature"],
                                      objet=item["objet"], quantité=item["quantité"]))
            if other:
                conflicts.append(dict(quête=q, pnj=actor, acteur=n["npcs"][actor]["nom"],
                                      visite_planifiée=window["objectif"], lieu=window["lieu"],
                                      coordonnées=window["coordonnées"], références_à_ne_pas_réutiliser=other))
        all_native = defaultdict(list)
        for oid in ids:
            e = c["objectifs_expliqués"].get(oid,{})
            if e.get("genre") == "dialogue" and (actor := e.get("entités",{}).get("pnj")):
                all_native[actor].append(oid)
        for actor, seq in all_native.items():
            if len(seq) < 2:
                continue
            counts["pnjs_répétés"] += 1
            targets = []
            for oid in seq:
                raw = n["questobjectives"].get(oid,{})
                f = P["_fact"](n,c,q,oid)
                xy = _coords(raw)
                if f is None or xy is None:
                    break
                targets.append((oid,f[2],xy))
            else:
                name = n["npcs"][actor]["nom"]
                if names[norm(name)] != {actor}:
                    counts["homonyme"] += 1
                    continue
                found = defaultdict(list)
                for i, text in enumerate(lines):
                    if (m := ACT.fullmatch(norm(text))) and m[1].strip() == norm(name):
                        if i and (loc_body := _heading(lines[i-1]))[0] is not None:
                            xy, body = loc_body
                            if (m := APPROACH.fullmatch(body)) and not (P["UNSAFE"].search(m["lieu"]) or MULTI.search(m["lieu"])):
                                found[xy].append((i,m["lieu"],bool(m["entrée"])))
                                continue
                        # All exact dialogues need their own tightly preceding
                        # arrival. Unknown dialogue cannot be silently ignored.
                        found[None].append((i,None,False))
                expected = Counter(xy for _,_,xy in targets)
                if Counter({k:len(v) for k,v in found.items()}) != expected:
                    counts["visites_source_non_recoupées"] += 1
                    continue
                all_refs = {}
                for xy in expected:
                    source = found[xy]
                    locs = {m:qs-{q} for m,qs in witnesses.get(actor,{}).items() if P["P"]["pos"](n,m)==xy}
                    # Never match nth line to nth native objective. If every
                    # independently named visit here arrives at the exact same
                    # place, each objective shares that map only; the journal
                    # cursor still separates their execution.
                    if len(locs) != 1 or len({site for _,site,_ in source}) != 1:
                        break
                    mid,=locs
                    world = n["mapsinformation"][mid].get("worldMap")
                    if len(locs[mid]) < 2 or (any(door for _,_,door in source)
                                             and not (type(world) is int and world < 0)):
                        break
                    all_refs[xy] = mid, sorted(locs[mid]), source
                else:
                    for oid,sid,xy in targets:
                        mid,qs,source = all_refs[xy]
                        notes.append(dict(quête=q, étape=sid, objectif=oid, pnj=actor, acteur=name,
                                          carte=mid, coordonnées=list(xy), quêtes_témoins=qs,
                                          arrêt_source=source[0][1],
                                          nombre_de_dialogues_à_ce_lieu=len(source),
                                          ligne_source_assignée=False, accès_non_vérifié=True,
                                          routage_automatique_autorisé=False))
                    for xy, (mid,_,source) in all_refs.items():
                        if len(source)<2:
                            continue
                        group = [(o,s) for o,s,where in targets if where==xy]
                        splits = [w["objectif"] for w in windows
                                  if w["coordonnées"]!=list(xy)
                                  and all(w["étape"]==s for _,s in group)
                                  and min(i for i,_,_ in source)<w["_source"]<max(i for i,_,_ in source)]
                        if splits:
                            distinct.append(dict(quête=q,pnj=actor,carte=mid,objectifs=[o for o,_ in group],
                                                 créneaux_intercalés_dans_la_source=splits,
                                                 même_visite_autorisée=False))
                    continue
                counts["ambigüité_de_carte_ou_de_lieu"] += 1
                continue
            counts["native_incomplète"] += 1
    counts.update(repères_recoupés=len(notes), créneaux_recoupés=len(timed), conflits_de_lieu=len(conflicts), visites_séparées=len(distinct))
    return dict(stats=dict(counts), arrêts=notes, créneaux=timed, lieux_à_ne_pas_confondre=conflicts, visites_à_garder_distinctes=distinct,
                ordre_modifié=False, liaisons_déduites=0)

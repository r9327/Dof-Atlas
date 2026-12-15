"""Reconcile a written dialogue stop with independently located native objectives.

These are room references, not usable edges, teleport targets, or proof of a
quest being offered. Never patch the journal, route order, or the guide text.
"""
from collections import Counter, defaultdict
from pathlib import Path
import re
from runpy import run_path

P = run_path(str(Path(__file__).with_name("recouper-remises-sans-carte.py")))
norm = P["norm"]
COORDS = run_path(str(Path(__file__).with_name("recouper-adresses-pnj.py")))
XY = r"\[\s*-?\d+\s*,\s*-?\d+\s*\]"
DISPLAY = re.compile(r"^\s*" + XY + r"\s*·\s*")
POINT = re.compile(XY)
UNSAFE = re.compile(
    r"\b(?:facultatif|optionnel|si tu|si vous|ou bien|au choix|tel[eé]port\w*|"
    r"sous.sol|monte\w*|descend\w*|etage|passe\w* le portail|en entrant|en sortant)\b")


def _match(line, name):
    """Match the actor in an actual instruction, not the surrounding story."""
    if not DISPLAY.match(line):
        return None
    body = norm(DISPLAY.sub("", line, count=1))
    body = re.split(r"\s+mini.carte\b", body, maxsplit=1)[0].strip(" .")
    # Keep one explicit coordinate in the actual instruction; no inference
    # from the display prefix, adjacent rows, notes, or names mentioned later.
    if len(POINT.findall(body)) != 1 or UNSAFE.search(body):
        return None
    xys = P["P"]["P"]["_pos"](line)
    if len(xys) != 1:
        return None
    xy, = xys
    body = POINT.sub(" @ ", body).strip()
    body = re.sub(r"\s+", " ", body)
    who = r"(?:le |la |l')?" + re.escape(norm(name))
    at = r" en @"
    shapes = (
        # Allez voir / retournez voir / parlez à ACTEUR en [x,y].
        r"(?:allez(?: donc)? (?:voir |a la rencontre d[ e']+)|retournez(?: donc)? "
        r"(?:voir |aupres d[ e']+)|parlez(?: donc)? a |commencez par aller voir (?:sa soeur )?)"
        + who + r"(?: a [a-z -]+| sur l'ile d[ e']+[a-z -]+)?" + at,
        r"une fois [^,.]{1,125}, retournez voir " + who
        + r"(?: qui se tient?s? toujours au meme endroit)?" + at,
        r"maintenant qu'[^,.]{1,125}, on retourne voir " + who + at,
        # Keep the named building and the dialogue together on the same row.
        r"(?:puis on se rend dans |allez(?: donc)? |direction )[^@«:]{1,85}"
        + r"@" + r"(?: [a-z' -]{1,55})? pour parler (?:a |au |aux )" + who,
        r"direction [^@«:]{1,85}@\s*, vous y ferez la connaissance d[ e']+" + who,
        r"un petit tour chez (?:le docteur )?" + who + at + r"(?=\s*:|$)",
        r"a [^@«:]{1,85}@\s*, vous trouverez " + who,
    )
    tail = r"(?=\s*(?:$|[.:«]|qui\b|pour\b))"
    if any(re.match(shape + tail, body) for shape in shapes):
        return xy
    return None


def _fact(n, c, q, oid):
    o = n["questobjectives"].get(oid, {})
    e = c["objectifs_expliqués"].get(oid, {})
    a = o.get("parameters", {})
    sid = o.get("stepId")
    s = n["queststeps"].get(sid, {})
    npc = e.get("entités", {}).get("pnj")
    if (o.get("typeId") not in (1, 9) or e.get("type") != o["typeId"]
        or e.get("genre") != "dialogue" or o.get("mapId") not in (None, 0, -1)
        or e.get("position") is not None or e.get("carte") is not None
        or type(npc) is not int or npc <= 0 or a.get("parameter0") != npc
        or a.get("numParams") != 1 or a.get("dungeonOnly") != 0
        or s.get("questId") != q or s.get("objectiveIds", ()).count(oid) != 1
        or sid not in n["quests"][q].get("stepIds", ())):
        return None
    name = n["npcs"].get(npc, {}).get("nom")
    return (npc, name, sid) if name else None


def ready(stop, state):
    """A location hint is not an actionable stop without an active objective."""
    if not isinstance(state, dict) or state.get("accès_confirmé") is not True:
        return False
    if any(type(state.get(k)) is not int or state[k] != stop[k]
           for k in ("carte", "pnj", "quête", "étape", "objectif")):
        return False
    return state.get("dialogue_proposé") is True


def compile_stops(plan, n, c):
    hits = []
    stats = Counter()
    witnesses = P["observations"](n, c)
    names = defaultdict(set)
    for npc, row in n["npcs"].items():
        if row.get("nom"):
            names[norm(row["nom"])].add(npc)
    for card in plan["etapes"]:
        q = card["quete"]
        journal = c["quêtes"].get(q, {})
        if (q not in n["quests"] or n["quests"][q].get("isEvent")
            or not journal.get("journal_relié")):
            continue
        ids = journal.get("objectifs", ())
        dialogs = Counter(c["objectifs_expliqués"].get(oid, {}).get("entités", {}).get("pnj")
                          for oid in ids if c["objectifs_expliqués"].get(oid, {}).get("genre") == "dialogue")
        for oid in ids:
            e = c["objectifs_expliqués"].get(oid, {})
            if e.get("genre") != "dialogue" or e.get("carte") is not None:
                continue
            stats["dialogues_sans_carte"] += 1
            if (not (f := _fact(n, c, q, oid)) or card.get("bloc_actif")
                or card.get("pause_de_journal") or card.get("choix_branche_terminer")):
                stats["journal_ou_ordre_non_recoupé"] += 1
                continue
            npc, name, sid = f
            if dialogs[npc] != 1 or names[norm(name)] != {npc}:
                stats["dialogue_ou_nom_non_unique"] += 1
                continue
            source = [(line, xy) for line in card["actions_locales"]
                      if (xy := _match(line, name)) is not None]
            if len(source) != 1:
                stats["instruction_non_unique"] += 1
                continue
            line, xy = source[0]
            if not COORDS["compatible"](n["questobjectives"][oid],xy):
                stats["coordonnées_natives_incompatibles"] += 1
                continue
            same = {mid: qs-{q} for mid, qs in witnesses.get(npc, {}).items()
                    if P["pos"](n, mid) == xy}
            if len(same) != 1:
                stats["instance_non_unique_ou_absente"] += 1
                continue
            mid, = same
            if len(same[mid]) < 2:
                stats["témoins_indépendants_insuffisants"] += 1
                continue
            maprow = n["mapsinformation"][mid]
            hits.append(dict(quête=q, objectif=oid, étape=sid, pnj=npc, acteur=name,
                             carte=mid, coordonnées=list(xy), monde=maprow.get("worldMap"),
                             sous_zone=maprow.get("subAreaId"),
                             quêtes_témoins=sorted(same[mid]), instruction=line,
                             carte_du_journal_absente=True, accès_non_vérifié=True,
                             routage_automatique_autorisé=False))
    stats["repères_recoupés"] = len(hits)
    by_xy = defaultdict(set)
    for stop in hits:
        by_xy[tuple(stop["coordonnées"])].add(stop["carte"])
    ambiguous_xy = [dict(coordonnées=list(xy), cartes=sorted(maps))
                    for xy, maps in sorted(by_xy.items()) if len(maps)>1]
    return dict(stats=dict(stats), arrêts=hits, coordonnées_à_ne_pas_fusionner=ambiguous_xy,
                ordre_modifié=False, liaisons_déduites=0)

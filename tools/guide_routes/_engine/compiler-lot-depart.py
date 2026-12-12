"""Measure starter-route transfers with exact map references, not zone distance."""
from collections import Counter
from functools import lru_cache
from pathlib import Path
from runpy import run_path
import unicodedata

ROOT = Path(__file__).parent
EARLY_NAMES = {"incarnam", "astrub", "ile des wabbits"}


def _fold(s):
    return "".join(c for c in unicodedata.normalize("NFKD", s.casefold()) if not unicodedata.combining(c))


def audit(plan, native, geo, compiled, links, *, landmarks=None):
    """Same denominator before/after; extra endpoints need dialogue/source proof."""
    ext = run_path(str(ROOT/"extraire-reperes-quetes.py"))
    reducer = run_path(str(ROOT/"mesurer-detours-relais.py"))
    routes = run_path(str(ROOT/"indexer-sorties-cartes.py"))
    schema = geo["quêtes"]
    goals = compiled["objectifs_expliqués"]
    zones={i for i,r in native["areas"].items() if _fold(r.get("nom","")) in EARLY_NAMES}
    if len(zones)!=len(EARLY_NAMES):
        raise ValueError("Domaines de départ absents ou ambigus")
    rows=plan["etapes"]
    witness = reducer["RETURN_PNJ"]["index"](native,geo)

    def area(mid):
        row=native["mapsinformation"].get(mid,{})
        return native["subareas"].get(row.get("subAreaId"),{}).get("areaId")

    def mids(row):
        return {p["carte"] for p in schema.get(row["quete"],{}).get("départs",())}

    def safe(card):
        return not any(card.get(k) for k in ("bloc_actif","pause_de_journal","choix_branche_terminer",
                                           "enchaînement_mécanisme"))

    @lru_cache(maxsize=128)
    def reachable(start):
        return routes["paths"](links,start)

    def compare(frm,to):
        if to is None:
            return dict(état="prise_inconnue_ou_variable")
        if frm is None:
            return dict(état="rendu_non_attesté")
        if frm==to:
            return dict(état="même_carte",cartes=[frm])
        a,b=[native["mapsinformation"].get(x,{}) for x in (frm,to)]
        w=a.get("worldMap")
        if type(w) is not int or w<=0 or w!=b.get("worldMap"):
            return dict(état="passage_spécial_ou_changement_de_monde")
        parents=reachable(frm)
        if to not in parents:
            return dict(état="liaison_cardinale_non_documentée")
        path=[to]
        while path[-1]!=frm:
            path.append(parents[path[-1]])
        return dict(état="marche_candidate",cartes=path[::-1])

    old,new=Counter(),Counter()
    findings=[]
    differences=[]
    for a,b in zip(rows,rows[1:]):
        if not any(area(t) in zones for t in (mids(a)|mids(b))):
            continue
        r,s=[schema.get(c["quete"],{}) for c in (a,b)]
        start = s["départs"][0]["carte"] if s.get("départ_unique") else None
        _take, terminal = ext["extract_endpoints"](native,a["quete"])
        source=terminal[0] if terminal else None
        before=compare(source,start)
        proof=None
        if safe(a) and not source:
            proof=reducer["_terminal"](native,r,a,goals,landmarks,witness)
        dest_source=proof["lieu"]["carte"] if proof else source
        after=compare(dest_source,start)
        old[before["état"]]+=1
        new[after["état"]]+=1
        if proof:
            differences.append(dict(rendu=a["quete"],prise=b["quete"],objectif=proof["objectif"],
                                    carte=dest_source, avant=before, après=after))
        findings.append(dict(précédente=a["quete"],suivante=b["quete"], **after))
    return dict(transitions=len(findings),avant=dict(old),après=dict(new),rendus_recoupés=differences,
                transitions_relues=findings, ordre_modifié=False, itinéraire_optimal_certifié=False)

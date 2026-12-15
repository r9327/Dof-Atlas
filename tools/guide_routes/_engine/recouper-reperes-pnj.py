"""Reconcile a missing scripted report location without guessing floors or actors."""
from collections import defaultdict
from pathlib import Path
import re
from runpy import run_path

PICK = run_path(str(Path(__file__).parent / "compiler-prises-au-depart.py"))
COORDS = run_path(str(Path(__file__).with_name("recouper-adresses-pnj.py")))
START_XY = re.compile(r"^\[\s*-?\d+\s*,\s*-?\d+\s*\]\s*·\s*")
REPORT = re.compile(r"faire (?:votre|le) rapport (?:à |au |aux )"
                    r"(?:l'|la |le )?(?P<acteur>.+?)(?: sur toute cette histoire)?[.]?$",re.I)
RETURN = re.compile(r"^(?:retournez|retourne) auprès (?:de |du |des |d')"
                    r"(?P<acteur>.+?) en \[",re.I)
SUMMARY = re.compile(r"\b(?:résumer|faire (?:votre|le) rapport|raconter)\b",re.I)
UNSAFE = re.compile(r"\b(?:si tu|si vous|optionnel|étage|cave|sous-sol|salle|téléport\w*|portail)\b",re.I)


def index(native,geo):
    """Native interactive dialogue witnesses only, grouped by exact actor and map."""
    out=defaultdict(lambda:defaultdict(set))
    for q,r in geo["quêtes"].items():
        if not r.get("journal_relié") or r.get("événement"):
            continue
        for p in r["phases"]:
            for a in p["actions"]:
                actor=a.get("pnj")
                where=a.get("lieu")
                if not actor or actor not in native["npcs"] or not where or a.get("genre")!="dialogue":
                    continue
                raw=native["questobjectives"].get(a["objectif"],{})
                arg=raw.get("parameters",{})
                if (raw.get("typeId") not in (1,9) or raw.get("mapId")!=where["carte"]
                        or arg.get("numParams")!=1 or arg.get("parameter0")!=actor or arg.get("dungeonOnly")!=0):
                    continue
                out[actor][where["carte"]].add(q)
    return {i:{m:sorted(qs) for m,qs in locs.items()} for i,locs in out.items()}


def _actor(s):
    return PICK["fold"](re.sub(r"^(?:l'|la |le |les )","",s.strip(),flags=re.I))


def resolve(native, record, card, mark, decoded, witnesses, lines):
    if (mark.get("lieu") is not None or not record.get("départ_unique") or not lines
            or mark.get("genre")!="interaction" or not decoded or not witnesses):
        return None
    data=decoded.get(mark["objectif"],{})
    if data.get("type")!=0 or data.get("carte") is not None:
        return None
    script=REPORT.fullmatch(data.get("titre","").replace("’","'"))
    if not script:
        return None
    last=lines[-1].strip().replace("’","'")
    authored=RETURN.search(START_XY.sub("",last,count=1))
    if not authored or not SUMMARY.search(last) or UNSAFE.search(last):
        return None
    name=_actor(script["acteur"])
    if not name or _actor(authored["acteur"])!=name:
        return None
    actors=[i for i,npc in native["npcs"].items() if npc.get("nom") and _actor(npc["nom"])==name]
    if len(actors)!=1:
        return None
    actor,=actors
    all_xy={tuple(map(int,m)) for m in PICK["XY"].findall(last)}
    start=record["départs"][0]
    expected=tuple(start["coordonnées"])
    # The other native witnesses must agree with the exact outdoors
    # location this very quest starts at. Do not recover interior floors.
    raw=native["questobjectives"].get(mark["objectif"],{})
    if (all_xy!={expected} or type(start["monde"]) is not int or start["monde"]<=0
        or not COORDS["compatible"](raw,expected)):
        return None
    peers=witnesses.get(actor,{})
    here={mid:qs for mid,qs in peers.items() if mid in native["mapsinformation"] and
          (native["mapsinformation"][mid].get("posX"),native["mapsinformation"][mid].get("posY"))==expected}
    mid=start["carte"]
    if set(here)!={mid}:
        return None
    independent=[q for q in here[mid] if q!=card["quete"]]
    if len(independent)<2:
        return None
    return mark | dict(lieu={k:v for k,v in start.items() if k!="pnj"},pnj=actor,
                       preuve_fin="retour_du_pnj_recoupé",quêtes_témoins=independent,
                       absence_de_carte_native_du_rendu=True, accès_en_jeu_non_vérifié=True)

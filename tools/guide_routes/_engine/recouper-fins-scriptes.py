"""Recognize final scripted exits without equating a room and its destination."""
from pathlib import Path
import re
from runpy import run_path

PICK = run_path(str(Path(__file__).parent / "compiler-prises-au-depart.py"))
AREA = r"(?:chambre|pièce|salle)"
ROOM = re.compile(r"sortir de la "+AREA+r"[.!]?$",re.I)
WALK_OUT = re.compile(r"^(?:sortez|sors) de la "+AREA+r" pour terminer la quête[.!]?$",re.I)
TOGGLE = re.compile(r"^la quête se termine automatiquement lorsque vous sortez du donjon[.!]?$",re.I)


def scripted(native, record, card, mark, decoded, landmarks, lines):
    if not decoded or not lines:
        return None
    oid=mark["objectif"]
    title=decoded.get(oid,{}).get("titre","")
    before=[a for f in record["phases"] for a in f["actions"]][:-1]
    end=mark["lieu"]
    if ROOM.fullmatch(title.strip()) and WALK_OUT.fullmatch(lines[-1].strip()):
        origin=(before[-1].get("lieu") if before else None)
        here=(landmarks or {}).get(end["carte"],{})
        if (not origin or origin["carte"]==end["carte"] or origin["monde"]!=-1 or end["monde"]<=0
                or origin["coordonnées"]!=end["coordonnées"] or origin["sous_zone"]!=end["sous_zone"]
                or here.get("carte")!=end["carte"] or here.get("position")!=end["coordonnées"]
                or here.get("monde")!=end["monde"] or here.get("sous_zone")!=end["sous_zone"]):
            return None
        intro=decoded.get(before[-1]["objectif"],{}).get("titre","")
        if not re.match(r"^parler .+ (?:dans la|présent dans la) "+AREA+r"[.!]?$",intro,re.I):
            return None
        return mark|dict(preuve_fin="sortie_de_pièce_recoupée",carte_avant_sortie=origin["carte"],
                         transition_en_jeu_non_vérifiée=True)
    words=re.fullmatch(r"faire le point avec (?:le |la |l['’])?(.+)",title,re.I)
    actual=re.fullmatch(r"parle[rz]? à ([^:]+)\s*:\s*.+",lines[-1],re.I)
    if not words or not actual:
        return None
    expected=PICK["fold"](words[1])
    if not expected or PICK["fold"](actual[1])!=expected:
        return None
    anchors={x["pnj"] for x in before if x.get("pnj") and x.get("lieu") and x["lieu"]["carte"]==end["carte"]
             and x.get("genre")=="dialogue"
             and PICK["fold"](native["npcs"].get(x["pnj"],{}).get("nom",""))==expected}
    if len(anchors)!=1:
        return None
    return mark | dict(preuve_fin="dialogue_scripté_recoupé",pnj=next(iter(anchors)))


def dungeon_exit(native,record,mark,decoded,lines):
    if not decoded or not lines or not TOGGLE.fullmatch(lines[-1].strip()):
        return None
    tags=[line.removeprefix("Donjon : ").strip() for line in lines if line.startswith("Donjon : ")]
    if len(tags)!=1:
        return None
    xy=mark["lieu"]["coordonnées"]
    outer=mark["lieu"]["carte"]
    acts=[a for p in record["phases"] for a in p["actions"]]
    if len(acts)<3:
        return None
    inside=acts[-2].get("lieu")
    if (acts[-2]["genre"]!="discover" or not inside or inside["carte"]==outer or inside["monde"]!=-1
            or inside["coordonnées"]!=xy or mark["lieu"]["monde"]<=0):
        return None
    combat=decoded.get(acts[-3]["objectif"],{})
    mob=combat.get("entités",{}).get("monstre")
    if type(mob) is not int or combat.get("genre")!="combat" or combat["entités"].get("donjon") is not True:
        return None
    matches=[d for d in native["dungeons"].values() if d.get("exitMapId")==outer and mob in d.get("bosses",())
             and d.get("nom") and (tags[0]==d["nom"] or tags[0].startswith(d["nom"]+" "))]
    if len(matches)!=1:
        return None
    return mark | dict(preuve_fin="sortie_de_donjon_recoupée",carte_avant_sortie=inside["carte"],
                       transition_en_jeu_non_vérifiée=True)

"""Use archived route evidence as a hint, never a substitute for a native map."""
from collections import Counter
import re
import unicodedata

WAYPOINT=re.compile(r"\[\s*(-?\d+)\s*,\s*(-?\d+)\s*\]")
LOCATE=re.compile(r"^(?:Trouver|Repérer|Localiser)\s+(.+)$",re.I)


def word(s):
    letters="".join(x for x in unicodedata.normalize("NFKD",s.casefold()) if not unicodedata.combining(x))
    return " ".join(re.findall(r"[a-z0-9]+",letters))


def coordinates(s):
    return {tuple(map(int,m.groups())) for m in WAYPOINT.finditer(s or "")}


def corroborate(windows, native, old_quests, enriched, array, fr):
    hints={}
    conflicts=Counter()
    for q,branches in windows["fenêtres"].items():
        row=native["quests"].get(q,{})
        points=array(row,"startPosition")
        if len(points)!=1 or points!=array(old_quests.get(q,{}),"startPosition"):
            continue
        mid,npc=points[0].get("mapId"),points[0].get("npcId")
        n=fr.get(str(native["npcs"].get(npc,{}).get("nameId")))
        m=native["mapsinformation"].get(mid,{})
        dest=(m.get("posX"),m.get("posY"))
        if not n or not all(type(v) is int and abs(v)<=1000 for v in dest):
            continue
        child=enriched.get(str(q),{})
        lead=child.get("launch_position") or {}
        if (child.get("quest_id")!=q or not child.get("source_url")
                or coordinates(lead.get("position"))!={dest}
                or word(n) not in word(lead.get("source_text") or "")):
            continue
        for f in branches:
            if f["carte_du_seuil"] is not None or not (landmark:=LOCATE.fullmatch(f["titre"])):
                continue
            who=word(n)
            label=word(landmark[1])
            p=enriched.get(str(f["parent"]),{})
            if not p.get("source_url") or p.get("quest_id")!=f["parent"]:
                continue
            pieces=[s for s in p.get("solution_blocks",[]) if s.get("type")!="image"]
            found=set()
            for i,b in enumerate(pieces):
                line=b.get("content") or ""
                coords=coordinates(line)
                if b.get("type")!="position" or label not in word(line) or len(coords)!=1:
                    continue
                place=next(iter(coords))
                for other in pieces[i+1:i+5]:
                    continued=other.get("content") or ""
                    spots=coordinates(continued)
                    if spots and spots!={place}:
                        break
                    if who in word(continued):
                        found.add(place)
                        break
            if len(found)>1:
                conflicts["itinéraire ambigu"]+=1
                continue
            if found!={dest}:
                continue
            other_ids=sorted(i for i,v in native["mapsinformation"].items()
                             if i!=mid and (v.get("posX"),v.get("posY"))==dest)
            hints.setdefault(q,[]).append(dict(
                parent=f["parent"],objectif=f["seuil"],position=list(dest),pnj=n,carte_de_prise_native=mid,
                autres_cartes_aux_mêmes_coordonnées=other_ids,
                itinéraire_parent=p["source_url"],source_de_prise=child["source_url"],
                carte_du_seuil_non_fournie_par_le_client=True,routage_automatique_autorisé=False))
    return dict(repères=hints,stats=dict(prises_corroborées=sum(map(len,hints.values())),**conflicts))

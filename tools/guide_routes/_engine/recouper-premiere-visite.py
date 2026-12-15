"""Corroborate an explicit first interior NPC stop without assuming its access."""
from pathlib import Path
import re
from runpy import run_path

ROOT=Path(__file__).parent
PORT=run_path(str(ROOT/"compiler-actions-avant-sortie.py"))
norm=PORT["norm"]
XY=re.compile(r"\[\s*(-?\d+)\s*,\s*(-?\d+)\s*\]")
ACTION=re.compile(r"^parle(?:z|r)? a ([^:;]+?)(?:\s*:\s*(.+)|$)")
CHOICE=re.compile(r"\b(?:facultatif|optionnel|si tu|si vous|ou bien|au choix|combat|affronter)\b")
ENTER=re.compile(r"^entre(?:z|r)? (?:dans |a )(?:(?:l'|la |le |les )?)(milice|forge|atelier|temple|salle|maison|taverne|palais)(?:\b|$)")
SHOW=re.compile(r"\bmontr(?:er|e|ez|ant)\b")
GIVE=re.compile(r"\b(?:remet\w*|donn\w*|echang\w*)\b")
SOFT_ALIAS=({"dague","poignard"},)


def _pos(s):
    return {tuple(int(v) for v in m) for m in XY.findall(s)}


def _dialogue(line):
    m=ACTION.fullmatch(norm(XY.sub("",line)).strip(" ."))
    return (m[1],m[2] or "") if m else ("","")


def _same_stop(native,witnesses,actor,map_id,q):
    evidence=(witnesses or {}).get(actor,{})
    return set(evidence)=={map_id} and len(set(evidence[map_id])-{q})>=2 and actor in native["npcs"]


def _show(item,details,opening):
    """Check explicit show, not a transfer and not an unsupported object alias."""
    if not SHOW.search(details) or GIVE.search(details):
        return False
    name=norm(item)
    if not name:
        return False
    if re.search(r"\b"+re.escape(name)+r"\b",details):
        return True
    # A restricted lexical alias is accepted only with the canonical noun
    # already witnessed in the opening instruction of this same card.
    noun=name.split()[0]
    return any(noun in s and re.search(r"\b"+re.escape(noun)+r"\b",opening)
               and any(re.search(r"\b"+re.escape(v)+r"\b",details) for v in s-{noun})
               for s in SOFT_ALIAS)


def _workshop_craft(native,decoded,next_goal,loc,line):
    if not next_goal or next_goal.get("lieu")!=loc or not line:
        return False
    m=re.fullmatch(r"craftez\s*:\s*(\d+)\s*x\s*(.+?)(?:\s*\([^)]+\))?",norm(line))
    if not m:
        return False
    raw=native["questobjectives"].get(next_goal["objectif"],{})
    d=(decoded or {}).get(next_goal["objectif"],{})
    e=d.get("entités",{})
    a=raw.get("parameters",{})
    item=native["items"].get(e.get("objet"),{})
    return (raw.get("typeId")==d.get("type")==17 and raw.get("mapId")==d.get("carte")==loc["carte"]
            and a.get("numParams")==2 and a.get("dungeonOnly")==0 and a.get("parameter0")==e.get("objet")
            and a.get("parameter1")==e.get("quantite")==int(m[1])>0 and norm(item.get("nom") or "")==m[2])


def prove(native,card,first,decoded,*,opening,note,following,witnesses,next_goal=None,craft=None):
    """Require the exact authored header and immediate objective interaction."""
    o,q=first["objectif"],card["quete"]
    loc=first["lieu"]
    mid,actor=loc["carte"],first.get("pnj")
    if type(loc["monde"]) is not int or loc["monde"]>=0:
        return None
    if actor not in native["npcs"]:
        return None
    independent=_same_stop(native,witnesses,actor,mid,q)
    want=norm(native["npcs"][actor]["nom"])
    raw=native["questobjectives"].get(o,{})
    params=raw.get("parameters",{})
    evidence=(decoded or {}).get(o,{})
    if (raw.get("mapId")!=mid or params.get("parameter0")!=actor or params.get("dungeonOnly")!=0
            or evidence.get("carte")!=mid or evidence.get("entités",{}).get("pnj")!=actor):
        return None
    if _pos(note)!={tuple(loc["coordonnées"])} or not following or CHOICE.search(norm(note+" "+following)):
        return None
    tail_pos=_pos(following)
    if tail_pos and tail_pos!={tuple(loc["coordonnées"])}:
        return None
    who,how=_dialogue(following)
    if who!=want:
        return None
    title=norm(XY.sub("",note)).strip(" ·.-:")
    if raw.get("typeId")==1 and first.get("genre")=="dialogue":
        entry=ENTER.match(title)
        if evidence.get("genre")!="dialogue" or params.get("numParams")!=1 or not entry:
            return None
        if not independent:
            witness=(witnesses or {}).get(actor,{})
            if (entry[1]!="atelier" or set(witness)!={mid} or not set(witness[mid])-{q}
                    or not _workshop_craft(native,decoded,next_goal,loc,craft)):
                return None
            return first|dict(preuve_approche="dialogue_et_fabrication_dans_le_même_atelier",
                              fabrication=next_goal["objectif"],accès_intérieur_non_vérifié=True)
        return first | dict(preuve_approche="dialogue_juste_après_entrée_explicitée",accès_intérieur_non_vérifié=True)
    if not independent or raw.get("typeId")!=2 or first.get("genre")!="item":
        return None
    ent=evidence.get("entités",{})
    item=ent.get("objet")
    nb=ent.get("quantite")
    if (params.get("numParams")!=3 or evidence.get("genre")!="item" or ent.get("usage_objet")!="montrer"
            or item not in native["items"] or params.get("parameter1")!=item
            or type(nb) is not int or nb<=0 or params.get("parameter2")!=nb):
        return None
    place=re.match(r"^(?:allez|va|rendez-vous) voir (.+?)(?: a l'atelier| dans l'atelier)\b",title)
    if not place or not (want==place[1] or want.startswith(place[1]+" ")):
        return None
    if not _show(native["items"][item]["nom"],how,norm(opening)):
        return None
    return first | dict(preuve_approche="objet_à_montrer_dans_l_atelier",accès_intérieur_non_vérifié=True,
                        objet_à_montrer=item,quantité=nb)

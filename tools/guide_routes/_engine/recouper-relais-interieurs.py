"""Corroborate typed endpoints without guessing maps, paths or inventory."""
import re
from pathlib import Path
from runpy import run_path

P=run_path(str(Path(__file__).parent/"recouper-premiere-visite.py"))
norm=P["norm"]
COORDS=run_path(str(Path(__file__).with_name("recouper-adresses-pnj.py")))
pos=P["_pos"]
OPTIONAL=re.compile(r"\b(?:facultatif|optionnel|si tu|si vous|ou bien|au choix)\b")
LABEL=P["XY"].pattern
METADATA=("Zone :", "Départ déclaré", "Succès ", "Récompense ", "À préparer")
GIVE=re.compile(r"(?:donner|remettre) (?:1 x |le |la |l')?(.+)")


def _line(s):
    return norm(re.sub(LABEL,"",s)).strip(" ·.-")


def _where(native,m):
    r=native["mapsinformation"].get(m,{})
    xy=[r.get("posX"),r.get("posY")]
    world=r.get("worldMap")
    if type(world) is int and world<0 and all(type(i) is int for i in xy):
        return dict(carte=m,coordonnées=xy,monde=world,sous_zone=r.get("subAreaId"))


def _peer_room(native,card,actor,witnesses):
    places=(witnesses or {}).get(actor,{})
    if len(places)!=1:
        return None,None
    m,=places
    qs=sorted(set(places[m])-{card["quete"]})
    return (_where(native,m),qs) if len(qs)>=2 else (None,None)


def _typed(native,decoded,mark,typ):
    oid=mark["objectif"]
    raw=native["questobjectives"].get(oid,{})
    arg=raw.get("parameters",{})
    d=(decoded or {}).get(oid,{})
    ent=d.get("entités",{})
    actor=mark.get("pnj")
    if (actor in native["npcs"] and raw.get("typeId")==d.get("type")==typ
            and d.get("genre")==mark.get("genre") and arg.get("dungeonOnly")==0
            and arg.get("numParams")== (1 if typ==1 else 3)
            and arg.get("parameter0")==ent.get("pnj")==actor
            and (raw.get("mapId") or None)==d.get("carte")):
        return raw,ent


def palace_dialogue(native,card,first,pickup,actor,decoded,witnesses):
    """Recognize the first authored indoor visit after a verified opening."""
    evidence=_typed(native,decoded,first,1)
    if first.get("lieu") is not None or not evidence or evidence[0].get("mapId") not in (0,None):
        return None
    target=first["pnj"]
    loc,qs=_peer_room(native,card,target,witnesses)
    if not loc or loc["carte"]==pickup or not COORDS["compatible"](evidence[0],loc["coordonnées"]):
        return None
    entry=native["mapsinformation"].get(pickup,{})
    xy={(entry.get("posX"),entry.get("posY"))}
    starter=norm(native["npcs"].get(actor,{}).get("nom",""))
    speaker=norm(native["npcs"][target]["nom"])
    if not starter or not speaker or starter==speaker:
        return None
    # Witnesses are for the ID in the objective; a homonym is never a substitute.
    acts=[s for s in card["actions_locales"][:12] if not s.startswith(METADATA)
          and not P["XY"].fullmatch(s.strip())]
    if len(acts)<2 or pos(acts[0])!=xy or pos(acts[1])!={tuple(loc["coordonnées"])}:
        return None
    start,approach=map(_line,acts[:2])
    if not re.match(r"^la quete se lance aupres de "+re.escape(starter)+r"\b",start):
        return None
    if OPTIONAL.search(approach) or not re.match(
            r"^(?:il faut commencer par )?aller voir (?:le |la )?"+re.escape(speaker)+r"\b",approach):
        return None
    if not re.search(r"\b(?:en entrant dans|entrez dans) (?:le |la |l')?(?:palais|temple|maison|atelier|milice)\b",approach):
        return None
    if not re.search(r"\b(?:jusqu'a la|jusqu'au|dans la) salle\b",approach):
        return None
    return first|dict(lieu=loc,preuve_approche="salle_du_dialogue_recoupée",
                      quêtes_témoins=qs,accès_intérieur_non_vérifié=True,carte_du_journal_absente=True)


def final_after_reascent(native,record,card,mark,decoded,witnesses,lines):
    """Exact typed hand-over on returning upstairs, not another NPC encounter."""
    evidence=_typed(native,decoded,mark,3)
    if mark.get("lieu") is not None or not evidence or len(lines)<2:
        return None
    raw,e=evidence
    actor=mark["pnj"]
    item=e.get("objet")
    arg=raw["parameters"]
    if (raw.get("mapId") not in (None,0) or arg.get("parameter1")!=item or item not in native["items"]
            or type(e.get("quantite")) is not int or arg.get("parameter2")!=e["quantite"]
            or e["quantite"]!=1 or e.get("usage_objet")!="donner" or not record.get("départ_unique")):
        return None
    loc,qs=_peer_room(native,card,actor,witnesses)
    start,=record["départs"]
    if (not loc or start.get("pnj")!=actor or start.get("carte")!=loc["carte"]
        or not COORDS["compatible"](raw,loc["coordonnées"])):
        return None
    preceding,final=lines[-2:]
    if OPTIONAL.search(_line(preceding+" "+final)) or any(
            x and x!={tuple(loc["coordonnées"])} for x in (pos(preceding),pos(final))):
        return None
    name=norm(native["npcs"][actor]["nom"])
    original=norm(native["items"][item]["nom"])
    if not original or not name:
        return None
    desc=_line(preceding)
    if not re.search(r"\b(?:ramenez|rapportez) (?:le|la|l') ?a "+re.escape(name)+
                     r" en remontant au rez-de-chaussee\b",desc):
        return None
    if not re.search(r"\b"+re.escape(original)+r"\b",desc):
        return None
    who,how=P["_dialogue"](final)
    m=GIVE.fullmatch(how)
    if who!=name or not m or len(m[1].split())<2 or not (original==m[1] or original.startswith(m[1]+" ")):
        return None
    # Reject another matching object in this quest, not all other quest objects.
    native_ids=(a["objectif"] for phase in record.get("phases",[]) for a in phase["actions"])
    matches={a.get("entités",{}).get("objet") for oid in native_ids if (a:=(decoded or {}).get(oid,{}))
             and a.get("genre")=="item" and
             (s:=norm(a["entités"].get("nom_objet") or "")) and (s==m[1] or s.startswith(m[1]+" "))}
    # Several quest items can share the abbreviation; only the full, immediately
    # preceding declaration distinguishes which object the final line refers to.
    if item not in matches or any(
            other!=item and (s:=norm(native["items"].get(other,{}).get("nom") or "")) and
            re.search(r"\b"+re.escape(s)+r"\b",desc) for other in matches):
        return None
    return mark|dict(lieu=loc,preuve_fin="remise_d_objet_au_rez_de_chaussée",quêtes_témoins=qs,
                     absence_de_carte_native_du_rendu=True,accès_en_jeu_non_vérifié=True)


def required_return(native,record,card,pickup,actor,decoded):
    """Same room required at final check, not the next stop or a stock bypass."""
    phase=record.get("phases",[])
    if len(phase)!=1:
        return None
    marks=phase[0]["actions"]
    room=_where(native,pickup)
    if not room or len(marks)<3 or not all(a.get("pnj")==actor and a.get("lieu")==room for a in marks):
        return None
    final=_typed(native,decoded,marks[-1],1)
    if not final:
        return None
    items=[]
    for a in marks[:-1]:
        detail=_typed(native,decoded,a,2)
        if not detail:
            return None
        raw,e=detail
        i=e.get("objet")
        nb=e.get("quantite")
        if (i not in native["items"] or e.get("usage_objet")!="montrer" or type(nb) is not int or nb<=0
                or raw["parameters"]["parameter1"]!=i or raw["parameters"]["parameter2"]!=nb):
            return None
        items.append({"id":i,"quantité":nb})
    if len({it["id"] for it in items})!=len(items):
        return None
    tail=card["actions_locales"][-2:]
    if len(tail)!=2 or pos(tail[0])!={tuple(room["coordonnées"])}:
        return None
    name=norm(native["npcs"][actor]["nom"])
    if not re.match(r"^retournez? voir "+re.escape(name)+r"\b",_line(tail[0])):
        return None
    who,how=P["_dialogue"](tail[1])
    if who!=name or not how or OPTIONAL.search(_line(" ".join(tail))):
        return None
    return dict(carte_de_vérification=pickup,objectif_de_vérification=marks[-1]["objectif"],
                objets_à_montrer=items,acquisition_non_modélisée=True)

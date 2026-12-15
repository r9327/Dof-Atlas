"""Model the first useful work separately from the first available map."""
from pathlib import Path
import re
from runpy import run_path

ROOT=Path(__file__).parent
VISIT=run_path(str(ROOT/"recouper-premiere-visite.py"))
norm=VISIT["norm"]
POSITION=VISIT["XY"]
CRAFT=re.compile(r"^(?:crafte[rz]?|fabrique[rz]?)\s*:\s*([1-9]\d*)\s*[x×]\s*(.+)")
FARM=re.compile(r"^farm\s*:\s*vaincre\s+(.+)$")
KILL=re.compile(r"^([1-9]\d*)\s*[x×]\s*(.+)$")
LOCAL=re.compile(r"^(?:ramasse[rz]?|recupere[rz]?|recolte[rz]?) ([1-9]\d*) (.+?) dans (?:la |le |les |l')(.+)$")
RELATIVE=re.compile(r"^(?:allez|va) (?:une|1) map (a gauche|a droite|en haut|en bas)\.?$")
DELTA={"a gauche":(-1,0),"a droite":(1,0),"en haut":(0,-1),"en bas":(0,1)}
ROLE=re.compile(r"^parler (?:au |a la |aux |a l')([\w '-]+)$")


def _native_goal(native,decoded,a,*,dungeon_only=0):
    oid=a["objectif"]
    raw=native["questobjectives"].get(oid,{})
    e=decoded.get(oid,{})
    p=raw.get("parameters",{})
    mid=a.get("lieu",{}).get("carte") if a.get("lieu") else None
    if (p.get("dungeonOnly")!=dungeon_only or e.get("genre")!=a.get("genre") or
            (mid is None and raw.get("mapId") not in (0,None)) or
            (mid is not None and (raw.get("mapId")!=mid or e.get("carte")!=mid))):
        return {},{},{}
    return raw,e,p


def zones_for_dungeons(native):
    out={}
    for i,d in native["dungeons"].items():
        for mid in d.get("mapIds",()):
            if (s:=native["mapsinformation"].get(mid,{}).get("subAreaId")):
                out.setdefault(s,set()).add(i)
    return out


def _farm(native,decoded,actions,line):
    match=FARM.fullmatch(norm(line))
    if not match:
        return None
    expected={}
    for token in match[1].split(","):
        m=KILL.fullmatch(token.strip())
        if not m or m[2] in expected:
            return None
        expected[m[2]]=int(m[1])
    jobs=[]
    areas=None
    for a in actions:
        if a["genre"]!="combat" or a.get("lieu"):
            break
        raw,e,p=_native_goal(native,decoded,a)
        detail=e.get("entités",{})
        mob=detail.get("monstre")
        count=detail.get("quantite")
        title=norm(native["monsters"].get(mob,{}).get("nom",""))
        if (raw.get("typeId") not in (6,14) or p.get("parameter0")!=mob
                or p.get("parameter1")!=count or p.get("numParams")!=2
                or type(count) is not int or count<=0 or detail.get("donjon") or not title):
            return None
        if expected.pop(title,None)!=count:
            return None
        available={sid for sid in native["monsters"][mob].get("subareas",()) if sid in native["subareas"]}
        if not available:
            return None
        areas=available if areas is None else areas & available
        jobs.append(dict(objectif=a["objectif"],monstre=mob,nom=native["monsters"][mob]["nom"],quantité=count))
    if expected or not areas or not jobs:
        return None
    dungeons=zones_for_dungeons(native)
    maps={sid:False for sid in areas}
    for loc in native["mapsinformation"].values():
        if (sid:=loc.get("subAreaId")) in maps and type(loc.get("worldMap")) is int and loc["worldMap"]>0:
            maps[sid]=True
    locations=[]
    for sid in sorted(areas):
        sub=native["subareas"][sid]
        # A surface map in the dungeon's subarea can be the entrance, not a hunting ground.
        here=dungeons.get(sid,())
        zone=dict(sous_zone=sid,nom=sub["nom"],extérieur_documenté=maps[sid] and not here,
                  donjon_documenté=bool(here),donjons=sorted(here))
        locations.append(zone)
    return dict(nature="combats_de_zone",cibles=jobs,lieux_possibles=locations,
                carte_précise_non_vérifiée=True,rencontre_unique_non_vérifiée=True)


def _collect(native,decoded,first,line,pickup):
    match=LOCAL.fullmatch(norm(line).rstrip("."))
    if not match or not first.get("lieu") or first["lieu"]["carte"]!=pickup:
        return None
    raw,e,p=_native_goal(native,decoded,first)
    d=e.get("entités",{})
    item=d.get("objet")
    nb=int(match[1])
    if (raw.get("typeId")!=3 or p.get("numParams")!=3 or d.get("usage_objet")!="donner"
            or item not in native["items"] or p.get("parameter1")!=item
            or p.get("parameter2")!=nb or d.get("quantite")!=nb
            or p.get("parameter0")!=first.get("pnj")):
        return None
    name=native["items"][item]["nom"]
    canonical=norm(name)
    head=canonical.split()[0]
    if match[2] not in {canonical,head+"s",head}:
        return None
    # Match the full native subarea name, never search by coordinates or nearest match.
    zones=[sid for sid,s in native["subareas"].items() if norm(s.get("nom",""))==match[3]]
    if len(zones)!=1:
        return None
    sid=zones[0]
    # The journal verifies the hand-in, not where the mushrooms grow. Restrict
    # the claimed authored harvest to a known neighboring area and report it as
    # source guidance, not a native guaranteed spawn or a required detour.
    pickup_zone=native["mapsinformation"].get(pickup,{}).get("subAreaId")
    start_area=native["subareas"].get(pickup_zone,{}).get("areaId")
    if (type(start_area) is not int or native["subareas"][sid].get("areaId")!=start_area
            or not any(loc.get("subAreaId")==sid for loc in native["mapsinformation"].values())):
        return None
    return dict(nature="collecte_si_stock_manquant",objet=item,nom=name,quantité=nb,sous_zone=sid,
                zone=native["subareas"][sid]["nom"],objectif_de_remise=first["objectif"],
                zone_déclarée_par_la_fiche=True,carte_précise_non_vérifiée=True)


def _workshops(native,decoded,actions,lines):
    crafts=[]
    saw_noncraft=False
    for a in actions:
        if a["genre"]!="objet":
            saw_noncraft=True
            continue
        if saw_noncraft:
            return None
        raw,e,p=_native_goal(native,decoded,a)
        details=e.get("entités",{})
        i=details.get("objet")
        n=details.get("quantite")
        if (raw.get("typeId")!=17 or p.get("numParams")!=2 or i not in native["items"]
                or p.get("parameter0")!=i or p.get("parameter1")!=n or type(n) is not int
                or n<=0 or not a.get("lieu")):
            return None
        crafts.append((a,i,n,native["items"][i]["nom"]))
    if not crafts or len({o for _,o,_,_ in crafts})!=len(crafts):
        return None
    plan=[]
    used=set()
    for line in lines:
        arg=CRAFT.fullmatch(norm(line))
        if not arg:
            break
        seen=[]
        for a,i,n,label in crafts:
            target=norm(label)
            if int(arg[1])==n and (arg[2]==target or arg[2].startswith(target+" ")):
                seen.append((a,i,n,label))
        if len(seen)!=1 or seen[0][1] in used:
            return None
        a,i,n,label=seen[0]
        used.add(i)
        plan.append(dict(objectif=a["objectif"],objet=i,quantité=n,nom=label,lieu=a["lieu"]))
    if len(plan)!=len(crafts):
        return None
    return dict(nature="ateliers_de_fabrication",ateliers_dans_le_guide=plan,
                ordre_du_jeu_non_déduit=True,accès_intérieur_non_vérifié=True)


def _role(native,decoded,actions,lines,pickup):
    a=actions[0]
    raw,e,p=_native_goal(native,decoded,a)
    title=ROLE.fullmatch(norm(e.get("titre","")))
    loc=a.get("lieu")
    if (raw.get("typeId")!=0 or p.get("numParams")!=0 or not title or not loc
            or p.get("parameter0")!=e.get("entités",{}).get("libelle_natif") or len(lines)<2):
        return None
    direction=RELATIVE.fullmatch(norm(lines[0]))
    t=norm(lines[1])
    if not direction or VISIT["CHOICE"].search(t):
        return None
    who,how=VISIT["_dialogue"](lines[1])
    source=native["mapsinformation"].get(pickup,{})
    x,y=source.get("posX"),source.get("posY")
    dx,dy=DELTA[direction[1]]
    if (not all(type(v) is int for v in (x,y,loc["monde"])) or loc["monde"]<=0
            or source.get("worldMap")!=loc["monde"] or loc["coordonnées"]!=[x+dx,y+dy]):
        return None
    if not who or title[1].split()[0] not in set(re.findall(r"\b\w+\b",how)):
        return None
    actors=set()
    giving=[]
    items=set()
    for witness in actions[1:]:
        if not witness.get("lieu") or witness["lieu"]["carte"]!=loc["carte"] or witness.get("genre")!="item":
            break
        rr,ee,pp=_native_goal(native,decoded,witness)
        bound=ee.get("entités",{})
        npc=bound.get("pnj")
        if (rr.get("typeId")!=3 or pp.get("numParams")!=3 or bound.get("usage_objet")!="donner"
                or pp.get("parameter0")!=npc or pp.get("parameter1")!=bound.get("objet")
                or npc not in native["npcs"] or norm(native["npcs"][npc]["nom"])!=who):
            return None
        actors.add(npc)
        items.add(bound["objet"])
        giving.append(witness["objectif"])
    actual={k for k,v in native["npcs"].items() if norm(v.get("nom",""))==who}
    if len(actors)!=1 or actors!=actual or len(items)<2:
        return None
    return dict(nature="dialogue_de_rôle_à_l_arrivée",acteur=next(iter(actors)),
                remises_témoins=giving,lieu=loc,objectif=a["objectif"],
                voisinage_non_transformé_en_passage=True)


def _dungeon_gate(native,decoded,first,opening,line,pickup):
    """Recognize the authored stop at the entrance, not a shortcut to a boss room."""
    raw,e,p=_native_goal(native,decoded,first,dungeon_only=1)
    b=e.get("entités",{})
    boss_map=(first.get("lieu") or {}).get("carte")
    mob=b.get("monstre")
    if (p.get("dungeonOnly")!=1 or p.get("parameter0")!=mob or b.get("donjon") is not True
            or mob not in native["monsters"] or not boss_map or boss_map==pickup
            or VISIT["CHOICE"].search(norm(opening))
            or not re.search(r"\b(?:utiliser le trousseau|donner (?:la|une) clef|donner (?:la|une) cle|entrer dans le donjon)\b",norm(opening))):
        return None
    d=[(i,r) for i,r in native["dungeons"].items()
       if r.get("entranceMapId")==pickup and boss_map in r.get("mapIds",()) and mob in r.get("bosses",())]
    if len(d)!=1:
        return None
    i,r=d[0]
    name=r.get("nom","")
    goal=norm(line)
    if not name or not re.match(r"^donjon\s*:\s*"+re.escape(norm(name))+r"(?:\s|$)",goal):
        return None
    keys=r.get("requiredObjects",())
    if not keys or any(x.get("id") not in native["items"] or type(x.get("quantity")) is not int
                       or x["quantity"]<=0 for x in keys):
        return None
    return dict(nature="entrée_de_donjon_sur_la_carte_de_prise",objectif=first["objectif"],
                entrée_extérieure=pickup,carte_du_combat=boss_map,donjon=i,nom_du_donjon=name,
                objets_d_entrée=[dict(k) for k in keys],trousseau_possible=r.get("availableOnKeyring")==1,
                entrée_documentée_mais_accès_non_vérifié=True,
                carte_du_départ_toujours_nécessaire_dans_ce_parcours=True)


def assess(native,decoded,record,lines,pickup,*,opening=None):
    """Report a proved workset, not a fictional first tile for every case."""
    if not decoded or not record.get("journal_relié") or not record.get("phases") or not lines:
        return None
    actions=record["phases"][0]["actions"]
    if not actions:
        return None
    first=actions[0]
    kind=first["genre"]
    if kind=="combat":
        if opening and first.get("lieu"):
            return _dungeon_gate(native,decoded,first,opening,lines[0],pickup)
        return _farm(native,decoded,actions,lines[0])
    if kind=="item":
        return _collect(native,decoded,first,lines[0],pickup)
    if kind=="objet":
        return _workshops(native,decoded,actions,lines)
    if kind=="interaction":
        return _role(native,decoded,actions,lines,pickup)
    return None

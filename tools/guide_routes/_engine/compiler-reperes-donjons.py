"""Preserve dungeon markers without turning a door or map-list rank into a room."""
from collections import Counter, defaultdict
from copy import deepcopy
from pathlib import Path
import re
from runpy import run_path

ROOT=Path(__file__).parent
SOURCE=run_path(str(ROOT/"compiler-actions-avant-sortie.py"))
INDE=run_path(str(ROOT/"compiler-briefings-combat.py"))["independent"]
norm=SOURCE["norm"]
contains=SOURCE["contains"]
PREFIX="Repère de donjon · "
ROOM=re.compile(r"\b(?:salle (?:[1-9]\d?|du boss)|premiere salle|derniere salle)\b")
LOCAL_ROOM=re.compile(r"^salle (?:[1-9]\d?|du boss)\s*:")
COLLECT_ROOM=re.compile(r"^(salle (?:[1-9]\d?|du boss))\s*:\s*clique[zr]? (.+)")
VISIT_PREFIX="Même visite de donjon · "
XY=re.compile(r"\[\s*(-?\d+)\s*,\s*(-?\d+)\s*\]")
ACTION=re.compile(r"^(?:fouiller|recuperer|recolter|prelever|ramasser|cliquer|utiliser|activer)\b")
INSIDE=re.compile(r"\b(?:dans (?:le donjon|la salle|l'enceinte)|salle du boss)\b")
IGNORE=set("aller voir parler cliquer cliquez approcher entree donjon salle depuis dedans faire tas dernier derniere premier premiere ensuite fouiller commence commencer effectuer interagir montre montrer donner recuperer echantillon x".split())


def roles(native):
    """Unordered atlas of exact IDs, not inferred neighbors or room ordinals."""
    maps=native["mapsinformation"]; dungeons=native.get("dungeons",{})
    out=defaultdict(lambda:defaultdict(set))
    subowners=defaultdict(set)
    subareas=native.get("subareas",{})
    for d,entry in dungeons.items():
        name=norm(entry.get("nom",""))
        for role,mids in (("entrée",[entry.get("entranceMapId")]),("sortie",[entry.get("exitMapId")]),
                          ("intérieur",entry.get("mapIds") or [])):
            for m in set(mids):
                if type(m) is int and m>0 and m in maps:
                    out[m][d].add(role)
                    sub=maps[m].get("subAreaId")
                    if role=="intérieur" and name and name==norm(subareas.get(sub,{}).get("nom","")):
                        subowners[sub].add(d)
    for m,info in maps.items():
        if m in out or info.get("worldMap")!=-1:
            continue
        owners=subowners.get(info.get("subAreaId"),())
        if len(owners)==1:
            out[m][next(iter(owners))].add("annexe_possible")
    return {m:{d:sorted(labels) for d,labels in v.items()} for m,v in out.items()}


def touches_only_boundary(owners):
    return bool(owners) and not any({"intérieur","annexe_possible"}&set(x) for x in owners.values())


def guarded_location(raw,decoded,owners):
    """A pinned doorway and an explicitly interior action cannot prove a walking stop."""
    label=norm(decoded.get("titre",""))
    if (type(raw.get("typeId")) is int and type(decoded.get("type")) is int
            and raw["typeId"]==decoded["type"]==0 and decoded.get("genre")=="interaction"
            and decoded.get("entités",{}).get("libelle_natif")==raw.get("parameters",{}).get("parameter0")
            and type(raw.get("parameters",{}).get("parameter0")) is int
            and raw["parameters"]["parameter0"]>0
            and raw.get("mapId")==decoded.get("carte") and ACTION.search(label) and INSIDE.search(label)
            and touches_only_boundary(owners)):
        return "frontière_pas_un_arrêt_de_collecte"
    return None


def _tokens(text):
    return set(re.findall(r"[a-z]{2,}",norm(text)))-IGNORE


def claim(lines,raw_label,native,did):
    """Relevant room prose, not generic room numbers or an arbitrary match."""
    name=norm(native["dungeons"][did]["nom"])
    names={norm(d.get("nom","")) for d in native["dungeons"].values()}
    src=_tokens(raw_label)
    strong=[]; generic=[]; header_name=None; header=-100
    for i,line in enumerate(lines):
        s=norm(line)
        if s.startswith(norm(PREFIX)):
            continue
        if s.startswith("donjon :"):
            header=i
            found=[v for v in names if contains(s,v)]
            # Prefer the longest name; a mode cannot masquerade as another.
            header_name=max(found,key=len) if len({len(v) for v in found})==len(found) and found else None
        wanted=ROOM.search(s)
        if not wanted or s.startswith("donjon :"):
            continue
        common=src&_tokens(s)
        # Explicit source heading or an in-line exact instance name.
        if len(common)<2 or not (header_name==name and i-header<=8 or contains(s,name)):
            continue
        if "donjon" in s and any(contains(s,v) and v!=name and len(v)>len(name) for v in names):
            continue
        row=dict(ligne=i,salle_source=wanted.group(0),texte_source=line,positions_source=[list(map(int,p)) for p in XY.findall(line)])
        (strong if LOCAL_ROOM.search(s) or contains(s,name) else generic).append(row)
    hits=strong or generic
    return hits[0] if len(hits)==1 else None


def _observations(card,native,compiled,index):
    q=card["quete"]; rec=compiled["quêtes"].get(q,{})
    quest=native["quests"].get(q,{})
    if not rec.get("journal_relié") or not quest or quest.get("isEvent"):
        return
    for oid in rec["objectifs"]:
        raw=native["questobjectives"].get(oid,{})
        decoded=compiled["objectifs_expliqués"].get(oid,{})
        sid=raw.get("stepId")
        step=native["queststeps"].get(sid,{})
        m=raw.get("mapId")
        if (m not in index or decoded.get("carte")!=m or decoded.get("type")!=raw.get("typeId")
                or sid not in quest.get("stepIds",()) or step.get("questId")!=q
                or step.get("objectiveIds",()).count(oid)!=1):
            continue
        owned=index[m]
        yield dict(quête=q,objectif=oid,carte_du_journal=m,rôles_par_donjon=owned,
                   type=decoded.get("genre"),libellé=decoded.get("titre"),
                   arrêt_cardinal_refusé=guarded_location(raw,decoded,owned) is not None)


def _partial_visit(card,rows,native,compiled):
    """Match a contiguous source group and one native phase, not numbered map ids."""
    lines=[x for x in card["actions_locales"] if not x.startswith((PREFIX,VISIT_PREFIX))]
    out=[]
    for i,line in enumerate(lines):
        s=norm(line)
        if not s.startswith("donjon :") or "pas oblige de terminer" not in s:
            continue
        owners={did for did,d in native["dungeons"].items() if contains(s,norm(d.get("nom","")))}
        if len(owners)!=1:
            continue
        did,=owners
        native_stops=[]
        rooms=[]
        for t in lines[i+1:]:
            m=COLLECT_ROOM.fullmatch(norm(t).rstrip("."))
            if not m:
                break
            rooms.append(m[1])
        if not rooms or len(set(rooms))!=len(rooms):
            continue
        for r in rows:
            text=norm(r["libellé"] or "")
            raw=native["questobjectives"][r["objectif"]]
            if (r["type"]=="interaction" and did in r["rôles_par_donjon"] and ACTION.search(text)
                    and r["rôles_par_donjon"][did]==["intérieur"]):
                # "in this instance" can be proven; a specific numbered floor
                # is never inferred by ordering map IDs or goals.
                native_stops.append(r|dict(étape=raw["stepId"]))
            elif (r["arrêt_cardinal_refusé"] and did in r["rôles_par_donjon"] and len(rooms)==1
                  and (c:=claim(lines,r["libellé"],native,did)) and c["ligne"]==i+1):
                native_stops.append(r|dict(étape=raw["stepId"]))
        if len(native_stops)!=len(rooms) or len({t["étape"] for t in native_stops})!=1:
            continue
        goals=compiled["quêtes"][card["quete"]]["objectifs"]
        ids=[t["objectif"] for t in native_stops]
        start=goals.index(ids[0])
        if goals[start:start+len(ids)]!=ids:
            continue
        # The source header is unique for this card (a farm and a later
        # boss visit in the same card would fail this guard).
        at=[i for i,t in enumerate(card["actions_locales"]) if t==line]
        if len(at)==1:
            out.append((did,dict(quête=card["quete"],salles_source=rooms,objectifs=ids,ancre=at[0])))
    return out


def _pairs(cards,visits,native,max_gap=12):
    result=[]
    rank={q:i for i,q in enumerate(cards)}
    for did,group in visits.items():
        name=native["dungeons"][did]["nom"]
        for i,a in enumerate(group):
            for b in group[i+1:]:
                q,z=a["quête"],b["quête"]
                if rank[z]-rank[q]>max_gap:
                    break
                if (set(a["salles_source"])&set(b["salles_source"]) or
                        not INDE(native,cards,(q,z)) or any(
                            cards[k].get("bloc_actif") or cards[k].get("pause_de_journal") or
                            native["quests"][k].get("repeatType") for k in (q,z))):
                    continue
                rooms_a=", ".join(a["salles_source"])
                rooms_b=", ".join(b["salles_source"])
                text=(f"{VISIT_PREFIX}{name}. Si tu as accès au donjon et que les deux quêtes demandent déjà les prélèvements : "
                      f"« {cards[q]['nom']} » ({rooms_a}), puis « {cards[z]['nom']} » ({rooms_b}). "
                      "Fais seulement ce que le journal demande encore avant de sortir. "
                      "Sinon, garde les passages prévus.")
                result.append(dict(donjon=did,fiche=q,texte=text,ancre=a["ancre"],
                                   visites=[{k:v for k,v in x.items() if k!="ancre"} for x in (a,b)],
                                   conservation_prérequis=True,accès_en_jeu_non_vérifié=True,
                                   trajet_ou_numéros_déduits=False))
    return result


def ready_same_visit(witness,state):
    """Eligibility only; this checks neither doors nor future objective progress."""
    if (not isinstance(state,dict) or state.get("accès_confirmé") is not True
            or type(state.get("donjon")) is not int or state["donjon"]!=witness["donjon"]):
        return False
    active=state.get("objectifs_proposés")
    return isinstance(active,dict) and all(type(active.get(x["quête"])) is int and
                  active[x["quête"]] in x["objectifs"] for x in witness["visites"])


def project(plan,native,compiled):
    """Attach explanatory notes; keep route, native markers and action anchors."""
    index=roles(native); rows=deepcopy(plan["etapes"])
    observations=[]; reminders=[]; counts=Counter()
    cards={c["quete"]:c for c in rows}
    visits=defaultdict(list); additions=defaultdict(list)
    for card in rows:
        inserted=additions[card["quete"]]
        local=list(_observations(card,native,compiled,index))
        for d,t in _partial_visit(card,local,native,compiled):
            visits[d].append(t)
        for row in local:
            observations.append(row)
            types={t for rr in row["rôles_par_donjon"].values() for t in rr}
            if "intérieur" in types:
                counts["objectifs_sur_carte_intérieure"]+=1
                if types&{"entrée","sortie"}:
                    counts["objectifs_sur_carte_à_rôles_multiples"]+=1
            elif "annexe_possible" in types:
                counts["objectifs_annexes_sans_liaison_prouvée"]+=1
            else:
                counts["objectifs_à_une_frontière"]+=1
            counts["arrêts_cardinaux_refusés"]+=row["arrêt_cardinal_refusé"]
            if row["type"]!="interaction" or len(row["rôles_par_donjon"])!=1 or not row["libellé"]:
                continue
            did,=row["rôles_par_donjon"]
            # Positive interior evidence does not require the edit to include a
            # room ordinal. Annotate only if the authored action does include it.
            anchor=claim(card["actions_locales"],row["libellé"],native,did)
            if not anchor:
                continue
            row["repère_source"]=anchor["salle_source"]
            name=native["dungeons"][did]["nom"]
            if row["arrêt_cardinal_refusé"]:
                text=(f"{PREFIX}{name}. Pour « {row['libellé']} », suis la salle indiquée dans la fiche : "
                      "la carte d’entrée du journal ne localise pas le clic.")
                proof="action_intérieure_avec_carte_d_entrée"
            elif "intérieur" in types:
                entry=native["mapsinformation"].get(native["dungeons"][did].get("entranceMapId"),{})
                xy=[entry.get("posX"),entry.get("posY")]
                here=native["mapsinformation"][row["carte_du_journal"]]
                if (xy not in anchor["positions_source"] or xy==[here.get("posX"),here.get("posY")]):
                    continue
                text=(f"{PREFIX}{name}. Les coordonnées de la fiche mènent à l’entrée. "
                      f"Pour « {row['libellé']} », suis le repère indiqué dans le donjon.")
                proof="coordonnées_porte_et_carte_intérieure_distinctes"
            else:
                continue
            reminders.append(row|dict(type_de_note=proof,texte=text,accès_en_jeu_non_vérifié=True))
            if text not in card["actions_locales"] and all(n!=text for _,n in inserted):
                inserted.append((anchor["ligne"],text))
    pairings=_pairs(cards,visits,native)
    for pair in pairings:
        q=pair["fiche"]
        if pair["texte"] not in cards[q]["actions_locales"]:
            additions[q].append((pair["ancre"],pair["texte"]))
    for q,inserted in additions.items():
        card=cards[q]
        lines=card["actions_locales"]
        for at,tip in sorted(inserted,reverse=True):
            if len(lines)>=850 or len(tip)>1100:
                continue
            lines.insert(at,tip)
            for s in card.get("succes_donjons",()):
                if s["avant"]>=at:
                    s["avant"]+=1
            counts["rappels_posés"]+=1
    return rows,dict(stats=dict(counts),repères=observations,rappels=reminders,visites_partielles=pairings,
                     ordinal_de_salle_par_index=False,itineraires_modifiés=False)

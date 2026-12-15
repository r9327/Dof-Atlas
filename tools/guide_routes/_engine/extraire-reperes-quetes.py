"""Find in-guide pickup reminders from extracted quest criteria and exact objective anchors."""
from __future__ import annotations

from collections import Counter, defaultdict
import re
import unicodedata

_FIN = re.compile(r"Qf=([1-9]\d*)")
_ACTIVE = re.compile(r"\(Qa=([1-9]\d*)&Qo>([1-9]\d*)\)\|Qf=\1")
_LEVEL = re.compile(r"PL(>=|>)(0|[1-9]\d{0,2})")
_MENTION_LEVEL = re.compile(r"\b(?:niveau|lvl)\s*(?:(?:minimum|min\.?)\s*:?\s*)?(>=|≥|>)?\s*(\d+)\b",re.IGNORECASE)
_DIALOGUES = {1, 2, 3}  # Talk, show an object, hand over an object.
_COORDS = re.compile(r"\[\s*(-?\d+)\s*,\s*(-?\d+)\s*\]")
_PICKUP = re.compile(r"\b(?:prends?|prendre|lance[rz]?|demande\w*|propos\w*)\b",re.IGNORECASE)
_INDEPENDENT_WINDOW = 45  # Guide cards, not walking distance; avoid remote opportunities.


def _normalize(text):
    decomposed=unicodedata.normalize("NFKD", text.casefold())
    return re.sub(r"[^a-z0-9]", "", "".join(c for c in decomposed if not unicodedata.combining(c)))


def _anchor(step):
    if step.get("typeId") not in _DIALOGUES:
        return None
    p=step.get("parameters",{}).get("parameter0")
    m=step.get("mapId")
    return (m,p) if type(m) is int and m>0 and type(p) is int and p>0 else None


def extract_endpoints(data, quest_id):
    """Verified pickup and final dialogue, independently; unknowns stay None."""
    quest=data["quests"].get(quest_id,{})
    starts=quest.get("startPosition") or []
    if quest.get("isEvent"):
        return None,None
    pickup=(starts[0].get("mapId"),starts[0].get("npcId")) if len(starts)==1 else None
    try:
        objectives=[data["questobjectives"][oid] for sid in quest["stepIds"]
                    for oid in data["queststeps"][sid]["objectiveIds"]]
    except KeyError:
        objectives=[]
    finish=_anchor(objectives[-1]) if objectives else None
    def safe(anchor):
        if (anchor and all(type(v) is int and v>0 for v in anchor)
                and anchor[0] in data["mapsinformation"] and anchor[1] in data["npcs"]):
            return anchor
        return None
    return safe(pickup),safe(finish)


def extract_action_chain(data, quest_id,*,prefix=False):
    """Return exact native objective rows by step (no guesses for empty maps)."""
    quest=data["quests"].get(quest_id,{})
    pickup,_=extract_endpoints(data,quest_id)
    if not pickup or not quest.get("stepIds"):
        raise ValueError(f"{quest_id}: départ non localisé ou quête événementielle")
    chain=[]
    seen=set()
    for sid in quest["stepIds"]:
        step=data["queststeps"].get(sid,{})
        ids=step.get("objectiveIds") or []
        if not ids:
            raise ValueError(f"{quest_id}: objectifs de l’étape {sid} absents")
        for oid in ids:
            row=data["questobjectives"].get(oid,{})
            if oid in seen or row.get("id")!=oid or row.get("stepId")!=sid or type(row.get("mapId")) is not int:
                raise ValueError(f"{quest_id}: ancre native non confirmée pour {oid}")
            seen.add(oid)
            chain.append(row)
    for row in chain:
        m=row["mapId"]
        if m>0 and m in data["mapsinformation"]:
            continue
        if not prefix:
            raise ValueError(f"{quest_id}: ancre native non confirmée pour {row['id']}")
        # Objectives in one native stage may not be sequential in the game.
        # Never pass *any* objective of the first incompletely mapped stage.
        start=next(i for i,x in enumerate(chain) if x["stepId"]==row["stepId"])
        cutoff={"étape":row["stepId"],"objectif_non_localisé":row["id"],
                "premier_objectif_retenu_au_journal":chain[start]["id"],
                "objectifs_non_planifiés":len(chain)-start}
        return pickup,chain[:start],cutoff
    return (pickup,chain,None) if prefix else (pickup,chain)


def _parse_criterion(text):
    """Recognize only a proven transition, optionally with a transparent level gate."""
    rule=re.sub(r"\s+","",text or "")
    if active:=_ACTIVE.fullmatch(rule):
        return int(active[1]),int(active[2]),None,False,rule
    if fin:=_FIN.fullmatch(rule):
        return int(fin[1]),None,None,False,rule
    parent=level=None
    premium=False
    for atom in rule.split("&"):
        if (fin:=_FIN.fullmatch(atom)) and parent is None:
            parent=int(fin[1])
        elif (match:=_LEVEL.fullmatch(atom)) and level is None:
            level=int(match[2])+(match[1]==">")
        elif atom=="PZ=1" and not premium:
            premium=True
        else:
            return None
    if parent is None or level is None or not 1<=level<=200:
        return None
    return parent,None,level,premium,rule


def _requirements(cue):
    premium=" et abonnement requis" if cue.get("abonnement_requis") else ""
    return f"niveau {cue['niveau_requis']} minimum{premium}"


def _known_constraints(cue, mentions):
    if cue.get("niveau_requis") is None:
        return "déjà_signalée"
    # A line can mention branches with independent native thresholds. Ignore
    # annotations for the other branch when judging this one.
    marker=f"Prise de « {cue['titre']} » : "
    scoped=[]
    for line in mentions:
        segments=line.split(" · Prise de « ")
        labeled=[(marker+x.split(" » : ",1)[-1]) for x in segments[1:]
                 if x.startswith(f"{cue['titre']} » : ")]
        scoped.extend(labeled or segments[:1])
    levels={
        int(m[2])+(m[1]==">") for line in scoped for m in _MENTION_LEVEL.finditer(line)
        if not re.search(r"\bniveau\s+(?:indicatif|conseill[eé]|recommand[eé])",line,re.IGNORECASE)
    }
    wanted=cue["niveau_requis"]
    if levels-{wanted}:
        return "mention_niveau_différent"
    if not levels or (cue.get("abonnement_requis")
                      and not any(re.search(r"\b(?:si tu es abonn[ée]e?|abonnement (?:requis|nécessaire))\b",line,re.IGNORECASE)
                                  and not re.search(r"\b(?:pas|sans)\b",line,re.IGNORECASE) for line in scoped)):
        return "mention_conditions_non_précisées"
    return "déjà_signalée_avec_conditions"


def _add_requirements(actions, matches, cue):
    if len(matches)!=1:
        return None
    i=matches[0]
    old=actions[i]
    # Do not edit headings, stock/preparation lines or uncertain mentions.
    if old.startswith(("À préparer", "Entrée ·", "Ocre,", "Zone :", "Inventaire ")):
        return None
    if not re.search(r"\b(?:prends|prendre|reparl\w*|débloqu\w*|prochaine quête|confiera|obtenir|quête suivante)\b",old,re.IGNORECASE):
        return None
    new=f"{old} · Prise de « {cue['titre']} » : {_requirements(cue)}."
    if len(new)>1100:
        return None
    actions[i]=new
    return dict(ligne=i+1,texte_avant=old,texte_apres=new)


def extract(cards, data, fr, *, last_source=None, same_map_other_npc=False):
    """Emit evidence for exact quest handoffs; no inferred levels or OR branches."""
    q,s,o,n,m=(data[k] for k in ("quests","queststeps","questobjectives","npcs","mapsinformation"))
    pos={}
    for i,c in enumerate(cards,1):
        qid=c["quete"]
        if qid in pos:
            raise ValueError(f"Quête dupliquée : {qid}")
        pos[qid]=i
    def objectives(parent):
        try:
            return [o[oid] for sid in parent["stepIds"] for oid in s[sid]["objectiveIds"]]
        except KeyError:
            return []
    for target,rank in pos.items():
        dest=q.get(target,{})
        if dest.get("isEvent"):
            continue
        condition=_parse_criterion(dest.get("startCriterion"))
        if condition is None:
            continue
        sid,active,level,premium,rule=condition
        source=q.get(sid,{})
        if not source or source.get("isEvent") or sid not in pos or pos[sid]>=rank:
            continue
        if last_source is not None and pos[sid]>last_source:
            continue
        starts=dest.get("startPosition") or []
        if len(starts)!=1:
            continue
        start=starts[0]
        anchor=start.get("mapId"),start.get("npcId")
        if not all(type(v) is int and v>0 for v in anchor) or anchor[0] not in m:
            continue
        native=objectives(source)
        if not native:
            continue
        if active:
            hits=[i for i,row in enumerate(native) if row["id"]==active]
            # A last objective does not establish a distinct active checkpoint.
            if len(hits)!=1 or hits[0]+1>=len(native) or native[hits[0]+1]["id"]<=active:
                continue
            anchor_row=native[hits[0]]
        else:
            anchor_row=native[-1]
        finish=_anchor(anchor_row)
        other=(same_map_other_npc and not active and finish is not None
               and finish[0]==anchor[0] and finish[1]!=anchor[1]
               and rank-pos[sid]<=_INDEPENDENT_WINDOW)
        if finish!=anchor and not other:
            continue
        person=fr.get(str(n.get(anchor[1],{}).get("nameId")))
        title=fr.get(str(dest.get("nameId")))
        if not person or not title or _normalize(title)!=_normalize(cards[rank-1]["nom"]):
            continue
        cue=dict(source=sid,suivante=target,fiche_source=pos[sid],fiche_suivante=rank,
                 objectif=anchor_row["id"],carte=anchor[0],pnj=anchor[1],nom_pnj=person,
                 titre=title,mode="apres_dialogue_actif" if active else "apres_rendu",condition=rule)
        if level is not None:
            cue.update(niveau_requis=level,abonnement_requis=premium)
        if other:
            finisher=fr.get(str(n.get(finish[1],{}).get("nameId")))
            if not finisher or _normalize(finisher)==_normalize(person):
                continue
            cue.update(mode="apres_rendu_autre_pnj",pnj_rendu=finish[1],nom_pnj_rendu=finisher)
            _check_same_map_text(cue,cards[pos[sid]-1],cards[rank-1],m[anchor[0]])
        yield cue


def _pickup_mentions(cue, actions):
    """Keep distinct quests and thresholds separate in a shared pickup line."""
    title_key=_normalize(cue["titre"])
    result={}
    for i,line in enumerate(actions):
        body,*notes=line.split(" · Prise de « ")
        if not _PICKUP.search(body) or title_key not in _normalize(body):
            continue
        sentences=re.split(r"(?<=[.!?])\s+(?=[A-ZÀ-ÖØ-Þ])",body)
        scoped=[s for s in sentences if title_key in _normalize(s)]
        if not scoped:
            scoped=[body]
        result[i]=[" ".join(scoped)+"".join(" · Prise de « "+note for note in notes)]
    return result


def _check_same_map_text(cue, source, target, map_row):
    """Fail closed if the itinerary does not corroborate both native NPC roles."""
    finish_key=_normalize(cue["nom_pnj_rendu"])
    start_key=_normalize(cue["nom_pnj"])
    if not finish_key or not start_key:
        return
    before=[line for line in source["actions_locales"] if not line.startswith("Quête à prendre · ")]
    after=[line for line in target["actions_locales"] if not line.startswith("Quête à prendre · ")]
    finish=[line for line in before[-8:] if finish_key in _normalize(line)]
    start=[line for line in after[:8] if start_key in _normalize(line)]
    if not finish or not start:
        cue["statut_differe"]="rôles_du_guide_non_confirmés"
        return
    coords=tuple(map_row.get(k) for k in ("posX","posY"))
    if None not in coords:
        for line in (finish[-1],start[0]):
            explicit={tuple(map(int,p)) for p in _COORDS.findall(line)}
            if explicit and explicit!={coords}:
                cue["statut_differe"]="coordonnée_du_guide_à_vérifier"
                return


def extract_independent(cards, data, fr, *, last_source=None):
    """Find a single opportunistic stop for a level-only quest already on the route."""
    q,s,o,n,m=(data[k] for k in ("quests","queststeps","questobjectives","npcs","mapsinformation"))
    visits=defaultdict(list)
    if len({c["quete"] for c in cards})!=len(cards):
        raise ValueError("Quête dupliquée")
    for rank,card in enumerate(cards,1):
        if last_source is not None and rank>last_source:
            break
        src=q.get(card["quete"],{})
        if src.get("isEvent"):
            continue
        try:
            native=[o[oid] for sid in src["stepIds"] for oid in s[sid]["objectiveIds"]]
        except KeyError:
            continue
        if native and (anchor:=_anchor(native[-1])) and anchor[0] in m:
            visits[anchor].append((rank,card,native[-1]["id"]))
    for rank,card in enumerate(cards,1):
        dest=q.get(card["quete"],{})
        rule=re.sub(r"\s+","",dest.get("startCriterion") or "")
        if dest.get("isEvent") or not (gate:=_LEVEL.fullmatch(rule)):
            continue
        level=int(gate[2])+(gate[1]==">")
        starts=dest.get("startPosition") or []
        if not 1<=level<=200 or len(starts)!=1:
            continue
        anchor=starts[0].get("mapId"),starts[0].get("npcId")
        if not all(type(v) is int and v>0 for v in anchor) or anchor not in visits:
            continue
        name=fr.get(str(n.get(anchor[1],{}).get("nameId")))
        title=fr.get(str(dest.get("nameId")))
        if not name or not title or _normalize(title)!=_normalize(card["nom"]):
            continue
        coords=tuple(m[anchor[0]].get(k) for k in ("posX","posY"))
        common=dict(suivante=card["quete"],fiche_suivante=rank,carte=anchor[0],pnj=anchor[1],
                    nom_pnj=name,titre=title,mode="au_passage",condition=rule,
                    niveau_requis=level,abonnement_requis=False)
        options=[]
        for i,src,obj in visits[anchor]:
            if i>=rank:
                break
            cue=common|dict(source=src["quete"],fiche_source=i,objectif=obj,ecart_fiches=rank-i)
            # A native match may disagree with the guide's stated destination.
            # Do not advertise a pickup on that line until the stop itself is verified.
            actions=src["actions_locales"]
            matching_lines=[line for line in actions if not line.startswith("Quête à prendre · ")
                            and _normalize(name) in _normalize(line)]
            explicit=_COORDS.findall(matching_lines[-1]) if matching_lines else []
            if rank-i>_INDEPENDENT_WINDOW:
                cue["statut_differe"]="rendu_trop_éloigné"
            elif None not in coords and explicit and {tuple(map(int,p)) for p in explicit}!={coords}:
                cue["statut_differe"]="coordonnée_du_guide_à_vérifier"
            mentioned=bool(_pickup_mentions(cue,actions))
            options.append((("statut_differe" not in cue,mentioned,i),cue))
        if options:
            yield max(options,key=lambda pair:pair[0])[1]


def project(cards, cues):
    """Insert a local reader cue where the actual anchor is visible, without repeat notices."""
    rows={c["quete"]:c for c in cards}
    report=[]
    for cue in sorted(cues,key=lambda x:(x["fiche_source"],x["objectif"],x["fiche_suivante"])):
        if deferred:=cue.get("statut_differe"):
            report.append(cue|{"statut":deferred})
            continue
        card=rows[cue["source"]]
        actions=card["actions_locales"]
        title_key=_normalize(cue["titre"])
        independent=cue["mode"]=="au_passage"
        other=cue["mode"]=="apres_rendu_autre_pnj"
        scoped=(_pickup_mentions(cue,actions) if independent or other else
                {i:[row] for i,row in enumerate(actions) if title_key in _normalize(row)})
        matches=list(scoped)
        if matches:
            status=_known_constraints(cue,[line for mention in scoped.values() for line in mention])
            edit=_add_requirements(actions,matches,cue) if status=="mention_conditions_non_précisées" else None
            report.append(cue|({"statut":"mention_conditions_ajoutées"}|edit if edit else {"statut":status}))
            continue
        if cue["mode"]=="apres_dialogue_actif":
            person_key=_normalize(cue["nom_pnj"])
            hits=[i for i,line in enumerate(actions) if person_key in _normalize(line)]
            if len(hits)!=1:
                report.append(cue|{"statut":"ancre_active_non_unique"})
                continue
            index=hits[0]+1
            timing="Après ce dialogue"
        else:
            index=len(actions)
            timing="Au rendu"
        level=cue.get("niveau_requis")
        if independent:
            content=(f"Quête à prendre · Si tu es au moins niveau {level}, profite de ce passage chez "
                     f"{cue['nom_pnj']} pour prendre « {cue['titre']} » si elle est proposée.")
        elif other:
            premium=" et si tu es abonné" if cue.get("abonnement_requis") else ""
            conditions=f"si tu es au moins niveau {level}{premium} et si elle est proposée" if level is not None else "si elle est proposée"
            content=(f"Quête à prendre · Après le rendu à {cue['nom_pnj_rendu']}, parle à {cue['nom_pnj']} "
                     f"sur cette carte pour prendre « {cue['titre']} » {conditions}.")
        elif level is not None:
            premium=" et si tu es abonné" if cue["abonnement_requis"] else ""
            content=(f"Quête à prendre · {timing}, prends « {cue['titre']} » auprès de {cue['nom_pnj']} "
                     f"si tu es au moins niveau {level}{premium} et si elle est proposée.")
        else:
            content=f"Quête à prendre · {timing}, prends « {cue['titre']} » auprès de {cue['nom_pnj']} si elle est proposée."
        actions.insert(index,content)
        report.append(cue|{"statut":"insérée","ligne":index+1})
    return dict(reperes=report,statuts=dict(Counter(row["statut"] for row in report)))

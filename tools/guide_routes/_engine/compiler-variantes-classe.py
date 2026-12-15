"""Repair class branches missing from older guide exports using current native data."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import re

PATS = tuple(re.compile(k+r"=([1-9]\d*)") for k in ("PG","Pm","Qf"))
LEVEL = re.compile(r"PL(>=|>)(\d{1,3})")
LABELS_RECEIPT = "ab34a58c4b513b587f564aaf0d2faed2d3273e6941e4118e6e53bb5c8c883bfb"


def class_labels(fr):
    # ID 21 / localized name was cross-checked in the pinned 3.8 PC snapshot.
    return {21:fr["1200044"]} if fr.get("1200044")=="Bellaphone" else {}


def pinned_labels(root):
    blob=(Path(root)/"preuves-debut-aventure"/"releve-stable-3.8.2.5.json").read_bytes()
    if sha256(blob).hexdigest()!=LABELS_RECEIPT:
        raise ValueError("Libellé de classe hors instantané")
    return class_labels(json.loads(blob)["i18n_confirmations"])


def split(expression,parse):
    try:
        cases=parse(expression)
    except ValueError:
        return None
    if len(cases)<2:
        return None
    common=set.intersection(*(set(c) for c in cases))
    if len(common)>1 or any(not LEVEL.fullmatch(a) for a in common):
        return None
    out={}
    for c in cases:
        fields = [[int(m[1]) for a in c-common if (m:=p.fullmatch(a))] for p in PATS]
        if (len(fields[0])!=1 or len(fields[1])!=1 or len(fields[2])>1
            or sum(map(len,fields))!=len(c-common) or fields[0][0] in out):
            return None
        out[fields[0][0]]=(fields[1][0],fields[2][0] if fields[2] else None)
    lvl=0
    if common:
        m=LEVEL.fullmatch(next(iter(common)))
        lvl=int(m[2])+(m[1]==">")
        if not 1<=lvl<=200:
            return None
    return out,sorted(common),lvl


def _render_journal(n,journal,q):
    j=journal["quêtes"].get(q,{})
    ids=j.get("objectifs",())
    if not j.get("journal_relié") or not ids or j.get("objectifs_expliqués")!=len(ids) or len(ids)>60:
        return None
    lines=[]
    for o in ids:
        x=journal["objectifs_expliqués"].get(o,{})
        title=x.get("titre")
        place=x.get("position")
        if not title or n["queststeps"].get(n["questobjectives"].get(o,{}).get("stepId"),{}).get("questId")!=q:
            return None
        if place is not None and (not isinstance(place,(list,tuple)) or len(place)!=2
                                 or any(type(v) is not int or abs(v)>1000 for v in place)):
            return None
        lines.append("Journal de classe · "+(f"[{place[0]}, {place[1]}] · " if place is not None else "")+title)
    return list(dict.fromkeys(lines))


def project(plan,n,journal,parse,labels):
    copy=deepcopy(plan)
    by={r["quete"]:r for r in copy["etapes"]}
    bridges=plan.get("relais_de_classe",{}).get("variantes",{})
    added=[]
    for q,r in by.items():
        native=n["quests"].get(q,{})
        old=r.get("conditions_a_verifier",[])
        # Refuse to overwrite any existing authored restriction or mapped branch.
        candidates=[(i,x) for i,a in enumerate(old) if (x:=split(a,parse))]
        if len(candidates)!=1 or native.get("isEvent"):
            continue
        i,(previous,old_common,_)=candidates[0]
        if not (data:=split(native.get("startCriterion") or "",parse)):
            continue
        options,common,minimum=data
        if any(options.get(k)!=v for k,v in previous.items()) or not set(old_common)<=set(common):
            continue
        missing=options.keys()-previous.keys()
        if not missing or not missing<=labels.keys():
            continue
        edits, hosts, facts = [],[],[]
        for klass in sorted(missing):
            mid,dep=options[klass]
            positions=[a for a in native.get("startPosition",()) if a.get("mapId")==mid]
            bridge=bridges.get(q,{}).get(klass)
            if dep is not None:
                if (not bridge or bridge["prendre"]!=dep or bridge["après"] not in by
                    or bridge["prise_suivante"]["carte"]!=mid or not bridge["relais_au_même_pnj_possible"]
                    or bridge["départ"]["carte"]!=mid or bridge["départ"]["pnj"]!=bridge["prise_suivante"]["pnj"]):
                    break
                positions=[a for a in positions if a.get("npcId")==bridge["prise_suivante"]["pnj"]]
            if len(positions)!=1:
                break
            actor=positions[0]["npcId"]
            name=n["npcs"].get(actor,{}).get("nom")
            loc=n["mapsinformation"].get(mid,{})
            xy=tuple(loc.get(k) for k in ("posX","posY"))
            if not name or not all(type(v) is int and abs(v)<=1000 for v in xy):
                break
            level=f" au niveau {minimum} ou plus" if minimum else ""
            klass_name=labels[klass]
            point=f"[{xy[0]}, {xy[1]}]"
            if dep:
                sequence=_render_journal(n,journal,dep)
                quest=n["quests"][dep].get("nom")
                previous_quest=n["quests"][bridge["après"]].get("nom")
                if not sequence or not quest or not previous_quest:
                    break
                host=[f"{klass_name} uniquement · Après « {previous_quest} », prends « {quest} » auprès de "
                      f"{name} {point} si la quête est proposée. Suis les objectifs actifs dans le journal.",
                      *sequence,
                      f"{klass_name} uniquement · Une fois « {quest} » rendue, reprends le dialogue de "
                      f"{name} {point} pour lancer « {native['nom']} » si elle est proposée."]
                hosts.append((bridge["après"],host))
                edits.append(f"{klass_name} : termine « {quest} », puis parle à {name} {point}{level}.")
            else:
                edits.append(f"{klass_name} : lance cette quête auprès de {name} {point}{level}. "
                             "Suis les objectifs de ta classe, pas les dialogues d’exemple d’une autre classe.")
            facts.append(dict(classe=klass, quête=q, carte=mid, pnj=actor, quête_intercalaire=dep,
                              fiche_hôte=bridge["après"] if dep else None, niveau=minimum))
        else:
            if len(r.get("prealables_affichables",()))+len(edits)>256:
                continue
            if any(len(by[h]["actions_locales"])+len(notes)>850 or any(len(x)>1100 for x in notes)
                   for h,notes in hosts):
                continue
            old[i]="|".join("("+("&".join([f"PG={k}",f"Pm={m}"]+([f"Qf={z}"] if z else [])))+")"
                            for k,(m,z) in sorted(options.items()))
            old.extend(a for a in common if a not in old)
            before=r.setdefault("prealables_affichables",[])
            before.extend(x for x in edits if x not in before)
            for h,notes in hosts:
                lines=by[h]["actions_locales"]
                lines.extend(x for x in notes if x not in lines)
            added.extend(facts)
    return copy,added


def structural_rows(plan):
    """Model implicit quests in chronology only; they are not guide cards."""
    rows=list(plan["etapes"])
    seen={r["quete"] for r in rows}
    rank={r["quete"]:i for i,r in enumerate(rows)}
    extra=[]
    for q,bs in plan.get("relais_de_classe",{}).get("variantes",{}).items():
        for k,r in bs.items():
            dep=r["prendre"]
            if dep in seen or q not in rank or r["après"] not in rank or rank[r["après"]]>=rank[q]:
                continue
            # Prove this class branch really survived the editor.
            token=f"Qf={dep}"
            if not any(token in group.split("&") and f"PG={k}" in group.split("&")
                       for a in rows[rank[q]]["conditions_a_verifier"] for group in re.findall(r"\(([^()]*)\)",a)):
                continue
            extra.append((rank[r["après"]]+1,{"quete":dep,"conditions_a_verifier":[f"PG={k}"],
                         "prerequis":[r["après"]],"ordre_avant":[]}))
            seen.add(dep)
    for i,r in sorted(extra,key=lambda x:(x[0],x[1]["quete"]),reverse=True):
        rows.insert(i,r)
    return rows

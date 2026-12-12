"""Decode native quest start criteria without choosing class, OR, or phase variants."""
from collections import Counter
import re

QF = re.compile(r"Qf\s*=\s*([1-9]\d*)")
COUNT = re.compile(r"QF\s*>\s*([1-9]\d*)\s*,\s*(\d+)")
ACTIVE = re.compile(r"Qa\s*=\s*([1-9]\d*)")
NEGATIVE = re.compile(r"(Qa|Qf)\s*!\s*([1-9]\d*)")
PHASE = re.compile(r"Qo\s*(>=|<=|=|<|>)\s*([1-9]\d*)")
SUCCESS = re.compile(r"OA\s*=\s*([1-9]\d*)")
LEVEL = re.compile(r"PL\s*(>=|<=|=|<|>)\s*(\d+)")
CLASS = re.compile(r"PG\s*=\s*([1-9]\d*)")
OBJECT = re.compile(r"PO\s*([=!])\s*([1-9]\d*)")


MAP = re.compile(r"Pm\s*=\s*([1-9]\d*)")
ATOM = re.compile(r"[A-Za-z][A-Za-z0-9_]*\s*[=!<>][=<>!]?\s*-?\d+(?:\s*,\s*-?\d+)*")


def normalized_choices(expression, *, limit=256):
    """Expand a bounded native AND/OR expression, preserving each correlated branch.

    Unknown atomic codes are kept verbatim. Unknown grammar is rejected, not
    partially interpreted. The result is informational, never new mandatory edges.
    """
    if len(expression)>16000:
        raise ValueError("Critère trop long")

    def expand(text, depth=0):
        text = text.strip()
        if not text or depth>64:
            raise ValueError("Critère vide ou trop profond")
        if ATOM.fullmatch(text):
            return {frozenset({re.sub(r"\s+", "", text)})}
        level=0
        enclosed=text.startswith("(")
        marks={"|":[], "&":[]}
        for i,c in enumerate(text):
            if c=="(":
                level+=1
            elif c==")":
                level-=1
                if level<0:
                    raise ValueError("Parenthèse inattendue")
                if not level and i!=len(text)-1:
                    enclosed=False
            elif c in marks and not level:
                marks[c].append(i)
        if level:
            raise ValueError("Parenthèse non fermée")
        for op in ("|","&"):
            if not marks[op]:
                continue
            boundaries=[-1,*marks[op],len(text)]
            result=set() if op=="|" else {frozenset()}
            for a,b in zip(boundaries,boundaries[1:]):
                piece=expand(text[a+1:b],depth+1)
                if op=="|":
                    result.update(piece)
                else:
                    if len(result)*len(piece)>limit:
                        raise ValueError("Trop de combinaisons")
                    result={x|y for x in result for y in piece}
                if len(result)>limit:
                    raise ValueError("Trop de combinaisons")
            return result
        if enclosed:
            return expand(text[1:-1],depth+1)
        raise ValueError("Syntaxe native non interprétée")
    return sorted(expand(expression),key=lambda branch: tuple(sorted(branch)))


def classify(token,tables,pure,owners,active,calendar=None,decode_alignment=None):
    quests, items, successes=(tables[k] for k in ("quests","items","achievements"))
    if (m:=QF.fullmatch(token)) and int(m[1]) in quests:
        typed=dict(type="fin_de_quête",quête=int(m[1]))
    elif (m:=COUNT.fullmatch(token)) and int(m[1]) in quests:
        p,n=int(m[1]),int(m[2])
        typed=dict(type="nombre_de_fins",quête=p,minimum=n+1)
    elif (m:=ACTIVE.fullmatch(token)) and int(m[1]) in quests:
        typed=dict(type="quête_active",quête=int(m[1]))
    elif (m:=NEGATIVE.fullmatch(token)) and int(m[2]) in quests:
        typed=dict(type="quête_inactive" if m[1]=="Qa" else "quête_non_terminée",quête=int(m[2]))
    elif (m:=PHASE.fullmatch(token)) and len(active)==1 and (host:=owners.get(int(m[2]))) in active:
        typed=dict(type="phase_active",quête=host,objectif=int(m[2]),comparaison=m[1])
    elif (m:=SUCCESS.fullmatch(token)) and int(m[1]) in successes:
        aid=int(m[1])
        parents=pure.get(aid,[])
        typed=dict(type="succès_requis",succès=aid,objectif_quêtes=parents,valider_le_succès=True)
    elif (m:=LEVEL.fullmatch(token)) and 0<=int(m[2])<=200:
        typed=dict(type="niveau",comparaison=m[1],valeur=int(m[2]))
    elif m:=CLASS.fullmatch(token):
        typed=dict(type="classe",classe=int(m[1]))
    elif (m:=OBJECT.fullmatch(token)) and int(m[2]) in items:
        typed=dict(type="objet_en_inventaire",objet=int(m[2]),présence=m[1]=="=")
    elif (m:=MAP.fullmatch(token)) and int(m[1]) in tables.get("mapsinformation", {}):
        typed=dict(type="carte",carte=int(m[1]))
    elif calendar and token in calendar:
        typed=dict(type="repère_almanax",**calendar[token])
    elif decode_alignment is not None and (alignment:=decode_alignment(token)) is not None:
        typed=alignment
    elif token=="PZ=1":
        typed=dict(type="abonnement")
    elif token=="BT=1":
        typed=dict(type="condition_toujours_vraie")
    else:
        return None
    return typed

def compile_conditions(knowledge, required, *, calendar=None, decode_alignment=None):
    tables=knowledge["tables"]
    pure=knowledge["index"]["succès_réductibles_à_des_quêtes"]
    quests,steps,objectives=(tables[k] for k in ("quests","queststeps","questobjectives"))
    owners={}
    for oid,row in objectives.items():
        step=steps.get(row.get("stepId"),{})
        if oid in step.get("objectiveIds",()):
            owners[oid]=step.get("questId")
    records={}
    totals=Counter()
    for q,r in sorted(quests.items()):
        dates=(calendar or {}).get(q,{})
        text=r.get("startCriterion") or ""
        atoms,choices=required(text)
        understood=[]
        unknown=[]
        extensions={}
        active={int(m[1]) for a in atoms if (m:=ACTIVE.fullmatch(a))}
        for token in sorted(atoms):
            typed=classify(token,tables,pure,owners,active,dates,decode_alignment)
            if typed is None:
                unknown.append(token)
                continue
            if typed["type"]=="nombre_de_fins" and typed["minimum"]==1 and typed["quête"]!=q:
                extensions[token]=dict(kind="une_fin",quests=[typed["quête"]])
            if typed["type"]=="succès_requis":
                parents=typed["objectif_quêtes"]
                if parents and q not in parents and all(p in quests for p in parents):
                    extensions[token]=dict(kind="succès",success=typed["succès"],quests=parents)
            understood.append(dict(critère=token,**typed))
            totals[typed["type"]]+=1
        records[q]=dict(critère_natif=text,conditions_expliquées=understood,alternatives_non_tranchées=sorted(choices),
                        conditions_non_interprétées=unknown,prérequis_vérifiés_supplémentaires=extensions)
        if choices:
            try:
                ways = normalized_choices(text)
            except ValueError as exc:
                records[q]["alternatives_structurées"]=dict(erreur=str(exc),branches=[])
                continue
            mandatory=set.intersection(*(set(way) for way in ways))
            branches=[]
            for way in ways:
                branch_active={int(m[1]) for a in way if (m:=ACTIVE.fullmatch(a))}
                branch, raw=[],[]
                for token in sorted(way-mandatory):
                    typed=classify(token,tables,pure,owners,branch_active,dates,decode_alignment)
                    if typed is None:
                        raw.append(token)
                    else:
                        branch.append(dict(critère=token,**typed))
                branches.append(dict(tous=branch,non_interprétés=raw))
            records[q]["alternatives_structurées"]=dict(
                communs=sorted(mandatory),
                branches=branches,
                condition_commune_non_interprétée=sorted(
                    mandatory - {re.sub(r"\s+", "", condition["critère"]) for condition in understood}),
            )
    unknown_in_any=set()
    reasons=Counter()
    for q,r in records.items():
        union=set(r["conditions_non_interprétées"])
        struct=r.get("alternatives_structurées",{})
        if r["alternatives_non_tranchées"]:
            if not struct.get("branches"):
                union.add("syntax")
            else:
                union.update(struct.get("condition_commune_non_interprétée",()))
                for b in struct["branches"]:
                    union.update(b["non_interprétés"])
        if union:
            unknown_in_any.add(q)
            families={m[0] if (m:=re.match(r"[A-Za-z]+",t)) else "syntaxe" for t in union}
            reasons.update(families)
    return dict(
        stats=dict(quêtes=len(records),sans_condition=sum(not d["critère_natif"] for d in records.values()),
                   quêtes_avec_code_inconnu_y_compris_branches=len(unknown_in_any),
                   codes_inconnus_par_nombre_de_quêtes=dict(reasons.most_common()),
                   conditions_lisibles=sum(not d["conditions_non_interprétées"] and not d["alternatives_non_tranchées"]
                                          for d in records.values()),
                   quêtes_avec_alternative=sum(bool(d["alternatives_non_tranchées"]) for d in records.values()),
                   quêtes_avec_code_non_interprété=sum(bool(d["conditions_non_interprétées"]) for d in records.values()),
                   alternatives_structurées=sum(bool(d.get("alternatives_structurées",{}).get("branches"))
                                                  for d in records.values()),
                   alternatives_entièrement_interprétées=sum(
                       not a["condition_commune_non_interprétée"]
                       and not any(b["non_interprétés"] for b in a["branches"])
                       for d in records.values()
                       if (a:=d.get("alternatives_structurées",{})).get("branches")),
                   codes_expliqués=dict(sorted(totals.items())),
                   relations_ordre_supplémentaires=sum(len(d["prérequis_vérifiés_supplémentaires"])
                                                       for d in records.values())),
        quêtes=records)


def render_choice_notes(row, record, tables, objective_label):
    """Explain only fully legible choices. Never schedule or select a branch."""
    choice=record.get("alternatives_structurées") or {}
    ways=choice.get("branches", [])
    if not 2 <= len(ways) <= 6 or any(w["non_interprétés"] for w in ways):
        return None
    if choice["condition_commune_non_interprétée"] or any(
        c["type"] not in {"fin_de_quête", "niveau", "condition_toujours_vraie"}
        for c in record["conditions_expliquées"]
    ):
        # An alternative must not conceal a remaining item, subscription, etc.
        return None
    alternatives=[]
    for way in ways:
        facts=way["tous"]
        if not facts:
            return None
        parts=[]
        phase=[f for f in facts if f["type"]=="phase_active"]
        if phase and (len(phase)!=1 or len(facts)!=2
                      or not any(f["type"]=="quête_active" and f["quête"]==phase[0]["quête"] for f in facts)):
            return None
        for fact in facts:
            kind=fact["type"]
            if kind in {"fin_de_quête","quête_active"}:
                name=tables["quests"].get(fact["quête"],{}).get("nom")
                if not name:
                    return None
                if kind=="fin_de_quête":
                    parts.append(f"avoir terminé « {name} »")
                elif phase:
                    f=phase[0]
                    label=objective_label(f["quête"],f["objectif"],f["comparaison"])
                    if not label:
                        return None
                    parts.append(f"avoir « {name} » encore active après l’objectif « {label} »")
                else:
                    parts.append(f"avoir « {name} » active")
            elif kind=="phase_active":
                continue
            elif kind=="objet_en_inventaire":
                name=tables["items"].get(fact["objet"],{}).get("nom")
                if not name:
                    return None
                parts.append(f"{'avoir' if fact['présence'] else 'ne pas avoir'} « {name} » en inventaire")
            else:
                return None
        alternatives.append(" ET ".join(parts))
    if len(set(alternatives))!=len(ways):
        return None
    lines=[f"Au lancement, en plus des autres prérequis, il suffit de remplir l’une de ces options : {' OU '.join(alternatives)}."]
    if len(lines[0])>640:
        lines=["Au lancement, en plus des autres prérequis, remplis l’une de ces options :",*(f"Option {i} : {line}."
               for i,line in enumerate(alternatives,1))]
    if any(len(line)>1000 for line in lines):
        return None
    before=row["prealables_affichables"]
    native_alternatives=set(record["alternatives_non_tranchées"])
    def comparable(s):
        return re.sub(r"\s+","",s)
    known={comparable(s) for s in native_alternatives}
    if row.get("conditions_a_verifier") and all(comparable(s) in known for s in row["conditions_a_verifier"]):
        before[:]=[line for line in before if not line.startswith(
            "Vérifier la condition de lancement dans Quêtes : choix, personnage ou objectif en cours.")]
    before[0:0]=lines
    return lines


def phase_labels(tables, baseline, journal, array):
    """Accept Qo> only when the parent journal confirms an ordered cutoff twice."""
    def subset(q, quests, steps):
        result=[]
        for sid in array(quests.get(q,{}),"stepIds"):
            step=steps.get(sid,{})
            if step.get("questId")!=q:
                return None
            result.extend((sid, oid) for oid in array(step,"objectiveIds"))
        return result

    def label(q, oid, op):
        if op!=">":
            return None
        links=subset(q,tables["quests"],tables["queststeps"])
        if not links or links!=subset(q,baseline["quests"],baseline["quest_steps"]):
            return None
        ids=[o for _,o in links]
        if ids.count(oid)!=1 or len(ids)!=len(set(ids)):
            return None
        cut=ids.index(oid)
        if cut+1==len(ids) or any(o>oid for o in ids[:cut]) or any(o<=oid for o in ids[cut+1:]):
            return None
        objective=tables["questobjectives"].get(oid,{})
        if objective.get("stepId") != links[cut][0]:
            return None
        return journal["objectifs_expliqués"].get(oid,{}).get("titre")
    return label


def preserve_common_launch_order(rows, records, baseline):
    """Add only host-before-card edges required in *all* verified options.

    A required active host does not need to be finished. Items, class-specific
    paths, an unknown branch, or a missing host never insert another quest.
    """
    present={r["quete"] for r in rows}
    notes={}
    for row in rows:
        q=row["quete"]
        fact=records.get(q,{})
        ways=fact.get("alternatives_structurées",{}).get("branches",[])
        if (len(ways)<2 or any(w["non_interprétés"] for w in ways)
                or fact["critère_natif"]!=(baseline.get(q,{}).get("startCriterion") or "")):
            continue
        necessary=set.intersection(*(
            {a["quête"] for a in w["tous"] if a["type"] in {"quête_active", "fin_de_quête"}}
            for w in ways))
        proven=(necessary-{q}) & present
        if not proven:
            continue
        missing=proven - set(row["prerequis"])
        row["ordre_avant"]=sorted(set(row.get("ordre_avant",())) | missing)
        notes[q]=sorted(proven)
    return notes

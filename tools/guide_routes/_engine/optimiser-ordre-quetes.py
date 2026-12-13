#!/usr/bin/env python3
"""Compute a conservative quest order from Atlas' extracted native endpoints."""
from argparse import ArgumentParser
from collections import Counter
from copy import deepcopy
from dataclasses import dataclass
from functools import lru_cache
from hashlib import sha256
from pathlib import Path
import re
import runpy

ROOT=Path(__file__).resolve().parent
BASE=runpy.run_path(str(ROOT/"integrer-source-aventure.py"))
EXT=runpy.run_path(str(ROOT/"extraire-reperes-quetes.py"))
ORDER=runpy.run_path(str(ROOT/"ordonner-conditions.py"))
PREP=runpy.run_path(str(ROOT/"generer-checklist-zones.py"))
LOAD,ENCODE=BASE["load"],BASE["encode"]
QF=re.compile(r"Qf=([1-9]\d*)")
PL=re.compile(r"PL(>=|>)(0|[1-9]\d{0,2})")
# The initial router never displaces a card whose start/resume is editorially
# bound to a different card, travel method, chosen profile, or shared combat.
PROTECTED=re.compile(r"^(?:Bellaphone uniquement|Passage partagé possible|Alignement |Ivoire · Si tu suis|"
                     r"Si tu viens de prendre|Reprise ·|Interruption ·|À lancer avant de rendre|"
                     r"Si .* à l’étape|Dofus .* · À regrouper)",re.I)


@dataclass(frozen=True)
class Place:
    map_id: int
    world: int
    x: int
    y: int


@dataclass(frozen=True)
class Stop:
    take: Place|None
    turn_in: Place|None


def cost(a,b):
    if a is None or b is None or a.world!=b.world:
        return None
    if a.map_id==b.map_id:
        return 0
    # Lower-bound grid proxy, not a path: distinct rooms never collapse to 0.
    return max(1,abs(a.x-b.x)+abs(a.y-b.y))


def place(table,map_id):
    row=table[map_id]
    values=[row.get(k) for k in ("worldMap","posX","posY")]
    if all(type(v) is int for v in values) and all(abs(v)<=1000 for v in values[1:]):
        return Place(map_id,*values)
    return None


def simple_rules(expression):
    """Recognize flat mandatory completion/level constraints, never OR/conditions by guess."""
    text=re.sub(r"\s+","",expression or "")
    done,level,premium=set(),None,False
    if not text:
        return done,0,False
    for atom in text.split("&"):
        if match:=QF.fullmatch(atom):
            q=int(match[1])
            if q in done:return None
            done.add(q)
        elif (match:=PL.fullmatch(atom)) and level is None:
            level=int(match[2])+(match[1]==">")
            if not 1<=level<=200:return None
        elif atom=="PZ=1" and not premium:
            premium=True
        else:
            return None
    return done,level or 0,premium


def completed_atoms(expression):
    """Extract Qf from flat conjunctive criteria even if another atom is not supported.
    Never extract a mandatory dependency out of a disjunction.
    """
    s=re.sub(r"\s+","",expression or "")
    if any(c in s for c in "()|"):
        return set()
    return {int(m[1]) for a in s.split("&") if (m:=QF.fullmatch(a))}


def return_anchors(data, baseline, decoded, array):
    """Exact 'return to NPC' marker: final native objective and agreeing snapshot."""
    anchors={}
    for q,r in data["quests"].items():
        if r.get("isEvent"):
            continue
        def final(quest,steps,objectives):
            ids=array(quest,"stepIds")
            if not ids:
                return None
            sid=ids[-1]
            step=steps.get(sid,{})
            objectives_ids=array(step,"objectiveIds")
            if step.get("questId")!=q or not objectives_ids:
                return None
            oid=objectives_ids[-1]
            obj=objectives.get(oid,{})
            params=obj.get("parameters",{})
            if (obj.get("typeId")!=9 or obj.get("id")!=oid or obj.get("stepId")!=sid
                    or params.get("numParams")!=1 or params.get("dungeonOnly")):
                return None
            mid,npc=obj.get("mapId"),params.get("parameter0")
            if not (type(mid) is int and mid>0 and type(npc) is int and npc>0):
                return None
            return oid,sid,mid,npc
        end=final(r,data["queststeps"],data["questobjectives"])
        if end is None or end!=final(baseline["quests"].get(q,{}),baseline["quest_steps"],
                                     baseline["quest_objectives"]):
            continue
        oid,_sid,mid,npc=end
        fact=decoded.get(oid,{})
        if (fact.get("genre")=="dialogue" and fact.get("carte")==mid
                and fact.get("entités",{}).get("pnj")==npc
                and mid in data["mapsinformation"] and npc in data["npcs"]):
            anchors[q]=(mid,npc)
    return anchors


def constraints(plan,data,fr,*,verified_returns=None):
    cards=plan["etapes"]
    rank={r["quete"]:i for i,r in enumerate(cards)}
    if len(rank)!=len(cards):
        raise ValueError("ID de quête dupliqué")
    stops,bands,deps,holds={},{},{},{}
    packed={q for b in plan.get("blocs_de_récompense",()) for q in (*b["ordre"],b["quête_repère"])}
    for r in cards:
        q=r["quete"]; native=data["quests"].get(q,{})
        declared=r.get("conditions_a_verifier") or []
        raw=native.get("startCriterion") or ""
        edges=set(r.get("prerequis") or ())|set(r.get("ordre_avant") or ())
        edges|=set(ORDER["PROPOSED_GATES"].get(q,()))|set(ORDER["REQUIRED_COMPLETIONS"].get(q,()))
        edges|=completed_atoms(raw)
        for expr in declared:
            edges|=completed_atoms(expr)
        edges.update(prev for _,prev in ORDER["class_branches"](declared).values() if prev)
        if q in edges:
            raise ValueError(f"Quête dépendant d’elle-même : {q}")
        deps[q]=edges & rank.keys()
        incomplete=edges-rank.keys()
        pickup,finish=EXT["extract_endpoints"](data,q)
        finish=finish or (verified_returns or {}).get(q)
        a,b=(place(data["mapsinformation"],x[0]) if x else None for x in (pickup,finish))
        if a or b:stops[q]=Stop(a,b)
        safe=simple_rules(raw)
        declared_rules=[simple_rules(x) for x in declared]
        indicative=native.get("levelMin")
        displayed=r.get("niveau_indicatif")
        required=r.get("niveau_requis")
        valid_level=lambda v:type(v) is int and 1<=v<=200
        # Numeric conflicts in independent source descriptions, optional routes,
        # non-flat criteria, conditional room changes and known editorial gates are fixed.
        if r.get("enchaînement_mécanisme"):
            holds[q]="enchaînement_juste_après_la_grille"
        elif r.get("préparation_de_succès") or r.get("pause_de_journal"):
            holds[q]="lot_et_pause_de_progression"
        elif r.get("bloc_actif"):
            holds[q]="ouverture_et_rendu_du_bloc_actif"
        elif q in packed:
            holds[q]="bloc_dofus_sur_passage_documenté"
        elif incomplete:
            holds[q]="prérequis_hors_profil"
        elif not native or not (a and b):
            holds[q]="trajet_non_cartographié"
        elif safe is None or any(rule is None for rule in declared_rules):
            holds[q]="condition_non_simulée"
        elif any(PROTECTED.search(x) for x in r.get("actions_locales",())):
            holds[q]="passage_éditorial_protégé"
        elif not (valid_level(indicative) and valid_level(displayed)):
            holds[q]="palier_non_documenté"
        elif required is not None and (type(required) is not int or not 0<=required<=200):
            holds[q]="seuil_de_lancement_non_documenté"
        else:
            minimum=max(rule[1] for rule in (safe,*declared_rules))
            if minimum>(required or 0) or (required or 0)>displayed:
                holds[q]="seuil_de_lancement_à_relire"
                continue
            premium=any(rule[2] for rule in (safe,*declared_rules))
            # Both bands must agree within a permutation. A native level
            # alone cannot override the progression chosen in the guide.
            bands[q]=(stops[q].take.world,minimum,premium,required or 0,
                      (indicative-1)//10,(displayed-1)//10)
    # A previous reminder is a placement constraint: never move its target
    # in front of the reminder; likewise preserve the order of earlier prose
    # with a quest title bracketed in French quotes and start/finish wording.
    for cue in [*EXT["extract"](cards,data,fr,same_map_other_npc=True),*EXT["extract_independent"](cards,data,fr)]:
        if not cue.get("statut_differe"):
            deps[cue["suivante"]].add(cue["source"])
    title_index={EXT["_normalize"](r["nom"]):r["quete"] for r in cards} if len(cards) else {}
    for card in cards:
        q=card["quete"]
        for line in card.get("actions_locales",()):
            if not re.search(r"\b(?:prendre|prends|lancer|rendre|rends|ouvre|signale|reprends|après|avant|groupé)\b",line,re.I):
                continue
            for title in re.findall(r"«\s*([^»]+?)\s*»",line):
                t=title_index.get(EXT["_normalize"](title))
                if t is None or t==q:continue
                later,earlier=(t,q) if rank[t]>rank[q] else (q,t)
                deps[later].add(earlier)
    for q,(fixed,_) in ORDER["ROUTE_PRIORITIES"].items():
        if q in rank: holds[q]="priorité_de_progression"
        if fixed in rank: holds[fixed]="priorité_de_progression"
    # If the existing projection lacks proof of an order, don't invent a fix
    # inside a scoring pass: isolate its two endpoints and report the gap.
    inversions=violations(list(rank),deps)
    for parent,q in inversions:
        holds[parent]=holds[q]="ordre_existant_à_revoir"
    return stops,bands,deps,holds,inversions


def violations(order,deps):
    rank={q:i for i,q in enumerate(order)}
    return sorted((p,q) for q,parents in deps.items() for p in parents if rank[p]>=rank[q])


def transfer(stops,a,b):
    sa,sb=stops.get(a),stops.get(b)
    return cost(sa.turn_in,sb.take) if sa and sb else None


def handoff_score(stops,a,b):
    """Known return-to-pickup boundary: map changes first, distance proxy second."""
    value=transfer(stops,a,b)
    if value is None:
        return None
    return int(stops[a].turn_in.map_id!=stops[b].take.map_id),value


def order_score(stops,route):
    vals=[v for a,b in zip(route,route[1:]) if (v:=handoff_score(stops,a,b)) is not None]
    return (sum(v[0] for v in vals),sum(v[1] for v in vals)),len(vals)


def order_cost(stops,route):
    score,known=order_score(stops,route)
    return score[1],known


def minimum_window(chunk,left,right,deps,measure,*,tie_by_id=False):
    """Exact precedence-safe minimum for known boundary costs."""
    n=len(chunk); pos={q:i for i,q in enumerate(chunk)}
    masks=[sum(1<<pos[p] for p in deps[q] if p in pos) for q in chunk]
    total=(1<<n)-1
    tie=chunk if tie_by_id else range(n)

    @lru_cache(maxsize=None)
    def visit(mask,last):
        parent=left if last<0 else chunk[last]
        if mask==total:
            z=measure(parent,right)
            return (*z,0,()) if z is not None else None
        best=None
        for i,q in enumerate(chunk):
            bit=1<<i
            if (mask&bit) or masks[i]&~mask:
                continue
            step=measure(parent,q)
            if step is None:continue
            tail=visit(mask|bit,i)
            if tail is None:continue
            candidate=step[0]+tail[0],step[1]+tail[1],abs(mask.bit_count()-i)+tail[2],(tie[i],*tail[3])
            if best is None or candidate<best:best=candidate
        return best
    best=visit(0,-1)
    if best is None:return None
    route=list(best[3]) if tie_by_id else [chunk[i] for i in best[3]]
    return best[:2],route


def best_window(chunk,left,right,stops,deps):
    """Keep the original proxy route unless a fully known strict gain exists."""
    original,known=order_score(stops,[left,*chunk,right])
    if known!=len(chunk)+1:
        return list(chunk)
    best=minimum_window(chunk,left,right,deps,lambda a,b:handoff_score(stops,a,b))
    return best[1] if best is not None and best[0]<original else list(chunk)


def optimise(order,stops,bands,deps,holds,window=7):
    if not 2<=window<=8:
        raise ValueError("Fenêtre d’optimisation hors limites (2–8)")
    route=list(order)
    gains=[]
    pinned=lambda q:q in holds or q not in bands
    # Strict lexicographic improvement of known boundary counts and distance
    # over an unchanged footprint terminates. Neither measures internal quest visits.
    changed=True
    while changed:
        changed=False
        for i in range(1,len(route)-2):
            q=route[i]
            if pinned(q):continue
            end=i+1
            while end<min(i+window,len(route)-1) and not pinned(route[end]) and bands[route[end]]==bands[q]:
                end+=1
            for stop in range(end,i+1,-1):
                old=route[i:stop]
                left,right=route[i-1],route[stop]
                # Unknown or cross-world edge freezes that affected boundary.
                before,known=order_score(stops,[left,*old,right])
                if known!=len(old)+1:continue
                new=best_window(old,left,right,stops,deps)
                if new!=old:
                    after,_=order_score(stops,[left,*new,right])
                    route[i:stop]=new
                    gains.append(dict(premiere_fiche=i+1,avant=old,apres=new,
                                      cout_avant=before[1],cout_apres=after[1],
                                      changements_carte_avant=before[0],changements_carte_après=after[0]))
                    changed=True
                    break
    return route,gains


def reindex(plan):
    """Refresh all objective positions after building or moving route cards."""
    rank={r["quete"]:i+1 for i,r in enumerate(plan["etapes"])}
    for row in plan["avis_reperes"].values():
        row["fiche"]=rank[row["ancre"]]
    for objective in plan["objectifs_guides"].values():
        required=set(objective["quetes"])
        objective["fin_du_lot_documente"]=(max((rank[q] for q in required),default=0)
                                          if required<=rank.keys() else None)
    zones=[r["zone"] for r in plan["etapes"] if r.get("zone")]
    if "changements_zone_proxy" in plan["couverture"]:
        plan["couverture"]["changements_zone_proxy"]=sum(a!=b for a,b in zip(zones,zones[1:]))
    return rank


def reindex_bounties(avis,plans):
    for entry in avis["avis"]:
        index=str(entry["id"])
        for profile,name in (("succes","repere_aventure"),("dofus","repere_rush")):
            if entry.get(name) and index in plans[profile]["avis_reperes"]:
                entry[name]["fiche"]=plans[profile]["avis_reperes"][index]["fiche"]


def route_plan(plan,data,fr,window,*,verified_returns=None):
    original=plan["etapes"]
    ids=[row["quete"] for row in original]
    stops,bands,deps,holds,issues=constraints(plan,data,fr,verified_returns=verified_returns)
    result,moves=optimise(ids,stops,bands,deps,holds,window=window)
    if set(result)!=set(ids) or len(result)!=len(ids) or violations(result,deps)!=issues:
        raise ValueError("Réordonnancement non conforme")
    old,seen=order_score(stops,ids); new,after_seen=order_score(stops,result)
    if seen!=after_seen or new>old or bool(moves)!=(new<old):
        raise ValueError("Comparaison de trajet non valide")
    if any(ids[i]!=result[i] for i in range(len(ids)) if ids[i] in holds):
        raise ValueError("Une fiche protégée a bougé")
    output=deepcopy(plan)
    by_id={row["quete"]:row for row in output["etapes"]}
    output["etapes"]=[by_id[q] for q in result]
    if moves:
        reindex(output)
    return output,dict(fiches=len(ids),fiches_deplacees=sum(a!=b for a,b in zip(ids,result)),
                       cout_proxy_avant=old[1],cout_proxy_apres=new[1],
                       changements_carte_avant=old[0],changements_carte_après=new[0],
                       changements_carte_évités=old[0]-new[0],liaisons_comparees=seen,
                       liaisons_total=len(ids)-1,retours_detectes=moves,figees=dict(Counter(holds.values())),
                       cartes_de_rendu_recoupées=sum(q in (verified_returns or {}) for q in ids),
                       incoherences_deja_presentes=issues)


def main():
    cli=ArgumentParser(description=__doc__)
    for key in ("routes","stable","audit","sortie"):
        cli.add_argument("--"+key,type=Path,required=True)
    cli.add_argument("--fenetre",type=int,default=7)
    a=cli.parse_args()
    if a.sortie.resolve() in {a.routes.resolve(),(ROOT/"apercu").resolve()}:
        raise ValueError("Utiliser une sortie distincte du maître")
    a.sortie.mkdir(parents=True,exist_ok=True)
    d,hashes=BASE["tables"](a.stable,("quests","queststeps","questobjectives","npcs","mapsinformation"))
    from hashlib import sha1
    if sha1((a.stable/"fr.bin").read_bytes()).hexdigest()!="341cd2328d5e86a42bcfc8571b6d80117234acee":
        raise ValueError("Bundle de localisation incorrect")
    fr=LOAD(a.stable/"fr-unity.json"); audit=LOAD(a.audit)
    metrics=dict(source=hashes,cout="Changements de carte entre rendu et prise, puis distance proxy ; visites internes et temps non mesurés.",profils={})
    plans={}
    for profile in PREP["PROFILES"]:
        name=profile+".json"
        plan,report=route_plan(LOAD(a.routes/name),d,fr,a.fenetre)
        plans[profile]=plan
        metrics["profils"][profile]=report
    avis=LOAD(a.routes/"avis.json")
    reindex_bounties(avis,plans)
    for folder in ("editorial","apercu"):
        out=a.sortie/folder;out.mkdir(exist_ok=True)
        for profile,plan in plans.items():
            raw=ENCODE(plan)
            if profile=="succes" and folder=="apercu":
                raw=BASE["reader_view"](plan)
            if folder=="apercu" and len(raw)>BASE["LIMIT"]:
                raise ValueError("Aperçu Atlas hors limite")
            (out/(profile+".json")).write_bytes(raw)
            if folder=="apercu":
                prepared=ENCODE(PREP["project"](plan,audit[profile],sha256(raw).hexdigest()))
                if len(prepared)>PREP["LIMIT"]:
                    raise ValueError("Liste de préparatifs hors limite")
                (out/(profile+"-preparatifs.json")).write_bytes(prepared)
        (out/"avis.json").write_bytes(ENCODE(avis))
    (a.sortie/"rapport.json").write_bytes(ENCODE(metrics))
    for k,v in metrics["profils"].items():
        print(k,{a:b for a,b in v.items() if a not in {"retours_detectes","incoherences_deja_presentes"}})


if __name__=="__main__":
    main()

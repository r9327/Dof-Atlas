"""Do not count kills for a quest whose native launch requires the earlier hunt."""
from collections import Counter, defaultdict
from copy import deepcopy
from functools import lru_cache
import re
import unicodedata

PREFIX="Chasse en plusieurs étapes · "
QF=re.compile(r"Qf\s*=\s*([1-9]\d*)")
FARM=re.compile(r"^farm\s*:\s*vaincre\s+(.+)$")
COUNT=re.compile(r"([1-9]\d*)\s*[x×]\s+(.+)")


def normal(s):
    return " ".join("".join(c for c in unicodedata.normalize("NFKD",s.casefold())
                          if not unicodedata.combining(c)).split())


def hard_ancestors(native,parse):
    """Intersection of each branch, never an editorial edge or possible OR."""
    @lru_cache(maxsize=None)
    def direct(q):
        row=native["quests"].get(q,{})
        if not row or row.get("isEvent"):
            return frozenset()
        try:
            forms=parse(row.get("startCriterion") or "BT=1")
            if not forms:
                return frozenset()
            all_sets=[{int(m[1]) for a in branch if (m:=QF.fullmatch(a))
                       and int(m[1]) in native["quests"]} for branch in forms]
            return frozenset(set.intersection(*all_sets))
        except ValueError:
            return frozenset()

    @lru_cache(maxsize=None)
    def paths(q):
        found={}; todo=[(p,(p,q)) for p in sorted(direct(q))]
        for parent,seq in todo:
            if parent in found or parent==q:
                continue
            found[parent]=seq
            todo.extend((prior,(prior,*seq)) for prior in sorted(direct(parent)) if prior not in seq)
        return found
    return paths


def _positive(v):
    return type(v) is int and v>0


def _farm(native,compiled,card):
    q=card["quete"]; row=native["quests"].get(q,{})
    journal=compiled["quêtes"].get(q,{})
    if (not row or row.get("isEvent")
            or not journal.get("journal_relié") or not card.get("zone")
            or card.get("bloc_actif") or card.get("pause_de_journal")
            or card.get("choix_branche_terminer") or card.get("conditions_a_verifier")):
        return None
    anchors=[]
    for i,line in enumerate(card["actions_locales"]):
        if not (m:=FARM.fullmatch(normal(line))) or re.search(r"\b(?:ou|facultatif|optionnel)\b",m[1]):
            continue
        chunks=[COUNT.fullmatch(x.strip()) for x in m[1].split(",")]
        if not all(chunks):
            continue
        names=[a[2].strip() for a in chunks]
        if len(set(names))==len(names):
            anchors.append((i,{m[2].strip():int(m[1]) for m in chunks}))
    if len(anchors)!=1:
        return None
    at,targets=anchors[0]
    facts=[]
    for oid in journal["objectifs"]:
        raw=native["questobjectives"].get(oid,{})
        e=compiled["objectifs_expliqués"].get(oid,{})
        p=raw.get("parameters",{}); d=e.get("entités",{})
        m=d.get("monstre"); count=d.get("quantite")
        name=native["monsters"].get(m,{}).get("nom")
        if not name or normal(name) not in targets:
            continue
        step=raw.get("stepId")
        if (raw.get("typeId")!=14 or e.get("type")!=14 or e.get("genre")!="combat"
                or not _positive(count) or count!=targets[normal(name)]
                or m!=p.get("parameter0") or count!=p.get("parameter1") or p.get("numParams")!=2
                or p.get("dungeonOnly")!=0 or d.get("donjon") or d.get("un_seul_combat")
                or d.get("altération") or d.get("consigne") or raw.get("mapId")!=0 or e.get("carte") is not None
                or step not in row.get("stepIds",()) or native["queststeps"].get(step,{}).get("questId")!=q
                or native["queststeps"].get(step,{}).get("objectiveIds",()).count(oid)!=1):
            return None
        facts.append(dict(quête=q,objectif=oid,monstre=m,nom=name,quantité=count,étape=step))
    if len(facts)!=len(targets) or len({a["monstre"] for a in facts})!=len(facts):
        return None
    return at,facts


def project(plan,native,compiled,parse,*,max_gap=16):
    rows=deepcopy(plan["etapes"])
    cards={c["quete"]:c for c in rows}
    rank={q:i for i,q in enumerate(cards)}
    ancestors=hard_ancestors(native,parse)
    grouped=defaultdict(list)
    blockers=defaultdict(list)
    unresolved=0
    anchors={}
    for q,c in cards.items():
        found=_farm(native,compiled,c)
        if found is None:
            continue
        anchors[q],facts=found
        for a in facts:
            grouped[c["zone"],a["monstre"]].append(a)
    for lst in grouped.values():
        for i,b in enumerate(lst):
            q=b["quête"]; need=ancestors(q)
            prior=[]
            for a in lst[:i]:
                p=a["quête"]
                if not 0<rank[q]-rank[p]<=max_gap:
                    continue
                if p in need and not native["quests"][p].get("repeatType"):
                    prior.append(dict(remise=a,chaîne=list(need[p])))
                else:
                    unresolved+=1
            if prior:
                blockers[q].append(dict(objectif=b,précédents=prior,
                         quantité_sur_les_étapes=b["quantité"]+sum(x["remise"]["quantité"] for x in prior)))
    notices=[]
    for q,groups in blockers.items():
        c=cards[q]
        fresh=sum(s["objectif"]["quantité"] for s in groups)
        show=list(sorted({x["chaîne"][-2] for s in groups for x in s["précédents"]},key=lambda p:rank.get(p,-1)))
        parent=" et ".join(f"« {cards[p]['nom']} »" for p in show if p in cards)
        gate=f" Lance la quête après {parent}." if parent else ""
        text=(f"{PREFIX}{len(groups)} types de monstres reviennent ici. Les victoires des quêtes précédentes "
              f"ne comptent pas pour les {fresh} monstres demandés ici. Attends que l’objectif soit actif.{gate}")
        if text not in c["actions_locales"]:
            at=anchors[q]
            if len(c["actions_locales"])>=850 or len(text)>1100:
                continue
            c["actions_locales"].insert(at,text)
            for s in c.get("succes_donjons",()):
                if s["avant"]>=at:
                    s["avant"]+=1
        notices.append(dict(fiche=q,cibles=groups,nouvelles_cibles=fresh,texte=text))
    return rows,dict(rappels=notices,partages_non_prouvés=unresolved,ordre_modifié=False,
                     nombre_de_combats_non_calculé=True)

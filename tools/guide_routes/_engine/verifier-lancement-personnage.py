"""Evaluate launch guards against an explicit state without filling in missing facts."""
from collections import Counter
import operator
import re
from pathlib import Path
from runpy import run_path

ROOT=Path(__file__).parent
_DATE=run_path(str(ROOT/"compiler-referentiels-natifs.py"))["on_date"]
_CMP={"=":operator.eq,">":operator.gt,">=":operator.ge,"<":operator.lt,"<=":operator.le}


def _get(mapping,key):
    return mapping.get(key) if isinstance(mapping,dict) else None


def _boolean(observed, expected=True):
    return observed is expected if type(observed) is bool else None


def _numeric(observed, expected, op):
    if (type(observed) is not int or observed<0 or type(expected) is not int
            or op not in _CMP):
        return None
    return _CMP[op](observed,expected)


def atom(fact,state,phase_windows):
    k=fact.get("type")
    if k=="condition_toujours_vraie":
        return True
    if k=="abonnement":
        return _boolean(state.get("abonné"))
    if k=="niveau":
        return _numeric(state.get("niveau"),fact.get("valeur"),fact.get("comparaison"))
    if k in {"classe","carte","alignement"}:
        return _numeric(state.get(k),fact.get(k),"=")
    if k=="rang_alignement":
        return _numeric(state.get("rang_alignement"),fact.get("rang"),fact.get("comparaison"))
    if k=="rang_d_ordre":
        # A faction rank is not a rank id, nor is the name of the order.
        return _numeric(state.get("rang_d_ordre_id"),fact.get("code"),"=")
    if k=="succès_requis":
        # Finishing all necessary quests does not prove the actual achievement claim.
        return _boolean(_get(state.get("succès_validés"),fact.get("succès")))
    if k in {"objet_en_inventaire","quantité_en_inventaire"}:
        v=_get(state.get("inventaire"),fact.get("objet"))
        if k=="quantité_en_inventaire":
            return _numeric(v,fact.get("minimum"),">=")
        if type(fact.get("présence")) is not bool:
            return None
        return _numeric(v,0,">" if fact["présence"] else "=")
    if k=="niveau_de_métier":
        return _numeric(_get(state.get("métiers"),fact.get("métier")),fact.get("minimum"),">=")
    if k=="repère_almanax":
        if fact.get("date_civile_non_résolue") or not fact.get("dates_client"):
            return None
        return _DATE(fact["dates_client"],state.get("date_serveur"))
    quest=fact.get("quête")
    q=_get(state.get("quêtes"),quest)
    if not isinstance(q,dict):
        return None
    if k in {"fin_de_quête","quête_non_terminée"}:
        return _boolean(q.get("terminée"),k=="fin_de_quête")
    if k in {"quête_active","quête_inactive"}:
        return _boolean(q.get("active"),k=="quête_active")
    if k=="nombre_de_fins":
        return _numeric(q.get("fins"),fact.get("minimum"),">=")
    if k=="phase_active":
        started=_boolean(q.get("active"))
        if started is not True:
            return started
        op=fact.get("comparaison")
        oid=fact.get("objectif")
        cursor=q.get("objectif_actuel")
        if type(cursor) is not int or cursor<=0:
            return None
        if op=="=":
            return _numeric(cursor,oid,"=")
        if op!=">":
            return None
        for w in phase_windows:
            if w.get("parent")==quest and w.get("seuil")==oid:
                if cursor in w.get("curseurs_après",[]):
                    return True
                if cursor in w.get("curseurs_avant_ou_au_seuil",[]):
                    return False
        # The numerical value of an unrelated objective ID proves nothing.
        return None
    return None


def _label(value):
    return "autorisé" if value is True else "bloqué" if value is False else "non_confirmé"


def assess(record,state=None,phase_windows=()):
    """AND requires every term; OR requires one complete branch, never one atom."""
    state=state if isinstance(state,dict) else {}
    if not isinstance(record,dict) or "critère_natif" not in record:
        return dict(état="non_confirmé",options_autorisées=[],conditions_communes={"non_confirmées":["source absente"]})
    def separate(facts,unclear):
        result=dict(bloquantes=[],non_confirmées=list(dict.fromkeys(unclear)))
        for f in facts:
            answer=atom(f,state,phase_windows)
            if answer is not True:
                result["bloquantes" if answer is False else "non_confirmées"].append(f.get("critère","condition"))
        return result

    common=record.get("conditions_expliquées",[])
    residual=record.get("conditions_non_interprétées",[])
    choices=record.get("alternatives_non_tranchées",[])
    options=record.get("alternatives_structurées",{})
    ways=options.get("branches",[])
    if ways:
        # Distinguish shared atoms from per-branch atoms. Preserve any missing
        # shared atom as unknown, even when a branch itself passes.
        shared=set(options.get("communs",[]))
        common=[f for f in common if re.sub(r"\s+","",f.get("critère","")) in shared]
        opaque=shared-{re.sub(r"\s+","",f.get("critère","")) for f in common}
        guards=separate(common,[*sorted(opaque),*options.get("condition_commune_non_interprétée",[])])
    else:
        guards=separate(common,residual)
    valid=[]
    option_notes=[]
    for i,b in enumerate(ways,1):
        more=separate(b.get("tous",[]),b.get("non_interprétés",[]))
        conditional=False if more["bloquantes"] else None if more["non_confirmées"] else True
        if conditional is True:
            valid.append(i)
        option_notes.append(dict(branche=i,état=_label(conditional),**more))
    unknown_syntax=bool(choices and not ways)
    if unknown_syntax:
        guards["non_confirmées"].append("syntaxe d’une alternative non modélisée")
    if record["critère_natif"] and not any((common,residual,choices,ways)):
        guards["non_confirmées"].append("critère natif non interprété")
    if guards["bloquantes"] or (ways and all(b["état"]=="bloqué" for b in option_notes)):
        state_word="bloqué"
    elif guards["non_confirmées"] or (ways and not valid):
        state_word="non_confirmé"
    else:
        state_word="autorisé"
    return dict(état=state_word,conditions_communes=guards,
                options_autorisées=valid if state_word=="autorisé" else [],alternatives=option_notes)


def audit_state_empty(compiled, windows):
    """No branch may be declared ready merely from missing player data."""
    counts=Counter()
    for q,r in compiled["quêtes"].items():
        outcome=assess(r,None,windows["fenêtres"].get(q,()))
        counts[outcome["état"]]+=1
    return dict(counts)

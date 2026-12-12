"""Combine independent facts; a possible fight stays locked until its inputs hold."""
from collections import Counter


def verify_now(fight, items, state=None):
    """Check an explicit state, never infer what the character owns or has active."""
    if state is None:
        return dict(état="personnage_non_vérifié",
                    conditions=["les deux objectifs actifs","accès au donjon","réglage de l’idole si requis"])
    reasons=[]
    targets=fight["objectifs"]
    if len(targets)!=2 or targets[0]["quête"]==targets[1]["quête"]:
        return dict(état="combinaison_invalide",conditions=["deux quêtes distinctes requises"])
    if state.get("carte")!=fight.get("carte"):
        reasons.append("carte de combat non atteinte")
    if fight.get("donjon") is not None and state.get("donjon")!=fight["donjon"]:
        reasons.append("donjon non confirmé")
    goals=state.get("objectifs_actifs") or {}
    for a in targets:
        if goals.get(a["quête"])!=a["objectif"]:
            reasons.append(f"objectif {a['objectif']} non confirmé actif")
    effects={a.get("altération") for a in targets if a.get("altération")}
    if len(effects)>1:
        reasons.append("deux idoles incompatibles")
    elif effects:
        effect=next(iter(effects))
        reference=items.get(effect,{})
        if fight["carte"] not in reference.get("cartes",()):
            reasons.append("objet et carte d’activation non recoupés")
        elif state.get("altération_active") not in (effect,None):
            reasons.append("autre idole active")
        elif state.get("altération_active")!=effect:
            inventory=state.get("inventaire") or {}
            if inventory.get(reference["objet"],0)<1:
                reasons.append("idole ni active ni présente en inventaire")
            else:
                reasons.append("idole à activer avant le combat")
    return dict(état="compatible_dans_le_modèle" if not reasons else "non_confirmé",conditions=reasons)


def review(fights, windows, activations, preparations):
    """Carry the evidence and gaps to the planner, without suggesting a detour."""
    observed=[]
    totals=Counter()
    for c in fights["candidats"]:
        effects={x.get("altération") for x in c["objectifs"] if x.get("altération")}
        facts=[f for q in c["objectifs"] for f in windows["fenêtres"].get(q["quête"],())]
        if len(effects)!=1:
            continue
        key=next(iter(effects))
        item=activations.get(key,{})
        reasons=[]
        if c["carte"] not in item.get("cartes",()):
            reasons.append("carte d’activation non recoupée")
        prep=preparations.get(key)
        if not prep or prep["état"]=="aucune_recette_recoupée":
            reasons.append("origine de l’objet non recoupée")
        if not facts:
            reasons.append("pas de fenêtre de prise repérée dans les deux quêtes")
        elif not any(f["prise_même_carte"] for f in facts):
            reasons.append("carte de la prise pendant la phase non attestée")
        reasons.append("état réel du personnage non vérifié")
        totals.update(reasons)
        observed.append(dict(monstre=c["monstre"],carte=c["carte"],donjon=c["donjon"],idole=c["idole"],
                             objet=item.get("objet"),préparation=prep,fenêtres=facts,
                             quêtes=[q["quête"] for q in c["objectifs"]],profils=c["profils"],
                             conditions_non_prouvées=reasons,proposition_autorisée=False))
    return dict(analyses=observed,blocages=dict(totals))

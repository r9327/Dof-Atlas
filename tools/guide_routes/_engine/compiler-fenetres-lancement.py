"""Model native quest launch windows without assuming a character's progress."""
import re
from collections import Counter

ALLOWED={
    "fin_de_quête","nombre_de_fins","quête_active","quête_inactive",
    "quête_non_terminée","phase_active","niveau","classe","carte",
    "abonnement","condition_toujours_vraie","objet_en_inventaire","succès_requis",
}


def collect(native, baseline, compiled, conditions, array):
    """Emit the proven opening event plus unsatisfied guards; alternatives stay distinct."""
    quests=native["quests"]
    objects=native["questobjectives"]
    old=baseline["quests"]

    def trace(q, qs, ss):
        result=[]
        for sid in array(qs.get(q,{}),"stepIds"):
            step=ss.get(sid,{})
            if step.get("questId")!=q:
                return None
            result += [(sid,oid) for oid in array(step,"objectiveIds")]
        return result or None

    def choice_parts(record):
        common=record["conditions_expliquées"]
        normal=record.get("alternatives_structurées",{})
        if normal.get("branches"):
            common=[f for f in common if re.sub(r"\s+","",f["critère"]) in normal["communs"]]
            return [(common+b["tous"],*b["non_interprétés"],*normal["condition_commune_non_interprétée"])
                    for b in normal["branches"]]
        if record["alternatives_non_tranchées"]:
            return []
        return [(common,*record["conditions_non_interprétées"])]

    counters=Counter()
    windows={}
    for q,r in sorted(quests.items()):
        rec=conditions["quêtes"][q]
        qold=old.get(q)
        if not qold or (qold.get("startCriterion") or "")!=rec["critère_natif"]:
            continue
        if r.get("isEvent") or qold.get("isEvent"):
            continue
        for index,(atoms,*opaque) in enumerate(choice_parts(rec),1):
            active={f["quête"] for f in atoms if f["type"]=="quête_active"}
            cuts=[a for a in atoms if a["type"]=="phase_active"]
            # Don't guess the owner of the game's global Qo cursor.
            if not cuts:
                continue
            counters["branches_avec_phase"]+=1
            if len(cuts)!=1 or len(active)!=1 or opaque or any(a["type"] not in ALLOWED for a in atoms):
                counters["branche_de_lancement_incomplète"]+=1
                continue
            phase=cuts[0]
            parent,limit=phase["quête"],phase["objectif"]
            if parent not in active or parent==q or phase["comparaison"]!=">" or quests.get(parent,{}).get("isEvent"):
                counters["comparaison_ou_parent_non_prouvé"]+=1
                continue
            if (not (seq:=trace(parent,quests,native["queststeps"]))
                    or seq!=trace(parent,old,baseline["quest_steps"])):
                counters["journal_différent"]+=1
                continue
            ids=[oid for _,oid in seq]
            if len(ids)!=len(set(ids)) or limit not in ids:
                counters["objectif_ambigu"]+=1
                continue
            k=ids.index(limit)
            if k+1==len(ids) or any(v>limit for v in ids[:k]) or any(v<=limit for v in ids[k+1:]):
                counters["borne_non_monotone"]+=1
                continue
            note=compiled["objectifs_expliqués"].get(limit,{})
            obj=objects.get(limit)
            if not note.get("titre") or obj is None or obj!=baseline["quest_objectives"].get(limit):
                counters["objectif_seuil_non_recoupé"]+=1
                continue
            guards=[a for a in atoms if a!=phase and not(a["type"]=="quête_active" and a["quête"]==parent)]
            starts=array(r,"startPosition")
            current_map=note.get("carte")
            proven_pickup=(len(starts)==1 and starts==array(qold,"startPosition")
                           and current_map is not None and current_map==starts[0].get("mapId")
                           and starts[0].get("npcId") in native["npcs"])
            windows.setdefault(q,[]).append(dict(branche=index,parent=parent,seuil=limit,titre=note["titre"],
                                                 objectif_suivant=ids[k+1],carte_du_seuil=current_map,
                                                 curseurs_avant_ou_au_seuil=ids[:k+1],curseurs_après=ids[k+1:],
                                                 prise_même_carte=proven_pickup,autres_conditions=guards,
                                                 fin_du_parent_non_requise=True,état_personnage_non_vérifié=True))
    return dict(fenêtres=windows,stats=dict(quêtes_à_fenêtre=len(windows),
                prises_recoupées_sur_la_même_carte=sum(f["prise_même_carte"] for v in windows.values() for f in v),
                fenêtres_recoupées=sum(map(len,windows.values())),**counters))

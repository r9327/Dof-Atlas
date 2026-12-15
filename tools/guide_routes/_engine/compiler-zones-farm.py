"""Add optional hunting-zone guidance from the native monster distribution."""
from collections import defaultdict
from copy import deepcopy
from pathlib import Path
import re
from runpy import run_path

ROOT=Path(__file__).parent
P=run_path(str(ROOT/"recouper-premiere-phase.py"))
PICK=run_path(str(ROOT/"compiler-prises-au-depart.py"))
norm=P["norm"]
PREFIX="Zone de chasse ·"
HEAD=("Zone :", "Départ déclaré", "Succès ", "Récompense ", "À préparer",
      "Au même endroit", "Au même arrêt", "Quête à prendre", "Juste après le rendu", PREFIX)


def boss_later(native,decoded,record,work,rest):
    outside=[x for x in work["lieux_possibles"] if x["extérieur_documenté"]]
    if len(outside)!=1:
        return None
    dungeons={x for loc in work["lieux_possibles"] for x in loc["donjons"]}
    if len(dungeons)!=1:
        return None
    did,=dungeons
    d=native["dungeons"][did]
    name=d.get("nom","")
    if not name or not any(norm(line).startswith("donjon : "+norm(name)) for line in rest):
        return None
    ids={a["objectif"] for a in work["cibles"]}
    results=[]
    for stage in record["phases"]:
        for a in stage["actions"]:
            oid=a["objectif"]
            if oid in ids or a["genre"]!="combat" or not a["lieu"] or a["lieu"]["carte"] not in d.get("mapIds",()):
                continue
            step=native["questobjectives"].get(oid,{})
            p=step.get("parameters",{})
            b=decoded.get(oid,{}).get("entités",{})
            m=b.get("monstre")
            if m in d.get("bosses",()) and p.get("parameter0")==m and p.get("dungeonOnly")==1 and b.get("donjon") is True:
                results.append((oid,m))
    if len(results)!=1:
        return None
    first=rest[0] if rest else ""
    if not re.search(r"\b(?:plus tard|avant le boss|sortir avant|sors avant)\b",norm(first)):
        return None
    o,m=results[0]
    return dict(zone=outside[0],donjon=did,nom_du_donjon=name,objectif_du_boss=o,
                nom_du_boss=native["monsters"][m]["nom"],accès_et_présence_non_vérifiés=True)


def project(plan,native,compiled,geo):
    """Report only when the card's first farm instruction matches the native objectives."""
    rows=deepcopy(plan["etapes"])
    decoded=compiled["objectifs_expliqués"]
    report=[]
    for r in rows:
        rec=geo["quêtes"].get(r["quete"],{})
        if (not rec.get("journal_relié") or not rec.get("départ_unique") or rec.get("événement")
                or rec.get("répétable") or r.get("bloc_actif") or r.get("pause_de_journal")
                or r.get("enchaînement_mécanisme") or r.get("conditions_a_verifier")):
            continue
        take=rec["départs"][0]
        who=native["npcs"][take["pnj"]]["nom"]
        anchor=PICK["_anchor"](r,who,tuple(take["coordonnées"]))
        if anchor is None:
            continue
        lines=r["actions_locales"]
        substantive=[(i,x) for i,x in enumerate(lines[anchor+1:],anchor+1) if not x.startswith(HEAD)]
        if len(substantive)<2:
            continue
        spoken,_=P["VISIT"]["_dialogue"](substantive[0][1])
        if spoken!=norm(who):
            continue
        at,farm=substantive[1]
        work=P["assess"](native,decoded,rec,[farm],take["carte"])
        if not work or work["nature"]!="combats_de_zone":
            continue
        rest=[x for _,x in substantive[2:]]
        more=boss_later(native,decoded,rec,work,rest)
        options=work["lieux_possibles"]
        if more:
            note=(f"{PREFIX} si les {len(work['cibles'])} types sont accessibles dans « {more['zone']['nom']} », "
                  f"fais les combats dehors. Garde « {more['nom_du_donjon']} » pour l’objectif "
                  f"du boss {more['nom_du_boss']} quand le journal le demande.")
        elif len(options)==1 and options[0]["extérieur_documenté"]:
            note=(f"{PREFIX} « {options[0]['nom']} » : ces cibles y sont toutes répertoriées. "
                  "Le jeu ne fixe pas de carte pour ces combats.")
        else:
            continue
        if note not in lines:
            if len(lines)>=850 or len(note)>1100:
                continue
            lines.insert(at+1,note)
            for s in r.get("succes_donjons",()):
                if s["avant"]>at:
                    s["avant"]+=1
        report.append(dict(quête=r["quete"],indication=note,travail=work,boss_plus_tard=more,
                           gain_de_marche_non_mesuré=True))
    return rows,{"rappels_posés":report,"itinéraire_modifié":False}

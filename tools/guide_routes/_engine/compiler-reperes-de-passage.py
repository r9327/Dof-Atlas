"""Recognize a native access quest on a documented passage, and prove item triggers."""
import re

POS=re.compile(r"\[\s*(-?\d+)\s*,\s*(-?\d+)\s*\]")
CUE=re.compile(r"Si besoin, faites la quête\s*:\s*(.+?)[.]?$",re.I)


def exact_name(rows,name):
    hits=[k for k,r in rows.items() if r.get("nom")==name]
    return hits[0] if len(hits)==1 else None


def evidence_items(native,compiled,conditions,proofs):
    out=dict(déclencheurs={},fabrications=[])
    for p in proofs["déclenchements_par_objet"]:
        q=exact_name(native["quests"],p["quête"])
        i=exact_name(native["items"],p["objet"])
        row=native["quests"].get(q,{})
        item=native["items"].get(i,{})
        m=item.get("dropMonsterIds",[])
        # The exact token is a cross-reference here, not a general
        # translation of Qc or a rule about when the drop is possible.
        if (q is None or i is None or row.get("isEvent") or row.get("startPosition")
                or item.get("criterions")!=f"Qc={q}" or not m
                or any(not native["monsters"].get(h,{}).get("nom") for h in m)
                or "double-cliquer" not in item.get("description","").casefold()):
            continue
        out["déclencheurs"][q]=dict(
            quête=q,nom=row["nom"],objet=i,nom_objet=item["nom"],
            type="utilisation_objet",pnj_de_prise=None,carte_de_prise=None,
            monstres=[dict(id=h,nom=native["monsters"][h]["nom"]) for h in m],
            restrictions_de_drop_non_déduites=True,sources=p["sources"])
        if witness:=p.get("premier_rendez_vous"):
            # Resolve corroborated follow-up from the same journal, never
            # confuse the first conversation with the item activation.
            matches=set()
            for oid in compiled["quêtes"][q]["objectifs"]:
                goal=compiled["objectifs_expliqués"].get(oid,{})
                ent=goal.get("entités",{})
                if goal.get("position")==witness["position"] and ent.get("nom_pnj")==witness["pnj"]:
                    matches.add(goal.get("carte"))
            if len(matches)==1:
                card=next(iter(matches))
                sub=native["mapsinformation"].get(card,{}).get("subAreaId")
                if zone:=native["subareas"].get(sub,{}).get("nom"):
                    out["déclencheurs"][q]["premier_rendez_vous"]=dict(**witness,carte=card,zone=zone)
    for p in proofs["objets_sur_un_trajet"]:
        q=exact_name(native["quests"],p["quête"])
        i=exact_name(native["items"],p["objet"])
        if q is None or i is None or native["quests"][q].get("isEvent"):
            continue
        goals=[compiled["objectifs_expliqués"].get(o,{}) for o in compiled["quêtes"][q]["objectifs"]]
        matching=[a for a in goals if a.get("genre")=="interaction"
                  and "fabriquer la peluche" in a.get("titre","").casefold()]
        maps=[mid for mid,r in native["mapsinformation"].items() if [r.get("posX"),r.get("posY")]==p["position"]
              and r.get("worldMap")==1]
        consumers={other:v for other,f in conditions["quêtes"].items()
                   if not f["alternatives_non_tranchées"] and not native["quests"][other].get("isEvent")
                   for v in f["conditions_expliquées"]
                   if v["type"]=="objet_en_inventaire" and v["objet"]==i and v["présence"]}
        if len(matching)==1 and maps and consumers:
            out["fabrications"].append(dict(
                quête_productrice=q,objet=i,nom_objet=p["objet"],position=p["position"],
                cartes_possibles=maps,quêtes_demandant_de_posséder=sorted(consumers),
                obtenir_avant_fin_de_quête_non_déduit=True,sources=p["sources"]))
    return out


def midquest_successes(native, compiled, pure, reference, evidence):
    """Match a witnessed mid-quest gate to *both* independent native records."""
    found=[]
    for p in evidence:
        q=exact_name(native["quests"],p["quête"])
        a=exact_name(native["achievements"],p["succès"])
        if not q or not a or not pure.get(a):
            continue
        if not any(not f["événement"] and any(
            x["type"]=="succès" and x["id"]==a for x in f["préalables"]
        ) and any(x["type"]=="succès" and q in pure.get(x["id"],())
                  for x in f["étapes"]) for f in reference["progressions"].values()):
            continue
        j=compiled["quêtes"][q]
        facts=[(o,compiled["objectifs_expliqués"].get(o,{})) for o in j["objectifs"]]
        anchors=[o for o,act in facts if act.get("titre")==p["objectif"] and act.get("genre")=="interaction"]
        if not j["journal_relié"] or len(anchors)!=1 or not any(act.get("position")==p["position"]
                                                                   for _,act in facts):
            continue
        found.append(dict(quête=q,succès=a,nom_succès=p["succès"],objectifs_de_quêtes=sorted(pure[a]),
                          objectif_de_quête=anchors[0],passage=p["passage"],position=p["position"],
                          prérequis_de_prise=False,sources=p["sources"]))
    return found


def bind_access(plan, native, compiled, conditions, reference, items):
    active={row["quete"]:row for row in plan["etapes"]}
    mentioned={x["id"] for r in reference["progressions"].values() if not r["événement"]
               for x in r["préalables"] if x["type"]=="quête" and not x.get("introuvable")}
    q_by_name={}
    for q in mentioned-active.keys():
        row=native["quests"][q]
        facts=conditions["quêtes"][q]
        starts=row.get("startPosition",[])
        j=compiled["quêtes"][q]
        a=[compiled["objectifs_expliqués"].get(o,{}) for o in j["objectifs"]]
        if (row.get("isEvent") or len(starts)!=1 or not j["journal_relié"]
                or len(a)!=1 or a[0].get("genre")!="interaction" or not a[0].get("position")
                or a[0].get("carte")!=starts[0]["mapId"]
                or facts["alternatives_non_tranchées"] or facts["conditions_non_interprétées"]):
            continue
        tokens=facts["conditions_expliquées"]
        if len(tokens)!=1 or tokens[0]["type"]!="niveau" or tokens[0]["comparaison"] not in (">",">="):
            continue
        npc=native["npcs"].get(starts[0]["npcId"],{}).get("nom")
        if not npc or exact_name(native["quests"],row["nom"])!=q:
            continue
        q_by_name[row["nom"]]=dict(quête=q,nom=row["nom"],position=tuple(a[0]["position"]),pnj=npc,
                                 carte=starts[0]["mapId"],niveau=tokens[0]["valeur"]+(tokens[0]["comparaison"]==">"))
    results=[]
    for host,row in active.items():
        lines=row["actions_locales"]
        for k,line in enumerate(lines):
            if k==0 or not (m:=CUE.fullmatch(line)) or not (f:=q_by_name.get(m[1])):
                continue
            # A matching anchor on the immediately preceding action, not
            # merely some pair of coordinates somewhere else in the guide.
            coords={tuple(map(int,xy)) for xy in POS.findall(lines[k-1])}
            if coords!={f["position"]}:
                continue
            x,y=f["position"]
            lines[k]=(f"[{x}, {y}] · Si l’accès n’est pas encore ouvert, fais « {f['nom']} » "
                      f"auprès de {f['pnj']} (niveau {f['niveau']} minimum selon le critère du jeu). "
                      "Poursuis ensuite le trajet prévu, sans revenir ici plus tard.")
            results.append(dict(hôte=host,**f,sur_le_trajet=True,création_de_fiche=False))
    notes=[]
    for fact in items["fabrications"]:
        if (row:=active.get(fact["quête_productrice"])) is None:
            continue
        x,y=fact["position"]
        outputs=", ".join(f"« {native['quests'][q]['nom']} »" for q in fact["quêtes_demandant_de_posséder"])
        body=f"Pendant ce passage, fabrique puis garde « {fact['nom_objet']} » (atelier [{x}, {y}]) pour {outputs}."
        row["actions_locales"].insert(0,body)
        notes.append(fact["objet"])
    gates=[]
    for gate in items.get("succès_en_cours",()):
        if (row:=active.get(gate["quête"])) is None:
            continue
        x,y=gate["position"]
        row["actions_locales"].insert(0,f"En cours de quête : termine et valide « {gate['nom_succès']} » "
             f"avant de franchir la {gate['passage']} [{x}, {y}].")
        gates.append(gate["succès"])
    return dict(accès=results,conserver_les_objets=notes,prises_par_objet=list(items["déclencheurs"]),
                succès_en_cours=gates)

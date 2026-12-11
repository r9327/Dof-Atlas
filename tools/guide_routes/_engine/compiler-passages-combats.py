"""Generate conditional one-fight plans without treating a candidate as progress."""
import re
from collections import Counter

QF=re.compile(r"Qf\s*=\s*([1-9]\d*)")
PL=re.compile(r"PL\s*(>=|>)\s*(\d+)")


def launch(text):
    """Only level/subscription and mandatory completed quests."""
    parents=set()
    level=1
    paid=False
    for atom in (text or "BT=1").split("&"):
        atom=atom.strip()
        if m:=QF.fullmatch(atom):
            parents.add(int(m[1]))
        elif m:=PL.fullmatch(atom):
            level=max(level,int(m[2])+(m[1]==">"))
        elif atom=="PZ=1":
            paid=True
        elif atom!="BT=1":
            return None
    return (parents,level,paid) if level<=200 else None


def build(native, baseline, compiled, candidates, profile, array, fr):
    rows=profile["etapes"]
    rank={r["quete"]:i+1 for i,r in enumerate(rows)}
    cards={r["quete"]:r for r in rows}
    checked=[]
    blocked=Counter()
    enc=[]
    occupied=set()
    qtable=native["quests"]; old=baseline["quests"]
    def name(kind,id_):
        return fr.get(str(native[kind].get(id_,{}).get("nameId")))
    def coords(mid):
        row=native["mapsinformation"].get(mid,{})
        x,y=row.get("posX"),row.get("posY")
        return [x,y] if all(type(z) is int and abs(z)<=1000 for z in (x,y)) else None

    ordered=sorted((c for c in candidates if profile["profil"] in c["profils"]),
                   key=lambda a:max(rank[o["quête"]] for o in a["objectifs"]))
    for fight in ordered:
        if fight["idole"]:
            blocked["activation de l’idole non prouvée avant le combat"]+=1
            continue
        di=fight["donjon"]
        dungeon=native["dungeons"].get(di,{})
        old_d=baseline["dungeons"].get(di,{})
        entrance=dungeon.get("entranceMapId")
        keys=array(dungeon,"requiredObjects")
        boss=name("monsters",fight["monstre"])
        title=name("dungeons",di)
        floor=dungeon.get("minLevel")
        if (not title or not boss or type(floor) is not int or not coords(entrance)
                or entrance!=old_d.get("entranceMapId") or floor!=old_d.get("minLevel")
                or not keys or keys!=array(old_d,"requiredObjects")
                or fight["carte"] not in array(old_d,"mapIds")
                or fight["monstre"] not in array(old_d,"bosses")):
            blocked["accès au donjon ou clé non recoupé"]+=1
            continue
        requirement=[dict(id=k["id"],quantité=k["quantity"],nom=name("items",k["id"])) for k in keys]
        if any(not k["nom"] or type(k["quantité"]) is not int or k["quantité"]<=0 for k in requirement):
            blocked["clé non identifiée"]+=1
            continue
        pair=sorted(fight["objectifs"],key=lambda a:rank[a["quête"]])
        first,later=(v["quête"] for v in pair)
        evidence=[]
        category=None
        for spec in pair:
            q,oid=spec["quête"],spec["objectif"]
            row,base=qtable.get(q,{}),old.get(q,{})
            raw=row.get("startCriterion") or ""
            gates=launch(raw)
            if raw!=(base.get("startCriterion") or "") or not gates or not base:
                category="condition de lancement non simulée"
                break
            parents,minimum,paid=gates
            parents=parents | set(cards[q].get("prerequis",())) | set(cards[q].get("ordre_avant",()))
            if any(parent not in rank or rank[parent]>=rank[first] for parent in parents):
                category="prérequis pas tous placés avant le premier passage"
                break
            start=array(row,"startPosition")
            if len(start)!=1 or start!=array(base,"startPosition"):
                category="prise de quête non recoupée"
                break
            mid,npc=start[0].get("mapId"),start[0].get("npcId")
            who=name("npcs",npc)
            if not who or not coords(mid) or (q==later and mid!=entrance):
                category="la deuxième quête ne se prend pas à l’entrée"
                break
            journal=compiled["quêtes"].get(q,{})
            ids=journal.get("objectifs",[])
            if not journal.get("journal_relié") or ids.count(oid)!=1 or ids[-1]==oid:
                category="journal ou sortie de combat non établie"
                break
            head=ids.index(oid)
            found=compiled["objectifs_expliqués"]
            if any((e:=found.get(prior,{})).get("genre") not in {"dialogue","discover"}
                   or e.get("carte")!=entrance for prior in ids[:head]):
                category="une action préalable demande une autre visite"
                break
            old_steps=array(base,"stepIds")
            old_ids=[o for step in old_steps for o in array(baseline["quest_steps"].get(step,{}),"objectiveIds")]
            if (old_ids!=ids or any(native["questobjectives"].get(i)!=baseline["quest_objectives"].get(i)
                                  or i not in found for i in ids)):
                category="ordre des objectifs non recoupé entre versions"
                break
            evidence.append(dict(quête=q,titre=cards[q]["nom"],prise=rank[q],
                                 carte_de_prise=mid,position=coords(mid),pnj=who,
                                 lancement_minimum=minimum,abonnement=paid,prérequis=sorted(parents),
                                 objectif_partagé=oid,
                                 avant=[found[x]["titre"] for x in ids[:head]],
                                 après=[dict(objectif=x,carte=found[x]["carte"],action=found[x]["titre"])
                                        for x in ids[head+1:]]))
        if category:
            blocked[category]+=1
            continue
        checked.append((fight,dict(documenté_sans_jeu=True,donjon=di,titre=title,boss=boss,
                     carte_entrée=entrance,position_entrée=coords(entrance),carte_boss=fight["carte"],
                     niveau_requis=max(floor,*(e["lancement_minimum"] for e in evidence)),
                     clés=requirement,trousseau_autorisé=dungeon.get("availableOnKeyring")==1,
                     quêtes=evidence,combats_distincts=2,combats_planifiés_si_conditions_remplies=1)))
    for fight,proposal in checked:
        ids={o["objectif"] for o in fight["objectifs"]}
        if occupied&ids:
            blocked["combat déjà couvert par une autre proposition"]+=1
            continue
        occupied.update(ids)
        enc.append(proposal)
    return dict(plans=enc,non_regroupés=dict(sorted(blocked.items())))


def render(profile,proposals):
    """Visible preview, never remove a base objective or imply game validation."""
    cards={r["quete"]:r for r in profile["etapes"]}
    for p in proposals:
        first,later=p["quêtes"]
        x,y=p["position_entrée"]
        keys=", ".join(f"{r['quantité']} × {r['nom']}" for r in p["clés"])
        ticket=f"{keys} (ou trousseau s’il est disponible)" if p["trousseau_autorisé"] else keys
        paid=" • Abonnement requis." if any(v["abonnement"] for v in p["quêtes"]) else ""
        leading=(f"Passage partagé possible : après avoir pris « {first['titre']} », lance aussi « {later['titre']} » "
                 f"auprès de {later['pnj']} [{x}, {y}], à l’entrée de {p['titre']}. "
                 f"Niveau {p['niveau_requis']} minimum, accès ouvert et {ticket}.{paid} "
                 f"Si les deux objectifs sont actifs, bats {p['boss']} une seule fois, puis fais les suites de chaque quête.")
        callback=(f"Passage partagé possible : si tu as déjà validé le combat ici avec « {first['titre']} », "
                  f"ne refais pas {p['boss']} ; poursuis les objectifs restants de cette quête.")
        for q,line in ((first["quête"],leading),(later["quête"],callback)):
            card=cards[q]
            if len(card["actions_locales"])>=850 or len(line)>1000:
                raise ValueError(f"Indication de combat hors capacité du lecteur : {q}")
            card["actions_locales"].insert(0,line)
            for entry in card.get("succes_donjons",[]):
                entry["avant"]+=1

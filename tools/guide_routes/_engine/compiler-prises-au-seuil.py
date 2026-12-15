"""Surface corroborated offers during a visit, not at a later quest card."""
from collections import Counter, defaultdict
from copy import deepcopy
from pathlib import Path
import re
from runpy import run_path
import unicodedata

PHASE = run_path(str(Path(__file__).with_name("compiler-prises-en-phase.py")))
PICK = PHASE["PICK"]
PREFIX = "Quête à prendre avant de repartir · "


def words(s):
    folded = unicodedata.normalize("NFKD", s.casefold())
    return re.findall(r"[a-z0-9]+", "".join(c for c in folded if not unicodedata.combining(c)))


def guard(window, rule, parse, native):
    parent, cut = window["parent"], window["seuil"]
    extra, level_terms, items = set(), set(), {}
    for atom in window["autres_conditions"]:
        expr = atom.get("critère","")
        if atom.get("type")=="niveau" and re.fullmatch(r"PL(?:>|>=)[0-9]{1,3}",expr):
            level_terms.add(expr)
        elif (atom.get("type")=="objet_en_inventaire" and atom.get("présence") is True
              and (m:=re.fullmatch(r"PO=([1-9]\d*)",expr)) and PHASE["exact"](atom.get("objet"))
              and atom["objet"]==int(m[1])):
            item=int(m[1])
            name=native.get("items",{}).get(item,{}).get("nom","")
            if not name or not words(name):
                return None
            items[item]=name
        else:
            return None
        extra.add(expr)
    active = {f"Qa={parent}",f"Qo>{cut}"} | extra
    after = {f"Qf={parent}"} | extra
    try:
        cases = parse(rule)
    except ValueError:
        return None
    if not (cases == [active] or len(cases)==2 and active in cases and after in cases):
        return None
    g = PICK["_guards"]("&".join(sorted(level_terms)),parse,native)
    return dict(niveau=g["niveau"],après_rendu=after in cases, inventaire=items) if g else None


def _spots(line):
    return {tuple(map(int, x)) for x in PICK["XY"].findall(line)}


def _item_label(s):
    return re.sub(r"^(?:(?:les?|la|un|une|des) |l[’'])","",s.casefold().strip())


def _show_matches(text, item_name):
    if not (m:=re.match(r"montr(?:er|ez|e)\s+(.+)$",text.strip(),re.I)):
        return False
    tokens=words(_item_label(m[1]))
    name=words(item_name)
    return tokens[:len(name)]==name and (len(tokens)==len(name) or tokens[len(name)] in {"et","a"})


def dialogue_index(lines,name,xy,kind=None,goal=None):
    actor = words(name)
    hits = []
    for i,line in enumerate(lines):
        coords=_spots(line)
        match=re.fullmatch(r"Parl(?:ez|e|er) à ([^:]+)\s*:\s*(\S.*)",line,re.I)
        direct=bool(match and words(match[1])==actor)
        explicit_title=False
        if kind=="acteur_nommé_dans_l'objectif_natif" and goal:
            # When the localized objective is the whole text of a marked
            # waypoint, not just a mention somewhere in a paragraph.
            xy_title=line.split(" · ",1)
            native_title=words(goal["titre"])
            explicit_title=(len(xy_title)==2 and PICK["XY"].fullmatch(xy_title[0].strip())
                            and bool(re.search(r"parl(?:er|ez|e) à ",goal["titre"],re.I))
                            and words(xy_title[1])==native_title)
        if kind=="objet_montré_au_pnj" and goal:
            item_name=goal["entités"]["nom_objet"]
            if direct:
                direct=_show_matches(match[2],item_name)
            else:
                # The same sentence opens the dialogue, and a quoted choice
                # explicitly says to SHOW the object. No inference from mere
                # mention, possession, loot, or another actor's handover.
                talks=list(re.finditer(r"\bParl(?:ez|e|er) à ([^«:]+)\s*«",line,re.I))
                if len(talks)==1 and words(talks[0][1])==actor:
                    choices=re.findall(r"«([^»]+)»",line[talks[0].end()-1:])
                    direct=sum(_show_matches(c,item_name) for c in choices)==1
        if not (direct or explicit_title):
            continue
        if not coords:
            for prev in reversed(lines[max(0,i-12):i]):
                if (coords:=_spots(prev)):
                    break
        if coords=={xy}:
            hits.append(i)
    return hits[0] if len(hits)==1 else None


def index_replies(native, french):
    """Corroborate a nontrivial authored choice against a unique native reply."""
    found=defaultdict(set)
    for npc,row in native["npcs"].items():
        if not PHASE["exact"](npc):
            continue
        for atom in row.get("dialogReplies",()):
            pair=atom.get("values",())
            if len(pair)!=2 or not all(PHASE["exact"](v) for v in pair):
                continue
            reply,translation=pair
            phrase=french.get(str(translation),"")
            if not isinstance(phrase,str) or not phrase or "#" in phrase or "{" in phrase:
                continue
            token=tuple(words(phrase))
            if len(token)>=4:
                found[token].add((npc,reply,translation))
    return {t:next(iter(rows)) for t,rows in found.items() if len(rows)==1}


def _role(title,subarea):
    m=re.fullmatch(r"(?:rencontrer|aller voir) (?:le|la|l) ([a-z]+) (?:du|de la|de l|de) (.+)",
                   " ".join(words(title)))
    return m[1] if m and m[2]==" ".join(words(subarea)) else None


def role_dialogue_index(lines, native, goal, mid, npc, name, xy, replies):
    """The role belongs to the doorway; the reply proves the named actor."""
    if not replies:
        return None
    site=native["mapsinformation"][mid]
    area=native.get("subareas",{}).get(site.get("subAreaId"),{})
    if not area.get("nom") or (site.get("posX"),site.get("posY"))!=xy:
        return None
    role=_role(goal["titre"],area["nom"])
    if not role:
        return None
    hits=[]
    for i,line in enumerate(lines[1:],1):
        m=re.fullmatch(r"Parl(?:ez|e|er) à ([^:]+)\s*:\s*(\S.*)",line,re.I)
        if not m or words(m[1])!=words(name):
            continue
        if not (reply:=replies.get(tuple(words(m[2])))) or reply[0]!=npc:
            continue
        entry=lines[i-1]
        if _spots(entry)!={xy}:
            continue
        cue=" ".join(words(PICK["XY"].sub("",entry.split("Mini-carte",1)[0])))
        if not re.fullmatch(rf"entrez dans (?:la (?:maison|cabane|boutique|salle)|le (?:bureau|palais)|l atelier) "
                            rf"(?:du|de la|de l) {re.escape(role)}",cue):
            continue
        hits.append((i,dict(rôle=role,réplique=reply[1],traduction=reply[2],sous_zone=site["subAreaId"])))
    return hits[0] if len(hits)==1 else None


def checkpoint(native,compiled,parent,cut,mid,npc):
    goal = compiled["objectifs_expliqués"].get(cut,{})
    raw = native["questobjectives"].get(cut,{})
    step_id = raw.get("stepId")
    step = native["queststeps"].get(step_id,{})
    params,ent=raw.get("parameters",{}),goal.get("entités",{})
    typ=raw.get("typeId")
    if (goal.get("carte")!=mid or raw.get("mapId")!=mid or typ!=goal.get("type")
        or step_id not in native["quests"][parent].get("stepIds",())
        or step.get("questId")!=parent or step.get("objectiveIds",()).count(cut)!=1
        or params.get("dungeonOnly")!=0):
        return None
    if (typ in (1,9) and goal.get("genre")=="dialogue" and params.get("numParams")==1
        and ent.get("pnj")==params.get("parameter0")==npc):
        return "dialogue_natif"
    if (typ==2 and goal.get("genre")=="item" and params.get("numParams")==3
        and ent.get("pnj")==params.get("parameter0")==npc and ent.get("usage_objet")=="montrer"):
        item,qty=ent.get("objet"),ent.get("quantite")
        item_row=native.get("items",{}).get(item,{})
        if (PHASE["exact"](item) and PHASE["exact"](qty) and params.get("parameter1")==item
            and params.get("parameter2")==qty==1 and item_row.get("nom") and ent.get("nom_objet")==item_row["nom"]):
            return "objet_montré_au_pnj"
    actor = words(native["npcs"][npc].get("nom",""))
    title = words(goal.get("titre",""))
    # E.g. a native escort objective names its destination actor in the client
    # text but does not encode a PNJ ID. Require an unambiguous exact suffix.
    if (typ==0 and goal.get("genre")=="interaction" and params.get("numParams")==0
        and PHASE["exact"](params.get("parameter0")) and params["parameter0"]==ent.get("libelle_natif")):
        if actor and len(title)>len(actor) and title[-len(actor):]==actor:
            return "acteur_nommé_dans_l'objectif_natif"
        return "interaction_nativement_sans_pnj_typé"
    return None


def project(plan,native,compiled,geo,windows,parse,*,role_replies=None):
    rows = deepcopy(plan["etapes"])
    cards={c["quete"]:c for c in rows}
    rank={q:i for i,q in enumerate(cards)}
    routes=geo["quêtes"]
    proof=[]; covered=[]; stats=Counter()
    for q,facts in windows["fenêtres"].items():
        if q not in rank or len(facts)!=1:
            continue
        f,=facts
        parent,cut,nxt=(f[k] for k in ("parent","seuil","objectif_suivant"))
        if parent not in rank or rank[parent]>=rank[q] or q==parent or not f.get("prise_même_carte"):
            continue
        stats["candidats_même_carte"]+=1
        target,source=routes.get(q,{}),routes.get(parent,{})
        if (not target.get("départ_unique") or not source.get("journal_relié") or not target.get("journal_relié")
            or any(t.get("événement") or t.get("répétable") for t in (source,target))
            or f.get("fin_du_parent_non_requise") is not True):
            stats["route_ou_prise_non_recoupée"]+=1
            continue
        start,=target["départs"]
        mid,npc,xy=start["carte"],start["pnj"],tuple(start["coordonnées"])
        if (mid!=f["carte_du_seuil"] or npc not in native["npcs"] or mid not in native["mapsinformation"]):
            stats["carte_ou_acteur_non_recoupé"]+=1
            continue
        g=guard(f,target["critère_de_prise"],parse,native)
        if g is None:
            stats["conditions_non_comprises"]+=1
            continue
        card,dest=cards[parent],cards[q]
        deps=set(dest.get("ordre_avant",())) | set(dest.get("prerequis",()))
        if (parent in dest.get("prerequis",()) or any(rank.get(d,len(rank))>=rank[parent] for d in deps-{parent})
            or any(t.get("bloc_actif") or t.get("pause_de_journal") for t in (card,dest))):
            stats["ordre_ou_bloc_protégé"]+=1
            continue
        native_ids=compiled["quêtes"].get(parent,{}).get("objectifs",[])
        if (native_ids!=f["curseurs_avant_ou_au_seuil"]+f["curseurs_après"]
            or native_ids.count(cut)!=1 or not f["curseurs_avant_ou_au_seuil"]
            or f["curseurs_avant_ou_au_seuil"][-1]!=cut or not f["curseurs_après"] or f["curseurs_après"][0]!=nxt):
            stats["phase_non_recoupée"]+=1
            continue
        name=native["npcs"][npc].get("nom","")
        kind=checkpoint(native,compiled,parent,cut,mid,npc)
        lines=card["actions_locales"]; title=dest["nom"]
        goal=compiled["objectifs_expliqués"].get(cut)
        role=None
        if kind=="interaction_nativement_sans_pnj_typé":
            hit=role_dialogue_index(lines,native,goal,mid,npc,name,xy,role_replies)
            if hit is None:
                stats["dialogue_de_passage_non_recoupé"]+=1
                continue
            i,role=hit
            kind="rôle_recoupé_par_lieu_et_réplique"
        elif not name or not kind or (i:=dialogue_index(lines,name,xy,kind,goal)) is None:
            stats["dialogue_de_passage_non_recoupé"]+=1
            continue
        token=PICK["fold"](title)
        meta=dict(parent=parent,seuil=cut,prochain=nxt,carte=mid,pnj=npc,quêtes=[q],niveau=g["niveau"],
                  position=list(xy),acteur=name,preuve=kind,branche_après_rendu=g["après_rendu"])
        if role:
            meta["repère_du_rôle"]=role
        if g["inventaire"]:
            meta["inventaire_requis"]=[dict(objet=k,quantité=1) for k in sorted(g["inventaire"])]
        if kind=="objet_montré_au_pnj":
            info=goal["entités"]
            meta["présentation"]=dict(objet=info["objet"],quantité=info["quantite"],consommé=False)
        if not token or any(token in PICK["fold"](line) for line in lines):
            stats["déjà_indiqué"]+=1
            if token and not any(l.startswith(PREFIX) and token in PICK["fold"](l) for l in lines):
                covered.append(meta)
            continue
        level=g["niveau"]
        need=f" au niveau {level} ou plus" if level>1 else ""
        x,y=xy
        if g["inventaire"]:
            objects=" et ".join(f"« {n} »" for n in g["inventaire"].values())
            lead=f"si tu as {objects} en inventaire et que « {title} » apparaît"
        else:
            lead=f"si « {title} » apparaît"
        note=(f"{PREFIX}{lead} chez {name} [{x}, {y}] après ce dialogue{need}, "
              "prends-la sur place. Fais ses objectifs à la fiche prévue.")
        if len(note)>1100 or len(lines)>=850:
            stats["limite_lecteur"]+=1
            continue
        lines.insert(i+1,note)
        for marker in card.get("succes_donjons",()):
            if marker["avant"]>i:
                marker["avant"]+=1
        proof.append(meta | {"texte":note})
    return rows,dict(prises=proof,déjà_couvertes=covered,stats=dict(stats),ordre_modifié=False,
                     économie_de_trajet_non_mesurée=True)


def ready(offer,state):
    eligible=PHASE["ready"](offer,state)
    if not eligible:
        return []
    level=state.get("niveau")
    if offer["niveau"]>1 and not (type(level) is int and offer["niveau"]<=level<=200):
        return []
    # The shown item belongs to the confirmed previous action. Do not demand
    # a second handover; only check items explicitly required for the offer.
    requires=offer.get("inventaire_requis",())
    inv=state.get("inventaire")
    if requires and (not isinstance(inv,dict) or any(
        not PHASE["exact"](inv.get(r["objet"])) or inv[r["objet"]]<r["quantité"] for r in requires
    )):
        return []
    return eligible

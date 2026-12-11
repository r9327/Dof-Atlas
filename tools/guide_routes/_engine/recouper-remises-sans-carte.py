"""Find an intermediate actor's return room without replacing the native map."""
from collections import Counter, defaultdict
from copy import deepcopy
from pathlib import Path
import re
from runpy import run_path

ROOT=Path(__file__).parent
P=run_path(str(ROOT/"compiler-remises-intermediaires.py"))
norm=P["norm"]
COORDS=run_path(str(ROOT/"recouper-adresses-pnj.py"))
PREFIX="Remise dans la salle du départ · "
DROP=re.compile(r"^drop\s*:\s*([1-9]\d*)\s*[x×]\s+(.+)$")
ANOTHER_PLACE=re.compile(r"\b(?:cave|sous.sol|etage|interieur|portail|teleport\w*|si vous|si tu|optionnel)\b")


def pos(native,mid):
    a=native["mapsinformation"].get(mid,{})
    xy=tuple(a.get(k) for k in ("posX","posY"))
    return xy if all(type(x) is int and abs(x)<=1000 for x in xy) else None


def _positive(v):
    return type(v) is int and v>0


def _tokens(text):
    return tuple(re.sub(r"s$","",x) if len(x)>4 else x
                 for x in re.findall(r"[a-z]+",norm(text)))


def _item_phrase(d):
    return re.sub(r"^(?:(?:les?|la|un|une|des) |l')","",d.strip())


def observations(native,c):
    """Native witnesses must have their own actor, map and owning objective."""
    by=defaultdict(lambda:defaultdict(set))
    for q,r in c["quêtes"].items():
        if not r.get("journal_relié") or native["quests"].get(q,{}).get("isEvent"):
            continue
        for o in r.get("objectifs",()):
            raw=native["questobjectives"].get(o,{})
            e=c["objectifs_expliqués"].get(o,{})
            p=raw.get("parameters",{})
            t=raw.get("typeId")
            actor=e.get("entités",{}).get("pnj"); mid=e.get("carte")
            step=native["queststeps"].get(raw.get("stepId"),{})
            if (t in (1,2,3,9) and t==e.get("type") and pos(native,mid) is not None
                    and actor in native["npcs"] and raw.get("mapId")==mid
                    and actor==p.get("parameter0") and p.get("dungeonOnly")==0
                    and p.get("numParams")== (1 if t in (1,9) else 3)
                    and step.get("questId")==q and step.get("objectiveIds",()).count(o)==1):
                by[actor][mid].add(q)
    return by


def _fact(native,c,q,o):
    raw=native["questobjectives"].get(o,{})
    e=c["objectifs_expliqués"].get(o,{})
    ent=e.get("entités",{}); p=raw.get("parameters",{})
    sid=raw.get("stepId"); row=native["queststeps"].get(sid,{})
    actor,item,qty=(ent.get(k) for k in ("pnj","objet","quantite"))
    typ=raw.get("typeId")
    if (typ not in (2,3) or e.get("genre")!="item" or e.get("type")!=typ
            or raw.get("mapId") not in (0,-1,None) or e.get("carte") is not None or e.get("position") is not None
            or not _positive(qty) or actor not in native["npcs"] or item not in native["items"]
            or actor!=p.get("parameter0") or item!=p.get("parameter1") or qty!=p.get("parameter2")
            or p.get("numParams")!=3 or p.get("dungeonOnly")!=0
            or sid not in native["quests"].get(q,{}).get("stepIds",())
            or row.get("questId")!=q or row.get("objectiveIds",()).count(o)!=1):
        return None
    nature="montrer" if typ==2 else "donner"
    title=native["items"][item].get("nom")
    name=native["npcs"][actor].get("nom")
    if not name or not title or ent.get("usage_objet")!=nature or ent.get("nom_objet")!=title:
        return None
    return dict(quête=q,objectif=o,étape=sid,pnj=actor,acteur=name,objet=item,nom_objet=title,
                quantité=qty,nature=nature,carte_du_journal=None)


def _anchor(lines,f,xy):
    want=_tokens(f["nom_objet"]); name=norm(f["acteur"])
    content=[(i,l) for i,l in enumerate(lines) if not l.startswith(PREFIX)]
    hits=[]
    for j,(i,line) in enumerate(content):
        t=norm(line).strip(" .")
        m=P["ACT"].fullmatch(t)
        if not m or m[1]!=name or P["SKIP"].search(m[2]) or ANOTHER_PLACE.search(m[2]):
            continue
        phrase=P["VERB"].match(m[2])
        if not phrase or ("montrer" if phrase[1]=="montrer" else "donner")!=f["nature"]:
            continue
        value=_item_phrase(phrase[2])
        previous=content[j-1][1] if j else ""
        if ((P["P"]["_pos"](line) or P["P"]["_pos"](previous))!={xy}
                or name not in norm(previous) or ANOTHER_PLACE.search(norm(previous))
                or not re.search(r"\b(?:retournez|retourne|ramenez|rapportez|revenez|reviens)\b",norm(previous))):
            continue
        proof=None
        if _tokens(value)==want and f["quantité"]==1:
            proof="objet_unique_nommé"
        else:
            alias=_tokens(value)
            if alias and want[:len(alias)]==alias and len(alias)==1 and f["nature"]=="donner":
                # A singular/plural shorthand is accepted only with one exact
                # nearby source quantity, not another similarly named item.
                supplies=[d for _,l in content[max(0,j-4):j-1] if (d:=DROP.fullmatch(norm(l).strip(" .")))]
                if len(supplies)==1 and int(supplies[0][1])==f["quantité"] and _tokens(supplies[0][2])==want:
                    proof="quantité_et_objet_recoupés_dans_la_collecte"
        if proof:
            hits.append((i,proof))
    return hits[0] if len(hits)==1 else None


def _start_visible(card,name,xy):
    declared=[t for t in card["actions_locales"] if t.startswith("Départ déclaré :")]
    if len(declared)!=1:
        return False
    line=declared[0]
    # Other generator layers may prepend guidance. A structured declaration
    # still names the actual start, regardless of its shifted line number.
    m=re.fullmatch(r"depart declare\s*:\s*([^·]+?)\s*·\s*\[\s*-?\d+\s*,\s*-?\d+\s*\]",
                   norm(line))
    return bool(m and m[1].strip()==norm(name) and P["P"]["_pos"](line)=={xy})


def ready(f,state):
    """Do not treat another room, item or journal stage as equivalent."""
    if (not isinstance(state,dict) or state.get("accès_confirmé") is not True
            or any(type(state.get(k)) is not int or state[k]!=f[k] for k in ("carte","pnj","objectif","étape"))):
        return False
    inv=state.get("inventaire")
    return isinstance(inv,dict) and _positive(qty:=inv.get(f["objet"])) and qty>=f["quantité"]


def project(plan,n,c):
    rows=deepcopy(plan["etapes"])
    witness=observations(n,c)
    counts=Counter()
    result=[]
    for card in rows:
        q=card["quete"]; quest=n["quests"].get(q,{})
        r=c["quêtes"].get(q,{})
        if not quest or quest.get("isEvent") or not r.get("journal_relié"):
            continue
        ids=r.get("objectifs",())
        additions=[]
        for o in ids:
            explained=c["objectifs_expliqués"].get(o,{})
            if explained.get("genre")!="item" or explained.get("carte") is not None:
                continue
            counts["sans_carte"]+=1
            f=_fact(n,c,q,o)
            if not f:
                counts["attributs_natifs_non_recoupés"]+=1
                continue
            if o==ids[-1]:
                counts["rendus_finaux_laissés_au_traitement_existant"]+=1
                continue
            if card.get("bloc_actif") or card.get("pause_de_journal") or card.get("choix_branche_terminer"):
                counts["ordre_protégé"]+=1
                continue
            starts=quest.get("startPosition",())
            if len(starts)!=1 or starts[0].get("npcId")!=f["pnj"]:
                counts["pas_le_pnj_du_départ_recoupé"]+=1
                continue
            mid=starts[0].get("mapId")
            xy=pos(n,mid)
            peers=witness.get(f["pnj"],{})
            same={m for m in peers if pos(n,m)==xy} if xy else set()
            matches=sorted(peers.get(mid,set())-{q})
            if same!={mid} or len(matches)<2 or not _start_visible(card,f["acteur"],xy):
                counts["instance_non_unique_ou_pas_de_témoins"]+=1
                continue
            if not COORDS["compatible"](n["questobjectives"][o],xy):
                counts["coordonnées_natives_incompatibles"]+=1
                continue
            hit=_anchor(card["actions_locales"],f,xy)
            if not hit:
                counts["objet_ou_retour_non_recoupé"]+=1
                continue
            at,proof=hit
            verb="montre" if f["nature"]=="montrer" else "donne"
            tip=(f"{PREFIX}{f['acteur']}. Quand le journal le demande, {verb} "
                 f"{f['quantité']} × {f['nom_objet']} dans la salle où tu lui as parlé au départ.")
            if len(tip)>1100:
                continue
            additions.append((at,tip,f|dict(carte=mid,position=list(xy),quêtes_témoins=matches,
                                           ancre_source=proof,ligne_source=at,accès_en_jeu_non_vérifié=True,texte=tip)))
        lines=card["actions_locales"]
        unique=Counter(at for at,_,_ in additions)
        for at,tip,data in sorted(additions,key=lambda x:x[0],reverse=True):
            if unique[at]!=1 or (tip not in lines and len(lines)>=850):
                counts["ancre_partagée_ou_limite_du_lecteur"]+=1
                continue
            if tip not in lines:
                lines.insert(at,tip)
                for marker in card.get("succes_donjons",()):
                    if marker["avant"]>=at:
                        marker["avant"]+=1
            counts["recoupées"]+=1
            result.append(data)
    rank={c["quete"]:i for i,c in enumerate(rows)}
    result.sort(key=lambda f:(rank[f["quête"]],f["ligne_source"]))
    return rows,dict(stats=dict(counts),repères=result,ordre_modifié=False,liaison_déduite=False)

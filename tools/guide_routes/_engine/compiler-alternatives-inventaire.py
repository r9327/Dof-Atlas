"""Recognize a source-attested substitute to collect while already passing nearby.

Only an explicit possession condition + later 'show X or Y' pair is used.
The quest journal authenticates the checkpoints, not the inventory rule.
"""
from collections import Counter, defaultdict
from copy import deepcopy
from pathlib import Path
import re
from runpy import run_path
import unicodedata

PICK = run_path(str(Path(__file__).parent / "compiler-prises-au-depart.py"))
START = "À préparer au passage :"
XY = PICK["XY"]
COORD = r"\[\s*(-?\d+)\s*,\s*(-?\d+)\s*\]"
TAKE = re.compile(
    r"\b(?:passe|va|allez|rends-toi) en (?P<spot>"+COORD+r") (?:pour )?"
    r"(?:prendre|ramasser|recuperer) (?P<main>[^,.;]+?) et,? si (?:tu n'as|vous n'avez) pas "
    r"(?P<owned>[^,.]+?) (?:sur toi|sur vous|en inventaire|\(en inventaire\)), (?P<alt>[^.]+)"
)
SHOW = re.compile(r"\b(?:montre|montrez|presente|presentez) au (?P<who>[\w -]+?) "
                  r"(?P<owned>(?:le |la |les |l')[^,.;]+?) ou (?P<alt>[^,.;]+)")


def normal(s):
    s=unicodedata.normalize("NFKD",s.casefold().replace("’","'").replace("−","-").replace("œ","oe"))
    return " ".join("".join(c for c in s if not unicodedata.combining(c)).split())


def item_key(s):
    return re.sub(r"^(?:le |la |les |l'|un |une )","", normal(s).strip())


def hit_xy(s):
    return tuple(map(int,s))


def compile_choices(native, compiled, geographic, source_cards):
    labels=defaultdict(list)
    for i,rec in native["items"].items():
        if isinstance(rec.get("nom"),str) and rec["nom"]:
            labels[normal(rec["nom"])].append(i)
    rejects, proposals = Counter(), []
    def unique(key):
        ids=labels.get(key,())
        return ids[0] if len(ids)==1 else None
    counts=Counter(c["quete"] for c in source_cards)
    for card in source_cards:
        q=card["quete"]
        ref=geographic["quêtes"].get(q,{})
        if (counts[q]!=1 or not ref.get("journal_relié") or ref.get("événement") or ref.get("répétable")
                or normal(native["quests"].get(q,{}).get("nom",""))!=normal(card["nom"])):
            continue
        chunks=[normal(t) for t in card["actions"]]
        for k,line in enumerate(chunks):
            for m in TAKE.finditer(line):
                org=list(XY.finditer(line[:m.start()]))
                if not org:
                    rejects["aucun_repère_avant_collecte"]+=1
                    continue
                pre=hit_xy(org[-1].groups())
                loc=hit_xy(XY.fullmatch(m["spot"]).groups())
                main,owned=item_key(m["main"]),item_key(m["owned"])
                alt=item_key(re.split(r"\s+(?:dans|sur|pres de|aupres de)\s+",m["alt"],maxsplit=1)[0])
                ids=(unique(main),unique(owned),unique(alt))
                if None in ids or len(set(ids))!=3:
                    rejects["objet_non_identifié_de_façon_unique"]+=1
                    continue
                pair=[]
                for passage in chunks[k+1:]:
                    just={hit_xy(v) for v in XY.findall(passage)}
                    if len(just)!=1:
                        continue
                    for gate in SHOW.finditer(passage):
                        # A shortened noun must unambiguously denote the other
                        # member of this documented pair, not a third item.
                        substitute=item_key(gate["alt"])
                        alias_safe=substitute==alt
                        if not alias_safe and len(substitute.split())==1 and alt.startswith(substitute+" "):
                            exposed=" ".join(chunks)
                            possible={name for name in labels if name.startswith(substitute+" ") and name in exposed}
                            alias_safe=possible=={alt}
                        if (item_key(gate["owned"])==owned and alias_safe):
                            pair.append((next(iter(just)),gate["who"]))
                if len(pair)!=1:
                    rejects["présentation_alternative_non_recoupée"]+=1
                    continue
                gate_xy,who=pair[0]
                facts=compiled["objectifs_expliqués"]
                trace=[(v,facts.get(v,{})) for v in compiled["quêtes"][q]["objectifs"]]
                origin=[(oid,r) for oid,r in trace if r.get("carte") and tuple(r.get("position") or ())==pre
                        and r["genre"] in {"interaction","dialogue"}]
                final=[(oid,r) for oid,r in trace if r.get("carte") and tuple(r.get("position") or ())==gate_xy
                       and r["genre"] in {"interaction","dialogue"}
                       and re.fullmatch(r"(?:convaincre|parler) (?:a )?(?:le |la |l')?"
                                        +re.escape(who),normal(r["titre"]))]
                if len(origin)!=1 or len(final)!=1:
                    rejects["ancre_de_journal_non_unique"]+=1
                    continue
                o_id, o=origin[0]
                g_id, g=final[0]
                ranks={oid:i for i,(oid,_) in enumerate(trace)}
                if ranks[o_id]>=ranks[g_id] or pre==loc:
                    rejects["ordre_non_recoupé"]+=1
                    continue
                base=native["mapsinformation"][o["carte"]]
                candidates=[mid for mid,r in native["mapsinformation"].items()
                            if (r.get("posX"),r.get("posY"))==loc
                            and r.get("worldMap")==base.get("worldMap")
                            and r.get("subAreaId")==base.get("subAreaId")]
                if not candidates:
                    rejects["collecte_hors_du_secteur_du_repère"]+=1
                    continue
                item,possessed,substitute=ids
                names={i:native["items"][i]["nom"] for i in ids}
                # Coordinates are from the source; never choose between maps
                # merely because one ID is closer or the XY is identical.
                proposals.append(dict(quête=q, repère=o_id, titre_repère=o["titre"], carte_du_repère=o["carte"],
                   carte_de_présentation=g["carte"], objectif_de_présentation=g_id,
                   coordonnées_de_présentation=list(gate_xy), coordonnées_de_collecte=list(loc),
                   cartes_candidates_non_résolues=sorted(candidates), carte_de_collecte=None,
                   objet_du_passage=item, objet_déjà_possédé=possessed, alternative=substitute,
                   noms_objets=names, inventaire_non_observé=True))
    return dict(alternatives=proposals,non_proposées=dict(rejects))


def choose(evidence,state):
    """Choose from confirmed inventory only; never infer or remove an item."""
    if not isinstance(state,dict) or state.get("inventaire_confirmé") is not True:
        return dict(état="inventaire_inconnu")
    inv=state.get("inventaire")
    if not isinstance(inv,dict):
        return dict(état="inventaire_inconnu")
    ids=(evidence["objet_déjà_possédé"],evidence["alternative"])
    values=[]
    for i in ids:
        found=[inv[k] for k in (i,str(i)) if k in inv]
        if len(found)>1 and (found[0]!=found[1] or type(found[0]) is not type(found[1])):
            return dict(état="inventaire_inconnu")
        values.append(found[0] if found else 0)
    if any(type(n) is not int or n<0 for n in values):
        return dict(état="inventaire_inconnu")
    if values[0]>0:
        return dict(état="présenter_objet_possédé", objet=ids[0], collecte_supplémentaire=False)
    if values[1]>0:
        return dict(état="présenter_alternative_possédée", objet=ids[1], collecte_supplémentaire=False)
    return dict(état="collecter_alternative_au_passage", objet=ids[1], collecte_supplémentaire=True)


def project(plan,index):
    rows=deepcopy(plan["etapes"])
    cards={r["quete"]:r for r in rows}
    notes=[]
    for f in index["alternatives"]:
        c=cards.get(f["quête"])
        if not c or len(c["actions_locales"])>=850 or any(x.startswith(START) for x in c["actions_locales"]):
            continue
        hits=[i for i,t in enumerate(c["actions_locales"]) if PICK["fold"](f["titre_repère"]) in PICK["fold"](t)]
        if len(hits)!=1:
            continue
        names=f["noms_objets"]
        main,owned,alt=(names[f[k]] for k in ("objet_du_passage","objet_déjà_possédé","alternative"))
        x,y=f["coordonnées_de_collecte"]
        gx,gy=f["coordonnées_de_présentation"]
        text=(f"{START} quand tu prends « {main} » [{x}, {y}], ramasse aussi « {alt} » "
              f"seulement si tu n’as ni « {owned} » ni « {alt} » dans l’inventaire. "
              f"Tu peux présenter l’un ou l’autre au gardien [{gx}, {gy}], une fois dans le temple.")
        if len(text)>1100:
            continue
        at=hits[0]+1
        c["actions_locales"].insert(at,text)
        for marker in c.get("succes_donjons",()):
            if marker["avant"]>=at:
                marker["avant"]+=1
        notes.append(f|dict(note=text))
    return rows,notes

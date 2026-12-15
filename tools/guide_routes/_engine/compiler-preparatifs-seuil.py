"""Compile separate entrance and interior preparations from archived source prose."""
from collections import Counter, defaultdict
from copy import deepcopy
from pathlib import Path
import re
from runpy import run_path

ALT = run_path(str(Path(__file__).parent / "compiler-alternatives-inventaire.py"))
PICK = ALT["PICK"]
norm, item_key, hit_xy = (ALT[k] for k in ("normal","item_key","hit_xy"))
XY = ALT["XY"]
START = "À récupérer en route :"
ENTRY = "Au seuil :"
PLACE = re.compile(r"\b(?:place|placez|depose|deposez) (?P<items>[^.]+?) sur (?:les|des) "
                   r"(?:(?P<n>deux|trois|quatre|cinq|[2-9]) )?(?:statues?|statuettes?|socles?)\b")
CHANT = re.compile(r"\b(?:utilise|utilisez|reproduis|reproduisez) le chant (?:entendu )?(?:de |dans )"
                   r"(?P<item>[^,.;]+)$")
COLLECT = re.compile(r"\b(?:prends?|prendre|ramassez?|ramasser|recupere[rz]?|recuperer) (?:aussi )?")
NUMBER = {"deux":2,"trois":3,"quatre":4,"cinq":5}
ROOM = re.compile(r"\b(?:franchir|ouvrir) (?:le seuil|l'acces|la porte)\b")


def compile_preparations(native, compiled, authored, alternatives):
    names=defaultdict(list)
    for i,r in native["items"].items():
        if isinstance(r.get("nom"),str) and r["nom"]:
            names[norm(r["nom"])].append(i)
    by_quest=defaultdict(list)
    for r in authored:
        by_quest[r["quete"]].append(r)
    refus, found=Counter(),[]
    for alt in alternatives["alternatives"]:
        q=alt["quête"]
        docs=by_quest[q]
        if len(docs)!=1:
            refus["source_non_unique"]+=1
            continue
        chunks=[norm(x) for x in docs[0]["actions"]]
        gate_xy=tuple(alt["coordonnées_de_présentation"])
        coupled=[]
        for i,line in enumerate(chunks):
            placement=PLACE.search(line)
            song=CHANT.search(line.rstrip("."))
            if placement and song and {hit_xy(v) for v in XY.findall(line)}=={gate_xy}:
                coupled.append((i,placement,song))
        if len(coupled)!=1:
            refus["seuil_et_dialogue_non_distingués"]+=1
            continue
        i,place,song=coupled[0]
        pre=chunks[:i]
        phrases=_collection_phrases(pre)
        def resolve(order):
            alias=item_key(order)
            options=[]
            for title,items in names.items():
                if title!=alias and not title.startswith(alias+" "):
                    continue
                # A shortened name must resolve to a single full name in the
                # collection instructions before these two gates.
                pattern=re.compile(r"(?<!\w)"+re.escape(title)+r"(?!\w)")
                matches=[]
                for rank,s,xy in phrases:
                    m=pattern.search(s)
                    if m and COLLECT.search(s[:m.start()]):
                        matches.append((rank,xy))
                if matches:
                    options.append((items,matches))
            if len(options)!=1:
                return None
            ids,spots=options[0]
            if len(ids)!=1 or len({xy for _,xy in spots})!=1:
                return None
            item,=ids
            rank,xy=min(spots)
            return dict(objet=item,nom=native["items"][item]["nom"],position=list(xy),
                        carte_de_collecte=None,ordre_source=rank)
        pieces=re.split(r",\s*|\s+et\s+",place["items"])
        expected=place["n"]
        count=NUMBER.get(expected) or (int(expected) if expected and expected.isdecimal() else None)
        threshold,inside=[resolve(x) for x in pieces],resolve(song["item"])
        if (len(threshold)<2 or count!=len(threshold) or not all(threshold) or not inside
                or len({inside["objet"],*(x["objet"] for x in threshold)})!=len(threshold)+1
                or alt["objet_du_passage"] not in {x["objet"] for x in threshold}):
            refus["liste_ou_collectes_non_recoupées"]+=1
            continue
        ids=compiled["quêtes"][q]["objectifs"]
        if alt["objectif_de_présentation"] not in ids or alt["repère"] not in ids:
            refus["repères_natifs_non_recoupés"]+=1
            continue
        a,b=ids.index(alt["repère"]),ids.index(alt["objectif_de_présentation"])
        at=[]
        for oid in ids[a+1:b]:
            r=compiled["objectifs_expliqués"].get(oid,{})
            if (r.get("carte") and tuple(r.get("position") or ())==gate_xy
                    and r["carte"]!=alt["carte_de_présentation"]
                    and r.get("genre")=="interaction" and ROOM.search(norm(r["titre"]))):
                at.append((oid,r))
        if len(at)!=1:
            refus["seuil_natif_non_distinct"]+=1
            continue
        oid,door=at[0]
        native_door=native["mapsinformation"][door["carte"]]
        native_guard=native["mapsinformation"][alt["carte_de_présentation"]]
        if (native_door.get("worldMap",-1)<=0 or native_door.get("worldMap")==native_guard.get("worldMap")
                or native_door.get("subAreaId")!=native_guard.get("subAreaId")):
            refus["rôles_extérieur_intérieur_non_recoupés"]+=1
            continue
        found.append(dict(quête=q, repère=alt["repère"], titre_repère=alt["titre_repère"],
                          carte_extérieure=door["carte"], objectif_du_seuil=oid, titre_du_seuil=door["titre"],
                          carte_intérieure=alt["carte_de_présentation"], objectif_du_gardien=alt["objectif_de_présentation"],
                          position=list(gate_xy), statues=threshold, chant=inside,
                          collecte=sorted([*threshold,inside],key=lambda t:t["ordre_source"])))
    return dict(préparatifs=found,non_proposés=dict(refus))


def _collection_phrases(chunks):
    out=[]
    for i,line in enumerate(chunks):
        offset=0
        for sentence in re.split(r"(?<=[.!?])\s+",line):
            coords=list(XY.finditer(sentence))
            if len(coords)==1:
                out.append((i*10000+offset,sentence,hit_xy(coords[0].groups())))
            else:
                for xy in coords:
                    clause=re.match(r"\s*\(([^()]*)\)",sentence[xy.end():])
                    if clause:
                        out.append((i*10000+offset+xy.start(),clause[1],hit_xy(xy.groups())))
            offset+=len(sentence)+1
    return out


def evaluate(spec,state):
    """Report separate missing objects, never infer entry or dialog completion."""
    if not isinstance(state,dict) or state.get("inventaire_confirmé") is not True:
        return dict(état="inventaire_inconnu")
    inv=state.get("inventaire")
    if not isinstance(inv,dict):
        return dict(état="inventaire_inconnu")
    stages={}
    group={"statues":spec["statues"],"chant":[spec["chant"]]}
    for stage,items in group.items():
        missing=[]
        for obj in items:
            key=obj["objet"]
            values=[inv[x] for x in (key,str(key)) if x in inv]
            if any(type(n) is not int or n<0 for n in values) or len(set(values))>1:
                return dict(état="inventaire_inconnu")
            if not values or values[0]==0:
                missing.append(key)
        stages[stage]=missing
    return dict(état="inventaire_vérifié", manque_avant_le_seuil=stages["statues"], manque_pour_le_dialogue=stages["chant"])


def project(plan,index):
    rows=deepcopy(plan["etapes"])
    cards={c["quete"]:c for c in rows}
    notes=[]
    for spec in index["préparatifs"]:
        c=cards.get(spec["quête"])
        if not c or len(c["actions_locales"])>848 or any(x.startswith((START,ENTRY)) for x in c["actions_locales"]):
            continue
        def anchor(label):
            hits=[i for i,line in enumerate(c["actions_locales"]) if PICK["fold"](label) in PICK["fold"](line)]
            return hits[0] if len(hits)==1 else None
        before=anchor(spec["titre_repère"])
        door=anchor(spec["titre_du_seuil"])
        if before is None or door is None or before>=door:
            continue
        spots=" ; ".join(f"{r['nom']} [{r['position'][0]}, {r['position'][1]}]" for r in spec["collecte"])
        early=f"{START} si ces objets te manquent, ramasse {spots} avant de rejoindre le temple."
        statues=", ".join(r["nom"] for r in spec["statues"][:-1])+" et "+spec["statues"][-1]["nom"]
        x,y=spec["position"]
        late=(f"{ENTRY} [{x}, {y}], dépose {statues} sur les statues pour ouvrir l’accès. "
              f"Garde « {spec['chant']['nom']} » pour reproduire le chant au gardien, à l’intérieur.")
        if max(map(len,(early,late)))>1100:
            continue
        for at,text in ((door,late),(before+1,early)):
            c["actions_locales"].insert(at,text)
            for marker in c.get("succes_donjons",()):
                if marker["avant"]>=at:
                    marker["avant"]+=1
        notes.append(spec | dict(notes=[early,late]))
    return rows,notes

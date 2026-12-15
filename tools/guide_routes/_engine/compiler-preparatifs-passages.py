"""Discover non-combat party preparation from local structured quest solutions.

The client authenticates a destination/objective, not the editorial party size.
Suggestions stay explicitly attributed; unanchored/conflicting hints are audit only.
No input quest names, quest IDs, transport, or player-state inference.
"""
from collections import Counter, defaultdict
from copy import deepcopy
import json
import re
import unicodedata


def norm(text):
    text = unicodedata.normalize("NFKD", text.casefold().replace("œ", "oe"))
    text = "".join(c for c in text if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", text.replace("’", "'").replace("−", "-")).strip()


WORDS = dict(zip("un une deux trois quatre cinq six sept huit neuf dix onze douze treize quatorze quinze seize".split(),
                 [1, *range(1,17)], strict=True))
NUM = r"(?:[1-9][0-9]?|" + "|".join(WORDS) + r")"
PEOPLE = r"(?:personnages?|joueurs?|personnes?|amis?|amies?|compagnons?)"
MECH = re.compile(r"\b(?:dalles?|grilles?|leviers?|portes?|cadrans?)\b")
LABEL = re.compile(r"\b(?:dalles?|grilles?|leviers?|plaques? de pression|pressure plates?|levers?)\b")
PLATE = re.compile(r"\b(?:dalles?|grilles?|leviers?)\b|\bportes? [a-z]+")
DOOR = re.compile(r"\b(?:grilles?|portes?(?: elementaires?)?)\b")
COORD = re.compile(r"\[\s*(-?\d+)\s*,\s*(-?\d+)\s*\]")
HEADING = re.compile(r"^(?:etape|partie) \d+\s*[:.]?$")
ROOM = re.compile(r"\b(?:dans|pour) la (premiere|seconde|deuxieme|troisieme|derniere) salle\b")
AMBIGUOUS = re.compile(r"\b(?:a verifier|il semblerait|probablement|cel[aà] sera modifie)\b")
FIRST = re.compile(r"\b(?:jamais (?:fait|resolu)|si vous devez resoudre|pour (?:la )?premiere fois)\b")
OPEN = re.compile(r"\b(?:si .{1,35}(?:deja ouvertes?|pas encore ouvertes?)|si elles? ne (?:sont|est) pas (?:encore )?ouvert(?:e?s?)|(?:evitable|pas besoin de refaire) si deja)\b")
ACCESS = re.compile(r"\b(?:acces|entree|grotte|souterrain|crypte|salle|grille|mine|pyramide)\b")
SOLO = re.compile(r"\b(?:vous (?:pouvez|pourrez)|vous-meme) .{0,95}?(?:tout seul|en solo|a vous seul)\b")
EACH = re.compile(r"\bclique[rz] .{0,65}?\b(?:sur la (?:grille|porte|dalle)|sur le levier) avec tous vos personnages\b")
BORROWED = re.compile(r"\b(?:passage|porte|grille) ouvert(?:e)? par une autre personne\b")
LEVER_ROLE = re.compile(r"\bun personnage dans .{1,100}?(?:devra |doit )actionner le levier\b")
SPECIAL_ROLE = re.compile(r"\b(?:de chaque ordre|un sadida|un osamodas|un alchimiste)\b")
CAP = "(?P<n>" + NUM + ")"
EXTRA = [
    re.compile(r"\b" + CAP + r" " + PEOPLE + r" (?:en plus de vous|supplementaires?|de plus)\b"),
    re.compile(r"\b(?:de|par|avec|reunir|ramener) " + CAP + r" autres " + PEOPLE + r"\b"),
    re.compile(r"\b(?:aide de|aider de|accompagne(?:r)? (?:de|par)|ramener) " + CAP + r" " + PEOPLE + r"\b"),
]
TOTAL = [
    re.compile(r"\b(?:etre|prevoyez|faudra|reunir|avoir|besoin (?:de|au maximum de)) (?:au moins |au minimum |minimum |exactement |au total |a )?" + CAP + r" " + PEOPLE + r"\b"),
    re.compile(r"\betre (?:minimum )?" + CAP + r"(?= minimum\b| pour (?:ouvrir|franchir)|, placez)"),
    re.compile(r"\bchacun des " + CAP + r" " + PEOPLE + r"\b"),
    re.compile(r"\b" + CAP + r" " + PEOPLE + r" (?:\(vous compris\)|au total\b)"),
]
ON_PLATES = re.compile(r"\b" + CAP + r" (?:de vos )?" + PEOPLE +
                       r" (?:(?:se placent|doivent se placer) )?sur (?:les |des |\d+ |les \d+ |l'une des ){0,3}(?:dalles?|cases?|plaques?)\b")
LEVER_OTHER = re.compile(r"\b(?:un autre " + PEOPLE + r"(?: devra)? (?:actionne[rz]?|active[rz]?) le levier|levier avec un (?P<ordinal>[2-9])(?:eme|e) " + PEOPLE + r")\b")
LEVER_UNSPECIFIED = re.compile(r"\b(?:un personnage actionne|vous devrez activer|actionnez) (?:le|les) leviers?\b")
PLATE_COUNT = re.compile(r"\b" + CAP + r" dalles?\b")
STAT = re.compile(r"\b(?:1000|1\s?000)\b")
STAT_NEG = re.compile(r"\b(?:plus necessaire|plus besoin|n'est plus)\b")
REUSE = re.compile(r"\btoucher le cadran\b")
POSITION_ONLY = re.compile(r"\b(?:dalle|case)\b.{0,50}\[")
DOOR_CLASS = re.compile(r"\bportes? (elementaires?)\b")


def number(token):
    return int(token) if token.isdigit() else WORDS[token]


def numbers(patterns, text):
    return {number(m.group("n"))
            for pattern in patterns for m in pattern.finditer(text)}


def measures(text):
    s = norm(text)
    if not PLATE.search(s):
        return {}
    extra_lever = LEVER_OTHER.search(s)
    without_lever = (s[:extra_lever.start()]+" "+s[extra_lever.end():]) if extra_lever else s
    totals, aids = numbers(TOTAL,without_lever),numbers(EXTRA,without_lever)
    slots = numbers([ON_PLATES],s)
    if slots and extra_lever and len(slots)==1:
        n = next(iter(slots))
        if not extra_lever["ordinal"] or int(extra_lever["ordinal"])==n+1:
            totals.add(n+1)
    # "Il faudra 3 personnes en plus de vous" yields both regex matches;
    # the explicit complement controls this reading, not the looser pattern.
    if len(aids)==1 and totals==aids:
        totals=set()
    totals.update(n+1 for n in aids)
    totals.discard(1)  # a lone actor is a role, not a proven party size
    room = ROOM.search(s)
    return dict(effectifs=sorted(totals), aides=sorted(aids),
                dalles=sorted(numbers([PLATE_COUNT],s)), placés=sorted(slots),
                levier=("autre" if extra_lever else "opérateur_mentionné" if LEVER_ROLE.search(s)
                        else "distinct_non_prouvé" if LEVER_UNSPECIFIED.search(s) else None),
                salle=room[1] if room else None, accès_déjà_ouvert=bool(OPEN.search(s)),
                première_fois=bool(FIRST.search(s)), solo_conditionnel=bool(SOLO.search(s)),
                cadran=bool(REUSE.search(s)), incertain=bool(AMBIGUOUS.search(s)),
                clic_par_personnage=bool(EACH.search(s) and BORROWED.search(s)),
                rôles_spécifiques=bool(SPECIAL_ROLE.search(s)))


def blocks(row):
    rows = row.get("solution_blocks") or []
    usable = [(b.get("order"), b.get("content")) for b in rows
              if isinstance(b,dict) and type(b.get("order")) is int and isinstance(b.get("content"),str)
              and b["content"].strip()]
    if usable:
        return sorted(usable, key=lambda x:x[0])
    out=[]
    for step in row.get("solution_steps",[]):
        for line in step.get("objectives",[]):
            if isinstance(line.get("text"),str) and line["text"].strip():
                out.append((len(out)+1, line["text"]))
    return out


def _hops(rows, i):
    """The closest preceding explicit trip coordinate, never across a heading."""
    for j in range(i,max(i-13,-1),-1):
        s=norm(rows[j][1])
        if HEADING.fullmatch(s):
            break
        coords={tuple(map(int,c)) for c in COORD.findall(s)}
        if coords:
            if len(coords)==1 and not POSITION_ONLY.search(s):
                return j,next(iter(coords))
            break
    return i,None


def _window(rows, begin, at):
    limit=at+1
    while limit < min(len(rows),at+7):
        line=norm(rows[limit][1])
        if HEADING.fullmatch(line) or COORD.search(line):
            break
        limit+=1
    return " ".join(norm(t) for _,t in rows[begin:limit])


def _map(native, row):
    m=native["mapsinformation"].get(row.get("carte"),{})
    pos=row.get("position")
    if len(pos or [])!=2 or [m.get("posX"),m.get("posY")]!=pos:
        return None
    return tuple(pos)


def journal_anchor(native, journal, pos, context):
    door=DOOR_CLASS.search(context)
    if door:
        by_title=[(oid,o) for oid,o in journal if DOOR_CLASS.search(norm(o["titre"]))]
        if len(by_title)==1:
            oid,o=by_title[0]
            loc=_map(native,o)
            return oid,o["titre"],o.get("carte") if loc else None,loc,"titre_de_l_objectif"
    at=[(oid,o) for oid,o in journal if pos is not None and _map(native,o)==pos]
    dialogue=[]
    for oid,o in at:
        if o.get("genre")!="dialogue":
            continue
        npc=o.get("entités",{}).get("pnj")
        name=norm(native.get("npcs",{}).get(npc,{}).get("nom",""))
        if name and re.search(r"(?<!\w)"+re.escape(name)+r"(?!\w)",context):
            dialogue.append((oid,o))
    named=[]
    for oid,o in at:
        match=re.fullmatch(r".*\bpassage (?:cache|secret) (?:vers|menant a) (.{3,70})",norm(o["titre"]))
        if match and re.search(r"(?<!\w)"+re.escape(match[1])+r"(?!\w)",context):
            named.append((oid,o))
    exact_gate=[(oid,o) for oid,o in at
                if DOOR.search(norm(o["titre"])) and DOOR.search(context)
                and o.get("genre") in {"interaction","discover"}]
    discoveries=[(oid,o) for oid,o in at if o.get("genre")=="discover" and ACCESS.search(norm(o["titre"]))]
    # A discover objective at the trip destination corroborates where to
    # prepare but doesn't identify the very tile or map instance of the puzzle.
    for candidates,kind in ((named,"passage_nommé_du_journal"),(exact_gate,"objectif_d_accès"),(dialogue,"destination_du_dialogue"),
                            (discoveries,"destination_du_journal")):
        if len(candidates)==1:
            oid,o=candidates[0]
            return oid,o["titre"],o.get("carte"),pos,kind
        if candidates and len({o.get("carte") for _,o in candidates})==1:
            return None
    return None


def _source_hints(folder):
    stats=Counter()
    for path in sorted(folder.glob("ganymede_[0-9]*_action_candidates.json")):
        d=json.loads(path.read_bytes())
        stats["guides_d_actions"]+=1
        for step in d.get("steps",[]):
            for a in step.get("actions",[]):
                stats["actions_scannées"]+=1
                label=a.get("label")
                if isinstance(label,str) and LABEL.search(norm(label)):
                    stats["signaux_d_actions_non_anchrés"]+=1
    for entry in json.loads((folder/"catalog.json").read_bytes()).get("guides",[]):
        gid=entry["id"]
        if not re.fullmatch(r"[a-z0-9_]+",gid) or entry["file"]!=f"{gid}.json":
            raise ValueError(f"Nom de guide invalide : {gid!r}")
        guide=json.loads((folder/entry["file"]).read_bytes())
        if guide.get("id")!=gid:
            raise ValueError(f"Identité de guide invalide : {gid!r}")
        stats["guides_atlas_scannés"]+=1
        for section in guide.get("sections",[]):
            for step in section.get("steps",[]):
                stats["étapes_atlas_scannées"]+=1
                clues=[step.get("notes",""),*step.get("prerequisites",[])]
                stats["signaux_de_notes_non_anchrés"]+=sum(isinstance(t,str) and bool(LABEL.search(norm(t))) for t in clues)
    return dict(stats)


def compile(native,compiled,quests,*,excluded,guide_folder=None):
    raw=native["quests"]; all_anchors=defaultdict(list); review=[]; stats=Counter()
    claims=defaultdict(set)
    for k,row in quests.items():
        stats["solutions_scannées"]+=1
        q=int(k)
        lines=blocks(row)
        stats["blocs_scannés"]+=len(lines)
        signals=[(i,m) for i,(_,t) in enumerate(lines) if MECH.search(norm(t))
                 and (m:=measures(t))]
        if not signals:
            continue
        stats["solutions_avec_signaux"]+=1
        stats["blocs_de_mécanismes"]+=len(signals)
        if q not in raw or excluded(q) or raw[q].get("isEvent"):
            stats["hors_génération"]+=1
            continue
        j=compiled["quêtes"].get(q,{})
        if (row.get("quest_id")!=q or row.get("mapping_status")!="matched"
                or norm(raw[q]["nom"])!=norm(row["name"]) or not j.get("journal_relié")):
            stats["identité_non_recoupée"]+=1
            continue
        jrows=[(o,compiled["objectifs_expliqués"].get(o)) for o in j.get("objectifs",[])]
        if any(o is None for _,o in jrows):
            stats["journal_incomplet"]+=1
            continue
        for i,m in signals:
            at,line=lines[i]
            # Class mentions in separate quests help identify a contradiction;
            # never merge their room layouts or assume they are the same map.
            door=DOOR_CLASS.search(norm(line))
            if door:
                after=" ".join(norm(t) for _,t in lines[i:min(i+2,len(lines))])
                if STAT.search(after):
                    claims["portes élémentaires"].add("non_requise" if STAT_NEG.search(after) else "requise")
            if not any(m[k] for k in ("effectifs","cadran","solo_conditionnel",
                                       "placés","levier","clic_par_personnage","rôles_spécifiques")):
                continue
            begin,coord=_hops(lines,i)
            context=_window(lines,begin,i)
            anchor=journal_anchor(native,jrows,coord,context)
            record=dict(quête=q,bloc=at,**m)
            if not anchor:
                review.append(record|dict(motif="emplacement_ou_objectif_non_recoupé"))
                continue
            oid,title,mid,pos,proof=anchor
            all_anchors[q].append(record|dict(objectif=oid,objectif_titre=title,carte_du_journal=mid,
                       destination=list(pos) if pos else None,ancrage=proof,source=row.get("source_url"),
                       classe="portes élémentaires" if door else None))
    return dict(stats=dict(stats)|(_source_hints(guide_folder) if guide_folder else {}),
                ancres=dict(all_anchors), à_revoir=review,
                conflits={k:sorted(v) for k,v in claims.items() if len(v)>1})


def _insertion_points(lines, destination):
    if not destination:
        return []
    has=lambda t: any(list(map(int,v))==destination for v in COORD.findall(norm(t)))
    return [i for i,t in enumerate(lines) if has(t) and
            (i==0 or not has(lines[i-1]))]


def project(plan, index, *, already=()):
    """Insert a sourced preparation cue, but do not change route or progress."""
    edited=deepcopy(plan["etapes"])
    reports=dict(rappels=[],non_insérés=[],déjà_couverts=[],détails_des_salles=[])
    skip=set(already)
    for row in edited:
        q=row["quete"]
        data=index["ancres"].get(q,[])
        if not data:
            continue
        if q in skip:
            reports["déjà_couverts"].append(q)
            continue
        per=defaultdict(list)
        for hit in data:
            per[hit["objectif"]].append(hit)
        todo=[]
        for oid,hits in per.items():
            first=hits[0]
            why=None
            groups={n for hit in hits if not hit["salle"] for n in hit["effectifs"]}
            if not groups and all(not hit["cadran"] for hit in hits):
                groups={n for hit in hits for n in hit["effectifs"]}
            rooms=[{k:h[k] for k in ("salle","placés","levier","effectifs")} for h in hits if h["salle"]]
            if rooms:
                reports["détails_des_salles"].append(dict(quête=q,objectif=oid,salles=rooms))
            each=any(h["clic_par_personnage"] for h in hits)
            if any(h["classe"] in index["conflits"] for h in hits):
                why="sources_contradictoires"
            elif any(h["rôles_spécifiques"] for h in hits):
                why="rôles_spécifiques_à_conserver"
            elif (len(groups)!=1 and not each) or (groups and each) or any(h["incertain"] for h in hits):
                why="effectif_non_unique_ou_non_prouvé"
            elif not first["source"] or not first["destination"]:
                why="source_ou_destination_manquante"
            elif any(h["solo_conditionnel"] for h in hits):
                why="alternative_solo_à_conserver"
            else:
                visits=_insertion_points(row["actions_locales"],first["destination"])
                if len(visits)!=1:
                    why="point_d_insertion_non_unique"
            if why:
                reports["non_insérés"].append(dict(quête=q,objectif=oid,motif=why))
                continue
            total=next(iter(groups),None)
            need=f"{total} personnages au total"
            x,y=first["destination"]
            where=f"Avant de partir pour [{x}, {y}]"
            qualifies=(any(h["première_fois"] or h["cadran"] for h in hits)
                       or any(h["accès_déjà_ouvert"] for h in hits))
            line=f"{where} : le guide source indique {need}."
            if each:
                line=(f"Avant de franchir le passage [{x}, {y}] : selon le guide source, chaque personnage "
                      "qui fait la quête doit cliquer lui-même sur la grille. Suivre quelqu’un qui l’a ouverte ne valide pas l’étape.")
            elif any(h["cadran"] for h in hits):
                line=(f"{where} : le guide source indique {need} si l’énigme n’a jamais été résolue. "
                      "Si tu l’as déjà faite, vérifie si « Toucher le cadran » est disponible.")
            elif qualifies:
                line=f"{where} : le guide source indique {need} si le passage n’est pas déjà débloqué."
            roles={h["placés"][0] for h in hits if len(h["placés"])==1 and h["levier"]=="autre"}
            if total is not None and roles=={total-1}:
                line+=f" {total-1} sur les cases, une autre personne au levier."
            todo.append((visits[0],line,dict(quête=q,objectif=oid,effectif_documenté=total,
                         clic_par_personnage=each, position=first["destination"],statut="préparation_documentée_non_testée_en_jeu",
                         source=first["source"])))
        for at,line,proof in sorted(todo,key=lambda x:-x[0]):
            if line in row["actions_locales"]:
                continue
            row["actions_locales"].insert(at,line)
            for s in row.get("succes_donjons",[]):
                if s["avant"]>=at:
                    s["avant"]+=1
            reports["rappels"].append(proof)
    return edited,reports

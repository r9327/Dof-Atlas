"""Find quest objectives to handle before leaving an instance. Never grant progress."""
from collections import Counter, defaultdict
from copy import deepcopy
import re
import unicodedata


def norm(s):
    s=unicodedata.normalize("NFKD",s.casefold().replace("œ","oe"))
    s="".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"\s+"," ",s.replace("’","'")).strip()


EXIT=re.compile(r"\b(?:avant (?:de |d')(?:ressortir|sortir|quitter|emprunter la sortie)|ne (?:sortez|quittez) pas)\b")
POST=re.compile(r"\b(?:une fois (?:le (?:combat|donjon) termine|[^.,;:]{0,40}?(?:vaincus?|vaincues?|battus?)|que vous avez (?:vaincu|battu))|a la fin du (?:combat|donjon)|apres (?:le combat|avoir (?:vaincu|battu)))\b")
OPTION=re.compile(r"\b(?:facultati\w+|simplement obtenir une sauvegarde|sauvegarde (?:vers|pour|du)|sans obligation)\b")
BRANCH=re.compile(r"\b(?:soit vous|auquel cas|si vous (?:choisissez|faites|souhaitez|jouez|vous ralliez)|si vous avez choisi)\b")
SPEAK=re.compile(r"\b(?:reparlez|parlez|discutez|interrogez|montrez|donnez|remettez|annoncez)\b")
USE=re.compile(r"\b(?:cliquez|recuperez|recuperer|ramassez|utilisez|activez|recoltez|prelevez|prenez|trouver|trouverez)\b")
FIGHT=re.compile(r"\b(?:battez|vaincre|affronter|affrontez|combattre|combattez)\b")
PRONOUN=re.compile(r"\b(?:reparlez|parlez)[ -]lui\b")
ENTRY_TEXT=re.compile(r"\b(?:donjon|combat(?:tre)?|vaincre|battez|affronter)\b")
ACTION_MARKER=re.compile(r"\bdonjon\s*:")
SECRET_ROOM=re.compile(r"\b(?:sortie|derniere salle|salle finale|map de fin)\b")
ALLOW_EXIT=re.compile(r"\b(?:vous pouvez sortir|vous pouvez quitter)\b")
COMBAT_START=re.compile(r"\b(?:combat contre|vaincre|tuer|battez|affronter)\b")
GENERIC=set(("aller voir retourner parler donner montrer la le les un une des du de dans et aux au d l x plus "
             "remplir fiole recuperez recuperer sur par pour qui vous cette dont votre avant sortie salle "
             "donjon acceder clique cliquez trouver ayant utilisez utiliser apres").split())


def contains(s,term):
    return bool(term and re.search(r"(?<!\w)"+re.escape(term)+r"(?!\w)",s))


def actor(s):
    return re.sub(r"^(?:(?:les?|la) |l')","",norm(s))


def lexemes(s):
    return {x for x in re.findall(r"[a-z]{5,}",s) if x not in GENERIC}


def source_blocks(row):
    head=[(b["order"],b["content"]) for b in row.get("solution_blocks",[])
          if type(b.get("order")) is int and isinstance(b.get("content"),str) and b["content"].strip()]
    if head:
        return sorted(head)
    lines=[o["text"] for step in row.get("solution_steps",[]) for o in step.get("objectives",[])
           if isinstance(o.get("text"),str) and o["text"].strip()]
    return list(enumerate(lines,1))


def action_hints(line):
    """Split warnings from commands without treating an optional branch as required."""
    s=norm(line)
    if OPTION.search(s):
        return "option",()
    if BRANCH.search(s):
        return "branche",()
    after_boss=POST.search(s)
    if not EXIT.search(s) and not after_boss:
        return "absent",()
    # Do not let the boss in the introductory clause masquerade as the
    # waiting objective; only inspect directives in the text that follows it.
    if after_boss:
        s=s[after_boss.end():]
    candidates=[]
    for clause in re.split(r"[.!?\n]|[;]|\bmais\b",s):
        talk=SPEAK.search(clause)
        collect=USE.search(clause)
        fight=FIGHT.search(clause)
        if talk:
            candidates.append(("dialogue",clause[talk.end():],bool(PRONOUN.search(clause))))
        if collect and (not talk or collect.start()<talk.start()):
            candidates.append(("objet",clause[collect.end():],False))
        if fight and not (talk or collect):
            candidates.append(("combat",clause[fight.end():],False))
    return ("action" if candidates else "sans_action_précise"),tuple(candidates)


def dungeon_catalog(native):
    maps=native["mapsinformation"]; areas=native["subareas"]
    by_map=defaultdict(set); by_sub=defaultdict(set)
    dungeons=native["dungeons"]
    for d,v in dungeons.items():
        name=norm(v.get("nom",""))
        for mid in v.get("mapIds") or ():
            by_map[mid].add(d)
            sub=maps.get(mid,{}).get("subAreaId")
            if sub is not None and name==norm(areas.get(sub,{}).get("nom","")):
                by_sub[sub].add(d)
    inf={}
    for d,v in dungeons.items():
        names=sorted({actor(native["monsters"].get(i,{}).get("nom",""))
                      for i in v.get("bosses",())}-{""})
        inf[d]=(norm(v.get("nom","")),names)
    return dict(by_map=by_map,by_sub=by_sub,meta=inf)


def objective_location(native,catalog,o):
    mid=o.get("carte"); maps=native["mapsinformation"]
    if mid not in maps:
        return None
    direct=catalog["by_map"].get(mid,set())
    ds=direct or catalog["by_sub"].get(maps[mid].get("subAreaId"),set())
    if len(ds)!=1:
        return None
    d=next(iter(ds))
    row=native["dungeons"][d]
    if mid in {row.get("entranceMapId"),row.get("exitMapId")}:
        return None
    return d,mid,"carte_de_donjon" if direct else "sous_zone_unique_de_la_salle_interieure"


def reference_fight(native,catalog,o):
    if o.get("genre")!="combat":
        return None
    e=o.get("entités",{}); mid=o.get("carte"); mon=e.get("monstre")
    if len(catalog["by_map"].get(mid,()))!=1 or not mon or not e.get("donjon"):
        return None
    d=next(iter(catalog["by_map"][mid]))
    if mon not in native["dungeons"][d]["bosses"]:
        return None
    return d,mid,mon


def related_action(native,o,action,near,catalog,location):
    kind,detail,pronoun=action
    if kind=="combat":
        return False  # a fight is not quietly downgraded to a reminder
    entity=o.get("entités",{})
    who=actor(entity.get("nom_pnj",""))
    if kind=="dialogue":
        if o.get("genre") not in {"dialogue","item"} or not who:
            return False
        if contains(detail,who):
            return True
        d=location[0]
        return pronoun and who in catalog["meta"][d][1] and any(
            contains(near,v) for v in (catalog["meta"][d][0],who))
    if o.get("genre") not in {"interaction","item"}:
        return False
    # When the game only supplies a sentence, require identifying words
    # from that action, not the name of the dungeon or the verb "Sortir".
    d=location[0]
    regional=lexemes(catalog["meta"][d][0])|set().union(*(lexemes(n) for n in catalog["meta"][d][1]))
    name=norm(entity.get("nom_objet",""))
    if name and contains(detail,name):
        return True
    content=(lexemes(norm(o["titre"])) & lexemes(detail))-regional
    return len(content)>=2 or (len(content)==1 and
        (len(next(iter(content)))>=7 or "sur le "+next(iter(content)) in detail
         and "sur le "+next(iter(content)) in norm(o["titre"])))


def compile(native,compiled,quests,*,excluded):
    catalog=dungeon_catalog(native)
    journal=compiled["objectifs_expliqués"]
    stats=Counter(); pending=[]; found=defaultdict(dict); fights=defaultdict(list)
    for q,r in compiled["quêtes"].items():
        if excluded(q) or not r.get("journal_relié") or native["quests"][q].get("isEvent"):
            continue
        for oid in r["objectifs"]:
            p=reference_fight(native,catalog,journal.get(oid,{}))
            if p:
                fights[q].append((oid,*p))
    for k,row in quests.items():
        q=int(k); blocks=source_blocks(row)
        stats["solutions_scannées"]+=1
        stats["blocs_scannés"]+=len(blocks)
        seen=False
        quest=native["quests"].get(q)
        linked=compiled["quêtes"].get(q,{})
        usable=(quest and not excluded(q) and not quest.get("isEvent") and linked.get("journal_relié")
                and row.get("quest_id")==q and row.get("mapping_status")=="matched"
                and norm(quest.get("nom",""))==norm(row.get("name","")) and row.get("source_url"))
        ids=linked.get("objectifs",[]) if usable else []
        relevant=[(i,oid,journal[oid],location) for i,oid in enumerate(ids) if oid in journal
                  and (location:=objective_location(native,catalog,journal[oid]))]
        for j,(n,line) in enumerate(blocks):
            s=norm(line)
            exit_=bool(EXIT.search(s))
            post=bool(POST.search(s))
            if not (exit_ or post):
                continue
            seen=True
            stats["mentions_explicites_de_sortie" if exit_ else "mentions_après_combat"]+=1
            if not usable:
                stats["hors_génération_ou_identité_non_recoupée"]+=1
                continue
            previous=blocks[max(0,j-7):j]
            near=" ".join(norm(text) for _,text in (*previous,(n,line)))
            label,hints=action_hints(line)
            if not exit_ and not SECRET_ROOM.search(s):
                # "Une fois le combat terminé" alone does not mean you
                # cannot leave or come back without doing it.
                continue
            if label in {"option","branche"}:
                stats["astuce_ou_branche_non_imposée"]+=1
                continue
            own_previous=fights.get(q,())
            if not hints:
                stats["action_non_précisée"]+=1
                continue
            matches=[]
            for pos,oid,o,location in relevant:
                di,mid,kind=location
                name,bosses=catalog["meta"][di]
                marker=contains(near,name) or any(contains(near,who) for who in bosses)
                prior=[(fid,mid_b,mon) for fid,d,mid_b,mon in own_previous
                       if d==di and ids.index(fid)<pos]
                if not marker and not prior:
                    continue
                if any(related_action(native,o,action,near,catalog,location) for action in hints):
                    matches.append((oid,o,location,prior))
            # Do not choose between repeated same-name dialogues on the same
            # room, or between a pre-fight and a post-fight action.
            if len(matches)!=1:
                reason="objectif_ou_salle_non_recoupé" if not matches else "plusieurs_objectifs_possibles"
                pending.append(dict(quête=q,bloc=n,motif=reason,candidats=[r[0] for r in matches]))
                stats[reason]+=1
                continue
            oid,o,(di,mid,where),prior=matches[0]
            impact="rester_dans_le_donjon_avant_sortie"
            rec=dict(quête=q,nom_quête=quest["nom"],objectif=oid,action=o["titre"],carte_exacte=mid,
                     preuve_de_lieu=where,donjon=di,nom_donjon=native["dungeons"][di]["nom"],
                     boss_du_donjon=[native["monsters"][m]["nom"] for m in native["dungeons"][di]["bosses"]
                                     if native["monsters"].get(m,{}).get("nom")],
                     combat_natif=prior[0] if len(prior)==1 else None,bloc=n,source=row["source_url"],
                     statut=impact,genre=o["genre"])
            found[q].setdefault(oid,rec)
        if seen:
            stats["quêtes_avec_mention"]+=1
    return dict(rappels={q:list(v.values()) for q,v in found.items()},
                combats=dict(fights),limites=dict(stats),à_revoir=pending)


def _entry(lines,fact):
    name=norm(fact["nom_donjon"]); boss=[actor(x) for x in fact["boss_du_donjon"]]
    headers=[i for i,t in enumerate(lines) if ACTION_MARKER.search(norm(t)) and contains(norm(t),name)]
    if headers:
        return headers[0] if len(headers)==1 else None
    likely=[]; combats=[]
    for i,t in enumerate(lines):
        s=norm(t)
        if cut:=EXIT.search(s):
            s=s[:cut.start()]
        if any(contains(s,b) for b in boss) and COMBAT_START.search(s):
            combats.append(i)
        elif contains(s,name) and ENTRY_TEXT.search(s) and "sur la page" not in s:
            likely.append(i)
    if len(combats)==1 and (not likely or all(0<=combats[0]-i<=2 for i in likely)):
        return combats[0]
    return likely[0] if not combats and len(likely)==1 else None


LOOT_EXIT_PREFIX="Passage de donjon · "
DROP_ITEM=re.compile(r"drop\s*:\s*([1-9]\d*)\s*[x×]\s+(.+)")
DROP_ON=re.compile(r"drop sur\s*:\s*(.*?)\s+\d+(?:[.,]\d+)?%")
R_LOOT=re.compile(r"^recuperer\s+")


def loot_visit(native,compiled,card,boss_room,boss,at):
    """Match the named loot and boss to a verified interaction and hand-over."""
    lines=card["actions_locales"]
    # Allow only the exact, adjacent pair of source lines. On replay the
    # already inserted exit notes can sit between the drop and the header.
    before=[norm(t) for t in lines[:at] if not t.startswith(("Avant de sortir de ",LOOT_EXIT_PREFIX))]
    if len(before)<2:
        return None
    item=DROP_ITEM.fullmatch(before[-2])
    drop=DROP_ON.fullmatch(before[-1])
    if not item or not drop or actor(drop[1])!=actor(native["monsters"][boss]["nom"]):
        return None
    q=card["quete"]
    rec=compiled["quêtes"].get(q,{})
    base=native["quests"].get(q,{})
    if not rec.get("journal_relié") or base.get("isEvent") or base.get("repeatType"):
        return None
    objs=compiled["objectifs_expliqués"]
    goals=rec.get("objectifs",())
    found=[]
    for o,t in zip(goals,goals[1:]):
        a,b=objs.get(o,{}),objs.get(t,{})
        ea,eb=a.get("entités",{}),b.get("entités",{})
        ra,rb=(native["questobjectives"].get(i,{}) for i in (o,t))
        def owns(raw,i):
            s=native["queststeps"].get(raw.get("stepId"),{})
            return s.get("questId")==q and s.get("objectiveIds",()).count(i)==1
        if (a.get("genre")!="interaction" or ra.get("typeId")!=0 or not owns(ra,o)
                or a.get("carte")!=boss_room or ra.get("mapId")!=boss_room
                or not R_LOOT.search(norm(a.get("titre","")))
                or not contains(norm(a["titre"]),actor(drop[1]))
                or not ea.get("libelle_natif") or ea["libelle_natif"]!=ra.get("parameters",{}).get("parameter0")
                or b.get("genre")!="item" or rb.get("typeId")!=3 or not owns(rb,t)
                or norm(eb.get("nom_objet",""))!=item[2] or eb.get("quantite")!=int(item[1])):
            continue
        p=rb.get("parameters",{})
        i=eb.get("objet")
        if (i not in native["items"] or norm(native["items"][i]["nom"])!=item[2]
                or p.get("parameter1")!=i or p.get("parameter2")!=int(item[1])):
            continue
        found.append(dict(quête=q,objectif_du_butin=o,objectif_de_remise=t,objet=i,
                          quantité=int(item[1]),carte_du_boss=boss_room,monstre=boss))
    return found[0] if len(found)==1 else None


def shared_loot_exits(card,known,native,compiled,independent,cards):
    """A drop may share a boss visit without having a native kill objective."""
    if (not native or not compiled or independent is None
            or not any(ALLOW_EXIT.search(norm(line)) for line in card["actions_locales"])):
        return ()
    out=[]
    for (d,mid,mon),facts in known.items():
        for f in facts:
            q,other=card["quete"],f["quête"]
            if q==other or f["genre"]!="dialogue" or len(f["boss_du_donjon"])!=1:
                continue
            at=_entry(card["actions_locales"],f)
            if at is None or not ALLOW_EXIT.search(norm(card["actions_locales"][at])):
                continue
            proof=loot_visit(native,compiled,card,mid,mon,at)
            if proof and independent(native,cards,(q,other)):
                out.append((at,f|{"visite_de_butin":proof}))
    return out


def project(plan,index,*,omit_local=(),native=None,compiled=None,independent=None):
    """Start-of-visit reminders and conditional safeguards on a shared boss."""
    rows=deepcopy(plan["etapes"]); rank={r["quete"]:i for i,r in enumerate(rows)}
    cards={c["quete"]:c for c in rows}
    fights=index["combats"]
    known=defaultdict(list)
    for q,facts in index["rappels"].items():
        if q not in rank:
            continue
        for f in facts:
            if f["combat_natif"]:
                _,boss_room,monster=f["combat_natif"]
                known[f["donjon"],boss_room,monster].append(f)
    proof=dict(rappels_locaux=[],rappels_si_autre_objectif_actif=[],non_insérés=[])
    for card in rows:
        q=card["quete"]; lines=card["actions_locales"]; inserts=defaultdict(list)
        for f in index["rappels"].get(q,()):
            if (q,f["objectif"]) in omit_local:
                continue
            at=_entry(lines,f)
            if at is None:
                proof["non_insérés"].append(dict(quête=q,objectif=f["objectif"],motif="passage_du_guide_non_unique"))
                continue
            inserts[at].append((f,False))
        for _,d,mid,monster in fights.get(q,()):
            for f in known.get((d,mid,monster),()):
                if f["quête"]==q:
                    continue
                at=_entry(lines,f)
                if at is not None and ALLOW_EXIT.search(norm(lines[at])):
                    inserts[at].append((f,True))
        for at,f in shared_loot_exits(card,known,native,compiled,independent,cards):
            if not any(prev["objectif"]==f["objectif"] for prev,_ in inserts[at]):
                inserts[at].append((f,True))
        for at,entries in sorted(inserts.items(),reverse=True):
            batch=[]
            accepted_shared=False
            scoped_exit=(lines[at] if lines[at].endswith(" (pour cette quête uniquement).")
                         else lines[at].rstrip(".")+" (pour cette quête uniquement).")
            for f,shared in sorted(entries,key=lambda r:(r[1],r[0]["bloc"])):
                title=f["action"]
                if shared:
                    text=(f"Avant de sortir de {f['nom_donjon']} : si « {title} » est l’objectif actif de "
                          f"« {f['nom_quête']} », fais-le avant de quitter la salle.")
                    key="rappels_si_autre_objectif_actif"
                    if "visite_de_butin" in f:
                        # Both objectives must actually be ready. Do not propose
                        # doing the other quest's earlier steps or assume loot.
                        text=(f"{LOOT_EXIT_PREFIX}{f['nom_donjon']}. Si tu as déjà avancé "
                              f"« {f['nom_quête']} » jusqu’au boss, vérifie que le journal demande de "
                              f"vaincre {f['boss_du_donjon'][0]} avant de lancer le combat. Après la victoire, "
                              f"si « {title} » est l’objectif actif, parle au PNJ avant de quitter la salle.")

                else:
                    text=(f"Avant de sortir de {f['nom_donjon']} : si ton journal te demande "
                          f"« {title} », fais-le avant de quitter la salle.")
                    key="rappels_locaux"
                if text in batch or text in lines:
                    continue
                if len(lines)+len(batch)>=850 or len(text)>1100 or shared and len(scoped_exit)>1100:
                    proof["non_insérés"].append(dict(quête=q,objectif=f["objectif"],motif="capacité_du_lecteur"))
                    continue
                accepted_shared |= shared
                batch.append(text)
                proof[key].append(dict(f,fiche=q))
            if batch:
                if accepted_shared:
                    lines[at]=scoped_exit
                lines[at:at]=batch
                for m in card.get("succes_donjons",[]):
                    if m["avant"]>=at:
                        m["avant"]+=len(batch)
    return rows,proof

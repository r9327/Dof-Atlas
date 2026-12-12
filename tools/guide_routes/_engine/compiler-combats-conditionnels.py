"""Decode known conditional combats only when both pinned extracts agree."""


def conditional_fallback(primary, previous, previous_fr, alterations):
    """Keep unknown flags opaque and preserve optional official descriptions."""
    def decode(data, fr, obj, *, extended=False):
        try:
            return primary(data,fr,obj,extended=extended)
        except (ValueError,KeyError):
            if not extended or previous.get(obj.get("id"))!=obj:
                raise
            typ=obj.get("typeId")
            if typ not in {6,16}:
                raise
        fields=obj["parameters"]
        mob,qty,exact,mode,extra=(fields.get(f"parameter{i}") for i in range(5))
        if (fields.get("numParams") not in ({4} if typ==6 else {3,4}) or fields.get("dungeonOnly") not in {0,1}
                or not all(type(v) is int for v in (mob,qty,exact,mode,extra))
                or mob<=0 or qty<=0):
            raise ValueError("Format du combat non recoupé")
        mob_name=fr.get(str(data["monsters"].get(mob,{}).get("nameId")))
        if not isinstance(mob_name,str) or not mob_name.strip() or "#" in mob_name:
            raise ValueError("Monstre sans nom recoupé")
        detail=dict(monstre=mob,quantite=qty,nom_monstre=mob_name,un_seul_combat=True,
                    donjon=bool(fields["dungeonOnly"]),origine="paramètres et localisation recoupés")
        label=f"Vaincre {qty} × {mob_name} en un seul combat"
        if typ==6:
            # The extra payload of this exact dungeon shape refers to an
            # alteration, not automatically to a challenge or an item ID.
            condition=alterations.get(mode,{}) if mode>0 else {}
            key=str(condition.get("nameId"))
            name=fr.get(key)
            if (exact!=0 or extra!=0 or not detail["donjon"] or not isinstance(name,str)
                    or not name.startswith("Idole ") or name!=previous_fr.get(key)
                    or not previous_fr.get(str(condition.get("descriptionId")),"").startswith("{{spell,")):
                raise ValueError("Restriction de combat non identifiée")
            detail.update(altération=mode,idole=name)
            label+=f" dans le donjon, avec « {name} » active"
        else:
            if exact<=0 or exact!=obj.get("mapId") or exact not in data["mapsinformation"]:
                raise ValueError("Deux cartes de combat différentes ou non établies")
            if fields["numParams"]==3 and mode>0 and extra==0:
                # The actual map is known even if the localization explicitly
                # contains an empty room name. No title is fabricated.
                if fr.get(str(mode))!="" or previous_fr.get(str(mode)) not in ("",None):
                    raise ValueError("Libellé de carte non recoupé")
                detail.update(carte_requise=exact,nom_carte_non_fourni=True)
            elif fields["numParams"]==4 and mode==0 and extra>0:
                key=str(extra)
                note=fr.get(key)
                if not isinstance(note,str) or note!=previous_fr.get(key) or "#" in note or len(note)>400:
                    raise ValueError("Texte de combat non recoupé")
                detail.update(carte_requise=exact,consigne_id=extra,consigne=note)
            else:
                raise ValueError("Format des consignes de combat non recoupé")
            label+=" sur cette carte"
            if detail["donjon"]:
                label+=" (dans le donjon)"
            if note:=detail.get("consigne","").strip():
                label+=f" · {note}"
        return "combat",label,detail
    return decode


def report(compiled, native=None):
    """Evidence usable by the planner; no guess about unavailable variants."""
    decoded={}
    for oid,fact in compiled["objectifs_expliqués"].items():
        row=fact["entités"]
        if row.get("origine")=="paramètres et localisation recoupés":
            decoded[oid]=fact
    conflicts={}
    if native:
        def point(map_id):
            data=native["mapsinformation"].get(map_id)
            return dict(id=map_id,position=[data["posX"],data["posY"]]) if data and map_id>0 else None
        for oid,status in compiled["non_interprétés"].items():
            if status["type"]!=16:
                continue
            row=native["questobjectives"][oid]
            p=row["parameters"]
            actual=point(row.get("mapId") or 0)
            target=point(p.get("parameter2") or 0)
            if actual and target and actual["id"]!=target["id"]:
                conflicts[oid]=dict(carte_du_journal=actual,carte_dans_la_condition=target,
                                    n_autorise_pas_de_trajet=True)
    return dict(objectifs=decoded,idoles=sum("altération" in f["entités"] for f in decoded.values()),
                carte_précise=sum("carte_requise" in f["entités"] for f in decoded.values()),
                consignes_visibles=sum(bool(f["entités"].get("consigne")) for f in decoded.values()),
                conflits_de_cartes=conflicts)


def shared_fights(native, compiled, profiles):
    """Offer data-backed sharing candidates, never a proof of simultaneous availability."""
    from collections import defaultdict
    from itertools import combinations

    dungeon_index=defaultdict(set)
    for di,d in native["dungeons"].items():
        for mid in d.get("mapIds",[]):
            for mob in d.get("bosses",[]):
                dungeon_index[mid,mob].add(di)
    owner={}
    for q,r in compiled["quêtes"].items():
        if r["journal_relié"] and not r["événement"]:
            for index,oid in enumerate(r["objectifs"],1):
                owner[oid]=(q,index)

    buckets=defaultdict(list)
    for oid,fact in compiled["objectifs_expliqués"].items():
        if fact["genre"]!="combat" or oid not in owner:
            continue
        row=fact["entités"]
        if not row.get("un_seul_combat") or row.get("consigne"):
            continue
        mid=fact.get("carte"); mob,qty=row.get("monstre"),row.get("quantite")
        if not all(type(v) is int and v>0 for v in (mid,mob,qty)):
            continue
        matches=dungeon_index.get((mid,mob),set())
        if row.get("donjon") and len(matches)==1:
            anchor=("donjon",next(iter(matches)),mid,mob)
        elif row.get("donjon") is False and row.get("carte_requise")==mid:
            anchor=("carte",mid,mid,mob)
        else:
            continue
        q,index=owner[oid]
        buckets[anchor].append(dict(quête=q,objectif=oid,rang_objectif=index,
                                    quantité=qty,altération=row.get("altération"),idole=row.get("idole")))
    membership={mode:{r["quete"] for r in p["etapes"]} for mode,p in profiles.items()}
    fights=[]
    for (category,area,mid,mob),values in sorted(buckets.items()):
        for a,b in combinations(values,2):
            if a["quête"]==b["quête"]:
                continue
            if a["altération"] is not None and b["altération"] is not None and a["altération"]!=b["altération"]:
                continue
            covered=[mode for mode,ids in membership.items() if {a["quête"],b["quête"]}<=ids]
            fights.append(dict(donjon=area if category=="donjon" else None,carte=mid,monstre=mob,
                               objectifs=[a,b],quantité_un_combat=max(a["quantité"],b["quantité"]),
                               idole=a["idole"] or b["idole"],profils=covered,
                               états_des_quêtes_non_vérifiés=True))
    return dict(candidats=fights,au_catalogue=len(fights),
                par_profil={mode:sum(mode in f["profils"] for f in fights) for mode in profiles},
                avec_idole=sum(bool(f["idole"]) for f in fights))

"""Replay only final in-memory annotations, never rebuild or publish a guide."""
from argparse import ArgumentParser
from collections import Counter
from copy import deepcopy
import gzip
from hashlib import sha256
from functools import lru_cache
import json
from pathlib import Path
from runpy import run_path
import tarfile

ROOT=Path(__file__).parent
PIPE=run_path(str(ROOT/"appliquer-passages-atlas.py"))["pipeline"]()
LEGACY=run_path(str(ROOT/"compiler-passages-combats.py"))
READER=run_path(str(ROOT/"integrer-source-aventure.py"))


def incoming_copy(plan, proposals):
    """The frozen baseline already contains legacy Wa recommendations.

    Reconstruct the late pass's input in memory by dropping only the two exact
    strings rendered from each archived proof. Never remove an editorial step.
    """
    rows=deepcopy(plan["etapes"])
    cards={x["quete"]:x for x in rows}
    mark_only={"etapes":[dict(quete=q,actions_locales=[]) for q in cards]}
    LEGACY["render"](mark_only,proposals)
    count=0
    for card in mark_only["etapes"]:
        if not card["actions_locales"]:
            continue
        row=cards[card["quete"]]
        for line in card["actions_locales"]:
            idx=row["actions_locales"].index(line)
            row["actions_locales"].pop(idx)
            for m in row.get("succes_donjons",()):
                assert m["avant"]!=idx
                if m["avant"]>idx:
                    m["avant"]-=1
            count+=1
    return {**plan,"etapes":rows},count


def replay_proposals(plan, stored, *, current=False):
    """Use the generation alternatives; only frozen historical guides need cleanup."""
    if current:
        if not isinstance(stored,dict) or not isinstance(stored.get("alternatives"),list):
            raise ValueError("Alternatives de combat archivées absentes")
        return deepcopy(plan),0,stored["alternatives"]
    selected=stored["plans"] if isinstance(stored,dict) else stored
    rebuilt,count=incoming_copy(plan,selected)
    alternatives=stored.get("alternatives",selected) if isinstance(stored,dict) else selected
    return rebuilt,count,alternatives


def bare(line):
    flag=" (pour cette quête uniquement)."
    if line.endswith(flag):
        return line.removesuffix(flag).rstrip(".")
    return line.rstrip(".")


def reader_checks(plan,rows):
    """Check original subsequence and exact success marker anchors."""
    assert [r["quete"] for r in rows]==[x["quete"] for x in plan["etapes"]]
    facts=[]
    changes=[]
    for base,new in zip(plan["etapes"],rows,strict=True):
        assert base.keys()==new.keys()
        assert all(base[k]==new[k] for k in base if k not in ("actions_locales","succes_donjons"))
        lines=new["actions_locales"]
        assert 0<len(lines)<=850 and all(0<len(s)<=1100 for s in lines)
        assert len(new["nom"])<=160
        hard=new.get("prealables_affichables",[])
        assert len(hard)<=256 and all(len(s)<=1100 for s in hard)
        old=base["actions_locales"]
        old_i=0
        anchor={}
        added=[]
        for i,s in enumerate(lines):
            if old_i<len(old) and bare(old[old_i])==bare(s):
                if old[old_i]!=s:
                    assert s.endswith(" (pour cette quête uniquement).")
                    changes.append((new["quete"],old_i))
                anchor[old_i]=i
                old_i+=1
            else:
                added.append(s)
        assert old_i==len(old),(new["quete"],old[old_i:])
        assert len(added)==len(set(added)),(new["quete"],added)
        assert not (set(added)&set(old)),(new["quete"],added)
        for was,now in zip(base.get("succes_donjons",()),new.get("succes_donjons",()),strict=True):
            assert (was|{"avant":anchor[was["avant"]]})==now,(new["quete"],was,now)
            assert bare(old[was["avant"]])==bare(lines[now["avant"]])
        facts.extend((new["quete"],t) for t in added)
    data=READER["reader_view"]({**plan,"etapes":rows})
    assert len(data)<=READER["LIMIT"]
    return facts,changes,len(data)


def audit(snapshot, *, include_start_pickups=False, include_phase_pickups=False, include_post_return=False, include_dungeon_modes=False, include_inventory_alternatives=False, include_threshold_preparations=False,include_mixed_stops=False,include_farm_zones=False,include_craft_stops=False,include_intermediate_stops=False,include_dual_npc_stops=False,include_loot_exit_stops=False,include_dungeon_room_markers=False,include_zone_stocks=False,include_serial_hunts=False,include_reward_stocks=False,include_craft_reward_stocks=False,include_missing_handovers=False,include_role_replies=False,include_missing_dialogues=False,include_repeated_dialogue_stops=False,include_address_checks=False,observe_projection=None):
    receipt=json.loads((snapshot/"rapport.json").read_bytes())
    with gzip.open(snapshot/"catalogue-jeu.json.gz","rt", encoding="utf-8") as source:
        r=json.load(source)
    raw={name:{int(i):v for i,v in t.items()} for name,t in r["tables"].items()}
    report=r["journal_compilé_depuis_le_client"]
    c={key:{int(i):v for i,v in report[key].items()} for key in ("quêtes","objectifs_expliqués")}
    permanent={int(q) for q in receipt["couverture_catalogue_permanent"]["entrées_par_état"]}
    def excluded(q): return q not in permanent
    with tarfile.open(ROOT/"rejeu-atlas-hors-ligne/atlas-code-base.tar.gz","r:gz") as a:
        lock=json.load(a.extractfile("atlas/scripts/windows/quest_assets_lock.json"))
        quests=json.load(a.extractfile("atlas/data/encyclopedia/quests/quests_enriched.json"))["quests"]
    old=run_path(str(ROOT/"verifier-pnj-sans-generation.py"))["read_old"](
        ROOT/".assets-3.7.10.10",lock,tables=("quests","quest_steps","quest_objectives","monsters","items"))
    array=run_path(str(ROOT/"extraire-recompenses-parcours.py"))["array"]
    parse=run_path(str(ROOT/"compiler-prerequis-global.py"))["normalized_choices"]
    loot=run_path(str(ROOT/"compiler-collectes-combats.py"))
    npc=run_path(str(ROOT/"compiler-passages-pnj.py"))
    ex=run_path(str(ROOT/"compiler-actions-avant-sortie.py"))
    ti=run_path(str(ROOT/"compiler-conditions-combat-atlas.py"))
    sr=run_path(str(ROOT/"compiler-recherches-sur-place.py"))
    idx=dict(loot_index=loot["compile"](raw,c,old,array,parse,excluded=excluded),
             exit_index=ex["compile"](raw,c,quests,excluded=excluded),
             time_index=ti["compile"](raw,c,quests,old,array,excluded=excluded),
             npc_index=npc["witness"](raw,c,old,array,parse,excluded=excluded),
             search_index=sr["compile"](raw,c,quests,old,array,excluded=excluded))
    if stored_links:=r.get("déplacements_client",{}).get("sorties"):
        links={int(mid):edges for mid,edges in stored_links.items()}
        route=run_path(str(ROOT/"indexer-sorties-cartes.py"))["route"]
        idx["cardinal_route"]=lru_cache(maxsize=256)(lambda a,b:route(links,a,b))
    if include_farm_zones or include_start_pickups or include_phase_pickups or include_post_return or include_dungeon_modes or include_inventory_alternatives or include_threshold_preparations:
        geography=run_path(str(ROOT/"compiler-connaissance-parcours.py"))
        idx["geographic"]=geography["compile_all"](raw,c,array)
    if include_post_return:
        idx["post_return"]=True
    if include_phase_pickups:
        w=r["fenêtres_de_lancement_temporelles"]
        idx["launch_windows"]=w | {"fenêtres":{int(q):v for q,v in w["fenêtres"].items()}}
        if include_role_replies:
            lang="languages/fr.json"
            blob=(ROOT/".assets-3.7.10.10"/lang).read_bytes()
            stamp=lock["assets"][lang]
            assert len(blob)==stamp["size"] and sha256(blob).hexdigest()==stamp["sha256"]
            engine=run_path(str(ROOT/"compiler-prises-au-seuil.py"))
            idx["role_replies"]=engine["index_replies"](raw,json.loads(blob)["entries"])
    if include_dungeon_modes:
        mm=run_path(str(ROOT/"compiler-modes-donjon.py"))
        idx["dungeon_modes"]=mm["compile_modes"](raw)
    if include_inventory_alternatives or include_threshold_preparations:
        inventory=run_path(str(ROOT/"compiler-alternatives-inventaire.py"))
        authored=json.loads((ROOT/"source-aventure-cartes.json").read_bytes())
        idx["inventory_alternatives"]=inventory["compile_choices"](raw,c,idx["geographic"],authored)
    if include_threshold_preparations:
        prep=run_path(str(ROOT/"compiler-preparatifs-seuil.py"))
        idx["threshold_preparations"]=prep["compile_preparations"](raw,c,authored,idx["inventory_alternatives"])
    if include_mixed_stops:
        idx["mixed_stops"]=True
    if include_farm_zones:
        idx["farm_zones"]=True
    if include_craft_stops:
        idx["craft_recipes"]={int(i):a for i,a in r["fabrications_du_client"]["recettes"].items()}
    if include_intermediate_stops:
        idx["intermediate_stops"]=True
    if include_dual_npc_stops:
        idx["dual_npc_stops"]=True
    if include_loot_exit_stops:
        idx["loot_exit_stops"]=True
    if include_dungeon_room_markers:
        idx["dungeon_room_markers"]=True
    if include_zone_stocks:
        idx["zone_stocks"]=True
    if include_serial_hunts:
        idx["serial_hunts"]=True
    if include_reward_stocks:
        idx["reward_stocks"]=True
    if include_craft_reward_stocks:
        idx["craft_reward_stocks"]=True
    if include_missing_handovers:
        idx["missing_handovers"]=True
    if include_missing_dialogues:
        idx["missing_dialogues"]=True
    if include_repeated_dialogue_stops:
        idx["repeated_dialogue_stops"]=True
    if include_address_checks:
        idx["address_checks"]=True
    result={}
    for mode in ("succes","dofus"):
        snapshot_plan=json.loads((snapshot/"editorial"/f"{mode}.json").read_bytes())
        stored=r["passages_de_combat_documentés"][mode]
        plan,old_marks,proposals=replay_proposals(
            snapshot_plan,stored,current="lecture_actions_natives" in receipt)
        preserved=deepcopy(plan)
        out,proof=PIPE(plan,raw,c,parse,**idx,proposals=proposals)
        assert plan==preserved
        added,changes,size=reader_checks(plan,out)
        replay,replay_proof=PIPE({**plan,"etapes":out},raw,c,parse,**idx,proposals=proposals)
        changed_twice={a["quete"]:list((Counter(b["actions_locales"])-Counter(a["actions_locales"])).elements())
                       for a,b in zip(out,replay,strict=True) if a!=b}
        assert not changed_twice,changed_twice
        if include_missing_dialogues:
            field="dialogues_sans_carte_recoupés"
            assert proof[field]==replay_proof[field]
        if include_repeated_dialogue_stops:
            field="dialogues_en_série_recoupés"
            assert proof[field]==replay_proof[field]
        if include_address_checks:
            field="adresses_de_pnj_distinctes"
            assert proof[field]==replay_proof[field]
        if observe_projection is not None:
            observe_projection(mode,{**plan,"etapes":out})
        result[mode]=dict(fiches=len(out),notes=len(added),fiches_annotées=len({q for q,_ in added}),
                          marqueurs_de_succès=sum(len(r.get("succes_donjons",())) for r in out),
                          taille_lecteur_octets=size,ancres_de_sortie_précisées=changes,
                          anciens_rappels_de_combat_retirés_de_la_copie=old_marks,
                          cartes_différentes_au_second_passage=changed_twice,
                          annotations=added, preuves=proof)
    assert all(sha256((snapshot/p).read_bytes()).hexdigest()==h for p,h in receipt["sorties_sha256"].items())
    return dict(profils=result,empreintes_des_sorties_intactes=True,guides_régénérés=0)


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    cli.add_argument("catalogue",type=Path)
    cli.add_argument("reçu",type=Path)
    p=cli.parse_args()
    facts=audit(p.catalogue)
    p.reçu.write_text(json.dumps(facts,ensure_ascii=False,indent=2)+"\n", encoding="utf-8")
    for mode,r in facts["profils"].items():
        print(mode,{k:v for k,v in r.items() if k not in ("annotations","preuves")})
        print({k:len(v.get("passages",v.get("rappels_posés",v.get("rappels",v.get("rappels_locaux",[])))))
               for k,v in r["preuves"].items() if k!="collectes_et_combats_au_passage"})

"""Pure late annotation pass shared by the generator and the frozen replay."""
from pathlib import Path
from runpy import run_path

ROOT=Path(__file__).parent


def pipeline():
    loot=run_path(str(ROOT/"compiler-collectes-combats.py"))
    briefing=run_path(str(ROOT/"compiler-briefings-combat.py"))
    exit_action=briefing["EXIT"]
    timing=briefing["TIMING"]
    returns=run_path(str(ROOT/"compiler-rendus-pnj.py"))
    search=run_path(str(ROOT/"compiler-recherches-sur-place.py"))
    mixed=run_path(str(ROOT/"compiler-arrets-mixtes.py"))
    intermediate=run_path(str(ROOT/"compiler-remises-intermediaires.py"))
    dual=run_path(str(ROOT/"compiler-visites-deux-pnj.py"))
    rooms=run_path(str(ROOT/"compiler-reperes-donjons.py"))
    stocks=run_path(str(ROOT/"compiler-stocks-sur-trajet.py"))
    hunts=run_path(str(ROOT/"compiler-chasses-en-serie.py"))
    rewards=run_path(str(ROOT/"compiler-recompenses-pour-trajet.py"))
    missing_maps=run_path(str(ROOT/"recouper-remises-sans-carte.py"))
    dialogue_stops=run_path(str(ROOT/"recouper-dialogues-sans-carte.py"))
    repeated_dialogues=run_path(str(ROOT/"recouper-dialogues-en-serie.py"))
    addresses=run_path(str(ROOT/"recouper-adresses-pnj.py"))
    craft=run_path(str(ROOT/"compiler-ateliers-partages.py"))
    farm=run_path(str(ROOT/"compiler-zones-farm.py"))
    npc=returns["PNJ"]
    pickups=run_path(str(ROOT/"compiler-prises-au-depart.py"))
    phase_pickups=run_path(str(ROOT/"compiler-prises-en-phase.py"))
    checkpoint=run_path(str(ROOT/"compiler-prises-au-seuil.py"))
    after_return=run_path(str(ROOT/"compiler-relais-apres-rendu.py"))
    modes=run_path(str(ROOT/"compiler-modes-donjon.py"))
    inventory=run_path(str(ROOT/"compiler-alternatives-inventaire.py"))
    thresholds=run_path(str(ROOT/"compiler-preparatifs-seuil.py"))

    def project(plan,native,compiled,parse,*,loot_index,exit_index,time_index,npc_index,search_index,proposals,geographic=None,launch_windows=None,post_return=False,dungeon_modes=None,inventory_alternatives=None,threshold_preparations=None,mixed_stops=False,farm_zones=False,craft_recipes=None,intermediate_stops=False,dual_npc_stops=False,loot_exit_stops=False,dungeon_room_markers=False,zone_stocks=False,serial_hunts=False,reward_stocks=False,craft_reward_stocks=False,missing_handovers=False,role_replies=None,missing_dialogues=False,repeated_dialogue_stops=False,address_checks=False,cardinal_route=None):
        # A fresh mapping at each step preserves input metadata and keeps all
        # projections independent of publishing or player progression.
        rows,l=loot["analyze"](plan,native,loot_index,parse,render=True)
        rows,b,done_time,done_exit=briefing["project"](
            {**plan,"etapes":rows},native,compiled,time_index,exit_index,proposals,cardinal_route=cardinal_route)
        loot_exits=dict(native=native,compiled=compiled,independent=briefing["independent"]) if loot_exit_stops else {}
        rows,x=exit_action["project"]({**plan,"etapes":rows},exit_index,omit_local=done_exit,**loot_exits)
        rows,t=timing["project"]({**plan,"etapes":rows},native,time_index,omit=done_time)
        _,stops=npc["analyze"]({**plan,"etapes":rows},native,npc_index)
        rows,r=returns["project"]({**plan,"etapes":rows},native,compiled,npc_index,stops["rendus_potentiels"])
        rows,s=search["project"]({**plan,"etapes":rows},native,search_index)
        reports={"collectes_et_combats_au_passage":l,"briefings_de_combat":b,"actions_avant_sortie":x,
                 "conditions_avant_et_pendant_combat":t,"rendus_conditionnels_au_même_pnj":r,
                 "recherches_sur_place":s}
        if mixed_stops:
            rows,m=mixed["project"]({**plan,"etapes":rows},native,compiled,npc_index)
            reports["arrêts_mixtes"]=m
        if geographic is not None:
            if farm_zones:
                rows,f=farm["project"]({**plan,"etapes":rows},native,compiled,geographic)
                reports["zones_de_chasse"]=f
            if post_return:
                rows,ps=after_return["project"]({**plan,"etapes":rows},native,compiled,geographic,npc_index,parse)
                reports["relais_après_rendu"]=ps
            rows,ps=pickups["project"]({**plan,"etapes":rows},native,geographic,parse)
            reports["prises_groupées_au_départ"]=ps
            if launch_windows is not None:
                phase_index=phase_pickups["compile_groups"](native,geographic,launch_windows,parse)
                rows,ps=phase_pickups["project"]({**plan,"etapes":rows},native,geographic,parse,phase_index)
                reports["prises_groupées_en_phase"]=ps | {"catalogue":phase_index}
                rows,ps=checkpoint["project"]({**plan,"etapes":rows},native,compiled,geographic,launch_windows,parse,role_replies=role_replies)
                reports["prises_avant_de_quitter_un_dialogue"]=ps
            if dungeon_modes is not None:
                rows,ps=modes["project"]({**plan,"etapes":rows},native,compiled,geographic,dungeon_modes,parse)
                reports["passages_modes_donjon"]=ps
        if inventory_alternatives is not None:
            rows,ps=inventory["project"]({**plan,"etapes":rows},inventory_alternatives)
            reports["alternatives_inventaire"]=ps
        if threshold_preparations is not None:
            rows,ps=thresholds["project"]({**plan,"etapes":rows},threshold_preparations)
            reports["préparatifs_du_seuil"]=ps
        if craft_recipes is not None:
            rows,ps=craft["project"]({**plan,"etapes":rows},native,compiled,craft_recipes,parse)
            reports["ateliers_partagés"]=ps
        if intermediate_stops:
            rows,ps=intermediate["project"]({**plan,"etapes":rows},native,compiled,parse)
            reports["remises_intermédiaires"]=ps
        if dual_npc_stops:
            rows,ps=dual["project"]({**plan,"etapes":rows},native,compiled,parse,
                same_npc=reports.get("remises_intermédiaires",{}).get("visites_regroupables",()))
            reports["visites_deux_pnj"]=ps
        if dungeon_room_markers:
            rows,ps=rooms["project"]({**plan,"etapes":rows},native,compiled)
            reports["repères_de_donjon"]=ps
        if zone_stocks and craft_recipes is not None:
            rows,ps=stocks["project"]({**plan,"etapes":rows},native,compiled,parse,craft_recipes)
            reports["stocks_sur_trajet"]=ps
        if serial_hunts:
            rows,ps=hunts["project"]({**plan,"etapes":rows},native,compiled,parse)
            reports["chasses_en_série"]=ps
        if reward_stocks and craft_recipes is not None:
            rows,ps=rewards["project"]({**plan,"etapes":rows},native,compiled,parse,craft_recipes,
                                           include_crafts=craft_reward_stocks)
            reports["récompenses_à_garder"]=ps
        if missing_handovers:
            rows,ps=missing_maps["project"]({**plan,"etapes":rows},native,compiled)
            reports["remises_sans_carte_recoupées"]=ps
        if missing_dialogues:
            reports["dialogues_sans_carte_recoupés"]=dialogue_stops["compile_stops"](plan,native,compiled)
        if repeated_dialogue_stops:
            reports["dialogues_en_série_recoupés"]=repeated_dialogues["resolve"](plan,native,compiled)
        if address_checks:
            report = addresses["audit_addresses"](plan,native,compiled)
            report.update(addresses["pairings"](
                plan,native,parse,
                reports.get("dialogues_sans_carte_recoupés",{}).get("arrêts",()),
                reports.get("dialogues_en_série_recoupés",{}).get("arrêts",()),
                reports.get("remises_sans_carte_recoupées",{}).get("repères",())))
            reports["adresses_de_pnj_distinctes"]=report
        return rows,reports
    return project

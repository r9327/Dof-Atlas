"""Surface additive XP/kamas on Rush without adding any required route card."""
import argparse
import json
from pathlib import Path
import re
from runpy import run_path
from collections import defaultdict

from app.quest_catalog import load_character_xp_table, select_reward_rows,quest_xp_amount,quest_kamas_amount

here=Path(__file__).resolve().parent
extend=run_path(str(here/'etendre-succes.py'))
pre,audit=extend['preview'],extend['audit']
array=pre['array_rows']
# Only use places already in Rush. Optional farm alternatives never force
# a dungeon. In particular don't queue Emma's missing earlier trips.
PASSAGES={
 1981:(2005,'Donjon des Champs',
       'Si tu choisis déjà de faire la Grange pour les poires, prends « Le tour du monde » auprès de Metag Robill [7, -24] pendant tes trajets d’Astrub. Rends chez Metag [6, -18] quand tu repasses à la taverne. Si tu fais les poires dehors, n’ajoute pas le donjon.'),
 1982:(2006,'Vous pouvez les vaincre dans le donjon',
       'Si « Le tour du monde » est déjà rendu et que tu fais la Cour du Bouftou Royal, prends « Revenons à nos bouftons » auprès de Metag [6, -18]. Termine tes compteurs de bouftous au passage ; ne relance pas une tournée exprès.'),
 1607:(2003,'salle de sortie du donjon Cache de Kankreblath',
       'Si « Donjon en mousse » est déjà terminé, prends « Donjon rikiki » chez Emma [1, -15] avant la Cache. Lance « Aventure miniature » dans la salle de sortie avant de sortir. Si la quête d’Emma n’est pas débloquée, continue le Dofus sans remonter le circuit.'),
 2442:(2504,'Donjon : Akadémie des Gobs',
       'Si « Donjon en lambeaux » est déjà terminé, prends « Donjon éducatif » chez Emma [1, -15] avant l’Akadémie. Après le combat, parle au Directeur Grunob pour la quête Dofus avant de sortir. Rends à Emma uniquement si tu repasses à Astrub.'),
 2443:(899,'Donjon : Grotte Hesque',
       'Si « Donjon douillet » est déjà terminé, prends « Donjon magistral » chez Emma [1, -15] avant la Grotte Hesque. Récupère l’ambre pour la quête Dofus avant de sortir. Ne refais pas les quêtes précédentes d’Emma pour ce bonus.'),
 834:(905,'Donjon : Château du Wa Wabbit',
      'Si « Un Kanniboul versé » est déjà terminé, prends « Le Wa Pythie » auprès d’Alain Deix [2, -1] avant le Château. Enchaîne si tu passes déjà par Amakna, sinon priorité au Wabbit.'),
}
TOKEN='Bonus Rush, sans détour : '
MILESTONE='Récompense Rush : '


def rewards_for_quest(row,steps,step_rewards,xp_table):
    level=row.get('levelMin')
    if not isinstance(level,int) or level<1:
        return None
    xp=kamas=0
    for s in array(row.get('stepIds')):
        step=steps.get(s)
        if not step or step['questId']!=row['id']: return None
        rows=[step_rewards[i] for i in array(step.get('rewardsIds')) if i in step_rewards]
        chosen=select_reward_rows(rows,level)
        # Multiple candidates can encode alternate rewards; don't sum
        # them or publish a total if the exact row is not certain.
        if len(chosen)!=1 or chosen[0].get('kamasScaleWithPlayerLevel'):
            return None
        xp+=quest_xp_amount(chosen[0],xp_table,level)
        kamas+=quest_kamas_amount(chosen[0],level)
    return (xp,kamas) if xp or kamas else None


def rewarded_targets(ids, rows, targets, achievements, rewards):
    rank={r['quete']:i for i,r in enumerate(rows)}
    direct_class={r['quete'] for r in rows if any(re.fullmatch(r'PG=\d+',c) for c in r.get('conditions_a_verifier',[]))}
    result=defaultdict(list)
    for aid, required in targets.items():
        if not required<=ids or required & direct_class:
            continue
        selected=[rewards[k] for k in array(achievements[aid].get('rewardIds')) if k in rewards]
        # Include only a genuine positive XP and/or currency reward.
        x=any(v.get('experienceRatio',0)>0 for v in selected)
        k=any(v.get('kamasRatio',0)>0 for v in selected)
        if x or k:
            result[max(required,key=rank.__getitem__)].append((aid,x,k))
    return dict(result)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for n in ('atlas','base','sortie'):
        parser.add_argument('--'+n,type=Path,required=True)
    arg=parser.parse_args(); plan=pre['load'](arg.base); rows=plan['etapes']
    if plan['profil']!='dofus' or any(a.startswith((TOKEN,MILESTONE)) for r in rows for a in r['actions_locales']):
        raise ValueError('Attendu : un Rush non annoté')
    ids={r['quete'] for r in rows}
    native=lambda n:audit.canonical(arg.atlas,n+'.json')
    a,o,c,rewards,quests,steps,step_rewards=(native(n) for n in ('achievements','achievement_objectives',
            'achievement_categories','achievement_rewards','quests','quest_steps','quest_step_rewards'))
    xp_table=load_character_xp_table(arg.atlas/'data/cache/dofus_maps/raw/doduda_cli')
    french=audit.canonical_payload(arg.atlas,'languages/fr.json')['entries']
    name=lambda row:pre['localized_name'](row,french,'')
    exact=extend['exact_targets'](a,o,c,name)
    slots=rewarded_targets(ids,rows,exact,a,rewards)
    by_id={r['quete']:r for r in rows}
    proofs=[]
    for q,(bonus,evidence,note) in PASSAGES.items():
        if q not in by_id or quests[bonus]['isEvent']:
            raise ValueError(f'Passage ou quête bonus indisponible : {q} {bonus}')
        lines=by_id[q]['actions_locales']
        at=next(i for i,line in enumerate(lines) if evidence in line)
        # 'Actions locales' already explains how to open the base quest;
        # insert the reward cue before crossing the dungeon gate.
        amount=rewards_for_quest(quests[bonus],steps,step_rewards,xp_table)
        if amount:
            label=lambda n:f'{n:,}'.replace(',',' ')
            amounts=' + '.join(f'{label(v)} {unit}' for v,unit in zip(amount,('XP','kamas')) if v)
            note+=f' Récompense indicative Atlas au niveau de la quête : {amounts}.'
        lines.insert(at,TOKEN+note)
        proofs.append(dict(ancre=q,bonus=bonus,recompense_atlas_indicative=amount))
    for q,items in slots.items():
        for aid,x,k in items:
            payout='XP + kamas' if x and k else 'XP' if x else 'kamas'
            label=name(a[aid])
            assert label
            by_id[q]['actions_locales'].append(f'{MILESTONE}{label} ({payout}) ; rien à ajouter au trajet.')
    starter=rows[0]['actions_locales']
    starter.insert(0,'Rush : priorité aux niveaux et aux Dofus. Les bonus indiqués sont facultatifs : ne fais pas un donjon, une série ou un retour dédié juste pour eux.')
    changes=dict(bonus_rush_donjons=len(proofs), succes_rush_avec_xp_ou_kamas=sum(map(len,slots.values())),
                 reperes_avec_xp_et_kamas=sum(x and k for items in slots.values() for _,x,k in items),
                 etapes_obligatoires_ajoutees=0)
    plan['couverture'].update(changes)
    plan['bonus_rush']=proofs
    arg.sortie.parent.mkdir(parents=True,exist_ok=True)
    arg.sortie.write_text(json.dumps(plan,ensure_ascii=False,separators=(',',':'))+'\n')
    print(json.dumps({**changes,'bonus':proofs},ensure_ascii=False,indent=2))

if __name__=='__main__':main()

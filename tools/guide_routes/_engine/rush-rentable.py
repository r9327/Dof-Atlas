"""Surface additive XP/kamas on Rush without adding any required route card."""
import argparse
import json
from pathlib import Path
import re
from runpy import run_path
from collections import defaultdict
from math import isfinite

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


def linked_rows(raw_ids, table, owner_field, owner_id):
    """Require the complete native relation, including reverse links."""
    ids = array(raw_ids)
    if not ids or any(type(i) is not int or i <= 0 for i in ids):
        return None
    if len(set(ids)) != len(ids):
        return None
    rows = [table.get(i) for i in ids]
    if any(not isinstance(row, dict) or row.get('id') != i
           or row.get(owner_field) != owner_id for i, row in zip(ids, rows)):
        return None
    return rows


def valid_ratio(value):
    if type(value) not in (int,float) or value<0:
        return False
    try:
        return isfinite(value)
    except OverflowError:
        return False


def applicable_reward(row, level):
    """None means invalid bounds, False means a known nonmatching row."""
    low, high = row.get('levelMin'), row.get('levelMax')
    if any(v is not None and type(v) is not int for v in (low, high)):
        return None
    if low is not None and high is not None and 0 <= high < low:
        return None
    return ((low is None or low < 0 or low <= level)
            and (high is None or high < 0 or level <= high))


def reward_rows_for_quest(row, steps, step_rewards):
    level, qid = row.get('levelMin'), row.get('id')
    if type(level) is not int or not 1 <= level <= 200 or type(qid) is not int or qid <= 0:
        return None
    ordered = linked_rows(row.get('stepIds'), steps, 'questId', qid)
    if ordered is None:
        return None
    selected = []
    for step in ordered:
        rows = linked_rows(step.get('rewardsIds'), step_rewards, 'stepId', step['id'])
        if rows is None:
            return None
        applicable = [applicable_reward(r, level) for r in rows]
        if None in applicable or applicable.count(True) != 1:
            return None
        chosen = select_reward_rows(rows, level)
        if len(chosen) != 1 or chosen[0] != rows[applicable.index(True)]:
            return None
        selected.append(chosen[0])
    return level, selected


def indicative_quest_xp(qid, native, baseline, xp_table):
    """Only a complete, matching reward chain; zero XP differs from unknown."""
    row = native['quests'].get(qid, {})
    old = baseline['quests'].get(qid, {})
    if (not row or not old or row.get('id') != qid or old.get('id') != qid
            or any(r.get('isEvent') or r.get('repeatType') for r in (row, old))
            or array(row.get('stepIds')) != array(old.get('stepIds'))):
        return None
    current = reward_rows_for_quest(row, native['queststeps'], native['queststeprewards'])
    previous = reward_rows_for_quest(old, baseline['quest_steps'], baseline['quest_step_rewards'])
    if current is None or previous is None or current[0] != previous[0]:
        return None
    level, rewards = current
    fields = ('id', 'stepId', 'levelMin', 'levelMax', 'experienceRatio', 'experienceScaleWithPlayerLevel')
    if ([tuple(r.get(k) for k in fields) for r in rewards]
            != [tuple(r.get(k) for k in fields) for r in previous[1]]):
        return None
    total = 0
    for reward in rewards:
        ratio = reward.get('experienceRatio')
        if not valid_ratio(ratio) or reward.get('experienceScaleWithPlayerLevel') not in (None, False, 0):
            return None
        base = xp_table.get(level)
        if level == 1 and not base:
            base = xp_table.get(2)
        if ratio and (type(base) is not int or base <= 0):
            return None
        try:
            total += quest_xp_amount(reward, xp_table, level)
        except (OverflowError, ValueError):
            return None
    return total


def audit_level_budget(plan, native, baseline, xp_table, parse):
    """A quest-only indicative budget, not a simulator of player progress.

    All preceding cards are assumed completed for this arithmetic, including
    ones flagged with a deficit. Unknown XP is reported separately, never zero.
    No access, success, kill, multiplier or actual player level is inferred.
    """
    from bisect import bisect_right

    start = plan['niveau_depart']
    if type(start) is not int or not 1 <= start <= 200:
        raise ValueError('Niveau initial invalide')
    thresholds = [xp_table.get(n) for n in range(1, 201)]
    if (any(type(x) is not int or x < 0 for x in thresholds) or thresholds[0] != 0
            or any(a >= b for a, b in zip(thresholds, thresholds[1:]))):
        return dict(état='courbe_xp_non_recoupée', fiches=[], accès_en_jeu_non_déduit=True)
    rows = plan['etapes']
    if len({r['quete'] for r in rows}) != len(rows):
        raise ValueError('Quête dupliquée dans le budget XP')
    total, unknown, seen = thresholds[start-1], 0, set()
    records, gaps = [], []
    for index, card in enumerate(rows, 1):
        q = card['quete']
        raw = native['quests'].get(q, {})
        old = baseline['quests'].get(q, {})
        gate = parse(raw.get('startCriterion')) if raw and old and raw.get('startCriterion') == old.get('startCriterion') else None
        floor = card.get('niveau_requis')
        if floor is not None and (type(floor) is not int or not 1 <= floor <= 200):
            gate = None
        parents = set(card.get('prerequis', ())) | set(card.get('ordre_avant', ()))
        if gate is not None:
            parents |= gate[0]
            level = max(floor or 1, gate[1])
            for extra in card.get('conditions_a_verifier', ()):
                rule = parse(extra)
                if rule is None:
                    gate = None
                    break
                parents |= rule[0]
                level = max(level, rule[1])
        if gate is None or not parents <= seen or not 1 <= level <= 200:
            level = None
        projection = bisect_right(thresholds, total)
        deficit = max(0, thresholds[level-1] - total) if level is not None else None
        amount = indicative_quest_xp(q, native, baseline, xp_table)
        record = dict(fiche=index, quête=q, niveau_du_budget=projection,
                      niveau_minimum_recoupé=level, xp_indicative_avant=total,
                      xp_indicative_de_la_quête=amount,
                      xp_non_chiffrées_avant=unknown, complément_xp_indicatif=deficit,
                      état=('condition_non_recoupée' if level is None else
                            'complément_xp_à_prévoir' if deficit else 'palier_couvert_par_le_budget'))
        if deficit:
            gaps.append(dict(fiche=index, quête=q, niveau=level, complément_xp_indicatif=deficit,
                             xp_non_chiffrées_avant=unknown))
        records.append(record)
        if amount is None:
            unknown += 1
        else:
            total += amount
        seen.add(q)
    return dict(état='budget_indicatif_conditionnel', niveau_initial=start,
                xp_initiale=thresholds[start-1], xp_finale_indicative=total,
                niveau_du_budget_final=bisect_right(thresholds, total),
                récompenses_non_chiffrées=unknown, fiches=records, paliers_à_préparer=gaps,
                accès_en_jeu_non_déduit=True, xp_combats_et_succès_non_comptées=True,
                fiches_antérieures_supposées_terminées=True)


def rewards_for_quest(row,steps,step_rewards,xp_table):
    selection=reward_rows_for_quest(row,steps,step_rewards)
    if selection is None:
        return None
    level,selected=selection
    xp = kamas = 0
    for reward in selected:
        x, k = reward.get('experienceRatio'), reward.get('kamasRatio')
        if not valid_ratio(x) or not valid_ratio(k):
            return None
        if k and reward.get('kamasScaleWithPlayerLevel') not in (False, 0):
            return None
        if x:
            base = xp_table.get(level)
            if level == 1 and not base:
                base = xp_table.get(2)
            if type(base) is not int or base <= 0:
                return None
        try:
            xp += quest_xp_amount(reward, xp_table, level)
            kamas += quest_kamas_amount(reward, level)
        except (OverflowError, ValueError):
            return None
    return (xp, kamas) if xp or kamas else None


CLASS_PREDICATE = re.compile(r'(?<![A-Za-z0-9_])PG\s*[=!<>]')


def rewarded_targets(ids, rows, targets, achievements, rewards):
    rank = {r['quete']: i for i, r in enumerate(rows)}
    direct_class = {r['quete'] for r in rows if any(
        not isinstance(c, str) or CLASS_PREDICATE.search(c)
        for c in r.get('conditions_a_verifier', []))}
    result = defaultdict(list)
    for aid, required in targets.items():
        if not required or not required <= ids or not required <= rank.keys() or required & direct_class:
            continue
        achievement = achievements.get(aid)
        if not isinstance(achievement, dict) or achievement.get('id') != aid:
            continue
        selected = linked_rows(achievement.get('rewardIds'), rewards, 'achievementId', aid)
        if selected is None or any(not valid_ratio(v.get(field)) for v in selected
                                   for field in ('experienceRatio', 'kamasRatio')):
            continue
        # Alternatives may be exclusive: only announce a common reward type.
        x = all(v['experienceRatio'] > 0 for v in selected)
        k = all(v['kamasRatio'] > 0 for v in selected)
        if x or k:
            result[max(required, key=rank.__getitem__)].append((aid, x, k))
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

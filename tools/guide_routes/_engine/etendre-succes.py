"""Extend the local success route from pinned Atlas sources, never the legacy route."""
import argparse
from collections import Counter
import json
from pathlib import Path
import re
from runpy import run_path
from functools import lru_cache

from app.core.doduda_rows import array_rows

home = Path(__file__).resolve().parent
preview = run_path(str(home / 'preparer-apercu.py'))
opt = run_path(str(home / 'optimiser.py'))
audit = preview['_audit']
conditions = preview['_conditions']
load = preview['load']
season = re.compile(r'nowel|vulkania|pw[âa]k|halouine|événement|saison|dokille', re.I)
qfinish = re.compile(r'Qf=(\d+)')
asuccess = re.compile(r'OA=(\d+)')
finish_or_progress = re.compile(r'Qf=(\d+)\|\(Qa=\1&Qo>\d+\)|\(Qa=(\d+)&Qo>\d+\)\|Qf=\2')


def completed_branches(rule):
    """Only choose the explicit after-completion branch of an OR."""
    edges, unresolved = set(), []
    for value in rule['conditions']:
        if m := finish_or_progress.fullmatch(value):
            edges.add(int(m[1] or m[2]))
        else:
            unresolved.append(value)
    return edges, unresolved


def exact_targets(achievements, objectives, categories, display):
    @lru_cache(maxsize=None)
    def permanent(cid, stack=frozenset()):
        if not cid:
            return True
        if cid in stack or cid not in categories or season.search(display(categories[cid])):
            return False
        return permanent(categories[cid].get('parentId'), stack | {cid})

    @lru_cache(maxsize=None)
    def resolve(aid, stack=frozenset()):
        a = achievements.get(aid)
        if (aid in stack or not a or not a.get('points', 0) or not permanent(a.get('categoryId'))
                or season.search(display(a))):
            return frozenset()
        required = set()
        for oid in array_rows(a.get('objectiveIds')):
            criterion = str(objectives.get(oid, {}).get('criterion') or '').strip().strip('()')
            if match := qfinish.fullmatch(criterion):
                required.add(int(match[1]))
            elif match := asuccess.fullmatch(criterion):
                nested = resolve(int(match[1]), stack | {aid})
                if not nested:
                    return frozenset()
                required.update(nested)
            else:
                return frozenset()
        return frozenset(required)

    result = {}
    for aid in sorted(achievements):
        if required := resolve(aid):
            result[aid] = required
    return result


def bonta_requirements(guide, rules):
    ranks = [s for c in guide['sections'][:5] for s in c['steps']]
    if len(ranks) != 100:
        raise ValueError('Attendu : les 100 rangs du guide individuel de Bonta')
    quest_ids = []
    edges = {}
    for index, step in enumerate(ranks):
        q = step['entity_id']
        rule = rules[str(q)]
        last = quest_ids[-1:]
        values = {f'Pa={index}', 'Ps=1'}
        if last:
            values.add(f'QF>{last[0]},0')
        expected = {p['entity_id'] for p in step['prerequisites'] if p['type'] == 'quest'}
        if (rule['evenement'] or not {f'Pa={index}', 'Ps=1'} <= set(rule['conditions'])
                or not set(rule['conditions']) <= values or expected != set(last)
                or q in quest_ids):
            raise ValueError(f'Rang Bonta inattendu : {index + 1}')
        edges[q] = index + 1, set(last)
        quest_ids.append(q)
    return edges


def expansion(base, quests, rules, targets, bonta, *, journal_titles=None, diagnostics=None, explain_gap=None, native_prerequisites=None):
    existing = {r['quete'] for r in base}
    permanent = {int(q) for q, r in rules.items() if not r['evenement']
                 and not opt['event_quest'](int(q), quests)} | (existing & opt['VULBIS_NON_SAISONNIER'])
    deferred = Counter()
    journal_titles = journal_titles or {}
    native_prerequisites = native_prerequisites or {}

    def proved(q,residual):
        if q not in journal_titles:
            return {}
        return {c:entry for c,entry in native_prerequisites.get(q,{}).items() if c in residual}

    @lru_cache(maxsize=None)
    def closure(q, stack=frozenset()):
        if q in stack:
            return frozenset(), {(q,"cycle de prérequis","")}
        if str(q) not in rules:
            return frozenset(), {(q,"règle absente des données recoupées","")}
        if q not in permanent:
            return frozenset(), {(q,"événement ou quête exclue","")}
        if q in existing:
            # One mandatory class branch cannot stand in for all characters.
            if any(re.fullmatch(r'PG=\d+', c) for c in rules[str(q)]['conditions']):
                return frozenset(), {(q,"variante de classe","")}
            return frozenset(), set()
        rule = rules[str(q)]
        doc = quests.get(str(q), {})
        branch_edges, unresolved = completed_branches(rule)
        # Only the fresh, verified branch may model subscription. Keep the
        # exact condition for rendering and never assume the player meets it.
        trusted=proved(q,unresolved)
        unmodeled = [c for c in unresolved if c not in trusted and not(q in journal_titles and c=="PZ=1")]
        failures = set()
        if q not in bonta:
            failures.update((q,"condition de lancement non résolue",c) for c in unmodeled)
            if q not in journal_titles and not any(
                preview['readable'](o.get('text')) for s in doc.get('solution_steps', [])
                for o in s.get('objectives', [])):
                failures.add((q,explain_gap(q) if explain_gap else "journal incomplet",""))
        extra={p for fact in trusted.values() for p in fact["quests"]}
        pending=set(rule['pre']) | branch_edges | bonta.get(q, (0,set()))[1] | extra
        required={q}
        for parent in sorted(pending):
            sub,blocked=closure(parent,stack|{q})
            failures.update(blocked)
            required.update(sub)
        return frozenset(required), failures

    selected = set()
    for aid, required in [*targets.items(), (None, frozenset(bonta))]:
        parts = [closure(q) for q in sorted(required)]
        blockers = set().union(*(bad for _,bad in parts))
        if blockers:
            if aid is None:
                raise ValueError('Chaîne Bonta non résolue')
            deferred['objectifs_quetes_a_revoir'] += 1
            if diagnostics is not None:
                diagnostics[aid]=[dict(quête=q,raison=c,critère=text or None) for q,c,text in sorted(blockers)]
        else:
            selected.update(set().union(*(found for found,_ in parts)))
            if aid is not None and any(found for found,_ in parts):
                deferred['objectifs_quetes_ajoutes'] += 1
    additions = {}
    for q in sorted(selected):
        positive = rules[str(q)]
        doc = quests.get(str(q), {})
        row = opt['metadata'](doc)
        point = positive.get('depart_canon') or {}
        row['zone'] = row['zone'] or point.get('zone')
        native_level = positive.get('niveau_indicatif')
        row['niveau_indicatif'] = (native_level if q in bonta else row['niveau_indicatif'] or native_level)
        row['niveau_indicatif'] = max(row['niveau_indicatif'] or 1, positive.get('niveau') or 1)
        if not row['nom'] and q in journal_titles:
            row['nom'] = journal_titles[q]
        if not row['nom']:
            raise ValueError(f'Une quête ajoutée sans nom : {q}')
        branch_edges, unresolved = completed_branches(positive)
        trusted=proved(q,unresolved)
        once={p for fact in trusted.values() if fact["kind"]=="une_fin" for p in fact["quests"]}
        achieved={p for fact in trusted.values() if fact["kind"]=="succès" for p in fact["quests"]}
        fixed=set(positive["pre"])|once
        if trusted:
            row["conditions_client_déduites"]=trusted
        row.update(quete=q, niveau_requis=positive.get('niveau') or None, depart_canon=point,
                   conditions_a_verifier=unresolved, guides=[],
                   conditions_source=positive['conditions'],
                   choix_branche_terminer=sorted(branch_edges),
                   prerequis=sorted(fixed), ordre_avant=sorted(
                       (bonta.get(q,(0,set()))[1]|branch_edges|achieved)-fixed),
                   indices_fiches=[], a_verifier=[], renvois_guides_sur_trajet=[])
        additions[q] = row
    if existing & additions.keys():
        raise AssertionError('duplicate')
    return additions, deferred



def insert_journal_chains(base, add, targets, current_only, *, maps=None):
    """Reuse a documented visit when a new native success is a strict chain."""
    maps=maps or {}
    initial={r['quete'] for r in base}
    plan=list(base)
    packed=set()
    proof=[]
    def parents(row):
        return set(row.get('prerequis',()))|set(row.get('ordre_avant',()))
    def pending_rank(qs):
        done=[]
        while len(done)<len(qs):
            ready={q for q in qs if q not in done and (parents(add[q])&qs)<=set(done)}
            if len(ready)!=1:
                return None
            done.extend(ready)
        return done
    scope=[(aid,set(qs)) for aid,qs in targets.items()
           if len(qs)>1 and set(qs)<=current_only and set(qs)<=add.keys()]
    for aid,qs in sorted(scope,key=lambda item:(-len(item[1]),item[0])):
        if packed&qs or not (ordered:=pending_rank(qs)):
            continue
        required=set().union(*(parents(add[q]) for q in qs))-qs
        if not required<=initial:
            continue
        point=add[ordered[0]].get("depart_canon") or {}
        zone,world=point.get("zone"),point.get("monde")
        if not zone or type(world) is not int or world<=0:
            continue
        # A hard level matters. A suggested level guides placement, but
        # never materializes as a prerequisite in the published quest.
        level=max(max(add[q].get("niveau_requis") or 0,add[q].get("niveau_indicatif") or 0) for q in qs)
        rank={row["quete"]:i for i,row in enumerate(plan)}
        highest=max((rank[q] for q in required),default=-1)
        earliest_consumer=min((j for j,row in enumerate(plan) if parents(row)&qs),default=len(plan))
        for j,row in enumerate(plan):
            meet=row.get("depart_canon") or {}
            here,there=(maps.get(x.get("map_id"),{}) for x in (point,meet))
            same_region=(type(here.get("subAreaId")) is int and here["subAreaId"]>0
                and here["subAreaId"]==there.get("subAreaId")
                and (here.get("worldMap")==there.get("worldMap") or there.get("worldMap")==-1))
            same_world=meet.get("zone")==zone and meet.get("monde")==world
            if (row["quete"] not in initial or j<highest or j>=earliest_consumer
                    or not (same_region or same_world)
                    or (row.get("niveau_indicatif") or 0)<level):
                continue
            plan[j+1:j+1]=[add[q] for q in ordered]
            packed.update(qs)
            proof.append(dict(succès=aid,après_quête=row["quete"],zone=zone,chaîne=ordered,
                              raison="sous-zone du jeu commune" if same_region
                              else "passage prévu dans la même zone et le même monde",
                              aucun_temps_de_trajet_déduit=True))
            break
    protected={(a,b) for group in proof for a,b in zip(group["chaîne"],group["chaîne"][1:])}
    return insert_route(plan,{q:r for q,r in add.items() if q not in packed},protected_pairs=protected),proof


def insert_route(base, add, *, protected_pairs=()):
    # Bucket additions around the earliest suitable original level band.
    # Preserve the original sequence and the mandatory early openings.
    seq = list(base)
    protected_keys = {1484, 1485, 1486, 1530, 1531, 1532, 1571, 1572, 1573, 1608,
                      1618, 1533, 2085, 2062, 2078, 2079}
    protected_gaps = {tuple(r['quete'] for r in (a, b))
                      for a, b in zip(base, base[1:])
                      if a['quete'] in protected_keys and b['quete'] in protected_keys} | set(protected_pairs)
    remaining = set(add)
    orig_levels = [0 if r['quete'] in conditions['ROUTE_PRIORITIES'] else (r.get('niveau_indicatif') or 0)
                   for r in base]
    level_watermark = []
    watermark = 0
    for level in orig_levels:
        watermark = max(watermark, level)
        level_watermark.append(watermark)
    order_index = {r['quete']: i for i, r in enumerate(base)}
    original_gate = {}
    for q in add:
        level = add[q]['niveau_indicatif']
        original_gate[q] = next((base[i]['quete'] for i, actual in enumerate(level_watermark)
                                 if actual >= level), base[-1]['quete'])
    dependency = {r['quete']: set(r['prerequis']) | set(r.get('ordre_avant', []))
                  for r in [*base, *add.values()]}
    while remaining:
        indexes = {r['quete']: i for i,r in enumerate(seq)}
        ready = [q for q in remaining if dependency[q] <= indexes.keys()]
        if not ready:
            raise ValueError(f'Prérequis de succès non résolus: {len(remaining)}')
        q = min(ready, key=lambda x: (add[x]['niveau_indicatif'], x))
        row = add[q]
        anchor = indexes[original_gate[q]]
        # Do not place new quests ahead of the starter sequence except
        # if they themselves take place locally before the departure.
        start = max(anchor, max((indexes[p]+1 for p in dependency[q]), default=0))
        earliest_exit = indexes.get(2004, -1) + 1
        if row.get('zone') != 'Incarnam':
            start = max(start, earliest_exit)
        upper = min((indexes[r['quete']] for r in seq if q in dependency[r['quete']]), default=len(seq))
        if upper < start:
            raise ValueError(f'Dépendance inversée : {q}, {start}>{upper}')
        zone = row['zone']
        limit = min(upper, start + 24)
        slots = [i for i in range(start, limit+1) if i in (0,len(seq)) or
                 (seq[i-1]['quete'],seq[i]['quete']) not in protected_gaps]
        if not slots:
            raise ValueError(f'Pas de créneau sûr : {q}')
        def cost(i):
            prev = next((e['zone'] for e in reversed(seq[:i]) if e['zone']), None)
            after = next((e['zone'] for e in seq[i:] if e['zone']), None)
            marginal = ((int(prev != zone) if prev else 0) + (int(zone != after) if after else 0)
                         - (int(prev != after) if prev and after else 0)) if zone else 0
            return marginal, i
        seq.insert(min(slots, key=cost), row)
        remaining.remove(q)
    assert [r['quete'] for r in seq if r['quete'] in order_index] == list(order_index)
    return seq


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--atlas', type=Path, required=True)
    p.add_argument('--base', type=Path, required=True)
    p.add_argument('--sortie', type=Path, required=True)
    args = p.parse_args()
    atlas = args.atlas
    plan = load(args.base)
    base = plan['etapes']
    quests = load(atlas/'data/encyclopedia/quests/quests_enriched.json')['quests']
    rules = load(home/'criteres-quest.json')
    local = atlas/'data/encyclopedia/guides'
    bonta = bonta_requirements(load(local/'alignement_bonta.json'), rules)
    native = lambda n: audit.canonical(atlas,n+'.json')
    achievements, objectives, categories = (native(x) for x in ('achievements','achievement_objectives','achievement_categories'))
    entries = audit.canonical_payload(atlas,'languages/fr.json')['entries']
    display = lambda row: preview['localized_name'](row,entries,'')
    exact = exact_targets(achievements, objectives, categories, display)
    additions, coverage = expansion(base, quests, rules, exact, bonta)
    rows = insert_route(base, additions)
    ids = {r['quete'] for r in rows}
    idx = {r['quete']: i for i, r in enumerate(rows)}
    assert len(set(bonta) & ids) == 100
    assert all(idx[d] < idx[r['quete']] for r in rows for d in
               set(r['prerequis']) | set(r['ordre_avant']) if d in ids)
    assert idx[2079] == idx[2078]+1 and idx[1484]<idx[1618]<idx[1608]<idx[1533]
    assert idx[2085]<idx[2062] and idx[2087]<idx[2081]
    classes = {v['id'] for v in preview['DOFUS_CLASS_DEFINITIONS'].values()}
    for c in classes:
        conditions['chronology'](rows,c)
    plan['etapes'] = rows
    waypoints = preview['scoped_waypoints'](rows, achievements, objectives, categories, entries)
    rank_to_quest = {rank:q for q,(rank,_) in bonta.items()}
    for aid, a in achievements.items():
        criteria = [str(objectives.get(oi,{}).get('criterion') or '').strip('()')
                    for oi in array_rows(a.get('objectiveIds'))]
        # Verify the exact rank + level criteria, not the name of the achievement.
        if a.get('categoryId')!=43 or len(criteria)!=2:
            continue
        pa = next((m for c in criteria if (m:=re.fullmatch(r'Pa>(\d+)',c))),None)
        pl = next((m for c in criteria if (m:=re.fullmatch(r'PL>(\d+)',c))),None)
        if pa and pl and (rank:=int(pa[1])+1) in rank_to_quest:
            waypoints.setdefault(rank_to_quest[rank],[]).append(f'{display(a)} (rang {rank} et niveau {int(pl[1])+1} minimum)')
    ids_missing = {r['quete'] for r in rows if not any(
        preview['readable'](o.get('text')) for stage in quests.get(str(r['quete']),{}).get('solution_steps',[])
        for o in stage.get('objectives',[]))}
    fallbacks = preview['QuestCatalog']._load_source(atlas/'data/cache/dofus_maps/raw/doduda_cli',
                  quest_ids=ids_missing,include_enrichment=False).by_id
    stats = preview['enrich'](plan,quests,fallbacks,waypoints,native('maps_information'),
                              preview['soul_names'](atlas,fallbacks.get(439)))
    names = {r['quete']: r['nom'] for r in rows}
    for r in rows:
        for q in r.get('choix_branche_terminer', []):
            r['prealables_affichables'].insert(0,f'Branche choisie : avoir terminé « {names[q]} ». Le jeu peut aussi permettre de démarrer plus tôt pendant cette quête.')
    for q, (rank, _) in bonta.items():
        rows[idx[q]]['actions_locales'].insert(0,f'Alignement Bonta · rang {rank}/100. Cette branche suppose un personnage bontarien ; ne change pas d’alignement en cours de chaîne.')
        rows[idx[q]]['prealables_affichables'].insert(0,f'Être bontarien et avoir atteint le rang {rank-1}.')
    updated = dict(quetes_source_distinctes=len(ids), quetes_planifiees=len(ids),
        zones_renseignees=sum(bool(r['zone']) for r in rows),
        changements_zone_proxy=opt['route_score'](rows),
        transitions_zone_connues=sum(bool(r['zone']) for r in rows)-1,
        succes_reperes=sum(map(len,waypoints.values())), quetes_ajoutees=len(additions),
        scenarios_structurels=len(classes), rangs_bonta=100, **coverage)
    plan['couverture'].update(updated)
    plan['objectifs_guides']['alignement_bonta'] = dict(titre='Alignement Bonta 1–100', objet=None,
        statut_source='parcours_local_non_certifie', quetes=list(bonta), succes_associes=[],
        bloquees_sans_evenement=[],fin_du_lot_documente=idx[rank_to_quest[100]]+1)
    for goal in plan['objectifs_guides'].values():
        if set(goal['quetes']) <= ids:
            goal['fin_du_lot_documente'] = max((idx[q]+1 for q in goal['quetes']),default=0)
    original_ids = {r['quete'] for r in base}
    assert [r['quete'] for r in rows if r['quete'] in original_ids] == [r['quete'] for r in base]
    assert not any(opt['event_quest'](q, quests) or rules[str(q)]['evenement'] for q in additions)
    args.sortie.parent.mkdir(parents=True,exist_ok=True)
    args.sortie.write_text(json.dumps(plan,ensure_ascii=False,separators=(',',':'))+'\n')
    print(json.dumps({**updated, **dict(stats),'ordre_tronc_commun_identique':True,
          'nouveaux_reperes':sorted(set(v for names in waypoints.values() for v in names) -
           {x.removeprefix('Succès sur le trajet : ') for r in base for x in r.get('actions_locales',[])
              if x.startswith('Succès sur le trajet : ')})},ensure_ascii=False,indent=2))


if __name__ == '__main__':
    main()

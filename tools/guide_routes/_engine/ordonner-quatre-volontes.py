"""Insert the three missing permanent Cavalier branches, before finishing 2122."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
from runpy import run_path
import shutil

W = Path(__file__).resolve().parent
load = lambda f: json.loads(f.read_bytes())
RAW = Path('data/cache/dofus_maps/raw/doduda_cli')
PARENT = 2122
RESUME = 2138
BRANCHES = ((2111,2115,2116),(2112,2113,2114),(2117,2118,2119),(2130,2131,2132))
QUESTS = frozenset(q for b in BRANCHES for q in b)
FINAL = tuple(b[-1] for b in BRANCHES)
NEW = QUESTS - set(BRANCHES[-1])
PARENTS = {q:b[i-1] for b in BRANCHES for i,q in enumerate(b) if i}
MERGE = {2115:1991,2113:1869,2131:1938}
ACHIEVEMENTS = ((2300,'La guerre éternelle'),(2301,'Prisonniers de la mer'),
                (2302,'Jugement dernier'),(2299,'Je suis malade, complètement malade'))
OPEN_NOTE = ('Commence auprès de Martalo [15, -20] et lis les notes du conseil. Au moment où le journal '
             'affiche les quatre objectifs des Cavaliers, garde la quête ouverte et fais les douze fiches '
             'qui suivent. Ne pars pas encore rendre les volontés à Maisial.')
RESUME_NOTE = ('Avant « Prise de conscience », vérifie les quatre volontés, puis termine « Les quatre '
               'volontés ». Reprends cette fiche à « Une fois que vous avez réalisé les 4 tâches » : '
               'montre les volontés à Maisial au temple Eliotrope [17, 32], puis poursuis jusqu’à la fin.')
PREP = {
    2111:'Au départ de Guerre, entre au Trône de Sang seulement une fois le combat de Guerre demandé. Reparle à Guerre après l’avoir battu, avant de sortir.',
    2112:'Accès à la Galère de Servitude via l’Arche de Vili [15, -20]. Prends la quête sur la Rame Abandonnée [2, -1].',
    2113:'Termine « Le fléau de Burin » avant la forge. Le donjon Fers de la Tyrannie arrive après la préparation du marteau.',
    2114:'Garde « Les quatre volontés » active jusqu’à obtenir la Volonté de Servitude.',
    2115:'Termine « Légende d’automne » avant d’examiner l’épée du pilier : elle bloque cette action.',
    2116:'Prépare Mineur niveau 40 : la pierre d’âme héroïque doit être fabriquée par toi, sans artisan coopératif.',
    2117:'Ouvre la branche Désert de Misère lorsque les quatre objectifs du journal sont affichés.',
    2118:'Prévois un métier d’artisanat pour rapiécer les étoffes. Le niveau exact n’est pas confirmé ici.',
    2119:'Avance jusqu’à ce que Misère demande de passer par son donjon. Après le combat, lis le prochain objectif avant de quitter la salle.',
}
BASE_SHA = {'succes':'513c734efeea7b4194ff21f072b8f148ce86cd933e9b98ae966831c5eb7463a4',
            'dofus':'5f2fe18202e2195d4f6c9c6428a79094a6672bea4588f8c8da0558bf44e006db',
            'avis':'ca851fd13286709917635c6270fa27c8dba383befbd2bd981f86ee06852ac3d8'}


def setup(atlas):
    api = run_path(str(W/'preparer-apercu.py'))
    api['metadata'] = run_path(str(W/'optimiser.py'))['metadata']
    gate = run_path(str(W/'auditer-detours.py'))
    combat = run_path(str(W/'rattacher-succes-donjons.py'))
    rules = load(W/'criteres-quest.json')
    quests = load(atlas/'data/encyclopedia/quests/quests_enriched.json')['quests']
    native = {k:combat['rows'](atlas/RAW/(k+'.json')) for k in (
        'quests','quest_steps','quest_objectives','achievement_objectives','achievements',
        'dungeons','monsters')}
    fr = load(atlas/RAW/'languages/fr.json')['entries']
    arr = combat['array']
    parent = native['quests'][PARENT]
    journal = {obj for s in arr(parent,'stepIds')
               for obj in arr(native['quest_steps'][s],'objectiveIds')}
    assert {15974,15975,15976,15977,15978,15979} <= journal
    for b,(aid,title) in zip(BRANCHES,ACHIEVEMENTS):
        ach = native['achievements'][aid]
        assert fr[str(ach['nameId'])] == title
        assert {native['achievement_objectives'][i]['criterion']
                for i in arr(ach,'objectiveIds')} == {f'(Qf={q})' for q in b}
        start = native['quests'][b[0]]['startCriterion']
        assert {'Qa=2122','Qo>15974','PL>179'} <= set(start.split('&')), (b,start)
        for q,p in zip(b[1:],b):
            assert p in rules[str(q)]['pre']
        assert not any(native['quests'][q]['isEvent'] for q in b)
    return api,gate,combat,rules,quests


def make_rows(api,rules,quests,*,new_ids=NEW):
    result = []
    for q in sorted(new_ids):
        rule=rules[str(q)]
        doc=quests[str(q)]
        place=rule.get('depart_canon',{})
        row=api['metadata'](doc)
        row.update(quete=q, zone=place.get('zone') or row.get('zone'),
                   niveau_indicatif=rule['niveau_indicatif'], niveau_requis=rule['niveau'] or None,
                   conditions_a_verifier=list(rule['conditions']), conditions_source=list(rule['conditions']),
                   depart_canon=place, guides=[], prerequis=list(rule['pre']),
                   ordre_avant=([MERGE[q]] if q in MERGE else []), indices_fiches=[], a_verifier=[],
                   renvois_guides_sur_trajet=[])
        result.append(row)
    stats=api['enrich']({'etapes':result},quests,{}, {}, {}, {})
    assert stats['fiches_avec_actions_locales']==len(new_ids)
    for row in result:
        q=row['quete']
        row['actions_locales'].insert(0,PREP[q])
        if q not in PARENTS:
            row['prealables_affichables'].insert(0,
              'Avoir lancé « Les quatre volontés » et lu le livre au Sanctuaire ; les quatre tâches doivent être visibles.')
    return {r['quete']:r for r in result}


def fix(plan,api,gate,combat,rules,quests):
    rows=plan['etapes']; by={r['quete']:r for r in rows}
    previous=list(by)
    assert not NEW & set(by)
    assert all(x in by for x in set(BRANCHES[-1])|{PARENT,RESUME,2135,*MERGE.values()})
    by.update(make_rows(api,rules,quests))
    parent=by[PARENT]
    assert sum('Une fois que vous avez réalisé les 4 tâches' in x for x in parent['actions_locales'])==1
    parent['actions_locales'].insert(0,OPEN_NOTE)
    if 'succes_donjons' in parent:
        # The former five supplements were advisory only. These three now
        # belong next to the newly documented quest fights.
        rem = {x['id']:x for x in parent.pop('succes_donjons')}
        assert set(rem)=={118,119,120}
        for did,q,evidence in ((118,2113,'Servitude'),(119,2119,'Sentence de la Balance'),(120,2111,'Trône de sang')):
            r=by[q]
            key=combat['norm'](evidence)
            # If no compact action corresponds to the boss, put the reminder
            # at the top; do not attach it to a dialogue with the same name.
            i=next((i for i,t in enumerate(r['actions_locales'])
                    if key in combat['norm'](t) and (
                        'donjon :' in t.lower() or 'vaincre' in t.lower() or 'entrer dans le donjon' in t.lower())),0)
            x=rem[did]; x.update(avant=i,note='Succès à partir du niveau 190. '+PREP[q])
            r.setdefault('succes_donjons',[]).append(x)
    point=by[RESUME]
    point['actions_locales'].insert(0,RESUME_NOTE)
    point['prealables_affichables'].insert(0,'Retrouver les quatre volontés et terminer la quête du même nom ; « La source de tous les maux » bloque aussi une étape.')
    point['ordre_avant']=sorted(set(point['ordre_avant'])|set(FINAL)|{2135})
    by[2131]['ordre_avant']=sorted(set(by[2131]['ordre_avant'])|{1938})
    block=[q for b in BRANCHES for q in b]
    out=[]
    prepare_class_quest = previous.index(1938) > previous.index(PARENT)
    for q in previous:
        if q in BRANCHES[-1] or (q==1938 and prepare_class_quest):
            continue
        if q==2121 and prepare_class_quest:
            out.append(by[1938])
        out.append(by[q])
        if q==PARENT:
            out.extend(by[k] for k in block)
    rank=gate['locate'](out)
    assert len(out)==len(previous)+len(NEW)
    assert [r['quete'] for r in out[rank[PARENT]+1:rank[RESUME]]]==block
    checks=gate['gates'](out,rules)
    # The display q2122 is the accepted quest. Its completion is a separate
    # checkpoint, after the four final quests and before q2138.
    phases=[(PARENT,'ouverture et lecture du livre'),
            *((q,'fin de branche') for q in FINAL),
            (PARENT,'rendu après les quatre branches'),(RESUME,'ouverture')]
    plan['etapes']=out
    for lot in plan['objectifs_guides'].values():
        if PARENT in lot['quetes']:
            expanded=set(lot['quetes'])|QUESTS
            lot['quetes']=sorted(expanded,key=rank.__getitem__)
        lot['fin_du_lot_documente']=max((rank[q]+1 for q in lot['quetes']),default=0)
    if plan['profil']=='succes':
        for b,(aid,title) in zip(BRANCHES[:-1],ACHIEVEMENTS):
            plan['objectifs_guides'][f'cavaliers_{aid}']={
                'titre':title,'objet':None,'statut_source':'recoupe_non_certifie',
                'quetes':list(b),'succes_associes':[aid],'bloquees_sans_evenement':[],
                'fin_du_lot_documente':rank[b[-1]]+1,
            }
            by[b[-1]]['actions_locales'].append(f'Succès sur le trajet : {title}')
    for entry in plan['avis_reperes'].values():
        entry['fiche']=rank[entry['ancre']]+1
    proxy=gate['proxy'](out)
    plan['couverture'].update(quetes_source_distinctes=len(out),quetes_planifiees=len(out),
        changements_zone_proxy=proxy['zones_source'],zones_renseignees=proxy['zones_connues'],
        changements_aires_depart_canon=proxy['changements_zone_canon'],
        succes_reperes=sum(t.startswith('Succès sur le trajet : ') for r in out for t in r['actions_locales']),
        quatre_cavaliers_20261208=True,branches_cavaliers=4)
    return dict(ajouts=len(NEW),fiches=len(out),contraintes_rejouees=checks,
                entrees={q:rank[q]+1 for q in (PARENT,*block,RESUME)},phases=phases)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ('atlas','base','sortie'):
        parser.add_argument('--'+name,type=Path,required=True)
    arg=parser.parse_args()
    args=setup(arg.atlas)
    for name,expected in BASE_SHA.items():
        data=(arg.base/f'{name}.json').read_bytes()
        if sha256(data).hexdigest()!=expected:
            raise ValueError(f'Utiliser la version relue avant les Cavaliers : {name}')
    result={}
    arg.sortie.mkdir(parents=True,exist_ok=True)
    for name in ('succes','dofus'):
        plan=load(arg.base/f'{name}.json')
        result[name]=fix(plan,*args)
        if name=='succes':
            repères=plan['avis_reperes']
        raw=(json.dumps(plan,ensure_ascii=False,separators=(',',':'))+'\n').encode()
        if len(raw)>4*1024*1024:
            raise ValueError(f'Le lecteur limite {name} à 4 Mio, résultat {len(raw)}')
        (arg.sortie/f'{name}.json').write_bytes(raw)
    avis=load(arg.base/'avis.json')
    for entry in avis['avis']:
        entry['repere_aventure']['fiche']=repères[str(entry['id'])]['fiche']
    (arg.sortie/'avis.json').write_text(json.dumps(avis,ensure_ascii=False,separators=(',',':'))+'\n',encoding='utf-8')
    (arg.sortie/'audit-cavaliers.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(result,ensure_ascii=False))


if __name__=='__main__':
    main()

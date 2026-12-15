"""Put two Sylvestre prerequisite quests before their concurrent objectives."""
import argparse
from copy import deepcopy
import json
from pathlib import Path
from runpy import run_path

HOME=Path(__file__).resolve().parent
load=lambda p: json.loads(p.read_bytes())
SPECS=(
    (1786, (1787,1788,1789,1791), 1792,
     'offrez-lui la goutte de rosée', 'Une fois que vous avez toutes les ressources',
     'Pause Sylvestre · Offre la rosée à Rosal [-27, -34] et avance jusqu’à sa demande de sangs. Prends ici les quatre quêtes de dragons avant de partir ; garde « Un remède draconien » active.',
     'Reprise Sylvestre · Reviens au rendu chez Rosal à la Canopée [-55, 15] avec les quatre sangs, le nectar du Glourséleste et les pépins de pomme d’or. Termine auprès d’Otomaï avant « Mississitudes ».'),
    (1909, (1911,1912,1913,1914), 1915,
     'Dire que vous avez fait ce qu’elle vous a demandé', 'placez le fil de Dardondakal',
     'Pause Ivoire · À [-76, -80], poursuis jusqu’à ce qu’Astrokulda demande de répondre aux attentes des Nordes. Prends les quatre quêtes sur place auprès de Clothurde, Lachandi et Astrokulda, sans rendre Nordalie.',
     'Reprise Ivoire · Quand les quatre quêtes sont terminées, retourne au métier à tisser [-76, -80]. Termine Nordalie (dont Hyrkul devant la Blessure d’Ilyzaelle) avant « Il est temps de mourir ».'),
)

def insert_action(row, index, line):
    actions=row['actions_locales']
    for marker in row.get('succes_donjons', []):
        target=marker['avant']
        assert type(target) is int and 0 <= target < len(actions)
        if target >= index:
            marker['avant']=target+1
    actions.insert(index,line)

def insert_note(row, evidence, note, *, after=False):
    lines=row['actions_locales']
    hits=[i for i,line in enumerate(lines) if evidence in line]
    if len(hits)!=1:
        raise ValueError(f'Ancre de phase non unique : {row["quete"]} / {evidence} / {hits}')
    insert_action(row,hits[0]+after,note)

def sequence(document, rules, tools):
    plan=deepcopy(document)
    rows=plan['etapes']
    original={r['quete']:r for r in rows}
    previous=set(original)
    summaries={}
    for parent, children, payoff, open_phrase, end_phrase, pause, resume in SPECS:
        group={parent,*children}
        ranks=tools['locate'](rows)
        assert group | {payoff} <= ranks.keys()
        peers=[r for r in rows if r['quete'] in group and r['quete']!=parent]
        req=set(original[parent]['prerequis'])|set(original[parent].get('ordre_avant',[]))|set(rules[str(parent)]['pre'])
        assert not req & group
        # Preserve ordinary relative order (including all prerequisites)
        # and choose the first legal insertion supported by the host.
        rest=[r for r in rows if r['quete'] not in group]
        rest_index=tools['locate'](rest)
        earliest=next(i for i,r in enumerate(rows) if r['quete'] in group)
        slot=max(earliest,max((rest_index[q]+1 for q in req),default=0))
        assert slot<=rest_index[payoff],(parent,slot,rest_index[payoff])
        rows=rest[:slot]+[original[parent],*peers]+rest[slot:]
        for r in peers:
            assert f'Qa={parent}' in r['conditions_a_verifier']
            assert any(c.startswith(('Qo=','Qo>')) for c in r['conditions_a_verifier'])
        if parent==1909:
            objectives={1911:13095,1912:13096,1913:13097,1914:13159}
            for r in peers:
                q=r['quete']
                required={f'Qa={parent}',f'Qo={objectives[q]}'}
                assert set(rules[str(q)]['conditions'])==set(r['conditions_a_verifier'])==required
                assert r['depart_canon']['map_id']==111673344 and r['depart_canon']['position']=='[-76,-80]'
        host=original[parent]
        insert_action(host,0,'Cette fiche se joue en deux temps. Suis la préparation jusqu’au repère Pause, fais les quatre fiches suivantes, puis reviens au repère Reprise avant de continuer.')
        insert_note(host,open_phrase,pause,after=True)
        insert_note(host,end_phrase,resume)
        peers[-1]['actions_locales'].append(resume)
        summaries[str(parent)]={'fiches':[],'reprise_avant':payoff}
    ranks=tools['locate'](rows)
    assert previous==set(ranks) and len(rows)==len(previous)
    for parent,children,payoff,*_ in SPECS:
        assert sorted(ranks[q] for q in children)==list(range(ranks[parent]+1,ranks[parent]+5))
        assert max(ranks[q] for q in children)<ranks[payoff]
        summaries[str(parent)]['fiches']=[ranks[parent]+1,*sorted(ranks[q]+1 for q in children)]
    plan['etapes']=rows
    for target in plan['objectifs_guides'].values():
        assert set(target['quetes'])<=ranks.keys()
        target['fin_du_lot_documente']=max((ranks[q]+1 for q in target['quetes']),default=0)
    for notice in plan['avis_reperes'].values():
        notice['fiche']=ranks[notice['ancre']]+1
    proxy=tools['proxy'](rows)
    plan['couverture'].update(changements_zone_proxy=proxy['zones_source'],
        zones_renseignees=proxy['zones_connues'],changements_aires_depart_canon=proxy['changements_zone_canon'])
    return plan,{'ordre_controle':tools['gates'](rows,rules),'classes':len(tools['CLASSES']),'phases':summaries}

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for n in ('atlas','base','sortie'):
        parser.add_argument('--'+n,type=Path,required=True)
    arg=parser.parse_args()
    assert arg.base.resolve()!=arg.sortie.resolve()
    assert (arg.atlas/'data/encyclopedia/guides/dofus_sylvestre.json').exists()
    tools=run_path(str(HOME/'auditer-detours.py'))
    rules=load(HOME/'criteres-quest.json')
    outputs={}; report={}
    for key in ('succes','dofus'):
        outputs[key],report[key]=sequence(load(arg.base/f'{key}.json'),rules,tools)
    catalogue=load(arg.base/'avis.json')
    for notice in catalogue['avis']:
        marker=outputs['succes']['avis_reperes'][str(notice['id'])]
        notice['repere_aventure']['fiche']=marker['fiche']
    outputs['avis']=catalogue
    arg.sortie.mkdir(parents=True,exist_ok=True)
    for key,doc in outputs.items():
        raw=(json.dumps(doc,ensure_ascii=False,separators=(',',':'))+'\n').encode()
        assert len(raw) <= (512*1024 if key=='avis' else 4*1024*1024)
        (arg.sortie/f'{key}.json').write_bytes(raw)
    print(json.dumps(report,ensure_ascii=False,indent=2))

if __name__=='__main__': main()

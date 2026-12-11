"""Audit and resolve evidenced backtracking without optimizing on zone labels alone."""
from argparse import ArgumentParser
from copy import deepcopy
from itertools import pairwise
from pathlib import Path
import json
import re
from runpy import run_path

home=Path(__file__).resolve().parent
load=lambda path:json.loads(path.read_bytes())
logic=run_path(str(home/'ordonner-conditions.py'))
DUP_COORD=re.compile(r'^\[\s*(-?\d+)\s*,\s*(-?\d+)\s*\]\s*·\s*\[\s*(-?\d+)\s*,\s*(-?\d+)\s*\](.*)$')

# Positive sources cross-checked from the exact game statements and
# the individual quest guides. No assumed opponent or season.
CAPTURE_TARGETS={
    2443:('Grotte Hesque','Corailleur Magistral'),
    834:('Château du Wa Wabbit','Wa Wabbit'),
    1521:('Bibliothèque du Maitre Corbac','Maître Corbac'),
    2035:('Repaire de Skeunk','Skeunk'),
}
from app.pages.organizer.common import DOFUS_CLASS_DEFINITIONS
CLASSES=tuple(sorted(v["id"] for v in DOFUS_CLASS_DEFINITIONS.values()))

def locate(rows):
    return {r['quete']:i for i,r in enumerate(rows)}

def move_after(rows,q,anchor):
    if q==anchor: raise ValueError('same quest')
    indexes=locate(rows)
    before=indexes[q]
    row=rows.pop(before)
    i=locate(rows)[anchor]+1
    rows.insert(i,row)
    return before+1,i+1

def add_at(row,evidence,line,after=False):
    a=row['actions_locales']
    hits=[k for k,s in enumerate(a) if evidence in s]
    if len(hits)!=1:
        raise ValueError(f'Ancre imprécise sur la quête {row["quete"]} : {hits}')
    a.insert(hits[0]+after,line)

def known_area(row):
    # Canonical area only; labels from different providers can refer
    # to the same place. Missing/Other and mixed worlds are gaps.
    point=row.get('depart_canon',{})
    zone=point.get('zone')
    if not zone or not point.get('map_id'):return None
    return zone.split(' - ',1)[0].strip().casefold()

def proxy(rows):
    zones=[r['zone'] for r in rows if r.get('zone')]
    native=[known_area(r) for r in rows]
    return dict(zones_source=sum(a!=b for a,b in pairwise(zones)),zones_connues=len(zones),
         depart_natif=sum(n is not None for n in native),
         echantillon_paires=sum(bool(a is not None and b is not None) for a,b in pairwise(native)),
         changements_zone_canon=sum(a is not None and b is not None and a!=b for a,b in pairwise(native)),
         retours_ABA_natifs=sum(a is not None and b is not None and c is not None and a==c and a!=b
            for a,b,c in zip(native,native[1:],native[2:])))

def dedup_coord(t):
    m=DUP_COORD.fullmatch(t)
    return f'[{m[1]}, {m[2]}]{m[5]}' if m and (m[1],m[2])==(m[3],m[4]) else t

def gates(rows,rules):
    rank=locate(rows)
    assert len(rank)==len(rows)
    count=0
    for i,r in enumerate(rows):
        req=set(rules[str(r['quete'])]['pre']) | set(r['prerequis']) | set(r.get('ordre_avant',[]))
        assert req <= rank.keys(),(r['quete'],req-rank.keys())
        assert all(rank[d]<i for d in req),(r['quete'],req)
        count+=len(req)
    for c in CLASSES:
        logic['chronology'](rows,c)
    assert rank[2004]<rank[1958]<rank[1959]
    assert rank[232]<rank[439]<rank[2442]
    assert rank[2085]<rank[2062] and rank[2087]<rank[2081] and rank[2079]==rank[2078]+1
    assert rank[1484]<rank[1618]<rank[1608]<rank[1533]
    assert rank[1521]<rank[1522] and rank[827]<rank[2193]<rank[833]<rank[835]
    return count

def process(plan,rules):
    plan=deepcopy(plan)
    rows=plan['etapes']; b={r['quete']:r for r in rows}
    previous=proxy(rows); old_ids=locate(rows)
    mode=plan['profil']
    assert mode in ('dofus','succes')
    full=mode=='succes'
    movements={}
    # These are reviewed route jumps, not arbitrary inversions. Each
    # movement crosses a side excursion in the same level band, or aligns
    # the explicit two quests at Damadrya. Refuse on any missing order gate.
    curated=((1820,2455),(2427,2439),(2445,2151)) if full else (
              (2445,2163),(1670,649),(1785,1330))
    for q,anchor in ((1959,1958),(439,232),*curated):
        position=move_after(rows,q,anchor)
        if position[0]!=position[1]:movements[str(q)]=position
    assert set(locate(rows))==set(old_ids)
    # Ocre waypoint is an ACCEPTANCE, not a demand to finish 19 stages
    # before doing the concurrent starter quests around Otomaï.
    b[439]['ordre_avant']=sorted(set(b[439].get('ordre_avant',[]))|{232})
    b[439]['prealables_affichables'].insert(0,'Termine « L’île des naufragés » pour accéder à Otomaï. Cette fiche te fait prendre l’Ocre, pas terminer la Moisson avant de poursuivre le guide.')
    b[439]['actions_locales'][0:1]=[
        'Dofus Ocre · lancement : dès le niveau 40 et l’accès à l’île, prends « L’éternelle moisson » auprès d’Otomaï à la Canopée [-55, 15]. Garde-la ouverte et continue le parcours : la liste ci-dessous sert aux captures et rendus, pas à tout faire maintenant.',
        'Si tu captures toi-même et n’as pas le sort, prévois un seul Nid du Kwakwa [-4, -7] puis parle à l’Esprit Volatile après le combat, avant de sortir. Prépare des pierres adaptées avant les prochains boss de la liste.',
        'Ne refais pas un donjon pour l’Ocre si tu as déjà l’âme requise. Groupe les rendus chez l’assistante quand ton journal et tes pierres sont prêts.']
    add_at(b[2442],'Quête Dofus Ocre non lancée',
       'Même visite chez Otomaï [-55, 15] : si l’Ocre n’est pas encore ouvert, prends-le avant ce dialogue. Pas besoin d’avoir terminé la Moisson.')
    assert b[2442]['conditions_a_verifier']==['Qa=439|Qf=439']
    generic='Vérifier la condition de lancement dans Quêtes : choix, personnage ou objectif en cours.'
    assert b[2442]['prealables_affichables'].count(generic)==1
    k=b[2442]['prealables_affichables'].index(generic)
    b[2442]['prealables_affichables'][k]='La quête « L’éternelle moisson » doit être active ou terminée ; il suffit de la prendre.'
    add_at(b[1958],"Parlez à Conseillère Archie",
       'Avant de quitter la Tour du Conseil [4, -19], reparle à Archie : dès le niveau 10, ouvre « On marche sur des œufs ». Prends aussi « Ça tombe à l’eau » si elle est proposée ; pas besoin de revenir juste pour la prendre.',True)
    add_at(b[1975],"Parlez à Conseillère Archie : Demander où",
       'Si tu as déjà pris cette quête au rendu d’Archie, reprends directement à l’objectif actuel du journal et ne refais pas le dialogue de départ.')
    add_at(b[1959],"Parlez à Conseillère Archie : Dire que",
       'Si tu viens de prendre cette quête en rendant « Les principes d’Archie m’aident », va directement à la taverne.')
    add_at(b[1521],'Donner le Livre des Taures',
       'Avant de quitter Mériana [-6, -3], prends « Taures et détours » et récupère l’os enchanté (si le journal ne l’a pas déjà fait). Tu peux garder la sortie Minotoror pour le passage prévu.',True)
    add_at(b[1522],"Prendre l'os enchanté",
       'Si tu as déjà l’os enchanté et que le journal demande le Minotoror, ne repasse pas chez Mériana : pars directement pour le labyrinthe.')
    if not full:
        add_at(b[2151],'Donjon : Bambusaie de Damadrya',
           'Même entrée possible avec « Rester planté là ». Si tu as terminé « Comme un corbac sur sa branche », prépare aussi cette quête avant d’entrer. Fais les deux dialogues de salle nécessaires avant de sortir.')
        add_at(b[2445],'Donjon : Bambusaie de Damadrya',
           'Si le combat ou le dialogue a déjà été validé dans ton journal pendant « Sous le bois de sa colère », ne recommence pas le donjon.')
    if full:
        add_at(b[942],'Choisir de traquer les Scarafeuilles',
           'Pendant cette même visite chez Jemas Kooc [16, 25], prends aussi « Collier de perles en vinaigrette ». Ramasse les perles et les œufs dans la même sortie, puis rends les deux ensemble.',True)
        add_at(b[941],'Opter pour la recherche de perles',
           'Si tu as déjà cette quête active, ne reviens pas pour l’accepter. Rejoins les coquillages ou rends à Jemas avec les œufs si tes deux objectifs sont prêts.')
        add_at(b[942],'Droper : 5x Œufs de Scarafeuille',
           'En Aventure, garde aussi une aile de chaque couleur (blanche, bleue, rouge, verte) si elles tombent : tu en auras besoin pour « Intrusion chez les wabbits ». N’ajoute pas un détour de farm pour une aile manquante si tu préfères le marché.')
        add_at(b[898],'Donjon : Nid du Kwakwa',
           'Après le Kwakwa, parle à l’Esprit Volatile en salle de sortie avant de retourner chez Emma si tu n’as pas encore Capture d’âmes.',True)
    for q,(dungeon,boss) in CAPTURE_TARGETS.items():
        assert any(f'âme de {boss} à' in x for x in b[439]['actions_locales']),boss
        add_at(b[q],f'Donjon : {dungeon}',
            f'Ocre, même combat : si l’âme de {boss} te manque, prépare la pierre et Capture d’âmes avant d’entrer. N’ajoute pas un deuxième passage juste pour la capture si tu peux la faire ici.')
    add_at(b[2035],'Vous obtenez une Poudre scintillante',
       'Avant de quitter la salle du Skeunk, termine d’abord l’objectif Ébène, puis parle au Skeunk pour récupérer le Dofus Kaliptus à la sortie si tu ne l’as pas déjà.',True)
    if full:
        add_at(b[157],'Donjon Repaire de Skeunk.',
           'Si tu n’as pas le Kaliptus, récupère-le en parlant au Skeunk en salle de sortie. Si tu as aussi l’objectif Ébène, fais ses dialogues avant de sortir.',True)
    else:
        for i,s in enumerate(b[2502]['actions_locales']):
            if s.startswith('Rush : priorité'):
                b[2502]['actions_locales'][i]=s+' Ajoute une quête de circuit seulement si le PNJ est déjà sur ton chemin à l’aller ET au retour ; sinon passe.'
    simplified=0
    for r in rows:
        a=r['actions_locales']
        clean=[dedup_coord(x) for x in a]
        simplified+=sum(x!=y for x,y in zip(a,clean))
        r['actions_locales']=clean
    count=gates(rows,rules)
    after=proxy(rows)
    incoming=locate(rows)
    plan['objectifs_guides']['dofus_kaliptus']=dict(titre='Dofus Kaliptus au Skeunk',objet=None,
       statut_source='recompense_documentee_non_certifiee',quetes=[2035],succes_associes=[],
       bloquees_sans_evenement=[],fin_du_lot_documente=incoming[2035]+1)
    for v in plan['objectifs_guides'].values():
        if set(v['quetes'])<=incoming.keys():
            v['fin_du_lot_documente']=max((incoming[x]+1 for x in v['quetes']),default=0)
    plan['couverture']['changements_zone_proxy']=after['zones_source']
    plan['couverture']['audit_detours_20261208']=True
    plan['couverture']['changements_aires_depart_canon']=after['changements_zone_canon']
    audit=dict(fiches=len(rows),ordre_quete_preuve=count,scenarios_classes=len(CLASSES),
                   déplacements_fiches=movements,coordonnees_identiques_debarrassees=simplified,
                   avant=previous,apres=after,portee='structural_and_editorial_not_game')
    assert all(len(x)<=1100 for r in rows for x in r['actions_locales'])
    return plan,audit

if __name__=='__main__':
    p=ArgumentParser(description=__doc__);p.add_argument('--base',type=Path,required=True);p.add_argument('--sortie',type=Path,required=True)
    arg=p.parse_args()
    rules=load(home/'criteres-quest.json')
    arg.sortie.mkdir(parents=True,exist_ok=True)
    report={}
    for key in ('succes','dofus'):
        plan,rep=process(load(arg.base/f'{key}.json'),rules)
        blob=(json.dumps(plan,ensure_ascii=False,separators=(',',':'))+'\n').encode()
        assert len(blob)<=4*1024*1024
        (arg.sortie/f'{key}.json').write_bytes(blob)
        report[key]=rep
    (arg.sortie/'audit-detours.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps(report,ensure_ascii=False,indent=2))

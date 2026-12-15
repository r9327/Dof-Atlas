"""Prepare native boss achievement reminders on Aventure's proven passages."""
import argparse
from collections import defaultdict
from hashlib import sha256
import json
from pathlib import Path
import re
import unicodedata

BASE_SHA = 'f118e072eb76acecc9ab38a1229d8b27b6e0db2fa2f6d47c33911bdc7c9bf87e'
RAW = Path('data/cache/dofus_maps/raw/doduda_cli')

# Seven seasonal dungeons, plus the Eliocalypse anthology which repeats the
# normal four dungeons' achievement IDs. Expedition entries have no IDs.
EXCLUDED = {36: 'Nowel', 37: 'Nowel', 38: 'Nowel', 66: 'Halouine',
            111: 'Île de Pwâk', 112: 'Île de Pwâk', 113: 'Île de Pwâk',
            121: 'Double les succès des quatre Cavaliers'}

# For custom journal/completion scripts, use an exact individual Atlas quest
# source with a required boss passage, never a quest that just visits a room.
CUSTOM_PASSAGES = {
    11: (2505, 'effectuer le donjon Clos des Blops et vaincre'),
    77: (1506, 'terminer le donjon : Fabrique de Malléfisk'),
    80: (1527, 'effectuer le donjon Volière de la Haute Truche pour rencontrer'),
    123: (2153, 'vaincre Nagate dans le donjon Vallée de la Dame des eaux'),
    110: (2041, 'effectuer le donjon Brasserie du roi Dazak et donc vaincre le roi Dazak'),
    165: (2532, 'Il faut donc entrer dans le donjon Autel de la Déchireuse et vaincre la Déchireuse'),
    136: (2421, 'Entrez alors dans le donjon Bataille de l’Aurore Pourpre et rendez-vous au Boss'),
}
NOTES = {
    24: 'Quatre Gelées Royales : lis les objectifs de chaque succès, pas seulement la première Gelée.',
    58: 'Cette quête demande Tengu. Les succès de Fuji concernent le combat avec Fuji, pas Tengu seul.',
    110: 'Avance « De Brikke et de Brokke » jusqu’à Dazak avant d’entrer, pour tenter de regrouper les dialogues de sortie.',
    165: 'Pour « Un hôte de marque », parle à la Déchireuse avant de quitter la salle.',
    136: 'Si « Au bout du rouleau » est active, profite des salles pour prendre le jouet sur les Démoloch. Après le boss parle au Cauchemar des Ravageurs avant de sortir.',
    122: 'Cette liste couvre les combats du Dojo. Vérifie le boss visé avant de choisir un défi.',
}
# Additional fights, not a counted free passage. Place the reminder on the
# existing trip where access/branches can be prepared. Native map ID and
# world are asserted; coordinate twins occur across Cavalier dimensions.
COMPLEMENTS = {
    94: (1906, 'la quête se lance auprès de Dardondakal',
         (160960771, 16, 7, -3),
         'À Ecaflipus, avance « En rouge et noir » avant le boss. Après la victoire, parle à Ush pour la rendre et enchaîne « Tu peux te brosser » avant de sortir.'),
    104: (2138, 'La quête se lance', (179438082, 1, -68, 30),
          'Visite séparée. Débloque « À plus dans l’muldobus » pour le départ de Cania [-28, -31]. Avance « La valse des manuels » jusqu’à Razof ; parle à la Minikrone avant le combat, puis clique le tonneau et parle à Razof après la victoire.'),
    118: (2122, 'Contrecarrer les plans de Servitude', (202115584, 27, 4, -3),
          'Après avoir lancé « Les quatre volontés », avance « Briser ses chaînes » jusqu’au boss dans la Galère de Servitude. Accès par l’Arche de Vili [15, -20].'),
    119: (2122, 'Découvrir ce que cache Misère', (201851392, 26, 1, 0),
          'Après avoir lancé « Les quatre volontés », avance « Avis de tempête » jusqu’au boss dans le Désert de Misère. Accès par l’Arche de Vili [15, -20].'),
    120: (2122, 'Empêcher Guerre de mettre le Kosmoz à feu et à sang', (201591809, 24, 4, -3),
          'Après avoir lancé « Les quatre volontés », avance la série « La guerre éternelle » jusqu’au boss dans les Blessures de Guerre. Accès par l’Arche de Vili [15, -20].'),
}
AURORE_GROUP = (
    'Pour éviter une deuxième entrée : si tu avances aussi « La danse de la dissonance », '
    'garde cette quête active et récupère le jouet pendant ses salles à l’Aurore Pourpre. '
    'Sinon, bats les Démoloch sans te forcer à finir le donjon.'
)
ALIASES = {'piton rocheux des craqueleurs': 18}
PARTIAL = re.compile(r"n etes pas oblige|jusqu a la \d|premiere salle|sans affronter")
FIGHT = re.compile(r"(?:lancez le combat contre|vaincre|bats|affronte)(?:\s+\d+\s*x)?\s+")


def load(path):
    return json.loads(path.read_bytes())


def rows(path):
    payload = load(path)
    return {entry['data']['id']: entry['data'] for entry in payload['references']['RefIds']
            if 'id' in entry.get('data', {})}


def array(row, field):
    return row.get(field, {}).get('Array', [])


def norm(text):
    ascii_text = unicodedata.normalize(
        'NFKD', text.lower().replace('œ', 'oe')).encode('ascii', 'ignore').decode()
    return ' '.join(re.sub('[^a-z0-9]+', ' ', ascii_text).split())


def matching_header(actions, keys):
    for index, text in enumerate(actions):
        if text.startswith('Donjon : '):
            target = norm(text[9:])
            if not PARTIAL.search(target) and any(
                target == key or target.startswith(key + ' ') for key in keys
            ):
                return index
    return None


def matching_boss_action(actions, names):
    for index, text in enumerate(actions):
        candidate = norm(text)
        if any(re.search(FIGHT.pattern + re.escape(boss) + r'(?: |$)', candidate)
               for boss in names):
            return index
    return None


def run(atlas, base):
    raw = atlas / RAW
    read = lambda field: rows(raw / (field + '.json'))
    fr = load(raw / 'languages/fr.json')['entries']

    def label(row):
        return fr[str(row['nameId'])]

    dungeons, monsters, maps = read('dungeons'), read('monsters'), read('maps_information')
    achievements, objectives, categories = (read(x) for x in
        ('achievements', 'achievement_objectives', 'achievement_categories'))
    quests, stages, journal = (read(x) for x in ('quests', 'quest_steps', 'quest_objectives'))
    enriched = load(atlas / 'data/encyclopedia/quests/quests_enriched.json')['quests']
    catalogue = {}
    by_boss = defaultdict(set)
    keys = defaultdict(set)
    for did, dungeon in dungeons.items():
        ids = array(dungeon, 'achievements')
        if not ids or did in EXCLUDED:
            continue
        levels = set()
        for aid in ids:
            achievement = achievements[aid]
            category = categories[achievement['categoryId']]
            if category['parentId'] != 3 and category['id'] != 142:
                raise ValueError(f'Succès hors catégorie Donjons : {did}/{aid}')
            level = [int(m[1])+1 for oid in array(achievement, 'objectiveIds') if
                     (m := re.fullmatch(r'PL>([0-9]+)', objectives[oid]['criterion']))]
            if len(level) == 1:
                levels.update(level)
            elif level:
                raise ValueError(f'Niveau ambigu pour le succès {aid}')
        catalogue[did] = {'id': did, 'nom': label(dungeon), 'succes': ids,
                          'niveaux_succes': sorted(levels)}
        keys[did].add(norm(label(dungeon)))
        for mid in array(dungeon, 'bosses'):
            by_boss[mid].add(did)
    for alias, did in ALIASES.items():
        keys[did].add(alias)

    if base['profil'] != 'succes' or base.get('non_certifie') is not True:
        raise ValueError('Attendu : aperçu Aventure non certifié')
    selected = {}
    candidates = defaultdict(list)
    row_by_quest = {r['quete']: r for r in base['etapes']}
    for position, row in enumerate(base['etapes'], 1):
        q = row['quete']
        if 'succes_donjons' in row:
            raise ValueError('Utiliser le parcours avant l’ajout des succès')
        evidence = defaultdict(list)
        for stage_id in array(quests[q], 'stepIds'):
            for oid in array(stages[stage_id], 'objectiveIds'):
                objective = journal[oid]
                params = objective['parameters']
                if objective['typeId'] not in (6, 16) or params.get('dungeonOnly') != 1:
                    continue
                boss = params['parameter0']
                if len(destinations := by_boss[boss]) == 1:
                    evidence[next(iter(destinations))].append((oid, boss))
        for did, witnesses in evidence.items():
            direct = matching_header(row['actions_locales'], keys[did])
            if direct is None:
                direct = matching_boss_action(row['actions_locales'], {
                    norm(label(monsters[mid])) for _, mid in witnesses})
            candidates[did].append((position, q, direct, 'journal_boss', witnesses))

    for did, (q, phrase) in CUSTOM_PASSAGES.items():
        row = row_by_quest[q]
        blocks = enriched[str(q)].get('solution_blocks', [])
        evidence = [b['order'] for b in blocks if norm(phrase) in norm(b.get('content', ''))]
        index = matching_header(row['actions_locales'], keys[did])
        if index is None:
            index = next((i for i, t in enumerate(row['actions_locales'])
                          if norm(phrase) in norm(t)), None)
        if not evidence or index is None:
            raise ValueError(f'Passage documenté modifié : {q} / {did}')
        position = next(i for i, r in enumerate(base['etapes'],1) if r is row)
        candidates[did].append((position, q, index, 'solution_atlas', evidence))

    # Double-check the early take and the late boss before recommending the
    # combined run. The two journal chains are independent.
    farm = row_by_quest[2437]['actions_locales']
    farm_index = next(i for i, t in enumerate(farm) if t == 'Drop : 1 x Jouet brigandin')
    if row_by_quest[2421]['prerequis'] != [2413] or row_by_quest[2437]['prerequis'] != [2424]:
        raise ValueError('Prérequis de la combinaison Aurore à relire')
    farm.insert(farm_index, AURORE_GROUP)

    complements = {}
    uncovered = []
    for did, info in catalogue.items():
        if not candidates[did]:
            if did not in COMPLEMENTS:
                uncovered.append(info)
                continue
            q, phrase, (map_id, world, x, y), detail = COMPLEMENTS[did]
            row = row_by_quest[q]
            m = maps[map_id]
            if (dungeons[did]['entranceMapId'], m['worldMap'], m['posX'], m['posY']) != (
                    map_id, world, x, y):
                raise ValueError(f'Entrée de complément à revoir : {did}')
            index = next(i for i, line in enumerate(row['actions_locales']) if norm(phrase) in norm(line))
            level, = info['niveaux_succes']
            text = f'Complément Aventure, succès dès le niveau {level}. Entrée [{x}, {y}]. {detail}'
            row.setdefault('succes_donjons', []).append({
                'avant': index, 'id': did, 'nom': info['nom'], 'note': text,
            })
            complements[did] = dict(info, quete=q, avant=index,
                                    map_id=map_id, monde=world, position=[x,y])
            continue
        position, q, direct, source, evidence = min(candidates[did], key=lambda x: x[0])
        row = row_by_quest[q]
        before = direct
        if before is None:
            # Show once in preparation rather than guessing which free-form
            # paragraph is the required combat (long quests have several).
            before = next((i for i, t in enumerate(row['actions_locales'])
                           if not t.startswith(('Zone : ', 'Départ déclaré : '))), 0)
        if not 0 <= before < len(row['actions_locales']):
            raise ValueError(f'Ancre d’action absente : {q}/{did}')
        levels = info['niveaux_succes']
        note = 'Prépare les défis voulus avant le combat. Certains demandent un autre passage.'
        if levels:
            lv = (f'{levels[0]}' if len(levels) == 1 else ' ou '.join(map(str, levels)))
            qualifier = ' selon l’objectif' if len(levels) > 1 else ''
            note = f'Succès à partir du niveau {lv}{qualifier}. ' + note
        if did in NOTES:
            note += ' ' + NOTES[did]
        row.setdefault('succes_donjons', []).append({
            'avant': before, 'id': did, 'nom': info['nom'], 'note': note,
        })
        selected[did] = dict(info, quete=q, fiche=position, avant=before,
                             repere='ligne' if direct is not None else 'preparation',
                             source=source, preuve=evidence)

    for row in base['etapes']:
        if 'succes_donjons' in row:
            row['succes_donjons'].sort(key=lambda x: (x['avant'], x['id']))
    report = {
        'base_sha256': BASE_SHA, 'dungeons_source': '3.7.10.10',
        'donjons_catalogue': len(catalogue), 'donjons_rattaches': len(selected),
        'ancrages_exacts': sum(x['repere']=='ligne' for x in selected.values()),
        'ancrages_preparation': sum(x['repere']=='preparation' for x in selected.values()),
        'fiches_enrichies': sum('succes_donjons' in r for r in base['etapes']),
        'succes_lies': len({a for x in selected.values() for a in x['succes']}),
        'donjons_complements': len(complements),
        'succes_complements': len({a for x in complements.values() for a in x['succes']}),
        'passages': selected, 'complements': complements, 'hors_trajet': uncovered, 'exclus': EXCLUDED,
    }
    return base, report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('atlas', 'base', 'sortie', 'audit'):
        parser.add_argument('--' + name, type=Path, required=True)
    arg = parser.parse_args()
    raw = arg.base.read_bytes()
    if sha256(raw).hexdigest() != BASE_SHA:
        raise ValueError('Empreinte du parcours avant ajout inattendue')
    base, report = run(arg.atlas, json.loads(raw))
    result = (json.dumps(base, ensure_ascii=False, separators=(',', ':')) + '\n').encode()
    if len(result) > 4 * 1024 * 1024:
        raise ValueError('Aperçu au-delà de 4 Mio')
    arg.sortie.parent.mkdir(parents=True, exist_ok=True)
    arg.sortie.write_bytes(result)
    arg.audit.parent.mkdir(parents=True, exist_ok=True)
    arg.audit.write_text(json.dumps(report, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    print({k:v for k,v in report.items() if isinstance(v,int)})
    print('Hors trajet :', ', '.join(x['nom'] for x in report['hors_trajet']))


if __name__ == '__main__':
    main()

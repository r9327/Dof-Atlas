# Extracteur de guides Ganymède

Outil de développement (`tools/ganymede_guides/`) qui récupère les 95 guides de
l'index `data/encyclopedia/guides/ganymede_main_index.json`. Il découpe chaque
étape en actions ordonnées et rattache à chaque action les identifiants qu'elle
cite. Il n'active, ne publie et ne modifie aucun guide Atlas. Il ne lit pas la
progression du joueur. Lot 1/5 de la série Guides 2026 (#565).

## Règle : des faits, pas de texte rédigé

Seuls les **faits** sont stockés : identifiants, ordre, quantités, coordonnées,
position de l'étape et type d'action. Le texte rédigé des guides Ganymède, y
compris le nom affiché des entités, les astuces, les captures et le nom des
PNJ, n'est ni stocké ni republié. Ce texte est lu en mémoire, le temps de
repérer la structure (quantité devant un objet, verbe d'action), puis il est
oublié. Les libellés visibles dans Atlas viennent des données du jeu.

Rien n'est deviné. Une donnée absente de la source reste marquée absente, avec
sa raison. Un type d'action sans signal reste `unknown`.

Les pages brutes contiennent le texte rédigé. Elles sont donc gardées dans un
cache local ignoré par git (`.cache/ganymede/`), jamais versionné.

## Usage

```bash
py -3.13 -m tools.ganymede_guides                      # rapport, lecture seule
py -3.13 -m tools.ganymede_guides --fetch --write      # récupère ce qui manque, écrit
py -3.13 -m tools.ganymede_guides --guide-id 2203 --json
py -3.13 -m tools.ganymede_guides --fetch --refresh --write   # re-télécharge tout
```

- Par défaut, l'outil ne fait aucune requête et n'écrit rien : il lit le cache
  et affiche le rapport de complétude.
- `--fetch` récupère explicitement les guides absents du cache, avec `--delay`
  secondes entre deux requêtes (3 par défaut, 2 au minimum). Ganymède envoie le
  guide entier dans sa première page, donc il faut une requête par guide. Les
  pages suivantes ne sont demandées que si la source se met un jour à paginer
  les étapes. Une redirection vers un autre hôte est refusée.
- `--write` écrit un fichier par guide, `_completeness.json` et
  `_quest_crosswalk.json` dans `data/encyclopedia/guides/ganymede_extracted/`.
- Codes de sortie : 0 = complet, 1 = écarts listés, 2 = erreur.

Les fichiers sont déterministes : deux exécutions sur le même cache donnent les
mêmes octets. Chaque guide porte une empreinte (`coverage.fingerprint`)
calculée sur ses étapes. Le test `CommittedDataTests` vérifie les données
versionnées : un fichier par guide de l'index, empreintes et aucun texte libre.

## Lecture de la source

Chaque page de guide embarque le guide entier en JSON Inertia. La balise
actuelle est `<script data-page="app">`, l'ancienne est
`<div id="app" data-page>`, et les deux sont lues. Chaque étape a un ordre, une
position (`map`, `pos_x`, `pos_y`) et un texte balisé :

| Balise source | Ce qui est extrait |
|---|---|
| `<quest dofusdb>`, `<item dofusdb>`, `<monster dofusdb>`, `<dungeon dofusdb>` | référence typée + ID DofusDB |
| `<guide id step>` | lien vers un autre guide et son étape |
| `<div data-type="quest-block" questid status>` | contexte de quête de toutes ses actions |
| `<checkbox>` | une action de la checklist |
| `[x,y]`, `[Zaap:x,y]`, « 2 maps left » | coordonnées, zaap, déplacement relatif |

Il n'existe aucune balise de PNJ ni d'identifiant de carte. L'ID de PNJ est donc
`absent`, et la position reste celle de l'étape.

## Format `atlas.ganymede_guide/v1`

```json
{
  "schema_version": 1,
  "format": "atlas.ganymede_guide/v1",
  "source": {"guide_id": 2203, "source_url": "…", "source_updated_at": "…",
             "retrieved_on": "2026-12-21", "editorial_text_stored": false},
  "coverage": {"index_listed_steps": 237, "source_steps": 237, "extracted_steps": 237,
               "missing_steps": [], "source_order_gaps": [], "index_delta": 0,
               "actions": 0, "actions_by_type": {}, "refs_by_kind": {},
               "quest_context_by_resolution": {}, "actions_without_id": 0,
               "fingerprint": "sha256:…"},
  "steps": [
    {"step": 6, "stable_id": "ganymede_2203_s0006",
     "position": {"world": "Incarnam", "x": -2, "y": -3},
     "actions": [
       {"n": 1, "type": "quest_start", "type_basis": "quest_block:start", "checklist": false,
        "npc": {"id": null, "status": "absent", "reason": "no_npc_tag_in_source"},
        "refs": [], "coords": [], "quest_block": 1,
        "quest": {"ganymede_quest_id": 1336, "dofusdb_quest_id": 1632, "resolution": "same_block"}},
       {"n": 2, "type": "move", "type_basis": "keyword", "checklist": false,
        "refs": [], "coords": [[-1, -3]]},
       {"n": 3, "type": "move", "type_basis": "relative_move", "checklist": true,
        "relative": {"maps": 1, "direction": "right"}, "refs": [], "coords": []}
     ]}
  ]
}
```

- `step` est l'ordre source. Les trous éventuels ne sont pas renumérotés :
  `stable_id` reste stable et `source_order_gaps` les liste.
- Une action garde ses propres `refs`, dans l'ordre de la source, avec
  `quantity` pour les objets et les monstres (`null` si non écrite). Les IDs ne
  sont jamais mis en vrac au niveau de l'étape.
- `checklist` vaut `true` pour une ligne à cocher de la source. Les lignes
  libres ne deviennent des actions qu'avec un verbe explicite ; sinon elles
  sont des `mention` (légende, astuce, renvoi).

### Types d'action et `type_basis`

`quest_start`, `quest_end`, `objective`, `prepare`, `combat`, `dungeon`,
`collect`, `craft`, `deliver`, `obtain`, `do_quest`, `npc_talk`, `interact`,
`follow_guide`, `move`, `mention`, `unknown`.

`type_basis` dit d'où vient le type :

- `quest_block:<statut>` : statut du bloc de quête ;
- `tag:<kind>` : balise présente, par exemple `tag:monster` ou
  `tag:item_quantity` ;
- `keyword` : verbe repéré en mémoire, jamais stocké ;
- `relative_move` ou `coordinates` : déplacement ;
- `same_guide_link` : renvoi vers une étape du même guide ;
- `not_a_checklist_line` : ligne libre informative ;
- `no_typed_signal` : aucun signal, d'où le type `unknown`.

### Quêtes : numéro Ganymède et ID DofusDB

Le `questid` d'un bloc est un numéro interne à Ganymède, **différent** de l'ID
DofusDB (par exemple 1352 → 1649). Le champ `quest.resolution` vaut :

- `same_block` : le bloc nomme lui-même sa quête DofusDB. C'est le cas d'un
  bloc start, end ou setup, ou d'une quête placée en tête du bloc. Ailleurs, une
  quête citée reste une simple référence.
- `crosswalk` : d'autres blocs, dans les 95 guides, associent ce numéro à un
  seul ID DofusDB. Le détail est dans `_quest_crosswalk.json`.
- `ambiguous` : la source associe ce numéro à plusieurs IDs. Les candidats
  sont listés et aucun n'est choisi.
- `absent` : aucune association observée.

## Rapport de complétude

`_completeness.json` (`atlas.ganymede_completeness/v1`) donne une ligne par
guide et un total global :

- étapes de l'index, de la source et extraites ;
- trous d'ordre ;
- actions par type et références par genre ;
- résolution des quêtes ;
- actions sans ID ;
- ID de PNJ absents ;
- déterminisme.

`gaps` liste chaque écart, guide par guide.

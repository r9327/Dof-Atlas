# Résolution des IDs des guides Ganymède

Outil de développement (`tools/ganymede_ids/`) qui confronte chaque action
extraite par le lot 1 (`ganymede_extracted/`) aux données du jeu épinglées.
Il ne modifie aucun guide Atlas et ne lit pas la progression du joueur.
Lot 2/5 de la série Guides 2026 (#566).

## Règles

- **Égalité exacte, jamais de proximité.** Un ID est résolu seulement si une
  donnée du jeu le désigne seul. Aucune distance, aucun « plus proche ».
- **Trois statuts.** `resolved` (avec `id` et `basis`), `ambiguous` (avec
  `candidates` ou `coords_key`), `unknown` (avec `reason`). Rien n'est deviné.
- **Le jeu prime sur les coordonnées du guide.** Si la carte vient d'un fait du
  jeu (objectif, départ de quête, entrée de donjon) et que les coordonnées du
  guide diffèrent, la carte reste celle du jeu, `coords_match` vaut `false` et
  l'action porte une `contradiction` `coords_mismatch`.
- **Des coordonnées seules ne choisissent jamais une carte**, même quand une
  seule carte est candidate : la table des mondes peut être incomplète. Elles
  donnent `ambiguous` et une `coords_key` vers `_map_candidates.json`. Seule
  exception : un zaap, résolu s'il est le seul zaap du jeu à ces coordonnées.
- **Aucun texte.** Les fichiers ne contiennent que des IDs, des statuts, des
  raisons codées et des coordonnées ; aucun nom, aucun texte de Ganymède.

## Données du jeu

Release Doduda `dofusdude/dofus3-main` 3.7.10.10, verrouillée par
`scripts/windows/quest_assets_lock.json` et `craft_assets_lock.json`. Chaque
fichier est vérifié par SHA-256 avant lecture ; les empreintes sont recopiées
dans le rapport. Les IDs DofusDB cités par Ganymède sont les IDs du jeu.

Hors périmètre, et indiqué dans le rapport (`sources_not_used`) :
l'export du client (il faut le jeu installé sous Windows) et l'API DofusDB.

## Usage

```bash
python -m scripts.windows.quest_assets --download
```

```bash
python -m scripts.windows.craft_seed --download
```

```bash
python -m tools.ganymede_ids --json
```

```bash
python -m tools.ganymede_ids --write
```

Sans `--write`, l'outil n'écrit rien. Codes de sortie : 0 terminé, 1 résultat
non déterministe (tout est construit deux fois et comparé), 2 données du jeu
absentes ou non conformes au verrou.

## Règles par entité

| Entité | Résolue quand | Sinon |
|---|---|---|
| Quête | son ID existe dans le jeu | `unknown id_not_in_game_data` ; l'ambiguïté ou l'absence du lot 1 est reprise |
| Objectif | un seul objectif de la quête a un type compatible avec l'action et la même entité ; à défaut, un seul à la position exacte | `ambiguous` avec candidats, ou `unknown no_matching_objective_in_quest` |
| PNJ | paramètre de l'objectif, ou départ de quête | `unknown` ; Ganymède n'a pas de balise PNJ |
| Carte | carte de l'objectif, départ de quête, entrée de donjon, zaap unique | `ambiguous` + `coords_key`, ou `unknown` avec raison |
| Monstre, objet, donjon | l'ID existe dans le jeu | `unknown id_not_in_game_data` |
| Quantité | celle du guide | celle de l'objectif si le guide n'en a pas (`quantity_source: game_objective`) ; un écart est une `contradiction quantity_mismatch` |

Types d'action et types d'objectif compatibles : `combat` 6, 12, 14, 16 ;
`deliver` 2, 3, 12 ; `craft` 17 ; `npc_talk` 1, 2, 3, 9, 10, 12 ; `quest_end`
1, 2, 3, 9, 12, sur la dernière étape de quête.

Position : chaque étape part de sa position ; un déplacement relatif rend la
position inconnue (`relative_move_without_coords`, puis
`place_unknown_after_relative_move` pour les actions suivantes de l'étape).

### Mondes

Un nom de monde Ganymède (« Incarnam », « Douze »…) n'est pas un ID. Il est
associé à des clés du jeu `superArea:worldMap` apprises seulement là où un
départ de quête a exactement les coordonnées de l'étape. Une seule clé :
monde résolu. Plusieurs : monde ambigu, et les cartes candidates couvrent
toutes ces clés. Table dans `_worlds.json`.

## Fichiers produits (`data/encyclopedia/guides/ganymede_resolved/`)

| Fichier | Contenu |
|---|---|
| `<guide>.json` | `atlas.ganymede_resolved/v1` : étapes, actions résolues, couverture, empreinte |
| `_worlds.json` | monde Ganymède → clés du jeu observées |
| `_map_candidates.json` | `coords_key` → cartes du jeu à ces coordonnées exactes |
| `_entities.json` | faits partagés : zones des monstres, entrée et salles des donjons, sources des objets (drop, craft ; achat `unknown no_shop_data_in_pinned_sources`) |
| `_contradictions.json` | écarts guide ↔ jeu, un par ligne |
| `_resolution_report.json` | taux par champ et par guide, lacunes locales, sources non utilisées |

Chaque action garde `n` et `type` du lot 1 ; `stable_id.n` désigne une action
de façon stable. La couverture de chaque guide liste toutes les actions non
résolues par `champ:statut:raison`.

## Résultat (95 guides, 7 705 étapes, 37 111 actions)

| Champ | Résolu | Ambigu | Inconnu | Taux |
|---|---|---|---|---|
| Quête (contexte) | 10 922 | 76 | 227 absentes | 97,3 % |
| Références quête, donjon, monstre | 3 722 | 0 | 0 | 100 % |
| Références objet | 5 256 | 0 | 11 | 99,8 % |
| Objectif | 1 799 | 2 471 | 1 267 | 32,5 % |
| PNJ | 3 535 | 1 502 | 1 236 | 56,4 % |
| Carte | 4 195 | 16 543 | 16 373 | 11,3 % |

Contradictions : 376 `coords_mismatch`, 2 `quantity_mismatch`.
Lacunes locales : 7 objets absents de la release, 623 monstres sans zone,
186 objectifs résolus sans carte, aucune donnée de boutique.

Les cartes inconnues viennent surtout des déplacements relatifs (« 1 carte à
droite ») : la résolution par voisinage de cartes appartient au lot suivant.

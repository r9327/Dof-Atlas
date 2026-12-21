# Base unifiée des guides

Outil de développement (`tools/guide_base/`) qui croise les données du jeu
épinglées, les guides Ganymède résolus (lot 2), les guides Atlas et la route
manuelle Atlas en une seule base : quêtes, prérequis, objectifs localisés,
PNJ, donjons, farm, niveaux et succès. Il ne modifie ni l'application ni les
guides. Lot 3/5 de la série Guides 2026 (#567), partie 3a : base, graphe et
conflits. Le remplacement des versions empilées de
`data/routes/guide_ultime_manual/` (GBASE-003) fait l'objet d'une PR suivante.

## Règles

- **Le jeu est la référence des faits.** Chaque quête du jeu (1 976) est dans
  la base, avec ou sans guide qui la cite.
- **Rien n'est deviné.** Une condition dont le code n'a pas de sens établi
  reste `unmapped` avec son code et sa valeur brute ; une condition illisible
  reste `unknown` avec sa raison et son texte brut.
- **Aucun conflit n'est tranché.** Chaque désaccord entre sources est listé
  avec sa provenance (source, guide, position) dans `_conflicts.json`.
- **Correspondance exacte des noms.** La route manuelle cite les quêtes, succès
  et donjons par leur nom : seul un nom égal à un seul nom du jeu (casse et
  espaces normalisés) est rattaché ; sinon il est listé avec ses candidats.
- **Aucun texte de Ganymède.** Seuls des IDs, positions et codes sont repris ;
  les seuls noms stockés sont ceux, rédigés par Atlas, que la route manuelle
  cite sans correspondance exacte.

## Usage

```bash
python -m tools.guide_base
```

```bash
python -m tools.guide_base --write
```

Il faut d'abord les données du jeu (voir `GANYMEDE_RESOLUTION_IDS.md`) et les
guides résolus du lot 2. Sans `--write`, rien n'est écrit. Codes de sortie :
0 terminé, 1 résultat non déterministe (tout est construit deux fois), 2
entrée absente ou non conforme au verrou.

## Prérequis typés

Chaque condition de départ de quête et chaque objectif de succès devient
`{"any_of": [[atome, …], …]}` : une liste d'alternatives, chacune une liste de
conditions toutes nécessaires. Les codes typés sont ceux que le dépôt nomme
déjà et dont toutes les valeurs observées sont des IDs de la bonne table :

| Code | `kind` | Valeur |
|---|---|---|
| `PL` | `level` | niveau |
| `Qf` | `quest_done` | quête |
| `Qa` | `quest_active` | quête |
| `Qc` | `quest_state` | quête |
| `Qo` | `quest_objective` | objectif de quête |
| `PO` | `item` | objet |
| `OA` | `achievement` | succès |
| `Pm` | `map` | carte |
| `Ps`, `Pa` | `alignment` | valeur brute, avec le code |
| `PJ` | `job` | valeur brute `métier,niveau`, avec le code |

Les codes sont sensibles à la casse (`QF` n'est pas `Qf`). L'analyseur de
l'application (`guide_criterion_scope`) n'est pas repris : il perd les atomes
`Qa!216` et la partie `,79` de `PJ>26,79`.

`unlocks` est l'arête inverse : les quêtes dont une alternative exige la
quête (terminée ou en cours) et les succès dont un objectif exige qu'elle
soit terminée. `graph.cycles` cherche les cycles de prérequis obligatoires.

## Fichiers produits (`data/encyclopedia/guides/unified/`)

| Fichier | Contenu |
|---|---|
| `quests_NNNNN.json` | une ligne par quête, regroupées par 200 IDs : niveaux, catégorie, répétition, drapeaux, `requires`, départs et objectifs localisés (carte, sous-zone), `unlocks`, `sources` |
| `achievements_NNNNN.json` | une ligne par succès, par 1 000 IDs : niveau, points, objectifs avec `requires`, `sources` |
| `dungeons.json` | entrée localisée, sortie, cartes, `sources` |
| `monsters.json` | monstres demandés par un objectif de quête (farm) : zones et quêtes |
| `_conflicts.json` | une ligne par type, source et guide, avec chaque cas |
| `_report.json` | couverture, prérequis non typés par code, conflits par type, empreintes des fichiers du jeu |

Une source est `{"source", "guide", "at", "role"}` : `at` est le `stable_id.n`
de l'action Ganymède, l'ID d'étape Atlas ou l'ID de fiche de la route
manuelle ; une étape Atlas garde aussi ses `declared_prerequisites`.

## Conflits

| Type | Signification |
|---|---|
| `order_before_prerequisite` | un guide commence une quête avant d'avoir terminé une quête que le jeu exige toujours |
| `declared_prerequisite_not_in_game` | une étape Atlas déclare un prérequis de quête absent de la condition du jeu |
| `location_mismatch` | coordonnées d'un guide Ganymède différentes du fait du jeu (repris du lot 2) |
| `manual_name_unresolved` | nom de la route manuelle sans correspondance unique dans le jeu |
| `id_not_in_game_data` | ID cité par un guide et absent du jeu |
| `game_criterion_unreadable` | condition du jeu mal formée |
| `prerequisite_cycle` | cycle de prérequis obligatoires dans le jeu |

## Résultat

1 976 quêtes, dont 1 383 citées par au moins un guide (Atlas 1 264,
Ganymède 1 099, route manuelle 815) ; 2 775 succès, dont 578 cités ; 187
donjons ; 1 057 monstres de farm (377 sans zone dans le jeu).

Prérequis : 1 197 quêtes entièrement typées, 777 avec au moins un code non
typé (surtout `Ad`, 387, et `Sc`, 196), 2 conditions illisibles. Aucun cycle.

Conflits : 376 `location_mismatch`, 198 `manual_name_unresolved` (143 noms
de succès portés par plusieurs succès, 55 noms absents), 57
`declared_prerequisite_not_in_game`, 22 `order_before_prerequisite`, 2
`game_criterion_unreadable`.

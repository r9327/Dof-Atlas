# Résolution des IDs Ganymède contre les données du jeu

Outil de développement (`tools/ganymede_ids/`) : lot 2/5 de la série Guides 2026
(#566). Il lit les extraits du lot 1 (`data/encyclopedia/guides/ganymede_extracted/`),
sans les modifier, et confronte chaque action aux données du jeu. Il écrit un
fichier par guide dans `data/encyclopedia/guides/ganymede_resolved/`.

## Données du jeu : release Doduda épinglée

La seule source est l'export du client publié par Doduda
(`dofusdude/dofus3-main`, fichiers JSON de la release). La release et le sha256 de
chaque fichier lu sont fixés dans `ganymede_resolved/_game_data.json`. Un fichier
absent ou différent est refusé : l'outil ne résout jamais contre une autre version.

```bash
py -3.13 -m tools.ganymede_ids fetch                    # télécharge la release épinglée (.cache/doduda/<release>/)
py -3.13 -m tools.ganymede_ids resolve                  # rapport, lecture seule
py -3.13 -m tools.ganymede_ids resolve --write          # écrit un fichier par guide + _resolution.json
py -3.13 -m tools.ganymede_ids resolve --game-data DOSSIER --json
```

Pour changer de release : mettre à jour `_game_data.json` (release et sha256),
relancer `fetch` puis `resolve --write`, et relire les écarts du rapport.

## Statut par action

Chaque catégorie a l'un de trois statuts, jamais un autre :

| Statut | Contenu |
|---|---|
| `resolved` | un seul ID (ou une valeur) et `basis` : la ligne du jeu qui le prouve |
| `ambiguous` | `candidates` triés (20 au plus, `candidate_count` au-delà) |
| `unknown` | `reason`, tirée d'une liste fermée |

Les libellés (`label`) viennent du fichier `fr.json` du jeu. Aucun texte rédigé
de Ganymède n'est stocké.

## Règles de résolution

Rien n'est deviné : seules des égalités exactes d'IDs sont utilisées.

- **Quête.** Un ID du lot 1 doit exister dans `quests.json`. Pour une quête
  Ganymède que le lot 1 a laissée `ambiguous` ou `absent`, les objets et
  monstres cités dans ses blocs (tous guides confondus) sont cherchés dans les
  objectifs des quêtes du jeu. La quête est résolue seulement si une seule quête
  les cite, et qu'aucun autre numéro Ganymède n'y est déjà rattaché.
- **PNJ.** Seulement pour les actions de dialogue (`npc_talk`, `quest_start`,
  `quest_end`, `deliver`) dont la quête est résolue : PNJ de départ de la quête,
  PNJ du dernier objectif, PNJ de l'objectif qui demande l'objet cité, ou PNJ
  unique des objectifs de la quête. S'il en reste plusieurs, on garde celui dont
  l'objectif est posé sur la carte même de l'étape (ID de carte identique). Jamais
  par proximité de coordonnées.
- **Carte.** Le monde Ganymède est comparé au nom des super-zones et zones du jeu
  (accents et casse ignorés ; « Douze » est déclaré comme « Monde des Douze »).
  Résolue si une seule carte extérieure de ce monde occupe la case ; plusieurs
  donnent `ambiguous`. Un départ de quête prend la carte de départ de la quête ;
  un donjon cité porte sa carte d'entrée.
- **Quantité.** Pour un objet ou monstre sans quantité, celle des objectifs de la
  quête résolue qui citent le même ID.
- **Type.** Le type du lot 1 est repris. Un type `unknown` le reste, avec les
  signaux présents (références, coordonnées) ou l'absence de tout signal.

## Contradictions

Chaque fichier liste les écarts entre le guide et le jeu : quête ou référence
absente des données du jeu, quantité différente de celle des objectifs, case de
l'étape de départ différente de la carte de départ de la quête. Le rapport
`_resolution.json` donne les taux par catégorie et par guide, les décisions sur
les quêtes Ganymède ouvertes et les mondes Ganymède sans équivalent dans le jeu.

# Outils

Doctor choisit et lance les contrôles, Graphify montre qui dépend de quoi.
**Présent ≠ exécuté ≠ certifié.** `NOT_RUN`, `STALE`, `UNAVAILABLE`,
`NOT_AVAILABLE` et `EXECUTED_NOT_CERTIFIED` ne sont jamais un PASS.

## Pendant un développement

```powershell
py -3.13 -m tools.atlas_doctor agent plan <chemins> --base-ref HEAD --json --compact --startup
py -3.13 -m tools.atlas_doctor agent check <chemins> --base-ref HEAD --run-tests --json
py -3.13 -m tools.atlas_doctor agent validate <chemins> --base-ref HEAD --json
```

`agent check --run-tests` lance les tests ciblés et, automatiquement s'ils sont
installés, Ruff (Python) et zizmor hors ligne (workflows), sur 16 fichiers au plus.
Leur avis est consultatif et n'efface jamais un test rouge. `--no-oss` les coupe,
`--run-oss` les lance seuls. Un outil absent donne `NOT_AVAILABLE`, sans
installation. `doctor oss --verify-live` vérifie les versions épinglées.

Nouvel outil externe : version et licence vérifiées, tests ciblés, un propriétaire,
aucune dépendance ajoutée à l'app distribuée. Étude des candidats :
`docs/roadmap/GITHUB_OPEN_SOURCE_INTEGRATION_2026-10-31.md`.

## Graphify

Obligatoire avant refactor, suppression, déplacement ou étude de dépendances, sur le
SHA exact. Règles : `GRAPHIFY.md`.

```powershell
py -3.13 -m tools.atlas_doctor graph --rebuild --open
py -3.13 -m tools.atlas_doctor explain --view graph <chemins> --json
```

## Sans PC : commandes en commentaire de PR

Commande seule dans le commentaire, PR ouverte (Draft compris), rôle
`OWNER/MEMBER/COLLABORATOR`, jamais depuis un fork. Ajouter le SHA complet évite
d'analyser une autre révision.

| Commande | Effet |
|---|---|
| `/atlas doctor` | tests ciblés jugés sûrs, jamais de FULL |
| `/atlas doctor-plan <SHA> <chemins>` | plan et règles à lire, 1 à 16 chemins, `--structural` possible |
| `/atlas doctor-lot <SHA avant> <SHA HEAD>` | tests d'un lot récent : 1 à 20 commits, 1 à 16 fichiers, sans suppression |
| `/atlas graphify` | graphe du SHA |
| `/atlas tools`, `audit`, `ponytail`, `oss` | diagnostics légers |
| `/atlas bench quick`, `runtime`, `memory`, `preload`, `8`, `full` | mesures; `full` est très long |

Lire l'artefact du run (gardé 7 jours) et vérifier trois choses : son
`candidate_sha`, le HEAD actuel de la PR et le job `freshness` réussi. Une
différence = `STALE`. Le SHA affiché par l'événement est celui de `main`, pas celui
analysé. `FULL_REQUIRED` veut dire que les tests ciblés ne suffisent pas.

Pour `doctor-plan` : lire le plan compact, puis `agent_rules.before_edit.txt`.
`REVIEW`, `BLOCKED` ou reçu manquant : reprendre la lecture complète.

## Dérive d'une PR

Avant chaque lot sur une PR qui vise `main`, depuis un checkout de confiance :

```powershell
py -3.13 -m tools.ci_pr_audit --drift-repo r9327/Dof-Atlas --pr-number <N> --report artifacts/pr_drift/report.json --summary artifacts/pr_drift/summary.md
```

- `UP_TO_DATE` : continuer. `SYNC_RECOMMENDED` : intégrer `main` bientôt.
- `REVIEW_REQUIRED` : réconcilier les chemins partagés d'abord.
- `CONFLICT`, `UNKNOWN`, `STALE` : résoudre ou relancer.

Intégrer `main` dans la branche avec `git merge --no-ff origin/main`, jamais
l'inverse, sans push forcé ni `ours`/`theirs` global.

## Interface

```powershell
py -3.13 -m tools.atlas_doctor ui guides --select <scénario> --mode verify --json
```

Scénarios : `guides-success`, `guides-lanyel`, `guide-quests`, `achievement-detail`,
`validator-smoke`. Qt
hors écran, vrais composants, progression dans un dossier temporaire. Les modes
`capture` et `inspect` enregistrent sans valider. Non couvert : signaux du jeu, EXE
installé, autres pages.

## Performance

```powershell
py -3.13 -m tools.atlas_doctor perf --files-only
py -3.13 -m tools.atlas_doctor perf --app
py -3.13 -m tools.atlas_doctor perf --deep --cycles 2 --diagnose-guide <guide>
```

- `--app` : toutes les pages, RAM et CPU. `--deep` : chaque guide jouable.
- Comparer seulement même machine, mêmes données, même scénario, plusieurs passages.
- Un passage profilé ne sert jamais de temps de référence.
- La RAM ne se répartit pas par module, et un écart au retour à l'accueil ne prouve
  pas une fuite.
- Huit processus Atlas ne sont pas huit comptes Dofus.

La campagne complète (`atlas-doctor-complete-benchmark.yml`) est volontaire, jamais
sur une PR ordinaire. DPI, FPS réels, PC faible et vrais clients Dofus demandent un
essai sur PC.

## Contrôle DEEP

`py -3.13 -m tools.atlas_doctor verify --gate deep --base-ref origin/main` : mutation,
pannes simulées et cycle de vie long. Lancé à la main par le propriétaire avant de
certifier une phase, ou après un changement de sauvegarde, démarrage ou tâches de fond.

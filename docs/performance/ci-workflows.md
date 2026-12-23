# Carte des workflows CI (#618)

Au départ : 41 workflows, 9 199 lignes de YAML, dont 1 091 de Python écrit dans le
YAML.
`python -m tools.ci_workflows check` échoue si un workflow manque ici, si un
workflow cité n'existe plus, ou si un workflow vise un test, un script, un module
ou un chemin inexistant. Il tourne au début de la CI de chaque PR.

Coût : passages réussis sur PR du 01 au 22/12/2026 et durée médiane d'un passage,
attente comprise. « appelé » : lancé par un autre workflow, compté avec lui.

## Certification et protections

| Workflow | Déclencheur | Rôle | Coût | Proposition |
|---|---|---|---|---|
| `phase-certification.yml` | PR Ready, `main` | Choix des jobs, certificat, Merge Gate, CI Verdict | 91 × 15,9 min | Garder, sortir le Python et les scripts du YAML |
| `delivery-guard.yml` | PR | Contrat de livraison | 692 × 0,5 min | Garder |
| `scoped-pr-ci.yml` | PR Draft, `main` | Retour rapide en Draft, dérive des branches | 444 × 1,1 min | Garder |
| `pr-failure-report.yml` | après chaque workflow de PR | Un commentaire par PR rouge, avec la vraie cause (#628) | nouveau, moins de 1 min | Garder |
| `auto-merge.yml` | après chaque validation, manuel (simulation) | Fusion automatique, une PR à la fois (#661) | désactivé | Garder |
| `static-debt.yml` | PR Draft (code), appelé sur PR Ready | Cliquet Ruff, Vulture, Pyright, règles Atlas | 66 × 1,6 min | Garder |
| `doctor-certification.yml` | appelé | Tests adaptés au risque, parcours utilisateur | appelé | Garder |
| `doctor-ui.yml` | appelé | Scénarios Qt choisis par impact | appelé | Garder |
| `app-ci.yml` | appelé, après `main` | Suite complète et cycle de vie après fusion | 53 après fusion | Garder |
| `graphify-map.yml` | appelé | Graphe exact du dépôt | appelé | Garder, sortir 168 lignes de Python |

## Distribution

| Workflow | Déclencheur | Rôle | Coût | Proposition |
|---|---|---|---|---|
| `atlas-windows-distribution.yml` | appelé, manuel (synchro vers l'app) | Contrats de packaging ; EXE et publication à la demande (#624) | environ 25 min pour publier | Garder, sortir 206 lignes de Python |
| `atlas-public-release-smoke.yml` | après publication | Installe et démarre la version publiée | 53 après fusion | Garder |

## Contrats courts

| Workflow | Déclencheur | Rôle | Coût | Proposition |
|---|---|---|---|---|
| `contracts.yml` | appelé | Index IA et hooks, imports des providers, architecture, parité JSON, signature ; contrats des commandes à la demande | appelé | Garder |

## Preuves Qt ciblées

`focused-qt.yml` réunit les sept anciens workflows, un job par suite. Son premier job
lit les suites touchées par la PR dans `tools/atlas_doctor_lib/focused_qt_routes.json`
(`tools/ci_focused_qt.py`). Les listes de chemins, les étapes et les machines sont
celles d'avant. Les choisir par impact reste à étudier : 59 des 79 modules nommés ici
ne le sont par aucun autre workflow.

| Workflow | Déclencheur | Rôle | Coût | Proposition |
|---|---|---|---|---|
| `focused-qt.yml` | PR (guides, Ganymède, Organizer, Craft, launcher) | Tests Qt, Windows et captures de la partie touchée | 1,0 à 5,5 min selon la suite | Garder |

## Mesures

| Workflow | Déclencheur | Rôle | Coût | Proposition |
|---|---|---|---|---|
| `atlas-doctor-complete-benchmark.yml` | appelé, manuel | Campagne complète | appelé | Fusionner dans `benchmarks`, sortir 148 lignes de Python |
| `atlas-short-full-app.yml` | appelé, PR | Parcours court de tous les menus | 56 × 3,3 min | Fusionner dans `benchmarks` |
| `atlas-exhaustive-benchmark.yml` | appelé, PR | Tous les guides, RAM et CPU | 14 × 3,2 min | Fusionner dans `benchmarks` |
| `doctor-runtime-perf.yml` | appelé | Performance de Doctor | appelé | Fusionner dans `benchmarks` |
| `phase8-memory-benchmark.yml` | appelé | Budgets de RAM | appelé | Fusionner dans `benchmarks` |
| `phase8-preload-benchmark.yml` | appelé | Budgets de préchargement | appelé | Fusionner dans `benchmarks` |
| `guides-final-phase8-memory.yml` | PR (Craft) | Relance `phase8-memory-benchmark.yml` | 19 × 2,6 min | Fusionner dans `benchmarks` |

## À la demande

| Workflow | Déclencheur | Rôle | Coût | Proposition |
|---|---|---|---|---|
| `atlas-doctor-on-demand.yml` | commentaire, manuel | Diagnostic Doctor sur une PR | démarre à chaque commentaire | Fusionner dans `on-demand` |
| `atlas-tools-on-demand.yml` | commentaire, manuel | Outils et benchmarks bornés | démarre à chaque commentaire | Fusionner dans `on-demand` |

## Workflows supprimés

`doctor-full-scope-graphify` relançait `graphify-map.yml` sur des chemins que Doctor
envoie déjà à ce même contrôle : le graphe était construit deux fois sur une PR Ready.
Son seul chemin en plus, `tests/test_atlas_doctor_full_scope.py`, est dans
`ci_routes.json`.

Sept preuves Qt, regroupées dans `focused-qt.yml` : `guides-363-phase0`,
`guides-focused-proof`, `ganymede-real-shell-screenshot`, `organizer-focused-qt`,
`organizer-mirror-windows-stress`, `craft-focused-qt` et
`launcher-repo-update-contract`. La capture Ganymède est dans
`tests/capture_ganymede_shell.py`.

Six contrats courts, regroupés dans `contracts.yml` avec les mêmes étapes :
`ai-context-ci`, `encyclopedia-provider-import`, `graphify-targeted-ci`,
`json-focused-data-contract`, `signature-report` et
`atlas-tools-on-demand-contracts`. Doctor choisit toujours chaque contrat à part ;
`Contracts / Verdict` échoue si un contrat choisi n'a pas réussi. Les contrats des commandes à la demande passent par ce choix :
obligatoires sur une PR Ready, ils ne tournent plus sur un brouillon.

Les deux workflows du PC enregistré, `deep-validation` et `guide-ultime-v5-ui`
(#622), jamais lancés en décembre. Tout tourne maintenant sur les machines de
GitHub : `tools.atlas_meta_integrity` refuse un workflow sur un PC enregistré. Le
runner des guides reste lancé par `app-ci`. La validation longue se lance avec
`python -m tools.atlas_integrity deep`.

Six autres (#620) : `dev-ui-final-validation`,
`dev-ui-visual-capture`, `guides-cawotte-live-diagnostic`, `feature_scoped_proof`,
`documentalist_cross_repo_e2e` et `holding_atlas_updater_e2e`. Leurs tests restent
dans la suite complète et dans les domaines du certificat. Les captures Dev UI et
le diagnostic Cawotte se lancent à la main, avec `tools.dev_ui_snapshot` et
`tests/test_atlas_guide_live_cawotte_probe.py`. Les deux échanges réels avec
Atlas-Holding ne sont plus joués ; seuls restent les tests des paquets de données.

## Cible validée le 22/12/2026

De 41 à 15 workflows : les onze gardés ci-dessus, `contracts` et `focused-qt` (faits), puis
`benchmarks` et `on-demand`. Il en reste 22. Les noms des contrôles obligatoires
sur `main` (`Public PR / Safe Validation` et `Certification Policy / Merge Gate`)
ne changent pas.

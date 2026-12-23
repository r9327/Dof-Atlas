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
| `static-debt.yml` | PR Draft (code), appelé sur PR Ready | Cliquet Ruff, Vulture, Pyright, règles Atlas | 66 × 1,6 min | Garder |
| `doctor-certification.yml` | appelé | Tests adaptés au risque, parcours utilisateur | appelé | Garder |
| `doctor-ui.yml` | appelé | Scénarios Qt choisis par impact | appelé | Garder |
| `app-ci.yml` | appelé, après `main` | Suite complète et cycle de vie après fusion | 53 après fusion | Garder |
| `graphify-map.yml` | appelé | Graphe exact du dépôt | appelé | Garder, sortir 168 lignes de Python |
| `doctor-full-scope-graphify.yml` | PR (Doctor) | Relance `graphify-map.yml` sans rien ajouter | 34 × 3,1 min | Fusionner dans `graphify-map.yml` |

## Distribution

| Workflow | Déclencheur | Rôle | Coût | Proposition |
|---|---|---|---|---|
| `atlas-windows-distribution.yml` | appelé, manuel (synchro vers l'app) | Contrats de packaging ; EXE et publication à la demande (#624) | environ 25 min pour publier | Garder, sortir 206 lignes de Python |
| `atlas-public-release-smoke.yml` | après publication | Installe et démarre la version publiée | 53 après fusion | Garder |

## Contrats courts

| Workflow | Déclencheur | Rôle | Coût | Proposition |
|---|---|---|---|---|
| `ai-context-ci.yml` | appelé | Index IA et hooks Git | appelé | Fusionner dans `contracts` |
| `encyclopedia-provider-import.yml` | appelé | Imports des providers sans effet de bord | appelé | Fusionner dans `contracts` |
| `graphify-targeted-ci.yml` | appelé | Contrats d'architecture | appelé | Fusionner dans `contracts` |
| `json-focused-data-contract.yml` | appelé | Parité des données JSON | appelé | Fusionner dans `contracts` |
| `signature-report.yml` | appelé | Signature du commit, informatif | appelé | Fusionner dans `contracts` |
| `atlas-tools-on-demand-contracts.yml` | PR (outils) | Contrats des commandes à la demande | 139 × 1,5 min | Fusionner dans `contracts` |

## Preuves Qt ciblées

Ces sept workflows choisissent leurs tests par une liste de chemins écrite à la
main, alors que Doctor UI et le certificat les choisissent par impact. 59 des 79
modules de tests qu'ils nomment ne sont nommés par aucun autre workflow :
à comparer avec la sélection par impact avant de fusionner, pour ne rien perdre.

| Workflow | Déclencheur | Rôle | Coût | Proposition |
|---|---|---|---|---|
| `guides-363-phase0.yml` | PR (guides) | Import et lecture des guides | 302 × 2,1 min | Fusionner dans `focused-qt` |
| `guides-focused-proof.yml` | PR (guides) | Tests Qt des guides et captures | 116 × 5,5 min | Fusionner dans `focused-qt` |
| `ganymede-real-shell-screenshot.yml` | PR (Ganymède) | Capture de la vue Ganymède | 100 × 1,9 min | Fusionner dans `focused-qt`, sortir 232 lignes de Python |
| `organizer-focused-qt.yml` | PR (Organizer) | Tests Qt de l'Organizer | 58 × 1,9 min | Fusionner dans `focused-qt` |
| `organizer-mirror-windows-stress.yml` | PR (Organizer) | Miroir sous Windows réel | 26 × 1,9 min | Fusionner dans `focused-qt` |
| `craft-focused-qt.yml` | PR (Craft) | Tests Qt du Craft | 19 × 1,6 min | Fusionner dans `focused-qt` |
| `launcher-repo-update-contract.yml` | PR (launcher) | Mise à jour du launcher | 7 × 1,0 min | Fusionner dans `focused-qt` |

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

De 41 à 15 workflows : les onze gardés ci-dessus, plus `contracts`, `focused-qt`,
`benchmarks` et `on-demand`. Il en reste 34. Les noms des contrôles obligatoires
sur `main` (`Public PR / Safe Validation` et `Certification Policy / Merge Gate`)
ne changent pas.

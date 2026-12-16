# V4-28 — Guides Rush & Succès

Contrat source : #494. Base d'observation : `65462e5e163a132003e0dee0772be39caac8a836`. Dépendances : V4-24 #527, V4-25 #528, V4-26 #492. État : préparation, NOT_RUN.

## Points d'entrée candidats
- `app/modules/encyclopedia/services/guide_route_planner.py`
- `app/modules/encyclopedia/services/guide_shared_route_contract.py`
- `app/modules/encyclopedia/services/guide_ultime_generated_service.py`
- `app/modules/encyclopedia/views/guide_ultime_generated_view.py`

## Stratégie de réalisation
Identifier les entrées/sorties des deux générateurs existants au SHA intégrant #458/#462. Conserver ordre, prérequis, identités d'étape, résultats et stratégie métier; ne pas régénérer les itinéraires sans nécessité. Séparer moteur, adaptateurs et UI seulement si les contrats et consommateurs le permettent; réutiliser les propriétaires et le runtime commun.

## Vérification ciblée
```powershell
py -3.13 -X utf8 -m tools.atlas_doctor agent plan app/modules/encyclopedia/services/guide_route_planner.py app/modules/encyclopedia/services/guide_shared_route_contract.py app/modules/encyclopedia/services/guide_ultime_generated_service.py --structural --base-ref origin/main --json --compact --startup
py -3.13 -m unittest tests.test_guide_route_planner tests.test_guide_shared_route_contract tests.test_guide_ultime_final_coverage_catalog tests.test_guide_routes_dev
```
Fixtures déterministes, sorties comparées et couverture des générateurs distincte; pas de nouveau parcours ni de modification métier.

Revalider HEAD, dépendances, chemins, consommateurs et règles avant édition ; ajuster le lot au plan Doctor réel et Graphify exact-SHA. Les tests sont des candidats non exécutés. Garder Draft, comportement existant, données et contrats ; ni fonctionnalité nouvelle ni certification implicite. Le contrat #494 demeure l'autorité ; pas de registre d'état parallèle.

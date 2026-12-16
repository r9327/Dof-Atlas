# V4-24 — Guides Core

Contrat source : #490. Base d'observation : `65462e5e163a132003e0dee0772be39caac8a836`. Dépendances : V4-18 #520, V4-20 #523, V4-21 #524, V4-22 #525. État : préparation, NOT_RUN.

## Points d'entrée candidats
- `app/modules/encyclopedia/providers/guide_provider.py`
- `app/modules/encyclopedia/services/guide_shared_route_contract.py`
- `app/modules/encyclopedia/services/guide_route_planner.py`
- `app/modules/encyclopedia/models/guide.py`

## Stratégie de réalisation
Inventorier les types de guides, leurs données, adaptateurs et contrats de route actuels. Distinguer provider, moteur et consommateur sans nouveau moteur; conserver sources canoniques, IDs d'étape, données et résultats. Identifier les chevauchements avec #458/#462 au SHA intégré avant modification. Ne pas recalculer ni réécrire les guides. V4-25 possède runtime, V4-26 UI, V4-27/28 adaptateurs spécifiques.

## Vérification ciblée
```powershell
py -3.13 -X utf8 -m tools.atlas_doctor agent plan app/modules/encyclopedia/providers/guide_provider.py app/modules/encyclopedia/services/guide_shared_route_contract.py app/modules/encyclopedia/services/guide_route_planner.py --structural --base-ref origin/main --json --compact --startup
py -3.13 -m unittest tests.test_guide_shared_route_contract tests.test_guide_route_planner tests.test_guide_ultime_stable_progress_keys tests.test_guide_catalog_step_index
```
Fixtures comparatives de routes, IDs stables, contrats de source et imports; preuve que les consommateurs existants restent compatibles.

Revalider HEAD, dépendances, chemins, consommateurs et règles avant édition ; ajuster le lot au plan Doctor réel et Graphify exact-SHA. Les tests sont des candidats non exécutés. Garder Draft, comportement existant, données et contrats ; ni fonctionnalité nouvelle ni certification implicite. Le contrat #490 demeure l'autorité ; pas de registre d'état parallèle.

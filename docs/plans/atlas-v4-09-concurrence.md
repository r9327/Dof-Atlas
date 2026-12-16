# V4-09 — CPU, workers et concurrence

Contrat source : #474. Base d'observation : `65462e5e163a132003e0dee0772be39caac8a836`. Dépendances : V4-04 #506, V4-07 #509, V4-08 #473. État : préparation, NOT_RUN.

## Points d'entrée candidats
- `app/background_work.py`
- `app/preload.py`
- `app/startup_cache_domain_worker.py`
- `main.py`

## Stratégie de réalisation
Identifier les workers par propriétaire, durée de vie et source du déclenchement; mesurer avant de modifier. Prioriser travail visible, annulation des demandes dépassées, limitation de concurrence et livraison déterministe du résultat. Préserver les frontières des hooks Windows et de capture; pas de pool universel spéculatif. Ne pas traiter les optimisations de démarrage final (V4-33) ni la RAM finale (V4-32) ici. Mesurer CPU repos et gel Qt, comparer après chaque correction.

## Vérification ciblée
```powershell
py -3.13 -X utf8 -m tools.atlas_doctor agent plan app/background_work.py app/preload.py app/startup_cache_domain_worker.py --structural --base-ref origin/main --json --compact --startup
py -3.13 -m unittest tests.test_startup_preloader tests.test_atlas_window_runtime_cleanup tests.test_encyclopedia_cold_worker_release tests.test_runtime_hook_lifecycle
```
OPTV-016/036; stress, stop/restart, callbacks obsolètes, CPU et latences mesurés; zéro gel >100 ms cible finale.

Revalider HEAD, dépendances, chemins, consommateurs et règles avant édition ; ajuster le lot au plan Doctor réel et Graphify exact-SHA. Les tests sont des candidats non exécutés. Garder Draft, comportement existant, données et contrats ; ni fonctionnalité nouvelle ni certification implicite. Le contrat #474 demeure l'autorité ; pas de registre d'état parallèle.

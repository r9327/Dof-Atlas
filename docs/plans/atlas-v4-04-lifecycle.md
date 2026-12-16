# V4-04 — Module Lifecycle

Contrat source : #469. Base d'observation : `65462e5e163a132003e0dee0772be39caac8a836`. Dépendances : V4-03 (#468). État : préparation, NOT_RUN.

## Points d'entrée vérifiés dans l'arbre
- `main.py`
- `app/preload.py`
- `app/background_work.py`
- `app/modules/encyclopedia/views/encyclopedia_page.py`

## Stratégie de réalisation
Le shell utilise déjà ensure_page_loaded, page_ready_for_navigation, prepare_for_navigation, release_reconstructible_page et _hibernate_world_scan_on_home. Formaliser les états résident/chaud/actif du contrat mémoire actuel. Faire du cycle existant un point canonique, sans second gestionnaire; empêcher callback obsolète et libération en pleine I/O. Respecter l'état léger carte et les pages à durée de vie particulière Organizer/Almanax. Distinguer release_runtime du nettoyage de wrappers Qt; ne pas forcer GC pour masquer une fuite. Mesurer par module lors de chaque extraction.

## Vérification ciblée
```powershell
py -3.13 -X utf8 -m tools.atlas_doctor agent plan main.py app/preload.py app/background_work.py --structural --base-ref origin/main --json --compact --startup
py -3.13 -m unittest tests.test_atlas_window_runtime_cleanup tests.test_atlas_lifecycle_soak tests.test_phase8_lifecycle_extended_contract tests.test_world_scan_async_loading
```
Cycles navigation 10/20/50, arrêt/annulation, signaux, widgets et workers, comparaison RAM arbre/latence. OPTV-007, contributeur 033/036.

Les chemins et tests sont des candidats issus de l'inventaire Git, non un reçu Doctor ni une preuve de couverture. Revalider HEAD, dépendances, consommateurs et règles avant édition ; ajuster le lot au plan réel, utiliser Graphify exact-SHA pour toute opération structurelle. Les tests ne sont pas exécutés à ce stade. Garder Draft, comportement existant, données et contrats ; ni fonctionnalité nouvelle ni certification implicite. Le contrat #469 demeure l'autorité ; pas de registre d'état parallèle.

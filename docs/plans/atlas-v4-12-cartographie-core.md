# V4-12 — Cartographie Core

Contrat source : #477. Base d'observation : `65462e5e163a132003e0dee0772be39caac8a836`. Dépendances : V4-05 #507, V4-08 #510, V4-09 #511. État : préparation, NOT_RUN.

## Points d'entrée candidats
- `app/cartography/world_db.py`
- `app/cartography/world_service.py`
- `app/cartography/map_asset_loader.py`
- `app/cartography/scan_status_service.py`
- `app/core/map_coordinates.py`

## Stratégie de réalisation
Tracer le propriétaire canonique de la DB, des coordonnées et des assets; exposer uniquement les contrats nécessaires au panneau. Préserver transactions, lecture seule et récupération sécurisée, règles de trajet et identité des cartes. Ne pas modifier le format de stockage sans migration et preuve; aucune duplication de base ou de service. V4-13 consomme ces interfaces; SQL partagé V4-19. Graphify et consommateurs dynamiques avant tout déplacement.

## Vérification ciblée
```powershell
py -3.13 -X utf8 -m tools.atlas_doctor agent plan app/cartography/world_db.py app/cartography/world_service.py app/cartography/map_asset_loader.py --structural --base-ref origin/main --json --compact --startup
py -3.13 -m unittest tests.test_core_map_coordinates tests.test_cartography_asset_readonly_fallback tests.test_cartography_recovery_security tests.test_world_scan_async_loading
```
Intégrité/lecture seule/erreurs, résultat de coordonnées et carte identique, aucune dépendance Qt inutile dans la frontière retenue.

Revalider HEAD, dépendances, chemins, consommateurs et règles avant édition ; ajuster le lot au plan Doctor réel et Graphify exact-SHA. Les tests sont des candidats non exécutés. Garder Draft, comportement existant, données et contrats ; ni fonctionnalité nouvelle ni certification implicite. Le contrat #477 demeure l'autorité ; pas de registre d'état parallèle.

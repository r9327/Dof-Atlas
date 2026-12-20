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

## Réalisation (base `bb226d4d51e4`)
Propriétaires réels : `app/cartography/world_db.py` (seul propriétaire de la base `world_scan`, migrations, transactions, lecture seule et récupération), `world_service.py` (façade utilisée par `app/ui/world_scan_panel.py`), `map_view_manifest.py` (import du manifeste), `scan_status_service.py` (statuts de carte), `map_asset_loader.py` (chemins et pixmaps), `app/core/map_coordinates.py` (coordonnées, déjà sans Qt). Aucune duplication de base ou de service ; rien n'est déplacé.

- **Dépendance Qt inutile retirée de la frontière Core** : `scan_status_service` et `map_asset_loader` importaient PySide6 au chargement, alors que seuls le dessin (`get_status_color`, `ensure_placeholder_asset`, `load_map_pixmap`) en a besoin. Qt est désormais importé dans ces trois fonctions. `STATUS_COLORS` garde les mêmes couleurs, sous forme de chaînes hexadécimales (aucun consommateur externe) ; `get_status_color` renvoie toujours un `QColor`.
- Routes, données, format de stockage, migrations, transactions et identité des cartes inchangés. SQL partagé : V4-19. Interfaces consommées par V4-13 inchangées.

## Preuves (Linux offscreen)
- `tests/test_cartography_core_boundary.py` : importer `app.cartography`, `world_db`, `world_service`, `scan_status_service` et `resolve_asset_path` ne charge aucun module PySide6 (échoue sans la correction) ; couleurs et alpha de chaque statut identiques à la base.
- `test_core_map_coordinates`, `test_cartography_asset_readonly_fallback`, `test_cartography_recovery_security`, `test_world_scan_async_loading` : OK. Placeholder dessiné et pixmap 1400×880 vérifiés sur un répertoire temporaire.

## Limites
Aucun gain mesuré revendiqué : la page Cartographie charge Qt de toute façon ; le bénéfice est une frontière Core testable sans Qt. Pas de recette manuelle dans le contrat #477.

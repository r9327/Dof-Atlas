# V4-13 — Cartographie UI

Contrat source : #478. Base d'observation : `65462e5e163a132003e0dee0772be39caac8a836`. Dépendances : V4-12 #477. État : préparation, NOT_RUN.

## Points d'entrée candidats
- `app/ui/world_scan_panel.py`
- `app/cartography/world_service.py`
- `app/cartography/map_asset_loader.py`
- `main.py`

## Stratégie de réalisation
Réutiliser create_world_scan_page, export_lightweight_navigation_state et restauration existante. Conserver zoom, historique, carte et génération I/O; ne pas détruire le récepteur pendant le signal de fin. Adapter lancement isolé au service cartographie V4-12, sans deuxième UI ni cache images. Vérifier la réouverture après Home et le cas navigation pendant le chargement. Les workers partagés restent chez V4-09.

## Vérification ciblée
```powershell
py -3.13 -X utf8 -m tools.atlas_doctor agent plan app/ui/world_scan_panel.py app/cartography/world_service.py app/cartography/map_asset_loader.py --structural --base-ref origin/main --json --compact --startup
py -3.13 -m unittest tests.test_world_scan_async_loading tests.test_pyside_shell tests.test_phase8_lifecycle_extended_contract
```
OPTV-015/034/036 : capture/scénario UI, état restauré, annulation et libération, temps de première carte utile et RAM.

Revalider HEAD, dépendances, chemins, consommateurs et règles avant édition ; ajuster le lot au plan Doctor réel et Graphify exact-SHA. Les tests sont des candidats non exécutés. Garder Draft, comportement existant, données et contrats ; ni fonctionnalité nouvelle ni certification implicite. Le contrat #478 demeure l'autorité ; pas de registre d'état parallèle.

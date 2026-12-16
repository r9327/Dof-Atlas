# V4-26 — Guides UI

Contrat source : #492. Base d'observation : `65462e5e163a132003e0dee0772be39caac8a836`. Dépendances : V4-25 #528. État : préparation, NOT_RUN.

## Points d'entrée candidats
- `app/modules/encyclopedia/views/guides_view.py`
- `app/modules/encyclopedia/views/shared_manual_guide_view.py`
- `app/modules/encyclopedia/views/guide_catalog_view.py`
- `app/ui/components.py`

## Stratégie de réalisation
Séparer le montage de la vue du runtime V4-25, réutiliser les widgets, le thème Unity et les composants partagés de #365. Préserver entêtes, onglets, images, états d'étape, sélection personnage et navigation actuels; aucune refonte visuelle ni nouvelle interaction. Contrôler les signaux et la destruction de widgets à chaque retour.

## Vérification ciblée
```powershell
py -3.13 -X utf8 -m tools.atlas_doctor agent plan app/modules/encyclopedia/views/guides_view.py app/modules/encyclopedia/views/shared_manual_guide_view.py app/modules/encyclopedia/views/guide_catalog_view.py --structural --base-ref origin/main --json --compact --startup
py -3.13 -m unittest tests.test_guide_catalog_view tests.test_shared_manual_guide_view tests.test_guide_continuous_route_panel tests.test_guide_imported_manual_runtime_ui
```
Captures/scénarios existants, navigation, resize, progression identique et cycle de vie intégré/isolé.

Revalider HEAD, dépendances, chemins, consommateurs et règles avant édition ; ajuster le lot au plan Doctor réel et Graphify exact-SHA. Les tests sont des candidats non exécutés. Garder Draft, comportement existant, données et contrats ; ni fonctionnalité nouvelle ni certification implicite. Le contrat #492 demeure l'autorité ; pas de registre d'état parallèle.

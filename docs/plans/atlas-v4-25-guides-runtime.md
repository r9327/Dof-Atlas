# V4-25 — Guides Runtime

Contrat source : #491. Base d'observation : `65462e5e163a132003e0dee0772be39caac8a836`. Dépendances : V4-24 #490. État : préparation, NOT_RUN.

## Points d'entrée candidats
- `app/modules/encyclopedia/services/guide_continuous_navigation.py`
- `app/modules/encyclopedia/services/guide_ultime_manual_runtime_core.py`
- `app/modules/encyclopedia/services/guide_progress_service.py`

## Stratégie de réalisation
Isoler les responsabilités d'activation, navigation, suivi et annulation via les contrats existants de V4-04 et V4-20. Préserver identité stable des étapes et reprise par personnage. Ne modifier #464 ni ses fichiers concurrents avant fusion/coordination explicite; réévaluer son diff intégré. Éviter duplications du runtime manuel/importé sans preuve d'équivalence.

## Vérification ciblée
```powershell
py -3.13 -X utf8 -m tools.atlas_doctor agent plan app/modules/encyclopedia/services/guide_continuous_navigation.py app/modules/encyclopedia/services/guide_ultime_manual_runtime_core.py app/modules/encyclopedia/services/guide_progress_service.py --structural --base-ref origin/main --json --compact --startup
py -3.13 -m unittest tests.test_guide_continuous_navigation tests.test_guide_ultime_stable_progress_keys tests.test_guide_progress_persistence tests.test_guide_imported_manual_runtime_service
```
Tests reprise, navigation, annulation et cohérence interinstances; parcours interactif existant en recette Windows.

Revalider HEAD, dépendances, chemins, consommateurs et règles avant édition ; ajuster le lot au plan Doctor réel et Graphify exact-SHA. Les tests sont des candidats non exécutés. Garder Draft, comportement existant, données et contrats ; ni fonctionnalité nouvelle ni certification implicite. Le contrat #491 demeure l'autorité ; pas de registre d'état parallèle.

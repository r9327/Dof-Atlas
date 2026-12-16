# V4-20 — Progression partagée

Contrat source : #486. Base d'observation : `65462e5e163a132003e0dee0772be39caac8a836`. Dépendances : V4-18 (PR #520), V4-19 (PR #521). Préparation / NOT_RUN.

## Points d'entrée candidats
- `app/core/json_store.py`
- `app/core/progress_coordinator.py`
- `app/modules/encyclopedia/services/quest_progress_service.py`
- `app/modules/encyclopedia/services/guide_progress_service.py`
- `app/modules/encyclopedia/services/serialized_achievement_progress_service.py`

## Stratégie de réalisation
Cartographier les mutations et consommateurs, conserver l'identité stable et le protocole lock/reload/mutate/atomic write/publish/unlock. Réutiliser la persistance canonique sans duplication et conserver toutes les données et formats.

## Vérification ciblée
```powershell
py -3.13 -X utf8 -m tools.atlas_doctor agent plan app/core/json_store.py app/core/progress_coordinator.py app/modules/encyclopedia/services/quest_progress_service.py app/modules/encyclopedia/services/guide_progress_service.py app/modules/encyclopedia/services/serialized_achievement_progress_service.py --structural --base-ref origin/main --json --compact --startup
py -3.13 -m unittest tests.test_progress_concurrent_instances tests.test_progress_cross_surface_reload tests.test_progress_interprocess_locking tests.test_achievement_progress_concurrent_instances tests.test_guide_progress_persistence
```

Tests candidats, non exécutés. Revalider HEAD, dépendances, chemins, consommateurs et règles avant édition ; plan Doctor réel et Graphify exact-SHA obligatoires pour le structurel. Préserver données, comportement, UI Unity, `character:<id>`, offline et budgets #366. Contrat #486 = autorité ; aucune nouvelle fonctionnalité, aucun registre concurrent. Draft jusqu'aux preuves et à la certification requises.

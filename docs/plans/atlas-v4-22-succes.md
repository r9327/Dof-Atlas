# V4-22 — Succès

Contrat source : #488. Base d'observation : `65462e5e163a132003e0dee0772be39caac8a836`. Dépendances : V4-18 (PR #520), V4-19 (PR #521), V4-20 (PR #522). Préparation / NOT_RUN.

## Points d'entrée candidats
- `app/modules/encyclopedia/providers/achievement_provider.py`
- `app/modules/encyclopedia/views/achievements_view.py`
- `app/modules/encyclopedia/widgets/achievement_detail_widget.py`

## Stratégie de réalisation
Isoler montage, catégories, recherche et détail Succès sans changer récompenses, données ou validation. Garder les fournisseurs compacts, le chargement à la demande et les liens Quêtes/Guides.

## Vérification ciblée
```powershell
py -3.13 -X utf8 -m tools.atlas_doctor agent plan app/modules/encyclopedia/providers/achievement_provider.py app/modules/encyclopedia/views/achievements_view.py app/modules/encyclopedia/widgets/achievement_detail_widget.py --structural --base-ref origin/main --json --compact --startup
py -3.13 -m unittest tests.test_achievements_view tests.test_achievement_provider_lazy_rewards tests.test_success_async_detail_runtime tests.test_achievement_progress_logic
```

Tests candidats, non exécutés. Revalider HEAD, dépendances, chemins, consommateurs et règles avant édition ; plan Doctor réel et Graphify exact-SHA obligatoires pour le structurel. Préserver données, comportement, UI Unity, `character:<id>`, offline et budgets #366. Contrat #488 = autorité ; aucune nouvelle fonctionnalité, aucun registre concurrent. Draft jusqu'aux preuves et à la certification requises.

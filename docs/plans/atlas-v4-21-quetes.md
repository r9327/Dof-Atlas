# V4-21 — Quêtes

Contrat source : #487. Base d'observation : `65462e5e163a132003e0dee0772be39caac8a836`. Dépendances : V4-18 (PR #520), V4-19 (PR #521), V4-20 (PR #523). Préparation / NOT_RUN.

## Points d'entrée candidats
- `app/pages/lazy_quests_page.py`
- `app/modules/encyclopedia/providers/quest_provider.py`
- `app/modules/encyclopedia/widgets/quest_detail_view.py`

## Stratégie de réalisation
Distinguer catalogue compact et détails, séparer montage/navigation du shell sans modifier contenu, identités ni logique de progression. Préserver la recherche, les caches et liens externes au module.

## Vérification ciblée
```powershell
py -3.13 -X utf8 -m tools.atlas_doctor agent plan app/pages/lazy_quests_page.py app/modules/encyclopedia/providers/quest_provider.py app/modules/encyclopedia/widgets/quest_detail_view.py --structural --base-ref origin/main --json --compact --startup
py -3.13 -m unittest tests.test_lazy_quests_page_performance tests.test_quest_detail_view tests.test_quest_detail_navigation tests.test_quest_source_boundaries
```

Tests candidats, non exécutés. Revalider HEAD, dépendances, chemins, consommateurs et règles avant édition ; plan Doctor réel et Graphify exact-SHA obligatoires pour le structurel. Préserver données, comportement, UI Unity, `character:<id>`, offline et budgets #366. Contrat #487 = autorité ; aucune nouvelle fonctionnalité, aucun registre concurrent. Draft jusqu'aux preuves et à la certification requises.

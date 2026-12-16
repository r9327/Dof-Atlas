# V4-18 — Encyclopédie Core

Contrat source : #483. Base d'observation : `65462e5e163a132003e0dee0772be39caac8a836`. Dépendances : V4-05 (PR #507), V4-08 (PR #510), V4-17 (PR #519). Préparation / NOT_RUN.

## Points d'entrée candidats
- `app/modules/encyclopedia/views/encyclopedia_page.py`
- `app/modules/encyclopedia/providers/quest_provider.py`
- `app/modules/encyclopedia/providers/achievement_provider.py`
- `app/modules/encyclopedia/providers/guide_provider.py`

## Stratégie de réalisation
Distinguer le shell de composition et les fournisseurs effectivement partagés. Préserver les frontières lazy/compact, les états liés au preload et les contrats de détail; extraire uniquement les consommateurs confirmés, sans toucher à la logique de parcours.

## Vérification ciblée
```powershell
py -3.13 -X utf8 -m tools.atlas_doctor agent plan app/modules/encyclopedia/views/encyclopedia_page.py app/modules/encyclopedia/providers/quest_provider.py app/modules/encyclopedia/providers/achievement_provider.py app/modules/encyclopedia/providers/guide_provider.py --structural --base-ref origin/main --json --compact --startup
py -3.13 -m unittest tests.test_encyclopedia_provider_lazy_boundary tests.test_encyclopedia_tab_demand_loading tests.test_encyclopedia_page
```

Tests candidats, non exécutés. Revalider HEAD, dépendances, chemins, consommateurs et règles avant édition ; plan Doctor réel et Graphify exact-SHA obligatoires pour le structurel. Préserver données, comportement, UI Unity, `character:<id>`, offline et budgets #366. Contrat #483 = autorité ; aucune nouvelle fonctionnalité, aucun registre concurrent. Draft jusqu'aux preuves et à la certification requises.

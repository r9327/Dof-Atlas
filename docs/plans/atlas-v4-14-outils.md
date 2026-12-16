# V4-14 — Outils

Contrat source : #479. Base d'observation : `65462e5e163a132003e0dee0772be39caac8a836`. Dépendances : V4-11 (PR #513), V4-13 (PR #515). Préparation / NOT_RUN.

## Points d'entrée candidats
- `main.py`
- `app/pages/craft_page.py`
- `app/ui/world_scan_panel.py`

## Stratégie de réalisation
Inventorier les entrées Outils réellement câblées et distinguer modules fonctionnels et placeholders. Isoler les points d'entrée sans réimplémenter Crafts/Cartographie; préserver les services existants et ne pas réintroduire Zaap supprimé d'Organizer. Vérifier les routes de navigation.

## Vérification ciblée
```powershell
py -3.13 -X utf8 -m tools.atlas_doctor agent plan main.py app/pages/craft_page.py app/ui/world_scan_panel.py --structural --base-ref origin/main --json --compact --startup
py -3.13 -m unittest tests.test_pyside_shell tests.test_craft_minimal_lazy tests.test_world_scan_async_loading
```

Tests candidats, non exécutés. Revalider HEAD, dépendances, chemins, consommateurs et règles avant édition ; plan Doctor réel et Graphify exact-SHA obligatoires pour le structurel. Préserver données, comportement, UI Unity, `character:<id>`, offline et budgets #366. Contrat #479 = autorité ; aucune nouvelle fonctionnalité, aucun registre concurrent. Draft jusqu'aux preuves et à la certification requises.

# V4-15 — Bestiaire Core

Contrat source : #480. Base d'observation : `65462e5e163a132003e0dee0772be39caac8a836`. Dépendances : V4-05 (PR #507), V4-08 (PR #510), V4-09 (PR #511). Préparation / NOT_RUN.

## Points d'entrée candidats
- `app/modules/encyclopedia/views/encyclopedia_page.py`
- `app/core/entity_identity.py`
- `local_dofus_data/compatibility_adapter.py`

## Stratégie de réalisation
Localiser d'abord les capacités Bestiaire réellement présentes et leurs propriétaires. Les noms de providers dédiés n'ont pas été confirmés; ne pas en inventer. Extraire uniquement données/recherche/filtres existants et contrat d'identité partagé, sans fonctionnalité de bestiaire nouvelle. OPTV-004/005.

## Vérification ciblée
```powershell
py -3.13 -X utf8 -m tools.atlas_doctor agent plan app/modules/encyclopedia/views/encyclopedia_page.py app/core/entity_identity.py local_dofus_data/compatibility_adapter.py --structural --base-ref origin/main --json --compact --startup
py -3.13 -m unittest tests.test_entity_link_roles tests.test_encyclopedia_page tests.test_data_store
```

Tests candidats, non exécutés. Revalider HEAD, dépendances, chemins, consommateurs et règles avant édition ; plan Doctor réel et Graphify exact-SHA obligatoires pour le structurel. Préserver données, comportement, UI Unity, `character:<id>`, offline et budgets #366. Contrat #480 = autorité ; aucune nouvelle fonctionnalité, aucun registre concurrent. Draft jusqu'aux preuves et à la certification requises.

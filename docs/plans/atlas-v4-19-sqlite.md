# V4-19 — SQLite, index et caches

Contrat source : #485. Base d'observation : `65462e5e163a132003e0dee0772be39caac8a836`. Dépendances : V4-01 (PR #503), V4-18 (PR #520). Préparation / NOT_RUN.

## Points d'entrée candidats
- `local_dofus_data/data_store.py`
- `local_dofus_data/repositories.py`
- `local_dofus_data/migrations.py`
- `app/local_data_cache.py`

## Stratégie de réalisation
Mesurer SQL et mémoire sur données représentatives, examiner plans, transactions, cache et invalidation avant tout changement. Ne pas introduire Redis/pool spéculatif; documenter OPTV-008/010/017/024/025 et preuve OPTV-035. Préserver schémas et migration, aucune purge de données.

## Vérification ciblée
```powershell
py -3.13 -X utf8 -m tools.atlas_doctor agent plan local_dofus_data/data_store.py local_dofus_data/repositories.py local_dofus_data/migrations.py app/local_data_cache.py --structural --base-ref origin/main --json --compact --startup
py -3.13 -m unittest tests.test_data_store tests.test_data_store_migrations tests.test_data_store_backup tests.test_craft_compatibility_adapter
```

Tests candidats, non exécutés. Revalider HEAD, dépendances, chemins, consommateurs et règles avant édition ; plan Doctor réel et Graphify exact-SHA obligatoires pour le structurel. Préserver données, comportement, UI Unity, `character:<id>`, offline et budgets #366. Contrat #485 = autorité ; aucune nouvelle fonctionnalité, aucun registre concurrent. Draft jusqu'aux preuves et à la certification requises.

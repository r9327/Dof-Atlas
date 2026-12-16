# V4-19 — SQLite, index et caches

Contrat source : #485. Base d'observation : `65462e5e163a132003e0dee0772be39caac8a836`. Dépendances : V4-01 #503, V4-18 #483. État : préparation, NOT_RUN.

## Points d'entrée candidats
- `local_dofus_data/data_store.py`
- `local_dofus_data/repositories.py`
- `local_dofus_data/schema.py`
- `local_dofus_data/migrations.py`
- `app/local_data_cache.py`

## Stratégie de réalisation
Mesurer N+1, SELECT *, plans EXPLAIN QUERY PLAN, connexions, invalidation et volume chargé sur fixtures représentatives. Identifier le propriétaire de chaque index/cache; réutiliser DB et repositories, aucun second store. Limiter les corrections aux coûts prouvés, vérifier les migrations, transactions, sauvegarde/restauration et concurrence. Ne pas changer les IDs ni données utilisateur. Rattacher les preuves OPTV-008/010/017/024/025/035 au contrat maître; appliquer A/B même environnement.

## Vérification ciblée
```powershell
py -3.13 -X utf8 -m tools.atlas_doctor agent plan local_dofus_data/data_store.py local_dofus_data/repositories.py local_dofus_data/schema.py --structural --base-ref origin/main --json --compact --startup
py -3.13 -m unittest tests.test_data_store tests.test_data_store_migrations tests.test_data_store_backup tests.test_repositories tests.test_local_data_cache_lazy_import
```
Plans et comptage requêtes avant/après, intégrité DB, tests migrations/transactions, RSS et latences; pas de gain revendiqué sans répétitions.

Revalider HEAD, dépendances, chemins, consommateurs et règles avant édition ; ajuster le lot au plan Doctor réel et Graphify exact-SHA. Les tests sont des candidats non exécutés. Garder Draft, comportement existant, données et contrats ; ni fonctionnalité nouvelle ni certification implicite. Le contrat #485 demeure l'autorité ; pas de registre d'état parallèle.

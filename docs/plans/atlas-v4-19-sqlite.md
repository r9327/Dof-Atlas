# V4-19 — SQLite, index et caches

Contrat source : #485. Base d'observation : `65462e5e163a132003e0dee0772be39caac8a836`. Dépendances : V4-01 (PR #503, fusionnée), V4-18 (PR #520, fusionnée). Base de réalisation : `origin/main` `421c4d9b5c5a4d5019a13c6347399aeadef9689d`.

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

Revalider HEAD, dépendances, chemins, consommateurs et règles avant édition ; plan Doctor réel et Graphify exact-SHA obligatoires pour le structurel. Préserver données, comportement, UI Unity, `character:<id>`, offline et budgets #366. Contrat #485 = autorité ; aucune nouvelle fonctionnalité, aucun registre concurrent. Draft jusqu'aux preuves et à la certification requises.

## Inventaire (ATV4-191)
- **Stockage** : `DataStore` (`local_dofus_data/data_store.py`) ouvre **une** connexion `sqlite3` par instance, paresseuse, `journal_mode=WAL`, `synchronous=NORMAL`, `busy_timeout=10 s`, `foreign_keys=ON`. `initialize()` rejoue `CREATE_TABLES_SQL` (tout en `IF NOT EXISTS`) puis les migrations versionnées.
- **Lecture** : repositories de `local_dofus_data/repositories.py` (23 requêtes `SELECT *`, toutes bornées par `LIMIT` ou par clé), chaque constructeur appelle `store.initialize()`.
- **Consommateurs de la recette par objet** : `CompatibilityAdapter._legacy_recipe` → `RecipeRepository.get_by_result_item` ; `CompatibilityAdapter.build_craft_list` → `RecipeRepository.build_shopping_list` → `get_ingredients_for_item` → `get_by_result_item` + `recipe_ingredients`. Façade publique : `app/local_data_cache.py` (`get_recipe*`, `build_craft_list`).
- **Caches** : `app/local_data_cache.py` délègue à l'adaptateur partagé (`get_adapter()` / `release_adapter()`), sans cache applicatif supplémentaire ; aucune invalidation nouvelle n'est introduite.
- Aucune base réelle `data/local/dofus_data.sqlite` n'est disponible sur la machine d'audit : les mesures utilisent un jeu synthétique représentatif (ci-dessous).

## Mesures (ATV4-192 / ATV4-193)
Machine : conteneur Linux de session, Python 3.13.18, SQLite 3.53.1. Jeu : 8 000 recettes × 6 ingrédients, 300 recherches `get_by_result_item` sur des objets tirés au hasard (graine fixe), médiane de 7 passes ; liste de courses de 40 objets. A/B sur la **même** machine, même fichier, seul l'index basculé (l'index est supprimé *après* construction du repository, puisque son constructeur appelle `initialize()`). Deux exécutions concordantes par variante.

| Variante | Plan `result_ankama_id=? OR result_item_id=?` | 300 recherches (médiane) | `build_shopping_list` 40 objets | Taille DB | Pic Python (tracemalloc) |
|---|---|---|---|---|---|
| `main` (sans `idx_recipes_result_item`) | `SCAN recipes` | 64,0–64,8 ms | 10,0–11,0 ms | 4 580 Kio | 149 Kio |
| Lot (avec index) | `MULTI-INDEX OR` → `sqlite_autoindex_recipes_1` + `idx_recipes_result_item` | 2,03–2,06 ms | 1,68–1,69 ms | 4 672 Kio | 149 Kio |

Coût de l'index : +92 Kio pour 8 000 recettes, aucun surcoût mémoire Python mesuré. Ces chiffres sont des micro-mesures SQL ; ils ne certifient aucun budget V3 (clic, onglet, froid).

Autres plans vérifiés, sans correction nécessaire :
- `items WHERE ankama_id=? OR id=?` → `MULTI-INDEX OR` (déjà indexé) ;
- `recipe_ingredients WHERE recipe_id=? ORDER BY id` → index automatique + B-tree temporaire pour le tri, sur ≤ 6–8 lignes : coût négligeable.

## Audit OPTV
- **OPTV-008 (N+1)** : `build_shopping_list` fait 2 requêtes par objet. Avec l'index, 40 objets coûtent 1,7 ms ; un regroupement ne se justifie pas par la mesure. `DataStore.upsert_entity` relit `PRAGMA table_info` et ouvre une transaction par ligne : outil d'import hors-ligne, hors chemin utilisateur, non modifié.
- **OPTV-010 (cache Redis)** : sans objet pour une application de bureau hors-ligne ; SQLite local + adaptateur partagé. Aucun service ajouté.
- **OPTV-017 (index)** : un seul manque prouvé, `recipes(result_item_id)`. Corrigé par `idx_recipes_result_item` (voir Réalisation).
- **OPTV-024 (colonnes utiles)** : les `SELECT *` alimentent `_decode_json_fields` et des dictionnaires complets consommés par l'adaptateur legacy ; les restreindre changerait des contrats sans gain mesuré. Conservés.
- **OPTV-025 (pool de connexions)** : une connexion par `DataStore`, en WAL. Un pool serait spéculatif pour un processus mono-utilisateur. Non introduit.
- **OPTV-035 (audit SQL)** : couvert par les mesures et les plans ci-dessus ; un seul accès corrigé, sur preuve.

## Réalisation
- `local_dofus_data/schema.py` : ajout de `CREATE INDEX IF NOT EXISTS idx_recipes_result_item ON recipes(result_item_id);` à côté de `idx_recipes_result`. Comme `CREATE_TABLES_SQL` est rejoué à chaque `initialize()`, les bases existantes reçoivent l'index à la prochaine ouverture, sans changement de `SCHEMA_VERSION`, sans migration ni purge. Schémas de tables et contrats de lecture inchangés.
- `tests/test_data_store_query_plans.py` (propriété : `.ai/scopes/dofus_data.yaml`) : vérifie que le plan de recherche n'est plus un `SCAN recipes` et qu'une base existante sans l'index le reçoit à la réinitialisation. Les deux tests échouent sans la ligne de schéma.

## Preuves
- Tests ciblés : `tests.test_data_store`, `tests.test_data_store_migrations`, `tests.test_data_store_backup`, `tests.test_craft_compatibility_adapter`, `tests.test_data_store_query_plans` : 10 tests OK. Les 41 modules de test qui importent `local_dofus_data` ou les repositories de recettes : 390 tests OK.
- Contre-preuve : `tests.test_data_store_query_plans` sans la ligne de schéma → 2 échecs.
- Intégrité / transactions : aucune écriture modifiée ; `CREATE INDEX IF NOT EXISTS` est idempotent et exécuté dans la transaction de `initialize()`.

## Limites
- Mesures sur jeu synthétique ; la base réelle n'était pas disponible. Le gain dépend du nombre de recettes et du chemin (lookup par `result_item_id` quand `result_ankama_id` ne correspond pas).
- Le benchmark `phase8-preload-benchmark` mesure le préchargement des modules et ne couvre pas ce chemin SQL : son résultat est rapporté tel quel dans la PR, sans gain revendiqué.
- `atlas_integrity full` (PowerShell) n'est pas exécutable dans l'environnement Linux : NOT_RUN localement, couvert par la CI.

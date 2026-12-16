# V4-05 — Atlas Core minimal

Contrat source : #470. Base d'observation : `65462e5e163a132003e0dee0772be39caac8a836`. Dépendances : V4-03 #505, V4-04 #506. État : préparation, NOT_RUN.

## Points d'entrée candidats
- `app/core/character_identity.py`
- `app/core/json_store.py`
- `app/core/progress_coordinator.py`
- `app/storage.py`
- `app/services/character_order_service.py`

## Stratégie de réalisation
Recenser les services déjà canoniques et les imports réellement partagés. Distinguer identité, persistence, coordination de progression et API consommées par Qt; ne pas déplacer les services spécifiques sous core. Ne créer un contrat qu'au premier consommateur concret et éviter facade/wrapper spéculatif. Préserver la clé character:<id>, l'ordre d'affichage indépendant et les formats disque. V4-20 sera propriétaire des mutations métier progression; V4-19 des optimisations SQL. Si les consommateurs existants suffisent, documenter la frontière plutôt qu'inventer une couche.

## Vérification ciblée
```powershell
py -3.13 -X utf8 -m tools.atlas_doctor agent plan app/core/character_identity.py app/core/json_store.py app/core/progress_coordinator.py --structural --base-ref origin/main --json --compact --startup
py -3.13 -m unittest tests.test_json_store tests.test_character_shell tests.test_quest_progress_batch_contract
```
Tests identité, concurrence/JSON, réordonnancement, imports et compatibilité. Graphify avant/après, aucune régression des services. OPTV-019, contribue 032/039.

Revalider HEAD, dépendances, chemins, consommateurs et règles avant édition ; ajuster le lot au plan Doctor réel et Graphify exact-SHA. Les tests sont des candidats non exécutés. Garder Draft, comportement existant, données et contrats ; ni fonctionnalité nouvelle ni certification implicite. Le contrat #470 demeure l'autorité ; pas de registre d'état parallèle.

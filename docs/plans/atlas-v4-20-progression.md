# V4-20 — Progression partagée

Contrat source : #486. Base d'observation : `65462e5e163a132003e0dee0772be39caac8a836`. Dépendances : V4-18 (PR #520, fusionnée), V4-19 (PR #521, fusionnée). Base de réalisation : `origin/main` `8e3855fae8b1b8e54c50c8e50df9474020da3122`.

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

Revalider HEAD, dépendances, chemins, consommateurs et règles avant édition ; plan Doctor réel et Graphify exact-SHA obligatoires pour le structurel. Préserver données, comportement, UI Unity, `character:<id>`, offline et budgets #366. Contrat #486 = autorité ; aucune nouvelle fonctionnalité, aucun registre concurrent. Draft jusqu'aux preuves et à la certification requises.

## Inventaire (ATV4-201)
- **Coordinateur** : `app/core/progress_coordinator.py`. `coordinator_for(path)` fournit un registre unique par fichier. `InterProcessResourceLock` est réentrant (verrou thread + verrou OS sur `<fichier>.lock`) ; une génération locale au processus sert à la fraîcheur. `CoordinatedProgressReader` porte la relecture paresseuse, le refus d'une sauvegarde périmée (`_require_current_snapshot_locked`) et l'écriture validée (`_persist_progress_snapshot_locked`).
- **Écrivains runtime** (un par fichier) : `QuestProgressService` (`quest_progress.json`), `GuideProgressService` et `AchievementProgressService` (`serialized_achievement_progress_service.py`, qui hérite de `LegacyAchievementProgressService` pour la logique de domaine). Les helpers non coordonnés `set_quest_done` / `set_quest_item_done` de `app/quest_catalog.py` ne servent qu'aux fixtures de test ; `tests/test_project_guardrails.py` les interdit déjà dans l'UI.
- **Protocole existant** : lock → reload (`load_*` ou `_replace_snapshot_locked`) → mutation → écriture atomique (`write_json_atomic` / `save_quest_progress`) → publication (`mark_changed`) → unlock. L'identité `character:<id>` est imposée par `require_character_key` et `validate_progress_character_keys`.
- **Constat** : l'étape de commit (écriture validée + publication de génération) était recopiée trois fois, sous trois noms : `QuestProgressService._write_locked` ; `GuideProgressService._save_unlocked` suivi d'un `_accept_snapshot_locked(changed=True)` sur 4 sites ; `AchievementProgressService.save` en ligne. Rien n'empêchait un nouveau chemin d'écrire sans publier, ou de publier sans écrire.

## Réalisation (ATV4-202)
- `CoordinatedProgressReader._commit_progress_locked(writer)` devient l'**unique propriétaire** du commit : valider, écrire atomiquement, puis publier exactement une génération. En cas d'échec, rien n'est publié et la prochaine lecture recharge.
- Les trois services lui passent leur écrivain : Quêtes via `_write_locked`, Guides via `_commit_locked` (remplace `_save_unlocked` et les 4 paires recopiées), Succès via `save`. Format JSON, chemins, API publiques, verrouillage et `character:<id>` sont inchangés.
- Garde-fou : `tests/test_project_guardrails.py` exige `_commit_progress_locked(` dans chaque service et interdit `_accept_snapshot_locked(changed=True)` ou `_persist_progress_snapshot_locked(` en direct. La publication n'existe qu'une fois, dans le coordinateur.

## Audit OPTV
- **OPTV-014 (interface optimiste)** : sans objet sous sa forme web. Une mutation est une écriture locale atomique et synchrone, sans aller-retour réseau à masquer. Mesure A/B sur la même machine (Python 3.13, médiane de 41 mutations), lot / main : Quêtes 3,45–3,50 / 3,45–3,48 ms, sur un fichier de 336 Kio (8 personnages × 2 000 quêtes) ; Guides 0,40–0,43 / 0,47–0,48 ms ; Succès 0,40–0,43 / 0,44–0,47 ms. Nettement sous le budget clic de 50 ms ; une UI optimiste ajouterait un état divergent sans gain. Aucune optimisation n'est revendiquée : le refactor est neutre.

## Preuves (ATV4-203)
- `tests/test_progress_single_commit_owner.py` (propriété : `.ai/scopes/persistence_identity.yaml`) couvre 7 mutations typées des 3 services. Une mutation qui change l'état fait 1 commit et publie 1 génération ; un no-op ne fait ni commit ni publication ; une écriture en échec ne publie rien et ne laisse rien sur disque. **21 erreurs sans le refactor**, OK avec.
- Le garde-fou `test_progress_services_share_freshness_coordinator` échoue sans le refactor et passe avec.
- `tests/test_guide_continuous_navigation.py` (rattaché à `encyclopedia_guide`) espionne désormais `_commit_progress_locked` : une seule écriture atomique multi-personnages, et aucune persistance partielle en cas d'échec.
- **Concurrence et corruption** : `test_progress_concurrent_instances`, `test_progress_interprocess_locking` (deux processus, timeout borné, détenteur planté), `test_achievement_progress_concurrent_instances`, `test_guide_progress_persistence`.
- **Synchronisation intermodules** : `test_progress_cross_surface_reload`.
- **Migration et réordonnancement des personnages** : `test_character_identity_invariants` (réordonnancement, déplacement de slot, migration legacy sans perte et idempotente), `test_character_binding_coordination`, `test_network_character_slot_resolver`.
- Suites ciblées et critères d'acceptation : 90 tests OK. Les 73 modules qui importent les services de progression ou le coordinateur : 1 098 tests OK (1 skip préexistant).

## Limites
- `atlas_integrity full` (PowerShell) n'est pas exécutable sous Linux : NOT_RUN localement, couvert par la CI.
- La recette manuelle Windows / DOFUS reste regroupée en fin de V4 (#502 / #539).

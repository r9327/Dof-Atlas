# Audit des tests 2/3 : mutation des modules critiques

Sous-issue #599 de #589, après la mesure (#596). Même état de `main` (`5f786052`),
Linux, Python 3.13, sans affichage. Aucun code de l'app ni aucun test existant n'a
changé : les modifications vivent en mémoire ou dans des copies séparées du dépôt.

> Photo du 22/12, avant correction. Les tests de la bascule Ganymede et du contrôle de
> chemin ont été réécrits depuis (#605) ; `registre.md` donne leur état à jour.

## Méthode

1. On modifie une instruction de l'app (un « mutant » : comparaison inversée,
   constante décalée, appel retiré, résultat remplacé par `None`…), puis on relance
   les tests qui exécutent cette ligne. Un test qui échoue **détecte** le mutant.
2. Jusqu'à 6 mutants par fonction, plus un complément pour viser 10 par test.
   21 495 mutants étaient possibles, dont 3 919 sur des lignes qu'aucun test n'exécute.
3. **Seconde vérification** des 165 tests sans détection : fichier réellement modifié
   dans une copie, processus neuf, tous les mutants des lignes exécutées, y compris la
   suppression de chaque garde et de chaque clause. Elle a blanchi 78 tests.

- **Survivant** : tous les tests qui exécutent la ligne ont tourné, aucun n'a réagi.
  Certains survivants sont équivalents (le comportement ne change pas) : le taux de
  détection est donc une borne basse sur les mutants tranchés.
- **Indécis** : un test au moins n'a pas pu être essayé, faute de temps (120 s par
  fichier de test). Ce n'est pas un défaut prouvé.
- **Muet** : aucun mutant détecté après la seconde vérification, alors que tout ce que
  le test vise était ouvert à la mutation.

## Constats

1. **82 % des mutants tranchés sont détectés.** Quêtes (92 %) et progression (91 %)
   sont les mieux protégées ; la mise à jour (71 %) et la capture réseau (76 %) le
   sont le moins.
2. **14 tests muets sur 2 625**, dont 11 dans `test_ganymede_cutover.py`. Relus un à un :
   - **8 réussissent pour une autre raison que celle de leur nom.** Cinq utilisent le
     statut `TRUSTED_SOURCE_CUTOVER`, inconnu du code (qui attend
     `TRUSTED_SOURCE_STEPS`) : ils sont refusés avant le contrôle annoncé
     (`trusted_source_*` et `manifest_status_must_match_payload_status`). Trois
     modifient le contenu sans refaire son empreinte : c'est elle qui refuse
     (`every_step_must_have_verified_actions`, `every_step_must_have_exact_source_order`,
     `no_activation_from_unplayable_source_preview`).
   - **1 ne distingue pas le motif** : `test_rejects_path_traversal` passe encore si
     le contrôle de chemin est retiré, car le fichier visé n'existe pas.
   - **4 vérifient un refus protégé par plusieurs barrières** (sans manifeste, sans
     signature, hors du dossier) : scénario valable, mais aucune barrière n'est prouvée.
   - **1 est légitime** : `new_manual_key_does_not_depend_on_fallback_index` compare
     deux appels entre eux, ce que ces mutants ne savent pas casser.
3. **La bascule Ganymede est mal gardée par ses tests.** Dans
   `guide_ganymede_cutover.py`, on a retiré un par un ses contrôles, clauses et appels :
   85 suppressions sur 130 passent inaperçues auprès des 55 tests Ganymede de moins de
   2 s qui exécutent ce fichier. Quatre contrôles (ordre des étapes, actions vides,
   libellé vide, statut du contenu) retirés **ensemble** laissent les 204 tests
   Ganymede au vert. Le code est correct aujourd'hui ; une régression ne se verrait pas.
4. **19 fonctions sont exécutées sans qu'aucun mutant soit détecté** (tableau ci-dessous),
   dont `_segment_to_card` et `_merge_segment` (guides), `existing_route_path`
   (sauvegardes) et `forget_session` (progression).

## Suite : les 27 survivants des Guides

Les tests ajoutés par #607 laissaient passer 27 erreurs volontaires sur 204. Relues une à une :

- **9 étaient de vrais trous, comblés** (#609) : clé de fiche à quatre étapes, copie des lignes
  à la fusion, bloc image sans chemin, source absente à la création des récompenses, noms de
  succès ambigus (3), textes français absents, fermeture des sources.
- **12 ne changent aucun résultat** : garde ou valeur de secours doublée par la suite du code, ou
  situation impossible (route vide déjà écartée, champs toujours créés). Fonctions :
  `selected_order_quest_ids`, `active_route_card`, `_merge_segment` (2), `_segment_to_card` (2),
  `_achievement_provider_signature` (3), `resolve_achievement`, `get_by_id`,
  `_load_from_compact_subprocess`.
- **2 révèlent un défaut de l'app** : `_compact_detail_raw`, voir « À corriger » dans `registre.md`.
- **2 sont sur un chemin que l'app n'emprunte pas** : `_merge_segment` avec `finalize` et `consume`.
- **2 sont des réglages** sans effet sur le résultat : lecture sur disque des sources, délai de 90 s.

## Limites

- Services, fournisseurs et données seulement ; pages, vues et composants exclus.
- Sous Linux : les branches Windows et la capture réelle sont NOT_RUN.
- 1 427 mutants et 73 tests restent indécis, surtout dans les guides, dont les tests
  rechargent le catalogue complet.
- Un test non muet n'est pas forcément bon : il détecte au moins une erreur, pas toutes.
- L'essai clause par clause de la bascule Ganymede exclut les tests de plus de 2 s.

## Refaire la mesure

Sous Linux, après `runner` et `report` (voir `mesure.md`), avec des copies du dépôt :

```
python -m tools.test_audit.mutation --per-function 6 --minimum 10 --budget 120 --checkout ../copie
python -m tools.test_audit.confirm --checkout ../copie
python -m tools.test_audit.confirm --retry-silent --checkout ../copie
python -m tools.test_audit.mutation_report
```

## Tableaux

<!-- TEST_MUTATION_TABLES_START -->
| Domaine | Mutants retenus | Détectés | Survivants | Indécis | Taux de détection |
|---|---:|---:|---:|---:|---:|
| progression | 666 | 520 | 52 | 94 | 91 % |
| sauvegardes | 582 | 329 | 59 | 194 | 85 % |
| capture_reseau | 1755 | 1282 | 405 | 68 | 76 % |
| quetes | 728 | 438 | 39 | 251 | 92 % |
| guides | 2721 | 1615 | 286 | 820 | 85 % |
| mise_a_jour | 661 | 472 | 189 | 0 | 71 % |
| **Total** | 7113 | 4656 | 1030 | 1427 | 82 % |

Tests ayant rencontré au moins un mutant : 2625. Détectent : 2538. Muets : 14. Indécis : 73.

### Tests qui ne détectent aucun mutant

| Test | Mutants essayés |
|---|---:|
| `test_data_pack_verify.PackVerifyTests.test_rejects_path_traversal` | 39 |
| `test_ganymede_cutover.GanymedeCutoverTests.test_every_step_must_have_exact_source_order` | 72 |
| `test_ganymede_cutover.GanymedeCutoverTests.test_every_step_must_have_verified_actions` | 72 |
| `test_ganymede_cutover.GanymedeCutoverTests.test_manifest_status_must_match_payload_status` | 39 |
| `test_ganymede_cutover.GanymedeCutoverTests.test_no_activation_from_unplayable_source_preview` | 72 |
| `test_ganymede_cutover.GanymedeCutoverTests.test_trusted_source_candidate_actions_without_manual_verification` | 39 |
| `test_ganymede_cutover.GanymedeCutoverTests.test_trusted_source_empty_candidates_still_rejected` | 39 |
| `test_ganymede_cutover.GanymedeCutoverTests.test_trusted_source_label_cannot_bypass_canonical_certification` | 39 |
| `test_ganymede_cutover.GanymedeCutoverTests.test_trusted_source_rejects_mixed_empty_candidate_labels` | 39 |
| `test_ganymede_cutover.GanymedeCutoverTests.test_unsigned_complete_guide_cannot_cut_over` | 65 |
| `test_ganymede_cutover.GanymedeCutoverTests.test_untrusted_manifest_cannot_leave_guide_directory` | 17 |
| `test_ganymede_cutover.GanymedeCutoverTests.test_without_explicit_cutover_manifest_always_keep_legacy` | 20 |
| `test_ganymede_source_cutovers.SourceCutoverTests.test_no_manifest_no_cutover` | 15 |
| `test_guide_ultime_stable_progress_keys.GuideUltimeStableProgressKeyTests.test_new_manual_key_does_not_depend_on_fallback_index` | 13 |

### Fonctions exécutées sans aucune détection

| Domaine | Fichier | Fonction | Survivants |
|---|---|---|---:|
| capture_reseau | `app/network/capture_helper.py` | `_safe_handles` | 6 |
| capture_reseau | `app/network/character_runtime_decoder.py` | `_signed_int64` | 6 |
| capture_reseau | `app/network/deobfs_audit.py` | `DeobfuscationEvidenceValidation.to_dict` | 3 |
| capture_reseau | `app/network/diagnostics.py` | `NetworkDebugGate.count` | 3 |
| capture_reseau | `app/network/diagnostics.py` | `network_debug_enabled` | 3 |
| capture_reseau | `app/network/diagnostics.py` | `protocol_payload_summary` | 3 |
| capture_reseau | `app/network/instrumentation.py` | `DiagnosticProtocolMessageDecoder._log_semantic_raw` | 6 |
| capture_reseau | `app/network/protocol_extract.py` | `_hash_named_files` | 6 |
| capture_reseau | `app/network/wire.py` | `ProtobufAnyStreamDecoder._compact` | 3 |
| guides | `app/modules/encyclopedia/providers/memory_bound_guide_provider.py` | `MemoryBoundGuideProvider._load_from_compact_subprocess` | 6 |
| guides | `app/modules/encyclopedia/providers/memory_bound_guide_provider.py` | `_dump_compact_default_guides` | 5 |
| guides | `app/modules/encyclopedia/services/adventure_route_engine.py` | `AdventureRouteEngine._merge_items` | 6 |
| guides | `app/modules/encyclopedia/services/adventure_route_engine.py` | `RouteStep.parallel` | 3 |
| guides | `app/modules/encyclopedia/services/guide_catalog_manual_runtime_service.py` | `GuideCatalogManualRuntimeService._merge_segment` | 6 |
| guides | `app/modules/encyclopedia/services/guide_catalog_manual_runtime_service.py` | `GuideCatalogManualRuntimeService._segment_to_card` | 6 |
| guides | `app/modules/encyclopedia/services/guide_ultime_generated_service.py` | `GuideUltimeGeneratedService.qq_required` | 5 |
| guides | `app/modules/encyclopedia/services/guide_ultime_generated_service.py` | `GuideUltimeGeneratedService.resource_key` | 5 |
| progression | `app/network/progress_bridge.py` | `NetworkProgressBridge.forget_session` | 3 |
| sauvegardes | `app/storage.py` | `existing_route_path` | 4 |
<!-- TEST_MUTATION_TABLES_END -->

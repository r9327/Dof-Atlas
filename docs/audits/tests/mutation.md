# Audit des tests 2/3 : mutation

On casse volontairement une instruction; un test qui échoue la détecte. Photo du
22/12/2026, avant les corrections de #605, #607 et #609.

- 82 % des erreurs tranchées sont détectées : Quêtes 92 %, progression 91 %, capture
  réseau 76 %, mise à jour 71 %.
- Un survivant peut être sans effet réel. « Indécis » n'est pas un défaut prouvé.
- Un test non muet n'est pas forcément bon : il détecte au moins une erreur.
- Pages, vues et code Windows ne sont pas couverts.

Sous Linux, avec des copies du dépôt :

```
python -m tools.test_audit.mutation --per-function 6 --minimum 10 --budget 120 --checkout ../copie
python -m tools.test_audit.confirm --checkout ../copie
python -m tools.test_audit.confirm --retry-silent --checkout ../copie
python -m tools.test_audit.mutation_report
```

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

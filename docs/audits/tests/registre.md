# Audit des tests 3/3 : registre et verdicts

`registry/` donne pour chaque test son verdict, sa preuve, ce qu'il exécute et sa durée.
Doctor s'en sert pour **ajouter ou ordonner** des tests, jamais pour en retirer.

- Une absence de preuve ne justifie pas de supprimer un test.
- « Réécrire » : le test cherche du texte dans le code au lieu de l'exécuter.
- Les jugements relus à la main sont dans `decisions.json` et priment.
- Trous connus : `missing-tests.json`. Code mort probable : [code-mort.md](code-mort.md).

`python -m tools.test_audit.registry status` compare au dépôt; `sync` ajoute les nouveaux
tests et retire les disparus.

## À corriger dans les Guides

`MemoryBoundGuideProvider._compact_detail_raw` garde en mémoire une copie des étapes déjà
converties (environ 0,18 Mo pour `guide_complet`). Retirer aussi `steps` de `part.raw` et
`chapter.raw`, et le vérifier dans `tests/test_guide_runtime_contract.py`.

<!-- TEST_REGISTRY_TABLES_START -->
| Module | Tests | Garder | Fusionner | Réécrire | Supprimer | À mesurer | Preuve défaut | Preuve mutation | Preuve unique | Preuve aucune |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| encyclopedia_achievements | 203 | 202 | 0 | 1 | 0 | 0 | 2 | 42 | 10 | 149 |
| encyclopedia_guide | 1594 | 1574 | 1 | 19 | 0 | 0 | 147 | 969 | 11 | 467 |
| encyclopedia_quests | 136 | 135 | 0 | 1 | 0 | 0 | 2 | 91 | 3 | 40 |
| cartography | 30 | 29 | 0 | 1 | 0 | 0 | 0 | 0 | 6 | 24 |
| character | 42 | 40 | 0 | 2 | 0 | 0 | 0 | 36 | 1 | 5 |
| craft | 62 | 62 | 0 | 0 | 0 | 0 | 15 | 11 | 4 | 32 |
| distribution_launcher | 271 | 269 | 0 | 2 | 0 | 0 | 1 | 255 | 0 | 15 |
| dofus_data | 161 | 161 | 0 | 0 | 0 | 0 | 1 | 83 | 30 | 47 |
| encyclopedia_shell | 60 | 60 | 0 | 0 | 0 | 0 | 0 | 2 | 4 | 54 |
| equipment | 5 | 5 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 5 |
| home | 26 | 26 | 0 | 0 | 0 | 0 | 0 | 4 | 4 | 18 |
| input_hotkeys | 182 | 182 | 0 | 0 | 0 | 0 | 0 | 2 | 4 | 176 |
| macro_runtime | 401 | 399 | 0 | 2 | 0 | 0 | 0 | 24 | 2 | 375 |
| network_capture | 539 | 539 | 0 | 0 | 0 | 0 | 0 | 508 | 1 | 30 |
| organizer | 447 | 445 | 0 | 2 | 0 | 0 | 3 | 60 | 14 | 370 |
| persistence_identity | 102 | 101 | 0 | 1 | 0 | 0 | 0 | 94 | 1 | 7 |
| quality_ci | 2466 | 2410 | 6 | 50 | 0 | 0 | 32 | 91 | 1 | 2342 |
| shared_ui | 436 | 404 | 0 | 32 | 0 | 0 | 12 | 127 | 16 | 281 |
| startup_lifecycle | 131 | 131 | 0 | 0 | 0 | 0 | 2 | 36 | 13 | 80 |
| travel | 8 | 8 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 8 |
| windows_qt_runtime | 29 | 28 | 0 | 1 | 0 | 0 | 0 | 0 | 2 | 27 |
| world_scan | 21 | 21 | 0 | 0 | 0 | 0 | 1 | 0 | 8 | 12 |
| zaap | 5 | 4 | 0 | 1 | 0 | 0 | 0 | 3 | 0 | 2 |
| **Total** | 7357 | 7235 | 7 | 115 | 0 | 0 | 218 | 2438 | 135 | 4566 |

### Tests manquants

Dont 125 fonctions que rien dans l'app ne cite (risques 1 à 4) : vérifiées une à une dans `code-mort.md`.

Fonctions sans protection par niveau de risque : 1 → 62, 2 → 137, 3 → 127, 4 → 385, 5 → 227.

#### Risque 1

| Fichier | Fonction | Constat | Instructions |
|---|---|---|---:|
| `app/modules/encyclopedia/services/adventure_route_adapter.py` | `AdventureRouteAdapter._objective_action` | jamais exécutée | 33 |
| `app/modules/encyclopedia/services/guide_catalog_builder.py` | `GuideCatalogBuilder._merge_existing_dofus` | jamais exécutée | 26 |
| `app/modules/encyclopedia/services/adventure_route_engine.py` | `format_route_step` | jamais exécutée ni citée | 23 |
| `app/modules/encyclopedia/services/guide_catalog_builder.py` | `GuideCatalogBuilder._achievement_quest_groups` | jamais exécutée | 22 |
| `app/modules/encyclopedia/services/guide_catalog_builder.py` | `GuideCatalogBuilder._dofus_guide_payload` | jamais exécutée | 22 |
| `app/modules/encyclopedia/services/guide_quest_view_model.py` | `related_quests` | jamais exécutée ni citée | 22 |
| `app/modules/encyclopedia/services/guide_quest_view_model.py` | `guide_prerequisites` | jamais exécutée | 21 |
| `app/modules/encyclopedia/providers/guide_provider.py` | `GuideProvider._series_from_rows` | jamais exécutée | 15 |
| `app/modules/encyclopedia/services/guide_catalog_builder.py` | `GuideCatalogBuilder.write_audited` | jamais exécutée | 15 |
| `app/modules/encyclopedia/services/guide_quest_view_model.py` | `step_prerequisites` | jamais exécutée ni citée | 14 |
| `app/modules/encyclopedia/providers/guide_provider.py` | `GuideProvider._objectives` | jamais exécutée | 13 |
| `app/modules/encyclopedia/providers/guide_provider.py` | `GuideProvider._activities` | jamais exécutée | 11 |
| `app/modules/encyclopedia/providers/indexed_guide_provider.py` | `IndexedGuideProvider._load` | jamais exécutée | 11 |
| `app/modules/encyclopedia/providers/guide_provider.py` | `GuideProvider._chapters_from_rows` | jamais exécutée | 10 |
| `app/modules/encyclopedia/services/adventure_route_adapter.py` | `AdventureRouteAdapter._location_from_map` | jamais exécutée | 9 |
| `app/modules/encyclopedia/services/guide_quest_view_model.py` | `guide_level_text` | jamais exécutée ni citée | 9 |
| `app/modules/encyclopedia/services/guide_ultime_generated_service.py` | `GuideUltimeGeneratedService.manual_keys_for_card` | jamais exécutée ni citée | 9 |
| `app/modules/encyclopedia/services/quest_hierarchy_service.py` | `QuestHierarchy.neighbors` | jamais exécutée ni citée | 9 |
| `app/modules/encyclopedia/providers/guide_provider.py` | `GuideProvider._parts_from_rows` | jamais exécutée | 8 |
| `app/modules/encyclopedia/services/guide_catalog_builder.py` | `GuideCatalogBuilder._unique_quest_ids` | jamais exécutée | 8 |

#### Risque 2

| Fichier | Fonction | Constat | Instructions |
|---|---|---|---:|
| `app/storage.py` | `dofus_window_from_point` | jamais exécutée | 73 |
| `app/distribution/startup_trace.py` | `_windows_process_tree_rss_snapshot` | jamais exécutée | 59 |
| `app/distribution/file_clone.py` | `_clone_unchanged_cow_impl` | jamais exécutée | 44 |
| `app/network/build_fingerprint.py` | `process_executable_path` | jamais exécutée | 30 |
| `app/network/instrumentation.py` | `InstrumentedNetworkProgressBridge._log_before` | jamais exécutée | 29 |
| `app/network/discovery_probe.py` | `run_discovery_probe` | jamais exécutée | 28 |
| `app/network/build_fingerprint.py` | `ActiveProtocolBuildFingerprintProvider.__call__` | jamais exécutée | 27 |
| `app/network/instrumentation.py` | `InstrumentedNetworkProgressBridge._log_after` | jamais exécutée | 26 |
| `app/storage.py` | `calibrate_zaap_button_from_mouse` | jamais exécutée | 26 |
| `app/network/diagnostic_probe.py` | `run_probe` | jamais exécutée | 24 |
| `app/distribution/self_update.py` | `schedule_launcher_upgrade` | jamais exécutée | 22 |
| `app/network/build_fingerprint.py` | `ActiveProtocolBuildFingerprintProvider._fingerprint_for_files` | jamais exécutée | 22 |
| `app/network/instrumentation.py` | `InstrumentedNetworkProgressBridge._log_quest_batch_after` | jamais exécutée | 20 |
| `app/storage.py` | `tile_label` | jamais exécutée ni citée | 20 |
| `app/distribution/setup.py` | `_wait_for_parent` | jamais exécutée | 19 |
| `app/network/calibrated_mapping_install.py` | `_rollback` | jamais exécutée | 17 |
| `app/network/protocol_extract.py` | `resolve_active_protocol_build` | jamais exécutée | 16 |
| `app/storage.py` | `ZaapWidget.show_favorite_order_menu` | jamais exécutée | 16 |
| `app/network/diagnostics.py` | `protocol_payload_scalar_samples` | jamais exécutée | 14 |
| `app/network/discovery_probe.py` | `_character_names_for_slot` | jamais exécutée | 13 |

#### Risque 3

| Fichier | Fonction | Constat | Instructions |
|---|---|---|---:|
| `app/modules/encyclopedia/views/shared_manual_guide_view.py` | `SharedGuideManualView._render_imported_source_blocks` | jamais exécutée | 67 |
| `app/modules/encyclopedia/views/guides_view.py` | `GuidesView.build_category_section` | jamais exécutée | 50 |
| `app/modules/encyclopedia/views/guides_view.py` | `GuidesView._add_chapter_navigation` | jamais exécutée | 33 |
| `app/modules/encyclopedia/views/guide_ultime_walkthrough_card.py` | `GuideUltimeWalkthroughCard._add_actions_in_causal_order` | jamais exécutée | 30 |
| `app/modules/encyclopedia/views/guides_view.py` | `GuidesView._render_continuous_source_guide` | jamais exécutée | 24 |
| `app/modules/encyclopedia/views/guides_view.py` | `solution_objective_row` | jamais exécutée ni citée | 21 |
| `app/modules/encyclopedia/views/guides_view.py` | `GuideSeriesSummaryRow.__init__` | jamais exécutée | 19 |
| `app/modules/encyclopedia/views/guides_view.py` | `GuidesView.build_progression_column` | jamais exécutée ni citée | 18 |
| `app/modules/encyclopedia/widgets/achievement_detail_widget.py` | `AchievementDetailWidget.__init__.toggle_preparation` | jamais exécutée | 18 |
| `app/modules/encyclopedia/views/guide_ultime_generated_view.py` | `GuideUltimeGeneratedView._render_missing_data` | jamais exécutée | 17 |
| `app/pages/lazy_quests_page.py` | `LazyQuestsPage._collect_search_index` | jamais exécutée | 16 |
| `app/modules/encyclopedia/views/guides_view.py` | `info_row` | jamais exécutée ni citée | 15 |
| `app/pages/_quests_page_impl.py` | `QuestsPage.create_quest_item_row` | jamais exécutée | 14 |
| `app/pages/_quests_page_impl.py` | `QuestsPage.set_owned_item_quantity` | jamais exécutée | 14 |
| `app/pages/_quests_page_impl.py` | `achievement_reward_label` | jamais exécutée | 12 |
| `app/modules/encyclopedia/views/guide_ultime_generated_view.py` | `GuideUltimeGeneratedView.navigate_relative` | jamais exécutée | 11 |
| `app/modules/encyclopedia/views/shared_manual_guide_view.py` | `SharedGuideManualView._open_source_requirement_link` | jamais exécutée | 11 |
| `app/modules/encyclopedia/views/guides_view.py` | `GuidesView.set_continuous_route_characters` | jamais exécutée ni citée | 10 |
| `app/modules/encyclopedia/views/guides_view.py` | `GuidesView.toggle_chapter` | jamais exécutée | 10 |
| `app/modules/encyclopedia/views/guide_ultime_manual_view.py` | `GuideUltimeManualView._refresh_header` | jamais exécutée | 9 |
<!-- TEST_REGISTRY_TABLES_END -->

# Audit des tests 1/3 : mesure

État du 22/12/2026 (`5f786052`), Linux. Les tableaux sont écrits par
`tools.test_audit.report`; ne pas les corriger à la main.

- 94 % des tests durent moins de 0,1 s; 46 tests font 70 % du temps, car ils rechargent
  le catalogue complet.
- 79 % du code de l'app est exécuté. Exécuté ne veut pas dire vérifié.
- « Mêmes lignes qu'un autre » = candidat doublon, pas doublon prouvé.
- Windows, capture réelle et Dofus ne sont pas mesurés ici.

```
python -m tools.test_audit.runner --output .ai/runtime/test_audit/timing
python -m tools.test_audit.runner --coverage --output .ai/runtime/test_audit/coverage
python -m tools.test_audit.history collect
python -m tools.test_audit.history classify
python -m tools.test_audit.report
```

## Suivi de la CI (#634)

`python -m tools.test_audit.history trend` compare les dernières PR vertes à
`ci-trend.json` : 0 dans les limites, 1 alerte, 2 non mesuré. `trend --lock` change la
référence; expliquer pourquoi dans la PR.

<!-- TEST_AUDIT_TABLES_START -->
| Module | Tests | Durée (s) | Code exécuté | Fonctions jamais entrées | Tests de texte | Mêmes lignes qu'un autre | Déjà en échec en CI | Défaut réel attrapé |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| encyclopedia_quests | 144 | 16,8 | 86 % | 35 / 328 | 1 | 1 | 5 | 1 |
| encyclopedia_achievements | 199 | 18,4 | 89 % | 24 / 254 | 0 | 9 | 7 | 2 |
| encyclopedia_guide | 1501 | 294,5 | 83 % | 158 / 1322 | 50 | 111 | 233 | 147 |
| cartography | 39 | 0,2 | 57 % | 73 / 152 | 1 | 0 | 0 | 0 |
| character | 42 | 0,4 | 97 % | 3 / 71 | 0 | 2 | 0 | 0 |
| craft | 58 | 0,6 | 84 % | 13 / 80 | 0 | 1 | 16 | 15 |
| distribution_launcher | 261 | 1,7 | 84 % | 10 / 132 | 0 | 13 | 12 | 1 |
| dofus_data | 160 | 1,1 | 54 % | 282 / 649 | 0 | 2 | 4 | 1 |
| encyclopedia_shell | 68 | 1,2 | 78 % | 53 / 248 | 0 | 2 | 1 | 0 |
| equipment | 10 | 0,0 | 94 % | 0 / 19 | 0 | 1 | 0 | 0 |
| home | 36 | 2,6 | 80 % | 8 / 64 | 0 | 2 | 0 | 0 |
| input_hotkeys | 117 | 0,2 | 84 % | 12 / 87 | 0 | 0 | 9 | 0 |
| macro_runtime | 432 | 1,5 | 86 % | 17 / 170 | 2 | 35 | 37 | 0 |
| network_capture | 519 | 5,3 | 76 % | 114 / 565 | 0 | 17 | 1 | 0 |
| organizer | 440 | 4,3 | 85 % | 23 / 214 | 0 | 19 | 109 | 3 |
| persistence_identity | 111 | 1,2 | 80 % | 30 / 177 | 0 | 1 | 0 | 0 |
| quality_ci | 2414 | 240,5 | – | 0 / 0 | 366 | 254 | 119 | 33 |
| shared_ui | 434 | 32,4 | 97 % | 1 / 215 | 33 | 58 | 86 | 12 |
| startup_lifecycle | 134 | 11,2 | 73 % | 19 / 108 | 0 | 11 | 5 | 2 |
| travel | 8 | 0,0 | 72 % | 0 / 5 | 0 | 0 | 0 | 0 |
| windows_qt_runtime | 59 | 0,3 | 59 % | 34 / 64 | 0 | 3 | 1 | 0 |
| world_scan | 15 | 0,1 | 58 % | 32 / 63 | 0 | 1 | 1 | 1 |
| zaap | 12 | 0,0 | 91 % | 0 / 11 | 0 | 0 | 0 | 0 |
| **Total** | 7213 | 634,4 | 79 % | 941 / 4998 | 453 | 543 | 646 | 218 |

### encyclopedia_quests : fichiers les moins protégés

| Fichier | Exécuté | Fonctions jamais entrées |
|---|---:|---|
| `app/pages/_quests_page_impl.py` | 81 % | `QuestsPage.create_quest_item_row`, `QuestsPage.set_owned_item_quantity`, `achievement_reward_label`, `QuestsPage.repeatability_kind`, `QuestsPage.refresh_quest_items_panel` et 12 autres |
| `app/modules/encyclopedia/services/guide_quest_view_model.py` | 84 % | `related_quests`, `guide_prerequisites`, `step_prerequisites`, `_local_preparation_label`, `guide_level_text` et 3 autres |
| `app/pages/lazy_quests_page.py` | 69 % | `LazyQuestsPage._collect_search_index`, `LazyQuestsPage.repeatability_kind`, `LazyQuestsPage.matching_quests.build` |
| `app/modules/encyclopedia/services/quest_hierarchy_service.py` | 83 % | `QuestHierarchy.neighbors`, `QuestHierarchyService._majority_category` |
| `app/modules/encyclopedia/services/quest_graph_service.py` | 93 % | `QuestGraphService.context_previous_ids`, `QuestClosure.context_predecessors`, `QuestGraphService._criterion_quest_ids` |
| `app/modules/encyclopedia/widgets/quest_detail_view.py` | 95 % | `QuestDetailView.open_entity` |
| `app/modules/encyclopedia/providers/quest_provider.py` | 93 % | `QuestProvider.count` |

### encyclopedia_achievements : fichiers les moins protégés

| Fichier | Exécuté | Fonctions jamais entrées |
|---|---:|---|
| `app/modules/encyclopedia/providers/achievement_provider.py` | 85 % | `_dungeon_achievement_labels`, `dungeon_achievement_labels`, `AchievementProvider.search`, `AchievementProvider.is_retained`, `AchievementProvider.get_by_category` et 6 autres |
| `app/modules/encyclopedia/views/achievements_view.py` | 90 % | `AchievementsView.set_character_key`, `AchievementsView._maybe_render_more_achievement_rows`, `AchievementsView.on_embedded_quest_progress_changed`, `AchievementsView.open_guide`, `AchievementsView.on_achievement_completion_changed` et 1 autres |
| `app/modules/encyclopedia/widgets/achievement_detail_widget.py` | 85 % | `AchievementDetailWidget.__init__.toggle_preparation`, `AchievementDetailWidget._set_achievement_completed`, `AchievementDetailWidget._counts_for_progress` |
| `app/modules/encyclopedia/widgets/achievement_objective_widget.py` | 86 % | `AchievementObjectiveWidget.mouseReleaseEvent` |
| `app/modules/encyclopedia/providers/memory_bound_achievement_provider.py` | 89 % | `MemoryBoundAchievementProvider.get_linked_achievements` |
| `app/modules/encyclopedia/views/deferred_achievement_guides_view.py` | 70 % | `DeferredAchievementGuidesView._achievement_rewards_for_quest` |
| `app/modules/encyclopedia/widgets/filter_panel.py` | 96 % | `AchievementFilterPanel.filters` |

### encyclopedia_guide : fichiers les moins protégés

| Fichier | Exécuté | Fonctions jamais entrées |
|---|---:|---|
| `app/modules/encyclopedia/views/guides_view.py` | 79 % | `GuidesView.build_category_section`, `GuidesView._add_chapter_navigation`, `GuidesView._render_continuous_source_guide`, `solution_objective_row`, `GuideSeriesSummaryRow.__init__` et 28 autres |
| `app/modules/encyclopedia/tools/benchmark_guides_performance.py` | 25 % | `measure`, `current_rss_mb`, `achievement_provider_object_counts`, `first_guide_detail`, `wait_until_with_ui_block` et 11 autres |
| `app/modules/encyclopedia/tools/audit_quests_guides.py` | 65 % | `write_markdown_report`, `main`, `no_auto_fix_reason`, `append_issue_table`, `write_json` et 4 autres |
| `app/modules/encyclopedia/services/guide_catalog_builder.py` | 68 % | `GuideCatalogBuilder._merge_existing_dofus`, `GuideCatalogBuilder._achievement_quest_groups`, `GuideCatalogBuilder._dofus_guide_payload`, `GuideCatalogBuilder.write_audited`, `GuideCatalogBuilder._unique_quest_ids` et 3 autres |
| `app/modules/encyclopedia/views/shared_manual_guide_view.py` | 86 % | `SharedGuideManualView._render_imported_source_blocks`, `SharedGuideManualView._open_source_requirement_link`, `SharedGuideManualCard._append_source_images`, `SharedGuideManualView._open_entity_from_card`, `_GuideZoomableSourceImage.mouseReleaseEvent` et 2 autres |
| `app/modules/encyclopedia/providers/guide_provider.py` | 75 % | `GuideProvider._series_from_rows`, `GuideProvider._objectives`, `GuideProvider._activities`, `GuideProvider._chapters_from_rows`, `GuideProvider._parts_from_rows` et 3 autres |
| `app/modules/encyclopedia/views/guide_ultime_generated_view.py` | 75 % | `GuideUltimeGeneratedView._render_missing_data`, `GuideUltimeGeneratedView.navigate_relative`, `GuideUltimeGeneratedView._order_changed`, `GuideUltimeGeneratedView._quest_progress_changed`, `GuideUltimeGeneratedView.go_active` et 7 autres |
| `app/modules/encyclopedia/views/guide_ultime_universal_view.py` | 65 % | `GuideUltimeRouteCard._preparation_text`, `GuideUltimeUniversalView._inline_order_changed`, `GuideUltimeUniversalView._quest_progress_changed`, `GuideUltimeUniversalView._manual_progress_changed`, `GuideUltimeRouteCard._add_plain_line` et 4 autres |

### Tests les plus lents

| Test | Secondes |
|---|---:|
| `test_encyclopedia_final_mission.EncyclopediaFinalMissionTests.test_completed_guide_keeps_shared_quest_detail_inside_guides` | 29.00 |
| `test_guides_catalog_fill.GuideCatalogFillTests.test_write_missing_does_not_replace_existing_guide_and_no_network` | 26.80 |
| `test_encyclopedia_final_mission.EncyclopediaFinalMissionTests.test_runtime_providers_do_not_open_network` | 24.36 |
| `test_atlas_doctor_agent_protocol.RealReadingScenarioTests.test_real_plan_scenarios_preserve_verdict_and_measure_transport` | 21.93 |
| `test_guides_catalog_fill.GuideCatalogFillTests.test_lanyel_sylvestre_reuses_the_adventure_guide_engine` | 20.89 |
| `test_guides_lot5.GuidesLot5Tests.test_dofus_global_rewards_include_quest_xp_kamas_and_items` | 19.77 |
| `test_guides_lot5.GuidesLot5Tests.test_full_guide_contains_every_active_dofus_quest_once` | 16.94 |
| `test_canonical_tool_specs.CanonicalToolSpecTests.test_guide_integrity_uses_explicit_static_tool_spec` | 14.11 |
| `test_quest_visuals_lot6.QuestVisualsLot6Tests.test_shared_sheet_renders_same_multiple_images_for_every_host` | 14.07 |
| `test_quest_visuals_lot6.QuestVisualsLot6Tests.test_every_authorized_start_map_is_rendered_before_the_solution` | 13.91 |
| `test_tool_catalog.ToolCatalogTests.test_repository_catalog_exposes_canonical_ai_entrypoints` | 13.89 |
| `test_canonical_tool_specs.CanonicalToolSpecTests.test_atlas_integrity_uses_explicit_bounded_artifact_contract` | 13.86 |
| `test_quest_detail_navigation.QuestDetailNavigationTests.test_switching_quest_resets_shared_sheet_scroll_to_top` | 13.47 |
| `test_guides_lot5.GuidesLot5Tests.test_guide_prerequisites_collapse_and_quest_stays_in_guides` | 13.34 |
| `test_quest_visuals_lot6.QuestVisualsLot6Tests.test_colonie_de_vaillance_uses_only_directly_validated_documentary_images` | 13.01 |
<!-- TEST_AUDIT_TABLES_END -->

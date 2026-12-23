# Code mort probable

Les 125 fonctions que rien dans l'app ne citait (#589), vérifiées une à une sur `d45a0049`,
plus quatre fonctions de Quêtes trouvées en remontant les appels (#609).

**Rien n'est supprimé ici.** Une fonction marquée est à retirer dans le lot indiqué, après avoir
refait la recherche de son nom. Les mêmes lignes sont dans `decisions.json`, section `functions`.

| Constat | Fonctions | Suite |
|---|---:|---|
| code mort probable | 110 | À retirer dans le lot indiqué. |
| tests seulement | 5 | Ne sert qu'à des tests : à juger avec eux. |
| outil seulement | 5 | Ne pas retirer : un outil ou un script l'appelle. |
| vivante | 9 | Fausse alerte : appelée par Qt ou par Python, jamais par son nom. |

## Preuve

- Nom exact recherché dans tous les fichiers texte suivis par Git : code, tests, outils, scripts,
  workflows, données et docs, hors `docs/audits/tests/`.
- Appels indirects relus : chaque `getattr` à nom calculé de l'app, et aucune connexion Qt
  automatique (`connectSlotsByName`) dans l'app.
- Branches des PR #431, #464, #524, #525, #527, #529, #533, #577, #578 et #604 : aucune n'ajoute d'appel.
- Limites : les fichiers binaires ne sont pas lus. Une fonction appelée seulement par du code mort
  n'est pas repérée ici, sauf pour les Quêtes : d'autres peuvent apparaître au ménage.

## Quêtes : code mort probable

17 fonctions. Quand : après la L25 (#524).

| Fichier | Fonction | Preuve |
|---|---|---|
| `app/modules/encyclopedia/providers/quest_provider.py` | `QuestProvider.count` | Aucun appel `.count()` trouvé sur un fournisseur de quêtes ; nom courant, à revérifier avant de retirer. |
| `app/modules/encyclopedia/services/guide_quest_view_model.py` | `_explicit_start_map_path` | Aucune référence dans le dépôt hors de sa définition ; `_explicit_start_map_paths`, au pluriel, est utilisée. |
| `app/modules/encyclopedia/services/guide_quest_view_model.py` | `_guide_step_keys` | Appelée seulement par `guide_prerequisites`, elle-même sans appel. |
| `app/modules/encyclopedia/services/guide_quest_view_model.py` | `_unique_refs` | Appelée seulement par `related_quests`, elle-même sans appel ; `AchievementProvider._unique_refs` est une autre fonction. |
| `app/modules/encyclopedia/services/guide_quest_view_model.py` | `guide_level_text` | Aucune référence dans le dépôt hors de sa définition. |
| `app/modules/encyclopedia/services/guide_quest_view_model.py` | `guide_prerequisites` | Aucun appel : le même texte dans `audit_quests_guides.py` est un code d'anomalie. |
| `app/modules/encyclopedia/services/guide_quest_view_model.py` | `related_quests` | Aucune référence dans le dépôt hors de sa définition. Seule à construire `QuestRelatedInfo`. |
| `app/modules/encyclopedia/services/guide_quest_view_model.py` | `step_prerequisites` | Aucune référence dans le dépôt hors de sa définition. |
| `app/modules/encyclopedia/services/quest_graph_service.py` | `QuestClosure.context_predecessors` | Aucune référence dans l'app. `tests/test_guides_v4_prerequisites.py` la remplace par une erreur pour prouver qu'elle n'est pas appelée : adapter ce test au ménage. |
| `app/modules/encyclopedia/services/quest_graph_service.py` | `QuestGraphService._criterion_quest_ids` | Aucune référence dans le dépôt hors de sa définition. |
| `app/modules/encyclopedia/services/quest_graph_service.py` | `QuestGraphService.context_previous_ids` | Aucune référence dans le dépôt hors de sa définition. |
| `app/modules/encyclopedia/services/quest_hierarchy_service.py` | `QuestHierarchy.neighbors` | Aucun appel dans le dépôt : les autres `neighbors` sont des variables de Doctor ou un commentaire. |
| `app/modules/encyclopedia/widgets/quest_detail_view.py` | `QuestDetailView.open_entity` | Aucune référence dans le dépôt hors de sa définition. |
| `app/pages/_quests_page_impl.py` | `QuestsPage.on_hide_done_toggled` | Aucune référence dans le dépôt hors de sa définition. |
| `app/pages/_quests_page_impl.py` | `QuestsPage.refresh_quest_items_panel` | Aucune référence dans le dépôt hors de sa définition. |
| `app/quest_catalog.py` | `quest_item_done` | Aucun appel : son nom ne sert qu'à l'interdire dans l'interface (`tests/test_project_guardrails.py`). |
| `app/quest_catalog.py` | `set_quest_item_done` | Aucun appel : son nom ne sert qu'à l'interdire dans l'interface (`tests/test_project_guardrails.py`, `tests/test_clean_foundation_guardrails.py`). |

## Succès : code mort probable

7 fonctions. Quand : avec ou après la L26 (#525).

| Fichier | Fonction | Preuve |
|---|---|---|
| `app/modules/encyclopedia/providers/achievement_provider.py` | `AchievementProvider.get_linked_achievements` | Aucun appel, ni de la version de `MemoryBoundAchievementProvider`. |
| `app/modules/encyclopedia/providers/memory_bound_achievement_provider.py` | `MemoryBoundAchievementProvider.get_linked_achievements` | Aucun appel, ni de la version de `AchievementProvider`. |
| `app/modules/encyclopedia/views/achievements_view.py` | `AchievementsView.on_embedded_quest_progress_changed` | Aucune référence dans le dépôt hors de sa définition. |
| `app/modules/encyclopedia/widgets/achievement_detail_widget.py` | `AchievementDetailWidget._counts_for_progress` | Aucune référence dans le dépôt hors de sa définition. |
| `app/modules/encyclopedia/widgets/filter_panel.py` | `AchievementFilterPanel.filters` | Aucun appel : les autres `filters` sont des variables ou du texte. |
| `app/modules/encyclopedia/widgets/result_list.py` | `AchievementListModel.achievement_at` | Aucune référence dans le dépôt hors de sa définition. |
| `app/modules/encyclopedia/widgets/result_list.py` | `AchievementListModel.set_achievements` | Aucune référence dans le dépôt hors de sa définition. |

## Succès : à garder ou à juger

| Fichier | Fonction | Constat | Preuve |
|---|---|---|---|
| `app/modules/encyclopedia/providers/achievement_provider.py` | `AchievementProvider.get_linked_dungeons` | tests seulement | Appelée seulement par `tests/test_achievements_phase2.py`. |
| `app/modules/encyclopedia/providers/achievement_provider.py` | `AchievementProvider.get_linked_monsters` | tests seulement | Appelée seulement par `tests/test_achievements_phase2.py`. |
| `app/modules/encyclopedia/providers/achievement_provider.py` | `AchievementProvider.get_linked_quests` | tests seulement | Appelée seulement par `tests/test_achievements_phase2.py`. |

## Guides : code mort probable

18 fonctions. Quand : avec ou après les lots L28 à L33 (#527 à #532).

| Fichier | Fonction | Preuve |
|---|---|---|
| `app/modules/encyclopedia/providers/guide_provider.py` | `GuideProvider.get_linked_entities` | Aucune référence dans le dépôt hors de sa définition. |
| `app/modules/encyclopedia/providers/guide_provider.py` | `GuideProvider.resolve_step` | Aucune référence dans le dépôt hors de sa définition. |
| `app/modules/encyclopedia/providers/memory_bound_guide_provider.py` | `_entity_ref_payload` | Aucune référence dans le dépôt hors de sa définition. |
| `app/modules/encyclopedia/services/adventure_route_engine.py` | `AdventureRouteEngine._same_location` | Aucune référence dans le dépôt hors de sa définition. |
| `app/modules/encyclopedia/services/adventure_route_engine.py` | `AdventureRouteEngine.metrics_for_naive_sequence` | Aucune référence dans le dépôt hors de sa définition. |
| `app/modules/encyclopedia/services/guide_ultime_generated_service.py` | `GuideUltimeGeneratedService.manual_keys_for_card` | Aucune référence dans le dépôt hors de sa définition. |
| `app/modules/encyclopedia/services/guide_ultime_generated_service.py` | `GuideUltimeProgress.common_percent` | Aucun appel dans le dépôt : le nom ne figure que dans d'anciens rapports. |
| `app/modules/encyclopedia/views/guides_view.py` | `GuidesView._populate_guide_navigation` | Aucun appel. Son nom est dans la liste de fonctions chronométrées de `tools/benchmark_atlas_exhaustive.py` : l'en retirer au ménage. |
| `app/modules/encyclopedia/views/guides_view.py` | `GuidesView.build_progression_column` | Aucune référence dans le dépôt hors de sa définition. |
| `app/modules/encyclopedia/views/guides_view.py` | `GuidesView.set_continuous_route_characters` | Aucune référence dans le dépôt hors de sa définition. |
| `app/modules/encyclopedia/views/guides_view.py` | `_progress_count` | Aucun appel. `tests/test_quest_detail_guide_ui_contract.py` exige seulement qu'elle existe : adapter ce test au ménage. |
| `app/modules/encyclopedia/views/guides_view.py` | `icon_row` | Aucune référence dans le dépôt hors de sa définition. |
| `app/modules/encyclopedia/views/guides_view.py` | `info_row` | Aucune référence dans le dépôt hors de sa définition. |
| `app/modules/encyclopedia/views/guides_view.py` | `solution_header` | Aucune référence dans le dépôt hors de sa définition. |
| `app/modules/encyclopedia/views/guides_view.py` | `solution_objective_row` | Aucune référence dans le dépôt hors de sa définition. |
| `app/modules/encyclopedia/views/guides_view.py` | `travel_position_row` | Aucune référence dans le dépôt hors de sa définition. |
| `app/modules/encyclopedia/views/shared_manual_guide_view.py` | `SharedGuideManualView._render_imported_source_prerequisites` | Aucune référence dans le dépôt hors de sa définition. |
| `app/modules/encyclopedia/widgets/guide_card.py` | `GuideListModel.set_guides` | Aucune référence dans le dépôt hors de sa définition. |

## Guides : à garder ou à juger

| Fichier | Fonction | Constat | Preuve |
|---|---|---|---|
| `app/modules/encyclopedia/services/adventure_route_engine.py` | `OptimizationMetrics.as_dict` | outil seulement | Appelée par `tools/build_guide_ultime_gps_route.py`. |
| `app/modules/encyclopedia/services/adventure_route_engine.py` | `format_route_step` | outil seulement | Appelée par `tools/guide_routes/_engine/optimiser-actions-quetes.py`. |
| `app/modules/encyclopedia/services/guide_route_naming.py` | `GuideTitleDecision.to_payload` | outil seulement | Appelée par `tools/build_guide_ultime_gps_route.py`. |

## Reste de l'app : code mort probable

68 fonctions. Quand : ménage de printemps, après la V4 (#611).

| Fichier | Fonction | Preuve |
|---|---|---|
| `app/cartography/scan_status_service.py` | `get_map_status` | Aucune référence dans le dépôt hors de sa définition. |
| `app/cartography/world_db.py` | `get_maps_around` | Aucune référence dans le dépôt hors de sa définition. |
| `app/cartography/world_db.py` | `replace_view_children` | Aucun appel dans le dépôt : le nom ne figure que dans d'anciens rapports. |
| `app/cartography/world_service.py` | `WorldService.import_seed` | Aucune référence dans le dépôt hors de sa définition. |
| `app/core/settings.py` | `assert_zaap_timings_unchanged` | Aucune référence dans le dépôt hors de sa définition. |
| `app/local_data_cache.py` | `atomic_write_json` | Aucune référence dans le dépôt hors de sa définition. |
| `app/local_data_cache.py` | `cache_api` | Aucun appel ; `LocalCompatibilityAdapter.cache_api` n'en a pas non plus. |
| `app/local_data_cache.py` | `ensure_dirs` | Aucune référence dans le dépôt hors de sa définition. |
| `app/local_data_cache.py` | `fetch_recipe_index` | Aucune référence dans le dépôt hors de sa définition. |
| `app/local_data_cache.py` | `recipe_cache_path` | Aucune référence dans le dépôt hors de sa définition. |
| `app/modules/encyclopedia/views/encyclopedia_page.py` | `EncyclopediaPage._sync_search_visibility_indexed` | Aucune référence dans le dépôt hors de sa définition. |
| `app/modules/encyclopedia/views/encyclopedia_page.py` | `EncyclopediaPage.on_search_changed` | Aucun appel dans le dépôt : le nom ne figure que dans d'anciens rapports. |
| `app/modules/encyclopedia/views/encyclopedia_page.py` | `EncyclopediaPage.related_preload_state` | Aucun appel : les autres mentions sont le module `related_preload_state.py`. |
| `app/modules/encyclopedia/widgets/dashboard.py` | `EncyclopediaThreePanelDashboard.configure_sizes` | Aucun appel dans le dépôt : le nom ne figure que dans d'anciens rapports. |
| `app/modules/encyclopedia/widgets/detail_panel.py` | `DetailPanel.add_meta` | Aucune référence dans le dépôt hors de sa définition. |
| `app/modules/encyclopedia/widgets/detail_panel.py` | `DetailPanel.add_section_title` | Aucune référence dans le dépôt hors de sa définition. |
| `app/modules/encyclopedia/widgets/detail_panel.py` | `DetailPanel.add_text` | Aucune référence dans le dépôt hors de sa définition. |
| `app/modules/encyclopedia/widgets/detail_panel.py` | `DetailPanel.add_title` | Aucune référence dans le dépôt hors de sa définition. |
| `app/modules/encyclopedia/widgets/detail_panel.py` | `DetailPanel.add_widget` | Aucune référence dans le dépôt hors de sa définition. |
| `app/network/controller.py` | `NetworkRuntimeController.last_bootstrap` | Aucun appel : l'autre `last_bootstrap` est un attribut d'un faux objet de test. |
| `app/network/quest_journal_decoder.py` | `QuestJournalDecoder._decode_packed_positive_varints` | Aucune référence dans le dépôt hors de sa définition. |
| `app/network/wire.py` | `ProtobufAnyStreamDecoder.buffered_bytes` | Aucun appel dans le dépôt : le nom ne figure que dans d'anciens rapports. |
| `app/pages/craft_page.py` | `CraftPage.job_icon_source` | Aucune référence dans le dépôt hors de sa définition. |
| `app/pages/craft_page.py` | `CraftPage.remove_selected` | Aucune référence dans le dépôt hors de sa définition. |
| `app/pages/craft_page.py` | `CraftPage.write_harvest_asset_report` | Aucune référence dans le dépôt hors de sa définition. |
| `app/pages/organizer/character_sessions.py` | `CharacterSessionsMixin.primary_session` | Aucune référence dans le dépôt hors de sa définition. |
| `app/pages/organizer/character_sessions.py` | `CharacterSessionsMixin.rebind_primary_preference` | Aucune référence dans le dépôt hors de sa définition. |
| `app/pages/organizer/character_sessions.py` | `CharacterSessionsMixin.reload_profiles_and_export` | Aucune référence dans le dépôt hors de sa définition. |
| `app/pages/organizer/character_sessions.py` | `CharacterSessionsMixin.saved_session_order_map` | Aucun appel dans le dépôt : le nom ne figure que dans d'anciens rapports. |
| `app/pages/organizer/organizer_drag_drop.py` | `OrganizerDragDropMixin.reflow_session_rows` | Aucun appel dans le dépôt : le nom ne figure que dans d'anciens rapports. |
| `app/pages/organizer/organizer_drag_drop.py` | `OrganizerDragDropMixin.session_hover_index` | Aucune référence dans le dépôt hors de sa définition. |
| `app/pages/organizer_page.py` | `OrganizerPage.radial_session_is_selected` | Aucune référence dans le dépôt hors de sa définition. |
| `app/services/maps/map_cache_builder.py` | `build_cache_from_providers` | Aucune référence dans le dépôt hors de sa définition. |
| `app/services/maps/providers/base_provider.py` | `BaseMapProvider.build_manifest` | Aucune référence dans le dépôt hors de sa définition. |
| `app/services/maps/providers/base_provider.py` | `BaseMapProvider.fetch_map_image` | Aucun appel dans le dépôt : le nom ne figure que dans d'anciens rapports. |
| `app/services/profile_settings_service.py` | `ProfileSettingsService.remove_value` | Aucune référence dans le dépôt hors de sa définition. |
| `app/storage.py` | `format_size_pair` | Aucun appel dans le dépôt : le nom ne figure que dans d'anciens rapports. |
| `app/storage.py` | `hidden_process_options` | Aucune référence dans le dépôt hors de sa définition. |
| `app/storage.py` | `read_bootstrap_status` | Aucun appel dans le dépôt : le nom ne figure que dans d'anciens rapports. |
| `app/storage.py` | `tile_label` | Aucune référence dans le dépôt hors de sa définition. |
| `app/storage.py` | `zaap_runtime_search_text` | Aucune référence dans le dépôt hors de sa définition. |
| `app/ui/map_canvas_widget.py` | `MapCanvasWidget.reset_zoom` | Aucun appel dans le dépôt : le nom ne figure que dans d'anciens rapports. |
| `app/ui/network_bridge.py` | `NetworkUiBridge.request_calibration` | Aucun appel dans le dépôt : le nom ne figure que dans d'anciens rapports. |
| `app/ui/world_scan_panel.py` | `WorldScanPanel.can_go_back` | Aucun appel dans le dépôt : le nom ne figure que dans d'anciens rapports. |
| `app/ui/world_scan_panel.py` | `WorldScanPanel.go_back` | Aucune référence dans le dépôt hors de sa définition. |
| `app/ui/world_scan_panel.py` | `WorldScanPanel.load_view_from_sidebar` | Aucune référence dans le dépôt hors de sa définition. |
| `local_dofus_data/compatibility_adapter.py` | `LocalCompatibilityAdapter.cache_api` | Aucun appel ; la fonction `cache_api` de `local_data_cache.py` n'en a pas non plus. |
| `local_dofus_data/repositories.py` | `BaseRepository.get_image_path` | Aucune référence dans le dépôt hors de sa définition. |
| `local_dofus_data/repositories.py` | `BaseRepository.list_by_level_range` | Aucun appel, ni des fonctions de même nom dans ce fichier. |
| `local_dofus_data/repositories.py` | `BaseRepository.list_by_type` | Aucune référence dans le dépôt hors de sa définition. |
| `local_dofus_data/repositories.py` | `ImageRepository.get_image_for_resource` | Aucune référence dans le dépôt hors de sa définition. |
| `local_dofus_data/repositories.py` | `ImageRepository.search_missing_images` | Aucune référence dans le dépôt hors de sa définition. |
| `local_dofus_data/repositories.py` | `JobRepository.get_by_name` | Aucune référence dans le dépôt hors de sa définition. |
| `local_dofus_data/repositories.py` | `JobRepository.list_all` | Aucune référence dans le dépôt hors de sa définition. |
| `local_dofus_data/repositories.py` | `MapRepository.get_by_position` | Aucune référence dans le dépôt hors de sa définition. |
| `local_dofus_data/repositories.py` | `MapRepository.get_cells` | Aucune référence dans le dépôt hors de sa définition. |
| `local_dofus_data/repositories.py` | `MapRepository.get_interactives_if_known` | Aucune référence dans le dépôt hors de sa définition. |
| `local_dofus_data/repositories.py` | `MapRepository.get_neighbours` | Aucune référence dans le dépôt hors de sa définition. |
| `local_dofus_data/repositories.py` | `MapRepository.list_by_area` | Aucun appel, ni des fonctions de même nom dans ce fichier. |
| `local_dofus_data/repositories.py` | `MonsterRepository.list_by_area` | Aucun appel, ni des fonctions de même nom dans ce fichier. |
| `local_dofus_data/repositories.py` | `MonsterRepository.list_spells` | Aucune référence dans le dépôt hors de sa définition. |
| `local_dofus_data/repositories.py` | `RecipeRepository.find_by_ingredient` | Aucune référence dans le dépôt hors de sa définition. |
| `local_dofus_data/repositories.py` | `RecipeRepository.list_by_job` | Aucun appel, ni des fonctions de même nom dans ce fichier. |
| `local_dofus_data/repositories.py` | `RecipeRepository.list_by_level_range` | Aucun appel, ni des fonctions de même nom dans ce fichier. |
| `local_dofus_data/repositories.py` | `ResourceRepository.list_by_job` | Aucun appel, ni des fonctions de même nom dans ce fichier. |
| `local_dofus_data/repositories.py` | `SpellRepository.list_by_class` | Aucune référence dans le dépôt hors de sa définition. |
| `local_dofus_data/repositories.py` | `TextRepository.get_text` | Aucun appel : les autres `get_text` sont une variable de Doctor. |
| `local_dofus_data/utils.py` | `parse_map_position` | Aucune référence dans le dépôt hors de sa définition. |

## Reste de l'app : à garder ou à juger

| Fichier | Fonction | Constat | Preuve |
|---|---|---|---|
| `app/cartography/world_db.py` | `reset_database_for_tests` | tests seulement | Appelée seulement par `tests/capture_app_shell_ui.py`. |
| `app/core/runtime_state.py` | `AtlasRuntime.wait_for_startup` | tests seulement | Appelée seulement par `tests/test_runtime_async_startup.py`. |
| `app/modules/encyclopedia/widgets/dashboard.py` | `FixedColumnSplitterHandle.mouseDoubleClickEvent` | vivante | Appelée par Qt à chaque geste de souris. |
| `app/modules/encyclopedia/widgets/dashboard.py` | `FixedColumnSplitterHandle.mouseMoveEvent` | vivante | Appelée par Qt à chaque geste de souris. |
| `app/modules/encyclopedia/widgets/dashboard.py` | `FixedColumnSplitterHandle.mousePressEvent` | vivante | Appelée par Qt à chaque geste de souris. |
| `app/services/maps/cartography_asset_recovery.py` | `recover_missing_cartography_assets` | outil seulement | Appelée par `scripts/recover_cartography_assets.py`. |
| `app/services/maps/cartography_asset_recovery.py` | `write_recovery_report` | outil seulement | Appelée par `scripts/recover_cartography_assets.py`. |
| `app/ui/map_canvas_widget.py` | `MapCanvasWidget.mouseDoubleClickEvent` | vivante | Appelée par Qt à chaque geste de souris. |
| `app/ui/map_canvas_widget.py` | `MapCanvasWidget.mouseMoveEvent` | vivante | Appelée par Qt à chaque geste de souris. |
| `app/ui/map_canvas_widget.py` | `MapCanvasWidget.mousePressEvent` | vivante | Appelée par Qt à chaque geste de souris. |
| `local_dofus_data/gamosaurus_importer.py` | `TableExtractor.handle_data` | vivante | Appelée par `HTMLParser` pendant la lecture d'une page. |
| `local_dofus_data/gamosaurus_importer.py` | `TableExtractor.handle_endtag` | vivante | Appelée par `HTMLParser` pendant la lecture d'une page. |
| `local_dofus_data/gamosaurus_importer.py` | `TableExtractor.handle_starttag` | vivante | Appelée par `HTMLParser` pendant la lecture d'une page. |

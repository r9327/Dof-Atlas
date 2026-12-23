# Audit des tests 1/3 : mesure

Sous-issue #596 de #589. État mesuré : `main` du 22/12/2026 (`5f786052`), Linux,
Python 3.13, PySide6 6.12.1, sans affichage, avec le catalogue de jeu épinglé que
la CI utilise. Aucun code de l'app ni aucun test existant n'a changé.

## Comment lire les chiffres

- **Tests** : 7 213, dont 9 ajoutés par cet audit ; la suite complète prend 5 min 12 s sur 3 processus.
  Chaque fichier de test tourne dans son propre processus, trois fois : deux fois
  sans couverture, une fois avec. Les durées viennent de la passe la plus calme.
- **Module** : propriétaire `.ai/scopes` du fichier de test. 3 940 tests n'en ont
  aucun ; ils sont rattachés au module du code qu'ils exécutent le plus
  spécifiquement.
- **Code exécuté** : lignes de l'app exécutées par au moins un test. Une ligne
  exécutée n'est pas forcément vérifiée : c'est l'objet de l'étape 2 (mutation).
- **Tests de texte** : lisent des sources, des workflows ou des documents du dépôt et
  n'exécutent aucun code de l'app. Sur 453, 144 lisent le code de l'app ; les
  autres portent surtout sur la CI et les règles, où le texte est l'objet réel.
- **Mêmes lignes qu'un autre** : *candidats* doublons, même fichier de test et
  exactement les mêmes lignes exécutées. Deux tests peuvent parcourir les mêmes
  lignes et vérifier des choses différentes.
- **Défaut réel attrapé** : le test a échoué, puis le même job est repassé au vert
  alors que le code avait changé et pas le fichier de test. L'attribution vient du
  diff entre les deux commits : c'est une borne haute.

## Constats

1. **La suite est rapide, sauf 46 tests.** 94 % des tests durent moins de 0,1 s ;
   46 tests de plus de 2 s font 70 % du temps (634 s cumulées, plus 228 s
   d'imports et de préparation). Presque tous rechargent le catalogue complet.
2. **79 % du code de l'app est exécuté.** 941 fonctions sur 4 998 ne le sont par
   aucun test, dont 217 dans Quêtes (35), Succès (24) et Guides (158).
   13 fichiers ne sont jamais chargés, dont `app/network/diagnostic_probe.py`,
   `app/network/discovery_consensus.py` et `widgets/result_list.py`.
3. **Sept vrais doublons**, au corps identique : quatre tests de
   `ScreenshotRasterOracleTests` recopiés entre `test_doctor_ui.py` et
   `test_doctor_ui_raster.py`, et trois contrôles « nombre d'étapes inchangé » recopiés
   dans les fichiers `test_guide_ultime_*_causality.py`. Un huitième cas est plus
   gênant : dans `test_ganymede_trusted_cutovers.py`,
   `test_candidate_labels_are_not_canonical_evidence` a le même corps que
   `test_missing_actions_never_activates` ; son nom promet donc une vérification
   qui n'existe pas. 543 autres tests parcourent les mêmes
   lignes qu'un voisin et restent de simples candidats.
4. **Historique CI** : 3 229 runs rouges, dont 1 707 avec des tests en échec.
   646 tests actuels ont déjà échoué ; 218 ont attrapé un défaut corrigé dans le
   code (147 dans Guides). 6 567 n'ont aucun échec connu sur 90 jours.
5. **Instabilité** : 53 tests semblaient avoir échoué puis réussi sur le même
   commit. Vérification faite, aucun n'est confirmé instable
   ([instabilite.md](instabilite.md)). 67 autres sont tombés en groupe, signe d'un incident
   d'environnement. Deux tests sont instables de façon mesurée ici : ils échouent
   quand la machine est chargée et passent sinon, car ils attendent un détail de
   succès chargé en arrière-plan :
   `test_guides_phase3…test_achievement_quest_opens_quests_tab_and_preserves_success_context`
   (2 échecs sur 3) et
   `test_achievements_lot7…test_alignment_choice_can_be_cleared` (1 sur 3).

## Limites

- Les branches Win32, la capture réseau réelle et DOFUS ne sont pas exécutés ici :
  leur code compte comme non exécuté, sans conclure qu'il n'est jamais testé.
  4 tests sont ignorés (3 réservés à Windows, 1 outil optionnel absent).
- Le code Python exécuté dans un thread natif Qt n'est pas toujours vu par la
  couverture.
- L'historique couvre les 90 jours de logs que GitHub conserve (23/09 au 22/12).
  « Jamais en échec » veut dire « pas d'échec connu sur cette période ».

## Refaire la mesure

```
python -m tools.test_audit.runner --output .ai/runtime/test_audit/timing
python -m tools.test_audit.runner --coverage --output .ai/runtime/test_audit/coverage
python -m tools.test_audit.history collect
python -m tools.test_audit.history classify
python -m tools.test_audit.report
```

`coverage` est requis pour la deuxième commande, c'est un outil de développement.
`--checkout` (répétable) répartit la campagne sur plusieurs copies du dépôt.

## Suivi dans le temps (#634)

```
python -m tools.test_audit.history trend
```

Compare les dernières certifications de PR vertes à `ci-trend.json`. Code de
sortie : 0 dans les limites, 1 alerte, 2 non mesuré (jamais un succès).

| Mesure | Source | Référence (29/11 au 22/12/2026) | Alerte au-delà de |
|---|---|---:|---|
| Durée médiane d'une PR | 100 derniers runs verts | 14,5 min | +25 % et +3 min |
| Durée maximale d'une PR | les mêmes | 82,8 min | +10 % et +10 min |
| Minutes Windows par PR | 30 derniers | 17,8 min | +50 % et +3 min |
| Minutes Linux par PR | 30 derniers | 5,7 min | +50 % et +3 min |
| Médiane de chaque job | 30 derniers | `ci-trend.json` | +50 % et +2 min |
| Tests instables | preuves des 30 derniers runs, verts ou rouges | – | 2 tests |
| Quarantaine | `quarantine.json` | – | 2 tests |

- Il faut 20 runs verts pour conclure, 5 passages pour un job, 5 preuves lisibles
  pour les tests instables. Les preuves d'avant la 8/n ne contiennent pas les
  relances : elles comptent comme illisibles.
- Les coûts par PR dépendent aussi du type de PR : une série de PR sur l'app coûte
  plus que des PR de CI. Regarder d'abord les jobs, qui n'ont pas ce biais.
- Le maximum vient d'avant #624, quand une PR construisait l'EXE. À resserrer quand
  ces runs seront sortis des 100 derniers.
- 100 appels GitHub au plus, un par seconde ; un run déjà lu n'est pas redemandé.
  Le premier refus arrête la lecture.
- **Changer la référence** : `trend --lock`, puis relire le diff de `ci-trend.json`.
  Les seuils se modifient à la main dans ce fichier, en expliquant pourquoi dans la PR.

À brancher dans un workflow planifié, sur `main`, avec `actions: read` et
`contents: read` :

```yaml
- run: python -m tools.test_audit.history trend
  env:
    GH_TOKEN: ${{ github.token }}
```

## Tableaux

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

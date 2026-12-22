# Audit des tests 3/3 : registre et verdicts

Dernière étape des phases 1 à 3 de #589, après la mesure (#596) et la mutation (#599).
Aucun test ni code de l'app n'est modifié ou supprimé ici : ce sont des verdicts écrits.

## Le registre

`docs/audits/tests/registry/` contient un fichier par module, découpé sous 1 000 lignes.

| Champ d'un test | Sens |
|---|---|
| `verdict`, `reason` | garder, fusionner, réécrire, supprimer ; « à mesurer » pour un test ajouté depuis |
| `proof` | `défaut` : a attrapé un défaut corrigé ; `mutation` : détecte une erreur volontaire ; `unique` : seul à exécuter une fonction de l'app ; `aucune` |
| `protects` | jusqu'à 3 fonctions exécutées, la plus spécifique d'abord, sinon les fichiers lus |
| `seconds` | durée propre du test |
| `history` | échecs CI connus : `code` défaut corrigé, `flaky` instabilité suspectée |
| `mutation` | statut, mutants détectés, mutants essayés |

`test_files` donne, pour chaque module de test, son coût et les fichiers de l'app
réellement exécutés.

**Lecture par Doctor (#590, 6/n)** : `tools.test_audit.registry.load()` et
`tests_executing(registre, fichiers_modifiés)`. Les clés sont celles du moteur d'impact
(`tests.test_x`, chemins du dépôt). Le registre mesure un état passé : il peut
**ajouter ou ordonner** des tests, jamais en retirer.

**Branchement (#626)** : la certification d'une PR ajoute les tests d'autres domaines mesurés
en train d'exécuter un fichier modifié, sauf si le moteur d'impact prouve qu'ils n'atteignent
pas le changement. Plafond de 60 s de durée mesurée, les moins coûteux d'abord ; les autres
attendent la FULL à la fusion. `domain_test_evidence.json` les liste dans `test_registry`
(`added`, `over_budget`, `unreached`). Registre absent ou illisible : sélection inchangée,
`status` vaut `UNAVAILABLE`. Un test ajouté qui échoue bloque la PR ; un test qu'il saute
est listé dans `skipped_registry_tests`, jamais compté comme réussi.

## Lire les verdicts

- **Garder sans preuve n'est pas « utile prouvé ».** La mutation n'a couvert que six
  domaines critiques : ailleurs, l'absence de preuve ne dit rien contre le test, et ne
  justifie pas de le supprimer.
- **Réécrire** : le test cherche du texte dans le code de l'app et n'exécute rien. Font
  exception les garde-fous qui parcourent toute l'app et les interdits purs (« ce module
  n'importe jamais X »), qu'aucun test de comportement ne remplace. Les règles du dépôt
  (docs, CI, outils) sont gardées : le texte y est l'objet du test.
- **Supprimer : aucun.** Je n'ai trouvé aucun test dont le code visé a disparu.
- Les jugements issus d'une relecture sont dans `docs/audits/tests/decisions.json` et priment
  sur la règle automatique : 7 copies exactes à fusionner, 2 tests sensibles à la charge,
  5 tests muets gardés avec leur motif. Les 10 tests qui ne vérifiaient pas ce que dit leur
  nom ont été réécrits (#605).
- Rien n'est à appliquer sur un module dont le lot V4 est ouvert.

## Priorités

1. **Bascule des guides Ganymede** (`guide_ganymede_cutover.py`) : **fait** (#605). Sur 130
   suppressions de garde, de clause ou d'appel, 118 sont détectées, contre 45 avant. Les 12
   restantes ne changent aucun résultat observé : une autre barrière refuse le même cas.
2. **Risque 1** du tableau ci-dessous : code critique des prochains lots V4 jamais exécuté,
   ou code critique exécuté sans qu'aucune erreur volontaire soit détectée.
   **Guides, code exécuté par l'app : fait** (#607). Sur ces fonctions, les nouveaux tests détectent
   186 erreurs volontaires sur 204 ; les 18 autres sont expliquées dans `mutation.md`. Restent les lecteurs du format `parts`, qu'aucun guide livré
   n'utilise, et les outils de génération. Les tableaux ci-dessous datent d'avant ces tests.
   **Quêtes, code utilisé : fait** (#609). Deux fonctions sur quatorze sont réellement appelées,
   `_local_preparation_label` et `_majority_category` : 25 erreurs volontaires détectées sur 33,
   les 8 autres ne changent aucun résultat. Les douze autres sont du code mort probable.
3. **Risque 2** : reste du code critique jamais exécuté. **Risque 3** : affichage des
   prochains lots V4. **Risque 4** : reste de l'app. **Risque 5** : code Windows ou
   outils de développement, non mesurables ici.

Liste complète des risques 1 à 4 : `docs/audits/tests/missing-tests.json`. « Instructions »
compte les instructions jamais exécutées, ou les mutants survivants.

## Code mort probable : Quêtes

À retirer au ménage **après la L25** (#524), pas avant. Rien n'est supprimé ici et aucun test
n'est écrit. Preuve : recherche du nom exact dans tout le dépôt suivi par Git, sur `3d6782f3`
(code, tests, outils, configuration et docs, hors rapports d'audit). Refaire cette recherche
avant de retirer. Les mêmes lignes sont dans `decisions.json`, section `functions`.

| Fichier | Fonction | Preuve |
|---|---|---|
| `guide_quest_view_model.py` | `_explicit_start_map_path` | Aucune référence dans le dépôt hors de sa définition ; `_explicit_start_map_paths`, au pluriel, est utilisée. |
| `guide_quest_view_model.py` | `guide_level_text` | Aucune référence dans le dépôt hors de sa définition. |
| `guide_quest_view_model.py` | `related_quests` | Aucune référence dans le dépôt hors de sa définition. Seule à construire `QuestRelatedInfo`. |
| `guide_quest_view_model.py` | `step_prerequisites` | Aucune référence dans le dépôt hors de sa définition. |
| `quest_graph_service.py` | `QuestClosure.context_predecessors` | Aucune référence dans l'app. `tests/test_guides_v4_prerequisites.py` la remplace par une erreur pour prouver qu'elle n'est pas appelée : adapter ce test au ménage. |
| `quest_graph_service.py` | `QuestGraphService._criterion_quest_ids` | Aucune référence dans le dépôt hors de sa définition. |
| `quest_graph_service.py` | `QuestGraphService.context_previous_ids` | Aucune référence dans le dépôt hors de sa définition. |
| `quest_hierarchy_service.py` | `QuestHierarchy.neighbors` | Aucun appel dans le dépôt : les autres `neighbors` sont des variables de Doctor ou un commentaire. |
| `guide_quest_view_model.py` | `guide_prerequisites` | Aucun appel : le même texte dans `audit_quests_guides.py` est un code d'anomalie. |
| `guide_quest_view_model.py` | `_guide_step_keys` | Appelée seulement par `guide_prerequisites`, elle-même sans appel. |
| `guide_quest_view_model.py` | `_unique_refs` | Appelée seulement par `related_quests`, elle-même sans appel ; `AchievementProvider._unique_refs` est une autre fonction. |
| `quest_provider.py` | `QuestProvider.count` | Aucun appel `.count()` trouvé sur un fournisseur de quêtes ; nom courant, à revérifier avant de retirer. |

## À corriger dans le lot Guides (L28 #527 ou L33 #532)

**Copie inutile des étapes à l'ouverture d'un guide.** `MemoryBoundGuideProvider._compact_detail_raw`
doit retirer les étapes brutes déjà converties. Pour un guide écrit en `sections`, comme tous
ceux livrés, `_parts_from_sections` recopie `section.raw` dans la partie et le chapitre, mais
seules les clés `chapters` et `series` en sont retirées : la liste `steps` y reste. Effet : mémoire
en trop tant que le guide est ouvert (environ 0,18 Mo de JSON pour `guide_complet`), aucune erreur
visible. Correction attendue : retirer aussi `steps` de `part.raw` et `chapter.raw`, et le vérifier dans
`tests/test_guide_runtime_contract.py`.

## Limites

- Mesure sous Linux, sans affichage ; mutation sur l'état `5f786052`. Les 38 fichiers de
  test touchés par #597 et par l'audit ont été remesurés après leur fusion.
- `protects` dit ce qui est exécuté, pas ce qui est vérifié.
- Non fait : recherche des bugs corrigés sans test de non-régression, et parcours joueur
  de bout en bout (section 3 de #589).

## Mise à jour

`python -m tools.test_audit.registry status` compare le registre au dépôt ; `sync` ajoute les
nouveaux tests en « à mesurer » et retire les disparus, sans toucher aux lignes mesurées.
Ce n'est pas un contrôle bloquant : une PR qui ajoute un test n'échoue pas.
Régénération complète : campagnes `runner`, `mutation` et `mutation_report`, puis
`tools.test_audit.report` et `tools.test_audit.verdicts`.

## Chiffres

<!-- TEST_REGISTRY_TABLES_START -->
| Module | Tests | Garder | Fusionner | Réécrire | Supprimer | À mesurer | Preuve défaut | Preuve mutation | Preuve unique | Preuve aucune |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| encyclopedia_achievements | 203 | 202 | 0 | 1 | 0 | 0 | 2 | 42 | 10 | 149 |
| encyclopedia_guide | 1557 | 1537 | 1 | 19 | 0 | 0 | 147 | 932 | 11 | 467 |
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
| quality_ci | 2439 | 2383 | 6 | 50 | 0 | 0 | 32 | 91 | 1 | 2315 |
| shared_ui | 436 | 404 | 0 | 32 | 0 | 0 | 12 | 127 | 16 | 281 |
| startup_lifecycle | 131 | 131 | 0 | 0 | 0 | 0 | 2 | 36 | 13 | 80 |
| travel | 8 | 8 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 8 |
| windows_qt_runtime | 29 | 28 | 0 | 1 | 0 | 0 | 0 | 0 | 2 | 27 |
| world_scan | 21 | 21 | 0 | 0 | 0 | 0 | 1 | 0 | 8 | 12 |
| zaap | 5 | 4 | 0 | 1 | 0 | 0 | 0 | 3 | 0 | 2 |
| **Total** | 7293 | 7171 | 7 | 115 | 0 | 0 | 218 | 2401 | 135 | 4539 |

### Tests manquants

Dont 125 fonctions que rien dans l'app ne cite (risques 1 à 4) : code peut-être mort, à vérifier avant d'écrire un test.

Fonctions sans protection par niveau de risque : 1 → 82, 2 → 137, 3 → 129, 4 → 385, 5 → 227.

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
| `app/modules/encyclopedia/services/guide_path_profiles.py` | `GuidePathResolver.resolve_achievement` | jamais exécutée | 16 |
| `app/modules/encyclopedia/providers/guide_provider.py` | `GuideProvider._series_from_rows` | jamais exécutée | 15 |
| `app/modules/encyclopedia/providers/memory_bound_guide_provider.py` | `MemoryBoundGuideProvider.get_by_id` | jamais exécutée | 15 |
| `app/modules/encyclopedia/services/guide_catalog_builder.py` | `GuideCatalogBuilder.write_audited` | jamais exécutée | 15 |
| `app/modules/encyclopedia/services/guide_quest_view_model.py` | `step_prerequisites` | jamais exécutée ni citée | 14 |
| `app/modules/encyclopedia/providers/guide_provider.py` | `GuideProvider._objectives` | jamais exécutée | 13 |
| `app/modules/encyclopedia/providers/guide_provider.py` | `GuideProvider._activities` | jamais exécutée | 11 |
| `app/modules/encyclopedia/providers/indexed_guide_provider.py` | `IndexedGuideProvider._load` | jamais exécutée | 11 |
| `app/modules/encyclopedia/providers/guide_provider.py` | `GuideProvider._chapters_from_rows` | jamais exécutée | 10 |
| `app/modules/encyclopedia/services/guide_quest_view_model.py` | `_local_preparation_label` | jamais exécutée | 10 |
| `app/modules/encyclopedia/services/guide_ultime_manual_conditions.py` | `GuideUltimeManualConditionsMixin.selected_order_quest_ids` | jamais exécutée | 10 |
| `app/modules/encyclopedia/providers/memory_bound_guide_provider.py` | `MemoryBoundGuideProvider._compact_detail_raw` | jamais exécutée | 9 |
| `app/modules/encyclopedia/services/adventure_route_adapter.py` | `AdventureRouteAdapter._location_from_map` | jamais exécutée | 9 |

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
| `app/modules/encyclopedia/providers/achievement_provider.py` | `_dungeon_achievement_labels` | jamais exécutée | 17 |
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
<!-- TEST_REGISTRY_TABLES_END -->

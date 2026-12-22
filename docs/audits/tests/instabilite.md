# Tests instables (#630)

## Verdict sur les 53 suspects de #598

**Aucun n'est confirmé instable.** Ils ont été classés sur « rouge puis vert sur le
même commit ». Les 53 viennent de `atlas-doctor-on-demand.yml`, lancé par un
commentaire : GitHub enregistre alors le SHA de `main`, pas celui de la PR testée.
Deux runs du « même commit » testaient donc deux codes différents.

- Avec le SHA réellement testé, lu dans les logs, aucun n'a de passage rouge et de
  passage vert sur le même code.
- 12 ont aussi échoué dans un second workflow sur ce même SHA.
- Sur `main` (`37152e3a`), tous passent à chaque répétition, au calme puis machine
  chargée (6 processus de calcul pour 4 cœurs), Linux, un processus neuf par passage.

Ces échecs étaient du code en cours d'écriture, corrigé depuis : aucun défaut actif à
signaler. Limite : le hasard sous Windows n'est pas exclu par ces répétitions.

## Vrais instables, hors de cette liste

| Test | Cause | État |
|---|---|---|
| `test_achievement_quest_opens_quests_tab_and_preserves_success_context` (#631) | Abandon après 5 s d'un chargement en arrière-plan | Corrigé : 20 passages sous charge, 0 échec |
| `test_alignment_choice_can_be_cleared` (#632) | Même délai fixe | Corrigé : 20 passages sous charge, 0 échec |
| `test_achievement_click_toggles_integrated_right_detail_column` | Même délai ; vu dans deux jobs relancés les 10 et 11/11 | Déjà corrigé dans `main` et renommé |
| `test_three_independent_workers_never_overlap` | Vrai défaut : `PermissionError` à la création du verrou sous Windows, le 09/11 | Déjà corrigé dans `main` : le fichier est écrit après la prise du verrou |

## Règle

`tools/test_audit/stability.py` relance chaque test en échec, 2 fois au plus, dans un
processus neuf. Au-delà de 5 échecs, c'est un incident : rien n'est relancé.

| Résultat | Hors quarantaine | En quarantaine |
|---|---|---|
| Échoue à chaque relance | Bloque : défaut | Bloque : défaut |
| Passe à une relance | Bloque : ouvrir une issue | Ne bloque pas, affiché instable |

- `tools/test_audit/quarantine.json` est la seule liste : test, issue, cause. Elle
  s'affiche dans le résumé de chaque certification de PR.
- Un test instable n'est jamais compté comme réussi, et son module n'est jamais
  réutilisé comme preuve. Un test de l'inventaire critique ne peut pas y entrer.
- La sortie passe par `released`, avec le résultat de
  `python -m tools.test_audit.stability prove <test>` : au moins 20 passages sous
  charge, zéro échec. Un test retiré sans cette preuve bloque la certification.
- La FULL sur `main` ne connaît pas la quarantaine : tout échec y bloque.

## Les 53 suspects

« Passages » : au calme + sous charge, tous verts.

| Module | Test | SHA testé en rouge | Rouge aussi ailleurs | Passages |
|---|---|---|---|---|
| `test_achievements_view` | `test_tall_viewport_continues_loading_until_it_can_scroll` | 715aee81 | – | 20 + 8 |
| `test_components` | `test_shared_dialog_footer_retains_order_and_click_behaviour` | 5b7ead30 | – | 20 + 8 |
| `test_components` | `test_shared_tool_button_keeps_native_state_and_callbacks` | 5b7ead30 | – | 20 + 8 |
| `test_dev_ui_page` | `test_all_ui_families_are_visible_without_local_styles` | cf28e6c7 | oui | 5 + 2 |
| `test_doctor_oss_intelligence` | `test_only_preselected_installed_workflow_tool_runs_with_offline_flags` | d90e937e | – | 20 + 8 |
| `test_doctor_oss_intelligence` | `test_real_optional_trials_are_routed_but_never_auto_executed` | 8d9e83b8 | – | 20 + 8 |
| `test_doctor_oss_intelligence` | `test_workflow_invalid_output_and_timeout_cannot_pass` | d90e937e | – | 20 + 8 |
| `test_doctor_oss_routing` | `test_corrupt_final_decision_cannot_be_silently_qualified` | 8d9e83b8 | – | 20 + 8 |
| `test_doctor_oss_routing` | `test_final_study_decisions_cover_all_ids_without_claiming_execution` | 8d9e83b8 | – | 20 + 8 |
| `test_doctor_oss_routing` | `test_partial_final_decision_section_cannot_claim_complete` | 8d9e83b8 | – | 20 + 8 |
| `test_doctor_oss_routing` | `test_repository_study_covers_all_34_exact_ids` | 8d9e83b8 | – | 20 + 8 |
| `test_ganymede_guide_shell` | `test_first_cawotte_ui_pilot_opens_from_catalog_and_preserves_real_guide` | 95a668f4 | oui | 5 + 2 |
| `test_ganymede_guide_shell` | `test_one_indexed_shell_supports_all_entries_without_loading_routes` | 95a668f4, aa7c6ef7 | oui | 5 + 2 |
| `test_guide_manual_long_layout` | `test_long_canonical_card_scrolls_and_navigation_stays_reachable` | 939d68a1, f91a2aff, fdd25a8f | – | 5 + 2 |
| `test_guide_manual_selected_validation` | `test_last_click_refreshes_completed_state_without_reopening_guide` | 3a54fa7e | – | 5 + 2 |
| `test_guide_preparation_model_qt` | `test_non_material_gates_have_filter_and_no_fake_quantity` | 3a54fa7e | – | 5 + 2 |
| `test_guide_routes_dev` | `test_internal_dependency_must_complete_inside_the_window` | ab94c488 | – | 5 + 2 |
| `test_guide_routes_dev` | `test_real_route_constraints_preserve_both_level_bands_and_incomplete_rewards` | cddf947a | – | 5 + 2 |
| `test_guide_ultime_manual_ui_navigation` | `test_narrow_layout_preserves_named_actions` | aa7c6ef7, d675ecb3, fdd25a8f | oui | 5 + 2 |
| `test_guide_ultime_manual_ui_navigation` | `test_progress_header_is_compact_and_page_is_in_bottom_navigation` | f91a2aff, fdd25a8f | – | 5 + 2 |
| `test_organizer_layout` | `test_first_slot_primary_is_persisted_safely_for_mirror_runtime` | bd62a206 | oui | 20 + 8 |
| `test_organizer_layout` | `test_primary_star_tracks_first_occupied_slot_without_ghost_column` | bd62a206 | oui | 20 + 8 |
| `test_organizer_macro_reliability` | `test_auto_group_restores_favorite_after_invitation_failure` | 32cf5fda, f89d9b0c | – | 20 + 8 |
| `test_organizer_macro_reliability` | `test_direction_last_key_favorite_change_is_interrupted_2_to_8` | 58e58f9d | – | 20 + 8 |
| `test_organizer_macro_reliability` | `test_successful_send_then_hwnd_reassignment_stays_interrupted_2_to_8` | 58e58f9d | – | 20 + 8 |
| `test_organizer_macro_reliability` | `test_zaap_partial_delivery_is_not_reported_complete` | 1a55e7d7, 6ed5ce5c, dd4d52f1 | – | 20 + 8 |
| `test_organizer_macro_reliability` | `test_zaap_restores_favorite_after_chat_failure` | 32cf5fda, f89d9b0c | – | 20 + 8 |
| `test_organizer_macro_reliability` | `test_zaap_stop_between_identity_check_and_restore` | 018e7086, 1a55e7d7, 45333dfa, 6ed5ce5c, dd4d52f1, e373c393, e3836b64 | – | 20 + 8 |
| `test_organizer_mirror_log_report` | `test_click_dispatch_metric_requires_explicit_roster_size` | bdbc39c9 | – | 20 + 8 |
| `test_organizer_mirror_log_report` | `test_key_and_wheel_workers_count_without_ui_2_to_8` | 43e97822 | – | 20 + 8 |
| `test_organizer_mirror_log_report` | `test_mixed_roster_logs_cannot_be_attributed_to_one_size` | 43e97822 | – | 20 + 8 |
| `test_organizer_mirror_ui` | `test_mirror_click_favorite_changed_during_activation_sends_nothing` | 018e7086, 420ca39f, 45333dfa, e373c393, e3836b64 | – | 20 + 8 |
| `test_organizer_mirror_ui` | `test_mirror_keyboard_delivery_two_four_six_eight_and_no_final_gap` | 97815c9c, f13607de | – | 20 + 8 |
| `test_organizer_mirror_ui` | `test_organizer_zaap_new_favorites_stop_at_visible_capacity` | b5700871 | oui | 20 + 8 |
| `test_organizer_next_character` | `test_runtime_handler_honors_mode_and_existing_toggle` | 0797a1c8 | – | 20 + 8 |
| `test_organizer_sendinput` | `test_blocked_native_down_or_wheel_interrupts_without_orphaned_up_2_4_6_8` | f16d088e, f8923eb1 | – | 20 + 8 |
| `test_organizer_sendinput` | `test_busy_down_keeps_matching_up_consumed_after_worker_finishes` | f8923eb1 | – | 20 + 8 |
| `test_organizer_sendinput` | `test_client_click_respects_emergency_stop_before_cursor_move` | f8923eb1 | – | 20 + 8 |
| `test_organizer_sendinput` | `test_delayed_hook_probe_does_not_cancel_next_worker_without_stop` | 264d6bfc, 847321a9 | oui | 20 + 8 |
| `test_organizer_sendinput` | `test_double_callback_consumed_down_owns_both_physical_releases` | f708284a | – | 20 + 8 |
| `test_organizer_sendinput` | `test_physical_source_up_reaches_unity_after_replay_starts` | f8923eb1 | – | 20 + 8 |
| `test_organizer_sendinput` | `test_stale_pointer_generation_never_cancels_replacement_2_to_8` | 264d6bfc, dcd666ab | oui | 20 + 8 |
| `test_organizer_sendinput` | `test_unreadable_pointer_epoch_never_leaks_down_or_up_2_to_8` | 847321a9 | – | 20 + 8 |
| `test_shared_manual_guide_view` | `test_roadbook_uses_only_global_theme_for_combat_and_line_widgets` | 39c6d93f | – | 20 + 8 |
| `test_theme` | `test_shared_buttons_use_one_typography_spacing_and_radius_contract` | e5b0e9a0 | – | 20 + 8 |
| `test_theme` | `test_shared_guide_row_glass_tracks_live_unity_tokens` | e5b0e9a0 | – | 20 + 8 |
| `test_theme_runtime_cache` | `test_focus_border_has_same_geometry_as_idle_navigation` | e0239749 | – | 20 + 8 |
| `test_theme_runtime_cache` | `test_guide_and_success_selection_borders_do_not_shift_rows` | df3e5da4 | – | 20 + 8 |
| `test_unity_palette` | `test_color_module_does_not_import_qt_or_game_runtime` | cf28e6c7 | oui | 20 + 8 |
| `test_unity_palette` | `test_ganymede_reader_geometry_is_indexed_for_future_integration` | 147051f0 | oui | 20 + 8 |
| `test_unity_palette` | `test_indexed_module_dimensions_match_existing_constraints` | cf28e6c7 | oui | 20 + 8 |
| `test_unity_skin` | `test_global_widget_families_and_focus_stay_themable` | 39c6d93f | – | 20 + 8 |
| `test_unity_skin` | `test_unity_glass_surfaces_obey_global_color_overrides` | 39c6d93f | – | 20 + 8 |

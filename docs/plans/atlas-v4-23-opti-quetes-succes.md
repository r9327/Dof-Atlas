# V4-23 — Optimisation Quêtes & Succès

Contrat source : #489. Base d'observation : `65462e5e163a132003e0dee0772be39caac8a836`. Dépendances : V4-21 #524, V4-22 #525. État : préparation, NOT_RUN.

## Points d'entrée candidats
- `app/pages/lazy_quests_page.py`
- `app/modules/encyclopedia/views/achievements_view.py`
- `app/modules/encyclopedia/providers/memory_bound_achievement_provider.py`

## Stratégie de réalisation
Mesurer séparément recherche, filtre, premier détail utile froid et détail chaud sur données identiques. Réutiliser les providers compacts, cache borné et préchauffage existants; ne corriger que les hotspots attribués. Conserver intégralité des résultats et progression; ne pas reporter le coût au premier clic. Coordonnée SQL chez V4-19, cycle de vie chez V4-04.

## Vérification ciblée
```powershell
py -3.13 -X utf8 -m tools.atlas_doctor agent plan app/pages/lazy_quests_page.py app/modules/encyclopedia/views/achievements_view.py app/modules/encyclopedia/providers/memory_bound_achievement_provider.py --structural --base-ref origin/main --json --compact --startup
py -3.13 -m unittest tests.test_lazy_quests_page_performance tests.test_lazy_quests_detail_cache tests.test_achievement_provider_lazy_rewards tests.test_encyclopedia_success_detail_prewarm
```
P95/P99, RSS et pic arbre, recherche ≤200 ms et détail chaud ≤300 ms en protocole comparable; aucun gain sans mesure.

Revalider HEAD, dépendances, chemins, consommateurs et règles avant édition ; ajuster le lot au plan Doctor réel et Graphify exact-SHA. Les tests sont des candidats non exécutés. Garder Draft, comportement existant, données et contrats ; ni fonctionnalité nouvelle ni certification implicite. Le contrat #489 demeure l'autorité ; pas de registre d'état parallèle.

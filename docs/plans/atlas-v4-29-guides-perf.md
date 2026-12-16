# V4-29 — Optimisation Guides

Contrat source : #495. Base d'observation : `65462e5e163a132003e0dee0772be39caac8a836`. Dépendances : V4-27 #530, V4-28 #531. État : préparation, NOT_RUN.

## Points d'entrée candidats
- `app/modules/encyclopedia/views/guides_view.py`
- `app/modules/encyclopedia/views/guide_ultime_universal_view.py`
- `app/modules/encyclopedia/providers/memory_bound_guide_provider.py`
- `tools/benchmark_atlas_exhaustive.py`

## Stratégie de réalisation
Mesurer séparément le catalogue, le premier contenu utile, le changement d'étape, les détails et les cycles Home, pour deux guides optimisés et des guides Ganymède réellement intégrés. Réutiliser le laboratoire Doctor; distinguer profilage instrumenté et mesures normales. Inspecter les décodages images, constructions de widgets, caches bornés et chargements à la demande. Préserver intégralement les routes, les données, le suivi et les fonctionnalités existantes. Corriger uniquement les coûts prouvés par A/B, sans doubler les moteurs.

## Vérification ciblée
```powershell
py -3.13 -X utf8 -m tools.atlas_doctor agent plan app/modules/encyclopedia/views/guides_view.py app/modules/encyclopedia/views/guide_ultime_universal_view.py app/modules/encyclopedia/providers/memory_bound_guide_provider.py --structural --base-ref origin/main --json --compact --startup
py -3.13 -m unittest tests.test_guide_continuous_navigation tests.test_guide_progress_deferred_details tests.test_atlas_exhaustive_benchmark tests.test_ganymede_all_guide_stages
``
OPTV-002/032/034/036 : même fixture, effectifs/P50/P95/P99/max, mémoire, contenu utile et non-régression des routes; recette Windows distincte.

Revalider HEAD, dépendances, chemins, consommateurs et règles avant édition ; ajuster le lot au plan Doctor réel et Graphify exact-SHA. Les tests sont des candidats non exécutés. Garder Draft, comportement existant, données et contrats ; ni fonctionnalité nouvelle ni certification implicite. Le contrat #495 demeure l'autorité ; pas de registre d'état parallèle.

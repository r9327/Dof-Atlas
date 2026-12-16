# V4-27 — Guides Ganymède

Contrat source : #493. Base d'observation : `65462e5e163a132003e0dee0772be39caac8a836`. Dépendances : V4-24 #527, V4-25 #528, V4-26 #492. État : préparation, NOT_RUN.

## Points d'entrée candidats
- `app/modules/encyclopedia/views/ganymede_guide_shell.py`
- `app/modules/encyclopedia/services/guide_ganymede_cutover.py`
- `app/modules/encyclopedia/services/guide_imported_manual_runtime_service.py`

## Stratégie de réalisation
Délimiter l'adaptateur Ganymède, conserver les sources, IDs, ordre des étapes, actions, images et prérequis canoniques. Relire #363/#452 intégrées et vérifier les consommateurs avant extraction; ne pas relancer une collecte ni corriger le contenu hors nécessité de compatibilité. Réutiliser le runtime et l'UI communs sans fork.

## Vérification ciblée
```powershell
py -3.13 -X utf8 -m tools.atlas_doctor agent plan app/modules/encyclopedia/views/ganymede_guide_shell.py app/modules/encyclopedia/services/guide_ganymede_cutover.py app/modules/encyclopedia/services/guide_imported_manual_runtime_service.py --structural --base-ref origin/main --json --compact --startup
py -3.13 -m unittest tests.test_ganymede_all_guide_stages tests.test_ganymede_trusted_cutovers tests.test_ganymede_home_catalog tests.test_guide_imported_manual_runtime_service
```
Comparaison des routes et étapes, intégrité des sources, mode hors ligne et recette des fiches effectivement livrées.

Revalider HEAD, dépendances, chemins, consommateurs et règles avant édition ; ajuster le lot au plan Doctor réel et Graphify exact-SHA. Les tests sont des candidats non exécutés. Garder Draft, comportement existant, données et contrats ; ni fonctionnalité nouvelle ni certification implicite. Le contrat #493 demeure l'autorité ; pas de registre d'état parallèle.

# V4-06 — Dev Runtime

Contrat source : #471. Base d'observation : `65462e5e163a132003e0dee0772be39caac8a836`. Dépendances : V4-04 #506, V4-05 #470. État : préparation, NOT_RUN.

## Points d'entrée candidats
- `launch.py`
- `main.py`
- `app/distribution/user_data.py`
- `tools/atlas_doctor_lib/app_ui_smoke_scenario.py`
- `tools/atlas_doctor_lib/parallel_app.py`

## Stratégie de réalisation
Inspecter les points d'entrée source/EXE et les scénarios offscreen existants. Préférer un argument de développement ou un appel de fabrique déjà existante; aucun second shell métier. Le profil de dev doit être temporaire et explicite, isoler données, caches, logs, APPDATA/TEMP quand approprié et empêcher toute écriture dans le profil réel. Ne pas initialiser hooks, capture, réseau ou auto-update sans nécessité. Garder les arguments du vrai EXE et workers compatibles; ne pas imposer de dépendance supplémentaire. Valider d'abord un module pilote V4-07.

## Vérification ciblée
```powershell
py -3.13 -X utf8 -m tools.atlas_doctor agent plan launch.py main.py app/distribution/user_data.py --structural --base-ref origin/main --json --compact --startup
py -3.13 -m unittest tests.test_atlas_doctor_app_ui_smoke tests.test_distribution_user_data tests.test_main_import_startup_boundary
```
Scénario isolé puis intégré avec fixtures identiques, fermeture propre, import des modules non ciblés absent si possible, test d'écriture de profil isolé. Contribue OPTV-039.

Revalider HEAD, dépendances, chemins, consommateurs et règles avant édition ; ajuster le lot au plan Doctor réel et Graphify exact-SHA. Les tests sont des candidats non exécutés. Garder Draft, comportement existant, données et contrats ; ni fonctionnalité nouvelle ni certification implicite. Le contrat #471 demeure l'autorité ; pas de registre d'état parallèle.

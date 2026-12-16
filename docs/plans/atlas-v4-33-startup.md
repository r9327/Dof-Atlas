# V4-33 — Démarrage et préchargement final

Contrat source : #499. Base d'observation : `65462e5e163a132003e0dee0772be39caac8a836`. Dépendances : V4-30 #533, V4-32 #498. État : préparation, NOT_RUN.

## Points d'entrée candidats
- `launch.py`
- `main.py`
- `app/preload.py`
- `app/startup_preflight.py`
- `app/startup_timing.py`
- `app/distribution/startup_trace.py`

## Stratégie de réalisation
Réutiliser les mesures canoniques et séparer lancement, première peinture, première action acceptée, premier résultat utile et fin preload. Examiner imports, initialisations et I/O avant de changer la séquence. Prioriser ce qui est indispensable au Home; différer uniquement les tâches dont le coût n'est pas reporté au premier clic. Préserver arguments source/EXE, workers, single-instance, sécurité, hors-ligne et startup recovery. Aucun deuxième orchestrateur de démarrage.

## Vérification ciblée
```powershell
py -3.13 -X utf8 -m tools.atlas_doctor agent plan launch.py main.py app/preload.py --structural --base-ref origin/main --json --compact --startup
py -3.13 -m unittest tests.test_main_startup_fast_path tests.test_startup_preloader tests.test_startup_preload_window_visibility tests.test_startup_trace_report tests.test_phase8_preload_benchmark_contract
``
OPTV-001/020/021/033 : vrai EXE froid vers Home utilisable P95 ≤3 s, budgets mémoire et premier résultat utile respectés; comparaison A/B froid/chaud.

Revalider HEAD, dépendances, chemins, consommateurs et règles avant édition ; ajuster le lot au plan Doctor réel et Graphify exact-SHA. Les tests sont des candidats non exécutés. Garder Draft, comportement existant, données et contrats ; ni fonctionnalité nouvelle ni certification implicite. Le contrat #499 demeure l'autorité ; pas de registre d'état parallèle.

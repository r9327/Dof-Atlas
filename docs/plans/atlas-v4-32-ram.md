# V4-32 — RAM, caches et fuites mémoire résiduelles

Contrat source : #498. Base d'observation : `65462e5e163a132003e0dee0772be39caac8a836`. Dépendances : V4-09 #511, V4-19 #521, V4-23 #526, V4-29 #532, V4-30 #533, V4-31 #534. État : préparation, NOT_RUN.

## Points d'entrée candidats
- `tools/benchmark_phase8_memory.py`
- `main.py`
- `app/modules/encyclopedia/views/encyclopedia_page.py`
- `tools/atlas_doctor_lib/ram_forensics.py`

## Stratégie de réalisation
Reprendre le sampler canonique et vérifier cohérence snapshots/high-water. Mesurer les cycles 10/20/50, repos stabilisé, mémoire native Qt, caches d'images et process-tree, avec charge DOFUS séparée. Corriger les rétentions résiduelles prouvées via les propriétaires de widgets, signaux, workers et caches; aucune purge des données utilisateur, aucun GC forcé pour dissimuler une fuite. Conserver fidélité Unity, ressources locales et état léger des pages. La mesure doit distinguer mémoire retenue, RSS et pic de processus enfants.

## Vérification ciblée
```powershell
py -3.13 -X utf8 -m tools.atlas_doctor agent plan tools/benchmark_phase8_memory.py main.py app/modules/encyclopedia/views/encyclopedia_page.py --structural --base-ref origin/main --json --compact --startup
py -3.13 -m unittest tests.test_phase8_memory_benchmark_contract tests.test_phase8_lifecycle_extended_contract tests.test_atlas_window_runtime_cleanup tests.test_atlas_lifecycle_soak
``
OPTV-034/036/038 : Home ≤70 Mio, pic arbre ≤180 Mio, zéro fuite confirmée, A/B même environnement, recette Windows réelle.

Revalider HEAD, dépendances, chemins, consommateurs et règles avant édition ; ajuster le lot au plan Doctor réel et Graphify exact-SHA. Les tests sont des candidats non exécutés. Garder Draft, comportement existant, données et contrats ; ni fonctionnalité nouvelle ni certification implicite. Le contrat #498 demeure l'autorité ; pas de registre d'état parallèle.

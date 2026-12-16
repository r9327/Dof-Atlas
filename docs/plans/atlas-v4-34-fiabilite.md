# V4-34 — Fiabilité et robustesse globale

Contrat source : #500. Base d'observation : `65462e5e163a132003e0dee0772be39caac8a836`. Dépendances : V4-20 #523, V4-30 #533, V4-32 #498. État : préparation, NOT_RUN.

## Points d'entrée candidats
- `app/core/json_store.py`
- `app/core/progress_coordinator.py`
- `app/network/application_coordinator.py`
- `app/distribution/user_data.py`
- `app/distribution/health.py`

## Stratégie de réalisation
Valider les incidents sur fixtures isolées: disque plein, lecture seule, accès refusé, verrou, interruption d'écriture, générations JSON/INI, migration, restauration et concurrence. Corriger les causes racines chez les propriétaires, sans changer l'identité, progression, données ni comportement hors-ligne. Coordonner #431 et les contrats natifs existants. Vérifier parcours Windows, clavier, focus, accessibilité et DPI 100/125/150/200; ne pas assimiler un test offscreen à une réception DOFUS.

## Vérification ciblée
```powershell
py -3.13 -X utf8 -m tools.atlas_doctor agent plan app/core/json_store.py app/core/progress_coordinator.py app/network/application_coordinator.py --structural --base-ref origin/main --json --compact --startup
py -3.13 -m unittest tests.test_json_store tests.test_network_runtime_stop_lifecycle tests.test_distribution_user_data tests.test_distribution_first_boot_recovery tests.test_shell_reliability
``
OPTV-041 et contributeur 039/036 : preuves de restauration relues, absence de perte, parcours et charge réels au SHA exact, limites documentées.

Revalider HEAD, dépendances, chemins, consommateurs et règles avant édition ; ajuster le lot au plan Doctor réel et Graphify exact-SHA. Les tests sont des candidats non exécutés. Garder Draft, comportement existant, données et contrats ; ni fonctionnalité nouvelle ni certification implicite. Le contrat #500 demeure l'autorité ; pas de registre d'état parallèle.

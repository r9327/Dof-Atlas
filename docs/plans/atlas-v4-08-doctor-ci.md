# V4-08 — Doctor et CI modulaire

Contrat source : #473. Base d'observation : `65462e5e163a132003e0dee0772be39caac8a836`. Dépendances : V4-02 #504, V4-07 #509. État : préparation, NOT_RUN.

## Points d'entrée candidats
- `tools/agent.py`
- `tools/agent_planner.py`
- `tools/ci_scope_gate.py`
- `tools/doctor_certification.py`
- `tools/atlas_doctor_lib/agent_protocol.py`

## Stratégie de réalisation
Comparer les sélections de tests existantes Agent/Doctor/CI pour le pilote Stuffs et ses consommateurs. Étendre uniquement les propriétaires et scopes manquants; réutiliser le plan structural et les gardes existants, sans nouveau gate. Tester négativement imports interdits, sélection vide, changement de contrat et dérive du SHA. Vérifier les règles de protection GitHub #266 sans modifier les permissions ni contourner les contrôles. Rattacher la réduction de coût CI aux mesures réelles; les cas FULL_REQUIRED restent bloquants selon la politique.

## Vérification ciblée
```powershell
py -3.13 -X utf8 -m tools.atlas_doctor agent plan tools/agent.py tools/agent_planner.py tools/ci_scope_gate.py --structural --base-ref origin/main --json --compact --startup
py -3.13 -m unittest tests.test_agent_scope_tests tests.test_atlas_doctor_agent_protocol tests.test_doctor_certification tests.test_doctor_pr_on_demand
```
OPTV-037/040; couverture cohérente, tests négatifs et positifs, CI conditionnelle sans baisse de sécurité.

Revalider HEAD, dépendances, chemins, consommateurs et règles avant édition ; ajuster le lot au plan Doctor réel et Graphify exact-SHA. Les tests sont des candidats non exécutés. Garder Draft, comportement existant, données et contrats ; ni fonctionnalité nouvelle ni certification implicite. Le contrat #473 demeure l'autorité ; pas de registre d'état parallèle.

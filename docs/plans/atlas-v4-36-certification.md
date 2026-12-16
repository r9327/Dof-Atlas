# V4-36 — Certification globale V3

Contrat source : #502. Base d'observation : `65462e5e163a132003e0dee0772be39caac8a836`. Dépendances : V4-08 #510, V4-23 #526, V4-29 #532, V4-30 #533, V4-31 #534, V4-32 #535, V4-33 #536, V4-34 #537, V4-35 #501. État : préparation, NOT_RUN.

## Points d'entrée candidats
- `PHASE_CERTIFICATION.md`
- `PERFORMANCE_GUARDRAILS.md`
- `docs/doctor_performance_lab.md`
- `tools/doctor_certification.py`
- `tools/atlas_doctor_lib/evidence_hub.py`

## Stratégie de réalisation
Réconcilier la totalité des 43 IDs OPTV de #366 avec leurs propriétaires, preuves et types originaux; conserver 31 règles web, 36 OPT, 50 RAM et 20 constats dans le plan canonique, sans registre concurrent. Vérifier les 25 critères à 4/4 séparément par axe, tous budgets P95/RAM/CPU, les régressions et preuves natives sur le SHA final. Invalider les preuves touchées; réutiliser seulement les preuves non affectées conformément au contrat. Effectuer l'audit par commit puis global et les validations officielles exact-SHA. Ne fermer #367 qu'après transfert exhaustif vérifié, décision de livraison explicite et preuve de non-perte des travaux. Si aucune modification de code n'est requise, limiter le diff de certification aux preuves/documentation utiles; aucun faux gain ni nouveau gate.

## Vérification ciblée
```powershell
py -3.13 -X utf8 -m tools.atlas_doctor agent plan PHASE_CERTIFICATION.md PERFORMANCE_GUARDRAILS.md docs/doctor_performance_lab.md --base-ref origin/main --json --compact --startup
py -3.13 -m unittest tests.test_doctor_certification tests.test_doctor_certification_evidence tests.test_atlas_doctor_gate_reliability tests.test_doctor_optimization_report
``
OPTV-032/043 et synthèse des 43 exigences : cinq axes à 20/20 chacun seulement sur preuves, vrai Windows/DOFUS, états manuels explicites, certification requise et aucun PASS implicite.

Revalider HEAD, dépendances, chemins, consommateurs et règles avant édition ; ajuster le lot au plan Doctor réel et Graphify exact-SHA. Les tests sont des candidats non exécutés. Garder Draft, comportement existant, données et contrats ; ni fonctionnalité nouvelle ni certification implicite. Le contrat #502 demeure l'autorité ; pas de registre d'état parallèle.

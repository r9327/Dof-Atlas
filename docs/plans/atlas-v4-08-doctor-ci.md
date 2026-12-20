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

## Suivi #545 — résilience de la préparation CI des assets pinés

Incident indépendant de #507, suite de #510 : le run [50417391265](https://github.com/r9327/Dof-Atlas/actions/runs/50417391265) sur `4767d877178358854d6471ad0680de89b222fb7a` échoue avant les mesures [RAM](https://github.com/r9327/Dof-Atlas/actions/runs/50417391265/job/155559169964) et les scénarios [Qt](https://github.com/r9327/Dof-Atlas/actions/runs/50417391265/job/155559488086), sur `quest_objectives.json` / `achievement_categories.json` (`The handshake operation timed out`). Les uploads vides sont des conséquences de cette interruption ; les tests spécialisés sont **NOT_RUN**, pas un échec produit. Le job [preload du même SHA](https://github.com/r9327/Dof-Atlas/actions/runs/50417391265/job/155559170032) a vérifié 27 sources 3.7.10.10 et 1976 quêtes. Aucun changement de code application entre les deux têtes #507 concernées.

La préparation canonique `scripts/windows/quest_assets.py` permet désormais un seul rejeu du fichier après un timeout réseau, une réinitialisation ou un abandon de connexion, y compris derrière `URLError`. Le timeout de socket reste de 90 s par essai ; un second échec reste bloquant. La lecture repart de zéro (temporisation de retry non ajoutée) : aucun fichier partiel n'est activé, et ni certificat TLS invalide, ni erreur HTTP, ni problème d'I/O local, ni taille/digest/structure invalide ne déclenchent un retry. Le lock, le téléchargement HTTPS, le contrôle d'intégrité et la publication atomique restent inchangés.

Ownership exact : le script et son test alimentent CI, Quêtes, Guides/Succès, données catalogue, startup/preload et parcours Qt ; l'Agent les retrouve dans le scope `quality_ci`, ce plan dans `project_docs`. Aucune extension générique des fichiers distribution admis ni changement des workflows/conditions de certification. Toute régression de couverture reste bloquante.

Preuves locales du lot (base `508b8f77`, arbre de développement) : 3 tests de récupération/épuisement initialement rouges et 2 tests de mapping initialement rouges ; les 3 suites ciblées passent ensuite (110 tests, 534 sous-tests). Aucun réseau externe utilisé par les tests. Les verdicts Windows de certification, les gains de durée et le comportement DOFUS réel ne sont pas revendiqués. Le suivi reste en brouillon jusqu'à intégration de #507, puis rebase de fait/merge ordinaire de `main` si nécessaire et certification exacte selon la politique.

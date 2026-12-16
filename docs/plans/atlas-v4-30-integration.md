# V4-30 — Atlas Integration

Contrat source : #496. Base d'observation : `65462e5e163a132003e0dee0772be39caac8a836`. Dépendances : V4-10 #512, V4-11 #513, V4-14 #516, V4-17 #519, V4-21 #524, V4-22 #525, V4-27 #530, V4-28 #531, V4-29 #495. État : préparation, NOT_RUN.

## Points d'entrée candidats
- `main.py`
- `app/pages/home_page.py`
- `app/core/progress_coordinator.py`
- `app/network/application_coordinator.py`
- `app/modules/encyclopedia/services/link_service.py`

## Stratégie de réalisation
Les PR précédentes doivent rester intégrées et utilisables au fil des fusions. Ce lot ne reconstruit pas Atlas depuis plusieurs applications: vérifier les raccords réels restants du shell, les liens d'entités, les transitions, la progression, les personnages et les données partagées. Conserver Organizer et ses contrats actuels; vérifier son propriétaire distinct, aucun transfert de branche implicite. Éviter les adaptateurs de compatibilité supplémentaires; si le raccord fonctionne déjà, conserver le code. Une anomalie propre à un module retourne à son propriétaire plutôt que d'élargir ce lot.

## Vérification ciblée
```powershell
py -3.13 -X utf8 -m tools.atlas_doctor agent plan main.py app/pages/home_page.py app/core/progress_coordinator.py --structural --base-ref origin/main --json --compact --startup
py -3.13 -m unittest tests.test_pyside_shell tests.test_shell_reliability tests.test_quest_detail_navigation tests.test_atlas_doctor_app_ui_smoke
``
Smoke de chaque module et parcours croisés, fixtures de progression, profils et réseau; identité, navigation, erreurs et comportement inchangés. Contribue OPTV-039/041/043.

Revalider HEAD, dépendances, chemins, consommateurs et règles avant édition ; ajuster le lot au plan Doctor réel et Graphify exact-SHA. Les tests sont des candidats non exécutés. Garder Draft, comportement existant, données et contrats ; ni fonctionnalité nouvelle ni certification implicite. Le contrat #496 demeure l'autorité ; pas de registre d'état parallèle.

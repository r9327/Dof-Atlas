# V4-27 — Guides Ganymède

Contrat source : #493. Base d'observation : `65462e5e163a132003e0dee0772be39caac8a836`. Dépendances : V4-24 #527, V4-25 #528, V4-26 #492. État : réalisé, voir « Réalisation ».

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

Revalider HEAD, dépendances, chemins, consommateurs et règles avant édition ; ajuster le lot au plan Doctor réel et Graphify exact-SHA. Garder Draft, comportement existant, données et contrats ; ni fonctionnalité nouvelle ni certification implicite. Le contrat #493 demeure l'autorité ; pas de registre d'état parallèle.

## Réalisation
Le code Ganymède est déjà séparé du moteur commun et aucun fichier ne dépasse 430 lignes. Le lot reste donc petit : quatre fonctions trop longues deviennent des étapes nommées, avec les mêmes contrôles et les mêmes messages.

| Fonction | Complexité avant → après |
| --- | --- |
| `select_verified_replacement_path` | 31 → 14 au plus |
| `project_ganymede_continuous_plan` | 30 → 14 au plus |
| `stage_preparation_preview` | 26 → 14 au plus |
| `review_signed_ganymede_start_candidates` | 18 → 14 au plus |

Consommateurs : `guide_provider.py` (choix de la route livrée) et les outils `tools/*ganymede*`. Les sources, les routes signées et le manifeste ne changent pas.

## Preuves
Ancien et nouveau code comparés, 0 écart :
- 20 routes signées réelles et leurs 100 plans, avec 0, 1 ou 2 personnages, étapes cochées et stocks connus ;
- 115 397 routes altérées puis signées à nouveau : 42 764 acceptées et 72 633 refusées par les deux versions ;
- 88 088 fiches de préparatifs, 4 157 revues de départs et 2 078 audits altérés.

## Limites
- `GanymedeGuideShell.show_cawotte_review` n'est appelé que par ses tests : à trancher en V4-31, avec `guide_cawotte_pilot_preview.py`.
- `prepare_ganymede_plan_input` (complexité 17) est laissé tel quel : c'est une suite de contrôles linéaire.
- Aucune lecture réseau ajoutée, aucun gain de vitesse annoncé, progression non touchée.

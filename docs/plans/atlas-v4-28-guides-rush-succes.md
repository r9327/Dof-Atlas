# V4-28 — Guides Rush & Succès

Contrat source : #494. Base d'observation : `65462e5e163a132003e0dee0772be39caac8a836`. Dépendances : V4-24 #527, V4-25 #528, V4-26 #492. État : réalisé, voir « Réalisation ».

## Points d'entrée candidats
- `app/modules/encyclopedia/services/guide_route_planner.py`
- `app/modules/encyclopedia/services/guide_shared_route_contract.py`
- `app/modules/encyclopedia/services/guide_ultime_generated_service.py`
- `app/modules/encyclopedia/views/guide_ultime_generated_view.py`

## Stratégie de réalisation
Identifier les entrées/sorties des deux générateurs existants au SHA intégrant #458/#462. Conserver ordre, prérequis, identités d'étape, résultats et stratégie métier; ne pas régénérer les itinéraires sans nécessité. Séparer moteur, adaptateurs et UI seulement si les contrats et consommateurs le permettent; réutiliser les propriétaires et le runtime commun.

## Vérification ciblée
```powershell
py -3.13 -X utf8 -m tools.atlas_doctor agent plan app/modules/encyclopedia/services/guide_route_planner.py app/modules/encyclopedia/services/guide_shared_route_contract.py app/modules/encyclopedia/services/guide_ultime_generated_service.py --structural --base-ref origin/main --json --compact --startup
py -3.13 -m unittest tests.test_guide_route_planner tests.test_guide_shared_route_contract tests.test_guide_ultime_final_coverage_catalog tests.test_guide_routes_dev
```
Fixtures déterministes, sorties comparées et couverture des générateurs distincte; pas de nouveau parcours ni de modification métier.

Revalider HEAD, dépendances, chemins, consommateurs et règles avant édition ; ajuster le lot au plan Doctor réel et Graphify exact-SHA. Les tests sont des candidats non exécutés. Garder Draft, comportement existant, données et contrats ; ni fonctionnalité nouvelle ni certification implicite. Le contrat #494 demeure l'autorité ; pas de registre d'état parallèle.

## Réalisation
Les générateurs Rush et Succès (#458, #462) partagent déjà un seul moteur de parcours. Le lot isole leur calcul de leurs entrées et sorties, sans relancer ni modifier un parcours.

| Élément | Avant | Après |
| --- | --- | --- |
| Ordre des actions d'un bloc (contrôles, stock, visites, recherche) | dans `optimiser-actions-quetes.py`, 1 297 lignes, avec la lecture des données et l'export | `ordonner-actions.py`, 368 lignes, sans fichier ni export ; la commande passe à 950 lignes |
| `generated_route_review_cards` (lecture d'un export) | une fonction, complexité 55 | étapes nommées, 14 au plus |
| `native_action_review_cards` (lecture d'un calcul) | complexité 25 | 14 au plus |
| `assert_source_fidelity` (route partagée) | complexité 25 | 14 au plus |

Consommateurs : `generer-guides-atlas.py` et `verifier-bilan-parcours.py` gardent les mêmes points d'accès. Le nouveau fichier est déclaré dans l'inventaire de certification et dans le lot Doctor, qui exigent une liste exacte.
Retiré : `map_changes`, une fonction d'une ligne sans aucun appel.

## Preuves
Ancien et nouveau code comparés, 0 écart, messages d'erreur compris :
- 285 000 lectures d'exports Rush et Succès altérés et 285 000 lectures de calculs, acceptées ou refusées ;
- 119 000 contrôles de fidélité sur les guides de la suite de tests ;
- 2 225 blocs tirés au hasard, recherche exacte et recherche bornée.

## Limites
- Les vrais exports Ultime et Rush ne sont pas dans le dépôt : la preuve porte sur les exports de test. La génération complète reste NOT_RUN.
- `_shared_action_order` et `order_team_actions` (complexité 16) sont laissés tels quels.
- Aucun gain de vitesse annoncé, progression non touchée.

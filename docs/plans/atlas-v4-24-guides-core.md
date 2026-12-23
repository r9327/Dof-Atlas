# V4-24 — Guides Core

Contrat source : #490. Base d'observation : `65462e5e163a132003e0dee0772be39caac8a836`. Dépendances : V4-18 #520, V4-20 #523, V4-21 #524, V4-22 #525. État : réalisé, voir « Réalisation ».

## Points d'entrée candidats
- `app/modules/encyclopedia/providers/guide_provider.py`
- `app/modules/encyclopedia/services/guide_shared_route_contract.py`
- `app/modules/encyclopedia/services/guide_route_planner.py`
- `app/modules/encyclopedia/models/guide.py`

## Stratégie de réalisation
Inventorier les types de guides, leurs données, adaptateurs et contrats de route actuels. Distinguer provider, moteur et consommateur sans nouveau moteur; conserver sources canoniques, IDs d'étape, données et résultats. Identifier les chevauchements avec #458/#462 au SHA intégré avant modification. Ne pas recalculer ni réécrire les guides. V4-25 possède runtime, V4-26 UI, V4-27/28 adaptateurs spécifiques.

## Vérification ciblée
```powershell
py -3.13 -X utf8 -m tools.atlas_doctor agent plan app/modules/encyclopedia/providers/guide_provider.py app/modules/encyclopedia/services/guide_shared_route_contract.py app/modules/encyclopedia/services/guide_route_planner.py --structural --base-ref origin/main --json --compact --startup
py -3.13 -m unittest tests.test_guide_shared_route_contract tests.test_guide_route_planner tests.test_guide_ultime_stable_progress_keys tests.test_guide_catalog_step_index
```
Fixtures comparatives de routes, IDs stables, contrats de source et imports; preuve que les consommateurs existants restent compatibles.

Revalider HEAD, dépendances, chemins, consommateurs et règles avant édition ; ajuster le lot au plan Doctor réel et Graphify exact-SHA. Les tests sont des candidats non exécutés. Garder Draft, comportement existant, données et contrats ; ni fonctionnalité nouvelle ni certification implicite. Le contrat #490 demeure l'autorité ; pas de registre d'état parallèle.

## Réalisation
Base : `main` après la fusion de #464 (suivi interactif des guides). Fonctionnalités, données et progression inchangées.

### Qui fait quoi
| Rôle | Fichiers |
|---|---|
| Données canoniques | `data/encyclopedia/guides/` et `data/routes/guide_ultime_manual/`, un fichier par guide ; profils relus des Dofus dans `guide_path_profile_data.py` ; choix éditoriaux du catalogue dans `guide_catalog_editorial.py` |
| Lecture des guides | `guide_provider.py` (complet), `memory_bound_guide_provider.py` (à la demande), `guide_summary_rows.py` (résumés du cache compact) |
| Contrat d'un guide importé | `guide_shared_route_contract.py` : une fonction par règle, étape par étape |
| Présentation d'une quête | `guide_quest_{text,start,rewards,preparation,solution}.py` ; `guide_quest_view_model.py` reste le point d'entrée stable |
| Préparatifs | `guide_preparation_model.py` : lignes structurées, textes, métiers et prérequis séparés |
| Génération du catalogue | `guide_catalog_builder.py`, `guide_catalog_steps.py`, `guide_path_profiles.py`, `guide_criterion_references.py` |
| Moteur de parcours | `adventure_route_engine.py` et `guide_route_planner.py`, moteur unique ; aucun ajout |

Runtime Ultime/Rush : L29 (#528). Écrans : L30 (#529). Adaptateurs par type de guide : L31 et L32.

### Changements
- `guide_quest_view_model.py` passe de 1 345 à 99 lignes, `memory_bound_guide_provider.py` de 1 173 à 860, `guide_catalog_builder.py` de 1 111 à 979, `guide_path_profiles.py` de 1 099 à 698. Tous les fichiers du lot sont sous 1 000 lignes.
- `project_authorized_guide` (complexité 161) et `card_claims` (73) sont découpées en étapes nommées, dans le même ordre de contrôle et avec les mêmes messages.
- Code mort retiré, nom recherché dans tout le dépôt : `guide_level_text`, `guide_prerequisites`, `step_prerequisites`, `related_quests`, `QuestRelatedInfo`, `_unique_refs`, `_guide_step_keys`, `_explicit_start_map_path`, `_entity_ref_payload`, `GuideProvider.resolve_step`, `GuideProvider.get_linked_entities`, `AdventureRouteEngine._same_location`, `AdventureRouteEngine.metrics_for_naive_sequence`, `QF_RE` et cinq listes de noms jamais lues dans les profils Dofus.

### Preuves de parité
- Contrat importé : 60 000 guides valides ou abîmés au hasard, même résultat ou même message d'erreur avant et après (135 messages distincts atteints).
- Préparatifs : 60 000 fiches au hasard, dont des fiches compressées, même résultat.
- Données réelles : présentation des 1 976 quêtes et des 26 guides complets, puis cache compact des guides construit depuis le même état de cache : empreintes identiques.
- Profils Dofus et alias : égaux champ par champ.

### Limites
- Aucun gain de vitesse ou de mémoire n'est annoncé : le lot ne change que l'organisation.
- `GuideRoutePlanner` n'est appelé que par ses tests. Il est documenté comme socle du futur planificateur : conservé.
- Preuves OPTV : aucune propre à ce lot. Mesures Linux seulement ; recette Windows regroupée dans #502.

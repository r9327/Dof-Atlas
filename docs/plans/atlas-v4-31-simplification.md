# V4-31 — Atlas Simplification

Contrat source : #497. Base d'observation : `65462e5e163a132003e0dee0772be39caac8a836`. Dépendances : V4-30 #496. État : préparation, NOT_RUN.

## Points d'entrée candidats
- `main.py`
- `app/core`
- `app/services`
- `app/ui`
- `app/modules/encyclopedia`

## Stratégie de réalisation
Le nettoyage local fait partie de chaque lot; cette PR ne traite que les liaisons historiques résiduelles et réellement inutilisées après intégration. Obtenir Graphify exact-SHA, confirmer imports, chargements dynamiques, noms de ressources, packaging, hooks et consommateurs tests. Supprimer uniquement avec preuve; ne pas retirer une compatibilité persistante encore utile ni les assets/licences nécessaires. Aucun quota de lignes ni refactor esthétique. Si plusieurs familles de suppression indépendantes sont identifiées, diviser avant de travailler.

## Vérification ciblée
```powershell
py -3.13 -X utf8 -m tools.atlas_doctor agent plan main.py --structural --base-ref origin/main --json --compact --startup
py -3.13 -m unittest tests.test_atlas_integrity tests.test_main_startup_import_boundaries tests.test_atlas_doctor_graph_audit tests.test_atlas_lifecycle_soak
``
OPTV-011/032/043 : inventaire des consommateurs, preuve avant/après, tests et métriques de complexité/dépendances; absence de régression.

Revalider HEAD, dépendances, chemins, consommateurs et règles avant édition ; ajuster le lot au plan Doctor réel et Graphify exact-SHA. Les tests sont des candidats non exécutés. Garder Draft, comportement existant, données et contrats ; ni fonctionnalité nouvelle ni certification implicite. Le contrat #497 demeure l'autorité ; pas de registre d'état parallèle.

# V4-11 — Crafts & Métiers

Contrat source : #476. Base d'observation : `65462e5e163a132003e0dee0772be39caac8a836`. Dépendances : V4-07 #509, V4-08 #510, V4-09 #511. État : préparation, NOT_RUN.

## Points d'entrée candidats
- `app/pages/craft_page.py`
- `main.py`
- `app/core/craft_selection.py`
- `local_dofus_data/compatibility_adapter.py`

## Stratégie de réalisation
Isoler create_craft_page sans dupliquer CraftPage. Distinguer preload consommable, providers de recettes, sélection et UI. Conserver les recettes, IDs, choix et compatibilité, y compris offline; ne pas déplacer les coûts vers la première recherche. Identifier les éventuels sous-lots Core/UI seulement si le graphe réel montre des propriétaires indépendants. Les optimisations SQL partagées appartiennent à V4-19. Ne pas introduire de second cache ou de moteur métier.

## Vérification ciblée
```powershell
py -3.13 -X utf8 -m tools.atlas_doctor agent plan app/pages/craft_page.py main.py app/core/craft_selection.py --structural --base-ref origin/main --json --compact --startup
py -3.13 -m unittest tests.test_craft_lightweight_import_boundary tests.test_craft_minimal_lazy tests.test_craft_compatibility_adapter tests.test_craft_adapter_release
```
OPTV-003/032/036 : mêmes résultats de recherche et recette, profils isolés, reprise et annulation preload, mesures avant/après.

Revalider HEAD, dépendances, chemins, consommateurs et règles avant édition ; ajuster le lot au plan Doctor réel et Graphify exact-SHA. Les tests sont des candidats non exécutés. Garder Draft, comportement existant, données et contrats ; ni fonctionnalité nouvelle ni certification implicite. Le contrat #476 demeure l'autorité ; pas de registre d'état parallèle.

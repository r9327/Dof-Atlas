# V4-03 — Atlas Shell

Contrat source : #468. Base d'observation : `65462e5e163a132003e0dee0772be39caac8a836`. Dépendances : V4-01 (#466 / #503). État : préparation, NOT_RUN.

## Points d'entrée vérifiés dans l'arbre
- `main.py`
- `app/pages/home_page.py`
- `app/ui/components.py`
- `app/ui/theme.py`

## Stratégie de réalisation
AtlasWindow contient déjà page_indexes, page_widgets, page_factories, register_page, show_page et switch_to_page. Distinguer composition/navigation (ce lot) de création/destruction et readiness (V4-04). Extraire un petit bloc cohérent seulement lorsque ses consommateurs sont prouvés; garder les routes historiques et l'ordre des signaux, les placeholders existants, les imports différés et le comportement Home. Les points create_encyclopedia_page et create_organizer_page restent propriétaires de leurs dépendances jusqu'à leurs lots. Aucun déplacement massif de main.py.

## Vérification ciblée
```powershell
py -3.13 -X utf8 -m tools.atlas_doctor agent plan main.py app/pages/home_page.py app/ui/components.py --structural --base-ref origin/main --json --compact --startup
py -3.13 -m unittest tests.test_pyside_shell tests.test_shell_reliability tests.test_main_startup_import_boundaries tests.test_shell_home_character_compact
```
Snapshot des routes et parcours Home/paramètres, nav par onglet et retour, imports startup, absence de nouveau coût. Graphify et sources avant/après; OPTV-022.

Les chemins et tests sont des candidats issus de l'inventaire Git, non un reçu Doctor ni une preuve de couverture. Revalider HEAD, dépendances, consommateurs et règles avant édition ; ajuster le lot au plan réel, utiliser Graphify exact-SHA pour toute opération structurelle. Les tests ne sont pas exécutés à ce stade. Garder Draft, comportement existant, données et contrats ; ni fonctionnalité nouvelle ni certification implicite. Le contrat #468 demeure l'autorité ; pas de registre d'état parallèle.

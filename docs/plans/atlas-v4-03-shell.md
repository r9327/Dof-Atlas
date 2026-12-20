# V4-03 — Atlas Shell

Contrat source : #468. Base intégrée : `ff836bf484fbf51ebc6e2e18cda896b48fb7ee00`. Prérequis intégrés : V4-01 (#503), correctifs Doctor/CI (#510). État : lot de composition implémenté et testé de façon ciblée, sans certification de phase.

## Points d'entrée vérifiés dans l'arbre
- `main.py`
- `app/pages/home_page.py`
- `app/ui/components.py`
- `app/ui/theme.py`

## Stratégie de réalisation
AtlasWindow contient déjà page_indexes, page_widgets, page_factories, register_page, show_page et switch_to_page. Distinguer composition/navigation (ce lot) de création/destruction et readiness (V4-04). Extraire un petit bloc cohérent seulement lorsque ses consommateurs sont prouvés; garder les routes historiques et l'ordre des signaux, les placeholders existants, les imports différés et le comportement Home. Les points create_encyclopedia_page et create_organizer_page restent propriétaires de leurs dépendances jusqu'à leurs lots. Aucun déplacement massif de main.py.

## Lot livré
`AtlasWindow.build_top_nav` partage la construction des trois boutons Bestiaire, Outils et Stuffs avec une petite fonction locale. Les menus, routes et valeurs par défaut gardent leurs callbacks (`open_encyclopedia_tab`, `open_tools_tab`, `open_stuffs_tab`), leur ordre et leurs identifiants. `AtlasWindow` reste propriétaire de l'état. Accueil, Réglages, fabrique de pages, cycle de vie, chargement, raccourcis et tray ne sont pas modifiés ; la création/destruction et readiness relèvent de V4-04.

## Vérification structurelle et fonctionnelle
- Préflight Doctor READY/HARD sur `81a3761f513078b8691cdd44ffc38cebdf29162b` (fusion locale de la vraie base #510). Graphify EXACT avant, puis EXACT sur `c668b03b05f87147f0539fe9635719f374798c8f`, arbre identique au commit de code `83ac12479cbd38b547f4bb60fce6d4b8ab4e09e5`. Après extraction : 81 liens confirmés autour de `main.py` sur deux niveaux, aucune relation incertaine ni propriétaire manquant. Ces preuves précèdent le présent complément documentaire.
- 81 tests et 4 sous-tests ciblés verts sur le lot de code. Les tests de composition vérifient ordre, libellés, routes et clics par défaut ; le contrôle de démarrage vérifie les imports différés. Qt hors écran : AtlasWindow, parcours Donjons, Crafts et PvM, et retour Accueil après chacun. Le tray et le runtime natifs étaient neutralisés.
- Commande du rejeu ciblé (pytest collecte aussi le test fonctionnel d'isolation des imports) :

```powershell
py -3.13 -m pytest -q tests/test_unity_skin.py::UnitySkinTests::test_shell_top_navigation_preserves_menu_order_and_route_callbacks tests/test_main_startup_import_boundaries.py::test_import_main_keeps_heavy_runtime_modules_out_of_startup tests/test_pyside_shell.py tests/test_shell_reliability.py tests/test_shell_home_character_compact.py
```

## OPTV-022 et limites
Le découpage JavaScript par page est sans objet pour cette barre Qt native : ses boutons et menus sont assemblés en Python dans `main.py`. L'équivalent Atlas est déjà la fabrique de pages à chargement différé et son contrat `tests/test_main_startup_import_boundaries.py`. Ce lot n'ajoute pas de chargement JavaScript ni ne modifie les fabriques. Ce contrôle ne mesure pas un gain de clic, de démarrage EXE ou de RAM.

Aucune recette réelle DOFUS/Windows ni certification FULL n'est revendiquée. Le contrôle cumulatif reste suivi par #502/#539. Les jobs obligatoires GitHub restent la preuve de livraison du SHA publié ; le contrat #468 demeure l’autorité.

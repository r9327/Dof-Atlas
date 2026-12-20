# V4-14 — Outils

Contrat source : #479. Base d'observation : `65462e5e163a132003e0dee0772be39caac8a836`. Dépendances : V4-11 (PR #513), V4-13 (PR #515). Préparation / NOT_RUN.

## Points d'entrée candidats
- `main.py`
- `app/pages/craft_page.py`
- `app/ui/world_scan_panel.py`

## Stratégie de réalisation
Inventorier les entrées Outils réellement câblées et distinguer modules fonctionnels et placeholders. Isoler les points d'entrée sans réimplémenter Crafts/Cartographie; préserver les services existants et ne pas réintroduire Zaap supprimé d'Organizer. Vérifier les routes de navigation.

## Vérification ciblée
```powershell
py -3.13 -X utf8 -m tools.atlas_doctor agent plan main.py app/pages/craft_page.py app/ui/world_scan_panel.py --structural --base-ref origin/main --json --compact --startup
py -3.13 -m unittest tests.test_pyside_shell tests.test_craft_minimal_lazy tests.test_world_scan_async_loading
```

Tests candidats, non exécutés. Revalider HEAD, dépendances, chemins, consommateurs et règles avant édition ; plan Doctor réel et Graphify exact-SHA obligatoires pour le structurel. Préserver données, comportement, UI Unity, `character:<id>`, offline et budgets #366. Contrat #479 = autorité ; aucune nouvelle fonctionnalité, aucun registre concurrent. Draft jusqu'aux preuves et à la certification requises.

## Inventaire exact-SHA (base `415678b57f91`)
Le menu Outils (`main.py`) a quatre entrées :
- **Crafts** : page `Craft` (V4-11, `create_craft_page`) ; module réel.
- **Map monde** : page `Scan Monde` (V4-13, `create_world_scan_page`) ; module réel.
- **Chasse au trésor** et **Ocre** : placeholders « En travaux » (`show_placeholder`, `AtlasUnavailablePage`) ; aucun module derrière.

Zaap n'est ni dans le menu ni dans les routes, et il n'est pas réintroduit.

## Réalisation
Défaut corrigé : la liste des onglets était écrite deux fois (menu de la barre de navigation et sous-navigation dans `open_tools_tab`), et le routage était une suite de `if` par libellé. Une seule table la remplace :
- `TOOLS_TAB_PAGES` : onglet → page réelle ;
- `TOOLS_TAB_PLACEHOLDERS` : onglet → message ;
- `TOOLS_TABS` : ordre du menu, dérivé des deux tables.

Le menu, la sous-navigation et `open_tools_tab` lisent cette table. Les pages Craft et Cartographie ne sont pas réimplémentées ; seuls leurs points d'entrée sont routés. Libellés, ordre, messages et groupe « Outils » sont inchangés.

## Preuves (Linux offscreen)
- `tests/test_tools_navigation.py` : ordre des quatre onglets, route vers `Craft` / `Scan Monde` dans le groupe Outils, placeholders et leurs messages, libellé inconnu sans effet. Il échoue sans la table.
- `test_unity_skin` (menus réels), `test_doctor_quick_app_probe`, `test_pyside_shell`, `test_craft_minimal_lazy`, `test_world_scan_async_loading`, `test_main_startup_fast_path`, `test_ui_universal_contract` : 185 OK.

## Limites
Aucune fonctionnalité Chasse au trésor ou Ocre n'est créée (hors contrat). La dépendance V4-13 (#515) n'est pas encore fusionnée, mais ce lot ne touche pas son code : il route seulement vers `Scan Monde`, dont le point d'entrée ne change pas.

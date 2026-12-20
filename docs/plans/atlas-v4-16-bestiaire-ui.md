# V4-16 — Bestiaire UI

Contrat source : #481. Base d'observation : `65462e5e163a132003e0dee0772be39caac8a836`. Dépendances : V4-15 (PR #517). Préparation / NOT_RUN.

## Points d'entrée candidats
- `app/modules/encyclopedia/views/encyclopedia_page.py`
- `app/modules/encyclopedia/widgets/entity_link_button.py`
- `app/ui/entity_link_roles.py`

## Stratégie de réalisation
Après V4-15 identifier les vues réelles et distinguer placeholders des fonctionnalités. Isoler leur montage et cycle de vie, réutiliser composants Unity; pas de création de fiche ou d'interface inexistante. Mesurer virtualisation OPTV-023 si liste réelle.

## Vérification ciblée
```powershell
py -3.13 -X utf8 -m tools.atlas_doctor agent plan app/modules/encyclopedia/views/encyclopedia_page.py app/modules/encyclopedia/widgets/entity_link_button.py app/ui/entity_link_roles.py --structural --base-ref origin/main --json --compact --startup
py -3.13 -m unittest tests.test_encyclopedia_page tests.test_entity_link_roles tests.test_pyside_shell
```

Tests candidats, non exécutés. Revalider HEAD, dépendances, chemins, consommateurs et règles avant édition ; plan Doctor réel et Graphify exact-SHA obligatoires pour le structurel. Préserver données, comportement, UI Unity, `character:<id>`, offline et budgets #366. Contrat #481 = autorité ; aucune nouvelle fonctionnalité, aucun registre concurrent. Draft jusqu'aux preuves et à la certification requises.

## Constat exact-SHA (base `b5f23401614c`)
Aucune vue Bestiaire réelle à isoler. `EncyclopediaPage.ensure_tab_loaded` remplace chacun des quatre onglets Bestiaire par la même page « Module en préparation » (`AtlasUnavailablePage`, `EncyclopediaUnavailableBestiary`). Elle est montée à la demande et déjà couverte par `tests/test_truthful_module_availability.py`. Pas de liste, de fiche ni de widget Bestiaire : pas de montage, pas de cycle de vie à extraire, pas de virtualisation à mesurer (OPTV-023 sans objet).

ATV4-162 (code) et ATV4-164 (recette) sont reportés sur décision du mainteneur (`allow_deferral` dans #481), avec suivi dans #558. Aucune interface n'est créée.

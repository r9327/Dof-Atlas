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

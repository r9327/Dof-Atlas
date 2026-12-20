# V4-15 — Bestiaire Core

Contrat source : #480. Base d'observation : `65462e5e163a132003e0dee0772be39caac8a836`. Dépendances : V4-05 (PR #507), V4-08 (PR #510), V4-09 (PR #511). Préparation / NOT_RUN.

## Points d'entrée candidats
- `app/modules/encyclopedia/views/encyclopedia_page.py`
- `app/core/entity_identity.py`
- `local_dofus_data/compatibility_adapter.py`

## Stratégie de réalisation
Localiser d'abord les capacités Bestiaire réellement présentes et leurs propriétaires. Les noms de providers dédiés n'ont pas été confirmés; ne pas en inventer. Extraire uniquement données/recherche/filtres existants et contrat d'identité partagé, sans fonctionnalité de bestiaire nouvelle. OPTV-004/005.

## Vérification ciblée
```powershell
py -3.13 -X utf8 -m tools.atlas_doctor agent plan app/modules/encyclopedia/views/encyclopedia_page.py app/core/entity_identity.py local_dofus_data/compatibility_adapter.py --structural --base-ref origin/main --json --compact --startup
py -3.13 -m unittest tests.test_entity_link_roles tests.test_encyclopedia_page tests.test_data_store
```

Tests candidats, non exécutés. Revalider HEAD, dépendances, chemins, consommateurs et règles avant édition ; plan Doctor réel et Graphify exact-SHA obligatoires pour le structurel. Préserver données, comportement, UI Unity, `character:<id>`, offline et budgets #366. Contrat #480 = autorité ; aucune nouvelle fonctionnalité, aucun registre concurrent. Draft jusqu'aux preuves et à la certification requises.

## Constat exact-SHA (base `bb226d4d51e4`)
Il n'existe aucune capacité Bestiaire à isoler. Pas de provider, de service, de modèle, de données, de recherche ni de filtre « monstres », « donjons », « archimonstres » ou « avis de recherche » dans `app/`, `local_dofus_data/` ou `main.py`. Le code Bestiaire se limite à :
- `app/modules/encyclopedia/constants.py` : libellés des quatre onglets, `BESTIARY_TABS`, `encyclopedia_tab_group`, `encyclopedia_visible_tabs`. C'est déjà du Core sans Qt, et c'est couvert par `tests/test_encyclopedia_page.py`.
- `EncyclopediaPage.ensure_tab_loaded` : la page « Module en préparation » (`EncyclopediaUnavailableBestiary`), couverte par `tests/test_truthful_module_availability.py`.
- Les entrées de menu dans `main.py` (`bestiary_menu`).

Conformément à la stratégie (« ne pas inventer de providers »), aucun code n'est extrait ni créé : il n'y a rien à isoler, et en créer serait une fonctionnalité nouvelle, hors contrat. ATV4-152 (code) est donc sans objet à cette base. Il faut l'accord du propriétaire du contrat #480 pour le reporter (`allow_deferral`) ou le clore sans objet. OPTV-004/005 : sans objet tant qu'aucune donnée Bestiaire n'est chargée.

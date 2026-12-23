# V4-21 — Quêtes

Contrat source : #487. Base d'observation : `65462e5e163a132003e0dee0772be39caac8a836`. Dépendances : V4-18 (PR #520), V4-19 (PR #521), V4-20 (PR #523), toutes fusionnées. Base de réalisation : `origin/main` `0618583f26d01aabcd2c6348bd81bc3afb621367`.

## Points d'entrée candidats
- `app/pages/lazy_quests_page.py`
- `app/modules/encyclopedia/providers/quest_provider.py`
- `app/modules/encyclopedia/widgets/quest_detail_view.py`

## Stratégie de réalisation
Distinguer catalogue compact et détails, séparer montage/navigation du shell sans modifier contenu, identités ni logique de progression. Préserver la recherche, les caches et liens externes au module.

## Vérification ciblée
```powershell
py -3.13 -X utf8 -m tools.atlas_doctor agent plan app/pages/lazy_quests_page.py app/modules/encyclopedia/providers/quest_provider.py app/modules/encyclopedia/widgets/quest_detail_view.py --structural --base-ref origin/main --json --compact --startup
py -3.13 -m unittest tests.test_lazy_quests_page_performance tests.test_quest_detail_view tests.test_quest_detail_navigation tests.test_quest_source_boundaries
```

Revalider HEAD, dépendances, chemins, consommateurs et règles avant édition ; plan Doctor réel et Graphify exact-SHA obligatoires pour le structurel. Préserver données, comportement, UI Unity, `character:<id>`, offline et budgets #366. Contrat #487 = autorité ; aucune nouvelle fonctionnalité, aucun registre concurrent. Draft jusqu'aux preuves et à la certification requises.

## Inventaire (ATV4-211)
- **Lancement** : `app/pages/quests_page.py` (page canonique, matérialisation paresseuse des grands catalogues) et `app/pages/lazy_quests_page.py` (détail chargé en tâche de fond, cache de recherche). Les deux héritent de `app/pages/_quests_page_impl.py`.
- **Constat** : `_quests_page_impl.py` faisait **1 496 lignes**, au-delà du plafond de 1 000 lignes de la refonte Doctor (#555), règle `atlas/file-over-1000-lines` du ratchet. Ce fichier mélangeait quatre responsabilités : montage et lancement de la page, recherche et filtres, navigation par hiérarchie et fil d'Ariane, rendu HTML des fiches.
- **Consommateurs** : `encyclopedia_page.py` et `session_manager_pyside.py` (via `quests_page.QuestsPage`) ; des tests importent des noms depuis `_quests_page_impl` (`normalize_owned_items`, `owned_item_identifier`, `save_owned_item_quantity`, `linkify_travel_coordinates`, `travel_command_from_url`, `achievement_context_section`, `clear_layout`, `quest_detail_html`) ou patchent `_quests_page_impl.quest_detail_html`.
- **Garde-fous épinglés sur le texte du fichier** : polices des fiches, fil d'Ariane, matérialisation paresseuse de la hiérarchie, styles centralisés, identité `character:<id>`, imports paresseux.
- Aucune exigence Opti V3 (OPTV) n'est rattachée à ce lot dans #487.

## Réalisation (ATV4-212)
Découpage à comportement constant, aucune ligne de logique réécrite :
- `app/pages/quest_hierarchy_panel.py` (≈ 390 lignes) : `QuestHierarchyMixin` (construction du splitter hiérarchie/détail, repli de colonne, matérialisation catégorie → série → quête, sélection, fil d'Ariane, focus) et les constantes `HIERARCHY_*_ROLE` / `QUEST_HIERARCHY_*_WIDTH`. `QuestsPage(QuestHierarchyMixin, QWidget)` : mêmes noms de méthodes, donc les sous-classes et appelants ne changent pas. Les attributs de l'hôte sont déclarés sous `TYPE_CHECKING` pour pyright, sans effet à l'exécution.
- `app/pages/quest_detail_html.py` (≈ 360 lignes) : rendu HTML des fiches (prérequis, étapes, objectifs, récompenses, succès, guides, coordonnées) et persistance des objets possédés, avec l'accès paresseux au view-model.
- `app/pages/_quests_page_impl.py` (855 lignes au découpage, moins de 760 après le retrait du code mort) garde le montage, la recherche, la sélection, la progression et le panneau d'objets. Il **réexporte explicitement** chaque nom déplacé, pour que la surface d'import d'avant reste identique.
- `quests_page.py` importe ses réexports depuis leurs nouveaux modules. `app/ui/ui_registry.py` liste les deux nouveaux fichiers parmi les consommateurs UI Quêtes. Propriété : les deux modules sont rattachés à `encyclopedia_quests`.
- **Garde-fous** : repointés vers le fichier qui porte désormais le code, sans aucune assertion retirée. Trois sont étendus aux nouveaux fichiers : absence de `setStyleSheet` et de style local, absence de repli implicite sur un slot de personnage, imports paresseux.

## Preuves (ATV4-213)
- `tests/test_quests_page_split.py` (nouveau) vérifie trois choses : chaque fichier fait ≤ 1 000 lignes ; la navigation est héritée du mixin et n'est plus redéfinie dans la page ; chaque nom d'avant se résout vers le même objet. Sur main : 1 échec et 4 erreurs ; avec le lot : OK.
- Tests du plan (`test_lazy_quests_page_performance`, `test_quest_detail_view`, `test_quest_detail_navigation`, `test_quest_source_boundaries`) : OK.
- Les 33 modules qui touchent la page Quêtes (IDs, filtres, détails, progression, accès intermodules) et les 101 modules qui lisent `app/pages` ou les registres UI : **mêmes échecs que main, aucun nouveau**. Les 12 échecs préexistants, identiques sur main, viennent de l'environnement Linux : shell PySide (délais macro, Organizer) et `test_domain_mock_case`.
- **Ratchet statique** :
  - atlas, ruff et vulture : PASS. `file-over-1000-lines` passe de 64 598 à 63 091, F401 de 75 à 74, imports inutilisés vulture de 3 à 2.
  - pyright : aucune nouvelle dette du lot. Le `reportMissingImports` de `tools/atlas_doctor_lib/webengine_lifecycle_scenario.py` est identique sur main ; il vient d'un module optionnel absent localement.

## Audit de #524 : suite donnée
Base : `origin/main` `1d7ea2da`. Graphe Graphify du commit exact `b5a27b61b` : aucun appelant pour chaque fonction retirée ; recherche du nom dans tout le dépôt : seulement les rapports d'audit.

| Point | Suite |
|---|---|
| SHA de `quests_enriched.json` différent du contrat | Corrigé. L'historique tranche : le contrat décrivait l'état du 09/09 (`9ee134eee`) ; sept corrections voulues des quêtes (25 et 26/11, jusqu'à `6847299d3`) ont changé le fichier sans le contrat. Données inchangées, contrat remis à jour, test ajouté. |
| `context_previous_ids`, `_criterion_quest_ids` | Retirées, avec les deux index de contexte que plus rien ne lisait. |
| `QuestDetailView.open_entity`, `_decode_packed_positive_varints`, `on_hide_done_toggled` | Retirées. |
| `refresh_quest_items_panel` | Retirée avec le panneau d'objets caché et les six fonctions qu'elle seule appelait. Ce panneau ne pouvait pas s'afficher : il utilisait `quest_items_layout`, créé nulle part. L'enregistrement des quantités (`save_owned_item_quantity`) est gardé et testé. Deux garde-fous lisaient le texte de ce panneau : la règle est gardée (ligne d'objet partagée, aucun compteur brut) et vise le code qui affiche les lignes. |
| Import `owned_item_identifier` | Gardé : réexport utilisé par `tests/test_owned_items_normalization.py`. |
| Cycle d'imports de `quest_catalog`, 74 fichiers dépendants, complexité de `QuestCatalog._load_source` | Reporté : #665. |
| Reste du code mort Quêtes de `docs/audits/tests/code-mort.md` | Reporté : #665. |

## Recette (ATV4-214)
Manuelle Windows : `DEFERRED` vers le suivi commun #502, qui décrit le scénario Quêtes ATV4-214. Les preuves hors écran ne la certifient pas.

## Limites
- `atlas_integrity full` (PowerShell) n'est pas exécutable sous Linux : NOT_RUN localement, couvert par la CI.
- Lot de découpage, sans gain de performance revendiqué.

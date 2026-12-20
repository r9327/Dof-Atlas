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

## Réalisation (base `bb226d4d51e4`)
Périmètre réel après Doctor : Craft est déjà isolé à la base (`CraftPage` dans `app/pages/craft_page.py`, résolveur paresseux `_resolve_craft_page`, préchargement compact dans un processus jetable `app.craft_preload`, sélection dans `app/core/craft_selection.py`). Pas de scission Core/UI : aucun propriétaire indépendant ne le justifie.

- **Défaut de structure corrigé** : la règle « ce préchargement peut-il hydrater la page ? » était écrite deux fois, dans `AtlasWindow.create_craft_page` et dans `CraftPage.hydrate_runtime`, avec un écart (`_lazy_items is True` côté shell, valeur vraie côté page). Elle vit désormais une seule fois : `app.craft_preload.craft_preload_ready`, appelée par les deux. Le shell n'importe ce module qu'à la création de la page Craft (aucun coût de démarrage).
- Recettes, IDs, sélection, compatibilité hors ligne, SQL partagé (V4-19) et contrat du constructeur `CraftPage` inchangés.

### OPTV-003 — dédoublonnage des appels
Craft n'appelle aucune API réseau : la recherche interroge la base SQLite locale. Dédoublonnage existant : frappe regroupée (minuteur 120 ms), mémo `item_lookup_cache` pour les recherches d'objets par nom, compteur de génération qui jette les lots de résultats périmés, préchargement unique (`start_preload` ne relance pas une tâche en cours). Aucune action supplémentaire justifiée sans mesure : une requête identique répétée coûte une lecture SQLite locale bornée à 160 lignes.

## Preuves (Linux offscreen)
- `tests/test_craft_minimal_lazy.py` : `test_shell_and_page_share_one_preload_readiness_rule` (8 cas : shell et page doivent décider pareil) échoue sans la règle partagée.
- Suites craft (`tests/test_craft_*`), démarrage et préchargement (`test_main_startup_fast_path`, `test_startup_resource_contracts`, `test_runtime_async_startup`, `test_application_runtime_characterization`, `test_functional_preload_v2`, `test_shell_reliability`, `test_performance_guardrails`, `test_pyside_shell`) : 185 tests OK.

## Limites
Pas de mesure avant/après : le changement ne touche aucun chemin chaud. La recette Windows (ATV4-114) reste NOT_RUN et regroupée dans #502.

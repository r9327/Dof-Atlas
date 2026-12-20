# V4-07 — Stuffs — module pilote

Contrat source : #472. Base d'observation : `65462e5e163a132003e0dee0772be39caac8a836`, reprise sur `main@374e541b` (V4-06 #508 fusionnée). Dépendances : V4-06 #471 satisfaite. État : implémenté ; recette Windows ATV4-074 NOT_RUN (#502).

## Points d'entrée candidats
- `app/pages/equipment_page.py`
- `main.py`
- `app/core/item_identity.py`
- `app/ui/components.py`

## Stratégie de réalisation
Tracer la fabrique create_equipment_page et les services réellement nécessaires à la page. Utiliser cette fabrique depuis le shell et le lancement de dev, sans dupliquer l'UI. QtWebEngine ne doit rester importé qu'à la demande; préserver stockage, identité et parcours utilisateur. Identifier les éventuelles fonctionnalités déjà provisoires plutôt que les développer. Valider le contrat de création/activation/release issu V4-04 sur Stuffs; ne pas généraliser à d'autres modules tant que ce pilote ne marche pas.

## Vérification ciblée
```powershell
py -3.13 -X utf8 -m tools.atlas_doctor agent plan app/pages/equipment_page.py main.py app/core/item_identity.py --structural --base-ref origin/main --json --compact --startup
py -3.13 -m unittest tests.test_equipment_deferred_start tests.test_main_startup_import_boundaries tests.test_pyside_shell
```
Comparer ouverture froide/chaude et retour Home, imports, données et interactions réelles; mode isolé sans profil utilisateur. Vérifier aucune activation Chromium au démarrage global. Contribue OPTV-032/034/036/039.

Revalider HEAD, dépendances, chemins, consommateurs et règles avant édition ; ajuster le lot au plan Doctor réel et Graphify exact-SHA. Les tests sont des candidats non exécutés. Garder Draft, comportement existant, données et contrats ; ni fonctionnalité nouvelle ni certification implicite. Le contrat #472 demeure l'autorité ; pas de registre d'état parallèle.

## Lot livré
- `app/dev_runtime.py` : `SHELL_ENTRIES` ouvre Stuffs par l'action de menu réelle `AtlasWindow.open_stuffs_tab` (sous-navigation Stuffs, section PvM par défaut, `--section PvP|Builders`), en isolé comme en intégré, au lieu d'un `show_page` qui sautait la sous-navigation et la section. Les autres modules gardent `show_page` ; `--section` hors entrée de menu est refusé (code 2).
- `--cycle` (avec `--smoke`) : retour Accueil, contrôle que le shell rend la page à sa fabrique paresseuse (`release_reconstructible_page`, `release_runtime`), que l'ancienne page Qt est détruite, puis réouverture par la même entrée et nouvelle instance.
- Rapport JSON : `section`, `nav_group`, `subnav_visible`, `webengine_loaded` (aucun module `PySide6.QtWebEngine*` importé), `cycle`.
- Aucune modification de `app/pages/equipment_page.py`, de `main.py` ni des données : interface et logique équipement inchangées, pilote limité à Stuffs (pas de généralisation).

## Consommateurs et limites
- Consommateurs : développeurs via `python -m app.dev_runtime --module Equipement` ; tests `tests/test_dev_runtime.py`. La page reste créée par `AtlasWindow.create_equipment_page`.
- Fonctionnalités du critère d'acceptation absentes de la page actuelle et **non développées** (fonctionnalités constantes) : choix de personnage, recherche et liste d'équipements. La page Équipement actuelle n'offre qu'un titre, la section (PvM/PvP/Builders) et l'ouverture de Huzounet dans le navigateur externe ; le builder intégré est désactivé. Ces critères sont donc vérifiés comme « parcours inchangé », pas comme fonctions nouvelles.
- `--cycle` ne réussit que pour les pages reconstructibles (Stuffs, Craft, Quêtes, Dev UI) ; Almanax, par exemple, n'est pas libéré par le shell et rend 1, ce qui est le comportement réel.

## Preuves locales
Linux, Python 3.13, Qt 6.12.0 offscreen, 27 sources vérifiées.
- Isolé `--module Equipement --section PvP --cycle --smoke` : sortie 0, EquipmentPage courante, section PvP, groupe Stuffs, sous-navigation visible, WebEngine non chargé, cycle libération/destruction/réouverture vrai, préchargements IDLE.
- Intégré `--section Builders --cycle --smoke --integrated` : même résultat après préchargement réel (`quests` READY), aucune trace d'exception.
- `tests/test_dev_runtime.py` 9/9 ; mutation (Stuffs hors `SHELL_ENTRIES`) → 2 échecs. `tests.test_equipment_deferred_start`, `tests.test_main_startup_import_boundaries` OK.

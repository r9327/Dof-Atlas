# V4-06 — Dev Runtime

Contrat source : #471. Base d'observation : `65462e5e163a132003e0dee0772be39caac8a836` ; base d'implémentation `main@38106d835530657680abf1aae61537e166b27214` (V4-04 #506 et V4-05 #507 fusionnées). Dépendances : V4-04 #506, V4-05 #470. État : implémenté, preuve locale ; recette humaine NOT_RUN.

## Points d'entrée candidats
- `launch.py`
- `main.py`
- `app/distribution/user_data.py`
- `tools/atlas_doctor_lib/app_ui_smoke_scenario.py`
- `tools/atlas_doctor_lib/parallel_app.py`

## Stratégie de réalisation
Inspecter les points d'entrée source/EXE et les scénarios offscreen existants. Préférer un argument de développement ou un appel de fabrique déjà existante; aucun second shell métier. Le profil de dev doit être temporaire et explicite, isoler données, caches, logs, APPDATA/TEMP quand approprié et empêcher toute écriture dans le profil réel. Ne pas initialiser hooks, capture, réseau ou auto-update sans nécessité. Garder les arguments du vrai EXE et workers compatibles; ne pas imposer de dépendance supplémentaire. Valider d'abord un module pilote V4-07.

## Vérification ciblée
```powershell
py -3.13 -X utf8 -m tools.atlas_doctor agent plan launch.py main.py app/distribution/user_data.py --structural --base-ref origin/main --json --compact --startup
py -3.13 -m unittest tests.test_atlas_doctor_app_ui_smoke tests.test_distribution_user_data tests.test_main_import_startup_boundary
```
Scénario isolé puis intégré avec fixtures identiques, fermeture propre, import des modules non ciblés absent si possible, test d'écriture de profil isolé. Contribue OPTV-039.

Revalider HEAD, dépendances, chemins, consommateurs et règles avant édition ; ajuster le lot au plan Doctor réel et Graphify exact-SHA. Les tests sont des candidats non exécutés. Garder Draft, comportement existant, données et contrats ; ni fonctionnalité nouvelle ni certification implicite. Le contrat #471 demeure l'autorité ; pas de registre d'état parallèle.

## Lot livré

`app/dev_runtime.py` ouvre un seul module par la fabrique réelle d'Atlas :

```powershell
py -3.13 -m app.dev_runtime --module Equipement            # isolé, interactif
py -3.13 -m app.dev_runtime --module Almanax --integrated  # préchargement complet
py -3.13 -m app.dev_runtime --module Craft --smoke --report out.json
```

- **Même fabrique, aucun second runtime.** Une sous-classe d'`AtlasWindow` ne surcharge que trois points d'entrée : préchargement global de démarrage (conservé avec `--integrated`), tray et services post-préchargement (runtime/hooks, capture réseau, Almanax et Équipement différés). La page est créée par `show_page`, donc par la même entrée `page_factories` ; sa préparation à la demande (Quêtes, Craft) reste celle d'Atlas. `main.py`, `launch.py` et l'EXE ne changent pas ; `SingleInstanceGuard` n'est pas pris, une instance de dev peut donc coexister avec l'application réelle.
- **Profil isolé.** Avant tout import de `app`, `DOFUS_ATLAS_USER_ROOT` (profils, configuration, routes, journaux, SQLite Carte), `APPDATA`, `LOCALAPPDATA`, `TEMP`/`TMP` et `XDG_*` (caches Qt/Almanax) pointent vers un profil de dev, temporaire par défaut ou explicite avec `--profile` (marqueur `.atlas-dev-profile`). Refus fermés : profil sous `LOCALAPPDATA`/`APPDATA` `DofusAtlas`, sous `data/` du dépôt, sur un `DOFUS_ATLAS_USER_ROOT` réel ou un dossier non vide non marqué ; refus aussi si `app.constants` a été importé avec une autre racine.
- **Smoke.** `--smoke` ouvre le module dans la boucle Qt, vérifie qu'il est courant et que sa factory est consommée, ferme proprement (événements vidés avant `deleteLater`) et sort en 0/1, 3 au délai `--timeout`, 2 pour un module inconnu ou un profil refusé.

## Consommateurs et limites

Consommateurs : développeurs et agents (lancement d'un module, base du pilote V4-07) ; aucun consommateur produit. Hors périmètre : les caches dérivés de sources sous `.cache/` du checkout restent partagés (adressés par signature des sources, sans données joueur) ; les rediriger toucherait ~17 sites propriétaires d'autres lots. Pas de fixtures de données joueur inventées : le profil vide est la fixture commune aux deux modes. Offscreen Linux/Windows ≠ rendu natif ou DOFUS réel.

## Preuves locales (Linux, Python 3.13.18, Qt 6.12.0 offscreen, 27 sources Doduda vérifiées)

- Smoke isolé des 9 pages d'`AtlasWindow` : Accueil `HomePage`, Organizer `OrganizerPage`, Scan Monde `WorldScanPanel`, Craft `CraftPage`, Quêtes `EncyclopediaPage`, Équipement `EquipmentPage`, Almanax, Paramètres, Dev UI `DevUiPage` : tous courants, factory consommée, sortie 0, aucune trace d'exception. Préchargement global IDLE ; seuls Craft et Quêtes lancent leur propre préparation, comme dans Atlas.
- Intégré : Almanax `--integrated --smoke`, préchargement réel (`quests` READY) puis ouverture à `readyForMainWindow`, sortie 0.
- `tests/test_dev_runtime.py` (6 tests) : redirections et refus de profil, surcharges limitées aux services, processus réel isolé avec un faux profil utilisateur (`HOME`, `APPDATA`, `LOCALAPPDATA`, `XDG_*`) resté vide et `git status` inchangé, module inconnu fermé. Mutation (sans redirection de `DOFUS_ATLAS_USER_ROOT`) : les deux tests processus échouent.
- La recette humaine ATV4-064 reste NOT_RUN, regroupée dans #502/#539.

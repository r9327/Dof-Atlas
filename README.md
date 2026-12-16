# Organizer

Organizer est une application Windows pour piloter jusqu’à huit fenêtres DOFUS Unity. Elle conserve l’ordre et les raccourcis des slots, le favori, la sélection radiale, les actions suivant et précédent, les macros et leur vitesse, Miroir avec armement explicite, l’auto-groupe et les trajets.

## Installation et lancement

Prérequis de développement : Windows x64, Python 3.13 et Git LFS pour récupérer les icônes du dépôt.

```powershell
git lfs pull
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --require-hashes --no-deps -r requirements-pyside.txt
.\.venv\Scripts\python.exe launch.py
```

La version portable se lance avec `Organizer.exe`. Le jeu doit être ouvert pour détecter les fenêtres et exécuter les actions. Quand une session DOFUS est lancée avec des droits élevés, Windows peut refuser le pilotage depuis une application moins privilégiée.

## Macros et camembert

Cliquez sur **Macro**, puis sur une commande pour l’activer ou la désactiver. Pour Switch Clique et Switch clic x2, cliquer sur la commande ouvre la saisie si aucun raccourci n’est enregistré. Le badge à droite permet de changer le raccourci. Miroir garde son activation séparée des commandes classiques.

Maintenez le raccourci du camembert (F2 si vous l’avez configuré), pointez le centre, puis relâchez pour restaurer Organizer, même sans fenêtre DOFUS. Les secteurs de jeu passent par le moteur de switch avec les mêmes contrôles de destination et d’arrêt. Instantané tente d’abord une activation directe Win32, confirmée par le focus réel, puis conserve le chemin de secours borné en cas de refus. Le changement de personnage seul n’ajoute pas de délai de stabilisation fixe. La cadence du chat et les délais de fiabilité des clics restent fixes. Désarmer Miroir rend la navigation disponible dès la fin du worker annulé ; un Stop urgence nécessite toujours Relancer.

## Données et migration

Organizer écrit ses profils, favoris et journaux dans `%LOCALAPPDATA%\DofusOrganizer\user`. Au démarrage, il copie les fichiers disponibles depuis `%LOCALAPPDATA%\DofusAtlas\user` lorsque les fichiers de destination sont absents. Pour un checkout Atlas avec des réglages dans `data` et `config`, passer sa racine avec `--import-atlas-user-root CHEMIN`. `--user-root CHEMIN` choisit un autre dossier Organizer.

Les fichiers copiés contiennent le profil et l’ordre des personnages, les identités de classe déjà vérifiées. Les fonds personnels nettoyés sont importés lorsqu’ils sont disponibles. Les index JSON et INI sont reconstruits à partir des fenêtres détectées. Les profils source et les journaux de progression du jeu restent dans leur dossier d’origine. Conserver une copie du dossier de données Organizer pour sauvegarder les réglages.

## Architecture

`launch.py` est le point d’entrée. Il monte les quatre panneaux de l’interface dans une fenêtre Qt et charge le moteur Win32 à l’arrivée des sessions. `app/pages/organizer` contient les interactions, `app/core` et `app/services` les réglages et la persistance, `app/input`, `app/macros` et `app/windows` les actions et leur cycle de vie. La fonction Zaap, son catalogue, sa calibration et son moteur ont été retirés. Trajet accepte uniquement une commande `/travel x,y` explicite. Les fichiers Zaap existants des utilisateurs ne sont ni importés ni supprimés. L’application fonctionne sans service réseau annexe.

## Build, tests et déploiement

```powershell
.\.venv\Scripts\python.exe -m pip install ruff==0.17.6 mypy==1.19.1 pytest==9.1.1 pyinstaller==6.16.0
$env:QT_QPA_PLATFORM = 'offscreen'
$env:ORGANIZER_USER_ROOT = Join-Path $env:TEMP ('organizer-tests-' + [guid]::NewGuid())
.\.venv\Scripts\python.exe -m ruff check --select E9,F63,F7,F82 app launch.py tools tests
.\.venv\Scripts\python.exe -m pytest -q tests
.\.venv\Scripts\python.exe tools\build_organizer.py
```

La compilation produit `dist\Organizer` et vérifie le démarrage de l’exécutable. Distribuer le dossier complet, y compris `_internal`. Pour une mise à jour, fermer Organizer puis remplacer le dossier du programme. Le stockage utilisateur est indépendant du dossier d’installation.

Le benchmark CI `Organizer-Startup-Benchmark` fournit dix démarrages source et dix démarrages portables, avec temps Python jusqu’à la boucle Qt, durée totale du processus (incluant 500 ms d’observation et sa fermeture), RAM du processus et CPU au repos hors écran (P50/P95/P99, rang le plus proche). Il ne mesure pas la latence DOFUS ni le CPU des hooks actifs. L’index JSON/INI est régénéré lorsque son contenu ou la révision de l’un des fichiers change ; son horodatage indique la dernière publication, pas le dernier scan.

Le [compte rendu d’extraction](docs/organizer/extraction.md) documente la revue de dépendances et la transition CI.

## Recette Windows et feuille de route

Valider sur DOFUS Unity la détection et la réorganisation, les raccourcis, le sélecteur radial, l’auto-groupe, Miroir et l’arrêt d’urgence avec 1, 2, 4, 6 et 8 fenêtres. Inclure les pertes de focus, le changement de favori et les échelles DPI utilisées. Les tests hors écran vérifient les contrats Qt et Win32 simulés. La réception des entrées en jeu et la latence nécessitent cette recette native.

[Lexend amont](https://github.com/google/fonts/tree/e2332cf862ac3145c0ee5f24f04f4c1819b2410b/ofl/lexend) est livré avec sa [licence SIL OFL](app/assets/themes/dofus_unity/fonts/OFL.txt). Aucune licence racine n’est publiée. DOFUS et les marques associées appartiennent à leurs titulaires. Organizer est un projet indépendant.

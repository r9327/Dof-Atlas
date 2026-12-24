# Dofus Atlas

Dofus Atlas est une application Windows en Python/PySide6 qui réunit une
encyclopédie hors ligne, le suivi de progression, des guides et itinéraires,
des outils de cartographie et des fonctions d’assistance au jeu.

> **État du projet : développement actif.** Les contrats de données, les
> parcours Windows et la distribution évoluent encore. Une CI verte sur une
> pull request ne remplace pas la certification du SHA finalement fusionné.

## Fonctionnalités

- encyclopédie à chargement différé : quêtes, succès, équipements et données locales ;
- Guide Ultime structuré avec prérequis, navigation et progression persistante ;
- cartographie, trajets et raccourcis de zaaps ;
- gestion de personnages, équipements, artisanat et macros ;
- capture réseau optionnelle avec séparation explicite des privilèges ;
- Atlas Doctor et Graphify pour planifier, diagnostiquer et valider les changements.

## Prérequis

- Windows x64 ;
- CPython 3.13 ;
- les dépendances verrouillées dans `requirements-pyside.txt`.

Installation assistée :

```powershell
scripts\windows\Install_Dofus_Atlas.bat
```

Installation développeur :

```powershell
py -3.13 -m venv .venv
.venv\Scripts\python -m pip install --require-hashes --no-deps -r requirements-pyside.txt
```

Lancez ensuite `DOFUS.bat`. Le lanceur vérifie Python et les dépendances,
prépare les caches en arrière-plan, puis démarre l’application. Les journaux de
démarrage sont écrits dans `logs/start_log.txt`.

## Développer sans perdre de temps

Le point d’entrée commun aux humains et aux agents IA est
[`AI_ENTRYPOINT.md`](AI_ENTRYPOINT.md). Le cycle normal reste ciblé :

```powershell
py -3.13 -X utf8 -m tools.atlas_doctor agent plan <chemins> --base-ref HEAD --json
# modification bornée
py -3.13 -X utf8 -m tools.atlas_doctor agent check <chemins> --base-ref HEAD --run-tests --json
py -3.13 -X utf8 -m tools.atlas_doctor agent validate <chemins> --base-ref HEAD --json
```

N’exécutez pas FULL à chaque modification. Utilisez les tests ciblés et FAST
pendant le développement ; les gates larges et la certification exacte-SHA
restent réservées aux étapes prévues par [`PHASE_CERTIFICATION.md`](PHASE_CERTIFICATION.md).

Règles essentielles :

- ne jamais masquer un échec avec `skip`, `xfail`, ignore ou seuil affaibli ;
- ne jamais conclure qu’un fichier est mort à partir du graphe seul ;
- protéger les données utilisateur, notamment `data/local/zaaps.json` ;
- distinguer `PASS`, `REVIEW`, panne d’environnement et certification finale.

Consultez [« Livrer une PR »](PHASE_CERTIFICATION.md#livrer-une-pr) avant d’ouvrir une PR.

## Documentation

Une doc courte par sujet, tenue à jour avec le code : [architecture](docs/architecture.md),
[interface](docs/ui.md), [guides](docs/guides.md), [Organizer](docs/organizer.md),
[données](docs/donnees.md), [tests et CI](PHASE_CERTIFICATION.md),
[outils](docs/outils.md), [distribution](docs/distribution.md),
[vitesse et mémoire](DEVELOPMENT_GUARDRAILS.md#17-performance). Corrigez la doc du sujet dans
la même PR, sans en ajouter une. Feuille de route : issue #671.

`tools/install_rtk.ps1` est un réglage Codex manuel et facultatif : ni l'app, ni Doctor, ni
la CI n'en ont besoin.

## Licence et marques

Aucune licence racine n’est publiée dans ce dépôt à ce jour. La visibilité
publique du code ne vaut donc pas autorisation générale de réutilisation ou de
redistribution. Dofus et les marques associées appartiennent à leurs titulaires
respectifs ; ce dépôt ne se présente pas comme un produit officiel.

# Architecture : où est quoi

App Windows, Python 3.13 et PySide6. Un module se comprend et se modifie seul.

## Carte

| Dossier | Rôle |
|---|---|
| `launch.py`, `main.py` | lancement et fenêtre principale |
| `app/preload.py`, `app/background_work.py` | préchargement et tâches de fond |
| `app/core/` | identité, sauvegardes, verrous, état d'exécution |
| `app/services/` | services partagés entre écrans |
| `app/pages/` | Accueil, Personnages, Stuffs, Crafts, Almanax, Organizer |
| `app/modules/encyclopedia/` | Quêtes, Succès, Guides |
| `app/ui/` | thème et composants communs, voir `docs/ui.md` |
| `app/cartography/`, `local_dofus_data/` | carte et données locales du jeu |
| `app/macros/`, `app/input/`, `app/windows/` | Organizer, voir `docs/organizer.md` |
| `app/network/` | suivi réseau, voir `docs/donnees.md` |
| `app/distribution/` | lanceur et mises à jour, voir `docs/distribution.md` |
| `tools/`, `tests/` | outils de dev, voir `docs/outils.md`, et tests |

Dans l'Encyclopédie : `models` → `providers` (lecture) → `services` (règles) → `views` et
`widgets` (affichage).

## Règles

- Dépendances dans un seul sens : cœur → services → interface. `app/` n'importe jamais
  `tools/`.
- Une responsabilité, un propriétaire. Chercher l'existant avant d'ajouter; remplacer
  l'ancien chemin au lieu d'en garder deux.
- L'interface n'écrit pas les sauvegardes : elle passe par le service.
- Un module n'utilise pas le code interne d'un autre. Ce qui sert à plusieurs va dans
  `app/core`, `app/services` ou `app/ui`.
- Charger au clic, libérer en quittant. Rien de lourd à l'import ni sur le thread Qt.
- Une tâche de fond a un propriétaire, un arrêt et un résultat ignoré si l'écran a changé.
- Pas de nouvelle couche, version `v2`, façade ou cadre générique sans besoin prouvé.
- Pas de fichier fourre-tout : on découpe par responsabilité, pas par nombre de lignes.

## Démarrage

`launch.py` → `main.py` → Accueil visible → préchargement contrôlé. L'Accueil n'attend
jamais les modules lourds. Budgets : `DEVELOPMENT_GUARDRAILS.md` § 17.

## Lancer un seul module

`py -3.13 -m app.dev_runtime --module Equipement` ouvre un module dans la vraie fenêtre. Seul mode de
développement par module; pas de copie d'écran parallèle.

## Avant un déplacement ou une suppression

Graphe du SHA exact et consommateurs confirmés (`AI_ENTRYPOINT.md` § Graphify), y compris signaux Qt,
imports calculés, données, scripts et EXE. Sans preuve, on ne supprime pas.

## Suite

V4 : modules séparés. V4.1 : alléger chaque module, avec mesures avant et après. Détail
et ordre : issue #671.

# Données : sources, sauvegardes et réseau

## Règles

- Ne rien inventer : ni ID, ni coordonnée, ni prérequis. Une donnée absente reste
  marquée absente.
- Savoir ce qu'on touche avant de l'éditer : contenu canonique, sauvegarde du joueur,
  cache ou artefact généré.
- Une seule source par donnée. Corriger quelques lignes prouvées plutôt que tout
  régénérer.
- Un fichier généré se corrige par son générateur.

## Où sont les données

| Quoi | Où | Nature |
|---|---|---|
| Quêtes, succès | `data/encyclopedia/quests/` | canonique ou généré, selon le fichier |
| Guides et extractions Ganymède | `data/encyclopedia/guides/` | canonique et extraits |
| Route Guide Ultime | `data/routes/guide_ultime_manual/` | canonique, verrouillée |
| Carte du monde | `data/cartography/`, `data/dofus_atlas_world.db` | canonique |
| Images | `data/images/`, `data/encyclopedia/images/` | Git LFS |
| Protocole réseau | `data/network/` | mappings vérifiés, et recherche à part |
| Zaaps du joueur | `data/local/zaaps.json` | **personnel, protégé** |
| Caches | `.cache/` | jetables, jamais commités |

`data/large_file_contracts.json` donne l'empreinte, le générateur et les consommateurs
des gros fichiers.

## Données du jeu

Version épinglée et vérifiée par SHA-256 : `quest_assets_lock.json` et
`craft_assets_lock.json`, dans `scripts/windows/`. Outil d'origine : `tools/doduda/`.

```powershell
py -3.13 -m scripts.windows.quest_assets --download
py -3.13 -m scripts.windows.craft_seed --download
```

Changer de version du jeu : nouveau verrou, nouvelles empreintes, puis contrôle des
écarts. Jamais de téléchargement silencieux au démarrage.

## Sauvegardes du joueur

- Clé unique : `character:<id_dofus>` (`app/core/character_identity.py`). Les anciennes
  clés se lisent, elles ne s'écrivent plus.
- Écriture partagée : verrou, relecture, modification, écriture atomique, annonce du
  changement, fin du verrou (`app/core/progress_coordinator.py`, `json_store.py`).
- Un fichier illisible est mis de côté, jamais écrasé par du vide.
- Changer un format exige une lecture de l'ancien et un test.
- App installée : `%LOCALAPPDATA%/DofusAtlas/user`. Les mises à jour n'y touchent pas.

## Suivi réseau de la progression

Lecture seule du trafic serveur vers client, optionnelle. Conformité aux règles d'Ankama
à trancher : #586.

- Un mapping sert seulement si son empreinte correspond exactement au client installé.
  Pas de « dernier connu », pas de reprise d'une autre version.
- La calibration, depuis l'Accueil, demande au moins deux quêtes distinctes et n'écrit
  aucune progression.
- Seule une fin de quête reconnue valide une quête. L'absence dans un relevé ne décoche
  jamais rien.
- Les droits administrateur restent dans un processus de capture séparé.
- Jamais dans Git : capture, contenu de paquet, adresse IP, session, nom de personnage.
- `data/network/protocol_research/` garde des pistes et n'est jamais lu par l'app.

État local, sans capture : `py -3.13 -m app.network.protocol_status`. Procédure complète :
`data/network/protocol_mappings/README.md`.

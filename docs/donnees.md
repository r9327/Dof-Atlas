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
`craft_assets_lock.json`, dans `scripts/windows/`. Les données viennent de
`dofusdude/dofus3-main`.

```powershell
py -3.13 -m scripts.windows.quest_assets --download
py -3.13 -m scripts.windows.craft_seed --download
```

Outil d'extraction, gardé dans `tools/doduda/` avec sa licence :
[doduda](https://github.com/dofusdude/doduda), de dofusdude. Il reprend
[PyDofus](https://github.com/balciseri/PyDofus), de balciseri; ses démonstrations de terminal
sont faites avec [vhs](https://vhs.charm.sh). Toutes les données du jeu appartiennent à
Ankama. Usage : `doduda --help`; `--headless` sans terminal.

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
- Zéro ou plusieurs mappings pour la même empreinte : suivi fermé.
- La calibration est automatique, relançable depuis l'Accueil. Elle demande un personnage
  reconnu et au moins deux quêtes distinctes, n'écrit aucune progression, et repart de zéro
  si le personnage ou le client change.
- Seule une fin de quête reconnue valide une quête : dernière étape locale exacte, ou
  message de fin propre au mapping. Commencer ou avancer une quête ne la termine pas.
- L'absence dans un relevé ne décoche jamais rien. Un relevé complet fait une seule
  écriture.
- L'ancien message `lqn` n'est pas une fin de quête : ne plus jamais s'en servir.
- Message mal formé, en double, dans le mauvais sens ou d'un autre client : ignoré.
- L'écriture passe par les services habituels de quêtes et succès. Pas de deuxième
  sauvegarde.
- Atlas réduit dans la zone de notification continue le suivi; quitter Atlas l'arrête.
- Les droits administrateur restent dans un processus de capture séparé.
- Jamais dans Git : capture, contenu de paquet, adresse IP, session, nom de personnage.

État local, sans capture ni écriture : `py -3.13 -m app.network.protocol_status`.
`mapping_ready_not_started` veut dire « profil trouvé », pas « suivi actif ».

### Étudier un nouveau protocole

`data/network/protocol_mappings/` : seulement des mappings relus, liés à une empreinte.
`data/network/protocol_research/` : des pistes, jamais lues par l'app et jamais ajoutées aux
racines de `ProtocolMappingRegistry`.

| Confiance | Sens |
|---|---|
| `verified_current_wire` | vu sur le réseau réel, recoupé avec le client de cette version |
| `verified_current_schema` | structure extraite du client, sens pas toujours connu |
| `current_public_catalog` | catalogue public récent : guide, pas une preuve |
| `historical_semantic` | ancien nom : aide à comprendre, jamais à choisir un code |
| `candidate` / `rejected` | à recouper / à ne pas réutiliser |

On garde les métadonnées publiques, chemins de champs, empreintes et décisions. Jamais de
fichier du client Dofus.

1. **Observer**, en administrateur : `app.network.discovery_probe`. Deux observations
   distinctes, et deux vraies quêtes différentes pour une fin de quête. Rapports sans
   contenu ni nom, dans `.cache/`; ils ne font pas autorité.
2. **Recouper** : `app.network.discovery_consensus <rapport1> <rapport2>`.
3. **Lier** les rapports `dofus-deobfs` au client exact : `app.network.deobfs_bundle`, puis
   `app.network.deobfs_audit`.
4. **Contrôler** : `app.network.mapping_audit`, puis `app.network.readiness_audit`.
5. **Installer** : `app.network.mapping_install`. Il refait les contrôles, refuse un doute et
   ne lance aucune capture.

Options : `--help` de chaque module. Ces audits ne valent que pour un message simple; ils
refusent un fournisseur spécialisé. Ne jamais copier un nom ou un chemin d'une version à
l'autre parce qu'il se ressemble.

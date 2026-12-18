# V4-05 — Atlas Core minimal

Contrat source : #470. Base d'observation : `65462e5e163a132003e0dee0772be39caac8a836`. Dépendances : V4-03 #505, V4-04 #506. État : préparation, NOT_RUN.

## Points d'entrée candidats
- `app/core/character_identity.py`
- `app/core/json_store.py`
- `app/core/progress_coordinator.py`
- `app/storage.py`
- `app/services/character_order_service.py`

## Stratégie de réalisation
Recenser les services déjà canoniques et les imports réellement partagés. Distinguer identité, persistence, coordination de progression et API consommées par Qt; ne pas déplacer les services spécifiques sous core. Ne créer un contrat qu'au premier consommateur concret et éviter facade/wrapper spéculatif. Préserver la clé character:<id>, l'ordre d'affichage indépendant et les formats disque. V4-20 sera propriétaire des mutations métier progression; V4-19 des optimisations SQL. Si les consommateurs existants suffisent, documenter la frontière plutôt qu'inventer une couche.

## Vérification ciblée
```powershell
py -3.13 -X utf8 -m tools.atlas_doctor agent plan app/core/character_identity.py app/core/json_store.py app/core/progress_coordinator.py --structural --base-ref origin/main --json --compact --startup
py -3.13 -m unittest tests.test_json_store tests.test_character_shell tests.test_quest_progress_batch_contract
```
Tests identité, concurrence/JSON, réordonnancement, imports et compatibilité. Graphify avant/après, aucune régression des services. OPTV-019, contribue 032/039.

Revalider HEAD, dépendances, chemins, consommateurs et règles avant édition ; ajuster le lot au plan Doctor réel et Graphify exact-SHA. Les tests sont des candidats non exécutés. Garder Draft, comportement existant, données et contrats ; ni fonctionnalité nouvelle ni certification implicite. Le contrat #470 demeure l'autorité ; pas de registre d'état parallèle.

## Frontière observée après V4-04

Base intégrée : `3d04a1aa79dd2da2214ddecf0b4cb26d5d977d6c` (#506 fusionnée, #505 intégrée). Les points suivants sont présents sur cette base ; ils ne sont pas de nouvelles implémentations V4-05.

| Contrat canonique | Consommateurs actuels et règle |
| --- | --- |
| `app/core/character_identity.py` | Services progression quêtes, guides, succès, vues Encyclopédie, registre personnage : `character:<id>` est l'identité métier ; un slot ou un libellé ne devient jamais cette identité. Les anciennes associations ne sont lues que par les routes de compatibilité explicites. |
| `app/core/json_store.py` | Services de progression, profils, préchargement crafts : lecture résiliente pour cache ou métadonnées non critiques ; lecture validée et refus d'écriture sur état persistant invalide. Conserver sauvegardes de corruption et remplacement atomique. |
| `app/core/progress_coordinator.py` | Quêtes, guides, succès, profils et `cache_write_lock` : un verrou/coordinateur par chemin canonique, génération publiée après succès du remplacement, verrou OS conservé. Aucun second registre de coordination. |
| `app/services/profile_settings_service.py` | Projections et mutations ciblées du profil partagé. Ne pas écrire la totalité d'un profil ancien depuis un widget. |
| `app/services/character_order_service.py`, `character_order_logic.py` | Organizer et vues personnage : ordre logique compact et conservation des personnages hors ligne, indépendant de l'identité et des huit slots physiques. |
| `app/storage.py` | Compatibilité historique (Qt, profils, Zaaps). Préserver les exports ; pour les nouveaux consommateurs non UI, utiliser directement les services/symboles canoniques adaptés, sans façade supplémentaire. |

Le test d'import isolé de `tests/test_core_shared_state.py` verrouille l'absence de chargement PySide6/PyQt6, `app.pages` et `app.storage` pour les modules core ci-dessus et les deux services profil/ordre. Les tokens Unity sans Qt tirés par `app.constants` restent autorisés : ils ne nécessitent ni widget ni boucle Qt.

### Couplage Organizer restant

`app/pages/organizer/common.py` utilise `normalize_key` et une lecture de `CLIENT_INDEX_JSON` via `app/storage.py`. Ce module de métadonnées est également consommé hors du panneau Organizer. L'initialiseur `app/pages/organizer/__init__.py` importe immédiatement `CharacterSlotsPanel`. Observation locale, processus Python 3.13 frais sur le merge local de la base : 171–196 ms, 210 modules, Qt/storage chargés. Correction candidate bornée : importer `app.core.text.normalize_key` et `app.core.json_store.read_json_resilient` (même logger/défaut pour cet index), rendre l'export existant `CharacterSlotsPanel` paresseux. Aucune migration de profil ni déplacement de module ; aucun gain revendiqué. Le plan structurel Doctor reste REVIEW sur 11 relations indirectes de profondeur 2 (vues guides, outils de benchmark et chargeurs de `main.py`), malgré un graphe exact-SHA valide et un impact direct PASS. Les imports locaux et TYPE_CHECKING sont constatés dans les sources, mais la route structurelle n'est pas READY ; ne pas contourner le contrôle. Ce code n'a pas été modifié. À traiter via le suivi central qualité/CI #510.

## OPTV-019 — localisation application/base

Règle web #19 : rapprocher application et base pour supprimer un aller-retour réseau. En Atlas Windows local, le chemin courant est un accès SQLite embarqué via Python, pas une connexion client/serveur SQL. Preuves sur la base `3d04a1aa79dd2da2214ddecf0b4cb26d5d977d6c` :

- `app/distribution/launcher.py` (`APP_DIR`, `USER_DIR`, lancement) : `%LOCALAPPDATA%/DofusAtlas/user` transmis par `DOFUS_ATLAS_USER_ROOT`, exécutable et bundle versionnés séparément.
- `app/constants.py` et `local_dofus_data/config.py` (`LocalDataConfig.sqlite_path`) : data statiques dans le bundle, état modifiable et `data/local/dofus_data.sqlite` sous le répertoire utilisateur ; lancement source conserve le chemin relatif du dépôt si la variable est absente.
- `local_dofus_data/data_store.py` (`DataStore.connect`) : `sqlite3.connect` sur un fichier local, WAL, busy timeout, fermeture explicite ; aucun transport SQL réseau. `app/distribution/user_data.py` : amorçage et migration uniquement suivant les conditions prévues, conservation des fichiers utilisateur existants.

La latence éventuelle est celle du disque, de la contention SQLite et du chargement/décodage Python/Qt, non celle d'un serveur SQL distant. Coût utilisateur : premier amorçage et espace disque local ; aucun déplacement de la base ni nouveau service justifié. Aucune mesure comparative Windows de latence ou espace ni optimisation nouvelle revendiquée. Le rapprochement réseau web est sans objet pour ce chemin local ; l'optimisation SQL mesurée appartient à V4-19. Ne pas déclarer OPTV-019 implémenté par cette seule documentation ni modifier #367.

## État de validation intermédiaire

Tests locaux Linux/Python 3.13 sur le commit de contrat `1e68730c16c06bb18fa4f96b98b22579b7a5f86e` (les 43 premiers exécutés sur le même arbre avant commit) :

- 43 PASS : `tests.test_core_shared_state`, `tests.test_character_identity_guardrails`, `tests.test_json_store`, `tests.test_progress_interprocess_locking`.
- 46 PASS : `tests.test_character_shell`, `tests.test_quest_progress_batch_contract`, `tests.test_organizer_character_order`, `tests.test_distribution_craft_seed`, `tests.test_distribution_first_boot`, `tests.test_distribution_install_location`.

Aucun import de production modifié et donc aucun nouveau cycle de production introduit par ce lot de contrat ; cela ne certifie pas l'absence de cycles préexistants. Validation finale du SHA publié, Windows et CI finale : NOT_RUN pour #507 ; pas de certification de phase. Le lot code ATV4-052 reste ouvert tant que la correction structurelle n'est pas traitée ou son hors-scope établi selon le contrat #470.

### Contrat de décodage compact partagé

Sur `f7e39d97`, les deux lecteurs de cartes compactes du Guide acceptaient un
flux zlib valide suivi d'octets parasites, y compris un second flux JSON
complet : `decode_compact_json` ne vérifiait que la fin du premier flux. Le
codec canonique de `app/core/json_store.py` refuse désormais les données
résiduelles (`unused_data`) dans la même branche d'erreur, sans changer
l'encodage ni les limites de taille. Aucun import, format disque persistant,
service, source de vérité ou couche supplémentaire n'est introduit.
La préparation ne valide plus les données de ce cache ambigu, et la lecture
visible reprend la source authored avec le fallback préexistant.

Le test transversal reproduit les deux cas dans chacun des deux consommateurs
(4 sous-tests rouges sur le code précédent). La série locale ciblée Linux/Qt
hors écran recouvre le codec, les états partagés, les préparations du Guide et
le cache/hydratation de route : 95 tests et 33 sous-tests PASS avant commit.
Ce lot ne résout pas le découplage structurel Organizer décrit plus haut et ne
revendique ni certification globale ni preuve Windows/DOFUS.

# Dofus Atlas — Development Guardrails

Contrat anti-régression, pour humains et IA : ne jamais casser données
utilisateur, UI, Guide Ultime, runtime Windows ou règle globale.

## 1. Workflow permanent par micro-lot

### Avant de coder

Vérifier HEAD, sources actuelles, consommateurs, source de vérité, service
canonique, tests et formats persistants. Bug : cause racine d'abord. Choisir
le plus petit lot cohérent.

### Pendant le lot

Une responsabilité, diff limité, service canonique réutilisé. Format disque
modifié = migration ou compatibilité explicite.

### Après le lot

Tests ciblés, diff relu, hors-scope retiré, preuve de compatibilité si données
touchées, dette notée, commit dédié AVANT le lot suivant.

### Interdit

Repartir de zéro si le système fonctionne, réintroduire du legacy, dupliquer
source ou logique, déclarer validé sur JSON chargé ou test superficiel, mêler
feature et grand nettoyage non demandé.

## 2. Source de vérité du Guide Ultime

Source canonique : `data/routes/guide_ultime_manual/manifest_v1.json` et ses
chapitres. Tout fallback de compatibilité reste secondaire, jamais la source.

### Règles obligatoires

- Runtime, Home et Guide Ultime affichent la même progression; Home ne la
  calcule pas depuis `guide_complet`.
- Continuer ouvre le Guide manuel, pas une quête legacy.
- Identité d'une fiche = `manual_stage_id`, jamais un index ou une position
  (`gps:12`, `page:gps:12`).
- Migration d'ancienne clé unidirectionnelle; insérer ou déplacer une fiche ne
  déplace aucune validation utilisateur.

### Données métier à préserver sous forme structurée

Prérequis durs; gates runtime; niveaux personnage/métiers; ressources à
préparer ou garder en banque; pods et collectes anticipées; pierres de
capture/Ocre; étapes avant départ de zone; conditions classe/alignement/ordre;
donjons, monstres, succès liés; quêtes prises/progressées/terminées;
destinations vérifiées. Le texte UI n'est qu'un rendu de ces données.

## 3. Règles de données Dofus

Ne jamais inventer. Parcours de quête : Dofus Pour Les Noobs en priorité. IDs et
données structurées : données locales / QuestProvider. Confirmation : Ankama.

### Coordonnées GPS

Une coordonnée historique n'est pas vraie par existence : vérifier sa
provenance avant de l'introduire, la corriger ou la propager.

## 4. Progression utilisateur et persistence partagée

Quêtes, Succès, Guides et mutations partagées = données utilisateur critiques.

### Contrat de mutation

`lock -> reload current -> mutate -> atomic write -> publish/invalidate -> unlock`

Publier l'état ou invalider les caches avant qu'un consommateur continue sur une
ancienne génération. Un ancien snapshot n'écrase jamais un état plus récent.

### Obligatoire

JSON atomique; JSON corrompu sauvegardé avant fallback, jamais remplacé en
silence par des defaults; une validation de quête reste synchronisable avec
succès et guides; écriture par le service canonique.

### Interdit par défaut

Réécrire un ancien `self.progress` ou un fichier entier sans relecture
coordonnée, écrire du métier depuis l'UI quand un service existe. Exception
rare, documentée et testée.

## 5. UI globale — règles obligatoires

Une seule application visuelle : `app/ui/theme.py`, `app/ui/components.py`.

### Avant de créer un style local

Chercher token `PALETTE` / `THEME_TOKENS`, `objectName` global, composant ou
variante existante.

### Interdit par défaut

Palette parallèle, hex dupliqué, gros `setStyleSheet()` local, composant
réimplémenté pour deux propriétés, dimension fixe masquant un layout. Exception
seulement pour un besoin spécifique non réutilisable, avec tokens globaux.

### Layout

Layouts Qt et `QSizePolicy`, tailles raisonnables testées, aucun clipping,
overlap ou scroll horizontal involontaire. Scroller le contenu, pas la page.

## 6. Architecture — sources de vérité et dépendances

`core métier pur -> services -> UI`, simple, sans abstraction sans consommateur.

### Identité personnage — règle absolue

Clé métier `character:<id>`, jamais ordre, slot Organizer, PID, pseudo ou index.
`CharacterOrderService` ne porte que l'ordre d'affichage. Réordonner ne déplace
aucune donnée entre personnages.

### Sources de vérité métier

Chaque donnée importante a un propriétaire identifiable. L'UI consomme les
services, ne recalcule pas leur logique et ne tient pas de vérité concurrente.
Vérifier l'existant avant tout nouveau service.

### Direction des dépendances

Core sans Qt sauf raison technique documentée. UI, Windows et persistence aux
frontières. Pas de dépendance UI pour lire un réglage ou un JSON.

### Pour tout nouveau code

Imports explicites; ni `import *`, ni hack `sys.path`, ni effet de bord
Windows/Qt à l'import. Extraire un service seulement pour une logique partagée.

### Legacy

Un nom legacy n'autorise pas la suppression. Migrer vers le contrat canonique,
tester, puis supprimer sur preuve de **zéro consommateur réel** (imports,
appels, wiring runtime, tests/fixtures).

### Monkey-patches

Interdits par défaut. Exception : raison, tests, propriétaire et condition de
retrait documentés.

## 7. Runtime Windows / hooks / macros

### Cycle de vie obligatoire

Boucle Win32 : garder l'ID du thread natif, envoyer `WM_QUIT`, unhooker, join,
interdire `start()` si l'ancien thread vit. Tester `start -> stop -> start`.

### Runtime

Un warning facultatif ne met pas tout en erreur; état affiché = état réel;
aucun callback silencieux; erreur macro lisible dans les logs.

### Capture réseau privilégiée

Ne jamais élever UI, QtWebEngine, hooks ou progression. Seul le helper minimal
passif demande l'UAC : sans UI, sans progression, sans écriture persistante. IPC
local authentifié, borné, validé, sans désérialisation exécutable. Un helper
partagé par lancement, arrêté avec l'app, aucun orphelin.

## 8. Threads et préchargement

### Obligatoire

Tout worker atteint un état terminal : résultat ou erreur transmis au
consommateur, `finally` si besoin, aucune attente infinie, erreur loggée. Travail
lourd hors du thread UI Qt.

## 9. JSON / cache / SQLite

### JSON

Voir §4; schéma/version si le format évolue.

### Cache

Reconstructible, sans `pickle` chargé automatiquement.

### SQLite

`foreign_keys = ON` si approprié, WAL si accès multiples, `busy_timeout`,
transactions cohérentes, migration avant schéma.

### Backup SQLite

`sqlite3.Connection.backup()` ou checkpoint sûr, jamais `copy2()` d'une DB WAL
active.

## 10. Launcher / installation

Lancement reproductible, offline autant que possible, dépendances critiques
pinées.

### Interdit

`pip install` ou mise à jour de pip au lancement; exécuter un installateur
téléchargé sans vérifier son intégrité.

### Séparation attendue

Le launcher vérifie et lance; le bootstrap installe ou répare si nécessaire.

## 11. Git et fichiers générés

Exclure logs, caches, `.pyc`, backups, temporaires et artifacts non canoniques.
Comprendre une règle LFS avant de la changer. Pas de `git reset --hard` vers une
autre ref ni de suppression massive sur branche partagée sans impact compris.

### Nettoyage Git de fin de phase

Après `Public PR / Safe Validation` et `Phase Certification / Full Validation`
PASS sur le même SHA : supprimer seulement les branches prouvées redondantes,
fusionnées ou remplacées. Garder tout travail unique ou douteux. Ni SHA certifié
modifié, ni `push --force`, ni historique réécrit.

## 12. Tests minimum par type de changement

Tests ciblés pour tout comportement exécutable modifié. Docs seules : NOT RUN si
rien de pertinent à exécuter.

### Progression / persistence

Lecture, écriture, deux instances concurrentes, corruption, migration,
rechargement.

### Guide Ultime

Identité stable, migration des clés, progression Home = Guide, insertion/reorder
sans déplacer de validation, choix Ordre/classe/alignement si touchés, source
`manifest_v1.json` active.

### UI

Si possible : construction offscreen, écran touché et voisin, navigation, resize,
interactions principales.

### Runtime Windows

Démarrage, arrêt, redémarrage, aucun thread dupliqué, statut cohérent.

### Base de données

Migration, transaction, intégrité, backup, concurrence/timeout si concernés.

## 13. Tests / CI — politique de statut

Tests ciblés en micro-lot; FULL quand l'infrastructure le permet. Ne pas réduire
une couverture CI sans mesurer la perte, ni toucher la CI parce qu'un runner est
indisponible. La CI Guide ne suffit pas pour persistence/runtime/launcher/DB/core.

### Statuts à employer

- PASS : exécuté, réussi. FAIL : exécuté, échoué.
- NOT RUN : non exécuté. BLOCKED : contrainte d'environnement identifiée.

Un rouge préexistant ne bloque pas si les tests ciblés passent, qu'aucune
régression nouvelle n'existe et qu'il est nommé comme dette ancienne.

## 14. FEATURE CHECK — checklist réutilisable

Avant commit :
- [ ] HEAD, consommateurs et vérité canonique vérifiés; service réutilisé.
- [ ] Identité personnage stable; aucun write métier UI ni monkey-patch injustifié.
- [ ] Formats compatibles ou migrés, preuve à l'appui.
- [ ] Tests ciblés exécutés, sinon NOT RUN / BLOCKED explicite.
- [ ] Diff relu, rien de temporaire ni de parasite; commit dédié, dette notée.

## 15. Ordre de priorité quand plusieurs problèmes existent

Perte/corruption utilisateur > vérité incohérente > runtime/thread/hook >
migration/persistence > DB/cache/launcher > tests/CI > architecture > UI >
cosmétique. Pas de refonte visuelle tant qu'un danger de progression est ouvert.

## 16. Definition of Done commune

Comportement livré, checklist §14 remplie, aucune régression liée non traitée.
Compiler, charger un JSON, afficher une route ou un test isolé ne suffit pas.

## 17. Fichiers à lire en priorité selon la zone

Ouvrir seulement la zone modifiée.

### Guide Ultime

`data/routes/guide_ultime_manual/manifest_v1.json`,
`app/modules/encyclopedia/services/guide_ultime_manual_runtime_service.py`.

### Progression

`app/modules/encyclopedia/services/quest_progress_service.py`,
`app/modules/encyclopedia/services/guide_progress_service.py`,
`app/core/json_store.py`.

### Personnages

`app/services/character_order_service.py`.

### UI

`app/ui/theme.py`, `app/ui/components.py`, l'écran concerné.

### Runtime

`app/core/runtime_state.py`, `app/input/hotkeys.py`,
`app/input/mouse_hooks.py`, `app/input/managed_hooks.py`.

### Données locales

`local_dofus_data/data_store.py`, `app/cartography/world_db.py`.

### Démarrage

`DOFUS.bat`, `scripts/windows/bootstrap_dofus_atlas.ps1`.

## 18. Dette connue — baseline mise en pause

Pas de correction opportuniste hors lot. Zone touchée : tests ciblés et
comparaison avec la référence. Un ancien rouge n'est un FAIL qu'après nouvelle
exécution.

## 19. Simplicité de l'architecture

Pas de framework interne, couche enterprise, dossier sans responsabilité ni
boilerplate. Règle obsolète : la corriger dans le même changement que le code.

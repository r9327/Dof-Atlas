# Dofus Atlas — Development Guardrails

## 1. Workflow permanent par micro-lot

### Avant de coder

Vérifier HEAD, sources actuelles, consommateurs, source de vérité, service
canonique, tests et formats persistants. Bug : cause racine d'abord. Choisir
le plus petit lot cohérent.

### Pendant le lot

Une responsabilité, diff limité, service canonique réutilisé. Format disque
modifié = migration ou compatibilité explicite.

### Après le lot

Tests ciblés, diff relu, `git diff --check`, hors-scope retiré, preuve de
compatibilité si données touchées, dette notée, commit dédié AVANT le lot suivant.

### Interdit

Repartir de zéro si le système fonctionne, réintroduire du legacy, dupliquer source ou
logique, mêler feature et grand nettoyage non demandé.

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
Une coordonnée historique n'est pas vraie par existence : vérifier sa
provenance avant de l'introduire, la corriger ou la propager.

## 4. Progression utilisateur et persistence partagée

### Contrat de mutation

`lock -> reload current -> mutate -> atomic write -> publish/invalidate -> unlock`

Publier ou invalider avant qu'un consommateur continue sur une ancienne génération. Un
ancien snapshot n'écrase jamais un état plus récent.

### Obligatoire

JSON atomique; JSON corrompu sauvegardé avant fallback, jamais remplacé en
silence par des defaults; une validation de quête reste synchronisable avec
succès et guides; écriture par le service canonique.

### Interdit par défaut

Réécrire un ancien `self.progress` ou un fichier entier sans relecture
coordonnée, écrire du métier depuis l'UI quand un service existe. Exception
rare, documentée et testée.

## 5. UI globale

Une seule application visuelle : `app/ui/theme.py`, `app/ui/components.py`. Avant un
style local, chercher token, `objectName` global, composant ou variante.

### Interdit par défaut

Palette parallèle, hex dupliqué, gros `setStyleSheet()` local, composant
réimplémenté pour deux propriétés, dimension fixe masquant un layout. Exception :
besoin spécifique non réutilisable, avec tokens globaux.

### Layout

Layouts Qt et `QSizePolicy`, tailles testées, ni clipping, ni overlap, ni scroll
horizontal involontaire. Scroller le contenu, pas la page.

## 6. Architecture — sources de vérité et dépendances

`core métier pur -> services -> UI`. Architecture figée : ni patch runtime, ni
couche de version, service locator, framework DI/plugin/interne, vérité
parallèle, abstraction sans consommateur ou dossier sans responsabilité.

### Identité personnage

Toute écriture : `character:<id_dofus>`. Slot, ordre Organizer, PID, pseudo ou
index : lecture d'anciennes données seulement. `CharacterOrderService` ne porte
que l'ordre d'affichage. Réordonner ne déplace aucune donnée entre personnages.

### Sources de vérité métier

Un propriétaire identifiable par donnée. L'UI consomme les services, sans recalculer
leur logique ni tenir une vérité concurrente.

### Direction des dépendances

Core sans Qt sauf raison documentée. UI, Windows et persistence aux frontières. Pas de
dépendance UI pour lire un réglage ou un JSON.

### Nouveau code

Imports explicites; ni `import *`, ni hack `sys.path`, ni effet de bord
Windows/Qt à l'import. Extraire un service seulement pour une logique partagée.
Règle obsolète : la corriger dans le même changement que le code.

### Legacy

Migrer vers le contrat canonique, tester, puis supprimer sur preuve de **zéro
consommateur réel** (imports, appels, wiring runtime, tests/fixtures).

### Monkey-patches

Interdits, sauf raison, tests, propriétaire et condition de retrait documentés.

## 7. Runtime Windows / hooks / macros

Boucle Win32 : garder l'ID du thread natif, envoyer `WM_QUIT`, unhooker, join,
interdire `start()` si l'ancien thread vit. Tester `start -> stop -> start`.
Un warning facultatif ne met pas tout en erreur; état affiché = état réel;
aucun callback silencieux; erreur macro lisible dans les logs.

### Capture réseau privilégiée

Ne jamais élever UI, QtWebEngine, hooks ou progression. Seul le helper minimal
passif demande l'UAC : sans UI, sans progression, sans écriture persistante. IPC
local authentifié, borné, validé, sans désérialisation exécutable. Un helper
partagé par lancement, arrêté avec l'app, aucun orphelin.

## 8. Threads et préchargement

Tout worker atteint un état terminal : résultat ou erreur transmis au
consommateur, `finally` si besoin, aucune attente infinie, erreur loggée. Travail
lourd hors du thread UI Qt.

## 9. JSON / cache / SQLite

JSON : voir §4; schéma/version si le format évolue. Cache reconstructible, sans
`pickle` chargé automatiquement. SQLite : `foreign_keys = ON` si approprié, WAL si
accès multiples, `busy_timeout`, transactions cohérentes, migration avant schéma.
Backup : `sqlite3.Connection.backup()` ou checkpoint sûr, jamais `copy2()` d'une DB
WAL active.

## 10. Launcher / installation

Reproductible, offline autant que possible, dépendances critiques pinées. Interdit :
`pip install` ou mise à jour de pip au lancement; installateur téléchargé exécuté sans
contrôle d'intégrité. Le launcher vérifie et lance; le bootstrap installe ou répare.

## 11. Git et fichiers générés

Ne jamais commiter état utilisateur, logs, caches, `.pyc`, WAL/SHM, captures,
dumps, profils, backups, temporaires ni artifacts non canoniques. Branche protégée :
branche temporaire, PR, contrôles, fusion; jamais de push direct. Comprendre une
règle LFS avant de la changer. Pas de `git reset --hard` vers une autre ref ni de
suppression massive sur branche partagée sans impact compris.

## 12. Tests minimum par type de changement

Classer le risque du diff : LOW, MEDIUM, HIGH ou CRITICAL. Tests ciblés pour tout
comportement exécutable modifié. Docs seules : NOT RUN si rien à exécuter.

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

Integrity Gate selon le risque : `FAST`, `CRITICAL`, `FULL`; `DEEP` périodique ou
manuel. Ne jamais affaiblir garde-fou, audit, découverte, baseline, contrôle exigé
ou budget, ni ajouter skip/xfail ou avaler un échec, pour obtenir du vert. Ne pas
réduire une couverture CI sans mesurer la perte, ni toucher la CI parce qu'un runner
est indisponible. La CI Guide ne suffit pas pour persistence/runtime/launcher/DB/core.

PASS : exécuté, réussi. FAIL : exécuté, échoué. NOT RUN : non exécuté. BLOCKED :
contrainte d'environnement identifiée.

Un rouge préexistant, nommé comme dette, ne bloque pas si les tests ciblés passent sans
régression nouvelle.

## 14. Definition of Done

Comportement livré, §1 à §13 respectés, preuves à l'appui, aucune régression liée non
traitée. Compiler, charger un JSON, afficher une route ou un test isolé ne suffit pas.

## 15. Ordre de priorité

Perte/corruption utilisateur, vérité incohérente, runtime/thread/hook,
migration/persistence, DB/cache/launcher, tests/CI, architecture, UI, cosmétique. Pas de
refonte visuelle tant qu'un danger de progression est ouvert.

## 16. Dette connue

Pas de correction opportuniste hors lot. Zone touchée : comparer à la référence. Un
ancien rouge (dont `GUIDE_PREREQUISITE_DATA` et `GUIDE_FINAL_COVERAGE`) n'est un FAIL
qu'après nouvelle exécution sur le HEAD exact; un ancien PASS ne se reporte pas non plus.

## 17. Performance

### Quêtes

Ouvrir Quêtes ne matérialise pas toutes les lignes : catégories et suites d'abord,
quêtes d'une suite à l'expansion ou à la sélection, détail et images au besoin.
L'historique de la dernière quête ne force pas le rendu d'une fiche. Recherche riche
debouncée, document normalisé en cache. Pas de rendu HTML caché sans consommateur.

### Démarrage

Fenêtre et accueil peints avant les travaux lourds non indispensables. Encyclopédie et
Équipement : placeholders/factories jusqu'à leur ouverture. Précharger seulement pour
un coût mesuré ou une interaction imminente.

### QtWebEngine

Aucun import `PySide6.QtWebEngine*` au niveau module d'Équipement. Chromium est créé
seulement quand la page devient visible, jamais au démarrage pour la préparer.

### Images

Pas de décodage lourd évitable sur le thread UI. Caches de pixmaps, images et icônes
bornés. Réutiliser loaders et caches existants.

### Refresh UI

Invalider et rafraîchir la quête et les surfaces dépendantes, pas l'écran ou le
catalogue entier. Filtres continus sur gros catalogue debouncés.

### Mesure

Benchmark canonique : `app/modules/encyclopedia/tools/benchmark_guides_performance.py`.
Garder premier affichage, démarrage stabilisé, ouverture de Quêtes, Guide et Succès,
RAM à chaque étape, CPU au repos, réutilisation des caches. Baseline du même
environnement, aucun seuil de temps absolu en CI. Déplacer un blocage ou gonfler la RAM
n'est pas un gain.

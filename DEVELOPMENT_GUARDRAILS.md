# Dofus Atlas — Development Guardrails

Contrat anti-régression de toute modification (humain, GPT, Codex ou autre
agent). Éviter qu'une amélioration locale casse données utilisateur, UI, Guide
Ultime, runtime Windows ou règle globale. Ne jamais remplacer architecture
ou source de vérité sans identifier consommateurs, données persistantes et
tests. Micro-lots cohérents : une responsabilité, diff limité, validation
ciblée, revue, commit.

## 1. Workflow permanent par micro-lot

### Avant de coder

Pour toute tâche non triviale : vérifier HEAD réel; lire les sources actuelles;
identifier appels/imports/consommateurs, source de vérité et services canoniques,
tests du comportement, données persistantes/formats concernés; choisir le plus
petit lot cohérent. Bug : établir la cause racine.

### Pendant le lot

Diff petit, lisible, une responsabilité. Réutiliser le service canonique;
préserver données et contrats hors demande. Tout changement de format disque
persistant exige migration ou compatibilité explicite.

### Après le lot

Tests ciblés, revue du diff et retrait du hors-scope, preuve de compatibilité
données/persistence si concernée, limites/dette documentées, commit clair
et dédié AVANT le lot suivant.

### Interdit

Repartir de zéro si le système fonctionne, réintroduire du legacy par facilité,
dupliquer source/logique, changer un format sans migration/compatibilité,
déclarer validé sur JSON chargé/test superficiel, mélanger feature ciblée
et grand nettoyage non demandé.

## 2. Source de vérité du Guide Ultime

Source canonique : `data/routes/guide_ultime_manual/manifest_v1.json` et chapitres
référencés. `artifacts/guide_ultime_final.json` et
`artifacts/guide_ultime_gps_route.json` restent seulement des fallbacks de
sécurité tant que le code de compatibilité existe, jamais la source principale.

### Règles obligatoires

- Runtime, Home et Guide Ultime affichent la même progression; Home ne calcule
  pas sa progression principale depuis `guide_complet`.
- Continuer ouvre le Guide manuel, pas une quête legacy au hasard.
- Identité stable des fiches manuelles dérivée de `manual_stage_id`, jamais
  index numérique (`gps:12`, `page:gps:12`, position).
- Migration ancienne clé unidirectionnelle, progression préservée; insertion
  ou déplacement de fiche ne déplace aucune validation utilisateur.

### Données métier à préserver sous forme structurée

Conserver, lorsqu'elles existent : prérequis durs; gates runtime; niveaux
personnage/métiers requis; ressources à préparer/conserver en banque;
pods/anticipation de collectes; pierres de capture/préparation Ocre; étapes
avant départ de zone; conditions classe/alignement/ordre; donjons, monstres,
succès liés; quêtes prises/progressées/terminées; destinations/positions
vérifiées. Texte UI = rendu, jamais unique représentation de cette logique.

## 3. Règles de données Dofus

Ne jamais inventer. Données actuelles/sensibles aux mises à jour : Dofus Pour
Les Noobs en priorité pour parcours de quête; données locales Dofus Atlas /
QuestProvider pour IDs/données structurées; Ankama officiel si confirmation
nécessaire.

### Coordonnées GPS

Une coordonnée historique n'est pas vraie par existence. Avant introduction
ou correction importante : vérifier provenance, recouper si nécessaire,
ne pas propager de coordonnée historique non vérifiée.

## 4. Progression utilisateur et persistence partagée

Progression Quêtes/Succès/Guides et toute mutation métier partagée = données
utilisateur critiques.

### Contrat de mutation

`lock -> reload current -> mutate -> atomic write -> publish/invalidate -> unlock`

Publier le nouvel état aux consommateurs ou invalider caches/snapshots avant
qu'ils poursuivent sur une ancienne génération; empêcher l'écrasement entre
anciens snapshots complets.

### Obligatoire

JSON persistant atomique, relecture sous coordination avant mutation,
sauvegarde JSON important corrompu avant fallback; jamais de corruption
silencieuse transformée en defaults. Migration/compatibilité explicite.
Validation de quête synchronisable avec succès/guides concernés. Service
canonique de persistence plutôt que write concurrent depuis vue.

### Interdit par défaut

`self.progress` ancien réécrit sans relecture, whole-file write de snapshot
ancien sans coordination, sources de vérité concurrentes, write métier
sensible depuis UI si service canonique existe. Exception UI rare,
documentée et testée.

## 5. UI globale — règles obligatoires

Une seule application visuelle. Références : `app/ui/theme.py`,
`app/ui/components.py`, composants partagés.

### Avant de créer un style local

Vérifier tokens `PALETTE` / `THEME_TOKENS`, `objectName` du stylesheet
global, composant partagé ou variante existante.

### Interdit par défaut

Palette parallèle d'écran, hex dupliqués entre vues, gros `setStyleSheet()`
local reproduisant boutons/cartes/bordures/textes globaux, réimplémenter
bouton/card/panel pour deux propriétés, dimensions fixes masquant un layout.
Exception locale seulement pour sémantique réellement spécifique et non
réutilisable; utiliser les tokens globaux autant que possible.

### Layout

Layouts Qt et `QSizePolicy`; tester tailles raisonnables; pas de clipping,
overlap ou scroll horizontal involontaire. Scroll du contenu débordant,
pas de la page entière sans raison. Thème global propagé sans réécrire
chaque écran.

## 6. Architecture — sources de vérité et dépendances

Direction cible `core métier pur -> services -> UI` : maintenance simple,
pas d'architecture enterprise ni d'abstraction sans consommateur.

### Identité personnage — règle absolue

Clé métier stable `character:<id>`, jamais ordre d'affichage, slot Organizer,
PID, pseudo, position/index. `CharacterOrderService` porte l'ordre logique
uniquement; son ordre, labels et 8 slots historiques Organizer ne deviennent
jamais identité progression/quête/succès/équipement/réseau/autre donnée
personnage. Réordonner ne déplace aucune donnée métier entre personnages.

### Sources de vérité métier

Donnée importante = propriétaire canonique identifiable. UI consomme les
services/sources, ne recalcule pas leur logique, ne maintient pas de vérité
concurrente, n'écrit pas de fichier sensible quand le service existe sauf
exception documentée (§4). Vérifier le contrat existant avant nouveau service.

### Direction des dépendances

Core aussi pur que raisonnable; Qt seulement si raison technique documentable.
UI/Windows/persistence aux frontières adaptées hors domaine; pas de grosse
dépendance UI pour lire réglage/JSON.

### Pour tout nouveau code

Imports explicites; pas de nouvel `import *`, hack `sys.path`, effet de bord
Windows/Qt à l'import de données. Extraire un service seulement pour vraie
logique partagée; pas de quasi-doublon ni abstraction spéculative.

### Legacy

Nom legacy seul n'autorise jamais suppression. Identifier responsabilité et
consommateurs; extraire plus petit bloc testable si dette réduite; migrer
vers contrat canonique; tester; supprimer seulement sur preuve de **zéro
consommateur réel** (imports, appels, wiring runtime, tests/fixtures).
Pas de gros nettoyage sans extraction du contrat utile.

### Monkey-patches

Nouveau monkey-patch interdit par défaut. Exception : raison documentée,
tests ciblés, propriétaire identifiable et plan/condition de suppression.
Préférer classe/service canonique réellement exécuté.

## 7. Runtime Windows / hooks / macros

Hooks clavier/souris critiques.

### Cycle de vie obligatoire

Boucle Win32 bloquante : conserver ID thread natif, envoyer `WM_QUIT`,
unhooker, join thread, interdire nouveau `start()` si ancien thread vivant.
Tester au minimum `start -> stop -> start`.

### Runtime

Warning facultatif ne rend pas tout runtime en erreur; état affiché = actif
réel; callbacks statut non no-op silencieux; erreur macro diagnostiquable
dans logs.

### Capture réseau privilégiée

Ne pas élever UI principale, QtWebEngine, hooks ou progression pour capture.
Seul helper minimal passif peut demander UAC; sans UI, mutation progression
ni écriture persistante. IPC local authentifié, borné, validé, sans
désérialisation exécutable. Arrêt déterministe avec app, aucun orphelin.
Calibration/runtime partagent helper par lancement pour éviter plusieurs UAC.

## 8. Threads et préchargement

Tout worker applicatif a état terminal garanti.

### Obligatoire

`try/except/finally` si nécessaire; résultat final ou signal d'erreur atteint
consommateur; pas d'attente infinie sur queue vide; erreurs loggées/remontées,
pas avalées; travail lourd évitable hors thread UI Qt.

## 9. JSON / cache / SQLite

### JSON

Données utilisateur : atomique, corruption sauvegardée, schéma/version si
format évolutif (§4).

### Cache

Cache reconstructible sans désérialisation exécutable : pas de `pickle`
chargé automatiquement; préférer JSON, JSON compressé ou autre format sûr.

### SQLite

`foreign_keys = ON` si approprié; WAL si accès multiples; `busy_timeout`
raisonnable; transactions cohérentes; migration explicite avant schéma.

### Backup SQLite

Pas de simple `copy2()` du fichier principal d'une DB WAL active.
`sqlite3.Connection.backup()` ou checkpoint sûr.

## 10. Launcher / installation

Lancement normal reproductible, autant que possible offline.

### Interdit

`pip install` à chaque lancement, auto-update pip au démarrage, télécharger
puis exécuter installateur sans vérification d'intégrité.

### Séparation attendue

Launcher normal vérifie environnement et lance app; bootstrap/réparation
installe seulement si nécessaire. Dépendances critiques pinées pour éviter
combinaison future différente sans changement de code.

## 11. Git et fichiers générés

Exclure logs, caches, `__pycache__`/`.pyc`, backups locaux, temporaires,
artifacts générés non canoniques. Vérifier raison d'une règle LFS avant
modification/suppression. Pas de `git reset --hard` vers autre ref ni
suppression massive sur branche partagée sans impact compris.

### Nettoyage Git de fin de phase

Après `Public PR / Safe Validation` = PASS ET
`Phase Certification / Full Validation` = PASS sur même SHA exact, nettoyer
avant phase suivante. Vérifier commits uniques; supprimer uniquement branches
phase/correctif/diagnostic/temporaires prouvées redondantes, fusionnées ou
remplacées. Conserver travail unique ou utilité incertaine. Ne modifier ni
produit certifié ni SHA; aucun `push --force` ni réécriture d'historique.

## 12. Tests minimum par type de changement

Tests ciblés obligatoires pour tout comportement exécutable modifié.
Docs seules : NOT RUN si aucune exécution pertinente.

### Progression / persistence

Lecture, écriture, deux instances concurrentes, corruption, migration
éventuelle, rechargement après écriture.

### Guide Ultime

Identité stable de fiche, migration anciennes clés, Home/Guide même
progression, insertion/reorder sans déplacement validation, choix Ordre,
classe/alignement si touchés, source `manifest_v1.json` active.

### UI

Si environnement le permet : construction offscreen, écran touché, navigation,
resize, interactions principales, absence de régression écran voisin.

### Runtime Windows

Autant que possible : démarrage, arrêt, redémarrage, aucun thread dupliqué,
badge/status cohérent.

### Base de données

Migration ancien schéma si concerné, transaction, intégrité, backup si modifié,
concurrence/timeout si concerné.

## 13. Tests / CI — politique de statut

CI globale pour changements généraux et CI Guide spécialisée pour ses
données/services/vues/audits souhaitées si infrastructure disponible.
En micro-lot, tests ciblés obligatoires; FULL quand infrastructure/runners
disponibles. Ne pas réduire scope CI globale sans comprendre couverture
perdue; persistence/runtime/launcher/DB/core ne dépendent pas uniquement
de CI Guide. Indisponibilité runner ne justifie pas modification CI sans rapport.

### Statuts à employer

- PASS : exécuté, réussi.
- FAIL : exécuté, échoué (jamais non exécuté).
- NOT RUN : non exécuté.
- BLOCKED : contrainte environnement/infrastructure identifiée.

Baseline rouge préexistante ne bloque pas automatiquement le micro-lot si
tests ciblés exécutés, absence de nouvelle régression établie, échecs anciens
identifiés comme dette et jamais présentés comme nouveaux résultats.

## 14. FEATURE CHECK — checklist réutilisable

Avant commit :
- [ ] HEAD réel, sources/consommateurs et vérité canonique vérifiés.
- [ ] Service existant réutilisé ou absence justifiée.
- [ ] Identité personnage stable, aucun write métier UI inutile.
- [ ] Pas de monkey-patch non justifié/documenté/testé.
- [ ] Format/persistence compatibles ou migration explicite; preuve si concerné.
- [ ] Tests ciblés exécutés, sinon NOT RUN / BLOCKED explicite.
- [ ] Diff relu, pas de refactor parasite, limites/dette documentées.
- [ ] Aucun code/workflow temporaire oublié; commit clair et dédié.

Les règles spécialisées restent applicables en plus de cette checklist.

## 15. Ordre de priorité quand plusieurs problèmes existent

Perte/corruption utilisateur > vérité incohérente > runtime/thread/hook >
migration/persistence > DB/cache/launcher > tests/CI > architecture/découplage >
UI > cosmétique. Pas de grosse refonte visuelle/nettoyage tant qu'un danger
connu de progression/persistence reste non traité.

## 16. Definition of Done commune

Pour feature/refactor : comportement implémenté, vérité identifiée, pas de
nouvelle duplication; tests nécessaires ajoutés/actualisés et statut réel;
aucune régression liée non traitée; compatibilité/migration données;
`character:<id>` préservé si concerné; pas de code/workflow temporaire;
diff relu, commit dédié, dette documentée. Compilation, JSON valide, route
affichée ou test isolé PASS ne suffisent pas seuls.

## 17. Fichiers à lire en priorité selon la zone

### Guide Ultime

- `data/routes/guide_ultime_manual/manifest_v1.json`
- `app/modules/encyclopedia/services/guide_ultime_manual_runtime_service.py`
- `app/modules/encyclopedia/services/guide_ultime_runtime_service.py`
- `app/modules/encyclopedia/views/guide_ultime_manual_view.py`
- `app/pages/home_page.py`

### Progression

- `app/modules/encyclopedia/services/quest_progress_service.py`
- `app/modules/encyclopedia/services/achievement_progress_repository.py`
- `app/modules/encyclopedia/services/serialized_achievement_progress_service.py`
- `app/modules/encyclopedia/services/guide_progress_service.py`
- `app/core/json_store.py`

### Personnages

- `app/services/character_order_service.py`
- les services qui portent les clés stables `character:<id>` pour le domaine concerné.

### UI

- `app/ui/theme.py`
- `app/ui/components.py`
- l'écran concerné et les écrans analogues.

### Runtime

- `app/core/runtime_state.py`
- `app/input/hotkeys.py`
- `app/input/mouse_hooks.py`
- `app/input/managed_hooks.py`

### Données locales

- `local_dofus_data/data_store.py`
- `app/cartography/world_db.py`

### Démarrage

- `DOFUS.bat`
- `scripts/windows/bootstrap_dofus_atlas.ps1`
- `requirements-pyside.txt`

## 18. Dette connue — baseline mise en pause

Snapshot de fin du grand ménage, pas résultat actuel. Rouge historique ≠ FAIL
courant sans nouvelle exécution. Baseline : 56 FAIL/ERROR; crash Windows test
image; audits Guide prerequisite order et final success coverage rouges;
monkey-patches; `app/modules/encyclopedia/views/guides_view_legacy.py` actif;
legacy Succès partiellement actif via moteur de progression historique.

### Politique sur cette dette

Pas de correction opportuniste hors lot; pas de nouvelle régression sans
preuve de modification/aggravation récente. Si zone touchée, tests ciblés et
comparaison référence disponible. Dette réellement supprimée : mettre à jour
cette section dans le même changement.

## 19. Simplicité de l'architecture

Pas de framework interne, interfaces multipliées, couches enterprise,
dossiers sans responsabilité ou boilerplate sans contrat à protéger pour
satisfaire ces règles. Plus petite solution cohérente préservant vérité,
identité stable, persistence, consommateurs. Faire évoluer ce document avec
l'architecture : modifier règle obsolète dans le même changement que son
remplacement propre; code et contrat ne doivent pas diverger.

# Revue de l’extraction

La branche Organizer part de `65462e5e163a132003e0dee0772be39caac8a836`. Graphify 0.9.72 a produit 24 495 nœuds et 69 666 liens sur cette base. Les chemins de démarrage, la persistance, le moteur Win32 et la résolution des ressources ont été vérifiés dans la source et les tests. Le checkout Graphify omettait les grandes collections d’images et de données, qui ne contiennent aucun module Python. L’inventaire Git couvrait aussi ces collections.

## Périmètre du runtime

- Le shell ne construisait Organizer qu’en appelant une fabrique Qt. Le nouveau point d’entrée monte directement cette même page et raccorde le scan des fenêtres, l’état des macros, les actions et leur arrêt.
- Le filtre des titres génériques a été extrait du catalogue des quêtes. Les classes et les identités restent résolues par les services Organizer, avec refus des ambiguïtés. Les bindings sont importés comme données et le produit n’ouvre aucune capture réseau. L’inspection du paquet PyInstaller a confirmé que le cache d’icônes de l’accueil Atlas et son enrichisseur de bindings n’avaient plus de consommateur exécuté. Ils ont été retirés après le premier commit.
- La persistance reprend l’écriture temporaire, la synchronisation, le remplacement et le verrou existants. La migration copie uniquement les fichiers utiles et refuse d’écraser une destination déjà créée. Les index de fenêtres restent des sorties générées et leurs HWND ne deviennent pas des identités persistantes.
- Les modules Qt et Win32 essentiels et les tests de comportement sont conservés. Les anciennes assertions qui invoquaient le shell ont été réécrites sur le nouveau contrôleur. Les assertions portant sur les écrans supprimés et l’ancien lanceur n’ont plus de consommateur.
- Le bouton Trajet réutilise le moteur qui existait dans Atlas, avec validation explicite des coordonnées. Les deux cellules sans action disparaissent. Le thème conserve le rendu Organizer et charge la police amont avec sa licence.

## Décisions sur les règles

- Atlas Doctor signalait `REVIEW` sur le retrait du shell en raison des relations inférées et de l’inventaire tronqué sur le lot complet. Le propriétaire a autorisé une revue manuelle documentée et une CI dédiée uniquement sur la branche Organizer. Le résultat Doctor est conservé comme `REVIEW`.
- Les anciens workflows et tests de gouvernance vérifiaient des modules et catalogues supprimés. La CI Organizer vérifie l’installation verrouillée, les sources et types, les tests, le point d’entrée et le paquet Windows. Aucun changement de règles GitHub ou de branche par défaut n’est requis pour utiliser le paquet de cette branche.
- Les garde-fous applicables au module restent vérifiables dans `AGENTS.md`, les tests d’identité, de persistance et de sûreté Win32 et le workflow Windows. Le hook local vérifie le diff préparé et le pré-push conserve Git LFS. La recette sur de vrais clients DOFUS garde son statut indépendant.

## Simplification de l’interface autonome

Le panneau Zaap n’est plus construit au démarrage : les huit slots occupent toute la largeur. Les anciens helpers, données utilisateur et contrats de tests Zaap ne sont pas supprimés avant une revue Graphify au SHA courant. Le retour radial vers Organizer annonce un refus de focus Windows au lieu d’un succès non confirmé. La reprise d’un arrêt temporaire de reconfiguration attend la fin du bail courant et ne désarme jamais le Stop urgence. Les états visuels Sélection et Debug suivent le profil persisté. Les preuves Windows natives restent à établir.

## Correctifs de stabilité et latence — candidat suivant

- Une reconfiguration suspend l’admission des nouveaux baux avant l’arrêt temporaire et jusqu’à publication du profil. Miroir ne peut pas lever ce verrou ni le Stop urgence ; seul Relancer peut lever l’arrêt d’urgence. Debug ne force plus ce relancement.
- Les boutons de navigation vérifient les autorisations du runtime et transmettent le profil accepté au moteur de switch. La suppression d’un raccourci de slot recharge immédiatement les hooks ; les actions rapides refusent un Stop actif avant de scanner. Relancer conserve le message d’échec éventuel.
- Un refus Win32 de `SetForegroundWindow` ne court-circuite plus le dernier recours de focus, partagé avec le centre radial. Instantané tente une activation directe vérifiée avant le chemin avec attachement des threads pour Switch Personnage, Switch Clique, Switch clic x2, Switch Déplacement, Miroir, Trajet et Auto-groupe, ainsi que le retour favori ; les délais de fiabilité des clics et du chat sont inchangés.
- Des régressions ciblées couvrent les barrières de reconfiguration, le refus de focus, l’activation directe simulée et les autorisations UI. Les performances et l’activation native avec DOFUS restent à mesurer sur Windows réel. L’audit Graphify au SHA courant et la suppression des dépendances Zaap ne sont pas déclarés réalisés.

- Les relâchements natifs sont protégés par une barrière d’admission, y compris pendant Stop et le désarmement Miroir. Après un désarmement normal, la navigation reprend dès la fin du bail annulé, sans lever un Stop urgence ni une reconfiguration concurrente.
- Les secteurs radiaux de jeu utilisent désormais le même worker d’activation exclusive que les raccourcis, avec HWND et origine du geste vérifiés. Le centre Organizer reste accessible sans fenêtre de jeu, après un geste explicite. La fenêtre initiale est moins haute (1200 × 540 px logiques) sans réduire les boutons ni les slots. Un scan qui a déjà notifié le shell n’effectue plus deux rechargements successifs.

## Reprises concurrentes et protection des entrées

Une demande de reprise après reconfiguration reste différée jusqu'à la fin du dernier nettoyage et du bail exact, quel que soit leur ordre de sortie. Un nouveau Stop annule cette demande. Un relâchement natif incomplet pendant un arrêt temporaire verrouille désormais le Stop urgence au lieu de laisser le changement de profil rouvrir les macros. Un rechargement strictement identique pendant un bail actif conserve le profil et les gardes du worker ; le contrôle de Stop est également répété après `SetActiveWindow` avant tout nouveau changement de focus. Les tests ajoutés simulent ces interleavings et refus natifs ; ils ne constituent pas une recette avec DOFUS réel.

Le changement de roster suspend aussi les anciennes destinations avant le rechargement du runtime. Les actions rapides refusent une interruption temporaire avant le scan et avant leur admission. La CI de cette branche produit désormais, dans un job Linux isolé du build Windows, un graphe AST Graphify 0.9.72 sans clé d'API, son SHA source, l'inventaire Git et les relations inter-fichiers Zaap. Ce rapport reste une piste de revue : aucune suppression de code ou de dépendance ne doit précéder la lecture du graphe au SHA courant et la vérification des consommateurs dynamiques. La CI de main et les dépendances d'exécution Organizer ne sont pas modifiées par ce job conditionnel.

## Correction de la validation Windows et retrait de l'ancien widget

La revue des journaux du run 49805914446 au SHA `8b9753b9bd39ba88b0715655d8f9891bb484e38d` a révélé 9 échecs (1 138 tests réussis, 3 993 sous-tests réussis), malgré une conclusion GitHub verte : le script PowerShell poursuivait après pytest. Chaque commande native de validation et d'installation propage désormais son code de sortie. Le profil de l'interface retrouve ses valeurs par défaut après une transaction ciblée, sans réécrire les autres clés. Les tests de Stop emploient le verrou canonique et les assertions de focus et de défilement sont alignées sur les contrats réellement exercés. Le rapport Graphify au même SHA (3 034 nœuds, 8 541 liens et 96 relations inter-fichiers Zaap) et les consommateurs Qt ont permis de supprimer le widget non monté, ses styles et ses tests exclusivement visuels. Le backend Zaap et ses données historiques ne sont pas encore supprimés ; les preuves natives restent nécessaires. Le nouveau candidat devra être validé par la CI stricte.

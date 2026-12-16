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

# V4-35 — Distribution et packaging

Contrat source : #501. Base d'observation : `65462e5e163a132003e0dee0772be39caac8a836`. Dépendances : V4-33 #536, V4-34 #537. État : réalisé, contrôles exact-SHA dans la PR.

## Points d'entrée candidats
- `app/distribution/install.py`
- `app/distribution/launcher.py`
- `app/distribution/file_clone.py`
- `app/distribution/disk_space.py`
- `app/distribution/manifest.py`
- `app/distribution/self_update.py`

## Stratégie de réalisation
Réutiliser le moteur de distribution #285 et les travaux #404. Mesurer séparément téléchargement, SHA, lectures/écritures, staging, bascule, rollback et premier Home utile sur NTFS/ReFS lorsque disponibles. Vérifier taille installée, espace temporaire, conservation des versions utiles, dépendances et ressources LFS/Qt, intégrité, interruption, installation personnalisée, restauration et mode hors-ligne. Aucun deuxième installateur, aucune publication ou modification du dépôt App sans mandat explicite. Comparer les recettes de build et expliquer les écarts sans prétendre une reproductibilité binaire non prouvée. Maintenir les données utilisateur et les garanties de sécurité.

## Vérification ciblée
```powershell
py -3.13 -X utf8 -m tools.atlas_doctor agent plan app/distribution/install.py app/distribution/launcher.py app/distribution/file_clone.py --structural --base-ref origin/main --json --compact --startup
py -3.13 -m unittest tests.test_distribution_package tests.test_distribution_delta_single_pass tests.test_distribution_disk_space tests.test_distribution_resume tests.test_distribution_install_security tests.test_distribution_self_update
``
OPTV-006/009/027/028/042, contributeur 011/038 : vrai bundle Windows, mise à jour et rollback réels, coûts A/B disque/réseau/I/O, recette isolée et preuve humaine distincte.

Revalider HEAD, dépendances, chemins, consommateurs et règles avant édition ; ajuster le lot au plan Doctor réel et Graphify exact-SHA. Les tests sont des candidats non exécutés. Garder Draft, comportement existant, données et contrats ; ni fonctionnalité nouvelle ni certification implicite. Le contrat #501 demeure l'autorité ; pas de registre d'état parallèle.

## Relecture du moteur existant
Le moteur de #285 et #404 fait déjà l'essentiel ; il n'est pas réécrit.

| Sujet | État dans le code |
|---|---|
| Installation | dossier temporaire, empreinte vérifiée pendant l'écriture, puis bascule atomique (`install.py`) : pas de seconde lecture |
| Mise à jour | seuls les fichiers changés sont téléchargés ; les autres sont copiés et vérifiés en un passage |
| ReFS / NTFS | clonage de blocs sur ReFS si possible, copie vérifiée sinon (`file_clone.py`) |
| Espace disque | contrôlé avant tout téléchargement (`disk_space.py`) |
| Coupure réseau | reprise à l'octet exact (`release_client.py`) |
| Hors ligne | la version installée démarre sans réseau (`launcher.py`) |
| Construction | dépendances figées par empreinte ; l'archive exclut outils et tests, ce que le workflow vérifie |

## Réalisation
Un défaut trouvé : si Atlas ou Windows est arrêté **pendant** une installation, le dossier temporaire `.atlas-install-…`, qui peut contenir toute l'application, n'était jamais effacé. Chaque coupure en laissait un de plus.

`app/distribution/cleanup.py` l'efface maintenant après le prochain démarrage réussi, sous le verrou que prend aussi toute installation. Seul un dossier au nom exact d'Atlas et ne contenant que l'application est concerné. Liens, dossiers inconnus, données du joueur et version de secours ne sont pas touchés.

Le test simule la coupure et vérifie : rien d'effacé tant que la version n'est pas confirmée, puis nettoyage, données et dossier étranger conservés.

## Audits OPTV
- **OPTV-006 — CDN : en place.** Les fichiers viennent des Releases GitHub, déjà servies par un réseau de distribution. Les images et données sont dans l'application : aucun téléchargement à l'usage.
- **OPTV-009 — compression : équivalent en place.** ZIP Deflate niveau 6 ; les formats déjà compressés (images, archives) sont stockés tels quels (`scripts/windows/package_release.py`). Le différentiel réduit davantage que ne le ferait une compression HTTP.
- **OPTV-027 — Cache-Control : sans objet.** Le contenu est identifié par son empreinte, pas par une durée. Une archive déjà téléchargée et valide est réutilisée ; une archive périmée est effacée après une mise à jour saine.
- **OPTV-028 — répartition de charge : sans objet.** Atlas n'a pas de serveur.
- **OPTV-042 — recette d'installation : NOT_RUN**, reportée dans #502.

## Limites
- Durées et tailles sur NTFS/ReFS, vrai installateur, coupure réelle : NOT_RUN, #502.
- Aucune identité binaire entre deux constructions n'est annoncée.
- Réduire le paquet (QtWebEngine, pyautogui) demande un essai Windows : #670.
- Aucune publication, dépôt `Dof-Atlas-App` non touché.

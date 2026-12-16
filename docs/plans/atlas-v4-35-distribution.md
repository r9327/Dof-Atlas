# V4-35 — Distribution et packaging

Contrat source : #501. Base d'observation : `65462e5e163a132003e0dee0772be39caac8a836`. Dépendances : V4-33 #536, V4-34 #537. État : préparation, NOT_RUN.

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

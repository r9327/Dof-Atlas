# Recette Windows de la V4

À faire une seule fois, par le propriétaire, sur la version finale. Chaque ligne reste **NOT_RUN** tant qu'elle n'est pas faite. Le détail de chaque critère est dans [#502](https://github.com/r9327/Dof-Atlas/issues/502).

## Avant de commencer
1. **Mets ta progression à l'abri** : copie le dossier `%LOCALAPPDATA%\DofusAtlas\user` ailleurs. Ne travaille jamais sur l'original.
2. **Récupère l'exécutable** : sur GitHub, Actions → « Atlas Doctor Complete Benchmark » → *Run workflow*, sur la branche à tester. Rien n'est publié. À la fin, télécharge `atlas-windows-full-candidate-…`.
3. Si l'archive est en morceaux `atlas-windows.part…`, réunis-les dans l'ordre avec `copy /b` pour obtenir `atlas-windows.zip`.
4. Décompresse `atlas-windows.zip` dans un dossier vide et ferme l'Atlas habituel.
5. Lance la version à tester avec une **copie** de ta progression (PowerShell, depuis le dossier décompressé) :

```powershell
$env:DOFUS_ATLAS_USER_ROOT = "$PWD\copie-user"
Copy-Item -Recurse "$env:LOCALAPPDATA\DofusAtlas\user" $env:DOFUS_ATLAS_USER_ROOT
.\AtlasApp\AtlasApp.exe
```

Note une fois : SHA testé, version de Windows, date, type de disque.

## Partie A — sans DOFUS

| # | À faire | Attendu | Critères |
|---|---|---|---|
| 1 | Lancer Atlas pour la première fois, puis une vingtaine de fois | logo et fenêtre de préparation comme avant ; noter les durées (cible 3 s, sauf la toute première) | ATV4-014, ATV4-334 |
| 2 | Ouvrir toutes les pages du menu, revenir à l'Accueil entre chaque | aucune page vide, aucun gel | ATV4-044, ATV4-304 |
| 3 | Stuffs : ouvrir PvM, PvP, Builders, puis Huzounet | s'ouvre dans le navigateur | ATV4-074 |
| 4 | Almanax : hier, demain, une date future, puis sans réseau | jour correct ; message clair hors ligne | ATV4-104 |
| 5 | Craft : chercher un objet, ouvrir sa recette, l'ajouter, ajouter un repère de métier, relancer Atlas | bon objet, sélection conservée | ATV4-114, ATV4-344 |
| 6 | Carte : zoomer, changer de monde, aller à l'Accueil, revenir | même vue retrouvée | ATV4-134 |
| 7 | Quêtes : chercher, filtrer, ouvrir une fiche, cocher | fiche complète, case conservée après relance | ATV4-214 |
| 8 | Succès : ouvrir une dizaine de fiches, au deuxième lancement | nom, objectifs et récompenses présents, aucune fiche vide | ATV4-224, ATV4-234, SXD-003 |
| 9 | Guides : ouvrir Ultime, Rush, Sylvestre et Émeraude ; valider une étape, l'annuler, fermer, rouvrir | bonne étape retrouvée ; anciens guides inchangés | GPLAY-005, ATV4-254, ATV4-264, ATV4-294 |
| 10 | Changer de personnage dans Quêtes, Succès et Guides | chaque progression reste séparée | GPLAY-005, ATV4-304 |
| 11 | Cocher une quête, attendre une seconde, tuer Atlas dans le Gestionnaire des tâches, rouvrir | la case est restée cochée | ATV4-344 |
| 12 | Relever la mémoire à l'Accueil, puis après 10, 20 et 50 allers-retours | elle ne monte pas à chaque tour ; cibles 70 Mio (Accueil) et 180 Mio (pic total) | ATV4-324 |
| 13 | Laisser Atlas au repos deux minutes | processeur sous 0,5 % | ATV4-094 |
| 14 | Passer l'affichage à 100, 150 puis 200 % ; naviguer au clavier | rien de coupé, focus visible | ATV4-344, OPTV-041 |

## Partie B — avec DOFUS

| # | À faire | Attendu | Critères |
|---|---|---|---|
| 15 | Ouvrir deux clients, les associer, utiliser raccourcis et changement de personnage | bonne fenêtre au premier plan | ATV4-304 |
| 16 | Lancer une macro ; recharger les raccourcis pendant qu'elle tourne ; faire Stop | aucun clic répété, arrêt immédiat | ATV4-344 |
| 17 | Lancer Atlas, ouvrir Craft puis revenir aussitôt à l'Accueil, utiliser un raccourci | il répond sans attendre | ATV4-094 |
| 18 | Refaire 15 et 16 avec 4 puis 8 clients, si possible sur un PC modeste | même résultat, pas de gel | ATV4-344, OPTV-041 |

## Partie C — installateur
Seulement quand une version est publiée : l'installateur télécharge la version publiée, pas l'archive de test.

| # | À faire | Attendu | Critères |
|---|---|---|---|
| 19 | Installer sur un compte sans droits administrateur | Atlas se lance | ATV4-354, OPTV-042 |
| 20 | Mettre à jour ; couper le réseau pendant le téléchargement, relancer | reprend où il s'était arrêté | ATV4-354, OPTV-042 |
| 21 | Tuer Atlas pendant une installation, relancer | s'installe ; aucun dossier `.atlas-install-…` ne reste | ATV4-354 |
| 22 | Lancer sans réseau | Atlas s'ouvre avec la progression | ATV4-354, OPTV-042 |

## Partie D — développement, facultative
| # | À faire | Attendu | Critères |
|---|---|---|---|
| 23 | Depuis les sources : `py -3.13 -m app.dev_runtime --module Craft`, puis avec `--integrated` ; idem Equipement, Quetes, Almanax | la page s'ouvre seule ; ton profil réel ne change pas | ATV4-064, ATV4-074, ATV4-104 |

## Résultat
Réponds sur #502 avec le numéro de la ligne et « OK » ou ce qui ne va pas. Une capture suffit. Cache les noms de compte.

**Si quelque chose abîme ta progression, arrête-toi** : ta copie du départ est intacte.

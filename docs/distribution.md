# Distribution : du dépôt de dev à l'app installée

`r9327/Dof-Atlas` est la source. `r9327/Dof-Atlas-App` ne reçoit que le runtime et
héberge la Release stable. On ne corrige jamais directement dans l'app.

## Sortir une version

Une fusion dans `main` ne construit et ne publie rien.

1. Attendre que la certification de `main` soit verte.
2. GitHub, Actions, « Atlas Windows Distribution », « Run workflow » sur `main`, case
   « Synchroniser » cochée.
3. La [PR permanente #4](https://github.com/r9327/Dof-Atlas-App/pull/4) reçoit la
   source exacte, puis l'EXE est construit et testé. Elle reste ouverte, en brouillon.
4. EXE rouge : rien n'est publié, la version précédente reste. Réparer ici, relancer.
5. EXE vert : la version est publiée.

Case décochée : EXE de diagnostic, sans publication. Si seuls des JSON de `data/` ont
changé, l'EXE précédent est réutilisé.

## Réglages GitHub

- Secret `ATLAS_DISTRIBUTION_TOKEN` : jeton limité à `Dof-Atlas-App`, `Contents: Read
  and write`. Jamais dans le code ni dans l'app.
- Variable `ATLAS_DISTRIBUTION_ENABLED` : `true` seulement après un essai Windows réel.
- Sans certification `PASS` du SHA exact, la publication est refusée. Ne pas contourner.

## Ce qui part dans l'app

La liste autorisée vit dans `scripts/windows/export_app_repository.py`; un certificat
vérifie noms, SHA-256 et imports avant tout envoi. Ne partent jamais : tests, outils
Doctor, rapports, profils, progression, secrets.

## Ce que fait le lanceur

L'utilisateur ne voit que `DofusAtlas.exe`; `AtlasApp.exe` vit dans un dossier de
version. Python et Qt sont inclus, rien n'est installé à part, sans droits admin.
Windows x64, 10 1809 ou plus récent, sinon refus clair avant toute écriture.

1. Version identique : aucun téléchargement, démarrage direct.
2. Version plus récente : différentiel vérifié, archive complète en secours.
3. GitHub inaccessible : dernière version locale saine.
4. Une seule fenêtre (logo, état, progression) jusqu'à l'affichage de l'Accueil.

Il ne lit que la dernière Release stable de l'app, jamais `main` ni une PR.

## Règles à ne pas casser

- Données personnelles dans `%LOCALAPPDATA%/DofusAtlas/user`, hors des versions
  remplacées. Aucune mise à jour, réparation ou nettoyage n'y touche.
- Installation dans un nouveau dossier, chaque fichier vérifié (SHA-256 et taille),
  puis bascule de `runtime/state.json`. Jamais de modification de la version active.
- La nouvelle version n'est saine qu'après l'affichage de l'Accueil. Sinon retour à la
  précédente, elle-même vérifiée avant.
- Premier démarrage raté, sans version de secours : cette version est bloquée, une
  nouvelle Release peut la remplacer.
- `installation.json` ou `state.json` abîmé : erreur affichée, aucune réinstallation
  par-dessus. Le disque peut contenir la seule copie.
- Installation coupée net : le reste est effacé après le prochain démarrage sain, sans
  toucher aux dossiers inconnus ni à `user`.
- Processus encore vivant : ni seconde instance, ni retour arrière.
- Dossier d'installation déplaçable; liens symboliques et chemins réseau refusés.
- Les empreintes prouvent la cohérence avec le manifeste. Il n'y a pas de signature
  indépendante.
- Aucune ressource Dofus sans droit de redistribution confirmé.

## Essai Windows avant une version stable

Installation neuve et par-dessus une ancienne, import d'un dossier `DOFUS.bat`,
progression conservée, coupure réseau, téléchargement interrompu, mise à jour cassée,
déplacement du dossier, antivirus, affichage à 100, 125 et 150 %. Une CI verte ne
remplace pas cet essai (#287).

## Où c'est dans le code

- `app/distribution/launcher.py`, `release_client.py`, `install.py`,
  `install_location.py`, `cleanup.py`, `manifest.py`, `setup.py`, `startup_trace.py`
- `scripts/windows/package_release.py`, `certify_app_export.py`
- `.github/workflows/atlas-windows-distribution.yml`
- Tests : `tests/test_distribution_*.py`

Une mise à jour sans Release (#336) est en partie codée et **non branchée** : seul le
canal des Releases sert.

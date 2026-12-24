# UI

Une seule application visuelle : un composant commun, une seule implémentation.
Aucun style local concurrent, aucune deuxième palette ni couche de thème.

## Décisions du propriétaire

- **Style de base validé** (24/12/2026) : bleu nuit, vert réservé à ce qui est
  actif, panneaux arrondis, police des titres. On perfectionne, on ne refait pas.
- **La structure d'une page ne bouge jamais au redimensionnement** (15/11/2026) :
  mêmes rangées, mêmes colonnes, même ordre. Seuls s'adaptent la largeur utile, les
  marges et le contenu flexible. Les breakpoints ne servent qu'aux collections de
  cartes indépendantes.
- **Dev UI est la référence** : tout composant commun y est visible.

Liste des améliorations prévues : issue #671, étape 4.4.

## Où ça se trouve

| Besoin | Fichier |
|---|---|
| Couleurs, tailles, espacements, presets (sans Qt) | `app/ui/unity_palette.py` |
| Style global | `app/ui/theme.py`, `app/ui/unity_skin.py` |
| Composants partagés | `app/ui/components.py` |
| Zones de l'app et leurs propriétaires | `app/ui/ui_registry.py` |
| Galerie de référence | `app/pages/dev_ui_page.py` |

Une valeur modifiée ne se propage qu'aux écrans qui utilisent le token.

## Tailles

| Repère | Dimensions |
|---|---|
| Compact, minimum réel | 900 × 600 |
| Standard, taille initiale | 1180 × 720 |
| Grand | 1440 × 900 |
| Full HD | 1920 × 1080 |

Ce sont des repères de contrôle, pas des tailles imposées.
`unity_layout_metrics(width)` calcule marges et espacements entre eux et les
plafonne au-delà.

- Contrôles : 24, 32 ou 40 px. Icônes : 16, 20, 24 ou 32 px. Pas de zoom général.
- Un panneau peu rempli ne s'étire pas en hauteur; les listes prennent la place.
- Pas de `setFixedSize` global sur images, canvas, portraits, raccourcis ou slots
  Organizer.

## Avant de créer un style

1. Chercher le token, le composant ou la variante existante.
2. Dupliqué : brancher sur le composant commun.
3. Vraiment spécifique au métier : garder le dessin, mais avec les couleurs, états
   et typographies communs, et noter pourquoi.

Exceptions connues : le launcher reste en Tk avec son adaptateur; l'Organizer garde
ses dessins et gestes, pas sa palette. `main.py` n'appelle `setStyleSheet` que pour
le thème global et le fond du splash.

## Images et polices de DOFUS

**Dépôt public : attention.** Sprites, polices et captures viennent du client DOFUS et
peuvent appartenir à Ankama. Ils sont visibles dans l'historique Git : les exclure de l'EXE
ne supprime pas cette diffusion. Sans droits confirmés, il faudrait purger l'historique ou
revoir la visibilité du dépôt : décision du propriétaire, rien n'a été réécrit.

- `app/assets/themes/dofus_unity/` : 46 sprites et 10 polices. `references/logoDofus.png` est
  une référence, jamais le logo d'Atlas.
- Polices : Lexend, Rowdies, Noto Sans et Roboto existent sous licence OFL, mais la licence
  des **copies extraites du jeu**, et celle de `NotInter`, n'est pas vérifiée. Avant toute
  publication, prendre les versions officielles avec leur licence.
- Jamais dans une version publique : sprites, polices, fond original ou nettoyé.
- `docs/design/dofus-unity/sources/` : fond original, 103 PNG en neuf archives et une
  sélection visuelle. Empreintes : `sources_manifest.json`. L'app ne les lit pas.
- Liste des 47 images choisies :
  `docs/plans/guides-2026-10-24/06b-dofus-unity-asset-manifest.csv`.

Installation personnelle, sous Windows :

```powershell
powershell -ExecutionPolicy Bypass -File tools/assets/import_dofus_unity_ui.ps1 -InstallPersonalTheme
```

Le script copie tout dans `%LOCALAPPDATA%\DofusAtlas\themes\dofus_unity`, prépare le fond
nettoyé sans toucher à l'original, et active le thème seulement s'il est complet. Les mises à
jour n'y touchent pas. Relancer Atlas ensuite. Sans lui, Atlas dessine un dégradé bleu nuit
et violet. Fond seul :
`py -3.13 -m tools.assets.clean_unity_wallpaper --corner-toolbar`.

## Vérifier

Aux quatre tailles, avec du contenu long : rien de coupé ni superposé, aucun scroll
horizontal, popups bien ancrées, focus clavier visible. Puis Windows à 125 et 150 %.

- `tools/dev_ui_snapshot.py` : captures Dev UI, refuse tout déplacement de module.
- `tests/capture_app_shell_ui.py`, `tests/capture_app_popups_ui.py` : pages et popups.

Une capture hors écran ne prouve ni le DPI réel ni le rendu avec tes données : la
recette Windows reste nécessaire.

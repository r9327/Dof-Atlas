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

## Vérifier

Aux quatre tailles, avec du contenu long : rien de coupé ni superposé, aucun scroll
horizontal, popups bien ancrées, focus clavier visible. Puis Windows à 125 et 150 %.

- `tools/dev_ui_snapshot.py` : captures Dev UI, refuse tout déplacement de module.
- `tests/capture_app_shell_ui.py`, `tests/capture_app_popups_ui.py` : pages et popups.

Une capture hors écran ne prouve ni le DPI réel ni le rendu avec tes données : la
recette Windows reste nécessaire.

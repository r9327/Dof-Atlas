# V4-26 — Guides UI

Contrat source : #492. Base d'observation : `65462e5e163a132003e0dee0772be39caac8a836`. Dépendances : V4-25 #528. État : réalisé, voir « Réalisation ».

## Points d'entrée candidats
- `app/modules/encyclopedia/views/guides_view.py`
- `app/modules/encyclopedia/views/shared_manual_guide_view.py`
- `app/modules/encyclopedia/views/guide_catalog_view.py`
- `app/ui/components.py`

## Stratégie de réalisation
Séparer le montage de la vue du runtime V4-25, réutiliser les widgets, le thème Unity et les composants partagés de #365. Préserver entêtes, onglets, images, états d'étape, sélection personnage et navigation actuels; aucune refonte visuelle ni nouvelle interaction. Contrôler les signaux et la destruction de widgets à chaque retour.

## Vérification ciblée
```powershell
py -3.13 -X utf8 -m tools.atlas_doctor agent plan app/modules/encyclopedia/views/guides_view.py app/modules/encyclopedia/views/shared_manual_guide_view.py app/modules/encyclopedia/views/guide_catalog_view.py --structural --base-ref origin/main --json --compact --startup
py -3.13 -m unittest tests.test_guide_catalog_view tests.test_shared_manual_guide_view tests.test_guide_continuous_route_panel tests.test_guide_imported_manual_runtime_ui
```
Captures/scénarios existants, navigation, resize, progression identique et cycle de vie intégré/isolé.

Revalider HEAD, dépendances, chemins, consommateurs et règles avant édition ; ajuster le lot au plan Doctor réel et Graphify exact-SHA. Garder Draft, comportement existant, données et contrats ; ni fonctionnalité nouvelle ni certification implicite. Le contrat #492 demeure l'autorité ; pas de registre d'état parallèle.

## Réalisation
`guides_view.py` passe de 4 157 à 813 lignes et garde la classe `GuidesView`, son montage et sa navigation. Le reste est rangé par rôle, dans des fichiers de moins de 700 lignes :

- sections de la page : `guides_home_section.py` (accueil), `guides_steps_section.py` (étapes), `guides_info_section.py` (détails), `guides_progress_section.py` (progression) ;
- éléments réutilisés : `guide_image_widgets.py` (images), `guide_detail_widgets.py` et `guide_detail_rows.py` (blocs et lignes), `guide_titles.py` (titres), `guide_quest_vm_access.py` (accès tardif aux moteurs de quête).

Le code sans appelant est retiré. Restent en place, utilisés seulement par des tests et à revoir en V4-31 : `GuideHomeCard`, `DofusGuideGrid`, `copy_travel_position`, `toggle_chapter`, `set_manual_step`, `guide_state`, `_grid_cell_width`, `_contract_row`.

## Preuves
- 174 écrans ouverts dans l'ancien et le nouveau code, sur les 26 guides : accueil, recherche, guide, quête, étape cochée, panneaux repliés. Arbre des widgets, positions, textes, pixels et progression enregistrée identiques.
- 350 modules de tests Guides, Quêtes, UI et mémoire : 0 échec.
- Les tests qui lisaient le texte de `guides_view.py` lisent maintenant le fichier qui contient le code ; leurs exigences sont inchangées.

## OPTV-029 — règle web #29 « Polices auto-hébergées/WOFF2 »
- « Auto-hébergées » : déjà le cas. `app/ui/unity_skin.py` (`register_unity_fonts`) enregistre au démarrage cinq fichiers locaux, Lexend ×4 et Rowdies, 405 Ko au total. Aucune police n'est demandée au réseau.
- WOFF2 : sans objet. Ce format réduit un téléchargement de navigateur ; Qt lit ici des TTF depuis le disque.
- Cinq autres polices du même dossier (Lexend Deca, Lexend Giga, Not Inter, Noto Sans, Roboto, 1,3 Mo) ne sont pas chargées par ce code. Leur retrait n'est pas fait ici : il touche les ressources livrées, à trancher en V4-31.
- Aucune optimisation déclarée, aucun temps mesuré.

## Limites
Rendu comparé sous Linux hors écran, pas dans l'application Windows. Aucun gain de vitesse ou de mémoire annoncé. Progression et stockage : rien de modifié. Le retour écran réel reste NOT_RUN, reporté dans #502.

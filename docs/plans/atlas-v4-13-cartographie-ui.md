# V4-13 — Cartographie UI

Contrat source : #478. Base d'observation : `65462e5e163a132003e0dee0772be39caac8a836`. Dépendances : V4-12 #477. État : préparation, NOT_RUN.

## Points d'entrée candidats
- `app/ui/world_scan_panel.py`
- `app/cartography/world_service.py`
- `app/cartography/map_asset_loader.py`
- `main.py`

## Stratégie de réalisation
Réutiliser create_world_scan_page, export_lightweight_navigation_state et restauration existante. Conserver zoom, historique, carte et génération I/O; ne pas détruire le récepteur pendant le signal de fin. Adapter lancement isolé au service cartographie V4-12, sans deuxième UI ni cache images. Vérifier la réouverture après Home et le cas navigation pendant le chargement. Les workers partagés restent chez V4-09.

## Vérification ciblée
```powershell
py -3.13 -X utf8 -m tools.atlas_doctor agent plan app/ui/world_scan_panel.py app/cartography/world_service.py app/cartography/map_asset_loader.py --structural --base-ref origin/main --json --compact --startup
py -3.13 -m unittest tests.test_world_scan_async_loading tests.test_pyside_shell tests.test_phase8_lifecycle_extended_contract
```
OPTV-015/034/036 : capture/scénario UI, état restauré, annulation et libération, temps de première carte utile et RAM.

Revalider HEAD, dépendances, chemins, consommateurs et règles avant édition ; ajuster le lot au plan Doctor réel et Graphify exact-SHA. Les tests sont des candidats non exécutés. Garder Draft, comportement existant, données et contrats ; ni fonctionnalité nouvelle ni certification implicite. Le contrat #478 demeure l'autorité ; pas de registre d'état parallèle.

## Réalisation (base `e8c7033b5941`)
À la base, l'affichage, la navigation et le cycle de vie sont déjà isolés et testés :
- création paresseuse : `create_world_scan_page` importe `WorldScanPanel` à la demande ;
- chargement asynchrone par génération : un résultat périmé est ignoré, et la requête la plus récente est fusionnée ;
- hibernation sur l'Accueil : `export_lightweight_navigation_state` ne garde que vue, monde, historique et coordonnée ; la page est relâchée ;
- reprise : `restore_navigation_state` ;
- report de l'éviction tant qu'un worker calcule : le récepteur n'est jamais détruit pendant le signal de fin.

Le défaut trouvé est un second chargeur d'image. `WorldScanPanel._load_map_image` (QImage, dans le worker) doublait `map_asset_loader.load_map_pixmap` et `ensure_placeholder_asset` :
- ces deux fonctions n'avaient aucun appelant de production (recherche sur tout le dépôt), seulement leur test ;
- elles écrivaient un PNG dans le dossier d'installation (risque de fichier tronqué, échec d'écriture ignoré).

Correction : un seul chargeur, `map_asset_loader.load_map_image(asset_path, placeholder_color)`, utilisable depuis le worker (QImage) et en lecture seule (remplacement en mémoire, aucune écriture). Le panneau l'appelle avec la couleur Unity `world_scan.placeholder`. Les deux fonctions mortes sont retirées. Comportement visible inchangé : même image, même remplacement, même chemin rapporté.

Le fichier suivi `data/cartography/assets/placeholder/placeholder_map.png` n'est plus lu ; il est conservé, car retirer un fichier demande la revue prévue par la certification.

## Preuves (Linux offscreen)
- `tests/test_cartography_asset_readonly_fallback.py` réécrit sur le chargeur unique :
  - remplacement en mémoire sans écriture (`mkdir` et `save` interdits) ;
  - fichier vide ou illisible ;
  - vraie carte chargée ;
  - le panneau utilise le chargeur canonique.
- Le dernier cas échoue sans la correction.
- `test_world_scan_async_loading`, `test_atlas_window_runtime_cleanup`, `test_shell_home_character_compact`, `test_pyside_shell`, `test_phase8_lifecycle_extended_contract` et les tests cartographie : 150 OK.

## Limites
Le worker n'est toujours pas annulable en cours (V4-09) : son résultat périmé est ignoré par génération. Pas de mesure RAM ni de temps de première carte : le changement ne touche pas le chemin chaud. La recette Windows (ATV4-134) reste NOT_RUN dans #502.

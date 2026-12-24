# V4-31 — Atlas Simplification

Contrat source : #497. Base d'observation : `65462e5e163a132003e0dee0772be39caac8a836`. Dépendances : V4-30 #496. État : réalisé, contrôles exact-SHA dans la PR.

## Points d'entrée candidats
- `main.py`
- `app/core`
- `app/services`
- `app/ui`
- `app/modules/encyclopedia`

## Stratégie de réalisation
Le nettoyage local fait partie de chaque lot; cette PR ne traite que les liaisons historiques résiduelles et réellement inutilisées après intégration. Obtenir Graphify exact-SHA, confirmer imports, chargements dynamiques, noms de ressources, packaging, hooks et consommateurs tests. Supprimer uniquement avec preuve; ne pas retirer une compatibilité persistante encore utile ni les assets/licences nécessaires. Aucun quota de lignes ni refactor esthétique. Si plusieurs familles de suppression indépendantes sont identifiées, diviser avant de travailler.

## Vérification ciblée
```powershell
py -3.13 -X utf8 -m tools.atlas_doctor agent plan main.py --structural --base-ref origin/main --json --compact --startup
py -3.13 -m unittest tests.test_atlas_integrity tests.test_main_startup_import_boundaries tests.test_atlas_doctor_graph_audit tests.test_atlas_lifecycle_soak
``
OPTV-011/032/043 : inventaire des consommateurs, preuve avant/après, tests et métriques de complexité/dépendances; absence de régression.

Revalider HEAD, dépendances, chemins, consommateurs et règles avant édition ; ajuster le lot au plan Doctor réel et Graphify exact-SHA. Les tests sont des candidats non exécutés. Garder Draft, comportement existant, données et contrats ; ni fonctionnalité nouvelle ni certification implicite. Le contrat #497 demeure l'autorité ; pas de registre d'état parallèle.

## Réalisation
Retrait du seul code prouvé mort : 60 définitions et environ 630 lignes, dans 27 fichiers. Aucun remplacement, aucune réécriture.

- **Preuve demandée pour chaque nom** : absent de tout le code de l'application, des outils, des tests, des workflows, des scripts et des fichiers de réglage, hors de sa propre définition. Les méthodes que Qt appelle lui-même (`mousePressEvent`, `createHandle`…) sont gardées.
- La recherche est relancée après chaque retrait, jusqu'à ne plus rien trouver.
- Le paquet `app/services/maps/providers/` disparaît : il ne contenait qu'une classe de base sans aucune implémentation.
- Imports devenus inutiles retirés. `KEY_SESSION_ORDER` était relayé par `app/storage.py` ; ses utilisateurs le prennent maintenant à la source. `item_id`, `clean_auto_group_name` et `strip_accents` restent relayés : des tests figent ces accès.
- Deux noms non définis réparés : `QuestCatalog` dans `main.py`, dans une branche que l'application n'emprunte pas, et une annotation dans `app/storage.py`.

## OPTV-011 — règle web #11 « Dépendances superflues »
Source : `requirements-pyside.txt`, 16 paquets, versions figées et empreintes SHA-256 exigées à l'installation. Vulnérabilités et licences lues sur PyPI le 23 décembre 2026.

| Paquets | Taille à télécharger | Utilisation réelle | Licence |
|---|---|---|---|
| PySide6, Essentials, shiboken6 | 83 Mo | toute l'interface | LGPL-3.0 |
| PySide6_Addons | 41 Mo | aucun import direct ; dépendance déclarée de PySide6 | LGPL-3.0 |
| PySide6_WebEngine, PySide6_Pdf | 135 Mo | **jamais chargés** ; seulement deux contrôles de présence | LGPL-3.0 |
| Pillow | 7 Mo | récupération des cartes et outils de développement | MIT-CMU |
| pywin32 | 7 Mo | fenêtres, focus, saisie | PSF |
| pyautogui et 7 dépendances | 0,3 Mo | **une seule lecture** de la position de la souris | BSD, MIT ; `mouseinfo` GPLv3+ |

- Vulnérabilité connue : `GHSA-rr9w-vmjp-9cg9` (CVE-2026-137940) sur Pillow 13.0.0, dans `ImageMath`, sans version corrigée. Atlas n'utilise pas `ImageMath` : non concerné.
- Aucun paquet retiré de PyPI. Aucune dépendance ajoutée par la V4.
- Retrait de WebEngine et de `pyautogui` : utile, mais il change l'installation Windows. Reporté dans #670. Aucune optimisation déclarée.
- Contenu réel de l'exécutable et diagnostics exportés : non analysés ici, NOT_RUN.

## Gardé, et pourquoi
- Environ 75 fonctions utilisées seulement par des tests, dont celles notées en V4-26 et V4-27 (`DofusGuideGrid`, `toggle_chapter`, `show_cawotte_review`…). Les retirer obligerait à retirer des tests.
- `widgets/result_list.py` : aucun utilisateur, mais son export est figé par un test.
- Cinq polices non chargées (1,3 Mo) : elles viennent du lot d'images fourni pour le thème. Décision laissée au propriétaire.
- Outils de développement rangés dans `app/modules/encyclopedia/tools/`, `theme.py`, `main.py`, `components.py` : chantiers d'architecture, #584.
- Fonctions copiées entre les deux bancs de mesure : deux seulement sont identiques, dix lignes en tout. Sans intérêt de les relier.

## Limites
Aucun gain de vitesse ou de mémoire annoncé. Progression et stockage : rien de modifié.

# V4-07 — Stuffs — module pilote

Contrat source : #472. Base d'observation : `65462e5e163a132003e0dee0772be39caac8a836`. Dépendances : V4-06 #471. État : préparation, NOT_RUN.

## Points d'entrée candidats
- `app/pages/equipment_page.py`
- `main.py`
- `app/core/item_identity.py`
- `app/ui/components.py`

## Stratégie de réalisation
Tracer la fabrique create_equipment_page et les services réellement nécessaires à la page. Utiliser cette fabrique depuis le shell et le lancement de dev, sans dupliquer l'UI. QtWebEngine ne doit rester importé qu'à la demande; préserver stockage, identité et parcours utilisateur. Identifier les éventuelles fonctionnalités déjà provisoires plutôt que les développer. Valider le contrat de création/activation/release issu V4-04 sur Stuffs; ne pas généraliser à d'autres modules tant que ce pilote ne marche pas.

## Vérification ciblée
```powershell
py -3.13 -X utf8 -m tools.atlas_doctor agent plan app/pages/equipment_page.py main.py app/core/item_identity.py --structural --base-ref origin/main --json --compact --startup
py -3.13 -m unittest tests.test_equipment_deferred_start tests.test_main_startup_import_boundaries tests.test_pyside_shell
```
Comparer ouverture froide/chaude et retour Home, imports, données et interactions réelles; mode isolé sans profil utilisateur. Vérifier aucune activation Chromium au démarrage global. Contribue OPTV-032/034/036/039.

Revalider HEAD, dépendances, chemins, consommateurs et règles avant édition ; ajuster le lot au plan Doctor réel et Graphify exact-SHA. Les tests sont des candidats non exécutés. Garder Draft, comportement existant, données et contrats ; ni fonctionnalité nouvelle ni certification implicite. Le contrat #472 demeure l'autorité ; pas de registre d'état parallèle.

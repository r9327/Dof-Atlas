# V4-25 — Guides Runtime

Contrat source : #491. Base d'observation : `65462e5e163a132003e0dee0772be39caac8a836`. Dépendances : V4-24 #490. État : réalisé, recette Windows NOT_RUN (#502).

## Points d'entrée candidats
- `app/modules/encyclopedia/services/guide_continuous_navigation.py`
- `app/modules/encyclopedia/services/guide_ultime_manual_runtime_core.py`
- `app/modules/encyclopedia/services/guide_progress_service.py`

## Stratégie de réalisation
Isoler les responsabilités d'activation, navigation, suivi et annulation via les contrats existants de V4-04 et V4-20. Préserver identité stable des étapes et reprise par personnage. Ne modifier #464 ni ses fichiers concurrents avant fusion/coordination explicite; réévaluer son diff intégré. Éviter duplications du runtime manuel/importé sans preuve d'équivalence.

## Vérification ciblée
```powershell
py -3.13 -X utf8 -m tools.atlas_doctor agent plan app/modules/encyclopedia/services/guide_continuous_navigation.py app/modules/encyclopedia/services/guide_ultime_manual_runtime_core.py app/modules/encyclopedia/services/guide_progress_service.py --structural --base-ref origin/main --json --compact --startup
py -3.13 -m unittest tests.test_guide_continuous_navigation tests.test_guide_ultime_stable_progress_keys tests.test_guide_progress_persistence tests.test_guide_imported_manual_runtime_service
```
Tests reprise, navigation, annulation et cohérence interinstances; parcours interactif existant en recette Windows.

Revalider HEAD, dépendances, chemins, consommateurs et règles avant édition ; ajuster le lot au plan Doctor réel et Graphify exact-SHA. Les tests sont des candidats non exécutés. Garder Draft, comportement existant, données et contrats ; ni fonctionnalité nouvelle ni certification implicite. Le contrat #491 demeure l'autorité ; pas de registre d'état parallèle.

## Réalisation
Base : V4-24 fusionné, qui contient déjà le suivi d'actions de #464. Fonctionnalités, affichage et formats inchangés.

**Découpage** — `guide_ultime_manual_runtime_core.py` passe de 1 921 à environ 660 lignes et garde le chargement, l'hydratation d'une fiche et le chaînage des fiches :
- `guide_ultime_manual_runtime_cache.py` : cache mémoire et cache disque de la route composée ;
- `guide_ultime_manual_stage_fields.py` : listes des champs d'une étape rédigée ;
- `guide_ultime_manual_lines.py` : lignes et sections montrées au joueur ;
- `guide_ultime_manual_preparation.py` : préparation, valeurs structurées et ressources.

`_load_manual_chapter_uncached` (complexité 81) suit cinq étapes nommées : correctifs, retraits, opérations, insertions, ordre.

**Consommateurs** — les imports publics de `guide_ultime_manual_runtime_core` et de `guide_ultime_manual_runtime_service` restent valables. Le préchauffage au démarrage, les routes de tests Qt et la certification connaissent les nouveaux fichiers.

**Code mort retiré** — `GUIDE_ULTIME_FINAL_AUDIT_FILE`, `GUIDE_ULTIME_ROUTE_AUDIT_FILE`, `GuideUltimeProgress.common_percent` et `manual_keys_for_card` : chaque nom n'apparaissait qu'à sa définition dans le code, les tests, les outils et les données.

**Progression** — aucune clé, aucun fichier ni format touché. `manual_keys_for_card` ne faisait que calculer des clés, sans lire ni écrire.

**Preuves** — ancien et nouveau code comparés sur les 189 fichiers de route, les 267 fiches réelles (mode complet et compact, deux personnages), les clés de progression et 6 000 étapes aléatoires : résultats et erreurs identiques. Le cache disque produit est identique à l'octet et relu dans les deux sens. Les SHA et résultats exacts sont dans la PR.

**Limites** — aucun gain de vitesse ou de mémoire mesuré ni annoncé ; aucune preuve OPTV-032/037/039/040/043 déclarée. `guide_continuous_navigation.py` et `guide_progress_service.py` sont courts et déjà isolés : ils restent tels quels. La recette Windows reste à faire.

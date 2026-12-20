# V4-10 — Almanax

Contrat source : #475. Base d'observation : `65462e5e163a132003e0dee0772be39caac8a836`. Dépendances : V4-07 #509, V4-08 #473. État : préparation, NOT_RUN.

## Points d'entrée candidats
- `app/services/almanax_service.py`
- `main.py`
- `app/pages/home_page.py`

## Stratégie de réalisation
La fabrique create_almanax_page et le rollover de minuit sont dans le shell; identifier les responsabilités déjà prises en charge par le service. Conserver la date locale, les règles de calendrier existantes, le cache et le mode hors ligne. Extraire uniquement le raccord UI/lifecycle nécessaire au lancement isolé. Le Home conserve son contrat de résumé, sans recréer des appels réseau ni partager des widgets vivants. Tester changement de jour avec horloge contrôlée et cache indisponible.

## Vérification ciblée
```powershell
py -3.13 -X utf8 -m tools.atlas_doctor agent plan app/services/almanax_service.py main.py app/pages/home_page.py --structural --base-ref origin/main --json --compact --startup
py -3.13 -m unittest tests.test_almanax_service tests.test_home_page tests.test_pyside_shell
```
OPTV-012; tests calendaires, offline et cache, même contenu intégré/isolé, activation et fermeture propres.

Revalider HEAD, dépendances, chemins, consommateurs et règles avant édition ; ajuster le lot au plan Doctor réel et Graphify exact-SHA. Les tests sont des candidats non exécutés. Garder Draft, comportement existant, données et contrats ; ni fonctionnalité nouvelle ni certification implicite. Le contrat #475 demeure l'autorité ; pas de registre d'état parallèle.

## Réalisation (base `5c7ee395cc7109799aa445e152bea46ab9d08901`)
- **Fabrique isolée** : `app/pages/almanax_page.py` (`AlmanaxPage`) construit la page sans le shell. Elle ne dépend que de deux rappels : `request_day(day_key, refresh=...)` et `go_home()`. Mêmes widgets, mêmes noms d'objets, même navigation jour précédent / aujourd'hui / jour suivant / actualiser.
- **Données** : inchangées dans `AlmanaxDataService` (date locale, cache, hors-ligne, requêtes). Le calendrier métier n'est pas modifié.
- **Shell** : `main.py` garde le service paresseux, le rollover de minuit et le résumé du Home. Il relaie les réponses à `AlmanaxPage.show_day/show_item_icon/show_unavailable`, qui ignorent une réponse pour une date non sélectionnée (comportement existant). Le module de page n'est chargé qu'à l'ouverture.
- **Consommateurs** : `main.py` (fabrique, relais), `app/pages/home_page.py` (résumé, inchangé), `app/dev_runtime.py` (ouverture isolée via `show_page`, inchangé).
- **OPTV-012 (timeouts API)** : état inchangé, porté par `AlmanaxDataService` ; aucune optimisation revendiquée.

## Preuves (exact SHA dans le rapport de livraison de la PR)
- Tests : `tests.test_almanax_service` (date, rollover, cache, hors-ligne, ouverture isolée, fermeture, chargement paresseux), `tests.test_home_page`, `tests.test_pyside_shell`.
- `py -3.13 -m app.dev_runtime --module Almanax --smoke` et `--integrated --smoke` : page `AlmanaxPage` courante (offscreen, Linux).

## Limites
- Pas de libération de la page en revenant au Home : la date sélectionnée serait perdue, ce qui changerait le comportement. Donc pas de `--cycle` pour Almanax.
- Recette Windows/DOFUS (ATV4-104) : NOT_RUN, regroupée dans #502.

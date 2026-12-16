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

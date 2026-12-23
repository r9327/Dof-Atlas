# V4-29 — Optimisation Guides

Contrat source : #495. Base d'observation : `65462e5e163a132003e0dee0772be39caac8a836`. Dépendances : V4-27 #530, V4-28 #531. État : réalisé, contrôles exact-SHA dans la PR.

## Points d'entrée candidats
- `app/modules/encyclopedia/views/guides_view.py`
- `app/modules/encyclopedia/views/guide_ultime_universal_view.py`
- `app/modules/encyclopedia/providers/memory_bound_guide_provider.py`
- `tools/benchmark_atlas_exhaustive.py`

## Stratégie de réalisation
Mesurer séparément le catalogue, le premier contenu utile, le changement d'étape, les détails et les cycles Home, pour deux guides optimisés et des guides Ganymède réellement intégrés. Réutiliser le laboratoire Doctor; distinguer profilage instrumenté et mesures normales. Inspecter les décodages images, constructions de widgets, caches bornés et chargements à la demande. Préserver intégralement les routes, les données, le suivi et les fonctionnalités existantes. Corriger uniquement les coûts prouvés par A/B, sans doubler les moteurs.

## Vérification ciblée
```powershell
py -3.13 -X utf8 -m tools.atlas_doctor agent plan app/modules/encyclopedia/views/guides_view.py app/modules/encyclopedia/views/guide_ultime_universal_view.py app/modules/encyclopedia/providers/memory_bound_guide_provider.py --structural --base-ref origin/main --json --compact --startup
py -3.13 -m unittest tests.test_guide_continuous_navigation tests.test_guide_progress_deferred_details tests.test_atlas_exhaustive_benchmark tests.test_ganymede_all_guide_stages
``
OPTV-002/032/034/036 : même fixture, effectifs/P50/P95/P99/max, mémoire, contenu utile et non-régression des routes; recette Windows distincte.

Revalider HEAD, dépendances, chemins, consommateurs et règles avant édition ; ajuster le lot au plan Doctor réel et Graphify exact-SHA. Les tests sont des candidats non exécutés. Garder Draft, comportement existant, données et contrats ; ni fonctionnalité nouvelle ni certification implicite. Le contrat #495 demeure l'autorité ; pas de registre d'état parallèle.

## Réalisation
- **Fuite corrigée.** Chaque retour à l'accueil gardait en mémoire l'ancienne page Encyclopédie. Cause : dans `guide_featured_home.py`, le bouton « Ouvrir → », caché et sans parent, retenait la carte, donc la page. Il appartient maintenant à la carte et disparaît avec elle.
- **Traitement du texte allégé**, à résultat identique : retrait des accents par table (`app/core/text.py`), expression régulière d'une ressource gardée en mémoire (256 au plus), test du verbe avant les tests coûteux (`line_acquires_resource`).
- Essai abandonné, sans gain mesuré : donner un parent à la fiche dès sa création.

## Preuves OPTV-032/034/036
Linux hors écran, vraies données, Python 3.13. Ces chiffres ne valent pas pour Windows.

| Mesure | Avant | Après |
|---|---|---|
| Boutons orphelins par cycle Accueil → Guides | 2 | 0 |
| Mémoire Python après 16 cycles | +2 900 Ko | +80 Ko |
| RSS par cycle, sans guide / Émeraude / Sylvestre | 0,69 / 0,74 / 0,60 Mo | 0,17 / 0,22 / 0,04 Mo |
| Widgets après 16 cycles | 219 → 251 | 211 → 211 |
| Changement d'étape, moyenne (temps processeur) | 72,9 ms | 67,7 ms |
| Changement d'étape, P50 / P95 / P99 | 61 / 163 / 225 ms | 58 / 142 / 195 ms |

Changement d'étape : `guide_complet`, 267 étapes, 4 passages gardés sur 5, trois séries alternées, 3 204 mesures de chaque côté. Le reste du temps est la mise en page de Qt : à traiter avec le lot UI.

Relevé sur ce lot, sans changement : premier affichage de `guide_complet` 253 ms ; ouverture d'un guide en attente 24 / 30 / 36 ms (P50 / P95 / max) ; Sylvestre 16 s la première fois depuis les sources, où la route est calculée, puis environ 140 ms. L'exécutable embarque la route calculée.

Identité du texte : 0 écart sur les 1 114 112 caractères Unicode et sur 200 000 chaînes. Le test Unicode complet est dans `tests/test_core_text.py`.

## OPTV-002 — règle web #2 « Images WebP/AVIF adaptées »
- Les 43 671 images de quêtes (`data/encyclopedia/images`, 1,74 Go) sont déjà en WebP.
- Restent en PNG environ 29 000 icônes et cartes (680 Mo). Échantillon converti sans perte : −29 à −57 % de taille, décodage 25 à 30 % plus court.
- AVIF : non lu par le Qt installé, sans objet.
- Aucune conversion ici : le chantier touche tous les chemins d'images. Reporté après la V4 dans #668. Aucune optimisation déclarée.

## Points d'audit
- `_entity_ref_payload` : déjà retirée en V4-24.
- `lru_cache(maxsize=None)` de `tools/guide_routes/_engine/` : gardés. Ils vivent le temps d'une commande lancée à la main, puis le processus rend la mémoire ; l'application ne les charge pas.
- Fonctions copiées entre `benchmark_guides_performance.py` et `runtime_benchmark.py` : à reprendre en V4-31.

## Limites
Affichage, routes et progression : rien de modifié. Recette Windows : NOT_RUN, reportée dans #502.

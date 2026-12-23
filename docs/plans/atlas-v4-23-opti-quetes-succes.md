# V4-23 — Optimisation Quêtes & Succès

Contrat source : #489. Base d'observation : `65462e5e163a132003e0dee0772be39caac8a836`. Dépendances : V4-21 #524, V4-22 #525. État : réalisé, voir « Réalisation » ; recette Windows NOT_RUN.

## Points d'entrée candidats
- `app/pages/lazy_quests_page.py`
- `app/modules/encyclopedia/views/achievements_view.py`
- `app/modules/encyclopedia/providers/memory_bound_achievement_provider.py`

## Stratégie de réalisation
Mesurer séparément recherche, filtre, premier détail utile froid et détail chaud sur données identiques. Réutiliser les providers compacts, cache borné et préchauffage existants; ne corriger que les hotspots attribués. Conserver intégralité des résultats et progression; ne pas reporter le coût au premier clic. Coordonnée SQL chez V4-19, cycle de vie chez V4-04.

## Vérification ciblée
```powershell
py -3.13 -X utf8 -m tools.atlas_doctor agent plan app/pages/lazy_quests_page.py app/modules/encyclopedia/views/achievements_view.py app/modules/encyclopedia/providers/memory_bound_achievement_provider.py --structural --base-ref origin/main --json --compact --startup
py -3.13 -m unittest tests.test_lazy_quests_page_performance tests.test_lazy_quests_detail_cache tests.test_achievement_provider_lazy_rewards tests.test_encyclopedia_success_detail_prewarm
```
P95/P99, RSS et pic arbre, recherche ≤200 ms et détail chaud ≤300 ms en protocole comparable; aucun gain sans mesure.

Revalider HEAD, dépendances, chemins, consommateurs et règles avant édition ; ajuster le lot au plan Doctor réel et Graphify exact-SHA. Les tests sont des candidats non exécutés. Garder Draft, comportement existant, données et contrats ; ni fonctionnalité nouvelle ni certification implicite. Le contrat #489 demeure l'autorité ; pas de registre d'état parallèle.

## Réalisation
Base : `main` `c0e44432` (L25 #524 et L26 #525 fusionnées). Mesures Linux hors écran, Python 3.13, 4 cœurs, données réelles du dépôt (1 976 quêtes, 2 775 succès). Elles ne valent pas preuve Windows.

### Ce que les mesures ont montré
| Parcours | Avant | Budget | Décision |
|---|---|---|---|
| Recherche Quêtes, index prêt | 4 à 5 ms | P95 ≤ 200 ms | rien à gagner |
| Première recherche Quêtes (une fois par page) | 201 ms | 200 ms | laissé : ponctuel, à la limite |
| Recherche Succès | P95 1,2 ms | P95 ≤ 200 ms | rien à gagner |
| Fiche Quêtes à chaud | P95 26 ms | ≤ 300 ms | rien à gagner |
| Fiche Quêtes à froid | P95 288 ms | 1 s | dans le budget ; voir limites |
| Fiche Succès à chaud | < 0,1 ms (fournisseur) | ≤ 300 ms | rien à gagner |
| **Fiche Succès à froid** | **P95 4 280 ms** | 1 s, 2 s justifié | **corrigé** |
| **`load_all` Succès** | **13,5 s** | sans budget propre | **corrigé** |

### Changements
1. **Fiche Succès à froid.** Le processus jetable reconstruisait tout le catalogue pour une fiche. `achievement_single_detail.py` ne lit plus que le succès demandé et ceux qu'il référence ; `AchievementProvider._load` reste l'unique convertisseur. Succès inconnu, cycle ou source illisible : retour au chargement complet, tracé.
2. **`load_all`.** Une liste d'objectifs vide était prise pour une absence et faisait relire tout le fichier compact, 1 400 fois. Une condition corrigée.

### A/B, mêmes données
| Mesure | Avant | Après |
|---|---|---|
| Fiche Succès à froid, 24 fiches : médiane / P95 / max | 3 176 / 4 280 / 4 316 ms | 290 / 395 / 405 ms |
| Pic RAM du processus jetable | 160 Mo | 35 Mo |
| Pic RAM du processus principal | 24 Mo | 24 Mo |
| Première fiche, index absents | 18,1 s | 13,9 s |
| Première fiche, index compressés seuls | non mesuré | 2,0 s, puis 0,4 s |
| `load_all` | 13,5 s | 0,14 à 0,24 s |

Parité : les 2 775 fiches et les 2 775 lignes de `load_all` ont la même empreinte avant et après.

### OPTV-026 — règle web #26 « Éviter rerenders/recalculs »
État observé sur `c0e44432`, équivalent Qt/Python :
- Fiche Quêtes : `LazyQuestsPage.show_quest_detail` ne reconstruit pas une fiche dont la signature n'a pas changé ; états et répétabilité sont mis en cache par quête.
- Recherche Quêtes : saisie temporisée, documents préparés une fois hors du fil Qt.
- Succès : lignes par lots, dernières fiches riches gardées en nombre borné, index de recherche lié à la génération du cache.
- Recalculs évitables trouvés : les deux corrigés ci-dessus.

### Limites et hors périmètre
- Affichage d'une fiche Quêtes : 40 ms en moyenne, jusqu'à environ 300 ms de blocage de l'interface sur les plus longues. Le coût est réparti sur la construction des widgets, sans point chaud isolé ; le réduire demande de changer le rendu, donc le lot UI.
- Exécutable Windows avec cache compact valide : la fiche riche revient vide, avant comme après ce lot. Défaut antérieur, consigné dans #665.
- Découpage de `memory_bound_achievement_provider.py` : #665.
- Recette Windows (ATV4-234) : NOT_RUN, #502.

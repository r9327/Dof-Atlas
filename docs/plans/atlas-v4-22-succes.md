# V4-22 — Succès

Contrat source : #488. Base d'observation : `65462e5e163a132003e0dee0772be39caac8a836`. Dépendances : V4-18 (PR #520), V4-19 (PR #521), V4-20 (PR #523). Préparation / NOT_RUN.

## Points d'entrée candidats
- `app/modules/encyclopedia/providers/achievement_provider.py`
- `app/modules/encyclopedia/views/achievements_view.py`
- `app/modules/encyclopedia/widgets/achievement_detail_widget.py`

## Stratégie de réalisation
Isoler montage, catégories, recherche et détail Succès sans changer récompenses, données ou validation. Garder les fournisseurs compacts, le chargement à la demande et les liens Quêtes/Guides.

## Vérification ciblée
```powershell
py -3.13 -X utf8 -m tools.atlas_doctor agent plan app/modules/encyclopedia/providers/achievement_provider.py app/modules/encyclopedia/views/achievements_view.py app/modules/encyclopedia/widgets/achievement_detail_widget.py --structural --base-ref origin/main --json --compact --startup
py -3.13 -m unittest tests.test_achievements_view tests.test_achievement_provider_lazy_rewards tests.test_success_async_detail_runtime tests.test_achievement_progress_logic
```

Tests candidats, non exécutés. Revalider HEAD, dépendances, chemins, consommateurs et règles avant édition ; plan Doctor réel et Graphify exact-SHA obligatoires pour le structurel. Préserver données, comportement, UI Unity, `character:<id>`, offline et budgets #366. Contrat #488 = autorité ; aucune nouvelle fonctionnalité, aucun registre concurrent. Draft jusqu'aux preuves et à la certification requises.

## Réalisation

| Fichier | Rôle | Lignes |
|---|---|---|
| `views/achievements_view.py` | montage, hydratation, chargement et affichage de la fiche | 1 331 → 553 |
| `views/achievement_catalogue_panel.py` | catégories, recherche, liste affichée par lots | 490 |
| `views/achievement_alignment_panel.py` | suivi de l'Ordre d'alignement | 233 |
| `views/achievement_navigation.py` | liens directs et liens vers les autres onglets | 197 |
| `providers/achievement_provider.py` | chargement, index, fiches | 1 023 → 639 |
| `providers/achievement_source_rows.py` | conversion des lignes brutes en modèles | 410 |

Méthodes déplacées à l'identique (comparaison AST avec `main`). Même classe publique, même nom de journal, mêmes chargements à la demande. Aucun stockage ni progression modifiés. `achievement_source_rows.py` rejoint l'empreinte du cache de démarrage Succès : le cache se régénère une fois.

Preuve de données : 2 775 succès, 133 catégories et 2 775 fiches détaillées, récompenses comprises, donnent la même empreinte avant et après.

## Audit #525

| Point | Décision |
|---|---|
| `AchievementsView.on_embedded_quest_progress_changed` | retiré : aucun appel (Graphify exact-SHA et recherche dans le dépôt) |
| `AchievementDetailWidget._counts_for_progress` | retiré : même preuve |
| Exception avalée à la fermeture de la vue | tracée en `debug`, comportement identique |
| `get_linked_achievements` (deux fournisseurs) et son index jamais lu | retirés : même preuve |
| `AchievementFilterPanel.filters` | retiré : même preuve |
| `widgets/result_list.py`, sans consommateur | reporté (#665) : export public figé par un test, suppression de fichier hors certification modulaire |
| `memory_bound_achievement_provider.py` (2 483 lignes) | découpage reporté (#665) : cache compact et sous-processus, lot à part |

Recette Windows / DOFUS : `NOT_RUN`, suivi #502.

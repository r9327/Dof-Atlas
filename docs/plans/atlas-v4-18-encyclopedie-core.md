# V4-18 — Encyclopédie Core

Contrat source : #483. Base d'observation : `65462e5e163a132003e0dee0772be39caac8a836`. Dépendances : V4-05 (PR #507), V4-08 (PR #510), V4-17 (PR #519). Préparation / NOT_RUN.

## Points d'entrée candidats
- `app/modules/encyclopedia/views/encyclopedia_page.py`
- `app/modules/encyclopedia/providers/quest_provider.py`
- `app/modules/encyclopedia/providers/achievement_provider.py`
- `app/modules/encyclopedia/providers/guide_provider.py`

## Stratégie de réalisation
Distinguer le shell de composition et les fournisseurs effectivement partagés. Préserver les frontières lazy/compact, les états liés au preload et les contrats de détail; extraire uniquement les consommateurs confirmés, sans toucher à la logique de parcours.

## Vérification ciblée
```powershell
py -3.13 -X utf8 -m tools.atlas_doctor agent plan app/modules/encyclopedia/views/encyclopedia_page.py app/modules/encyclopedia/providers/quest_provider.py app/modules/encyclopedia/providers/achievement_provider.py app/modules/encyclopedia/providers/guide_provider.py --structural --base-ref origin/main --json --compact --startup
py -3.13 -m unittest tests.test_encyclopedia_provider_lazy_boundary tests.test_encyclopedia_tab_demand_loading tests.test_encyclopedia_page
```

Tests candidats, non exécutés. Revalider HEAD, dépendances, chemins, consommateurs et règles avant édition ; plan Doctor réel et Graphify exact-SHA obligatoires pour le structurel. Préserver données, comportement, UI Unity, `character:<id>`, offline et budgets #366. Contrat #483 = autorité ; aucune nouvelle fonctionnalité, aucun registre concurrent. Draft jusqu'aux preuves et à la certification requises.

## Inventaire (base `b9e6f472`)
- Fournisseurs : `QuestProvider`, `AchievementProvider` (+ `MemoryBoundAchievementProvider`), `GuideProvider` → `IndexedGuideProvider` → `MemoryBoundGuideProvider` (par défaut via `EncyclopediaService`), `DofusItemProvider`.
- Responsabilité partagée Guides ↔ Succès : un guide résout ses succès liés (liens de contexte racine/section et étapes `achievement`) en nom affichable.
- Défaut : `IndexedGuideProvider` recopiait `_context_entities` et la branche succès de `_resolve_entity` du parent, uniquement pour changer la source du nom (fournisseur chaud ou index compact préparé par le preload). Deux copies des mêmes règles et messages d'erreur.

## Réalisation
- `GuideProvider._achievement_name(id) -> str | None` devient l'unique point de lecture du nom de succès, utilisé par `_context_entities` et `_resolve_entity`.
- `IndexedGuideProvider` ne garde que sa source de nom (`_achievement_name`) ; les deux méthodes recopiées sont supprimées (−60 lignes). `MemoryBoundGuideProvider` l'utilisait déjà.
- Inchangés : libellés, messages d'erreur, dédoublonnage, cache compact `achievement_names.json`, aucun worker démarré, aucune donnée ni consommateur modifié. Quêtes et objets non touchés : pas de duplication confirmée relevant de ce lot.

## Preuves
- `tests/test_guide_achievement_name_lookup.py` : les deux méthodes passent par la même lecture ; parent et sous-classe indexée donnent les mêmes références et erreurs. Échoue sans la modification.
- Suites encyclopédie/guides (1 850 tests, Linux offscreen) : vertes hors 4 échecs préexistants identiques sur `main` (`test_dofus_items_use_one_lazy_items_payload_for_catalog_and_effects`, `test_shared_manual_card_does_not_materialize_lines_before_sections`, `test_deleted_page_is_not_retained_after_real_guide_worker_finishes`, `test_solution_images_decode_after_document_render`).

## Limites
- Aucun gain de performance revendiqué ; budgets #366 non mesurés.
- Recette manuelle Windows/DOFUS regroupée en fin de V4 (#502).

# V4-17 — Bestiaire Integration

Contrat source : #482. Base d'observation : `65462e5e163a132003e0dee0772be39caac8a836`. Dépendances : V4-16 (PR #518). Préparation / NOT_RUN.

## Points d'entrée candidats
- `app/modules/encyclopedia/views/encyclopedia_page.py`
- `app/modules/encyclopedia/widgets/entity_link_button.py`
- `app/ui/entity_link_roles.py`

## Stratégie de réalisation
Raccorder les capacités existantes inventoriées en V4-15/16 aux liens par identité stable. Vérifier les retours et les consommateurs des Guides, Succès et Quêtes; aucun contenu supplémentaire ni faux écran certifié.

## Vérification ciblée
```powershell
py -3.13 -X utf8 -m tools.atlas_doctor agent plan app/modules/encyclopedia/views/encyclopedia_page.py app/modules/encyclopedia/widgets/entity_link_button.py app/ui/entity_link_roles.py --structural --base-ref origin/main --json --compact --startup
py -3.13 -m unittest tests.test_entity_link_roles tests.test_quest_detail_navigation tests.test_encyclopedia_page
```

Tests candidats, non exécutés. Revalider HEAD, dépendances, chemins, consommateurs et règles avant édition ; plan Doctor réel et Graphify exact-SHA obligatoires pour le structurel. Préserver données, comportement, UI Unity, `character:<id>`, offline et budgets #366. Contrat #482 = autorité ; aucune nouvelle fonctionnalité, aucun registre concurrent. Draft jusqu'aux preuves et à la certification requises.

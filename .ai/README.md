# Dofus Atlas — fichiers IA

`.ai/context_index.json` n'est plus versionné : l'index est calculé depuis Git par `py -3.13 -m tools.ai_context index`. Une copie versionnée entrait en conflit à chaque fusion ; `ai_context check` la refuse.

Pour chaque entrée du niveau racine, il donne une empreinte Git compacte. Pour un répertoire, son SHA de tree change dès qu'un fichier suivi est créé, modifié, supprimé ou renommé n'importe où dessous. `.ai/` en est exclu.

## Manifests de scopes

`context-map.yaml` référence un manifest sous `.ai/scopes/` pour chaque scope ROAD IA V2.

Chaque manifest reste compact et descriptif :

- `scope` et `kind` identifient le domaine ;
- `working_set` contient les ancres à examiner en premier ;
- `shared_dependencies` référence uniquement des scopes `shared_infrastructure` déjà déclarés dans `context-map.yaml` ;
- `context_entries` contient les fichiers voisins utiles à comprendre le scope sans les déclarer propriétaires du domaine ;
- `implementation: placeholder` est conservé lorsqu'une surface n'a pas encore d'implémentation canonique dédiée.

Ces manifests ne remplacent ni les sources de vérité produit, ni les guardrails, ni `atlas_integrity`.

## Routage des règles

`context-map.yaml` porte aussi le routage ROAD IA V2 des règles existantes sans recopier leur contenu :

- `rule_defaults` contient les contrats racine hérités par tous les scopes ;
- `rule_entries` ajoute uniquement les instructions locales ou guardrails réellement pertinents au scope ;
- `canonical_entries` référence les propriétaires ou sources canoniques à relire en priorité lorsqu'ils sont clairement identifiés dans le dépôt courant.

Les entrées de `rule_defaults`, `rule_entries` et `canonical_entries` sont des chemins du dépôt, jamais une copie de leurs règles ou de leur logique. Un scope placeholder peut garder `canonical_entries: []` tant qu'aucun backend canonique dédié n'existe.

Le routage V2 ne crée donc aucune nouvelle autorité : `AGENTS.md`, les guardrails, les sources de vérité produit et `atlas_integrity` restent les contrats réels.

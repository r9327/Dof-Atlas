# Livrer une PR

But : ne jamais confondre code fusionné, fonctionnalité finie et essai réel.
Fusion automatique : [AUTO_MERGE.md](AUTO_MERGE.md).

## Étapes

1. Branche depuis `main` à jour, PR en **Draft**, une seule session par branche.
2. Issue dédiée, distincte de la PR, avec le contrat ci-dessous.
3. Travail complet, tests ciblés, relecture de chaque commit puis de l'ensemble.
4. Rapport rempli avec le SHA final, puis **Ready** une seule fois.
5. En cas d'échec : corriger et recertifier le nouveau SHA.

Description courte : but, ce qui change, tests réels, ce qui reste. Changement
visuel : une capture. Suppression : preuve Graphify et consommateurs confirmés.
Jamais de jeton, capture réseau, chemin personnel ni progression dans Git;
`data/local/zaaps.json` est une donnée utilisateur.

## Contrat, dans l'issue

```text
<!-- ATLAS_DELIVERY_CONTRACT_START -->
{"schema_version": 1, "requirements": [
  {"id": "REQ-001", "kind": "code", "description": "Résultat mesurable attendu"},
  {"id": "REQ-002", "kind": "manual", "description": "Essai réel sous Windows / DOFUS"}
]}
<!-- ATLAS_DELIVERY_CONTRACT_END -->
```

ID stable : 2 à 12 majuscules, 1 à 3 chiffres possibles, un tiret, 3 à 6 chiffres.
Types : `code`, `docs`, `manual`. Une PR ne réduit jamais le contrat.

## Rapport, dans la PR

Bloc `ATLAS_DELIVERY_REPORT` du modèle de PR : `delivery_issue`, `head_sha`, et chaque
ID du contrat.

- `DONE` : `evidence_files` présents, dont un modifié par la PR, et `test_files` pour
  du code. Veut dire « compté », pas « testé » ni « certifié ».
- `DEFERRED` : `followup_issue` ouverte qui cite l'ID, et `safety_evidence`. Pour du
  code ou des docs, le contrat doit porter `"allow_deferral": true`.
- Une exigence `manual` n'est jamais `DONE` par un agent.

ID oublié, SHA périmé, fichier absent ou issue de suivi fermée : contrôle rouge.

## Limites

Le garde lit la PR comme une donnée, depuis la base de confiance, sans droit
d'écriture. Il ne prouve ni que les tests passent ni que le comportement est bon. Son
statut doit être exigé dans le ruleset par le propriétaire (#266).

## Protection de `main`

- PR obligatoire, à jour avec `main`, contrôles exigés verts, discussions résolues. Ni
  suppression ni push forcé.
- Modèles : `.github/rulesets/integration-branch.json` (un seul mainteneur) et
  `max-security.json` (avec un second relecteur). Un fichier du dépôt ne change pas les
  réglages GitHub : seul le propriétaire le fait.
- Laisser « Allow auto-merge » éteint : il compte un contrôle sauté comme vert.
- Actions épinglées par SHA, runners GitHub seulement, dépendances Python avec empreintes.

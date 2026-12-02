# Priorité IA — lecture minimale, fiable dès le premier tour

État : plan initial, implémentation et preuves à réaliser. Contrat indépendant : #447.
Priorité de réalisation avant les lots dépendants de #367 ; aucun changement de rang historique ni de politique de fusion par ce document.

## Résultat attendu
Sur une nouvelle session GPT/GitHub ou un agent local, partir immédiatement du HEAD réel et du lot demandé, lire les règles nécessaires avant toute édition, puis coder sans relance. Réduire la lecture initiale cumulée, pas la protection ni la taille totale des contrats métier.

| Enveloppe indicative | Caractères |
|---|---:|
| Fondamentaux incontournables | 1000 |
| Routage / autorité / version | 500 |
| Lot actif, dépendances et recette | 1000 |
| Reprise au dernier checkpoint | 500 |
| Total visé | 3000 |
| Alerte diagnostic (non bloquante) | 5000 |

Mesurer les caractères Unicode réellement transmis, doublons compris, séparément des octets UTF-8 et des tokens du fournisseur lorsque accessibles. Distinguer contexte initial, règles spécialisées exigibles avant modification, code, retours d'outils et historique injecté par le fournisseur. Ne pas prétendre mesurer les entrées invisibles. Aucun tronquage d'une règle obligatoire pour respecter un budget ; expliquer le dépassement et charger le minimum complet applicable.

## Lots courts, en ordre de dépendance
1. **AICTX-001 — Inventaire.** Mesurer la base au SHA exact ; cartographier AGENTS.md, AI_ENTRYPOINT.md, AI_CONTEXT.md, ZERO_TRUST_RULES.md, DEVELOPMENT_GUARDRAILS.md, GRAPHIFY.md, PHASE_CERTIFICATION.md, ROAD_IA.md, entrées fournisseurs, règles imbriquées, profils et consommateurs CI/hooks. Comparer avec les travaux #367 et #438. Identifier les doublons réels et les clauses distinctes ; table de correspondance ancienne clause -> propriétaire/section -> déclencheur -> preuve. Ne pas réécrire toutes les règles par défaut.
2. **AICTX-002/003 — Entrée et sélection.** AGENTS.md compact et directement actionnable ; une autorité par règle, liens vers les contrats, lecture des sections applicables intégrales. Réutiliser `tools/ai_context.py` (status, route, drift, handoff), le plan `tools.atlas_doctor agent plan` et ses sorties `ai_tool_workflow`, sans routeur ni gate concurrent. Risque, scope, chemins, domaines multiples, protections, critères, outils autorisés et statut de preuve explicites. En cas de domaine inconnu, règle manquante, ambiguïté de sécurité ou version périmée : élargir la lecture ou bloquer uniquement l'édition concernée. Les pointeurs fournisseurs dirigent vers la même entrée ; vérifier leur chargement réel, ne pas supposer que GPT/GitHub lit AGENTS automatiquement. Prévoir une recette/prompt minimal explicite pour ce mode. Les gates Doctor/Graphify/Delivery Guard/Phase restent inchangés.
3. **AICTX-004 — Reprise et lectures bornées.** Lot actif issu de la roadmap canonique et des dépendances au HEAD ; pas de copie d'historique dans chaque PR. Réutiliser handoff : SHA/base, état prouvé, tests, blocage, action suivante. Dédupliquer par identité de source/version/section, invalider si règles ou dépendances changent ; ne pas confondre accès au fichier et compréhension. Renvoyer des diagnostics compacts et preuves consultables. Mesurer cumul et dépassements ; pas de limite dure ni de cache supplémentaire sans besoin démontré.
4. **AICTX-005/006/007 — Recette.** Tests ciblés existants et nouveaux cas nécessaires : tâche simple, UI/persistance, multi-domaines, structure Graphify exact-SHA, domaine inconnu, contrat absent/contradictoire, budget dépassé, HEAD modifié, reprise, injection dans contenu non fiable, tentatives de contourner une protection. Comparer avant/après à même tâche, modèle et environnement (au moins trois répétitions par scénario représentatif si possible). Mesures : volume initial et total avant première édition autorisée, tokens observables, nombre de lectures/appels, temps jusqu'à première modification utile, conformité aux clauses applicables dès le premier tour, relances, résultats des tests. Publier données brutes et médiane, distinguer résultats locaux et réels GPT/Codex. Aucun essai fournisseur simulé déclaré réel. Zéro régression de protection dans les scénarios testés ; toute omission critique bloque la livraison. Cible 3000, alerte 5000 ; si cible non atteinte, expliquer précisément et vérifier le gain mesuré sans affaiblir de règle.
5. **AICTX-008 — Livraison.** Revue bornée avant/après des règles et consommateurs, audit de chaque commit puis global. Mettre à jour l'index dérivé par le hook/outil canonique (jamais à la main). Doctor plan/check/validate, Graphify si structurel, tests ciblés, diff check. Draft jusqu'au candidat complet ; rapport Delivery Guard exact-SHA et certification finale habituelle. Synchroniser les PR dépendantes sans forcer ni doubler le travail.

## Hors périmètre et transition
Pas de refactor runtime, de nouvelles dépendances, de suppression de protections, ni de migration de Doctor vers Holding dans cette PR. Le dépôt dev reste utilisé jusqu'à la fin d'Opti et de la migration validée. Concevoir les changements portables, mais ne pas construire un framework pour un dépôt transitoire. Les spécificités Atlas restent propriétaires de leurs contrats jusqu'au remplacement prouvé. Le dépôt App et la migration universelle relèvent d'un chantier distinct.

## Prochaine action
Obtenir les preuves préflight du candidat et relever l'inventaire AICTX-001. Ne pas déclarer les lectures optimisées, tests exécutés ou règles certifiées à ce stade.

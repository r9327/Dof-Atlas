# Doctor / Graphify à la demande sur une PR

Issue de livraison : [#368](https://github.com/r9327/Dof-Atlas/issues/368).

## Deux environnements, une seule source de vérité

- **Checkout local Windows :** utiliser les commandes canoniques Doctor et
  Graphify documentées dans [AI_ENTRYPOINT.md](../AI_ENTRYPOINT.md) et
  [GRAPHIFY.md](../GRAPHIFY.md). Les tests locaux sont prioritaires pendant le
  développement : pas de nouvelle dépendance pour l'application Atlas.
- **Agent limité à GitHub :** depuis le commentaire d'une PR **ouverte**
  (Draft compris), un collaborateur du dépôt peut demander un diagnostic
  distant sans passer la PR en Ready :

  ```text
  /atlas doctor
  /atlas graphify
  /atlas doctor <SHA HEAD de 40 caractères>
  /atlas graphify <SHA HEAD de 40 caractères>
  ```

  Le SHA explicite est recommandé pour éviter d'analyser une nouvelle révision
  par erreur. Sans SHA, le serveur GitHub résout le HEAD au moment de la demande,
  et l'inscrit dans chaque rapport. Les commentaires doivent contenir uniquement
  la commande, sans Markdown ni autres arguments.

- **Alternative manuelle :** GitHub → Actions →
  **Atlas Doctor / Graphify — On Demand** → Run workflow, en indiquant
  `pr_number`, `mode` et facultativement `expected_sha`.

**Prérequis :** le workflow doit être fusionné sur la branche par défaut pour
que GitHub traite les événements `issue_comment`. Une connexion API GitHub
capable de commenter mais dont l'identité n'a pas le rôle
`OWNER/MEMBER/COLLABORATOR` ne peut pas déclencher l'exécution.
L'action manuelle exige les permissions GitHub appropriées. L'accès à l'API
ne fournit pas à lui seul un interpréteur Python ou un poste Windows.

## Résultats accessibles aux agents

1. Ouvrir le run **Atlas Doctor / Graphify — On Demand** correspondant à la
   demande (les runs `issue_comment` peuvent montrer le SHA de `main`
   comme SHA d'événement : ce **n'est pas** le SHA diagnostiqué).
2. Vérifier l'artefact
   `atlas-on-demand-pr-<PR>-<doctor|graphify>-<SHA>` sous ce run ;
   la conservation est de **7 jours**.
3. Pour Doctor, lire `artifacts/doctor_on_demand/doctor.json` :
   `candidate_sha`, `base_sha`, `status`, `execution.status`,
   `executed_modules`. `FULL_REQUIRED_NOT_DISPATCHED` ne signifie pas PASS.
4. Pour Graphify, lire `graphify-out/graph.json`, `GRAPH_REPORT.md`,
   `graph.html` et `artifacts/doctor_on_demand/graph_doctor.json`.
5. Vérifier que le job **freshness** de ce même run a réussi : il contrôle
   le HEAD actuel sur un runner séparé, après le diagnostic, sans exposer
   de jeton aux scripts du code de PR.
6. Croiser l'artefact avec le HEAD **actuel** de la PR. Si le HEAD a changé,
   si le SHA du graphe diffère, si la commande échoue, ou si l'artefact manque
   ou a expiré : déclarer `STALE`, `FAIL` ou `UNAVAILABLE`, jamais PASS.
   Ne pas faire de refactor structurel sans Graphify exact-SHA disponible.

API GitHub : lister les exécutions du workflow, puis les artefacts du run
candidat. Les connecteurs qui ne savent pas déclencher `workflow_dispatch`
peuvent utiliser les commentaires de PR **uniquement si leur identité est
autorisée**. Ne pas contourner cette restriction.

## Limites et coût

- **Doctor** appelle le planificateur canonique
  `tools.doctor_certification --run` : seulement les modules ciblés
  explicitement jugés sûrs. Une FULL nécessaire n'est **jamais** déclenchée.
- **Graphify** lance, explicitement, `tools.atlas_doctor graph --rebuild`
  avec la version AST épinglée `graphifyy==0.9.72` ; aucune IA, API ou
  clé payante. Ce calcul est volontairement à la demande, pas à chaque push.
- Exécution sur **Ubuntu / Python 3.13** ; ce n'est ni un test Windows desktop
  ni un essai avec 2 à 8 comptes DOFUS Unity. Ces preuves restent NOT_RUN.
- Refus des forks, des PR fermées, des commentaires non autorisés, des modes
  inconnus et des SHA périmés. Checkout par SHA avec
  `persist-credentials: false` et permissions GitHub en lecture seule.
- Le workflow est un **diagnostic de développement**, jamais une nouvelle
  preuve `CERTIFIED` ni une dispense de la
  [Phase Certification](../PHASE_CERTIFICATION.md).

## Validation

Contrats ciblés : `python -m unittest discover -s tests
-p 'test_doctor_pr_on_demand.py' -v`. Pour la recette end-to-end,
après fusion du workflow sur la branche par défaut, demander les deux modes
sur une PR Draft et vérifier les SHA, artefacts, états `NOT_RUN` et refus
de l'ancienne révision. Une recette qui n'a pas été effectivement exécutée
reste `NOT_RUN`.

## Plan compact d’un lot avant édition (doctor-plan)

Une fois le workflow et le résolveur intégrés sur la branche par défaut, un
collaborateur peut demander un plan pour 1 à 16 chemins relatifs explicites,
sans tests et sans nouvelle permission :

```text
/atlas doctor-plan <SHA HEAD exact> tools/ai_context.py tests/test_ai_context.py
/atlas doctor-plan <SHA HEAD exact> --structural tools/agent.py
```

Pas de glob, de chemin absolu, de doublon, de traversée ni d'option CLI libre.
Le mode manuel expose `plan_paths` et `plan_structural`. Le runner récupère
le candidat exact et exécute une seule fois le plan canonique groupé (--startup) sur ce HEAD; index/dérive et work card inclus, sans choix de modèle imposé;
l'artefact `atlas-on-demand-pr-<PR>-doctor-plan-<SHA>` contient
`agent_plan.full.json`, `agent_plan.compact.json`, provenance et code retour.
Pour READY, `agent_rules.before_edit.json` contient le paquet vérifié de
toutes les plages BEFORE_EDIT (texte exact, SHA256, lignes); il évite les
lectures séparées. `agent_rules.before_edit.txt` est sa projection texte plus
légère, avec les mêmes contenus et bornes. Vérifier aussi base_ref, planned_paths
et receipt_sha256 (JSON du reçu, clés triées, UTF-8, séparateurs virgule/deux-points)
contre le plan. Dans le compact groupé, reconstruire chaque table avec shared
(si présent) puis zip(columns, row). Lire compact puis un seul des deux
paquets, détaillé uniquement au besoin. Dans le même contexte actif, conserver
les plages déjà disponibles verbatim et leurs SHA256; ne récupérer que les
plages manquantes du reçu au SHA courant si le paquet complet serait redondant.
En cas de perte du contexte ou d'empreinte différente, relire les plages requises.
Le format compact de démarrage peut représenter les recommandations OSS
homogènes par colonnes/lignes; aucune valeur supprimée. Les plages différées
du reçu restent à lire avant leur action/comportement. Vérifier freshness avant
de consommer le paquet; une ancienne preuve n'est pas réutilisable.

Vérifier le HEAD et la base du candidat, la réussite de freshness, la portée
des chemins, le plan READY et le worktree propre. REVIEW/BLOCKED/FAIL, un
reçu manquant, une règle modifiée ou une portée étendue imposent le repli
complet et le préflight pertinent; aucun diagnostic ne vaut autorisation
de fusion. Pour le structurel, l'absence de graphe exact sur le runner peut
donner REVIEW : ne pas traiter le flag ou un artefact d'un autre SHA comme
une preuve Graphify. Ce mode ne lance ni tests, ni FULL, ni certification.

## Tests ciblés d'un lot récent, même si la PR entière demande FULL

Sur une PR Draft longue, `/atlas doctor` conserve le diagnostic **global**
(`FULL_REQUIRED` signifie qu'aucun test automatique ciblé n'est déclaré
suffisant pour toute la PR). Pour tester uniquement le lot récent, utiliser :

```text
/atlas doctor-lot <SHA du commit AVANT le lot> <SHA HEAD exact de la PR>
```

Exemple pour la PR #325 : le SHA avant lot peut être son ancien HEAD
`c2f71285fc6f9b26dfabdcd396c7de4dfa9d23e9`. Toujours reprendre le
HEAD actuel, et non un exemple périmé. Via `workflow_dispatch`, sélectionner
`doctor-lot` avec `expected_sha` et `lot_base_sha`.

Le résolveur approuvé vérifie les rôles GitHub, le dépôt d'origine, la PR
ouverte et le HEAD exact. Le sélecteur Doctor-lot est extrait **séparément de
la branche de confiance `main`** : il fonctionne donc aussi sur les anciennes
PR Draft qui ne contiennent pas encore son module Python, sans importer un
sélecteur fourni par la PR sous test. Les tests applicatifs s'exécutent
toujours dans le checkout exact du candidat, sans jeton. Le routeur de lot :

- exige que la base soit un ancêtre réel du HEAD, avec **1 à 20 commits**,
  **1 à 16 fichiers**, sans suppression/renommage ;
- sélectionne uniquement des modules de tests existants liés aux sources
  modifiées ; refuse les fichiers de politique/CI ou non reconnus ; affiche
  `REVIEW` si un code n'a pas de tests directs, sans prétendre le couvrir ;
- utilise l'exécuteur ciblé canonique `ci_scope_gate._run_scoped_modules`
  et fournit `doctor_lot.json`, avec modules réellement lancés, code retour,
  SHA exact et lacunes éventuelles ;
- recalcule **séparément** le classement de la PR entière depuis son SHA
  de base. Le classement `FULL_REQUIRED`, les contrôles de fusion et Phase
  Certification ne sont jamais modifiés, allégés ni remplacés.

### Propriétaires des sources du générateur hors ligne (#389, #458)

Le lot #461 étend le registre `DIRECT_OWNERS` du sélecteur de confiance
aux seuls fichiers suivants, couverts directement par
`tests.test_guide_routes_dev` sur le checkout candidat :

| Source dans `tools/guide_routes/_engine/` | Contrat exercé par le module |
| --- | --- |
| `compiler-bilan-parcours.py` | Compteurs, références compactes et conservation des preuves |
| `generer-guides-atlas.py` | Publication atomique, trois formats, rendu et choix des stratégies |
| `indexer-sorties-cartes.py` | Import vérifié de l'index et absence de trajets provisoires |
| `optimiser-actions-quetes.py` | Ordre, dépendances, stocks, objectifs et revisites |
| `optimiser-ordre-quetes.py` | Solveur exact, coûts et départages |
| `optimiser-segments-cartes.py` | Fenêtres cardinales, chemins inconnus et dépendances |
| `optimiser.py` | Ordre de référence et renvois spécialisés |
| `rush-rentable.py` | Récompenses communes et conditions d'éligibilité |
| `verifier-bilan-parcours.py` | Rejeu des variantes de classe et corruption des preuves |
| `verifier-passages-atlas-ensembles.py` | Rejeu des annotations, séquence et ancres de succès, corruption refusée |

Le dixième propriétaire a été examiné après ajout des tests directs
`PassageReplayTests` sur #458 (SHA `abe5e2347385ad3982511bbd3c5b9bd5db6ba529`,
[Doctor-lot 49107553515](https://github.com/r9327/Dof-Atlas/actions/runs/49107553515) :
60 tests intégrés PASS, freshness PASS). Seul ce chemin exact rejoint le
registre ; les variantes de nom et autres exécutables restent refusés.
Aucun wildcard. Le module de test appartient au candidat : s'il est
absent ou symbolique, le chemin reste non couvert (`REVIEW`), et un autre
exécutable inconnu reste `BLOCKED`. Plusieurs chemins avec le même
propriétaire ne lancent le module qu'une fois. L'ajout au registre ne devient
opérant pour les autres PR qu'après intégration revue sur `main`.
Le diagnostic de ces contrats synthétiques ne certifie ni la reconstruction
des deux guides depuis le client natif ni les scénarios réels Windows/DOFUS.

Un `PASS` de tests de lot n'est **ni** une validation de l'interface en jeu,
**ni** une preuve de fonctionnement des comptes DOFUS Unity, ni une
certification complète. Pour valider les clients 1/2/4/6/8 sur un vrai PC,
suivre l'issue #322. Le job `freshness` recontrôle le HEAD après les tests.


## Préflight de divergence des PR — #436

Avant chaque lot sur une PR ciblant main, utiliser le mini-audit existant,
en lecture seule, depuis un checkout de confiance avec GitHub CLI authentifié :

```powershell
py -3.13 -m tools.ci_pr_audit --drift-repo r9327/Dof-Atlas --pr-number 363 --report artifacts/pr_drift/report.json --summary artifacts/pr_drift/summary.md
```

Ne jamais lancer le mode réseau avec un jeton depuis du code candidat non revu.
Un numéro explicite inspecte cette PR; sans numéro, l'observateur parcourt
toutes les PR ouvertes ciblant main, Draft incluses. Les push main et les
événements PR du feedback existant exécutent le diagnostic depuis la base
de confiance; ils ne déclenchent aucune FULL supplémentaire. Les autres
jobs restent soumis à leur déclencheur habituel.

- UP_TO_DATE : base intégrée, mergeabilité positive, SHA revérifiés.
- SYNC_RECOMMENDED : main a avancé sans chevauchement observé et avec
  inventaires complets; intégrer main régulièrement, avant une dérive massive.
- REVIEW_REQUIRED : chemins partagés ou inventaire incomplet; réconcilier
  le socle dépendant avant de continuer son lot.
- CONFLICT, UNKNOWN, STALE : aucun PASS; résoudre le conflit ou renouveler
  les preuves avant de reprendre. GitHub peut retourner mergeable=null.
  La limite de 300 fichiers de compare est explicitement signalée.

Après un push sur main, le contrôle liste ces états sans échouer : les conflits des
PR ouvertes ne sont pas un défaut de main (#660). Il n'est rouge que si la liste ou
une PR n'a pas pu être lue. Sur une PR, sa propre dérive reste rouge.

Les chemins partagés ne sont pas nécessairement des conflits. GitHub
compare les deux côtés depuis leur ancêtre commun; ce n'est pas un graphe
de dépendances métier. Examiner aussi les dépendances explicites des PR
(par exemple #433). Pour la liste réelle des conflits, dans un checkout Git
opérationnel sur la branche concernée, avec worktree propre :

```powershell
git fetch origin main
git rev-list --left-right --count HEAD...origin/main
git merge-tree --write-tree --name-only --no-messages HEAD origin/main
```

Un code 1 de merge-tree indique des conflits; toute autre erreur est
indéterminée. Le résultat n'est pas une certification. Après revue du
périmètre et des SHA, intégrer main dans la branche PR (jamais l'inverse)
avec git merge --no-ff origin/main; préserver les changements uniques des
deux côtés, ne jamais forcer le push ni utiliser ours/theirs globalement.
Résoudre les conflits, vérifier la cohérence avec Doctor/Graphify selon le
périmètre et les tests ciblés avant push. Si le connecteur ne peut pas
effectuer le merge, utiliser le checkout Codex/Windows autorisé. L'observateur
ne modifie aucune branche et ne fusionne aucune PR automatiquement.

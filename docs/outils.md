# Outils

Doctor choisit et lance les contrôles, Graphify montre qui dépend de quoi.
**Présent ≠ exécuté ≠ certifié.** `NOT_RUN`, `STALE`, `UNAVAILABLE`,
`NOT_AVAILABLE` et `EXECUTED_NOT_CERTIFIED` ne sont jamais un PASS.

## Pendant un développement

```powershell
py -3.13 -m tools.atlas_doctor agent plan <chemins> --base-ref HEAD --json --compact --startup
py -3.13 -m tools.atlas_doctor agent check <chemins> --base-ref HEAD --run-tests --json
py -3.13 -m tools.atlas_doctor agent validate <chemins> --base-ref HEAD --json
```

`agent check --run-tests` lance les tests ciblés et, automatiquement s'ils sont
installés, Ruff (Python) et zizmor hors ligne (workflows), sur 16 fichiers au plus.
Leur avis est consultatif et n'efface jamais un test rouge. `--no-oss` les coupe,
`--run-oss` les lance seuls. Un outil absent donne `NOT_AVAILABLE`, sans
installation. `doctor oss --verify-live` vérifie les versions épinglées.

Nouvel outil externe : version et licence vérifiées, tests ciblés, un propriétaire,
aucune dépendance ajoutée à l'app distribuée. Les 34 projets déjà étudiés, avec décision
et raison : `tools/atlas_doctor_lib/oss_candidates.json`, lu par Doctor. Une décision n'est
ni une installation ni une exécution.

## Se repérer

```powershell
py -3.13 -m tools.ai_context route <chemins>   # domaine, docs et tests utiles
py -3.13 -m tools.ai_context drift             # chemins sans propriétaire
py -3.13 -m tools.ai_context handoff --base-ref <base> --objective "..." --next "..."
```

Ces réponses orientent; elles ne remplacent ni le code ni la recherche des consommateurs.

`.ai/context-map.yaml` relie chaque domaine à ses règles (`rule_defaults` pour tous,
`rule_entries` en plus), à ses sources (`canonical_entries`) et à ses tests : des chemins,
jamais une copie. `.ai/scopes/` liste ses fichiers (`working_set`), voisins utiles
(`context_entries`) et socles communs (`shared_dependencies`); `placeholder` = pas encore
de code dédié. Rien de cela n'est une autorité. L'index est calculé (`index`), jamais
commité; `sync` retire un ancien `context_index.json`, même en plein conflit.

## Graphify

Quand et comment s'en servir : `AI_ENTRYPOINT.md` § Graphify.

```powershell
py -3.13 -m tools.atlas_doctor graph --json              # lit un graphe existant
py -3.13 -m tools.atlas_doctor graph --rebuild --open    # le refait
py -3.13 -m tools.atlas_doctor graph --install --open    # installe la version épinglée
py -3.13 -m tools.atlas_doctor explain --view graph <chemins> --json
```

Aussi dans `scripts/windows/Atlas_Doctor.bat`, ou `tools/graphify.ps1 -Open`. Analyse du
code seul, sans IA ni clé. Résultat dans `graphify-out/`, ignoré par Git : `graph.html`,
`GRAPH_REPORT.md`, `graph.json`. Toute modification locale rend le graphe périmé.

`explain` remonte un niveau (`--depth 2` au choix), 100 fichiers au plus, et ne confirme
que les imports Python actuels; le reste, `--symbol` compris, reste `REVIEW`. Le JSON n'est
pas orienté : les cycles se lisent dans le rapport. Un classement n'est pas un défaut.

## Sans PC : commandes en commentaire de PR

Commande seule dans le commentaire, PR ouverte (Draft compris), rôle
`OWNER/MEMBER/COLLABORATOR`, jamais depuis un fork. Ajouter le SHA complet évite
d'analyser une autre révision.

| Commande | Effet |
|---|---|
| `/atlas doctor` | tests ciblés jugés sûrs, jamais de FULL |
| `/atlas doctor-plan <SHA> <chemins>` | plan et règles à lire, 1 à 16 chemins, `--structural` possible |
| `/atlas doctor-lot <SHA avant> <SHA HEAD>` | tests d'un lot récent : 1 à 20 commits, 1 à 16 fichiers, sans suppression |
| `/atlas graphify` | graphe du SHA |
| `/atlas tools`, `audit`, `ponytail`, `oss` | diagnostics légers |
| `/atlas bench quick`, `runtime`, `memory`, `preload`, `8`, `full` | mesures; `full` est très long |

Lire l'artefact du run (gardé 7 jours) et vérifier trois choses : son
`candidate_sha`, le HEAD actuel de la PR et le job `freshness` réussi. Une
différence = `STALE`. Le SHA affiché par l'événement est celui de `main`, pas celui
analysé. `FULL_REQUIRED` veut dire que les tests ciblés ne suffisent pas.

Pour `doctor-plan` : lire le plan compact, puis `agent_rules.before_edit.txt`.
`REVIEW`, `BLOCKED` ou reçu manquant : reprendre la lecture complète.

## Dérive d'une PR

Avant chaque lot sur une PR qui vise `main`, depuis un checkout de confiance :

```powershell
py -3.13 -m tools.ci_pr_audit --drift-repo r9327/Dof-Atlas --pr-number <N> --report artifacts/pr_drift/report.json --summary artifacts/pr_drift/summary.md
```

- `UP_TO_DATE` : continuer. `SYNC_RECOMMENDED` : intégrer `main` bientôt.
- `REVIEW_REQUIRED` : réconcilier les chemins partagés d'abord.
- `CONFLICT`, `UNKNOWN`, `STALE` : résoudre ou relancer.

Intégrer `main` dans la branche avec `git merge --no-ff origin/main`, jamais
l'inverse, sans push forcé ni `ours`/`theirs` global.

## Interface

```powershell
py -3.13 -m tools.atlas_doctor ui guides --select <scénario> --mode verify --json
```

Scénarios : `guides-success`, `guides-lanyel`, `guide-quests`, `achievement-detail`,
`validator-smoke`. Qt
hors écran, vrais composants, progression dans un dossier temporaire. Les modes
`capture` et `inspect` enregistrent sans valider. Non couvert : signaux du jeu, EXE
installé, autres pages.

## Performance

```powershell
py -3.13 -m tools.atlas_doctor perf --files-only
py -3.13 -m tools.atlas_doctor perf --app
py -3.13 -m tools.atlas_doctor perf --deep --cycles 2 --diagnose-guide <guide>
```

- `--app` : toutes les pages, RAM et CPU. `--deep` : chaque guide jouable.
- Comparer seulement même machine, mêmes données, même scénario, plusieurs passages.
- Un passage profilé ne sert jamais de temps de référence.
- La RAM ne se répartit pas par module, et un écart au retour à l'accueil ne prouve
  pas une fuite.
- Huit processus Atlas ne sont pas huit comptes Dofus.

La campagne complète (`atlas-doctor-complete-benchmark.yml`) est volontaire, jamais
sur une PR ordinaire. DPI, FPS réels, PC faible et vrais clients Dofus demandent un
essai sur PC.

## Carte des workflows

`python -m tools.ci_workflows check`, lancé sur chaque PR, échoue si un workflow manque
ici ou vise un test, script, module ou chemin inexistant.

| Workflow | Rôle |
|---|---|
| `phase-certification.yml` | choix des jobs, certificat, Merge Gate, CI Verdict |
| `delivery-guard.yml` | contrat de livraison |
| `scoped-pr-ci.yml` | retour rapide en Draft, dérive des branches |
| `pr-failure-report.yml` | un commentaire par PR rouge |
| `auto-merge.yml` | fusion automatique, désactivée |
| `static-debt.yml` | cliquet Ruff, Vulture, Pyright, règles Atlas |
| `doctor-certification.yml` | tests adaptés au risque, parcours utilisateur |
| `doctor-ui.yml` | scénarios Qt choisis par impact |
| `app-ci.yml` | suite complète et cycle de vie après fusion |
| `graphify-map.yml` | graphe exact du dépôt |
| `contracts.yml` | contrats courts choisis par Doctor |
| `focused-qt.yml` | preuves Qt et captures (`focused_qt_routes.json`) |
| `atlas-windows-distribution.yml` | packaging, EXE et publication à la demande |
| `atlas-public-release-smoke.yml` | installe et démarre la version publiée |
| `atlas-doctor-complete-benchmark.yml` | campagne complète |
| `atlas-short-full-app.yml` | parcours court de tous les menus |
| `atlas-exhaustive-benchmark.yml` | tous les guides, RAM et CPU |
| `doctor-runtime-perf.yml` | performance de Doctor |
| `phase8-memory-benchmark.yml` | budgets de RAM |
| `phase8-preload-benchmark.yml` | budgets de préchargement |
| `guides-final-phase8-memory.yml` | relance la mesure de RAM (Craft) |
| `atlas-doctor-on-demand.yml` | Doctor sur une PR, par commentaire |
| `atlas-tools-on-demand.yml` | outils et mesures bornés, par commentaire |

Reste à faire (#618) : réunir les sept mesures dans `benchmarks` et les deux commandes dans
`on-demand`, sans changer les noms des contrôles obligatoires. Aucun workflow sur un PC
enregistré : `tools.atlas_meta_integrity` le refuse.

## Fusion automatique (#661)

`auto-merge.yml` et `tools/ci_auto_merge.py`. **Désactivée**; seul le propriétaire peut
l'activer. Après chaque validation, elle fait **une** chose : fusionner la PR prête si
`main` est validée, attendre, ou mettre à jour la PR verte en retard la plus ancienne.
`main` rouge : rien.

- PR prête : Ready, sans conflit, à jour, acceptée par le ruleset, quatre contrôles de
  `PHASE_CERTIFICATION.md` **réussis** sur son dernier commit, aucun autre rouge.
- Fusion en merge commit du SHA exact. Une mise à jour relance tous les contrôles.
- Jamais : brouillon, robot, autre dépôt, `sync/…`, conflit, PR marquée « permanent » ou
  « ne pas fusionner ».
- Voir sans agir : Actions > Atlas Auto Merge > Run workflow, ou
  `py -3.13 -m tools.ci_auto_merge` avec `GITHUB_TOKEN`.
- Une conversation résolue après coup ne la réveille pas. Jeton expiré : passage rouge.

Réglages du propriétaire, dans cet ordre :

1. Ruleset de `main`, contrôles exigés : ajouter `Atlas Delivery Guard / Delivery
   Contract`, source GitHub Actions, comme pour `Public PR / Safe Validation`. Garder
   `Certification Policy / Merge Gate` et « branches up to date ». Dependabot aura alors
   besoin d'un contrat.
2. Même ruleset : méthode « Merge » seule, sinon `main` ne réutilise pas les preuves.
3. Environnement `auto-merge`, limité à `main`, sans reviewer, **avant** l'activation.
4. Jeton fine-grained limité à Dof-Atlas, avec expiration : Contents, Pull requests et
   Workflows en écriture, rien d'autre. Dans le secret `ATLAS_MERGE_TOKEN` de cet
   environnement, jamais dans ceux du dépôt.
5. Variable `ATLAS_AUTO_MERGE` = `on`. « Allow auto-merge » reste éteint, le jeton des
   workflows en lecture seule.

Couper : variable à `off` ou supprimée, ou jeton supprimé. Une fusion déjà demandée ne
s'annule pas. Retenir une PR : la repasser en brouillon.

## Contrôle DEEP

`py -3.13 -m tools.atlas_doctor verify --gate deep --base-ref origin/main` : mutation,
pannes simulées et cycle de vie long. Lancé à la main par le propriétaire avant de
certifier une phase, ou après un changement de sauvegarde, démarrage ou tâches de fond.
